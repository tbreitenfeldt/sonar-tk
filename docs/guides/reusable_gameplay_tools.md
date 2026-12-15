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

For cues that follow the listener, `listener_space` can convert a world-space
offset to OpenAL listener-space coordinates (right, up, backward). These sources
remain stable while the listener moves, avoiding a momentary pan before the
cue updates. The application must keep the conversion consistent with the
listener's orientation; update the cue when that orientation changes.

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
