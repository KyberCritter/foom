#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Exact 32-bit axis partition comparisons using four byte glyphs per axis."""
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
import dynamic


def byte_values(number):
    return list((number & 0xffffffff).to_bytes(4, "big"))


def build_font(nodes, indices, route):
    # n{i}_{k} means equal so far after k bytes; leaf b0/b1 is the side.
    states = [f"n{i}_{k}" for i in indices for k in range(4)]
    byte_names = [f"d{i}" for i in range(256)]
    diagonal = [i for i, n in enumerate(nodes) if n[2] and n[3]]
    leaves = sorted({c & 0x7fff for n in nodes for c in n[4:] if c & 0x8000})
    route_states = [f"n{i}_0" for i in diagonal] + [f"s{i}" for i in leaves] if route else []
    glyphs = [".notdef"] + states + route_states + byte_names + ["b0", "b1"]
    inputs = [f"n{i}_0" for i in indices] + byte_names
    assert len(inputs) <= 0x1900
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(glyphs)
    fb.setupCharacterMap({0xe000 + i: name for i, name in enumerate(inputs)})
    empty = TTGlyphPen(None).glyph()
    fb.setupGlyf({name: empty for name in glyphs})
    fb.setupHorizontalMetrics({name: (500, 0) for name in glyphs})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "BSP exact axis byte comparison", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    fb.setupMaxp()
    classes = {}

    def glyph_class(values):
        key = tuple(values)
        if key not in classes:
            classes[key] = f"C{len(classes)}"
        return "@" + classes[key]

    wildcard = glyph_class(range(256))
    lookups = []
    rules = 0
    node_order = [i for i in dynamic.order_nodes(nodes) if i in set(indices)]
    stages = [(k, [i]) for i in node_order for k in range(4)] if route else [
        (k, indices) for k in range(4)]
    for lookup_number, (k, stage_nodes) in enumerate(stages):
        lines = []
        for i in stage_nodes:
            x, y, dx, dy = nodes[i][:4]
            vertical = dx == 0
            constant = x if vertical else y
            threshold = byte_values(constant)[k]
            # Flipping the sign bit puts the signed high byte in numeric order.
            key = lambda b: b ^ 128 if k == 0 else b
            less = [b for b in range(256) if key(b) < key(threshold)]
            greater = [b for b in range(256) if key(b) > key(threshold)]
            # R_PointOnSide uses <= for the first branch.
            le_side = int(dy > 0) if vertical else int(dx < 0)
            gt_side = int(dy < 0) if vertical else int(dx > 0)
            def target_for(side):
                if not route:
                    return f"b{side}"
                child = nodes[i][4 + side]
                return f"s{child & 0x7fff}" if child & 0x8000 else f"n{child}_0"
            preceding = k + (0 if vertical else 4)
            prefix = " ".join([wildcard] * preceding)
            prefix = prefix + " " if prefix else ""
            for values, target in ((less, target_for(le_side)),
                                   ([threshold], f"n{i}_{k+1}" if k < 3 else target_for(le_side)),
                                   (greater, target_for(gt_side))):
                if values:
                    lines.append(f"  rsub n{i}_{k}' {prefix}{glyph_class(values)} by {target};")
        rules += len(lines)
        lookups.append(f"lookup P{lookup_number} {{\n" + "\n".join(lines) +
                       f"\n}} P{lookup_number};")
    definitions = "\n".join(f"@{name} = [{' '.join(f'd{v}' for v in values)}];"
                            for values, name in classes.items())
    feature = "\n".join(f"lookup P{k};" for k in range(len(stages)))
    addOpenTypeFeaturesFromString(fb.font, definitions + "\n" + "\n".join(lookups) +
                                 "\nfeature liga {\n" + feature + "\n} liga;")
    out = io.BytesIO()
    fb.font.save(out)
    lookup_count = len(fb.font["GSUB"].table.LookupList.Lookup)
    return out.getvalue(), glyphs, rules, len(classes), lookup_count


def cases(nodes, indices):
    """Per-node exact ties, neighbouring quanta, signed edges and byte carries."""
    extremes = (-2147483648, -2147483647, -16777217, -16777216,
                -65537, -65536, -257, -256, -1, 0, 1, 255, 256,
                65535, 65536, 16777215, 16777216, 2147483646, 2147483647)
    for i in indices:
        x, y, dx, _ = nodes[i][:4]
        constant = x if dx == 0 else y
        rng = random.Random(0xB5F000 + i)
        random_values = tuple(rng.randrange(-2147483648, 2147483648) for _ in range(32))
        values = sorted(set(extremes + random_values +
                            (constant - 1, constant, constant + 1)))
        for j, value in enumerate(values):
            if -2147483648 <= value <= 2147483647:
                # Make the irrelevant axis vary too, including extreme values.
                other = extremes[(j * 7 + i) % len(extremes)]
                yield (i, value, other) if dx == 0 else (i, other, value)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--coretext", action="store_true")
    parser.add_argument("--route", action="store_true",
                        help="follow axis nodes until a diagonal or subsector")
    args = parser.parse_args()
    nodes = check.nodes_from_wad(check.wad_lumps(check.ROOT / "DOOM1.WAD")["NODES"])
    indices = [i for i, n in enumerate(nodes) if n[2] == 0 or n[3] == 0]
    vertical = sum(nodes[i][2] == 0 for i in indices)
    assert all((nodes[i][2] == 0) != (nodes[i][3] == 0) for i in indices)
    started = time.perf_counter()
    font_data, glyphs, rules, classes, lookups = build_font(nodes, indices, args.route)
    build_seconds = time.perf_counter() - started
    font = hb.Font(hb.Face(font_data))
    gid = {name: i for i, name in enumerate(glyphs)}
    point_count = 0
    rows = []
    shape_seconds = 0.0
    outcomes = set()
    total_visited = 0
    with tempfile.TemporaryDirectory(prefix="doom-bsp-axis-") as td:
        tmp = Path(td)
        original = check.original_library(tmp, nodes)
        for index, x, y in cases(nodes, indices):
            bs = byte_values(x) + byte_values(y)
            scalars = [0xe000 + indices.index(index)] + [0xe000 + len(indices) + b for b in bs]
            state = index
            visited = 0
            while True:
                visited += 1
                branch = original.query_side(state, x, y)
                if not args.route:
                    result = f"b{branch}"
                    break
                state = nodes[state][4 + branch]
                if state & 0x8000:
                    result = f"s{state & 0x7fff}"
                    break
                if nodes[state][2] and nodes[state][3]:
                    result = f"n{state}_0"
                    break
            total_visited += visited
            outcomes.add(result)
            expected = [gid[result]] + [gid[f"d{b}"] for b in bs]
            buf = hb.Buffer()
            buf.add_str("".join(chr(s) for s in scalars))
            buf.guess_segment_properties()
            start = time.perf_counter()
            hb.shape(font, buf, {"liga": True})
            shape_seconds += time.perf_counter() - start
            actual = [g.codepoint for g in buf.glyph_infos]
            assert actual == expected, (index, x, y, actual, expected)
            if args.coretext:
                rows.append(" ".join(map(str, scalars + expected)))
            point_count += 1
        if args.coretext:
            font_file, samples = tmp / "test.ttf", tmp / "samples.txt"
            font_file.write_bytes(font_data)
            samples.write_text("\n".join(rows))
            env = os.environ.copy()
            env["CLANG_MODULE_CACHE_PATH"] = str(tmp / "module-cache")
            subprocess.run(["swift", str(Path(__file__).with_name("axis_coretext.swift")),
                            str(font_file), str(samples)], check=True, env=env)
    print(f"axis nodes={len(indices)} (vertical={vertical}, horizontal={len(indices)-vertical}); "
          f"diagonals excluded={len(nodes)-len(indices)}")
    print(f"glyphs={len(glyphs)}; byte glyphs=256; lookups={lookups}; rules={rules}; "
          f"classes={classes}; font bytes={len(font_data)}")
    print(f"HarfBuzz independent cases={point_count}; original DOOM mismatches=0")
    if args.route:
        print(f"axis states visited={total_visited}; distinct diagonal/leaf outcomes={len(outcomes)}")
    print(f"font build={build_seconds:.3f}s; HarfBuzz shape calls total={shape_seconds:.3f}s "
          f"({shape_seconds/point_count*1e6:.1f} us/case; excludes setup/oracle)")


if __name__ == "__main__":
    main()
