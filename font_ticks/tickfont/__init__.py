"""TickTags prototype: one OpenType command tag per input tick.

Independent original work for the PLAN.md / Geist Proof experiment.
No game data or engine code is used by this package.
"""

from .model import (
    COMMAND_CHARS,
    STATE_ADVANCE_MIN,
    STATE_ADVANCE_STEP,
    TICK_ADVANCE,
    UPM,
    State,
    expected_glyph_names,
    pack_width,
    step,
    ticks_from_text,
    unpack_width,
    walk,
)

__all__ = [
    "COMMAND_CHARS",
    "STATE_ADVANCE_MIN",
    "STATE_ADVANCE_STEP",
    "TICK_ADVANCE",
    "UPM",
    "State",
    "expected_glyph_names",
    "pack_width",
    "step",
    "ticks_from_text",
    "unpack_width",
    "walk",
]
