#!/usr/bin/env python3
"""Build the visible, bounded motion diagnostic from the committed base font.

Copyright (c) 2026 Scott Ratchford. MIT license (see LICENSE).

motion_font/ is invoked read-only as a separate process.  Its generated GSUB
table is kept byte-for-byte; this script only gives the existing glyphs normal
outlines, wider state advances and (by default) COLRv0 colour overlays.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

try:
    from .display_font import decorate, update_metrics_and_names
except ImportError:  # Direct execution: python3 motion_display/build_display.py
    from display_font import decorate, update_metrics_and_names

from fontTools.ttLib import TTFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BASE_BUILDER = ROOT / "motion_font" / "build.py"
FIXED_TIMESTAMP = 2082844800  # 2026-01-01 UTC in the TrueType epoch.


def build_base(output: str | os.PathLike[str]) -> Path:
    """Run the unmodified motion_font builder to *output* and return its path."""
    output = Path(output)
    if not BASE_BUILDER.is_file():
        raise FileNotFoundError(f"committed base builder not found: {BASE_BUILDER}")
    subprocess.run([sys.executable, str(BASE_BUILDER), str(output)], check=True)
    return output


def build(output: str | os.PathLike[str], *, color: bool = True) -> Path:
    """Write a complete diagnostic TTF to *output*.

    The output may be anywhere except motion_font/.  All intermediate files live
    in a private temporary directory and are removed on return or failure.
    """
    output = Path(output).expanduser()
    resolved_output = output.resolve()
    if resolved_output == ROOT or ROOT in resolved_output.parents:
        raise ValueError("refusing to write a generated font inside the repository; use a temporary path outside it")
    with tempfile.TemporaryDirectory(prefix="motion_display_") as temp:
        temp_dir = Path(temp)
        base_path = build_base(temp_dir / "base.ttf")
        metadata = json.loads(Path(str(base_path) + ".json").read_text())
        if metadata.get("limit") != 4:
            raise ValueError("expected the committed four-tick base font")
        states = metadata["states"]

        font = TTFont(base_path, recalcBBoxes=True, recalcTimestamp=False)
        base_order = list(font.getGlyphOrder())
        base_gsub = font.getTableData("GSUB")
        base_cmap = dict(font.getBestCmap())
        missing = [name for name in base_order if name.startswith("state") and name not in states]
        if missing:
            raise ValueError(f"state sidecar is missing glyphs: {missing[:3]}")

        decorate(font, base_order, states, color=color)
        update_metrics_and_names(font)
        font["head"].created = font["head"].modified = FIXED_TIMESTAMP
        font.recalcTimestamp = False

        candidate = temp_dir / "display.ttf"
        font.save(candidate)

        # Verify the shaping-relevant data before publishing the file.  Existing
        # glyph IDs stay put because colour helpers, when present, are appended.
        check = TTFont(candidate)
        ordered = check.getGlyphOrder()
        if ordered[: len(base_order)] != base_order:
            raise RuntimeError("existing glyph IDs changed while adding outlines")
        if check.getTableData("GSUB") != base_gsub:
            raise RuntimeError("GSUB table changed; refusing to publish")
        if check.getBestCmap() != base_cmap:
            raise RuntimeError("character map changed; refusing to publish")
        if color:
            if check["COLR"].version != 0 or check["CPAL"].numPaletteEntries != 3:
                raise RuntimeError("unexpected colour table layout")
        elif "COLR" in check or "CPAL" in check:
            raise RuntimeError("monochrome build unexpectedly contains colour tables")

        output.parent.mkdir(parents=True, exist_ok=True)
        staged = temp_dir / "publish.ttf"
        shutil.copyfile(candidate, staged)
        os.replace(staged, output)
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", help="output .ttf path (generate outside the repository)")
    parser.add_argument(
        "--plain",
        action="store_true",
        help="omit COLR/CPAL; keep the identical monochrome outline fallback",
    )
    args = parser.parse_args(argv)
    path = build(args.output, color=not args.plain)
    size = path.stat().st_size
    mode = "monochrome outlines" if args.plain else "outlines + COLRv0/CPAL"
    print(f"Wrote {path} ({size} bytes, {mode}; GSUB byte-identical to motion_font)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
