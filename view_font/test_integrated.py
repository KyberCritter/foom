#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Shape all bounded inputs; compare exact columns, CoreText and optional engine."""
import itertools
import json
import math
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

import uharfbuzz as hb
from fontTools.ttLib import TTFont
from integrated import build, COMMANDS, LIMIT, ROOT, step
from view import hit, load
from check_geometry import reference


def main():
    with tempfile.TemporaryDirectory(prefix='view-integration-') as tmp:
        path = Path(tmp) / 'integrated.ttf'
        initial, trig, layers, positions, mapping, shape_names = build(path)
        spawn, walls = load(ROOT / 'DOOM1.WAD')
        for x, y in positions:
            for c in range(32):
                k = 1 - 2 * (c + .5) / 32
                angle = math.radians(spawn[2])
                direction = (math.cos(angle) - k * math.sin(angle),
                             math.sin(angle) + k * math.cos(angle))
                origin = (x / 65536, y / 65536)
                a, b = hit(origin, direction, walls), reference(origin, direction, walls)
                assert (a is None and b is None) or (a is not None and b is not None and abs(a[0] - b[0]) < 1e-6), (origin, c, a, b)
        print(f'independent ray distance checks={len(positions)*32} mismatches=0')
        tt = TTFont(path)
        font = hb.Font(hb.Face(path.read_bytes()))
        texts = ['^' + ''.join(chars) for n in range(LIMIT + 1)
                 for chars in itertools.product(COMMANDS, repeat=n)]
        results = {}
        for text in texts:
            state = initial
            for c in text[1:]: state = step(state, c, trig)
            pi = positions.index(state[:2])
            expected = [tt.getGlyphID(shape_names[mapping[pi, c]]) for c in range(32)]
            def shape():
                buf = hb.Buffer(); buf.add_str(text); buf.guess_segment_properties()
                hb.shape(font, buf, {'liga': True})
                return [g.codepoint for g in buf.glyph_infos]
            actual = shape()
            assert actual == expected, (text, actual, expected)
            assert actual == shape(), text
            results[text] = actual
        different = sum(a != b for a, b in zip(results['^w'], results['^w..']))
        assert different > 0
        print(f'HarfBuzz prefixes={len(texts)} exact_columns={len(texts)*32} mismatches=0 fresh_reshape_mismatches=0')
        print(f'^w vs ^w.. changed_columns={different}')
        buf = hb.Buffer(); buf.add_str('^wwwww'); buf.guess_segment_properties(); hb.shape(font, buf)
        assert len(buf.glyph_infos) == 33 and buf.glyph_infos[-1].codepoint == tt.getGlyphID('cmd119')
        print('fifth_tick=unconsumed visible_command_marker')
        if os.uname().sysname == 'Darwin':
            p = subprocess.run(['swift', str(ROOT / 'motion_font/coretext.swift'), str(path), *texts],
                               text=True, capture_output=True, check=True)
            rows = [json.loads(line) for line in p.stdout.splitlines()]
            assert len(rows) == len(texts)
            bad = sum(row != results[text] for text, row in zip(texts, rows))
            print(f'CoreText prefixes={len(rows)} exact_columns={len(rows)*32} mismatches={bad}')
            assert not bad
        command = os.environ.get('MOTION_ORACLE')
        if command:
            cases = ('', 'w..', 's..', 'wwww', 'wsws', '.fw.', 'ssss', 'w.s.')
            checked = 0
            for text in cases:
                p = subprocess.run(shlex.split(command) + [text], check=True, text=True, capture_output=True)
                frames = [json.loads(line) for line in p.stdout.splitlines()]
                assert len(frames) == len(text) + 1
                state = initial
                for tick, frame in enumerate(frames):
                    if tick: state = step(state, text[tick-1], trig)
                    assert list(state) == [frame[k] for k in ('x', 'y', 'momx', 'momy')], (text, tick, state, frame)
                    # Compare the font's columns to the engine coordinate, not to a transcript table.
                    pi = positions.index((frame['x'], frame['y']))
                    expect = [tt.getGlyphID(shape_names[mapping[pi, c]]) for c in range(32)]
                    assert results['^' + text[:tick]] == expect
                    checked += 1
            print(f'engine_oracle transcripts={len(cases)} prefix_checks={checked} state_mismatches=0 column_mismatches=0')
        else:
            print('engine_oracle=SKIPPED (set MOTION_ORACLE)')
        if os.uname().sysname == 'Darwin':
            subprocess.run(['swift', str(Path(__file__).with_name('raster.swift')), str(path)], check=True)

if __name__ == '__main__': main()
