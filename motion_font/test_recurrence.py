#!/usr/bin/env python3
"""Tests for glyph-resident bit-cell feedback, not DOOM physics."""
import itertools
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

from fontTools.ttLib import TTFont
import uharfbuzz as hb

from recurrence import build, decode


def reference(text, x=0, momentum=0, bits=32):
    mask = (1 << bits) - 1
    for c in text:
        momentum = (momentum + {"w": 1, "s": -1, ".": 0, "f": 0}[c]) & mask
        x = (x + momentum) & mask
    def signed(n):
        n &= mask
        return n - (1 << bits) if n & (1 << (bits - 1)) else n
    return signed(x), signed(momentum), len(text)


class Font:
    def __init__(self, path):
        self.names = TTFont(path).getGlyphOrder()
        self.font = hb.Font(hb.Face(path.read_bytes()))

    def shape(self, text):
        buf = hb.Buffer()
        buf.add_str("^" + text)
        buf.guess_segment_properties()
        hb.shape(self.font, buf)
        return [self.names[g.codepoint] for g in buf.glyph_infos]


class RecurrenceTest(unittest.TestCase):
    method = "moving"

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.path = Path(cls.temp.name) / "recurrence.ttf"
        build(cls.path, ticks=12, method=cls.method)
        cls.font = Font(cls.path)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_prefixes_fresh_buffers(self):
        rng = random.Random(618)
        texts = ["w" * 12, "s" * 12, "." * 12, "f" * 12,
                 "ww.s..wfsw.f", "wswswswswsws"]
        texts += ["".join(rng.choice("ws.f") for _ in range(12)) for _ in range(150)]
        for text in texts:
            for i in range(len(text) + 1):
                prefix = text[:i]
                output = self.font.shape(prefix)
                self.assertEqual(decode(output), reference(prefix), prefix)
                self.assertEqual(output.count("spent"), len(prefix) if self.method == "moving" else 0)

    def test_signed_boundaries(self):
        for i, (x, momentum) in enumerate(((0x7fffffff, 0), (-0x80000000, -1),
                                             (-1, 0x7fffffff), (0, -1))):
            path = Path(self.temp.name) / f"boundary{i}.ttf"
            build(path, ticks=12, x=x, momentum=momentum, method=self.method)
            font = Font(path)
            for text in ("", "w", "s", "s" * 12, "w" * 12, "ws.f" * 3):
                self.assertEqual(decode(font.shape(text)), reference(text, x, momentum), (x, momentum, text))

    def test_exhaustive_small(self):
        # Exercises all cell values, carries, and all four-tick sequences.
        path = Path(self.temp.name) / "small.ttf"
        build(path, ticks=4, bits=4, x=7, momentum=-2, method=self.method)
        font = Font(path)
        for length in range(5):
            for commands in itertools.product("ws.f", repeat=length):
                text = "".join(commands)
                self.assertEqual(decode(font.shape(text), 4), reference(text, 7, -2, 4), text)

    def test_tick_limit_and_invalid_input(self):
        for text in ("w" * 13, "w?"):
            with self.assertRaises(ValueError):
                decode(self.font.shape(text))

    def test_deterministic(self):
        path = Path(self.temp.name) / "again.ttf"
        build(path, ticks=12, method=self.method)
        self.assertEqual(self.path.read_bytes(), path.read_bytes())

    @unittest.skipUnless(os.uname().sysname == "Darwin", "CoreText requires macOS")
    def test_coretext(self):
        rng = random.Random(803)
        texts = ["", "w" * 12, "s" * 12, "." * 12, "ws.f" * 3]
        texts += ["".join(rng.choice("ws.f") for _ in range(n))
                  for n in range(1, 13) for _ in range(5)]
        script = Path(__file__).with_name("coretext.swift")
        proc = subprocess.run(["swift", str(script), str(self.path), *["^" + s for s in texts]],
                              text=True, capture_output=True, check=True)
        lines = proc.stdout.splitlines()
        self.assertEqual(len(lines), len(texts))
        for text, line in zip(texts, lines):
            output = [self.font.names[i] for i in json.loads(line)]
            self.assertEqual(output, self.font.shape(text), text)
            self.assertEqual(decode(output), reference(text), text)


class PreservingScanTest(RecurrenceTest):
    method = "scan"

    def test_128_tick_feedback(self):
        path = Path(self.temp.name) / "long.ttf"
        build(path, ticks=128, method="scan")
        font = Font(path)
        rng = random.Random(289)
        texts = ["w" * 128, "s" * 128, ".fws" * 32]
        texts += ["".join(rng.choice("ws.f") for _ in range(128)) for _ in range(25)]
        for text in texts:
            self.assertEqual(decode(font.shape(text)), reference(text), text)
        if os.uname().sysname == "Darwin":
            script = Path(__file__).with_name("coretext.swift")
            proc = subprocess.run(["swift", str(script), str(path), *["^" + s for s in texts]],
                                  capture_output=True, text=True, check=True)
            lines = proc.stdout.splitlines()
            self.assertEqual(len(lines), len(texts))
            for text, line in zip(texts, lines):
                output = [font.names[i] for i in json.loads(line)]
                self.assertEqual(output, font.shape(text), text)
                self.assertEqual(decode(output), reference(text), text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
