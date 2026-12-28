from __future__ import annotations

from dataclasses import dataclass
from typing import (
    TYPE_CHECKING,
    Any,
    Callable,
    Generic,
    Optional,
    Self,
    Type,
    TypeVar,
)

from pyglet.window import key

from sonartk.ui.element.element import Element
from sonartk.util import Coordinates, Direction, speech_manager
from sonartk.util.key_handler import Key

if TYPE_CHECKING:
    from sonartk.ui.screen.screen import Screen


@dataclass
class Cell:
    value: str = ""


T = TypeVar("T")


class Grid(Element[str], Generic[T]):
    def __init__(
        self,
        parent: Element | Screen,
        label: str,
        height: int,
        width: int,
        cells: list[T] | None = None,
        cell_class: type = Cell,
        property_name: str = "value",
        speak_coordinates_on_change: bool = True,
        speak_value_on_change: bool = True,
        arrow_key_repeat_interval: float = 0.25,
    ) -> None:
        if height < 0:
            raise ValueError("rows cannot be less than 0")
        if width < 0:
            raise ValueError("columns cannot be less than 0")

        # Set attributes before super().__init__() since bind_keys() needs them
        self.height: int = height
        self.width: int = width
        self.cells: list[T] = cells if cells is not None else []
        self.cell_class: Type[T] = cell_class
        self.property_name: str = property_name
        self.speak_coordinates_on_change: bool = speak_coordinates_on_change
        self.speak_value_on_change: bool = speak_value_on_change
        self._arrow_key_repeat_interval: float = arrow_key_repeat_interval
        self.x: int = 0
        self.y: int = 0

        if cells is None or len(cells) == 0:
            self.cells = [self.cell_class() for c in range(width * height)]

        super().__init__(parent=parent, label=label, role="Grid", value=None)

        self.push_handlers(on_navigation=self.on_navigation)

    # override
    def bind_keys(self) -> None:
        """Bind directional keys used to navigate between grid cells."""
        self.key_handler.add_key_press(
            self.navigate_up,
            key.UP,
            key_repeat_interval=self.arrow_key_repeat_interval,
        )
        self.key_handler.add_key_press(
            self.navigate_down,
            key.DOWN,
            key_repeat_interval=self.arrow_key_repeat_interval,
        )
        self.key_handler.add_key_press(
            self.navigate_left,
            key.LEFT,
            key_repeat_interval=self.arrow_key_repeat_interval,
        )
        self.key_handler.add_key_press(
            self.navigate_right,
            key.RIGHT,
            key_repeat_interval=self.arrow_key_repeat_interval,
        )

    def navigate_up(self) -> bool:
        """Move one row up, or emit a border event at the top edge."""
        if (self.y + 1) < self.height:
            self.dispatch_event("on_navigation", self, Direction.UP)
        else:
            self.dispatch_event("on_border", self, Direction.UP)

        return True

    def navigate_down(self) -> bool:
        """Move one row down, or emit a border event at the bottom edge."""
        if (self.y - 1) >= 0:
            self.dispatch_event("on_navigation", self, Direction.DOWN)
        else:
            self.dispatch_event("on_border", self, Direction.DOWN)

        return True

    def navigate_left(self) -> bool:
        """Move one column left, or emit a border event at the left edge."""
        if (self.x - 1) >= 0:
            self.dispatch_event("on_navigation", self, Direction.LEFT)
        else:
            self.dispatch_event("on_border", self, Direction.LEFT)

        return True

    def navigate_right(self) -> bool:
        """Move one column right, or emit a border event at the right edge."""
        if (self.x + 1) < self.width:
            self.dispatch_event("on_navigation", self, Direction.RIGHT)
        else:
            self.dispatch_event("on_border", self, Direction.RIGHT)

        return True

    def on_navigation(self, grid: Self, direction: Direction) -> bool:
        """Apply movement, then optionally announce value and coordinates."""
        if direction == Direction.UP:
            self.y += 1
        elif direction == Direction.DOWN:
            self.y -= 1
        elif direction == Direction.LEFT:
            self.x -= 1
        elif direction == Direction.RIGHT:
            self.x += 1

        msg: str = ""
        if self.speak_value_on_change:
            msg += f"{self.value} "
        if self.speak_coordinates_on_change:
            msg += f"({self.x}, {self.y})"
        if msg:
            speech_manager.output(msg)

        return True

    def get_cell(self, coordinates: Coordinates) -> Optional[T]:
        """Return the cell at coordinates, or None when out of bounds."""
        x, y = coordinates
        if (x < self.width and x >= 0) and (y < self.height and y >= 0):
            return self.cells[y * self.width + x]

        return None

    def get_next_cell(
        self, direction: Direction
    ) -> tuple[Coordinates, Optional[T]]:
        """Return the next coordinates and cell for a movement direction."""
        coordinates: Coordinates = (0, 0)
        if direction == Direction.UP:
            coordinates = (self.x, self.y + 1)
            return (coordinates, self.get_cell(coordinates))
        elif direction == Direction.DOWN:
            coordinates = (self.x, self.y - 1)
            return (coordinates, self.get_cell(coordinates))
        elif direction == Direction.LEFT:
            coordinates = (self.x - 1, self.y)
            return (coordinates, self.get_cell(coordinates))
        elif direction == Direction.RIGHT:
            coordinates = (self.x + 1, self.y)
            return (coordinates, self.get_cell(coordinates))

        raise ValueError("Invalid Direction for get_next_cell")

    def add_row(self, row: list[T] | None = None) -> None:
        """Append a row to the grid, validating width compatibility."""
        new_row: list[T] = [] if row is None else row
        if row:
            if len(row) != self.width:
                raise ValueError(
                    "Length of pcell list must be equal to the existing grid width"
                )
        else:
            new_row = [self.cell_class() for c in range(self.width)]  # type: ignore[misc]

        self.cells.extend(new_row)
        self.height = len(self.cells)

    # override
    def setup(  # type: ignore[override]
        self,
        change_state: Callable[[str, Any], None],
        interrupt_speech: bool = False,
    ) -> bool:
        """Initialize the grid for focus and emit an initial change event."""
        super().setup(change_state, interrupt_speech)
        if not self.is_refocusing:
            self.dispatch_event("on_change", self)
        return True

    # override
    def reset(self) -> None:
        """Clear all grid state, including coordinates and cell storage."""
        self.x = 0
        self.y = 0
        self.width = 0
        self.height = 0
        self.cells = []

    @property
    def arrow_key_repeat_interval(self) -> float:
        """Return the repeat interval used for arrow-key navigation."""
        return self._arrow_key_repeat_interval

    @arrow_key_repeat_interval.setter
    def arrow_key_repeat_interval(
        self, arrow_key_repeat_interval: float
    ) -> None:
        """Return the repeat interval used for arrow-key navigation."""
        self._arrow_key_repeat_interval = arrow_key_repeat_interval
        self.key_handler.update_repeat_interval_for_key(
            key=Key(key.UP), key_repeat_interval=arrow_key_repeat_interval
        )
        self.key_handler.update_repeat_interval_for_key(
            key=Key(key.DOWN), key_repeat_interval=arrow_key_repeat_interval
        )
        self.key_handler.update_repeat_interval_for_key(
            key=Key(key.LEFT), key_repeat_interval=arrow_key_repeat_interval
        )
        self.key_handler.update_repeat_interval_for_key(
            key=Key(key.RIGHT), key_repeat_interval=arrow_key_repeat_interval
        )

    @property
    def current_cell(self) -> T:
        """Return the cell at the current cursor coordinates."""
        return self.cells[self.y * self.width + self.x]

    @property
    def current_coordinates(self) -> tuple[int, int]:
        """Return the current cursor coordinates as (x, y)."""
        return (self.x, self.y)

    @current_coordinates.setter
    def current_coordinates(self, coordinates: tuple[int, int]) -> None:
        """Return the current cursor coordinates as (x, y)."""
        x, y = coordinates
        if x >= self.width or x < 0:
            raise ValueError(f"x is out of bounds. x: {x} (0 - {self.width})")
        if y >= self.height or y < 0:
            raise ValueError("y is out of bounds. y: {y} (0 - {self.height})")

        self.x = x
        self.y = y

    # override
    @property
    def value(self) -> Optional[str]:
        """Return the configured property from the current cell as text."""
        return str(getattr(self.current_cell, self.property_name))

    # override
    @value.setter
    def value(self, value: str) -> None:
        """Return the configured property from the current cell as text."""
        setattr(self.current_cell, self.property_name, value)


Grid.register_event_type("on_border")
Grid.register_event_type("on_navigation")
