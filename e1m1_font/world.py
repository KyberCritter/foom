# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
# Note: Navigation graph, doors, exit switch, enemies, and pickups are derived
# from DOOM1.WAD (id Software shareware WAD) via wad.py.
"""E1M1 coupled 15-lane finite-state simulation and WAD-verified nav graph.

Slot order per tick (single left-to-right TickStep ChainContextSubst lookup):
  0. Cell     - walkable E1M1 node (c00..cNN) plus c_win
  1. Heading  - 8 directions (h0..h7, 45 deg CCW, h0=E/0 deg, h2=N/90 deg)
  2. Door1    - E1M1 sector 4  (lines 151/152: Hangar -> Computer room)
  3. Door2    - E1M1 sector 76 (lines 340/341: Zigzag -> Dark room)
  4. Door3    - E1M1 sector 81 (lines 324/325: Dark room -> Exit room)
  5. Pickups  - 3-bit mask of real E1M1 pickups + just-collected flag
  6. Weapon   - pistol ready/fire/cool + ammo 0..15 (refilled by pickup 1)
  7. E1       - Zombieman thing #87 (2272, -2432), Computer room (2 HP, 1 dmg)
  8. E2       - Zombieman thing #10 (2912, -2816), Zigzag room   (2 HP, 1 dmg)
  9. E3       - Imp       thing #16 (3008, -4416), Dark room     (3 HP, 2 dmg)
 10. E4       - Imp       thing #63 (3008, -4816), Exit room     (3 HP, 2 dmg)
 11. E5       - Shotgun Guy thing #112 (3072, -4256), Dark room platform (2 HP, 2 dmg)
 12. HP       - player health 0..12 (MAX_HP=12, start 10; 0 = DEAD)
 13. TimeFrac - elapsed input-tick counter, fraction of a second 0..34 (35 tics = 1 s)
 14. TimeSec  - elapsed seconds 0..292 (formatted M:SS on the results screen)

Timer accounting: each command input is one 35 Hz DOOM tic. The timer starts at
TimeFrac=1 so that the winning input (which freezes the timer when Cell_t becomes
c_win) is still counted: after N inputs including the winning one, elapsed seconds
= (N // TICRATE), or N / 35 displayed as floor seconds.

Ordering guarantees same-tick coupling:
  - Cell/Heading update before Doors, Pickups, Weapon, Enemies, HP.
  - Doors update before Enemies (closed door blocks LOS and shots same tick).
  - Pickups update before Weapon and HP (ammo/heal apply same tick).
  - Weapon updates before Enemies (pistol hits apply same tick).
  - Enemies update before HP (enemy attacks deal damage same tick).
  - Cell updates before TimeFrac/TimeSec (win freezes the timer same tick).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math

try:
    from . import wad
except ImportError:
    import wad

COMMANDS = ('w', 's', 'a', 'd', 'q', 'e', 'u', 'f', '.')
NUM_HEADINGS = 8
HEADING_NAMES = ('E', 'NE', 'N', 'NW', 'W', 'SW', 'S', 'SE')
HEADING_STATES = tuple(f'h{i}' for i in range(NUM_HEADINGS))
START_HEADING = 2  # North (90 deg), matches E1M1 player 1 spawn angle

DOOR_IDS = ('d1', 'd2', 'd3')
DOOR_OPEN_TICKS = 10

MAX_AMMO = 15
START_AMMO = 12
AMMO_PICKUP_AMOUNT = 8

MAX_HP = 12
START_HP = 10

TICRATE = 35  # DOOM tics per second
# CoreText shapes at most 10,240 input characters (^ + 10,239 commands).
MAX_INPUT_TICKS = 10239
MAX_TIME_SECONDS = MAX_INPUT_TICKS // TICRATE  # 292 = 4:52

ENEMY_CDS = ('idle', 'wake', 'ch1', 'ch2', 'wind', 'atk', 'rec')
NEXT_CD = {
    'idle': 'idle',
    'wake': 'ch1',
    'ch1': 'ch2',
    'ch2': 'wind',
    'wind': 'atk',
    'atk': 'rec',
    'rec': 'ch1',
    'pain': 'wind',
}
ENEMY_SIGHT_RANGE = 900.0
MELEERANGE = 64.0


@dataclass(frozen=True)
class CellDef:
    id: str
    index: int
    x: int
    y: int
    sector: int
    area: str


@dataclass(frozen=True)
class EnemyDef:
    id: str
    thing_index: int
    name: str
    x: int
    y: int
    max_hp: int
    damage: int
    options: int
    area: str
    spawn_heading: int
    ambush: bool


@dataclass(frozen=True)
class PickupDef:
    bit: int
    id: str
    thing_index: int
    name: str
    x: int
    y: int
    cell_id: str
    heal: int
    ammo: int
    options: int


def _door_states(did: str) -> tuple[str, ...]:
    return (
        (f'{did}_closed', f'{did}_o1')
        + tuple(f'{did}_open_{i}' for i in range(DOOR_OPEN_TICKS))
        + (f'{did}_c1',)
    )


def _angle_to_heading(dx: float, dy: float) -> int:
    ang = math.degrees(math.atan2(dy, dx)) % 360.0
    return int((ang + 22.5) // 45.0) % 8


def _heading_diff(a: int, b: int) -> int:
    d = abs(a - b) % 8
    return min(d, 8 - d)


def _enemy_states(edef: EnemyDef) -> tuple[str, ...]:
    states = [f'{edef.id}_dead']
    for ehp in range(1, edef.max_hp + 1):
        for cd in ENEMY_CDS:
            states.append(f'{edef.id}_{ehp}_{cd}')
        if ehp < edef.max_hp:
            # Pain stagger state reached when hit from ehp+1 -> ehp
            states.append(f'{edef.id}_{ehp}_pain')
    return tuple(states)


# Hand-curated, WAD-verified E1M1 navigation waypoints anchored directly to
# real DOOM1.WAD spawn, door centers, rooms, pickups, enemies, and exit switch.
# Every single coordinate is verified inside a real E1M1 floor sector by wad.py.
_WAYPOINTS: list[tuple[int, int, str]] = [
    # Hangar (around spawn 1056, -3616)
    (1056, -3616, 'hangar'),  # spawn
    (1056, -3488, 'hangar'),
    (1056, -3360, 'hangar'),
    (1056, -3232, 'hangar'),
    (1056, -3104, 'hangar'),
    (1056, -2976, 'hangar'),
    # Hangar east wing (near Health Bonus #31 at 1312, -3520)
    (1184, -3488, 'hangar'),
    (1312, -3520, 'hangar'),  # exact Health Bonus #31
    (1312, -3360, 'hangar'),
    (1184, -3232, 'hangar'),
    (1184, -2976, 'hangar'),
    # Hangar west wing (near Health Bonus #32 at 736, -3520)
    (928, -3488, 'hangar'),
    (800, -3488, 'hangar'),
    (800, -3360, 'hangar'),
    (800, -3232, 'hangar'),
    (928, -3232, 'hangar'),
    (928, -2976, 'hangar'),
    # Hangar north lobby -> Door 1 (sec 4, center 1544, -2496)
    (1312, -2848, 'hangar'),
    (1312, -2720, 'hangar'),
    (1312, -2592, 'hangar'),
    (1440, -2496, 'hangar'),  # Door 1 West side
    # Computer room (past Door 1, Zombieman #87 at 2272, -2432)
    (1616, -2496, 'computer'),  # Door 1 East side
    (1744, -2496, 'computer'),
    (1872, -2496, 'computer'),
    (2000, -2496, 'computer'),
    (2128, -2496, 'computer'),
    (2256, -2496, 'computer'),
    (2128, -2624, 'computer'),
    (2256, -2624, 'computer'),
    (2384, -2496, 'computer'),
    (1872, -2368, 'computer'),
    (2000, -2368, 'computer'),
    (2128, -2368, 'computer'),
    (2384, -2624, 'computer'),
    # Passage Computer -> Zigzag (sectors 54, 53, 71)
    (2496, -2624, 'zigzag'),
    (2624, -2656, 'zigzag'),
    (2752, -2656, 'zigzag'),
    (2880, -2656, 'zigzag'),
    (2880, -2784, 'zigzag'),  # near Zombieman #10 (2912, -2816)
    # Zigzag nukage room -> Door 2 (sec 76, center 3008, -4024)
    (2944, -2912, 'zigzag'),
    (2880, -3040, 'zigzag'),
    (3008, -3040, 'zigzag'),
    (2880, -3168, 'zigzag'),
    (3008, -3168, 'zigzag'),
    (2880, -3296, 'zigzag'),
    (3008, -3296, 'zigzag'),
    (2880, -3424, 'zigzag'),
    (3008, -3424, 'zigzag'),
    (2880, -3552, 'zigzag'),
    (3008, -3552, 'zigzag'),
    (3008, -3680, 'zigzag'),
    (3008, -3808, 'zigzag'),
    (3008, -3936, 'zigzag'),  # Door 2 North side + Shells #43 (3008, -3968)
    # Dark room (past Door 2, Imp #16 at 3008, -4416, Medikit #19 at 2880, -4416)
    (3008, -4112, 'dark'),  # Door 2 South side
    (3008, -4240, 'dark'),
    (3008, -4368, 'dark'),
    (2880, -4416, 'dark'),  # exact Medikit #19
    (3008, -4480, 'dark'),
    (3136, -4416, 'dark'),
    (3008, -4576, 'dark'),  # Door 3 North side
    # Exit room (past Door 3, Imp #63 at 3008, -4816, Exit line 330 at 2912,-4768)
    (3008, -4720, 'exit'),  # Door 3 South side
    (3008, -4768, 'exit'),  # Exit switch front (face W + u)
    (3072, -4768, 'exit'),  # Stimpack #64 spot
    # Additional Hangar courtyard & wing waypoints (appended to keep c00..c62 IDs stable)
    (944, -3344, 'hangar'),   # c63: inner SW courtyard corner (clear of pillar)
    (1168, -3344, 'hangar'),  # c64: inner SE courtyard corner (clear of pillar)
    (944, -3120, 'hangar'),   # c65: inner NW courtyard corner (clear of pillar)
    (1168, -3120, 'hangar'),  # c66: inner NE courtyard corner (clear of pillar)
    (1312, -3232, 'hangar'),  # c67: east wing mid
    (1312, -3104, 'hangar'),  # c68: east wing north-mid
    (1312, -2976, 'hangar'),  # c69: east wing north (directly south of c17 lobby)
    (800, -3104, 'hangar'),   # c70: west wing north-mid
    (800, -2976, 'hangar'),   # c71: west wing north
    (928, -3600, 'hangar'),   # c72: south-west of spawn
    (1184, -3600, 'hangar'),  # c73: south-east of spawn
    # Computer room loop around the central raised platform (E1 / sectors 8,51,52)
    (2000, -2192, 'computer'),  # c74: north corridor west (north of c31)
    (2128, -2192, 'computer'),  # c75: north corridor
    (2256, -2192, 'computer'),  # c76: north corridor
    (2384, -2192, 'computer'),  # c77: north-east corner
    (2384, -2320, 'computer'),  # c78: east corridor north
    (2384, -2448, 'computer'),  # c79: east corridor (north of c29)
    (2000, -2624, 'computer'),  # c80: south corridor west (south of c24)
    # Cardinal-only connectors on the main route (appended to keep c00..c80 IDs stable)
    (2944, -2784, 'zigzag'),  # c81: funnel east step (E from c38)
    (3008, -2912, 'zigzag'),  # c82: funnel east step (E from c39, S to c41)
    (2624, -2624, 'zigzag'),  # c83: align c34 -> c83 (E) -> c35 (S)
    (3008, -4416, 'dark'),    # c84: align c55 -> c84 (S) -> c56 (W)
    (2880, -4480, 'dark'),    # c85: align c56 -> c85 (S) -> c57 (E)
    (1184, -3520, 'hangar'),  # c86: align c06 -> c86 (S) -> c07 (E)
    (1312, -2528, 'hangar'),  # c87: align c19 -> c87 (N) -> c88 (E)
    (1440, -2528, 'hangar'),  # c88: align c88 (N) -> c20
]


def _nudge_off_linedefs(
    wad_map: wad.E1M1Map,
    x: int,
    y: int,
    min_dist: float = 4.0,
) -> tuple[int, int]:
    """Nudge (x, y) off any nearby linedef while keeping valid floor sector & gap >= 56."""
    def min_ld_dist(px: float, py: float) -> float:
        return min(
            wad._point_to_seg_dist(px, py, *wad_map.linedef_coords(ld))
            for ld in wad_map.linedefs
        )

    if min_ld_dist(x, y) >= min_dist:
        return x, y
    for r in range(1, 25):
        best: tuple[int, int, int] | None = None
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                if max(abs(dx), abs(dy)) != r:
                    continue
                nx, ny = x + dx, y + dy
                if not wad_map.is_point_inside_sector(nx, ny):
                    continue
                sec = wad_map.sectors[wad_map.point_to_sector(nx, ny)]
                if sec.ceiling_height - sec.floor_height < 56:
                    continue
                if min_ld_dist(nx, ny) >= min_dist:
                    d2 = dx * dx + dy * dy
                    if best is None or d2 < best[0]:
                        best = (d2, nx, ny)
        if best is not None:
            return best[1], best[2]
    raise ValueError(f'Could not nudge waypoint ({x}, {y}) >= {min_dist} units from linedefs')


class E1M1World:
    """Complete E1M1 coupled simulation world derived from DOOM1.WAD."""

    def __init__(self, wad_map: wad.E1M1Map | None = None):
        self.wad = wad_map if wad_map is not None else wad.E1M1Map()
        self.spawn_thing = self.wad.player_spawn()
        self.exit_line = self.wad.exit_switch()
        self.doors = self.wad.progression_doors()
        self.door_by_id = {d.id: d for d in self.doors}
        self.door_by_sector = {d.sector: d.id for d in self.doors}
        all_door_sectors = frozenset(d.sector for d in self.doors)

        # Build & verify cells (nudging any waypoint within 4 units of a linedef)
        self.cells: list[CellDef] = []
        self._coord_to_cell: dict[tuple[int, int], str] = {}
        for idx, (raw_x, raw_y, area) in enumerate(_WAYPOINTS):
            if not self.wad.is_point_inside_sector(raw_x, raw_y):
                raise ValueError(f'Waypoint {(raw_x, raw_y)} ({area}) is outside E1M1 sector geometry')
            x, y = _nudge_off_linedefs(self.wad, raw_x, raw_y, min_dist=4.0)
            sec_id = self.wad.point_to_sector(x, y)
            sec = self.wad.sectors[sec_id]
            if sec.ceiling_height - sec.floor_height < 56:
                raise ValueError(f'Waypoint {(x, y)} has ceiling gap < 56 in sector {sec_id}')
            cid = f'c{idx:02d}'
            self.cells.append(CellDef(cid, idx, x, y, sec_id, area))
            self._coord_to_cell[(x, y)] = cid
            self._coord_to_cell[(raw_x, raw_y)] = cid

        self.cell_by_id = {c.id: c for c in self.cells}
        self.cell_states = tuple(c.id for c in self.cells) + ('c_win',)
        self.spawn_cell = self._coord_to_cell[(self.spawn_thing.x, self.spawn_thing.y)]
        self.exit_cell = self._coord_to_cell[(3008, -4768)]
        self.exit_facing = 4  # West, facing linedef 330 (2912, -4800)->(2912, -4736)

        # Verify exit switch is directly West of exit_cell and unobstructed
        ex_x1, ex_y1, ex_x2, ex_y2 = self.wad.linedef_coords(self.exit_line)
        ex_cx, ex_cy = (ex_x1 + ex_x2) / 2.0, (ex_y1 + ex_y2) / 2.0
        ec = self.cell_by_id[self.exit_cell]
        assert _angle_to_heading(ex_cx - ec.x, ex_cy - ec.y) == self.exit_facing

        # Build verified bidirectional navigation edges.
        # Only connect nearby cells within max_dist whose direct segment is walkable
        # (with progression doors open). If an edge crosses a door, record door_id.
        self.edges: dict[tuple[str, int], tuple[str, str | None]] = {}
        self.door_cells: dict[str, dict[str, int]] = {d.id: {} for d in self.doors}
        # Connect pairs <= 190 map units; keep the closest neighbor per (cell, heading)
        best_edge: dict[tuple[str, int], tuple[float, str, str | None]] = {}
        for a in self.cells:
            for b in self.cells:
                if a.id == b.id:
                    continue
                dist = math.hypot(b.x - a.x, b.y - a.y)
                if dist > 195.0:
                    continue
                # Require exact doorway pair to avoid corner-cutting through walls
                ok_closed, blk_sec = self.wad.segment_walkable(
                    a.x, a.y, b.x, b.y, open_door_sectors=frozenset()
                )
                door_id: str | None = None
                if not ok_closed:
                    if blk_sec is not None and blk_sec in self.door_by_sector:
                        ok_open, cross_sec = self.wad.segment_walkable(
                            a.x, a.y, b.x, b.y, open_door_sectors=all_door_sectors
                        )
                        if not ok_open or cross_sec != blk_sec:
                            continue
                        door_id = self.door_by_sector[blk_sec]
                    else:
                        continue
                # Keep angle tight to octant center (<= 12 deg) so facing matches travel
                # and no off-angle/diagonal-only shortcuts exist between aligned cells.
                h = _angle_to_heading(b.x - a.x, b.y - a.y)
                ang_deg = math.degrees(math.atan2(b.y - a.y, b.x - a.x)) % 360.0
                target_deg = h * 45.0
                adiff = abs(((ang_deg - target_deg + 180.0) % 360.0) - 180.0)
                if adiff > 12.0:
                    continue
                # Prevent tiny non-door skip edges that jump over an intermediate door-side cell
                key = (a.id, h)
                if key not in best_edge or dist < best_edge[key][0]:
                    best_edge[key] = (dist, b.id, door_id)

        # Symmetrize so every edge u --h--> v has matching v --(h+4)%8--> u
        for (aid, h), (_, bid, door_id) in best_edge.items():
            opp = (h + 4) % 8
            if (bid, opp) in best_edge and best_edge[(bid, opp)][1] == aid:
                self.edges[(aid, h)] = (bid, door_id)
                if door_id is not None:
                    self.door_cells[door_id][aid] = h

        # Verify graph connectivity from spawn to exit (with doors open)
        q = deque([self.spawn_cell])
        visited = {self.spawn_cell}
        while q:
            u = q.popleft()
            for h in range(8):
                nxt = self.edges.get((u, h))
                if nxt is not None and nxt[0] not in visited:
                    visited.add(nxt[0])
                    q.append(nxt[0])
        unreachable = [c.id for c in self.cells if c.id not in visited]
        if unreachable:
            raise ValueError(f'Unreachable E1M1 cells from spawn: {unreachable}')
        for did in DOOR_IDS:
            if len(self.door_cells[did]) != 2:
                raise ValueError(f'Door {did} expected 2 flanking cells, got {self.door_cells[did]}')

        # Verify real E1M1 progression door edges actually require their doors open
        self._verify_doors_gate_path()

        # Real E1M1 pickups along the route (3-bit bitmask)
        things_by_idx = {t.index: t for t in self.wad.things}
        pk_specs = [
            (0, 'pk0', 31, self._coord_to_cell[(1312, -3520)], 2, 0),   # Health Bonus in Hangar
            (1, 'pk1', 43, self._coord_to_cell[(3008, -3936)], 0, AMMO_PICKUP_AMOUNT),  # Shells before Door 2
            (2, 'pk2', 19, self._coord_to_cell[(2880, -4416)], 4, 0),   # Medikit in Dark room
        ]
        self.pickups: list[PickupDef] = []
        for bit, pid, tidx, cid, heal, ammo in pk_specs:
            t = things_by_idx[tidx]
            self.pickups.append(PickupDef(bit, pid, tidx, t.name, t.x, t.y, cid, heal, ammo, t.options))
        self.pickup_by_cell = {p.cell_id: p for p in self.pickups}

        # Real E1M1 enemies along the route
        e_specs = [
            ('e1', 87, 2, 1, 'computer'),  # Zombieman right behind Door 1
            ('e2', 10, 2, 1, 'zigzag'),    # Zombieman north end of Zigzag room
            ('e3', 16, 3, 2, 'dark'),      # Imp in Dark room
            ('e4', 63, 3, 2, 'exit'),      # Imp in Exit room (opts=12, UV/MP)
            ('e5', 112, 2, 2, 'dark'),     # Shotgun Guy on Dark room raised platform
        ]
        self.enemies: list[EnemyDef] = []
        for eid, tidx, mhp, dmg, area in e_specs:
            t = things_by_idx[tidx]
            self.enemies.append(EnemyDef(
                eid, tidx, t.name, t.x, t.y, mhp, dmg, t.options, area,
                (t.angle // 45) % 8, bool(t.options & 8),
            ))
        self.enemy_by_id = {e.id: e for e in self.enemies}

        # Compute exact WAD-verified LOS table for each enemy:
        # enemy_los[eid][cell_id] = None | 'always' | 'd1' | 'd2' | 'd3'
        # enemy_aim[eid][cell_id] = frozenset of headings that aim at this enemy
        #                           (ties broken by nearest enemy so 1 bullet hits <= 1 enemy)
        self.enemy_los: dict[str, dict[str, str | None]] = {e.id: {} for e in self.enemies}
        self.enemy_front_los: dict[str, dict[str, str | None]] = {e.id: {} for e in self.enemies}
        self.enemy_aim_headings: dict[str, dict[str, frozenset[int]]] = {e.id: {} for e in self.enemies}

        for c in self.cells:
            candidates = []
            for e in self.enemies:
                dist = math.hypot(e.x - c.x, e.y - c.y)
                if dist > ENEMY_SIGHT_RANGE:
                    self.enemy_los[e.id][c.id] = None
                    continue
                if self.wad.segment_line_of_sight(c.x, c.y, e.x, e.y, open_door_sectors=frozenset()):
                    self.enemy_los[e.id][c.id] = 'always'
                elif self.wad.segment_line_of_sight(c.x, c.y, e.x, e.y, open_door_sectors=all_door_sectors):
                    gate = None
                    for d in self.doors:
                        if self.wad.segment_line_of_sight(
                            c.x, c.y, e.x, e.y, open_door_sectors=frozenset((d.sector,))
                        ):
                            gate = d.id
                            break
                    self.enemy_los[e.id][c.id] = gate
                else:
                    self.enemy_los[e.id][c.id] = None
                if self.enemy_los[e.id][c.id] is not None:
                    bearing = _angle_to_heading(e.x - c.x, e.y - c.y)
                    candidates.append((dist, e.id, bearing))
            # Assign each heading on cell c to the closest visible enemy aimed within 0 octants
            # (closest-first prevents a single bullet from piercing two enemies).
            by_h: dict[int, str] = {}
            for dist, eid, bearing in sorted(candidates):
                if bearing not in by_h:
                    by_h[bearing] = eid
            for e in self.enemies:
                hs = frozenset(h for h, owner in by_h.items() if owner == e.id)
                if hs:
                    self.enemy_aim_headings[e.id][c.id] = hs

        # Front-arc LOS per enemy (P_LookForPlayers(actor, false)): a visible cell
        # is in front if it lies within +-90 deg of the enemy's spawn heading or
        # within MELEERANGE (64 map units).
        for c in self.cells:
            for e in self.enemies:
                gate = self.enemy_los[e.id].get(c.id)
                if gate is None:
                    self.enemy_front_los[e.id][c.id] = None
                    continue
                bearing = _angle_to_heading(c.x - e.x, c.y - e.y)
                in_arc = _heading_diff(bearing, e.spawn_heading) <= 2
                near = math.hypot(c.x - e.x, c.y - e.y) <= MELEERANGE
                self.enemy_front_los[e.id][c.id] = gate if (in_arc or near) else None

        # Build lane state tuples
        self.door_states = {did: _door_states(did) for did in DOOR_IDS}
        self.door_open_sets = {
            did: frozenset(f'{did}_open_{i}' for i in range(DOOR_OPEN_TICKS))
            for did in DOOR_IDS
        }
        self.door_closed_like = {
            did: frozenset((f'{did}_closed', f'{did}_c1'))
            for did in DOOR_IDS
        }

        pk_states = [f'pk_{m:03b}' for m in range(8)]
        for p in self.pickups:
            for m in range(8):
                if m & (1 << p.bit):
                    pk_states.append(f'pk_got{p.bit}_{m:03b}')
        self.pickup_states = tuple(pk_states)
        self.pickup_just_heal = frozenset(
            s for s in pk_states if s.startswith('pk_got0_') or s.startswith('pk_got2_')
        )
        self.pickup_just_ammo = frozenset(s for s in pk_states if s.startswith('pk_got1_'))
        self.pickup_heal_by_state = {
            s: (self.pickups[0].heal if s.startswith('pk_got0_') else (self.pickups[2].heal if s.startswith('pk_got2_') else 0))
            for s in pk_states
        }

        self.weapon_states = (
            tuple(f'w_ready_{a}' for a in range(MAX_AMMO + 1))
            + tuple(f'w_fire_{a}' for a in range(MAX_AMMO))
            + tuple(f'w_cool_{a}' for a in range(MAX_AMMO + 1))
        )
        self.weapon_fire_states = frozenset(f'w_fire_{a}' for a in range(MAX_AMMO))

        self.enemy_states = {e.id: _enemy_states(e) for e in self.enemies}
        self.enemy_atk_states = {
            e.id: frozenset(s for s in self.enemy_states[e.id] if s.endswith('_atk'))
            for e in self.enemies
        }

        self.hp_states = tuple(f'hp_{i}' for i in range(MAX_HP + 1))
        self.timer_frac_states = tuple(f'tf_{i}' for i in range(TICRATE))
        self.timer_sec_states = tuple(f'ts_{i}' for i in range(MAX_TIME_SECONDS + 1))

        self.initial_state = (
            self.spawn_cell,
            f'h{START_HEADING}',
            'd1_closed',
            'd2_closed',
            'd3_closed',
            'pk_000',
            f'w_ready_{START_AMMO}',
            f'e1_{self.enemies[0].max_hp}_idle',
            f'e2_{self.enemies[1].max_hp}_idle',
            f'e3_{self.enemies[2].max_hp}_idle',
            f'e4_{self.enemies[3].max_hp}_idle',
            f'e5_{self.enemies[4].max_hp}_idle',
            f'hp_{START_HP}',
            # Start fraction at 1 so the input that triggers c_win (and freezes the
            # timer) is counted; N inputs then yield floor(N / TICRATE) seconds.
            'tf_1',
            'ts_0',
        )

    def _verify_doors_gate_path(self) -> None:
        # With all doors closed, exit_cell MUST NOT be reachable from spawn_cell
        q = deque([self.spawn_cell])
        seen = {self.spawn_cell}
        while q:
            u = q.popleft()
            for h in range(8):
                nxt = self.edges.get((u, h))
                if nxt is not None and nxt[1] is None and nxt[0] not in seen:
                    seen.add(nxt[0])
                    q.append(nxt[0])
        if self.exit_cell in seen:
            raise ValueError('Exit cell is reachable without opening E1M1 doors!')

    def lane_states(self) -> list[tuple[str, ...]]:
        return [
            self.cell_states,
            HEADING_STATES,
            self.door_states['d1'],
            self.door_states['d2'],
            self.door_states['d3'],
            self.pickup_states,
            self.weapon_states,
            self.enemy_states['e1'],
            self.enemy_states['e2'],
            self.enemy_states['e3'],
            self.enemy_states['e4'],
            self.enemy_states['e5'],
            self.hp_states,
            self.timer_frac_states,
            self.timer_sec_states,
        ]

    # --- Pure transition functions (exact 1:1 mirror of TickStep GSUB rules) ---

    def step_cell(self, cell: str, h_prev: str, d1: str, d2: str, d3: str, hp_prev: str, cmd: str) -> str:
        if hp_prev == 'hp_0' or cell == 'c_win':
            return cell
        h = int(h_prev[1:])
        if cmd == 'u' and cell == self.exit_cell and h == self.exit_facing:
            return 'c_win'
        if cmd == 'w':
            move_h = h
        elif cmd == 's':
            move_h = (h + 4) % 8
        elif cmd == 'a':
            move_h = (h + 2) % 8
        elif cmd == 'd':
            move_h = (h - 2) % 8
        else:
            return cell
        edge = self.edges.get((cell, move_h))
        if edge is None:
            return cell
        nxt, door_id = edge
        if door_id is not None:
            d_state = {'d1': d1, 'd2': d2, 'd3': d3}[door_id]
            if d_state not in self.door_open_sets[door_id]:
                return cell
        return nxt

    def step_heading(self, h_prev: str, cell_prev: str, hp_prev: str, cmd: str) -> str:
        if hp_prev == 'hp_0' or cell_prev == 'c_win':
            return h_prev
        h = int(h_prev[1:])
        if cmd == 'q':
            return f'h{(h + 1) % 8}'
        if cmd == 'e':
            return f'h{(h - 1) % 8}'
        return h_prev

    def step_door(self, did: str, d_prev: str, hp_prev: str, cell_t: str, h_t: str, cmd: str) -> str:
        if (
            cmd == 'u'
            and hp_prev != 'hp_0'
            and cell_t != 'c_win'
            and d_prev in self.door_closed_like[did]
            and self.door_cells[did].get(cell_t) == int(h_t[1:])
        ):
            return f'{did}_o1'
        if d_prev == f'{did}_closed':
            return d_prev
        if d_prev == f'{did}_o1':
            return f'{did}_open_0'
        if d_prev.startswith(f'{did}_open_'):
            i = int(d_prev[len(did) + 6:])
            if i + 1 < DOOR_OPEN_TICKS:
                return f'{did}_open_{i + 1}'
            return f'{did}_c1'
        if d_prev == f'{did}_c1':
            return f'{did}_closed'
        raise ValueError(f'unexpected door state: {d_prev}')

    def step_pickup(self, pk_prev: str, hp_prev: str, cell_t: str) -> str:
        mask_str = pk_prev.split('_')[-1]
        mask = int(mask_str, 2)
        if hp_prev != 'hp_0' and cell_t in self.pickup_by_cell:
            p = self.pickup_by_cell[cell_t]
            if not (mask & (1 << p.bit)):
                return f'pk_got{p.bit}_{mask | (1 << p.bit):03b}'
        return f'pk_{mask:03b}'

    def step_weapon(self, w_prev: str, hp_prev: str, cell_t: str, pk_t: str, cmd: str) -> str:
        if hp_prev == 'hp_0' or cell_t == 'c_win':
            return w_prev
        parts = w_prev.split('_')
        phase, ammo = parts[1], int(parts[2])
        if pk_t in self.pickup_just_ammo:
            ammo = min(MAX_AMMO, ammo + AMMO_PICKUP_AMOUNT)
        if phase == 'ready':
            if cmd == 'f' and hp_prev != 'hp_0' and cell_t != 'c_win' and ammo > 0:
                return f'w_fire_{ammo - 1}'
            return f'w_ready_{ammo}'
        if phase == 'fire':
            return f'w_cool_{ammo}'
        if phase == 'cool':
            if cmd == 'f' and hp_prev != 'hp_0' and cell_t != 'c_win' and ammo > 0:
                return f'w_fire_{ammo - 1}'
            return f'w_ready_{ammo}'
        raise ValueError(f'unexpected weapon state: {w_prev}')

    def step_enemy(
        self, eid: str, e_prev: str, cell_t: str, h_t: str,
        d1_t: str, d2_t: str, d3_t: str, w_t: str,
    ) -> str:
        if e_prev == f'{eid}_dead' or cell_t == 'c_win':
            return e_prev
        _, ehp_s, cd = e_prev.split('_')
        ehp = int(ehp_s)
        los_gate = self.enemy_los[eid].get(cell_t)
        d_map = {'d1': d1_t, 'd2': d2_t, 'd3': d3_t}
        in_view = (
            los_gate == 'always'
            or (los_gate is not None and d_map[los_gate] in self.door_open_sets[los_gate])
        )
        front_gate = self.enemy_front_los[eid].get(cell_t)
        in_front_view = (
            front_gate == 'always'
            or (front_gate is not None and d_map[front_gate] in self.door_open_sets[front_gate])
        )
        if in_view and w_t in self.weapon_fire_states:
            aim_hs = self.enemy_aim_headings[eid].get(cell_t)
            if aim_hs and int(h_t[1:]) in aim_hs:
                if ehp == 1:
                    return f'{eid}_dead'
                return f'{eid}_{ehp - 1}_pain'
        if cd == 'idle':
            if in_front_view:
                return f'{eid}_{ehp}_wake'
            if not self.enemy_by_id[eid].ambush and in_view and w_t in self.weapon_fire_states:
                return f'{eid}_{ehp}_wake'
            return f'{eid}_{ehp}_idle'
        if in_view:
            return f'{eid}_{ehp}_{NEXT_CD[cd]}'
        return f'{eid}_{ehp}_ch1'

    def step_hp(
        self, hp_prev: str, cell_t: str, pk_t: str,
        e1_t: str, e2_t: str, e3_t: str, e4_t: str, e5_t: str,
    ) -> str:
        if hp_prev == 'hp_0' or cell_t == 'c_win':
            return hp_prev
        val = int(hp_prev[3:])
        healed = min(MAX_HP, val + self.pickup_heal_by_state[pk_t])
        dmg = 0
        e_vals = {'e1': e1_t, 'e2': e2_t, 'e3': e3_t, 'e4': e4_t, 'e5': e5_t}
        for e in self.enemies:
            if e_vals[e.id] in self.enemy_atk_states[e.id]:
                dmg += e.damage
        val = max(0, healed - dmg)
        return f'hp_{val}'

    def step_timer(self, cell_t: str, tf_prev: str, ts_prev: str) -> tuple[str, str]:
        if cell_t == 'c_win':
            return tf_prev, ts_prev
        frac = (int(tf_prev.split('_')[1]) + 1) % TICRATE
        sec = int(ts_prev.split('_')[1])
        if frac == 0:
            sec = min(MAX_TIME_SECONDS, sec + 1)
        return f'tf_{frac}', f'ts_{sec}'

    def step(self, state: tuple[str, ...], cmd: str) -> tuple[str, ...]:
        if cmd not in COMMANDS:
            raise ValueError(f'invalid command: {cmd!r}')
        cell, h, d1, d2, d3, pk, w, e1, e2, e3, e4, e5, hp, tf, ts = state
        cell_t = self.step_cell(cell, h, d1, d2, d3, hp, cmd)
        h_t = self.step_heading(h, cell, hp, cmd)
        d1_t = self.step_door('d1', d1, hp, cell_t, h_t, cmd)
        d2_t = self.step_door('d2', d2, hp, cell_t, h_t, cmd)
        d3_t = self.step_door('d3', d3, hp, cell_t, h_t, cmd)
        pk_t = self.step_pickup(pk, hp, cell_t)
        w_t = self.step_weapon(w, hp, cell_t, pk_t, cmd)
        e1_t = self.step_enemy('e1', e1, cell_t, h_t, d1_t, d2_t, d3_t, w_t)
        e2_t = self.step_enemy('e2', e2, cell_t, h_t, d1_t, d2_t, d3_t, w_t)
        e3_t = self.step_enemy('e3', e3, cell_t, h_t, d1_t, d2_t, d3_t, w_t)
        e4_t = self.step_enemy('e4', e4, cell_t, h_t, d1_t, d2_t, d3_t, w_t)
        e5_t = self.step_enemy('e5', e5, cell_t, h_t, d1_t, d2_t, d3_t, w_t)
        hp_t = self.step_hp(hp, cell_t, pk_t, e1_t, e2_t, e3_t, e4_t, e5_t)
        tf_t, ts_t = self.step_timer(cell_t, tf, ts)
        return (cell_t, h_t, d1_t, d2_t, d3_t, pk_t, w_t, e1_t, e2_t, e3_t, e4_t, e5_t, hp_t, tf_t, ts_t)

    def run(self, commands: str, initial: tuple[str, ...] | None = None) -> tuple[str, ...]:
        st = self.initial_state if initial is None else initial
        for ch in commands:
            st = self.step(st, ch)
        return st

    def overlapping_enemy_combos(self) -> list[tuple[str, ...]]:
        """Return non-empty subsets of enemies that can simultaneously see a common cell."""
        sets: dict[str, set[str]] = {e.id: set() for e in self.enemies}
        for e in self.enemies:
            for cid, gate in self.enemy_los[e.id].items():
                if gate is not None:
                    sets[e.id].add(cid)
        # Collect exact non-empty subsets visible from any cell
        combos: set[tuple[str, ...]] = set()
        for c in self.cells:
            vis = tuple(e.id for e in self.enemies if c.id in sets[e.id])
            if vis:
                # Add all non-empty subsets of vis
                n = len(vis)
                for mask in range(1, 1 << n):
                    combos.add(tuple(vis[i] for i in range(n) if mask & (1 << i)))
        # Sort descending by number of enemies (most specific first)
        return sorted(combos, key=lambda t: (-len(t), t))
