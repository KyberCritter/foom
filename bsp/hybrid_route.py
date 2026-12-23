#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Combine axis routing and one generic diagonal circuit in a single font."""
import argparse
import io
import os
from pathlib import Path
import re
import subprocess
import tempfile

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString as compile_features
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
import uharfbuzz as hb

import axis_bytes
import check
import diagonal_bits
import diagonal_generic
import dynamic


def capture(module, fn):
    original = module.addOpenTypeFeaturesFromString
    captured = []
    def wrapper(font, source):
        captured.append(source)
        original(font, source)
    module.addOpenTypeFeaturesFromString = wrapper
    try:
        result = fn()
    finally:
        module.addOpenTypeFeaturesFromString = original
    return result, captured[0]


def extract(source):
    pattern = r"feature liga \{\n(.*?)\n\} liga;"
    match = re.search(pattern, source, re.S)
    assert match
    return source[:match.start()] + source[match.end():], match.group(1).splitlines()


def font_for(nodes, selected):
    axes = [i for i, n in enumerate(nodes) if n[2] == 0 or n[3] == 0]
    (axis_result, axis_src) = capture(
        axis_bytes, lambda: axis_bytes.build_font(nodes, axes, True))
    _, axis_glyphs, _, _, _ = axis_result
    circuit, output = diagonal_generic.make_circuit(nodes[selected])
    (diag_result, diag_src) = capture(
        diagonal_bits, lambda: diagonal_bits.make_font(circuit, output, True))
    _, diag_glyphs, _ = diag_result
    axis_defs, axis_feature = extract(axis_src)
    diag_defs, diag_feature = extract(diag_src)
    assert len(axis_feature) == 4 * len(axes)
    # Each lookup selects exactly the current node state; the diagonal output
    # wire was precomputed from an explicit duplicate of the input bytes.
    node = nodes[selected]
    def target(child):
        return f"s{child & 0x7fff}" if child & 0x8000 else f"n{child}_0"
    # Only the output wire remains visible among marks while matching this
    # node; other state glyphs are non-marks and block unrelated matches.
    gate = (f"@RouteResult = [w{output}b0 w{output}b1];\n"
            f"lookup RouteDiag {{\n lookupflag UseMarkFilteringSet @RouteResult;\n"
            f" sub n{selected}_0' w{output}b0 by {target(node[4])};\n"
            f" sub n{selected}_0' w{output}b1 by {target(node[5])};\n"
            "} RouteDiag;\n")
    schedule, k, insert_before = [], 0, None
    for n in dynamic.order_nodes(nodes):
        if n == selected:
            schedule.append("lookup RouteDiag;")
            insert_before = k
        elif n in axes:
            schedule.extend(axis_feature[k:k+4])
            k += 4
    assert k == len(axis_feature)
    assert insert_before is not None
    if insert_before < len(axis_feature):
        marker = f"lookup P{insert_before} {{"
        assert marker in axis_defs
        axis_defs = axis_defs.replace(marker, gate + marker, 1)
    else:
        axis_defs += "\n" + gate
    all_glyphs = list(dict.fromkeys(axis_glyphs + diag_glyphs))
    assert len(all_glyphs) - 1 <= 0x1900
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(all_glyphs)
    cmap = {name: 0xe000 + i for i, name in enumerate(all_glyphs[1:])}
    fb.setupCharacterMap({code: name for name, code in cmap.items()})
    empty = TTGlyphPen(None).glyph()
    fb.setupGlyf({name: empty for name in all_glyphs})
    fb.setupHorizontalMetrics({name: (500, 0) for name in all_glyphs})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "BSP hybrid route", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    fb.setupMaxp()
    source = diag_defs + "\n" + axis_defs + "\nfeature liga {\n" + \
        "\n".join(diag_feature + schedule) + "\n} liga;"
    compile_features(fb.font, source)
    stream = io.BytesIO()
    fb.font.save(stream)
    return stream.getvalue(), all_glyphs, cmap, circuit, output, len(fb.font["GSUB"].table.LookupList.Lookup)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--coretext", action="store_true")
    parser.add_argument("--node", type=int, default=52)
    args = parser.parse_args()
    nodes = check.nodes_from_wad(check.wad_lumps(check.ROOT / "DOOM1.WAD")["NODES"])
    chosen = args.node
    assert nodes[chosen][2] and nodes[chosen][3]
    data, glyphs, cmap, circuit, output, lookups = font_for(nodes, chosen)
    gid = {name: i for i, name in enumerate(glyphs)}
    font = hb.Font(hb.Face(data))
    with tempfile.TemporaryDirectory(prefix="doom-bsp-hybrid-") as td:
        tmp = Path(td)
        original = check.original_library(tmp, nodes)
        rows, hits, root_hits, leaves, root_leaves, total = [], 0, 0, 0, 0, 0
        # Start at the root AND at the chosen node to exercise the diagonal
        # even when the root path stops at another diagonal.
        for start in (len(nodes)-1, chosen):
            for x, y in diagonal_generic.points(nodes[chosen]):
                coords = list((x & 0xffffffff).to_bytes(4, "big")) + list((y & 0xffffffff).to_bytes(4, "big"))
                names = ([f"n{start}_0"] + [f"d{b}" for b in coords] +
                         ["anchor"] + [f"d{b}" for b in coords] +
                         [f"w{i}b0" for i in range(64, circuit.count)])
                text = "".join(chr(cmap[name]) for name in names)
                state = start
                while True:
                    if state & 0x8000:
                        expected_name = f"s{state & 0x7fff}"
                        leaves += 1
                        if start == len(nodes)-1:
                            assert original.query(x, y) == (state & 0x7fff)
                            root_leaves += 1
                        break
                    node = nodes[state]
                    if node[2] and node[3]:
                        if state != chosen:
                            expected_name = f"n{state}_0"
                            break
                        hits += 1
                        root_hits += start == len(nodes)-1
                    state = node[4 + original.query_side(state, x, y)]
                buf = hb.Buffer()
                buf.add_str(text)
                buf.guess_segment_properties()
                hb.shape(font, buf, {"liga": True})
                got = [item.codepoint for item in buf.glyph_infos]
                expected = gid[expected_name]
                assert len(got) == circuit.count + 10, (len(got), circuit.count)
                assert got[0] == expected, (start, x, y, glyphs[got[0]], expected_name)
                assert got[1:9] == [gid[f"d{b}"] for b in coords]
                # CoreText verifier expects an unchanged lane window; here
                # check the original eight bytes by repeating expected IDs to
                # fit a new hybrid-specific verifier below.
                if args.coretext:
                    rows.append(" ".join(map(str, map(ord, text))) +
                                " " + " ".join(map(str, [expected] + [gid[f"d{b}"] for b in coords])) +
                                f" {len(got)}")
                total += 1
        if args.coretext:
            font_file, sample_file = tmp / "font.ttf", tmp / "cases.txt"
            font_file.write_bytes(data)
            sample_file.write_text("\n".join(rows))
            env = os.environ.copy()
            env["CLANG_MODULE_CACHE_PATH"] = str(tmp / "cache")
            subprocess.run(["swift", str(Path(__file__).with_name("hybrid_coretext.swift")),
                            str(font_file), str(sample_file)], check=True, env=env)
    print(f"selected diagonal={chosen}; x/y coefficient=({nodes[chosen][2] >> 16},{nodes[chosen][3] >> 16})")
    print(f"glyphs={len(glyphs)} lookups={lookups} font bytes={len(data)}")
    print(f"independent cases={total} diagonal visits={hits} subsector outputs={leaves}; HarfBuzz mismatches=0")
    print(f"root-start cases={total//2}; chosen diagonal visits={root_hits}; "
          f"original R_PointInSubsector leaf checks={root_leaves}")


if __name__ == "__main__":
    main()
