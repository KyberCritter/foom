#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Compact 48-bit carry scan in a standard GSUB font."""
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


def tree_census(nodes):
    maximum = max_diagonal = leaves = 0
    def walk(index, depth, diagonals):
        nonlocal maximum, max_diagonal, leaves
        if index & 0x8000:
            maximum = max(maximum, depth)
            max_diagonal = max(max_diagonal, diagonals)
            leaves += 1
            return
        node = nodes[index]
        diagonal = bool(node[2] and node[3])
        for child in node[4:]:
            walk(child, depth + 1, diagonals + diagonal)
    walk(len(nodes)-1, 0, 0)
    return leaves, maximum, max_diagonal


def make_font(rounds):
    names = [".notdef", "start", "a0", "a1", "b0", "b1", "z"]
    names += [f"p{a}{b}" for a in range(2) for b in range(2)]
    names += [f"o{s}{carry}" for s in range(2) for carry in range(2)]
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(names)
    cmap = {name: 0xe000+i for i, name in enumerate(names[1:])}
    fb.setupCharacterMap({cp: name for name, cp in cmap.items()})
    empty = TTGlyphPen(None).glyph()
    fb.setupGlyf({name: empty for name in names})
    fb.setupHorizontalMetrics({name: (500, 0) for name in names})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "BSP carry scan test", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    fb.setupMaxp()
    # A/B remain marks and are skipped only during the carry scan; the
    # pending/result cell glyphs are non-marks. LSB cell follows start.
    source = """
@C0 = [start o00 o10];
@C1 = [o01 o11];
@A = [a0 a1];
@B = [b0 b1];
@S0 = [o00 o01];
@S1 = [o10 o11];
"""
    feature = []
    for r in range(rounds):
        lines = []
        for previous in range(2):
            for operand in range(2):
                # First round reads A; later rounds read the previous sum in
                # the result cell. All other operand marks are preserved.
                first = f"a{previous}" if r == 0 else "@A"
                bfields = [f"b{operand}" if i == r else "@B" for i in range(rounds)]
                target = "z" if r == 0 else f"@S{previous}"
                lines.append(f" sub {first} {' '.join(bfields)} {target}' by p{previous}{operand};")
        source += f"lookup Pair{r} {{\n" + "\n".join(lines) + f"\n}} Pair{r};\n"
        source += f"""
lookup Carry{r} {{
 lookupflag IgnoreMarks;
 sub @C0 p00' by o00;
 sub @C0 p01' by o10;
 sub @C0 p10' by o10;
 sub @C0 p11' by o01;
 sub @C1 p00' by o10;
 sub @C1 p01' by o01;
 sub @C1 p10' by o01;
 sub @C1 p11' by o11;
}} Carry{r};
"""
        feature.extend((f"lookup Pair{r};", f"lookup Carry{r};"))
    source += "feature liga { " + " ".join(feature) + """ } liga;
table GDEF { GlyphClassDef , , [a0 a1 b0 b1], ; } GDEF;
"""
    addOpenTypeFeaturesFromString(fb.font, source)
    out = io.BytesIO()
    fb.font.save(out)
    return out.getvalue(), names, cmap, len(fb.font["GSUB"].table.LookupList.Lookup)


def input_output(a, bs, width):
    ins, outs, carry = ["start"], ["start"], 0
    mask = (1 << width) - 1
    before = (a + sum(bs[:-1])) & mask
    for i in range(width):
        ai, bi = (before >> i) & 1, (bs[-1] >> i) & 1
        total = ai + bi + carry
        carry = total >> 1
        payload = [f"a{(a >> i) & 1}"] + [f"b{(b >> i) & 1}" for b in bs]
        ins.extend(payload + ["z"])
        outs.extend(payload + [f"o{total & 1}{carry}"])
    return ins, outs, carry


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--coretext", action="store_true")
    p.add_argument("--bits", type=int, default=48)
    p.add_argument("--rounds", type=int, default=1)
    args = p.parse_args()
    assert 1 <= args.bits <= 256
    assert 1 <= args.rounds <= 32
    nodes = check.nodes_from_wad(check.wad_lumps(check.ROOT / "DOOM1.WAD")["NODES"])
    leaves, depth, diagonals = tree_census(nodes)
    print(f"E1M1 paths={leaves}; max nodes={depth}; max diagonals={diagonals}", flush=True)
    data, names, cmap, lookups = make_font(args.rounds)
    gids = {name: i for i, name in enumerate(names)}
    font = hb.Font(hb.Face(data))
    mask = (1 << args.bits) - 1
    edge = [0, 1, 2, mask, mask-1, 1 << (args.bits-1)]
    pairs = {(a & mask, b & mask) for a in edge for b in edge}
    for i in range(args.bits):
        pairs.add(((1 << i)-1, 1))
        pairs.add((1 << i, 1 << i))
    rng = random.Random(0xCA771)
    pairs.update((rng.getrandbits(args.bits), rng.getrandbits(args.bits)) for _ in range(1000))
    pairs = sorted(pairs)
    rng = random.Random(0x5CA11)
    rows, elapsed = [], 0.0
    for a, b in pairs:
        bs = [b] + [rng.getrandbits(args.bits) for _ in range(args.rounds - 1)]
        ins, expected, carry = input_output(a, bs, args.bits)
        text = "".join(chr(cmap[n]) for n in ins)
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        start = time.perf_counter()
        hb.shape(font, buf, {"liga": True})
        elapsed += time.perf_counter() - start
        actual = [names[g.codepoint] for g in buf.glyph_infos]
        assert actual == expected, (a, b, actual[:20], expected[:20])
        stride = args.rounds + 2
        value = sum(int(actual[stride*i+stride][1]) << i for i in range(args.bits))
        before = (a + sum(bs[:-1])) & mask
        assert value == ((a+sum(bs)) & mask) and carry == ((before+bs[-1]) >> args.bits)
        if args.coretext:
            rows.append(" ".join(map(str, map(ord, text))) + " " +
                        " ".join(str(gids[n]) for n in expected))
    if args.coretext:
        with tempfile.TemporaryDirectory(prefix="bsp-carry-scan-") as td:
            tmp = Path(td)
            font_file, samples = tmp / "test.ttf", tmp / "cases.txt"
            font_file.write_bytes(data)
            samples.write_text("\n".join(rows))
            env = os.environ.copy()
            env["CLANG_MODULE_CACHE_PATH"] = str(tmp / "cache")
            subprocess.run(["swift", str(Path(__file__).with_name("carry_coretext.swift")),
                            str(font_file), str(samples), str(1+(args.rounds+2)*args.bits)],
                           env=env, check=True)
    print(f"bits={args.bits} rounds={args.rounds} glyphs={len(names)} lookups={lookups} bytes={len(data)} "
          f"cases={len(pairs)} HarfBuzz mismatches=0 "
          f"shape={elapsed/len(pairs)*1000:.3f}ms/case")


if __name__ == "__main__":
    main()
