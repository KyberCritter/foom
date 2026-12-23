#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Two real BSP nodes sharing one selector-driven arithmetic circuit."""
import argparse
import io
import os
from pathlib import Path
import subprocess
import tempfile
import time

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
import uharfbuzz as hb
import check
import diagonal_bits as base
import diagonal_generic as generic


def choose(c, selector, inverse, first, second):
    if first == second:
        return bool(first)
    return selector if second else inverse


def add(c, a, b):
    return generic.add(c, a, b)


def shared_product(c, value, first, second, selector, inverse):
    width = 48
    extended = value + [value[-1]] * 16
    result = [False] * width
    k0, k1 = abs(first), abs(second)
    for shift in range(max(k0.bit_length(), k1.bit_length())):
        enabled = choose(c, selector, inverse, (k0 >> shift) & 1, (k1 >> shift) & 1)
        if enabled is False:
            continue
        partial = [False] * shift + [c.both(v, enabled) for v in extended[:width-shift]]
        result = add(c, result, partial)
    if first < 0 and second < 0:
        return c.neg(result)
    if (first < 0) != (second < 0):
        negative = c.neg(result)
        sign = choose(c, selector, inverse, first < 0, second < 0)
        nonsign = c.inv(sign)
        return [c.either(c.both(sign, n), c.both(nonsign, p))
                for p, n in zip(result, negative)]
    return result


def make_circuit(first, second):
    c = base.Circuit()
    xl = [c.input() for _ in range(32)]
    yl = [c.input() for _ in range(32)]
    select = c.input()
    inverse = c.inv(select)
    x = [xl[(3-i//8)*8 + i%8] for i in range(32)]
    y = [yl[(3-i//8)*8 + i%8] for i in range(32)]
    # Node-supplied -origin represented bitwise by selector/selector inverse.
    def delta(axis, offset):
        constants = [choose(c, select, inverse,
                            ((-first[offset]) & 0xffffffff) >> i & 1,
                            ((-second[offset]) & 0xffffffff) >> i & 1)
                     for i in range(32)]
        return add(c, axis, constants)
    dx, dy = delta(x, 0), delta(y, 1)
    left = shared_product(c, dx, first[3] >> 16, second[3] >> 16, select, inverse)[16:48]
    right = shared_product(c, dy, first[2] >> 16, second[2] >> 16, select, inverse)[16:48]
    less = c.less_signed(right, left)
    sign_dx = choose(c, select, inverse, first[2] < 0, second[2] < 0)
    sign_dy = choose(c, select, inverse, first[3] < 0, second[3] < 0)
    shortcut = c.xor(c.xor(dx[31], dy[31]), c.xor(sign_dx, sign_dy))
    shortcut_side = c.xor(dx[31], sign_dy)
    output = c.either(c.both(shortcut, shortcut_side),
                      c.both(c.inv(shortcut), c.inv(less)))
    return c, select, output


def build_font(c, selector, output, nodes, first, second):
    wires = [f"w{i}b{b}" for i in range(c.count) for b in (0, 1)]
    bytes_ = [f"d{i}" for i in range(256)]
    states = [f"n{first}", f"n{second}"]
    for i in (first, second):
        for child in nodes[i][4:]:
            name = f"s{child & 0x7fff}" if child & 0x8000 else f"n{child}"
            if name not in states:
                states.append(name)
    names = wires + bytes_ + states
    assert len(names) <= 0x1900
    glyphs = [".notdef"] + names
    cmap = {name: 0xe000 + i for i, name in enumerate(names)}
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(glyphs)
    fb.setupCharacterMap({cp: name for name, cp in cmap.items()})
    empty = TTGlyphPen(None).glyph()
    fb.setupGlyf({name: empty for name in glyphs})
    fb.setupHorizontalMetrics({name: (500, 0) for name in glyphs})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "BSP shared circuit stages", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    fb.setupMaxp()
    parts = [f"@Bytes = [{' '.join(bytes_)}];",
             f"@ConvertFilter = [n{first} {' '.join(bytes_)}];"]
    feature = []
    # Coordinate byte glyph survives each multiple substitution; its 8
    # low-to-high bit marks are inserted after it.
    for i in range(8):
        replacements = []
        for v in range(256):
            bitnames = " ".join(f"w{8*i+j}b{(v >> j) & 1}" for j in range(8))
            replacements.append(f" sub d{v} by d{v} {bitnames};")
        parts.append(f"lookup Expand{i} {{\n" + "\n".join(replacements) + f"\n}} Expand{i};")
        prefix = " ".join(["@Bytes"] * i)
        parts.append(f"lookup Convert{i} {{\n lookupflag UseMarkFilteringSet @ConvertFilter;\n"
                     f" sub n{first} {prefix} @Bytes' lookup Expand{i};\n}} Convert{i};")
        feature.append(f"lookup Convert{i};")

    # A single-substitution lookup per output wire is shared by both stages.
    for i, (_, _, _, out) in enumerate(c.gates):
        parts.append(f"lookup Set{i} {{ sub w{out}b0 by w{out}b1; }} Set{i};")
    for i, (op, a, b, out) in enumerate(c.gates):
        operands = [a] if b is None else sorted([a, b])
        members = operands + [out]
        parts.append(f"@M{i} = [" + " ".join(f"w{w}b{v}" for w in members for v in (0, 1)) + "];")

    def wrappers(label):
        calls = []
        for i, (op, a, b, out) in enumerate(c.gates):
            operands = [a] if b is None else sorted([a, b])
            patterns = [(0,)] if op == "not" else ([(1, 1)] if op == "and" else
                       [(0, 1), (1, 0), (1, 1)] if op == "or" else [(0, 1), (1, 0)])
            lines = []
            for pattern in patterns:
                ctx = " ".join(f"w{w}b{v}" for w, v in zip(operands, pattern))
                lines.append(f" sub {ctx} w{out}b0' lookup Set{i};")
            parts.append(f"lookup {label}{i} {{\n lookupflag UseMarkFilteringSet @M{i};\n" +
                         "\n".join(lines) + f"\n}} {label}{i};")
            calls.append(f"lookup {label}{i};")
        return calls

    def route(index, label):
        def dest(child):
            return f"s{child & 0x7fff}" if child & 0x8000 else f"n{child}"
        parts.append(f"@Route{label} = [n{index} w{output}b0 w{output}b1];")
        parts.append(f"lookup Route{label} {{\n lookupflag UseMarkFilteringSet @Route{label};\n"
                     f" sub n{index}' w{output}b0 by {dest(nodes[index][4])};\n"
                     f" sub n{index}' w{output}b1 by {dest(nodes[index][5])};\n"
                     f"}} Route{label};")
        return f"lookup Route{label};"

    feature.extend(wrappers("A"))
    feature.append(route(first, "A"))
    # Inputs 0..63 are preserved; clear all other wires, select node 33's
    # constants only when its state is present, then run the shared gates.
    reset = "\n".join(f" sub w{i}b1 by w{i}b0;" for i in range(64, c.count))
    parts.append(f"lookup Reset {{\n{reset}\n}} Reset;")
    feature.append("lookup Reset;")
    parts.append(f"@SelectFilter = [n{second} w{selector}b0 w{selector}b1];")
    parts.append(f"lookup SelectSecond {{\n lookupflag UseMarkFilteringSet @SelectFilter;\n"
                 f" sub n{second} w{selector}b0' by w{selector}b1;\n}} SelectSecond;")
    feature.append("lookup SelectSecond;")
    feature.extend(wrappers("B"))
    feature.append(route(second, "B"))
    parts.append("feature liga {\n" + "\n".join(feature) + "\n} liga;")
    parts.append("table GDEF { GlyphClassDef , , [" + " ".join(names) + "], ; } GDEF;")
    addOpenTypeFeaturesFromString(fb.font, "\n".join(parts))
    stream = io.BytesIO()
    fb.font.save(stream)
    return stream.getvalue(), glyphs, cmap, len(fb.font["GSUB"].table.LookupList.Lookup)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", action="store_true")
    parser.add_argument("--coretext", action="store_true")
    args = parser.parse_args()
    nodes = check.nodes_from_wad(check.wad_lumps(check.ROOT / "DOOM1.WAD")["NODES"])
    first, second = 34, 33
    assert second in nodes[first][4:]
    c, selector, output = make_circuit(nodes[first], nodes[second])
    print(f"shared circuit nodes={first},{second}; wires={c.count}; gates={len(c.gates)}", flush=True)
    if args.count:
        return
    start = time.perf_counter()
    data, glyphs, cmap, lookups = build_font(c, selector, output, nodes, first, second)
    print(f"built glyphs={len(glyphs)} lookups={lookups} font bytes={len(data)} "
          f"build={time.perf_counter()-start:.2f}s", flush=True)
    font = hb.Font(hb.Face(data))
    gids = {name: i for i, name in enumerate(glyphs)}
    points = sorted(set(generic.points(nodes[first])) | set(generic.points(nodes[second])))
    with tempfile.TemporaryDirectory(prefix="doom-bsp-shared-") as td:
        tmp = Path(td)
        oracle = check.original_library(tmp, nodes)
        rows, visits, elapsed = [], 0, 0.0
        first_sides, second_sides = [0, 0], [0, 0]
        for x, y in points:
            bs = list((x & 0xffffffff).to_bytes(4, "big")) + list((y & 0xffffffff).to_bytes(4, "big"))
            names = [f"n{first}"] + [f"d{b}" for b in bs] + [f"w{i}b0" for i in range(64, c.count)]
            text = "".join(chr(cmap[name]) for name in names)
            first_side = oracle.query_side(first, x, y)
            first_sides[first_side] += 1
            state = nodes[first][4 + first_side]
            if state == second:
                visits += 1
                second_side = oracle.query_side(second, x, y)
                second_sides[second_side] += 1
                state = nodes[second][4 + second_side]
            expected_name = f"s{state & 0x7fff}" if state & 0x8000 else f"n{state}"
            expected = gids[expected_name]
            buf = hb.Buffer()
            buf.add_str(text)
            buf.guess_segment_properties()
            before = time.perf_counter()
            hb.shape(font, buf, {"liga": True})
            elapsed += time.perf_counter() - before
            actual = [g.codepoint for g in buf.glyph_infos]
            assert len(actual) == c.count + 9, (len(actual), c.count + 9)
            assert actual[0] == expected, (x, y, glyphs[actual[0]], expected_name)
            assert [actual[1 + 9*i] for i in range(8)] == [gids[f"d{v}"] for v in bs]
            expected_lanes = [gids[f"w{8*i+j}b{(byte >> j) & 1}"]
                              for i, byte in enumerate(bs) for j in range(8)]
            assert [actual[2 + 9*i+j] for i in range(8) for j in range(8)] == expected_lanes
            if args.coretext:
                rows.append(" ".join(map(str, map(ord, text))) + " " +
                            " ".join(map(str, [expected] + [gids[f"d{v}"] for v in bs] + expected_lanes)) +
                            f" {len(actual)}")
        assert all(first_sides) and all(second_sides), (first_sides, second_sides)
        if args.coretext:
            fp, samples = tmp / "font.ttf", tmp / "cases.txt"
            fp.write_bytes(data)
            samples.write_text("\n".join(rows))
            env = os.environ.copy()
            env["CLANG_MODULE_CACHE_PATH"] = str(tmp / "cache")
            subprocess.run(["swift", str(Path(__file__).with_name("shared_coretext.swift")),
                            str(fp), str(samples)], check=True, env=env)
    print(f"cases={len(points)} second-node visits={visits}; HarfBuzz mismatches=0; "
          f"shape={elapsed/len(points)*1000:.3f}ms/case")
    print(f"first sides={first_sides}; second sides when visited={second_sides}")


if __name__ == "__main__":
    main()
