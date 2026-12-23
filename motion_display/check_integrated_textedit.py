#!/usr/bin/env python3
"""Check the committed integrated E1M1 font in normal TextEdit (prepared RTFs).

Copyright (c) 2026 Scott Ratchford. MIT license (see LICENSE).

This script builds view_font/integrated.py read-only into a temporary output
directory, then runs motion_display/textedit_probe.py three times with prepared
RTFs: a combined ^w / ^w.. document at 256 pt and separate 512 pt documents for
exact column decoding.  It does not type, paste, or edit in TextEdit.  Every
output and screenshot goes to OUT, which must be outside the repository.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PROBE = HERE / "textedit_probe.py"
BUILDER = ROOT / "view_font" / "integrated.py"
PS_NAME = "E1M1IntegratedProbe"
FAMILY = "E1M1 Integrated Probe"


def classify(rgb: tuple[int, int, int]) -> str:
    r, g, b = rgb
    if r > 130 and r - b > 35 and r - g > 10:
        return "wall"
    if b > r + 4:
        return "sky"
    return "floor"


def is_wall(rgb: tuple[int, int, int]) -> bool:
    r, g, b = rgb
    return r > 130 and g > 100 and b > 70 and r - b > 35 and r - g > 10


def glyph_intervals(tt, glyph_name: str) -> tuple[tuple[int, int], ...]:
    """Read each rectangular contour of a wall_i glyph as (bottom, top) font units."""
    glyph = tt["glyf"][glyph_name]
    points = list(glyph.coordinates)
    intervals = []
    start = 0
    for end in glyph.endPtsOfContours:
        contour = points[start : end + 1]
        start = end + 1
        xs = [x for x, _ in contour]
        ys = [y for _, y in contour]
        if min(xs) != 0 or max(xs) != 32:
            raise AssertionError(f"{glyph_name}: contour is not full column width: x={min(xs)}..{max(xs)}")
        intervals.append((min(ys), max(ys)))
    return tuple(sorted(intervals))


def shape_wall_columns(font_path: Path, text: str):
    """Shape text with HarfBuzz and return 32 tuples of wall (bottom, top) intervals."""
    import uharfbuzz as hb
    from fontTools.ttLib import TTFont

    tt = TTFont(font_path)
    names = tt.getGlyphOrder()
    font = hb.Font(hb.Face(font_path.read_bytes()))
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, {"liga": True})
    shaped = [names[info.codepoint] for info in buf.glyph_infos]
    if len(shaped) != 32:
        raise AssertionError(f"{text!r} shaped to {len(shaped)} glyphs, expected 32 columns: {shaped[:4]}")
    columns = []
    for name in shaped:
        if not re.fullmatch(r"wall_\d+", name):
            raise AssertionError(f"expected a wall outline glyph, got {name}")
        columns.append(glyph_intervals(tt, name))
    return columns


def json_intervals(intervals) -> list[list[int]]:
    return [[bottom, top] for bottom, top in intervals]


def decode_viewport_columns(png_path: Path, expected, label: str) -> dict:
    """Recover wall (bottom, top) intervals for all 32 columns from a 512 pt screenshot."""
    from PIL import Image

    image = Image.open(png_path).convert("RGB")
    width, height = image.size
    pixels = image.load()
    wall_points = [
        (x, y)
        for y in range(140, min(height, 900))
        for x in range(20, width - 20)
        if is_wall(pixels[x, y])
    ]
    if not wall_points:
        raise AssertionError(f"{label}: no wall-coloured pixels found")
    wall_x = [p[0] for p in wall_points]
    wall_y = [p[1] for p in wall_points]
    x0, x1 = min(wall_x), max(wall_x)
    viewport_width = x1 - x0 + 1
    if viewport_width % 32:
        raise AssertionError(f"{label}: viewport width {viewport_width} is not 32 columns")
    column_width = viewport_width // 32
    viewport_height = viewport_width // 2  # The viewport is 32 x 512 font units.
    max_top = max(top for intervals in expected for _, top in intervals)
    # Earliest wall pixel is the tallest wall at full-height y0 + (512 - top).
    y0 = min(wall_y) - (viewport_height - max_top)

    observed = []
    for column in range(32):
        x = x0 + column * column_width + column_width // 2
        runs = []
        run_start = None
        for y in range(y0, y0 + viewport_height):
            wall = classify(pixels[x, y]) == "wall"
            if wall and run_start is None:
                run_start = y
            elif not wall and run_start is not None:
                runs.append((run_start, y - 1))
                run_start = None
        if run_start is not None:
            runs.append((run_start, y0 + viewport_height - 1))
        if not runs:
            raise AssertionError(f"{label}: no wall rows sampled in column {column} at x={x}")
        intervals = tuple(sorted(
            (
                round((viewport_height - (run_end + 1 - y0)) * 512 / viewport_height),
                round((viewport_height - (run_start - y0)) * 512 / viewport_height),
            )
            for run_start, run_end in runs
        ))
        observed.append(intervals)
    mismatches = [
        {
            "column": index,
            "observed": json_intervals(observed[index]),
            "expected": json_intervals(expected[index]),
        }
        for index in range(32)
        if observed[index] != expected[index]
    ]
    if mismatches:
        raise AssertionError(f"{label}: decoded TextEdit columns disagree with shaped font: {mismatches[:4]}")
    return {
        "wall_bbox": [x0, min(wall_y), x1, max(wall_y)],
        "viewport_rect_xyxy": [x0, y0, x1 + 1, y0 + viewport_height],
        "column_width": column_width,
        "viewport_height": viewport_height,
        "observed_columns": [json_intervals(intervals) for intervals in observed],
        "multi_interval_columns": [index for index, intervals in enumerate(observed) if len(intervals) > 1],
        "mismatches": 0,
    }


def run_probe(font: Path, out: Path, lines: list[str], size_pt: int, name: str) -> dict:
    command = [
        sys.executable,
        str(PROBE),
        str(font),
        "--out",
        str(out),
        "--ps-name",
        PS_NAME,
        "--family",
        FAMILY,
        "--size-pt",
        str(size_pt),
        "--background",
        "white",
        "--name",
        name,
    ]
    for line in lines:
        command += ["--line", line]
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    process = subprocess.run(command, cwd=ROOT, env=env, text=True, capture_output=True)
    if process.returncode != 0:
        raise RuntimeError(f"probe failed for {name}: {process.stderr}\n{process.stdout[-2000:]}")
    evidence = json.loads((out / "evidence.json").read_text())
    if evidence.get("exit_code") != 0 or evidence.get("cleanup", {}).get("ok") is not True:
        raise RuntimeError(f"probe reported unclean exit for {name}: {evidence.get('error') or evidence.get('cleanup')}")
    return evidence


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True, help="temporary evidence directory outside the repository")
    args = parser.parse_args(argv)
    out = args.out.expanduser().resolve()
    if out == ROOT or ROOT in out.parents:
        raise SystemExit("refusing to write GUI evidence inside the repository; choose a temporary directory outside it")
    if out.exists():
        if not out.is_dir():
            raise SystemExit(f"--out is not a directory: {out}")
        if any(out.iterdir()):
            raise SystemExit(f"refusing to reuse non-empty evidence directory: {out}")
    else:
        out.mkdir(parents=True, exist_ok=False)

    font = out / "e1m1-integrated.ttf"
    if font.exists() or font.is_symlink():
        raise SystemExit(f"refusing to overwrite existing font path: {font}")
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    # Build in a private directory, then publish into OUT with O_CREAT|O_EXCL.
    with tempfile.TemporaryDirectory(prefix="integrated-build-") as temp:
        built = Path(temp) / "e1m1-integrated.ttf"
        build = subprocess.run(
            [sys.executable, str(BUILDER), str(built)], cwd=ROOT, env=env, text=True, capture_output=True
        )
        if build.returncode != 0:
            raise RuntimeError(f"integrated.py failed: {build.stderr}")
        build_summary = build.stdout.strip()
        font_bytes = built.read_bytes()
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    font_fd = os.open(font, flags, 0o644)
    try:
        view = memoryview(font_bytes)
        while view:
            written = os.write(font_fd, view)
            view = view[written:]
    finally:
        os.close(font_fd)
    font_sha256 = hashlib.sha256(font_bytes).hexdigest()

    expected_w = shape_wall_columns(font, "^w")
    expected_wdots = shape_wall_columns(font, "^w..")
    expected_changed = [i for i in range(32) if expected_w[i] != expected_wdots[i]]

    combined = run_probe(font, out / "combined256", ["^w", "^w.."], 256, "prepared-w-vs-wdots")
    probe_w = run_probe(font, out / "w512", ["^w"], 512, "prepared-w-512pt")
    probe_wdots = run_probe(font, out / "wdots512", ["^w.."], 512, "prepared-wdots-512pt")

    png_w = out / "w512" / "prepared-w-512pt.png"
    png_wdots = out / "wdots512" / "prepared-wdots-512pt.png"
    decoded_w = decode_viewport_columns(png_w, expected_w, "^w")
    decoded_wdots = decode_viewport_columns(png_wdots, expected_wdots, "^w..")

    from PIL import Image

    image_w = Image.open(png_w).convert("RGB")
    image_wdots = Image.open(png_wdots).convert("RGB")
    if image_w.size != image_wdots.size:
        raise AssertionError("512 pt screenshots have different sizes")
    pixels_w, pixels_wdots = image_w.load(), image_wdots.load()
    x0, y0, x1, y1 = decoded_w["viewport_rect_xyxy"]
    viewport_different = sum(
        1
        for y in range(y0, y1)
        for x in range(x0, x1)
        if pixels_w[x, y] != pixels_wdots[x, y]
    )
    whole_different = sum(
        1
        for y in range(image_w.size[1])
        for x in range(image_w.size[0])
        if pixels_w[x, y] != pixels_wdots[x, y]
    )
    observed_changed = [
        i for i in range(32)
        if decoded_w["observed_columns"][i] != decoded_wdots["observed_columns"][i]
    ]
    if observed_changed != expected_changed:
        raise AssertionError(f"changed columns differ: observed {observed_changed}, expected {expected_changed}")
    if viewport_different == 0:
        raise AssertionError("the two 512 pt TextEdit screenshots have identical viewport pixels")

    summary = {
        "test_kind": "prepared RTF host rendering in unmodified TextEdit; live typing, paste, and editing were NOT tested",
        "os": subprocess.run(["sw_vers"], text=True, capture_output=True).stdout.strip().splitlines(),
        "textedit_version": subprocess.run(
            ["/usr/libexec/PlistBuddy", "-c", "Print :CFBundleShortVersionString",
             "/System/Applications/TextEdit.app/Contents/Info.plist"],
            text=True, capture_output=True
        ).stdout.strip(),
        "swift_version": subprocess.run(["swift", "--version"], text=True, capture_output=True).stdout.splitlines()[:1],
        "integrated_font": {
            "builder": str(BUILDER),
            "builder_stdout": build_summary,
            "sha256": font_sha256,
            "bytes": font.stat().st_size,
            "source_sha256": {
                relative: hashlib.sha256((ROOT / relative).read_bytes()).hexdigest()
                for relative in (
                    "view_font/integrated.py",
                    "view_font/sector.py",
                    "view_font/view.py",
                    "motion_font/model.py",
                )
            },
        },
        "expected_from_font": {
            "^w": [json_intervals(intervals) for intervals in expected_w],
            "^w..": [json_intervals(intervals) for intervals in expected_wdots],
            "changed_columns": expected_changed,
            "multi_interval_columns": {
                "^w": [i for i, intervals in enumerate(expected_w) if len(intervals) > 1],
                "^w..": [i for i, intervals in enumerate(expected_wdots) if len(intervals) > 1],
            },
        },
        "screenshots": {
            "combined_256pt": {
                "sha256": combined["screenshot_info"]["sha256"],
                "size": combined["screenshot_info"]["size"],
                "captured_window": combined["captured_window"],
                "rtf": combined["rtf"],
                "screenshot": combined["screenshot"],
                "nsrunningapplication": combined["nsrunningapplication"],
                "captured_window_owner_pid": combined["captured_window"]["pid"],
                "temporary_font_ownership": combined["temporary_font_ownership"],
                "cleanup": combined["cleanup"],
            },
            "w_512pt": {
                "sha256": probe_w["screenshot_info"]["sha256"],
                "size": probe_w["screenshot_info"]["size"],
                "captured_window": probe_w["captured_window"],
                "rtf": probe_w["rtf"],
                "screenshot": probe_w["screenshot"],
                "nsrunningapplication": probe_w["nsrunningapplication"],
                "captured_window_owner_pid": probe_w["captured_window"]["pid"],
                "temporary_font_ownership": probe_w["temporary_font_ownership"],
                "cleanup": probe_w["cleanup"],
            },
            "wdots_512pt": {
                "sha256": probe_wdots["screenshot_info"]["sha256"],
                "size": probe_wdots["screenshot_info"]["size"],
                "captured_window": probe_wdots["captured_window"],
                "rtf": probe_wdots["rtf"],
                "screenshot": probe_wdots["screenshot"],
                "nsrunningapplication": probe_wdots["nsrunningapplication"],
                "captured_window_owner_pid": probe_wdots["captured_window"]["pid"],
                "temporary_font_ownership": probe_wdots["temporary_font_ownership"],
                "cleanup": probe_wdots["cleanup"],
            },
        },
        "preflight": {
            "trust_while_running": probe_w["trust_while_running"],
            "appleevents_preflight_while_running": probe_w["appleevents_preflight_while_running"],
        },
        "decoded_textedit_columns": {"^w": decoded_w, "^w..": decoded_wdots},
        "changed_columns_in_textedit": observed_changed,
        "changed_column_details": [
            {
                "column": i,
                "^w": decoded_w["observed_columns"][i],
                "^w..": decoded_wdots["observed_columns"][i],
            }
            for i in observed_changed
        ],
        "pixel_differences_512pt": {
            "viewport": viewport_different,
            "whole_screenshot": whole_different,
        },
    }
    summary_path = out / "summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(json.dumps({
        "summary": str(summary_path),
        "integrated_font_sha256": font_sha256,
        "combined_256pt_sha256": combined["screenshot_info"]["sha256"],
        "w_512pt_sha256": probe_w["screenshot_info"]["sha256"],
        "wdots_512pt_sha256": probe_wdots["screenshot_info"]["sha256"],
        "decoded_columns_exact": "32/32 in both screenshots, 0 mismatches",
        "changed_columns": observed_changed,
        "viewport_pixel_differences": viewport_different,
        "cleanup_runs": [combined["cleanup"], probe_w["cleanup"], probe_wdots["cleanup"]],
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
