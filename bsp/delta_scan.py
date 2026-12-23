#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Node-selected signed-wrap X/Y deltas with compact carry scans."""
import argparse
import io
import os
from pathlib import Path
import random
import subprocess
import tempfile
import time

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
import uharfbuzz as hb
import check


def build(nodes, indices):
    states = [f"n{i}" for i in indices]
    origin = [f"k{i}b{b}" for i in range(64) for b in (0, 1)]
    names = [".notdef"] + states + origin + ["sx", "sy", "a0", "a1", "z"]
    names += [f"p{a}{b}" for a in range(2) for b in range(2)]
    names += [f"o{s}{carry}" for s in range(2) for carry in range(2)]
    cmap = {name: 0xe000+i for i, name in enumerate(names[1:])}
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap({code: name for name, code in cmap.items()})
    empty = TTGlyphPen(None).glyph()
    fb.setupGlyf({name: empty for name in names})
    fb.setupHorizontalMetrics({name: (500, 0) for name in names})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "BSP compact node deltas", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    fb.setupMaxp()
    constants = {i: [(((-nodes[i][axis]) & 0xffffffff) >> bit) & 1
                     for axis in (0, 1) for bit in range(32)]
                 for i in indices}
    parts, calls, rules = [], [], 0
    for bit in range(64):
        selected = [i for i in indices if constants[i][bit]]
        if not selected:
            continue
        parts.append(f"@F{bit} = [{' '.join(states)} k{bit}b0 k{bit}b1];")
        ruleset = "\n".join(f" sub n{i} k{bit}b0' by k{bit}b1;" for i in selected)
        parts.append(f"lookup K{bit} {{\n lookupflag UseMarkFilteringSet @F{bit};\n"
                     f"{ruleset}\n}} K{bit};")
        calls.append(f"lookup K{bit};")
        rules += len(selected)
    for value in (0, 1):
        parts.append(f"@B{value} = [" +
                     " ".join(f"k{i}b{value}" for i in range(64)) + "];")
    parts.append("@C0 = [sx sy o00 o10];\n@C1 = [o01 o11];")
    parts.append("@CarryFilter = [sx sy p00 p01 p10 p11 o00 o01 o10 o11];")
    parts.append("""lookup Pair {
 sub a0 @B0 z' by p00;
 sub a0 @B1 z' by p01;
 sub a1 @B0 z' by p10;
 sub a1 @B1 z' by p11;
} Pair;
lookup Carry {
 lookupflag UseMarkFilteringSet @CarryFilter;
 sub @C0 p00' by o00;
 sub @C0 p01' by o10;
 sub @C0 p10' by o10;
 sub @C0 p11' by o01;
 sub @C1 p00' by o10;
 sub @C1 p01' by o01;
 sub @C1 p10' by o01;
 sub @C1 p11' by o11;
} Carry;""")
    parts.append("feature liga {\n" + "\n".join(calls + ["lookup Pair;", "lookup Carry;"]) + "\n} liga;")
    parts.append("table GDEF { GlyphClassDef , , [" + " ".join(names[1:]) + "], ; } GDEF;")
    addOpenTypeFeaturesFromString(fb.font, "\n".join(parts))
    stream = io.BytesIO()
    fb.font.save(stream)
    return stream.getvalue(), names, cmap, len(fb.font["GSUB"].table.LookupList.Lookup), rules


def case_input_output(index, node, x, y):
    initial, expected = [f"n{index}"], [f"n{index}"]
    for axis, value in enumerate((x, y)):
        initial.append(("sx", "sy")[axis])
        expected.append(("sx", "sy")[axis])
        operand = (-node[axis]) & 0xffffffff
        carry = 0
        for bit in range(32):
            a, b = ((value & 0xffffffff) >> bit) & 1, (operand >> bit) & 1
            total = a + b + carry
            carry = total >> 1
            lane = axis*32 + bit
            initial.extend((f"a{a}", f"k{lane}b0", "z"))
            expected.extend((f"a{a}", f"k{lane}b{b}", f"o{total & 1}{carry}"))
    return initial, expected


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--coretext", action="store_true")
    args = p.parse_args()
    nodes = check.nodes_from_wad(check.wad_lumps(check.ROOT / "DOOM1.WAD")["NODES"])
    indices = [i for i, n in enumerate(nodes) if n[2] and n[3]]
    data, names, cmap, lookups, rules = build(nodes, indices)
    gid = {n: i for i, n in enumerate(names)}
    font = hb.Font(hb.Face(data))
    rng = random.Random(0xDE17A)
    rows, cases, elapsed = [], 0, 0.0
    edges = [-2147483648, -2147483647, -65536, -1, 0, 1, 65536, 2147483646, 2147483647]
    with tempfile.TemporaryDirectory(prefix="bsp-delta-scan-") as td:
        tmp = Path(td)
        oracle = check.original_library(tmp, nodes)
        for index in indices:
            node = nodes[index]
            points = [(x, y) for x in edges for y in edges[::4]]
            points += [(rng.randrange(-2**31, 2**31), rng.randrange(-2**31, 2**31))
                       for _ in range(16)]
            points += [(node[0] + ox, node[1] + oy)
                       for ox, oy in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1))]
            for x, y in points:
                initial, expected = case_input_output(index, node, x, y)
                text = "".join(chr(cmap[name]) for name in initial)
                buf = hb.Buffer()
                buf.add_str(text)
                buf.guess_segment_properties()
                before = time.perf_counter()
                hb.shape(font, buf, {"liga": True})
                elapsed += time.perf_counter() - before
                actual = [names[g.codepoint] for g in buf.glyph_infos]
                assert actual == expected, (index, x, y)
                # Independently compare the existing Python side computation
                # with the extracted original routine for the same point.
                assert check.side(x, y, node) == oracle.query_side(index, x, y)
                if args.coretext:
                    rows.append(" ".join(map(str, map(ord, text))) + " " +
                                " ".join(str(gid[name]) for name in expected))
                cases += 1
        if args.coretext:
            font_file, samples = tmp / "test.ttf", tmp / "cases.txt"
            font_file.write_bytes(data)
            samples.write_text("\n".join(rows))
            env = os.environ.copy()
            env["CLANG_MODULE_CACHE_PATH"] = str(tmp / "cache")
            subprocess.run(["swift", str(Path(__file__).with_name("carry_coretext.swift")),
                            str(font_file), str(samples), "195"], env=env, check=True)
    print(f"diagonals={len(indices)} glyphs={len(names)} lookups={lookups} "
          f"node-selection rules={rules} font bytes={len(data)}")
    print(f"independent cases={cases}; shaped delta mismatches=0; "
          f"original side cross-check mismatches=0; "
          f"HarfBuzz shape={elapsed/cases*1000:.3f}ms/case")


if __name__ == "__main__":
    main()
