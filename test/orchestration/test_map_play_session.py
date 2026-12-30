from __future__ import annotations

from pyglet.window import key
import pytest
from pytest_mock import MockerFixture

from sonartk.map_builder import Map2d, MapTile
from sonartk.map_builder.map_2d.map_object.character import Character
from sonartk.orchestration.dialogue import dialogue_from_dict
from sonartk.orchestration.map_interaction import InteractableObject
from sonartk.orchestration.map_play_session import MapPlaySession
from sonartk.orchestration.map_sound_navigation import TerrainAudioProfile
from sonartk.orchestration.npc import register_npc
from sonartk.orchestration.proximity_audio import ProximityAudioEmitter
from sonartk.ui.window import Window
from sonartk.util import Coordinates, Direction

PROFILES = {
    "sand": TerrainAudioProfile(movement_sound_file="sand.wav"),
    "wall": TerrainAudioProfile(
        is_passable=False, movement_sound_file="wall.wav"
    ),
    "unused": TerrainAudioProfile(movement_sound_file="unused.wav"),
}


@pytest.fixture
def sound(mocker: MockerFixture) -> dict[str, object]:
    players = mocker.patch("sonartk.orchestration.map_play_session.Player")
    mocker.patch("sonartk.orchestration.proximity_audio.Player")
    manager = mocker.patch(
        "sonartk.orchestration.map_play_session.sound_manager"
    )
    nav_manager = mocker.patch(
        "sonartk.orchestration.map_sound_navigation.sound_manager"
    )
    nav_manager.resolve_recovered_player.side_effect = lambda player: player
    prox_manager = mocker.patch(
        "sonartk.orchestration.proximity_audio.sound_manager"
    )
    prox_manager.resolve_recovered_player.side_effect = lambda player: player
    prox_manager.play_sound.side_effect = lambda sound, **kwargs: kwargs[
        "player"
    ]
    return {
        "players": players,
        "manager": manager,
        "nav": nav_manager,
        "prox": prox_manager,
    }


def _map2d() -> Map2d:
    map2d = Map2d("test")
    character = Character("player", (1, 1), Direction.DOWN)
    map2d.register_character(character)
    sand = MapTile("sand")
    wall = MapTile("wall", is_passable=False)
    for _ in range(4):
        map2d.add_row([sand, sand, sand, wall])
    return map2d


def _session(**kwargs: object) -> MapPlaySession:
    map2d = _map2d()
    return MapPlaySession(
        window=Window(caption="Test"),
        map2d=map2d,
        character=next(iter(map2d.character_index.values())),
        screen_key="map:test",
        terrain_audio_profiles=PROFILES,
        **kwargs,  # type: ignore[arg-type]
    )


def test_builds_a_grid_over_the_map_at_the_player(sound: dict) -> None:
    session = _session()

    assert (session.grid.width, session.grid.height) == (4, 4)
    assert session.grid.current_coordinates == (1, 1)
    assert session.screen.state_machine.contains("grid")


def test_a_custom_grid_key_is_used(sound: dict) -> None:
    session = _session(grid_key="field")
    assert session.screen.state_machine.contains("field")


def test_terrain_profiles_for_other_maps_are_ignored(sound: dict) -> None:
    session = _session()
    assert "unused" not in session.navigation.sound_map


def test_walking_plays_footsteps_and_blocked_tiles_stop_you(
    sound: dict,
) -> None:
    session = _session()
    play = sound["nav"].play_sound  # type: ignore[attr-defined]

    session.grid.dispatch_event("on_navigation", session.grid, Direction.RIGHT)
    assert session.character.coordinates == (2, 1)
    assert play.call_args.args[0] == "sand.wav"

    session.grid.dispatch_event("on_navigation", session.grid, Direction.RIGHT)
    assert session.character.coordinates == (2, 1)
    assert play.call_args.args[0] == "wall.wav"


def test_object_sounds_follow_the_player_and_hook_runs(
    sound: dict, mocker: MockerFixture
) -> None:
    hook = mocker.Mock()
    emitter = ProximityAudioEmitter("hum.wav", (0, 0), max_distance_tiles=3)
    session = _session(object_emitters={"hum": emitter}, on_move_success=hook)
    prox_play = sound["prox"].play_sound  # type: ignore[attr-defined]

    session.grid.dispatch_event("on_navigation", session.grid, Direction.LEFT)

    assert prox_play.call_args.args[0] == "hum.wav"
    assert hook.call_args.args[0] == (0, 1)


def test_move_success_without_a_hook_is_fine(sound: dict) -> None:
    session = _session()
    session.grid.dispatch_event("on_navigation", session.grid, Direction.LEFT)
    assert session.character.coordinates == (0, 1)


def test_movement_and_audio_listeners_can_be_removed(
    sound: dict, mocker: MockerFixture
) -> None:
    callback = mocker.Mock()
    move = mocker.Mock()
    stop = mocker.Mock()
    session = _session(on_move_success=callback)
    session.add_move_listener(move)
    session.add_stop_audio_listener(stop)
    session.grid.dispatch_event("on_navigation", session.grid, Direction.LEFT)
    callback.assert_called_once()
    move.assert_called_once_with(*callback.call_args.args)
    session.stop_audio()
    stop.assert_called_once()
    session.remove_move_listener(move)
    session.remove_stop_audio_listener(stop)
    session.grid.dispatch_event("on_navigation", session.grid, Direction.RIGHT)
    session.stop_audio()
    move.assert_called_once()
    stop.assert_called_once()


def test_before_and_after_movement_listeners_preserve_order(
    sound: dict,
) -> None:
    seen = []
    session = _session(
        on_move_success=lambda coordinates, tile: seen.append("callback")
    )

    def first(coordinates: Coordinates, tile: MapTile) -> None:
        seen.append("first")

    def second(coordinates: Coordinates, tile: MapTile) -> None:
        seen.append("second")

    session.add_move_listener(first, before_callback=True)
    session.add_move_listener(second, before_callback=True)
    session.add_move_listener(lambda coordinates, tile: seen.append("after"))
    session.grid.dispatch_event("on_navigation", session.grid, Direction.LEFT)
    assert seen == ["second", "first", "callback", "after"]
    session.remove_move_listener(second)
    seen.clear()
    session.grid.dispatch_event("on_navigation", session.grid, Direction.RIGHT)
    assert seen == ["first", "callback", "after"]


def test_interactables_are_wired_to_the_grid_keys(sound: dict) -> None:
    session = _session(
        interactables=[InteractableObject("sign", (1, 2), ("Hello.",))],
        interact_keys=(key.E,),
    )
    session.character.directional_orientation = Direction.RIGHT
    assert session.interaction.nearest() is None
    session.character.directional_orientation = Direction.UP
    assert session.interaction.nearest() == "sign"
    assert session.interaction.state_keys == {"sign": "map:test:describe:sign"}


def test_start_audio_positions_the_listener_and_starts_sounds(
    sound: dict,
) -> None:
    emitter = ProximityAudioEmitter("hum.wav", (2, 1), max_distance_tiles=3)
    session = _session(object_emitters={"hum": emitter})

    session.start_audio()

    manager = sound["manager"]
    assert manager.listener.position == session.navigation.position_resolver(
        (1, 1)
    )
    assert sound["prox"].play_sound.call_args.args[0] == "hum.wav"  # type: ignore[attr-defined]


def test_start_audio_faces_the_listener_north_with_z_up(sound: dict) -> None:
    _session().start_audio()

    listener = sound["manager"].listener
    assert listener.at_orientation == (0.0, 1.0, 0.0)
    assert listener.up_orientation == (0.0, 0.0, 1.0)


def test_the_listener_orientation_can_be_left_alone(sound: dict) -> None:
    session = _session(listener_orientation=None)
    listener = sound["manager"].listener
    listener.at_orientation = "unchanged"

    session.start_audio()

    assert listener.at_orientation == "unchanged"


def test_stop_audio_releases_object_and_ambient_players(sound: dict) -> None:
    emitter = ProximityAudioEmitter("hum.wav", (2, 1), max_distance_tiles=3)
    session = _session(object_emitters={"hum": emitter})
    object_player = session.objects.players["hum"]
    ambient = session.navigation.ambient_player

    session.stop_audio()

    object_player.stop.assert_called_once_with()  # type: ignore[attr-defined]
    object_player.remove.assert_called_once_with()  # type: ignore[attr-defined]
    ambient.stop.assert_called_once_with()  # type: ignore[union-attr]
    ambient.remove.assert_called_once_with()  # type: ignore[union-attr]


def test_stop_audio_without_an_ambient_player(sound: dict) -> None:
    session = _session()
    session.navigation.ambient_player = None

    session.stop_audio()


def test_locate_key_speaks_the_tile_and_coordinates(
    sound: dict, mocker: MockerFixture
) -> None:
    output = mocker.patch(
        "sonartk.orchestration.map_play_session.speech_manager.output"
    )
    session = _session(locate_keys=(key.C,))

    handler = session.grid.key_handler
    handler.activate()
    assert handler.on_key_press(key.C, 0)

    output.assert_called_once_with("sand, x 1, y 1", interrupt=True)


def test_locate_uses_a_custom_tile_description(
    sound: dict, mocker: MockerFixture
) -> None:
    output = mocker.patch(
        "sonartk.orchestration.map_play_session.speech_manager.output"
    )
    session = _session(describe_tile=lambda tile: f"<{tile.name}>")

    assert session.speak_location() is True

    output.assert_called_once_with("<sand>, x 1, y 1", interrupt=True)


def test_locate_speaks_height_only_above_level_zero(
    sound: dict, mocker: MockerFixture
) -> None:
    output = mocker.patch(
        "sonartk.orchestration.map_play_session.speech_manager.output"
    )
    session = _session()
    session.map2d.set_elevations({(1, 1): 6})

    session.speak_location()

    output.assert_called_once_with("sand, x 1, y 1, height 6", interrupt=True)


def test_tile_names_are_spoken_with_spaces() -> None:
    from sonartk.orchestration.map_play_session import describe_tile_name

    assert describe_tile_name(MapTile("shallow_water")) == "shallow water"


def test_blend_ambient_is_passed_to_navigation(sound: dict) -> None:
    assert _session(blend_ambient=True).navigation.blend_ambient is True
    assert _session().navigation.blend_ambient is False


def test_registered_players_follow_the_session_players(
    mocker: MockerFixture, sound: dict
) -> None:
    session = _session()
    cue = mocker.Mock()
    session.register_players(lambda: (cue,))

    assert session.audio_players()[0] is session.navigation.player
    assert session.audio_players()[-1] is cue


def test_release_cleans_owned_players_but_not_registered_players(
    mocker: MockerFixture, sound: dict
) -> None:
    sound["players"].side_effect = lambda: mocker.Mock()
    sound["manager"].resolve_recovered_player.side_effect = (
        lambda player: player
    )
    emitter = ProximityAudioEmitter("hum.wav", (0, 0), 3)
    session = _session(object_emitters={"hum": emitter})
    borrowed = mocker.Mock()
    session.register_players(lambda: (borrowed,))
    window_remove = mocker.patch.object(session.window, "remove")
    schedule = mocker.patch(
        "sonartk.orchestration.map_play_session.pyglet.clock.schedule_interval"
    )
    mocker.patch(
        "sonartk.orchestration.map_play_session.pyglet.clock.unschedule"
    )
    movement = session.navigation.player
    mocker.patch.object(movement, "playing", return_value=False)
    ambient = session.navigation.ambient_player
    assert ambient is not None
    extra = mocker.Mock()
    mocker.patch(
        "sonartk.orchestration.map_sound_navigation.Player", return_value=extra
    )
    session.navigation._blend_players["primary"] = ambient
    session.navigation._blend_player("extra")
    session.navigation.player = borrowed
    session.navigation.ambient_player = borrowed

    session.release()
    borrowed_stops = borrowed.stop.call_count
    session.release()
    session.stop_audio()
    assert borrowed.stop.call_count == borrowed_stops
    assert session.audio_players() == ()
    with pytest.raises(RuntimeError, match="released session"):
        session.start_audio()

    manager = sound["manager"]
    manager.release_player.assert_any_call(ambient)
    manager.release_player.assert_any_call(extra)
    sound["prox"].release_player.assert_called_once_with(
        session.objects.players["hum"]
    )
    assert all(
        call.args[0] is not borrowed
        for call in manager.release_player.call_args_list
    )
    assert all(
        call.args[0] is not movement
        for call in manager.release_player.call_args_list
    )
    window_remove.assert_called_once_with("map:test")
    recovered = mocker.Mock()
    recovered.playing.return_value = True
    manager.resolve_recovered_player.side_effect = lambda player: (
        recovered if player is movement else player
    )
    poll = schedule.call_args.args[0]
    poll(0.01)
    assert all(
        call.args[0] is not movement
        for call in manager.release_player.call_args_list
    )
    recovered.playing.return_value = False
    poll(0.01)
    manager.release_player.assert_any_call(recovered)


def test_stopping_ambient_resolves_recovery_replacements(
    mocker: MockerFixture, sound: dict
) -> None:
    sound["players"].side_effect = lambda: mocker.Mock()
    session = _session()
    original = session.navigation.ambient_player
    recovered = mocker.Mock()
    sound["nav"].resolve_recovered_player.side_effect = lambda player: (
        recovered if player is original else player
    )

    session.navigation.stop_ambient_sound()

    recovered.stop.assert_called_once_with()
    recovered.remove.assert_called_once_with()
    assert session.navigation.ambient_player is recovered


@pytest.mark.parametrize("chosen_late", [False, True])
def test_npc_mutes_the_named_sounds_until_the_talk_ends(
    mocker: MockerFixture,
    sound: dict,
    caplog: pytest.LogCaptureFixture,
    chosen_late: bool,
) -> None:
    session = _session()
    mocker.patch.object(session.window, "transition_to")
    mocker.patch(
        "sonartk.sound.paused_audio.sound_manager.resolve_recovered_player",
        side_effect=lambda player: player,
    )
    keyed, direct, other = mocker.Mock(), mocker.Mock(), mocker.Mock()
    session.objects.players = {"ann": keyed, "fire": other}
    targets = ["ann", direct, "missing"]

    controller = register_npc(
        session,
        name="ann",
        coordinates=(2, 1),
        dialogue=dialogue_from_dict(
            {"start": "hi", "nodes": {"hi": {"pages": ["Hi."]}}}
        ),
        speaker="Ann",
        mute=(lambda: targets) if chosen_late else targets,
    )
    action = session.interaction.action("ann")
    assert action is not None
    action()

    keyed.pause.assert_called_once_with()
    direct.pause.assert_called_once_with()
    other.pause.assert_not_called()
    assert [record.levelname for record in caplog.records] == ["WARNING"]
    assert "'missing'" in caplog.text

    controller.text.dispatch_event("on_complete", controller.text)

    keyed.play.assert_called_once_with()
    direct.play.assert_called_once_with()


def test_npc_restores_muted_sounds_when_a_talk_fails_to_start(
    mocker: MockerFixture, sound: dict
) -> None:
    session = _session()
    mocker.patch(
        "sonartk.sound.paused_audio.sound_manager.resolve_recovered_player",
        side_effect=lambda player: player,
    )
    player = mocker.Mock()
    register_npc(
        session,
        name="ann",
        coordinates=(2, 1),
        dialogue=dialogue_from_dict(
            {"start": "hi", "nodes": {"hi": {"pages": ["Hi."]}}}
        ),
        speaker="Ann",
        mute=[player],
        on_start=mocker.Mock(side_effect=RuntimeError("boom")),
    )
    action = session.interaction.action("ann")
    assert action is not None

    with pytest.raises(RuntimeError):
        action()

    player.play.assert_called_once_with()


def test_npc_tells_the_game_when_a_talk_starts_and_ends(
    mocker: MockerFixture, sound: dict
) -> None:
    session = _session()
    mocker.patch.object(session.window, "transition_to")
    on_start, on_end = mocker.Mock(), mocker.Mock()

    controller = register_npc(
        session,
        name="ann",
        coordinates=(2, 1),
        dialogue=dialogue_from_dict(
            {"start": "hi", "nodes": {"hi": {"pages": ["Hi."]}}}
        ),
        speaker="Ann",
        on_start=on_start,
        on_end=on_end,
    )
    action = session.interaction.action("ann")
    assert action is not None
    action()

    assert controller.active
    on_start.assert_called_once_with()
    on_end.assert_not_called()

    controller.text.dispatch_event("on_complete", controller.text)

    on_end.assert_called_once_with()

    session.release()

    assert not session.window.state_machine.contains(controller.text_key)
    assert not session.window.state_machine.contains(controller.reply_key)
