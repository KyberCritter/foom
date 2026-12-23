"""CLI for the stock-GSUB DOOM 1.10 pistol state-machine probe.

Build:
  python -m weaponfont build --output build/PistolTickProbe.ttf
Probe with HarfBuzz:
  python -m weaponfont probe 'fffffffffffffff....'
  python -m weaponfont probe 'fffffffffffffff....' --json
  python -m weaponfont probe 'fffffffffffffff....' --calt 0 --json
Derived DOOM timing:
  python -m weaponfont timing
Oracle comparison (requires a compiled oracle executable):
  ORACLE_OBSERVE=1 python -m weaponfont oracle 'fffffffffffffff....' \
      --oracle-binary /path/to/temp/oracle
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .build_font import build_font, sha256_file
from .doom_source import DEFAULT_DOOM_SOURCE, PistolTiming, load_pistol_timing
from .model import PistolMachine
from .oracle import WAD_PATH, compare_oracle_to_model, observe
from .shape import classify_result, decode_result, shape_harfbuzz


def _timing_dict(machine: PistolMachine, timing: PistolTiming) -> dict:
    held = machine.simulate("f" * 40)
    early = machine.simulate("f" * 14 + "." * 3)
    first_fire = machine.simulate("f" * 15 + "." * 12)
    return {
        "doom_source": str(DEFAULT_DOOM_SOURCE),
        "states": {
            "p1_tics": timing.p1_tics,
            "p2_tics": timing.p2_tics,
            "p3_tics": timing.p3_tics,
            "p4_tics": timing.p4_tics,
        },
        "raise": {
            "raise_speed": timing.raise_speed,
            "weapon_bottom": timing.weapon_bottom,
            "weapon_top": timing.weapon_top,
            "initial_sy": timing.initial_sy,
            "raise_steps_before_tick_1": timing.raise_steps,
        },
        "initial_ammo": timing.initial_ammo,
        "max_shots_modeled": machine.max_shots,
        "held_fire_shots_ticks_first_40": list(held.shot_ticks),
        "held_fire_shot_period_ticks": (
            held.shot_ticks[1] - held.shot_ticks[0]
            if len(held.shot_ticks) >= 2
            else None
        ),
        "early_f_released_before_ready_shot_ticks": list(early.shot_ticks),
        "first_shot_tick_when_held": list(first_fire.shot_ticks),
        "fsm_states_after_a_tick": len(machine.after_tick_states),
        "gsub_output_glyphs": len(machine.reachable_glyphs),
        "gsub_transition_rows": len(machine.transition_table()),
        "gsub_start_rows": len(machine.start_transitions()),
    }


def _timing(args: argparse.Namespace) -> int:
    timing = load_pistol_timing(args.doom_source)
    machine = PistolMachine(timing)
    payload = _timing_dict(machine, timing)
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


def _build(args: argparse.Namespace) -> int:
    path = build_font(args.output, args.doom_source)
    print(f"built {path} sha256={sha256_file(path)}")
    return 0


def _probe(args: argparse.Namespace) -> int:
    font_path = Path(args.font)
    if not font_path.is_file():
        print(f"font not found: {font_path}", file=sys.stderr)
        return 2
    timing = load_pistol_timing(args.doom_source)
    machine = PistolMachine(timing)
    result = shape_harfbuzz(font_path, args.text, {"calt": int(args.calt)})
    path = classify_result(result, machine)
    payload = {
        "input": args.text,
        "font": str(font_path),
        "shaper": result.shaper,
        "features": result.features,
        "path": path,
        "result": result.to_dict(),
    }
    if path == "weapon-fsm":
        payload["decoded"] = decode_result(result, machine)
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True))
        return 0
    print(f"input: {args.text!r}")
    print(f"shaper: {result.shaper}; features={result.features}")
    print(f"path: {path}")
    print("glyphs:")
    for index, glyph in enumerate(result.glyphs):
        print(
            f"  {glyph.name:<24} cluster={glyph.cluster:<3} advance={glyph.advance}"
        )
    print(f"width: {result.width} font units")
    if path == "weapon-fsm":
        decoded = payload["decoded"]
        print(f"shots: {decoded['shots']} at ticks {decoded['shot_ticks']}")
        print(
            f"ammo remaining: {decoded['ammo_remaining']} "
            f"(decoded from width: {decoded['width_decode']})"
        )
        print(f"final state: {decoded['final_state']}")
    elif path == "baseline":
        print("baseline path: base glyphs at fixed 600 units (calt=0)")
    return 0


def _oracle(args: argparse.Namespace) -> int:
    timing = load_pistol_timing(args.doom_source)
    machine = PistolMachine(timing)
    summary = observe(args.oracle_binary, args.text, args.wad)
    failures = compare_oracle_to_model(summary, machine)
    unblocked_failures = summary.unblocked_criteria_failures()
    payload = {
        "input": args.text,
        "oracle_bullets_initial": summary.initial_bullets,
        "oracle_bullets_final": summary.final_bullets,
        "oracle_shot_ticks": list(summary.shot_ticks),
        "oracle_drops": [
            {
                "tick": drop.tick,
                "amount": drop.amount,
                "before": drop.before,
                "after": drop.after,
            }
            for drop in summary.drops
        ],
        "model_shot_ticks": list(machine.expected_shot_ticks(args.text)),
        "model_final_ammo": machine.simulate(args.text).ammo_remaining,
        "mismatches": failures,
        "unblocked": summary.unblocked,
        "unblocked_criteria_failures": unblocked_failures,
        "health_range": [summary.min_health, summary.max_health],
        "final_kills": summary.final_kills,
        "playerstates": sorted(set(summary.playerstates)),
    }
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        print(f"input: {args.text!r}")
        print(
            f"oracle bullets {summary.initial_bullets} -> {summary.final_bullets}; "
            f"drops={[(d.tick, d.amount) for d in summary.drops]}"
        )
        print(
            f"model shots={machine.expected_shot_ticks(args.text)}; "
            f"ammo remaining={machine.simulate(args.text).ammo_remaining}"
        )
        print(
            f"mismatches={failures or 'none'}; unblocked={summary.unblocked}; "
            f"unblocked failures={unblocked_failures or 'none'}"
        )
    return 0 if not failures else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m weaponfont",
        description="Stock-GSUB DOOM 1.10 pistol state-machine probe",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build", help="build build/PistolTickProbe.ttf")
    build.add_argument("--output", default="build/PistolTickProbe.ttf")
    build.add_argument("--doom-source", default=str(DEFAULT_DOOM_SOURCE))
    build.set_defaults(func=_build)

    timing = sub.add_parser("timing", help="show source-derived timing constants")
    timing.add_argument("--doom-source", default=str(DEFAULT_DOOM_SOURCE))
    timing.set_defaults(func=_timing)

    probe = sub.add_parser("probe", help="shape a transcript with HarfBuzz")
    probe.add_argument("text")
    probe.add_argument("--font", default="build/PistolTickProbe.ttf")
    probe.add_argument("--calt", choices=("0", "1"), default="1")
    probe.add_argument("--doom-source", default=str(DEFAULT_DOOM_SOURCE))
    probe.add_argument("--json", action="store_true")
    probe.set_defaults(func=_probe)

    oracle = sub.add_parser("oracle", help="compare ORACLE_OBSERVE=1 with the model")
    oracle.add_argument("text")
    oracle.add_argument("--oracle-binary", required=True)
    oracle.add_argument("--wad", default=str(WAD_PATH))
    oracle.add_argument("--doom-source", default=str(DEFAULT_DOOM_SOURCE))
    oracle.add_argument("--json", action="store_true")
    oracle.set_defaults(func=_oracle)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
