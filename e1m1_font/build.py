#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
# Note: Compiled E1M1 simulation & geometry data derive from DOOM1.WAD
# (id Software shareware WAD). Do not commit WAD-derived .ttf binaries.
"""Compile the complete single playable FOOM E1M1 OpenType font.

GSUB pipeline (under OpenType feature `liga`, enabled by default in both
macOS TextEdit 1.21 and Linux LibreOffice Writer 24.2.7.2):
  1. Expand             (MultipleSubst)    : ^ and cmds -> 15 simulation slots
  2. TickStep           (ChainContextSubst): exact 15-lane E1M1 simulation
  3. HideNonFinal       (ChainContextSubst): hide all non-final tick glyphs
  4. CombinePose        (LigatureSubst)    : Cell + Heading -> pose_{c}_{h} | pose_win
  5. ResolveWinStats    (ChainContextSubst): Pk -> results overlay on pose_win (items/kills)
  6. ResolvePickups     (ChainContextSubst): Pk -> zero-advance sprite overlay (door-aware)
  7. ResolveEnemies     (ChainContextSubst): E1..E5 -> zero-advance sprite overlays (door-aware)
  8. ResolveDoors       (ChainContextSubst): D1..D3 -> zero-advance closed/mid door + exit switch overlays
  9. ResolveWeapon      (SingleSubst)      : W -> zero-advance HUD ammo readout overlay
 10. ResolveHP          (ChainContextSubst): HP -> HUD health/arms/face/armor + pistol/muzzle + DEAD/WIN banner
 11. ResolveTime        (ChainContextSubst): TF blank + TS -> M:SS results overlay on pose_win
 12. BlankTimer         (SingleSubst)      : TF/TS states -> blank on non-results screens
 13. RenderViewport     (MultipleSubst)    : pose -> 32 deduplicated COLRv0+fallback columns

Outputs COLRv0 (`COLR`/`CPAL`) color tables AND monochrome fallback outlines in `glyf`.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

from fontTools.colorLib.builder import buildCOLR, buildCPAL
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import newTable
from fontTools.ttLib.tables import otTables as ot

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import render as render_mod
import sim_build
import world as world_mod

FIXED_TIMESTAMP = 3406620153  # Deterministic build bytes (2011-12-12)


def _make_ligature_lookup(
    lig_map: dict[tuple[str, str], str],
    gid_map: dict[str, int],
) -> ot.Lookup:
    by_first: dict[str, list[tuple[str, str]]] = {}
    for (a, b), target in lig_map.items():
        by_first.setdefault(a, []).append((b, target))
    sub = ot.LigatureSubst()
    sub.ligatures = {}
    for a in sorted(by_first, key=gid_map.__getitem__):
        ligs = []
        for b, target in sorted(by_first[a], key=lambda item: gid_map[item[0]]):
            lig = ot.Ligature()
            lig.Component = [b]
            lig.LigGlyph = target
            ligs.append(lig)
        sub.ligatures[a] = ligs
    lk = ot.Lookup()
    lk.LookupType = 4
    lk.LookupFlag = 0
    lk.SubTable = [sub]
    return lk


def _enemy_visual_state(est: str) -> str:
    if est.endswith('_dead'):
        return 'dead'
    if est.endswith('_pain'):
        return 'pain'
    if est.endswith('_atk'):
        return 'atk'
    if est.endswith('_wind'):
        return 'wind'
    return 'alive'


def _enemy_sprite_kind(eid: str) -> str:
    return render_mod._enemy_sprite_kind(eid)


def build_playable_font(
    output: Path,
    world: world_mod.E1M1World | None = None,
) -> dict:
    """Compile the complete playable FOOM E1M1 TTF to `output` and return metrics."""
    t0 = time.perf_counter()
    output = Path(output)
    w = world if world is not None else world_mod.E1M1World()
    assets = render_mod.RenderAssets(w)

    # 15-lane simulation states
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

    # Disjoint raw input slot glyphs per lane (exact match to sim_build.py)
    raw_cell = {c: f'r_cell_{sim_build._cmd_tag(c)}' for c in world_mod.COMMANDS}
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

    all_poses = sorted(assets.pose_columns.keys())

    # Assemble complete glyph order (deduplicating any shared names)
    base_order = (
        ['.notdef', 'blank', 'seed']
        + list(sim_build.CMD_GLYPHS.values())
        + ['cmd_ellipsis']
        + all_raw
        + all_states
        + all_poses
    )
    seen = set(base_order)
    glyph_order = list(base_order)
    for g in assets.extra_glyphs:
        if g not in seen:
            glyph_order.append(g)
            seen.add(g)

    if len(glyph_order) > 65535:
        raise ValueError(f'Too many glyphs for TrueType format: {len(glyph_order)}')
    gid_map = {g: i for i, g in enumerate(glyph_order)}

    # Populate glyf & hmtx tables
    blank_glyph = TTGlyphPen(None).glyph()
    notdef_glyph = render_mod._glyph_from_rects([(0, 0, render_mod.COL_W, render_mod.VIEW_Y1)])
    glyphs: dict[str, object] = {}
    metrics: dict[str, tuple[int, int]] = {}
    for g in glyph_order:
        if g in assets.glyf:
            glyphs[g] = assets.glyf[g]
            metrics[g] = assets.metrics[g]
        elif g == '.notdef':
            glyphs[g] = notdef_glyph
            metrics[g] = (render_mod.COL_W, 0)
        else:
            glyphs[g] = blank_glyph
            metrics[g] = (0, 0)

    # Character map
    cmap = {ord('^'): 'seed', ord(' '): 'cmd_dot', 0x2026: 'cmd_ellipsis'}
    for ch, gname in sim_build.CMD_GLYPHS.items():
        cmap[ord(ch)] = gname
        if ch.isalpha():
            cmap[ord(ch.upper())] = gname

    # Build TTF
    fb = FontBuilder(render_mod.UPM, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=render_mod.ASCENT, descent=render_mod.DESCENT)
    fb.setupOS2(
        sTypoAscender=render_mod.ASCENT,
        sTypoDescender=render_mod.DESCENT,
        usWinAscent=render_mod.ASCENT,
        usWinDescent=0,
    )
    fb.setupNameTable({
        'familyName': 'FOOM E1M1',
        'styleName': 'Regular',
        'uniqueFontIdentifier': 'FOOM-E1M1-1',
        'fullName': 'FOOM E1M1 Regular',
        'psName': 'FOOME1M1-Regular',
        'version': 'Version 1.000',
        'copyright': 'Copyright (c) 2026 Scott Ratchford. MIT. E1M1 data from DOOM1.WAD.',
    })
    fb.setupPost(keepGlyphNames=True)
    fb.setupMaxp()

    # Build GSUB lookups
    lookups: list[ot.Lookup] = []
    mk_single = lambda m: sim_build._make_single_subst_lookup(m, gid_map)
    mk_multi = sim_build._make_multiple_subst_lookup
    mk_chain = lambda bt, inp, la, hidx: sim_build._make_chain_format3_subtable(bt, inp, la, hidx, gid_map)

    # Cache helper SingleSubst lookups by exact target glyph (for non-sim lookups)
    def add_helper(mapping: dict[str, str]) -> int:
        idx = len(lookups)
        lookups.append(mk_single(mapping))
        return idx

    # --- 1. Expand (MultipleSubst) ---
    expand_map: dict[str, list[str]] = {'seed': list(w.initial_state)}
    for c in world_mod.COMMANDS:
        expand_map[sim_build.CMD_GLYPHS[c]] = [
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
    dot_raw_slots = expand_map[sim_build.CMD_GLYPHS['.']]
    expand_map['cmd_ellipsis'] = dot_raw_slots * 3
    expand_idx = len(lookups)
    lookups.append(mk_multi(expand_map))

    # --- 2. TickStep (ChainContextSubst) ---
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
            helper_idx[st] = add_helper({r: st for r in raws})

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

    step_subtables: list[ot.ChainContextSubst] = []

    def add_step(bt: list[list[str]], inp: list[str], target: str) -> None:
        step_subtables.append(mk_chain(bt, inp, [], helper_idx[target]))

    # Slot 0: Cell_t
    base_bt_cell = [all_head, all_d1, all_d2, all_d3, all_pk, all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5]
    edges_by_cell: dict[str, list[tuple[int, str, str | None]]] = {c: [] for c in all_cell}
    for (aid, mh), (bid, did) in w.edges.items():
        edges_by_cell[aid].append((mh, bid, did))
    move_cmds = (('w', 0), ('s', 4), ('a', 2), ('d', 6))
    for c in all_cell:
        add_step([[c]] + base_bt_cell + [['hp_0'], all_tf, all_ts], all_raw_cell, c)
        if c == 'c_win':
            add_step([[c]] + base_bt_cell + [all_hp, all_tf, all_ts], all_raw_cell, 'c_win')
            continue
        if c == w.exit_cell:
            add_step(
                [[c], [f'h{w.exit_facing}'], all_d1, all_d2, all_d3, all_pk, all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5, all_hp, all_tf, all_ts],
                [raw_cell['u']],
                'c_win',
            )
        for mh, nxt, door_id in edges_by_cell[c]:
            d1_c = door_open['d1'] if door_id == 'd1' else all_d1
            d2_c = door_open['d2'] if door_id == 'd2' else all_d2
            d3_c = door_open['d3'] if door_id == 'd3' else all_d3
            for cmd, hoff in move_cmds:
                req_h = (mh - hoff) % 8
                add_step(
                    [[c], [f'h{req_h}'], d1_c, d2_c, d3_c, all_pk, all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5, all_hp, all_tf, all_ts],
                    [raw_cell[cmd]],
                    nxt,
                )
        add_step([[c]] + base_bt_cell + [all_hp, all_tf, all_ts], all_raw_cell, c)

    # Slot 1: Heading_t
    mid_head = [all_d1, all_d2, all_d3, all_pk, all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5]
    for hi, h in enumerate(all_head):
        add_step([[h]] + mid_head + [['hp_0'], all_tf, all_ts, all_cell], all_raw_head, h)
        add_step([[h]] + mid_head + [all_hp, all_tf, all_ts, ['c_win']], all_raw_head, h)
        add_step([[h]] + mid_head + [all_hp, all_tf, all_ts, all_cell], [raw_head['q']], f'h{(hi + 1) % 8}')
        add_step([[h]] + mid_head + [all_hp, all_tf, all_ts, all_cell], [raw_head['e']], f'h{(hi - 1) % 8}')
        add_step([[h]] + mid_head + [all_hp, all_tf, all_ts, all_cell], all_raw_head, h)

    # Slots 2, 3, 4: Door1_t, Door2_t, Door3_t
    door_bt_tails = {
        'd1': ([all_d2, all_d3, all_pk, all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5], []),
        'd2': ([all_d3, all_pk, all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5], [all_d1]),
        'd3': ([all_pk, all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5], [all_d1, all_d2]),
    }
    for did in world_mod.DOOR_IDS:
        before_hp, after_h = door_bt_tails[did]
        for cid, req_h in sorted(w.door_cells[did].items()):
            add_step(
                [door_closed_like[did]] + before_hp + [hp_alive, all_tf, all_ts, [cid], [f'h{req_h}']] + after_h,
                [raw_doors[did]['u']],
                f'{did}_o1',
            )
        for d_st in all_door_lists[did]:
            nxt = w.step_door(did, d_st, 'hp_10', w.spawn_cell, 'h2', '.')
            add_step(
                [[d_st]] + before_hp + [all_hp, all_tf, all_ts, all_cell, all_head] + after_h,
                all_raw_doors[did],
                nxt,
            )

    # Slot 5: Pickups_t
    pk_mid = [all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5]
    pk_tail = [all_head, all_d1, all_d2, all_d3]
    priors_by_mask: dict[int, list[str]] = {m: [] for m in range(8)}
    for s in all_pk:
        priors_by_mask[int(s.split('_')[-1], 2)].append(s)
    for p in w.pickups:
        for mask in range(8):
            if not (mask & (1 << p.bit)):
                target = f'pk_got{p.bit}_{mask | (1 << p.bit):03b}'
                add_step(
                    [priors_by_mask[mask]] + pk_mid + [hp_alive, all_tf, all_ts, [p.cell_id]] + pk_tail,
                    [raw_pk],
                    target,
                )
    for mask in range(8):
        add_step([priors_by_mask[mask]] + pk_mid + [all_hp, all_tf, all_ts, all_cell] + pk_tail, [raw_pk], f'pk_{mask:03b}')

    # Slot 6: Weapon_t
    w_mid = [all_e1, all_e2, all_e3, all_e4, all_e5]
    w_doors = [all_head, all_d1, all_d2, all_d3]
    for wst in all_wpn:
        _, phase, ammo_s = wst.split('_')
        ammo = int(ammo_s)
        ammo_ref = min(world_mod.MAX_AMMO, ammo + world_mod.AMMO_PICKUP_AMOUNT)
        # Dead/win freeze: phase and ammo stay unchanged (no fire, no advance, no refill)
        add_step([[wst]] + w_mid + [['hp_0'], all_tf, all_ts, all_cell] + w_doors + [all_pk], all_raw_wpn, wst)
        add_step([[wst]] + w_mid + [all_hp, all_tf, all_ts, ['c_win']] + w_doors + [all_pk], all_raw_wpn, wst)
        if phase == 'ready':
            if ammo_ref > 0:
                add_step([[wst]] + w_mid + [hp_alive, all_tf, all_ts, cell_not_win] + w_doors + [pk_just_ammo], [raw_wpn['f']], f'w_fire_{ammo_ref - 1}')
            add_step([[wst]] + w_mid + [all_hp, all_tf, all_ts, all_cell] + w_doors + [pk_just_ammo], all_raw_wpn, f'w_ready_{ammo_ref}')
            if ammo > 0:
                add_step([[wst]] + w_mid + [hp_alive, all_tf, all_ts, cell_not_win] + w_doors + [all_pk], [raw_wpn['f']], f'w_fire_{ammo - 1}')
            add_step([[wst]] + w_mid + [all_hp, all_tf, all_ts, all_cell] + w_doors + [all_pk], all_raw_wpn, f'w_ready_{ammo}')
        elif phase == 'fire':
            add_step([[wst]] + w_mid + [all_hp, all_tf, all_ts, all_cell] + w_doors + [pk_just_ammo], all_raw_wpn, f'w_cool_{ammo_ref}')
            add_step([[wst]] + w_mid + [all_hp, all_tf, all_ts, all_cell] + w_doors + [all_pk], all_raw_wpn, f'w_cool_{ammo}')
        elif phase == 'cool':
            if ammo_ref > 0:
                add_step([[wst]] + w_mid + [hp_alive, all_tf, all_ts, cell_not_win] + w_doors + [pk_just_ammo], [raw_wpn['f']], f'w_fire_{ammo_ref - 1}')
            add_step([[wst]] + w_mid + [all_hp, all_tf, all_ts, all_cell] + w_doors + [pk_just_ammo], all_raw_wpn, f'w_ready_{ammo_ref}')
            if ammo > 0:
                add_step([[wst]] + w_mid + [hp_alive, all_tf, all_ts, cell_not_win] + w_doors + [all_pk], [raw_wpn['f']], f'w_fire_{ammo - 1}')
            add_step([[wst]] + w_mid + [all_hp, all_tf, all_ts, all_cell] + w_doors + [all_pk], all_raw_wpn, f'w_ready_{ammo}')

    # Slots 7..11: E1_t..E5_t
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
        add_step(e_bt(f'{eid}_dead'), e_raw, f'{eid}_dead')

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
            add_step(e_bt(est, cell_c=['c_win']), e_raw, est)

            # Hit rules (grouped by (gate, heading)); interrupt ANY state
            for (gate, h_i), cids in sorted_aim:
                d1_c, d2_c, d3_c = gate_door_classes(gate)
                add_step(e_bt(est, cell_c=cids, h_c=[f'h{h_i}'], d1_c=d1_c, d2_c=d2_c, d3_c=d3_c, w_c=wpn_fire), e_raw, dmg_target)

            if cd == 'idle':
                # Front-arc wake (P_LookForPlayers(actor, false))
                if front_always:
                    add_step(e_bt(est, cell_c=front_always), e_raw, wake_target)
                for gate, cids in sorted(front_by_door.items()):
                    d1_c, d2_c, d3_c = gate_door_classes(gate)
                    add_step(e_bt(est, cell_c=cids, d1_c=d1_c, d2_c=d2_c, d3_c=d3_c), e_raw, wake_target)
                # Gunfire sound alert (P_NoiseAlert) for non-ambush enemies
                if not w.enemy_by_id[eid].ambush:
                    if vis_always:
                        add_step(e_bt(est, cell_c=vis_always, w_c=wpn_fire), e_raw, wake_target)
                    for gate, cids in sorted(vis_by_door.items()):
                        d1_c, d2_c, d3_c = gate_door_classes(gate)
                        add_step(e_bt(est, cell_c=cids, d1_c=d1_c, d2_c=d2_c, d3_c=d3_c, w_c=wpn_fire), e_raw, wake_target)
                # Fallback: stay idle
                add_step(e_bt(est), e_raw, est)
            else:
                # Alert + in view: advance DOOM AI state
                if vis_always:
                    add_step(e_bt(est, cell_c=vis_always), e_raw, adv_target)
                for gate, cids in sorted(vis_by_door.items()):
                    d1_c, d2_c, d3_c = gate_door_classes(gate)
                    add_step(e_bt(est, cell_c=cids, d1_c=d1_c, d2_c=d2_c, d3_c=d3_c), e_raw, adv_target)
                # Alert + out of view: stay alert (re-enter ch1), never revert to idle
                add_step(e_bt(est), e_raw, rst_target)

    # Slot 12: HP_t
    hp_doors = [all_head, all_d1, all_d2, all_d3]
    combos = w.overlapping_enemy_combos()
    dmg_combos = [(sub, sum(w.enemy_by_id[eid].damage for eid in sub)) for sub in combos]
    dmg_combos.sort(key=lambda item: (-len(item[0]), -item[1], item[0]))
    dmg_combos.append(((), 0))
    heal_groups = [(pk_heal_0, w.pickups[0].heal), (pk_heal_2, w.pickups[2].heal), (all_pk, 0)]

    add_step([['hp_0'], all_tf, all_ts, all_cell] + hp_doors + [all_pk, all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5], [raw_hp], 'hp_0')
    for v in range(1, world_mod.MAX_HP + 1):
        hp_st = f'hp_{v}'
        add_step([[hp_st], all_tf, all_ts, ['c_win']] + hp_doors + [all_pk, all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5], [raw_hp], hp_st)
        for pk_cls, heal_amt in heal_groups:
            for e_sub, dmg in dmg_combos:
                nv = max(0, min(world_mod.MAX_HP, v + heal_amt) - dmg)
                e_sub_set = set(e_sub)
                add_step(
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

    # Slot 13: TimeFrac_t (35 Hz tics; freezes once Cell_t becomes c_win)
    # BT (15): [TF_prev, TS_prev, Cell_t, H_t, D1_t, D2_t, D3_t, Pk_t, W_t, E1_t..E5_t, HP_t]
    for tf_prev in all_tf:
        tf_i = int(tf_prev.split('_')[1])
        tf_next = f'tf_{(tf_i + 1) % world_mod.TICRATE}'
        timer_mid = [all_head, all_d1, all_d2, all_d3, all_pk, all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5, all_hp]
        add_step([[tf_prev], all_ts, ['c_win']] + timer_mid, [raw_tf], tf_prev)
        add_step([[tf_prev], all_ts, cell_not_win] + timer_mid, [raw_tf], tf_next)

    # Slot 14: TimeSec_t (increments when TimeFrac_t wraps to 0 unless Cell_t is c_win)
    # BT (16): [TF_prev, TS_prev, Cell_t, H_t, D1_t..D3_t, Pk_t, W_t, E1_t..E5_t, HP_t, TF_t]
    timer_tail = [all_head, all_d1, all_d2, all_d3, all_pk, all_wpn, all_e1, all_e2, all_e3, all_e4, all_e5, all_hp]
    for ts_prev in all_ts:
        ts_i = int(ts_prev.split('_')[1])
        ts_next = f'ts_{min(world_mod.MAX_TIME_SECONDS, ts_i + 1)}'
        add_step([all_tf, [ts_prev], ['c_win']] + timer_tail + [all_tf], [raw_ts], ts_prev)
        add_step([all_tf, [ts_prev], cell_not_win] + timer_tail + [['tf_0']], [raw_ts], ts_next)
        add_step([all_tf, [ts_prev], cell_not_win] + timer_tail + [tf_not_0], [raw_ts], ts_prev)

    tickstep_lookup = ot.Lookup()
    tickstep_lookup.LookupType = 6
    tickstep_lookup.LookupFlag = 0
    tickstep_lookup.SubTable = step_subtables
    tickstep_idx = len(lookups)
    lookups.append(tickstep_lookup)

    # --- 3. HideNonFinal (ChainContextSubst) ---
    to_blank_all_idx = add_helper({g: 'blank' for g in all_states})
    hide_lookup = ot.Lookup()
    hide_lookup.LookupType = 6
    hide_lookup.LookupFlag = 0
    hide_lookup.SubTable = [mk_chain([], all_states, [all_states] * 15, to_blank_all_idx)]
    hide_idx = len(lookups)
    lookups.append(hide_lookup)

    # --- 4. CombinePose (LigatureSubst) ---
    lig_map: dict[tuple[str, str], str] = {}
    for c in w.cells:
        for h in range(world_mod.NUM_HEADINGS):
            lig_map[(c.id, f'h{h}')] = f'pose_{c.id}_h{h}'
    for h in range(world_mod.NUM_HEADINGS):
        lig_map[('c_win', f'h{h}')] = 'pose_win'
    combine_pose_idx = len(lookups)
    lookups.append(_make_ligature_lookup(lig_map, gid_map))

    # Helper cache for overlay target single substitutions
    ov_helper_cache: dict[tuple[tuple[str, ...], str], int] = {}

    def ov_helper(inputs: list[str] | tuple[str, ...], target: str) -> int:
        key = (tuple(inputs), target)
        if key not in ov_helper_cache:
            ov_helper_cache[key] = add_helper({g: target for g in inputs})
        return ov_helper_cache[key]

    # --- 5. ResolveWinStats (ChainContextSubst) ---
    # Frame: [pose, D1, D2, D3, Pk, W, E1, E2, E3, E4, E5, HP]
    # On pose_win, replace the raw Pk slot with the results screen overlay for
    # exact items count (popcount of 3-bit pickup mask) and kills count (0..5).
    pk_by_count: dict[int, list[str]] = {n: [] for n in range(4)}
    for s in all_pk:
        mask = int(s.split('_')[-1], 2)
        pk_by_count[mask.bit_count()].append(s)
    win_enemy_ids = enemy_ids
    dead_states = {eid: [f'{eid}_dead'] for eid in win_enemy_ids}
    alive_states = {
        eid: [s for s in all_enemy_lists[eid] if s != f'{eid}_dead']
        for eid in win_enemy_ids
    }
    win_subs: list[ot.ChainContextSubst] = []
    all_win_stats_set: set[str] = set()
    for items_count in range(4):
        inp = pk_by_count[items_count]
        if not inp:
            continue
        for kill_mask in range(1 << len(win_enemy_ids)):
            kills_count = kill_mask.bit_count()
            target = assets.win_stat_overlays[(items_count, kills_count)]
            all_win_stats_set.add(target)
            la = [all_wpn] + [
                dead_states[win_enemy_ids[i]] if (kill_mask >> i) & 1 else alive_states[win_enemy_ids[i]]
                for i in range(len(win_enemy_ids))
            ]
            win_subs.append(
                mk_chain(
                    [['pose_win'], all_d1, all_d2, all_d3],
                    inp,
                    la,
                    ov_helper(inp, target),
                )
            )
    all_win_stats = sorted(all_win_stats_set)
    resolve_win_stats_lk = ot.Lookup()
    resolve_win_stats_lk.LookupType = 6
    resolve_win_stats_lk.LookupFlag = 0
    resolve_win_stats_lk.SubTable = win_subs
    resolve_win_stats_idx = len(lookups)
    lookups.append(resolve_win_stats_lk)

    # --- 6. ResolvePickups (ChainContextSubst) ---
    # Frame: [pose, D1, D2, D3, Pk, W, E1, E2, E3, E4, E5, HP]
    # BT for Pk (4): [pose, D1, D2, D3]
    pk_subs: list[ot.ChainContextSubst] = []
    # Group exact (gate, target_ov, mask_bit_uncollected) rules across poses
    pk_groups: dict[tuple[str | None, str, int], list[str]] = {}
    for pose_name, vis_list in sorted(assets.pose_pickup_vis.items()):
        # Emit nearest-first; ungated rules placed after gated for same bit/pose
        for bit, gname, gate in vis_list:
            pk_groups.setdefault((gate, gname, bit), []).append(pose_name)

    # Emit door-gated pickup rules first, then ungated; actually for poses that see
    # multiple pickups, emit per-pose in nearest-first priority order so nearest wins!
    # Group only by exact ordered tuple of (bit, gname, gate) per pose!
    poses_by_pk_sig: dict[tuple, list[str]] = {}
    for pose_name, vis_list in sorted(assets.pose_pickup_vis.items()):
        poses_by_pk_sig.setdefault(tuple(vis_list), []).append(pose_name)

    pk_to_blank = ov_helper(all_pk, 'blank')
    all_ov_pk_set = {'blank'}
    for sig, pose_grp in sorted(
        poses_by_pk_sig.items(),
        key=lambda item: tuple((b, g, gt or '') for b, g, gt in item[0]),
    ):
        # For each (bit, gname, gate) in nearest-first priority order:
        for bit, gname, gate in sig:
            uncollected_states = [s for s in all_pk if not (int(s.split('_')[-1], 2) & (1 << bit))]
            d1_c = door_open['d1'] if gate == 'd1' else all_d1
            d2_c = door_open['d2'] if gate == 'd2' else all_d2
            d3_c = door_open['d3'] if gate == 'd3' else all_d3
            all_ov_pk_set.add(gname)
            pk_subs.append(
                mk_chain([pose_grp, d1_c, d2_c, d3_c], uncollected_states, [], ov_helper(uncollected_states, gname))
            )
    pk_subs.append(mk_chain([], all_pk, [], pk_to_blank))
    # Win-results overlays also occupy the Pk slot on pose_win, so include them
    # in the allowed backtrack set for ResolveEnemies and ResolveHP.
    all_ov_pk = sorted(all_ov_pk_set | all_win_stats_set, key=gid_map.__getitem__)

    resolve_pk_lk = ot.Lookup()
    resolve_pk_lk.LookupType = 6
    resolve_pk_lk.LookupFlag = 0
    resolve_pk_lk.SubTable = pk_subs
    resolve_pk_idx = len(lookups)
    lookups.append(resolve_pk_lk)

    # --- 7. ResolveEnemies (ChainContextSubst) ---
    # Runs left-to-right over E1..E5 while D1, D2, D3 are still RAW!
    e_subs: list[ot.ChainContextSubst] = []
    all_ov_e: dict[str, list[str]] = {}
    for e_pos, eid in enumerate(enemy_ids):
        e_states = all_enemy_lists[eid]
        kind = _enemy_sprite_kind(eid)
        prior_e_ov = [all_ov_e[enemy_ids[j]] for j in range(e_pos)]

        # Group poses by (sig, gate) from exact per-pose projection + depth clipping
        e_groups: dict[tuple[tuple[int, int, int, int, int], str | None], list[str]] = {}
        for (cid, h), ev_map in sorted(assets.pose_enemy_vis.items()):
            if eid in ev_map:
                sig, gate = ev_map[eid]
                e_groups.setdefault((sig, gate), []).append(f'pose_{cid}_h{h}')

        # Group enemy states by visual state
        states_by_vis: dict[str, list[str]] = {}
        for est in e_states:
            states_by_vis.setdefault(_enemy_visual_state(est), []).append(est)

        ov_set = {'blank'}
        for (sig, gate), pose_grp in sorted(
            e_groups.items(),
            key=lambda item: (item[0][0], item[0][1] or ''),
        ):
            d1_c = door_open['d1'] if gate == 'd1' else all_d1
            d2_c = door_open['d2'] if gate == 'd2' else all_d2
            d3_c = door_open['d3'] if gate == 'd3' else all_d3
            bt = [pose_grp, d1_c, d2_c, d3_c, all_ov_pk, all_wpn] + prior_e_ov
            for vis_kind, est_grp in sorted(states_by_vis.items()):
                gname = assets.enemy_overlays[(kind, vis_kind, *sig)]
                ov_set.add(gname)
                e_subs.append(mk_chain(bt, est_grp, [], ov_helper(est_grp, gname)))

        e_to_blank = ov_helper(e_states, 'blank')
        e_subs.append(mk_chain([], e_states, [], e_to_blank))
        all_ov_e[eid] = sorted(ov_set, key=gid_map.__getitem__)

    resolve_e_lk = ot.Lookup()
    resolve_e_lk.LookupType = 6
    resolve_e_lk.LookupFlag = 0
    resolve_e_lk.SubTable = e_subs
    resolve_e_idx = len(lookups)
    lookups.append(resolve_e_lk)

    # --- 8. ResolveDoors (ChainContextSubst) ---
    # Runs left-to-right over D1, D2, D3 after Pk and E1..E5 have read raw door states!
    # On poses that face the exit switch (linedef 330), D1 carries the switch
    # panel overlay instead of a door overlay.
    d_subs: list[ot.ChainContextSubst] = []
    all_ov_d: dict[str, list[str]] = {}
    switch_groups: dict[str, list[str]] = {}
    for pose_name, gname in sorted(assets.pose_switch_overlays.items()):
        switch_groups.setdefault(gname, []).append(pose_name)
    for d_pos, did in enumerate(world_mod.DOOR_IDS):
        d_states = all_door_lists[did]
        prior_d_ov = [all_ov_d[world_mod.DOOR_IDS[j]] for j in range(d_pos)]
        span_groups: dict[tuple[int, int, int, int], list[str]] = {}
        for pose_name, sp_map in sorted(assets.pose_door_spans.items()):
            if did in sp_map:
                span_groups.setdefault(sp_map[did], []).append(pose_name)

        mid_states = [f'{did}_o1', f'{did}_c1']
        closed_states = [f'{did}_closed']
        ov_set = {'blank'}
        for span, pose_grp in sorted(span_groups.items()):
            bt = [pose_grp] + prior_d_ov
            g_closed = assets.door_overlay_glyphs[(span, 'closed')]
            g_mid = assets.door_overlay_glyphs[(span, 'mid')]
            ov_set.add(g_closed)
            ov_set.add(g_mid)
            d_subs.append(mk_chain(bt, closed_states, [], ov_helper(closed_states, g_closed)))
            d_subs.append(mk_chain(bt, mid_states, [], ov_helper(mid_states, g_mid)))

        if did == 'd1':
            for g_switch, pose_grp in sorted(switch_groups.items()):
                ov_set.add(g_switch)
                d_subs.append(
                    mk_chain(
                        [pose_grp] + prior_d_ov,
                        d_states,
                        [],
                        ov_helper(d_states, g_switch),
                    )
                )

        d_to_blank = ov_helper(d_states, 'blank')
        d_subs.append(mk_chain([], d_states, [], d_to_blank))
        all_ov_d[did] = sorted(ov_set, key=gid_map.__getitem__)

    resolve_d_lk = ot.Lookup()
    resolve_d_lk.LookupType = 6
    resolve_d_lk.LookupFlag = 0
    resolve_d_lk.SubTable = d_subs
    resolve_d_idx = len(lookups)
    lookups.append(resolve_d_lk)

    # --- 9. ResolveWeapon (SingleSubst) ---
    w_ov_map = {wst: assets.weapon_overlays[wst] for wst in all_wpn}
    resolve_w_idx = len(lookups)
    lookups.append(mk_single(w_ov_map))
    all_ov_w = sorted(w_ov_map.values(), key=gid_map.__getitem__)
    ov_w_by_phase: dict[str, list[str]] = {
        phase: sorted([g for st, g in w_ov_map.items() if f'_{phase}_' in st], key=gid_map.__getitem__)
        for phase in ('ready', 'fire', 'cool')
    }

    # --- 10. ResolveHP (ChainContextSubst) ---
    # BT (11): [pose, ov_d1, ov_d2, ov_d3, ov_pk, ov_w, ov_e1, ov_e2, ov_e3, ov_e4, ov_e5]
    hp_subs: list[ot.ChainContextSubst] = []
    # Death banner (hp_0)
    hp_subs.append(mk_chain([], ['hp_0'], [], ov_helper(['hp_0'], 'ov_hp_0_dead')))
    # Victory banner (pose_win)
    for v in range(1, world_mod.MAX_HP + 1):
        hp_st = f'hp_{v}'
        hp_subs.append(
            mk_chain(
                [['pose_win'], all_ov_d['d1'], all_ov_d['d2'], all_ov_d['d3'], all_ov_pk, all_ov_w,
                 all_ov_e['e1'], all_ov_e['e2'], all_ov_e['e3'], all_ov_e['e4'], all_ov_e['e5']],
                [hp_st],
                [],
                ov_helper([hp_st], f'ov_hp_{v}_win'),
            )
        )
    # Normal alive HP + foreground pistol (ready/fire/cool) + Doomguy gaze reactions
    ready_l_poses = [p for p in all_poses if p.endswith(('_h3', '_h4', '_h5'))]
    ready_r_poses = [p for p in all_poses if p.endswith(('_h0', '_h1', '_h7'))]
    ready_l_set = set(ready_l_poses)
    ready_r_set = set(ready_r_poses)
    ready_c_poses = [p for p in all_poses if p not in ready_l_set and p not in ready_r_set]
    ready_groups = (
        ('ready_l', ready_l_poses),
        ('ready_r', ready_r_poses),
        ('ready', ready_c_poses),
    )
    for v in range(1, world_mod.MAX_HP + 1):
        hp_st = f'hp_{v}'
        for phase in ('fire', 'cool'):
            hp_subs.append(
                mk_chain(
                    [all_poses, all_ov_d['d1'], all_ov_d['d2'], all_ov_d['d3'], all_ov_pk, ov_w_by_phase[phase],
                     all_ov_e['e1'], all_ov_e['e2'], all_ov_e['e3'], all_ov_e['e4'], all_ov_e['e5']],
                    [hp_st],
                    [],
                    ov_helper([hp_st], f'ov_hp_{v}_{phase}'),
                )
            )
        for reaction, pose_group in ready_groups:
            hp_subs.append(
                mk_chain(
                    [pose_group, all_ov_d['d1'], all_ov_d['d2'], all_ov_d['d3'], all_ov_pk, ov_w_by_phase['ready'],
                     all_ov_e['e1'], all_ov_e['e2'], all_ov_e['e3'], all_ov_e['e4'], all_ov_e['e5']],
                    [hp_st],
                    [],
                    ov_helper([hp_st], f'ov_hp_{v}_{reaction}'),
                )
            )
    resolve_hp_lk = ot.Lookup()
    resolve_hp_lk.LookupType = 6
    resolve_hp_lk.LookupFlag = 0
    resolve_hp_lk.SubTable = hp_subs
    resolve_hp_idx = len(lookups)
    lookups.append(resolve_hp_lk)

    # --- 11. ResolveTime (ChainContextSubst) ---
    # On the winning results screen, replace the final TimeSec state glyph with
    # the matching M:SS zero-advance overlay in the TIME row value slot.
    # Frame: [pose, D1, D2, D3, Pk, W, E1..E5, HP, TF, TS]
    all_ov_hp_win = [f'ov_hp_{v}_win' for v in range(1, world_mod.MAX_HP + 1)]
    time_helper_idx = add_helper(
        {ts: assets.time_overlays[i] for i, ts in enumerate(all_ts)}
    )
    resolve_time_lk = ot.Lookup()
    resolve_time_lk.LookupType = 6
    resolve_time_lk.LookupFlag = 0
    resolve_time_lk.SubTable = [
        mk_chain(
            [['pose_win'], all_ov_d['d1'], all_ov_d['d2'], all_ov_d['d3'], all_ov_pk, all_ov_w,
             all_ov_e['e1'], all_ov_e['e2'], all_ov_e['e3'], all_ov_e['e4'], all_ov_e['e5'],
             all_ov_hp_win, all_tf],
            all_ts,
            [],
            time_helper_idx,
        )
    ]
    resolve_time_idx = len(lookups)
    lookups.append(resolve_time_lk)

    # --- 12. BlankTimer (SingleSubst) ---
    # TimeFrac is never displayed; TimeSec states left after ResolveTime only occur
    # on non-win screens (DEAD / gameplay), where they must stay zero-advance.
    blank_timer_map = {s: 'blank' for s in all_tf + all_ts}
    blank_timer_idx = len(lookups)
    lookups.append(mk_single(blank_timer_map))

    # --- 13. RenderViewport (MultipleSubst) ---
    render_vp_idx = len(lookups)
    lookups.append(mk_multi({pose: cols for pose, cols in assets.pose_columns.items()}))

    # Wire up GSUB under feature `liga` (default ON in TextEdit 1.21 & LibreOffice Writer 24.2.7.2)
    liga_indices = [
        expand_idx,
        tickstep_idx,
        hide_idx,
        combine_pose_idx,
        resolve_win_stats_idx,
        resolve_pk_idx,
        resolve_e_idx,
        resolve_d_idx,
        resolve_w_idx,
        resolve_hp_idx,
        resolve_time_idx,
        blank_timer_idx,
        render_vp_idx,
    ]

    feat = ot.Feature()
    feat.FeatureParams = None
    feat.LookupListIndex = list(liga_indices)
    feat_rec = ot.FeatureRecord()
    feat_rec.FeatureTag = 'liga'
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

    gsub_tt = newTable('GSUB')
    gsub_tt.table = gsub_table
    fb.font['GSUB'] = gsub_tt

    # Install COLRv0 + CPAL color tables (deterministic ordering)
    colr_sorted = {g: assets.colr[g] for g in glyph_order if g in assets.colr}
    fb.font['COLR'] = buildCOLR(colr_sorted, version=0)
    fb.font['CPAL'] = buildCPAL([render_mod.PALETTE])

    # Deterministic timestamps for byte-identical reproducible builds
    fb.font.recalcTimestamp = False
    fb.font['head'].created = FIXED_TIMESTAMP
    fb.font['head'].modified = FIXED_TIMESTAMP
    fb.save(str(output))

    build_s = time.perf_counter() - t0
    return {
        'build_seconds': round(build_s, 3),
        'font_bytes': output.stat().st_size,
        'gsub_bytes': len(fb.font.getTableData('GSUB')),
        'colr_bytes': len(fb.font.getTableData('COLR')),
        'total_glyphs': len(glyph_order),
        'poses': len(all_poses),
        'unique_column_glyphs': len(assets._col_cache),
        'unique_door_overlays': len(assets._door_cache),
        'unique_switch_overlays': len(assets.switch_overlays),
        'unique_pickup_overlays': len(assets.pickup_overlays),
        'unique_enemy_overlays': len(assets.enemy_overlays),
        'unique_time_overlays': len(assets.time_overlays),
        'colr_base_glyphs': len(colr_sorted),
        'palette_colors': len(render_mod.PALETTE),
        'total_gsub_lookups': len(lookups),
        'tickstep_rules': len(step_subtables),
        'pickup_rules': len(pk_subs),
        'enemy_rules': len(e_subs),
        'door_rules': len(d_subs),
        'hp_rules': len(hp_subs),
        'feature': 'liga',
        'wad_sha256': w.wad.sha256,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='output .ttf path (use a temp directory)')
    args = parser.parse_args()
    stats = build_playable_font(args.output)
    print(json.dumps(stats, indent=2))


if __name__ == '__main__':
    main()
