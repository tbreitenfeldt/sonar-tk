from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Iterable, Optional, Protocol, Sequence

from pyglet.window import key

from sonartk.orchestration.paged_text_state import PagedTextState
from sonartk.orchestration.state_flow import WindowStateFlow
from sonartk.ui.window import Window
from sonartk.util import Coordinates, Direction

DEFAULT_INTERACT_KEYS: tuple[int, ...] = (key.RETURN, key.ENTER, key.SPACE)


_STEP: dict[Direction, Coordinates] = {
    Direction.UP: (0, 1),
    Direction.DIAGONAL_UPPER_RIGHT: (1, 1),
    Direction.RIGHT: (1, 0),
    Direction.DIAGONAL_LOWER_RIGHT: (1, -1),
    Direction.DOWN: (0, -1),
    Direction.DIAGONAL_LOWER_LEFT: (-1, -1),
    Direction.LEFT: (-1, 0),
    Direction.DIAGONAL_UPPER_LEFT: (-1, 1),
}


class _GridLike(Protocol):
    current_coordinates: Coordinates
    key_handler: Any


@dataclass(frozen=True)
class InteractableObject:
    """An object the player can examine, and what is said about it."""

    name: str
    coordinates: Coordinates
    pages: tuple[str, ...]
    footprint: tuple[Coordinates, ...] = ()


def tile_distance(first: Coordinates, second: Coordinates) -> int:
    """Return the Chebyshev distance, so diagonal neighbors are 1 away."""
    return max(abs(first[0] - second[0]), abs(first[1] - second[1]))


class MapInteractionController:
    """Lets the player examine nearby objects from a map grid.

    Each object with a description becomes a ``PagedTextState`` registered
    on the window. Pressing an interact key on the grid transitions to the
    state of the nearest object within reach; after the last page the
    state returns to ``return_state_key``, the map. Objects without pages
    are ignored.

    Args:
        window: Window that owns the states.
        grid: Map grid; supplies the player position and key handling.
        return_state_key: State to return to after a description.
        objects: Objects that may be examined.
        keys: Keys that examine an object and also page through the text.
        reach_tiles: How far away an object can be examined.
        on_page_change: Called as ``(state, page_index)`` when a
            description advances, for example to play a paging sound.
        facing: Returns the direction the player faces. When given, an
            object can only be examined from a tile it is in line with,
            within ``reach_tiles`` in that direction. Without it any object
            within ``reach_tiles`` in any direction can be examined.
        shared_descriptions: Reuse one text state for all descriptions.
            Defaults to false to retain the per-object state keys.
    """

    def __init__(
        self,
        *,
        window: Window,
        grid: _GridLike,
        return_state_key: str,
        objects: Iterable[InteractableObject],
        keys: Sequence[int] = DEFAULT_INTERACT_KEYS,
        reach_tiles: int = 1,
        on_page_change: Optional[Callable[[PagedTextState, int], None]] = None,
        facing: Optional[Callable[[], Optional[Direction]]] = None,
        shared_descriptions: bool = False,
    ) -> None:
        self.facing = facing
        self.window = window
        self.grid = grid
        self.reach_tiles = reach_tiles
        self.state_keys: dict[str, str] = {}
        self._return_state_key = return_state_key
        self._keys = keys
        self._on_page_change = on_page_change
        self._shared_descriptions = shared_descriptions
        self._coordinates: dict[str, tuple[Coordinates, ...]] = {}
        self._by_tile: dict[Coordinates, set[str]] = {}
        self._actions: dict[str, Callable[[], bool]] = {}
        self._pages: dict[str, tuple[str, ...]] = {}
        self._shared_state: Optional[PagedTextState] = None

        for item in objects:
            self.add(item)
        for binding in keys:
            grid.key_handler.add_key_press(self.interact, binding)

    def release(self) -> None:
        """Remove the description states this controller registered."""
        for state_key in set(self.state_keys.values()):
            self.window.remove(state_key)
        self.state_keys.clear()
        self._coordinates.clear()
        self._by_tile.clear()
        self._actions.clear()
        self._pages.clear()
        self._shared_state = None

    def add(self, item: InteractableObject) -> None:
        """Register an object; one without pages is ignored."""
        if not item.pages:
            return
        if item.name in self._coordinates:
            raise ValueError(f"Duplicate interactable: {item.name}")
        state_key = (
            f"{self._return_state_key}:describe"
            if self._shared_descriptions
            else f"{self._return_state_key}:describe:{item.name}"
        )
        if state_key not in self.state_keys.values():
            state = PagedTextState(
                window=self.window,
                pages=item.pages,
                next_state_key=self._return_state_key,
                continue_keys=self._keys,
            )
            if self._on_page_change is not None:
                state.push_handlers(on_page_change=self._on_page_change)
            WindowStateFlow(self.window).add(state_key, state)
            if self._shared_descriptions:
                self._shared_state = state
        self.state_keys[item.name] = state_key
        self._pages[item.name] = item.pages
        self._index(item.name, item.footprint or (item.coordinates,))

    def snapshot(self, name: str) -> Optional[InteractableObject]:
        """Describe a registered object so it can be added back later."""
        if name not in self._pages:
            return None
        tiles = self._coordinates[name]
        return InteractableObject(name, tiles[0], self._pages[name], tiles)

    def action(self, name: str) -> Optional[Callable[[], bool]]:
        """Return the action registered for an object, if any."""
        return self._actions.get(name)

    def _index(self, name: str, coordinates: tuple[Coordinates, ...]) -> None:
        self._coordinates[name] = coordinates
        for tile in coordinates:
            self._by_tile.setdefault(tile, set()).add(name)

    def register_action(
        self,
        name: str,
        coordinates: Coordinates,
        action: Callable[[], bool],
        *,
        footprint: tuple[Coordinates, ...] = (),
    ) -> None:
        """Register an action, optionally replacing an object's description."""
        tiles = footprint or (coordinates,)
        if name in self._actions:
            raise ValueError(f"Action already registered: {name}")
        if name in self._coordinates:
            if self._coordinates[name] != tiles:
                raise ValueError(
                    f"Coordinates differ for interactable: {name}"
                )
        else:
            self._index(name, tiles)
        self._actions[name] = action

    def remove(self, name: str) -> None:
        """Remove an interactable and release its description state."""
        tiles = self._coordinates.pop(name)
        for tile in set(tiles):
            names = self._by_tile[tile]
            names.remove(name)
            if not names:
                del self._by_tile[tile]
        self._actions.pop(name, None)
        self._pages.pop(name, None)
        state_key = self.state_keys.pop(name, None)
        if state_key is not None and state_key not in self.state_keys.values():
            self.window.remove(state_key)
            self._shared_state = None

    def contains(self, name: str) -> bool:
        """Return whether an interactable is currently registered."""
        return name in self._coordinates

    def nearest(self) -> Optional[str]:
        """Return the name of the closest object within reach, if any."""
        position = self.grid.current_coordinates
        x, y = position
        candidates: set[str] = set()
        for dx in range(-self.reach_tiles, self.reach_tiles + 1):
            for dy in range(-self.reach_tiles, self.reach_tiles + 1):
                candidates.update(self._by_tile.get((x + dx, y + dy), ()))
        reachable = (
            (distance, name)
            for name in candidates
            if (distance := self._distance(position, self._coordinates[name]))
            is not None
            and distance <= self.reach_tiles
        )
        return min(reachable, default=(0, None))[1]

    def _distance(
        self, position: Coordinates, tiles: tuple[Coordinates, ...]
    ) -> Optional[int]:
        """Steps to the object, or None when the player is not facing it."""
        if self.facing is None:
            return min(tile_distance(position, tile) for tile in tiles)
        direction = self.facing()
        if direction not in _STEP:
            return None
        dx, dy = _STEP[direction]
        for steps in range(1, self.reach_tiles + 1):
            if (position[0] + dx * steps, position[1] + dy * steps) in tiles:
                return steps
        return None

    def interact(self) -> bool:
        """Describe the nearest object in reach; always handles the key."""
        name = self.nearest()
        if name is not None:
            if name in self._actions:
                return self._actions[name]()
            if self._shared_state is not None:
                self._shared_state.pages = self._pages[name]
            self.window.transition_to(self.state_keys[name])
        return True
