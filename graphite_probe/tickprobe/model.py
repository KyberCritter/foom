"""Reference model for the Graphite signed tick recurrence probe.

The state is synthetic and deliberately tiny: a signed position ``p`` and a
bounded signed velocity ``v`` in [-5, 5]. One input character is one tick.

    impulse: w=+2, s=-2, d=+3, a=-3, f=0, .=0
    if c == 'f': v_i = -v_{i-1}
    else:        v_i = clamp(v_{i-1} + impulse(c), -5, +5)
    p_i = p_{i-1} + v_i

Every command glyph's final advance packs the state after its tick:

    advance_i = 1500 + 50 * p_i + v_i + 5

The +5 offset keeps small negative velocities non-negative in the packed
remainder; position may be negative. Decoding uses nearest-50 rounding:

    x = advance - 1500 - 5
    p = (x + 25) // 50
    v = x - 50 * p

The same font has a static GSUB "calt" control that maps each command to a
``control.*`` glyph at a fixed advance of 600. That control does not compute
the recurrence; it makes the non-Graphite code path visible.
"""

from __future__ import annotations

from dataclasses import dataclass

UPM = 1000
TICK_ADVANCE = 600
VMAX = 5
PSCALE = 50
ADV_BASE = 1500
V_OFFSET = 5

COMMAND_CHARS = "wasdf."
BASE_GLYPHS: dict[str, str] = {
    "w": "w",
    "a": "a",
    "s": "s",
    "d": "d",
    "f": "f",
    ".": "period",
}
CONTROL_GLYPHS: dict[str, str] = {
    "w": "control.w",
    "a": "control.a",
    "s": "control.s",
    "d": "control.d",
    "f": "control.f",
    ".": "control.idle",
}
IMPULSE: dict[str, int] = {
    "w": 2,
    "s": -2,
    "d": 3,
    "a": -3,
    "f": 0,
    ".": 0,
}


@dataclass(frozen=True)
class State:
    position: int = 0
    velocity: int = 0

    def __post_init__(self) -> None:
        if not -VMAX <= self.velocity <= VMAX:
            raise ValueError(f"velocity outside [-{VMAX}, {VMAX}]: {self.velocity}")

    def to_list(self) -> list[int]:
        return [self.position, self.velocity]


START = State(0, 0)


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def command_char(ch: str) -> str:
    if ch not in IMPULSE:
        raise ValueError(f"not a TickProbe command character: {ch!r}")
    return ch


def step(state: State, ch: str) -> State:
    """Advance one tick. Idle and f both still advance position."""
    command_char(ch)
    velocity = -state.velocity if ch == "f" else _clamp(
        state.velocity + IMPULSE[ch], -VMAX, VMAX
    )
    return State(position=state.position + velocity, velocity=velocity)


def walk(text: str, initial: State = START) -> tuple[State, ...]:
    """Return the state after each tick of strict command-only *text*."""
    state = initial
    states: list[State] = []
    for ch in text:
        state = step(state, ch)
        states.append(state)
    return tuple(states)


def walk_runs(text: str, initial: State = START) -> tuple[tuple[State, ...], ...]:
    """Return one state tuple per maximal run of command characters.

    Any character outside the command alphabet (space, unknown letter, etc.)
    ends the current run and resets the synthetic recurrence.
    """
    runs: list[tuple[State, ...]] = []
    current = ""
    for ch in text:
        if ch in IMPULSE:
            current += ch
        elif current:
            runs.append(walk(current, initial))
            current = ""
    if current:
        runs.append(walk(current, initial))
    return tuple(runs)


def encode_advance(state: State) -> int:
    """Pack (position, velocity) into a single signed 32-bit advance value."""
    return ADV_BASE + PSCALE * state.position + state.velocity + V_OFFSET


def decode_advance(advance: int) -> State:
    """Invert ``encode_advance`` for a reachable velocity in [-5, 5]."""
    if not isinstance(advance, int) or isinstance(advance, bool):
        raise TypeError("advance must be an integer number of font units")
    x = advance - ADV_BASE - V_OFFSET
    position = (x + PSCALE // 2) // PSCALE
    velocity = x - PSCALE * position
    if not -VMAX <= velocity <= VMAX:
        raise ValueError(f"advance {advance} is not a valid packed tick state")
    state = State(position=position, velocity=velocity)
    if encode_advance(state) != advance:
        raise ValueError(f"advance {advance} does not round-trip")
    return state


def decode_advances(advances: list[int] | tuple[int, ...]) -> tuple[State, ...]:
    return tuple(decode_advance(advance) for advance in advances)


def expected_glyph_names(text: str) -> tuple[str, ...]:
    """Graphite-path glyph names for strict command-only text."""
    names: list[str] = []
    for ch in text:
        command_char(ch)
        names.append(BASE_GLYPHS[ch])
    return tuple(names)


def expected_control_layout(text: str) -> tuple[tuple[str, ...], tuple[int, ...]]:
    """GSUB control path layout for any text.

    Command characters become ``control.*`` glyphs. Space stays ``space``;
    other characters become ``.notdef`` (the font has no other cmap entries).
    Every glyph has the fixed advance 600. This is a static mapping, not the
    recurrence.
    """
    names: list[str] = []
    for ch in text:
        if ch in CONTROL_GLYPHS:
            names.append(CONTROL_GLYPHS[ch])
        elif ch == " ":
            names.append("space")
        else:
            names.append(".notdef")
    return tuple(names), tuple(TICK_ADVANCE for _ in text)


def expected_graphite_layout(
    text: str,
) -> tuple[tuple[str, ...], tuple[int, ...]]:
    """Expected Graphite-path glyph names and advances for any text.

    Command runs are separated by non-command glyphs; each run restarts at
    (0, 0). Space has advance 600 and unknown characters are `.notdef` at 600.
    """
    names: list[str] = []
    advances: list[int] = []
    state = START
    for ch in text:
        if ch in IMPULSE:
            state = step(state, ch)
            names.append(BASE_GLYPHS[ch])
            advances.append(encode_advance(state))
        else:
            state = START
            names.append("space" if ch == " " else ".notdef")
            advances.append(TICK_ADVANCE)
    return tuple(names), tuple(advances)


def expected_total_width(text: str) -> int:
    """Total width of the Graphite arithmetic path for any text."""
    _names, advances = expected_graphite_layout(text)
    return sum(advances)


def expected_control_width(text: str) -> int:
    return TICK_ADVANCE * len(text)
