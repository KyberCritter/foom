"""Vector readout and glyph decoration for the bounded motion diagnostic.

Copyright (c) 2026 Scott Ratchford. MIT license (see LICENSE).

This module does not model movement. It turns state values already computed by
motion_font/build.py into ordinary TrueType outlines, plus optional COLRv0
overlays whose fallback is the complete monochrome outline.
"""
from __future__ import annotations

from dataclasses import dataclass

from fontTools.colorLib.builder import buildCPAL
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import newTable
from fontTools.ttLib.tables import C_O_L_R_

# 5x7 pixel lettering.  Each string is one row, top to bottom.
PATTERNS = {
    " ": ("00000",) * 7,
    "0": ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00010", "00100", "01000", "11111"),
    "3": ("11111", "00010", "00100", "00010", "00001", "10001", "01110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("00110", "01000", "10000", "11110", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00010", "01100"),
    "+": ("00000", "00100", "00100", "11111", "00100", "00100", "00000"),
    "-": ("00000", "00000", "00000", "11111", "00000", "00000", "00000"),
    ".": ("00000", "00000", "00000", "00000", "00000", "00110", "00110"),
    "/": ("00001", "00010", "00010", "00100", "01000", "01000", "10000"),
    "?": ("01110", "10001", "00001", "00010", "00100", "00000", "00100"),
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "C": ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    "D": ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    "G": ("01110", "10001", "10000", "10111", "10001", "10001", "01111"),
    "I": ("01110", "00100", "00100", "00100", "00100", "00100", "01110"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "X": ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    "Y": ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    "f": ("00000", "00110", "01001", "01000", "11100", "01000", "01000"),
    "s": ("00000", "00000", "01111", "10000", "01110", "00001", "11110"),
    "w": ("00000", "00000", "10001", "10001", "10101", "10101", "01010"),
}

PIXEL_W = 90
PIXEL_H = 100
CELL_COLUMNS = 6  # Five pixel columns plus one blank column between characters.
CELL_ADVANCE = CELL_COLUMNS * PIXEL_W
LEFT_MARGIN = 0  # Flush left: zero side bearing keeps outline and COLR origins equal.
STATE_ADVANCE = 8400  # Longest readout (15 cells = 8100) plus a 300-unit end gap.
COMMAND_ADVANCE = 640
NOTDEF_ADVANCE = 640
# Five rows, top to bottom: tick header, absolute x/y, then momx/momy.  Keeping
# rows short also keeps each row's outlines simple enough for small rasterizers.
LINE_BASELINES = (3400, 2550, 1700, 850, 0)

# Vertical metrics contain all five rows so ordinary line layout does not clip
# or overlap neighbouring lines.
ASCENT = 4250
DESCENT = -150
LINE_GAP = 100

# COLRv0 colours (R, G, B, A): header, position rows, momentum rows.  The base
# glyph remains a complete monochrome fallback for software that ignores COLR.
# These mid-tone colours stay near 4.08:1 contrast on both white and the dark
# editor page (#1e1e1e), where the darker first palette disappeared.
COLOR_PALETTE = (
    (12 / 255, 141 / 255, 129 / 255, 1.0),  # tick header: teal
    (54 / 255, 121 / 255, 240 / 255, 1.0),  # position: blue
    (234 / 255, 57 / 255, 57 / 255, 1.0),   # momentum: red
)
STATE_LINE_PALETTE = (0, 1, 1, 2, 2)

FONT_FAMILY = "Motion Display Diagnostic"
FONT_STYLE = "Regular"
FONT_PS_NAME = "MotionDisplayDiagnostic"
FONT_UNIQUE_ID = "Motion Display Diagnostic 1"


@dataclass(frozen=True)
class Glyphs:
    """Outlines and metrics produced for one build."""

    state_text: dict[str, tuple[str, ...]]
    color_layers: list[str]


def tick_of(state_name: str) -> int:
    """Return the tick encoded in a motion_font state glyph name."""
    return int(state_name.removeprefix("state").split("_", 1)[0])


def signed_units(raw: int, places: int) -> str:
    """Format one signed 16.16 value as map units, without negative zero."""
    text = f"{raw / 65536.0:+.{places}f}"
    return "+" + text[1:] if text == "-0." + ("0" * places) else text


def state_lines(state_name: str, state: list[int] | tuple[int, ...]) -> tuple[str, ...]:
    """Five visible rows derived from the raw (x, y, momx, momy) state."""
    x, y, momx, momy = state
    return (
        f"T{tick_of(state_name)}/4 DIAGNOSTIC",
        f"X {signed_units(x, 4)}",
        f"Y {signed_units(y, 4)}",
        f"MX {signed_units(momx, 5)}",
        f"MY {signed_units(momy, 5)}",
    )


def _filled_cells(text: str) -> set[tuple[int, int]]:
    """Return filled (column, row-from-bottom) grid cells for *text*."""
    cells: set[tuple[int, int]] = set()
    for index, char in enumerate(text):
        try:
            rows = PATTERNS[char]
        except KeyError as exc:
            raise ValueError(f"no display pattern for {char!r}") from exc
        for row_index, row in enumerate(rows):
            for col_index, bit in enumerate(row):
                if bit == "1":
                    cells.add((index * CELL_COLUMNS + col_index, 6 - row_index))
    return cells


def _clockwise_boundary(cells: set[tuple[int, int]]) -> list[list[tuple[int, int]]]:
    """Trace welded clockwise boundaries, with holes wound anticlockwise.

    One contour per connected bitmap component (plus one per hole) keeps the
    glyph small enough for rasterizers that reject hundreds of overlapping
    pixel rectangles.  Grid coordinates are (column, row) with row increasing
    upwards.  The filled side is on the right of every directed edge.
    """
    outgoing: dict[tuple[int, int], list[tuple[int, int]]] = {}
    directions: dict[tuple[tuple[int, int], tuple[int, int]], int] = {}

    def add(start: tuple[int, int], end: tuple[int, int], direction: int) -> None:
        outgoing.setdefault(start, []).append(end)
        directions[(start, end)] = direction

    for gx, gy in sorted(cells):
        if (gx, gy - 1) not in cells:  # bottom, walking west
            add((gx + 1, gy), (gx, gy), 2)
        if (gx + 1, gy) not in cells:  # right, walking south
            add((gx + 1, gy + 1), (gx + 1, gy), 3)
        if (gx, gy + 1) not in cells:  # top, walking east
            add((gx, gy + 1), (gx + 1, gy + 1), 0)
        if (gx - 1, gy) not in cells:  # left, walking north
            add((gx, gy), (gx, gy + 1), 1)

    unused = set(directions)
    contours: list[list[tuple[int, int]]] = []
    while unused:
        start = min(unused)[0]
        current = start
        cycle = [start]
        previous_direction = None
        while True:
            candidates = [nxt for nxt in outgoing[current] if (current, nxt) in unused]
            if previous_direction is None:
                end = min(candidates)
            else:
                # Prefer right, straight, left, back.  A right turn keeps two
                # diagonally touching pixels in separate contours.
                preferred = [(previous_direction - turn) % 4 for turn in range(4)]
                by_direction = {directions[(current, nxt)]: nxt for nxt in candidates}
                end = next(by_direction[d] for d in preferred if d in by_direction)
            unused.remove((current, end))
            direction = directions[(current, end)]
            current = end
            previous_direction = direction
            if current == start:
                break
            cycle.append(current)
            if len(cycle) > len(directions) + 1:
                raise RuntimeError("boundary trace did not close")

        # Drop intermediate points on straight runs.
        corners: list[tuple[int, int]] = []
        count = len(cycle)
        for index in range(count):
            before = cycle[index - 1]
            here = cycle[index]
            after = cycle[(index + 1) % count]
            if (before[0] == here[0] == after[0]) or (before[1] == here[1] == after[1]):
                continue
            corners.append(here)
        if len(corners) >= 3:
            contours.append(corners)
    return contours


def draw_text(pen: TTGlyphPen, text: str, baseline: int) -> None:
    """Draw welded 5x7 lettering with its bottom row at *baseline* (y up)."""
    for contour in _clockwise_boundary(_filled_cells(text)):
        points = [
            (LEFT_MARGIN + gx * PIXEL_W, baseline + gy * PIXEL_H)
            for gx, gy in contour
        ]
        pen.moveTo(points[0])
        for point in points[1:]:
            pen.lineTo(point)
        pen.closePath()


def make_glyph(draw, advance: int, lsb: int | None = None):
    """Return a TrueType glyph built by *draw(pen)*."""
    pen = TTGlyphPen(None)
    draw(pen)
    glyph = pen.glyph()
    glyph.recalcBounds(None)  # Populate xMin/yMin/xMax/yMax before reading metrics.
    if lsb is None:
        lsb = glyph.xMin
    return glyph, (advance, lsb)


def _replace_glyph(font, name: str, draw, advance: int, lsb: int | None = None) -> None:
    glyph, metrics = make_glyph(draw, advance, lsb)
    font["glyf"][name] = glyph
    font["hmtx"][name] = metrics


def decorate(font, glyph_order: list[str], states: dict[str, list[int]], color: bool) -> Glyphs:
    """Replace blank glyphs in *font* with outlines, preserving existing IDs.

    *glyph_order* is the base font's glyph order and is not reordered.  Existing
    glyph IDs and all GSUB data therefore keep their original meaning.
    """
    state_text: dict[str, tuple[str, ...]] = {}
    state_names = [name for name in glyph_order if name.startswith("state")]
    for name in state_names:
        lines = state_lines(name, states[name])
        state_text[name] = lines
        def draw_state(pen, lines=lines):
            for line, base in zip(lines, LINE_BASELINES):
                draw_text(pen, line, base)

        _replace_glyph(font, name, draw_state, STATE_ADVANCE)

    command_chars = {
        "cmd_46": ".",
        "cmd_102": "f",
        "cmd_115": "s",
        "cmd_119": "w",
    }
    for name, char in command_chars.items():
        if name not in glyph_order:
            raise ValueError(f"base font is missing expected glyph {name}")
        _replace_glyph(font, name, lambda pen, char=char: draw_text(pen, char, 0), COMMAND_ADVANCE)
    _replace_glyph(font, ".notdef", lambda pen: draw_text(pen, "?", 0), NOTDEF_ADVANCE)

    color_layers: list[str] = []
    if color:
        new_names: list[str] = []
        layer_plan: dict[str, list[tuple[str, int]]] = {}
        for name in state_names:
            lines = state_text[name]
            records = []
            for line_index, (line, base) in enumerate(zip(lines, LINE_BASELINES)):
                layer_name = f"layer_{name}_{line_index}"
                new_names.append(layer_name)
                records.append((layer_name, STATE_LINE_PALETTE[line_index]))
            layer_plan[name] = records
        extended_order = glyph_order + new_names
        font.setGlyphOrder(extended_order)
        font["glyf"].glyphOrder = extended_order
        font["maxp"].numGlyphs = len(extended_order)
        for name, records in layer_plan.items():
            lines = state_text[name]
            for line_index, (layer_name, _) in enumerate(records):
                line, base = lines[line_index], LINE_BASELINES[line_index]
                # Layer placement uses outline coordinates, not the advance.
                # Zero advance/side bearing keeps each helper inert outside COLR.
                _replace_glyph(
                    font,
                    layer_name,
                    lambda pen, line=line, base=base: draw_text(pen, line, base),
                    0,
                    LEFT_MARGIN,
                )
        colr = newTable("COLR")
        colr.version = 0
        colr.ColorLayers = {}
        for name, records in layer_plan.items():
            colr.ColorLayers[name] = [
                C_O_L_R_.LayerRecord(layer_name, palette_index)
                for layer_name, palette_index in records
            ]
        font["COLR"] = colr
        font["CPAL"] = buildCPAL([list(COLOR_PALETTE)])
        color_layers = new_names
    return Glyphs(state_text=state_text, color_layers=color_layers)


def update_metrics_and_names(font) -> None:
    """Give the diagnostic its own family name and room for five rows."""
    hhea = font["hhea"]
    hhea.ascent = ASCENT
    hhea.descent = DESCENT
    hhea.lineGap = LINE_GAP
    os2 = font["OS/2"]
    os2.sTypoAscender = ASCENT
    os2.sTypoDescender = DESCENT
    os2.sTypoLineGap = LINE_GAP
    os2.usWinAscent = ASCENT
    os2.usWinDescent = abs(DESCENT)
    replacements = {
        1: FONT_FAMILY,
        2: FONT_STYLE,
        3: FONT_UNIQUE_ID,
        4: FONT_FAMILY,
        6: FONT_PS_NAME,
    }
    name_table = font["name"]
    for record in list(name_table.names):
        value = replacements.get(record.nameID)
        if value is not None:
            name_table.setName(value, record.nameID, record.platformID, record.platEncID, record.langID)
