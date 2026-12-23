#!/usr/bin/env python3
"""Compare live engine door heights and shaped fixed-camera projected columns."""
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
import uharfbuzz as hb
from fontTools.ttLib import TTFont
from build import build as build_schematic
from model import ROOT, start, step
from projection import CAMERA_PREFIX, N, W, build_projected, height_to_columns, load_map, project

CASES = [
    'u' + '.'*230,                 # automatic open/hold/close
    '..u' + '.'*230,              # delayed activation
    'uu' + '.'*230,               # held use
    'u' + '.'*10 + 'u' + '.'*60,  # reverse during opening
    'u' + '.'*40 + 'u' + '.'*60,  # close during hold
    'u' + '.'*187 + 'u' + '.'*60, # reopen while closing
]


def main():
    assert hashlib.sha256((ROOT / 'DOOM1.WAD').read_bytes()).hexdigest() == \
        '1d7d43be501e67d927e415e0b8f3e29c3bf33075e859721816f652a526cac771'
    with tempfile.TemporaryDirectory(prefix='door-projection-') as directory:
        root = Path(directory)
        engine_dir = root / 'engine'
        engine_dir.mkdir()
        subprocess.run([str(ROOT / 'oracle/build'), str(engine_dir)], check=True, timeout=120)
        engine = engine_dir / 'oracle'
        path = root / 'door-view.ttf'
        p, ordered, projection = build_projected(path, engine)
        repeat_path = root / 'door-view-repeat.ttf'
        build_schematic(repeat_path, projection=projection)
        assert path.read_bytes() == repeat_path.read_bytes(), 'projected build is not reproducible'
        original_path = root / 'schematic.ttf'
        build_schematic(original_path)
        camera = projection.camera
        position = camera['x'], camera['y']
        angle = camera['angle'] * 360.0 / (1 << 32)
        world = load_map(ROOT / 'DOOM1.WAD')
        assert camera['tick'] == 238 and camera['subsector'] == 3
        assert world.sector_at(position) == 3 and projection.visibility
        center = N // 2
        _, closed_events = project(world, position, angle, center, {4: p.floor})
        _, open_events = project(world, position, angle, center, {4: p.top})
        assert (151, 'closed', 3, 4) in closed_events
        assert (151, 'portal', 3, 4) in open_events
        # Stage has no dependency on command history or the door timer.
        assert projection.mapping == height_to_columns(world, position, angle, projection.heights)
        font = hb.Font(hb.Face(path.read_bytes()))
        tt = TTFont(path)
        original = TTFont(original_path)
        for name in ['seed'] + [f'st{i:04d}' for i in range(len(ordered))]:
            assert tt['hmtx'].metrics[name] == original['hmtx'].metrics[name]
            assert tt['glyf'][name].compile(tt['glyf']) == original['glyf'][name].compile(original['glyf'])
        names = tt.getGlyphOrder()
        state_index = {state: i for i, state in enumerate(ordered)}

        def shape(text):
            b = hb.Buffer()
            b.add_str(text)
            b.guess_segment_properties()
            hb.shape(font, b, {'calt': True})
            ids = [info.codepoint for info in b.glyph_infos]
            glyphs = [names[gid] for gid in ids]
            placements = []
            x = 0
            for pos in b.glyph_positions:
                placements.append(x + pos.x_offset)
                x += pos.x_advance
                assert pos.y_offset == 0 and pos.y_advance == 0
            return ids, glyphs, placements, [pos.x_advance for pos in b.glyph_positions]

        checked = 0
        coretext_texts = set(['^', '^u', '^u...', '^..u', '^u.u'])
        for commands in CASES:
            process = subprocess.run([str(engine), str(ROOT / 'DOOM1.WAD'), CAMERA_PREFIX + commands],
                                     env={**os.environ, 'ORACLE_OBSERVE': '1'}, text=True,
                                     capture_output=True, check=True, timeout=120)
            frames = [json.loads(line) for line in process.stdout.splitlines()][len(CAMERA_PREFIX):]
            assert len(frames) == len(commands) + 1
            state = start(p)
            for tick, frame in enumerate(frames):
                if tick:
                    state = step(p, state, commands[tick-1])
                height_raw = dict(frame['ceilings_changed']).get(4, p.floor*65536)
                assert state[1]*65536 == height_raw, (tick, state, height_raw)
                assert height_raw % 65536 == 0
                assert frame['playerstate'] == 0 and frame['cheats'] == 0
                text = '^' + commands[:tick]
                ids, glyphs, positions, advances = shape(text)
                assert len(glyphs) == len(text) + N
                expected_schematic = 'seed' if not tick else f'st{state_index[state]:04d}'
                assert glyphs[tick] == expected_schematic
                assert glyphs[tick+1:] == [projection.shape_names[projection.mapping[height_raw // 65536, c]]
                                           for c in range(N)], (tick, state)
                assert positions[tick+1:] == [tick*300 + 1000 + c*W for c in range(N)]
                assert advances[tick+1:] == [W]*N
                checked += 1
                if tick in (1, 4, 16, 17, 20, 34, 35, 100, 185, 186, 200, 219, 220, len(commands)):
                    coretext_texts.add(text)
        # Near the door, low opening heights really are hidden below the viewport;
        # the schematic still changes, and later opening reveals distinct columns.
        closed = shape('^')[1][-N:]
        early = shape('^u...')[1][-N:]
        partial = shape('^u' + '.'*19)[1][-N:]
        assert early == closed
        changed = sum(a != b for a, b in zip(closed, partial))
        assert changed > 0 and len(set(partial)) > 1
        assert len({projection.mapping[p.top, c] for c in range(N)}) > 1
        print(f'PASS: reproducible projected build; {len(ordered) + 1} original schematic outlines and metrics preserved')
        print(f'PASS: {len(CASES)} native sequences, {checked} prefixes, {checked*N} positioned columns; '
              f'line 151 visible in {len(projection.visibility)} columns')
        print(f'PASS: ^ vs ^u... columns identical (occluded); opening tick 20 changes {changed} columns; '
              f'{len(projection.heights)} height values, {len(projection.shape_names)} reused shapes')
        if os.uname().sysname == 'Darwin':
            texts = sorted(coretext_texts, key=lambda s: (len(s), s))
            proc = subprocess.run(['swift', str(Path(__file__).with_name('coretext_positions.swift')), str(path), *texts],
                                  capture_output=True, text=True, check=True, timeout=120)
            rows = [json.loads(line) for line in proc.stdout.splitlines()]
            assert len(rows) == len(texts)
            for text, row in zip(texts, rows):
                ids, _, positions, _ = shape(text)
                assert row['ids'] == ids, (text[:20], row['ids'], ids)
                assert len(row['x']) == len(positions)
                assert all(abs(a-b) < .001 for a, b in zip(row['x'], positions)), text[:20]
            print(f'PASS: CoreText matches HarfBuzz glyph IDs and x positions for {len(texts)} prefixes')

if __name__ == '__main__':
    main()
