#!/usr/bin/env python3
"""Shape from source, compare every prefix against the live native oracle."""
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
import itertools
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile

import uharfbuzz as hb
from fontTools.ttLib import TTFont
sys.dont_write_bytecode = True
from build import build
from model import ROOT, parameters, start, step

# Player reaches the north door; first command below is tic 239. Commands
# thereafter are real key events in the unchanged native engine.
prefix = 'w'*80 + 'd'*28 + '.'*20 + 'w'*50 + 'e'*25 + 'w'*35
assert len(prefix) == 238
cases = [
    'u' + '.'*230,                  # open, hold, close and settle
    '..u' + '.'*230,               # activation two ticks later
    'uu' + '.'*230,                # a held use is not a second press
    'u' + '.'*10 + 'u' + '.'*60,   # reverse during opening
    'u' + '.'*40 + 'u' + '.'*60,   # early close while holding
    'u' + '.'*187 + 'u' + '.'*60,  # reopen during automatic closing
]


def run():
    assert hashlib.sha256((ROOT / 'DOOM1.WAD').read_bytes()).hexdigest() == \
        '1d7d43be501e67d927e415e0b8f3e29c3bf33075e859721816f652a526cac771'
    p = parameters()
    assert (p.floor, p.top, p.speed, p.wait) == (0, 68, 2, 150)
    with tempfile.TemporaryDirectory(prefix='door-font-test-') as folder:
        tmp = Path(folder)
        font_path = tmp / 'door.ttf'
        compiled, ordered = build(font_path)
        assert compiled == p
        second = tmp / 'second.ttf'
        build(second)
        assert second.read_bytes() == font_path.read_bytes(), 'build is not reproducible'
        names = TTFont(font_path).getGlyphOrder()
        face = hb.Face(font_path.read_bytes())
        font = hb.Font(face)
        def shape(text, features=None):
            b = hb.Buffer()
            b.add_str(text)
            b.guess_segment_properties()
            hb.shape(font, b, features or {})
            return [i.codepoint for i in b.glyph_infos], [i.cluster for i in b.glyph_infos]
        def decoded(text):
            gids, clusters = shape('^' + text)
            glyphs = [names[n] for n in gids]
            assert len(gids) == len(text) + 1, (text, glyphs)
            assert clusters == list(range(len(text) + 1)), (text, clusters)
            expected_tags = (['shown_seed'] +
                             ['shown_u' if c == 'u' else 'shown_dot' for c in text[:-1]]) if text else []
            assert glyphs[:-1] == expected_tags
            last = glyphs[-1]
            return start(p) if last == 'seed' else ordered[int(last[2:])]
        assert decoded('') == start(p)
        assert decoded('u.') != decoded('.u')
        assert decoded('uu') != decoded('u.u')
        assert decoded('u' + '.'*33)[:3] == ('up', 68, 0)
        assert decoded('u' + '.'*34)[:3] == ('hold', 68, 150)
        assert decoded('u' + '.'*184)[:3] == ('down', 68, 0)
        assert decoded('u' + '.'*185)[:3] == ('down', 66, 0)
        assert decoded('u' + '.'*218)[:3] == ('down', 0, 0)
        assert decoded('u' + '.'*219)[:3] == ('idle', 0, 0)
        assert shape('^u..', {'calt': False})[0] != shape('^u..')[0]
        for length in range(8):
            for chars in itertools.product('.u', repeat=length):
                s = start(p)
                for c in chars:
                    s = step(p, s, c)
                assert decoded(''.join(chars)) == s
        random.seed(2026)
        for _ in range(120):
            text = ''.join(random.choice('.u') for _ in range(random.randrange(1, 260)))
            state = start(p)
            for c in text:
                state = step(p, state, c)
            assert decoded(text) == state
            assert shape('^' + text) == shape('^' + text), 'fresh shaping diverged'
        # The executable lives only in this test's temporary directory.
        engine_dir = tmp / 'engine'
        engine_dir.mkdir()
        subprocess.run([str(ROOT / 'oracle/build'), str(engine_dir)], check=True, timeout=120)
        count = 0
        for commands in cases:
            process = subprocess.run([str(engine_dir / 'oracle'), str(ROOT / 'DOOM1.WAD'), prefix + commands],
                                     env={**os.environ, 'ORACLE_OBSERVE': '1'}, text=True,
                                     capture_output=True, check=True, timeout=120)
            frames = [json.loads(line) for line in process.stdout.splitlines()][len(prefix):]
            assert len(frames) == len(commands)+1
            state = start(p)
            for tick, frame in enumerate(frames):
                if tick:
                    state = step(p, state, commands[tick-1])
                shaped = decoded(commands[:tick])
                native = dict(frame['ceilings_changed']).get(4, p.floor * 65536)
                assert shaped == state, (tick, shaped, state)
                assert shaped[1] * 65536 == native, (tick, shaped, native)
                assert frame['playerstate'] == 0 and frame['cheats'] == 0
                count += 1
        print(f'PASS: {len(cases)} native door sequences, {count} prefixes; GSUB height matches every oracle tick')
        print('PASS: reproducible font; 255 exhaustive short strings, 120 seeded varied strings, state/order/held-use and fresh shaping')
        # CoreText direct shaping, not an editor test. Use identical glyph IDs.
        if os.uname().sysname == 'Darwin':
            texts = ['^', '^u..', '^..u', '^u.u', '^' + cases[0], '^' + cases[-1]]
            proc = subprocess.run(['swift', str(Path(__file__).with_name('coretext.swift')), str(font_path), *texts],
                                  capture_output=True, text=True, check=True, timeout=120)
            lines = proc.stdout.splitlines()
            assert len(lines) == len(texts)
            for text, line in zip(texts, lines):
                assert json.loads(line) == shape(text)[0], text[:30]
            print(f'PASS: {len(texts)} CoreText glyph sequences match HarfBuzz')

if __name__ == '__main__':
    run()
