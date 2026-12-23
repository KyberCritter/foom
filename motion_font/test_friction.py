#!/usr/bin/env python3
"""Check signed friction GSUB against integer arithmetic and upstream FixedMul."""
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

from fontTools.ttLib import TTFont
import uharfbuzz as hb

from friction import build, decode, encode


def samples():
    edges = [0, 1, -1, 0x7fffffff, -0x80000000, 0x1000, -0x1000]
    edges += [((1 << i) + d) for i in range(31) for d in (-1, 0, 1)]
    edges += [-((1 << i) + d) for i in range(31) for d in (-1, 0, 1)
              if (1 << i) + d <= 0x80000000]
    # Exercise all low five-bit seed states at positive and negative values.
    edges += list(range(8192)) + list(range(-8192, 0))
    rng = random.Random(20261223)
    return edges + [rng.randrange(-(1 << 31), 1 << 31) for _ in range(4096)]


class FrictionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.path = Path(cls.temp.name) / "friction.ttf"
        build(cls.path)
        cls.names = TTFont(cls.path).getGlyphOrder()
        cls.font = hb.Font(hb.Face(cls.path.read_bytes()))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def shape(self, text):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(self.font, buf)
        return [self.names[g.codepoint] for g in buf.glyph_infos]

    def test_exact_signed_friction(self):
        for x in samples():
            self.assertEqual(decode(self.shape(encode(x))), (29 * x) >> 5, x)

    def test_upstream_fixedmul(self):
        root = Path(__file__).resolve().parent.parent
        source = root / "DOOM/linuxdoom-1.10"
        binary = Path(self.temp.name) / "probe"
        linker = "-Wl,-dead_strip" if os.uname().sysname == "Darwin" else "-Wl,--gc-sections"
        subprocess.run(["cc", "-std=gnu89", "-ffunction-sections", "-fdata-sections",
                        "-I" + str(source), str(Path(__file__).with_name("fixedmul_probe.c")),
                        str(source / "m_fixed.c"), linker, "-o", str(binary)],
                       check=True, capture_output=True, text=True)
        values = samples()
        p = subprocess.run([str(binary)], input="".join(f"{x}\n" for x in values),
                           check=True, capture_output=True, text=True)
        native = list(map(int, p.stdout.splitlines()))
        self.assertEqual(len(native), len(values))
        for x, actual in zip(values, native):
            self.assertEqual(decode(self.shape(encode(x))), actual, x)

    def test_incomplete_and_deterministic(self):
        with self.assertRaises(ValueError):
            decode(self.shape(encode(123)[:-2]))
        other = Path(self.temp.name) / "other.ttf"
        build(other)
        self.assertEqual(self.path.read_bytes(), other.read_bytes())

    @unittest.skipUnless(os.uname().sysname == "Darwin", "CoreText requires macOS")
    def test_coretext_matches(self):
        values = samples()[:193] + samples()[-128:]
        texts = [encode(v) for v in values]
        script = Path(__file__).with_name("coretext.swift")
        proc = subprocess.run(["swift", str(script), str(self.path), *texts],
                              check=True, capture_output=True, text=True)
        lines = proc.stdout.splitlines()
        self.assertEqual(len(lines), len(values))
        for v, text, line in zip(values, texts, lines):
            result = [self.names[i] for i in json.loads(line)]
            self.assertEqual(result, self.shape(text), v)
            self.assertEqual(decode(result), (29 * v) >> 5, v)


if __name__ == "__main__":
    unittest.main(verbosity=2)
