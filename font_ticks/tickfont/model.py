"""Reference model for the TickTags font.

This is deliberately a *synthetic* tick state machine, not a game or a
DOOM emulator. It exists to check that the OpenType rules compute the same
left-to-right state as a simple external reference and that every input
tick keeps its own tag.

Input alphabet
--------------
    w  move north (+y, clamped to 3)
    s  move south (-y, clamped to 0)
    a  move west  (-x, clamped to 0)
    d  move east  (+x, clamped to 3)
    f  toggle the flag bit
    .  idle (a real tick; state is unchanged)

The walker starts at x=0, y=0, flag=0 on a 4x4 grid.
"""

from __future__ import annotations

from dataclasses import dataclass

UPM = 1000
TICK_ADVANCE = 600
STATE_ADVANCE_MIN = 10
STATE_ADVANCE_STEP = 10
GRID_SIZE = 4
STATE_COUNT = 32  # 16 grid positions x 2 flag values

# char -> (command name used in glyph names, visible base glyph name)
COMMANDS: dict[str, tuple[str, str]] = {
    "w": ("w", "w"),
    "a": ("a", "a"),
    "s": ("s", "s"),
    "d": ("d", "d"),
    "f": ("f", "f"),
    ".": ("idle", "period"),
}
COMMAND_CHARS = "".join(COMMANDS)


@dataclass(frozen=True)
class State:
    x: int = 0
    y: int = 0
    flag: int = 0

    def __post_init__(self) -> None:
        if not (0 <= self.x < GRID_SIZE and 0 <= self.y < GRID_SIZE):
            raise ValueError(f"position outside 4x4 grid: ({self.x}, {self.y})")
        if self.flag not in (0, 1):
            raise ValueError(f"flag must be 0 or 1, got {self.flag}")

    @property
    def code(self) -> int:
        """Packed code: bit 4 = flag, bits 2-3 = y, bits 0-1 = x."""
        return 16 * self.flag + 4 * self.y + self.x

    @property
    def glyph_name(self) -> str:
        return f"state.x{self.x}y{self.y}f{self.flag}"

    @property
    def advance(self) -> int:
        """Advance of the final state glyph in font units.

        It is always in [10, 320], i.e. strictly smaller than one tick
        advance (600), so a total width of 600*N + advance packs both the
        tick count N and the final state code.
        """
        return STATE_ADVANCE_MIN + STATE_ADVANCE_STEP * self.code

    @classmethod
    def from_code(cls, code: int) -> State:
        if not 0 <= code < STATE_COUNT:
            raise ValueError(f"state code outside 0..{STATE_COUNT - 1}: {code}")
        return cls(x=code % 4, y=(code // 4) % 4, flag=code // 16)

    @classmethod
    def from_glyph_name(cls, name: str) -> State:
        if not (name.startswith("state.x") and "y" in name and "f" in name):
            raise ValueError(f"not a state glyph name: {name!r}")
        body = name[len("state.x") :]
        try:
            x_part, rest = body.split("y", 1)
            y_part, f_part = rest.split("f", 1)
            return cls(x=int(x_part), y=int(y_part), flag=int(f_part))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"not a state glyph name: {name!r}") from exc


START = State(0, 0, 0)
ALL_STATES = tuple(State.from_code(code) for code in range(STATE_COUNT))


def command_char(ch: str) -> str:
    if ch not in COMMANDS:
        raise ValueError(f"not a TickTags command character: {ch!r}")
    return ch


def command_name(ch: str) -> str:
    return COMMANDS[command_char(ch)][0]


def base_glyph_name(ch: str) -> str:
    return COMMANDS[command_char(ch)][1]


def tag_glyph_name(ch: str) -> str:
    return f"tag.{command_name(ch)}"


TAG_TO_CHAR: dict[str, str] = {tag_glyph_name(ch): ch for ch in COMMANDS}


def text_from_tag_names(names: list[str] | tuple[str, ...]) -> str:
    """Rebuild the tick string from final ``tag.*`` glyph names."""
    chars: list[str] = []
    for name in names:
        if name not in TAG_TO_CHAR:
            raise ValueError(f"not a command tag glyph: {name!r}")
        chars.append(TAG_TO_CHAR[name])
    return "".join(chars)


def state_from_advance(advance: int) -> State:
    """Decode a single final-state glyph's advance (10..320) to its state."""
    if not isinstance(advance, int) or isinstance(advance, bool):
        raise TypeError("advance must be an integer number of font units")
    offset = advance - STATE_ADVANCE_MIN
    if offset < 0 or offset % STATE_ADVANCE_STEP != 0:
        raise ValueError(f"invalid final-state advance: {advance}")
    code = offset // STATE_ADVANCE_STEP
    if code >= STATE_COUNT:
        raise ValueError(f"final-state advance {advance} is outside 10..320 in steps of 10")
    return State.from_code(code)


def tick_glyph_name(ch: str, state: State) -> str:
    return f"tick.{command_name(ch)}.s{state.code:02d}"


def state_advance_for_code(code: int) -> int:
    return STATE_ADVANCE_MIN + STATE_ADVANCE_STEP * code


def step(state: State, ch: str) -> State:
    """Pure one-tick transition, including idle as a real tick."""
    command_char(ch)
    if ch == "w":
        return State(state.x, min(GRID_SIZE - 1, state.y + 1), state.flag)
    if ch == "s":
        return State(state.x, max(0, state.y - 1), state.flag)
    if ch == "a":
        return State(max(0, state.x - 1), state.y, state.flag)
    if ch == "d":
        return State(min(GRID_SIZE - 1, state.x + 1), state.y, state.flag)
    if ch == "f":
        return State(state.x, state.y, state.flag ^ 1)
    # "."
    return state


def walk(text: str, initial: State = START) -> tuple[State, ...]:
    """Return the state after each tick of *text* (one entry per character)."""
    state = initial
    states: list[State] = []
    for ch in text:
        state = step(state, ch)
        states.append(state)
    return tuple(states)


def ticks_from_text(text: str) -> str:
    """Strictly validate that every character is a command character."""
    for ch in text:
        command_char(ch)
    return text


def expected_tag_names(text: str) -> tuple[str, ...]:
    return tuple(tag_glyph_name(ch) for ch in ticks_from_text(text))


def expected_glyph_names(text: str) -> tuple[str, ...]:
    """Normalized HarfBuzz glyph sequence for a non-empty command string.

    One ``tag.<command>`` per input tick, followed by one final ``state.*``
    glyph. An empty string normalizes to no glyphs.
    """
    if text == "":
        return ()
    ticks_from_text(text)
    states = walk(text)
    return expected_tag_names(text) + (states[-1].glyph_name,)


def pack_width(tick_count: int, state: State) -> int:
    """Width rule: 600 units per tick plus a 10..320-unit state remainder."""
    if tick_count < 0:
        raise ValueError("tick_count must be non-negative")
    if tick_count == 0:
        if state != START:
            raise ValueError("an empty history has no final state glyph")
        return 0
    return TICK_ADVANCE * tick_count + state.advance


def unpack_width(width: int) -> tuple[int, State | None]:
    """Decode the width rule. Return ``(tick_count, final_state)``.

    For supported command-only text this is exact when HarfBuzz shapes at
    units-per-em scale (or when an editor width is converted to font units).
    """
    if not isinstance(width, int) or isinstance(width, bool):
        raise TypeError("width must be an integer number of font units")
    if width < 0:
        raise ValueError("width must be non-negative")
    if width == 0:
        return 0, None
    tick_count, remainder = divmod(width, TICK_ADVANCE)
    offset = remainder - STATE_ADVANCE_MIN
    if offset < 0 or offset % STATE_ADVANCE_STEP != 0:
        raise ValueError(f"width {width} does not match the TickTags width rule")
    code = offset // STATE_ADVANCE_STEP
    if code >= STATE_COUNT:
        raise ValueError(f"width {width} encodes state code {code}, outside 0..31")
    return tick_count, State.from_code(code)
