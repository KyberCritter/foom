"""Reference state recurrence for the AAT 'morx' probe.

MIT License. Copyright (c) 2026 Scott Ratchford.

This is an original toy recurrence, not DOOM gameplay.  It exists only to
check whether an AAT extended state table can carry state through a single
shaping run, including idle ticks.

State (x, v, k):
  x : position on an 8-cell ring, 0..7
  v : momentum, -1, 0, or +1
  k : firing cool-down timer, 0..2

One tick for each typed glyph, left to right:
  'w' : v <- +1
  's' : v <- -1
  'f' : k <- 2 (fire); v is unchanged
  '.' : idle; v is unchanged
  any other glyph : idle; v is unchanged (class 1 out-of-bounds)
  x <- (x + v) mod 8
  k <- max(k - 1, 0) unless the glyph was 'f'

The initial state is (0, 0, 0): x=0, v=0, k=0.
"""

from __future__ import annotations

INITIAL_STATE = (0, 0, 0)
INPUT_CHARS = ("w", "s", "f", ".")
TICK_CHARS = INPUT_CHARS
STATE_GLYPH_PREFIX = "st_"


def state_id(state: tuple[int, int, int]) -> int:
    """Stable 0..71 index for (x, v, k)."""
    x, v, k = state
    assert 0 <= x < 8 and -1 <= v <= 1 and 0 <= k <= 2, state
    return ((x * 3) + (v + 1)) * 3 + k


def state_from_id(sid: int) -> tuple[int, int, int]:
    assert 0 <= sid < 72, sid
    k = sid % 3
    q = sid // 3
    v = (q % 3) - 1
    x = q // 3
    return (x, v, k)


def step(state: tuple[int, int, int], ch: str) -> tuple[int, int, int]:
    """Advance the recurrence by one typed character."""
    x, v, k = state
    if ch == "w":
        v = 1
    elif ch == "s":
        v = -1
    # 'f', '.' and every other character leave v unchanged.
    x = (x + v) % 8
    if ch == "f":
        k = 2
    else:
        k = max(k - 1, 0)
    return (x, v, k)


def run(text: str) -> list[tuple[int, int, int]]:
    """Return the state after every character of text (one trace per glyph)."""
    state = INITIAL_STATE
    trace = []
    for ch in text:
        state = step(state, ch)
        trace.append(state)
    return trace


def state_glyph_name(state: tuple[int, int, int]) -> str:
    x, v, k = state
    vs = "p" if v > 0 else ("m" if v < 0 else "z")
    return f"{STATE_GLYPH_PREFIX}{x}_{vs}_{k}"


def state_glyph_name_from_id(sid: int) -> str:
    return state_glyph_name(state_from_id(sid))


def expected_glyph_names(text: str) -> list[str]:
    return [state_glyph_name(s) for s in run(text)]


def trace_strings(text: str) -> list[str]:
    """Compact human-readable trace, e.g. '1+0'."""
    out = []
    for x, v, k in run(text):
        out.append(f"{x}{'+' if v > 0 else ('-' if v < 0 else '=')}{k}")
    return out
