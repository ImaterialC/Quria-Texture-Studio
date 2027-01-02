"""Texture module plugins and default registry for Quria Texture Studio."""

from __future__ import annotations

from quria.core.plugin import ModuleRegistry
from quria.modules.caravan.module import CaravanTextureModule
from quria.modules.name.module import NameTextureModule
from quria.modules.serif.module import SerifTextureModule


def create_default_registry() -> ModuleRegistry:
    """Create the default module registry with the bundled texture modules."""
    registry = ModuleRegistry()
    registry.register(NameTextureModule())
    registry.register(SerifTextureModule())
    registry.register(CaravanTextureModule())
    return registry


__all__ = ["NameTextureModule", "SerifTextureModule", "CaravanTextureModule", "create_default_registry"]
