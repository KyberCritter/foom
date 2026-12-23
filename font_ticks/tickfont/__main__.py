"""Command-line entry point: build the prototype or probe one text with HarfBuzz.

Examples:
    python -m tickfont build --output build/TickTags.ttf
    python -m tickfont probe w..f --font build/TickTags.ttf
    python -m tickfont probe w..f --font build/TickTags.ttf --json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .build_font import build_font, sha256_file
from .shape import decode_normalized, hb_version, shape_file


def _probe(args: argparse.Namespace) -> int:
    font_path = Path(args.font)
    if not font_path.exists():
        print(
            f"font not found: {font_path} (build it first with: python -m tickfont build)",
            file=sys.stderr,
        )
        return 2
    features = {"calt": int(args.calt)}
    result = shape_file(font_path, args.text, features)
    payload = {
        "input": args.text,
        "font": str(font_path),
        "shaper": f"HarfBuzz {hb_version()} (uharfbuzz)",
        "script": "Latn",
        "language": "en",
        "direction": "ltr",
        "features": features,
        "result": result.to_dict(),
    }
    if args.calt == "1":
        try:
            payload["normalized"] = decode_normalized(result)
        except ValueError as exc:
            payload["normalized_error"] = str(exc)
            if args.json:
                print(json.dumps(payload, indent=2, sort_keys=True))
            else:
                print(f"error: {exc}", file=sys.stderr)
            return 1

    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True))
        return 0

    print(f"input: {args.text!r}")
    print(f"shaper: {payload['shaper']}; features={features}")
    print("glyphs:")
    for glyph in result.glyphs:
        print(
            f"  {glyph.name:<20} cluster={glyph.cluster} advance={glyph.advance} "
            f"offset=({glyph.x_offset},{glyph.y_offset})"
        )
    print(f"width: {result.width} font units")
    if "normalized" in payload:
        info = payload["normalized"]
        print(f"tick_count: {info['tick_count']} ({info['ticks']!r})")
        if info["state"] is not None:
            state = info["state"]
            print(
                "state: "
                f"x={state['x']} y={state['y']} flag={state['flag']} "
                f"(code {state['code']}, {state['glyph']})"
            )
        print(f"width decodes to: ticks={info['width_tick_count']} state={info['width_state']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tickfont",
        description="TickTags Prototype: source-only OpenType tick-tag experiment",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build", help="build build/TickTags.ttf reproducibly")
    build.add_argument("--output", default="build/TickTags.ttf")
    build.set_defaults(func=lambda args: _build(args))

    probe = sub.add_parser("probe", help="shape one text with HarfBuzz")
    probe.add_argument("text", help="command string over w a s d f .")
    probe.add_argument("--font", default="build/TickTags.ttf")
    probe.add_argument("--calt", choices=("0", "1"), default="1")
    probe.add_argument("--json", action="store_true")
    probe.set_defaults(func=_probe)

    args = parser.parse_args(argv)
    return int(args.func(args))


def _build(args: argparse.Namespace) -> int:
    path = build_font(args.output)
    print(f"built {path} sha256={sha256_file(path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
