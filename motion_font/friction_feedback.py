#!/usr/bin/env python3
"""Repeated signed friction in GSUB; not a DOOM tick. MIT, Scott Ratchford."""
import argparse
from pathlib import Path

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

from friction import transition


def build(output, initial=0, ticks=12):
    if not 1 <= ticks <= 128:
        raise ValueError("tick budget must be 1..128")
    if not -(1 << 31) <= initial <= (1 << 31) - 1:
        raise ValueError("initial must be signed 32-bit")
    qs = [f"q{c}_{h}" for c in range(4) for h in range(16)]
    ps = [f"p{o}_{c}_{h}" for o in range(2) for c in range(4) for h in range(16)]
    glyphs = [".notdef", "start", "root", "seed", "m0", "m1", "end",
              "end0", "end1", "pad0", "pad1", "idle", "fire", "pending", "done"] + qs + ps
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(glyphs)
    fb.setupCharacterMap({ord("^"): "start", ord("."): "idle", ord("f"): "fire"})
    empty = TTGlyphPen(None).glyph()
    fb.setupGlyf({g: empty for g in glyphs})
    fb.setupHorizontalMetrics({g: (0 if g == "done" else 500, 0) for g in glyphs})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "Friction Feedback", "styleName": "Regular",
                       "uniqueFontIdentifier": f"Friction Feedback {initial} {ticks}",
                       "fullName": "Friction Feedback", "psName": "FrictionFeedback"})
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    fb.setupPost()
    fb.setupMaxp()
    fea = ["languagesystem DFLT dflt;", "@src0 = [m0 pad0];", "@src1 = [m1 pad1];",
           "@future = [m0 m1 pad0 pad1];", "@input = [m0 m1];"]
    for c in range(4):
        for h in range(16):
            fea.append(f"@prev{c}_{h} = [q{c}_{h} p0_{c}_{h} p1_{c}_{h}];")
    fea += ["table GDEF { GlyphClassDef , , [done], ; } GDEF;"]
    # Named nested substitutions are shared by every scan wrapper.
    for c in range(4):
        for h in range(16):
            fea += [f"lookup setq{c}_{h} {{ sub seed by q{c}_{h}; }} setq{c}_{h};"]
            for o in range(2):
                fea += [f"lookup setp{o}_{c}_{h} {{ sub m0 by p{o}_{c}_{h}; "
                        f"sub m1 by p{o}_{c}_{h}; }} setp{o}_{c}_{h};"]
    initial_bits = " ".join(f"m{(initial >> i) & 1}" for i in range(32))
    fea += ["feature liga {", f"lookup init {{ sub start by root {initial_bits} end; }} init;"]
    cells = " ".join(["@input"] * 32)
    first31 = " ".join(["@input"] * 31)
    for tick in range(ticks):
        fea += [f"lookup choose{tick} {{", "lookupflag IgnoreMarks;",
                f"sub root' {cells} end idle by seed;",
                f"sub root' {cells} end fire by seed;",
                f"}} choose{tick};", f"lookup consume{tick} {{", "lookupflag IgnoreMarks;",
                f"sub seed {cells} end idle' by pending;",
                f"sub seed {cells} end fire' by pending;",
                f"}} consume{tick};", f"lookup mark{tick} {{ sub pending by done; }} mark{tick};",
                f"lookup padding{tick} {{", "lookupflag IgnoreMarks;",
                f"sub seed {first31} m0 end' by end0;",
                f"sub seed {first31} m1 end' by end1;",
                f"}} padding{tick};", f"lookup expand{tick} {{",
                "sub end0 by pad0 pad0 pad0 pad0 pad0;",
                "sub end1 by pad1 pad1 pad1 pad1 pad1;", f"}} expand{tick};",
                f"lookup low{tick} {{", "lookupflag IgnoreMarks;"]
        for low in range(32):
            c = h = 0
            input_bits = []
            for i in range(5):
                bit = (low >> i) & 1
                _, c, h = transition(c, h, bit)
                input_bits.append(f"m{bit}")
            fea.append(f"sub seed' lookup setq{c}_{h} {' '.join(input_bits)};")
        fea += [f"}} low{tick};", f"lookup scan{tick} {{", "lookupflag IgnoreMarks;"]
        for c in range(4):
            for h in range(16):
                for bit in range(2):
                    out, nc, nh = transition(c, h, bit)
                    fea.append(f"sub @prev{c}_{h} @input' lookup setp{out}_{nc}_{nh} "
                               f"@future @future @future @future @src{bit};")
        fea += [f"}} scan{tick};", f"lookup cleanup{tick} {{"]
        fea += [f"sub {q} by root;" for q in qs]
        for o in range(2):
            for c in range(4):
                for h in range(16):
                    fea.append(f"sub p{o}_{c}_{h} by m{o};")
        fea += [f"}} cleanup{tick};", f"lookup collapse{tick} {{",
                "sub pad0 pad0 pad0 pad0 pad0 by end;",
                "sub pad1 pad1 pad1 pad1 pad1 by end;", f"}} collapse{tick};"]
    fea += ["} liga;"]
    addOpenTypeFeaturesFromString(fb.font, "\n".join(fea))
    fb.font["head"].created = fb.font["head"].modified = 2082844800
    fb.font.recalcTimestamp = False
    fb.save(output)


def decode(glyphs):
    if (len(glyphs) < 34 or glyphs[0] != "root" or glyphs[33] != "end" or
            any(g not in ("m0", "m1") for g in glyphs[1:33]) or
            any(g != "done" for g in glyphs[34:])):
        raise ValueError("incomplete or malformed friction feedback")
    value = sum((g == "m1") << i for i, g in enumerate(glyphs[1:33]))
    return (value - (1 << 32) if value & (1 << 31) else value, len(glyphs) - 34)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--initial", type=int, default=0)
    parser.add_argument("--ticks", type=int, default=12)
    args = parser.parse_args()
    build(args.output, args.initial, args.ticks)
