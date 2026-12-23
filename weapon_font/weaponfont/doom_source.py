"""Read pistol psprite timing constants from the supplied DOOM 1.10 source.

Only numeric constants and state-table structure are read at build time. No
DOOM source code is copied into this package or into the generated font.
See ../NOTICE and ../DOOM/LICENSE.TXT for upstream attribution.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DOOM_SOURCE = REPO_ROOT / "DOOM" / "linuxdoom-1.10"


@dataclass(frozen=True)
class DoomState:
    name: str
    sprite: str
    frame: int
    tics: int
    action: str
    nextstate: str
    misc1: int
    misc2: int


@dataclass(frozen=True)
class PistolTiming:
    """Derived pistol psprite constants (values for DOOM 1.10 in comments)."""

    # Timing from states S_PISTOL1..S_PISTOL4, derived from info.c.
    p1_tics: int  # 4: S_PISTOL1 before A_FirePistol
    p2_tics: int  # 6: S_PISTOL2, entered with A_FirePistol (ammo consumed)
    p3_tics: int  # 4: S_PISTOL3
    p4_tics: int  # 5: S_PISTOL4 recovery when fire is not held on entry
    # Raise geometry from p_pspr.c.
    raise_speed: int
    weapon_bottom: int
    weapon_top: int
    initial_sy: int
    raise_steps: int  # 15 remaining raise ticks before tick 1
    # Initial inventory from g_game.c G_PlayerReborn.
    initial_ammo: int  # 50
    # Weaponinfo state names from d_items.c.
    upstate: str
    downstate: str
    readystate: str
    atkstate: str
    flashstate: str
    # Selected state definitions from info.c, for verification and reports.
    states: tuple[DoomState, ...]

    def state(self, name: str) -> DoomState:
        for state in self.states:
            if state.name == name:
                return state
        raise KeyError(name)


_STATE_RE = re.compile(
    r"\{\s*(SPR_[A-Z0-9_]+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*\{([^}]*)\}\s*,"
    r"\s*(S_[A-Z0-9_]+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*\}\s*,\s*//\s*(S_[A-Z0-9_]+)"
)
_WEAPON_PISTOL_RE = re.compile(
    r"//\s*pistol\s+"
    r"(am_[A-Za-z0-9_]+)\s*,\s*"
    r"(S_[A-Za-z0-9_]+)\s*,\s*"
    r"(S_[A-Za-z0-9_]+)\s*,\s*"
    r"(S_[A-Za-z0-9_]+)\s*,\s*"
    r"(S_[A-Za-z0-9_]+)\s*,\s*"
    r"(S_[A-Za-z0-9_]+)"
)


def _read_source(source_dir: Path, filename: str) -> str:
    path = source_dir / filename
    if not path.is_file():
        raise FileNotFoundError(
            f"required DOOM 1.10 source file not found: {path} "
            "(build reads state constants from ../DOOM/linuxdoom-1.10)"
        )
    return path.read_text(encoding="latin-1")


def parse_states(info_c_text: str) -> dict[str, DoomState]:
    states: dict[str, DoomState] = {}
    for match in _STATE_RE.finditer(info_c_text):
        sprite, frame, tics, action, nextstate, misc1, misc2, name = match.groups()
        if name in states:
            raise ValueError(f"duplicate DOOM state definition for {name}")
        states[name] = DoomState(
            name=name,
            sprite=sprite,
            frame=int(frame),
            tics=int(tics),
            action=action.strip(),
            nextstate=nextstate,
            misc1=int(misc1),
            misc2=int(misc2),
        )
    if not states:
        raise ValueError("no DOOM state definitions parsed from info.c")
    return states


def _parse_fixed_define(p_pspr_text: str, name: str) -> int:
    match = re.search(
        rf"^\s*#define\s+{re.escape(name)}\s+"
        r"(?:(\d+)\s*\*\s*FRACUNIT|FRACUNIT\s*\*\s*(\d+))\b",
        p_pspr_text,
        re.MULTILINE,
    )
    if not match:
        raise ValueError(f"could not parse #define {name} ...*FRACUNIT from p_pspr.c")
    return int(match.group(1) or match.group(2))


def parse_pistol_weaponinfo(d_items_text: str) -> tuple[str, str, str, str, str, str]:
    match = _WEAPON_PISTOL_RE.search(d_items_text)
    if not match:
        raise ValueError("could not parse pistol entry from d_items.c weaponinfo")
    ammo, upstate, downstate, readystate, atkstate, flashstate = match.groups()
    if ammo != "am_clip":
        raise ValueError(f"pistol ammo is {ammo!r}, expected am_clip")
    return upstate, downstate, readystate, atkstate, flashstate, ammo


def load_pistol_timing(source_dir: str | Path | None = None) -> PistolTiming:
    """Derive the pistol timing constants from local DOOM 1.10 source files."""
    root = Path(source_dir).resolve() if source_dir else DEFAULT_DOOM_SOURCE
    info_text = _read_source(root, "info.c")
    items_text = _read_source(root, "d_items.c")
    pspr_text = _read_source(root, "p_pspr.c")
    game_text = _read_source(root, "g_game.c")

    states = parse_states(info_text)
    up, down, ready, atk, flash, _ammo = parse_pistol_weaponinfo(items_text)

    # Follow S_PISTOL1 -> S_PISTOL2 (A_FirePistol) -> S_PISTOL3 -> S_PISTOL4.
    s1 = states[atk]
    if s1.action != "NULL":
        raise ValueError(f"unexpected action on {s1.name}: {s1.action}")
    s2 = states[s1.nextstate]
    if s2.action != "A_FirePistol":
        raise ValueError(f"expected A_FirePistol on {s2.name}, got {s2.action}")
    s3 = states[s2.nextstate]
    if s3.action != "NULL":
        raise ValueError(f"unexpected action on {s3.name}: {s3.action}")
    s4 = states[s3.nextstate]
    if s4.action != "A_ReFire":
        raise ValueError(f"expected A_ReFire on {s4.name}, got {s4.action}")
    if s4.nextstate != ready:
        raise ValueError(f"{s4.name} does not return to {ready}")
    if states[ready].action != "A_WeaponReady" or states[ready].nextstate != ready:
        raise ValueError(f"unexpected ready state definition for {ready}")
    if states[up].action != "A_Raise" or states[up].nextstate != up:
        raise ValueError(f"unexpected raise state definition for {up}")

    raise_speed = _parse_fixed_define(pspr_text, "RAISESPEED")
    weapon_bottom = _parse_fixed_define(pspr_text, "WEAPONBOTTOM")
    weapon_top = _parse_fixed_define(pspr_text, "WEAPONTOP")
    if raise_speed <= 0 or not weapon_top < weapon_bottom:
        raise ValueError("invalid raise geometry constants in p_pspr.c")
    # P_BringUpWeapon sets sy = WEAPONBOTTOM and immediately enters the upstate,
    # whose A_Raise action subtracts RAISESPEED once during setup.
    initial_sy = weapon_bottom - raise_speed
    if initial_sy <= weapon_top:
        raise ValueError("pistol is already raised by setup; unexpected geometry")
    raise_steps = (initial_sy - weapon_top + raise_speed - 1) // raise_speed

    ammo_match = re.search(
        r"p->ammo\[am_clip\]\s*=\s*(\d+)\s*;", game_text
    )
    if not ammo_match:
        raise ValueError("could not parse initial pistol ammo from G_PlayerReborn")
    initial_ammo = int(ammo_match.group(1))

    selected = (states[up], states[ready], s1, s2, s3, s4, states[flash])
    for state in (s1, s2, s3, s4):
        if state.tics <= 0:
            raise ValueError(f"state {state.name} has non-positive tics {state.tics}")

    return PistolTiming(
        p1_tics=s1.tics,
        p2_tics=s2.tics,
        p3_tics=s3.tics,
        p4_tics=s4.tics,
        raise_speed=raise_speed,
        weapon_bottom=weapon_bottom,
        weapon_top=weapon_top,
        initial_sy=initial_sy,
        raise_steps=raise_steps,
        initial_ammo=initial_ammo,
        upstate=up,
        downstate=down,
        readystate=ready,
        atkstate=atk,
        flashstate=flash,
        states=tuple(selected),
    )
