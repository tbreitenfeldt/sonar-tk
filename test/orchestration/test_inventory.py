from __future__ import annotations

from typing import Any
from unittest.mock import Mock

import pytest
from pytest_mock import MockerFixture

from sonartk.map_builder import DocumentObject, MapDocument
from sonartk.orchestration.inventory import (
    Inventory,
    WorldState,
    register_pickups,
    remaining_map,
)
from sonartk.orchestration.map_definition import MapDefinition
from sonartk.orchestration.map_object_lifecycle import MapObjectLifecycle
from sonartk.orchestration.map_screen_controller import MapScreenController
from sonartk.orchestration.object_types import object_types_from_dict
from test.orchestration.test_map_screen_controller import (  # noqa: F401
    PROFILES,
    _tile,
    sound,
)
from sonartk.ui.window import Window

TYPES = object_types_from_dict(
    {"shell": {"category": "collectible"}, "rock": {}}
)


def _definition(type_name: str = "shell") -> MapDefinition:
    document = MapDocument(
        key="cove",
        legend={"s": "sand"},
        rows=("sssss",) * 3,
        start=(0, 0),
        objects=(
            DocumentObject("first_shell", (2, 1), type=type_name),
            DocumentObject("second_shell", (4, 1), type=type_name),
        ),
    )
    return MapDefinition.from_document(document, object_types=TYPES)


def _game(
    on_pickup: Any = None,
) -> tuple[MapScreenController, Inventory, WorldState]:
    definitions: dict[Any, MapDefinition] = {"cove": _definition()}
    inventory = Inventory(definitions, TYPES)
    world = WorldState()
    window = Window(caption="Test")
    window.transition_to = lambda *_: None  # type: ignore[method-assign]
    controller = MapScreenController(
        window,
        definitions,
        terrain_audio_profiles=PROFILES,
        tile_factory=_tile,
        prepare_definition=lambda definition: remaining_map(
            definition, world.removed
        ),
    )
    controller.enter("cove")
    assert controller.loaded is not None and controller.session is not None
    register_pickups(
        controller.loaded,
        controller.session,
        inventory=inventory,
        world_state=world,
        on_pickup=on_pickup,
    )
    return controller, inventory, world


def _take(controller: MapScreenController, name: str) -> None:
    assert controller.session is not None
    action = controller.session.interaction.action(name)
    assert action is not None
    action()


def test_a_taken_item_is_carried_and_stays_off_the_map() -> None:
    on_pickup = Mock()
    controller, inventory, world = _game(on_pickup)

    _take(controller, "first_shell")

    assert inventory.collected == ["shell"]
    assert world.removed == {"cove:first_shell"}
    on_pickup.assert_called_once_with("first_shell", "shell")
    controller.enter("cove")
    assert controller.loaded is not None
    assert set(controller.loaded.objects) == {"second_shell"}


@pytest.mark.parametrize(
    "category, left",
    [(None, set()), ("collectible", {"first_shell", "second_shell"})],
)
def test_removed_objects_of_any_category_stay_off_the_map(
    category: Any, left: set[str]
) -> None:
    types = object_types_from_dict({"shell": {"category": "treasure"}})
    definition = MapDefinition.from_document(
        _definition().document, object_types=types
    )

    remaining = remaining_map(
        definition,
        {"cove:first_shell", "cove:second_shell"},
        category=category,
    )

    assert {spec.name for spec in remaining.objects} == left


def test_a_failed_pickup_changes_nothing(mocker: MockerFixture) -> None:
    on_pickup = Mock()
    controller, inventory, world = _game(on_pickup)
    mocker.patch.object(
        MapObjectLifecycle, "remove", side_effect=RuntimeError("boom")
    )

    with pytest.raises(RuntimeError):
        _take(controller, "first_shell")

    assert inventory.collected == []
    assert world.removed == set()
    on_pickup.assert_not_called()


def test_inventory_rejects_items_it_cannot_carry() -> None:
    definitions = {"cove": _definition()}

    def validate(object_type: Any) -> None:
        raise ValueError("silent item")

    with pytest.raises(ValueError, match="silent item"):
        Inventory(definitions, TYPES, validate=validate)
    with pytest.raises(ValueError, match="no known item type"):
        Inventory(definitions, {})
    inventory = Inventory(definitions, TYPES)
    with pytest.raises(ValueError):
        inventory.add("rock")
    with pytest.raises(ValueError):
        inventory.restore(("shell", "rock"))
    assert inventory.collected == []
