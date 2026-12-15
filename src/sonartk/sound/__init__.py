from importlib import import_module
from typing import TYPE_CHECKING, Any

__all__ = ["sound_manager", "DopplerController", "DopplerSettings"]

if TYPE_CHECKING:
    from sonartk.sound.doppler import DopplerController, DopplerSettings


def __getattr__(name: str) -> Any:
    if name == "sound_manager":
        return import_module("sonartk.sound.sound_manager")
    if name in ("DopplerController", "DopplerSettings"):
        return getattr(import_module("sonartk.sound.doppler"), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
