# Reusable gameplay tools

These APIs compose with an existing game; they do not choose its menus,
save schema, audio assets, or map rules. Examples below use application
objects such as `session` and `window` that you create separately.

## Scheduling and scene audio

`PausableClock` owns a pyglet clock whose time excludes paused intervals.
Call `tick()` regularly from the normal, unpaused application event loop.
Schedule gameplay callbacks on its `clock`, not on pyglet's default clock,
if they must stop during a pause:

```python
from sonartk.orchestration import FlyoverConfig, FlyoverController
from sonartk.util import PausableClock

game_clock = PausableClock()
birds = FlyoverController(
    FlyoverConfig(
        moving_sound="audio/wings.wav",
        call_sounds=("audio/call.wav",),
    ),
    scheduler=game_clock.clock,
)
birds.start()

def on_frame(dt):
    game_clock.tick()

# Register on_frame with the application's normal frame loop.
# Stop flyovers when their map or scene is left:
# birds.stop()
```

`FlyoverController` defaults to pyglet's clock when no scheduler is supplied.
Use `birds.players()` to include its currently active players when pausing
audio; call `follow_listener()` after moving the listener.

For applications that need motion information, `FlyoverController` accepts an
optional `on_velocity(players, velocity)` callback. The velocity is relative
to the listener, in map units per second, and does not include translations
caused by `follow_listener()`. It is reported for the wings and active calls
at spawn and during position updates, then set to zero when the flight ends
or is stopped. Applications decide whether and how to use it for audio.
With a custom sound service, pass its `resolve_recovered_player` method as
`resolve_player` if it can replace players during device recovery.

For scene audio, `ScheduledSceneSounds` polls completion on the supplied
scheduler. Its `play_sound` is compatible with `SceneAudioState`:

```python
from sonartk.orchestration import SceneAudioState, ScheduledSceneSounds

scene_sounds = ScheduledSceneSounds(game_clock.clock, poll_interval=0.01)
scene = SceneAudioState(
    window=window,
    scene_sound="audio/intro.wav",
    scene_player=intro_player,
    next_state_key="map",
    sound_service=scene_sounds,
)
```

Cancel polling when the scene exits or is skipped: `scene_sounds.cancel()`.
Cancelling polling does not stop the player; scene or application policy owns
that decision. Starting a new sound cancels the previous completion poll.
The playback service's returned player is available as `active_player` and
may differ from the player supplied after audio-device recovery.

## Doppler effect

`DopplerController` applies motion to selected positional players; it does not
change global audio settings or affect other sounds. The application supplies
velocities and decides which sounds should receive the effect. It works with
any source exposing a writable three-component `velocity`, not only SonarTk
players.

```python
from sonartk.sound import DopplerController, DopplerSettings, sound_manager

doppler = DopplerController(
    DopplerSettings(enabled=True, strength=1.0, max_speed=100.0),
    resolve_player=sound_manager.resolve_recovered_player,
)

# Update a stationary world object while the listener moves:
boat = doppler.apply(boat, listener_velocity=listener_velocity)

# Update a moving source, with both velocities in the same coordinate system:
bird = doppler.apply(
    bird,
    source_velocity=bird_velocity,
    listener_velocity=listener_velocity,
)

# Sources with the same motion can be updated together. Keep the returned
# players: audio-device recovery may have replaced the originals.
birds = doppler.apply_many(birds, source_velocity=relative_bird_velocity)

# Clear motion on stop, pause, map exit, or before reusing a source.
birds = doppler.clear_many(birds)
boat = doppler.apply(boat)
```

For a map, update every positional object player as the listener moves,
including players created later. Apply separately to objects with different
source velocities. The controller does not track objects, infer velocity from
positions, schedule updates, or automatically clear players. For grid-based
movement, the game can derive velocity from displacement divided by the
movement interval and clear it when movement stops. A flyover's `on_velocity`
callback already reports velocity **relative** to the listener: pass it as
`source_velocity` with the default zero `listener_velocity`, rather than
subtracting the listener twice. Resolve and retain replacement players when
your own code stores them; pass a custom sound service's recovery resolver
if it can replace players. SonarTk restores active players' source velocity
when recovering from an audio-device change.

All velocities must be finite three-component vectors in units per second,
using the same axes as the audio source's position. Convert world-space motion
to listener-space axes for listener-relative sources. The backend listener's
velocity must remain zero: this controller applies `(source - listener)` to
each selected source, approximating the Doppler effect without changing
listener-relative cues or other unselected audio. This approximation is not
the exact independent source-and-listener Doppler equation.

`strength` scales relative velocity; `max_speed` caps its magnitude while
preserving direction. Choose a cap below the backend's speed of sound, in the
same units; the controller does not configure the backend's speed of sound or
global Doppler factor. For runtime changes, replace `doppler.settings` with a
new `DopplerSettings` and reapply motion to all affected sources. Disabling
the controller sets velocity to zero on the next application; it does not
automatically visit previously updated players. Alternatively, clear them
explicitly with `clear_many`. Invalid settings, vectors, or overflowing
relative speeds raise `ValueError` for non-finite numbers or invalid lengths.

## Pausing gameplay

`PauseCoordinator` pauses the clock, active gameplay key handlers, and
currently playing audio. Pause-menu handlers and UI sounds should not be in
these collections:

```python
from sonartk.orchestration import PauseCoordinator

pause = PauseCoordinator(game_clock)

def open_pause():
    players = [*gameplay_players, *birds.players()]
    pause.pause(gameplay_handlers, players)
    show_pause_menu()

def resume_game():
    close_pause_menu()
    pause.resume()

def leave_game():
    close_pause_menu()
    pause.abandon()
    # Release the old map and enter the main menu.
```

`resume()` reactivates only handlers and players that the coordinator
actually paused. Duplicate players are handled once. `abandon()` stops paused
players and resumes the clock without reactivating discarded handlers.
These operations are idempotent while already paused or already resumed.
The application still owns menu navigation, volume, and state transitions.
`sonartk.sound.paused_audio.PausedAudio` is also available for audio-only
pause/resume/stop coordination.
Paused players are restored in a paused state after output-device recovery.
After a device rebuild, recovered sound effects resume from the beginning
rather than their previous playback position.
If you use a custom `SoundManager`, pass its `resolve_recovered_player`
method to `PauseCoordinator(..., resolve_player=...)` so resume and abandon
follow replacement players.

## Single-slot saves and storage

`SaveStore` provides bounded reads and atomic file replacement, while the
application owns its snapshot, validation, versioning, migration, and codec:

```python
from pathlib import Path
from sonartk.util import SaveStore

store = SaveStore(
    Path("save.dat"),                 # choose a writable application path
    encode=encode_snapshot,           # snapshot -> bytes
    decode=decode_validated_snapshot, # bytes -> snapshot, or raise
    max_bytes=65536,                  # limit applies to encoded bytes
)

if store.exists():
    snapshot = store.load()

store.save(snapshot)
```

The path can be beside a portable executable or in per-user application data;
SonarTk does not choose or migrate it. Validate every field and schema version
in the decoder, treat the file as untrusted, and report load or validation
errors rather than silently replacing a damaged save. `load()` propagates
missing-file, I/O, codec, and `FileTooLargeError` failures. A failed atomic
replacement leaves the previous file intact, subject to filesystem semantics;
this is not a guarantee against every power-loss scenario.

`AtomicFileStore` exposes `exists()`, `read(max_bytes)`, and `write(bytes)`
for applications that need raw bounded storage. `SaveStore` uses it
internally. Neither class encrypts or authenticates data. If a game chooses
authenticated encryption, keep its format and key policy in its codec: a key
bundled with a desktop game only deters casual editing and cannot prevent
the player from modifying saves.

## Map movement and audio lifecycle hooks

Register independent behaviors without replacing `on_move_success`:

```python
def before_move(coordinates, tile):
    update_game_specific_movement(coordinates, tile)

def after_move(coordinates, tile):
    update_game_specific_audio(coordinates, tile)

def stop_extra_audio():
    extra_audio.stop()

session.add_move_listener(before_move, before_callback=True)
session.add_move_listener(after_move)
session.add_stop_audio_listener(stop_extra_audio)

# To detach:
session.remove_move_listener(before_move)
session.remove_move_listener(after_move)
session.remove_stop_audio_listener(stop_extra_audio)
```

Before-listeners run newest first, then the original `on_move_success`, then
after-listeners in registration order. Stop listeners run newest first each
time `stop_audio()` is called, so they should tolerate repeated calls.
Removing an unregistered listener raises `ValueError`.

`ProximityAudioController` retains replacement players returned by its sound
service and resolves device-recovery replacements before updating or
stopping them. When using a custom sound service that replaces players, pass
its resolver as `resolve_player`.

## Directional terrain cues

`SideCue` plays up to four positional loops for the nearest matching tile
north, south, east, and west. `attach_side_cue` initializes it immediately,
updates it after successful movement, and stops it with the session:

```python
from sonartk.orchestration import SideCue, attach_side_cue

cue = SideCue(
    session,
    sound="audio/water.wav",
    range_tiles=8,
    matches=lambda tile: tile.name == "water",
    volume_at=lambda distance: max(0.0, 1.0 - distance / 8),
    rolloff=0.0,
    channel="ambience",
)
attach_side_cue(session, cue)
```

Pass `pitches` and `gains` keyed by `"north"`, `"south"`, `"east"`, or
`"west"` for per-side adjustments. `off_axis_penalty` attenuates diagonal
matches in tile-distance units. Coordinates in `skip` are not matched and
hide straight-line tiles behind them; `include_boundary=True` treats map
edges as matches. `nearest_by_side` exposes the same search without creating
players. A stopped cue cannot be restarted; create a new cue for a new
session. The application supplies its terrain matching and sound policy.

`attach_side_cue` also registers the cue's players with the session, so they
appear in `session.audio_players()`, for example to pause them all with a
menu. Register any other map sound source the same way:

```python
session.register_players(lambda: (footstep_effect_player,))
```

The provider is called each time, so players replaced after audio-device
recovery are picked up.

For cues that follow the listener, `listener_space` can convert a world-space
offset to OpenAL listener-space coordinates (right, up, backward). These sources
remain stable while the listener moves, avoiding a momentary pan before the
cue updates. The application must keep the conversion consistent with the
listener's orientation; update the cue when that orientation changes.

## Dialogue and non-player characters

`dialogue_from_dict` turns data, usually from JSON, into a branching
conversation. Each node has spoken `pages` and optional `choices`; a node
without choices, or a choice without `goto`, ends the talk. `register_npc`
lets the player start it by interacting with the character's tile:

```python
from sonartk.orchestration import dialogue_from_dict, register_npc

dialogue = dialogue_from_dict({
    "start": "hello",
    "nodes": {
        "hello": {
            "pages": ["Fine day for it."],
            "choices": [
                {"text": "Ask about the sea", "goto": "sea"},
                {"text": "Say goodbye"},
            ],
        },
        "sea": {"pages": ["Rough past the point."]},
    },
})
register_npc(
    session,
    name="fisherman",
    coordinates=(6, 3),
    dialogue=dialogue,
    speaker="Silas",
    introduction="Silas, fisherman",
)
```

Nothing is muted unless the game asks. Pass `mute` the sounds to silence for
the length of a talk, as object sound keys, players, or both. Sounds that
were playing are paused and resume when the talk ends. A key with no object
sound is logged as a warning and ignored:

```python
register_npc(
    session,
    name="fisherman",
    coordinates=(6, 3),
    dialogue=dialogue,
    speaker="Silas",
    mute=["fisherman", "campfire"],
)
```

Pass a callable instead to choose the sounds when the talk starts, such as
players created after the character is registered:
`mute=lambda: ["fisherman", *wall_cue.players]`. Map exit and door sounds are
keyed with `EXIT_EMITTER_PREFIX` from
`sonartk.orchestration.proximity_audio`. Use `on_start` and `on_end` for
anything else, such as lowering music, and `DialogueController` directly for
conversations that are not tied to a map character.

## Items and inventory

Object types in the `collectible` category are items, and each map object of
such a type is one placement of it. `Inventory` records the items carried and
`WorldState` the placements taken; save `inventory.collected` and
`world_state.removed`, and give them back with each `restore`.

`register_pickups` lets the player take an item by interacting with it.
Either everything changes (inventory, world state and map) or nothing does.
The game decides what is said or played through `on_pickup`:

```python
from sonartk.orchestration import (
    Inventory,
    MapScreenController,
    WorldState,
    register_pickups,
    remaining_map,
)

inventory = Inventory(definitions, object_types)
world_state = WorldState()

controller = MapScreenController(
    window,
    definitions,
    terrain_audio_profiles=profiles,
    tile_factory=tile_factory,
    # Keeps taken items gone when a map is entered again.
    prepare_definition=lambda definition: remaining_map(
        definition, world_state.removed
    ),
)

# For each new session, with its loaded map:
register_pickups(
    loaded,
    session,
    inventory=inventory,
    world_state=world_state,
    on_pickup=lambda name, item: announce(f"Picked up {name}."),
)
```

Pass `validate` to `Inventory` to reject item types that break the game's own
rules, such as one without a collision sound, and `category` to use another
category name. `remaining_map` leaves out every placement in
`world_state.removed`, whatever its category.

## Developer map inspection

Use the map definition helpers to inspect exits and object footprints, then
construct a `SafeLanding` snapshot for development teleport or placement:

```python
from sonartk.orchestration import (
    LandingError, SafeLanding, exits_by_destination, object_footprints,
)

groups = exits_by_destination(definition)
footprints = object_footprints(definition)  # (object spec, coordinates)
layout = SafeLanding(
    map2d,
    definition.start,
    exits=(exit.coordinates for exit in definition.exits),
    objects=(tile for _, footprint in footprints for tile in footprint),
    can_step=game_can_step,  # optional; e.g. enforce elevation limits
)

try:
    destination = layout.landing_tile(
        footprints[0][1], near=current_coordinates, max_radius=3, what="object"
    )
except LandingError:
    report_no_safe_landing()
```

Reachability is computed from passable tiles and `can_step` using cardinal
steps. Exits and object tiles are excluded as landing positions but do not
themselves block the reachability search. `can_land(tile)` checks a specific
position; `landing_tile` searches outward from the supplied footprint and
raises `LandingError` if no candidate is found. The layout is a snapshot:
rebuild it when the map or movement restrictions change.
