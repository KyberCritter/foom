"""Confirmed-hit experiment; copyright (c) 2026 Scott Ratchford, MIT."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "DOOM/linuxdoom-1.10"


def constants(source=SOURCE):
    text = (source / "info.c").read_text()
    actor = text.split("// MT_POSSESSED", 1)[1].split("},", 1)[0]
    def field(name):
        return int(re.search(r"(\d+)\s*,\s*// " + name + r"\b", actor).group(1))
    return field("spawnhealth"), field("painchance")


# Lowercase: externally confirmed no-pain; uppercase: confirmed pain.
# r: externally confirmed pain has ended; .: no observation.
EVENTS = {"a": (5, False), "b": (10, False), "c": (15, False),
          "A": (5, True), "B": (10, True), "C": (15, True)}


def step(state, event):
    health, phase = state
    if event in EVENTS and health > 0:
        damage, pain = EVENTS[event]
        health -= damage
        if health <= 0:
            phase = "dead"
        elif pain:
            phase = "pain"
    elif event == "r" and phase == "pain":
        phase = "living"
    elif event not in EVENTS and event not in ".r":
        raise ValueError(event)
    return health, phase


def states(health):
    # Damage is in multiples of five; keep negative lethal health.
    return [(h, phase) for h in range(health, -15, -5)
            for phase in (("living", "pain") if h > 0 else ("dead",))]
