from importlib import import_module
from typing import TYPE_CHECKING, Any

__all__ = [
    "AmbientTileSoundConfig",
    "SideCue",
    "attach_side_cue",
    "nearest_by_side",
    "InputGate",
    "PauseCoordinator",
    "LandingError",
    "SafeLanding",
    "object_footprints",
    "exits_by_destination",
    "IntroGameAudioLifecycle",
    "MapSectionGate",
    "MapSectionTiles",
    "TerrainAudioProfile",
    "ProximityAudioController",
    "ProximityAudioEmitter",
    "recover_players_by_role",
    "WindowStateFlow",
    "bind_volume_hotkeys",
    "BuiltMapGridGame",
    "MapObjectCollectionSession",
    "MapObjectLifecycle",
    "MapExit",
    "MapExitRegistry",
    "MapPassage",
    "parse_map_passages",
    "expand_passages",
    "passage_exit_emitters",
    "MapSwitcher",
    "MessageActionState",
    "PagedTextState",
    "Dialogue",
    "DialogueChoice",
    "DialogueController",
    "DialogueError",
    "DialogueNode",
    "dialogue_from_dict",
    "register_npc",
    "COLLECTIBLE_CATEGORY",
    "Inventory",
    "WorldState",
    "placement_key",
    "remaining_map",
    "register_pickups",
    "MapGridGameBuilder",
    "MapSoundNavigationController",
    "SceneAudioState",
    "ScheduledSceneSounds",
    "ChannelVolume",
    "VolumeHotkeys",
    "bind_level_hotkeys",
    "InteractableObject",
    "MapInteractionController",
    "MapPlaySession",
    "MapDefinition",
    "MapObjectSpec",
    "ObjectSound",
    "LoadedMap",
    "load_map",
    "MapScreenController",
    "FlyoverConfig",
    "FlyoverController",
    "TerrainProfileError",
    "ObjectType",
    "ObjectTypeError",
    "load_object_types",
    "object_types_from_dict",
    "object_tile_name",
    "load_terrain_profiles",
    "terrain_profiles_from_dict",
    "terrain_tile_factory",
]

if TYPE_CHECKING:
    from sonartk.orchestration.map_inspection import (
        LandingError,
        SafeLanding,
        exits_by_destination,
        object_footprints,
    )
    from sonartk.orchestration.pause_coordinator import PauseCoordinator
    from sonartk.orchestration.directional_cue import (
        SideCue,
        attach_side_cue,
        nearest_by_side,
    )
    from sonartk.orchestration.map_passages import (
        MapPassage,
        expand_passages,
        parse_map_passages,
        passage_exit_emitters,
    )
    from sonartk.orchestration.object_types import (
        ObjectType,
        ObjectTypeError,
        load_object_types,
        object_tile_name,
        object_types_from_dict,
    )
    from sonartk.orchestration.terrain_profiles import (
        TerrainProfileError,
        load_terrain_profiles,
        terrain_profiles_from_dict,
        terrain_tile_factory,
    )
    from sonartk.orchestration.volume_levels import (
        ChannelVolume,
        VolumeHotkeys,
        bind_level_hotkeys,
    )
    from sonartk.orchestration.map_interaction import (
        InteractableObject,
        MapInteractionController,
    )
    from sonartk.orchestration.map_play_session import MapPlaySession
    from sonartk.orchestration.map_definition import (
        LoadedMap,
        MapDefinition,
        MapObjectSpec,
        ObjectSound,
        load_map,
    )
    from sonartk.orchestration.flyovers import (
        FlyoverConfig,
        FlyoverController,
    )
    from sonartk.orchestration.map_screen_controller import (
        MapScreenController,
    )
    from sonartk.orchestration.map_exits import (
        MapExit,
        MapExitRegistry,
        MapSwitcher,
    )
    from sonartk.orchestration.game_builder import (
        BuiltMapGridGame,
        MapGridGameBuilder,
    )
    from sonartk.orchestration.map_sound_navigation import (
        AmbientTileSoundConfig,
        MapSoundNavigationController,
        TerrainAudioProfile,
    )
    from sonartk.orchestration.audio_lifecycle import IntroGameAudioLifecycle
    from sonartk.orchestration.map_object_collection import (
        MapObjectCollectionSession,
    )
    from sonartk.orchestration.map_object_lifecycle import MapObjectLifecycle
    from sonartk.orchestration.message_action_state import MessageActionState
    from sonartk.orchestration.paged_text_state import PagedTextState
    from sonartk.orchestration.dialogue import (
        Dialogue,
        DialogueChoice,
        DialogueController,
        DialogueError,
        DialogueNode,
        dialogue_from_dict,
    )
    from sonartk.orchestration.npc import register_npc
    from sonartk.orchestration.inventory import (
        COLLECTIBLE_CATEGORY,
        Inventory,
        WorldState,
        placement_key,
        register_pickups,
        remaining_map,
    )
    from sonartk.orchestration.scene_audio_state import (
        SceneAudioState,
        ScheduledSceneSounds,
    )
    from sonartk.orchestration.audio_controls import bind_volume_hotkeys
    from sonartk.orchestration.input_gate import InputGate
    from sonartk.orchestration.proximity_audio import (
        ProximityAudioController,
        ProximityAudioEmitter,
    )
    from sonartk.orchestration.player_roles import recover_players_by_role
    from sonartk.orchestration.state_flow import WindowStateFlow
    from sonartk.orchestration.map_section_gate import (
        MapSectionGate,
        MapSectionTiles,
    )


_LAZY_MODULES = {
    "LandingError": "map_inspection",
    "SafeLanding": "map_inspection",
    "object_footprints": "map_inspection",
    "exits_by_destination": "map_inspection",
    "PauseCoordinator": "pause_coordinator",
    "SideCue": "directional_cue",
    "attach_side_cue": "directional_cue",
    "nearest_by_side": "directional_cue",
    "MapPassage": "map_passages",
    "parse_map_passages": "map_passages",
    "expand_passages": "map_passages",
    "passage_exit_emitters": "map_passages",
    "ObjectType": "object_types",
    "ObjectTypeError": "object_types",
    "load_object_types": "object_types",
    "object_types_from_dict": "object_types",
    "object_tile_name": "object_types",
    "TerrainProfileError": "terrain_profiles",
    "load_terrain_profiles": "terrain_profiles",
    "terrain_profiles_from_dict": "terrain_profiles",
    "terrain_tile_factory": "terrain_profiles",
    "bind_volume_hotkeys": "audio_controls",
    "MapObjectCollectionSession": "map_object_collection",
    "MapObjectLifecycle": "map_object_lifecycle",
    "BuiltMapGridGame": "game_builder",
    "MapGridGameBuilder": "game_builder",
    "MapExit": "map_exits",
    "MapExitRegistry": "map_exits",
    "MapSwitcher": "map_exits",
    "PagedTextState": "paged_text_state",
    "Dialogue": "dialogue",
    "DialogueChoice": "dialogue",
    "DialogueController": "dialogue",
    "DialogueError": "dialogue",
    "DialogueNode": "dialogue",
    "dialogue_from_dict": "dialogue",
    "register_npc": "npc",
    "COLLECTIBLE_CATEGORY": "inventory",
    "Inventory": "inventory",
    "WorldState": "inventory",
    "placement_key": "inventory",
    "remaining_map": "inventory",
    "register_pickups": "inventory",
    "MessageActionState": "message_action_state",
    "MapSoundNavigationController": "map_sound_navigation",
    "AmbientTileSoundConfig": "map_sound_navigation",
    "TerrainAudioProfile": "map_sound_navigation",
    "IntroGameAudioLifecycle": "audio_lifecycle",
    "SceneAudioState": "scene_audio_state",
    "ScheduledSceneSounds": "scene_audio_state",
    "InputGate": "input_gate",
    "ProximityAudioController": "proximity_audio",
    "ProximityAudioEmitter": "proximity_audio",
    "recover_players_by_role": "player_roles",
    "WindowStateFlow": "state_flow",
    "MapSectionGate": "map_section_gate",
    "MapSectionTiles": "map_section_gate",
    "ChannelVolume": "volume_levels",
    "VolumeHotkeys": "volume_levels",
    "bind_level_hotkeys": "volume_levels",
    "InteractableObject": "map_interaction",
    "MapInteractionController": "map_interaction",
    "MapPlaySession": "map_play_session",
    "MapDefinition": "map_definition",
    "MapObjectSpec": "map_definition",
    "ObjectSound": "map_definition",
    "LoadedMap": "map_definition",
    "load_map": "map_definition",
    "MapScreenController": "map_screen_controller",
    "FlyoverConfig": "flyovers",
    "FlyoverController": "flyovers",
}


def __getattr__(name: str) -> Any:
    module_name = _LAZY_MODULES.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = import_module(f"sonartk.orchestration.{module_name}")
    return getattr(module, name)
