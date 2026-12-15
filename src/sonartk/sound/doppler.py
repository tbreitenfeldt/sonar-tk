"""Opt-in Doppler velocities for independently controlled sound sources."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, Generic, Iterable, Protocol, TypeVar

Vector3 = tuple[float, float, float]
ZERO_VELOCITY: Vector3 = (0.0, 0.0, 0.0)


class VelocitySource(Protocol):
    """A sound source whose velocity can be set in world coordinates."""

    velocity: Vector3


SourceT = TypeVar("SourceT", bound=VelocitySource)


@dataclass(frozen=True)
class DopplerSettings:
    """Controls whether and how strongly relative motion affects sources.

    ``max_speed`` limits the magnitude of the applied velocity. Choose a
    limit below the audio backend's speed of sound, in the same units.
    """

    enabled: bool = True
    strength: float = 1.0
    max_speed: float = 100.0

    def __post_init__(self) -> None:
        if not isinstance(self.enabled, bool):
            raise ValueError("enabled must be a boolean")
        if not math.isfinite(self.strength) or self.strength < 0:
            raise ValueError("strength must be finite and non-negative")
        if not math.isfinite(self.max_speed) or self.max_speed <= 0:
            raise ValueError("max_speed must be finite and positive")


def _validate_velocity(velocity: Vector3) -> None:
    if len(velocity) != 3 or not all(math.isfinite(v) for v in velocity):
        raise ValueError("velocity must contain three finite numbers")


class DopplerController(Generic[SourceT]):
    """Apply relative motion to selected sources without global audio changes.

    Source and listener velocities must use the same world axes and units per
    second. The audio listener's backend velocity must remain zero: this
    controller models listener motion on each selected source instead.
    """

    def __init__(
        self,
        settings: DopplerSettings | None = None,
        *,
        resolve_player: Callable[[SourceT], SourceT] | None = None,
    ) -> None:
        self.settings = settings if settings is not None else DopplerSettings()
        self._resolve_player = (
            resolve_player if resolve_player is not None else lambda p: p
        )

    def apply(
        self,
        player: SourceT,
        *,
        source_velocity: Vector3 = ZERO_VELOCITY,
        listener_velocity: Vector3 = ZERO_VELOCITY,
    ) -> SourceT:
        """Set a source's effective velocity and return its current player."""
        return self.apply_many(
            (player,),
            source_velocity=source_velocity,
            listener_velocity=listener_velocity,
        )[0]

    def apply_many(
        self,
        players: Iterable[SourceT],
        *,
        source_velocity: Vector3 = ZERO_VELOCITY,
        listener_velocity: Vector3 = ZERO_VELOCITY,
    ) -> tuple[SourceT, ...]:
        """Apply shared source and listener motion to each selected player."""
        _validate_velocity(source_velocity)
        _validate_velocity(listener_velocity)
        relative = tuple(
            source - listener
            for source, listener in zip(source_velocity, listener_velocity)
        )
        if not all(math.isfinite(v) for v in relative):
            raise ValueError("relative velocity must be finite")
        speed = math.hypot(*relative)
        if not math.isfinite(speed):
            raise ValueError("relative speed must be finite")
        if not self.settings.enabled or speed == 0:
            velocity = ZERO_VELOCITY
        else:
            factor = min(
                self.settings.strength, self.settings.max_speed / speed
            )
            velocity = (
                relative[0] * factor,
                relative[1] * factor,
                relative[2] * factor,
            )
        resolved = tuple(self._resolve_player(player) for player in players)
        for player in resolved:
            player.velocity = velocity
        return resolved

    def clear_many(self, players: Iterable[SourceT]) -> tuple[SourceT, ...]:
        """Clear Doppler velocity from selected players."""
        return self.apply_many(players)
