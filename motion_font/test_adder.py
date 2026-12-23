#!/usr/bin/env python3
"""Exact GSUB full-adder tests; fontTools and uharfbuzz required."""
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

from fontTools.ttLib import TTFont
import uharfbuzz as hb

from adder import build, decode, encode


def vectors():
    # Exercise carry across every bit boundary, signed extremes and wrap.
    values = [0, 1, -1, -(1 << 31), (1 << 31) - 1, 0xffffffff,
              0x55555555, 0xaaaaaaaa]
    pairs = [(a, b) for a in values for b in values]
    pairs += [((1 << i) - 1, 1) for i in range(1, 33)]
    pairs += [(-(1 << i), -1) for i in range(1, 32)]
    rng = random.Random(20261223)
    pairs += [(rng.getrandbits(32), rng.getrandbits(32)) for _ in range(2048)]
    return pairs


def expected(a, b, bits=32):
    mask = (1 << bits) - 1
    total = (a & mask) + (b & mask)
    word = total & mask
    return word - (1 << bits) if word >> (bits - 1) else word, total >> bits


class AdderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.path = Path(cls.temp.name) / "adder.ttf"
        build(cls.path)
        cls.names = TTFont(cls.path).getGlyphOrder()
        cls.font = hb.Font(hb.Face(cls.path.read_bytes()))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def shape(self, text):
        buffer = hb.Buffer()
        buffer.add_str(text)
        buffer.guess_segment_properties()
        hb.shape(self.font, buffer)
        return [self.names[g.codepoint] for g in buffer.glyph_infos]

    def test_exact_signed_results_and_carries(self):
        for a, b in vectors():
            self.assertEqual(decode(self.shape(encode(a, b))), expected(a, b), (a, b))

    def test_independent_words_in_one_run(self):
        a, b, c, d = -1, 2, 0x7fffffff, 1
        glyphs = self.shape(encode(a, b) + encode(c, d))
        self.assertEqual(decode(glyphs[:33]), expected(a, b))
        self.assertEqual(decode(glyphs[33:]), expected(c, d))

    def test_incomplete_and_extra_input_are_detected(self):
        for text in (encode(1, 2)[:-1], encode(1, 2) + "ad"):
            with self.assertRaises(ValueError):
                decode(self.shape(text))

    def test_deterministic(self):
        path = Path(self.temp.name) / "again.ttf"
        build(path)
        self.assertEqual(self.path.read_bytes(), path.read_bytes())

    def test_exhaustive_eight_bit_words(self):
        path = Path(self.temp.name) / "eight.ttf"
        build(path, 8)
        names = TTFont(path).getGlyphOrder()
        font = hb.Font(hb.Face(path.read_bytes()))
        for a in range(256):
            for b in range(256):
                buffer = hb.Buffer()
                buffer.add_str(encode(a, b, 8))
                buffer.guess_segment_properties()
                hb.shape(font, buffer)
                output = [names[g.codepoint] for g in buffer.glyph_infos]
                self.assertEqual(decode(output, 8), expected(a, b, 8), (a, b))

    @unittest.skipUnless(os.uname().sysname == "Darwin", "CoreText requires macOS")
    def test_coretext_exact(self):
        pairs = vectors()[:127] + vectors()[-128:]
        texts = [encode(a, b) for a, b in pairs]
        script = Path(__file__).with_name("coretext.swift")
        p = subprocess.run(["swift", str(script), str(self.path), *texts], check=True,
                           capture_output=True, text=True)
        lines = p.stdout.splitlines()
        self.assertEqual(len(lines), len(texts))
        for (a, b), text, line in zip(pairs, texts, lines):
            names = [self.names[i] for i in json.loads(line)]
            self.assertEqual(names, self.shape(text), (a, b))
            self.assertEqual(decode(names), expected(a, b), (a, b))


if __name__ == "__main__":
    unittest.main(verbosity=2)
