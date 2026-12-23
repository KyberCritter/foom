#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Compile a finite E1M1 line-of-sight experiment into standard OpenType."""
import argparse
import math
import struct
from pathlib import Path
from fontTools.fontBuilder import FontBuilder
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.colorLib.builder import buildCOLR, buildCPAL
import uharfbuzz as hb

ROOT = Path(__file__).resolve().parent.parent
N = 32
# Each position and heading is independently encoded, but repeated per column.
POSITIONS = [(dx, dy) for dy in (-16, 0, 16) for dx in (-16, 0, 16)]
HEADINGS = list(range(0, 360, 45))
PBASE, HBASE, CBASE = 0xE000, 0xE100, 0xE200
W, HEIGHT, HORIZON = 32, 512, 256


def records(blob, fmt):
    size = struct.calcsize(fmt)
    if len(blob) % size:
        raise ValueError('truncated WAD record')
    return list(struct.iter_unpack(fmt, blob))


def wad_lumps(path):
    data = path.read_bytes()
    magic, count, offset = struct.unpack_from('<4sii', data)
    if magic not in (b'IWAD', b'PWAD'):
        raise ValueError('not a WAD')
    directory = records(data[offset:offset + 16 * count], '<ii8s')
    start = next(i for i, (_, _, name) in enumerate(directory) if name.rstrip(b'\0') == b'E1M1')
    lumps = {}
    for off, length, name in directory[start + 1:]:
        name = name.rstrip(b'\0').decode('ascii')
        if name not in ('THINGS', 'LINEDEFS', 'SIDEDEFS', 'VERTEXES', 'SEGS', 'SSECTORS', 'NODES', 'SECTORS', 'REJECT', 'BLOCKMAP'):
            break
        lumps[name] = data[off:off + length]
    return lumps


def load(path):
    lumps = wad_lumps(path)
    things = records(lumps['THINGS'], '<hhhhh')
    spawn = next(t for t in things if t[3] == 1)
    vertices = records(lumps['VERTEXES'], '<hh')
    sides = records(lumps['SIDEDEFS'], '<hh8s8s8sH')
    sectors = records(lumps['SECTORS'], '<hh8s8shhh')
    lines = records(lumps['LINEDEFS'], '<HHHHHHH')
    # Only one-sided walls. Two-sided linedefs are treated as transparent;
    # doors and height steps are not modeled.
    walls = []
    for idx, (a, b, flags, typ, tag, front, back) in enumerate(lines):
        if back == 0xffff and front != 0xffff:
            floor, ceiling = sectors[sides[front][-1]][:2]
            walls.append((idx, vertices[a], vertices[b], floor, ceiling))
    return spawn, walls


def hit(origin, direction, walls):
    """Ray/segment intersections using 2-D cross products, nearest positive t."""
    ox, oy = origin
    dx, dy = direction
    best = None
    for idx, (ax, ay), (bx, by), floor, ceil in walls:
        sx, sy = bx - ax, by - ay
        den = dx * sy - dy * sx
        if abs(den) < 1e-10:
            continue
        qx, qy = ax - ox, ay - oy
        t = (qx * sy - qy * sx) / den
        u = (qx * dy - qy * dx) / den
        if t > 1e-7 and -1e-9 <= u <= 1 + 1e-9 and (best is None or t < best[0]):
            best = (t, idx, floor, ceil)
    return best


def column(spawn, walls, pi, hi, ci):
    # Camera plane is perpendicular to heading; 90-degree horizontal FOV.
    x, y = spawn[:2]
    ox, oy = POSITIONS[pi]
    angle = math.radians(HEADINGS[hi])
    f = (math.cos(angle), math.sin(angle))
    k = (1 - 2 * (ci + .5) / N)
    ray = (f[0] - k * f[1], f[1] + k * f[0])
    result = hit((x + ox, y + oy), ray, walls)
    if result is None:
        return (0, 0), None
    dist, index, floor, ceil = result
    # Camera height is fixed at 41 above spawn floor, assumed zero in this probe.
    # Vertical scale is square pixels when viewport is 32 columns wide.
    bottom = round(HORIZON + (floor - 41) * (N / 2) * W / dist)
    top = round(HORIZON + (ceil - 41) * (N / 2) * W / dist)
    bottom = max(0, min(HEIGHT, bottom))
    top = max(0, min(HEIGHT, top))
    return (bottom, top), (dist, index)


def rect(x0, y0, x1, y1):
    p = TTGlyphPen(None)
    if x1 > x0 and y1 > y0:
        p.moveTo((x0, y0)); p.lineTo((x1, y0)); p.lineTo((x1, y1)); p.lineTo((x0, y1)); p.closePath()
    return p.glyph()


def build(wad, output):
    spawn, walls = load(wad)
    # Quantized vertical edges limit the number of reusable outlines.
    def quant(n): return max(0, min(HEIGHT, round(n / 8) * 8))
    columns = {}
    for pi in range(len(POSITIONS)):
        for hi in range(len(HEADINGS)):
            for ci in range(N):
                (b, t), _ = column(spawn, walls, pi, hi, ci)
                columns[pi, hi, ci] = (quant(b), quant(t))
    shapes = sorted(set(columns.values()))
    shape_names = {s: 'wall_%03d_%03d' % s for s in shapes}
    names = ['.notdef', 'sky', 'floor'] + [f'p{i}' for i in range(len(POSITIONS))] + [f'h{i}' for i in range(len(HEADINGS))] + [f'c{i}' for i in range(N)] + list(shape_names.values())
    glyphs = {name: rect(0, 0, 0, 0) for name in names}
    glyphs['sky'] = rect(0, HORIZON, W, HEIGHT)
    glyphs['floor'] = rect(0, 0, W, HORIZON)
    for (b, t), name in shape_names.items():
        glyphs[name] = rect(0, b, W, t)
    fb = FontBuilder(1024, isTTF=True)
    fb.setupGlyphOrder(names)
    cmap = {PBASE+i: f'p{i}' for i in range(len(POSITIONS))}
    cmap.update({HBASE+i: f'h{i}' for i in range(len(HEADINGS))})
    cmap.update({CBASE+i: f'c{i}' for i in range(N)})
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics({name: (W if name in shape_names.values() or name.startswith('c') else 0, 0) for name in names})
    fb.setupHorizontalHeader(ascent=HEIGHT, descent=0)
    fb.setupNameTable({'familyName': 'E1M1 Column Probe', 'styleName': 'Regular', 'uniqueFontIdentifier': 'E1M1 Column Probe', 'fullName': 'E1M1 Column Probe Regular', 'psName': 'E1M1ColumnProbe'})
    fb.setupOS2(sTypoAscender=HEIGHT, sTypoDescender=0, usWinAscent=HEIGHT, usWinDescent=0)
    fb.setupPost(); fb.setupMaxp()
    rules = ['languagesystem DFLT dflt;', 'languagesystem latn dflt;', 'feature liga {']
    for (pi, hi, ci), shape in columns.items():
        rules.append(f' sub p{pi} h{hi} c{ci} by {shape_names[shape]};')
    rules.append('} liga;')
    addOpenTypeFeaturesFromString(fb.font, '\n'.join(rules))
    # Wall fallback outlines remain usable when COLR is unsupported.
    fb.font['COLR'] = buildCOLR({name: [('sky', 0), ('floor', 1), (name, 2)] for name in shape_names.values()}, version=0)
    fb.font['CPAL'] = buildCPAL([[(0.12, 0.16, 0.19, 1), (0.22, 0.19, 0.16, 1), (0.67, 0.53, 0.39, 1)]])
    fb.save(output)
    return spawn, walls, columns, shape_names


def text(pi, hi):
    return ''.join(chr(PBASE + pi) + chr(HBASE + hi) + chr(CBASE + i) for i in range(N))


def verify(path, columns, names):
    data = path.read_bytes()
    face = hb.Face(data); font = hb.Font(face)
    from fontTools.ttLib import TTFont
    tt = TTFont(path)
    mismatches = 0
    for pi in range(len(POSITIONS)):
        for hi in range(len(HEADINGS)):
            buf = hb.Buffer(); buf.add_str(text(pi, hi)); buf.guess_segment_properties()
            hb.shape(font, buf, {'liga': True})
            got = [g.codepoint for g in buf.glyph_infos]
            want = [tt.getGlyphID(names[columns[pi, hi, ci]]) for ci in range(N)]
            mismatches += got != want
    print(f'HarfBuzz states=72 columns=2304 mismatches={mismatches}')
    if mismatches: raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--wad', type=Path, default=ROOT / 'DOOM1.WAD')
    parser.add_argument('--font', type=Path, required=True)
    parser.add_argument('--sample', type=Path, help='write one UTF-8 sample, spawn looking east')
    parser.add_argument('--coretext-cases', type=Path, help='write CoreText test cases')
    args = parser.parse_args()
    spawn, walls, columns, names = build(args.wad, args.font)
    print(f'spawn={spawn[:3]} positions={len(POSITIONS)} headings={len(HEADINGS)} columns={N} walls={len(walls)} reusable_shapes={len(names)} font_bytes={args.font.stat().st_size}')
    verify(args.font, columns, names)
    if args.sample: args.sample.write_text(text(4, 0), encoding='utf8')
    if args.coretext_cases:
        from fontTools.ttLib import TTFont
        font = TTFont(args.font)
        rows = []
        for pi in range(len(POSITIONS)):
            for hi in range(len(HEADINGS)):
                chars = [ord(c) for c in text(pi, hi)]
                ids = [font.getGlyphID(names[columns[pi, hi, i]]) for i in range(N)]
                rows.append(' '.join(map(str, chars + ids)))
        args.coretext_cases.write_text('\n'.join(rows) + '\n')


if __name__ == '__main__': main()
