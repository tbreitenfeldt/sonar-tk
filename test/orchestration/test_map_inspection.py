from types import SimpleNamespace
from typing import cast

import pytest

from sonartk.map_builder import Map2d
from sonartk.orchestration.map_definition import MapDefinition
from sonartk.orchestration.map_inspection import (
    LandingError,
    SafeLanding,
    exits_by_destination,
    object_footprints,
)


def test_safe_landing_respects_step_rules_and_excluded_tiles() -> None:
    map2d = SimpleNamespace(
        width=4,
        height=2,
        get_tile=lambda p: SimpleNamespace(is_passable=p != (1, 1)),
    )
    layout = SafeLanding(
        cast(Map2d, map2d),
        (0, 0),
        exits=[(1, 0)],
        objects=[(0, 1)],
        can_step=lambda start, end: end[0] < 2,
    )
    assert not layout.can_land((1, 0))
    assert not layout.can_land((0, 1))
    assert not layout.can_land((2, 0))
    assert layout.can_land((0, 0))
    assert layout.landing_tile([(1, 0)]) == (0, 0)
    with pytest.raises(LandingError):
        layout.landing_tile([(3, 0)], max_radius=1)


def test_inspection_groups_exits_and_object_footprints() -> None:
    sign = SimpleNamespace(coordinates=(1, 1), footprint=())
    building = SimpleNamespace(coordinates=(2, 2), footprint=((2, 2), (3, 2)))
    definition = SimpleNamespace(
        objects=[sign, building],
        exits=[
            SimpleNamespace(target_map="forest", coordinates=(0, 1)),
            SimpleNamespace(target_map="forest", coordinates=(0, 2)),
            SimpleNamespace(target_map="beach", coordinates=(4, 1)),
        ],
    )
    typed_definition = cast(MapDefinition, definition)
    assert object_footprints(typed_definition) == [
        (sign, ((1, 1),)),
        (building, ((2, 2), (3, 2))),
    ]
    assert exits_by_destination(typed_definition) == {
        "forest": [(0, 1), (0, 2)],
        "beach": [(4, 1)],
    }
