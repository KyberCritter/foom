#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Bounded unobstructed angle, strafe and movement model, not a game engine."""
import re
from view import ROOT, load

COMMANDS = '.fswqead'
LEGACY = '.fsw'
EXTENDED_LIMIT = 3
LEGACY_LIMIT = 4


def inputs():
    spawn, _ = load(ROOT / 'DOOM1.WAD')
    source = (ROOT / 'DOOM/linuxdoom-1.10/tables.c').read_text()
    match = re.search(r'int\s+finesine\[10240\]\s*=\s*\{(.*?)\}', source, re.S)
    if not match:
        raise ValueError('missing upstream sine table')
    sine = [int(n) for n in re.findall(r'-?\d+', match.group(1))]
    if len(sine) != 10240:
        raise ValueError('invalid upstream sine table')
    x, y, angle = spawn[:3]
    # Doom's map spawn initializes only 45-degree angle increments.
    return (x << 16, y << 16, 0, 0, (angle // 45) * 0x20000000), sine


def step(state, command, sine):
    if command not in COMMANDS:
        raise ValueError('unsupported command')
    x, y, mx, my, angle = state
    angle = (angle + {'q': 640 << 16, 'e': -(640 << 16)}.get(command, 0)) & 0xffffffff
    forward = {'w': 25, 's': -25}.get(command, 0)
    side = {'a': -24, 'd': 24}.get(command, 0)
    if forward:
        i = angle >> 19
        mx += (forward * 2048 * sine[i + 2048]) >> 16
        my += (forward * 2048 * sine[i]) >> 16
    if side:
        i = ((angle - 0x40000000) & 0xffffffff) >> 19
        mx += (side * 2048 * sine[i + 2048]) >> 16
        my += (side * 2048 * sine[i]) >> 16
    x += mx
    y += my
    if -4096 < mx < 4096 and -4096 < my < 4096 and not (forward or side):
        mx = my = 0
    else:
        mx, my = (mx * 0xe800) >> 16, (my * 0xe800) >> 16
    return x, y, mx, my, angle


def graph():
    initial, sine = inputs()
    # The legacy flag preserves fourth-tic eligibility even when a state
    # reached by extended commands has identical numeric values.
    layers = [{(initial, True): 'state0_0'}]
    edges = []
    for tick in range(LEGACY_LIMIT):
        following, rules = {}, []
        for (state, legacy), name in layers[-1].items():
            for command in COMMANDS:
                is_legacy = legacy and command in LEGACY
                if tick >= EXTENDED_LIMIT and not is_legacy:
                    continue
                result = step(state, command, sine)
                key = (result, is_legacy)
                if key not in following:
                    following[key] = f'state{tick+1}_{len(following)}'
                rules.append((name, f'cmd{ord(command)}', following[key]))
        layers.append(following)
        edges.append(rules)
    return initial, sine, layers, edges

if __name__ == '__main__':
    _, _, layers, edges = graph()
    cameras = {(state[0], state[1], state[4]) for layer in layers for state, legacy in layer}
    print('layer_states', [len(layer) for layer in layers], 'edges', sum(map(len, edges)), 'cameras', len(cameras), 'column_selectors', len(cameras)*32)
