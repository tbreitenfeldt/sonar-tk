"""Branching dialogue: a tree of spoken pages with player replies.

A ``Dialogue`` is data (usually loaded from JSON). A ``DialogueController``
plays it on a window by registering two states: a ``PagedTextState`` that
speaks each node's pages and a menu screen that offers the replies.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional, Sequence

from pyglet.window import key

from sonartk.orchestration.paged_text_state import (
    DEFAULT_CONTINUE_KEYS,
    KeyBinding,
    PagedTextState,
)
from sonartk.ui.element import Menu
from sonartk.ui.screen import ContainerScreen
from sonartk.ui.window import Window

DEFAULT_PROMPT = "Reply"


class DialogueError(ValueError):
    """Raised when dialogue data is malformed."""


@dataclass(frozen=True)
class DialogueChoice:
    """One reply. ``goto`` is the next node, or None to end the talk."""

    text: str
    goto: Optional[str] = None


@dataclass(frozen=True)
class DialogueNode:
    """Pages to speak, then optional replies. No replies ends the talk."""

    pages: tuple[str, ...]
    choices: tuple[DialogueChoice, ...] = ()
    prompt: str = DEFAULT_PROMPT


@dataclass(frozen=True)
class Dialogue:
    start: str
    nodes: Mapping[str, DialogueNode] = field(default_factory=dict)


def dialogue_from_dict(data: Mapping[str, Any]) -> Dialogue:
    """Build a validated ``Dialogue`` from ``{"start": ..., "nodes": ...}``.

    Each node is ``{"pages": [...], "prompt": "...", "choices": [{"text":
    "...", "goto": "node"}]}``. ``prompt`` and ``choices`` are optional, and a
    choice without ``goto`` ends the conversation.
    """
    if not isinstance(data, Mapping):
        raise DialogueError("Dialogue must be an object.")
    raw_nodes = data.get("nodes")
    if not isinstance(raw_nodes, Mapping) or not raw_nodes:
        raise DialogueError("Dialogue needs at least one node.")
    nodes = {
        str(node_id): _node(str(node_id), raw)
        for node_id, raw in raw_nodes.items()
    }
    start = data.get("start")
    if start not in nodes:
        raise DialogueError(f"Dialogue start {start!r} is not a node.")
    for node_id, node in nodes.items():
        for choice in node.choices:
            if choice.goto is not None and choice.goto not in nodes:
                raise DialogueError(
                    f"Node {node_id!r} leads to unknown node {choice.goto!r}."
                )
    return Dialogue(start=start, nodes=nodes)


def _node(node_id: str, raw: Any) -> DialogueNode:
    if not isinstance(raw, Mapping):
        raise DialogueError(f"Node {node_id!r} must be an object.")
    pages = raw.get("pages")
    if (
        not isinstance(pages, Sequence)
        or isinstance(pages, str)
        or not pages
        or not all(isinstance(page, str) and page.strip() for page in pages)
    ):
        raise DialogueError(f"Node {node_id!r} needs non-empty text pages.")
    prompt = raw.get("prompt", DEFAULT_PROMPT)
    if not isinstance(prompt, str) or not prompt.strip():
        raise DialogueError(f"Node {node_id!r} prompt must be text.")
    choices = raw.get("choices", ())
    if not isinstance(choices, Sequence) or isinstance(choices, str):
        raise DialogueError(f"Node {node_id!r} choices must be a list.")
    return DialogueNode(
        pages=tuple(pages),
        choices=tuple(_choice(node_id, choice) for choice in choices),
        prompt=prompt,
    )


def _choice(node_id: str, raw: Any) -> DialogueChoice:
    if not isinstance(raw, Mapping):
        raise DialogueError(f"Node {node_id!r} has a malformed choice.")
    text = raw.get("text")
    goto = raw.get("goto")
    if not isinstance(text, str) or not text.strip():
        raise DialogueError(f"Node {node_id!r} has a choice without text.")
    if goto is not None and not isinstance(goto, str):
        raise DialogueError(f"Node {node_id!r} has a malformed goto.")
    return DialogueChoice(text=text, goto=goto)


class _ReplyScreen(ContainerScreen):
    """A screen holding one reply menu, with no tab navigation."""

    def bind_keys(self) -> None:
        pass


class DialogueController:
    """Plays a ``Dialogue`` through window states.

    Args:
        window: Window that owns the states.
        state_key: Prefix for the two state keys this registers.
        return_state_key: State to return to when the talk ends.
        dialogue: The conversation to play.
        speaker: Spoken before the first page of every node.
        introduction: Spoken instead of ``speaker`` before the first node
            only, for example a name with a title.
        continue_keys: Keys that page through text.
        on_page_change: Called as ``(state, page_index)`` when a page
            advances, for example to play a paging sound.
        configure_menu: Called once with the reply menu, for example to add
            menu sounds.
        on_end: Called when the conversation ends, before returning.
    """

    def __init__(
        self,
        *,
        window: Window,
        state_key: str,
        return_state_key: str,
        dialogue: Dialogue,
        speaker: str,
        introduction: Optional[str] = None,
        continue_keys: Sequence[KeyBinding] = DEFAULT_CONTINUE_KEYS,
        on_page_change: Optional[Callable[[PagedTextState, int], None]] = None,
        configure_menu: Optional[Callable[[Menu], None]] = None,
        on_end: Optional[Callable[[], None]] = None,
    ) -> None:
        self.window = window
        self.dialogue = dialogue
        self.speaker = speaker
        self.introduction = introduction
        self.on_end = on_end
        self.text_key = f"{state_key}:text"
        self.reply_key = f"{state_key}:reply"
        self._return_key = return_state_key
        self._node: DialogueNode = dialogue.nodes[dialogue.start]
        self._active = False

        self.text = PagedTextState(
            window=window,
            pages=("",),
            continue_keys=continue_keys,
        )
        self.text.push_handlers(on_complete=self._on_text_complete)
        if on_page_change is not None:
            self.text.push_handlers(on_page_change=on_page_change)

        self.screen = _ReplyScreen(window)
        self.menu = Menu(
            self.screen, label=DEFAULT_PROMPT, items=[{"reply": "Reply"}]
        )
        if configure_menu is not None:
            configure_menu(self.menu)
        self.menu.push_handlers(on_submit=self._on_reply)
        self.screen.add("menu", self.menu)
        self.screen.key_handler.add_key_press(self._leave, key.ESCAPE)
        window.add(self.text_key, self.text)
        window.add(self.reply_key, self.screen)

    @property
    def active(self) -> bool:
        """Whether a conversation is in progress."""
        return self._active

    def start(self) -> None:
        """Begin the conversation at the start node."""
        self._active = True
        self._show(self.dialogue.start, self.introduction or self.speaker)

    def release(self) -> None:
        """Remove the states this controller registered."""
        self.window.remove(self.text_key)
        self.window.remove(self.reply_key)

    def _show(self, node_id: str, speaker: str) -> None:
        self._node = self.dialogue.nodes[node_id]
        first, *rest = self._node.pages
        self.text.pages = (f"{speaker}: {first}", *rest)
        self.text.next_state_key = (
            self.reply_key if self._node.choices else self._return_key
        )
        self.window.transition_to(self.text_key)

    def _on_text_complete(self, state: PagedTextState) -> None:
        if self._node.choices:
            self.menu.label = self._node.prompt
            self.menu.state_machine.clear()
            for index, choice in enumerate(self._node.choices):
                self.menu.add(str(index), choice.text)
            self.screen.position = 0
        else:
            self._finish()

    def _on_reply(self, menu: Menu) -> None:
        assert menu.value is not None
        choice = self._node.choices[int(menu.value)]
        if choice.goto is None:
            self._finish()
            self.window.transition_to(self._return_key)
        else:
            self._show(choice.goto, self.speaker)

    def _leave(self) -> bool:
        self._finish()
        self.window.transition_to(self._return_key)
        return True

    def _finish(self) -> None:
        self._active = False
        if self.on_end is not None:
            self.on_end()
