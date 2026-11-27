"""Modular MSI Mystic Light controller, Phase A core."""

__version__ = "0.2.0a1"

from .device import FakeDevice, MysticDevice
from .engine import Engine
from .presets import PresetError, PresetStore, validate_preset

__all__ = ["Engine", "FakeDevice", "MysticDevice", "PresetError", "PresetStore", "validate_preset"]
