"""Build the TickTags Prototype TrueType font from source.

Everything here is original, synthetic data. The output is always generated
into an ignored ``build/`` directory (or a caller-supplied path); this script
does not touch git, game data, or any engine sources.

Run:
    python -m tickfont.build_font --output build/TickTags.ttf
"""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

from .model import (
    ALL_STATES,
    COMMANDS,
    START,
    STATE_COUNT,
    TICK_ADVANCE,
    UPM,
    state_advance_for_code,
    step,
    tag_glyph_name,
    tick_glyph_name,
)

# Deterministic command order independent of Python hash randomization.
COMMAND_NAMES = ("w", "a", "s", "d", "f", "idle")

FAMILY_NAME = "TickTags Prototype"
STYLE_NAME = "Regular"
PS_NAME = "TickTagsPrototype-Regular"

# Fixed 5x7 pixel letterforms drawn as simple TrueType rectangles.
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
    """Turn a 5x7 pattern into a TrueType glyph built from rectangles."""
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


def all_glyph_names() -> list[str]:
    names = [".notdef", "space", "period", "w", "a", "s", "d", "f"]
    names += sorted({tag_glyph_name(ch) for ch in COMMANDS})
    names += [
        tick_glyph_name(ch, state)
        for state in ALL_STATES
        for ch in COMMANDS
    ]
    names += [state.glyph_name for state in ALL_STATES]
    names += ["slot"]
    return names


def glyph_metrics_and_outlines() -> tuple[dict[str, object], dict[str, tuple[int, int]]]:
    """Return glyphs and hmtx metrics for every glyph."""
    glyphs: dict[str, object] = {}
    metrics: dict[str, tuple[int, int]] = {}

    def set_glyph(name: str, glyph: object, advance: int, lsb: int) -> None:
        glyphs[name] = glyph
        metrics[name] = (advance, lsb)

    # Bases, including glyphs used only after cmap=0 fallback.
    for char, (command, base) in COMMANDS.items():
        if base in glyphs:
            continue
        set_glyph(base, draw_pixels(PIXELS[base]), TICK_ADVANCE, 140)
    set_glyph("space", blank_glyph(), TICK_ADVANCE, 0)
    set_glyph(".notdef", draw_pixels(PIXELS[".notdef"]), TICK_ADVANCE, 140)

    # One visible tag per command. Same outline and advance as the base.
    for char, (command, base) in COMMANDS.items():
        name = tag_glyph_name(char)
        set_glyph(name, draw_pixels(PIXELS[base]), TICK_ADVANCE, 140)

    # Intermediate state-annotated tags. Same letterform, but never final.
    for state in ALL_STATES:
        for char, (command, base) in COMMANDS.items():
            name = tick_glyph_name(char, state)
            set_glyph(name, draw_pixels(PIXELS[base]), TICK_ADVANCE, 140)

    # Final synthetic-state glyphs: intentionally blank, zero ink, with a
    # measurable advance 10..320 units that packs the final state code.
    for state in ALL_STATES:
        set_glyph(state.glyph_name, blank_glyph(), state_advance_for_code(state.code), 0)

    # Mark-class helper inserted after each tag during shaping. It is removed
    # by Cleanup and must not contribute to final width.
    set_glyph("slot", blank_glyph(), 0, 0)

    # Validate that the inventory and metrics cover exactly all glyph names.
    names = set(all_glyph_names())
    if set(glyphs) != names or set(metrics) != names:
        missing = names - set(glyphs)
        extra = set(glyphs) - names
        raise AssertionError(f"glyph inventory mismatch: missing={missing} extra={extra}")
    return glyphs, metrics


def build_feature_source() -> str:
    """Generate the feature file for Init -> Step -> Finalize -> Cleanup."""
    lines: list[str] = [
        "# Generated by tickfont.build_font. Do not edit by hand.",
        "# Synthetic TickTags prototype; no game/engine data is used.",
        "languagesystem DFLT dflt;",
        "languagesystem latn dflt;",
        "",
    ]

    # Glyph classes used by the IgnoreMarks passes.
    all_tick_names = [
        tick_glyph_name(ch, state) for state in ALL_STATES for ch in COMMANDS
    ]
    lines.append("@all_tick = [" + " ".join(all_tick_names) + "];")
    for state in ALL_STATES:
        members = [tick_glyph_name(ch, state) for ch in COMMANDS]
        lines.append(f"@tick_state_s{state.code:02d} = [" + " ".join(members) + "];")
    lines.append("")

    # Nested single-substitution lookups for the Step pass.
    # Set_<cmd>_s<code> rewrites a raw tag to the annotated tag for target code.
    for command in COMMAND_NAMES:
        for code in range(STATE_COUNT):
            lines += [
                f"lookup Set_{command}_s{code:02d} {{",
                f"    sub tag.{command} by tick.{command}.s{code:02d};",
                f"}} Set_{command}_s{code:02d};",
            ]
    lines.append("")

    # Nested lookups for Finalize: non-last tags become plain tags, the last
    # tag becomes a plain tag followed by its final state glyph.
    for command in COMMAND_NAMES:
        lines.append(f"lookup Keep_tag_{command} {{")
        for state in ALL_STATES:
            lines.append(
                f"    sub tick.{command}.s{state.code:02d} by tag.{command};"
            )
        lines.append(f"}} Keep_tag_{command};")
        lines.append(f"lookup Emit_last_{command} {{")
        for state in ALL_STATES:
            lines.append(
                f"    sub tick.{command}.s{state.code:02d} by tag.{command} {state.glyph_name};"
            )
        lines.append(f"}} Emit_last_{command};")
    lines.append("")

    # 1. Init: one command tag + one mark-class slot helper per input tick.
    lines.append("lookup Init {")
    for command, base in COMMANDS.values():
        lines.append(f"    sub {base} by tag.{command} slot;")
    lines.append("} Init;")
    lines.append("")

    # 2. Step: state-annotate every tag, left to right, ignoring slot marks.
    # Contextual rules (with a preceding annotated tag) come before the
    # fallback rules, which only match an unprocessed tag at a run start.
    lines.append("lookup Step {")
    lines.append("    lookupflag IgnoreMarks;")
    for state in ALL_STATES:
        for char, (command, _base) in COMMANDS.items():
            next_state = step(state, char)
            lines.append(
                f"    sub @tick_state_s{state.code:02d} tag.{command}' "
                f"lookup Set_{command}_s{next_state.code:02d};"
            )
    for char, (command, _base) in COMMANDS.items():
        next_state = step(START, char)
        lines.append(
            f"    sub tag.{command}' lookup Set_{command}_s{next_state.code:02d};"
        )
    lines.append("} Step;")
    lines.append("")

    # 3. Finalize: with IgnoreMarks still on, a tag with a following
    # annotated tag is non-last; a tag with no following annotated tag is
    # last and emits the single final state glyph.
    lines.append("lookup Finalize {")
    lines.append("    lookupflag IgnoreMarks;")
    for state in ALL_STATES:
        for command, _base in COMMANDS.values():
            marked = f"tick.{command}.s{state.code:02d}'"
            lines.append(f"    sub {marked} lookup Keep_tag_{command} @all_tick;")
    for state in ALL_STATES:
        for command, _base in COMMANDS.values():
            marked = f"tick.{command}.s{state.code:02d}'"
            lines.append(f"    sub {marked} lookup Emit_last_{command};")
    lines.append("} Finalize;")
    lines.append("")

    # 4. Cleanup: delete helper slot marks by ligating each with its owner.
    # This lookup deliberately does NOT ignore marks.
    lines.append("lookup Cleanup {")
    for command, _base in COMMANDS.values():
        lines.append(f"    sub tag.{command} slot by tag.{command};")
    for state in ALL_STATES:
        lines.append(f"    sub {state.glyph_name} slot by {state.glyph_name};")
    lines.append("} Cleanup;")
    lines.append("")

    base_glyphs = (
        [".notdef", "space", "period", "w", "a", "s", "d", "f"]
        + [tag_glyph_name(ch) for ch in COMMANDS]
        + all_tick_names
        + [state.glyph_name for state in ALL_STATES]
    )
    lines += [
        "feature calt {",
        "    lookup Init;",
        "    lookup Step;",
        "    lookup Finalize;",
        "    lookup Cleanup;",
        "} calt;",
        "",
        "table GDEF {",
        "    GlyphClassDef",
        "        [" + " ".join(base_glyphs) + "],",
        "        [],",
        "        [slot],",
        "        [];",
        "} GDEF;",
        "",
    ]
    return "\n".join(lines)


def build_font(output_path: str | Path) -> Path:
    """Build the TTF reproducibly and return its path."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    glyphs, metrics = glyph_metrics_and_outlines()
    glyph_order = all_glyph_names()

    builder = FontBuilder(UPM, isTTF=True)
    builder.setupGlyphOrder(glyph_order)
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
                "TickTags Prototype: synthetic OpenType experiment with one command tag "
                "per tick, IgnoreMarks helper pass, measurable width and final state glyph."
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

    # Fixed timestamps and revision make repeated builds byte-identical.
    builder.font["head"].created = 0
    builder.font["head"].modified = 0
    builder.font["head"].fontRevision = 1.0

    feature_source = build_feature_source()
    addOpenTypeFeaturesFromString(builder.font, feature_source)

    builder.save(str(output_path))
    return output_path


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        default="build/TickTags.ttf",
        help="TTF output path (default: build/TickTags.ttf, ignored by git)",
    )
    args = parser.parse_args(argv)
    path = build_font(args.output)
    print(f"built {path} sha256={sha256_file(path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
