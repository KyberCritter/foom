"""Independent reduced model for a single unblocked normal Doom door.

Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE. Behaviour is derived
from id Software's GPLv2 DOOM source, which must accompany combined use.
"""
from collections import deque
from dataclasses import dataclass
from pathlib import Path
import re
import struct

ROOT = Path(__file__).resolve().parent.parent

@dataclass(frozen=True)
class Params:
    floor: int
    top: int
    speed: int
    wait: int


def parameters(wad=ROOT / 'DOOM1.WAD', source=ROOT / 'DOOM/linuxdoom-1.10'):
    """Read the tested sector, adjacent ceilings and engine constants locally."""
    data = Path(wad).read_bytes()
    magic, n, offset = struct.unpack_from('<4sII', data)
    if magic != b'IWAD':
        raise ValueError('expected IWAD')
    directory = [(name.rstrip(b'\0').decode('ascii'), pos, size)
                 for pos, size, name in struct.iter_unpack('<II8s', data[offset:offset+n*16])]
    start = [entry[0] for entry in directory].index('E1M1')
    chunks = {name: data[pos:pos+size] for name, pos, size in directory[start+1:start+11]}
    sectors = list(struct.iter_unpack('<hh8s8shhh', chunks['SECTORS']))
    sides = list(struct.iter_unpack('<hh8s8s8sh', chunks['SIDEDEFS']))
    lines = list(struct.iter_unpack('<HHHHHHH', chunks['LINEDEFS']))
    # This sector index is the oracle's observed first activated door; find
    # its two use lines and all neighboring sector ceilings, not baked geometry.
    sector = 4
    neighbors, use_lines = set(), []
    for index, (_, _, _, special, _, a, b) in enumerate(lines):
        if a == 65535 or b == 65535:
            continue
        sa, sb = sides[a][-1], sides[b][-1]
        if sector not in (sa, sb):
            continue
        neighbors.add(sb if sa == sector else sa)
        if special == 1 and sb == sector:
            use_lines.append(index)
    if len(use_lines) != 2 or not neighbors:
        raise ValueError('expected the two normal-use lines of the tested door')
    spec = (Path(source) / 'p_spec.h').read_text()
    speed = int(re.search(r'#define\s+VDOORSPEED\s+FRACUNIT\s*\*\s*(\d+)', spec).group(1))
    wait = int(re.search(r'#define\s+VDOORWAIT\s+(\d+)', spec).group(1))
    doors = (Path(source) / 'p_doors.c').read_text()
    margin = int(re.search(r'door->topheight\s*-=\s*(\d+)\s*\*\s*FRACUNIT', doors).group(1))
    floor, ceiling = sectors[sector][:2]
    if floor != ceiling:
        raise ValueError('door is not initially closed')
    top = min(sectors[n][1] for n in neighbors) - margin
    if speed <= 0 or top <= floor:
        raise ValueError('unsupported door geometry')
    return Params(floor, top, speed, wait)

# State: direction ('idle', 'up', 'hold', 'down'), ceiling in map units,
# remaining hold count (zero outside hold), use-button held last tick.
def start(p):
    return ('idle', p.floor, 0, False)


def step(p, state, command):
    if command not in 'u.' or len(command) != 1:
        raise ValueError('expected u or .')
    mode, height, timer, held = state
    if command == 'u' and not held:
        if mode == 'idle' or mode == 'down':
            mode, timer = 'up', 0
        else:
            mode, timer = 'down', 0
    # P_PlayerThink calls use before the newly added door thinker runs.
    if mode == 'up':
        if height + p.speed > p.top:
            mode, height, timer = 'hold', p.top, p.wait
        else:
            height += p.speed
    elif mode == 'down':
        if height - p.speed < p.floor:
            mode, height = 'idle', p.floor
        else:
            height -= p.speed
    elif mode == 'hold':
        timer -= 1
        if not timer:
            mode = 'down'
    return (mode, height, timer, command == 'u')


def states(p):
    initial = start(p)
    pending, seen, ordered = deque([initial]), {initial}, []
    while pending:
        current = pending.popleft()
        ordered.append(current)
        for c in '.u':
            target = step(p, current, c)
            if target not in seen:
                seen.add(target)
                pending.append(target)
    return ordered
