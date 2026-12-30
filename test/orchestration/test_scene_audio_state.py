from __future__ import annotations

from typing import Callable, Optional, cast

import pytest
from pyglet.window import key
from pytest_mock import MockerFixture

from sonartk.orchestration.scene_audio_state import (
    SceneAudioState,
    ScheduledSceneSounds,
)
from sonartk.sound.openal_lite.openal import Player


class _FakeWindow:
    def __init__(self) -> None:
        self.pushed: list[object] = []
        self.popped_count = 0

    def push_window_handlers(self, *args: object, **kwargs: object) -> None:
        self.pushed.extend(args)

    def pop_window_handlers(self) -> None:
        self.popped_count += 1


class _FakeSoundService:
    def __init__(self) -> None:
        self.last_on_complete: Optional[Callable[[Player], None]] = None

    def play_sound(
        self,
        sound: str,
        player: Optional[Player] = None,
        on_complete: Optional[Callable[[Player], None]] = None,
    ) -> Player:
        self.last_on_complete = on_complete
        return cast(Player, player)


def test_scene_audio_state_setup_plays_sound_and_pushes_handlers(
    mocker: MockerFixture,
) -> None:
    window = _FakeWindow()
    sound_service = _FakeSoundService()
    player = mocker.MagicMock()

    state = SceneAudioState(
        window=window,  # type: ignore[arg-type]
        scene_sound="intro.wav",
        scene_player=player,
        next_state_key="main",
        sound_service=sound_service,
    )

    change_state = mocker.MagicMock()
    assert state.setup(change_state) is True
    assert len(window.pushed) == 1
    assert sound_service.last_on_complete is not None


def test_scene_audio_state_continue_transitions_once_and_runs_callback(
    mocker: MockerFixture,
) -> None:
    window = _FakeWindow()
    sound_service = _FakeSoundService()
    player = mocker.MagicMock()
    on_continue = mocker.MagicMock()
    change_state = mocker.MagicMock()

    state = SceneAudioState(
        window=window,  # type: ignore[arg-type]
        scene_sound="intro.wav",
        scene_player=player,
        next_state_key="main",
        on_continue=on_continue,
        sound_service=sound_service,
    )
    state.setup(change_state)

    assert state.continue_to_next_state() is True
    assert state.continue_to_next_state() is True

    player.stop.assert_called_once()
    change_state.assert_called_once_with("main", False)
    on_continue.assert_called_once()


def test_scene_audio_state_on_complete_invokes_continue(
    mocker: MockerFixture,
) -> None:
    window = _FakeWindow()
    sound_service = _FakeSoundService()
    player = mocker.MagicMock()
    change_state = mocker.MagicMock()

    state = SceneAudioState(
        window=window,  # type: ignore[arg-type]
        scene_sound="intro.wav",
        scene_player=player,
        next_state_key="main",
        sound_service=sound_service,
    )
    state.setup(change_state)

    assert sound_service.last_on_complete is not None
    sound_service.last_on_complete(player)

    change_state.assert_called_once_with("main", False)


def test_scene_audio_state_continue_key_skips_the_scene(
    mocker: MockerFixture,
) -> None:
    player = mocker.Mock()
    state = SceneAudioState(
        window=_FakeWindow(),  # type: ignore[arg-type]
        scene_sound="intro.wav",
        scene_player=player,
        next_state_key="main",
        continue_keys=[key.ENTER],
        sound_service=_FakeSoundService(),
    )
    transition = mocker.Mock()
    state.setup(transition)
    state.key_handler.on_key_press(key.ENTER, 0)
    player.stop.assert_called_once()
    transition.assert_called_once_with("main", False)


def test_scene_audio_state_exit_pops_handlers() -> None:
    window = _FakeWindow()
    sound_service = _FakeSoundService()

    state = SceneAudioState(
        window=window,  # type: ignore[arg-type]
        scene_sound="intro.wav",
        scene_player=object(),  # type: ignore[arg-type]
        next_state_key="main",
        sound_service=sound_service,
    )
    state.setup(lambda *_: None)

    assert state.exit() is True
    assert window.popped_count == 1


def test_scene_audio_state_exit_stops_scene_player(
    mocker: MockerFixture,
) -> None:
    window = _FakeWindow()
    player = mocker.MagicMock()
    state = SceneAudioState(
        window=window,  # type: ignore[arg-type]
        scene_sound="intro.wav",
        scene_player=player,
        next_state_key="main",
        sound_service=_FakeSoundService(),
    )
    state.setup(lambda *_: None)

    assert state.exit() is True
    player.stop.assert_called_once()


def test_scene_audio_state_continue_without_stop_flag(
    mocker: MockerFixture,
) -> None:
    window = _FakeWindow()
    sound_service = _FakeSoundService()
    player = mocker.MagicMock()
    change_state = mocker.MagicMock()

    state = SceneAudioState(
        window=window,  # type: ignore[arg-type]
        scene_sound="intro.wav",
        scene_player=player,
        next_state_key="main",
        stop_sound_on_continue=False,
        sound_service=sound_service,
    )
    state.setup(change_state)

    assert state.continue_to_next_state() is True
    player.stop.assert_not_called()


def test_scene_audio_state_continue_without_stop_survives_exit(
    mocker: MockerFixture,
) -> None:
    window = _FakeWindow()
    player = mocker.MagicMock()
    change_state = mocker.MagicMock()
    state = SceneAudioState(
        window=window,  # type: ignore[arg-type]
        scene_sound="intro.wav",
        scene_player=player,
        next_state_key="main",
        stop_sound_on_continue=False,
        sound_service=_FakeSoundService(),
    )
    state.setup(change_state)

    state.continue_to_next_state()
    state.exit()

    player.stop.assert_not_called()


def test_scene_audio_state_update_returns_true() -> None:
    window = _FakeWindow()
    sound_service = _FakeSoundService()

    state = SceneAudioState(
        window=window,  # type: ignore[arg-type]
        scene_sound="intro.wav",
        scene_player=object(),  # type: ignore[arg-type]
        next_state_key="main",
        sound_service=sound_service,
    )

    assert state.update(0.016) is True


def test_scheduled_scene_completion_uses_injected_clock(
    mocker: MockerFixture,
) -> None:
    scheduler = mocker.Mock()
    playback = mocker.Mock()
    player = playback.play_sound.return_value
    player.playing.return_value = True
    done = mocker.Mock()
    service = ScheduledSceneSounds(scheduler, sound_service=playback)
    assert service.play_sound("intro.wav", on_complete=done) is player
    poll = scheduler.schedule_interval.call_args.args[0]
    poll(0.01)
    done.assert_not_called()
    player.playing.return_value = False
    poll(0.01)
    done.assert_called_once_with(player)
    scheduler.unschedule.assert_called_once_with(poll)


def test_scheduled_sounds_validate_interval_and_allow_no_callback(
    mocker: MockerFixture,
) -> None:
    scheduler = mocker.Mock()
    with pytest.raises(ValueError, match="positive"):
        ScheduledSceneSounds(scheduler, poll_interval=0)
    playback = mocker.Mock()
    service = ScheduledSceneSounds(scheduler, sound_service=playback)
    player = service.play_sound("intro.wav")
    assert service.active_player is player
    scheduler.schedule_interval.assert_not_called()
    service.cancel()
    scheduler.unschedule.assert_not_called()


def test_scheduled_sounds_replace_pending_callback(
    mocker: MockerFixture,
) -> None:
    scheduler = mocker.Mock()
    playback = mocker.Mock()
    service = ScheduledSceneSounds(scheduler, sound_service=playback)
    service.play_sound("one.wav", on_complete=mocker.Mock())
    old_poll = scheduler.schedule_interval.call_args.args[0]
    service.play_sound("two.wav", on_complete=mocker.Mock())
    scheduler.unschedule.assert_called_once_with(old_poll)
    service.cancel()
    assert scheduler.unschedule.call_count == 2


def test_scheduled_sounds_use_default_playback_service(
    mocker: MockerFixture,
) -> None:
    scheduler = mocker.Mock()
    play = mocker.patch("sonartk.sound.sound_manager.play_sound")
    service = ScheduledSceneSounds(scheduler)
    assert service.play_sound("intro.wav") is play.return_value
    play.assert_called_once_with("intro.wav", player=None)


def test_scene_uses_player_returned_by_sound_service(
    mocker: MockerFixture,
) -> None:
    window = _FakeWindow()
    original, recovered = mocker.Mock(), mocker.Mock()
    playback = mocker.Mock()
    playback.play_sound.return_value = recovered
    state = SceneAudioState(
        window=window,  # type: ignore[arg-type]
        scene_sound="intro.wav",
        scene_player=original,
        next_state_key="main",
        sound_service=playback,
    )
    state.setup(mocker.Mock())
    state.continue_to_next_state()
    recovered.stop.assert_called_once()
    original.stop.assert_not_called()
