#!/usr/bin/env python3
"""Bit-factored GSUB adder experiment. Copyright 2026 Scott Ratchford; MIT."""
import argparse
from pathlib import Path

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

# Input: c, followed by one A-bit (a/b), then one B-bit (d/e), LSB first.
# Output: one out0/out1 glyph per bit followed by carry0/carry1.
INPUT = {"c": "carry0", "a": "a0", "b": "a1", "d": "b0", "e": "b1"}


def encode(a, b, bits=32):
    mask = (1 << bits) - 1
    if not (-(1 << (bits - 1)) <= a <= mask and -(1 << (bits - 1)) <= b <= mask):
        raise ValueError("operand outside signed/unsigned word range")
    a &= mask
    b &= mask
    return "c" + "".join(("b" if (a >> i) & 1 else "a") +
                         ("e" if (b >> i) & 1 else "d") for i in range(bits))


def decode(names, bits=32):
    if len(names) != bits + 1 or any(n not in ("out0", "out1") for n in names[:-1]):
        raise ValueError("incomplete or malformed shaped result")
    if names[-1] not in ("carry0", "carry1"):
        raise ValueError("missing final carry")
    unsigned = sum((n == "out1") << i for i, n in enumerate(names[:-1]))
    signed = unsigned - (1 << bits) if unsigned & (1 << (bits - 1)) else unsigned
    return signed, int(names[-1][-1])


def build(output, bits=32):
    if not 1 <= bits <= 512:
        raise ValueError("generator supports 1..512 bits")
    # The eight local full-adder cases are independent of bit index, input
    # values, and neighboring words. Only the number of passes grows with bits.
    partial = [f"p{total}" for total in range(4)]
    glyphs = [".notdef", "carry0", "carry1", "a0", "a1", "b0", "b1",
              "out0", "out1"] + partial
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(glyphs)
    fb.setupCharacterMap({ord(c): name for c, name in INPUT.items()})
    empty = TTGlyphPen(None).glyph()
    fb.setupGlyf({name: empty for name in glyphs})
    fb.setupHorizontalMetrics({name: (500, 0) for name in glyphs})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "Factored Adder", "styleName": "Regular",
                       "uniqueFontIdentifier": f"Factored Adder {bits}",
                       "fullName": "Factored Adder", "psName": "FactoredAdder"})
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    fb.setupPost()
    fb.setupMaxp()
    fea = ["languagesystem DFLT dflt;", "feature liga {"]
    for i in range(bits):
        fea.append(f"lookup add{i} {{")
        for c in range(2):
            for a in range(2):
                for b in range(2):
                    fea.append(f"sub carry{c} a{a} b{b} by p{a+b+c};")
        fea.append(f"}} add{i};")
        fea.append(f"lookup expand{i} {{")
        for n in range(4):
            fea.append(f"sub p{n} by out{n % 2} carry{n // 2};")
        fea.append(f"}} expand{i};")
    fea.append("} liga;")
    addOpenTypeFeaturesFromString(fb.font, "\n".join(fea))
    fb.font["head"].created = fb.font["head"].modified = 2082844800
    fb.font.recalcTimestamp = False
    fb.save(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--bits", type=int, default=32)
    args = parser.parse_args()
    build(args.output, args.bits)
