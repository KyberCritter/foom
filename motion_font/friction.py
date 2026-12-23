#!/usr/bin/env python3
"""Signed DOOM friction as a preserving contextual GSUB scan. MIT, Scott Ratchford."""
import argparse
from pathlib import Path

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen


def transition(carry, history, bit):
    # history bit 0 is the immediately preceding source bit. 29 = 1+4+8+16.
    total = carry + bit + ((history >> 1) & 1) + ((history >> 2) & 1) + ((history >> 3) & 1)
    return total & 1, total >> 1, ((history << 1) | bit) & 15


def build(output):
    qs = [f"q{carry}_{history}" for carry in range(4) for history in range(16)]
    ps = [f"p{out}_{carry}_{history}" for out in range(2) for carry in range(4)
          for history in range(16)]
    glyphs = [".notdef", "seed", "root", "m0", "m1", "end", "end0", "end1",
              "pad0", "pad1", "out0", "out1"] + qs + ps
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(glyphs)
    fb.setupCharacterMap({ord("^"): "seed", ord("a"): "m0", ord("b"): "m1",
                          ord("#"): "end"})
    blank = TTGlyphPen(None).glyph()
    fb.setupGlyf({g: blank for g in glyphs})
    fb.setupHorizontalMetrics({g: (500, 0) for g in glyphs})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "Signed Friction Scan", "styleName": "Regular",
                       "uniqueFontIdentifier": "Signed Friction Scan 1",
                       "fullName": "Signed Friction Scan", "psName": "SignedFrictionScan"})
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    fb.setupPost()
    fb.setupMaxp()
    fea = ["languagesystem DFLT dflt;", "@src0 = [m0 pad0];",
           "@src1 = [m1 pad1];", "@future = [m0 m1 pad0 pad1];", "@input = [m0 m1];"]
    for carry in range(4):
        for history in range(16):
            fea.append(f"@prev{carry}_{history} = [q{carry}_{history} "
                       f"p0_{carry}_{history} p1_{carry}_{history}];")
    fea += ["feature liga {", "lookup padding {",
            "sub m0 end' by end0;", "sub m1 end' by end1;",
            "} padding;", "lookup padexpand {",
            "sub end0 by pad0 pad0 pad0 pad0 pad0;",
            "sub end1 by pad1 pad1 pad1 pad1 pad1;",
            "} padexpand;", "lookup init {"]
    # Only the low five bits seed the carry and the four-bit source history.
    for low in range(32):
        carry = history = 0
        input_bits = []
        for i in range(5):
            bit = (low >> i) & 1
            _, carry, history = transition(carry, history, bit)
            input_bits.append(f"m{bit}")
        fea.append(f"sub seed' {' '.join(input_bits)} by q{carry}_{history};")
    fea += ["} init;", "lookup scan {"]
    # At output bit i, source bit i+5 is still untouched. Four intervening
    # slots and the sign-extension pad are lookahead, not copied operands.
    for carry in range(4):
        for history in range(16):
            for bit in range(2):
                out, next_carry, next_history = transition(carry, history, bit)
                fea.append(f"sub @prev{carry}_{history} @input' @future @future @future "
                           f"@future @src{bit} by p{out}_{next_carry}_{next_history};")
    fea += ["} scan;", "lookup cleanup {"]
    fea += [f"sub {q} by root;" for q in qs]
    for out in range(2):
        for carry in range(4):
            for history in range(16):
                fea.append(f"sub p{out}_{carry}_{history} by out{out};")
    fea += ["} cleanup;", "} liga;"]
    addOpenTypeFeaturesFromString(fb.font, "\n".join(fea))
    fb.font["head"].created = fb.font["head"].modified = 2082844800
    fb.font.recalcTimestamp = False
    fb.save(output)


def encode(value):
    if not -(1 << 31) <= value <= (1 << 32) - 1:
        raise ValueError("value outside 32-bit range")
    value &= 0xffffffff
    return "^" + "".join("b" if value & (1 << i) else "a" for i in range(32)) + "#"


def decode(glyphs):
    if (len(glyphs) != 38 or glyphs[0] != "root" or
            any(g not in ("out0", "out1") for g in glyphs[1:33]) or
            glyphs[33:] not in (["pad0"] * 5, ["pad1"] * 5)):
        raise ValueError("incomplete or malformed friction result")
    value = sum((g == "out1") << i for i, g in enumerate(glyphs[1:33]))
    return value - (1 << 32) if value & (1 << 31) else value


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
