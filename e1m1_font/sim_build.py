#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
# Note: Compiled E1M1 simulation data derives from DOOM1.WAD (id Software
# shareware WAD). Do not commit WAD-derived .ttf binaries to the repository.
"""Compile the E1M1 15-lane coupled FST into standard OpenType GSUB tables."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables import otTables as ot

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import world as world_mod

CMD_GLYPHS = {
    'w': 'cmd_w',
    's': 'cmd_s',
    'a': 'cmd_a',
    'd': 'cmd_d',
    'q': 'cmd_q',
    'e': 'cmd_e',
    'u': 'cmd_u',
    'f': 'cmd_f',
    '.': 'cmd_dot',
}


def _cmd_tag(c: str) -> str:
    return 'dot' if c == '.' else c


def _make_coverage(glyphs: list[str] | set[str] | frozenset[str] | tuple[str, ...], gid_map: dict[str, int]) -> ot.Coverage:
    cov = ot.Coverage()
    cov.Format = 1
    cov.glyphs = sorted(set(glyphs), key=gid_map.__getitem__)
    return cov


def _make_single_subst_lookup(mapping: dict[str, str], gid_map: dict[str, int]) -> ot.Lookup:
    sub = ot.SingleSubst()
    sub.mapping = dict(mapping)
    lk = ot.Lookup()
    lk.LookupType = 1
    lk.LookupFlag = 0
    lk.SubTable = [sub]
    return lk


def _make_multiple_subst_lookup(mapping: dict[str, list[str]]) -> ot.Lookup:
    sub = ot.MultipleSubst()
    sub.mapping = {k: list(v) for k, v in mapping.items()}
    lk = ot.Lookup()
    lk.LookupType = 2
    lk.LookupFlag = 0
    lk.SubTable = [sub]
    return lk


def _make_chain_format3_subtable(
    backtrack_seq_lr: list[list[str]],
    input_glyphs: list[str],
    lookahead_seq: list[list[str]],
    helper_idx: int,
    gid_map: dict[str, int],
) -> ot.ChainContextSubst:
    """Build a ChainContextSubst Format 3 subtable.

    `backtrack_seq_lr` is in left-to-right buffer order (reversed internally per
    OpenType spec so BacktrackCoverage[0] is immediately before input).
    """
    st = ot.ChainContextSubst()
    st.Format = 3
    st.BacktrackCoverage = [_make_coverage(g, gid_map) for g in reversed(backtrack_seq_lr)]
    st.InputCoverage = [_make_coverage(input_glyphs, gid_map)]
    st.LookAheadCoverage = [_make_coverage(g, gid_map) for g in lookahead_seq]
    rec = ot.SubstLookupRecord()
    rec.SequenceIndex = 0
    rec.LookupListIndex = helper_idx
    st.SubstLookupRecord = [rec]
    return st


def _make_diag_glyph(width: int = 120, height: int = 200) -> object:
    pen = TTGlyphPen(None)
    pen.moveTo((10, 40))
    pen.lineTo((10, 40 + height))
    pen.lineTo((10 + width, 40 + height))
    pen.lineTo((10 + width, 40))
    pen.closePath()
    return pen.glyph()


def build_sim_font(
    output: Path,
    world: world_mod.E1M1World | None = None,
    hide_mode: str = 'blank',
) -> dict:
    """Compile E1M1 simulation TTF to `output` and return build metrics."""
    t0 = time.perf_counter()
    output = Path(output)
    w = world if world is not None else world_mod.E1M1World()

    # Lane state lists (15 lanes)
    lane_lists = [list(s) for s in w.lane_states()]
    (
        all_cell,
        all_head,
        all_d1,
        all_d2,
        all_d3,
        all_pk,
        all_wpn,
        all_e1,
        all_e2,
        all_e3,
        all_e4,
        all_e5,
        all_hp,
        all_tf,
        all_ts,
    ) = lane_lists
    all_states = [g for lane in lane_lists for g in lane]
    enemy_ids = tuple(e.id for e in w.enemies)

    # Disjoint raw input slot glyphs per lane
    raw_cell = {c: f'r_cell_{_cmd_tag(c)}' for c in world_mod.COMMANDS}
    raw_head = {'q': 'r_head_q', 'e': 'r_head_e', 'other': 'r_head_o'}
    raw_doors = {
        'd1': {'u': 'r_d1_u', 'other': 'r_d1_o'},
        'd2': {'u': 'r_d2_u', 'other': 'r_d2_o'},
        'd3': {'u': 'r_d3_u', 'other': 'r_d3_o'},
    }
    raw_pk = 'r_pk'
    raw_wpn = {'f': 'r_wpn_f', 'other': 'r_wpn_o'}
    raw_enemies = {'e1': 'r_e1', 'e2': 'r_e2', 'e3': 'r_e3', 'e4': 'r_e4', 'e5': 'r_e5'}
    raw_hp = 'r_hp'
    raw_tf = 'r_tf'
    raw_ts = 'r_ts'

    all_raw_cell = list(raw_cell.values())
    all_raw_head = list(raw_head.values())
    all_raw_doors = {did: [raw_doors[did]['u'], raw_doors[did]['other']] for did in world_mod.DOOR_IDS}
    all_raw_wpn = [raw_wpn['f'], raw_wpn['other']]

    all_raw = (
        all_raw_cell
        + all_raw_head
        + all_raw_doors['d1']
        + all_raw_doors['d2']
        + all_raw_doors['d3']
        + [raw_pk]
        + all_raw_wpn
        + list(raw_enemies.values())
        + [raw_hp, raw_tf, raw_ts]
    )

    glyph_order = (
        ['.notdef', 'blank', 'seed']
        + list(CMD_GLYPHS.values())
        + ['cmd_ellipsis']
        + all_raw
        + all_states
    )
    gid_map = {g: i for i, g in enumerate(glyph_order)}

    # Minimal diagnostic glyphs (Step 4 replaces/adds COLRv0 + fallback viewport)
    blank_glyph = TTGlyphPen(None).glyph()
    state_glyph = _make_diag_glyph(120, 200)
    glyphs = {}
    metrics = {}
    state_set = set(all_states)
    for g in glyph_order:
        if g in state_set:
            glyphs[g] = state_glyph
            metrics[g] = (140, 0)
        else:
            glyphs[g] = blank_glyph
            metrics[g] = (0, 0)

    cmap = {ord('^'): 'seed', ord(' '): 'cmd_dot', 0x2026: 'cmd_ellipsis'}
    for ch, gname in CMD_GLYPHS.items():
        cmap[ord(ch)] = gname
        if ch.isalpha():
            cmap[ord(ch.upper())] = gname

    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=800, descent=-100)
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-100, usWinAscent=800, usWinDescent=100)
    fb.setupNameTable({
        'familyName': 'FOOM E1M1 Sim',
        'styleName': 'Regular',
        'uniqueFontIdentifier': 'FOOM-E1M1-Sim-1',
        'fullName': 'FOOM E1M1 Sim Regular',
        'psName': 'FOOME1M1Sim-Regular',
        'version': 'Version 1.000',
        'copyright': 'Copyright (c) 2026 Scott Ratchford. MIT. E1M1 data from DOOM1.WAD.',
    })
    fb.setupPost(keepGlyphNames=True)
    fb.setupMaxp()

    # Build GSUB lookup list programmatically
    lookups: list[ot.Lookup] = []

    # Lookup 0: Expand (MultipleSubst)
    expand_map: dict[str, list[str]] = {'seed': list(w.initial_state)}
    for c in world_mod.COMMANDS:
        expand_map[CMD_GLYPHS[c]] = [
            raw_cell[c],
            raw_head[c] if c in ('q', 'e') else raw_head['other'],
            raw_doors['d1']['u'] if c == 'u' else raw_doors['d1']['other'],
            raw_doors['d2']['u'] if c == 'u' else raw_doors['d2']['other'],
            raw_doors['d3']['u'] if c == 'u' else raw_doors['d3']['other'],
            raw_pk,
            raw_wpn['f'] if c == 'f' else raw_wpn['other'],
            raw_enemies['e1'],
            raw_enemies['e2'],
            raw_enemies['e3'],
            raw_enemies['e4'],
            raw_enemies['e5'],
            raw_hp,
            raw_tf,
            raw_ts,
        ]
    dot_raw_slots = expand_map[CMD_GLYPHS['.']]
    expand_map['cmd_ellipsis'] = dot_raw_slots * 3
    expand_idx = len(lookups)
    lookups.append(_make_multiple_subst_lookup(expand_map))

    # Nested SingleSubst helper lookups (one per target lane state)
    helper_idx: dict[str, int] = {}
    lane_raws = [
        (all_cell, all_raw_cell),
        (all_head, all_raw_head),
        (all_d1, all_raw_doors['d1']),
        (all_d2, all_raw_doors['d2']),
        (all_d3, all_raw_doors['d3']),
        (all_pk, [raw_pk]),
        (all_wpn, all_raw_wpn),
        (all_e1, [raw_enemies['e1']]),
        (all_e2, [raw_enemies['e2']]),
        (all_e3, [raw_enemies['e3']]),
        (all_e4, [raw_enemies['e4']]),
        (all_e5, [raw_enemies['e5']]),
        (all_hp, [raw_hp]),
        (all_tf, [raw_tf]),
        (all_ts, [raw_ts]),
    ]
    for st_list, raws in lane_raws:
        for st in st_list:
            helper_idx[st] = len(lookups)
            lookups.append(_make_single_subst_lookup({r: st for r in raws}, gid_map))

    # Precomputed glyph classes for additive rule generation
    hp_alive = [h for h in all_hp if h != 'hp_0']
    cell_not_win = [c for c in all_cell if c != 'c_win']
    tf_not_0 = [s for s in all_tf if s != 'tf_0']
    door_open = {did: sorted(w.door_open_sets[did]) for did in world_mod.DOOR_IDS}
    door_closed_like = {did: sorted(w.door_closed_like[did]) for did in world_mod.DOOR_IDS}
    pk_just_ammo = sorted(w.pickup_just_ammo)
    pk_heal_0 = sorted(s for s in all_pk if s.startswith('pk_got0_'))
    pk_heal_2 = sorted(s for s in all_pk if s.startswith('pk_got2_'))
    wpn_fire = sorted(w.weapon_fire_states)
    e_atk = {eid: sorted(w.enemy_atk_states[eid]) for eid in enemy_ids}
    all_door_lists = {'d1': all_d1, 'd2': all_d2, 'd3': all_d3}
    all_enemy_lists = {'e1': all_e1, 'e2': all_e2, 'e3': all_e3, 'e4': all_e4, 'e5': all_e5}

    # Lookup 1 (top-level): TickStep — ONE single ChainContextSubst lookup!
    step_subtables: list[ot.ChainContextSubst] = []

    def add_rule(bt: list[list[str]], inp: list[str], target: str) -> None:
        step_subtables.append(
            _make_chain_format3_subtable(bt, inp, [], helper_idx[target], gid_map)
        )

    # For 15 lanes, slot backtracks span the full previous tick plus any
    # already-updated current-tick slots: [slot_k_{t-1}..slot_14_{t-1}, slot_0_t..slot_{k-1}_t].

    # --- Slot 0: Cell_t ---
    # BT (13): [Cell, H, D1, D2, D3, Pk, W, E1, E2, E3, E4, E5, HP]
    base_bt_cell = [all_head, all_d1, all_d2, all_d3, all_pk, all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5]
    # Pre-index outgoing edges by source cell
    edges_by_cell: dict[str, list[tuple[int, str, str | None]]] = {c: [] for c in all_cell}
    for (aid, mh), (bid, did) in w.edges.items():
        edges_by_cell[aid].append((mh, bid, did))

    move_cmds = (('w', 0), ('s', 4), ('a', 2), ('d', 6))
    for c in all_cell:
        # Dead freeze
        add_rule([[c]] + base_bt_cell + [['hp_0'], all_tf, all_ts], all_raw_cell, c)
        if c == 'c_win':
            add_rule([[c]] + base_bt_cell + [all_hp, all_tf, all_ts], all_raw_cell, 'c_win')
            continue
        # Exit switch: u on exit_cell facing exit_facing -> c_win
        if c == w.exit_cell:
            add_rule(
                [[c], [f'h{w.exit_facing}'], all_d1, all_d2, all_d3, all_pk, all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5, all_hp, all_tf, all_ts],
                [raw_cell['u']],
                'c_win',
            )
        # Movement edges (door-gated edges check @DoorOpen_{k})
        for mh, nxt, door_id in edges_by_cell[c]:
            d1_c = door_open['d1'] if door_id == 'd1' else all_d1
            d2_c = door_open['d2'] if door_id == 'd2' else all_d2
            d3_c = door_open['d3'] if door_id == 'd3' else all_d3
            for cmd, hoff in move_cmds:
                req_h = (mh - hoff) % 8
                add_rule(
                    [[c], [f'h{req_h}'], d1_c, d2_c, d3_c, all_pk, all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5, all_hp, all_tf, all_ts],
                    [raw_cell[cmd]],
                    nxt,
                )
        # Fallback: stay at c
        add_rule([[c]] + base_bt_cell + [all_hp, all_tf, all_ts], all_raw_cell, c)

    # --- Slot 1: Heading_t ---
    # BT (13): [H, D1, D2, D3, Pk, W, E1, E2, E3, E4, E5, HP, Cell_t]
    mid_head = [all_d1, all_d2, all_d3, all_pk, all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5]
    for hi, h in enumerate(all_head):
        # Dead freeze (HP_{t-1} == hp_0)
        add_rule([[h]] + mid_head + [['hp_0'], all_tf, all_ts, all_cell], all_raw_head, h)
        # Win freeze (Cell_t == c_win — note: if cell_prev was c_win, Cell_t is always c_win too;
        #Wait! What if on the exact tick you press 'u' at exit switch to become c_win? On that tick
        #cmd is 'u', NOT 'q' or 'e', so Heading stays unchanged either way! So checking Cell_t == c_win
        #is 100% identical to checking cell_prev == c_win!)
        add_rule([[h]] + mid_head + [all_hp, all_tf, all_ts, ['c_win']], all_raw_head, h)
        # Turn left (q) and right (e)
        add_rule([[h]] + mid_head + [all_hp, all_tf, all_ts, all_cell], [raw_head['q']], f'h{(hi + 1) % 8}')
        add_rule([[h]] + mid_head + [all_hp, all_tf, all_ts, all_cell], [raw_head['e']], f'h{(hi - 1) % 8}')
        # Fallback
        add_rule([[h]] + mid_head + [all_hp, all_tf, all_ts, all_cell], all_raw_head, h)

    # --- Slots 2, 3, 4: Door1_t, Door2_t, Door3_t ---
    # Slot 2 (D1): BT = [D1, D2, D3, Pk, W, E1, E2, E3, E4, E5, HP, Cell_t, H_t]
    # Slot 3 (D2): BT = [D2, D3, Pk, W, E1, E2, E3, E4, E5, HP, Cell_t, H_t, D1_t]
    # Slot 4 (D3): BT = [D3, Pk, W, E1, E2, E3, E4, E5, HP, Cell_t, H_t, D1_t, D2_t]
    door_bt_tails = {
        'd1': ([all_d2, all_d3, all_pk, all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5], []),
        'd2': ([all_d3, all_pk, all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5], [all_d1]),
        'd3': ([all_pk, all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5], [all_d1, all_d2]),
    }
    for did in world_mod.DOOR_IDS:
        before_hp, after_h = door_bt_tails[did]
        # Open trigger when pressing u at flanking cell facing the door and alive and not win
        for cid, req_h in sorted(w.door_cells[did].items()):
            add_rule(
                [door_closed_like[did]] + before_hp + [hp_alive, all_tf, all_ts, [cid], [f'h{req_h}']] + after_h,
                [raw_doors[did]['u']],
                f'{did}_o1',
            )
        # Advance / stay rules
        for d_st in all_door_lists[did]:
            nxt = w.step_door(did, d_st, 'hp_10', w.spawn_cell, 'h2', '.')
            add_rule(
                [[d_st]] + before_hp + [all_hp, all_tf, all_ts, all_cell, all_head] + after_h,
                all_raw_doors[did],
                nxt,
            )

    # --- Slot 5: Pickups_t ---
    # BT (13): [Pk, W, E1, E2, E3, E4, E5, HP, Cell_t, H_t, D1_t, D2_t, D3_t]
    pk_mid = [all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5]
    pk_tail = [all_head, all_d1, all_d2, all_d3]
    priors_by_mask: dict[int, list[str]] = {m: [] for m in range(8)}
    for s in all_pk:
        priors_by_mask[int(s.split('_')[-1], 2)].append(s)

    for p in w.pickups:
        for mask in range(8):
            if not (mask & (1 << p.bit)):
                target = f'pk_got{p.bit}_{mask | (1 << p.bit):03b}'
                add_rule(
                    [priors_by_mask[mask]] + pk_mid + [hp_alive, all_tf, all_ts, [p.cell_id]] + pk_tail,
                    [raw_pk],
                    target,
                )
    for mask in range(8):
        add_rule(
            [priors_by_mask[mask]] + pk_mid + [all_hp, all_tf, all_ts, all_cell] + pk_tail,
            [raw_pk],
            f'pk_{mask:03b}',
        )

    # --- Slot 6: Weapon_t ---
    # BT (13): [W, E1, E2, E3, E4, E5, HP, Cell_t, H_t, D1_t, D2_t, D3_t, Pk_t]
    w_mid = [all_e1, all_e2, all_e3, all_e4, all_e5]
    w_doors = [all_head, all_d1, all_d2, all_d3]
    for wst in all_wpn:
        _, phase, ammo_s = wst.split('_')
        ammo = int(ammo_s)
        ammo_ref = min(world_mod.MAX_AMMO, ammo + world_mod.AMMO_PICKUP_AMOUNT)
        # Dead/win freeze: phase and ammo stay unchanged (no fire, no advance, no refill)
        add_rule([[wst]] + w_mid + [['hp_0'], all_tf, all_ts, all_cell] + w_doors + [all_pk], all_raw_wpn, wst)
        add_rule([[wst]] + w_mid + [all_hp, all_tf, all_ts, ['c_win']] + w_doors + [all_pk], all_raw_wpn, wst)
        if phase == 'ready':
            if ammo_ref > 0:
                add_rule([[wst]] + w_mid + [hp_alive, all_tf, all_ts, cell_not_win] + w_doors + [pk_just_ammo], [raw_wpn['f']], f'w_fire_{ammo_ref - 1}')
            add_rule([[wst]] + w_mid + [all_hp, all_tf, all_ts, all_cell] + w_doors + [pk_just_ammo], all_raw_wpn, f'w_ready_{ammo_ref}')
            if ammo > 0:
                add_rule([[wst]] + w_mid + [hp_alive, all_tf, all_ts, cell_not_win] + w_doors + [all_pk], [raw_wpn['f']], f'w_fire_{ammo - 1}')
            add_rule([[wst]] + w_mid + [all_hp, all_tf, all_ts, all_cell] + w_doors + [all_pk], all_raw_wpn, f'w_ready_{ammo}')
        elif phase == 'fire':
            add_rule([[wst]] + w_mid + [all_hp, all_tf, all_ts, all_cell] + w_doors + [pk_just_ammo], all_raw_wpn, f'w_cool_{ammo_ref}')
            add_rule([[wst]] + w_mid + [all_hp, all_tf, all_ts, all_cell] + w_doors + [all_pk], all_raw_wpn, f'w_cool_{ammo}')
        elif phase == 'cool':
            if ammo_ref > 0:
                add_rule([[wst]] + w_mid + [hp_alive, all_tf, all_ts, cell_not_win] + w_doors + [pk_just_ammo], [raw_wpn['f']], f'w_fire_{ammo_ref - 1}')
            add_rule([[wst]] + w_mid + [all_hp, all_tf, all_ts, all_cell] + w_doors + [pk_just_ammo], all_raw_wpn, f'w_ready_{ammo_ref}')
            if ammo > 0:
                add_rule([[wst]] + w_mid + [hp_alive, all_tf, all_ts, cell_not_win] + w_doors + [all_pk], [raw_wpn['f']], f'w_fire_{ammo - 1}')
            add_rule([[wst]] + w_mid + [all_hp, all_tf, all_ts, all_cell] + w_doors + [all_pk], all_raw_wpn, f'w_ready_{ammo}')

    # --- Slots 7..11: E1_t..E5_t ---
    # E1: [E1, E2, E3, E4, E5, HP, Cell_t, H_t, D1_t, D2_t, D3_t, Pk_t, W_t]
    # ...
    # E5: [E5, HP, Cell_t, H_t, D1_t, D2_t, D3_t, Pk_t, W_t, E1_t, E2_t, E3_t, E4_t]

    def gate_door_classes(gate: str) -> tuple[list[str], list[str], list[str]]:
        return (
            door_open['d1'] if gate == 'd1' else all_d1,
            door_open['d2'] if gate == 'd2' else all_d2,
            door_open['d3'] if gate == 'd3' else all_d3,
        )

    for e_pos, eid in enumerate(enemy_ids):
        before_hp = [all_enemy_lists[enemy_ids[j]] for j in range(e_pos + 1, len(enemy_ids))]
        after_w = [all_enemy_lists[enemy_ids[j]] for j in range(e_pos)]
        e_raw = [raw_enemies[eid]]

        def e_bt(
            est: str,
            cell_c: list[str] = all_cell,
            h_c: list[str] = all_head,
            d1_c: list[str] = all_d1,
            d2_c: list[str] = all_d2,
            d3_c: list[str] = all_d3,
            w_c: list[str] = all_wpn,
        ) -> list[list[str]]:
            return [[est]] + before_hp + [all_hp, all_tf, all_ts, cell_c, h_c, d1_c, d2_c, d3_c, all_pk, w_c] + after_w

        # Group LOS cells and aim (cell, heading) sets by gate
        vis_always: list[str] = []
        vis_by_door: dict[str, list[str]] = {}
        for cid, gate in w.enemy_los[eid].items():
            if gate == 'always':
                vis_always.append(cid)
            elif gate is not None:
                vis_by_door.setdefault(gate, []).append(cid)

        front_always: list[str] = []
        front_by_door: dict[str, list[str]] = {}
        for cid, gate in w.enemy_front_los[eid].items():
            if gate == 'always':
                front_always.append(cid)
            elif gate is not None:
                front_by_door.setdefault(gate, []).append(cid)

        aim_groups: dict[tuple[str, int], list[str]] = {}
        for cid, hs in w.enemy_aim_headings[eid].items():
            gate = w.enemy_los[eid].get(cid)
            if gate is None:
                continue
            for h_i in hs:
                aim_groups.setdefault((gate, h_i), []).append(cid)

        sorted_aim = sorted(aim_groups.items())

        # Dead stays dead
        add_rule(e_bt(f'{eid}_dead'), e_raw, f'{eid}_dead')

        for est in all_enemy_lists[eid]:
            if est == f'{eid}_dead':
                continue
            _, ehp_s, cd = est.split('_')
            ehp = int(ehp_s)
            dmg_target = f'{eid}_dead' if ehp == 1 else f'{eid}_{ehp - 1}_pain'
            adv_target = f'{eid}_{ehp}_{world_mod.NEXT_CD[cd]}'
            wake_target = f'{eid}_{ehp}_wake'
            rst_target = f'{eid}_{ehp}_ch1'

            # Win freeze
            add_rule(e_bt(est, cell_c=['c_win']), e_raw, est)

            # Hit rules (grouped by (gate, heading)); interrupt ANY state
            for (gate, h_i), cids in sorted_aim:
                d1_c, d2_c, d3_c = gate_door_classes(gate)
                add_rule(e_bt(est, cell_c=cids, h_c=[f'h{h_i}'], d1_c=d1_c, d2_c=d2_c, d3_c=d3_c, w_c=wpn_fire), e_raw, dmg_target)

            if cd == 'idle':
                # Front-arc wake (P_LookForPlayers(actor, false))
                if front_always:
                    add_rule(e_bt(est, cell_c=front_always), e_raw, wake_target)
                for gate, cids in sorted(front_by_door.items()):
                    d1_c, d2_c, d3_c = gate_door_classes(gate)
                    add_rule(e_bt(est, cell_c=cids, d1_c=d1_c, d2_c=d2_c, d3_c=d3_c), e_raw, wake_target)
                # Gunfire sound alert (P_NoiseAlert) for non-ambush enemies
                if not w.enemy_by_id[eid].ambush:
                    if vis_always:
                        add_rule(e_bt(est, cell_c=vis_always, w_c=wpn_fire), e_raw, wake_target)
                    for gate, cids in sorted(vis_by_door.items()):
                        d1_c, d2_c, d3_c = gate_door_classes(gate)
                        add_rule(e_bt(est, cell_c=cids, d1_c=d1_c, d2_c=d2_c, d3_c=d3_c, w_c=wpn_fire), e_raw, wake_target)
                # Fallback: stay idle
                add_rule(e_bt(est), e_raw, est)
            else:
                # Alert + in view: advance DOOM AI state
                if vis_always:
                    add_rule(e_bt(est, cell_c=vis_always), e_raw, adv_target)
                for gate, cids in sorted(vis_by_door.items()):
                    d1_c, d2_c, d3_c = gate_door_classes(gate)
                    add_rule(e_bt(est, cell_c=cids, d1_c=d1_c, d2_c=d2_c, d3_c=d3_c), e_raw, adv_target)
                # Alert + out of view: stay alert (re-enter ch1), never revert to idle
                add_rule(e_bt(est), e_raw, rst_target)

    # --- Slot 12: HP_t ---
    # BT (13): [HP, Cell_t, H_t, D1_t, D2_t, D3_t, Pk_t, W_t, E1_t, E2_t, E3_t, E4_t, E5_t]
    hp_doors = [all_head, all_d1, all_d2, all_d3]
    combos = w.overlapping_enemy_combos()
    dmg_combos: list[tuple[tuple[str, ...], int]] = []
    for sub in combos:
        total_dmg = sum(w.enemy_by_id[eid].damage for eid in sub)
        dmg_combos.append((sub, total_dmg))
    # Sort descending by number of enemies so more-specific attack combinations match first
    dmg_combos.sort(key=lambda item: (-len(item[0]), -item[1], item[0]))
    dmg_combos.append(((), 0))

    heal_groups = [
        (pk_heal_0, w.pickups[0].heal),
        (pk_heal_2, w.pickups[2].heal),
        (all_pk, 0),
    ]

    add_rule([['hp_0'], all_tf, all_ts, all_cell] + hp_doors + [all_pk, all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5], [raw_hp], 'hp_0')
    for v in range(1, world_mod.MAX_HP + 1):
        hp_st = f'hp_{v}'
        # Win freeze
        add_rule([[hp_st], all_tf, all_ts, ['c_win']] + hp_doors + [all_pk, all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5], [raw_hp], hp_st)
        for pk_cls, heal_amt in heal_groups:
            for e_sub, dmg in dmg_combos:
                nv = max(0, min(world_mod.MAX_HP, v + heal_amt) - dmg)
                e_sub_set = set(e_sub)
                add_rule(
                    [[hp_st], all_tf, all_ts, all_cell] + hp_doors + [
                        pk_cls,
                        all_wpn,
                        e_atk['e1'] if 'e1' in e_sub_set else all_e1,
                        e_atk['e2'] if 'e2' in e_sub_set else all_e2,
                        e_atk['e3'] if 'e3' in e_sub_set else all_e3,
                        e_atk['e4'] if 'e4' in e_sub_set else all_e4,
                        e_atk['e5'] if 'e5' in e_sub_set else all_e5,
                    ],
                    [raw_hp],
                    f'hp_{nv}',
                )

    # Slot 13: TimeFrac_t
    for tf_prev in all_tf:
        tf_i = int(tf_prev.split('_')[1])
        tf_next = f'tf_{(tf_i + 1) % world_mod.TICRATE}'
        timer_mid = [all_head, all_d1, all_d2, all_d3, all_pk, all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5, all_hp]
        add_rule([[tf_prev], all_ts, ['c_win']] + timer_mid, [raw_tf], tf_prev)
        add_rule([[tf_prev], all_ts, cell_not_win] + timer_mid, [raw_tf], tf_next)

    # Slot 14: TimeSec_t
    timer_tail = [all_head, all_d1, all_d2, all_d3, all_pk, all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5, all_hp]
    for ts_prev in all_ts:
        ts_i = int(ts_prev.split('_')[1])
        ts_next = f'ts_{min(world_mod.MAX_TIME_SECONDS, ts_i + 1)}'
        add_rule([all_tf, [ts_prev], ['c_win']] + timer_tail + [all_tf], [raw_ts], ts_prev)
        add_rule([all_tf, [ts_prev], cell_not_win] + timer_tail + [['tf_0']], [raw_ts], ts_next)
        add_rule([all_tf, [ts_prev], cell_not_win] + timer_tail + [tf_not_0], [raw_ts], ts_prev)

    tickstep_lookup = ot.Lookup()
    tickstep_lookup.LookupType = 6
    tickstep_lookup.LookupFlag = 0
    tickstep_lookup.SubTable = step_subtables
    tickstep_idx = len(lookups)
    lookups.append(tickstep_lookup)

    # Lookup 2 (top-level): HideNonFinal
    if hide_mode == 'blank':
        to_blank_idx = len(lookups)
        lookups.append(_make_single_subst_lookup({g: 'blank' for g in all_states}, gid_map))
        hide_sub = _make_chain_format3_subtable(
            [], all_states, [all_states] * 15, to_blank_idx, gid_map
        )
    elif hide_mode == 'delete':
        to_empty_idx = len(lookups)
        lookups.append(_make_multiple_subst_lookup({g: [] for g in all_states}))
        hide_sub = _make_chain_format3_subtable(
            [], all_states, [all_states] * 15, to_empty_idx, gid_map
        )
    else:
        raise ValueError(f'unknown hide_mode: {hide_mode}')

    hide_lookup = ot.Lookup()
    hide_lookup.LookupType = 6
    hide_lookup.LookupFlag = 0
    hide_lookup.SubTable = [hide_sub]
    hide_idx = len(lookups)
    lookups.append(hide_lookup)

    # Wire up GSUB table
    calt_indices = [expand_idx, tickstep_idx, hide_idx]

    feat = ot.Feature()
    feat.FeatureParams = None
    feat.LookupListIndex = list(calt_indices)
    feat_rec = ot.FeatureRecord()
    feat_rec.FeatureTag = 'calt'
    feat_rec.Feature = feat

    feat_list = ot.FeatureList()
    feat_list.FeatureRecord = [feat_rec]

    def make_langsys() -> ot.LangSys:
        ls = ot.LangSys()
        ls.LookupOrder = None
        ls.ReqFeatureIndex = 0xFFFF
        ls.FeatureIndex = [0]
        return ls

    script_dflt = ot.ScriptRecord()
    script_dflt.ScriptTag = 'DFLT'
    script_dflt.Script = ot.Script()
    script_dflt.Script.DefaultLangSys = make_langsys()
    script_dflt.Script.LangSysRecord = []

    script_latn = ot.ScriptRecord()
    script_latn.ScriptTag = 'latn'
    script_latn.Script = ot.Script()
    script_latn.Script.DefaultLangSys = make_langsys()
    script_latn.Script.LangSysRecord = []

    script_list = ot.ScriptList()
    script_list.ScriptRecord = [script_dflt, script_latn]

    lookup_list = ot.LookupList()
    lookup_list.Lookup = lookups

    gsub_table = ot.GSUB()
    gsub_table.Version = 0x00010000
    gsub_table.ScriptList = script_list
    gsub_table.FeatureList = feat_list
    gsub_table.LookupList = lookup_list

    from fontTools.ttLib import newTable
    gsub_tt = newTable('GSUB')
    gsub_tt.table = gsub_table
    fb.font['GSUB'] = gsub_tt

    fb.font.recalcTimestamp = False
    fb.font['head'].created = 3406620153
    fb.font['head'].modified = 3406620153
    fb.save(str(output))

    build_s = time.perf_counter() - t0
    gsub_bytes = len(fb.font.getTableData('GSUB'))
    font_bytes = output.stat().st_size

    return {
        'build_seconds': round(build_s, 3),
        'font_bytes': font_bytes,
        'gsub_bytes': gsub_bytes,
        'total_glyphs': len(glyph_order),
        'state_glyphs': len(all_states),
        'lanes': 15,
        'lane_sizes': [len(lane) for lane in lane_lists],
        'cells': len(w.cells),
        'edges_directed': len(w.edges),
        'total_gsub_lookups': len(lookups),
        'calt_lookup_indices': calt_indices,
        'expand_rules': len(expand_map),
        'tickstep_rules': len(step_subtables),
        'helper_lookups': len(helper_idx),
        'hide_mode': hide_mode,
        'wad_sha256': w.wad.sha256,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='temporary output .ttf path')
    parser.add_argument('--hide-mode', choices=('blank', 'delete'), default='blank')
    args = parser.parse_args()
    stats = build_sim_font(args.output, hide_mode=args.hide_mode)
    print(json.dumps(stats, indent=2))


if __name__ == '__main__':
    main()
