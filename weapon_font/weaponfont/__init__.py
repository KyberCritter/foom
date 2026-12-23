"""Stock-GSUB DOOM 1.10 pistol psprite state-machine probe (synthetic, source-only)."""

from .doom_source import PistolTiming, load_pistol_timing
from .model import (
    EVENTS,
    SHOT_BONUS,
    TICK_ADVANCE,
    AmmoExhaustedError,
    PistolMachine,
    Simulation,
    Tick,
    WidthDecode,
)

__all__ = [
    "EVENTS",
    "SHOT_BONUS",
    "TICK_ADVANCE",
    "AmmoExhaustedError",
    "PistolMachine",
    "PistolTiming",
    "Simulation",
    "Tick",
    "WidthDecode",
    "load_pistol_timing",
]
