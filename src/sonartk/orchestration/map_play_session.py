from __future__ import annotations

from typing import Callable, Iterable, Mapping, Optional

import pyglet

from sonartk.map_builder import Map2d, MapTile
from sonartk.map_builder.map_2d.map_object import Character
from sonartk.orchestration.map_interaction import (
    DEFAULT_INTERACT_KEYS,
    InteractableObject,
    MapInteractionController,
)
from sonartk.orchestration.map_sound_navigation import (
    MapSoundNavigationController,
    TerrainAudioProfile,
)
from sonartk.orchestration.paged_text_state import PagedTextState
from sonartk.orchestration.proximity_audio import (
    ProximityAudioController,
    ProximityAudioEmitter,
)
from sonartk.sound import sound_manager
from sonartk.sound.openal_lite.openal import Player
from sonartk.ui.element.grid import Grid
from sonartk.ui.screen.container_screen import ContainerScreen
from sonartk.ui.window import Window
from sonartk.util import Coordinates, Direction, speech_manager
from sonartk.util.state import State


def describe_tile_name(tile: MapTile) -> str:
    """Speak a tile by its name, with underscores read as spaces."""
    return str(tile.name).replace("_", " ")


DEFAULT_GRID_KEY = "grid"
DEFAULT_ARROW_KEY_REPEAT_SECONDS = 0.25

# Map positions are (x, y, z) with x east, y north and z up. Facing north
# with z up puts north ahead, east to the right, and heights overhead.
MAP_LISTENER_ORIENTATION: tuple[
    tuple[float, float, float], tuple[float, float, float]
] = ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


class MapPlaySession:
    """Everything needed to walk one map: screen, grid, sounds, objects.

    Builds a screen holding a silent coordinate grid over ``map2d``, wires
    it to terrain footsteps and ambient tiles, positional object sounds, and
    examinable objects. The session does not touch the window's state list
    or any music, so the game decides when to ``window.add`` the
    ``screen`` and when to call ``start_audio`` and ``stop_audio``.

    Args:
        window: Window the screen belongs to.
        map2d: The map to play.
        screen_key: State key the game registers the screen under; also the
            state descriptions return to.
        terrain_audio_profiles: Terrain name to footstep, collision and
            ambient configuration. Profiles for terrain the map does not use
            are ignored, so one table serves every map.
        object_emitters: Looping positional sounds by object name.
        interactables: Objects the player can examine.
        on_move_success: Called after each successful step, once object
            sounds are updated, as ``(coordinates, tile)``.
        on_page_change: Called when an object description advances.
        interact_keys: Keys that examine objects.
        interact_reach_tiles: How far away objects can be examined.
        shared_descriptions: Reuse one text state for object descriptions.
        grid_key: Key of the grid inside the screen.
        arrow_key_repeat_interval: Seconds between repeats of a held arrow.
        proximity_glide_seconds: Seconds an object's looping sound, and a
            tile ambient that keeps playing, takes to glide to its new
            position relative to the player after each step, instead of
            jumping. Smooths pops as a source is passed.
        blend_ambient: Play each distinct ambient sound from its nearest
            tile at once, instead of only the nearest ambient tile.
        blocked_side_sounds: Tile name to ``{Direction: sound}``, played
            instead of the tile's usual collision sound when hit while
            travelling that direction.
        locate_keys: Keys that speak the current tile and coordinates.
        describe_tile: Turns a tile into the text spoken for it.
        name_keys: Keys that speak the map's name.
        map_name: The name spoken by ``name_keys``.
        listener_orientation: ``(at, up)`` vectors the listener takes when
            audio starts. The default faces north with z up, so heights
            such as flyovers sound overhead. Pass ``None`` to leave the
            listener as it is.
    """

    def __init__(
        self,
        *,
        window: Window,
        map2d: Map2d,
        character: Character,
        screen_key: str,
        terrain_audio_profiles: Mapping[str, TerrainAudioProfile],
        object_emitters: Optional[Mapping[str, ProximityAudioEmitter]] = None,
        interactables: Iterable[InteractableObject] = (),
        on_move_success: Optional[
            Callable[[Coordinates, MapTile], None]
        ] = None,
        on_page_change: Optional[Callable[[PagedTextState, int], None]] = None,
        interact_keys: tuple[int, ...] = DEFAULT_INTERACT_KEYS,
        interact_reach_tiles: int = 1,
        shared_descriptions: bool = False,
        grid_key: str = DEFAULT_GRID_KEY,
        arrow_key_repeat_interval: float = DEFAULT_ARROW_KEY_REPEAT_SECONDS,
        blend_ambient: bool = False,
        proximity_glide_seconds: float = 0.0,
        blocked_side_sounds: Optional[
            Mapping[str, Mapping[Direction, str]]
        ] = None,
        locate_keys: tuple[int, ...] = (),
        describe_tile: Callable[[MapTile], str] = describe_tile_name,
        name_keys: tuple[int, ...] = (),
        map_name: Optional[str] = None,
        listener_orientation: Optional[
            tuple[tuple[float, float, float], tuple[float, float, float]]
        ] = MAP_LISTENER_ORIENTATION,
    ) -> None:
        self.window = window
        self.listener_orientation = listener_orientation
        self.map2d = map2d
        self.character = character
        self.screen_key = screen_key
        self.on_move_success = on_move_success
        self._before_move_listeners: list[
            Callable[[Coordinates, MapTile], None]
        ] = []
        self._move_listeners: list[Callable[[Coordinates, MapTile], None]] = []
        self._stop_audio_listeners: list[Callable[[], None]] = []
        self._player_providers: list[Callable[[], Iterable[Player]]] = []
        self._release_listeners: list[Callable[[], None]] = []
        self._released = False
        self._owned_states: set[str] = set()
        self.describe_tile = describe_tile
        self.map_name = map_name
        self.screen = ContainerScreen(window)
        self.grid: Grid[MapTile] = Grid(
            self.screen,
            label="",
            height=map2d.height,
            width=map2d.width,
            cells=map2d.tile_map,
            cell_class=MapTile,
            property_name="name",
            speak_coordinates_on_change=False,
            speak_value_on_change=False,
            arrow_key_repeat_interval=arrow_key_repeat_interval,
        )
        if character.coordinates is None:
            raise ValueError(
                "Character must have coordinates before starting a map session."
            )
        self.grid.current_coordinates = character.coordinates

        self._movement_player = Player()
        self._ambient_player = Player()
        self.navigation = (
            MapSoundNavigationController.from_terrain_audio_profiles(
                map2d=map2d,
                character=character,
                terrain_audio_profiles=terrain_audio_profiles,
                ignore_unused_profiles=True,
                blend_ambient=blend_ambient,
                glide_seconds=proximity_glide_seconds,
                blocked_side_sounds=blocked_side_sounds,
                player=self._movement_player,
                ambient_player=self._ambient_player,
                on_move_success=self._handle_move_success,
            )
        )
        self.grid.push_handlers(
            on_navigation=self.navigation.on_navigation,
            on_border=self.navigation.on_border,
        )
        self.screen.add(grid_key, self.grid)

        self.interaction = MapInteractionController(
            window=window,
            grid=self.grid,
            return_state_key=screen_key,
            objects=interactables,
            keys=interact_keys,
            reach_tiles=interact_reach_tiles,
            on_page_change=on_page_change,
            facing=lambda: character.directional_orientation,
            shared_descriptions=shared_descriptions,
        )
        for binding in locate_keys:
            self.grid.key_handler.add_key_press(self.speak_location, binding)
        for binding in name_keys:
            self.grid.key_handler.add_key_press(self.speak_map_name, binding)
        self.objects = ProximityAudioController.from_emitters(
            object_emitters or {},
            position_resolver=self.navigation.position_resolver,
            glide_seconds=proximity_glide_seconds,
        )

    def speak_location(self) -> bool:
        """Speak the tile under the player and its coordinates."""
        x, y = self.grid.current_coordinates
        tile = self.map2d.get_tile((x, y))
        height = self.map2d.elevation_at((x, y))
        spoken = f"{self.describe_tile(tile)}, x {x}, y {y}"
        if height != 0:
            spoken += f", height {height}"
        speech_manager.output(spoken, interrupt=True)
        return True

    def speak_map_name(self) -> bool:
        """Speak the name of the map, when it has one."""
        if self.map_name:
            speech_manager.output(self.map_name, interrupt=True)
        return True

    def start_audio(self) -> None:
        """Place the listener at the player and start nearby sounds."""
        if self._released:
            raise RuntimeError("Cannot start audio on a released session")
        start = self.character.coordinates
        if start is None:
            raise RuntimeError(
                "Cannot start audio for an unregistered character"
            )
        if self.listener_orientation is not None:
            at, up = self.listener_orientation
            sound_manager.listener.at_orientation = at
            sound_manager.listener.up_orientation = up
        sound_manager.listener.position = self.navigation.position_resolver(
            start
        )
        self.navigation.update_ambient_sound(start)
        self.objects.update_at(start)

    def register_players(
        self, provider: Callable[[], Iterable[Player]]
    ) -> None:
        """Include a sound source's players in ``audio_players``.

        ``provider`` is called each time the players are needed, so players
        replaced after audio-device recovery are picked up.
        """
        self._player_providers.append(provider)

    def audio_players(self) -> tuple[Player, ...]:
        """Return the movement, ambient, object and registered players."""
        if self._released:
            return ()
        players = [self.navigation.player]
        players.extend(self.navigation.ambient_players())
        players.extend(self.objects.players.values())
        for provider in self._player_providers:
            players.extend(provider())
        return tuple(players)

    def release(self) -> None:
        """Release owned resources while allowing the final footstep to finish."""
        if self._released:
            return
        self.stop_audio()
        for listener in tuple(self._release_listeners):
            listener()
        self.objects.release()
        for player in (
            self._ambient_player,
            *self.navigation.created_blend_players(),
        ):
            sound_manager.release_player(player)
        self.interaction.release()
        for key in self._owned_states:
            self.window.remove(key)
        self._owned_states.clear()
        self.window.remove(self.screen_key)
        movement = self._movement_player

        def finish_movement(_: float) -> None:
            current = sound_manager.resolve_recovered_player(movement)
            if current.playing():
                return
            pyglet.clock.unschedule(finish_movement)
            sound_manager.release_player(current)

        pyglet.clock.schedule_interval(finish_movement, 0.01)
        self._released = True

    def add_release_listener(self, listener: Callable[[], None]) -> None:
        """Release resources owned by a session attachment, not shared players."""
        self._release_listeners.append(listener)

    def add_owned_state(self, key: str, state: State) -> None:
        """Register a state that is removed when this session is released."""
        self.window.add(key, state)
        self._owned_states.add(key)

    def own_state_key(self, key: str) -> None:
        """Remove an already-registered state when this session is released."""
        self._owned_states.add(key)

    def stop_audio(self) -> None:
        """Silence object and ambient tile sounds without releasing players."""
        if self._released:
            return
        for listener in tuple(self._stop_audio_listeners):
            listener()
        self.objects.stop_all()
        self.navigation.stop_ambient_sound()

    def add_move_listener(
        self,
        listener: Callable[[Coordinates, MapTile], None],
        *,
        before_callback: bool = False,
    ) -> None:
        """Register a movement listener before or after the main callback."""
        if before_callback:
            self._before_move_listeners.insert(0, listener)
        else:
            self._move_listeners.append(listener)

    def remove_move_listener(
        self, listener: Callable[[Coordinates, MapTile], None]
    ) -> None:
        if listener in self._before_move_listeners:
            self._before_move_listeners.remove(listener)
        else:
            self._move_listeners.remove(listener)

    def add_stop_audio_listener(self, listener: Callable[[], None]) -> None:
        """Run a listener whenever this session's audio is stopped."""
        self._stop_audio_listeners.insert(0, listener)

    def remove_stop_audio_listener(self, listener: Callable[[], None]) -> None:
        self._stop_audio_listeners.remove(listener)

    def _handle_move_success(
        self, coordinates: Coordinates, tile: MapTile
    ) -> None:
        self.objects.update_at(coordinates)
        for listener in tuple(self._before_move_listeners):
            listener(coordinates, tile)
        if self.on_move_success is not None:
            self.on_move_success(coordinates, tile)
        for listener in tuple(self._move_listeners):
            listener(coordinates, tile)
