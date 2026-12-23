#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Exact bit-circuit GSUB for E1M1 diagonal nodes with components +/-16."""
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


class Circuit:
    def __init__(self):
        self.inputs = []
        self.gates = []
        self.count = 0

    def input(self):
        wire = self.count
        self.count += 1
        self.inputs.append(wire)
        return wire

    def gate(self, op, a, b=None):
        # Constants are bool, wires are int. Simplification keeps the font small.
        if op == "not":
            if isinstance(a, bool):
                return not a
        elif isinstance(a, bool) and isinstance(b, bool):
            return (a and b) if op == "and" else (a or b) if op == "or" else (a != b)
        elif op == "and" and (a is False or b is False):
            return False
        elif op == "and" and a is True:
            return b
        elif op == "and" and b is True:
            return a
        elif op == "or" and (a is True or b is True):
            return True
        elif op == "or" and a is False:
            return b
        elif op == "or" and b is False:
            return a
        elif op == "xor" and a is False:
            return b
        elif op == "xor" and b is False:
            return a
        elif op == "xor" and a is True:
            return self.gate("not", b)
        elif op == "xor" and b is True:
            return self.gate("not", a)
        if b is not None and a == b:
            return False if op == "xor" else a
        out = self.count
        self.count += 1
        self.gates.append((op, a, b, out))
        return out

    def inv(self, a):
        return self.gate("not", a)

    def xor(self, a, b):
        return self.gate("xor", a, b)

    def both(self, a, b):
        return self.gate("and", a, b)

    def either(self, a, b):
        return self.gate("or", a, b)

    def add_constant(self, bits, constant):
        result, carry = [], False
        for i, bit in enumerate(bits):
            c = bool((constant >> i) & 1)
            result.append(self.xor(self.xor(bit, c), carry))
            carry = self.either(self.both(bit, c), self.both(self.xor(bit, c), carry))
        return result

    def neg(self, bits):
        return self.add_constant([self.inv(b) for b in bits], 1)

    def less_signed(self, a, b):
        # Unsigned ripple comparator, with the top sign bit inverted.
        less = False
        for i in range(len(a)):
            aa, bb = a[i], b[i]
            if i == len(a) - 1:
                aa, bb = self.inv(aa), self.inv(bb)
            less = self.either(self.both(self.inv(aa), bb),
                               self.both(self.inv(self.xor(aa, bb)), less))
        return less


def make_circuit(node):
    x0, y0, nx, ny = node[:4]
    assert abs(nx) == 16 * check.UNIT and abs(ny) == 16 * check.UNIT
    c = Circuit()
    # Lanes are grouped in big-endian bytes, low bit first inside each byte.
    # This permits each incoming byte glyph to expand in place.
    xlanes = [c.input() for _ in range(32)]
    ylanes = [c.input() for _ in range(32)]
    x = [xlanes[(3 - i // 8) * 8 + i % 8] for i in range(32)]
    y = [ylanes[(3 - i // 8) * 8 + i % 8] for i in range(32)]
    dx = c.add_constant(x, (-x0) & 0xffffffff)
    dy = c.add_constant(y, (-y0) & 0xffffffff)
    # Exact signed 33-bit negation before arithmetic >>12, not wrapped 32-bit
    # negation: FixedMul promotes to signed long long before multiplying.
    dx33, dy33 = dx + [dx[31]], dy + [dy[31]]
    left = c.neg(dx33) if ny < 0 else dx33
    right = c.neg(dy33) if nx < 0 else dy33
    left, right = left[12:33], right[12:33]
    less = c.less_signed(right, left)
    shortcut = c.xor(c.xor(dx[31], dy[31]), (ny < 0) != (nx < 0))
    shortcut_side = c.xor(dx[31], ny < 0)
    side = c.either(c.both(shortcut, shortcut_side),
                    c.both(c.inv(shortcut), c.inv(less)))
    return c, side


def make_font(c, output, byte_input):
    # Each wire is a GDEF mark. Per-gate filtering sets expose only the input
    # and output wires to the contextual substitution, regardless of distance.
    names = [f"w{i}b{b}" for i in range(c.count) for b in (0, 1)]
    extra = (["anchor"] + [f"d{i}" for i in range(256)]) if byte_input else []
    mapped = names + extra
    glyphs = [".notdef"] + mapped
    assert len(mapped) <= 0x1900
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(glyphs)
    fb.setupCharacterMap({0xe000 + i: name for i, name in enumerate(mapped)})
    empty = TTGlyphPen(None).glyph()
    fb.setupGlyf({name: empty for name in glyphs})
    fb.setupHorizontalMetrics({name: (500, 0) for name in glyphs})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "BSP diagonal bit test", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    fb.setupMaxp()
    parts = []
    if byte_input:
        byte_names = " ".join(f"d{i}" for i in range(256))
        parts.append(f"@Bytes = [{byte_names}];")
        for i in range(8):
            prev = ["anchor"] if i == 0 else [f"w{8*i-1}b0", f"w{8*i-1}b1"]
            parts.append(f"@Prev{i} = [{' '.join(prev)}];")
            stop = [f"w{8*i+7}b0", f"w{8*i+7}b1"]
            parts.append(f"@Filter{i} = [{' '.join(prev + stop)} {byte_names}];")
            replacements = []
            for value in range(256):
                expanded = " ".join(f"w{8*i+j}b{(value >> j) & 1}" for j in range(8))
                replacements.append(f"  sub d{value} by {expanded};")
            parts.append(f"lookup Expand{i} {{\n" + "\n".join(replacements) +
                         f"\n}} Expand{i};")
            parts.append(f"lookup Convert{i} {{\n  lookupflag UseMarkFilteringSet @Filter{i};\n"
                         f"  sub @Prev{i} @Bytes' lookup Expand{i};\n}} Convert{i};")
    for gi, (op, a, b, out) in enumerate(c.gates):
        operands = [a] if b is None else sorted([a, b])
        members = operands + [out]
        parts.append(f"@M{gi} = [" + " ".join(f"w{w}b{v}" for w in members for v in (0, 1)) + "];")
        patterns = [(0,)] if op == "not" else ([(1, 1)] if op == "and" else
                   [(0, 1), (1, 0), (1, 1)] if op == "or" else [(0, 1), (1, 0)])
        lines = []
        for pattern in patterns:
            context = " ".join(f"w{w}b{v}" for w, v in zip(operands, pattern))
            lines.append(f"  sub {context} w{out}b0' by w{out}b1;")
        parts.append(f"lookup G{gi} {{\n  lookupflag UseMarkFilteringSet @M{gi};\n" +
                     "\n".join(lines) + f"\n}} G{gi};")
    converters = [f"lookup Convert{i};" for i in range(8)] if byte_input else []
    parts.append("feature liga {\n" + "\n".join(converters + [f"lookup G{i};" for i in range(len(c.gates))]) +
                 "\n} liga;")
    parts.append("table GDEF { GlyphClassDef , , [" + " ".join(mapped) + "], ; } GDEF;")
    addOpenTypeFeaturesFromString(fb.font, "\n".join(parts))
    stream = io.BytesIO()
    fb.font.save(stream)
    return stream.getvalue(), glyphs, len(fb.font["GSUB"].table.LookupList.Lookup)


def inputs(c, x, y):
    bits = [((v & 0xffffffff) >> i) & 1 for v in (x, y)
            for byte in (3, 2, 1, 0) for i in range(byte * 8, byte * 8 + 8)]
    bits.extend([0] * (c.count - len(bits)))
    return bits


def samples(node):
    x0, y0 = node[:2]
    vals = [-2147483648, -2147483647, -65537, -65536, -1, 0, 1,
            65535, 65536, 65537, 2147483646, 2147483647]
    points = {(x, y) for x in vals for y in vals}
    # For +/-16 slopes, choose both candidate diagonals through the origin;
    # wrap in 32 bits and probe quantum-scale ties.
    def signed(v):
        return (v + 2**31) % 2**32 - 2**31
    for delta in (-65537, -65536, -4097, -4096, -1, 0, 1, 4095, 4096, 65536):
        for direction in (-1, 1):
            for epsilon in (-1, 0, 1):
                points.add((signed(x0 + delta), signed(y0 + direction * delta + epsilon)))
    rng = random.Random(0xD1A60)
    points.update((rng.randrange(-2**31, 2**31), rng.randrange(-2**31, 2**31))
                  for _ in range(128))
    return sorted(points)


def coverage(node, points):
    x0, y0, ndx, ndy = node[:4]
    wrap = lambda v: (v + 2**31) % 2**32 - 2**31
    shortcut_count = ties = wraps = unshifted_disagreements = 0
    for x, y in points:
        dx, dy = wrap(x - x0), wrap(y - y0)
        wraps += (dx != x - x0 or dy != y - y0)
        shortcut = bool((ndy ^ ndx ^ dx ^ dy) & 0x80000000)
        shortcut_count += shortcut
        if not shortcut:
            left_product, right_product = (ndy >> 16) * dx, dy * (ndx >> 16)
            left, right = left_product >> 16, right_product >> 16
            ties += left == right
            unshifted_disagreements += (right < left) != (right_product < left_product)
    return shortcut_count, len(points) - shortcut_count, ties, wraps, unshifted_disagreements


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--coretext", action="store_true")
    parser.add_argument("--bytes", action="store_true", help="expand axis-byte glyphs in GSUB")
    args = parser.parse_args()
    nodes = check.nodes_from_wad(check.wad_lumps(check.ROOT / "DOOM1.WAD")["NODES"])
    selected = [i for i, n in enumerate(nodes)
                if abs(n[2]) == 16 * check.UNIT and abs(n[3]) == 16 * check.UNIT]
    assert selected
    with tempfile.TemporaryDirectory(prefix="doom-bsp-diagonal-") as td:
        tmp = Path(td)
        original = check.original_library(tmp, nodes)
        for index in selected:
            node = nodes[index]
            c, output = make_circuit(node)
            assert isinstance(output, int) and not isinstance(output, bool)
            started = time.perf_counter()
            data, glyphs, lookup_count = make_font(c, output, args.bytes)
            build = time.perf_counter() - started
            font = hb.Font(hb.Face(data))
            rows, elapsed = [], 0.0
            points = samples(node)
            for x, y in points:
                initial = inputs(c, x, y)
                if args.bytes:
                    payload = list((x & 0xffffffff).to_bytes(4, "big")) + list((y & 0xffffffff).to_bytes(4, "big"))
                    text = chr(0xe000 + 2*c.count) + "".join(
                        chr(0xe000 + 2*c.count + 1 + v) for v in payload)
                    text += "".join(chr(0xe000 + 2*i) for i in range(64, c.count))
                else:
                    text = "".join(chr(0xe000 + 2 * i + b) for i, b in enumerate(initial))
                buf = hb.Buffer()
                buf.add_str(text)
                buf.guess_segment_properties()
                start = time.perf_counter()
                hb.shape(font, buf, {"liga": True})
                elapsed += time.perf_counter() - start
                infos = buf.glyph_infos
                outpos = output + int(args.bytes)
                actual = infos[outpos].codepoint
                expected = glyphs.index(f"w{output}b{original.query_side(index, x, y)}")
                assert len(infos) == c.count + int(args.bytes) and actual == expected, (index, x, y, actual, expected)
                lane_expected = [glyphs.index(f"w{i}b{v}") for i, v in enumerate(initial[:64])]
                assert [g.codepoint for g in infos[int(args.bytes):int(args.bytes)+64]] == lane_expected
                if args.coretext:
                    rows.append(" ".join(str(ord(ch)) for ch in text) +
                                " " + " ".join(map(str, lane_expected)) +
                                f" {int(args.bytes)} {outpos} {expected} {c.count + int(args.bytes)}")
            if args.coretext:
                font_file, sample_file = tmp / "font.ttf", tmp / "cases.txt"
                font_file.write_bytes(data)
                sample_file.write_text("\n".join(rows))
                env = os.environ.copy()
                env["CLANG_MODULE_CACHE_PATH"] = str(tmp / "cache")
                subprocess.run(["swift", str(Path(__file__).with_name("diagonal_coretext.swift")),
                                str(font_file), str(sample_file)], env=env, check=True)
            print(f"node={index} wires={c.count} gates={len(c.gates)} lookups={lookup_count} bytes={len(data)} "
                  f"cases={len(points)} mismatches=0 build={build:.3f}s "
                  f"hb_shape={elapsed/len(points)*1000:.3f}ms/case", flush=True)
            sc, arithmetic, ties, wraps, raw_diffs = coverage(node, points)
            print(f"  shortcut={sc} multiply={arithmetic} shifted_ties={ties} "
                  f"wrapped_deltas={wraps} unshifted_disagreements={raw_diffs}", flush=True)


if __name__ == "__main__":
    main()
