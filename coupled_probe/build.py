#!/usr/bin/env python3
"""Compile the 6-lane bidirectionally coupled FST into standard OpenType GSUB.

Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.

Top-level lookups in feature `calt`:
  0. Expand       (MultipleSubst): seed -> 6 initial state glyphs;
                                   each cmd -> 6 raw command-slot glyphs.
  1. TickStep     (ONE single ChainContextSubst): scans left-to-right over
                                   every tick's 6 slots, reading prior tick's
                                   relevant slots and current tick's earlier
                                   updated slots via glyph classes.
  2. HideNonFinal (ChainContextSubst): replaces non-final tick state glyphs
                                   with zero-advance `blank` (or deletes via
                                   empty MultipleSubst when hide_mode='delete').
  3. RenderFinal  (MultipleSubst, optional): expands final Pos into 32
                                   positioned mock viewport column glyphs and
                                   leaves the other 5 state/HUD glyphs.
"""
import argparse
from pathlib import Path
import sys

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import model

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
POS_RAW = {c: f'r_pos_{"dot" if c == "." else c}' for c in model.COMMANDS}
DOOR_RAW = {'u': 'r_door_u', 'other': 'r_door_other'}
WPN_RAW = {'f': 'r_wpn_f', 'other': 'r_wpn_other'}
ENEMY_RAW = 'r_enemy'
PICKUP_RAW = 'r_pickup'
HP_RAW = 'r_hp'

# Mock 32-column viewport palette (shared reusable column glyphs).
VP_GLYPHS = [f'vp_h{i}' for i in range(9)] + ['vp_door_c', 'vp_door_o', 'vp_exit', 'vp_win']


def rect(pen, x1, y1, x2, y2):
    if x2 <= x1 or y2 <= y1:
        return
    pen.moveTo((x1, y1))
    pen.lineTo((x1, y2))
    pen.lineTo((x2, y2))
    pen.lineTo((x2, y1))
    pen.closePath()


def make_vp_glyph(name):
    pen = TTGlyphPen(None)
    if name.startswith('vp_h'):
        h = int(name[4:])
        half = 40 + h * 35
        rect(pen, 2, 400 - half, 28, 400 + half)
    elif name == 'vp_door_c':
        rect(pen, 2, 120, 28, 680)
    elif name == 'vp_door_o':
        rect(pen, 2, 590, 28, 680)
        rect(pen, 2, 120, 28, 170)
    elif name == 'vp_exit':
        rect(pen, 2, 260, 28, 540)
        rect(pen, 8, 360, 22, 440)
    elif name == 'vp_win':
        rect(pen, 2, 100, 28, 700)
    return pen.glyph()


def viewport_columns(pos):
    """Return 32 column glyph names uniquely encoding `pos`."""
    if pos == 'p_win':
        return ['vp_win' if (i % 2 == 0) else 'vp_h8' for i in range(32)]
    x, f = model.pos_xyf(pos)
    facing_idx = model.FACINGS.index(f)
    # Corridor depth profile varies with tile x and facing f.
    cols = []
    for i in range(32):
        edge = abs(i - 15.5) / 15.5  # 0 center .. 1 edge
        if f == 'E':
            depth = min(8, max(0, int((6 - x) * 0.6 + edge * 5)))
            if 13 <= i <= 18 and x <= 3:
                cols.append('vp_door_c')
            elif 14 <= i <= 17 and x in (4, 5):
                cols.append('vp_exit')
            else:
                cols.append(f'vp_h{depth}')
        elif f == 'W':
            depth = min(8, max(0, int(x * 0.6 + edge * 5)))
            if 13 <= i <= 18 and x >= 4:
                cols.append('vp_door_o')
            else:
                cols.append(f'vp_h{depth}')
        else:
            # Facing wall sideways (N/S): flat near wall modulated by tile & facing
            base = 6 if f == 'N' else 5
            band = (x + i + facing_idx) % 2
            h = min(8, max(0, base + (1 if (i == x or i == 31 - x) else 0) - band))
            cols.append(f'vp_h{h}')
    return cols


def make_state_glyph(name):
    """Tiny distinctive outline for visual inspection of state/HUD glyphs."""
    pen = TTGlyphPen(None)
    if name.startswith('hp_'):
        v = int(name[3:])
        rect(pen, 20, 40, 20 + v * 22, 160)
    elif name.startswith('d_'):
        y = 100 if name == 'd_closed' else (550 if name.startswith('d_open_') else 320)
        rect(pen, 20, y, 160, y + 120)
    elif name.startswith('e_'):
        if name == 'e_dead':
            rect(pen, 20, 60, 160, 90)
        else:
            h = int(name.split('_')[1]) * 140
            rect(pen, 20, 100, 160, 100 + h)
    elif name.startswith('w_'):
        h = 300 if name == 'w_fire' else 140
        rect(pen, 20, 80, 120, 80 + h)
    elif name.startswith('pk_'):
        if name == 'pk_present':
            rect(pen, 40, 120, 140, 220)
        elif name == 'pk_just_got':
            rect(pen, 20, 100, 160, 260)
    else:
        rect(pen, 20, 100, 120, 200)
    return pen.glyph()


def build_feature_code(render=True, hide_mode='blank'):
    """Generate OpenType feature code for the 6-lane coupled FST.

    Returns (fea_text, stats_dict).
    """
    all_pos = list(model.POS_STATES)
    all_door = list(model.DOOR_STATES)
    all_wpn = list(model.WEAPON_STATES)
    all_enemy = list(model.ENEMY_STATES)
    all_pk = list(model.PICKUP_STATES)
    all_hp = list(model.HP_STATES)
    all_states = all_pos + all_door + all_wpn + all_enemy + all_pk + all_hp

    all_raw_pos = [POS_RAW[c] for c in model.COMMANDS]
    all_raw_door = [DOOR_RAW['u'], DOOR_RAW['other']]
    all_raw_wpn = [WPN_RAW['f'], WPN_RAW['other']]

    # Glyph classes used for additive (O(sum |lane|)) backtrack matching
    door_open = [d for d in all_door if model.door_is_open(d)]
    door_not_open = [d for d in all_door if not model.door_is_open(d)]
    door_closed_like = sorted(model.DOOR_CLOSED_LIKE)

    pos_at_door = [p for p in all_pos if model.pos_at_door(p)]
    pos_at_pickup = [p for p in all_pos if model.pos_at_pickup(p)]
    pos_not_win = [p for p in all_pos if p != 'p_win']
    pos_aim_past = [p for p in all_pos if p != 'p_win' and model.pos_xyf(p)[0] in (4, 5) and model.pos_xyf(p)[1] == 'E']
    pos_aim_behind = [p for p in all_pos if p != 'p_win' and model.pos_xyf(p)[0] in (0, 1, 2, 3) and model.pos_xyf(p)[1] == 'E']
    pos_past = [p for p in all_pos if p != 'p_win' and model.pos_xyf(p)[0] in (4, 5, 6)]
    pos_behind = [p for p in all_pos if p != 'p_win' and model.pos_xyf(p)[0] in (0, 1, 2, 3)]

    hp_alive = [h for h in all_hp if h != 'hp_0']
    enemy_atk = [e for e in all_enemy if model.enemy_attacking(e)]
    pk_done = ['pk_just_got', 'pk_gone']

    lines = [
        'languagesystem DFLT dflt;',
        'languagesystem latn dflt;',
        '',
        '@AnyPos = [' + ' '.join(all_pos) + '];',
        '@AnyDoor = [' + ' '.join(all_door) + '];',
        '@AnyWpn = [' + ' '.join(all_wpn) + '];',
        '@AnyEnemy = [' + ' '.join(all_enemy) + '];',
        '@AnyPk = [' + ' '.join(all_pk) + '];',
        '@AnyHP = [' + ' '.join(all_hp) + '];',
        '@AllState = [' + ' '.join(all_states) + '];',
        '',
        '@RawPos = [' + ' '.join(all_raw_pos) + '];',
        '@RawDoor = [' + ' '.join(all_raw_door) + '];',
        '@RawWpn = [' + ' '.join(all_raw_wpn) + '];',
        '',
        '@DoorOpen = [' + ' '.join(door_open) + '];',
        '@DoorNotOpen = [' + ' '.join(door_not_open) + '];',
        '@DoorClosedLike = [' + ' '.join(door_closed_like) + '];',
        '@PosAtDoor = [' + ' '.join(pos_at_door) + '];',
        '@PosAtPickup = [' + ' '.join(pos_at_pickup) + '];',
        '@PosNotWin = [' + ' '.join(pos_not_win) + '];',
        '@PosAimPastDoor = [' + ' '.join(pos_aim_past) + '];',
        '@PosAimBehindDoor = [' + ' '.join(pos_aim_behind) + '];',
        '@PosPastDoor = [' + ' '.join(pos_past) + '];',
        '@PosBehindDoor = [' + ' '.join(pos_behind) + '];',
        '@HPAlive = [' + ' '.join(hp_alive) + '];',
        '@EnemyAtk = [' + ' '.join(enemy_atk) + '];',
        '@PickupDone = [' + ' '.join(pk_done) + '];',
        '',
    ]

    # Lookup 0: Expand (MultipleSubst)
    lines.append('lookup Expand {')
    init_seq = ' '.join(model.INITIAL_STATE)
    lines.append(f'  sub seed by {init_seq};')
    for c in model.COMMANDS:
        g_cmd = CMD_GLYPHS[c]
        r_pos = POS_RAW[c]
        r_door = DOOR_RAW['u'] if c == 'u' else DOOR_RAW['other']
        r_wpn = WPN_RAW['f'] if c == 'f' else WPN_RAW['other']
        lines.append(f'  sub {g_cmd} by {r_pos} {r_door} {r_wpn} {ENEMY_RAW} {PICKUP_RAW} {HP_RAW};')
    lines.append('} Expand;')
    lines.append('')

    # Nested SingleSubst helper lookups (one per target lane state).
    helper_count = 0
    for st in all_pos:
        lines.append(f'lookup Set_{st} {{ sub @RawPos by {st}; }} Set_{st};')
        helper_count += 1
    for st in all_door:
        lines.append(f'lookup Set_{st} {{ sub @RawDoor by {st}; }} Set_{st};')
        helper_count += 1
    for st in all_wpn:
        lines.append(f'lookup Set_{st} {{ sub @RawWpn by {st}; }} Set_{st};')
        helper_count += 1
    for st in all_enemy:
        lines.append(f'lookup Set_{st} {{ sub {ENEMY_RAW} by {st}; }} Set_{st};')
        helper_count += 1
    for st in all_pk:
        lines.append(f'lookup Set_{st} {{ sub {PICKUP_RAW} by {st}; }} Set_{st};')
        helper_count += 1
    for st in all_hp:
        lines.append(f'lookup Set_{st} {{ sub {HP_RAW} by {st}; }} Set_{st};')
        helper_count += 1
    lines.append('')

    # Lookup 1: TickStep — ONE single ChainContextSubst lookup scanning left-to-right!
    step_rules = []

    # Slot 0: Pos_t
    # Backtrack: [Pos_{t-1}, Door_{t-1}, Wpn_{t-1}, Enemy_{t-1}, Pk_{t-1}, HP_{t-1}]
    for p in all_pos:
        # Dead: player cannot move/turn/exit.
        step_rules.append(f'  sub {p} @AnyDoor @AnyWpn @AnyEnemy @AnyPk hp_0 @RawPos\' lookup Set_{p};')
        if p == 'p_win':
            step_rules.append(f'  sub {p} @AnyDoor @AnyWpn @AnyEnemy @AnyPk @AnyHP @RawPos\' lookup Set_{p};')
            continue
        # Check each command; emit specific rule only if different from staying at p
        # (or if door-dependent).
        for c in model.COMMANDS:
            res_open = model.step_pos(p, 'd_open_0', 'hp_6', c)
            res_closed = model.step_pos(p, 'd_closed', 'hp_6', c)
            rc = POS_RAW[c]
            if res_open != res_closed:
                # Door-coupled move across doorway (3<->4).
                step_rules.append(f'  sub {p} @DoorOpen @AnyWpn @AnyEnemy @AnyPk @AnyHP {rc}\' lookup Set_{res_open};')
                # When closed, falls through to stay-at-p fallback.
            elif res_open != p:
                step_rules.append(f'  sub {p} @AnyDoor @AnyWpn @AnyEnemy @AnyPk @AnyHP {rc}\' lookup Set_{res_open};')
        # Fallback: stay at p for all other commands (and closed-door blocks).
        step_rules.append(f'  sub {p} @AnyDoor @AnyWpn @AnyEnemy @AnyPk @AnyHP @RawPos\' lookup Set_{p};')

    # Slot 1: Door_t
    # Backtrack: [Door_{t-1}, Wpn_{t-1}, Enemy_{t-1}, Pk_{t-1}, HP_{t-1}, Pos_t]
    step_rules.append(
        f'  sub @DoorClosedLike @AnyWpn @AnyEnemy @AnyPk @HPAlive @PosAtDoor {DOOR_RAW["u"]}\' lookup Set_d_o1;'
    )
    for d in all_door:
        nxt = model.step_door(d, 'p0_E', 'hp_6', '.')
        step_rules.append(f'  sub {d} @AnyWpn @AnyEnemy @AnyPk @AnyHP @AnyPos @RawDoor\' lookup Set_{nxt};')

    # Slot 2: Weapon_t
    # Backtrack: [Wpn_{t-1}, Enemy_{t-1}, Pk_{t-1}, HP_{t-1}, Pos_t, Door_t]
    step_rules.append(
        f'  sub w_ready @AnyEnemy @AnyPk @HPAlive @PosNotWin @AnyDoor {WPN_RAW["f"]}\' lookup Set_w_fire;'
    )
    for w in all_wpn:
        nxt = model.step_weapon(w, 'p0_E', 'hp_6', '.')
        step_rules.append(f'  sub {w} @AnyEnemy @AnyPk @AnyHP @AnyPos @AnyDoor @RawWpn\' lookup Set_{nxt};')

    # Slot 3: Enemy_t
    # Backtrack: [Enemy_{t-1}, Pk_{t-1}, HP_{t-1}, Pos_t, Door_t, Wpn_t]
    step_rules.append(f'  sub e_dead @AnyPk @AnyHP @AnyPos @AnyDoor @AnyWpn {ENEMY_RAW}\' lookup Set_e_dead;')
    for e in all_enemy:
        if e == 'e_dead':
            continue
        _, ehp_s, cd = e.split('_')
        ehp = int(ehp_s)
        dmg_target = 'e_dead' if ehp == 1 else f'e_{ehp - 1}_0'
        next_cd = {'0': '1', '1': '2', '2': '3', '3': 'atk', 'atk': '0'}[cd]
        adv_target = f'e_{ehp}_{next_cd}'
        rst_target = f'e_{ehp}_0'
        # Win freeze
        step_rules.append(f'  sub {e} @AnyPk @AnyHP p_win @AnyDoor @AnyWpn {ENEMY_RAW}\' lookup Set_{e};')
        # Hit (same-tick Weapon_t == w_fire + aim + LOS)
        step_rules.append(f'  sub {e} @AnyPk @AnyHP @PosAimPastDoor @AnyDoor w_fire {ENEMY_RAW}\' lookup Set_{dmg_target};')
        step_rules.append(f'  sub {e} @AnyPk @AnyHP @PosAimBehindDoor @DoorOpen w_fire {ENEMY_RAW}\' lookup Set_{dmg_target};')
        # In view (no hit): advance attack cooldown
        step_rules.append(f'  sub {e} @AnyPk @AnyHP @PosPastDoor @AnyDoor @AnyWpn {ENEMY_RAW}\' lookup Set_{adv_target};')
        step_rules.append(f'  sub {e} @AnyPk @AnyHP @PosBehindDoor @DoorOpen @AnyWpn {ENEMY_RAW}\' lookup Set_{adv_target};')
        # Out of view: reset cooldown
        step_rules.append(f'  sub {e} @AnyPk @AnyHP @AnyPos @AnyDoor @AnyWpn {ENEMY_RAW}\' lookup Set_{rst_target};')

    # Slot 4: Pickup_t
    # Backtrack: [Pk_{t-1}, HP_{t-1}, Pos_t, Door_t, Wpn_t, Enemy_t]
    step_rules.append(
        f'  sub pk_present @HPAlive @PosAtPickup @AnyDoor @AnyWpn @AnyEnemy {PICKUP_RAW}\' lookup Set_pk_just_got;'
    )
    step_rules.append(
        f'  sub pk_present @AnyHP @AnyPos @AnyDoor @AnyWpn @AnyEnemy {PICKUP_RAW}\' lookup Set_pk_present;'
    )
    step_rules.append(
        f'  sub @PickupDone @AnyHP @AnyPos @AnyDoor @AnyWpn @AnyEnemy {PICKUP_RAW}\' lookup Set_pk_gone;'
    )

    # Slot 5: HP_t
    # Backtrack: [HP_{t-1}, Pos_t, Door_t, Wpn_t, Enemy_t, Pk_t]
    step_rules.append(f'  sub hp_0 @AnyPos @AnyDoor @AnyWpn @AnyEnemy @AnyPk {HP_RAW}\' lookup Set_hp_0;')
    for v in range(1, 11):
        hp = f'hp_{v}'
        # Win freeze
        step_rules.append(f'  sub {hp} p_win @AnyDoor @AnyWpn @AnyEnemy @AnyPk {HP_RAW}\' lookup Set_{hp};')
        # Both heal (+3) and damage (-1)
        both_t = f'hp_{min(10, v + 2)}'
        heal_t = f'hp_{min(10, v + 3)}'
        dmg_t = f'hp_{max(0, v - 1)}'
        step_rules.append(f'  sub {hp} @AnyPos @AnyDoor @AnyWpn @EnemyAtk pk_just_got {HP_RAW}\' lookup Set_{both_t};')
        step_rules.append(f'  sub {hp} @AnyPos @AnyDoor @AnyWpn @AnyEnemy pk_just_got {HP_RAW}\' lookup Set_{heal_t};')
        step_rules.append(f'  sub {hp} @AnyPos @AnyDoor @AnyWpn @EnemyAtk @AnyPk {HP_RAW}\' lookup Set_{dmg_t};')
        step_rules.append(f'  sub {hp} @AnyPos @AnyDoor @AnyWpn @AnyEnemy @AnyPk {HP_RAW}\' lookup Set_{hp};')

    lines.append('lookup TickStep {')
    lines.extend(step_rules)
    lines.append('} TickStep;')
    lines.append('')

    # Lookup 2: HideNonFinal
    if hide_mode == 'delete':
        lines.append('lookup ToEmpty { sub @AllState by NULL; } ToEmpty;')
        lines.append('lookup HideNonFinal {')
        lines.append(
            "  sub @AllState' lookup ToEmpty @AllState @AllState @AllState @AllState @AllState @AllState;"
        )
        lines.append('} HideNonFinal;')
    elif hide_mode == 'blank':
        lines.append('lookup ToBlank { sub @AllState by blank; } ToBlank;')
        lines.append('lookup HideNonFinal {')
        lines.append(
            "  sub @AllState' lookup ToBlank @AllState @AllState @AllState @AllState @AllState @AllState;"
        )
        lines.append('} HideNonFinal;')
    else:
        raise ValueError(f'unknown hide_mode: {hide_mode}')
    lines.append('')

    # Optional Lookup 3: RenderFinal (expand final Pos into 32 viewport columns)
    render_rules = 0
    if render:
        lines.append('lookup RenderFinal {')
        for p in all_pos:
            cols = ' '.join(viewport_columns(p))
            lines.append(f'  sub {p} by {cols};')
            render_rules += 1
        lines.append('} RenderFinal;')
        lines.append('')

    calt_lookups = ['lookup Expand;', 'lookup TickStep;', 'lookup HideNonFinal;']
    if render:
        calt_lookups.append('lookup RenderFinal;')
    lines.append('feature calt { ' + ' '.join(calt_lookups) + ' } calt;')

    stats = {
        'state_glyphs': len(all_states),
        'pos_states': len(all_pos),
        'door_states': len(all_door),
        'weapon_states': len(all_wpn),
        'enemy_states': len(all_enemy),
        'pickup_states': len(all_pk),
        'hp_states': len(all_hp),
        'expand_rules': 1 + len(model.COMMANDS),
        'tickstep_rules': len(step_rules),
        'helper_lookups': helper_count,
        'render_rules': render_rules,
        'top_level_lookups': len(calt_lookups),
        'hide_mode': hide_mode,
        'render': render,
    }
    return '\n'.join(lines) + '\n', stats


def build(output, render=True, hide_mode='blank'):
    output = Path(output)
    blank = TTGlyphPen(None).glyph()

    all_states = (
        list(model.POS_STATES)
        + list(model.DOOR_STATES)
        + list(model.WEAPON_STATES)
        + list(model.ENEMY_STATES)
        + list(model.PICKUP_STATES)
        + list(model.HP_STATES)
    )
    raw_names = (
        [POS_RAW[c] for c in model.COMMANDS]
        + [DOOR_RAW['u'], DOOR_RAW['other']]
        + [WPN_RAW['f'], WPN_RAW['other']]
        + [ENEMY_RAW, PICKUP_RAW, HP_RAW]
    )
    glyph_order = (
        ['.notdef', 'blank', 'seed']
        + list(CMD_GLYPHS.values())
        + raw_names
        + all_states
        + VP_GLYPHS
    )

    glyphs = {}
    metrics = {}
    for name in glyph_order:
        if name in VP_GLYPHS:
            glyphs[name] = make_vp_glyph(name)
            metrics[name] = (30, 0)
        elif name in all_states:
            glyphs[name] = make_state_glyph(name)
            metrics[name] = (260, 0)
        else:
            glyphs[name] = blank
            metrics[name] = (0, 0)

    cmap = {ord('^'): 'seed'}
    for ch, gname in CMD_GLYPHS.items():
        cmap[ord(ch)] = gname

    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=800, descent=-100)
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-100, usWinAscent=800, usWinDescent=100)
    fb.setupNameTable({
        'familyName': 'Coupled FST Probe',
        'styleName': 'Regular',
        'uniqueFontIdentifier': 'CoupledFSTProbe-1',
        'fullName': 'Coupled FST Probe Regular',
        'psName': 'CoupledFSTProbe-Regular',
        'version': 'Version 1.000',
        'copyright': 'Copyright (c) 2026 Scott Ratchford. MIT.',
    })
    fb.setupPost(keepGlyphNames=True)
    fb.setupMaxp()

    fea_text, stats = build_feature_code(render=render, hide_mode=hide_mode)
    addOpenTypeFeaturesFromString(fb.font, fea_text)

    fb.font.recalcTimestamp = False
    fb.font['head'].created = 3406620153
    fb.font['head'].modified = 3406620153
    fb.save(str(output))

    gsub_bytes = len(fb.font.getTableData('GSUB'))
    total_bytes = output.stat().st_size
    lookup_list = fb.font['GSUB'].table.LookupList.Lookup
    calt_indices = next(
        f.Feature.LookupListIndex
        for f in fb.font['GSUB'].table.FeatureList.FeatureRecord
        if f.FeatureTag == 'calt'
    )
    tickstep_lookup = lookup_list[calt_indices[1]]
    stats.update({
        'font_bytes': total_bytes,
        'gsub_bytes': gsub_bytes,
        'total_glyphs': len(glyph_order),
        'total_gsub_lookups': len(lookup_list),
        'calt_lookup_indices': list(calt_indices),
        'tickstep_subtables': len(tickstep_lookup.SubTable),
        'tickstep_format': tickstep_lookup.SubTable[0].Format,
    })
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='temporary output .ttf path')
    parser.add_argument('--no-render', action='store_true', help='omit RenderFinal lookup')
    parser.add_argument('--hide-mode', choices=('blank', 'delete'), default='blank')
    args = parser.parse_args()
    stats = build(args.output, render=not args.no_render, hide_mode=args.hide_mode)
    import json
    print(json.dumps(stats, indent=2))


if __name__ == '__main__':
    main()
