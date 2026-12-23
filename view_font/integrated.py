#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Compile bounded movement and the E1M1 column probe into one GSUB font."""
import argparse
import math
import sys
from pathlib import Path

from fontTools.colorLib.builder import buildCOLR, buildCPAL
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder

from view import ROOT, N, W, HEIGHT, HORIZON, hit, load, rect
sys.path.insert(0, str(ROOT / 'motion_font'))
from model import COMMANDS, LIMIT, inputs, step  # independent MIT source; reads upstream table


def graph():
    initial, trig = inputs()
    layers = [{initial: 'state0_0'}]
    edges = []
    for tick in range(LIMIT):
        following, rules = {}, []
        for state, name in layers[-1].items():
            for command in COMMANDS:
                result = step(state, command, trig)
                if result not in following:
                    following[result] = f'state{tick+1}_{len(following)}'
                rules.append((name, f'cmd{ord(command)}', following[result]))
        layers.append(following)
        edges.append(rules)
    return initial, trig, layers, edges


def project(position, angle, walls, ci):
    x, y = (v / 65536 for v in position)
    theta = math.radians(angle)
    k = 1 - 2 * (ci + .5) / N
    direction = (math.cos(theta) - k * math.sin(theta), math.sin(theta) + k * math.cos(theta))
    result = hit((x, y), direction, walls)
    if result is None:
        return (0, 0)
    distance, _, floor, ceiling = result
    def clip(v): return max(0, min(HEIGHT, round(v)))
    return (clip(HORIZON + (floor - 41) * (N / 2) * W / distance),
            clip(HORIZON + (ceiling - 41) * (N / 2) * W / distance))


def build(path):
    initial, trig, layers, edges = graph()
    spawn, walls = load(ROOT / 'DOOM1.WAD')
    assert initial[:2] == (spawn[0] << 16, spawn[1] << 16)
    positions = sorted({state[:2] for layer in layers for state in layer})
    pos_index = {pos: i for i, pos in enumerate(positions)}
    # Selectors encode only coordinates and column number, not momentum or transcript.
    mapping = {(i, c): project(pos, spawn[2], walls, c)
               for i, pos in enumerate(positions) for c in range(N)}
    shapes = sorted(set(mapping.values()))
    shape_name = {s: 'wall_%03d_%03d' % s for s in shapes}
    states = [name for layer in layers for name in layer.values()]
    coords = [f'pos{i}' for i in range(len(positions))]
    selectors = [f'pick{i}_{c}' for i in range(len(positions)) for c in range(N)]
    names = (['.notdef', 'sky', 'floor'] + [f'cmd{ord(c)}' for c in COMMANDS]
             + states + coords + selectors + list(shape_name.values()))
    glyphs = {name: rect(0, 0, 0, 0) for name in names}
    glyphs['sky'] = rect(0, HORIZON, W, HEIGHT)
    glyphs['floor'] = rect(0, 0, W, HORIZON)
    # Visible missing-glyph outline makes unsupported characters less misleading.
    glyphs['.notdef'] = rect(0, 0, W, HEIGHT)
    for (bottom, top), name in shape_name.items():
        glyphs[name] = rect(0, bottom, W, top)
    fb = FontBuilder(1024, isTTF=True)
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap({ord('^'): 'state0_0', **{ord(c): f'cmd{ord(c)}' for c in COMMANDS}})
    fb.setupGlyf(glyphs)
    metrics = {name: (0, 0) for name in names}
    for name in shape_name.values(): metrics[name] = (W, 0)
    # A fifth supported command remains unconsumed and is visible after the view.
    for c in COMMANDS:
        name = f'cmd{ord(c)}'
        metrics[name] = (W, 0)
        glyphs[name] = rect(4, 0, W-4, 30)
    fb.setupGlyf(glyphs)
    metrics['.notdef'] = (W, 0)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=HEIGHT, descent=0)
    fb.setupNameTable({'familyName': 'E1M1 Integrated Probe', 'styleName': 'Regular',
                       'uniqueFontIdentifier': 'E1M1 Integrated Probe 1',
                       'fullName': 'E1M1 Integrated Probe Regular', 'psName': 'E1M1IntegratedProbe'})
    fb.setupOS2(sTypoAscender=HEIGHT, sTypoDescender=0, usWinAscent=HEIGHT, usWinDescent=0)
    fb.setupPost(); fb.setupMaxp()
    fea = ['languagesystem DFLT dflt;', 'languagesystem latn dflt;', 'feature liga {']
    for i, rules in enumerate(edges):
        fea.append(f'lookup tick{i} {{')
        fea.extend(f'sub {a} {b} by {c};' for a, b, c in rules)
        fea.append(f'}} tick{i};')
    fea.append('lookup position {')
    for layer in layers:
        for state, name in layer.items():
            fea.append(f'sub {name} by pos{pos_index[state[:2]]};')
    fea.append('} position;')
    fea.append('lookup expand {')
    for i in range(len(positions)):
        fea.append(f'sub pos{i} by ' + ' '.join(f'pick{i}_{c}' for c in range(N)) + ';')
    fea.append('} expand;')
    fea.append('lookup column {')
    for (i, c), shape in mapping.items():
        fea.append(f'sub pick{i}_{c} by {shape_name[shape]};')
    fea.extend(['} column;', '} liga;'])
    addOpenTypeFeaturesFromString(fb.font, '\n'.join(fea))
    fb.font['COLR'] = buildCOLR({name: [('sky', 0), ('floor', 1), (name, 2)] for name in shape_name.values()}, version=0)
    fb.font['CPAL'] = buildCPAL([[(.12, .16, .19, 1), (.22, .19, .16, 1), (.67, .53, .39, 1)]])
    fb.font['head'].created = fb.font['head'].modified = 2082844800
    fb.font.recalcTimestamp = False
    fb.save(path)
    return initial, trig, layers, positions, mapping, shape_name


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('font', type=Path)
    args = parser.parse_args()
    initial, trig, layers, positions, mapping, shapes = build(args.font)
    print(f'ticks={LIMIT} graph_states={sum(map(len, layers))} coordinates={len(positions)} selectors={len(mapping)} outlines={len(shapes)} bytes={args.font.stat().st_size}')

if __name__ == '__main__': main()
