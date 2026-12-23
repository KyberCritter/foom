#!/usr/bin/env python3
"""Compile independent door and pistol lanes into a stock GSUB font."""
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT / "door_font"), str(ROOT / "weapon_font")]
import model as door
from weaponfont.doom_source import load_pistol_timing
from weaponfont.model import PistolMachine
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen


def build(path):
    p = door.parameters()
    ds = door.states(p)
    di = {s: i for i, s in enumerate(ds)}
    m = PistolMachine(load_pistol_timing())
    ws = m.canonical_states()
    dn = [f"d{i}" for i in range(len(ds))]
    wn = [f"w_{s}" for s in ws]
    raw = ["seed", "u", "f", "dot"]
    dr = ["du", "di"]
    wr = ["wf", "wi"]
    names = [".notdef"] + raw + dr + wr + dn + wn
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap({ord("^"): "seed", ord("u"): "u",
                          ord("f"): "f", ord("."): "dot"})
    fb.setupGlyf({n: TTGlyphPen(None).glyph() for n in names})
    fb.setupHorizontalMetrics({n: (0, 0) for n in names})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    fb.setupNameTable({"familyName": "World Lane Probe", "styleName": "Regular",
                       "uniqueFontIdentifier": "WorldLaneProbe-1",
                       "fullName": "World Lane Probe Regular",
                       "psName": "WorldLaneProbe-Regular",
                       "version": "Version 1.000",
                       "copyright": "Copyright (c) 2026 Scott Ratchford. MIT. Derived constants from id Software DOOM 1.10, GPLv2."})
    fb.setupPost(keepGlyphNames=True)
    fb.setupMaxp()

    lines = ["languagesystem DFLT dflt;", "languagesystem latn dflt;",
             "@door = [" + " ".join(dr + dn) + "];",
             "@weapon = [" + " ".join(wr + wn) + "];",
             "@marks = [" + " ".join(dr + dn + wr + wn) + "];",
             "table GDEF { GlyphClassDef , , @marks, ; } GDEF;",
             "lookup Expand {",
             f"sub seed by {dn[di[door.start(p)]]} w_{m.initial_state};",
             "sub u by du wi;", "sub f by di wf;", "sub dot by di wi;",
             "} Expand;"]
    for i in range(len(ds)):
        for rawname in dr:
            lines.append(f"lookup D{rawname}{i} {{ sub {rawname} by d{i}; }} D{rawname}{i};")
    for state in ws:
        for rawname in wr:
            lines.append(f"lookup W{rawname}{state} {{ sub {rawname} by w_{state}; }} W{rawname}{state};")
    lines += ["lookup Door {", "lookupflag UseMarkFilteringSet @door;"]
    for i, state in enumerate(ds):
        for rawname, event in (("du", "u"), ("di", ".")):
            target = di[door.step(p, state, event)]
            lines.append(f"sub d{i} {rawname}' lookup D{rawname}{target};")
    lines += ["} Door;", "lookup Weapon {", "lookupflag UseMarkFilteringSet @weapon;"]
    for state in ws:
        for rawname, event in (("wf", "f"), ("wi", ".")):
            target, _ = m.transition(state, event)
            lines.append(f"sub w_{state} {rawname}' lookup W{rawname}{target};")
    lines += ["} Weapon;", "feature calt { lookup Expand; lookup Door; lookup Weapon; } calt;"]
    addOpenTypeFeaturesFromString(fb.font, "\n".join(lines))
    fb.font.recalcTimestamp = False
    fb.font["head"].created = fb.font["head"].modified = 3850070400
    fb.save(str(path))
    return p, ds, m


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
