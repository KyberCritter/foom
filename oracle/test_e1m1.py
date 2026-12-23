#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Regression transcript, not a substitute for computing frames in a font."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parent.parent
wad = root / 'DOOM1.WAD'
expected_wad = '1d7d43be501e67d927e415e0b8f3e29c3bf33075e859721816f652a526cac771'
assert hashlib.sha256(wad.read_bytes()).hexdigest() == expected_wad, 'unexpected WAD'

# One character is one native ticcmd; multipliers are transcript compression,
# not stored frames. Default HMP skill, normal enemy AI, no respawn or cheats.
commands = (
    'w'*80 + 'd'*28 + '.'*20 + 'w'*50 + 'e'*25 + 'w'*35 + 'u' + '.'*30
    + 'w'*90 + 'f'*100 + 'e'*25 + 'w'*25 + 'q'*25 + 'w'*90 + 'e'*25
    + 'w'*95 + 'f'*100 + 'w'*55 + 'a'*35 + '.'*20 + 'w'*65 + 'e'*25
    + 'w'*25 + 'q'*25 + 'w'*65 + 'u' + '.'*30 + 'f'*260 + 'W'*85
    + 'S'*10 + '.'*15 + 'D'*13 + '.'*20 + 'W'*20 + 'a'*4 + '.'*20
    + 'u' + '.'*30 + 'W'*35 + 's'*10 + '.'*20 + 'e'*25 + 'w'*15 + 'u'
)
assert len(commands) == 1774
assert [i + 1 for i, c in enumerate(commands) if c == 'u'] == [239, 1160, 1638, 1774]

with tempfile.TemporaryDirectory(prefix='doom-oracle-test-') as build:
    subprocess.run([str(root / 'oracle/build'), build], check=True, timeout=120)
    def replay():
        # The extra commands must never be executed after the exit action.
        p = subprocess.run([str(Path(build) / 'oracle'), str(wad), commands + 'W.u'],
                           env={**os.environ, 'ORACLE_OBSERVE': '1'},
                           check=True, capture_output=True, text=True, timeout=120)
        return [json.loads(line) for line in p.stdout.splitlines()]
    trace = replay()
    assert replay() == trace, 'fresh replay diverged'

assert len(trace) == len(commands) + 1, 'missing tick or ran beyond exit'
assert [v['tick'] for v in trace] == list(range(1775))
assert [v['command'] for v in trace] == [None] + list(commands)
assert all(v['episode'] == 1 and v['map'] == 1 and v['skill'] == 3 for v in trace)
assert all(v['playerstate'] == 0 and v['health'] > 0 and v['cheats'] == 0 for v in trace)
assert not any(v['exit_pending'] for v in trace[:-1])
assert trace[-1]['exit_pending'] and trace[-1]['command'] == 'u'
# Live door motion, firefights, and distinct areas on the path.
assert trace[239]['ceilings_changed'] == [[4, 131072]]
assert any(sector == 76 for sector, _ in trace[1190]['ceilings_changed'])
assert any(sector == 81 for sector, _ in trace[1690]['ceilings_changed'])
assert trace[459]['kills'] == 1 and trace[1415]['kills'] == 2
assert trace[-1]['kills'] == 3 and trace[-1]['bullets'] == 15
assert [trace[t]['subsector'] for t in (0, 239, 459, 1190, 1490, 1690)] == [103, 3, 9, 216, 207, 231]
assert (trace[-1]['x'], trace[-1]['y'], trace[-1]['angle'], trace[-1]['health']) == (
    194269877, -312806315, 2222981120, 27)
print('PASS: HMP E1M1 exit at tick 1774; alive, no cheats or rebirth; no post-exit tick; deterministic replay')
