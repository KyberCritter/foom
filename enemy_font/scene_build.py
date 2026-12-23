#!/usr/bin/env python3
"""Build the stationary two-lane GSUB scene; MIT, Scott Ratchford."""
import argparse
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from scene_model import Scene


def build(path):
    scene = Scene()
    weapons = scene.closure(scene.initial_weapon, "f.", scene.weapon_step)
    actors = scene.closure(scene.initial_actor, ("none", "accurate", "spread"), scene.actor_step)
    wn = {w: f"w{i:03d}" for i, w in enumerate(weapons)}
    an = {a: f"a{i:03d}" for i, a in enumerate(actors)}
    order = [".notdef", "seed", "fire", "idle", "wf", "wd", "araw"] + list(wn.values()) + list(an.values())
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap({ord("^"): "seed", ord("f"): "fire", ord("."): "idle"})
    blank = TTGlyphPen(None).glyph()
    fb.setupGlyf({name: blank for name in order})
    fb.setupHorizontalMetrics({name: (500 if name in ("seed", "fire", "idle") or name.startswith("w") else 0, 0) for name in order})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    fb.setupNameTable({"familyName": "Stationary Enemy Scene", "styleName": "Regular",
                       "uniqueFontIdentifier": "StationaryEnemyScene-1",
                       "fullName": "Stationary Enemy Scene", "psName": "StationaryEnemyScene",
                       "version": "Version 1.000", "copyright": "Copyright 2026 Scott Ratchford. MIT."})
    fb.setupPost(keepGlyphNames=True)
    fb.setupMaxp()
    lines = ["languagesystem DFLT dflt;", "languagesystem latn dflt;",
             "lookup Expand {",
             f" sub seed by {wn[scene.initial_weapon]} {an[scene.initial_actor]};",
             " sub fire by wf araw;", " sub idle by wd araw;", "} Expand;",
             f"@actor_input = [araw {an[scene.initial_actor]}];"]
    # W prev, actor placeholder, W input. The first pass visits every tick in
    # order; actor placeholders are replaced only in the later actor pass.
    for i, w in enumerate(weapons):
        for ch, raw in (("f", "wf"), (".", "wd")):
            target = wn[scene.weapon_step(w, ch)]
            lines.append(f"lookup W{i}_{raw} {{ sub {raw} by {target}; }} W{i}_{raw};")
    lines.append("lookup Weapon {")
    for i, w in enumerate(weapons):
        for ch, raw in (("f", "wf"), (".", "wd")):
            lines.append(f" sub {wn[w]} @actor_input {raw}' lookup W{i}_{raw};")
    lines.append("} Weapon;")
    for shot in ("none", "accurate", "spread"):
        group = [wn[w] for w in weapons if w[2] == shot]
        lines.append(f"@{shot} = [{' '.join(group)}];")
    # A prev, the newly computed W, A input. This runs left to right and the
    # actor glyph carries health, phase, timer and the shared isolated index.
    for i, actor in enumerate(actors):
        for shot in ("none", "accurate", "spread"):
            target = an[scene.actor_step(actor, shot)]
            lines.append(f"lookup A{i}_{shot} {{ sub araw by {target}; }} A{i}_{shot};")
    lines.append("lookup Actor {")
    for i, actor in enumerate(actors):
        for shot in ("none", "accurate", "spread"):
            lines.append(f" sub {an[actor]} @{shot} araw' lookup A{i}_{shot};")
    lines += ["} Actor;", "feature calt { lookup Expand; lookup Weapon; lookup Actor; } calt;"]
    addOpenTypeFeaturesFromString(fb.font, "\n".join(lines))
    fb.font.recalcTimestamp = False
    fb.font["head"].created = fb.font["head"].modified = 3406620153
    fb.save(str(path))
    return scene, weapons, actors


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output")
    build(parser.parse_args().output)
