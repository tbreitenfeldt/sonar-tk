from __future__ import annotations

from typing import Any, Hashable, Mapping
from unittest.mock import Mock

import pytest
from pyglet.window import key
from pytest_mock import MockerFixture

from sonartk.map_builder import (
    DocumentExit,
    DocumentObject,
    MapDocument,
    MapTile,
)
from sonartk.orchestration import map_sound_navigation as navigation
from sonartk.orchestration.map_definition import (
    LoadedMap,
    MapDefinition,
    MapObjectSpec,
    ObjectSound,
)
from sonartk.orchestration.map_screen_controller import MapScreenController
from sonartk.orchestration.map_passages import (
    expand_passages,
    parse_map_passages,
    passage_exit_emitters,
)
from sonartk.orchestration.map_object_lifecycle import MapObjectLifecycle
from sonartk.orchestration.paged_text_state import PagedTextState
from sonartk.orchestration.map_sound_navigation import TerrainAudioProfile
from sonartk.orchestration.object_types import object_types_from_dict
from sonartk.orchestration.proximity_audio import ProximityAudioEmitter
from sonartk.ui.window import Window
from sonartk.util import Direction

PROFILES = {
    "sand": TerrainAudioProfile(movement_sound_file="sand.wav"),
    "wall": TerrainAudioProfile(
        is_passable=False, movement_sound_file="wall.wav"
    ),
}


@pytest.fixture(autouse=True)
def sound(mocker: MockerFixture) -> None:
    for target in (
        "map_play_session.Player",
        "map_play_session.sound_manager",
        "map_sound_navigation.sound_manager",
        "proximity_audio.sound_manager",
        "proximity_audio.Player",
    ):
        mocker.patch(f"sonartk.orchestration.{target}")


def _tile(name: str) -> MapTile:
    return MapTile(name)


def _definitions(
    door_sound: str | None = None,
) -> Mapping[Hashable, MapDefinition]:
    yard = MapDocument(
        key="yard",
        legend={"s": "sand"},
        rows=("sss", "sss", "sss"),
        start=(0, 0),
        exits=(DocumentExit((1, 0), "cabin", (2, 2), door_sound),),
        objects=(
            DocumentObject(
                "sign",
                (2, 2),
                sound="hum.wav",
                max_distance_tiles=4,
                properties={"description": ["A sign."]},
            ),
        ),
        music="yard_theme",
        name="The Yard",
    )
    cabin = MapDocument(
        key="cabin",
        legend={"s": "sand"},
        rows=("ssss",) * 4,
        start=(0, 0),
    )
    return {
        "yard": MapDefinition.from_document(yard),
        "cabin": MapDefinition.from_document(cabin),
    }


def _controller(
    door_sound: str | None = None, **kwargs: Any
) -> MapScreenController:
    window = Window(caption="Test")
    window.transition_to = lambda *_: None  # type: ignore[method-assign]
    return MapScreenController(
        window,
        _definitions(door_sound),
        terrain_audio_profiles=PROFILES,
        tile_factory=_tile,
        **kwargs,
    )


def _step(controller: MapScreenController, direction: Direction) -> None:
    assert controller.session is not None
    grid = controller.session.grid
    grid.dispatch_event("on_navigation", grid, direction)


def test_entering_adds_the_screen_and_builds_a_session() -> None:
    controller = _controller()

    controller.enter("yard")

    assert controller.session is not None
    assert controller.session.screen_key == "map:yard"
    assert controller.window.state_machine.contains("map:yard")
    assert controller.loaded is not None
    assert controller.loaded.definition.key == "yard"


def test_replacing_a_definition_takes_effect_on_the_next_entry() -> None:
    controller = _controller()
    controller.enter("cabin")
    assert controller.loaded is not None
    assert controller.loaded.map2d.width == 4

    wider = MapDocument(
        key="cabin", legend={"s": "sand"}, rows=("sssss",), start=(0, 0)
    )
    controller.replace_definition("cabin", MapDefinition.from_document(wider))
    assert controller.loaded.map2d.width == 4

    controller.enter("cabin")
    assert controller.loaded is not None
    assert controller.loaded.map2d.width == 5


def test_objects_get_emitters_and_interaction() -> None:
    controller = _controller()
    controller.enter("yard")
    session = controller.session
    assert session is not None

    assert session.objects.emitters["sign"].sound_path == "hum.wav"
    assert "map:yard:describe:sign" in session.interaction.state_keys.values()


def test_removing_blocking_object_restores_tiles_and_releases_resources() -> (
    None
):
    document = MapDocument(
        key="yard",
        legend={"s": "sand"},
        rows=("ssss", "ssss", "ssss"),
        start=(0, 0),
        objects=(DocumentObject("box", (1, 1), type="box"),),
    )
    kinds = object_types_from_dict(
        {
            "box": {
                "footprint": [[0, 0], [1, 0]],
                "passable": False,
                "loop": {"sound": "box.wav", "max_distance_tiles": 3},
                "description": ["A box."],
            }
        }
    )
    definition = MapDefinition.from_document(document, object_types=kinds)
    window = Window(caption="Test")
    window.transition_to = lambda *_: None  # type: ignore[method-assign]
    controller = MapScreenController(
        window,
        {"yard": definition},
        terrain_audio_profiles=PROFILES,
        tile_factory=_tile,
        shared_descriptions=True,
    )
    controller.enter("yard")
    assert controller.loaded is not None and controller.session is not None
    loaded, session = controller.loaded, controller.session
    session.objects._resolve_player = lambda player: player
    player = session.objects.players["box"]
    obj = MapObjectLifecycle(loaded, session).remove("box")

    assert obj.name == "box"
    assert loaded.map2d.get_map_object_at((1, 1)) is None
    assert loaded.map2d.get_tile((1, 1)).name == "sand"
    assert loaded.map2d.get_tile((2, 1)).name == "sand"
    assert "box" not in loaded.objects
    assert "box" not in session.objects.emitters
    assert not session.interaction.contains("box")
    assert not window.state_machine.contains("map:yard:describe")
    player.stop.assert_called()  # type: ignore[attr-defined]
    player.remove.assert_called()  # type: ignore[attr-defined]


def test_removing_object_with_changed_tile_does_not_remove_anything() -> None:
    document = MapDocument(
        key="yard",
        legend={"s": "sand"},
        rows=("sss", "sss"),
        start=(0, 0),
        objects=(DocumentObject("box", (1, 1), type="box"),),
    )
    kinds = object_types_from_dict({"box": {"passable": False}})
    definition = MapDefinition.from_document(document, object_types=kinds)
    window = Window(caption="Test")
    window.transition_to = lambda *_: None  # type: ignore[method-assign]
    controller = MapScreenController(
        window,
        {"yard": definition},
        terrain_audio_profiles=PROFILES,
        tile_factory=_tile,
    )
    controller.enter("yard")
    assert controller.loaded is not None and controller.session is not None
    loaded, session = controller.loaded, controller.session
    loaded.map2d.set_tile((1, 1), MapTile("changed"))

    with pytest.raises(ValueError, match="changed tiles"):
        MapObjectLifecycle(loaded, session).remove("box")

    assert loaded.map2d.get_map_object_at((1, 1)) is loaded.objects["box"]


def test_removing_object_with_stale_coordinates_keeps_resources() -> None:
    controller = _controller()
    controller.enter("yard")
    assert controller.loaded is not None and controller.session is not None
    loaded, session = controller.loaded, controller.session
    obj = loaded.objects["sign"]
    obj.coordinates = (1, 1)

    with pytest.raises(LookupError, match="not registered"):
        MapObjectLifecycle(loaded, session).remove("sign")

    assert loaded.map2d.get_map_object_at((2, 2)) is obj
    assert session.interaction.contains("sign")
    assert "sign" in session.objects.emitters


def test_audio_stop_failure_does_not_remove_other_object_resources() -> None:
    controller = _controller()
    controller.enter("yard")
    assert controller.loaded is not None and controller.session is not None
    loaded, session = controller.loaded, controller.session
    session.objects._resolve_player = lambda player: player
    player = session.objects.players["sign"]
    player.stop.side_effect = RuntimeError("audio failure")  # type: ignore[attr-defined]

    with pytest.raises(RuntimeError, match="audio failure"):
        MapObjectLifecycle(loaded, session).remove("sign")

    assert loaded.map2d.get_map_object_at((2, 2)) is loaded.objects["sign"]
    assert session.interaction.contains("sign")
    assert "sign" in session.objects.emitters


def _lifecycle_yard() -> (
    tuple[MapScreenController, LoadedMap, Any, MapObjectLifecycle]
):
    controller = _controller()
    controller.enter("yard")
    assert controller.loaded is not None and controller.session is not None
    loaded, session = controller.loaded, controller.session
    session.objects._resolve_player = lambda player: player
    return controller, loaded, session, MapObjectLifecycle(loaded, session)


def _crate(name: str = "crate", at: tuple[int, int] = (1, 2), **kw: Any):  # type: ignore[no-untyped-def]
    return MapObjectSpec(
        name,
        at,
        sound=ObjectSound("crate.wav", 3),
        description=("A crate.",),
        footprint=(at,),
        blocking=True,
        collision_sound="thud.wav",
        **kw,
    )


def test_adding_object_places_tiles_sound_and_interaction() -> None:
    controller, loaded, session, lifecycle = _lifecycle_yard()
    spec = _crate()

    obj = lifecycle.add(spec)

    assert loaded.map2d.get_map_object_at((1, 2)) is obj
    assert loaded.map2d.get_tile((1, 2)).name == "object:crate"
    assert not loaded.map2d.get_tile((1, 2)).is_passable
    assert session.navigation.sound_map["object:crate"] == "thud.wav"
    assert session.objects.emitters["crate"].source_coordinates == (1, 2)
    assert session.interaction.contains("crate")
    assert loaded.object_spec("crate") is spec

    lifecycle.remove("crate")

    assert loaded.map2d.get_tile((1, 2)).name == "sand"
    assert "crate" not in session.objects.emitters
    assert not session.interaction.contains("crate")
    assert loaded.object_spec("crate") is None
    lifecycle.add(spec)
    assert session.interaction.contains("crate")


@pytest.mark.parametrize(
    ("spec", "message"),
    [
        (_crate("sign", (1, 1)), "already exists"),
        (_crate(at=(2, 2)), "overlaps another object"),
        (_crate(at=(1, 0)), "covers an exit"),
        (_crate(at=(0, 0)), "covers the player"),
        (_crate(at=(9, 9)), "outside the map"),
    ],
)
def test_adding_object_rejects_invalid_placement(
    spec: MapObjectSpec, message: str
) -> None:
    controller, loaded, session, lifecycle = _lifecycle_yard()
    names = set(loaded.objects)
    tiles = list(loaded.map2d.tile_map)

    with pytest.raises(ValueError, match=message):
        lifecycle.add(spec)

    assert set(loaded.objects) == names
    assert list(loaded.map2d.tile_map) == tiles


def test_adding_object_rejects_overlapping_blocking_object() -> None:
    controller, loaded, session, lifecycle = _lifecycle_yard()
    lifecycle.add(_crate())

    with pytest.raises(ValueError, match="overlaps"):
        lifecycle.add(_crate("other"))


def test_failed_add_undoes_tiles_and_sounds() -> None:
    controller, loaded, session, lifecycle = _lifecycle_yard()
    session.interaction.add = Mock(  # type: ignore[method-assign]
        side_effect=RuntimeError("no state")
    )

    with pytest.raises(RuntimeError, match="no state"):
        lifecycle.add(_crate())

    assert loaded.map2d.get_map_object_at((1, 2)) is None
    assert loaded.map2d.get_tile((1, 2)).name == "sand"
    assert "crate" not in session.objects.emitters
    assert "crate" not in loaded.objects
    assert "crate" not in loaded.added_specs


def test_failed_remove_restores_emitter_interaction_and_action() -> None:
    controller, loaded, session, lifecycle = _lifecycle_yard()
    action = Mock(return_value=True)
    session.interaction.register_action("sign", (2, 2), action)
    obj = loaded.objects["sign"]
    loaded.map2d.remove_map_object = Mock(  # type: ignore[method-assign]
        side_effect=RuntimeError("index")
    )

    with pytest.raises(RuntimeError, match="index"):
        lifecycle.remove("sign")

    assert loaded.map2d.get_map_object_at((2, 2)) is obj
    assert "sign" in session.objects.emitters
    assert session.interaction.contains("sign")
    assert session.interaction.action("sign") is action
    assert session.interaction.snapshot("sign") is not None
    assert loaded.objects["sign"] is obj


def test_owned_state_is_released_with_map_session() -> None:
    controller = _controller()
    controller.enter("yard")
    assert controller.session is not None
    session = controller.session
    state = PagedTextState(window=controller.window, pages=("Message",))
    session.add_owned_state("map:yard:message", state)
    assert controller.window.state_machine.contains("map:yard:message")
    controller.enter("cabin")
    assert not controller.window.state_machine.contains("map:yard:message")


def test_enter_hook_runs_before_sounds_start() -> None:
    events: list[str] = []
    controller = _controller(
        on_enter=lambda definition, session: events.append(
            f"enter {definition.music}"
        )
    )
    assert controller.session is None
    controller.enter("yard")
    assert events == ["enter yard_theme"]


def test_music_and_ambience_follow_the_active_map() -> None:
    events: list[str] = []
    controller = _controller(
        play_music=lambda music: events.append(f"music {music}"),
        stop_music=lambda: events.append("stop music"),
        play_ambience=lambda ambience: events.append(f"ambience {ambience}"),
        stop_ambience=lambda: events.append("stop ambience"),
        on_leave=lambda d: events.append("leave"),
    )
    controller.enter("yard")
    controller.enter("cabin")

    assert events == [
        "stop music",
        "stop ambience",
        "music yard_theme",
        "stop music",
        "stop ambience",
        "leave",
        "stop music",
        "stop ambience",
    ]


def test_ambience_plays_when_the_map_has_it() -> None:
    played: list[Any] = []
    controller = _controller(play_ambience=played.append)
    definitions = dict(_definitions())
    yard = definitions["yard"]
    definitions["yard"] = MapDefinition(
        key=yard.key,
        document=yard.document,
        start=yard.start,
        ambience="wind",
    )
    controller = MapScreenController(
        controller.window,
        definitions,
        terrain_audio_profiles=PROFILES,
        tile_factory=_tile,
        play_ambience=played.append,
    )
    controller.enter("yard")

    assert played == ["wind"]


def test_leave_hook_and_previous_screen_release() -> None:
    left: list[Any] = []
    controller = _controller(on_leave=lambda d: left.append(d.key))
    controller.enter("yard")
    controller.enter("cabin")

    assert left == ["yard"]
    assert not controller.window.state_machine.contains("map:yard")
    assert controller.window.state_machine.contains("map:cabin")


def test_entering_announces_the_map_name(mocker: MockerFixture) -> None:
    output = mocker.patch(
        "sonartk.orchestration.map_screen_controller.speech_manager.output"
    )
    controller = _controller()

    controller.enter("yard")
    controller.enter("cabin")

    output.assert_called_once_with("The Yard", interrupt=True)


def test_name_announcement_can_be_disabled(mocker: MockerFixture) -> None:
    output = mocker.patch(
        "sonartk.orchestration.map_screen_controller.speech_manager.output"
    )

    _controller(announce_map_name=False).enter("yard")

    output.assert_not_called()


def test_name_key_speaks_the_map_name(mocker: MockerFixture) -> None:
    output = mocker.patch(
        "sonartk.orchestration.map_play_session.speech_manager.output"
    )
    controller = _controller(name_keys=(key.M,), announce_map_name=False)
    controller.enter("yard")
    assert controller.session is not None
    handler = controller.session.grid.key_handler
    handler.activate()

    assert handler.on_key_press(key.M, 0)
    output.assert_called_once_with("The Yard", interrupt=True)

    output.reset_mock()
    controller.enter("cabin")
    assert controller.session is not None
    handler = controller.session.grid.key_handler
    handler.activate()
    assert handler.on_key_press(key.M, 0)
    output.assert_not_called()


def test_hooks_are_optional() -> None:
    controller = _controller()
    controller.enter("yard")
    controller.enter("cabin")
    assert controller.switcher.current_key == "cabin"


def test_stepping_on_an_exit_switches_maps() -> None:
    controller = _controller()
    controller.enter("yard")

    _step(controller, Direction.RIGHT)

    assert controller.switcher.current_key == "cabin"
    assert controller.session is not None
    assert controller.session.map2d.character.coordinates == (2, 2)


def test_an_exit_with_a_sound_plays_it_once_when_taken(
    mocker: MockerFixture,
) -> None:
    play = mocker.patch(
        "sonartk.orchestration.map_screen_controller.sound_manager"
    )
    controller = _controller(door_sound="door.wav")
    controller.enter("yard")

    _step(controller, Direction.RIGHT)

    play.play_sound.assert_called_once_with(
        "door.wav", on_complete=play.release_player
    )
    assert controller.switcher.current_key == "cabin"


def test_an_exit_with_its_own_sound_gives_off_no_exit_chime() -> None:
    controller = _controller(
        door_sound="door.wav", exit_sound=ObjectSound("chime.wav", 9, 0.5)
    )
    controller.enter("yard")
    assert controller.session is not None
    assert "exit:0" not in controller.session.objects.emitters


def test_door_beacon_loops_at_doors_only() -> None:
    controller = _controller(
        door_sound="door.wav",
        exit_sound=ObjectSound("chime.wav", 9, 0.5),
        door_beacon=ObjectSound("knock.wav", 7, 0.4),
    )
    controller.enter("yard")
    assert controller.session is not None
    emitter = controller.session.objects.emitters["exit:0"]
    assert emitter.sound_path == "knock.wav"
    assert emitter.max_distance_tiles == 7
    assert emitter.base_volume == 0.4

    plain = _controller(door_beacon=ObjectSound("knock.wav", 7, 0.4))
    plain.enter("yard")
    assert plain.session is not None
    assert "exit:0" not in plain.session.objects.emitters


def test_a_silent_exit_plays_nothing(mocker: MockerFixture) -> None:
    play = mocker.patch(
        "sonartk.orchestration.map_screen_controller.sound_manager"
    )
    controller = _controller()
    controller.enter("yard")

    _step(controller, Direction.RIGHT)

    play.play_sound.assert_not_called()


def test_ordinary_steps_stay_on_the_map() -> None:
    controller = _controller()
    controller.enter("yard")
    _step(controller, Direction.UP)
    assert controller.switcher.current_key == "yard"


def test_move_success_before_any_map_is_ignored() -> None:
    controller = _controller()
    controller._on_move_success((0, 0), MapTile("sand"))


def test_unknown_maps_are_rejected() -> None:
    with pytest.raises(KeyError):
        _controller().enter("nowhere")


def test_session_options_are_passed_through(mocker: MockerFixture) -> None:
    output = mocker.patch(
        "sonartk.orchestration.map_play_session.speech_manager.output"
    )
    pages: list[int] = []
    controller = _controller(
        on_page_change=lambda state, index: pages.append(index),
        interact_keys=(key.E,),
        locate_keys=(key.C,),
        blend_ambient=True,
        announce_map_name=False,
        describe_tile=lambda tile: "tile",
    )
    controller.enter("yard")
    session = controller.session
    assert session is not None

    assert session.navigation.blend_ambient is True
    assert session.describe_tile(MapTile("sand")) == "tile"
    handler = session.grid.key_handler
    handler.activate()
    assert handler.on_key_press(key.C, 0)
    output.assert_called_once_with("tile, x 0, y 0", interrupt=True)


def test_exit_sound_marks_every_exit_tile() -> None:
    controller = _controller(exit_sound=ObjectSound("door.wav", 9, 0.5))

    controller.enter("yard")

    session = controller.session
    assert session is not None
    emitter = session.objects.emitters["exit:0"]
    assert emitter.sound_path == "door.wav"
    assert emitter.source_coordinates == (1, 0)
    assert emitter.max_distance_tiles == 9
    assert emitter.base_volume == 0.5

    plain = _controller()
    plain.enter("yard")
    assert plain.session is not None
    assert "exit:0" not in plain.session.objects.emitters


@pytest.mark.parametrize("exit_x", [0, 1, 2])
def test_passage_beacon_and_every_tile_follow_the_exit(
    exit_x: int, mocker: MockerFixture
) -> None:
    doc = MapDocument(
        key="yard",
        legend={"s": "sand"},
        rows=("sss",) * 3,
        start=(1, 1),
        properties={
            "passages": [
                {
                    "area": [0, 0, 2, 0],
                    "target_map": "cabin",
                    "target_at": [2, 2],
                    "transition_sound": "door",
                    "beacon": {"sound": "bell", "range": 4, "volume": 0.6},
                }
            ]
        },
    )

    def resolve(name: str, label: str) -> str:
        return name + ".wav"

    passages = parse_map_passages(doc, resolve_sound=resolve)
    yard = MapDefinition.from_document(
        expand_passages(doc, passages),
        resolve_sound=lambda name: name + ".wav",
    )
    definitions = dict(_definitions())
    definitions["yard"] = yard
    played = mocker.patch(
        "sonartk.orchestration.map_screen_controller.sound_manager.play_sound"
    )

    class PassageController(MapScreenController):
        def _exit_emitters(
            self, loaded: LoadedMap
        ) -> dict[str, ProximityAudioEmitter]:
            return passage_exit_emitters(
                loaded.definition.exits,
                parse_map_passages(
                    loaded.definition.document, resolve_sound=resolve
                ),
                super()._exit_emitters(loaded),
            )

    window = Window(caption="Test")
    window.transition_to = lambda *_: None  # type: ignore[method-assign]
    controller = PassageController(
        window,
        definitions,
        terrain_audio_profiles=PROFILES,
        tile_factory=_tile,
        exit_sound=ObjectSound("fallback.wav", 9),
    )
    controller.enter("yard", (exit_x, 1))
    session = controller.session
    assert session is not None
    assert set(session.objects.emitters) == {"exit:0"}
    assert session.objects.emitters["exit:0"].footprint == (
        (0, 0),
        (1, 0),
        (2, 0),
    )
    assert session.objects.emitters["exit:0"].sound_path == "bell.wav"

    _step(controller, Direction.DOWN)

    assert controller.switcher.current_key == "cabin"
    assert controller.session is not None
    assert controller.session.grid.current_coordinates == (2, 2)
    played.assert_any_call("door.wav", on_complete=mocker.ANY)


def test_returning_to_a_map_does_not_collide_with_released_states() -> None:
    controller = _controller()
    controller.enter("yard")
    controller.enter("cabin")

    assert not controller.window.state_machine.contains("map:yard")
    assert not controller.window.state_machine.contains(
        "map:yard:describe:sign"
    )

    controller.enter("yard")

    assert controller.window.state_machine.contains("map:yard:describe:sign")


def _log_controller() -> MapScreenController:
    kinds = object_types_from_dict(
        {
            "log": {
                "footprint": [[0, 0], [1, 0]],
                "collision_sound": "thud.wav",
                "side_sounds": {"north": "north.wav"},
                "loop": {"sound": "creak.wav", "max_distance_tiles": 9},
                "description": ["A log."],
            }
        }
    )
    yard = MapDocument(
        key="yard",
        legend={"s": "sand"},
        rows=("sssss",) * 5,
        start=(0, 0),
        objects=(DocumentObject("log", (2, 2), type="log"),),
    )
    window = Window(caption="Test")
    window.transition_to = lambda *_: None  # type: ignore[method-assign]
    return MapScreenController(
        window,
        {"yard": MapDefinition.from_document(yard, object_types=kinds)},
        terrain_audio_profiles=PROFILES,
        tile_factory=_tile,
    )


def _play_sound() -> Any:
    return navigation.sound_manager.play_sound


def _sounds_played() -> list[str]:
    return [call.args[0] for call in _play_sound().call_args_list]


def test_a_typed_object_blocks_with_its_collision_sound() -> None:
    controller = _log_controller()
    controller.enter("yard", spawn=(1, 2))
    _play_sound().reset_mock()

    _step(controller, Direction.RIGHT)

    assert _sounds_played() == ["thud.wav"]


def test_a_typed_object_plays_a_sound_per_side() -> None:
    controller = _log_controller()
    controller.enter("yard", spawn=(3, 3))
    _play_sound().reset_mock()

    _step(controller, Direction.DOWN)

    assert _sounds_played() == ["north.wav"]


def test_a_typed_object_is_one_loop_examined_from_any_tile() -> None:
    controller = _log_controller()
    controller.enter("yard", spawn=(3, 3))
    session = controller.session
    assert session is not None

    emitter = session.objects.emitters["log"]
    assert emitter.footprint == ((2, 2), (3, 2))
    assert emitter.sound_path == "creak.wav"
    assert session.interaction.nearest() == "log"
