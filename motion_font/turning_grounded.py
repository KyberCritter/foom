#!/usr/bin/env python3
"""Bounded turning/strafe GSUB experiment; independent of grounded.py."""
# Copyright 2026 Scott Ratchford. MIT. DOOM behavior derives from GPLv2 source.
import argparse
import re
import struct
from pathlib import Path
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from model import ROOT, inputs
from friction import transition

MOVES = {"w": (25, 0), "s": (-25, 0), "W": (50, 0), "S": (-50, 0),
         "a": (0, -24), "d": (0, 24), "A": (0, -40), "D": (0, 40)}
COMMANDS = tuple(MOVES) + ("q", "e", "idle", "fire")
HEADINGS = range(5)  # spawn +/- two oracle turn steps, inclusive


def source_angles():
    data = (ROOT / "DOOM1.WAD").read_bytes()
    _, count, directory = struct.unpack_from("<4sii", data)
    entries = [struct.unpack_from("<ii8s", data, directory + 16*i) for i in range(count)]
    names = [n.rstrip(b"\0") for _, _, n in entries]
    index = names.index(b"E1M1") + 1
    if names[index] != b"THINGS":
        raise ValueError("missing E1M1 THINGS")
    offset, size, _ = entries[index]
    starts = [struct.unpack_from("<hhhhh", data, p) for p in range(offset, offset + size, 10)]
    starts = [t for t in starts if t[3] == 1]
    if len(starts) != 1:
        raise ValueError("expected one spawn")
    angle = ((starts[0][2] // 45) * 0x20000000) & 0xffffffff
    text = (ROOT / "DOOM/linuxdoom-1.10/tables.c").read_text()
    match = re.search(r"int\s+finesine\[10240\]\s*=\s*\{(.*?)\}", text, re.S)
    if not match:
        raise ValueError("missing fine sine table")
    sine = [int(n) for n in re.findall(r"-?\d+", match.group(1))]
    if len(sine) != 10240:
        raise ValueError("invalid fine sine table")
    return angle, sine


def thrust(heading, command, base, sine):
    angle = (base + (heading - 2) * (640 << 16)) & 0xffffffff
    forward, side = MOVES.get(command, (0, 0))
    if side:
        angle = (angle - 0x40000000) & 0xffffffff
    index = angle >> 19
    move = (side or forward) * 2048
    return ((move * sine[index + 2048]) >> 16, (move * sine[index]) >> 16)


def build(output, ticks=8, initial_state=None):
    if not 1 <= ticks <= 8:
        raise ValueError("experimental budget 1..8")
    initial, _ = inputs()
    base_angle, sine = source_angles()
    if initial_state is not None:
        initial = initial_state
    x0, y0, mx0, my0 = initial
    values = [f"v{x}{m}" for x in range(2) for m in range(2)]
    constants = [f"k{i}_{b}" for i in range(64) for b in range(2)]
    stable_roots = [f"r{h}" for h in HEADINGS]
    active_roots = [f"r{h}_{c}" for h in HEADINGS for c in COMMANDS]
    states = [(h, c) for h in HEADINGS for c in (*MOVES, "n")]
    install_anchors = [f"b{h}_{c}" for h, c in states]
    installed = [f"j{h}_{c}_{i}" for h, c in states for i in range(64)]
    motion_q = [f"q{k}{a}{b}" for k in "nps" for a in range(2) for b in range(2)]
    motion_p = [f"u{k}{x}{m}{a}{b}" for k in "nps" for x in range(2) for m in range(2)
                for a in range(2) for b in range(2)]
    friction_q = [f"g{c}_{h}" for c in range(4) for h in range(16)]
    friction_p = [f"h{x}{o}_{c}_{h}" for x in range(2) for o in range(2)
                  for c in range(4) for h in range(16)]
    glyphs = [".notdef", "start",
              "ax", "ay", "sx", "sy", "zx", "zy", "z0", "z1",
              "ex", "ey", "tx0", "tx1", "ty0", "ty1", "pad0", "pad1",
              "fx", "fy", *MOVES, "q", "e", "idle", "fire", "pending", "done"] + stable_roots + active_roots + [f"rr{h}" for h in HEADINGS] + [f"rz{h}" for h in HEADINGS] + install_anchors + installed + constants + values + motion_q + motion_p + friction_q + friction_p
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(glyphs)
    fb.setupCharacterMap({ord("^"): "start", **{ord(c): c for c in MOVES},
                          ord("q"): "q", ord("e"): "e", ord("."): "idle", ord("f"): "fire"})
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
    fea = ["languagesystem DFLT dflt;", f"@K = [{' '.join(constants)}];",
           f"@K0 = [{' '.join(f'k{i}_0' for i in range(64))}];",
           f"@K1 = [{' '.join(f'k{i}_1' for i in range(64))}];",
           f"@RR = [{' '.join(f'rr{h}' for h in HEADINGS)}];",
           f"@RZ = [{' '.join(f'rz{h}' for h in HEADINGS)}];",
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
    for i in range(64):
        fea.append(f"@slot{i} = [k{i}_0 k{i}_1];")
    for h, c in states:
        fea.append(f"@iq{h}_{c} = [b{h}_{c} " +
                   " ".join(f"j{h}_{c}_{i}" for i in range(64)) + "];")
    # Explicit helper lookups are shared by each per-tick contextual wrapper.
    for target in motion_p:
        fea += [f"lookup set{target} {{ " + " ".join(f"sub {v} by {target};" for v in values) + f" }} set{target};"]
    for target in friction_p:
        fea += [f"lookup set{target} {{ " + " ".join(f"sub {v} by {target};" for v in values) + f" }} set{target};"]
    for target in friction_q:
        fea += [f"lookup set{target} {{ sub fx by {target}; sub fy by {target}; }} set{target};"]
    for h, c in states:
        for i in range(64):
            target = f"j{h}_{c}_{i}"
            fea.append(f"lookup set{target} {{ sub k{i}_0 by {target}; sub k{i}_1 by {target}; }} set{target};")
    pairs = "@K @V"
    pair32 = " ".join([pairs] * 32)
    axis_x = "ax " + pair32 + " ex"
    axis_y = "ay " + pair32 + " ey"
    start = ["r2"]
    for axis, name, end, pos, momentum in ((0, "ax", "ex", x0, mx0), (1, "ay", "ey", y0, my0)):
        start.append(name)
        for i in range(32):
            start += [f"k{axis*32+i}_0", f"v{(pos >> i) & 1}{(momentum >> i) & 1}"]
        start.append(end)
    fea += ["feature liga {", "lookup init { sub start by " + " ".join(start) + "; } init;"]
    for tick in range(ticks):
        fea += [f"lookup choose{tick} {{", "lookupflag IgnoreMarks;"]
        for h in HEADINGS:
            for command in COMMANDS:
                nh = h + (1 if command == "q" else -1 if command == "e" else 0)
                if nh in HEADINGS:
                    fea.append(f"sub r{h}' {axis_x} {axis_y} {command} by r{nh}_{command};")
        fea += [f"}} choose{tick};", f"lookup consume{tick} {{", "lookupflag IgnoreMarks;"]
        for h in HEADINGS:
            for command in COMMANDS:
                fea.append(f"sub r{h}_{command} {axis_x} {axis_y} {command}' by pending;")
        fea += [f"}} consume{tick};", f"lookup mark{tick} {{ sub pending by done; }} mark{tick};"]
        # For each axis combine signed thrust with momentum, then add new momentum
        # to position. Input velocities here must remain below engine MAXMOVE.
        for axis in ("x", "y"):
            anchor = "ax" if axis == "x" else "ay"
            prefix = "" if axis == "x" else axis_x + " "
            fea += [f"lookup install_begin{tick}{axis} {{", "lookupflag IgnoreMarks;"]
            for h in HEADINGS:
                for c in COMMANDS:
                    mode = c if c in MOVES else "n"
                    fea.append(f"sub r{h}_{c} {prefix}{anchor}' by b{h}_{mode};")
            fea += [f"}} install_begin{tick}{axis};", f"lookup install_scan{tick}{axis} {{",
                    "lookupflag IgnoreMarks;"]
            indices = range(32) if axis == "x" else range(32, 64)
            for h, c in states:
                for i in indices:
                    fea.append(f"sub @iq{h}_{c} @slot{i}' lookup setj{h}_{c}_{i};")
                    fea.append(f"sub @iq{h}_{c} @V @slot{i}' lookup setj{h}_{c}_{i};")
            fea += [f"}} install_scan{tick}{axis};", f"lookup install_clean{tick}{axis} {{"]
            for h, c in states:
                vector = thrust(h, c, base_angle, sine)
                fea.append(f"sub b{h}_{c} by {anchor};")
                for i in indices:
                    bit = (vector[i // 32] >> (i % 32)) & 1
                    fea.append(f"sub j{h}_{c}_{i} by k{i}_{bit};")
            fea += [f"}} install_clean{tick}{axis};"]
            fea += [f"lookup motion_begin{tick}{axis} {{", "lookupflag IgnoreMarks;"]
            for h in HEADINGS:
                for c in COMMANDS:
                    kind = "p" if c in MOVES else "n"
                    fea.append(f"sub r{h}_{c} {prefix}{anchor}' by q{kind}00;")
            fea += [f"}} motion_begin{tick}{axis};", f"lookup motion_scan{tick}{axis} {{",
                    "lookupflag IgnoreMarks;"]
            for k in "nps":
                for cm in range(2):
                    for cx in range(2):
                        for plus in range(2):
                                d = plus if k == "p" else 0
                                for x in range(2):
                                    for m in range(2):
                                        ms = m + d + cm
                                        mo, nm = ms & 1, ms >> 1
                                        xs = x + mo + cx
                                        target = f"u{k}{xs & 1}{mo}{nm}{xs >> 1}"
                                        fea.append(f"sub @mq{k}{cm}{cx} @K{plus} v{x}{m}' lookup set{target};")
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
        fea += [f"lookup branch{tick} {{", "lookupflag IgnoreMarks;"]
        for h in HEADINGS:
            for c in ("q", "e", "idle", "fire"):
                fea.append(f"sub r{h}_{c}' {sxaxis} {syaxis} by rz{h};")
        fea += [f"}} branch{tick};", f"lookup branch_default{tick} {{"]
        for h in HEADINGS:
            for c in COMMANDS:
                fea.append(f"sub r{h}_{c} by rr{h};")
        fea += [f"}} branch_default{tick};",
                f"lookup zero_begin{tick} {{", "lookupflag IgnoreMarks;",
                "sub @RZ sx' by zx;",
                f"sub @RZ zx {pair32} ex sy' by zy;", f"}} zero_begin{tick};",
                f"lookup zero_scan{tick} {{", "lookupflag IgnoreMarks;",
                "sub @Z @K @X0' by z0;", "sub @Z @K @X1' by z1;",
                f"}} zero_scan{tick};", f"lookup zero_clean{tick} {{",
                "sub zx by ax;", "sub zy by ay;", "sub z0 by v00;", "sub z1 by v10;",
                "sub sx by ax;", "sub sy by ay;", f"}} zero_clean{tick};"]
        for axis in ("x", "y"):
            anchor, end, flag = ("ax", "ex", "fx") if axis == "x" else ("ay", "ey", "fy")
            prefix = "" if axis == "x" else axis_x + " "
            fea += [f"lookup friction_begin{tick}{axis} {{", "lookupflag IgnoreMarks;",
                    f"sub @RR {prefix}{anchor}' by {flag};", f"}} friction_begin{tick}{axis};",
                    f"lookup friction_pad{tick}{axis} {{", "lookupflag IgnoreMarks;"]
            for b in range(2):
                fea.append(f"sub {flag} {' '.join([pairs] * 31)} @K @M{b} {end}' by t{axis}{b};")
            fea += [f"}} friction_pad{tick}{axis};", f"lookup friction_expand{tick}{axis} {{"]
            for b in range(2):
                fea.append(f"sub t{axis}{b} by " + " ".join(["k0_0", f"pad{b}"] * 5) + ";")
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
                fea.append("sub " + " ".join(["k0_0", f"pad{b}"] * 5) + f" by {end};")
            fea += [f"}} friction_collapse{tick}{axis};"]
        fea += [f"lookup finish{tick} {{"]
        for h in HEADINGS:
            fea += [f"sub rr{h} by r{h};", f"sub rz{h} by r{h};"]
        fea += [f"}} finish{tick};"]
    fea += ["} liga;"]
    addOpenTypeFeaturesFromString(fb.font, "\n".join(fea))
    fb.font["head"].created = fb.font["head"].modified = 2082844800
    fb.font.recalcTimestamp = False
    fb.save(output)


def decode(names):
    if (len(names) < 133 or names[0] not in [f"r{h}" for h in HEADINGS] or names[1] != "ax" or names[66:68] != ["ex", "ay"]
            or names[132] != "ey" or any(n != "done" for n in names[133:])):
        raise ValueError("unfinished, unsupported, or over-budget input")
    fields = []
    for start in (2, 68):
        pos = mom = 0
        for i in range(32):
            k, v = names[start + 2*i:start + 2*i + 2]
            if k not in (f"k{(start == 68)*32+i}_0", f"k{(start == 68)*32+i}_1") or v not in ("v00", "v01", "v10", "v11"):
                raise ValueError("unfinished register")
            pos |= int(v[1]) << i
            mom |= int(v[2]) << i
        fields.append((pos - (1 << 32) if pos & 0x80000000 else pos,
                       mom - (1 << 32) if mom & 0x80000000 else mom))
    base, _ = source_angles()
    angle = (base + (int(names[0][1:]) - 2) * (640 << 16)) & 0xffffffff
    return fields[0][0], fields[1][0], fields[0][1], fields[1][1], angle, len(names) - 133


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ticks", type=int, default=8)
    args = parser.parse_args()
    build(args.output, args.ticks)
