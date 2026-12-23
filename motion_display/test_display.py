#!/usr/bin/env python3
"""Tests for the visible motion diagnostic. MIT; Copyright 2026 Scott Ratchford.

Core observations use the real TTF: HarfBuzz shaping, FontTools table checks,
Pillow's FreeType rasterizer, and (on macOS) a CoreText/CoreGraphics PNG raster.
Optional packages are skipped rather than faked.
"""
from __future__ import annotations

import hashlib
import itertools
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import display_font as df  # noqa: E402
from build_display import build, build_base  # noqa: E402

from fontTools.ttLib import TTFont  # noqa: E402
import uharfbuzz as hb  # noqa: E402

try:
    from PIL import Image, ImageFont
except ImportError:  # Pillow is optional for the shaping/table tests.
    Image = ImageFont = None


COMMANDS = ".fsw"


def all_transcripts():
    for length in range(5):
        for chars in itertools.product(COMMANDS, repeat=length):
            yield "".join(chars)


class Fonts:
    """Shape and inspect cached fonts generated in one temporary directory."""

    def __init__(self, temp: Path):
        self.temp = temp
        self.base = build_base(temp / "base.ttf")
        self.metadata = json.loads(Path(str(self.base) + ".json").read_text())
        self.plain = build(temp / "plain.ttf", color=False)
        self.color = build(temp / "color.ttf", color=True)
        self._tt = {}
        self._hb = {}
        self._names = {}

    def tt(self, path: Path) -> TTFont:
        if path not in self._tt:
            self._tt[path] = TTFont(path)
        return self._tt[path]

    def names(self, path: Path) -> list[str]:
        if path not in self._names:
            self._names[path] = self.tt(path).getGlyphOrder()
        return self._names[path]

    def shape(self, path: Path, text: str):
        if path not in self._hb:
            face = hb.Face(path.read_bytes())
            font = hb.Font(face)
            self._hb[path] = font
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(self._hb[path], buf)
        return [
            (info.codepoint, pos.x_advance, pos.y_advance, info.cluster)
            for info, pos in zip(buf.glyph_infos, buf.glyph_positions)
        ]

    def shaped_names(self, path: Path, text: str) -> list[str]:
        order = self.names(path)
        return [order[gid] for gid, *_ in self.shape(path, text)]


class DisplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._temp = tempfile.TemporaryDirectory(prefix="motion_display_test_")
        cls.temp = Path(cls._temp.name)
        cls.fonts = Fonts(cls.temp)
        cls.states = cls.fonts.metadata["states"]
        cls.base_tt = TTFont(cls.fonts.base)

    @classmethod
    def tearDownClass(cls):
        cls._temp.cleanup()

    # ------------------------------------------------------------------ tables
    def test_gsub_glyph_ids_cmap_and_palette_layout(self):
        fonts = self.fonts
        base_gsub = self.base_tt.getTableData("GSUB")
        base_order = self.base_tt.getGlyphOrder()
        base_cmap = self.base_tt.getBestCmap()
        state_names = [name for name in base_order if name.startswith("state")]
        self.assertEqual(len(state_names), 121)

        for path, colored in ((fonts.plain, False), (fonts.color, True)):
            tt = fonts.tt(path)
            self.assertEqual(tt.getTableData("GSUB"), base_gsub, path.name)
            self.assertEqual(tt.getGlyphOrder()[: len(base_order)], base_order, path.name)
            self.assertEqual(tt.getBestCmap(), base_cmap, path.name)
            if colored:
                self.assertEqual(tt["COLR"].version, 0)
                self.assertEqual(tt["CPAL"].version, 0)
                self.assertEqual(tt["CPAL"].numPaletteEntries, 3)
                self.assertEqual(len(tt["CPAL"].palettes), 1)
                layers = tt["COLR"].ColorLayers
                self.assertEqual(set(layers), set(state_names))
                self.assertEqual(len(tt.getGlyphOrder()), len(base_order) + 5 * len(state_names))
                for name in state_names:
                    self.assertEqual([r.colorID for r in layers[name]], [0, 1, 1, 2, 2])
                    for record in layers[name]:
                        self.assertFalse(record.name in base_order)
                for name in base_order:
                    if name.startswith("state"):
                        self.assertIn(name, layers)
                    else:
                        self.assertNotIn(name, layers)
            else:
                self.assertNotIn("COLR", tt)
                self.assertNotIn("CPAL", tt)
                self.assertEqual(tt.getGlyphOrder(), base_order)

    def test_family_metrics_and_every_glyph_has_ink(self):
        for path in (self.fonts.plain, self.fonts.color):
            tt = self.fonts.tt(path)
            family = {rec.toUnicode() for rec in tt["name"].names if rec.nameID == 1}
            self.assertEqual(family, {df.FONT_FAMILY})
            self.assertGreaterEqual(tt["hhea"].ascent, df.ASCENT)
            self.assertGreaterEqual(-tt["hhea"].descent, -df.DESCENT)
            self.assertGreaterEqual(tt["OS/2"].usWinAscent, df.ASCENT)
            self.assertGreaterEqual(tt["OS/2"].usWinDescent, -df.DESCENT)
            self.assertEqual(tt["maxp"].numGlyphs, len(tt.getGlyphOrder()))
            for name in tt.getGlyphOrder():
                glyph = tt["glyf"][name]
                advance, lsb = tt["hmtx"][name]
                self.assertGreater(glyph.numberOfContours, 0, name)
                self.assertEqual(lsb, glyph.xMin, name)
                self.assertGreaterEqual(glyph.yMax, 0, name)
                self.assertLessEqual(glyph.yMax, tt["hhea"].ascent, name)
                self.assertGreaterEqual(glyph.yMin, -tt["OS/2"].usWinDescent, name)
                if name.startswith("state"):
                    self.assertEqual(advance, df.STATE_ADVANCE, name)
                elif name.startswith("layer_"):
                    self.assertEqual(advance, 0, name)
                else:
                    self.assertIn(name, {".notdef", "cmd_46", "cmd_102", "cmd_115", "cmd_119"})
                    self.assertIn(advance, {df.COMMAND_ADVANCE, df.NOTDEF_ADVANCE}, name)

    # --------------------------------------------------------------- shaping
    def test_all_341_transcripts_keep_exact_transitions(self):
        fonts = self.fonts
        seen_state_names = set()
        readouts = {}
        transcript_count = 0
        for text in all_transcripts():
            transcript_count += 1
            shaped = "^" + text
            base_names = fonts.shaped_names(fonts.base, shaped)
            self.assertEqual(len(base_names), 1, shaped)
            state_name = base_names[0]
            self.assertTrue(state_name.startswith("state"), shaped)
            self.assertIn(state_name, self.states, shaped)
            readout = df.state_lines(state_name, self.states[state_name])
            readouts[state_name] = readout
            seen_state_names.add(state_name)

            for path in (fonts.plain, fonts.color):
                result = fonts.shape(path, shaped)
                self.assertEqual(len(result), 1, (path.name, shaped))
                self.assertEqual(fonts.names(path)[result[0][0]], state_name, (path.name, shaped))
                self.assertEqual(result[0][1], df.STATE_ADVANCE, (path.name, shaped))
                self.assertEqual(result[0][2], 0)
                tt = fonts.tt(path)
                self.assertEqual(tt["hmtx"][state_name][0], df.STATE_ADVANCE)
            if len(text) == 4:
                # The final state is tick 4; the fifth command is tested below.
                self.assertTrue(state_name.startswith("state4_"))

        self.assertEqual(transcript_count, 341)
        self.assertEqual(len(seen_state_names), 121)
        self.assertEqual(len(set(readouts.values())), 121, "visible readouts must distinguish states")
        layer_counts = {}
        for name in seen_state_names:
            layer_counts[df.tick_of(name)] = layer_counts.get(df.tick_of(name), 0) + 1
        self.assertEqual(layer_counts, {0: 1, 1: 3, 2: 9, 3: 27, 4: 81})

    def test_w_dot_dot_readout_and_input_dependent_results(self):
        fonts = self.fonts
        expected = {
            "^": (
                [69206016, -236978176, 0, 0],
                ("T0/4 DIAGNOSTIC", "X +1056.0000", "Y -3616.0000", "MX +0.00000", "MY +0.00000"),
            ),
            "^w": (
                [69205996, -236926977, -19, 46399],
                ("T1/4 DIAGNOSTIC", "X +1055.9997", "Y -3615.2188", "MX -0.00029", "MY +0.70799"),
            ),
            "^w..": (
                [69205959, -236838529, -17, 38106],
                ("T3/4 DIAGNOSTIC", "X +1055.9991", "Y -3613.8692", "MX -0.00026", "MY +0.58145"),
            ),
            "^s..": None,
            "^wwww": None,
            "^wwww.": None,  # Overflow: still the tick-4 state, plus a visible '.'
        }
        names_for = {}
        for text, wanted in expected.items():
            state_name = fonts.shaped_names(fonts.plain, text)[0]
            self.assertTrue(state_name.startswith("state"), text)
            names_for[text] = state_name
            readout = df.state_lines(state_name, self.states[state_name])
            if wanted is not None:
                raw, lines = wanted
                self.assertEqual(self.states[state_name], raw, text)
                self.assertEqual(readout, lines, text)
            # Compare the displayed numbers with an independent format of raw state.
            raw = self.states[state_name]
            self.assertEqual(readout[1], f"X {raw[0] / 65536:+.4f}".replace("-0.0000", "+0.0000"))
            self.assertEqual(readout[2], f"Y {raw[1] / 65536:+.4f}".replace("-0.0000", "+0.0000"))
            self.assertEqual(readout[3], f"MX {raw[2] / 65536:+.5f}".replace("-0.00000", "+0.00000"))
            self.assertEqual(readout[4], f"MY {raw[3] / 65536:+.5f}".replace("-0.00000", "+0.00000"))
        # Different inputs produce different final state glyphs and readouts.
        self.assertEqual(len({names_for[t] for t in ("^", "^w..", "^s..", "^wwww")}), 4)
        self.assertEqual(names_for["^wwww"], names_for["^wwww."])
        self.assertEqual(names_for["^w.."], fonts.shaped_names(fonts.color, "^w..")[0])
        self.assertEqual(names_for["^w.."], "state3_18")  # deterministic glyph name
        # Commands that do not thrust ('.' and 'f') are both idle ticks and merge
        # to the same state glyph within a tick.
        self.assertEqual(fonts.shaped_names(fonts.plain, "^f.."), fonts.shaped_names(fonts.plain, "^..."))
        self.assertEqual(fonts.shaped_names(fonts.plain, "^f"), fonts.shaped_names(fonts.plain, "^."))

    def test_overflow_unseeded_and_unknown_text_stay_visible(self):
        fonts = self.fonts
        for path in (fonts.plain, fonts.color):
            state4 = fonts.shaped_names(path, "^wwww")[0]
            overflow = fonts.shaped_names(path, "^wwwww")
            self.assertEqual(overflow, [state4, "cmd_119"])
            overflow_shape = fonts.shape(path, "^wwwww")
            self.assertEqual([g[1] for g in overflow_shape], [df.STATE_ADVANCE, df.COMMAND_ADVANCE])
            self.assertEqual(overflow_shape[1][2], 0)
            # A dot or f is likewise visibly left over, not silently swallowed.
            self.assertEqual(fonts.shaped_names(path, "^.....")[1], "cmd_46")
            self.assertEqual(fonts.shaped_names(path, "^fffff")[1], "cmd_102")
            # Without a seed, each command keeps its own visible fallback glyph.
            self.assertEqual(
                fonts.shaped_names(path, "ws.f"),
                ["cmd_119", "cmd_115", "cmd_46", "cmd_102"],
            )
            self.assertEqual(
                [g[1] for g in fonts.shape(path, "ws.f")],
                [df.COMMAND_ADVANCE] * 4,
            )
            # Unsupported text after a seed falls through as a visible .notdef.
            self.assertEqual(fonts.shaped_names(path, "^z"), ["state0_0", ".notdef"])
            self.assertEqual(fonts.shape(path, "^z")[1][1], df.NOTDEF_ADVANCE)

    def test_fifth_command_has_fallback_shape(self):
        tt = self.fonts.tt(self.fonts.plain)
        for name, char in (("cmd_119", "w"), ("cmd_115", "s"), ("cmd_46", "."), ("cmd_102", "f"), (".notdef", "?")):
            glyph = tt["glyf"][name]
            self.assertGreater(glyph.numberOfContours, 0)
            self.assertEqual(tt["hmtx"][name][0], df.COMMAND_ADVANCE if name != ".notdef" else df.NOTDEF_ADVANCE)
            self.assertGreater(tt["glyf"][name].xMax, df.LEFT_MARGIN, name)
            self.assertLessEqual(tt["glyf"][name].xMax, df.LEFT_MARGIN + 5 * df.PIXEL_W, name)

    def test_deterministic_outputs_and_no_sidecar_beside_output(self):
        again_plain = build(self.temp / "again_plain.ttf", color=False)
        again_color = build(self.temp / "again_color.ttf", color=True)
        self.assertEqual(again_plain.read_bytes(), self.fonts.plain.read_bytes())
        self.assertEqual(again_color.read_bytes(), self.fonts.color.read_bytes())
        for path in (self.fonts.plain, self.fonts.color, again_plain, again_color):
            self.assertFalse(Path(str(path) + ".json").exists(), path)

    def test_refuses_to_write_inside_the_repository(self):
        forbidden = ROOT / "motion_display" / "must_not_be_created.ttf"
        with self.assertRaisesRegex(ValueError, "refusing to write"):
            build(forbidden)
        self.assertFalse(forbidden.exists())

    # -------------------------------------------------------------- FreeType
    @unittest.skipUnless(ImageFont is not None, "Pillow is not installed")
    def test_freetype_rasters_all_121_state_readouts(self):
        """Decode every state's real FreeType raster back to its 5x7 text.

        Pillow does not run GSUB, so this test makes a temporary *test-only*
        copy of the plain font with private-use cmap entries pointing at the
        state glyphs.  The original output font is not modified.  Each glyph is
        then rasterized by FreeType at 100 px/em and sampled at 35 cell centres
        per character, so both positive and negative digits must be real ink.
        """
        plain = self.fonts.plain
        probe = TTFont(plain)
        state_names = [name for name in probe.getGlyphOrder() if name.startswith("state")]
        pua = {}
        for index, name in enumerate(state_names):
            codepoint = 0xE000 + index
            pua[name] = codepoint
            for table in probe["cmap"].tables:
                if table.isUnicode():
                    table.cmap[codepoint] = name
        probe_path = self.temp / "pua_probe.ttf"
        probe.save(probe_path)
        self.assertEqual(TTFont(probe_path).getTableData("GSUB"), self.base_tt.getTableData("GSUB"))
        ft = ImageFont.truetype(str(probe_path), 100)

        for name in state_names:
            mask = ft.getmask(chr(pua[name]), mode="L")
            self.assertEqual(mask.size, (df.STATE_ADVANCE // 10, 410), name)
            lines = df.state_lines(name, self.states[name])
            for line_index, line in enumerate(lines):
                baseline = df.LINE_BASELINES[line_index]
                for char_index, char in enumerate(line):
                    for row_index, bits in enumerate(df.PATTERNS[char]):
                        gy = 6 - row_index
                        y = round((4100 - (baseline + gy * df.PIXEL_H + df.PIXEL_H // 2)) / 10)
                        for col_index, bit in enumerate(bits):
                            x = round(
                                (
                                    char_index * df.CELL_ADVANCE
                                    + col_index * df.PIXEL_W
                                    + df.PIXEL_W // 2
                                )
                                / 10
                            )
                            filled = mask.getpixel((x, y)) > 128
                            self.assertEqual(
                                filled,
                                bit == "1",
                                (name, line_index, char_index, char, row_index, col_index, x, y),
                            )

    # --------------------------------------------------------------- CoreText
    @unittest.skipUnless(
        sys.platform == "darwin" and shutil.which("swift") and Image is not None,
        "CoreText raster test needs macOS, swift and Pillow",
    )
    def test_coretext_shapes_and_rasters_final_state_with_readable_fallback(self):
        """Shape the real fonts through CoreText and decode the resulting PNG.

        At 100 px/em each logical 90x100 font-unit cell is 9x10 pixels.  Sampling
        cell centres recovers the complete five-row readout from the CoreText
        raster.  The colour font must paint exact CPAL colours per row; the
        plain font must decode the same readout with no chromatic palette pixels.
        """
        swift = HERE / "coretext_raster.swift"
        size = 100
        palette = tuple(tuple(round(channel * 255) for channel in color[:3]) for color in df.COLOR_PALETTE)
        cases = [
            (self.fonts.color, "^"),
            (self.fonts.color, "^w.."),
            (self.fonts.color, "^wwww"),
            (self.fonts.color, "^wwwww"),
            (self.fonts.plain, "^w.."),
        ]
        evidence = {}
        for font_path, text in cases:
            label = f"{font_path.stem}:{text}"
            png = self.temp / (label.replace(":", "_") + ".png")
            proc = subprocess.run(
                ["swift", str(swift), str(font_path), str(png), str(size), text],
                cwd=ROOT,
                check=True,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            info = json.loads(proc.stdout)
            names = self.fonts.names(font_path)
            cg_names = [names[gid] for gid in info["glyphs"]]
            hb_names = self.fonts.shaped_names(font_path, text)
            self.assertEqual(cg_names, hb_names, label)
            state_name = hb_names[0]
            expected_advance = (len(hb_names) - 1) * df.COMMAND_ADVANCE + df.STATE_ADVANCE
            self.assertAlmostEqual(info["typographicWidth"], expected_advance * size / 1000, delta=0.05)
            self.assertEqual(cg_names[1:], ["cmd_119"] if text == "^wwwww" else [], label)

            image = Image.open(png).convert("RGB")
            width, height = image.size
            baseline_row = height - (24.0 + info["descent"] + info["leading"])
            pos_x = info["positions"][0][0]
            readout = df.state_lines(state_name, self.states[state_name])
            monochrome = font_path == self.fonts.plain
            pixels = image.load()
            for line_index, line in enumerate(readout):
                baseline = df.LINE_BASELINES[line_index]
                for char_index, char in enumerate(line):
                    for row_index, bits in enumerate(df.PATTERNS[char]):
                        gy = 6 - row_index
                        y = round(baseline_row - (baseline + gy * df.PIXEL_H + df.PIXEL_H // 2) * size / 1000)
                        for col_index, bit in enumerate(bits):
                            x = round(
                                24.0
                                + pos_x
                                + (
                                    df.LEFT_MARGIN
                                    + char_index * df.CELL_ADVANCE
                                    + col_index * df.PIXEL_W
                                    + df.PIXEL_W // 2
                                )
                                * size
                                / 1000
                            )
                            rgb = pixels[x, y]
                            if bit == "0":
                                self.assertEqual(rgb, (255, 255, 255), (label, line_index, char_index, x, y))
                            elif monochrome:
                                # CoreText colour-manages the requested dark ink.
                                self.assertLess(max(rgb), 100, (label, line_index, char_index, rgb))
                                self.assertGreater(rgb[0], 0)
                            else:
                                want = palette[df.STATE_LINE_PALETTE[line_index]]
                                self.assertEqual(rgb, want, (label, line_index, char_index, x, y, rgb, want))
            colors = image.getcolors(width * height)
            if monochrome:
                chromatic = sum(count for count, rgb in colors if max(rgb) - min(rgb) > 40)
                self.assertEqual(chromatic, 0, label)
            else:
                counts = {rgb: count for count, rgb in colors}
                for color in palette:
                    self.assertGreater(counts.get(color, 0), 500, (label, color))
            evidence[label] = {
                "glyphs": cg_names,
                "typographicWidth": info["typographicWidth"],
                "png_sha256": hashlib.sha256(png.read_bytes()).hexdigest(),
                "bitmap": [width, height],
            }
        # Input-dependent raster evidence: a different final state gives a
        # different CoreText PNG (the decoded readouts above already differ).
        self.assertNotEqual(evidence["color:^"]["png_sha256"], evidence["color:^w.."]["png_sha256"])
        self.assertNotEqual(evidence["color:^w.."]["png_sha256"], evidence["color:^wwww"]["png_sha256"])
        print("\nCoreText raster evidence:", json.dumps(evidence, indent=2, sort_keys=True))


if __name__ == "__main__":
    unittest.main(verbosity=2)
