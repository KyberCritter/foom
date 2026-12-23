#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Sector portal ray projection. Simplified, not the Doom renderer."""
from dataclasses import dataclass
import math
import sys

from view import ROOT, HEIGHT, HORIZON, N, W, records, wad_lumps

sys.path.insert(0, str(ROOT))
from bsp.check import nodes_from_wad, subsector  # independent MIT fixed-point BSP probe


@dataclass(frozen=True)
class Edge:
    index: int
    a: tuple
    b: tuple
    front: int
    back: int | None


@dataclass
class Map:
    heights: list  # [(floor, ceiling)] in map units
    edges: list
    nodes: list
    subsector_sectors: list

    def sector_at(self, position):
        index = subsector(position[0], position[1], self.nodes)
        return self.subsector_sectors[index]


def load_map(path):
    lumps = wad_lumps(path)
    vertices = records(lumps['VERTEXES'], '<hh')
    sides = records(lumps['SIDEDEFS'], '<hh8s8s8sH')
    lines = records(lumps['LINEDEFS'], '<HHHHHHH')
    heights = [s[:2] for s in records(lumps['SECTORS'], '<hh8s8shhh')]
    def sector(side): return None if side == 0xffff else sides[side][-1]
    edges = [Edge(i, vertices[a], vertices[b], sector(front), sector(back))
             for i, (a, b, flags, special, tag, front, back) in enumerate(lines)]
    segs = records(lumps['SEGS'], '<HHhHHh')
    ss = records(lumps['SSECTORS'], '<HH')
    ss_sectors = []
    for count, first in ss:
        if not count:
            raise ValueError('empty subsector')
        seg = segs[first]
        line, direction = lines[seg[3]], seg[4]
        side = line[5 + direction]
        if side == 0xffff:
            raise ValueError('subsector seg has no sidedef')
        ss_sectors.append(sector(side))
    return Map(heights, edges, nodes_from_wad(lumps['NODES']), ss_sectors)


def intersections(origin, direction, edges):
    """Sort crossing events, in forward camera-depth units; endpoints inclusive."""
    x, y = origin
    dx, dy = direction
    found = []
    for edge in edges:
        ax, ay = edge.a
        sx, sy = edge.b[0] - ax, edge.b[1] - ay
        den = dx * sy - dy * sx
        if abs(den) < 1e-10: continue
        qx, qy = ax - x, ay - y
        t = (qx * sy - qy * sx) / den
        u = (qx * dy - qy * dx) / den
        if t > 1e-7 and -1e-9 <= u <= 1 + 1e-9:
            found.append((t, edge))
    return sorted(found, key=lambda p: (p[0], p[1].index))


def trace(world, origin, direction, start_sector, ceilings=None):
    """Return clipped wall intervals and trace events (near to far).

    A portal clips the remaining window to the projection of its vertical
    opening. Height overrides represent supplied sector-ceiling state, not a
    door simulation. For coincident vertex events, sector connectivity is
    followed deterministically; tangencies/complex vertex crossings remain a
    limitation and are reported in the documentation.
    """
    ceilings = ceilings or {}
    for sector, ceiling in ceilings.items():
        if not 0 <= sector < len(world.heights) or ceiling < world.heights[sector][0]:
            raise ValueError('invalid sector ceiling override')
    def heights(index):
        floor, ceiling = world.heights[index]
        return floor, ceilings.get(index, ceiling)
    eye = heights(start_sector)[0] + 41
    current = start_sector
    window_low, window_high = 0.0, float(HEIGHT)
    segments, events = [], []
    def y(height, distance):
        return HORIZON + (height - eye) * (N / 2) * W / distance
    def add(lo, hi):
        lo, hi = max(window_low, lo), min(window_high, hi)
        if hi > lo:
            segments.append((lo, hi))
    for distance, edge in intersections(origin, direction, world.edges):
        if edge.front == edge.back or current not in (edge.front, edge.back):
            continue
        other = edge.back if edge.front == current else edge.front
        floor, ceiling = heights(current)
        low, high = y(floor, distance), y(ceiling, distance)
        if other is None:
            add(low, high)
            events.append((edge.index, 'solid', current, None))
            break
        other_floor, other_ceiling = heights(other)
        opening_floor, opening_ceiling = max(floor, other_floor), min(ceiling, other_ceiling)
        if opening_floor >= opening_ceiling:
            add(low, high)
            events.append((edge.index, 'closed', current, other))
            break
        open_low, open_high = y(opening_floor, distance), y(opening_ceiling, distance)
        add(low, open_low)
        add(open_high, high)
        window_low, window_high = max(window_low, open_low), min(window_high, open_high)
        events.append((edge.index, 'portal', current, other))
        if window_low >= window_high:
            break
        current = other
    # Merge touching/overlapping quantized rectangles into one simple outline.
    intervals = []
    for low, high in sorted((max(0, round(lo)), min(HEIGHT, round(hi))) for lo, hi in segments):
        if high <= low: continue
        if intervals and low <= intervals[-1][1]:
            intervals[-1] = (intervals[-1][0], max(high, intervals[-1][1]))
        else:
            intervals.append((low, high))
    return tuple(intervals), events


def project(world, position, angle, column, ceilings=None):
    theta = math.radians(angle)
    k = 1 - 2 * (column + .5) / N
    direction = (math.cos(theta) - k * math.sin(theta), math.sin(theta) + k * math.cos(theta))
    origin = (position[0] / 65536, position[1] / 65536)
    return trace(world, origin, direction, world.sector_at(position), ceilings)
