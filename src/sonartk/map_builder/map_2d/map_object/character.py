from sonartk.map_builder.map_2d.map_object import MapObject
from typing import Mapping, Optional

from sonartk.util import Coordinates, Direction


class Character(MapObject):
    def __init__(
        self,
        name: str,
        coordinates: Coordinates,
        directional_orientation: Direction,
        radius: int = 5,
        *,
        metadata: Optional[Mapping[str, object]] = None,
    ) -> None:
        super().__init__(name, coordinates, metadata=metadata)
        self.directional_orientation: Direction = directional_orientation
        self.radius: int = radius
