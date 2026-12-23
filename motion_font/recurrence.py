#!/usr/bin/env python3
"""Factored bit-cell recurrence font. Copyright 2026 Scott Ratchford, MIT."""
import argparse
from pathlib import Path

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen


def build(output, ticks=8, bits=32, x=0, momentum=0, method="moving"):
    if not 1 <= ticks <= 128 or not 1 <= bits <= 32:
        raise ValueError("supported generator bounds: ticks 1..128, bits 1..32")
    if method not in ("moving", "scan"):
        raise ValueError("method must be moving or scan")
    mask = (1 << bits) - 1
    x &= mask
    momentum &= mask
    cells = [f"v{(x >> i) & 1}{(momentum >> i) & 1}" for i in range(bits)]
    values = [f"v{x}{m}" for x in range(2) for m in range(2)]
    carries = [f"c{k}{a}{b}" for k in "npm" for a in range(2) for b in range(2)]
    # Intermediate glyph names preserve the result cell and both outgoing carries.
    partials = [f"p{k}{x}{m}{a}{b}" for k in "npm" for x in range(2)
                for m in range(2) for a in range(2) for b in range(2)]
    glyphs = [".notdef", "seed", "root", "rn", "rp", "rm", "lock",
              "w", "s", "idle", "fire", "done", "spent", "pending"] + values + carries + partials
    font = FontBuilder(1000, isTTF=True)
    font.setupGlyphOrder(glyphs)
    font.setupCharacterMap({ord("^"): "seed", ord("w"): "w", ord("s"): "s",
                            ord("."): "idle", ord("f"): "fire"})
    empty = TTGlyphPen(None).glyph()
    font.setupGlyf({name: empty for name in glyphs})
    font.setupHorizontalMetrics({name: (0 if name in ("done", "spent") else 500, 0)
                                 for name in glyphs})
    font.setupHorizontalHeader(ascent=800, descent=-200)
    font.setupNameTable({"familyName": "Bit Cell Recurrence", "styleName": "Regular",
                         "uniqueFontIdentifier": f"Bit Cell {method} {bits} {ticks} {x} {momentum}",
                         "fullName": "Bit Cell Recurrence", "psName": "BitCellRecurrence"})
    font.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    font.setupPost()
    font.setupMaxp()

    fea = ["languagesystem DFLT dflt;", "@cells = [v00 v01 v10 v11];"]
    if method == "scan":
        for k in "npm":
            for cm in range(2):
                for cx in range(2):
                    members = [f"c{k}{cm}{cx}"] + [
                        f"p{k}{xb}{mb}{cm}{cx}" for xb in range(2) for mb in range(2)]
                    fea.append(f"@prev{k}{cm}{cx} = [{' '.join(members)}];")
    fea += [
           "table GDEF { GlyphClassDef , , [done spent], ; } GDEF;",
           "feature liga {",
           "lookup init { sub seed by root " + " ".join(cells) + "; } init;"]
    context = " ".join(["@cells"] * bits)
    for tick in range(ticks):
        # Find exactly the next unconsumed command, ignoring earlier tick markers.
        fea += [f"lookup choose{tick} {{", "lookupflag IgnoreMarks;"]
        for command, root in (("w", "rp"), ("s", "rm"), ("idle", "rn"), ("fire", "rn")):
            fea.append(f"sub root' {context} {command} by {root};")
        fea += [f"}} choose{tick};", f"lookup consume{tick} {{", "lookupflag IgnoreMarks;"]
        for command, root in (("w", "rp"), ("s", "rm"), ("idle", "rn"), ("fire", "rn")):
            fea.append(f"sub {root} {context} {command}' by pending;")
        fea += [f"}} consume{tick};", f"lookup begin{tick} {{", "sub pending by done;"]
        if method == "scan":
            fea += ["sub rp by cp10;", "sub rm by cm00;", "sub rn by cn00;",
                    f"}} begin{tick};", f"lookup scan{tick} {{", "lookupflag IgnoreMarks;"]
            for k in "npm":
                for cm in range(2):
                    for cx in range(2):
                        for xb in range(2):
                            for mb in range(2):
                                msum = mb + (k == "m") + cm
                                mout, next_cm = msum & 1, msum >> 1
                                xsum = xb + mout + cx
                                xout, next_cx = xsum & 1, xsum >> 1
                                fea.append(f"sub @prev{k}{cm}{cx} v{xb}{mb}' by "
                                           f"p{k}{xout}{mout}{next_cm}{next_cx};")
            fea += [f"}} scan{tick};", f"lookup finish{tick} {{"]
            for k in "npm":
                for xb in range(2):
                    for mb in range(2):
                        for cm in range(2):
                            for cx in range(2):
                                fea.append(f"sub p{k}{xb}{mb}{cm}{cx} by v{xb}{mb};")
            # The consumed command marker records the completed tick.
            fea += [*[f"sub {carry} by root;" for carry in carries],
                    f"}} finish{tick};"]
            continue
        fea += ["sub rp by lock cp10;", "sub rm by lock cm00;",
                "sub rn by lock cn00;", f"}} begin{tick};"]
        for bit in range(bits):
            fea += [f"lookup add{tick}_{bit} {{", "lookupflag IgnoreMarks;"]
            for k in "npm":
                for cm in range(2):
                    for cx in range(2):
                        for xb in range(2):
                            for mb in range(2):
                                msum = mb + (k == "m") + cm
                                mout, next_cm = msum & 1, msum >> 1
                                xsum = xb + mout + cx
                                xout, next_cx = xsum & 1, xsum >> 1
                                fea.append(f"sub c{k}{cm}{cx} v{xb}{mb} by "
                                           f"p{k}{xout}{mout}{next_cm}{next_cx};")
            fea += [f"}} add{tick}_{bit};", f"lookup expand{tick}_{bit} {{"]
            for k in "npm":
                for xb in range(2):
                    for mb in range(2):
                        for cm in range(2):
                            for cx in range(2):
                                fea.append(f"sub p{k}{xb}{mb}{cm}{cx} by v{xb}{mb} c{k}{cm}{cx};")
            fea.append(f"}} expand{tick}_{bit};")
        fea += [f"lookup finish{tick} {{",
                *[f"sub {carry} by spent;" for carry in carries],
                "sub lock by root;", f"}} finish{tick};"]
    fea.append("} liga;")
    addOpenTypeFeaturesFromString(font.font, "\n".join(fea))
    font.font["head"].created = font.font["head"].modified = 2082844800
    font.font.recalcTimestamp = False
    font.save(output)


def decode(names, bits=32):
    """Decode only after shaping; never used for feedback."""
    if len(names) < bits + 1 or names[0] != "root":
        raise ValueError("missing root/cells")
    cells = names[1:bits + 1]
    if any(c not in ("v00", "v01", "v10", "v11") for c in cells):
        raise ValueError("invalid cells")
    x = sum(int(cell[1]) << i for i, cell in enumerate(cells))
    m = sum(int(cell[2]) << i for i, cell in enumerate(cells))
    if any(g not in ("spent", "done") for g in names[bits + 1:]):
        raise ValueError("unconsumed input or invalid output")
    def signed(v):
        return v - (1 << bits) if v & (1 << (bits - 1)) else v
    return signed(x), signed(m), names[bits + 1:].count("done")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ticks", type=int, default=8)
    parser.add_argument("--bits", type=int, default=32)
    parser.add_argument("--x", type=int, default=0)
    parser.add_argument("--momentum", type=int, default=0)
    parser.add_argument("--method", choices=("moving", "scan"), default="moving")
    args = parser.parse_args()
    build(args.output, args.ticks, args.bits, args.x, args.momentum, args.method)
