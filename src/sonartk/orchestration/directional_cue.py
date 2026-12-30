"""Looping sounds from the nearest matching tile on each side of the player.

The nearest matching tile north, south, east and west each get their own
looping sound, so a feature such as the ocean is heard from every side it
lies on at once, and keeps sounding from a side when the player is stopped
against it. Each sound sits at its tile so it pans toward it.
"""

from math import sqrt
from typing import Callable, Collection, Mapping

from sonartk.map_builder.map_2d import MapTile
from sonartk.orchestration.map_play_session import MapPlaySession
from sonartk.orchestration.position_glide import PositionGlider, SoundPosition
from sonartk.sound import sound_manager
from sonartk.sound.openal_lite.openal import Player
from sonartk.sound.sound_manager import PlaybackChannel
from sonartk.util import Coordinates

SIDES = ("north", "south", "east", "west")
GLIDE_SECONDS = 0.0


def side_of(dx: int, dy: int) -> str:
    """The side a tile lies on; the longer offset wins, north/south on ties."""
    if abs(dy) >= abs(dx):
        return "north" if dy > 0 else "south"
    return "east" if dx > 0 else "west"


def _screened(
    origin: Coordinates, tile: Coordinates, skip: Collection[Coordinates]
) -> bool:
    """True if a skipped tile lies between origin and tile on a line."""
    step = (
        (tile[0] > origin[0]) - (tile[0] < origin[0]),
        (tile[1] > origin[1]) - (tile[1] < origin[1]),
    )
    x, y = origin[0] + step[0], origin[1] + step[1]
    while (x, y) != tile:
        if (x, y) in skip:
            return True
        x, y = x + step[0], y + step[1]
    return False


def nearest_by_side(
    session: MapPlaySession,
    origin: Coordinates,
    range_tiles: int,
    matches: Callable[[MapTile], bool],
    off_axis_penalty: int = 0,
    skip: Collection[Coordinates] = (),
    include_boundary: bool = False,
) -> dict[str, tuple[Coordinates, int]]:
    """Return the closest matching tile in range on each side.

    Of equally close tiles the one most squarely on that side wins, so a
    sea straight ahead is not heard from a diagonal just because a tile
    off to one side is as near. Each tile a match lies off the straight line
    out from the player adds ``off_axis_penalty`` to its distance, so
    diagonal matches sound farther away than ones straight ahead. Tiles
    in ``skip`` are never matched, and hide what lies straight behind them.
    When requested, the first position outside each map edge is a match.
    """
    map2d = session.map2d
    found: dict[str, tuple[Coordinates, int]] = {}
    skew: dict[str, int] = {}
    for y in range(
        max(0, origin[1] - range_tiles),
        min(map2d.height, origin[1] + range_tiles + 1),
    ):
        for x in range(
            max(0, origin[0] - range_tiles),
            min(map2d.width, origin[0] + range_tiles + 1),
        ):
            distance = abs(x - origin[0]) + abs(y - origin[1])
            if distance == 0 or distance > range_tiles or (x, y) in skip:
                continue
            side = side_of(x - origin[0], y - origin[1])
            across = min(abs(x - origin[0]), abs(y - origin[1]))
            heard_at = distance + off_axis_penalty * across
            if heard_at > range_tiles:
                continue
            if across == 0 and _screened(origin, (x, y), skip):
                continue
            best = found.get(side)
            if best is not None and (heard_at, across) >= (
                best[1],
                skew[side],
            ):
                continue
            if matches(map2d.get_tile((x, y))):
                found[side] = ((x, y), heard_at)
                skew[side] = across
    if include_boundary:
        x, y = origin
        boundaries = {
            "north": ((x, map2d.height), map2d.height - y),
            "south": ((x, -1), y + 1),
            "east": ((map2d.width, y), map2d.width - x),
            "west": ((-1, y), x + 1),
        }
        for side, (coordinates, distance) in boundaries.items():
            if (
                0 < distance <= range_tiles
                and (side not in found or distance < found[side][1])
                and coordinates not in skip
                and not _screened(origin, coordinates, skip)
            ):
                found[side] = (coordinates, distance)
    return found


class SideCue:
    """Plays a looping sound at the nearest matching tile on each side."""

    def __init__(
        self,
        session: MapPlaySession,
        *,
        sound: str,
        range_tiles: int,
        matches: Callable[[MapTile], bool],
        volume_at: Callable[[int], float],
        rolloff: float,
        channel: PlaybackChannel = "sfx",
        glide_seconds: float = GLIDE_SECONDS,
        off_axis_penalty: int = 0,
        pitches: Mapping[str, float] | None = None,
        gains: Mapping[str, float] | None = None,
        skip: Collection[Coordinates] = (),
        include_boundary: bool = False,
        listener_space: Callable[[SoundPosition], SoundPosition] | None = None,
    ) -> None:
        self._session = session
        self._sound = sound
        self._range_tiles = range_tiles
        self._matches = matches
        self._volume_at = volume_at
        self._rolloff = rolloff
        self._channel = channel
        self._off_axis_penalty = off_axis_penalty
        self._pitches = pitches or {}
        self._gains = gains or {}
        self._skip = skip
        self._include_boundary = include_boundary
        self._listener_space = listener_space
        self._players = {side: Player() for side in SIDES}
        if listener_space is None:
            self._glider = PositionGlider(glide_seconds)
        else:
            self._glider = PositionGlider(
                glide_seconds, listener_position=lambda: (0, 0, 0)
            )
        self._heard: set[str] = set()
        self._stopped = False
        self._released = False

    @property
    def players(self) -> tuple[Player, ...]:
        """Return the directional cue players."""
        self._resolve_players()
        return tuple(self._players.values())

    def _resolve_players(self) -> None:
        for side, player in self._players.items():
            resolved = sound_manager.resolve_recovered_player(player)
            if resolved is not player:
                self._players[side] = resolved
                self._glider.replace_player(side, resolved)

    def update(self, origin: Coordinates) -> None:
        if self._stopped:
            # A step that leaves the map stops the cue before this update
            # runs, and updating would start its loops again.
            return
        self._resolve_players()
        nearest = nearest_by_side(
            self._session,
            origin,
            self._range_tiles,
            self._matches,
            self._off_axis_penalty,
            self._skip,
            self._include_boundary,
        )
        # Identical loops from several sides add up in phase, so share the
        # headroom between them instead of letting the sum clip.
        share = 1 / sqrt(len(nearest)) if nearest else 1.0
        origin_position = self._session.navigation.position_resolver(origin)
        for side, player in self._players.items():
            if side not in nearest:
                if side in self._heard:
                    # Starting and stopping a source makes the mixer skip, so
                    # a loop that has begun keeps running, silent, until the
                    # cue stops.
                    self._heard.discard(side)
                    self._glider.forget(side)
                    sound_manager.apply_channel_volume(
                        player, self._channel, 0.0
                    )
                continue
            coordinates, distance = nearest[side]
            if side not in self._heard:
                # It was silent, so it must appear where it belongs rather
                # than glide in from wherever it last was.
                self._heard.add(side)
                self._glider.forget(side)
                was_playing = False
            else:
                was_playing = True
            target = self._session.navigation.position_resolver(coordinates)
            if self._listener_space is not None:
                target = self._listener_space(
                    (
                        target[0] - origin_position[0],
                        target[1] - origin_position[1],
                        target[2] - origin_position[2],
                    )
                )
            position = self._glider.begin(side, player, target, was_playing)
            playing = sound_manager.play_sound(
                self._sound,
                position=position,
                player=player,
                volume=min(
                    1.0,
                    self._volume_at(distance)
                    * share
                    * self._gains.get(side, 1.0),
                ),
                rolloff=self._rolloff,
                pitch=self._pitches.get(side, 1.0),
                loop=True,
                retrigger_if_same=False,
                channel=self._channel,
                source_relative=self._listener_space is not None,
            )
            if playing is not player:
                self._players[side] = playing
                self._glider.replace_player(side, playing)

    def stop(self) -> None:
        if self._stopped:
            return
        self._resolve_players()
        self._stopped = True
        self._heard.clear()
        for side, player in self._players.items():
            self._glider.forget(side)
            player.stop()
            player.remove()
            if self._listener_space is not None:
                player.source_relative = False

    def release(self) -> None:
        """Stop the cue and release its owned players."""
        if self._released:
            return
        self.stop()
        for player in self.players:
            sound_manager.release_player(player)
        self._released = True


def attach_side_cue(session: MapPlaySession, cue: SideCue) -> SideCue:
    """Make the session update ``cue`` as the player moves, and stop it.

    The cue's players are registered with the session.
    """

    def on_move_success(coordinates: Coordinates, tile: MapTile) -> None:
        cue.update(coordinates)

    session.add_move_listener(on_move_success)
    session.add_stop_audio_listener(cue.stop)
    session.register_players(lambda: cue.players)
    session.add_release_listener(cue.release)
    cue.update(session.grid.current_coordinates)
    return cue
