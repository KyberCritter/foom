#!/usr/bin/env python3
"""Bounded heading/motion GSUB checks; oracle checks require MOTION_ORACLE."""
import json
import os
from pathlib import Path
import random
import shlex
import subprocess
import tempfile
import unittest

from fontTools.ttLib import TTFont
import uharfbuzz as hb
from model import inputs
from turning_grounded import build, decode, source_angles, thrust, MOVES

SEQUENCES = ("", "qwa.d.e.", "eqW.sd.f", "qqw..e.a", "eeA..q.d",
             "adAD....", "wWsS....", "qeqewasd", "eqaDqW.f", "q.w.e.s.",
             "a...d...", "A.D.....", "q...e...", "ffffffff")


def reference(text):
    state, _ = inputs()
    base, sine = source_angles()
    h = 2
    x, y, mx, my = state
    out = [(x, y, mx, my, base, 0)]
    for index, command in enumerate(text):
        h += (command == "q") - (command == "e")
        if not 0 <= h <= 4:
            raise ValueError("heading outside generated band")
        dx, dy = thrust(h, command, base, sine)
        mx, my = mx + dx, my + dy
        x, y = x + mx, y + my
        if -4096 < mx < 4096 and -4096 < my < 4096 and command not in MOVES:
            mx = my = 0
        else:
            mx, my = (mx * 0xe800) >> 16, (my * 0xe800) >> 16
        out.append((x, y, mx, my, (base + (h-2) * (640 << 16)) & 0xffffffff, index+1))
    return out


class TurningTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.path = Path(cls.temp.name) / "turn.ttf"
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

    def test_reference_prefixes_and_fresh_replay(self):
        for text in SEQUENCES:
            for i, expected in enumerate(reference(text)):
                result = self.shape(text[:i])
                self.assertEqual(decode(result), expected, text[:i])
                self.assertEqual(result, self.shape(text[:i]))

    @unittest.skipUnless(os.environ.get("MOTION_ORACLE"), "set MOTION_ORACLE=oracle/run")
    def test_oracle_prefixes(self):
        for text in SEQUENCES:
            proc = subprocess.run(shlex.split(os.environ["MOTION_ORACLE"]) + [text],
                                  check=True, capture_output=True, text=True)
            frames = [json.loads(line) for line in proc.stdout.splitlines()]
            self.assertEqual(len(frames), len(text) + 1, text)
            for i, frame in enumerate(frames):
                expected = tuple(frame[k] for k in ("x", "y", "momx", "momy", "angle")) + (i,)
                self.assertEqual(decode(self.shape(text[:i])), expected,
                                 f"{text!r} at {text[:i]!r}: collision or motion divergence")

    @unittest.skipUnless(os.uname().sysname == "Darwin", "CoreText requires macOS")
    def test_coretext(self):
        texts = sorted({s[:i] for s in SEQUENCES for i in range(len(s)+1)})
        script = Path(__file__).with_name("coretext.swift")
        proc = subprocess.run(["swift", str(script), str(self.path), *["^"+s for s in texts]],
                              capture_output=True, text=True, check=True)
        lines = proc.stdout.splitlines()
        self.assertEqual(len(lines), len(texts))
        for text, line in zip(texts, lines):
            self.assertEqual([self.names[i] for i in json.loads(line)], self.shape(text), text)

    def test_limits(self):
        for text in ("qqq", "eee", "w" * 9, "w?"):
            with self.assertRaises(ValueError):
                decode(self.shape(text))


if __name__ == "__main__":
    unittest.main(verbosity=2)
