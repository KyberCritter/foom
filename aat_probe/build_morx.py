#!/usr/bin/env python3
"""Build source-only AAT 'morx' probe fonts in memory (or to --out-dir).

MIT License. Copyright (c) 2026 Scott Ratchford.

No font binary is stored in this repository.  The script uses fontTools only
as a TTF container/glyf/cmap assembler and writes the 'morx' table by hand
from the byte layout in Apple's TrueType Reference Manual.

Three variants are produced:
  probe-morx.ttf       : cmap + glyf + hmtx + 'morx' (no GSUB/GPOS)
  probe-gsub.ttf       : the same outlines and cmap plus GSUB 'ccmp' only
  probe-morx-gsub.ttf  : both tables; GSUB maps inputs to 'gsub_*' and state
                         glyphs to 'gsub_marker' so either table's execution
                         (or both, in either order) is visible.

Usage:
  python build_morx.py --out-dir /tmp/aat_probe_build
"""

from __future__ import annotations

import argparse
import struct
from pathlib import Path

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables.DefaultTable import DefaultTable

from model import (
    INPUT_CHARS,
    state_from_id,
    state_glyph_name,
    state_id,
    step,
)

# ---------------------------------------------------------------------------
# Tiny 3x5 pixel alphabet so glyph IDs are also visually readable in an editor
# ---------------------------------------------------------------------------

FONT_3X5 = {
    "0": ("111", "101", "101", "101", "111"),
    "1": ("010", "110", "010", "010", "111"),
    "2": ("111", "001", "111", "100", "111"),
    "3": ("111", "001", "111", "001", "111"),
    "4": ("101", "101", "111", "001", "001"),
    "5": ("111", "100", "111", "001", "111"),
    "6": ("111", "100", "111", "101", "111"),
    "7": ("111", "001", "010", "010", "010"),
    "+": ("000", "010", "111", "010", "000"),
    "-": ("000", "000", "111", "000", "000"),
    "=": ("000", "111", "000", "111", "000"),
    "w": ("101", "101", "101", "101", "111"),
    "s": ("011", "100", "010", "001", "110"),
    "f": ("011", "010", "111", "010", "010"),
    ".": ("000", "000", "000", "000", "010"),
    "?": ("111", "001", "011", "000", "010"),
    "G": ("111", "100", "101", "101", "111"),
    " ": ("000", "000", "000", "000", "000"),
}

CELL = 60
GAP = 15
PIXEL = 84


def draw_text(text: str, advance: int = 800):
    """Return a TTGlyphPen glyph for one line of 3x5 text."""
    pen = TTGlyphPen(None)
    for ci, ch in enumerate(text):
        rows = FONT_3X5[ch]
        origin_x = 50 + ci * (3 * CELL + GAP)
        for ry, row in enumerate(rows):
            for rx, bit in enumerate(row):
                if bit != "1":
                    continue
                x0 = origin_x + rx * CELL
                y0 = 720 - ry * CELL - PIXEL
                pen.moveTo((x0, y0))
                pen.lineTo((x0 + PIXEL, y0))
                pen.lineTo((x0 + PIXEL, y0 + PIXEL))
                pen.lineTo((x0, y0 + PIXEL))
                pen.closePath()
    g = pen.glyph()
    g.recalcBounds(None)
    return g


def blank_glyph():
    pen = TTGlyphPen(None)
    g = pen.glyph()
    g.recalcBounds(None)
    return g


# ---------------------------------------------------------------------------
# AAT helpers
# ---------------------------------------------------------------------------


def u16(v: int) -> bytes:
    return struct.pack(">H", v & 0xFFFF)


def u32(v: int) -> bytes:
    return struct.pack(">I", v & 0xFFFFFFFF)


def lookup_format8(first_glyph: int, values: list[int]) -> bytes:
    """AAT LookupTable format 8: trimmed array of 16-bit values."""
    assert values and all(0 <= v <= 0xFFFF for v in values)
    assert (first_glyph & 0xFFFF) == first_glyph
    return u16(8) + u16(first_glyph) + u16(len(values)) + b"".join(u16(v) for v in values)


def pad_to(data: bytes, align: int) -> bytes:
    rem = len(data) % align
    return data if rem == 0 else data + b"\x00" * (align - rem)


# Classes:
#   0 end of text, 1 out-of-bounds, 2 deleted, 3 end of line (all predefined)
#   4 'w', 5 's', 6 'f', 7 '.'
CLASS_W, CLASS_S, CLASS_F, CLASS_DOT = 4, 5, 6, 7
N_CLASSES = 8
N_MODEL_STATES = 72
# AAT state tables reserve state 0 (start of text) and state 1 (start of line).
# Both start in the model's initial state (0, 0, 0); model state sid lives in
# AAT state 2 + sid.
AAT_STATE_BASE = 2
N_STATES = AAT_STATE_BASE + N_MODEL_STATES  # 74 AAT rows
N_INPUT_GLYPHS = 5  # in_w, in_s, in_f, in_dot, in_other (glyph IDs 1..5)
INPUT_GLYPH_IDS = list(range(1, 1 + N_INPUT_GLYPHS))
FIRST_STATE_GLYPH_ID = 1 + N_INPUT_GLYPHS  # glyph IDs 6..77


def build_contextual_subtable() -> bytes:
    """Build a morx contextual subtable (type 1) implementing model.py."""
    # Entry table: deduplicated 8-byte entries (newState, flags, mark, current).
    entries: list[tuple[int, int, int, int]] = []
    entry_index: dict[tuple[int, int, int, int], int] = {}

    def intern_entry(e: tuple[int, int, int, int]) -> int:
        if e not in entry_index:
            entry_index[e] = len(entries)
            entries.append(e)
        return entry_index[e]

    # Entry 0: reset to state 0, no substitutions. Used for EOT/deleted/EOL.
    entry0 = intern_entry((0, 0x0000, 0xFFFF, 0xFFFF))
    assert entry0 == 0

    def make_row(st: tuple[int, int, int]) -> list[int]:
        row = [entry0]  # class 0 (end of text): reset, no substitution
        for cls in range(1, N_CLASSES):
            if cls in (2, 3):
                row.append(entry0)
                continue
            if cls == 1:
                sym = "x"  # idle, unchanged velocity
            elif cls == CLASS_W:
                sym = "w"
            elif cls == CLASS_S:
                sym = "s"
            elif cls == CLASS_F:
                sym = "f"
            elif cls == CLASS_DOT:
                sym = "."
            else:  # pragma: no cover
                raise AssertionError(cls)
            new_id = state_id(step(st, sym))
            # currentIndex == lookup index == model state id of the new state
            row.append(
                intern_entry(
                    (AAT_STATE_BASE + new_id, 0x0000, 0xFFFF, new_id)
                )
            )
        assert len(row) == N_CLASSES
        return row

    # AAT states 0 (start of text) and 1 (start of line) both begin at (0,0,0).
    state_array_rows: list[list[int]] = [
        make_row((0, 0, 0)),
        make_row((0, 0, 0)),
    ]
    # Lookup index for new state s maps each input glyph 1..5 to state glyph 6+s.
    # We use exactly one substitution lookup per output state, indexed by state id.
    for sid in range(N_MODEL_STATES):
        state_array_rows.append(make_row(state_from_id(sid)))
    assert len(state_array_rows) == N_STATES

    # Class lookup: only the five input glyph IDs are mapped.
    #   in_w=1 -> 4, in_s=2 -> 5, in_f=3 -> 6, in_dot=4 -> 7, in_other=5 -> 1
    class_values = [CLASS_W, CLASS_S, CLASS_F, CLASS_DOT, 1]
    class_table = lookup_format8(1, class_values)

    state_array = b"".join(u16(e) for row in state_array_rows for e in row)
    entry_table = b"".join(u16(a) + u16(b) + u16(c) + u16(d) for a, b, c, d in entries)

    # Per-glyph substitution lookups: one per output state id.
    substitution_base = bytearray()
    substitution_base += b"\x00" * (4 * N_MODEL_STATES)  # uint32 offsets, patched below
    lookup_offsets = []
    for new_id in range(N_MODEL_STATES):
        lookup_offsets.append(len(substitution_base))
        target = FIRST_STATE_GLYPH_ID + new_id
        lut = lookup_format8(INPUT_GLYPH_IDS[0], [target] * len(INPUT_GLYPH_IDS))
        lut = pad_to(lut, 4)
        substitution_base += lut
    for i, off in enumerate(lookup_offsets):
        struct.pack_into(">I", substitution_base, 4 * i, off)

    # Layout: STXHeader (16) + substitutionTableOffset (4) + class + stateArray + entry + substitution tables
    header_size = 20
    class_off = header_size
    state_array_off = class_off + len(class_table)
    state_array_off = (state_array_off + 3) & ~3
    entry_off = state_array_off + len(state_array)
    substitution_off = entry_off + len(entry_table)
    substitution_off = (substitution_off + 3) & ~3

    out = bytearray()
    # STXHeader
    out += u32(N_CLASSES)
    out += u32(class_off)
    out += u32(state_array_off)
    out += u32(entry_off)
    # substitutionTableOffset: from start of state subtable to offsets array
    out += u32(substitution_off)
    assert len(out) == class_off
    out += class_table
    out += b"\x00" * (state_array_off - len(out))
    assert len(out) == state_array_off
    out += state_array
    assert len(out) == entry_off
    out += entry_table
    out += b"\x00" * (substitution_off - len(out))
    assert len(out) == substitution_off
    out += substitution_base
    return pad_to(bytes(out), 4)


def build_morx_table() -> bytes:
    """Build a version-2 morx table with one chain and one contextual subtable."""
    subtable_body = build_contextual_subtable()
    # Subtable header: length, coverage, subFeatureFlags
    coverage = 0x00000001  # horizontal, ascending layout order, type 1 (contextual)
    sub_feature_flags = 0x00000001
    subtable_len = 12 + len(subtable_body)
    assert subtable_len % 4 == 0
    subtable = u32(subtable_len) + u32(coverage) + u32(sub_feature_flags) + subtable_body

    # Chain header: defaultFlags, chainLength, nFeatureEntries, nSubtables
    default_flags = 0x00000001
    n_feature_entries = 0
    n_subtables = 1
    chain_header_len = 16 + 16 * n_feature_entries
    chain_len = chain_header_len + len(subtable)
    chain = u32(default_flags) + u32(chain_len) + u32(n_feature_entries) + u32(n_subtables) + subtable

    # Table header: version (uint16=2), unused (uint16=0), nChains (uint32) = 8 bytes
    header = u16(2) + u16(0) + u32(1)
    table = header + chain
    assert len(table) == 8 + chain_len
    return table


# ---------------------------------------------------------------------------
# TTF assembly
# ---------------------------------------------------------------------------


def build_font(with_morx: bool, with_gsub: bool):
    glyph_order = [".notdef", "in_w", "in_s", "in_f", "in_dot", "in_other"]
    glyphs = {
        ".notdef": blank_glyph(),
        "in_w": draw_text("w"),
        "in_s": draw_text("s"),
        "in_f": draw_text("f"),
        "in_dot": draw_text("."),
        "in_other": draw_text("?"),
    }
    advances = {name: 800 for name in glyph_order}
    state_names: list[str] = []

    for sid in range(N_MODEL_STATES):
        st = state_from_id(sid)
        name = state_glyph_name(st)
        state_names.append(name)
        x, v, k = st
        vs = "+" if v > 0 else ("-" if v < 0 else "=")
        glyph_order.append(name)
        glyphs[name] = draw_text(f"{x}{vs}{k}")
        advances[name] = 800

    if with_gsub:
        for src in ("w", "s", "f", "dot", "other", "marker"):
            name = f"gsub_{src}"
            glyph_order.append(name)
            glyphs[name] = draw_text("G")
            advances[name] = 800

    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    cmap = {ord("w"): "in_w", ord("s"): "in_s", ord("f"): "in_f", ord("."): "in_dot"}
    for code in range(0x20, 0x7F):
        if chr(code) in INPUT_CHARS:
            continue
        cmap[code] = "in_other"
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics({name: (advances[name], 0) for name in glyph_order})
    fb.setupHorizontalHeader(ascent=900, descent=-100)
    fb.setupNameTable(
        {
            "familyName": "AAT Morx Probe",
            "styleName": "Regular",
            "uniqueFontIdentifier": "AATMorxProbe-Regular-1.0",
            "fullName": "AAT Morx Probe Regular",
            "version": "Version 1.0",
            "copyright": "MIT License. Copyright (c) 2026 Scott Ratchford.",
            "licenseDescription": "MIT License. Original source-only AAT morx probe.",
        }
    )
    fb.setupOS2(sTypoAscender=900, sTypoDescender=-100, usWinAscent=900, usWinDescent=100)
    fb.setupPost()

    if with_morx:
        morx = DefaultTable("morx")
        morx.data = build_morx_table()
        fb.font["morx"] = morx

    if with_gsub:
        rules = [
            "    sub in_w by gsub_w;",
            "    sub in_s by gsub_s;",
            "    sub in_f by gsub_f;",
            "    sub in_dot by gsub_dot;",
            "    sub in_other by gsub_other;",
        ]
        # If GSUB ran after morx, every state glyph would collapse to gsub_marker.
        rules += [f"    sub {name} by gsub_marker;" for name in state_names]
        fea = (
            "languagesystem DFLT dflt;\n"
            "languagesystem latn dflt;\n\n"
            "feature ccmp {\n" + "\n".join(rules) + "\n} ccmp;\n"
        )
        addOpenTypeFeaturesFromString(fb.font, fea)
    return fb.font


def glyph_id_map(font) -> dict[str, int]:
    return {name: i for i, name in enumerate(font.getGlyphOrder())}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", required=True, help="directory for generated TTF files (not committed)")
    args = ap.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    variants = (
        ("probe-morx.ttf", True, False),
        ("probe-gsub.ttf", False, True),
        ("probe-morx-gsub.ttf", True, True),
    )
    for name, with_morx, with_gsub in variants:
        font = build_font(with_morx, with_gsub)
        path = out_dir / name
        font.save(path)
        print(f"wrote {path} ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
