from __future__ import annotations

from typing import Callable, Optional

from sonartk.map_builder import MapTile
from sonartk.map_builder.map_2d.map_object import MapObject
from sonartk.orchestration.map_definition import LoadedMap, MapObjectSpec
from sonartk.orchestration.map_interaction import InteractableObject
from sonartk.orchestration.map_play_session import MapPlaySession
from sonartk.orchestration.object_types import object_tile_name
from sonartk.orchestration.proximity_audio import ProximityAudioEmitter
from sonartk.util import Coordinates


class MapObjectLifecycle:
    """Add and remove authored objects in an active map session.

    Each operation coordinates the map's object index, blocking tiles,
    interaction and proximity emitter. If a step fails, the earlier steps
    are undone and the error is raised. The one thing that cannot be undone
    is an audio player that was already stopped; a restored emitter gets a
    new player and resumes with the next position update.
    """

    def __init__(self, loaded: LoadedMap, session: MapPlaySession) -> None:
        if loaded.map2d is not session.map2d:
            raise ValueError("The session and loaded map do not match.")
        self.loaded = loaded
        self.session = session

    def add(self, spec: MapObjectSpec) -> MapObject:
        """Place a new object, its tiles, interaction and sound."""
        loaded = self.loaded
        session = self.session
        name = spec.name
        if name in loaded.objects:
            raise ValueError(f"Object {name!r} already exists.")
        self._check_placement(spec)

        undo: list[Callable[[], object]] = []
        obj = MapObject(name, spec.coordinates)
        underlay: dict[Coordinates, MapTile] = {}
        try:
            tiles = loaded.map2d
            if spec.blocking:
                underlay = {
                    coordinates: tiles.get_tile(coordinates)
                    for coordinates in spec.footprint
                }
                stamp = MapTile(object_tile_name(name), is_passable=False)
                tiles.set_tiles({tile: stamp for tile in spec.footprint})
                undo.append(lambda: tiles.set_tiles(underlay))
                self._register_sounds(spec, undo)
            tiles.register_map_object(obj)
            undo.append(lambda: tiles.remove_map_object(obj))
            if spec.sound is not None:
                emitter = ProximityAudioEmitter(
                    sound_path=spec.sound.sound_file,
                    source_coordinates=spec.coordinates,
                    max_distance_tiles=spec.sound.max_distance_tiles,
                    base_volume=spec.sound.volume,
                    footprint=spec.footprint,
                )
                session.objects.add(name, emitter)
                undo.append(lambda: session.objects.remove(name))
            if spec.description:
                session.interaction.add(
                    InteractableObject(
                        name,
                        spec.coordinates,
                        spec.description,
                        spec.footprint,
                    )
                )
                undo.append(lambda: session.interaction.remove(name))
        except Exception:
            self._rollback(undo)
            raise

        loaded.objects[name] = obj
        loaded.added_specs[name] = spec
        if spec.blocking:
            loaded.object_underlays[name] = underlay
        return obj

    def remove(self, name: str) -> MapObject:
        """Remove an object, its interaction and sound, restoring its tiles."""
        loaded = self.loaded
        session = self.session
        obj = loaded.objects[name]
        coordinates = obj.coordinates
        if coordinates is None:
            raise LookupError(f"Object {name!r} is not registered.")
        if loaded.map2d.get_map_object_at(coordinates) is not obj:
            raise LookupError(f"Object {name!r} is not registered.")
        spec = loaded.object_spec(name)
        if spec is None:
            raise LookupError(f"Object {name!r} has no map definition.")
        underlay = loaded.object_underlays.get(name, {})
        if spec.blocking:
            if set(underlay) != set(spec.footprint):
                raise ValueError(f"Object {name!r} has no complete underlay.")
            if any(
                loaded.map2d.get_tile(tile).name != object_tile_name(name)
                for tile in spec.footprint
            ):
                raise ValueError(f"Object {name!r} has changed tiles.")

        undo: list[Callable[[], object]] = []
        try:
            if name in session.objects.emitters:
                emitter = session.objects.remove(name)
                undo.append(lambda: session.objects.add(name, emitter))
            if session.interaction.contains(name):
                item = session.interaction.snapshot(name)
                action = session.interaction.action(name)
                session.interaction.remove(name)
                undo.append(
                    lambda: self._restore_interaction(
                        name, spec.coordinates, spec.footprint, item, action
                    )
                )
            loaded.map2d.remove_map_object(obj)
            undo.append(lambda: loaded.map2d.register_map_object(obj))
            if underlay:
                stamped = {
                    tile: loaded.map2d.get_tile(tile) for tile in underlay
                }
                loaded.map2d.set_tiles(underlay)
                undo.append(lambda: loaded.map2d.set_tiles(stamped))
        except Exception:
            self._rollback(undo)
            raise

        del loaded.objects[name]
        loaded.object_underlays.pop(name, None)
        loaded.added_specs.pop(name, None)
        return obj

    def _restore_interaction(
        self,
        name: str,
        coordinates: Coordinates,
        footprint: tuple[Coordinates, ...],
        item: Optional[InteractableObject],
        action: Optional[Callable[[], bool]],
    ) -> None:
        interaction = self.session.interaction
        if item is not None:
            interaction.add(item)
        if action is not None:
            interaction.register_action(
                name, coordinates, action, footprint=footprint
            )

    def _check_placement(self, spec: MapObjectSpec) -> None:
        loaded = self.loaded
        name = spec.name
        footprint = spec.footprint or (spec.coordinates,)
        if spec.coordinates not in footprint:
            raise ValueError(f"Object {name!r} must cover its coordinates.")
        taken = {
            tile
            for other in (
                *loaded.definition.objects,
                *loaded.added_specs.values(),
            )
            if other.name in loaded.objects
            for tile in (other.footprint or (other.coordinates,))
        }
        exits = {item.coordinates for item in loaded.definition.exits}
        player = self.session.grid.current_coordinates
        document = loaded.definition.document
        for tile in footprint:
            if not document.contains(tile):
                raise ValueError(
                    f"Object {name!r} covers {tile}, outside the map."
                )
            if tile in taken:
                raise ValueError(f"Object {name!r} overlaps another object.")
            if tile in exits:
                raise ValueError(f"Object {name!r} covers an exit at {tile}.")
            if spec.blocking and tile == player:
                raise ValueError(f"Object {name!r} covers the player.")
        if spec.blocking and any(
            loaded.map2d.get_tile(tile).name.startswith(object_tile_name(""))
            for tile in footprint
        ):
            raise ValueError(f"Object {name!r} overlaps a blocking object.")

    def _register_sounds(
        self, spec: MapObjectSpec, undo: list[Callable[[], object]]
    ) -> None:
        navigation = self.session.navigation
        tile_name = object_tile_name(spec.name)
        if spec.collision_sound is not None:
            navigation.sound_map[tile_name] = spec.collision_sound
            undo.append(lambda: navigation.sound_map.pop(tile_name, None))
        if spec.side_sounds:
            sides = dict(navigation.blocked_side_sounds)
            sides[tile_name] = spec.side_sounds
            navigation.blocked_side_sounds = sides
            undo.append(lambda: sides.pop(tile_name, None))

    @staticmethod
    def _rollback(undo: list[Callable[[], object]]) -> None:
        for step in reversed(undo):
            try:
                step()
            except Exception:
                continue
