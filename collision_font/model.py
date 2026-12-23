"""Bounded line-151 candidate fixture derived from local WAD and engine.

Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE. The rules model a
restricted case of id Software's GPLv2 Doom engine, not a full collision port.
"""
from dataclasses import dataclass
from pathlib import Path
import re
import struct

ROOT = Path(__file__).resolve().parent.parent
UNIT = 1 << 16

@dataclass(frozen=True)
class Fixture:
    min_x: int
    contact_boundary: int
    max_x: int
    y: int
    floor: int
    player_height: int
    max_ceiling: int
    radius: int
    line_x: int


def fixture():
    data = (ROOT / 'DOOM1.WAD').read_bytes()
    magic, count, offset = struct.unpack_from('<4sII', data)
    if magic != b'IWAD':
        raise ValueError('expected IWAD')
    directory = [(name.rstrip(b'\0').decode('ascii'), pos, size)
                 for pos, size, name in struct.iter_unpack('<II8s', data[offset:offset + count*16])]
    marker = [entry[0] for entry in directory].index('E1M1')
    chunks = {name: data[pos:pos+size] for name, pos, size in directory[marker+1:marker+11]}
    vertices = list(struct.iter_unpack('<hh', chunks['VERTEXES']))
    sides = list(struct.iter_unpack('<hh8s8s8sh', chunks['SIDEDEFS']))
    lines = list(struct.iter_unpack('<HHHHHHH', chunks['LINEDEFS']))
    sectors = list(struct.iter_unpack('<hh8s8shhh', chunks['SECTORS']))
    a, b, flags, special, _, front, back = lines[151]
    x, y1 = vertices[a]
    x2, y2 = vertices[b]
    if x != x2 or front == 65535 or back == 65535 or flags & 1 or special != 1:
        raise ValueError('expected nonblocking two-sided vertical normal door line')
    adjacent, door = sides[front][-1], sides[back][-1]
    if (adjacent, door) != (3, 4):
        raise ValueError('unexpected line 151 sectors')
    floor, ceiling = sectors[door][:2]
    if floor != ceiling or sectors[adjacent][0] != floor:
        raise ValueError('fixture requires level floors and an initially closed door')
    # An axis-aligned middle point stays away from both ends of the linedef.
    src = (ROOT / 'DOOM/linuxdoom-1.10/info.c').read_text()
    player = src[src.index('// MT_PLAYER'):src.index('// MT_POSSESSED')]
    radius = int(re.search(r'(\d+)\s*\*\s*FRACUNIT\s*,\s*// radius', player).group(1))
    height = int(re.search(r'(\d+)\s*\*\s*FRACUNIT\s*,\s*// height', player).group(1))
    if abs(y1-y2) < 2*radius or (y1+y2) % 2:
        raise ValueError('fixture does not fit at the line midpoint')
    neighbors = set()
    for _, _, _, _, _, f, r in lines:
        if f == 65535 or r == 65535:
            continue
        s1, s2 = sides[f][-1], sides[r][-1]
        if door == s1: neighbors.add(s2)
        elif door == s2: neighbors.add(s1)
    doors = (ROOT / 'DOOM/linuxdoom-1.10/p_doors.c').read_text()
    margin = int(re.search(r'door->topheight\s*-=\s*(\d+)\s*\*\s*FRACUNIT', doors).group(1))
    top = min(sectors[s][1] for s in neighbors) - margin
    if sectors[adjacent][1] < top or floor != 0 or not (0 <= height <= top < 128):
        raise ValueError('unsupported fixture heights')
    axis = x*UNIT
    return Fixture(axis - 3*radius*UNIT, axis-radius*UNIT, axis-1,
                   ((y1+y2)//2)*UNIT, floor, height, top, radius*UNIT, axis)


def decide(f, x, height):
    """Expected result only inside the documented map/actor fixture."""
    if not (f.min_x <= x <= f.max_x and 0 <= height <= f.max_ceiling):
        return 'unsupported'
    return 'accept' if x <= f.contact_boundary or height - f.floor >= f.player_height else 'reject'


def encode(x, height):
    """Encode full raw X word and integer ceiling as MSB-first bits."""
    if not 0 <= x < 1 << 32 or not 0 <= height < 128:
        raise ValueError('values must fit the input words')
    return '^' + ''.join('b' if x & (1 << i) else 'a' for i in range(31, -1, -1)) + \
        ''.join('d' if height & (1 << i) else 'c' for i in range(6, -1, -1))
