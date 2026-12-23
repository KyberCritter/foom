#!/usr/bin/env python3
"""Near-spawn composed GSUB against upstream oracle; no collision simulation."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest

from fontTools.ttLib import TTFont
import uharfbuzz as hb
from grounded import build, decode
from model import inputs, step

SEQUENCES = ("", "w..", "wwwwwwww", "ssssssss", "w.......", "s.......",
             "ws......", "sw......", "wswswsws", ".fw.s.f.", "wfs..w.f",
             "........", "ffffffff")


class GroundedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.path = Path(cls.temp.name) / "grounded.ttf"
        build(cls.path, 8)
        cls.names = TTFont(cls.path).getGlyphOrder()
        cls.font = hb.Font(hb.Face(cls.path.read_bytes()))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def shape(self, text):
        buf = hb.Buffer()
        buf.add_str("^" + text)
        buf.guess_segment_properties()
        hb.shape(self.font, buf)
        return [self.names[g.codepoint] for g in buf.glyph_infos]

    def test_model_every_prefix_and_cap_bound(self):
        initial, trig = inputs()
        # Across any eight commands, neither the cap nor MAXMOVE/2 subdivision
        # can be reached from rest, even if we pessimistically ignore friction.
        for t in trig:
            worst = max(abs((25 * 2048 * t) >> 16), abs((-25 * 2048 * t) >> 16))
            self.assertLess(8 * worst, (30 << 16) // 2)
        for text in SEQUENCES:
            state = initial
            self.assertEqual(decode(self.shape("")), (*state, 0))
            for i, command in enumerate(text):
                state = step(state, command, trig)
                self.assertEqual(decode(self.shape(text[:i + 1])), (*state, i + 1), text[:i + 1])

    @unittest.skipUnless(os.environ.get("MOTION_ORACLE"), "set MOTION_ORACLE=oracle/run")
    def test_native_oracle_every_prefix(self):
        for text in SEQUENCES:
            proc = subprocess.run(shlex.split(os.environ["MOTION_ORACLE"]) + [text],
                                  check=True, capture_output=True, text=True)
            frames = [json.loads(line) for line in proc.stdout.splitlines()]
            self.assertEqual(len(frames), len(text) + 1, text)
            for i, frame in enumerate(frames):
                actual = decode(self.shape(text[:i]))
                expected = tuple(frame[k] for k in ("x", "y", "momx", "momy")) + (i,)
                self.assertEqual(actual, expected,
                                 f"{text!r} prefix {text[:i]!r}: collision or model divergence")

    @unittest.skipUnless(os.uname().sysname == "Darwin", "CoreText requires macOS")
    def test_coretext_every_prefix(self):
        texts = sorted({s[:i] for s in SEQUENCES for i in range(len(s) + 1)})
        script = Path(__file__).with_name("coretext.swift")
        proc = subprocess.run(["swift", str(script), str(self.path), *["^" + s for s in texts]],
                              check=True, capture_output=True, text=True)
        lines = proc.stdout.splitlines()
        self.assertEqual(len(lines), len(texts))
        for text, line in zip(texts, lines):
            ct = [self.names[g] for g in json.loads(line)]
            self.assertEqual(ct, self.shape(text), text)
            self.assertEqual(decode(ct)[-1], len(text))

    def test_over_budget_and_bad_input(self):
        for text in ("w" * 9, "w?"):
            with self.assertRaises(ValueError):
                decode(self.shape(text))

    def test_joint_stop_thresholds(self):
        _, trig = inputs()
        for index, (mx, my, command) in enumerate((
                (-4095, 0, "."), (0, -4095, "f"), (-4096, 0, "."),
                (0, 4096, "."), (4095, -4096, "."), (0, 0, "w"))):
            initial = (0, 0, mx, my)
            path = Path(self.temp.name) / f"stop{index}.ttf"
            build(path, 1, initial_state=initial)
            names = TTFont(path).getGlyphOrder()
            font = hb.Font(hb.Face(path.read_bytes()))
            buf = hb.Buffer()
            buf.add_str("^" + command)
            buf.guess_segment_properties()
            hb.shape(font, buf)
            actual = decode([names[g.codepoint] for g in buf.glyph_infos])
            self.assertEqual(actual, (*step(initial, command, trig), 1), (mx, my, command))

    def test_deterministic(self):
        other = Path(self.temp.name) / "other.ttf"
        build(other, 8)
        self.assertEqual(self.path.read_bytes(), other.read_bytes())


if __name__ == "__main__":
    unittest.main(verbosity=2)
