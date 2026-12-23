#!/usr/bin/env python3
"""Compile the locally derived door machine into standard OpenType GSUB.

Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE. No WAD bytes are copied
into the source tree; the output incorporates WAD-derived dimensions.
"""
import argparse
import sys
from pathlib import Path
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
sys.dont_write_bytecode = True
from model import parameters, start, states, step


def rect(pen, x1, y1, x2, y2):
    if x2 <= x1 or y2 <= y1:
        return
    pen.moveTo((x1, y1)); pen.lineTo((x1, y2)); pen.lineTo((x2, y2)); pen.lineTo((x2, y1)); pen.closePath()


def glyph(command, state=None, params=None):
    pen = TTGlyphPen(None)
    # Simple original linework for typed controls. Only the final command has
    # a door illustration; earlier state glyphs become these ordinary tags.
    if command == 'u':
        rect(pen, 40, 110, 80, 370); rect(pen, 80, 110, 200, 150); rect(pen, 200, 110, 240, 370)
    elif command == '.':
        rect(pen, 110, 110, 180, 180)
    elif command == '^':
        rect(pen, 40, 270, 90, 310); rect(pen, 90, 310, 140, 350); rect(pen, 140, 270, 190, 310)
    if state is not None:
        mode, height, timer, held = state
        # Door outline and solid slab move upward as ceiling height increases.
        rect(pen, 350, 100, 375, 725); rect(pen, 825, 100, 850, 725); rect(pen, 350, 700, 850, 725)
        y = 100 + (height-params.floor)*600//(params.top-params.floor)
        rect(pen, 390, y, 810, 700)
        if mode == 'hold':
            rect(pen, 390, 40, 390 + timer*420//params.wait, 65)
    return pen.glyph()


def build(output, projection=None):
    p = parameters()
    ordered = states(p)
    numbers = {state: i for i, state in enumerate(ordered)}
    state_names = [f'st{i:04d}' for i in range(len(ordered))]
    allnames = ['.notdef', 'seed', 'raw_u', 'raw_dot', 'shown_seed', 'shown_u', 'shown_dot'] + state_names
    blank = TTGlyphPen(None).glyph()
    glyphs = {'.notdef': blank, 'seed': glyph('^', start(p), p),
              'raw_u': glyph('u'), 'raw_dot': glyph('.'),
              'shown_seed': glyph('^'), 'shown_u': glyph('u'), 'shown_dot': glyph('.')}
    for name, state in zip(state_names, ordered):
        glyphs[name] = glyph('u' if state[3] else '.', state, p)
    metrics = {name: (1000 if name == 'seed' or name.startswith('st') else 300, 0) for name in allnames}
    if projection is not None:
        projection.add_glyphs(allnames, glyphs, metrics)
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(allnames)
    fb.setupCharacterMap({ord('^'): 'seed', ord('u'): 'raw_u', ord('.'): 'raw_dot'})
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=800, descent=-100)
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-100, usWinAscent=800, usWinDescent=100)
    fb.setupNameTable({'familyName': 'Door State Experiment', 'styleName': 'Regular',
                       'uniqueFontIdentifier': 'DoorStateExperiment-1',
                       'fullName': 'Door State Experiment Regular', 'psName': 'DoorStateExperiment-Regular',
                       'version': 'Version 1.000', 'copyright': 'Copyright (c) 2026 Scott Ratchford. MIT.'})
    fb.setupPost(keepGlyphNames=True)
    fb.setupMaxp()
    lines = ['languagesystem DFLT dflt;', 'languagesystem latn dflt;']
    lines.append('@allstates = [seed ' + ' '.join(state_names) + '];')
    dot_names = [name for name, state in zip(state_names, ordered) if not state[3]]
    u_names = [name for name, state in zip(state_names, ordered) if state[3]]
    lines += ['@dots = [' + ' '.join(dot_names) + '];', '@uses = [' + ' '.join(u_names) + '];']
    # Nested single substitutions: contextual Step matches the previous state
    # and next raw character; HarfBuzz processes successive characters in one
    # left-to-right lookup, not one compiled pass or frame per tick.
    for i in range(len(ordered)):
        for label, raw in [('u', 'raw_u'), ('dot', 'raw_dot')]:
            lines += [f'lookup Set_{label}_{i} {{ sub {raw} by {state_names[i]}; }} Set_{label}_{i};']
    lines.append('lookup Step {')
    for name, state in [('seed', start(p))] + list(zip(state_names, ordered)):
        for command, label in [('u', 'u'), ('.', 'dot')]:
            target = numbers[step(p, state, command)]
            lines.append(f'  sub {name} raw_{label}\' lookup Set_{label}_{target};')
    lines.append('} Step;')
    lines.append('lookup HideSeed { sub seed by shown_seed; } HideSeed;')
    lines.append('lookup HideDot {')
    lines += [f'  sub {name} by shown_dot;' for name in dot_names]
    lines.append('} HideDot;')
    lines.append('lookup HideUse {')
    lines += [f'  sub {name} by shown_u;' for name in u_names]
    lines.append('} HideUse;')
    lines += ['lookup Finalize {',
              "  sub seed' lookup HideSeed @allstates;",
              "  sub @dots' lookup HideDot @allstates;",
              "  sub @uses' lookup HideUse @allstates;",
              '} Finalize;']
    if projection is not None:
        lines.extend(projection.feature_lines(state_names, ordered, start(p)))
    lines.append('feature calt { lookup Step; lookup Finalize;' +
                 (' lookup HeightState; lookup BroadcastHeight; lookup ProjectColumn;' if projection else '') +
                 ' } calt;')
    addOpenTypeFeaturesFromString(fb.font, '\n'.join(lines))
    if projection is not None:
        projection.add_color(fb.font)
    fb.font.recalcTimestamp = False
    fb.font['head'].created = 3406620153
    fb.font['head'].modified = 3406620153
    # Deliberately require an explicit path; output contains WAD-derived data.
    fb.save(str(output))
    return p, ordered

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='temporary output .ttf path (contains WAD-derived dimensions)')
    args = parser.parse_args()
    build(args.output)
