#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Bounded, separate-axis, root-to-leaf GSUB BSP traversal experiment."""
from collections import defaultdict, deque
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


def order_nodes(nodes):
    """Topologically order reachable node states, parents before children."""
    root = len(nodes) - 1
    reachable, todo = set(), [root]
    while todo:
        n = todo.pop()
        if n in reachable:
            continue
        reachable.add(n)
        todo.extend(c for c in nodes[n][4:] if not c & 0x8000)
    indegree = {n: 0 for n in reachable}
    for n in reachable:
        for c in nodes[n][4:]:
            if c in indegree:
                indegree[c] += 1
    queue = deque(sorted(n for n, degree in indegree.items() if degree == 0))
    order = []
    while queue:
        n = queue.popleft()
        order.append(n)
        for c in nodes[n][4:]:
            if c in indegree:
                indegree[c] -= 1
                if indegree[c] == 0:
                    queue.append(c)
    assert len(order) == len(reachable) and order[0] == root
    return order


def axes_and_boundaries(nodes):
    """A grid plus 1-quantum neighbourhoods of several real partitions."""
    origins_x = [n[0] // check.UNIT for n in nodes]
    origins_y = [n[1] // check.UNIT for n in nodes]
    xs = {x * check.UNIT for x in
          range((min(origins_x) // 256) * 256, max(origins_x) + 256, 256)}
    ys = {y * check.UNIT for y in
          range((min(origins_y) // 256) * 256, max(origins_y) + 256, 256)}
    categories = {"vertical": [], "horizontal": [], "diagonal": []}

    def visits(target, x, y):
        n = len(nodes) - 1
        while not n & 0x8000:
            if n == target:
                return True
            node = nodes[n]
            n = node[4 + check.side(x, y, node)]
        return False

    for i, node in enumerate(nodes):
        x, y, dx, dy = node[:4]
        category = "vertical" if not dx else "horizontal" if not dy else "diagonal"
        neighbours = [(x + ox, y + oy) for ox, oy in
                      ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1))]
        visited_sides = {check.side(a, b, node) for a, b in neighbours
                         if visits(i, a, b)}
        if len(categories[category]) < 3 and visited_sides == {0, 1}:
            categories[category].append(i)
    boundary = []
    for category, indices in categories.items():
        assert len(indices) == 3
        for i in indices:
            x, y = nodes[i][:2]
            for ox, oy in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)):
                xs.add(x + ox)
                ys.add(y + oy)
                boundary.append((category, i, x + ox, y + oy))
    return sorted(xs), sorted(ys), boundary


def make_font(nodes, order, xs, ys):
    leaves = sorted({c & 0x7fff for n in order for c in nodes[n][4:]
                     if c & 0x8000})
    node_names = [f"n{n}" for n in order]
    x_names = [f"x{i}" for i in range(len(xs))]
    y_names = [f"y{i}" for i in range(len(ys))]
    leaf_names = [f"s{i}" for i in leaves]
    glyph_order = [".notdef"] + node_names + x_names + y_names + leaf_names
    # Only the root and coordinate symbols need Unicode characters.
    inputs = [f"n{order[0]}"] + x_names + y_names
    assert len(inputs) <= 0x1900
    cmap = {0xE000 + i: name for i, name in enumerate(inputs)}
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap(cmap)
    empty = TTGlyphPen(None).glyph()
    fb.setupGlyf({name: empty for name in glyph_order})
    fb.setupHorizontalMetrics({name: (500, 0) for name in glyph_order})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "BSP traversal experiment", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    fb.setupMaxp()

    # Intern glyph classes; group X values with identical Y-side predicates.
    classes = {}

    def glyph_class(names):
        key = tuple(names)
        if key not in classes:
            classes[key] = f"C{len(classes)}"
        return "@" + classes[key]

    lookups = []
    rule_count = 0
    for n in order:
        node = nodes[n]
        groups = defaultdict(list)
        for xi, x in enumerate(xs):
            y0 = tuple(yi for yi, y in enumerate(ys) if check.side(x, y, node) == 0)
            groups[y0].append(x_names[xi])
        rules = []
        for y0, group_x in groups.items():
            xclass = glyph_class(group_x)
            y0set = set(y0)
            for side, indices in ((0, y0), (1, tuple(i for i in range(len(ys))
                                                      if i not in y0set))):
                if not indices:
                    continue
                yclass = glyph_class([y_names[i] for i in indices])
                child = node[4 + side]
                target = f"s{child & 0x7fff}" if child & 0x8000 else f"n{child}"
                rules.append(f"  rsub n{n}' {xclass} {yclass} by {target};")
        rule_count += len(rules)
        lookups.append(f"lookup L{n} {{\n" + "\n".join(rules) + f"\n}} L{n};")
    definitions = "\n".join(f"@{name} = [{' '.join(members)}];"
                            for members, name in classes.items())
    feature = "\n".join(f"lookup L{n};" for n in order)
    source = definitions + "\n" + "\n".join(lookups) + "\nfeature liga {\n" + feature + "\n} liga;"
    addOpenTypeFeaturesFromString(fb.font, source)
    out = io.BytesIO()
    fb.font.save(out)
    return out.getvalue(), glyph_order, rule_count, len(classes), len(fb.font["GSUB"].table.LookupList.Lookup)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--coretext", action="store_true",
                        help="also test the generated font through macOS CoreText")
    args = parser.parse_args()
    nodes = check.nodes_from_wad(check.wad_lumps(check.ROOT / "DOOM1.WAD")["NODES"])
    order = order_nodes(nodes)
    xs, ys, boundary = axes_and_boundaries(nodes)
    font_data, glyphs, rules, classes, lookups = make_font(nodes, order, xs, ys)
    font = hb.Font(hb.Face(font_data))
    xpua = {x: chr(0xE001 + i) for i, x in enumerate(xs)}
    ypua = {y: chr(0xE001 + len(xs) + i) for i, y in enumerate(ys)}
    with tempfile.TemporaryDirectory(prefix="doom-bsp-dynamic-") as tmp:
        tmp = Path(tmp)
        original = check.original_library(tmp, nodes)
        mismatches = []
        rows = []
        gid = {name: i for i, name in enumerate(glyphs)}
        for xi, x in enumerate(xs):
            for yi, y in enumerate(ys):
                buf = hb.Buffer()
                buf.add_str(chr(0xE000) + xpua[x] + ypua[y])
                buf.guess_segment_properties()
                hb.shape(font, buf, {"liga": True})
                actual = [glyphs[g.codepoint] for g in buf.glyph_infos]
                expected = [f"s{original.query(x, y)}",
                            f"x{xi}", f"y{yi}"]
                if actual != expected:
                    mismatches.append((x, y, actual, expected))
                if args.coretext:
                    rows.append(f"{ord(xpua[x])} {ord(ypua[y])} " +
                                " ".join(str(gid[name]) for name in expected))
        for category, i, x, y in boundary:
            assert check.side(x, y, nodes[i]) == original.query_side(i, x, y)
        assert not mismatches, mismatches[:10]
        for category in ("vertical", "horizontal", "diagonal"):
            for i in {i for cat, i, _, _ in boundary if cat == category}:
                sides = {original.query_side(i, x, y)
                         for cat, j, x, y in boundary if cat == category and i == j}
                assert sides == {0, 1}, (category, i, sides)
        if args.coretext:
            font_file = tmp / "test.ttf"
            font_file.write_bytes(font_data)
            input_file = tmp / "samples.txt"
            input_file.write_text("\n".join(rows))
            env = os.environ.copy()
            env["CLANG_MODULE_CACHE_PATH"] = str(tmp / "module-cache")
            subprocess.run(["swift", str(Path(__file__).with_name("dynamic_coretext.swift")),
                            str(font_file), str(input_file)], check=True, env=env)
    print(f"reachable nodes={len(order)}; x values={len(xs)}; y values={len(ys)}; "
          f"independent shapes={len(xs)*len(ys)}")
    print(f"boundary checks={len(boundary)} (3 partitions per orientation, 5 points each)")
    print(f"glyphs={len(glyphs)}; lookups={lookups}; reverse rules={rules}; "
          f"classes={classes}; font bytes={len(font_data)}")
    print("HarfBuzz traversal versus original DOOM mismatches=0")


if __name__ == "__main__":
    main()
