from typing import Any, Optional, TextIO
import sys

import pyglet.window
from pyglet.event import EventDispatcher
from pyglet.window import key

from sonartk.sound import sound_manager
from sonartk.ui.ui_component import UIComponent
from sonartk.util.state import State
from sonartk.util.state_machine import EmptyState, StateMachine
from sonartk.util.key_handler import KeyHandler
from sonartk.util import speech_manager

pyglet.options.debug_gl = False
pyglet.options.shadow_window = False


class Window(UIComponent, EventDispatcher):
    def __init__(
        self,
        caption: str = "",
        escapable: bool = False,
        parent: Optional["Window"] = None,
        close_children_on_close: bool = True,
        debug_mode: bool = False,
        debug_stream: Optional[TextIO] = None,
    ):
        self.escapable: bool = escapable
        super().__init__(parent)
        self.close_children_on_close: bool = close_children_on_close
        self.children: list["Window"] = []
        self.state_machine: StateMachine = StateMachine()
        self.position: int = 0
        self._start_state_key: Optional[str] = None
        self.key_handler: KeyHandler = KeyHandler()
        self._caption: str = caption
        self.is_open: bool = False
        self._window_base_handler_count: int = 0
        self.debug_mode: bool = debug_mode
        self._debug_stream: Optional[TextIO] = debug_stream

        if self.debug_mode:
            self._debug_log(
                "Debug mode enabled - handler stack validation active"
            )
            # Register state transition callback for debug logging
            self.state_machine.set_transition_callback(
                self._on_state_transition
            )

        # Register with parent if provided
        if parent is not None:
            parent.children.append(self)

        self.bind_keys()

    def bind_keys(self) -> None:
        """Register window-level keyboard shortcuts and escape behavior."""
        if not self.escapable:
            # Remove pyglet default behavior of closing on escape
            self.key_handler.add_key_press(lambda: True, key.ESCAPE)

        self.key_handler.add_key_press(self.close, key.W, [key.MOD_CTRL])

    def open_window(
        self,
        caption: str = "",
        width: int = 640,
        height: int = 480,
        fullscreen: bool = False,
        speak_current_element_on_window_focus: bool = True,
        monitor_audio_device: bool = True,
    ) -> None:
        """Create, initialize, and start the pyglet event loop for this window.

        With ``monitor_audio_device`` (the default), audio follows the
        output device automatically when headphones are plugged in or
        removed, unless monitoring was already configured.
        """
        if not caption and not self._caption:
            raise ValueError("No caption was set for the window")
        if caption:
            self._caption = caption

        self.pyglet_window = pyglet.window.Window(  # type: ignore[abstract]
            caption=self._caption,
            width=width,
            height=height,
            fullscreen=fullscreen,
            visible=False,
        )

        self.push_window_handlers(on_close=self.close)
        self.push_window_handlers(self.key_handler)
        self._window_base_handler_count = 2

        if speak_current_element_on_window_focus:
            self.push_window_handlers(on_activate=self.on_window_activate)
            self._window_base_handler_count += 1

        self.dispatch_event("on_open", self)
        pyglet.clock.schedule_interval(self.update, 0.01)
        self.setup()
        self.pyglet_window.set_visible()
        if monitor_audio_device:
            sound_manager.ensure_output_device_watch(
                status_callback=lambda message: speech_manager.output(
                    message, interrupt=False
                )
            )
        pyglet.app.run()

    def on_window_activate(self) -> bool:
        """Handle window activation - announce the currently focused element."""
        if self.is_open:
            path = self._focus_path()
            for index, state in enumerate(path):
                refocus = getattr(state, "refocus", None)
                if callable(refocus):
                    change_state = self.transition_to
                    if index:
                        machine = getattr(
                            path[index - 1], "state_machine", None
                        )
                        if isinstance(machine, StateMachine):
                            change_state = machine.transition_to

                    def announce(_dt: float) -> None:
                        current_path = self._focus_path()
                        if len(path) == len(current_path) and all(
                            old is current
                            for old, current in zip(path, current_path)
                        ):
                            refocus(change_state)

                    # Let the screen reader announce the native window title first.
                    pyglet.clock.schedule_once(announce, 0.25)
                    break
            return True

        self.is_open = True
        return False

    def focus_state(self) -> State:
        """Return the active root state used for window-focus announcements."""
        return self.state_machine.current_state

    def _focus_path(self) -> list[State]:
        path: list[State] = []
        current: object = self.focus_state()
        while isinstance(current, State) and all(
            current is not item for item in path
        ):
            path.append(current)
            current = getattr(current, "active_element", None)
        return path

    def setup(self) -> None:
        """Schedule initial state activation after the window opens."""
        # Delay initial state setup to reduce title speech interrupting first
        # focused-element speech when the window opens.
        pyglet.clock.schedule_once(
            lambda dt: self.activate_current_state(), 0.25
        )

    def update(self, delta_time: float) -> None:
        """Dispatch update events and advance the active state each frame."""
        self.dispatch_event("on_update", self, delta_time)
        self.state_machine.update(delta_time)

    def add(self, key: str, state: State) -> None:
        """Register a named state in this window's state machine."""
        self.state_machine.add(key, state)

    def remove(self, key: str) -> Optional[State]:
        """Remove and return a previously registered state by key."""
        removed_state = self.state_machine.remove(key)
        if removed_state is not None and self._start_state_key == key:
            self._start_state_key = None
        return removed_state

    def set_start_state(self, key: str) -> None:
        """Set the state key that should be activated first by setup.

        This avoids callers depending on internal state order or key index math.
        If states already exist, the key is validated immediately.
        """
        self.state_machine.set_start_state_key(key)
        self._start_state_key = key

    def transition_to(self, key: str, *args: Any, **kwargs: Any) -> None:
        """Switch to another registered state, forwarding optional arguments."""
        self.state_machine.transition_to(key, *args, **kwargs)

    def get_window(self) -> "Window":
        """Return this window (base case for parent chain traversal)."""
        return self

    def push_window_handlers(self, *args: Any, **kwargs: Any) -> None:
        """Push one or more event handlers onto the pyglet handler stack."""
        for handler in args:
            if isinstance(handler, KeyHandler):
                handler.reset_transient_state()

        for handler in kwargs.values():
            if isinstance(handler, KeyHandler):
                handler.reset_transient_state()

        self.pyglet_window.push_handlers(*args, **kwargs)

    def pop_window_handlers(self, *args: Any, **kwargs: Any) -> None:
        """
        Pop a handler from the event stack.

        Raises:
            RuntimeError: If attempting to pop from an empty stack
        """
        if len(self.pyglet_window._event_stack) == 0:
            raise RuntimeError(
                "Attempted to pop handler from empty stack! "
                "More pops than pushes detected. This usually means "
                "a state's exit() method is popping handlers it didn't push."
            )
        self.pyglet_window.pop_handlers()

    def get_handler_stack_size(self) -> int:
        """Get the current number of handlers on the event stack."""
        return len(self.pyglet_window._event_stack)

    def check_handler_leaks(
        self, expected_count: Optional[int] = None
    ) -> None:
        """
        Check for handler leaks and log warnings.

        Args:
            expected_count: Number of handlers expected to be on the stack.
                If not provided, uses this window's baseline handler count
                captured during open_window(). If baseline is unavailable,
                falls back to 3.

        Call this in development/debug mode after state transitions to
        detect states that forgot to pop their handlers.
        """
        expected = expected_count
        if expected is None:
            expected = (
                self._window_base_handler_count
                if self._window_base_handler_count > 0
                else 3
            )

        actual = self.get_handler_stack_size()
        if actual > expected:
            leaked = actual - expected
            self._debug_log(
                f"WARNING: Possible handler leak detected! "
                f"Expected {expected} handlers, found {actual} "
                f"({leaked} leaked).",
            )

    def validate_handler_stack(self) -> tuple[bool, str]:
        """
        Public wrapper for handler stack validation diagnostics.

        Returns:
            A tuple where item 1 indicates validity and item 2 provides a
            diagnostic message.
        """
        return self._validate_handler_stack()

    def set_debug_mode(self, enabled: bool = True) -> None:
        """Enable or disable runtime debug checks for this window."""
        self.debug_mode = enabled
        if enabled:
            self._debug_log(
                "Debug mode enabled - handler stack validation active"
            )
            self.state_machine.set_transition_callback(
                self._on_state_transition
            )
        else:
            self._debug_log("Debug mode disabled")
            self.state_machine.set_transition_callback(None)

    def _debug_log(self, message: str) -> None:
        """Write a debug message to the configured stream."""
        stream = (
            self._debug_stream
            if self._debug_stream is not None
            else sys.stderr
        )
        print(f"[Window debug] {message}", file=stream)

    def _on_state_transition(self, state_key: str) -> None:
        """Callback invoked after each state transition when debug mode is enabled."""
        _, message = self._validate_handler_stack()
        self._debug_log(f"after transition_to('{state_key}'): {message}")

    def _validate_handler_stack(self) -> tuple[bool, str]:
        """
        Validate handler stack depth against the active state chain.

        This debug helper estimates how many handlers should be registered
        based on the active state tree and compares that to the actual pyglet
        event stack depth.

        Returns:
            A tuple where item 1 indicates validity and item 2 provides a
            diagnostic message.
        """
        if not hasattr(self, "pyglet_window"):
            return False, "No pyglet window is available for validation"

        expected = self._window_base_handler_count
        current: Optional[State] = self.state_machine.get_debug_state()

        while current is not None:
            if hasattr(current, "key_handler"):
                expected += 1

            next_state = self._get_nested_debug_state(current)
            if isinstance(next_state, State):
                current = next_state
                continue

            current = None

        actual = len(self.pyglet_window._event_stack)
        if actual == expected:
            return (
                True,
                f"Handler stack valid (expected={expected}, actual={actual})",
            )

        return (
            False,
            "Handler stack mismatch "
            f"(expected={expected}, actual={actual})",
        )

    def _get_nested_debug_state(self, state: State) -> Optional[State]:
        """Return the effective nested child state for validation walks."""
        state_machine = getattr(state, "state_machine", None)
        if isinstance(state_machine, StateMachine):
            nested_state = state_machine.get_debug_state()
            if not isinstance(nested_state, EmptyState):
                return nested_state
            return None

        active_element = getattr(state, "active_element", None)
        if isinstance(active_element, EmptyState):
            return None
        if isinstance(active_element, State):
            return active_element
        return None

    def close(self) -> bool:
        # Close children if configured
        """Close this window, clean up states and handlers, and optionally close child windows."""
        if self.close_children_on_close:
            for child in self.children[:]:
                if hasattr(child, "pyglet_window"):
                    child.close()

        # Remove from parent's children list
        if self.parent and hasattr(self.parent, "children") and self in self.parent.children:  # type: ignore[attr-defined]
            self.parent.children.remove(self)  # type: ignore[attr-defined]

        self.dispatch_event("on_close", self)

        # Exit states BEFORE clearing handlers so they can clean up properly
        self.state_machine.exit()
        self.state_machine.clear()

        # Pop all remaining handlers - use pyglet's pop directly since we're cleaning up
        while len(self.pyglet_window._event_stack) > 0:
            self.pyglet_window.pop_handlers()

        self.pyglet_window.close()
        del self.pyglet_window

        if "sonartk.sound.sound_manager" in sys.modules:
            sound_manager = sys.modules["sonartk.sound.sound_manager"]
            cleanup = getattr(sound_manager, "cleanup", None)
            if callable(cleanup):
                cleanup()

        return True

    def activate_current_state(self, *args: Any, **kwargs: Any) -> None:
        """Activate the current state and forward args to the active state."""
        self.state_machine.set_current_index(self.position)
        self.state_machine.activate_current_state(*args, **kwargs)

    @property
    def caption(self) -> str:
        """Return the current window caption."""
        return self._caption

    @caption.setter
    def caption(self, caption: str) -> None:
        """Return the current window caption."""
        if caption != "":
            self._caption = caption
            self.pyglet_window.set_caption(caption)
            if speech_manager.is_jaws_active():
                speech_manager.output(
                    self.pyglet_window.caption,
                    interrupt=False,
                    log_message=False,
                )


Window.register_event_type("on_open")
Window.register_event_type("on_update")
Window.register_event_type("on_close")
