#!/usr/bin/env python3
"""Verify repeated friction feedback; this does not test complete DOOM ticks."""
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

from fontTools.ttLib import TTFont
import uharfbuzz as hb
from friction_feedback import build, decode


class FrictionFeedbackTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def shape(self, path, text):
        names = TTFont(path).getGlyphOrder()
        font = hb.Font(hb.Face(path.read_bytes()))
        buf = hb.Buffer()
        buf.add_str("^" + text)
        buf.guess_segment_properties()
        hb.shape(font, buf)
        return names, [names[g.codepoint] for g in buf.glyph_infos]

    def test_feedback_and_sign_boundaries(self):
        seeds = [0, 1, -1, -2, 4096, -4096, 100000, -100000, 0x7fffffff, -0x80000000]
        rng = random.Random(330)
        seeds += [rng.randrange(-(1 << 31), 1 << 31) for _ in range(8)]
        for index, initial in enumerate(seeds):
            path = Path(self.temp.name) / f"v{index}.ttf"
            build(path, initial, 16)
            reference = initial
            text = ""
            for tick in range(17):
                _, glyphs = self.shape(path, text)
                self.assertEqual(decode(glyphs), (reference, tick), (initial, tick))
                reference = (29 * reference) >> 5
                text += ".f"[tick % 2]
            with self.assertRaises(ValueError):
                decode(self.shape(path, text)[1])

    @unittest.skipUnless(os.uname().sysname == "Darwin", "CoreText requires macOS")
    def test_coretext(self):
        path = Path(self.temp.name) / "ct.ttf"
        build(path, -0x80000000, 32)
        texts = [".f" * (n // 2) + ("." if n % 2 else "") for n in range(33)]
        script = Path(__file__).with_name("coretext.swift")
        p = subprocess.run(["swift", str(script), str(path), *["^" + t for t in texts]],
                           check=True, text=True, capture_output=True)
        lines = p.stdout.splitlines()
        self.assertEqual(len(lines), len(texts))
        reference = -0x80000000
        for n, (text, line) in enumerate(zip(texts, lines)):
            names, hb_result = self.shape(path, text)
            ct_result = [names[i] for i in json.loads(line)]
            self.assertEqual(ct_result, hb_result)
            self.assertEqual(decode(ct_result), (reference, n))
            reference = (29 * reference) >> 5

    def test_deterministic(self):
        a, b = Path(self.temp.name) / "a.ttf", Path(self.temp.name) / "b.ttf"
        build(a, -123, 12)
        build(b, -123, 12)
        self.assertEqual(a.read_bytes(), b.read_bytes())


if __name__ == "__main__":
    unittest.main(verbosity=2)
