#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Correctness and scaling tests for the 6-lane coupled FST in HarfBuzz and CoreText."""
import json
import os
from pathlib import Path
import random
import statistics
import subprocess
import sys
import tempfile
import time

from fontTools.ttLib import TTFont
import uharfbuzz as hb

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build
import model


class ShaperHB:
    def __init__(self, font_path):
        self.data = Path(font_path).read_bytes()
        tt = TTFont(font_path)
        self.names = tt.getGlyphOrder()
        self.font = hb.Font(hb.Face(self.data))

    def shape(self, text, repeats=1, include_positions=False):
        times = []
        glyphs = None
        xs = None
        for _ in range(repeats):
            buf = hb.Buffer()
            buf.add_str(text)
            buf.guess_segment_properties()
            t0 = time.perf_counter()
            hb.shape(self.font, buf)
            times.append((time.perf_counter() - t0) * 1000.0)
            glyphs = [self.names[g.codepoint] for g in buf.glyph_infos]
            if include_positions:
                pos = buf.glyph_positions
                x = 0
                xs = []
                for p in pos:
                    xs.append(x + p.x_offset)
                    x += p.x_advance
        return glyphs, xs, statistics.median(times)


class ShaperCT:
    def __init__(self, font_path, swift_bin):
        self.font_path = str(font_path)
        self.swift_bin = str(swift_bin)
        self.names = TTFont(font_path).getGlyphOrder()

    def shape_batch(self, texts, repeats=1, include_positions=False, only_tail=0):
        env = dict(os.environ)
        env['CT_REPEATS'] = str(repeats)
        env['CT_POSITIONS'] = '1' if include_positions else '0'
        env['CT_ONLY_TAIL'] = str(only_tail)
        payload = json.dumps(texts).encode('utf-8')
        proc = subprocess.run(
            [self.swift_bin, self.font_path],
            input=payload,
            capture_output=True,
            check=True,
            env=env,
        )
        rows = json.loads(proc.stdout.decode('utf-8'))
        out = []
        for r in rows:
            names = [self.names[i] if i < len(self.names) else f'<GID:{i}>' for i in r['ids']]
            out.append({
                'count': r['count'],
                'ms': r['ms'],
                'glyphs': names,
                'x': r.get('x'),
            })
        return out


def visible(glyphs):
    return [g for g in glyphs if g != 'blank']


def make_scaling_seq(n):
    """Deterministic active sequence of length n exercising every lane."""
    # Walk to door (pickup at x=2), open door, walk through, kill enemy, reach exit, then keep acting.
    # Actually make two phases: first 150 ticks do door/pickup/combat/exit-free loop,
    # Wait: if we reach p_win early, state freezes — still runs TickStep every tick,
    # but even better: oscillate open/door/turn/fire so TickStep actively matches real rules all the way!
    pattern = (
        'w' 'w' 'w'           # 0->1->2 (pickup)->3
        'u' '.' '.' 'w'       # open door, enter 4
        'f' '.' '.' '.'       # fire
        's'                   # back to 3
        'w' 'e' 'q' 'a' 'd'   # turn/strafe
        '.' '.' '.' '.'
        'f' 'u' '.' '.'
    )
    # Use a non-winning active loop so player stays alive? Actually wait: if enemy is alive
    # and we don't kill it, player dies after ~25 ticks in view. So kill enemy first, then loop!
    intro = 'wwwu..f...f...f...f...w'  # pickup, open door, shoot through open door to kill enemy, enter room
    # Verify intro actually kills enemy and player is alive:
    st = model.run(intro)
    assert st[3] == 'e_dead' and st[5] != 'hp_0', f'bad intro state: {st}'
    loop = 'ws.eqad.uf.u..ws.'
    full = intro + (loop * ((n // len(loop)) + 1))
    return full[:n]


def run_correctness_tests(hb_state, ct_state, hb_render, ct_render):
    print('=== 1. Correctness tests (prefix-by-prefix in HarfBuzz & CoreText) ===')
    # Careful scenarios testing every bidirectional coupling.
    scenarios = {
        'basic_move_turn_strafe': 'wwssqeadweqawdss',
        'door_block_open_close_reopen': (
            'ww'          # 0->1->2 (pickup heals 6->9)
            'u'           # remote u at x=2 ignored
            'w'           # 2->3
            'w'           # blocked by closed door!
            'u'           # open door -> d_o1
            '..'          # d_o2, d_open_0
            'w'           # walk through door -> p4_E
            's'           # walk back -> p3_E
            + '.' * 22    # wait for door to close into d_c1/d_c2/d_closed
            + 'w'         # blocked again!
            + 'u'         # reopen
            + '..w'       # walk through again
        ),
        'pickup_once_no_double_heal': 'wwswsww',
        'weapon_enemy_combat_and_los': (
            'www'         # at p3_E, door closed
            'f'           # blocked by door: enemy undamaged!
            'u..'         # open door
            'qf..'        # turn N (facing away) and fire: enemy NOT hit!
            'e'           # turn back E
            'f...'        # shot 1 -> enemy 3->2
            'f...'        # shot 2 -> enemy 2->1
            'f...'        # shot 3 -> enemy dead!
            + '.' * 25    # wait near dead enemy: no more damage!
        ),
        'enemy_attacks_and_death_freezes': (
            'wwwu..w'     # enter room (p4_E), HP=9, enemy alive
            + '.' * 60    # stand still: enemy attacks repeatedly down to hp_0!
            + 'wsaqd'     # dead: all movement/strafe frozen!
            + 'qeuf.'     # dead: turn/use/fire frozen!
        ),
        'exit_win_and_freeze': (
            'wwwu..w'     # enter p4_E
            'f...f...f...'  # kill enemy while at p4_E
            'w'           # p5_E
            'u'           # u at p5_E does NOT win
            'w'           # p6_E
            'qq'          # p6_W
            'u'           # u at p6_W does NOT win
            'ee'          # p6_E
            'u'           # WIN!
            + 'wsqeaduf.' * 4  # frozen at p_win!
        ),
        'empty_seed': '',
    }

    # Collect all prefix strings for batch CoreText checking
    all_cases = []
    for name, seq in scenarios.items():
        for k in range(len(seq) + 1):
            all_cases.append((name, k, seq[:k]))

    # Check HarfBuzz & CoreText on every single prefix
    texts = ['^' + sub for _, _, sub in all_cases]
    ct_res = ct_state.shape_batch(texts, repeats=1)
    failures = 0
    for (name, k, sub), ct_row in zip(all_cases, ct_res):
        expected = list(model.run(sub))
        hb_g, _, _ = hb_state.shape('^' + sub)
        hb_vis = visible(hb_g)
        ct_vis = visible(ct_row['glyphs'])
        if hb_vis != expected:
            print(f'  FAIL HB [{name} t={k}]: got {hb_vis}, expected {expected}')
            failures += 1
        if ct_vis != expected:
            print(f'  FAIL CT [{name} t={k}]: got {ct_vis}, expected {expected}')
            failures += 1
    assert failures == 0, f'{failures} prefix failures'
    print(f'  PASS: {len(all_cases)} prefix checks across {len(scenarios)} scenarios (HB & CT exact match)')

    # Verify key state invariants explicitly to confirm model itself exercises all couplings
    assert model.run('www')[0] == 'p3_E'
    assert model.run('wwww')[0] == 'p3_E'  # door blocked
    assert model.run('wwu')[1] == 'd_closed'  # remote u ignored
    assert model.run('wwwu..w')[0] == 'p4_E'  # opened & walked through
    assert model.run('ww')[4:] == ('pk_just_got', 'hp_9')
    assert model.run('wws')[4:] == ('pk_gone', 'hp_9')
    assert model.run('wwsw')[4:] == ('pk_gone', 'hp_9')  # no double heal
    assert model.run('wwwf')[3] == 'e_3_0'  # blocked by closed door
    assert model.run('wwwu..qf..ef...f...f...')[3] == 'e_dead'  # killed through open door
    death_seq = 'wwwu..w' + '.' * 60
    st_dead = model.run(death_seq)
    assert st_dead[5] == 'hp_0', st_dead
    assert model.run(death_seq + 'wsaqdeuf.') == (st_dead[0], st_dead[1], 'w_ready' if st_dead[2] == 'w_ready' else model.step_weapon(st_dead[2], st_dead[0], 'hp_0', '.'), model.run(death_seq + 'wsaqdeuf.')[3], st_dead[4], 'hp_0')
    win_exact = 'wwwu..wf...f...f...wuwqqueeu'
    st_win = model.run(win_exact)
    assert st_win[0] == 'p_win', f'expected p_win got {st_win}'
    assert model.run(win_exact + 'wsqeaduf.' * 3)[0] == 'p_win'
    assert model.run(win_exact + 'wsqeaduf.' * 3)[5] == st_win[5]
    # Also test exact healing+damage or pure win freeze
    print('  PASS: explicit bidirectional coupling assertions verified')

    # Random fuzz sequences
    rng = random.Random(42)
    fuzz_seqs = [
        ''.join(rng.choices(model.COMMANDS, k=rng.randint(40, 140)))
        for _ in range(25)
    ]
    fuzz_texts = ['^' + s for s in fuzz_seqs]
    ct_fuzz = ct_state.shape_batch(fuzz_texts, repeats=1)
    for idx, (seq, ct_row) in enumerate(zip(fuzz_seqs, ct_fuzz)):
        expected = list(model.run(seq))
        hb_g, _, _ = hb_state.shape('^' + seq)
        assert visible(hb_g) == expected, f'fuzz HB {idx} mismatch'
        assert visible(ct_row['glyphs']) == expected, f'fuzz CT {idx} mismatch'
    print(f'  PASS: {len(fuzz_seqs)} random fuzz sequences (40-140 ticks) matched in HB & CT')

    # Verify RenderFinal (32 viewport columns + 5 HUD/state glyphs + x positions)
    render_seqs = ['', 'w', 'ww', 'wwwu..w', win_exact]
    render_texts = ['^' + s for s in render_seqs]
    ct_r = ct_render.shape_batch(render_texts, repeats=1, include_positions=True)
    prev_vp = None
    for seq, cr in zip(render_seqs, ct_r):
        st = model.run(seq)
        expected_vp = build.viewport_columns(st[0])
        expected_vis = expected_vp + list(st[1:])
        hb_g, hb_x, _ = hb_render.shape('^' + seq, include_positions=True)
        hb_vis = visible(hb_g)
        ct_vis = visible(cr['glyphs'])
        assert hb_vis == expected_vis, f'render HB mismatch for {seq!r}: {hb_vis[:6]}'
        assert ct_vis == expected_vis, f'render CT mismatch for {seq!r}: {ct_vis[:6]}'
        assert len(expected_vp) == 32
        # Check non-blank glyphs strictly advance in x
        hb_vis_x = [x for g, x in zip(hb_g, hb_x) if g != 'blank']
        ct_vis_x = [x for g, x in zip(cr['glyphs'], cr['x']) if g != 'blank']
        assert all(hb_vis_x[i + 1] > hb_vis_x[i] for i in range(len(hb_vis_x) - 1))
        assert all(ct_vis_x[i + 1] > ct_vis_x[i] for i in range(len(ct_vis_x) - 1))
        assert [round(hb_vis_x[i + 1] - hb_vis_x[i], 2) for i in range(31)] == [30.0] * 31
        assert [round(ct_vis_x[i + 1] - ct_vis_x[i], 2) for i in range(31)] == [30.0] * 31
        if prev_vp is not None:
            assert expected_vp != prev_vp
        prev_vp = expected_vp
    print(f'  PASS: RenderFinal verified (32 positioned viewport cols + 5 HUD glyphs, exact x=30.0 spacing)')


def check_one_length(shaper_hb, shaper_ct, n, repeats=1):
    seq = make_scaling_seq(n)
    text = '^' + seq
    expected = list(model.run(seq))
    # For render mode, expected tail is 32 cols + 5 state glyphs
    expected_render = build.viewport_columns(expected[0]) + expected[1:]
    expected_count = 6 * (n + 1) + 31  # 6*(n+1) - 1 + 32

    hb_g, _, hb_ms = shaper_hb.shape(text, repeats=repeats)
    hb_vis = visible(hb_g)
    hb_ok = (hb_vis == expected_render)
    hb_raw_rem = sum(1 for g in hb_g if g.startswith('r_') or g.startswith('cmd_'))

    ct_row = shaper_ct.shape_batch([text], repeats=repeats, only_tail=64)[0]
    ct_vis = visible(ct_row['glyphs'])
    ct_ok = (ct_row['count'] == expected_count and ct_vis == expected_render)
    ct_raw_rem = sum(1 for g in ct_row['glyphs'] if g.startswith('r_') or g.startswith('cmd_'))

    return {
        'ticks': n,
        'input_chars': len(text),
        'expanded_glyphs': 6 * (n + 1),
        'expected_out_glyphs': expected_count,
        'hb_ok': hb_ok,
        'hb_out_glyphs': len(hb_g),
        'hb_raw_rem': hb_raw_rem,
        'hb_ms': round(hb_ms, 3),
        'hb_tail_sample': hb_vis[-6:],
        'ct_ok': ct_ok,
        'ct_out_glyphs': ct_row['count'],
        'ct_raw_rem': ct_raw_rem,
        'ct_ms': round(ct_row['ms'], 3),
        'ct_tail_sample': ct_vis[-6:],
    }


def check_delete_mode_length(shaper_hb, shaper_ct, n, repeats=1):
    seq = make_scaling_seq(n)
    text = '^' + seq
    expected = list(model.run(seq))
    expected_render = build.viewport_columns(expected[0]) + expected[1:]
    expected_count = 37  # 32 viewport + 5 state glyphs after deleting non-final!

    hb_g, _, hb_ms = shaper_hb.shape(text, repeats=repeats)
    hb_ok = (hb_g == expected_render)
    ct_row = shaper_ct.shape_batch([text], repeats=repeats, only_tail=64)[0]
    ct_sentinels = sum(1 for g in ct_row['glyphs'] if g.startswith('<GID:'))
    ct_tail_clean = [g for g in ct_row['glyphs'] if not g.startswith('<GID:')]
    ct_exact = (ct_row['count'] == expected_count and ct_row['glyphs'] == expected_render)
    ct_content_ok = (ct_tail_clean == expected_render)
    return {
        'ticks': n,
        'expanded_glyphs': 6 * (n + 1),
        'hb_ok': hb_ok,
        'hb_out': len(hb_g),
        'hb_ms': round(hb_ms, 3),
        'ct_exact': ct_exact,
        'ct_content_ok': ct_content_ok,
        'ct_sentinels': ct_sentinels,
        'ct_out': ct_row['count'],
        'ct_ms': round(ct_row['ms'], 3),
    }


def binary_search_ct_limit(shaper_ct, lo, hi, render=True, delete=False):
    """Find largest tick count in [lo, hi] where CoreText succeeds."""
    def ok(n):
        seq = make_scaling_seq(n)
        text = '^' + seq
        expected = list(model.run(seq))
        expected_tail = (build.viewport_columns(expected[0]) + expected[1:]) if render else expected
        expected_count = (37 if delete else 6 * (n + 1) + (31 if render else 0))
        row = shaper_ct.shape_batch([text], repeats=1, only_tail=64)[0]
        return row['count'] == expected_count and visible(row['glyphs']) == expected_tail

    if ok(hi):
        return hi, None
    if not ok(lo):
        return None, lo
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if ok(mid):
            lo = mid
        else:
            hi = mid
    return lo, hi


def main():
    with tempfile.TemporaryDirectory(prefix='coupled-probe-') as tmp:
        tmp = Path(tmp)
        state_ttf = tmp / 'coupled_state.ttf'
        render_ttf = tmp / 'coupled_render.ttf'
        delete_ttf = tmp / 'coupled_delete.ttf'
        swift_bin = tmp / 'coretext_bin'

        stats_state = build.build(state_ttf, render=False, hide_mode='blank')
        stats_render = build.build(render_ttf, render=True, hide_mode='blank')
        stats_delete = build.build(delete_ttf, render=True, hide_mode='delete')

        print('=== Font stats (render=True, hide_mode=blank) ===')
        print(json.dumps(stats_render, indent=2))

        env = dict(os.environ)
        env.setdefault('CLANG_MODULE_CACHE_PATH', '/tmp/swift-cache')
        subprocess.run(
            ['swiftc', '-O', str(HERE / 'coretext.swift'), '-o', str(swift_bin)],
            check=True,
            env=env,
        )

        hb_state = ShaperHB(state_ttf)
        ct_state = ShaperCT(state_ttf, swift_bin)
        hb_render = ShaperHB(render_ttf)
        ct_render = ShaperCT(render_ttf, swift_bin)
        hb_delete = ShaperHB(delete_ttf)
        ct_delete = ShaperCT(delete_ttf, swift_bin)

        run_correctness_tests(hb_state, ct_state, hb_render, ct_render)

        print('\n=== 2. Scaling benchmark (6-slot, render=True, hide_mode=blank) ===')
        # Warmup
        _ = check_one_length(hb_render, ct_render, 50, repeats=1)
        scaling = []
        for n in (100, 500, 1000, 1500, 2000, 2500, 3000):
            reps = 5 if n <= 2000 else 3
            row = check_one_length(hb_render, ct_render, n, repeats=reps)
            scaling.append(row)
            print(
                f"  ticks={n:4d} | chars={row['input_chars']:4d} | exp={row['expanded_glyphs']:5d} "
                f"| HB={'OK' if row['hb_ok'] else 'FAIL'} ({row['hb_ms']:7.2f} ms, out={row['hb_out_glyphs']}) "
                f"| CT={'OK' if row['ct_ok'] else 'FAIL'} ({row['ct_ms']:7.2f} ms, out={row['ct_out_glyphs']})"
            )

        # If either failed, inspect exact failure details and binary-search CoreText threshold
        print('\n=== 3. Exact CoreText / HarfBuzz threshold search ===')
        # Test wider range if CT still passed at 3000
        if scaling[-1]['ct_ok']:
            extra_hi = None
            for n in (4000, 5000, 8000, 12000, 16000):
                row = check_one_length(hb_render, ct_render, n, repeats=1)
                print(
                    f"  ticks={n:5d} | exp={row['expanded_glyphs']:6d} "
                    f"| HB={'OK' if row['hb_ok'] else 'FAIL'} ({row['hb_ms']:7.2f} ms, out={row['hb_out_glyphs']}) "
                    f"| CT={'OK' if row['ct_ok'] else 'FAIL'} ({row['ct_ms']:7.2f} ms, out={row['ct_out_glyphs']})"
                )
                if not row['ct_ok']:
                    extra_hi = n
                    break
            if extra_hi is not None:
                lo_pass, hi_fail = binary_search_ct_limit(ct_render, extra_hi // 2 if extra_hi > 4000 else 3000, extra_hi)
                print(f'  Exact CoreText cutoff (blank mode): PASS={lo_pass} ticks ({6*(lo_pass+1)} expanded glyphs), FAIL={hi_fail} ticks ({6*(hi_fail+1)} expanded glyphs)')
        else:
            first_fail = next(r['ticks'] for r in scaling if not r['ct_ok'])
            prev_pass = max([r['ticks'] for r in scaling if r['ct_ok'] and r['ticks'] < first_fail], default=1)
            lo_pass, hi_fail = binary_search_ct_limit(ct_render, prev_pass, first_fail)
            print(f'  Exact CoreText cutoff (blank mode): PASS={lo_pass} ticks ({6*(lo_pass+1)} expanded glyphs), FAIL={hi_fail} ticks ({6*(hi_fail+1)} expanded glyphs)')

        print('\n=== 4. HideNonFinal delete mode (empty MultipleSubst) comparison ===')
        for n in (100, 500, 1000, 1500, 2000, 2500):
            row = check_delete_mode_length(hb_delete, ct_delete, n, repeats=3)
            print(
                f"  ticks={n:4d} | exp={row['expanded_glyphs']:5d} "
                f"| HB={'OK' if row['hb_ok'] else 'FAIL'} ({row['hb_ms']:7.2f} ms, out={row['hb_out']}) "
                f"| CT exact={'OK' if row['ct_exact'] else 'NO'} content={'OK' if row['ct_content_ok'] else 'FAIL'} "
                f"(sentinels={row['ct_sentinels']}, out={row['ct_out']}, {row['ct_ms']:7.2f} ms)"
            )

        print('\n=== 5. HarfBuzz high-length probe (coupled 6-slot, render=True, blank) ===')
        for n in (16000, 24000, 32000):
            seq = make_scaling_seq(n)
            text = '^' + seq
            expected = list(model.run(seq))
            expected_render = build.viewport_columns(expected[0]) + expected[1:]
            try:
                hb_g, _, hb_ms = hb_render.shape(text, repeats=1)
                hb_vis = visible(hb_g)
                print(
                    f"  ticks={n:5d} | exp={6*(n+1):6d} "
                    f"| HB={'OK' if hb_vis == expected_render else 'FAIL'} ({hb_ms:7.2f} ms, out={len(hb_g)})"
                )
            except Exception as exc:
                print(f"  ticks={n:5d} | exp={6*(n+1):6d} | HB ERROR: {type(exc).__name__}: {exc}")

        print('\n=== 6. CoreText expansion-factor cap probe (MultipleSubst k=2,3,4,6,8,10) ===')
        from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
        from fontTools.fontBuilder import FontBuilder
        from fontTools.pens.ttGlyphPen import TTGlyphPen
        for k in (2, 3, 4, 6, 8, 10):
            kf = tmp / f'expand_k{k}.ttf'
            gnames = ['.notdef', 'a', 'b']
            blank = TTGlyphPen(None).glyph()
            fb = FontBuilder(1000, isTTF=True)
            fb.setupGlyphOrder(gnames)
            fb.setupCharacterMap({ord('a'): 'a'})
            fb.setupGlyf({nm: blank for nm in gnames})
            fb.setupHorizontalMetrics({nm: (100, 0) for nm in gnames})
            fb.setupHorizontalHeader(ascent=800, descent=-100)
            fb.setupOS2(sTypoAscender=800, sTypoDescender=-100, usWinAscent=800, usWinDescent=100)
            fb.setupNameTable({'familyName': 'K', 'styleName': 'R', 'uniqueFontIdentifier': f'K{k}', 'fullName': 'K', 'psName': 'K'})
            fb.setupPost(keepGlyphNames=True)
            fb.setupMaxp()
            rhs = ' '.join(['b'] * k)
            addOpenTypeFeaturesFromString(fb.font, f'languagesystem DFLT dflt;\nfeature calt {{ sub a by {rhs}; }} calt;\n')
            fb.save(str(kf))
            ct_k = ShaperCT(kf, swift_bin)
            ok_10240 = ct_k.shape_batch(['a' * 10240], only_tail=4)[0]['count'] == k * 10240
            ok_10241 = ct_k.shape_batch(['a' * 10241], only_tail=4)[0]['count'] == k * 10241
            print(f'  k={k:2d} | 10240 chars ({k*10240:6d} exp): {"PASS" if ok_10240 else "FAIL"} | 10241 chars ({k*10241:6d} exp): {"PASS" if ok_10241 else "FAIL"}')
            assert ok_10240 and not ok_10241


if __name__ == '__main__':
    main()
