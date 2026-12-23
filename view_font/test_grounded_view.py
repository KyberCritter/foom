#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Check persistent registers and sector viewport in the same shaped font."""
import json
import os
import shlex
import subprocess
import tempfile
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont
from grounded_view import build, bin_center_y, bin_index, grounded
from view import ROOT
from model import inputs, step
from test_grounded import SEQUENCES


def unpack(names):
    # The viewport replaces exactly the original `ay` anchor; all 64 Y-cell
    # glyphs, both X registers, and the consumed markers are untouched.
    if len(names) < 164 or names[:2] != ['root', 'ax'] or names[66] != 'ex' or names[163] != 'ey':
        raise ValueError('unexpected integrated register layout')
    columns = names[67:99]
    if not all(n.startswith('viewwall') for n in columns):
        raise ValueError('unprocessed viewport')
    state = grounded.decode(names[:67] + ['ay'] + names[99:])
    return state, columns


def main():
    with tempfile.TemporaryDirectory(prefix='grounded-view-') as tmp:
        path = Path(tmp) / 'font.ttf'
        centers, mapping, shapes = build(path)
        tt = TTFont(path)
        glyph_order = tt.getGlyphOrder()
        font = hb.Font(hb.Face(path.read_bytes()))
        original_path = Path(tmp) / 'grounded.ttf'
        grounded.build(original_path, ticks=8)
        original_order = TTFont(original_path).getGlyphOrder()
        original_font = hb.Font(hb.Face(original_path.read_bytes()))
        initial, trig = inputs()
        # Exhaustive reduced model, with idle representing both '.' and 'f'.
        # Keep one witness for each reachable 2-unit bin, no transcript table
        # or state enumeration is used by the font.
        states = {initial: ''}
        all_states = dict(states)
        witnesses = {bin_index(initial[1]): ''}
        for _ in range(8):
            following = {}
            for state, text in states.items():
                for char in 'ws.':
                    result = step(state, char, trig)
                    following.setdefault(result, text + char)
                    witnesses.setdefault(bin_index(result[1]), text + char)
            states = following
            all_states.update(states)
        dx = [s[0] - initial[0] for s in all_states]
        dy = [s[1] - initial[1] for s in all_states]
        max_error = max(abs(state[1] - bin_center_y(initial[1], bin_index(state[1])))
                        for state in all_states)
        assert max_error <= 65536
        print(f'model unique_states={len(all_states)} reachable_bins={len(witnesses)} raw_dx=[{min(dx)},{max(dx)}] raw_dy=[{min(dy)},{max(dy)}] max_y_quantization_raw={max_error}')
        prefixes = {s[:i] for s in SEQUENCES for i in range(len(s) + 1)} | set(witnesses.values())
        prefixes = sorted(prefixes, key=lambda s: (len(s), s))
        def shape(text):
            buf = hb.Buffer(); buf.add_str('^' + text); buf.guess_segment_properties()
            hb.shape(font, buf, {'liga': True})
            return [glyph_order[g.codepoint] for g in buf.glyph_infos]
        actual = {}
        for text in prefixes:
            state = initial
            for c in text: state = step(state, c, trig)
            names = shape(text)
            raw, columns = unpack(names)
            assert raw == (*state, len(text)), (text, raw, state)
            expected = [shapes[mapping[bin_index(state[1]), c]] for c in range(32)]
            assert columns == expected, text
            assert names == shape(text), text
            buf = hb.Buffer(); buf.add_str('^' + text); buf.guess_segment_properties()
            hb.shape(original_font, buf, {'liga': True})
            unmodified = [original_order[g.codepoint] for g in buf.glyph_infos]
            assert names[:67] + ['ay'] + names[99:] == unmodified, text
            actual[text] = names
        changed = sum(a != b for a, b in zip(unpack(actual['w'])[1], unpack(actual['w..'])[1]))
        assert changed > 0
        print(f'font bytes={path.stat().st_size} glyphs={len(glyph_order)} bins={len(centers)} selectors={len(mapping)} outlines={len(shapes)}')
        print(f'HarfBuzz prefixes={len(prefixes)} raw_register_mismatches=0 column_mismatches=0 fresh_reshape_mismatches=0 original_grounded_stream_mismatches=0')
        print(f'^w vs ^w.. changed_columns={changed}')
        for text in ('w' * 9, 'w?'):
            try:
                unpack(shape(text))
            except ValueError:
                pass
            else:
                raise AssertionError(('unsupported accepted', text))
        print('over_budget_and_invalid=unconsumed_and_decoder_rejected')
        if os.uname().sysname == 'Darwin':
            p = subprocess.run(['swift', str(ROOT / 'motion_font/coretext.swift'), str(path), *['^' + s for s in prefixes]],
                               check=True, text=True, capture_output=True)
            rows = [json.loads(line) for line in p.stdout.splitlines()]
            assert len(rows) == len(prefixes)
            mismatches = sum([glyph_order[g] for g in row] != actual[s] for s, row in zip(prefixes, rows))
            print(f'CoreText prefixes={len(rows)} complete_glyph_stream_mismatches={mismatches} columns_checked={len(rows)*32}')
            assert not mismatches
        command = os.environ.get('MOTION_ORACLE')
        if command:
            checked = 0
            for text in SEQUENCES:
                p = subprocess.run(shlex.split(command) + [text], check=True, text=True, capture_output=True)
                frames = [json.loads(line) for line in p.stdout.splitlines()]
                assert len(frames) == len(text) + 1
                for tick, frame in enumerate(frames):
                    raw, columns = unpack(actual[text[:tick]])
                    oracle_state = tuple(frame[k] for k in ('x', 'y', 'momx', 'momy'))
                    assert raw == (*oracle_state, tick), (text, tick, raw, oracle_state)
                    expect = [shapes[mapping[bin_index(oracle_state[1]), c]] for c in range(32)]
                    assert columns == expect
                    checked += 1
            print(f'engine_oracle transcripts={len(SEQUENCES)} prefix_checks={checked} raw_mismatches=0 column_mismatches=0')
        else:
            print('engine_oracle=SKIPPED (set MOTION_ORACLE)')
        if os.uname().sysname == 'Darwin':
            subprocess.run(['swift', str(Path(__file__).with_name('raster.swift')), str(path)], check=True)

if __name__ == '__main__': main()
