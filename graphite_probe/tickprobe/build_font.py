"""Build the Graphite Tick Probe TTF from source.

Pipeline:
  1. fontTools builds a deterministic base TTF with the GSUB ``calt`` control.
  2. grcompiler (in the temporary toolchain) compiles graphite/tick_recurrence.gdl
     against that base TTF, adding Silf/Glat/Gloc/Feat/Sill and preserving GSUB.

The output TTF is written only to an ignored build/ path (or a caller-supplied
path). No binary font is kept in the source tree.
"""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import tempfile
from pathlib import Path

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

from .model import (
    BASE_GLYPHS,
    CONTROL_GLYPHS,
    TICK_ADVANCE,
    UPM,
)
from .toolchain import Toolchain

ROOT = Path(__file__).resolve().parents[1]
GDL_PATH = ROOT / "graphite" / "tick_recurrence.gdl"

FAMILY_NAME = "Graphite Tick Probe"
STYLE_NAME = "Regular"
PS_NAME = "GraphiteTickProbe-Regular"

# Fixed 2026-01-01T00:00:00Z in the OpenType (1904) epoch. Keeps builds
# reproducible and avoids fontTools's low-timestamp warning.
FIXED_TIMESTAMP = 3_850_070_400

# Original, synthetic 5x7 block letters. These are not derived from DOOM or
# any other font or engine data.
PIXELS: dict[str, tuple[str, ...]] = {
    "w": (
        "10001",
        "10001",
        "10001",
        "10001",
        "10101",
        "10101",
        "01010",
    ),
    "a": (
        "00000",
        "01110",
        "00001",
        "01111",
        "10001",
        "10001",
        "01111",
    ),
    "s": (
        "00000",
        "01111",
        "10000",
        "01110",
        "00001",
        "00001",
        "11110",
    ),
    "d": (
        "00001",
        "00001",
        "01111",
        "10001",
        "10001",
        "10001",
        "01111",
    ),
    "f": (
        "00110",
        "01001",
        "01000",
        "11100",
        "01000",
        "01000",
        "01000",
    ),
    "period": (
        "00000",
        "00000",
        "00000",
        "00000",
        "00000",
        "01100",
        "01100",
    ),
    "space": (
        "00000",
        "00000",
        "00000",
        "00000",
        "00000",
        "00000",
        "00000",
    ),
    ".notdef": (
        "01110",
        "10001",
        "00001",
        "00010",
        "00100",
        "00000",
        "00100",
    ),
}


def draw_pixels(pattern: tuple[str, ...]) -> object:
    pen = TTGlyphPen(None)
    x0, y0 = 140, 90
    col_step, row_step = 64, 80
    block_w, block_h = 56, 72
    for row, bits in enumerate(pattern):
        for col, bit in enumerate(bits):
            if bit != "1":
                continue
            x = x0 + col * col_step
            y = y0 + (len(pattern) - 1 - row) * row_step
            pen.moveTo((x, y))
            pen.lineTo((x, y + block_h))
            pen.lineTo((x + block_w, y + block_h))
            pen.lineTo((x + block_w, y))
            pen.closePath()
    return pen.glyph()


def blank_glyph() -> object:
    return TTGlyphPen(None).glyph()


def glyph_order() -> list[str]:
    base = [".notdef", "space", "period", "w", "a", "s", "d", "f"]
    controls = [
        CONTROL_GLYPHS[ch] for ch in ("w", "a", "s", "d", "f", ".")
    ]
    return base + controls


def build_base_font_bytes() -> bytes:
    """Build the deterministic base TTF with outlines, cmap and GSUB control."""
    order = glyph_order()
    glyphs: dict[str, object] = {}
    for name in order:
        if name in PIXELS:
            glyphs[name] = draw_pixels(PIXELS[name])
        else:
            glyphs[name] = blank_glyph()
    # control.* glyphs have the same visible letterforms as their base glyphs.
    for ch, control_name in CONTROL_GLYPHS.items():
        glyphs[control_name] = draw_pixels(PIXELS[BASE_GLYPHS[ch]])

    visible = (set(PIXELS) - {"space"}) | set(CONTROL_GLYPHS.values())
    metrics = {
        name: (TICK_ADVANCE, 140 if name in visible else 0) for name in order
    }

    builder = FontBuilder(UPM, isTTF=True)
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap(
        {
            ord("w"): "w",
            ord("a"): "a",
            ord("s"): "s",
            ord("d"): "d",
            ord("f"): "f",
            ord("."): "period",
            ord(" "): "space",
        }
    )
    builder.setupGlyf(glyphs)
    builder.setupHorizontalMetrics(metrics)
    builder.setupHorizontalHeader(ascent=800, descent=-200, lineGap=0)
    builder.setupOS2(
        version=4,
        usWeightClass=400,
        usWidthClass=5,
        fsType=0,
        sTypoAscender=800,
        sTypoDescender=-200,
        sTypoLineGap=0,
        usWinAscent=800,
        usWinDescent=200,
        sxHeight=560,
        sCapHeight=650,
        achVendID="SRTF",
    )
    builder.setupNameTable(
        {
            "copyright": "Copyright (c) 2026 Scott Ratchford. MIT License.",
            "familyName": FAMILY_NAME,
            "styleName": STYLE_NAME,
            "uniqueFontIdentifier": f"{PS_NAME};1.000",
            "fullName": f"{FAMILY_NAME} {STYLE_NAME}",
            "version": "Version 1.000",
            "psName": PS_NAME,
            "designer": "Scott Ratchford",
            "manufacturer": "Scott Ratchford",
            "description": (
                "Graphite Tick Probe: synthetic signed recurrence in Graphite "
                "positioning rules, with a static GSUB calt control."
            ),
            "licenseDescription": "MIT License. Copyright (c) 2026 Scott Ratchford.",
            "licenseInfoURL": "https://opensource.org/license/mit",
        }
    )
    builder.setupPost(
        keepGlyphNames=True,
        isFixedPitch=1,
        underlinePosition=-120,
        underlineThickness=50,
    )
    builder.font["head"].created = FIXED_TIMESTAMP
    builder.font["head"].modified = FIXED_TIMESTAMP
    builder.font["head"].fontRevision = 1.0

    # Standard OpenType control path. Graphite shapers ignore GSUB and use the
    # Graphite Silf tables instead; non-Graphite shapers run this mapping.
    addOpenTypeFeaturesFromString(
        builder.font,
        """
languagesystem DFLT dflt;
languagesystem latn dflt;

lookup Control {
  sub w by control.w;
  sub a by control.a;
  sub s by control.s;
  sub d by control.d;
  sub f by control.f;
  sub period by control.idle;
} Control;

feature calt {
  lookup Control;
} calt;
""",
    )

    with tempfile.TemporaryDirectory(prefix="tickprobe-base-") as tmp:
        base_path = Path(tmp) / "base.ttf"
        builder.save(str(base_path))
        return base_path.read_bytes()


def build_font(
    output_path: str | Path = "build/GraphiteTickProbe.ttf",
    toolchain: str | Path | None = None,
) -> Path:
    """Compile the source GDL onto the base TTF and write a reproducible font."""
    tc = Toolchain.from_root(toolchain)
    if not GDL_PATH.is_file():
        raise FileNotFoundError(f"missing GDL source: {GDL_PATH}")
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    base_bytes = build_base_font_bytes()
    with tempfile.TemporaryDirectory(prefix="tickprobe-grc-") as tmp:
        tmp_path = Path(tmp)
        base_path = tmp_path / "base.ttf"
        compiled_path = tmp_path / "GraphiteTickProbe.ttf"
        base_path.write_bytes(base_bytes)

        command = [
            str(tc.grcompiler),
            "-q",
            "-v4",
            str(GDL_PATH),
            str(base_path),
            str(compiled_path),
        ]
        proc = subprocess.run(
            command,
            cwd=tmp_path,
            env=tc.toolchain_env(),
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        err_file = tmp_path / "gdlerr.txt"
        details = (err_file.read_text(errors="replace") if err_file.exists() else "")
        if proc.returncode != 0 or not compiled_path.is_file():
            raise RuntimeError(
                "grcompiler failed "
                f"(rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}\n{details}"
            )
        if details.strip() and "Compilation succeeded" not in details:
            raise RuntimeError(f"grcompiler did not report success:\n{details}")
        compiled_bytes = compiled_path.read_bytes()
    output_path.write_bytes(compiled_bytes)
    return output_path


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="build/GraphiteTickProbe.ttf")
    parser.add_argument("--toolchain", default=None)
    args = parser.parse_args(argv)
    path = build_font(args.output, args.toolchain)
    print(f"built {path} sha256={sha256_file(path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
