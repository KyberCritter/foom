# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
# Note: Loads geometry/entity data from DOOM1.WAD (id Software shareware WAD).
# DOOM engine source is GPLv2; this parser is independent original code.
"""Minimal DOOM1.WAD parser and E1M1 geometry/BSP query helpers."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
from pathlib import Path
import struct

EXPECTED_WAD_SHA256 = (
    '1d7d43be501e67d927e415e0b8f3e29c3bf33075e859721816f652a526cac771'
)
DEFAULT_WAD_PATH = Path(__file__).resolve().parent.parent / 'DOOM1.WAD'

# Linedef flags
ML_BLOCKING = 0x0001
ML_TWOSIDED = 0x0004

# Thing type IDs
THING_PLAYER1 = 1
THING_IMP = 3001
THING_ZOMBIEMAN = 3004
THING_SHOTGUNGUY = 9
THING_STIMPACK = 2011
THING_MEDIKIT = 2012
THING_HEALTH_BONUS = 2014
THING_ARMOR_BONUS = 2015
THING_GREEN_ARMOR = 2018
THING_BLUE_ARMOR = 2019
THING_CLIP = 2007
THING_SHELLS = 2008
THING_SHOTGUN = 2001

THING_NAMES = {
    THING_PLAYER1: 'PLAYER1',
    THING_IMP: 'IMP',
    THING_ZOMBIEMAN: 'ZOMBIEMAN',
    THING_SHOTGUNGUY: 'SHOTGUNGUY',
    THING_STIMPACK: 'STIMPACK',
    THING_MEDIKIT: 'MEDIKIT',
    THING_HEALTH_BONUS: 'HEALTH_BONUS',
    THING_ARMOR_BONUS: 'ARMOR_BONUS',
    THING_GREEN_ARMOR: 'GREEN_ARMOR',
    THING_BLUE_ARMOR: 'BLUE_ARMOR',
    THING_CLIP: 'CLIP',
    THING_SHELLS: 'SHELLS',
    THING_SHOTGUN: 'SHOTGUN',
}

# Linedef specials
SPECIAL_DR_DOOR = 1
SPECIAL_EXIT_NORMAL = 11


@dataclass(frozen=True)
class Vertex:
    x: int
    y: int


@dataclass(frozen=True)
class Linedef:
    index: int
    v1: int
    v2: int
    flags: int
    special: int
    tag: int
    side_front: int
    side_back: int

    @property
    def is_twosided(self) -> bool:
        return self.side_back != 0xFFFF

    @property
    def is_blocking(self) -> bool:
        return bool(self.flags & ML_BLOCKING) or not self.is_twosided


@dataclass(frozen=True)
class Sidedef:
    index: int
    x_offset: int
    y_offset: int
    upper: str
    lower: str
    middle: str
    sector: int


@dataclass(frozen=True)
class Sector:
    index: int
    floor_height: int
    ceiling_height: int
    floor_tex: str
    ceiling_tex: str
    light: int
    special: int
    tag: int


@dataclass(frozen=True)
class Thing:
    index: int
    x: int
    y: int
    angle: int
    type_id: int
    options: int

    @property
    def name(self) -> str:
        return THING_NAMES.get(self.type_id, f'TYPE_{self.type_id}')


@dataclass(frozen=True)
class SSector:
    index: int
    num_segs: int
    first_seg: int


@dataclass(frozen=True)
class Node:
    index: int
    x: int
    y: int
    dx: int
    dy: int
    bbox_right: tuple[int, int, int, int]
    bbox_left: tuple[int, int, int, int]
    child_right: int
    child_left: int


@dataclass(frozen=True)
class Seg:
    index: int
    v1: int
    v2: int
    angle: int
    linedef: int
    side: int
    offset: int


@dataclass(frozen=True)
class DoorInfo:
    id: str
    sector: int
    lines: tuple[int, ...]
    center: tuple[float, float]
    adj_sectors: tuple[int, ...]
    label: str


def _decode_name(raw: bytes) -> str:
    return raw.split(b'\x00', 1)[0].decode('ascii', errors='replace')


def _seg_cross_z(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _segments_intersect(
    ax: float, ay: float, bx: float, by: float,
    cx: float, cy: float, dx: float, dy: float,
    eps: float = 1e-6,
) -> bool:
    """Return True if closed segments AB and CD intersect (strict or touching)."""
    if max(ax, bx) < min(cx, dx) - eps or max(cx, dx) < min(ax, bx) - eps:
        return False
    if max(ay, by) < min(cy, dy) - eps or max(cy, dy) < min(ay, by) - eps:
        return False
    d1 = _seg_cross_z(cx, cy, dx, dy, ax, ay)
    d2 = _seg_cross_z(cx, cy, dx, dy, bx, by)
    d3 = _seg_cross_z(ax, ay, bx, by, cx, cy)
    d4 = _seg_cross_z(ax, ay, bx, by, dx, dy)
    if ((d1 > eps and d2 < -eps) or (d1 < -eps and d2 > eps)) and (
        (d3 > eps and d4 < -eps) or (d3 < -eps and d4 > eps)
    ):
        return True
    # Collinear / endpoint touching
    if abs(d1) <= eps and min(cx, dx) - eps <= ax <= max(cx, dx) + eps and min(cy, dy) - eps <= ay <= max(cy, dy) + eps:
        return True
    if abs(d2) <= eps and min(cx, dx) - eps <= bx <= max(cx, dx) + eps and min(cy, dy) - eps <= by <= max(cy, dy) + eps:
        return True
    if abs(d3) <= eps and min(ax, bx) - eps <= cx <= max(ax, bx) + eps and min(ay, by) - eps <= cy <= max(ay, by) + eps:
        return True
    if abs(d4) <= eps and min(ax, bx) - eps <= dx <= max(ax, bx) + eps and min(ay, by) - eps <= dy <= max(ay, by) + eps:
        return True
    return False


def _point_to_seg_dist(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    dx, dy = bx - ax, by - ay
    len_sq = dx * dx + dy * dy
    if len_sq == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / len_sq))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


class E1M1Map:
    """Loaded E1M1 map data and geometry queries."""

    def __init__(self, wad_path: Path = DEFAULT_WAD_PATH, verify_sha256: bool = True):
        wad_path = Path(wad_path)
        data = wad_path.read_bytes()
        self.sha256 = hashlib.sha256(data).hexdigest()
        if verify_sha256 and self.sha256 != EXPECTED_WAD_SHA256:
            raise ValueError(
                f'DOOM1.WAD SHA-256 mismatch: got {self.sha256}, expected {EXPECTED_WAD_SHA256}'
            )

        ident, num_lumps, dir_off = struct.unpack_from('<4sii', data, 0)
        if ident not in (b'IWAD', b'PWAD'):
            raise ValueError(f'Not a WAD file: {ident!r}')

        lumps: dict[str, bytes] = {}
        in_e1m1 = False
        for i in range(num_lumps):
            off, size, raw_name = struct.unpack_from('<ii8s', data, dir_off + i * 16)
            name = _decode_name(raw_name)
            if name == 'E1M1':
                in_e1m1 = True
                continue
            if in_e1m1:
                if name.startswith('E1M') and len(name) == 4:
                    break
                lumps[name] = data[off:off + size]

        required = ('THINGS', 'LINEDEFS', 'SIDEDEFS', 'VERTEXES', 'SEGS', 'SSECTORS', 'NODES', 'SECTORS')
        missing = [r for r in required if r not in lumps]
        if missing:
            raise ValueError(f'Missing E1M1 lumps: {missing}')

        self.vertexes: list[Vertex] = [
            Vertex(*struct.unpack_from('<hh', lumps['VERTEXES'], i))
            for i in range(0, len(lumps['VERTEXES']), 4)
        ]
        self.linedefs: list[Linedef] = [
            Linedef(i // 14, *struct.unpack_from('<HHHHHHH', lumps['LINEDEFS'], i))
            for i in range(0, len(lumps['LINEDEFS']), 14)
        ]
        self.sidedefs: list[Sidedef] = []
        for i in range(0, len(lumps['SIDEDEFS']), 30):
            xo, yo, up, lo, mid, sec = struct.unpack_from('<hh8s8s8sH', lumps['SIDEDEFS'], i)
            self.sidedefs.append(
                Sidedef(i // 30, xo, yo, _decode_name(up), _decode_name(lo), _decode_name(mid), sec)
            )
        self.sectors: list[Sector] = []
        for i in range(0, len(lumps['SECTORS']), 26):
            fl, cl, ft, ct, lt, sp, tag = struct.unpack_from('<hh8s8shhh', lumps['SECTORS'], i)
            self.sectors.append(
                Sector(i // 26, fl, cl, _decode_name(ft), _decode_name(ct), lt, sp, tag)
            )
        self.things: list[Thing] = [
            Thing(i // 10, *struct.unpack_from('<hhhhh', lumps['THINGS'], i))
            for i in range(0, len(lumps['THINGS']), 10)
        ]
        self.ssectors: list[SSector] = [
            SSector(i // 4, *struct.unpack_from('<HH', lumps['SSECTORS'], i))
            for i in range(0, len(lumps['SSECTORS']), 4)
        ]
        self.nodes: list[Node] = []
        for i in range(0, len(lumps['NODES']), 28):
            vals = struct.unpack_from('<hhhhhhhhhhhhHH', lumps['NODES'], i)
            self.nodes.append(
                Node(
                    i // 28, vals[0], vals[1], vals[2], vals[3],
                    vals[4:8], vals[8:12], vals[12], vals[13],
                )
            )
        self.segs: list[Seg] = [
            Seg(i // 12, *struct.unpack_from('<HHhHHh', lumps['SEGS'], i))
            for i in range(0, len(lumps['SEGS']), 12)
        ]

        # Precompute door sectors (special == 1)
        self._door_lines_by_sector: dict[int, list[Linedef]] = {}
        for ld in self.linedefs:
            if ld.special == SPECIAL_DR_DOOR and ld.is_twosided:
                sec = self.sidedefs[ld.side_back].sector
                self._door_lines_by_sector.setdefault(sec, []).append(ld)
        self.all_door_sectors: frozenset[int] = frozenset(self._door_lines_by_sector)

    def linedef_sectors(self, ld: Linedef) -> tuple[int, int | None]:
        s_front = self.sidedefs[ld.side_front].sector
        s_back = self.sidedefs[ld.side_back].sector if ld.is_twosided else None
        return s_front, s_back

    def linedef_coords(self, ld: Linedef) -> tuple[int, int, int, int]:
        v1 = self.vertexes[ld.v1]
        v2 = self.vertexes[ld.v2]
        return v1.x, v1.y, v2.x, v2.y

    def point_to_subsector(self, x: float, y: float) -> SSector:
        node_idx = len(self.nodes) - 1
        while not (node_idx & 0x8000):
            n = self.nodes[node_idx]
            det = (x - n.x) * n.dy - (y - n.y) * n.dx
            node_idx = n.child_left if det < 0 else n.child_right
        return self.ssectors[node_idx & 0x7FFF]

    def point_to_sector(self, x: float, y: float) -> int:
        ss = self.point_to_subsector(x, y)
        seg = self.segs[ss.first_seg]
        ld = self.linedefs[seg.linedef]
        sd_idx = ld.side_back if seg.side else ld.side_front
        return self.sidedefs[sd_idx].sector

    def is_point_inside_sector(self, x: float, y: float) -> bool:
        """True if (x, y) lies inside a real E1M1 sector (not outside in void)."""
        ss = self.point_to_subsector(x, y)
        # In DOOM, seg direction runs v1 -> v2 with the subsector interior on the RIGHT.
        # Any point outside the map will lie on the LEFT of some bounding seg.
        for i in range(ss.first_seg, ss.first_seg + ss.num_segs):
            seg = self.segs[i]
            v1 = self.vertexes[seg.v1]
            v2 = self.vertexes[seg.v2]
            cross = _seg_cross_z(v1.x, v1.y, v2.x, v2.y, x, y)
            if cross > 0:
                return False
        return True

    def dist_to_nearest_wall(self, x: float, y: float, ignore_door_sectors: frozenset[int] = frozenset()) -> float:
        best = float('inf')
        for ld in self.linedefs:
            s1, s2 = self.linedef_sectors(ld)
            is_solid = ld.is_blocking
            if not is_solid and s2 is not None:
                if s1 in self.all_door_sectors or s2 in self.all_door_sectors:
                    if not (s1 in ignore_door_sectors or s2 in ignore_door_sectors):
                        is_solid = True
                else:
                    sec1, sec2 = self.sectors[s1], self.sectors[s2]
                    if min(sec1.ceiling_height, sec2.ceiling_height) - max(sec1.floor_height, sec2.floor_height) < 56:
                        is_solid = True
            if is_solid:
                ax, ay, bx, by = self.linedef_coords(ld)
                d = _point_to_seg_dist(x, y, ax, ay, bx, by)
                if d < best:
                    best = d
        return best

    def crossed_linedefs(self, x1: float, y1: float, x2: float, y2: float) -> list[Linedef]:
        hits = []
        for ld in self.linedefs:
            ax, ay, bx, by = self.linedef_coords(ld)
            if _segments_intersect(x1, y1, x2, y2, ax, ay, bx, by):
                hits.append(ld)
        return hits

    def segment_walkable(
        self,
        x1: float, y1: float, x2: float, y2: float,
        open_door_sectors: frozenset[int] = frozenset(),
        max_step: int = 24,
        min_gap: int = 56,
    ) -> tuple[bool, int | None]:
        """Check whether a player can walk directly from (x1,y1) to (x2,y2).

        Returns (True, door_sector_or_None) if walkable, else (False, blocking_door_or_None).
        """
        door_crossed: int | None = None
        for ld in self.crossed_linedefs(x1, y1, x2, y2):
            if ld.is_blocking:
                return False, None
            s1, s2 = self.linedef_sectors(ld)
            if s2 is None:
                return False, None
            for sc in (s1, s2):
                if sc in self.all_door_sectors:
                    door_crossed = sc
                    if sc not in open_door_sectors:
                        return False, sc
            # Normal height/gap check (doors are allowed when open)
            if not (s1 in open_door_sectors or s2 in open_door_sectors):
                sec1, sec2 = self.sectors[s1], self.sectors[s2]
                if abs(sec1.floor_height - sec2.floor_height) > max_step:
                    return False, None
                gap = min(sec1.ceiling_height, sec2.ceiling_height) - max(sec1.floor_height, sec2.floor_height)
                if gap < min_gap:
                    return False, None
        return True, door_crossed

    def segment_line_of_sight(
        self,
        x1: float, y1: float, x2: float, y2: float,
        open_door_sectors: frozenset[int] = frozenset(),
    ) -> bool:
        """True if (x1,y1) and (x2,y2) have unobstructed LOS (respecting closed doors)."""
        for ld in self.crossed_linedefs(x1, y1, x2, y2):
            if not ld.is_twosided:
                return False
            s1, s2 = self.linedef_sectors(ld)
            if s2 is None:
                return False
            if s1 in self.all_door_sectors and s1 not in open_door_sectors:
                return False
            if s2 in self.all_door_sectors and s2 not in open_door_sectors:
                return False
            if not (s1 in open_door_sectors or s2 in open_door_sectors):
                sec1, sec2 = self.sectors[s1], self.sectors[s2]
                gap = min(sec1.ceiling_height, sec2.ceiling_height) - max(sec1.floor_height, sec2.floor_height)
                if gap <= 0:
                    return False
        return True

    def player_spawn(self) -> Thing:
        for t in self.things:
            if t.type_id == THING_PLAYER1:
                return t
        raise ValueError('No Player 1 spawn found in E1M1')

    def exit_switch(self) -> Linedef:
        for ld in self.linedefs:
            if ld.special == SPECIAL_EXIT_NORMAL:
                return ld
        raise ValueError('No normal exit switch (special 11) found in E1M1')

    def progression_doors(self) -> list[DoorInfo]:
        """Return the 3 main E1M1 progression doors from Hangar to Exit room."""
        specs = [
            ('d1', 4, 'Hangar-to-Computer Door'),
            ('d2', 76, 'Zigzag-to-DarkRoom Door'),
            ('d3', 81, 'DarkRoom-to-Exit Door'),
        ]
        result = []
        for did, sec, label in specs:
            lds = self._door_lines_by_sector[sec]
            xs, ys = [], []
            adj = set()
            for ld in lds:
                ax, ay, bx, by = self.linedef_coords(ld)
                xs.extend((ax, bx))
                ys.extend((ay, by))
                s1, s2 = self.linedef_sectors(ld)
                for s in (s1, s2):
                    if s is not None and s != sec:
                        adj.add(s)
            cx = sum(xs) / len(xs)
            cy = sum(ys) / len(ys)
            result.append(DoorInfo(
                id=did,
                sector=sec,
                lines=tuple(ld.index for ld in lds),
                center=(cx, cy),
                adj_sectors=tuple(sorted(adj)),
                label=label,
            ))
        return result

    def route_enemies(self) -> list[Thing]:
        """Real E1M1 enemies placed along the Hangar -> Exit progression route."""
        by_idx = {t.index: t for t in self.things}
        # 87: Zombieman in Computer room behind Door 1 (opts=15, all skills)
        # 10: Zombieman in Zigzag room north end (opts=15, all skills)
        # 16: Imp in Dark room guarding Door 3 (opts=15, all skills)
        # 63: Imp in Exit room guarding exit switch (opts=12, UV/MP)
        # 112: Shotgun Guy on Dark room elevated platform (opts=12, UV/MP)
        return [by_idx[87], by_idx[10], by_idx[16], by_idx[63], by_idx[112]]

    def route_pickups(self) -> list[Thing]:
        """Real E1M1 pickups along the Hangar -> Exit progression route."""
        by_idx = {t.index: t for t in self.things}
        # 31: Health Bonus near spawn in Hangar (opts=7, all skills)
        # 20: Ammo Clip in Dark room (opts=15) — wait, let's also check Hangar/Zigzag ammo!
        # 42: Shells in Zigzag room (opts=7)
        # 19: Medikit in Dark room (opts=15)
        return [by_idx[31], by_idx[42], by_idx[19]]
