from typing import Mapping, Optional

from sonartk.util import Coordinates


class MapObject:
    def __init__(
        self,
        name: str,
        coordinates: Optional[Coordinates],
        *,
        metadata: Optional[Mapping[str, object]] = None,
    ) -> None:
        self.name: str = name
        self.coordinates: Optional[Coordinates] = coordinates
        self.metadata: dict[str, object] = dict(metadata or {})
