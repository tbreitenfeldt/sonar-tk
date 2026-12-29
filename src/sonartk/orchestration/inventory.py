"""Items the player can pick up from a map and carry.

An item is an object type, shared by everything of its kind. A placement is
one authored object on one map. ``Inventory`` records the item keys carried
and ``WorldState`` the placements taken from the world; a game saves both.

Messages, sounds and menus are left to the game.
"""

from dataclasses import replace
from functools import partial
from typing import (
    Any,
    Callable,
    Collection,
    Hashable,
    Mapping,
    Optional,
    TypeVar,
)

from sonartk.orchestration.map_definition import LoadedMap, MapDefinition
from sonartk.orchestration.map_object_lifecycle import MapObjectLifecycle
from sonartk.orchestration.map_play_session import MapPlaySession
from sonartk.orchestration.object_types import ObjectType

COLLECTIBLE_CATEGORY = "collectible"

_Definition = TypeVar("_Definition", bound=MapDefinition)


def placement_key(map_key: Hashable, name: str) -> str:
    """Return the ID of the object ``name`` authored on a map."""
    return f"{map_key}:{name}"


def remaining_map(
    definition: _Definition,
    removed: Collection[str],
    *,
    category: Optional[str] = None,
) -> _Definition:
    """Return a map without the objects whose placements were removed.

    Give ``category`` to leave out only removed objects of that category.
    """
    names = {
        spec.name
        for spec in definition.objects
        if (category is None or spec.category == category)
        and placement_key(definition.key, spec.name) in removed
    }
    return replace(
        definition,
        document=replace(
            definition.document,
            objects=tuple(
                obj
                for obj in definition.document.objects
                if obj.name not in names
            ),
        ),
        objects=tuple(
            spec for spec in definition.objects if spec.name not in names
        ),
    )


class Inventory:
    """What the player carries, and every item the maps offer."""

    def __init__(
        self,
        definitions: Mapping[Any, MapDefinition],
        object_types: Mapping[str, ObjectType],
        *,
        category: str = COLLECTIBLE_CATEGORY,
        validate: Optional[Callable[[ObjectType], None]] = None,
    ) -> None:
        """Index the items placed on the maps.

        Args:
            definitions: Map definitions by map key.
            object_types: Object types by name. Those in ``category`` are
                the items that can be carried.
            category: The category that marks a map object as an item.
            validate: Raises ``ValueError`` for an item type that breaks
                the game's own rules.

        Raises:
            ValueError: A placed item has no item type, or ``validate``
                rejects one.
        """
        self.definitions = definitions
        self.object_types = object_types
        self.category = category
        self.validate = validate
        self.collected: list[str] = []
        self._catalog: dict[str, ObjectType] = {}
        self._placements: dict[str, str] = {}
        self.refresh()

    def refresh(self) -> None:
        """Rebuild indexes after map definitions or object types change."""
        items = {}
        for key, object_type in self.object_types.items():
            if object_type.category != self.category:
                continue
            if self.validate is not None:
                self.validate(object_type)
            items[key] = object_type
        placements: dict[str, str] = {}
        for map_key, definition in self.definitions.items():
            for spec in definition.objects:
                if spec.category != self.category:
                    continue
                if spec.type_key is None or spec.type_key not in items:
                    raise ValueError(
                        f"Collectible {spec.name!r} has no known item type."
                    )
                placements[placement_key(map_key, spec.name)] = spec.type_key
        self._catalog = items
        self._placements = placements

    def catalog(self) -> Mapping[str, ObjectType]:
        """Return the item types by item key."""
        return self._catalog

    def placements(self) -> Mapping[str, str]:
        """Return the item key of every authored placement ID."""
        return self._placements

    def restore(self, keys: tuple[str, ...]) -> None:
        """Replace what is carried, such as from a saved game."""
        if any(key not in self._catalog for key in keys):
            raise ValueError("The saved inventory contains an unknown item.")
        self.collected[:] = keys

    def add(self, key: str) -> None:
        """Carry one more of an item."""
        if key not in self._catalog:
            raise ValueError(f"Unknown collectible: {key}")
        self.collected.append(key)


class WorldState:
    """Persistent changes to authored world placements."""

    def __init__(self) -> None:
        self.removed: set[str] = set()

    def restore(self, keys: tuple[str, ...]) -> None:
        """Replace the removed placements, such as from a saved game."""
        self.removed = set(keys)


def register_pickups(
    loaded: LoadedMap,
    session: MapPlaySession,
    *,
    inventory: Inventory,
    world_state: WorldState,
    on_pickup: Optional[Callable[[str, str], None]] = None,
) -> None:
    """Let the player pick up each item on a map by interacting with it.

    A pickup adds the item to ``inventory``, records its placement in
    ``world_state`` and removes the object from the map. If removing it
    fails, nothing changes and the error is raised. Load the map through
    ``remaining_map`` so taken items stay gone.

    Args:
        loaded: The map being played.
        session: The session playing ``loaded``.
        inventory: Receives the item.
        world_state: Records the placement.
        on_pickup: Called as ``(object_name, item_key)`` after a pickup, to
            announce it.
    """
    lifecycle = MapObjectLifecycle(loaded, session)

    def pickup(name: str) -> bool:
        placement = placement_key(loaded.definition.key, name)
        item = inventory.placements()[placement]
        inventory.add(item)
        already_removed = placement in world_state.removed
        try:
            world_state.removed.add(placement)
            lifecycle.remove(name)
        except Exception:
            inventory.collected.pop()
            if not already_removed:
                world_state.removed.discard(placement)
            raise
        if on_pickup is not None:
            on_pickup(name, item)
        return True

    for spec in loaded.definition.objects:
        if spec.category == inventory.category:
            session.interaction.register_action(
                spec.name,
                spec.coordinates,
                partial(pickup, spec.name),
                footprint=spec.footprint,
            )
