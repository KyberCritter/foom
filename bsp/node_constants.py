#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""GSUB selector expands an E1M1 diagonal state to origin/direction bits."""
import argparse
import io
import os
from pathlib import Path
import subprocess
import tempfile

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
import uharfbuzz as hb
import check


def bit_vector(node):
    x, y, dx, dy = node[:4]
    fields = [(x, 32), (y, 32), (dx >> 16, 16), (dy >> 16, 16)]
    return [(v >> i) & 1 for v, width in fields for i in range(width)]


def build(nodes, indices):
    state = [f"n{i}" for i in indices]
    lane = [f"k{i}b{b}" for i in range(96) for b in (0, 1)]
    glyphs = [".notdef"] + state + lane
    cmap = {n: 0xe000+i for i, n in enumerate(glyphs[1:])}
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(glyphs)
    fb.setupCharacterMap({v: k for k, v in cmap.items()})
    empty = TTGlyphPen(None).glyph()
    fb.setupGlyf({name: empty for name in glyphs})
    fb.setupHorizontalMetrics({name: (500, 0) for name in glyphs})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "BSP node constants", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    fb.setupMaxp()
    constants = {i: bit_vector(nodes[i]) for i in indices}
    parts, features, count = [], [], 0
    for bit in range(96):
        relevant = [i for i in indices if constants[i][bit]]
        if not relevant:
            continue
        # Other marks are ignored so node and this particular lane can be
        # adjacent for matching without duplicating the node glyph.
        parts.append(f"@F{bit} = [{' '.join(state)} k{bit}b0 k{bit}b1];")
        rules = "\n".join(f" sub n{i} k{bit}b0' by k{bit}b1;" for i in relevant)
        parts.append(f"lookup K{bit} {{\n lookupflag UseMarkFilteringSet @F{bit};\n{rules}\n}} K{bit};")
        features.append(f"lookup K{bit};")
        count += len(relevant)
    parts.append("feature liga {\n" + "\n".join(features) + "\n} liga;")
    parts.append("table GDEF { GlyphClassDef , , [" + " ".join(state + lane) + "], ; } GDEF;")
    addOpenTypeFeaturesFromString(fb.font, "\n".join(parts))
    out = io.BytesIO()
    fb.font.save(out)
    return out.getvalue(), glyphs, cmap, len(fb.font["GSUB"].table.LookupList.Lookup), count


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--coretext", action="store_true")
    args = p.parse_args()
    nodes = check.nodes_from_wad(check.wad_lumps(check.ROOT / "DOOM1.WAD")["NODES"])
    indices = [i for i, node in enumerate(nodes) if node[2] and node[3]]
    data, glyphs, cmap, lookups, rules = build(nodes, indices)
    gid = {n: i for i, n in enumerate(glyphs)}
    font = hb.Font(hb.Face(data))
    rows = []
    for i in indices:
        initial = [f"n{i}"] + [f"k{bit}b0" for bit in range(96)]
        expected = [f"n{i}"] + [f"k{bit}b{v}" for bit, v in enumerate(bit_vector(nodes[i]))]
        text = "".join(chr(cmap[name]) for name in initial)
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(font, buf, {"liga": True})
        actual = [glyphs[g.codepoint] for g in buf.glyph_infos]
        assert actual == expected, i
        if args.coretext:
            rows.append(" ".join(map(str, map(ord, text))) + " " +
                        " ".join(str(gid[name]) for name in expected))
    if args.coretext:
        with tempfile.TemporaryDirectory(prefix="bsp-constants-") as td:
            tmp = Path(td)
            font_file, samples = tmp / "test.ttf", tmp / "cases.txt"
            font_file.write_bytes(data)
            samples.write_text("\n".join(rows))
            env = os.environ.copy()
            env["CLANG_MODULE_CACHE_PATH"] = str(tmp / "cache")
            subprocess.run(["swift", str(Path(__file__).with_name("carry_coretext.swift")),
                            str(font_file), str(samples), "97"], env=env, check=True)
    print(f"diagonals={len(indices)} constant bits=96 glyphs={len(glyphs)} "
          f"lookups={lookups} rules={rules} bytes={len(data)}")
    print(f"HarfBuzz independently shaped states={len(indices)}; mismatches=0")


if __name__ == "__main__":
    main()
