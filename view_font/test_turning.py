#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Exhaustive bounded shapes, fresh prefixes, optional native engine oracle."""
import itertools
import json
import os
import shlex
import subprocess
import tempfile
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont
from turning import build
from turn_model import COMMANDS, LEGACY, LEGACY_LIMIT, EXTENDED_LIMIT, step
from view import ROOT


def texts():
    return (['^' + ''.join(chars) for n in range(EXTENDED_LIMIT + 1)
             for chars in itertools.product(COMMANDS, repeat=n)]
            + ['^' + ''.join(chars) for chars in itertools.product(LEGACY, repeat=LEGACY_LIMIT)])


def main():
    with tempfile.TemporaryDirectory(prefix='turn-view-') as tmp:
        path = Path(tmp) / 'font.ttf'
        initial, sine, layers, cameras, mapping, names = build(path)
        tt = TTFont(path)
        font = hb.Font(hb.Face(path.read_bytes()))
        def shape(text):
            buf = hb.Buffer(); buf.add_str(text); buf.guess_segment_properties()
            hb.shape(font, buf, {'liga': True})
            return [g.codepoint for g in buf.glyph_infos]
        def expected(state):
            camera = (state[0], state[1], state[4])
            index = cameras.index(camera)
            return [tt.getGlyphID(names[mapping[index, c]]) for c in range(32)]
        all_texts = texts()
        results = {}
        for text in all_texts:
            state = initial
            for c in text[1:]: state = step(state, c, sine)
            got = shape(text)
            assert got == expected(state), text
            assert got == shape(text), text
            results[text] = got
        diffs = sum(a != b for a, b in zip(results['^q'], results['^e']))
        assert diffs > 0
        print(f'font bytes={path.stat().st_size} glyphs={len(tt.getGlyphOrder())} layer_states={[len(layer) for layer in layers]} cameras={len(cameras)} selectors={len(mapping)} outlines={len(names)}')
        print(f'HarfBuzz prefixes={len(all_texts)} exact_columns={len(all_texts)*32} mismatches=0 fresh_reshape_mismatches=0')
        print(f'^q vs ^e changed_columns={diffs}')
        for text in ('^q...', '^w..q', '^a..w', '^wwwww'):
            glyphs = shape(text)
            assert glyphs[:32] == results[text[:4 if text != '^wwwww' else 5]], text
            assert glyphs[32:] == [tt.getGlyphID('cmd' + str(ord(text[-1])))], text
        print('overflow=unconsumed_command_marker cases=4')
        # Check all legacy inputs against the unchanged movement model.
        import sys
        sys.path.insert(0, str(ROOT / 'motion_font'))
        import model
        from integrated import build as build_legacy
        legacy_initial, trig = model.inputs()
        _, _, _, old_positions, old_mapping, _ = build_legacy(Path(tmp) / 'legacy.ttf')
        old_indices = {p: i for i, p in enumerate(old_positions)}
        for n in range(5):
            for chars in itertools.product(LEGACY, repeat=n):
                state, old = initial, legacy_initial
                for c in chars:
                    state = step(state, c, sine); old = model.step(old, c, trig)
                assert state[:4] == old
                new_index = cameras.index((state[0], state[1], state[4]))
                old_index = old_indices[old[:2]]
                assert [mapping[new_index, c] for c in range(32)] == [old_mapping[old_index, c] for c in range(32)]
        print('legacy_model_and_columns prefixes=341 mismatches=0')
        if os.uname().sysname == 'Darwin':
            p = subprocess.run(['swift', str(ROOT / 'motion_font/coretext.swift'), str(path), *all_texts],
                               check=True, text=True, capture_output=True)
            rows = [json.loads(line) for line in p.stdout.splitlines()]
            assert len(rows) == len(all_texts)
            bad = sum(row != results[text] for text, row in zip(all_texts, rows))
            print(f'CoreText prefixes={len(rows)} exact_columns={len(rows)*32} mismatches={bad}')
            assert bad == 0
        command = os.environ.get('MOTION_ORACLE')
        if command:
            cases = ('', 'q', 'e', 'qqq', 'eee', 'qew', 'qwa', 'ewa', 'awd',
                     'wqe', 'a.q', 'd.e', 'aaa', 'ddd', 'w..', 'wsws', 'ssss')
            checked = 0
            for text in cases:
                p = subprocess.run(shlex.split(command) + [text], check=True, text=True, capture_output=True)
                frames = [json.loads(line) for line in p.stdout.splitlines()]
                assert len(frames) == len(text) + 1
                state = initial
                for tick, frame in enumerate(frames):
                    if tick: state = step(state, text[tick-1], sine)
                    native = tuple(frame[k] for k in ('x', 'y', 'momx', 'momy', 'angle'))
                    assert state == native, (text, tick, state, native)
                    assert results['^' + text[:tick]] == expected(native)
                    checked += 1
            print(f'engine_oracle transcripts={len(cases)} prefix_checks={checked} state_and_angle_mismatches=0 column_mismatches=0')
        else:
            print('engine_oracle=SKIPPED (set MOTION_ORACLE)')
        if os.uname().sysname == 'Darwin':
            subprocess.run(['swift', str(Path(__file__).with_name('raster.swift')), str(path), '^q', '^e'], check=True)

if __name__ == '__main__': main()
