from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import Mock

import pytest
from pytest_mock import MockerFixture

from sonartk.orchestration.map_play_session import MapPlaySession
from sonartk.orchestration.directional_cue import (
    SideCue,
    attach_side_cue,
    nearest_by_side,
    side_of,
)
from sonartk.util import Coordinates


@pytest.mark.parametrize(
    ("delta", "expected"),
    [
        ((0, 1), "north"),
        ((0, -1), "south"),
        ((2, 1), "east"),
        ((-2, 1), "west"),
        ((1, 1), "north"),
    ],
)
def test_side_of_uses_longer_offset_and_north_south_ties(
    delta: Coordinates, expected: str
) -> None:
    assert side_of(*delta) == expected


def grid_session(tiles: set[Coordinates], size: int = 5) -> MapPlaySession:
    return cast(
        MapPlaySession,
        SimpleNamespace(
            map2d=SimpleNamespace(
                width=size,
                height=size,
                get_tile=lambda coordinates: coordinates in tiles,
            )
        ),
    )


def test_nearest_prefers_straight_tiles_and_applies_off_axis_penalty() -> None:
    session = grid_session({(1, 3), (2, 4), (4, 2), (3, 1)})
    found = nearest_by_side(session, (2, 2), 3, lambda tile: bool(tile))
    assert found["north"] == ((2, 4), 2)
    assert found["east"] == ((4, 2), 2)
    assert found["south"] == ((3, 1), 2)

    found = nearest_by_side(
        session, (2, 2), 3, lambda tile: bool(tile), off_axis_penalty=2
    )
    assert "south" not in found


def test_skipped_tiles_hide_straight_matches_and_boundaries() -> None:
    session = grid_session({(2, 4)})
    found = nearest_by_side(
        session,
        (2, 2),
        3,
        lambda tile: bool(tile),
        skip={(2, 3), (-1, 2), (3, 2)},
        include_boundary=True,
    )
    assert "north" not in found
    assert "west" not in found
    assert "east" not in found
    assert found["south"] == ((2, -1), 3)


def test_nearest_handles_empty_range_and_nearer_boundary() -> None:
    session = grid_session({(1, 0), (1, 1)}, size=2)
    assert nearest_by_side(session, (0, 0), 0, lambda tile: bool(tile)) == {}
    found = nearest_by_side(
        session, (0, 0), 3, lambda tile: bool(tile), include_boundary=True
    )
    assert found["west"] == ((-1, 0), 1)
    assert found["south"] == ((0, -1), 1)
    assert found["east"] == ((1, 0), 1)


def test_boundary_can_replace_farther_off_axis_match() -> None:
    session = grid_session({(1, 1)}, size=2)
    found = nearest_by_side(
        session,
        (0, 0),
        3,
        lambda tile: bool(tile),
        off_axis_penalty=1,
        include_boundary=True,
    )
    assert found["north"] == ((0, 2), 2)


def test_finds_nearest_matches_and_boundaries_by_side() -> None:
    tiles = {(1, 2), (2, 1)}
    map2d = SimpleNamespace(
        width=4,
        height=4,
        get_tile=lambda coordinates: coordinates in tiles,
    )
    session = cast(MapPlaySession, SimpleNamespace(map2d=map2d))
    found = nearest_by_side(
        session, (1, 1), 3, lambda tile: bool(tile), include_boundary=True
    )
    assert found["north"] == ((1, 2), 1)
    assert found["east"] == ((2, 1), 1)
    assert found["south"] == ((1, -1), 2)
    assert found["west"] == ((-1, 1), 2)


def test_attached_cue_follows_moves_and_stops(
    mocker: MockerFixture,
) -> None:
    mocker.patch(
        "sonartk.orchestration.directional_cue.Player",
        side_effect=lambda: Mock(),
    )
    sound = mocker.patch("sonartk.orchestration.directional_cue.sound_manager")
    sound.play_sound.side_effect = lambda *args, **kwargs: kwargs["player"]
    sound.resolve_recovered_player.side_effect = lambda player: player
    move_listener = Mock()
    stop_listener = Mock()
    release_listener = Mock()
    session = cast(
        MapPlaySession,
        SimpleNamespace(
            map2d=SimpleNamespace(
                width=3, height=3, get_tile=lambda coordinates: True
            ),
            navigation=SimpleNamespace(position_resolver=lambda p: (*p, 0)),
            grid=SimpleNamespace(current_coordinates=(1, 1)),
            add_move_listener=move_listener,
            add_stop_audio_listener=stop_listener,
            add_release_listener=release_listener,
            register_players=Mock(),
        ),
    )
    cue = SideCue(
        session,
        sound="tone.wav",
        range_tiles=1,
        matches=lambda tile: bool(tile),
        volume_at=lambda distance: 0.5,
        rolloff=0.0,
        channel="ambience",
    )
    attach_side_cue(session, cue)
    assert sound.play_sound.call_count == 4
    assert all(
        call.kwargs["channel"] == "ambience"
        for call in sound.play_sound.call_args_list
    )
    move_listener.call_args.args[0]((0, 0), True)
    stop_listener.call_args.args[0]()
    stop_listener.call_args.args[0]()
    for player in cue.players:
        cast(Mock, player.stop).assert_called_once()
    players = cue.players
    release_listener.call_args.args[0]()
    release_listener.call_args.args[0]()
    assert sound.release_player.call_count == len(players)
    for player in players:
        sound.release_player.assert_any_call(player)
    sound.play_sound.reset_mock()
    cue.update((1, 1))
    sound.play_sound.assert_not_called()


def test_cue_silences_and_restarts_loops_with_per_side_settings(
    mocker: MockerFixture,
) -> None:
    mocker.patch(
        "sonartk.orchestration.directional_cue.Player",
        side_effect=lambda: Mock(),
    )
    sound = mocker.patch("sonartk.orchestration.directional_cue.sound_manager")
    sound.play_sound.side_effect = lambda *args, **kwargs: kwargs["player"]
    sound.resolve_recovered_player.side_effect = lambda player: player
    nearest = mocker.patch(
        "sonartk.orchestration.directional_cue.nearest_by_side",
        side_effect=[
            {"north": ((0, 1), 1), "east": ((1, 0), 1)},
            {"north": ((0, 2), 2)},
            {},
            {"east": ((1, 0), 1)},
        ],
    )
    session = cast(
        MapPlaySession,
        SimpleNamespace(
            navigation=SimpleNamespace(position_resolver=lambda p: (*p, 0))
        ),
    )
    cue = SideCue(
        session,
        sound="tone.wav",
        range_tiles=3,
        matches=lambda tile: True,
        volume_at=lambda distance: 1.0,
        rolloff=0.0,
        channel="ambience",
        pitches={"north": 1.5},
        gains={"north": 3.0},
    )
    glider = mocker.patch.object(cue, "_glider")
    glider.begin.side_effect = lambda side, player, pos, playing: pos

    cue.update((0, 0))
    north = sound.play_sound.call_args_list[0].kwargs
    assert north["volume"] == 1.0
    assert north["pitch"] == 1.5
    cue.update((0, 0))
    assert glider.begin.call_args.args[-1] is True
    sound.apply_channel_volume.assert_called_once_with(
        cue.players[2], "ambience", 0.0
    )
    cue.update((0, 0))
    assert sound.apply_channel_volume.call_count == 2
    cue.update((0, 0))
    assert glider.begin.call_args.args[-1] is False
    assert nearest.call_count == 4
    cue.stop()
    for player in cue.players:
        cast(Mock, player.stop).assert_called_once()
        cast(Mock, player.remove).assert_called_once()


def test_cue_owns_player_returned_after_playback_recovery(
    mocker: MockerFixture,
) -> None:
    original = [Mock() for _ in range(4)]
    replacement = Mock()
    mocker.patch(
        "sonartk.orchestration.directional_cue.Player", side_effect=original
    )
    sound = mocker.patch("sonartk.orchestration.directional_cue.sound_manager")
    sound.play_sound.return_value = replacement
    sound.resolve_recovered_player.side_effect = lambda player: player
    mocker.patch(
        "sonartk.orchestration.directional_cue.nearest_by_side",
        return_value={"north": ((0, 1), 1)},
    )
    session = cast(
        MapPlaySession,
        SimpleNamespace(
            navigation=SimpleNamespace(position_resolver=lambda p: (*p, 0))
        ),
    )
    cue = SideCue(
        session,
        sound="tone.wav",
        range_tiles=1,
        matches=lambda tile: True,
        volume_at=lambda distance: 1.0,
        rolloff=0.0,
    )
    cue.update((0, 0))
    assert replacement in cue.players
    cue.stop()
    replacement.stop.assert_called_once()
    replacement.remove.assert_called_once()


def test_cue_uses_recovered_player_when_device_changes(
    mocker: MockerFixture,
) -> None:
    original = [Mock() for _ in range(4)]
    replacement = Mock()
    mocker.patch(
        "sonartk.orchestration.directional_cue.Player", side_effect=original
    )
    sound = mocker.patch("sonartk.orchestration.directional_cue.sound_manager")
    sound.resolve_recovered_player.side_effect = lambda player: (
        replacement if player is original[0] else player
    )
    cue = SideCue(
        cast(MapPlaySession, SimpleNamespace()),
        sound="tone.wav",
        range_tiles=1,
        matches=lambda tile: True,
        volume_at=lambda distance: 1.0,
        rolloff=0.0,
    )
    assert replacement in cue.players
    cue.stop()
    replacement.stop.assert_called_once()


def test_replacement_player_continues_an_active_glide(
    mocker: MockerFixture,
) -> None:
    original = [Mock() for _ in range(4)]
    replacement = Mock()
    replacement.playing.return_value = True
    mocker.patch(
        "sonartk.orchestration.directional_cue.Player", side_effect=original
    )
    sound = mocker.patch("sonartk.orchestration.directional_cue.sound_manager")
    sound.resolve_recovered_player.side_effect = lambda player: player
    sound.play_sound.side_effect = [original[0], replacement]
    mocker.patch(
        "sonartk.orchestration.directional_cue.nearest_by_side",
        side_effect=[
            {"north": ((0, 1), 1)},
            {"north": ((0, 2), 2)},
        ],
    )
    mocker.patch("pyglet.clock.schedule_interval")
    mocker.patch("pyglet.clock.unschedule")
    session = cast(
        MapPlaySession,
        SimpleNamespace(
            navigation=SimpleNamespace(position_resolver=lambda p: (*p, 0))
        ),
    )
    cue = SideCue(
        session,
        sound="tone.wav",
        range_tiles=2,
        matches=lambda tile: True,
        volume_at=lambda distance: 1.0,
        rolloff=0.0,
        glide_seconds=1.0,
    )
    cue._glider.listener_position = lambda: (0, 0, 0)
    cue.update((0, 0))
    cue.update((0, 0))

    assert cue._glider.active
    cue._glider._tick(1.0)
    assert replacement.position == (0.0, 2.0, 0.0)
    cue.stop()


@pytest.mark.parametrize("step", [-1, 1])
def test_listener_relative_cue_does_not_shift_when_listener_moves(
    mocker: MockerFixture, step: int
) -> None:
    players = [Mock() for _ in range(4)]
    mocker.patch(
        "sonartk.orchestration.directional_cue.Player", side_effect=players
    )
    sound = mocker.patch("sonartk.orchestration.directional_cue.sound_manager")
    sound.resolve_recovered_player.side_effect = lambda player: player
    listener = SimpleNamespace(position=(10, 5, 0))

    def play(*args: object, **kwargs: Any) -> Mock:
        player: Mock = kwargs["player"]
        player.position = kwargs["position"]
        player.source_relative = kwargs.get("source_relative", False)
        return player

    sound.play_sound.side_effect = play
    mocker.patch(
        "sonartk.orchestration.directional_cue.nearest_by_side",
        side_effect=lambda session, origin, *args: {
            "north": ((origin[0], origin[1] + 1), 1)
        },
    )
    session = cast(
        MapPlaySession,
        SimpleNamespace(
            navigation=SimpleNamespace(position_resolver=lambda p: (*p, 0))
        ),
    )

    def to_listener_space(
        offset: tuple[int, int, int],
    ) -> tuple[int, int, int]:
        x, y, z = offset
        return (x, z, -y)

    cue = SideCue(
        session,
        sound="tone.wav",
        range_tiles=1,
        matches=lambda tile: True,
        volume_at=lambda distance: 1.0,
        rolloff=0.0,
        listener_space=to_listener_space,
    )
    cue.update((10, 5))
    player = players[0]
    assert player.source_relative is True
    assert player.position == (0, 0, -1)

    listener.position = (10 + step, 5, 0)
    assert player.position == (0, 0, -1)
    cue.update((10 + step, 5))
    assert player.position == (0, 0, -1)
    cue.stop()
    assert player.source_relative is False


def test_listener_relative_cue_glides_in_listener_space(
    mocker: MockerFixture,
) -> None:
    players = [Mock() for _ in range(4)]
    players[0].playing.return_value = True
    mocker.patch(
        "sonartk.orchestration.directional_cue.Player", side_effect=players
    )
    sound = mocker.patch("sonartk.orchestration.directional_cue.sound_manager")
    sound.resolve_recovered_player.side_effect = lambda player: player
    sound.play_sound.side_effect = lambda *args, **kwargs: kwargs["player"]
    mocker.patch(
        "sonartk.orchestration.directional_cue.nearest_by_side",
        side_effect=[
            {"north": ((0, 1), 1)},
            {"north": ((0, 3), 3)},
        ],
    )
    mocker.patch("pyglet.clock.schedule_interval")
    mocker.patch("pyglet.clock.unschedule")
    session = cast(
        MapPlaySession,
        SimpleNamespace(
            navigation=SimpleNamespace(position_resolver=lambda p: (*p, 0))
        ),
    )
    cue = SideCue(
        session,
        sound="tone.wav",
        range_tiles=3,
        matches=lambda tile: True,
        volume_at=lambda distance: 1.0,
        rolloff=0.0,
        glide_seconds=1.0,
        listener_space=lambda offset: (offset[0], offset[2], -offset[1]),
    )
    cue.update((0, 0))
    cue.update((0, 0))
    cue._glider._tick(0.5)
    assert players[0].position == (0.0, 0.0, -2.0)
    cue._glider._tick(0.5)
    assert players[0].position == (0.0, 0.0, -3.0)
    cue.stop()
