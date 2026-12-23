#!/usr/bin/env python3
"""Check every lane tick in HarfBuzz and (on macOS) CoreText."""
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont
from build import ROOT, build, door


def run():
    with tempfile.TemporaryDirectory(prefix="world-font-") as tmp:
        path = Path(tmp) / "world.ttf"
        p, ds, machine = build(path)
        ids = {s: i for i, s in enumerate(ds)}
        font = TTFont(path)
        order = font.getGlyphOrder()
        face = hb.Face(path.read_bytes())
        hbfont = hb.Font(face)

        def shape(text):
            b = hb.Buffer()
            b.add_str(text)
            b.direction, b.script, b.language = "ltr", "Latn", "en"
            hb.shape(hbfont, b, {"calt": True})
            return [x.codepoint for x in b.glyph_infos], [x.cluster for x in b.glyph_infos]

        def expected(commands):
            d = door.start(p)
            w = machine.initial_state
            out = [f"d{ids[d]}", f"w_{w}"]
            shots = 0
            for c in commands:
                d = door.step(p, d, "u" if c == "u" else ".")
                w, shot = machine.transition(w, "f" if c == "f" else ".")
                shots += shot
                out.extend((f"d{ids[d]}", f"w_{w}"))
            assert shots <= machine.max_shots
            return out

        rng = random.Random(20261223)
        cases = ["", "u", "f", ".", "uu", "u.u", "u" + "." * 230,
                 "u" + "f" * 230, "f" * 40, "." * 15 + "f" * 40,
                 "u" + "." * 10 + "u" + "f" * 60,
                 "u" + "f" * 187 + "u" + "." * 60,
                 "f" * 28 + "u" + "f" * 12]
        cases += ["".join(rng.choice("uf.") for _ in range(rng.randrange(1, 250)))
                  for _ in range(60)]
        for text in cases:
            gids, clusters = shape("^" + text)
            assert [order[g] for g in gids] == expected(text), text
            assert clusters == [i for i in range(len(text) + 1) for _ in range(2)]
        # Test no coupling and prefix causality through shaped output.
        a = "u" + ".f" * 45 + "u" + "f." * 30
        for end in range(len(a) + 1):
            assert shape("^" + a[:end])[0] == shape("^" + a)[0][:2*(end+1)]
        for a, b, lane in [
            ("u" + "f" * 80, "u" + "." * 80, 0),
            ("f" * 15 + "u" * 60, "f" * 15 + "." * 60, 1),
        ]:
            assert shape("^" + a)[0][lane::2] == shape("^" + b)[0][lane::2]
        print(f"PASS HarfBuzz: {len(cases)} mixed sequences, every lane tick and cluster; prefix and independence")
        if sys.platform == "darwin":
            # Existing direct CoreText probe, not an editor or a wrapper shaper.
            swift = ROOT / "door_font" / "coretext.swift"
            proc = subprocess.run(["swift", str(swift), str(path),
                                   *["^" + t for t in cases]],
                                  text=True, capture_output=True, check=True, timeout=120)
            lines = proc.stdout.splitlines()
            assert len(lines) == len(cases), proc.stdout
            for text, line in zip(cases, lines):
                assert json.loads(line) == shape("^" + text)[0], text
            print(f"PASS CoreText: {len(cases)} mixed glyph sequences match HarfBuzz")
        else:
            print("SKIP CoreText: macOS required")


if __name__ == "__main__":
    run()
