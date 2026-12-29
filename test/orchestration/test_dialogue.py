from __future__ import annotations

from typing import Any

import pytest
from pyglet.window import key
from pytest_mock import MockerFixture

from sonartk.orchestration.dialogue import (
    Dialogue,
    DialogueChoice,
    DialogueController,
    DialogueError,
    dialogue_from_dict,
)
from sonartk.ui.window import Window
from sonartk.util.state import State
from test.mocks.mock_pyglet_window import MockPygletWindow

TREE: dict[str, Any] = {
    "start": "greeting",
    "nodes": {
        "greeting": {
            "pages": ["Hello there.", "Fine day."],
            "prompt": "Answer",
            "choices": [
                {"text": "Ask about the sea", "goto": "sea"},
                {"text": "Say goodbye"},
            ],
        },
        "sea": {"pages": ["It is deep."]},
    },
}


class _Home(State):
    def setup(self, change_state: Any, *args: Any, **kwargs: Any) -> bool:
        return True

    def update(self, delta_time: float) -> bool:
        return True

    def exit(self) -> bool:
        return True


@pytest.fixture
def window(mocker: MockerFixture) -> Window:
    window = Window()
    window.pyglet_window = mocker.MagicMock(spec=MockPygletWindow)
    window.push_window_handlers = mocker.MagicMock()  # type: ignore[method-assign]
    window.pop_window_handlers = mocker.MagicMock()  # type: ignore[method-assign]
    return window


@pytest.fixture
def speak(mocker: MockerFixture) -> Any:
    mocker.patch("sonartk.ui.element.element.speech_manager.output")
    return mocker.patch(
        "sonartk.orchestration.paged_text_state.speech_manager.output"
    )


def _controller(window: Window, **kwargs: Any) -> DialogueController:
    window.add("home", _Home())
    window.transition_to("home")
    return DialogueController(
        window=window,
        state_key="talk",
        return_state_key="home",
        dialogue=dialogue_from_dict(TREE),
        speaker="Silas",
        **kwargs,
    )


def _page_through(controller: DialogueController) -> None:
    while controller.window.state_machine.current_state is controller.text:
        controller.text.continue_action()


# --- data -----------------------------------------------------------------


def test_dialogue_from_dict_builds_nodes_and_choices() -> None:
    dialogue = dialogue_from_dict(TREE)

    assert dialogue.start == "greeting"
    greeting = dialogue.nodes["greeting"]
    assert greeting.pages == ("Hello there.", "Fine day.")
    assert greeting.prompt == "Answer"
    assert greeting.choices == (
        DialogueChoice("Ask about the sea", "sea"),
        DialogueChoice("Say goodbye", None),
    )
    assert dialogue.nodes["sea"].choices == ()


@pytest.mark.parametrize(
    "data",
    [
        [],
        {"start": "a", "nodes": {}},
        {"start": "missing", "nodes": {"a": {"pages": ["x"]}}},
        {"start": "a", "nodes": {"a": {"pages": []}}},
        {"start": "a", "nodes": {"a": {"pages": ["  "]}}},
        {"start": "a", "nodes": {"a": {"pages": "text"}}},
        {"start": "a", "nodes": {"a": []}},
        {"start": "a", "nodes": {"a": {"pages": ["x"], "prompt": ""}}},
        {"start": "a", "nodes": {"a": {"pages": ["x"], "choices": "no"}}},
        {"start": "a", "nodes": {"a": {"pages": ["x"], "choices": [1]}}},
        {
            "start": "a",
            "nodes": {"a": {"pages": ["x"], "choices": [{"goto": "a"}]}},
        },
        {
            "start": "a",
            "nodes": {
                "a": {"pages": ["x"], "choices": [{"text": "t", "goto": 3}]}
            },
        },
        {
            "start": "a",
            "nodes": {
                "a": {"pages": ["x"], "choices": [{"text": "t", "goto": "b"}]}
            },
        },
    ],
)
def test_malformed_dialogue_is_rejected(data: Any) -> None:
    with pytest.raises(DialogueError):
        dialogue_from_dict(data)


# --- playing --------------------------------------------------------------


def test_start_speaks_the_introduction_then_pages(
    window: Window, speak: Any
) -> None:
    controller = _controller(window, introduction="Silas, fisherman")

    controller.start()

    assert controller.active
    assert window.state_machine.current_state is controller.text
    assert controller.text.pages == (
        "Silas, fisherman: Hello there.",
        "Fine day.",
    )
    speak.assert_called_with("Silas, fisherman: Hello there.")


def test_last_page_opens_the_replies_with_the_node_prompt(
    window: Window, speak: Any
) -> None:
    controller = _controller(window)
    controller.start()

    _page_through(controller)

    assert window.state_machine.current_state is controller.screen
    assert controller.menu.label == "Answer"
    assert controller.menu.value == "0"
    assert [
        getattr(state, "label")
        for state in controller.menu.state_machine.states.values()
    ] == ["Ask about the sea", "Say goodbye"]


def test_a_reply_moves_to_the_next_node_and_a_leaf_returns(
    window: Window, speak: Any
) -> None:
    ended = []
    controller = _controller(window, on_end=lambda: ended.append(True))
    controller.start()
    _page_through(controller)

    controller.menu.submit()

    assert window.state_machine.current_state is controller.text
    assert controller.text.pages == ("Silas: It is deep.",)
    assert controller.active
    _page_through(controller)
    assert (
        window.state_machine.current_state
        is window.state_machine.states["home"]
    )
    assert not controller.active
    assert ended == [True]


def test_a_reply_without_goto_ends_the_talk(
    window: Window, speak: Any
) -> None:
    ended = []
    controller = _controller(window, on_end=lambda: ended.append(True))
    controller.start()
    _page_through(controller)
    controller.menu.next_item()

    controller.menu.submit()

    assert (
        window.state_machine.current_state
        is window.state_machine.states["home"]
    )
    assert ended == [True]


def test_escape_leaves_the_replies_and_ends_the_talk(
    window: Window, speak: Any
) -> None:
    ended = []
    controller = _controller(window, on_end=lambda: ended.append(True))
    controller.start()
    _page_through(controller)

    controller.screen.key_handler.on_key_press(key.ESCAPE, 0)

    assert (
        window.state_machine.current_state
        is window.state_machine.states["home"]
    )
    assert ended == [True]


def test_the_talk_can_start_again_from_the_beginning(
    window: Window, speak: Any
) -> None:
    controller = _controller(window)
    controller.start()
    _page_through(controller)
    controller.menu.submit()
    _page_through(controller)

    controller.start()

    assert controller.text.pages[0] == "Silas: Hello there."
    _page_through(controller)
    assert controller.menu.value == "0"


def test_hooks_configure_the_menu_and_report_page_changes(
    window: Window, speak: Any, mocker: MockerFixture
) -> None:
    configure = mocker.MagicMock()
    paged = mocker.MagicMock()
    controller = _controller(
        window, configure_menu=configure, on_page_change=paged
    )

    configure.assert_called_once_with(controller.menu)
    controller.start()
    controller.text.continue_action()
    paged.assert_called_once_with(controller.text, 1)


def test_release_removes_both_states(window: Window, speak: Any) -> None:
    controller = _controller(window)

    controller.release()

    assert controller.text_key not in window.state_machine.states
    assert controller.reply_key not in window.state_machine.states


def test_dialogue_dataclass_defaults() -> None:
    assert Dialogue(start="a").nodes == {}
