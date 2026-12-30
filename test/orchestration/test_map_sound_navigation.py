from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterator, Optional

import pytest
from pytest_mock import MockerFixture

from sonartk.map_builder.map_2d.map_2d import Map2d
from sonartk.map_builder.map_2d.map_object.character import Character
from sonartk.map_builder.map_2d.map_tile import MapTile
from sonartk.orchestration.map_sound_navigation import (
    AmbientTileSoundConfig,
    TerrainAudioProfile,
)
from sonartk.orchestration.map_sound_navigation import (
    MapSoundNavigationController as _NavigationController,
)
from sonartk.util import Coordinates, Direction


class MapSoundNavigationController(_NavigationController):
    """Supply the fake map's test character when a test passes none."""

    def __init__(self, map2d: Any, **kwargs: Any) -> None:
        if "character" not in kwargs:
            kwargs["character"] = map2d.character
        super().__init__(map2d, **kwargs)


@dataclass
class _FakeCharacter:
    directional_orientation: Direction
    coordinates: Coordinates = (1, 1)


class _FakeMap2D:
    def __init__(self) -> None:
        self.character = _FakeCharacter(directional_orientation=Direction.UP)
        self.change_calls: list[tuple[Coordinates, Coordinates]] = []
        self.width = 3
        self.height = 3
        self._tiles_by_coordinates: dict[Coordinates, MapTile] = {
            (0, 0): MapTile("path", is_passable=True),
            (1, 0): MapTile("path", is_passable=True),
            (2, 0): MapTile("path", is_passable=True),
            (0, 1): MapTile("path", is_passable=True),
            (1, 1): MapTile("path", is_passable=True),
            (2, 1): MapTile("path", is_passable=True),
            (0, 2): MapTile("path", is_passable=True),
            (1, 2): MapTile("path", is_passable=True),
            (2, 2): MapTile("path", is_passable=True),
        }
        self.tile_map = list(self._tiles_by_coordinates.values())
        self.elevations: dict[Coordinates, int] = {}

    def elevation_at(self, coordinates: Coordinates) -> int:
        return self.elevations.get(coordinates, 0)

    def move_character(
        self, character: _FakeCharacter, new_coordinates: Coordinates
    ) -> Optional[_FakeCharacter]:
        self.change_calls.append((character.coordinates, new_coordinates))
        character.coordinates = new_coordinates
        return None

    def get_tile(self, coordinates: Coordinates) -> MapTile:
        return self._tiles_by_coordinates[coordinates]


class _FakeListener:
    def __init__(self) -> None:
        self.position: tuple[int, int, int] = (0, 0, 0)


class _FakeSoundService:
    def __init__(self) -> None:
        self.listener = _FakeListener()
        self.pitches: list[float] = []
        self.play_calls: list[
            tuple[str, tuple[int, int, int], object, float, float, bool]
        ] = []

    def play_sound(
        self,
        sound_file: str,
        position: tuple[int, int, int],
        player: object,
        volume: float = 1.0,
        rolloff: float = 0.01,
        loop: bool = False,
        retrigger_if_same: bool = True,
        pitch: float = 1.0,
    ) -> None:
        self.pitches.append(pitch)
        self.play_calls.append(
            (sound_file, position, player, volume, rolloff, loop)
        )


class _FakeGrid:
    def __init__(
        self,
        current_coordinates: Coordinates,
        next_coordinates: Coordinates,
        next_tile: Optional[MapTile],
    ) -> None:
        self.current_coordinates = current_coordinates
        self._next_coordinates = next_coordinates
        self._next_tile = next_tile

    def get_next_cell(
        self, direction: Direction
    ) -> tuple[Coordinates, Optional[MapTile]]:
        return self._next_coordinates, self._next_tile


def test_on_navigation_moves_and_plays_sound_for_passable_tile() -> None:
    map2d = _FakeMap2D()
    sound_service = _FakeSoundService()
    player = object()
    grid = _FakeGrid(
        current_coordinates=(1, 1),
        next_coordinates=(1, 2),
        next_tile=MapTile("path", is_passable=True),
    )

    controller = MapSoundNavigationController(
        map2d=map2d,  # type: ignore[arg-type]
        sound_map={"path": "step.wav", "wall": "wall.wav"},
        player=player,  # type: ignore[arg-type]
        sound_service=sound_service,  # type: ignore[arg-type]
    )

    is_handled = controller.on_navigation(grid, Direction.DOWN)  # type: ignore[arg-type]

    assert is_handled is False
    assert map2d.character.directional_orientation is Direction.DOWN
    assert map2d.change_calls == [((1, 1), (1, 2))]
    assert sound_service.listener.position == (1, 2, 0)
    assert sound_service.play_calls == [
        ("step.wav", (1, 2, 0), player, 1.0, 0.01, False)
    ]


def test_on_navigation_blocks_and_plays_wall_sound_for_impassable_tile() -> (
    None
):
    map2d = _FakeMap2D()
    sound_service = _FakeSoundService()
    player = object()
    grid = _FakeGrid(
        current_coordinates=(2, 2),
        next_coordinates=(2, 3),
        next_tile=MapTile("wall", is_passable=False),
    )

    controller = MapSoundNavigationController(
        map2d=map2d,  # type: ignore[arg-type]
        sound_map={"path": "step.wav", "wall": "wall.wav"},
        player=player,  # type: ignore[arg-type]
        sound_service=sound_service,  # type: ignore[arg-type]
    )

    is_handled = controller.on_navigation(grid, Direction.RIGHT)  # type: ignore[arg-type]

    assert is_handled is True
    assert map2d.change_calls == []
    assert sound_service.play_calls == [
        ("wall.wav", (2, 3, 0), player, 1.0, 0.01, False)
    ]


def test_blocked_tile_plays_its_own_sound_when_mapped() -> None:
    sound_service = _FakeSoundService()
    player = object()
    grid = _FakeGrid(
        current_coordinates=(2, 2),
        next_coordinates=(2, 3),
        next_tile=MapTile("boat", is_passable=False),
    )
    controller = MapSoundNavigationController(
        map2d=_FakeMap2D(),  # type: ignore[arg-type]
        sound_map={"path": "step.wav", "wall": "wall.wav", "boat": "bonk.wav"},
        player=player,  # type: ignore[arg-type]
        sound_service=sound_service,  # type: ignore[arg-type]
    )

    assert controller.on_navigation(grid, Direction.RIGHT) is True  # type: ignore[arg-type]

    assert sound_service.play_calls == [
        ("bonk.wav", (2, 3, 0), player, 1.0, 0.01, False)
    ]


def test_blocked_tile_without_own_sound_uses_the_wall_sound() -> None:
    sound_service = _FakeSoundService()
    player = object()
    grid = _FakeGrid(
        current_coordinates=(2, 2),
        next_coordinates=(2, 3),
        next_tile=MapTile("rock", is_passable=False),
    )
    controller = MapSoundNavigationController(
        map2d=_FakeMap2D(),  # type: ignore[arg-type]
        sound_map={"path": "step.wav", "wall": "wall.wav"},
        player=player,  # type: ignore[arg-type]
        sound_service=sound_service,  # type: ignore[arg-type]
    )

    controller.on_navigation(grid, Direction.RIGHT)  # type: ignore[arg-type]

    assert sound_service.play_calls[0][0] == "wall.wav"


def test_on_navigation_handles_none_tile_as_border() -> None:
    map2d = _FakeMap2D()
    sound_service = _FakeSoundService()
    player = object()
    grid = _FakeGrid(
        current_coordinates=(0, 0),
        next_coordinates=(0, 0),
        next_tile=None,
    )

    controller = MapSoundNavigationController(
        map2d=map2d,  # type: ignore[arg-type]
        sound_map={"path": "step.wav", "wall": "wall.wav"},
        player=player,  # type: ignore[arg-type]
        sound_service=sound_service,  # type: ignore[arg-type]
    )

    is_handled = controller.on_navigation(grid, Direction.LEFT)  # type: ignore[arg-type]

    assert is_handled is True
    assert map2d.change_calls == []
    assert sound_service.play_calls == []


def test_the_player_turns_to_face_a_border_and_a_wall() -> None:
    for blocked_tile in (MapTile("wall", is_passable=False), None):
        map2d = _FakeMap2D()
        grid = _FakeGrid(
            current_coordinates=(4, 4),
            next_coordinates=(4, 5),
            next_tile=blocked_tile,
        )
        controller = MapSoundNavigationController(
            map2d=map2d,  # type: ignore[arg-type]
            sound_map={"wall": "wall.wav"},
            player=object(),  # type: ignore[arg-type]
            sound_service=_FakeSoundService(),  # type: ignore[arg-type]
        )

        controller.on_navigation(grid, Direction.RIGHT)  # type: ignore[arg-type]
        assert map2d.character.directional_orientation is Direction.RIGHT

        map2d.character.directional_orientation = Direction.UP
        controller.on_border(grid, Direction.LEFT)  # type: ignore[arg-type]
        assert map2d.character.directional_orientation is Direction.LEFT


def test_on_border_raises_when_wall_sound_is_missing() -> None:
    map2d = _FakeMap2D()
    sound_service = _FakeSoundService()
    player = object()
    grid = _FakeGrid(
        current_coordinates=(4, 4),
        next_coordinates=(4, 5),
        next_tile=MapTile("wall", is_passable=False),
    )

    controller = MapSoundNavigationController(
        map2d=map2d,  # type: ignore[arg-type]
        sound_map={"path": "step.wav"},
        player=player,  # type: ignore[arg-type]
        sound_service=sound_service,  # type: ignore[arg-type]
    )

    with pytest.raises(KeyError):
        controller.on_border(grid, Direction.DOWN)  # type: ignore[arg-type]

    assert sound_service.play_calls == []


def test_on_navigation_raises_when_tile_sound_is_missing() -> None:
    map2d = _FakeMap2D()
    sound_service = _FakeSoundService()
    player = object()
    grid = _FakeGrid(
        current_coordinates=(1, 1),
        next_coordinates=(2, 1),
        next_tile=MapTile("path", is_passable=True),
    )

    controller = MapSoundNavigationController(
        map2d=map2d,  # type: ignore[arg-type]
        sound_map={"wall": "wall.wav"},
        player=player,  # type: ignore[arg-type]
        sound_service=sound_service,  # type: ignore[arg-type]
    )

    with pytest.raises(KeyError):
        controller.on_navigation(grid, Direction.RIGHT)  # type: ignore[arg-type]


def test_custom_position_resolver_is_used_for_sound_position() -> None:
    map2d = _FakeMap2D()
    sound_service = _FakeSoundService()
    player = object()
    grid = _FakeGrid(
        current_coordinates=(1, 1),
        next_coordinates=(2, 1),
        next_tile=MapTile("path", is_passable=True),
    )

    controller = MapSoundNavigationController(
        map2d=map2d,  # type: ignore[arg-type]
        sound_map={"path": "step.wav", "wall": "wall.wav"},
        player=player,  # type: ignore[arg-type]
        sound_service=sound_service,  # type: ignore[arg-type]
        position_resolver=lambda c: (c[0] * 10, c[1] * 10, -1),
    )

    controller.on_navigation(grid, Direction.RIGHT)  # type: ignore[arg-type]

    assert sound_service.listener.position == (20, 10, -1)
    assert sound_service.play_calls == [
        ("step.wav", (20, 10, -1), player, 1.0, 0.01, False)
    ]


def test_on_navigation_invokes_success_callback_for_passable_move() -> None:
    map2d = _FakeMap2D()
    sound_service = _FakeSoundService()
    player = object()
    grid = _FakeGrid(
        current_coordinates=(1, 1),
        next_coordinates=(2, 1),
        next_tile=MapTile("path", is_passable=True),
    )
    success_calls: list[tuple[Coordinates, MapTile]] = []

    controller = MapSoundNavigationController(
        map2d=map2d,  # type: ignore[arg-type]
        sound_map={"path": "step.wav", "wall": "wall.wav"},
        player=player,  # type: ignore[arg-type]
        sound_service=sound_service,  # type: ignore[arg-type]
        on_move_success=lambda c, t: success_calls.append((c, t)),
    )

    is_handled = controller.on_navigation(grid, Direction.RIGHT)  # type: ignore[arg-type]

    assert is_handled is False
    assert len(success_calls) == 1
    assert success_calls[0][0] == (2, 1)
    assert success_calls[0][1].name == "path"


def test_on_navigation_invokes_blocked_callback_for_blocked_or_border() -> (
    None
):
    map2d = _FakeMap2D()
    sound_service = _FakeSoundService()
    player = object()
    blocked_calls: list[Direction] = []

    blocked_grid = _FakeGrid(
        current_coordinates=(1, 1),
        next_coordinates=(1, 2),
        next_tile=MapTile("wall", is_passable=False),
    )
    border_grid = _FakeGrid(
        current_coordinates=(0, 0),
        next_coordinates=(0, 0),
        next_tile=None,
    )

    controller = MapSoundNavigationController(
        map2d=map2d,  # type: ignore[arg-type]
        sound_map={"path": "step.wav", "wall": "wall.wav"},
        player=player,  # type: ignore[arg-type]
        sound_service=sound_service,  # type: ignore[arg-type]
        on_move_blocked=lambda d: blocked_calls.append(d),
    )

    assert controller.on_navigation(blocked_grid, Direction.UP) is True  # type: ignore[arg-type]
    assert controller.on_navigation(border_grid, Direction.LEFT) is True  # type: ignore[arg-type]
    assert blocked_calls == [Direction.UP, Direction.LEFT]


def test_update_ambient_sound_plays_nearest_configured_tile() -> None:
    map2d = _FakeMap2D()
    map2d.character.coordinates = (1, 1)
    map2d._tiles_by_coordinates[(0, 1)] = MapTile("river", is_passable=False)
    map2d._tiles_by_coordinates[(2, 2)] = MapTile("river", is_passable=False)
    sound_service = _FakeSoundService()
    movement_player = object()
    ambient_player = object()

    controller = MapSoundNavigationController(
        map2d=map2d,  # type: ignore[arg-type]
        sound_map={"path": "step.wav", "wall": "wall.wav"},
        player=movement_player,  # type: ignore[arg-type]
        sound_service=sound_service,  # type: ignore[arg-type]
        ambient_sound_map={
            "river": AmbientTileSoundConfig(
                sound_file="river_loop.wav",
                max_distance_tiles=2,
                volume=0.6,
                rolloff=0.4,
                loop=True,
                min_volume_at_max_distance=1.0,
            )
        },
        ambient_player=ambient_player,  # type: ignore[arg-type]
    )

    is_active = controller.update_ambient_sound()

    assert is_active is True
    assert sound_service.play_calls == [
        ("river_loop.wav", (0, 1, 0), ambient_player, 0.6, 0.4, True)
    ]


def test_update_ambient_sound_stops_player_when_no_emitter_in_range() -> None:
    map2d = _FakeMap2D()
    map2d.character.coordinates = (1, 1)
    map2d._tiles_by_coordinates[(0, 0)] = MapTile("river", is_passable=False)
    sound_service = _FakeSoundService()
    movement_player = object()
    ambient_player = _FakeAmbientPlayer()

    controller = MapSoundNavigationController(
        map2d=map2d,  # type: ignore[arg-type]
        sound_map={"path": "step.wav", "wall": "wall.wav"},
        player=movement_player,  # type: ignore[arg-type]
        sound_service=sound_service,  # type: ignore[arg-type]
        ambient_sound_map={
            "river": AmbientTileSoundConfig(
                sound_file="river_loop.wav",
                max_distance_tiles=0,
            )
        },
        ambient_player=ambient_player,  # type: ignore[arg-type]
    )

    is_active = controller.update_ambient_sound()

    assert is_active is False
    assert ambient_player.stop_calls == 1
    assert ambient_player.remove_calls == 1
    assert sound_service.play_calls == []


def test_on_navigation_updates_ambient_after_successful_move() -> None:
    map2d = _FakeMap2D()
    map2d.character.coordinates = (1, 1)
    map2d._tiles_by_coordinates[(2, 1)] = MapTile("path", is_passable=True)
    map2d._tiles_by_coordinates[(2, 2)] = MapTile("river", is_passable=False)
    sound_service = _FakeSoundService()
    movement_player = object()
    ambient_player = object()
    grid = _FakeGrid(
        current_coordinates=(1, 1),
        next_coordinates=(2, 1),
        next_tile=MapTile("path", is_passable=True),
    )

    controller = MapSoundNavigationController(
        map2d=map2d,  # type: ignore[arg-type]
        sound_map={"path": "step.wav", "wall": "wall.wav"},
        player=movement_player,  # type: ignore[arg-type]
        sound_service=sound_service,  # type: ignore[arg-type]
        ambient_sound_map={
            "river": AmbientTileSoundConfig(
                sound_file="river_loop.wav",
                min_volume_at_max_distance=1.0,
            )
        },
        ambient_player=ambient_player,  # type: ignore[arg-type]
    )

    controller.on_navigation(grid, Direction.RIGHT)  # type: ignore[arg-type]

    assert sound_service.play_calls == [
        ("step.wav", (2, 1, 0), movement_player, 1.0, 0.01, False),
        ("river_loop.wav", (2, 2, 0), ambient_player, 1.0, 0.3, True),
    ]


def test_init_rejects_negative_ambient_distance() -> None:
    map2d = _FakeMap2D()
    sound_service = _FakeSoundService()
    movement_player = object()
    ambient_player = object()

    try:
        MapSoundNavigationController(
            map2d=map2d,  # type: ignore[arg-type]
            sound_map={"path": "step.wav", "wall": "wall.wav"},
            player=movement_player,  # type: ignore[arg-type]
            sound_service=sound_service,  # type: ignore[arg-type]
            ambient_sound_map={
                "river": AmbientTileSoundConfig(
                    sound_file="river_loop.wav",
                    max_distance_tiles=-1,
                )
            },
            ambient_player=ambient_player,  # type: ignore[arg-type]
        )
    except ValueError as exc:
        assert "max_distance_tiles >= 0" in str(exc)
    else:
        raise AssertionError("Expected ValueError for negative distance")


def test_init_rejects_invalid_ambient_min_volume() -> None:
    map2d = _FakeMap2D()
    sound_service = _FakeSoundService()
    movement_player = object()
    ambient_player = object()

    try:
        MapSoundNavigationController(
            map2d=map2d,  # type: ignore[arg-type]
            sound_map={"path": "step.wav", "wall": "wall.wav"},
            player=movement_player,  # type: ignore[arg-type]
            sound_service=sound_service,  # type: ignore[arg-type]
            ambient_sound_map={
                "river": AmbientTileSoundConfig(
                    sound_file="river_loop.wav",
                    min_volume_at_max_distance=1.2,
                )
            },
            ambient_player=ambient_player,  # type: ignore[arg-type]
        )
    except ValueError as exc:
        assert "min_volume_at_max_distance" in str(exc)
    else:
        raise AssertionError("Expected ValueError for invalid min volume")


def test_ambient_volume_scales_by_distance() -> None:
    map2d = _FakeMap2D()
    map2d._tiles_by_coordinates[(2, 2)] = MapTile("river", is_passable=False)
    sound_service = _FakeSoundService()
    movement_player = object()
    ambient_player = object()

    controller = MapSoundNavigationController(
        map2d=map2d,  # type: ignore[arg-type]
        sound_map={"path": "step.wav", "wall": "wall.wav"},
        player=movement_player,  # type: ignore[arg-type]
        sound_service=sound_service,  # type: ignore[arg-type]
        ambient_sound_map={
            "river": AmbientTileSoundConfig(
                sound_file="river_loop.wav",
                max_distance_tiles=4,
                volume=1.0,
                min_volume_at_max_distance=0.05,
                distance_curve_exponent=3.0,
            )
        },
        ambient_player=ambient_player,  # type: ignore[arg-type]
    )

    assert controller.update_ambient_sound((2, 1)) is True
    near_volume = sound_service.play_calls[-1][3]

    assert controller.update_ambient_sound((0, 0)) is True
    far_volume = sound_service.play_calls[-1][3]

    assert near_volume > far_volume
    assert far_volume < 0.2


def test_build_audio_maps_from_profiles_returns_movement_and_ambient() -> None:
    profiles = {
        "path": TerrainAudioProfile(movement_sound_file="step.wav"),
        "river": TerrainAudioProfile(
            is_passable=False,
            movement_sound_file="wall.wav",
            ambient_sound=AmbientTileSoundConfig(sound_file="river.wav"),
        ),
    }

    sound_map, ambient_map = (
        MapSoundNavigationController.build_audio_maps_from_profiles(profiles)
    )

    assert sound_map == {"path": "step.wav", "river": "wall.wav"}
    assert ambient_map["river"].sound_file == "river.wav"


def test_build_tile_reference_from_profiles_uses_passability() -> None:
    profiles = {
        "path": TerrainAudioProfile(is_passable=True),
        "river": TerrainAudioProfile(is_passable=False),
    }

    tile_reference = (
        MapSoundNavigationController.build_tile_reference_from_profiles(
            {"0": "path", "2": "river"},
            profiles,
        )
    )

    assert tile_reference["0"].is_passable is True
    assert tile_reference["2"].is_passable is False


def test_from_profiles_rejects_unused_ambient_profile_by_default() -> None:
    profiles = _shared_profiles()
    map2d = _FakeMap2D()
    with pytest.raises(ValueError, match="not present in map"):
        MapSoundNavigationController.from_terrain_audio_profiles(
            map2d=map2d,  # type: ignore[arg-type]
            character=map2d.character,  # type: ignore[arg-type]
            terrain_audio_profiles=profiles,
            player=object(),  # type: ignore[arg-type]
            sound_service=_FakeSoundService(),  # type: ignore[arg-type]
        )


def test_from_profiles_can_ignore_unused_profiles() -> None:
    map2d = _FakeMap2D()
    controller = MapSoundNavigationController.from_terrain_audio_profiles(
        map2d=map2d,  # type: ignore[arg-type]
        character=map2d.character,  # type: ignore[arg-type]
        terrain_audio_profiles=_shared_profiles(),
        player=object(),  # type: ignore[arg-type]
        sound_service=_FakeSoundService(),  # type: ignore[arg-type]
        ignore_unused_profiles=True,
    )

    assert set(controller.sound_map) == {"path", "wall"}
    assert controller.ambient_sound_map == {}


def _shared_profiles() -> dict[str, TerrainAudioProfile]:
    return {
        "path": TerrainAudioProfile(movement_sound_file="step.wav"),
        "wall": TerrainAudioProfile(
            movement_sound_file="wall.wav", is_passable=False
        ),
        "river": TerrainAudioProfile(
            movement_sound_file="splash.wav",
            ambient_sound=AmbientTileSoundConfig(sound_file="river.wav"),
        ),
    }


def test_validate_sound_map_for_map_rejects_missing_passable_tile_sound() -> (
    None
):
    map2d = _FakeMap2D()
    sound_service = _FakeSoundService()

    controller = MapSoundNavigationController(
        map2d=map2d,  # type: ignore[arg-type]
        sound_map={"wall": "wall.wav"},
        player=object(),  # type: ignore[arg-type]
        sound_service=sound_service,  # type: ignore[arg-type]
    )

    try:
        controller.validate_sound_map_for_map()
    except ValueError as exc:
        assert "Missing movement sounds for passable tiles" in str(exc)
    else:
        raise AssertionError("Expected ValueError for missing passable sound")


def test_validate_sound_map_for_map_rejects_missing_blocked_sound() -> None:
    map2d = _FakeMap2D()
    sound_service = _FakeSoundService()

    controller = MapSoundNavigationController(
        map2d=map2d,  # type: ignore[arg-type]
        sound_map={"path": "step.wav"},
        player=object(),  # type: ignore[arg-type]
        sound_service=sound_service,  # type: ignore[arg-type]
    )

    try:
        controller.validate_sound_map_for_map()
    except ValueError as exc:
        assert "Missing required blocked collision sound mapping" in str(exc)
    else:
        raise AssertionError("Expected ValueError for missing wall sound")


def test_validate_sound_map_for_map_supports_custom_blocked_sound_key() -> (
    None
):
    map2d = _FakeMap2D()
    sound_service = _FakeSoundService()

    controller = MapSoundNavigationController(
        map2d=map2d,  # type: ignore[arg-type]
        sound_map={"path": "step.wav", "blocked": "bump.wav"},
        player=object(),  # type: ignore[arg-type]
        sound_service=sound_service,  # type: ignore[arg-type]
        blocked_tile_sound_name="blocked",
    )

    controller.validate_sound_map_for_map()


class _FakeAmbientPlayer:
    def __init__(self) -> None:
        self.stop_calls = 0
        self.remove_calls = 0

    def stop(self) -> None:
        self.stop_calls += 1

    def remove(self) -> None:
        self.remove_calls += 1


class _ChannelRecordingSoundService(_FakeSoundService):
    def __init__(self) -> None:
        super().__init__()
        self.channels: list[Optional[str]] = []

    def play_sound(  # type: ignore[override]
        self,
        sound_file: str,
        position: tuple[int, int, int],
        player: object,
        volume: float = 1.0,
        rolloff: float = 0.01,
        loop: bool = False,
        retrigger_if_same: bool = True,
        channel: Optional[str] = None,
    ) -> None:
        self.channels.append(channel)
        super().play_sound(
            sound_file,
            position,
            player,
            volume,
            rolloff,
            loop,
            retrigger_if_same,
        )


def _river_controller(
    map2d: _FakeMap2D,
    sound_service: _FakeSoundService,
    channel: Optional[str] = None,
) -> MapSoundNavigationController:
    return MapSoundNavigationController(
        map2d=map2d,  # type: ignore[arg-type]
        sound_map={"path": "step.wav", "wall": "wall.wav"},
        player=object(),  # type: ignore[arg-type]
        sound_service=sound_service,  # type: ignore[arg-type]
        ambient_sound_map={
            "river": AmbientTileSoundConfig(
                sound_file="river_loop.wav",
                max_distance_tiles=5,
                channel=channel,
            )
        },
        ambient_player=_FakeAmbientPlayer(),  # type: ignore[arg-type]
    )


def test_ambient_sound_uses_configured_channel() -> None:
    map2d = _FakeMap2D()
    map2d._tiles_by_coordinates[(0, 1)] = MapTile("river", is_passable=False)
    sound_service = _ChannelRecordingSoundService()

    controller = _river_controller(map2d, sound_service, channel="ambience")
    controller.update_ambient_sound()

    assert sound_service.channels == ["ambience"]


def test_ambient_sound_omits_channel_when_not_configured() -> None:
    map2d = _FakeMap2D()
    map2d._tiles_by_coordinates[(0, 1)] = MapTile("river", is_passable=False)
    sound_service = _ChannelRecordingSoundService()

    controller = _river_controller(map2d, sound_service)
    controller.update_ambient_sound()

    assert sound_service.channels == [None]


def test_ambient_emitters_are_scanned_once_until_tiles_change() -> None:
    map2d = _FakeMap2D()
    map2d._tiles_by_coordinates[(0, 1)] = MapTile("river", is_passable=False)
    controller = _river_controller(map2d, _FakeSoundService())
    reads = 0
    original_get_tile = map2d.get_tile

    def counting_get_tile(coordinates: Coordinates) -> MapTile:
        nonlocal reads
        reads += 1
        return original_get_tile(coordinates)

    map2d.get_tile = counting_get_tile  # type: ignore[method-assign]

    controller.update_ambient_sound()
    first_scan_reads = reads
    controller.update_ambient_sound((2, 2))
    controller.update_ambient_sound((0, 0))

    assert first_scan_reads == 9
    assert reads == first_scan_reads


def test_ambient_emitters_rescan_when_map_reports_tile_change() -> None:
    map2d = _FakeMap2D()
    map2d.tile_revision = 0  # type: ignore[attr-defined]
    sound_service = _FakeSoundService()
    controller = _river_controller(map2d, sound_service)

    assert controller.update_ambient_sound() is False

    map2d._tiles_by_coordinates[(2, 2)] = MapTile("river", is_passable=False)
    assert controller.update_ambient_sound() is False

    map2d.tile_revision = 1  # type: ignore[attr-defined]
    assert controller.update_ambient_sound() is True
    assert sound_service.play_calls[0][1] == (2, 2, 0)


def test_refresh_ambient_emitters_picks_up_unreported_changes() -> None:
    map2d = _FakeMap2D()
    sound_service = _FakeSoundService()
    controller = _river_controller(map2d, sound_service)
    assert controller.update_ambient_sound() is False

    map2d._tiles_by_coordinates[(1, 2)] = MapTile("river", is_passable=False)
    controller.refresh_ambient_emitters()

    assert controller.update_ambient_sound() is True


def test_refresh_with_no_ambient_config_caches_no_emitters() -> None:
    map2d = _FakeMap2D()
    controller = MapSoundNavigationController(
        map2d=map2d,  # type: ignore[arg-type]
        sound_map={"path": "step.wav", "wall": "wall.wav"},
        player=object(),  # type: ignore[arg-type]
        sound_service=_FakeSoundService(),  # type: ignore[arg-type]
    )
    reads = 0
    original_get_tile = map2d.get_tile

    def counting_get_tile(coordinates: Coordinates) -> MapTile:
        nonlocal reads
        reads += 1
        return original_get_tile(coordinates)

    map2d.get_tile = counting_get_tile  # type: ignore[method-assign]

    controller.refresh_ambient_emitters()

    assert reads == 0
    assert controller._find_nearest_ambient_emitter((0, 0)) is None


def test_real_map_set_tile_triggers_emitter_rescan() -> None:
    character = Character("hero", (0, 0), Direction.UP)
    map2d = Map2d("coast")
    map2d.register_character(character)
    sand = MapTile("path")
    for _ in range(3):
        map2d.add_row([sand] * 3)
    sound_service = _FakeSoundService()
    controller = MapSoundNavigationController(
        map2d=map2d,
        character=character,
        sound_map={"path": "step.wav", "wall": "wall.wav"},
        player=object(),  # type: ignore[arg-type]
        sound_service=sound_service,  # type: ignore[arg-type]
        ambient_sound_map={
            "river": AmbientTileSoundConfig(
                sound_file="river_loop.wav", max_distance_tiles=5
            )
        },
        ambient_player=_FakeAmbientPlayer(),  # type: ignore[arg-type]
    )
    assert controller.update_ambient_sound() is False

    map2d.set_tile((2, 2), MapTile("river", is_passable=False))

    assert controller.update_ambient_sound() is True
    assert sound_service.play_calls[0][1] == (2, 2, 0)


def test_ambient_tie_break_prefers_first_tile_in_scan_order() -> None:
    map2d = _FakeMap2D()
    map2d.character.coordinates = (1, 1)
    map2d._tiles_by_coordinates[(1, 0)] = MapTile("river", is_passable=False)
    map2d._tiles_by_coordinates[(1, 2)] = MapTile("river", is_passable=False)
    sound_service = _FakeSoundService()
    controller = _river_controller(map2d, sound_service)

    controller.update_ambient_sound()

    assert sound_service.play_calls[0][1] == (1, 0, 0)


def _blend_controller(
    mocker: MockerFixture,
) -> tuple[
    MapSoundNavigationController,
    _FakeMap2D,
    _FakeSoundService,
    _FakeAmbientPlayer,
    _FakeAmbientPlayer,
]:
    map2d = _FakeMap2D()
    map2d.character.coordinates = (1, 1)
    map2d._tiles_by_coordinates[(0, 1)] = MapTile("river", is_passable=False)
    map2d._tiles_by_coordinates[(2, 1)] = MapTile("river", is_passable=False)
    map2d._tiles_by_coordinates[(1, 2)] = MapTile("wind", is_passable=False)
    sound_service = _FakeSoundService()
    first = _FakeAmbientPlayer()
    second = _FakeAmbientPlayer()
    mocker.patch(
        "sonartk.orchestration.map_sound_navigation.Player",
        return_value=second,
    )
    controller = MapSoundNavigationController(
        map2d=map2d,  # type: ignore[arg-type]
        sound_map={"path": "step.wav", "wall": "wall.wav"},
        player=object(),  # type: ignore[arg-type]
        sound_service=sound_service,  # type: ignore[arg-type]
        ambient_sound_map={
            "river": AmbientTileSoundConfig(
                "river.wav", max_distance_tiles=3, volume=0.5
            ),
            "wind": AmbientTileSoundConfig(
                "wind.wav", max_distance_tiles=3, volume=0.5
            ),
        },
        ambient_player=first,  # type: ignore[arg-type]
        blend_ambient=True,
    )
    return controller, map2d, sound_service, first, second


def test_blended_ambient_plays_each_sound_from_its_nearest_tile(
    mocker: MockerFixture,
) -> None:
    controller, _, sound_service, first, second = _blend_controller(mocker)

    assert controller.update_ambient_sound() is True

    played = {call[0]: call for call in sound_service.play_calls}
    assert set(played) == {"river.wav", "wind.wav"}
    assert played["river.wav"][2] is first
    assert played["wind.wav"][2] is second
    assert played["river.wav"][1] == (0, 1, 0)
    assert played["wind.wav"][1] == (1, 2, 0)


def test_blended_ambient_releases_sounds_that_fall_out_of_range(
    mocker: MockerFixture,
) -> None:
    controller, map2d, sound_service, first, second = _blend_controller(mocker)
    controller.update_ambient_sound()
    map2d._tiles_by_coordinates[(1, 2)] = MapTile("path")
    controller.ambient_sound_map["wind"] = AmbientTileSoundConfig(
        "wind.wav", max_distance_tiles=0
    )
    controller.refresh_ambient_emitters()
    sound_service.play_calls.clear()

    assert controller.update_ambient_sound() is True

    assert [call[0] for call in sound_service.play_calls] == ["river.wav"]
    assert second.stop_calls == 1 and second.remove_calls == 1
    assert first.stop_calls == 0


def test_blended_ambient_reports_silence_when_nothing_is_in_range(
    mocker: MockerFixture,
) -> None:
    controller, _, sound_service, _, _ = _blend_controller(mocker)
    assert controller.update_ambient_sound((1, 1)) is True
    sound_service.play_calls.clear()
    assert controller.update_ambient_sound((50, 50)) is False
    assert sound_service.play_calls == []


def test_stop_ambient_sound_stops_blended_and_primary_players(
    mocker: MockerFixture,
) -> None:
    controller, _, _, first, second = _blend_controller(mocker)
    controller.update_ambient_sound()

    controller.stop_ambient_sound()

    assert first.stop_calls >= 1 and second.stop_calls >= 1
    assert first.remove_calls >= 1 and second.remove_calls >= 1


def test_stop_ambient_sound_without_a_player_is_safe() -> None:
    controller = MapSoundNavigationController(
        map2d=_FakeMap2D(),  # type: ignore[arg-type]
        sound_map={},
        player=object(),  # type: ignore[arg-type]
    )
    controller.stop_ambient_sound()


def test_from_terrain_profiles_passes_blend_ambient_through() -> None:
    map2d = _FakeMap2D()
    controller = MapSoundNavigationController.from_terrain_audio_profiles(
        map2d=map2d,  # type: ignore[arg-type]
        character=map2d.character,  # type: ignore[arg-type]
        terrain_audio_profiles={
            "path": TerrainAudioProfile(movement_sound_file="s.wav"),
            "wall": TerrainAudioProfile(
                is_passable=False, movement_sound_file="w.wav"
            ),
        },
        player=object(),  # type: ignore[arg-type]
        validate_sound_map=False,
        blend_ambient=True,
    )
    assert controller.blend_ambient is True


def test_on_navigation_batches_listener_and_footstep_updates() -> None:
    events: list[str] = []

    class _BatchingService(_FakeSoundService):
        @contextmanager
        def batch_updates(self) -> Iterator[None]:
            events.append("begin")
            try:
                yield
            finally:
                events.append("end")

        def play_sound(self, *args: Any, **kwargs: Any) -> None:
            events.append("play")
            super().play_sound(*args, **kwargs)

    grid = _FakeGrid(
        current_coordinates=(1, 1),
        next_coordinates=(1, 2),
        next_tile=MapTile("path", is_passable=True),
    )
    controller = MapSoundNavigationController(
        map2d=_FakeMap2D(),  # type: ignore[arg-type]
        sound_map={"path": "step.wav"},
        player=object(),  # type: ignore[arg-type]
        sound_service=_BatchingService(),  # type: ignore[arg-type]
        on_move_success=lambda *_: events.append("success"),
    )

    controller.on_navigation(grid, Direction.UP)  # type: ignore[arg-type]

    assert events == ["begin", "play", "success", "end"]


class _GlideAmbientPlayer(_FakeAmbientPlayer):
    def __init__(self) -> None:
        super().__init__()
        self.is_playing = False
        self.position: tuple[float, float, float] = (0, 0, 0)

    def playing(self) -> bool:
        return self.is_playing


def _glide_ambient_controller(
    mocker: Any, *, blend: bool = False
) -> tuple[
    MapSoundNavigationController, _GlideAmbientPlayer, _FakeSoundService
]:
    mocker.patch("pyglet.clock.schedule_interval")
    mocker.patch("pyglet.clock.unschedule")
    map2d = _FakeMap2D()
    map2d._tiles_by_coordinates[(0, 2)] = MapTile("river", is_passable=False)
    sound_service = _FakeSoundService()
    ambient_player = _GlideAmbientPlayer()
    controller = MapSoundNavigationController(
        map2d=map2d,  # type: ignore[arg-type]
        sound_map={"path": "step.wav", "wall": "wall.wav"},
        player=object(),  # type: ignore[arg-type]
        sound_service=sound_service,  # type: ignore[arg-type]
        ambient_sound_map={
            "river": AmbientTileSoundConfig(
                sound_file="river_loop.wav", max_distance_tiles=20
            )
        },
        ambient_player=ambient_player,  # type: ignore[arg-type]
        blend_ambient=blend,
        glide_seconds=0.1,
    )
    controller._glider.listener_position = lambda: (0, 0, 0)
    return controller, ambient_player, sound_service


def test_a_playing_ambient_starts_where_it_was_heard(mocker: Any) -> None:
    controller, player, sound_service = _glide_ambient_controller(mocker)
    controller.update_ambient_sound((0, 0))
    player.is_playing = True
    controller._glider.listener_position = lambda: (0, 1, 0)

    controller.update_ambient_sound((0, 1))

    assert sound_service.play_calls[-1][1] == (0, 3, 0)
    assert controller._glider.active


def test_a_blended_ambient_glides_too(mocker: Any) -> None:
    controller, _, sound_service = _glide_ambient_controller(
        mocker, blend=True
    )
    controller.update_ambient_sound((0, 0))
    controller._blend_players["river_loop.wav"].is_playing = True  # type: ignore[attr-defined]
    controller._glider.listener_position = lambda: (0, 1, 0)

    controller.update_ambient_sound((0, 1))

    assert sound_service.play_calls[-1][1] == (0, 3, 0)


def test_stopping_the_ambient_ends_its_glide(mocker: Any) -> None:
    controller, player, _ = _glide_ambient_controller(mocker)
    controller.update_ambient_sound((0, 0))
    player.is_playing = True
    controller._glider.listener_position = lambda: (0, 1, 0)
    controller.update_ambient_sound((0, 1))

    controller.stop_ambient_sound()

    assert not controller._glider.active


def test_out_of_range_ambient_ends_its_glide(mocker: Any) -> None:
    controller, player, _ = _glide_ambient_controller(mocker)
    controller.update_ambient_sound((0, 0))
    player.is_playing = True
    controller._glider.listener_position = lambda: (0, 1, 0)
    controller.update_ambient_sound((0, 1))

    controller.update_ambient_sound((90, 90))

    assert not controller._glider.active


def test_blended_ambient_leaving_range_ends_its_glide(mocker: Any) -> None:
    controller, _, _ = _glide_ambient_controller(mocker, blend=True)
    controller.update_ambient_sound((0, 0))
    controller._blend_players["river_loop.wav"].is_playing = True  # type: ignore[attr-defined]
    controller._glider.listener_position = lambda: (0, 1, 0)
    controller.update_ambient_sound((0, 1))

    controller.update_ambient_sound((90, 90))

    assert not controller._glider.active
