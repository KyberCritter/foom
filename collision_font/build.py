#!/usr/bin/env python3
"""Compile an exact fixed-point, single-door candidate predicate into GSUB.

Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE. The temporary output
contains local WAD-derived thresholds and is not a redistributable asset.
"""
import argparse
from itertools import product
from pathlib import Path
import sys
sys.dont_write_bytecode = True
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from model import fixture

# Comparison codes 0/1/2 represent less/equal/greater. Once a more
# significant bit differs, later bits cannot change the result.
def compare(code, bit, constant):
    return code if code != 1 else (0 if bit < constant else 2 if bit > constant else 1)


def xname(i, a, b, c):
    return f'x{i}_{a}{b}{c}'


def hname(i, position, clearance, maximum):
    return f'h{i}_{position}{clearance}{maximum}'


def decision_glyph(kind):
    p = TTGlyphPen(None)
    def rect(x1, y1, x2, y2):
        p.moveTo((x1, y1)); p.lineTo((x1, y2)); p.lineTo((x2, y2)); p.lineTo((x2, y1)); p.closePath()
    if kind == 'accept':
        rect(80, 150, 150, 300); rect(150, 150, 220, 220); rect(220, 150, 290, 450)
    elif kind == 'reject':
        rect(80, 100, 150, 450); rect(220, 100, 290, 450); rect(150, 250, 220, 300)
    else:
        rect(80, 350, 290, 420); rect(220, 250, 290, 350); rect(150, 170, 220, 250); rect(150, 90, 220, 140)
    return p.glyph()


def build(output):
    f = fixture()
    comparisons = list(product(range(3), repeat=3))
    height_states = list(product(range(3), repeat=3)) # position class, clearance cmp, max cmp
    xnames = [xname(i, *s) for i in range(33) for s in comparisons]
    hnames = [hname(i, *s) for i in range(8) for s in height_states]
    names = ['.notdef', 'bit0', 'bit1', 'height0', 'height1', 'accept', 'reject', 'unsupported'] + xnames + hnames
    blank = TTGlyphPen(None).glyph()
    glyphs = {n: blank for n in names}
    for name in ('accept', 'reject', 'unsupported'):
        glyphs[name] = decision_glyph(name)
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap({ord('^'): xname(0, 1, 1, 1), ord('a'): 'bit0', ord('b'): 'bit1',
                          ord('c'): 'height0', ord('d'): 'height1'})
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics({name: (500, 0) for name in names})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({'familyName': 'E1M1 Collision Predicate', 'styleName': 'Regular',
                       'uniqueFontIdentifier': 'E1M1 Collision Predicate 1',
                       'fullName': 'E1M1 Collision Predicate Regular', 'psName': 'E1M1CollisionPredicate',
                       'version': 'Version 1.000', 'copyright': 'Copyright (c) 2026 Scott Ratchford. MIT.'})
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    fb.setupPost(keepGlyphNames=True); fb.setupMaxp()
    rules = ['languagesystem DFLT dflt;', 'languagesystem latn dflt;', 'feature liga {']
    constants = (f.min_x, f.contact_boundary, f.max_x)
    for i in range(32):
        rules.append(f'lookup X{i} {{')
        bits = [(n >> (31-i)) & 1 for n in constants]
        for s in comparisons:
            for b in range(2):
                target = tuple(compare(c, b, k) for c, k in zip(s, bits))
                rules.append(f' sub {xname(i,*s)} bit{b} by {xname(i+1,*target)};')
        rules.append(f'}} X{i};')
    rules.append('lookup XClass {')
    for a,b,c in comparisons:
        position = 0 if a == 0 or c == 2 else 1 if b != 2 else 2
        rules.append(f' sub {xname(32,a,b,c)} by {hname(0,position,1,1)};')
    rules.append('} XClass;')
    height_threshold = f.floor + f.player_height
    for i in range(7):
        rules.append(f'lookup H{i} {{')
        cbit = (height_threshold >> (6-i)) & 1
        mbit = (f.max_ceiling >> (6-i)) & 1
        for pos, clearance, maximum in height_states:
            for b in range(2):
                target = hname(i+1, pos, compare(clearance, b, cbit), compare(maximum, b, mbit))
                rules.append(f' sub {hname(i,pos,clearance,maximum)} height{b} by {target};')
        rules.append(f'}} H{i};')
    rules.append('lookup Result {')
    for pos, clearance, maximum in height_states:
        result = ('unsupported' if pos == 0 or maximum == 2 else
                  'accept' if pos == 1 or clearance != 0 else 'reject')
        rules.append(f' sub {hname(7,pos,clearance,maximum)} by {result};')
    rules += ['} Result;', '} liga;']
    addOpenTypeFeaturesFromString(fb.font, '\n'.join(rules))
    fb.font['head'].created = fb.font['head'].modified = 2082844800
    fb.font.recalcTimestamp = False
    fb.save(str(output))
    return f

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='temporary output .ttf; contains WAD-derived constants')
    build(parser.parse_args().output)
