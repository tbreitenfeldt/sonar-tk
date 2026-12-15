"""Coordinate gameplay input, audio and clock during an overlay."""

from typing import Callable, Iterable, Protocol

from sonartk.sound.openal_lite.openal import Player
from sonartk.sound.paused_audio import PausedAudio
from sonartk.util.key_handler import KeyHandler


class _PausableClock(Protocol):
    def pause(self) -> None: ...

    def resume(self) -> None: ...


class PauseCoordinator:
    def __init__(
        self,
        clock: _PausableClock,
        *,
        resolve_player: Callable[[Player], Player] | None = None,
    ) -> None:
        self.clock = clock
        self.audio = PausedAudio(resolve_player)
        self._handlers: list[KeyHandler] = []
        self._paused = False

    def pause(
        self, handlers: Iterable[KeyHandler], players: Iterable[Player]
    ) -> None:
        if self._paused:
            return
        self._paused = True
        self.clock.pause()
        for handler in handlers:
            if handler.is_active and handler not in self._handlers:
                handler.deactivate(reset_state=True)
                self._handlers.append(handler)
        self.audio.pause(players)

    def resume(self) -> None:
        if not self._paused:
            return
        for handler in self._handlers:
            handler.activate(reset_state=True)
        self._handlers.clear()
        self.audio.resume()
        self.clock.resume()
        self._paused = False

    def abandon(self) -> None:
        """Stop paused audio without reactivating the discarded handlers."""
        if not self._paused:
            return
        self._handlers.clear()
        self.audio.stop()
        self.clock.resume()
        self._paused = False
