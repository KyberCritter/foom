#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Exercise real E1M1 interactions. This is not a start-to-exit test."""
import json
import os
import pathlib
import subprocess

run = pathlib.Path(__file__).resolve().with_name('run')
def go(commands):
    p = subprocess.run([str(run), commands], env={**os.environ, 'ORACLE_OBSERVE': '1'},
                       text=True, capture_output=True, check=True, timeout=120)
    return [json.loads(line) for line in p.stdout.splitlines()]

controls = go('qeadu')
assert [v['command'] for v in controls] == [None, 'q', 'e', 'a', 'd', 'u']
assert controls[1]['angle'] == (controls[0]['angle'] + 640 * 65536) % (2**32)
assert controls[2]['angle'] == controls[0]['angle']
assert controls[3]['x'] < controls[2]['x']
assert all(v['cheats'] == 0 and v['episode'] == 1 and v['map'] == 1 for v in controls)

# Head north, move into the north hallway, turn east, open its door,
# enter the room and fire. The route consists solely of ordinary commands.
route = 'w'*80 + 'd'*28 + '.'*20 + 'w'*50 + 'e'*25 + 'w'*35 + 'u' + '.'*30 + 'w'*90
combat = go(route + 'f'*100)
door_tick = route.index('u') + 1
assert not combat[door_tick - 1]['ceilings_changed']
assert combat[door_tick]['ceilings_changed'], 'door ceiling must move after use'
assert combat[-1]['bullets'] < combat[0]['bullets'], 'weapon must consume ammunition'
assert combat[-1]['health'] < combat[0]['health'], 'enemy must damage player'
assert combat[-1]['kills'] > 0 and combat[-1]['enemies_alive'] < combat[0]['enemies_alive']
assert not any(v['exit_pending'] for v in combat)

pickup = go('w'*100 + 'a'*15 + '.'*15)
assert pickup[-1]['armor'] > pickup[0]['armor'] and pickup[-1]['items'] > pickup[0]['items']

death = go(route + '.'*900)
assert any(v['playerstate'] == 1 and v['health'] <= 0 for v in death), 'enemy must kill player'
assert all(v['cheats'] == 0 and v['episode'] == 1 and v['map'] == 1 for v in death)
print('PASS: turn/strafe/use, door, pickup, ammo, enemy damage and kill, player death (no exit test)')
