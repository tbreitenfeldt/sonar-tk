"""Map inspection and safe landing helpers for developer tooling."""

from collections import deque
from typing import Callable, Hashable, Iterable

from sonartk.map_builder import Map2d
from sonartk.orchestration.map_definition import MapDefinition, MapObjectSpec
from sonartk.util import Coordinates

STEPS = ((0, -1), (1, 0), (0, 1), (-1, 0))


class LandingError(ValueError):
    """No suitable landing tile exists within the requested radius."""


def object_footprints(
    definition: MapDefinition,
) -> list[tuple[MapObjectSpec, tuple[Coordinates, ...]]]:
    return [
        (spec, tuple(spec.footprint or (spec.coordinates,)))
        for spec in definition.objects
    ]


def exits_by_destination(
    definition: MapDefinition,
) -> dict[Hashable, list[Coordinates]]:
    destinations: dict[Hashable, list[Coordinates]] = {}
    for exit in definition.exits:
        destinations.setdefault(exit.target_map, []).append(exit.coordinates)
    return destinations


class SafeLanding:
    """Snapshot reachable passable tiles and find safe positions nearby.

    Rebuild after a map changes. ``can_step`` can impose game-specific
    movement restrictions, such as elevation or directional rules.
    """

    def __init__(
        self,
        map2d: Map2d,
        start: Coordinates,
        *,
        exits: Iterable[Coordinates] = (),
        objects: Iterable[Coordinates] = (),
        can_step: Callable[[Coordinates, Coordinates], bool] | None = None,
    ) -> None:
        self.width = map2d.width
        self.height = map2d.height
        self.start = start
        self.exits = set(exits)
        self.objects = set(objects)
        self.passable = {
            (x, y)
            for x in range(self.width)
            for y in range(self.height)
            if map2d.get_tile((x, y)).is_passable
        }
        self.reachable = {start} if start in self.passable else set()
        queue = deque(self.reachable)
        while queue:
            x, y = queue.popleft()
            for dx, dy in STEPS:
                nxt = (x + dx, y + dy)
                if (
                    nxt in self.passable
                    and nxt not in self.reachable
                    and (can_step is None or can_step((x, y), nxt))
                ):
                    self.reachable.add(nxt)
                    queue.append(nxt)

    def can_land(self, tile: Coordinates) -> bool:
        return (
            tile in self.reachable
            and tile not in self.exits
            and tile not in self.objects
        )

    def landing_tile(
        self,
        footprint: Iterable[Coordinates],
        near: Coordinates | None = None,
        *,
        max_radius: int = 3,
        what: str = "that",
    ) -> Coordinates:
        tiles = set(footprint)
        origin = near if near is not None else self.start
        for radius in range(1, max_radius + 1):
            ring = set()
            for x, y in tiles:
                for dx in range(-radius, radius + 1):
                    dy = radius - abs(dx)
                    for offset in {dy, -dy}:
                        ring.add((x + dx, y + offset))
            candidates = [tile for tile in ring - tiles if self.can_land(tile)]
            if candidates:
                return min(
                    candidates,
                    key=lambda tile: (
                        abs(tile[0] - origin[0]) + abs(tile[1] - origin[1]),
                        tile,
                    ),
                )
        raise LandingError(
            f"No reachable walkable tile near {what} on the map."
        )
