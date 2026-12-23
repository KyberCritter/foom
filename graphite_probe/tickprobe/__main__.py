"""CLI for the Graphite Tick Probe.

Build:
  python -m tickprobe build --toolchain "$GRAPHITE_TOOLCHAIN" \
      --output build/GraphiteTickProbe.ttf

Probe (same font, three shaper paths):
  python -m tickprobe probe w..f --shaper graphite2
  python -m tickprobe probe w..f --shaper ot
  python -m tickprobe probe w..f --shaper auto
  python -m tickprobe probe w..f --shaper uharfbuzz
  python -m tickprobe probe w..f --shaper graphite2 --feature calc=off
  python -m tickprobe probe w..f --shaper ot --feature calt=0
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .build_font import build_font, sha256_file
from .model import expected_control_layout, expected_total_width
from .shape import (
    classify_result,
    decode_control_result,
    decode_graphite_result,
    shape_hb_pick,
    shape_uharfbuzz,
)


def _probe(args: argparse.Namespace) -> int:
    font_path = Path(args.font)
    if not font_path.is_file():
        print(
            f"font not found: {font_path} (run: python -m tickprobe build)",
            file=sys.stderr,
        )
        return 2
    features = list(args.feature or [])
    if args.shaper == "uharfbuzz":
        result = shape_uharfbuzz(font_path, args.text, features)
    else:
        result = shape_hb_pick(
            font_path, args.text, args.shaper, toolchain=args.toolchain,
            features=features,
        )
    path = classify_result(result)
    payload = {
        "input": args.text,
        "font": str(font_path),
        "requested_shaper": args.shaper,
        "shaper_family": result.shaper_family,
        "available_shapers": list(result.available_shapers),
        "features": features,
        "path": path,
        "result": result.to_dict(),
    }
    if path == "graphite-arithmetic":
        payload["decoded"] = decode_graphite_result(result)
        payload["reference_width"] = expected_total_width(args.text)
    elif path == "gsub-control":
        payload["decoded"] = decode_control_result(result)
        expected_names, _ = expected_control_layout(args.text)
        payload["reference_control_glyphs"] = list(expected_names)

    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True))
        return 0

    print(f"input: {args.text!r}")
    print(f"requested shaper: {args.shaper} ({result.shaper_family})")
    print(f"features: {features or '(defaults)'}")
    print(f"path: {path}")
    print("glyphs:")
    decoded_states = (
        payload.get("decoded", {}).get("states", [])
        if path == "graphite-arithmetic"
        else []
    )
    for index, glyph in enumerate(result.glyphs):
        detail = f"advance={glyph.advance}"
        if index < len(decoded_states) and decoded_states[index] is not None:
            p, v = decoded_states[index]
            detail += f" -> p={p} v={v:+d}"
        print(f"  {glyph.name:<14} cluster={glyph.cluster} {detail}")
    print(f"width: {result.width} font units")
    if path == "graphite-arithmetic":
        decoded = payload["decoded"]
        print(f"decoded states: {decoded['states']}")
        print(
            "reference width: "
            f"{payload['reference_width']} (match={decoded['width_matches_reference']})"
        )
    elif path == "gsub-control":
        decoded = payload["decoded"]
        print(
            "GSUB control is a static mapping to control.* glyphs at 600 units; "
            f"matches expected mapping={decoded['static_mapping_matches']}"
        )
    elif path == "baseline":
        print("baseline path: base glyphs at fixed 600 units (no recurrence, no control replacement)")
    return 0


def _build(args: argparse.Namespace) -> int:
    path = build_font(args.output, args.toolchain)
    print(f"built {path} sha256={sha256_file(path)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tickprobe",
        description="Graphite signed tick recurrence probe with GSUB control",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build", help="build build/GraphiteTickProbe.ttf")
    build.add_argument("--output", default="build/GraphiteTickProbe.ttf")
    build.add_argument("--toolchain", default=None)
    build.set_defaults(func=_build)

    probe = sub.add_parser("probe", help="shape one text on a selected shaper path")
    probe.add_argument("text")
    probe.add_argument(
        "--shaper",
        choices=("graphite2", "ot", "auto", "uharfbuzz"),
        default="graphite2",
    )
    probe.add_argument("--font", default="build/GraphiteTickProbe.ttf")
    probe.add_argument("--toolchain", default=None)
    probe.add_argument(
        "--feature",
        action="append",
        help="HarfBuzz feature string, e.g. calc=off or calt=0 (repeatable)",
    )
    probe.add_argument("--json", action="store_true")
    probe.set_defaults(func=_probe)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
