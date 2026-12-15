"""A pyglet clock whose scheduled callbacks stop while gameplay is paused."""

from time import monotonic
from typing import Callable

import pyglet.clock


class PausableClock:
    def __init__(self, time_function: Callable[[], float] = monotonic) -> None:
        self._time_function = time_function
        self._paused_at: float | None = None
        self._paused_seconds = 0.0
        self.clock = pyglet.clock.Clock(time_function=self.now)

    def now(self) -> float:
        current = (
            self._paused_at
            if self._paused_at is not None
            else self._time_function()
        )
        return current - self._paused_seconds

    def pause(self) -> None:
        if self._paused_at is None:
            self._paused_at = self._time_function()

    def resume(self) -> None:
        if self._paused_at is not None:
            self._paused_seconds += self._time_function() - self._paused_at
            self._paused_at = None

    def tick(self) -> None:
        if self._paused_at is None:
            self.clock.tick()
