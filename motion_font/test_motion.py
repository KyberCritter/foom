#!/usr/bin/env python3
"""Tests require fontTools and uharfbuzz; optional macOS CoreText and DOOM oracle."""
import itertools
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest

import uharfbuzz as hb
from fontTools.ttLib import TTFont
from build import build
from model import COMMANDS, LIMIT, inputs, step


class MotionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.path = Path(cls.temp.name) / "motion.ttf"
        build(cls.path)
        cls.metadata = json.loads(Path(str(cls.path) + ".json").read_text())
        cls.names = TTFont(cls.path).getGlyphOrder()
        cls.initial, cls.trig = inputs()

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def shape(self, text):
        face = hb.Face(self.path.read_bytes())
        font = hb.Font(face)
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(font, buf)
        return [self.names[i.codepoint] for i in buf.glyph_infos]

    def test_all_bounded_inputs_and_fresh_replays(self):
        count = 0
        for length in range(LIMIT + 1):
            for chars in itertools.product(COMMANDS, repeat=length):
                text = "".join(chars)
                state = self.initial
                for char in text:
                    state = step(state, char, self.trig)
                shaped = self.shape("^" + text)
                self.assertEqual(len(shaped), 1, text)
                self.assertEqual(self.metadata["states"][shaped[0]], list(state), text)
                self.assertEqual(shaped, self.shape("^" + text), text)
                count += 1
        self.assertEqual(count, 341)

    def test_overflow_is_not_silently_accepted(self):
        result = self.shape("^" + "w" * (LIMIT + 1))
        self.assertEqual(len(result), 2)
        self.assertEqual(result[1], "cmd_119")

    def test_deterministic_build(self):
        second = Path(self.temp.name) / "second.ttf"
        build(second)
        self.assertEqual(self.path.read_bytes(), second.read_bytes())
        self.assertEqual(Path(str(self.path) + ".json").read_bytes(), Path(str(second) + ".json").read_bytes())

    @unittest.skipUnless(os.environ.get("MOTION_ORACLE"), "set MOTION_ORACLE to oracle executable/command")
    def test_oracle(self):
        # The command receives one transcript; emits JSON lines for tick 0..N.
        for text in ("", "w..", "s..", "wwww", "wsws", ".fw.", "ssss", "w.s."):
            p = subprocess.run(shlex.split(os.environ["MOTION_ORACLE"]) + [text], check=True,
                               text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            frames = [json.loads(line) for line in p.stdout.splitlines()]
            self.assertEqual(len(frames), len(text) + 1, text)
            for tick, frame in enumerate(frames):
                result = self.shape("^" + text[:tick])
                state = self.metadata["states"][result[0]]
                self.assertEqual(state, [frame[k] for k in ("x", "y", "momx", "momy")], (text, tick))

    @unittest.skipUnless(os.uname().sysname == "Darwin", "CoreText requires macOS")
    def test_coretext_matches_harfbuzz(self):
        texts = ["^", "^w..", "^s..", "^wwww", "^wsws", "^.fw.", "^wwwww"]
        script = Path(__file__).with_name("coretext.swift")
        p = subprocess.run(["swift", str(script), str(self.path), *texts], check=True,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        for text, line in zip(texts, p.stdout.splitlines()):
            self.assertEqual([self.names[i] for i in json.loads(line)], self.shape(text), text)
        self.assertEqual(len(p.stdout.splitlines()), len(texts))


if __name__ == "__main__":
    unittest.main(verbosity=2)
