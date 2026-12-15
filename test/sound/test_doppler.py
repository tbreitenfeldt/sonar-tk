import math

import pytest

from sonartk.sound.doppler import DopplerController, DopplerSettings


class Source:
    def __init__(self) -> None:
        self.velocity = (0.0, 0.0, 0.0)


def test_source_and_listener_motion_are_combined_per_source() -> None:
    doppler = DopplerController[Source]()
    moving, stationary = Source(), Source()

    doppler.apply(
        moving, source_velocity=(5, 2, -1), listener_velocity=(1, 3, 0)
    )
    doppler.apply(stationary, listener_velocity=(1, 3, 0))

    assert moving.velocity == (4.0, -1.0, -1.0)
    assert stationary.velocity == (-1.0, -3.0, 0.0)


def test_approaching_receding_and_stationary_velocities() -> None:
    source = Source()
    doppler = DopplerController[Source]()
    doppler.apply(source, listener_velocity=(0, 4, 0))
    assert source.velocity == (0.0, -4.0, 0.0)
    doppler.apply(source, listener_velocity=(0, -4, 0))
    assert source.velocity == (0.0, 4.0, 0.0)
    doppler.apply(source)
    assert source.velocity == (0.0, 0.0, 0.0)


def test_strength_scales_relative_velocity() -> None:
    source = Source()
    doppler = DopplerController[Source](DopplerSettings(strength=0.25))
    doppler.apply(source, source_velocity=(12, -8, 4))
    assert source.velocity == (3.0, -2.0, 1.0)


def test_speed_limit_clamps_magnitude_preserving_direction() -> None:
    source = Source()
    doppler = DopplerController[Source](
        DopplerSettings(strength=2, max_speed=5)
    )
    doppler.apply(source, source_velocity=(3, 4, 0))
    assert source.velocity == pytest.approx((3.0, 4.0, 0.0))
    assert math.hypot(*source.velocity) == pytest.approx(5)


@pytest.mark.parametrize(
    "settings",
    [DopplerSettings(enabled=False), DopplerSettings(strength=0)],
)
def test_disabled_or_zero_strength_clears_previous_velocity(
    settings: DopplerSettings,
) -> None:
    source = Source()
    source.velocity = (10.0, 1.0, 2.0)
    DopplerController[Source](settings).apply(
        source, source_velocity=(2, 0, 0)
    )
    assert source.velocity == (0.0, 0.0, 0.0)


def test_multiple_sources_can_be_updated_and_cleared() -> None:
    first, second = Source(), Source()
    doppler = DopplerController[Source]()
    result = doppler.apply_many(
        (source for source in (first, second)),
        source_velocity=(0, 0, 3),
    )
    assert result == (first, second)
    assert first.velocity == second.velocity == (0.0, 0.0, 3.0)
    doppler.clear_many((first, second))
    assert first.velocity == second.velocity == (0.0, 0.0, 0.0)


def test_recovery_resolver_updates_the_replacement_source() -> None:
    original, replacement = Source(), Source()
    doppler = DopplerController(resolve_player=lambda _: replacement)
    result = doppler.apply(original, source_velocity=(2, 0, 0))
    assert result is replacement
    assert replacement.velocity == (2.0, 0.0, 0.0)
    assert original.velocity == (0.0, 0.0, 0.0)


def test_clear_resolves_replaced_sources() -> None:
    original, replacement = Source(), Source()
    replacement.velocity = (3.0, 0.0, 0.0)
    doppler = DopplerController(resolve_player=lambda _: replacement)

    assert doppler.clear_many((original,)) == (replacement,)
    assert replacement.velocity == (0.0, 0.0, 0.0)


def test_setting_changes_take_effect_on_reapplication() -> None:
    source = Source()
    doppler = DopplerController[Source]()
    doppler.apply(source, source_velocity=(8, 0, 0))
    doppler.settings = DopplerSettings(strength=0.5)
    assert source.velocity == (8.0, 0.0, 0.0)
    doppler.apply(source, source_velocity=(8, 0, 0))
    assert source.velocity == (4.0, 0.0, 0.0)
    doppler.settings = DopplerSettings(enabled=False)
    doppler.apply(source, source_velocity=(8, 0, 0))
    assert source.velocity == (0.0, 0.0, 0.0)


def test_matching_motion_empty_sources_and_unselected_sources() -> None:
    selected, untouched = Source(), Source()
    untouched.velocity = (7.0, 8.0, 9.0)
    doppler = DopplerController[Source]()

    assert doppler.apply_many(()) == ()
    doppler.apply(
        selected,
        source_velocity=(2, -3, 4),
        listener_velocity=(2, -3, 4),
    )
    assert selected.velocity == (0.0, 0.0, 0.0)
    assert untouched.velocity == (7.0, 8.0, 9.0)


def test_all_players_are_resolved_before_any_velocity_changes() -> None:
    first, second = Source(), Source()

    def resolve(player: Source) -> Source:
        if player is second:
            raise RuntimeError("recovery failed")
        return player

    with pytest.raises(RuntimeError, match="recovery failed"):
        DopplerController(resolve_player=resolve).apply_many(
            (first, second), source_velocity=(1, 0, 0)
        )
    assert first.velocity == (0.0, 0.0, 0.0)


def test_public_lazy_exports() -> None:
    from sonartk.sound import DopplerController as PublicController
    from sonartk.sound import DopplerSettings as PublicSettings

    assert PublicController is DopplerController
    assert PublicSettings is DopplerSettings


def test_non_boolean_enabled_is_rejected() -> None:
    with pytest.raises(ValueError, match="boolean"):
        DopplerSettings(enabled=1)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"strength": -1},
        {"strength": math.nan},
        {"strength": math.inf},
        {"max_speed": 0},
        {"max_speed": -1},
        {"max_speed": math.inf},
        {"max_speed": math.nan},
    ],
)
def test_invalid_settings_are_rejected(kwargs: dict[str, float]) -> None:
    with pytest.raises(ValueError):
        DopplerSettings(**kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "velocity",
    [(math.nan, 0, 0), (0, math.inf, 0), (0, 0, -math.inf), (1, 2)],
)
def test_invalid_motion_is_rejected_without_changing_sources(
    velocity: tuple[float, ...],
) -> None:
    source = Source()
    source.velocity = (1.0, 2.0, 3.0)
    with pytest.raises(ValueError):
        DopplerController[Source]().apply_many(
            (source,), source_velocity=velocity  # type: ignore[arg-type]
        )
    assert source.velocity == (1.0, 2.0, 3.0)


def test_overflow_is_rejected() -> None:
    with pytest.raises(ValueError):
        DopplerController[Source]().apply(
            Source(),
            source_velocity=(1e308, 0, 0),
            listener_velocity=(-1e308, 0, 0),
        )


def test_speed_overflow_is_rejected() -> None:
    with pytest.raises(ValueError, match="relative speed"):
        DopplerController[Source]().apply(
            Source(), source_velocity=(1.7e308, 1.7e308, 0)
        )


def test_invalid_listener_velocity_does_not_change_source() -> None:
    source = Source()
    source.velocity = (1.0, 2.0, 3.0)
    with pytest.raises(ValueError, match="velocity"):
        DopplerController[Source]().apply(
            source, listener_velocity=(0, math.nan, 0)
        )
    assert source.velocity == (1.0, 2.0, 3.0)
