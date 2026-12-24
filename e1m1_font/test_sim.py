#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""End-to-end verification for the E1M1 12-lane OpenType GSUB simulation.

Tests:
  - Automatic start-to-exit E1M1 playthrough (spawn -> pickups -> 3 doors ->
    4 enemies killed -> exit switch -> c_win)
  - Negative/edge cases: closed door block, remote/wrong-facing use, door
    auto-close, idle ticks advancing timers, enemy kills player -> DEAD freeze,
    ammo exhaustion & pickup refill, single-use pickups, enemy pain state,
    WIN freeze, fresh-buffer replay
  - 100% exact glyph-for-glyph agreement across Python model, HarfBuzz,
    and Apple CoreText on every scenario, playthrough prefixes, and fuzz runs
  - Build metrics and shaping latency benchmarks (target: < 50 ms full run)
"""

from __future__ import annotations

from collections import deque
import copy
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import time

from fontTools.ttLib import TTFont
import uharfbuzz as hb

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim_build
import world as world_mod

CORETEXT_SWIFT = ROOT / 'coupled_probe' / 'coretext.swift'


def _shortest_turn(h_cur: int, h_dst: int) -> str:
    ccw = (h_dst - h_cur) % 8
    cw = (h_cur - h_dst) % 8
    return 'q' * ccw if ccw <= cw else 'e' * cw


def _nav_cmds(w: world_mod.E1M1World, start_cell: str, start_h: int, target_cell: str, allow_doors: bool = True) -> tuple[str, int]:
    """Find shortest command sequence from (start_cell, start_h) to target_cell using w/q/e."""
    if start_cell == target_cell:
        return '', start_h
    q = deque([(start_cell, start_h, '')])
    seen = {(start_cell, start_h)}
    while q:
        c, h, cmds = q.popleft()
        if c == target_cell:
            return cmds, h
        # Move forward
        edge = w.edges.get((c, h))
        if edge is not None and (allow_doors or edge[1] is None):
            nxt = edge[0]
            if (nxt, h) not in seen:
                seen.add((nxt, h))
                q.append((nxt, h, cmds + 'w'))
        # Turn left / right
        for cmd, nh in (('q', (h + 1) % 8), ('e', (h - 1) % 8)):
            if (c, nh) not in seen:
                seen.add((c, nh))
                q.append((c, nh, cmds + cmd))
    raise RuntimeError(f'No nav path {start_cell} -> {target_cell}')


def _open_door_and_cross(w: world_mod.E1M1World, st: tuple[str, ...], did: str, from_cell: str, to_cell: str, cmds: list[str]) -> tuple[str, ...]:
    """Navigate to from_cell, face door, open with u, wait open, cross to to_cell."""
    nav, _ = _nav_cmds(w, st[0], int(st[1][1:]), from_cell, allow_doors=False)
    for ch in nav:
        st = w.step(st, ch)
        cmds.append(ch)
    req_h = w.door_cells[did][from_cell]
    turn = _shortest_turn(int(st[1][1:]), req_h)
    for ch in turn:
        st = w.step(st, ch)
        cmds.append(ch)
    # Open door
    st = w.step(st, 'u')
    cmds.append('u')
    # Wait for o1 -> open_0
    st = w.step(st, '.')
    cmds.append('.')
    # Walk across
    st = w.step(st, 'w')
    cmds.append('w')
    assert st[0] == to_cell, f'Expected {to_cell} after crossing {did}, got {st[0]} (door={st[2:5]})'
    return st


def _kill_enemy_from(w: world_mod.E1M1World, st: tuple[str, ...], eid: str, aim_cell: str, cmds: list[str]) -> tuple[str, ...]:
    """Walk to aim_cell (if not already there), aim at eid, and fire until dead."""
    e_slot = {'e1': 7, 'e2': 8, 'e3': 9, 'e4': 10}[eid]
    if st[0] != aim_cell:
        nav, _ = _nav_cmds(w, st[0], int(st[1][1:]), aim_cell, allow_doors=False)
        for ch in nav:
            st = w.step(st, ch)
            cmds.append(ch)
    aim_hs = w.enemy_aim_headings[eid].get(aim_cell)
    assert aim_hs, f'No aim heading for {eid} from {aim_cell}'
    target_h = sorted(aim_hs)[0]
    turn = _shortest_turn(int(st[1][1:]), target_h)
    for ch in turn:
        st = w.step(st, ch)
        cmds.append(ch)
    for _ in range(30):
        if st[e_slot] == f'{eid}_dead':
            return st
        if st[6].startswith('w_ready_'):
            ammo = int(st[6].split('_')[2])
            assert ammo > 0, f'Ran out of ammo killing {eid}!'
            ch = 'f'
        else:
            ch = '.'
        st = w.step(st, ch)
        cmds.append(ch)
    raise RuntimeError(f'Failed to kill {eid}: state={st[e_slot]}')


def find_full_playthrough(w: world_mod.E1M1World) -> tuple[str, list[str]]:
    """Construct a complete start-to-exit E1M1 playthrough command string."""
    st = w.initial_state
    cmds: list[str] = []
    events: list[str] = []

    def do(seq: str, label: str = '') -> None:
        nonlocal st
        for ch in seq:
            st = w.step(st, ch)
            cmds.append(ch)
        if label:
            events.append(f't={len(cmds):3d}: {label} -> cell={st[0]} h={st[1]} hp={st[11]} w={st[6]} pk={st[5]}')

    # 1. Collect Health Bonus #31 in Hangar east wing (c07)
    nav, _ = _nav_cmds(w, st[0], int(st[1][1:]), 'c07', allow_doors=False)
    do(nav, 'Collect Health Bonus #31 (Hangar)')

    # 2. Navigate to Door 1 (c20), open Door 1, shoot E1 through doorway, cross to c21
    nav, _ = _nav_cmds(w, st[0], int(st[1][1:]), 'c20', allow_doors=False)
    do(nav, 'Arrive Door 1 west (c20)')
    turn = _shortest_turn(int(st[1][1:]), w.door_cells['d1']['c20'])
    do(turn + 'u.', 'Open Door 1 (sector 4)')
    st = _kill_enemy_from(w, st, 'e1', 'c20', cmds)
    events.append(f't={len(cmds):3d}: Killed E1 (Zombieman #87) through Door 1 -> {st[7]}')
    do('w', 'Cross Door 1 into Computer room (c21)')

    # 3. Walk across Computer room to Zigzag stairs (c36) and kill E2 (Zombieman #10)
    nav, _ = _nav_cmds(w, st[0], int(st[1][1:]), 'c36', allow_doors=False)
    do(nav, 'Enter Zigzag room north (c36)')
    st = _kill_enemy_from(w, st, 'e2', 'c36', cmds)
    events.append(f't={len(cmds):3d}: Killed E2 (Zombieman #10) -> {st[8]}')

    # 4. Walk down Zigzag room to Door 2 (c52), collecting Shells #43 (pk1) on arrival
    nav, _ = _nav_cmds(w, st[0], int(st[1][1:]), 'c52', allow_doors=False)
    do(nav, 'Collect Shells #43 & arrive Door 2 north (c52)')

    # 5. Open Door 2 (sector 76), cross into Dark room (c53)
    turn = _shortest_turn(int(st[1][1:]), w.door_cells['d2']['c52'])
    do(turn + 'u.', 'Open Door 2 (sector 76)')
    # Kill E3 (Imp #16) from c52 through Door 2!
    st = _kill_enemy_from(w, st, 'e3', 'c52', cmds)
    events.append(f't={len(cmds):3d}: Killed E3 (Imp #16) through Door 2 -> {st[9]}')
    # Ensure Door 2 is open before crossing (re-open if it closed during combat)
    if st[3] not in w.door_open_sets['d2']:
        do('u.', 'Re-open Door 2')
    do('w', 'Cross Door 2 into Dark room (c53)')

    # 6. Collect Medikit #19 in Dark room (c56)
    nav, _ = _nav_cmds(w, st[0], int(st[1][1:]), 'c56', allow_doors=False)
    do(nav, 'Collect Medikit #19 (Dark room)')

    # 7. Navigate to Door 3 (c59), open Door 3 (sector 81), kill E4 (Imp #63)
    nav, _ = _nav_cmds(w, st[0], int(st[1][1:]), 'c59', allow_doors=False)
    do(nav, 'Arrive Door 3 north (c59)')
    turn = _shortest_turn(int(st[1][1:]), w.door_cells['d3']['c59'])
    do(turn + 'u.', 'Open Door 3 (sector 81)')
    st = _kill_enemy_from(w, st, 'e4', 'c59', cmds)
    events.append(f't={len(cmds):3d}: Killed E4 (Imp #63) through Door 3 -> {st[10]}')
    if st[4] not in w.door_open_sets['d3']:
        do('u.', 'Re-open Door 3')
    do('w', 'Cross Door 3 into Exit room (c60)')

    # 8. Step to Exit cell (c61), turn West to face exit switch line 330, press u -> WIN
    nav, _ = _nav_cmds(w, st[0], int(st[1][1:]), w.exit_cell, allow_doors=False)
    do(nav, 'Arrive Exit switch cell (c61)')
    turn = _shortest_turn(int(st[1][1:]), w.exit_facing)
    do(turn + 'u', 'Activate E1M1 Exit switch (linedef 330) -> WIN!')

    # Assert complete victory conditions
    assert st[0] == 'c_win', f'Expected c_win, got {st[0]}'
    assert int(st[5].split('_')[-1], 2) == 0b111, f'Expected all 3 pickups collected, got {st[5]}'
    assert st[7] == 'e1_dead' and st[8] == 'e2_dead' and st[9] == 'e3_dead' and st[10] == 'e4_dead', (
        f'Expected all enemies dead, got {st[7:11]}'
    )
    assert st[11] != 'hp_0', 'Player died during playthrough!'
    return ''.join(cmds), events


def build_hb_font(ttf_path: Path) -> tuple[hb.Font, list[str], dict[str, int]]:
    data = ttf_path.read_bytes()
    blob = hb.Blob(data)
    face = hb.Face(blob)
    font = hb.Font(face)
    tt = TTFont(ttf_path)
    glyph_order = tt.getGlyphOrder()
    gid_map = {g: i for i, g in enumerate(glyph_order)}
    return font, glyph_order, gid_map


def shape_hb(hb_font: hb.Font, glyph_order: list[str], text: str) -> tuple[list[str], float]:
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    t0 = time.perf_counter()
    hb.shape(hb_font, buf)
    ms = (time.perf_counter() - t0) * 1000.0
    names = [glyph_order[info.codepoint] for info in buf.glyph_infos]
    return names, ms


def run_coretext(ct_bin: Path, ttf_path: Path, texts: list[str], repeats: int = 1, only_tail: int = 0) -> list[dict]:
    env = dict(**__import__('os').environ)
    env['CT_REPEATS'] = str(repeats)
    if only_tail > 0:
        env['CT_ONLY_TAIL'] = str(only_tail)
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as tf:
        json.dump(texts, tf)
        json_path = Path(tf.name)
    try:
        proc = subprocess.run(
            [str(ct_bin), str(ttf_path), str(json_path)],
            capture_output=True, text=True, check=True, env=env,
        )
    finally:
        json_path.unlink(missing_ok=True)
    return json.loads(proc.stdout)


def expected_glyphs(w: world_mod.E1M1World, cmds: str) -> list[str]:
    final = list(w.run(cmds))
    return ['blank'] * (len(cmds) * 12) + final


def verify_crafted_font(
    w: world_mod.E1M1World,
    td_path: Path,
    ct_bin: Path,
    tag: str,
    init_state: tuple[str, ...],
    cases: list[tuple[str, dict[int, str]]],
) -> None:
    """Build a sim font seeded with init_state and verify world, HarfBuzz, and CoreText agree."""
    w_c = copy.copy(w)
    w_c.initial_state = init_state
    ttf_path = td_path / f'e1m1_crafted_{tag}.ttf'
    sim_build.build_sim_font(ttf_path, world=w_c, hide_mode='blank')
    hb_font, hb_order, _ = build_hb_font(ttf_path)
    texts = ['^' + cmds for cmds, _ in cases]
    ct_results = run_coretext(ct_bin, ttf_path, texts, repeats=1)
    for (cmds, wants), text, ct_res in zip(cases, texts, ct_results):
        exp = expected_glyphs(w_c, cmds)
        hb_names, _ = shape_hb(hb_font, hb_order, text)
        ct_names = [hb_order[g] for g in ct_res['ids']]
        assert hb_names == exp, (
            f'Crafted font {tag} HarfBuzz mismatch for {cmds!r}:\n'
            f'  exp tail: {exp[-12:]}\n  hb  tail: {hb_names[-12:]}'
        )
        assert ct_names == exp, (
            f'Crafted font {tag} CoreText mismatch for {cmds!r}:\n'
            f'  exp tail: {exp[-12:]}\n  ct  tail: {ct_names[-12:]}'
        )
        tail = hb_names[-12:]
        for idx, want in wants.items():
            assert tail[idx] == want, (
                f'Crafted font {tag}: expected state[{idx}]={want} for {cmds!r}, got {tail[idx]}'
            )


def main() -> None:
    w = world_mod.E1M1World()
    full_cmds, events = find_full_playthrough(w)
    print(f'=== E1M1 Full Playthrough ({len(full_cmds)} ticks) ===')
    print(f'  Commands: {full_cmds}')
    for ev in events:
        print(' ', ev)
    final_py = w.run(full_cmds)
    print('  Final state:', final_py)

    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        ttf_path = td_path / 'e1m1_sim.ttf'
        ct_bin = td_path / 'coretext'

        build_stats = sim_build.build_sim_font(ttf_path, world=w, hide_mode='blank')
        print('\n=== Build Stats ===')
        print(json.dumps(build_stats, indent=2))
        assert build_stats['total_glyphs'] < 2000
        assert build_stats['tickstep_rules'] < 15000
        assert build_stats['build_seconds'] < 20.0

        # Compile CoreText harness
        subprocess.run(
            ['swiftc', '-O', str(CORETEXT_SWIFT), '-o', str(ct_bin)],
            check=True,
        )

        hb_font, glyph_order, _ = build_hb_font(ttf_path)

        # Build negative & edge-case scenarios
        scenarios: dict[str, str] = {}
        # 1. Full playthrough
        scenarios['full_playthrough'] = full_cmds

        # 2. Closed door blocks passage + remote u does not open door + wrong-facing u
        nav_d1, h_d1 = _nav_cmds(w, w.spawn_cell, world_mod.START_HEADING, 'c20', allow_doors=False)
        turn_d1 = _shortest_turn(h_d1, w.door_cells['d1']['c20'])
        scenarios['remote_u_and_closed_door'] = 'u' + nav_d1 + _shortest_turn(h_d1, 2) + 'u' + _shortest_turn(2, w.door_cells['d1']['c20']) + 'w'
        st_rc = w.run(scenarios['remote_u_and_closed_door'])
        assert st_rc[0] == 'c20' and st_rc[2] == 'd1_closed', f'Expected blocked at c20/d1_closed, got {st_rc}'

        # 3. Door auto-closes after idle ticks and re-blocks
        scenarios['door_autoclose'] = nav_d1 + turn_d1 + 'u' + ('.' * 20) + 'w'
        st_ac = w.run(scenarios['door_autoclose'])
        assert st_ac[0] == 'c20' and st_ac[2] == 'd1_closed', f'Expected auto-closed & blocked, got {st_ac}'

        # 4. w.. moves and advances idle ticks (door & enemy timers)
        scenarios['idle_ticks_door'] = nav_d1 + turn_d1 + 'u.'
        st_it = w.run(scenarios['idle_ticks_door'])
        assert st_it[2] == 'd1_open_0', f'Expected d1_open_0 after u., got {st_it[2]}'
        scenarios['idle_ticks_door_2'] = nav_d1 + turn_d1 + 'u..'
        assert w.run(scenarios['idle_ticks_door_2'])[2] == 'd1_open_1'

        # 5. Standing in front of alive enemy -> attacks -> HP=0 (DEAD) -> frozen movement
        # Open Door 1, step into c21 facing E1, stand still until dead, then try moving/turning/firing
        stand_seq = nav_d1 + turn_d1 + 'u.w' + ('.' * 55) + 'wsadqeuf'
        scenarios['enemy_kills_player_and_freeze'] = stand_seq
        st_dead = w.run(stand_seq)
        st_before_frozen = w.run(stand_seq[:-8])
        assert st_dead[11] == 'hp_0', f'Expected hp_0 (DEAD), got {st_dead[11]}'
        assert st_dead[0] == st_before_frozen[0] and st_dead[1] == st_before_frozen[1], 'DEAD player moved!'
        assert st_dead[6] == st_before_frozen[6], 'DEAD player fired weapon!'

        # 6. Ammo exhaustion prevents firing; Shells #43 (pk1) restores ammo
        drain = 'f..' * world_mod.START_AMMO + 'f'
        scenarios['ammo_exhaustion'] = drain
        st_empty = w.run(drain)
        assert st_empty[6] == 'w_ready_0', f'Expected w_ready_0 after {world_mod.START_AMMO + 1} f, got {st_empty[6]}'
        # Navigate after emptying ammo to c52 (Shells #43) and fire!
        nav_pk1, _ = _nav_cmds(w, w.spawn_cell, world_mod.START_HEADING, 'c20', allow_doors=False)
        st_tmp = w.run(drain)
        nav_to_c20, h_tmp = _nav_cmds(w, st_tmp[0], int(st_tmp[1][1:]), 'c20', allow_doors=False)
        refill_cmds = drain + nav_to_c20 + _shortest_turn(h_tmp, w.door_cells['d1']['c20']) + 'u.w'
        st_tmp = w.run(refill_cmds)
        nav_to_c52, _ = _nav_cmds(w, st_tmp[0], int(st_tmp[1][1:]), 'c52', allow_doors=False)
        refill_cmds += nav_to_c52 + 'f'
        scenarios['ammo_refill_and_fire'] = refill_cmds
        st_ref = w.run(refill_cmds)
        assert st_ref[6] == 'w_fire_7', f'Expected w_fire_7 after Shells refill + f, got {st_ref[6]}'

        # 6b. Rapid refire during cool phase (cool + f -> fire!)
        scenarios['rapid_refire_cool'] = 'fff'
        st_rf1 = w.run('f')
        st_rf2 = w.run('ff')
        st_rf3 = w.run('fff')
        assert st_rf1[6] == f'w_fire_{world_mod.START_AMMO - 1}', f'Expected fire after f, got {st_rf1[6]}'
        assert st_rf2[6] == f'w_cool_{world_mod.START_AMMO - 1}', f'Expected cool after ff, got {st_rf2[6]}'
        assert st_rf3[6] == f'w_fire_{world_mod.START_AMMO - 2}', f'Expected refire after fff, got {st_rf3[6]}'

        # 6c. Intuitive Hangar walk from spawn (c00) to Door 1 (c20)
        hangar_walk = 'wwwwweewwqqwwwew'
        scenarios['hangar_walk_to_d1'] = hangar_walk
        assert w.run(hangar_walk)[0] == 'c20', f'Expected c20 after {hangar_walk}, got {w.run(hangar_walk)}'

        # 7. Pickups cannot be collected twice
        nav_pk0, h_pk0 = _nav_cmds(w, w.spawn_cell, world_mod.START_HEADING, 'c07', allow_doors=False)
        st_p1 = w.run(nav_pk0)
        assert st_p1[5] == 'pk_got0_001' and st_p1[11] == 'hp_12'
        # Step back off and onto c07
        revisit = nav_pk0 + 's' + 'w'
        scenarios['pickup_no_double_collect'] = revisit
        st_p2 = w.run(revisit)
        assert st_p2[0] == 'c07' and st_p2[5] == 'pk_001', f'Pickup double collected: {st_p2[5]}'

        # 8. Enemy pain state (Imp e3 has 3 HP -> pain -> 0 -> pain -> dead)
        nav_e3, _ = _nav_cmds(w, w.spawn_cell, world_mod.START_HEADING, 'c20', allow_doors=False)
        st_x = w.run(nav_e3)
        s_e3 = nav_e3 + _shortest_turn(int(st_x[1][1:]), 0) + 'u.w'
        st_x = w.run(s_e3)
        nav_c52, h_c52 = _nav_cmds(w, st_x[0], int(st_x[1][1:]), 'c52', allow_doors=False)
        s_e3 += nav_c52 + _shortest_turn(h_c52, w.door_cells['d2']['c52']) + 'u.'
        # First hit on Imp e3 (3 HP -> 2_pain)
        s_e3_hit1 = s_e3 + 'f'
        scenarios['enemy_pain_hit1'] = s_e3_hit1
        assert w.run(s_e3_hit1)[9] == 'e3_2_pain', f'Expected e3_2_pain, got {w.run(s_e3_hit1)[9]}'
        s_e3_after = s_e3_hit1 + '.'
        scenarios['enemy_pain_recover'] = s_e3_after
        st_pain_recover = w.run(s_e3_after)
        assert st_pain_recover[9] == 'e3_2_wind', f'Expected e3_2_wind after pain in view, got {st_pain_recover[9]}'

        # 8b. DOOM enemy AI semantics: front-arc wake, alert persistence, pain->wind
        wake_path = nav_d1 + turn_d1 + 'u.w' + _nav_cmds(w, 'c21', 0, 'c33', allow_doors=False)[0]
        assert w.run(wake_path[:-1])[8] == 'e2_2_idle', 'e2 woke before entering front arc'
        st_wake = w.run(wake_path)
        assert st_wake[8] == 'e2_2_wake', f'Expected e2_2_wake on entering front arc, got {st_wake[8]}'
        scenarios['e2_idle_to_wake'] = wake_path
        scenarios['e2_alert_out_of_view'] = wake_path + 's'
        assert w.run(wake_path + 's')[8] == 'e2_2_ch1', (
            f'Alert e2 must persist at ch1 out of view, got {w.run(wake_path + "s")[8]}'
        )

        # Crafted world.step checks for exact cells/states (also compiled & shaped below).
        def _crafted(overrides: dict[int, str]) -> tuple[str, ...]:
            st = list(w.initial_state)
            for idx, val in overrides.items():
                st[idx] = val
            return tuple(st)

        # 6d. Computer room loop: the central raised platform is surrounded by
        # WAD-walkable north/east and south corridors, so the player can leave
        # the room for the Zigzag section from the platform or either side.
        for src in ('c24', 'c25', 'c26', 'c32'):
            loop_cmds, _ = _nav_cmds(w, src, 0, 'c36', allow_doors=False)
            assert loop_cmds, f'No doorless route from {src} to Zigzag room'
        st_c24_east = _crafted({0: 'c24', 1: 'h0'})
        assert w.step(st_c24_east, 'd')[0] == 'c80', (
            'Strafe right from c24 facing east must enter the computer room south corridor'
        )
        st_c31_north = _crafted({0: 'c31', 1: 'h2'})
        assert w.step(st_c31_north, 'w')[0] == 'c74', (
            'North corridor must be reachable from c31 facing north'
        )
        st_c74_east = _crafted({0: 'c74', 1: 'h0'})
        assert w.step(st_c74_east, 'w')[0] == 'c75', (
            'North corridor must continue east from c74'
        )

        st_behind = _crafted({0: 'c39', 1: 'h2'})
        assert w.step(st_behind, '.')[8] == 'e2_2_idle', 'Idle e2 must stay idle when player is behind it'
        st_front = _crafted({0: 'c29', 1: 'h2'})
        assert w.step(st_front, '.')[8] == 'e2_2_wake', 'Idle e2 must wake on front-arc cell c29'
        st_pain_alert = _crafted({0: 'c52', 1: 'h6', 3: 'd2_open_0', 8: 'e2_2_ch1', 9: 'e3_2_pain'})
        st_pa_next = w.step(st_pain_alert, '.')
        assert st_pa_next[8] == 'e2_2_ch1', f'Alert e2 reverted out of view: {st_pa_next[8]}'
        assert st_pa_next[9] == 'e3_2_wind', f'Pain Imp must wind up in view, got {st_pa_next[9]}'

        # Same enemy AI semantics in the compiled GSUB font (crafted initial states).
        for tag, init_st, checks in (
            ('behind_idle', st_behind, {8: 'e2_2_idle'}),
            ('front_wake', st_front, {8: 'e2_2_wake'}),
            ('pain_wind_alert', st_pain_alert, {8: 'e2_2_ch1', 9: 'e3_2_wind'}),
        ):
            w_ai = copy.copy(w)
            w_ai.initial_state = init_st
            ai_ttf = td_path / f'e1m1_ai_{tag}.ttf'
            sim_build.build_sim_font(ai_ttf, world=w_ai, hide_mode='blank')
            ai_hb, ai_order, _ = build_hb_font(ai_ttf)
            ai_names, _ = shape_hb(ai_hb, ai_order, '^.')
            exp_state = list(w.step(init_st, '.'))
            assert ai_names[-12:] == exp_state, (
                f'AI font mismatch for {tag}: {ai_names[-12:]} != {exp_state}'
            )
            for idx, want in checks.items():
                assert ai_names[-12:][idx] == want, (
                    f'AI font {tag}: expected state[{idx}]={want}, got {ai_names[-12:][idx]}'
                )
        print('  PASS: DOOM enemy AI semantics verified in world.step, crafted sim fonts, and scenarios.')

        # 8c. Health & healing semantics (world.step)
        # MAX_HP clamping on heal (Health Bonus +2 and Medikit +4 cap at 12) and single-use.
        for v in (11, 12):
            st_hb = _crafted({0: 'c07', 5: 'pk_000', 11: f'hp_{v}'})
            st_hb1 = w.step(st_hb, '.')
            assert st_hb1[5] == 'pk_got0_001' and st_hb1[11] == 'hp_12', (
                f'Health Bonus must cap HP at {world_mod.MAX_HP}: {st_hb1}'
            )
            st_hb2 = w.step(st_hb1, '.')
            assert st_hb2[5] == 'pk_001' and st_hb2[11] == 'hp_12', (
                f'Health Bonus must be single-use: {st_hb2}'
            )
            st_mk = _crafted({0: 'c56', 5: 'pk_000', 11: f'hp_{v}'})
            st_mk1 = w.step(st_mk, '.')
            assert st_mk1[5] == 'pk_got2_100' and st_mk1[11] == 'hp_12', (
                f'Medikit must cap HP at {world_mod.MAX_HP}: {st_mk1}'
            )
            st_mk2 = w.step(st_mk1, '.')
            assert st_mk2[5] == 'pk_100' and st_mk2[11] == 'hp_12', (
                f'Medikit must be single-use: {st_mk2}'
            )

        # Cap healing at MAX_HP BEFORE subtracting same-tick enemy damage (DOOM P_GiveBody).
        for v in (9, 10, 11, 12):
            st_ord = _crafted({0: 'c56', 5: 'pk_000', 9: 'e3_3_wind', 11: f'hp_{v}'})
            st_ord1 = w.step(st_ord, '.')
            assert st_ord1[9] == 'e3_3_atk', f'Expected Imp e3 to attack, got {st_ord1[9]}'
            assert st_ord1[5] == 'pk_got2_100', f'Expected Medikit pickup, got {st_ord1[5]}'
            assert st_ord1[11] == 'hp_10', (
                f'Heal must cap before same-tick damage: hp_{v} + 4 - 2 -> hp_10, got {st_ord1[11]}'
            )

        # Multi-enemy simultaneous damage: e2 (1) + e3 (2) = 3; e3 (2) + e4 (2) = 4.
        st_multi_23 = _crafted({0: 'c49', 3: 'd2_open_0', 8: 'e2_2_wind', 9: 'e3_3_wind', 11: 'hp_10'})
        st_multi_23_t = w.step(st_multi_23, '.')
        assert st_multi_23_t[8] == 'e2_2_atk' and st_multi_23_t[9] == 'e3_3_atk'
        assert st_multi_23_t[11] == 'hp_7', f'Expected combined 3 dmg -> hp_7, got {st_multi_23_t[11]}'
        st_multi_34 = _crafted({0: 'c59', 4: 'd3_open_0', 9: 'e3_3_wind', 10: 'e4_3_wind', 11: 'hp_10'})
        st_multi_34_t = w.step(st_multi_34, '.')
        assert st_multi_34_t[9] == 'e3_3_atk' and st_multi_34_t[10] == 'e4_3_atk'
        assert st_multi_34_t[11] == 'hp_6', f'Expected combined 4 dmg -> hp_6, got {st_multi_34_t[11]}'
        st_multi_lethal = _crafted({0: 'c49', 3: 'd2_open_0', 8: 'e2_2_wind', 9: 'e3_3_wind', 11: 'hp_1'})
        assert w.step(st_multi_lethal, '.')[11] == 'hp_0', 'Combined damage must clamp HP at 0'

        # 8d. Ammo & weapon semantics (world.step)
        st_ready0 = _crafted({6: 'w_ready_0'})
        assert w.step(st_ready0, 'f')[6] == 'w_ready_0', 'w_ready_0 must not fire'
        st_cool0 = _crafted({6: 'w_cool_0'})
        assert w.step(st_cool0, 'f')[6] == 'w_ready_0', 'w_cool_0 must not fire'
        assert w.step(st_cool0, '.')[6] == 'w_ready_0'

        # Last bullet w_ready_1 + f -> w_fire_0 still shoots and kills an aimed enemy with LOS.
        st_last = _crafted({0: 'c20', 1: 'h0', 2: 'd1_open_0', 6: 'w_ready_1', 7: 'e1_1_ch1'})
        st_last_t = w.step(st_last, 'f')
        assert st_last_t[6] == 'w_fire_0', f'Last bullet must transition to w_fire_0: {st_last_t[6]}'
        assert st_last_t[7] == 'e1_dead', f'Last bullet must kill aimed 1-HP enemy: {st_last_t[7]}'
        assert 'w_fire_0' in w.weapon_fire_states

        # Shells pk1 caps ammo at MAX_AMMO (15) and never double-refills.
        st_sh = _crafted({0: 'c52', 5: 'pk_000', 6: 'w_ready_12'})
        st_sh1 = w.step(st_sh, '.')
        assert st_sh1[5] == 'pk_got1_010' and st_sh1[6] == 'w_ready_15', (
            f'Shells must cap ammo at {world_mod.MAX_AMMO}: {st_sh1[5]}/{st_sh1[6]}'
        )
        st_sh2 = w.step(st_sh1, '.')
        assert st_sh2[5] == 'pk_010' and st_sh2[6] == 'w_ready_15', (
            f'Shells must not double-refill: {st_sh2[5]}/{st_sh2[6]}'
        )
        st_sh_got = _crafted({0: 'c52', 5: 'pk_got1_010', 6: 'w_ready_12'})
        assert w.step(st_sh_got, '.')[6] == 'w_ready_12', 'Collected Shells must not refill again'

        # 8e. Death (hp_0) semantics (world.step)
        # Sticky hp_0 even while enemy attacks continue.
        st_dead_atk = _crafted({0: 'c56', 9: 'e3_3_wind', 11: 'hp_0'})
        st_dead_atk_t = w.step(st_dead_atk, '.')
        assert st_dead_atk_t[9] == 'e3_3_atk' and st_dead_atk_t[11] == 'hp_0', (
            f'hp_0 must be sticky under attack: {st_dead_atk_t[9]}/{st_dead_atk_t[11]}'
        )

        # Dead player blocked from moving, turning, firing, and picking up items.
        st_dead = _crafted({0: 'c07', 1: 'h2', 5: 'pk_000', 6: 'w_fire_5', 11: 'hp_0'})
        for cmd in ('w', 's', 'a', 'd', 'q', 'e'):
            st_dead_t = w.step(st_dead, cmd)
            assert st_dead_t[0] == 'c07' and st_dead_t[1] == 'h2', (
                f'Dead player must not move/turn on {cmd!r}: {st_dead_t}'
            )
        assert w.step(st_dead, 'f')[6] == 'w_fire_5', 'Dead player must not fire'
        assert w.step(st_dead, '.')[5] == 'pk_000', 'Dead player must not pick up items'
        # Alive control at same cell moves, turns, fires, and collects.
        st_alive = _crafted({0: 'c07', 1: 'h2', 5: 'pk_000', 6: 'w_ready_12', 11: 'hp_10'})
        assert w.step(st_alive, 'w')[0] == 'c08'
        assert w.step(st_alive, 'q')[1] == 'h3'
        assert w.step(st_alive, 'f')[6] == 'w_fire_11'
        assert w.step(st_alive, '.')[5] == 'pk_got0_001'

        # Dead player blocked from opening a closed door while facing it.
        st_dead_door = _crafted({0: 'c20', 1: 'h0', 2: 'd1_closed', 6: 'w_ready_12', 11: 'hp_0'})
        st_dead_door_t = w.step(st_dead_door, 'u')
        assert st_dead_door_t[0] == 'c20' and st_dead_door_t[2] == 'd1_closed', (
            f'Dead player must not open closed Door 1: {st_dead_door_t}'
        )
        st_alive_door = _crafted({0: 'c20', 1: 'h0', 2: 'd1_closed', 11: 'hp_10'})
        assert w.step(st_alive_door, 'u')[2] == 'd1_o1', 'Alive player facing Door 1 must open it'

        # Dead player blocked from collecting the Medikit.
        st_dead_mk = _crafted({0: 'c56', 5: 'pk_000', 11: 'hp_0'})
        assert w.step(st_dead_mk, '.')[5] == 'pk_000', 'Dead player must not collect Medikit'

        # Dead player blocked from activating the exit switch / winning.
        st_dead_exit = _crafted({0: 'c61', 1: 'h4', 6: 'w_ready_12', 11: 'hp_0'})
        st_dead_exit_t = w.step(st_dead_exit, 'u')
        assert st_dead_exit_t[0] == 'c61' and st_dead_exit_t[11] == 'hp_0', (
            f'Dead player must not win via exit switch: {st_dead_exit_t[0]}'
        )
        st_alive_exit = _crafted({0: 'c61', 1: 'h4', 11: 'hp_10'})
        assert w.step(st_alive_exit, 'u')[0] == 'c_win', 'Alive player facing exit switch must win'

        # Weapon phase frozen on hp_0 and c_win.
        alive_advance = {'w_fire_5': 'w_cool_5', 'w_cool_5': 'w_ready_5', 'w_ready_5': 'w_ready_5'}
        for phase in ('w_fire_5', 'w_cool_5', 'w_ready_5'):
            st_dead_w = _crafted({6: phase, 11: 'hp_0'})
            assert w.step(st_dead_w, '.')[6] == phase, f'Dead weapon phase must freeze: {phase}'
            assert w.step(st_dead_w, 'f')[6] == phase, f'Dead player must not fire from {phase}'
            st_alive_w = _crafted({6: phase, 11: 'hp_10'})
            assert w.step(st_alive_w, '.')[6] == alive_advance[phase]
            for cmd in ('.', 'f'):
                st_won = _crafted({0: 'c_win', 6: phase, 11: 'hp_10'})
                st_won_t = w.step(st_won, cmd)
                assert st_won_t[6] == phase, (
                    f'Won weapon phase must freeze: {phase} on {cmd!r} -> {st_won_t[6]}'
                )
        # Winning tick itself freezes cool -> ready (cell_t == c_win).
        st_win_tick = _crafted({0: 'c61', 1: 'h4', 6: 'w_cool_5', 11: 'hp_10'})
        st_win_tick_t = w.step(st_win_tick, 'u')
        assert st_win_tick_t[0] == 'c_win' and st_win_tick_t[6] == 'w_cool_5', (
            f'Winning tick must freeze weapon phase: {st_win_tick_t[0]}/{st_win_tick_t[6]}'
        )
        assert w.step(st_win_tick_t, '.')[6] == 'w_cool_5'

        # 8f. Additional natural scenarios for compiled-font verification (HB + CoreText).
        # Zero-ammo firing blocked in ready phase (existing ammo_exhaustion) and cool phase.
        zero_ready = 'f..' * world_mod.START_AMMO
        assert w.run(zero_ready)[6] == 'w_ready_0'
        zero_cool = 'f..' * (world_mod.START_AMMO - 1) + 'f.'
        assert w.run(zero_cool)[6] == 'w_cool_0'
        assert w.run(zero_cool + 'f')[6] == 'w_ready_0'
        scenarios['ammo_zero_cool_phase'] = zero_cool
        scenarios['ammo_zero_cool_blocked'] = zero_cool + 'f'

        # Last bullet from natural playthrough: hit e1 once, spend 10 bullets facing away,
        # then fire the final bullet (w_ready_1 -> w_fire_0) to kill e1.
        cmds_lb: list[str] = []
        nav_lb, _ = _nav_cmds(w, w.spawn_cell, world_mod.START_HEADING, 'c20', allow_doors=False)
        cmds_lb.append(nav_lb)
        st_lb = w.run(''.join(cmds_lb))
        cmds_lb.append(_shortest_turn(int(st_lb[1][1:]), w.door_cells['d1']['c20']))
        cmds_lb.append('u.fqq')  # open d1, shoot e1 (2->1 HP), fire->cool, turn away (h2)
        cmds_lb.append('f..' * (world_mod.START_AMMO - 2))  # 10 more shots -> w_ready_1
        st_lb = w.run(''.join(cmds_lb))
        cmds_lb.append(_shortest_turn(int(st_lb[1][1:]), 0))
        st_lb = w.run(''.join(cmds_lb))
        if st_lb[2] not in w.door_open_sets['d1']:
            cmds_lb.append('u.')
        lb_base = ''.join(cmds_lb)
        st_lb_base = w.run(lb_base)
        assert st_lb_base[0] == 'c20' and st_lb_base[1] == 'h0'
        assert st_lb_base[6] == 'w_ready_1', f'Expected w_ready_1, got {st_lb_base[6]}'
        assert st_lb_base[7].startswith('e1_1_'), f'Expected e1 at 1 HP, got {st_lb_base[7]}'
        assert st_lb_base[11] != 'hp_0', 'Player died before last-bullet test'
        scenarios['last_bullet_ready'] = lb_base
        scenarios['last_bullet_kills_enemy'] = lb_base + 'f'
        st_lb_final = w.run(lb_base + 'f')
        assert st_lb_final[6] == 'w_fire_0' and st_lb_final[7] == 'e1_dead', (
            f'Last bullet must kill e1: {st_lb_final[6]}/{st_lb_final[7]}'
        )

        # Shells pk1 caps ammo at 15 when collected at high ammo and never double-refills.
        cmds_sc: list[str] = []
        nav_sc, _ = _nav_cmds(w, w.spawn_cell, world_mod.START_HEADING, 'c20', allow_doors=False)
        cmds_sc.append(nav_sc)
        st_sc = w.run(''.join(cmds_sc))
        cmds_sc.append(_shortest_turn(int(st_sc[1][1:]), w.door_cells['d1']['c20']))
        cmds_sc.append('u.w')
        st_sc = w.run(''.join(cmds_sc))
        nav_c52, _ = _nav_cmds(w, st_sc[0], int(st_sc[1][1:]), 'c52', allow_doors=False)
        cmds_sc.append(nav_c52)
        shells_base = ''.join(cmds_sc)
        st_sh_arrive = w.run(shells_base)
        assert st_sh_arrive[0] == 'c52' and st_sh_arrive[5] == 'pk_got1_010', f'Expected Shells pickup: {st_sh_arrive}'
        assert st_sh_arrive[6] == 'w_ready_15', f'Expected capped ammo 15: {st_sh_arrive[6]}'
        nav_off, h_off = _nav_cmds(w, 'c52', int(st_sh_arrive[1][1:]), 'c51', allow_doors=False)
        nav_back, _ = _nav_cmds(w, 'c51', h_off, 'c52', allow_doors=False)
        shells_revisit = shells_base + nav_off + nav_back
        st_sh_revisit = w.run(shells_revisit)
        assert st_sh_revisit[0] == 'c52' and st_sh_revisit[5] == 'pk_010', f'Expected collected mask: {st_sh_revisit}'
        assert st_sh_revisit[6] == 'w_ready_15', f'Shells double-refilled: {st_sh_revisit[6]}'
        scenarios['shells_cap_15'] = shells_base
        scenarios['shells_no_double_refill'] = shells_revisit

        # Sticky hp_0 under long continued enemy attacks in natural playthrough.
        dead_long = stand_seq + ('.' * 30)
        scenarios['dead_sticky_under_attacks'] = dead_long
        st_dead_long = w.run(dead_long)
        assert st_dead_long[11] == 'hp_0', f'hp_0 must stay sticky under attacks: {st_dead_long[11]}'
        assert st_dead_long[0] == st_before_frozen[0] and st_dead_long[1] == st_before_frozen[1], (
            'Dead player moved during long freeze'
        )
        assert st_dead_long[6] == st_before_frozen[6], 'Dead player weapon changed during long freeze'

        # 8g. Crafted GSUB fonts (HarfBuzz + CoreText) for exact-state health/ammo/death cases.
        verify_crafted_font(
            w, td_path, ct_bin, 'heal_bonus_cap',
            _crafted({0: 'c07', 5: 'pk_000', 11: 'hp_11'}),
            [
                ('.', {0: 'c07', 5: 'pk_got0_001', 11: 'hp_12'}),
                ('..', {0: 'c07', 5: 'pk_001', 11: 'hp_12'}),
            ],
        )
        verify_crafted_font(
            w, td_path, ct_bin, 'medikit_cap',
            _crafted({0: 'c56', 5: 'pk_000', 11: 'hp_11'}),
            [
                ('.', {0: 'c56', 5: 'pk_got2_100', 9: 'e3_3_wake', 11: 'hp_12'}),
                ('..', {0: 'c56', 5: 'pk_100', 9: 'e3_3_ch1', 11: 'hp_12'}),
            ],
        )
        for v in (9, 10, 11, 12):
            verify_crafted_font(
                w, td_path, ct_bin, f'heal_order_hp{v}',
                _crafted({0: 'c56', 5: 'pk_000', 9: 'e3_3_wind', 11: f'hp_{v}'}),
                [('.', {0: 'c56', 5: 'pk_got2_100', 9: 'e3_3_atk', 11: 'hp_10'})],
            )
        verify_crafted_font(
            w, td_path, ct_bin, 'multi_e2_e3',
            _crafted({0: 'c49', 3: 'd2_open_0', 8: 'e2_2_wind', 9: 'e3_3_wind', 11: 'hp_10'}),
            [('.', {0: 'c49', 3: 'd2_open_1', 8: 'e2_2_atk', 9: 'e3_3_atk', 11: 'hp_7'})],
        )
        verify_crafted_font(
            w, td_path, ct_bin, 'multi_e3_e4',
            _crafted({0: 'c59', 4: 'd3_open_0', 9: 'e3_3_wind', 10: 'e4_3_wind', 11: 'hp_10'}),
            [('.', {0: 'c59', 4: 'd3_open_1', 9: 'e3_3_atk', 10: 'e4_3_atk', 11: 'hp_6'})],
        )
        verify_crafted_font(
            w, td_path, ct_bin, 'last_bullet_kill',
            _crafted({0: 'c20', 1: 'h0', 2: 'd1_open_0', 6: 'w_ready_1', 7: 'e1_1_ch1'}),
            [('f', {0: 'c20', 6: 'w_fire_0', 7: 'e1_dead', 11: 'hp_10'})],
        )
        verify_crafted_font(
            w, td_path, ct_bin, 'shells_cap_crafted',
            _crafted({0: 'c52', 5: 'pk_000', 6: 'w_ready_12'}),
            [
                ('.', {0: 'c52', 5: 'pk_got1_010', 6: 'w_ready_15'}),
                ('..', {0: 'c52', 5: 'pk_010', 6: 'w_ready_15'}),
            ],
        )
        verify_crafted_font(
            w, td_path, ct_bin, 'dead_move_pickup_fire',
            _crafted({0: 'c07', 1: 'h2', 5: 'pk_000', 6: 'w_fire_5', 11: 'hp_0'}),
            [
                ('w', {0: 'c07', 1: 'h2', 5: 'pk_000', 6: 'w_fire_5', 11: 'hp_0'}),
                ('q', {0: 'c07', 1: 'h2', 6: 'w_fire_5', 11: 'hp_0'}),
                ('e', {0: 'c07', 1: 'h2', 6: 'w_fire_5', 11: 'hp_0'}),
                ('f', {0: 'c07', 6: 'w_fire_5', 11: 'hp_0'}),
                ('.', {0: 'c07', 5: 'pk_000', 6: 'w_fire_5', 11: 'hp_0'}),
            ],
        )
        verify_crafted_font(
            w, td_path, ct_bin, 'dead_pickup_cool_attack',
            _crafted({0: 'c56', 5: 'pk_000', 6: 'w_cool_5', 9: 'e3_3_wind', 11: 'hp_0'}),
            [
                ('.', {0: 'c56', 5: 'pk_000', 6: 'w_cool_5', 9: 'e3_3_atk', 11: 'hp_0'}),
                ('..', {0: 'c56', 5: 'pk_000', 6: 'w_cool_5', 9: 'e3_3_rec', 11: 'hp_0'}),
            ],
        )
        verify_crafted_font(
            w, td_path, ct_bin, 'dead_door_blocked',
            _crafted({0: 'c20', 1: 'h0', 2: 'd1_closed', 6: 'w_ready_12', 11: 'hp_0'}),
            [('u', {0: 'c20', 1: 'h0', 2: 'd1_closed', 6: 'w_ready_12', 11: 'hp_0'})],
        )
        verify_crafted_font(
            w, td_path, ct_bin, 'dead_exit_blocked',
            _crafted({0: 'c61', 1: 'h4', 6: 'w_ready_12', 11: 'hp_0'}),
            [('u', {0: 'c61', 1: 'h4', 6: 'w_ready_12', 11: 'hp_0'})],
        )
        verify_crafted_font(
            w, td_path, ct_bin, 'win_cool_freeze',
            _crafted({0: 'c61', 1: 'h4', 6: 'w_cool_5', 11: 'hp_10'}),
            [
                ('u', {0: 'c_win', 1: 'h4', 6: 'w_cool_5', 11: 'hp_10'}),
                ('u.', {0: 'c_win', 1: 'h4', 6: 'w_cool_5', 11: 'hp_10'}),
                ('uf', {0: 'c_win', 1: 'h4', 6: 'w_cool_5', 11: 'hp_10'}),
            ],
        )
        verify_crafted_font(
            w, td_path, ct_bin, 'won_fire_freeze',
            _crafted({0: 'c_win', 1: 'h4', 6: 'w_fire_5', 11: 'hp_10'}),
            [
                ('.', {0: 'c_win', 1: 'h4', 6: 'w_fire_5', 11: 'hp_10'}),
                ('f', {0: 'c_win', 1: 'h4', 6: 'w_fire_5', 11: 'hp_10'}),
                ('q', {0: 'c_win', 1: 'h4', 6: 'w_fire_5', 11: 'hp_10'}),
            ],
        )
        print('  PASS: Health/ammo/death semantics verified in world.step and crafted GSUB fonts (HB + CoreText).')

        # 9. Win freeze (cell, heading, pickups, weapon, enemies, HP freeze; open door finishes closing)
        scenarios['win_freeze'] = full_cmds + 'wsadqeuf.'
        st_win_f = w.run(scenarios['win_freeze'])
        assert st_win_f[0] == 'c_win' and st_win_f[1] == final_py[1]
        assert st_win_f[5:] == final_py[5:], f'WIN state changed after extra commands: {st_win_f} != {final_py}'

        # 10. Random fuzz sequences (25 runs, 40-120 ticks)
        rng = random.Random(20261223)
        for i in range(25):
            length = rng.randint(40, 120)
            scenarios[f'fuzz_{i:02d}'] = ''.join(rng.choice(world_mod.COMMANDS) for _ in range(length))

        # Check ALL scenarios in HarfBuzz + CoreText (exact glyph-for-glyph!)
        print(f'\n=== Checking {len(scenarios)} scenarios (Python vs HarfBuzz vs CoreText) ===')
        names = list(scenarios.keys())
        texts = ['^' + scenarios[k] for k in names]
        ct_results = run_coretext(ct_bin, ttf_path, texts, repeats=1)
        for name, text, ct_res in zip(names, texts, ct_results):
            cmds = scenarios[name]
            exp = expected_glyphs(w, cmds)
            hb_names, _ = shape_hb(hb_font, glyph_order, text)
            ct_names = [glyph_order[g] for g in ct_res['ids']]
            assert hb_names == exp, (
                f'HarfBuzz mismatch in {name}:\n'
                f'  exp tail: {exp[-12:]}\n  hb  tail: {hb_names[-12:]}\n'
                f'  len exp={len(exp)} hb={len(hb_names)}'
            )
            assert ct_names == exp, (
                f'CoreText mismatch in {name}:\n'
                f'  exp tail: {exp[-12:]}\n  ct  tail: {ct_names[-12:]}\n'
                f'  len exp={len(exp)} ct={len(ct_names)}'
            )
        print(f'  PASS: All {len(scenarios)} scenarios matched 100% glyph-for-glyph in Python, HarfBuzz, and CoreText!')

        # Alias input tests: uppercase commands, Space -> '.', ellipsis '…' -> '...'
        alias_cases = [
            ('uppercase_walk', '^EWEWQQW', '^ewewqqw'),
            ('uppercase_combat', '^U.F..F', '^u.f..f'),
            ('space_idle', '^w  f', '^w..f'),
            ('ellipsis_idle', '^w…f', '^w...f'),
            ('ellipsis_door_close', '^' + nav_d1 + turn_d1 + 'u' + ('…' * 9) + 'w', '^' + nav_d1 + turn_d1 + 'u' + ('.' * 27) + 'w'),
        ]
        alias_texts = [t for _, t, _ in alias_cases]
        alias_refs = [r for _, _, r in alias_cases]
        ct_alias = run_coretext(ct_bin, ttf_path, alias_texts, repeats=1)
        for (lbl, txt, ref), ct_r in zip(alias_cases, ct_alias):
            hb_a, _ = shape_hb(hb_font, glyph_order, txt)
            hb_r, _ = shape_hb(hb_font, glyph_order, ref)
            ct_a = [glyph_order[g] for g in ct_r['ids']]
            assert hb_a == hb_r, f'HB alias mismatch on {lbl}: {txt} vs {ref}'
            assert ct_a == hb_r, f'CT alias mismatch on {lbl}: {txt} vs {ref}'
        print(f'  PASS: All {len(alias_cases)} alias tests (uppercase, Space, U+2026 ellipsis) matched HB & CoreText!')

        # Fresh-buffer replay check
        hb_a, _ = shape_hb(hb_font, glyph_order, '^' + full_cmds)
        hb_b, _ = shape_hb(hb_font, glyph_order, '^' + full_cmds)
        assert hb_a == hb_b
        print('  PASS: Fresh-buffer replay identical.')

        # Check EVERY prefix of full playthrough in HarfBuzz!
        for k in range(len(full_cmds) + 1):
            pfx = full_cmds[:k]
            exp = expected_glyphs(w, pfx)
            hb_names, _ = shape_hb(hb_font, glyph_order, '^' + pfx)
            assert hb_names == exp, f'HB prefix mismatch at t={k}: {hb_names[-12:]} != {exp[-12:]}'
        print(f'  PASS: All {len(full_cmds) + 1} playthrough prefixes matched 100% in HarfBuzz!')

        # Check sampled prefixes (every 2 ticks + end) of full playthrough in CoreText!
        ct_pfx_indices = list(range(0, len(full_cmds) + 1, 2))
        if ct_pfx_indices[-1] != len(full_cmds):
            ct_pfx_indices.append(len(full_cmds))
        ct_pfx_texts = ['^' + full_cmds[:k] for k in ct_pfx_indices]
        ct_pfx_res = run_coretext(ct_bin, ttf_path, ct_pfx_texts, repeats=1)
        for k, res in zip(ct_pfx_indices, ct_pfx_res):
            exp = expected_glyphs(w, full_cmds[:k])
            ct_names = [glyph_order[g] for g in res['ids']]
            assert ct_names == exp, f'CT prefix mismatch at t={k}: {ct_names[-12:]} != {exp[-12:]}'
        print(f'  PASS: All {len(ct_pfx_indices)} sampled playthrough prefixes matched 100% in CoreText!')

        # Performance benchmarks (full playthrough + scaling up to 2,000 ticks)
        print('\n=== Shaping Latency Benchmarks ===')
        bench_seqs = [
            (f'full_playthrough ({len(full_cmds)} ticks)', full_cmds),
            ('500 ticks', (full_cmds + '.' * 500)[:500]),
            ('1000 ticks', (full_cmds + '.' * 1000)[:1000]),
            ('2000 ticks', (full_cmds + '.' * 2000)[:2000]),
        ]
        bench_texts = ['^' + s for _, s in bench_seqs]
        ct_bench = run_coretext(ct_bin, ttf_path, bench_texts, repeats=5, only_tail=12)
        for (label, cmds), text, ct_r in zip(bench_seqs, bench_texts, ct_bench):
            hb_times = []
            for _ in range(5):
                hb_names, ms = shape_hb(hb_font, glyph_order, text)
                hb_times.append(ms)
            hb_times.sort()
            hb_med = hb_times[len(hb_times) // 2]
            ct_med = ct_r['ms']
            # Verify tail match on scaling runs too
            exp_tail = list(w.run(cmds))
            assert hb_names[-12:] == exp_tail
            assert [glyph_order[g] for g in ct_r['ids']] == exp_tail
            print(f'  {label:28s}: HB={hb_med:6.2f} ms  CT={ct_med:6.2f} ms  out_glyphs={ct_r["count"]}')


if __name__ == '__main__':
    main()
