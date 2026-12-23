#!/usr/bin/env python3
"""Experimental composed grounded DOOM GSUB; generated locally from WAD/source."""
# Copyright 2026 Scott Ratchford. MIT. DOOM behavior derives from GPLv2 source.
import argparse
from pathlib import Path
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from model import inputs
from friction import transition


def build(output, ticks=8, initial_state=None):
    if not 1 <= ticks <= 8:
        raise ValueError("experimental budget 1..8")
    initial, trig = inputs()
    if initial_state is not None:
        initial = initial_state
    x0, y0, mx0, my0 = initial
    # FixedMul(cmd.forwardmove * 2048, finecosine/finesine).
    thrusts = [((25 * 2048 * t) >> 16, (-25 * 2048 * t) >> 16) for t in trig]
    values = [f"v{x}{m}" for x in range(2) for m in range(2)]
    constants = [f"k{p}{n}" for p in range(2) for n in range(2)]
    motion_q = [f"q{k}{a}{b}" for k in "nps" for a in range(2) for b in range(2)]
    motion_p = [f"u{k}{x}{m}{a}{b}" for k in "nps" for x in range(2) for m in range(2)
                for a in range(2) for b in range(2)]
    friction_q = [f"g{c}_{h}" for c in range(4) for h in range(16)]
    friction_p = [f"h{x}{o}_{c}_{h}" for x in range(2) for o in range(2)
                  for c in range(4) for h in range(16)]
    glyphs = [".notdef", "start", "root", "rw", "rs", "ri", "rr", "rz",
              "ax", "ay", "sx", "sy", "zx", "zy", "z0", "z1",
              "ex", "ey", "tx0", "tx1", "ty0", "ty1", "pad0", "pad1",
              "fx", "fy", "w", "s", "idle", "fire", "pending", "done"] + constants + values + motion_q + motion_p + friction_q + friction_p
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(glyphs)
    fb.setupCharacterMap({ord("^"): "start", ord("w"): "w", ord("s"): "s",
                          ord("."): "idle", ord("f"): "fire"})
    empty = TTGlyphPen(None).glyph()
    fb.setupGlyf({g: empty for g in glyphs})
    fb.setupHorizontalMetrics({g: (0 if g == "done" else 500, 0) for g in glyphs})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "Grounded Research", "styleName": "Regular",
                       "uniqueFontIdentifier": f"Grounded Research {ticks}",
                       "fullName": "Grounded Research", "psName": "GroundedResearch"})
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    fb.setupPost()
    fb.setupMaxp()
    fea = ["languagesystem DFLT dflt;", "@K = [k00 k01 k10 k11];",
           "@V = [v00 v01 v10 v11];", "@M0 = [v00 v10];", "@M1 = [v01 v11];",
           "@X0 = [v00 v01];", "@X1 = [v10 v11];",
           "@F0 = [v00 v10 pad0];", "@F1 = [v01 v11 pad1];",
           "@F = [v00 v01 v10 v11 pad0 pad1];",
           "@Z = [zx zy z0 z1];",
           "table GDEF { GlyphClassDef , , [done], ; } GDEF;"]
    for k in "nps":
        for a in range(2):
            for b in range(2):
                group = [f"q{k}{a}{b}"] + [f"u{k}{x}{m}{a}{b}" for x in range(2) for m in range(2)]
                fea.append(f"@mq{k}{a}{b} = [{' '.join(group)}];")
    for c in range(4):
        for h in range(16):
            group = [f"g{c}_{h}"] + [f"h{x}{o}_{c}_{h}" for x in range(2) for o in range(2)]
            fea.append(f"@gq{c}_{h} = [{' '.join(group)}];")
    # Explicit helper lookups are shared by each per-tick contextual wrapper.
    for target in motion_p:
        fea += [f"lookup set{target} {{ " + " ".join(f"sub {v} by {target};" for v in values) + f" }} set{target};"]
    for target in friction_p:
        fea += [f"lookup set{target} {{ " + " ".join(f"sub {v} by {target};" for v in values) + f" }} set{target};"]
    for target in friction_q:
        fea += [f"lookup set{target} {{ sub fx by {target}; sub fy by {target}; }} set{target};"]
    pairs = "@K @V"
    pair32 = " ".join([pairs] * 32)
    axis_x = "ax " + pair32 + " ex"
    axis_y = "ay " + pair32 + " ey"
    start = ["root"]
    for name, end, pos, momentum, (plus, minus) in (("ax", "ex", x0, mx0, thrusts[0]),
                                                     ("ay", "ey", y0, my0, thrusts[1])):
        start.append(name)
        for i in range(32):
            start += [f"k{(plus >> i) & 1}{(minus >> i) & 1}", f"v{(pos >> i) & 1}{(momentum >> i) & 1}"]
        start.append(end)
    fea += ["feature liga {", "lookup init { sub start by " + " ".join(start) + "; } init;"]
    for tick in range(ticks):
        fea += [f"lookup choose{tick} {{", "lookupflag IgnoreMarks;"]
        for command, root in (("w", "rw"), ("s", "rs"), ("idle", "ri"), ("fire", "ri")):
            fea.append(f"sub root' {axis_x} {axis_y} {command} by {root};")
        fea += [f"}} choose{tick};", f"lookup consume{tick} {{", "lookupflag IgnoreMarks;"]
        for command, root in (("w", "rw"), ("s", "rs"), ("idle", "ri"), ("fire", "ri")):
            fea.append(f"sub {root} {axis_x} {axis_y} {command}' by pending;")
        fea += [f"}} consume{tick};", f"lookup mark{tick} {{ sub pending by done; }} mark{tick};"]
        # For each axis combine signed thrust with momentum, then add new momentum
        # to position. Input velocities here must remain below engine MAXMOVE.
        for axis in ("x", "y"):
            anchor = "ax" if axis == "x" else "ay"
            prefix = "" if axis == "x" else axis_x + " "
            fea += [f"lookup motion_begin{tick}{axis} {{", "lookupflag IgnoreMarks;"]
            for root, kind in (("rw", "p"), ("rs", "s"), ("ri", "n")):
                fea.append(f"sub {root} {prefix}{anchor}' by q{kind}00;")
            fea += [f"}} motion_begin{tick}{axis};", f"lookup motion_scan{tick}{axis} {{",
                    "lookupflag IgnoreMarks;"]
            for k in "nps":
                for cm in range(2):
                    for cx in range(2):
                        for plus in range(2):
                            for minus in range(2):
                                d = plus if k == "p" else minus if k == "s" else 0
                                for x in range(2):
                                    for m in range(2):
                                        ms = m + d + cm
                                        mo, nm = ms & 1, ms >> 1
                                        xs = x + mo + cx
                                        target = f"u{k}{xs & 1}{mo}{nm}{xs >> 1}"
                                        fea.append(f"sub @mq{k}{cm}{cx} k{plus}{minus} v{x}{m}' lookup set{target};")
            fea += [f"}} motion_scan{tick}{axis};", f"lookup motion_clean{tick}{axis} {{"]
            fea += [f"sub {q} by {anchor};" for q in motion_q]
            for k in "nps":
                for x in range(2):
                    for m in range(2):
                        for cm in range(2):
                            for cx in range(2):
                                fea.append(f"sub u{k}{x}{m}{cm}{cx} by v{x}{m};")
            fea += [f"}} motion_clean{tick}{axis};"]
        # Both momentum lanes must be strictly inside (-0x1000, 0x1000).
        for axis, anchor, small, end in (("x", "ax", "sx", "ex"), ("y", "ay", "sy", "ey")):
            fea += [f"lookup small{tick}{axis} {{", "lookupflag IgnoreMarks;"]
            positive = " ".join(["@K @V"] * 12 + ["@K @M0"] * 20)
            fea.append(f"sub {anchor}' {positive} {end} by {small};")
            for bit in range(12):
                low = [("@K @M1" if i == bit else "@K @V") for i in range(12)]
                negative = " ".join(low + ["@K @M1"] * 20)
                fea.append(f"sub {anchor}' {negative} {end} by {small};")
            fea += [f"}} small{tick}{axis};"]
        sxaxis = "sx " + pair32 + " ex"
        syaxis = "sy " + pair32 + " ey"
        fea += [f"lookup branch{tick} {{", "lookupflag IgnoreMarks;",
                f"sub ri' {sxaxis} {syaxis} by rz;",
                f"}} branch{tick};", f"lookup branch_default{tick} {{",
                "sub ri by rr;", "sub rw by rr;", "sub rs by rr;", f"}} branch_default{tick};",
                f"lookup zero_begin{tick} {{", "lookupflag IgnoreMarks;",
                "sub rz sx' by zx;",
                f"sub rz zx {pair32} ex sy' by zy;", f"}} zero_begin{tick};",
                f"lookup zero_scan{tick} {{", "lookupflag IgnoreMarks;",
                "sub @Z @K @X0' by z0;", "sub @Z @K @X1' by z1;",
                f"}} zero_scan{tick};", f"lookup zero_clean{tick} {{",
                "sub zx by ax;", "sub zy by ay;", "sub z0 by v00;", "sub z1 by v10;",
                "sub sx by ax;", "sub sy by ay;", f"}} zero_clean{tick};"]
        for axis in ("x", "y"):
            anchor, end, flag = ("ax", "ex", "fx") if axis == "x" else ("ay", "ey", "fy")
            prefix = "" if axis == "x" else axis_x + " "
            fea += [f"lookup friction_begin{tick}{axis} {{", "lookupflag IgnoreMarks;",
                    f"sub rr {prefix}{anchor}' by {flag};", f"}} friction_begin{tick}{axis};",
                    f"lookup friction_pad{tick}{axis} {{", "lookupflag IgnoreMarks;"]
            for b in range(2):
                fea.append(f"sub {flag} {' '.join([pairs] * 31)} @K @M{b} {end}' by t{axis}{b};")
            fea += [f"}} friction_pad{tick}{axis};", f"lookup friction_expand{tick}{axis} {{"]
            for b in range(2):
                fea.append(f"sub t{axis}{b} by " + " ".join(["k00", f"pad{b}"] * 5) + ";")
            fea += [f"}} friction_expand{tick}{axis};", f"lookup friction_low{tick}{axis} {{"]
            for low in range(32):
                c = h = 0
                bits = []
                for i in range(5):
                    bit = (low >> i) & 1
                    _, c, h = transition(c, h, bit)
                    bits.append(f"@K @M{bit}")
                fea.append(f"sub {flag}' lookup setg{c}_{h} {' '.join(bits)};")
            fea += [f"}} friction_low{tick}{axis};", f"lookup friction_scan{tick}{axis} {{"]
            for c in range(4):
                for h in range(16):
                    for bit in range(2):
                        o, nc, nh = transition(c, h, bit)
                        for x in range(2):
                            target = f"h{x}{o}_{nc}_{nh}"
                            fea.append(f"sub @gq{c}_{h} @K @X{x}' lookup set{target} "
                                       f"@K @F @K @F @K @F @K @F @K @F{bit};")
            fea += [f"}} friction_scan{tick}{axis};", f"lookup friction_clean{tick}{axis} {{"]
            fea += [f"sub {q} by {anchor};" for q in friction_q]
            for x in range(2):
                for o in range(2):
                    for c in range(4):
                        for h in range(16):
                            fea.append(f"sub h{x}{o}_{c}_{h} by v{x}{o};")
            fea += [f"}} friction_clean{tick}{axis};", f"lookup friction_collapse{tick}{axis} {{"]
            for b in range(2):
                fea.append("sub " + " ".join(["k00", f"pad{b}"] * 5) + f" by {end};")
            fea += [f"}} friction_collapse{tick}{axis};"]
        fea += [f"lookup finish{tick} {{ sub rr by root; sub rz by root; }} finish{tick};"]
    fea += ["} liga;"]
    addOpenTypeFeaturesFromString(fb.font, "\n".join(fea))
    fb.font["head"].created = fb.font["head"].modified = 2082844800
    fb.font.recalcTimestamp = False
    fb.save(output)


def decode(names):
    if (len(names) < 133 or names[0:2] != ["root", "ax"] or names[66:68] != ["ex", "ay"]
            or names[132] != "ey" or any(n != "done" for n in names[133:])):
        raise ValueError("unfinished, unsupported, or over-budget input")
    fields = []
    for start in (2, 68):
        pos = mom = 0
        for i in range(32):
            k, v = names[start + 2*i:start + 2*i + 2]
            if k not in ("k00", "k01", "k10", "k11") or v not in ("v00", "v01", "v10", "v11"):
                raise ValueError("unfinished register")
            pos |= int(v[1]) << i
            mom |= int(v[2]) << i
        fields.append((pos - (1 << 32) if pos & 0x80000000 else pos,
                       mom - (1 << 32) if mom & 0x80000000 else mom))
    return fields[0][0], fields[1][0], fields[0][1], fields[1][1], len(names) - 133


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ticks", type=int, default=8)
    args = parser.parse_args()
    build(args.output, args.ticks)
