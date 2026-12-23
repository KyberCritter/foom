#!/usr/bin/env python3
"""Generate a source-only bounded GSUB movement font. MIT; Scott Ratchford."""
import argparse
import json
from pathlib import Path

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from model import COMMANDS, LIMIT, inputs, step


def build(output):
    initial, trig = inputs()
    # States merge when their numeric values coincide at the same tick.
    layers = [{initial: "state0_0"}]
    edges = []
    for tick in range(LIMIT):
        next_layer = {}
        rules = []
        for state, name in layers[-1].items():
            for command in COMMANDS:
                result = step(state, command, trig)
                if result not in next_layer:
                    next_layer[result] = f"state{tick + 1}_{len(next_layer)}"
                rules.append((name, "cmd_" + str(ord(command)), next_layer[result]))
        layers.append(next_layer)
        edges.append(rules)
    states = {name: list(state) for layer in layers for state, name in layer.items()}
    glyphs = [".notdef"] + ["cmd_" + str(ord(c)) for c in COMMANDS] + list(states)
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(glyphs)
    fb.setupCharacterMap({ord("^"): "state0_0", **{ord(c): "cmd_" + str(ord(c)) for c in COMMANDS}})
    empty = TTGlyphPen(None).glyph()
    fb.setupGlyf({name: empty for name in glyphs})
    fb.setupHorizontalMetrics({name: (500, 0) for name in glyphs})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "Motion Research", "styleName": "Regular",
                       "uniqueFontIdentifier": "Motion Research 1", "fullName": "Motion Research",
                       "psName": "MotionResearch"})
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    fb.setupPost()
    fb.setupMaxp()
    fea = ["languagesystem DFLT dflt;", "feature liga {"]
    for i, rules in enumerate(edges):
        fea.append(f"lookup tick{i} {{")
        fea.extend(f"sub {a} {b} by {c};" for a, b, c in rules)
        fea.append(f"}} tick{i};")
    fea.append("} liga;")
    addOpenTypeFeaturesFromString(fb.font, "\n".join(fea))
    # Stable timestamps; no generated font or WAD data is checked in.
    fb.font["head"].created = fb.font["head"].modified = 2082844800
    fb.font.recalcTimestamp = False
    fb.save(output)
    Path(str(output) + ".json").write_text(json.dumps({"limit": LIMIT, "states": states}, sort_keys=True) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", help="output .ttf path (metadata written alongside)")
    build(parser.parse_args().output)
