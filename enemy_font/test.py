#!/usr/bin/env python3
"""Exercise actual GSUB against the original engine's damage routines."""
import itertools
import os
from pathlib import Path
import random
import re
import struct
import subprocess
import sys
import tempfile
sys.dont_write_bytecode = True
import uharfbuzz as hb
from fontTools.ttLib import TTFont
from build import build
from model import ROOT, SOURCE, EVENTS, constants, step


def run():
    health, chance = constants()
    assert (health, chance) == (20, 200)
    wad = (ROOT / "DOOM1.WAD").read_bytes()
    _, count, offset = struct.unpack_from("<4sII", wad)
    entries = [(name.rstrip(b"\0"), pos, size) for pos, size, name in
               struct.iter_unpack("<II8s", wad[offset:offset + count * 16])]
    index = next(i for i, entry in enumerate(entries) if entry[0] == b"E1M1")
    name, pos, size = entries[index + 1]
    assert name == b"THINGS"
    things = list(struct.iter_unpack("<hhhhh", wad[pos:pos + size]))
    assert (2912, -2816, 90, 3004, 15) in things
    rng = (SOURCE / "m_random.c").read_text().split("rndtable[256] = {", 1)[1].split("}", 1)[0]
    table = list(map(int, re.findall(r"\d+", rng)))
    assert len(table) == 256 and table[1] < chance <= table[3]
    with tempfile.TemporaryDirectory(prefix="enemy-font-") as directory:
        tmp = Path(directory)
        path = tmp / "enemy.ttf"
        build(path)
        names = TTFont(path).getGlyphOrder()
        font = hb.Font(hb.Face(path.read_bytes()))

        def shape(text):
            buf = hb.Buffer()
            buf.add_str("^" + text)
            buf.guess_segment_properties()
            hb.shape(font, buf)
            assert len(buf.glyph_infos) == len(text) + 1
            assert [x.cluster for x in buf.glyph_infos] == list(range(len(text) + 1))
            last = names[buf.glyph_infos[-1].codepoint]
            if last == "seed":
                return health, "living"
            _, h, phase = last.split("_")
            return int(h.replace("m", "-")), phase

        subprocess.run([str(ROOT / "oracle/build"), str(tmp)], check=True)
        flags = ["-w", "-DNORMALUNIX", "-DR_OK=4", "-std=gnu89", "-fcommon",
                 "-fwrapv", "-ffunction-sections", "-fdata-sections",
                 "-I" + str(ROOT / "oracle"), "-I" + str(SOURCE)]
        subprocess.run(["cc", *flags, "-DP_SpawnMobj=EnemyTestSpawn", "-c",
                        str(SOURCE / "p_inter.c"), "-o", str(tmp / "fixture_inter.o")], check=True)
        subprocess.run(["cc", *flags, "-c", str(ROOT / "enemy_font/native.c"),
                        "-o", str(tmp / "fixture.o")], check=True)
        objects = [str(x) for x in tmp.glob("*.o") if x.name not in ("main.o", "p_inter.c.o")]
        exe = tmp / "native"
        subprocess.run(["cc", *objects, "-Wl,-dead_strip", "-lm", "-o", str(exe)], check=True)

        cases = ["".join(s) for n in range(4) for s in itertools.product("aAbBcC.r", repeat=n)]
        rng = random.Random(2026)
        cases += ["".join(rng.choices(list(EVENTS) + [".", "r"], k=rng.randrange(1, 80)))
                  for _ in range(100)]
        for text in cases:
            native = subprocess.run([str(exe), text], check=True, capture_output=True, text=True)
            native_states = [(int(h), phase) for h, phase in
                             (line.split() for line in native.stdout.splitlines())]
            state = (health, "living")
            assert shape("") == state
            for i, event in enumerate(text):
                state = step(state, event)
                assert shape(text[:i+1]) == state == native_states[i], (text, i, state, native_states[i])
        assert shape("Ab") == (5, "pain")
        assert shape("Ar") == (15, "living")
        assert shape("cc") == (-10, "dead")
        assert shape("ccAAA") == (-10, "dead")
        print(f"PASS: {len(cases)} transcripts; every prefix matches original P_DamageMobj")


if __name__ == "__main__":
    run()
