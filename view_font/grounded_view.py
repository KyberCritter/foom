#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Compose the read-only grounded GSUB with a bounded Y-bit viewport."""
import argparse
import sys
from pathlib import Path

from fontTools.colorLib.builder import buildCOLR, buildCPAL
from fontTools.pens.ttGlyphPen import TTGlyphPen
from view import ROOT, N, W, HEIGHT, HORIZON, load, rect
from sector import load_map, project

sys.path.insert(0, str(ROOT / 'motion_font'))
import grounded

BIN_BITS = 6
SHIFT = 17  # six low bits of floor(signed Y / 2 map units)
BINS = 1 << BIN_BITS


def bin_index(y):
    return (y >> SHIFT) & (BINS - 1)


def bin_center_y(spawn_y, index):
    """Representative center in the 128-unit window around the spawn bin."""
    base = spawn_y >> SHIFT
    delta = ((index - (base & (BINS - 1)) + BINS // 2) % BINS) - BINS // 2
    return ((base + delta) << SHIFT) + (1 << (SHIFT - 1))


def build(path):
    spawn, _ = load(ROOT / 'DOOM1.WAD')
    world = load_map(ROOT / 'DOOM1.WAD')
    x0, y0 = spawn[0] << 16, spawn[1] << 16
    centers = [bin_center_y(y0, i) for i in range(BINS)]
    mapping = {(i, c): project(world, (x0, centers[i]), spawn[2], c)[0]
               for i in range(BINS) for c in range(N)}
    shapes = sorted(set(mapping.values()))
    shape_names = {shape: f'viewwall{i}' for i, shape in enumerate(shapes)}
    bins = [f'viewbin{i}' for i in range(BINS)]
    selectors = [f'viewpick{i}_{c}' for i in range(BINS) for c in range(N)]
    added = ['viewsky', 'viewfloor'] + bins + selectors + list(shape_names.values())
    original = grounded.addOpenTypeFeaturesFromString

    def compose(font, fea):
        # grounded supplies the complete in-font arithmetic program unchanged;
        # extend its font and append lookups after its last movement lookup.
        order = font.getGlyphOrder() + added
        font.setGlyphOrder(order)
        glyf, hmtx = font['glyf'], font['hmtx']
        for glyph in font.getGlyphOrder():
            hmtx.metrics[glyph] = (0, 0)
        for glyph in added:
            glyf.glyphs[glyph] = rect(0, 0, 0, 0)
            hmtx.metrics[glyph] = (0, 0)
        glyf.glyphs['viewsky'] = rect(0, HORIZON, W, HEIGHT)
        glyf.glyphs['viewfloor'] = rect(0, 0, W, HORIZON)
        for shape, name in shape_names.items():
            pen = TTGlyphPen(None)
            for bottom, top in shape:
                pen.moveTo((0, bottom)); pen.lineTo((W, bottom))
                pen.lineTo((W, top)); pen.lineTo((0, top)); pen.closePath()
            glyf.glyphs[name] = pen.glyph()
            hmtx.metrics[name] = (W, 0)
        # Unsupported and over-budget characters remain visible after the view.
        for name in ('w', 's', 'idle', 'fire', '.notdef'):
            hmtx.metrics[name] = (W, 0)
            glyf.glyphs[name] = rect(4, 0, W - 4, 30 if name != '.notdef' else HEIGHT)
        font['maxp'].numGlyphs = len(order)
        font['head'].unitsPerEm = 1024
        font['hhea'].ascent, font['hhea'].descent = HEIGHT, 0
        font['OS/2'].sTypoAscender, font['OS/2'].sTypoDescender = HEIGHT, 0
        font['OS/2'].usWinAscent, font['OS/2'].usWinDescent = HEIGHT, 0
        names = font['name']
        for ident, value in ((1, 'E1M1 Grounded View'), (3, 'E1M1 Grounded View 1'),
                             (4, 'E1M1 Grounded View Regular'), (6, 'E1M1GroundedView')):
            names.setName(value, ident, 3, 1, 0x409)
            names.setName(value, ident, 1, 0, 0)
        extra = ['lookup viewclass {', 'lookupflag IgnoreMarks;']
        prefix = ' '.join(['@K @V'] * SHIFT)
        for i in range(BINS):
            bits = ' '.join('@K @X' + str((i >> bit) & 1) for bit in range(BIN_BITS))
            extra.append(f'sub ay\' {prefix} {bits} by viewbin{i};')
        extra += ['} viewclass;', 'lookup viewexpand {']
        for i in range(BINS):
            extra.append(f'sub viewbin{i} by ' + ' '.join(f'viewpick{i}_{c}' for c in range(N)) + ';')
        extra += ['} viewexpand;', 'lookup viewcolumn {']
        for (i, c), shape in mapping.items():
            extra.append(f'sub viewpick{i}_{c} by {shape_names[shape]};')
        extra += ['} viewcolumn;']
        marker = '} liga;'
        if fea.count(marker) != 1:
            raise ValueError('unexpected grounded feature structure')
        original(font, fea.replace(marker, '\n'.join(extra) + '\n' + marker))
        font['COLR'] = buildCOLR({name: [('viewsky', 0), ('viewfloor', 1), (name, 2)] for name in shape_names.values()}, version=0)
        font['CPAL'] = buildCPAL([[(.12, .16, .19, 1), (.22, .19, .16, 1), (.67, .53, .39, 1)]])

    grounded.addOpenTypeFeaturesFromString = compose
    try:
        grounded.build(path, ticks=8)
    finally:
        grounded.addOpenTypeFeaturesFromString = original
    return centers, mapping, shape_names


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('font', type=Path)
    args = parser.parse_args()
    centers, mapping, shapes = build(args.font)
    print(f'ticks=8 bins={len(centers)} selectors={len(mapping)} outlines={len(shapes)} bytes={args.font.stat().st_size}')

if __name__ == '__main__': main()
