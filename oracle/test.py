#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
import json
import pathlib
import subprocess

run = pathlib.Path(__file__).resolve().with_name('run')
def go(commands):
    p = subprocess.run([str(run), commands], text=True, capture_output=True, check=True)
    return [json.loads(line) for line in p.stdout.splitlines()]
expected = [
    (69206016, -236978176, 0, 0, 103),
    (69205996, -236926977, -19, 46399, 103),
    (69205977, -236880578, -18, 42049, 103),
    (69205959, -236838529, -17, 38106, 103),
    (69205942, -236800423, -16, 34533, 103),
]
a = go('w..f')
assert [(v['x'], v['y'], v['momx'], v['momy'], v['subsector']) for v in a] == expected
assert [v['tick'] for v in a] == list(range(5))
assert [v['command'] for v in a] == [None, 'w', '.', '.', 'f']
assert go('w..f') == a
assert go('w..') == a[:4]
assert len(go('....')) == 5
p = subprocess.run([str(run), 'w?'], text=True, capture_output=True)
assert p.returncode != 0 and not p.stdout
print('PASS: w..f golden state, fresh replay, w.. prefix, four idle ticks, invalid input')
