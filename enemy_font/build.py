#!/usr/bin/env python3
"""Build a stock GSUB confirmed-hit state machine. MIT, Scott Ratchford."""
import argparse
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from model import constants, states, step, EVENTS


def build(path):
    health, _ = constants()
    ordered = states(health)
    initial = (health, "living")
    assert initial in ordered
    commands = list(EVENTS) + [".", "r"]
    raw = {c: "raw" + str(i) for i, c in enumerate(commands)}
    names = {s: "state_%s_%s" % (str(s[0]).replace("-", "m"), s[1]) for s in ordered}
    glyph_order = [".notdef", "seed"] + list(raw.values()) + list(names.values())
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap({ord("^"): "seed", **{ord(c): n for c, n in raw.items()}})
    blank = TTGlyphPen(None).glyph()
    fb.setupGlyf({n: blank for n in glyph_order})
    fb.setupHorizontalMetrics({n: (500, 0) for n in glyph_order})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    fb.setupNameTable({"familyName": "Enemy Event Experiment", "styleName": "Regular",
                       "uniqueFontIdentifier": "EnemyEventExperiment-1",
                       "fullName": "Enemy Event Experiment", "psName": "EnemyEventExperiment",
                       "version": "Version 1.000", "copyright": "Copyright 2026 Scott Ratchford. MIT."})
    fb.setupPost(keepGlyphNames=True)
    fb.setupMaxp()
    lines = ["languagesystem DFLT dflt;", "languagesystem latn dflt;"]
    # One contextual pass carries the state from each command into the next.
    for i, c in enumerate(commands):
        for j, s in enumerate(ordered):
            lines.append(f"lookup L{i}_{j} {{ sub {raw[c]} by {names[s]}; }} L{i}_{j};")
    lines.append("lookup Step {")
    for n, s in [("seed", initial)] + [(names[s], s) for s in ordered]:
        for i, c in enumerate(commands):
            target = step(s, c)
            lines.append(f" sub {n} {raw[c]}' lookup L{i}_{ordered.index(target)};")
    lines += ["} Step;", "feature calt { lookup Step; } calt;"]
    addOpenTypeFeaturesFromString(fb.font, "\n".join(lines))
    fb.font.recalcTimestamp = False
    fb.font["head"].created = fb.font["head"].modified = 3406620153
    fb.save(path)
    return ordered


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output")
    build(p.parse_args().output)
