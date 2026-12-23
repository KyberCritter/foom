"""Reference state machine for the stock-GSUB DOOM 1.10 pistol probe.

One input character is one G_Ticker tick. Inputs:
    'f'  BT_ATTACK held for this tick
    '.'  BT_ATTACK released for this tick
Any other character is a barrier: it resets the weapon run to the initial
raise state and emits space/.notdef.

The state machine follows the DOOM 1.10 weapon psprite code:
  * initial raise: P_SetupPsprites/P_BringUpWeapon enters S_PISTOLUP and runs
    A_Raise once (WEAPONBOTTOM 128 -> 122); each tick then runs A_Raise until
    sy <= WEAPONTOP 32, entering S_PISTOL (A_WeaponReady) on the 15th tick.
  * S_PISTOL ready: held fire starts S_PISTOL1. Released fire stays ready.
  * S_PISTOL1 (4 tics) -> S_PISTOL2 (6 tics, A_FirePistol consumes one bullet
    on entry) -> S_PISTOL3 (4 tics) -> S_PISTOL4 (5-tick recovery action
    A_ReFire).
  * On entry to S_PISTOL4, A_ReFire immediately restarts S_PISTOL1 if fire is
    held on that tick; otherwise S_PISTOL4's 5 tics expire to S_PISTOL.
  * On S_PISTOL4 expiry / raise completion, A_WeaponReady starts S_PISTOL1 if
    fire is held on that tick.

The font exposes the state after every tick in one glyph name (tick.<event>.<state>).
Every tick glyph has advance 600, except the shot tick's state (p2_6) has 610:
    width = 600 * tick_count + 10 * shots
    shots = (width % 600) // 10, tick_count = width // 600
Ammo remaining = initial_ammo - shots. No-ammo behavior is deliberately not
modeled: transcripts must leave at least one bullet (shots <= initial_ammo-1).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from .doom_source import PistolTiming

TICK_ADVANCE = 600
SHOT_BONUS = 10
EVENTS = ("f", ".")
EVENT_GLYPHS = {"f": "f", ".": "period"}
EVENT_WORDS = {"f": "f", ".": "dot"}
OUTPUT_PREFIX = "tick"


class AmmoExhaustedError(ValueError):
    """The transcript would require the unmodeled no-ammo/fist-lowering path."""


@dataclass(frozen=True)
class Tick:
    index: int  # 1-based command index
    char: str
    event: str | None  # 'f', '.', or None for a barrier character
    state_before: str
    state_after: str
    glyph: str
    advance: int
    shot: int  # 1 on the tick A_FirePistol consumes a bullet, else 0
    ammo_after: int


@dataclass(frozen=True)
class Simulation:
    text: str
    initial_state: str
    initial_ammo: int
    ticks: tuple[Tick, ...]
    shots: int
    ammo_remaining: int
    width: int

    @property
    def glyphs(self) -> tuple[str, ...]:
        return tuple(tick.glyph for tick in self.ticks)

    @property
    def advances(self) -> tuple[int, ...]:
        return tuple(tick.advance for tick in self.ticks)

    @property
    def states(self) -> tuple[str, ...]:
        """State after every tick (for barrier ticks, the reset initial state)."""
        return tuple(tick.state_after for tick in self.ticks)

    @property
    def shot_ticks(self) -> tuple[int, ...]:
        return tuple(tick.index for tick in self.ticks if tick.shot)

    @property
    def final_state(self) -> str:
        return self.ticks[-1].state_after if self.ticks else self.initial_state

    @property
    def final_glyph(self) -> str | None:
        return self.ticks[-1].glyph if self.ticks else None


@dataclass(frozen=True)
class WidthDecode:
    tick_count: int
    shots: int
    ammo_remaining: int


@dataclass(frozen=True)
class Transition:
    previous_state: str
    event: str
    next_state: str
    shot: int
    glyph: str


def _fsm_state_name(prefix: str, remaining: int) -> str:
    if prefix == "up":
        return f"up{remaining}"
    return f"{prefix}_{remaining}"


def parse_fsm_state(state: str) -> tuple[str, int]:
    if state.startswith("up"):
        return "up", int(state[2:])
    prefix, _, rest = state.partition("_")
    if prefix not in ("p1", "p2", "p3", "p4") or not rest.isdigit():
        raise ValueError(f"unknown pistol FSM state: {state!r}")
    return prefix, int(rest)


class PistolMachine:
    """Finite-state machine compiled into the font's single GSUB lookup."""

    def __init__(self, timing: PistolTiming):
        self.timing = timing
        self.p1_tics = timing.p1_tics
        self.p2_tics = timing.p2_tics
        self.p3_tics = timing.p3_tics
        self.p4_tics = timing.p4_tics
        self.raise_steps = timing.raise_steps
        self.initial_ammo = timing.initial_ammo
        self.max_shots = timing.initial_ammo - 1  # no-ammo path not modeled
        self.initial_state = _fsm_state_name("up", timing.raise_steps)
        self.shot_state = _fsm_state_name("p2", timing.p2_tics)
        self.ready_state = "ready"
        self.p1_start_state = _fsm_state_name("p1", timing.p1_tics)
        self.p3_start_state = _fsm_state_name("p3", timing.p3_tics)
        self.p4_start_state = _fsm_state_name("p4", timing.p4_tics)

        self.reachable_glyphs = self._compute_reachable_glyphs()
        self.after_tick_states = self._compute_after_tick_states()
        self.glyphs_by_state = self._build_glyphs_by_state()

    # ---- state transition -------------------------------------------------

    def transition(self, state: str, event: str) -> tuple[str, int]:
        """Return (state_after_tick, shot_delta) for one engine tick."""
        if event not in EVENTS:
            raise ValueError(f"not a pistol event: {event!r}")
        if state == self.ready_state:
            # A_WeaponReady fires immediately if BT_ATTACK is held this tick.
            if event == "f":
                return self.p1_start_state, 0
            return self.ready_state, 0

        prefix, remaining = parse_fsm_state(state)
        if prefix == "up":
            if not 1 <= remaining <= self.raise_steps:
                raise ValueError(f"invalid raise state: {state}")
            if remaining > 1:
                return _fsm_state_name("up", remaining - 1), 0
            # A_Raise reached WEAPONTOP and P_SetPsprite entered S_PISTOL;
            # its A_WeaponReady action sees this tick's fire button.
            if event == "f":
                return self.p1_start_state, 0
            return self.ready_state, 0

        if prefix == "p1":
            if not 1 <= remaining <= self.p1_tics:
                raise ValueError(f"invalid p1 state: {state}")
            if remaining > 1:
                return _fsm_state_name("p1", remaining - 1), 0
            # tics reached zero -> P_SetPsprite(S_PISTOL2) runs A_FirePistol.
            return self.shot_state, 1

        if prefix == "p2":
            if not 1 <= remaining <= self.p2_tics:
                raise ValueError(f"invalid p2 state: {state}")
            if remaining > 1:
                return _fsm_state_name("p2", remaining - 1), 0
            return self.p3_start_state, 0

        if prefix == "p3":
            if not 1 <= remaining <= self.p3_tics:
                raise ValueError(f"invalid p3 state: {state}")
            if remaining > 1:
                return _fsm_state_name("p3", remaining - 1), 0
            # tics reached zero -> P_SetPsprite(S_PISTOL4) runs A_ReFire
            # immediately. Held fire restarts S_PISTOL1 and skips P4's timer.
            if event == "f":
                return self.p1_start_state, 0
            return self.p4_start_state, 0

        if prefix == "p4":
            if not 1 <= remaining <= self.p4_tics:
                raise ValueError(f"invalid p4 state: {state}")
            if remaining > 1:
                return _fsm_state_name("p4", remaining - 1), 0
            # Recovery tics expired -> S_PISTOL; A_WeaponReady checks input.
            if event == "f":
                return self.p1_start_state, 0
            return self.ready_state, 0

        raise ValueError(f"unknown pistol FSM state: {state!r}")

    # ---- observables ------------------------------------------------------

    @staticmethod
    def event_word(event: str) -> str:
        if event not in EVENTS:
            raise ValueError(f"not a pistol event: {event!r}")
        return EVENT_WORDS[event]

    def glyph_for(self, event: str, state: str) -> str:
        return f"{OUTPUT_PREFIX}.{self.event_word(event)}.{state}"

    def advance_for_state(self, state: str) -> int:
        # p2_tics is entered only on the tick A_FirePistol consumes a bullet.
        return TICK_ADVANCE + (SHOT_BONUS if state == self.shot_state else 0)

    def advance_for_glyph(self, glyph: str) -> int:
        if glyph in ("space", ".notdef"):
            return TICK_ADVANCE
        parts = glyph.split(".")
        if len(parts) != 3 or parts[0] != OUTPUT_PREFIX:
            raise ValueError(f"not a weapon-font tick glyph: {glyph!r}")
        return self.advance_for_state(parts[2])

    def canonical_states(self) -> tuple[str, ...]:
        states: list[str] = []
        states += [_fsm_state_name("up", k) for k in range(self.raise_steps, 0, -1)]
        states.append(self.ready_state)
        states += [_fsm_state_name("p1", k) for k in range(self.p1_tics, 0, -1)]
        states += [_fsm_state_name("p2", k) for k in range(self.p2_tics, 0, -1)]
        states += [_fsm_state_name("p3", k) for k in range(self.p3_tics, 0, -1)]
        states += [_fsm_state_name("p4", k) for k in range(self.p4_tics, 0, -1)]
        return tuple(states)

    def _compute_reachable_glyphs(self) -> tuple[str, ...]:
        queue: deque[str] = deque([self.initial_state])
        visited_states: set[str] = set()
        glyphs: set[str] = set()
        while queue:
            state = queue.popleft()
            for event in EVENTS:
                next_state, _shot = self.transition(state, event)
                glyphs.add(self.glyph_for(event, next_state))
                if next_state not in visited_states:
                    visited_states.add(next_state)
                    queue.append(next_state)
        order = {state: index for index, state in enumerate(self.canonical_states())}
        return tuple(
            sorted(
                glyphs,
                key=lambda glyph: (
                    order[glyph.split(".")[2]],
                    EVENTS.index(next(e for e in EVENTS if EVENT_WORDS[e] == glyph.split(".")[1])),
                ),
            )
        )

    def _compute_after_tick_states(self) -> tuple[str, ...]:
        states = {
            glyph.split(".")[2] for glyph in self.reachable_glyphs
        }
        order = {state: index for index, state in enumerate(self.canonical_states())}
        return tuple(sorted(states, key=order.__getitem__))

    def _build_glyphs_by_state(self) -> dict[str, tuple[str, ...]]:
        mapping: dict[str, list[str]] = {state: [] for state in self.after_tick_states}
        for state in self.after_tick_states:
            for event in EVENTS:
                glyph = self.glyph_for(event, state)
                if glyph in self.reachable_glyphs:
                    mapping[state].append(glyph)
        return {state: tuple(glyphs) for state, glyphs in mapping.items()}

    def transition_table(self) -> tuple[Transition, ...]:
        """Every reachable (previous state, event) -> next state/action rule."""
        rows: list[Transition] = []
        for state in self.after_tick_states:
            for event in EVENTS:
                next_state, shot = self.transition(state, event)
                rows.append(
                    Transition(
                        previous_state=state,
                        event=event,
                        next_state=next_state,
                        shot=shot,
                        glyph=self.glyph_for(event, next_state),
                    )
                )
        return tuple(rows)

    def start_transitions(self) -> tuple[Transition, ...]:
        rows: list[Transition] = []
        for event in EVENTS:
            next_state, shot = self.transition(self.initial_state, event)
            rows.append(
                Transition(
                    previous_state=self.initial_state,
                    event=event,
                    next_state=next_state,
                    shot=shot,
                    glyph=self.glyph_for(event, next_state),
                )
            )
        return tuple(rows)

    # ---- simulation and width decoding -----------------------------------

    def simulate(self, text: str) -> Simulation:
        state = self.initial_state
        ammo = self.initial_ammo
        shots = 0
        ticks: list[Tick] = []
        for index, char in enumerate(text, start=1):
            if char not in EVENTS:
                # Space/unknown character: barrier, resets the weapon run.
                state = self.initial_state
                glyph = "space" if char == " " else ".notdef"
                ticks.append(
                    Tick(
                        index=index,
                        char=char,
                        event=None,
                        state_before=self.initial_state,
                        state_after=self.initial_state,
                        glyph=glyph,
                        advance=TICK_ADVANCE,
                        shot=0,
                        ammo_after=ammo,
                    )
                )
                continue
            state_before = state
            next_state, shot = self.transition(state_before, char)
            if shot:
                if shots + shot > self.max_shots:
                    raise AmmoExhaustedError(
                        "transcript would require the unmodeled no-ammo/fist path "
                        f"(shots would exceed {self.max_shots})"
                    )
                shots += shot
                ammo -= shot
            ticks.append(
                Tick(
                    index=index,
                    char=char,
                    event=char,
                    state_before=state_before,
                    state_after=next_state,
                    glyph=self.glyph_for(char, next_state),
                    advance=self.advance_for_state(next_state),
                    shot=shot,
                    ammo_after=ammo,
                )
            )
            state = next_state
        width = sum(tick.advance for tick in ticks)
        return Simulation(
            text=text,
            initial_state=self.initial_state,
            initial_ammo=self.initial_ammo,
            ticks=tuple(ticks),
            shots=shots,
            ammo_remaining=ammo,
            width=width,
        )

    def decode_width(self, width: int) -> WidthDecode:
        if not isinstance(width, int) or isinstance(width, bool):
            raise TypeError("width must be an integer number of font units")
        if width < 0:
            raise ValueError("width must be non-negative")
        tick_count, remainder = divmod(width, TICK_ADVANCE)
        if remainder % SHOT_BONUS != 0:
            raise ValueError(f"width {width} does not follow the 600/10 encoding")
        shots = remainder // SHOT_BONUS
        if shots > self.max_shots:
            raise ValueError(
                f"width {width} decodes to {shots} shots, outside the modeled "
                f"ammo range 0..{self.max_shots}"
            )
        return WidthDecode(
            tick_count=tick_count,
            shots=shots,
            ammo_remaining=self.initial_ammo - shots,
        )

    def expected_sequence(self, text: str) -> tuple[str, ...]:
        return self.simulate(text).glyphs

    def expected_shot_ticks(self, text: str) -> tuple[int, ...]:
        return self.simulate(text).shot_ticks
