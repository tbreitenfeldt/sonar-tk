from unittest.mock import Mock

from sonartk.orchestration.pause_coordinator import PauseCoordinator


def test_pause_restores_only_previously_active_handlers_and_players() -> None:
    clock = Mock()
    active = Mock(is_active=True)
    inactive = Mock(is_active=False)
    playing = Mock()
    playing.playing.return_value = True
    stopped = Mock()
    stopped.playing.return_value = False
    pause = PauseCoordinator(clock)
    pause.pause([active, inactive, active], [playing, stopped, playing])
    pause.pause([active], [playing])
    active.deactivate.assert_called_once_with(reset_state=True)
    inactive.deactivate.assert_not_called()
    playing.pause.assert_called_once()
    stopped.pause.assert_not_called()
    pause.resume()
    pause.resume()
    active.activate.assert_called_once_with(reset_state=True)
    inactive.activate.assert_not_called()
    playing.play.assert_called_once()
    stopped.play.assert_not_called()
    clock.pause.assert_called_once()
    clock.resume.assert_called_once()


def test_abandon_stops_audio_without_reactivating_handlers() -> None:
    clock = Mock()
    handler = Mock(is_active=True)
    player = Mock()
    player.playing.return_value = True
    pause = PauseCoordinator(clock)
    pause.pause([handler], [player])
    pause.abandon()
    pause.resume()
    player.stop.assert_called_once()
    player.play.assert_not_called()
    handler.activate.assert_not_called()
    clock.resume.assert_called_once()


def test_abandon_when_not_paused_does_nothing() -> None:
    clock = Mock()
    pause = PauseCoordinator(clock)
    pause.abandon()
    clock.resume.assert_not_called()
