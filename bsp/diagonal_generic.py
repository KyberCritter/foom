#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Widened signed constant multiplication for actual diagonal BSP nodes."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile
import time

import uharfbuzz as hb
import check
import diagonal_bits as base


def add(c, a, b):
    out, carry = [], False
    for x, y in zip(a, b):
        either = c.xor(x, y)
        out.append(c.xor(either, carry))
        carry = c.either(c.both(x, y), c.both(either, carry))
    return out


def product(c, value, coefficient):
    """Low 48 bits of signed 32-bit value times signed integer coefficient."""
    width = 48
    extended = value + [value[-1]] * (width - len(value))
    result = [False] * width
    magnitude = abs(coefficient)
    for shift in range(magnitude.bit_length()):
        if magnitude & (1 << shift):
            partial = [False] * shift + extended[:width - shift]
            result = add(c, result, partial)
    if coefficient < 0:
        result = c.neg(result)
    return result


def make_circuit(node):
    x0, y0, ndx, ndy = node[:4]
    assert ndx and ndy
    c = base.Circuit()
    xl = [c.input() for _ in range(32)]
    yl = [c.input() for _ in range(32)]
    x = [xl[(3 - i // 8) * 8 + i % 8] for i in range(32)]
    y = [yl[(3 - i // 8) * 8 + i % 8] for i in range(32)]
    dx = c.add_constant(x, (-x0) & 0xffffffff)
    dy = c.add_constant(y, (-y0) & 0xffffffff)
    # FixedMul converts the signed 64-bit shifted product to fixed_t. Bits
    # 16..47 of its 2's-complement product are exactly that int32 result.
    left = product(c, dx, ndy >> 16)[16:48]
    right = product(c, dy, ndx >> 16)[16:48]
    less = c.less_signed(right, left)
    shortcut = c.xor(c.xor(dx[31], dy[31]), (ndy < 0) != (ndx < 0))
    shortcut_side = c.xor(dx[31], ndy < 0)
    side = c.either(c.both(shortcut, shortcut_side),
                    c.both(c.inv(shortcut), c.inv(less)))
    return c, side


def points(node):
    result = set(base.samples(node))
    x0, y0, dx, dy = node[:4]
    wrap = lambda n: (n + 2**31) % 2**32 - 2**31
    for k in (-2, -1, 0, 1, 2):
        for divisor in (1, 2, 4):
            x, y = wrap(x0 + dx * k // divisor), wrap(y0 + dy * k // divisor)
            for ox, oy in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)):
                result.add((wrap(x + ox), wrap(y + oy)))
    return sorted(result)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--coretext", action="store_true")
    p.add_argument("--nodes", nargs="+", type=int, default=[4, 33, 34, 35, 36])
    p.add_argument("--census", action="store_true", help="count naive per-node circuits without compiling a font")
    args = p.parse_args()
    nodes = check.nodes_from_wad(check.wad_lumps(check.ROOT / "DOOM1.WAD")["NODES"])
    if args.census:
        counts = [make_circuit(node)[0] for node in nodes if node[2] and node[3]]
        wires = sum(c.count for c in counts)
        gates = sum(len(c.gates) for c in counts)
        print(f"diagonal circuits={len(counts)} independent wires={wires} "
              f"independent binary-wire glyphs={2*wires} gates={gates}")
        print(f"estimated lookups for this fontTools gate encoding={2*gates}+conversion/routing; "
              f"largest circuit wires={max(c.count for c in counts)}")
        return
    with tempfile.TemporaryDirectory(prefix="doom-bsp-generic-") as td:
        tmp = Path(td)
        original = check.original_library(tmp, nodes)
        for index in args.nodes:
            node = nodes[index]
            c, output = make_circuit(node)
            started = time.perf_counter()
            data, glyphs, lookups = base.make_font(c, output, True)
            build = time.perf_counter() - started
            font = hb.Font(hb.Face(data))
            gids = {name: i for i, name in enumerate(glyphs)}
            cases, elapsed, rows = points(node), 0.0, []
            for x, y in cases:
                coords = list((x & 0xffffffff).to_bytes(4, "big")) + list((y & 0xffffffff).to_bytes(4, "big"))
                text = chr(0xe000 + 2*c.count) + "".join(
                    chr(0xe000 + 2*c.count + 1 + v) for v in coords)
                text += "".join(chr(0xe000 + 2*i) for i in range(64, c.count))
                buf = hb.Buffer()
                buf.add_str(text)
                buf.guess_segment_properties()
                start = time.perf_counter()
                hb.shape(font, buf, {"liga": True})
                elapsed += time.perf_counter() - start
                actual = buf.glyph_infos
                side = original.query_side(index, x, y)
                expected = gids[f"w{output}b{side}"]
                bits = base.inputs(c, x, y)[:64]
                expected_lanes = [gids[f"w{i}b{bit}"] for i, bit in enumerate(bits)]
                assert len(actual) == c.count + 1
                assert actual[output + 1].codepoint == expected, (index, x, y, side)
                assert [a.codepoint for a in actual[1:65]] == expected_lanes
                if args.coretext:
                    rows.append(" ".join(str(ord(ch)) for ch in text) + " " +
                                " ".join(map(str, expected_lanes)) +
                                f" 1 {output + 1} {expected} {c.count + 1}")
            if args.coretext:
                font_file, sample_file = tmp / "font.ttf", tmp / "cases.txt"
                font_file.write_bytes(data)
                sample_file.write_text("\n".join(rows))
                env = os.environ.copy()
                env["CLANG_MODULE_CACHE_PATH"] = str(tmp / "cache")
                subprocess.run(["swift", str(Path(__file__).with_name("diagonal_coretext.swift")),
                                str(font_file), str(sample_file)], env=env, check=True)
            shortcut, arithmetic, ties, wraps, raw_diff = base.coverage(node, cases)
            print(f"node={index} coefficients=({node[2] >> 16},{node[3] >> 16}) "
                  f"wires={c.count} gates={len(c.gates)} lookups={lookups} "
                  f"bytes={len(data)} cases={len(cases)} mismatches=0 "
                  f"build={build:.3f}s hb_shape={elapsed/len(cases)*1000:.3f}ms/case")
            print(f"  shortcut={shortcut} multiply={arithmetic} shifted_ties={ties} "
                  f"wrapped_deltas={wraps} unshifted_disagreements={raw_diff}", flush=True)


if __name__ == "__main__":
    main()
