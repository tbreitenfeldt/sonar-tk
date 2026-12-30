from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Mapping, Optional, Protocol, cast

from sonartk.orchestration.position_glide import (
    PositionGlider,
    _listener_position,
)
from sonartk.sound import sound_manager
from sonartk.sound.openal_lite.openal import Player
from sonartk.util import Coordinates

SoundPosition = tuple[int, int, int]

# Map exit and door sounds are keyed ``exit:<index>`` so they can be told
# apart from object sounds.
EXIT_EMITTER_PREFIX = "exit:"


@dataclass(frozen=True)
class ProximityAudioEmitter:
    """Distance-based emitter configuration for positional audio.

    ``distance_curve_exponent`` already fades the sound with distance, and
    the sound service applies ``rolloff`` on top of it, so keep ``rolloff``
    small (the default) unless you want the fade to be steeper.

    ``start_offset`` (0.0 to 1.0) is how far into the sound a looping
    emitter begins. Give neighbouring emitters of the same sound different
    offsets, otherwise their identical loops stay in phase and blend into
    what sounds like a single source.
    """

    sound_path: str
    source_coordinates: Coordinates
    max_distance_tiles: int
    base_volume: float = 1.0
    min_volume_at_max_distance: float = 0.0
    distance_curve_exponent: float = 1.0
    rolloff: float = 0.05
    loop: bool = True
    channel: Optional[str] = None
    start_offset: float = 0.0
    footprint: tuple[Coordinates, ...] = ()

    def nearest_source(self, listener: Coordinates) -> Coordinates:
        """Return the closest tile the sound comes from.

        A sound with a ``footprint`` comes from whichever of its tiles is
        nearest the listener, so a large object sounds the same from every
        side. Otherwise it comes from ``source_coordinates``.
        """
        if not self.footprint:
            return self.source_coordinates
        return min(
            self.footprint,
            key=lambda tile: abs(listener[0] - tile[0])
            + abs(listener[1] - tile[1]),
        )


class _SoundServiceLike(Protocol):
    def play_sound(
        self,
        sound: str,
        player: Optional[Player] = None,
        position: Optional[SoundPosition] = None,
        volume: float = 1.0,
        rolloff: float = 0.01,
        loop: bool = False,
        retrigger_if_same: bool = True,
        channel: str = "sfx",
    ) -> Player: ...


class ProximityAudioController:
    """Manage one or more proximity-based emitters with shared behavior.

    With ``glide_seconds`` above zero a sound that is already playing moves
    smoothly from where it was heard relative to the listener to where it
    belongs after a step, instead of jumping there. A source passing close
    by otherwise swings around the listener's head in one step, which the
    mixer renders as a pop.

    The player returned by the sound service is retained. A custom sound
    service may supply ``resolve_player`` to follow replacements after
    audio-device recovery.
    """

    def __init__(
        self,
        *,
        emitters: Mapping[str, ProximityAudioEmitter],
        players: Mapping[str, Player],
        position_resolver: Callable[[Coordinates], SoundPosition],
        sound_service: Optional[_SoundServiceLike] = None,
        glide_seconds: float = 0.0,
        listener_position: Callable[[], SoundPosition] = _listener_position,
        resolve_player: Optional[Callable[[Player], Player]] = None,
    ) -> None:
        self.emitters = dict(emitters)
        self.players = dict(players)
        self._owned_players: dict[str, Player] = {}
        self._released = False
        self.position_resolver = position_resolver
        self.sound_service = sound_service or cast(
            _SoundServiceLike, sound_manager
        )
        if resolve_player is not None:
            self._resolve_player = resolve_player
        elif sound_service is None:
            self._resolve_player = sound_manager.resolve_recovered_player
        else:
            self._resolve_player = lambda player: player
        self.glide_seconds = glide_seconds
        self._glider = PositionGlider(glide_seconds, listener_position)

    @classmethod
    def from_emitters(
        cls,
        emitters: Mapping[str, ProximityAudioEmitter],
        *,
        position_resolver: Callable[[Coordinates], SoundPosition],
        sound_service: Optional[_SoundServiceLike] = None,
        glide_seconds: float = 0.0,
        listener_position: Callable[[], SoundPosition] = _listener_position,
        resolve_player: Optional[Callable[[Player], Player]] = None,
    ) -> ProximityAudioController:
        """Build a controller that creates one player per emitter."""
        controller = cls(
            emitters=emitters,
            players={key: Player() for key in emitters},
            position_resolver=position_resolver,
            sound_service=sound_service,
            glide_seconds=glide_seconds,
            listener_position=listener_position,
            resolve_player=resolve_player,
        )
        controller._owned_players.update(controller.players)
        return controller

    @staticmethod
    def effective_volume(
        *,
        distance_tiles: int,
        max_distance_tiles: int,
        base_volume: float,
        min_volume_at_max_distance: float,
        distance_curve_exponent: float,
    ) -> float:
        """Compute emitter gain at a given Manhattan tile distance."""
        if max_distance_tiles <= 0:
            return base_volume

        progress = min(distance_tiles / max_distance_tiles, 1.0)
        curve_value = float((1.0 - progress) ** distance_curve_exponent)
        relative_gain = (
            min_volume_at_max_distance
            + (1.0 - min_volume_at_max_distance) * curve_value
        )
        return base_volume * relative_gain

    def update(
        self,
        emitter_key: str,
        *,
        listener_coordinates: Coordinates,
        is_active: bool,
    ) -> bool:
        """Update one emitter and return whether it remains audible."""
        if self._released:
            raise RuntimeError("Cannot update a released controller")
        emitter = self.emitters[emitter_key]
        player = self._current_player(emitter_key)

        if not is_active:
            self._release(emitter_key, player)
            return False

        source = emitter.nearest_source(listener_coordinates)
        distance = abs(listener_coordinates[0] - source[0]) + abs(
            listener_coordinates[1] - source[1]
        )
        if distance > emitter.max_distance_tiles:
            self._release(emitter_key, player)
            return False

        channel_options: dict[str, str] = (
            {} if emitter.channel is None else {"channel": emitter.channel}
        )
        offset_needed = emitter.start_offset > 0 and not player.playing()
        was_playing = player.playing()
        position = self.position_resolver(source)
        play_position = self._glider.begin(
            emitter_key, player, position, was_playing
        )
        playing = self.sound_service.play_sound(
            emitter.sound_path,
            player=player,
            position=play_position,
            volume=self.effective_volume(
                distance_tiles=distance,
                max_distance_tiles=emitter.max_distance_tiles,
                base_volume=emitter.base_volume,
                min_volume_at_max_distance=emitter.min_volume_at_max_distance,
                distance_curve_exponent=emitter.distance_curve_exponent,
            ),
            rolloff=emitter.rolloff,
            loop=emitter.loop,
            retrigger_if_same=False,
            **channel_options,
        )
        if playing is not player:
            self.players[emitter_key] = playing
            self._glider.replace_player(emitter_key, playing)
            player = playing
        if offset_needed:
            try:
                setattr(player, "seek", emitter.start_offset)
            except IndexError:
                # Nothing was queued (the sound failed to load), so there
                # is nothing to seek into.
                pass
        return True

    def update_many(
        self,
        *,
        listener_coordinates: Coordinates,
        is_active_by_key: Mapping[str, bool],
    ) -> dict[str, bool]:
        """Update many emitters in one call and return per-emitter activity."""
        return {
            emitter_key: self.update(
                emitter_key,
                listener_coordinates=listener_coordinates,
                is_active=is_active_by_key.get(emitter_key, False),
            )
            for emitter_key in self.emitters.keys()
        }

    def update_at(self, listener_coordinates: Coordinates) -> dict[str, bool]:
        """Update every emitter as active for a listener position."""
        return self.update_many(
            listener_coordinates=listener_coordinates,
            is_active_by_key={key: True for key in self.emitters},
        )

    def add(
        self,
        key: str,
        emitter: ProximityAudioEmitter,
        *,
        player: Optional[Player] = None,
    ) -> None:
        """Register an emitter; a caller-supplied player remains borrowed."""
        if self._released:
            raise RuntimeError("Cannot add emitters to a released controller")
        if key in self.emitters or key in self.players:
            raise ValueError(f"Emitter already registered: {key}")
        owned = player is None
        player = player if player is not None else Player()
        self.emitters[key] = emitter
        self.players[key] = player
        if owned:
            self._owned_players[key] = player

    def remove(self, key: str) -> ProximityAudioEmitter:
        """Stop and remove an emitter and return its configuration."""
        emitter = self.emitters[key]
        player = self._current_player(key)
        self._release(key, player)
        if key in self._owned_players:
            self._release_owned_player(
                self._resolve_player(self._owned_players[key])
            )
            del self._owned_players[key]
        del self.players[key]
        del self.emitters[key]
        return emitter

    def stop_all(self) -> None:
        """Stop every emitter's sound and release its player."""
        if self._released:
            return
        for key in self.players:
            self._release(key, self._current_player(key))

    def release(self) -> None:
        """Stop all emitters and release only players created by this controller."""
        if self._released:
            return
        self.stop_all()
        for key, player in tuple(self._owned_players.items()):
            self._release_owned_player(self._resolve_player(player))
            del self._owned_players[key]
        self._released = True

    def _release_owned_player(self, player: Player) -> None:
        release = getattr(self.sound_service, "release_player", None)
        if callable(release):
            release(player)
        else:
            player.delete()

    def _current_player(self, key: str) -> Player:
        player = self.players[key]
        resolved = self._resolve_player(player)
        if resolved is not player:
            self.players[key] = resolved
            self._glider.replace_player(key, resolved)
        return resolved

    def _release(self, emitter_key: str, player: Player) -> None:
        self._forget(emitter_key)
        player.stop()
        player.remove()

    def _forget(self, emitter_key: str) -> None:
        self._glider.forget(emitter_key)
