#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Analytic portal fixtures and real-WAD checks; no generated data is saved."""
import tempfile
import unittest
import math
from pathlib import Path

from integrated import graph
from sector import Edge, Map, load_map, trace, project, intersections, subsector
from view import ROOT, load
from bsp.check import original_library


def fixture(heights):
    return Map(heights, [Edge(0, (128, -100), (128, 100), 0, 1),
                         Edge(1, (256, -100), (256, 100), 1, None)], [], [])


class PortalTests(unittest.TestCase):
    def test_analytic_open_and_closed(self):
        # In this geometry eye=41, projection scale=512, walls at 128 and 256.
        # The open door's farther wall is [174,430]; a closed door covers [92,512].
        world = fixture([(0, 128), (0, 0)])
        closed, events = trace(world, (0, 0), (1, 0), 0)
        self.assertEqual(closed, ((92, 512),))
        self.assertEqual(events, [(0, 'closed', 0, 1)])
        opened, events = trace(world, (0, 0), (1, 0), 0, {1: 128})
        self.assertEqual(opened, ((174, 430),))
        self.assertEqual(events, [(0, 'portal', 0, 1), (1, 'solid', 1, None)])
        partial, _ = trace(world, (0, 0), (1, 0), 0, {1: 64})
        self.assertEqual(partial, ((174, 302), (348, 512)))
        with self.assertRaises(ValueError): trace(world, (0, 0), (1, 0), 0, {1: -1})
        with self.assertRaises(ValueError): trace(world, (0, 0), (1, 0), 0, {9: 128})

    def test_analytic_steps_and_player_floor(self):
        raised = fixture([(0, 128), (24, 128)])
        intervals, _ = trace(raised, (0, 0), (1, 0), 0)
        self.assertEqual(intervals, ((92, 188), (222, 430)))
        lowered = fixture([(0, 128), (0, 80)])
        intervals, _ = trace(lowered, (0, 0), (1, 0), 0)
        self.assertEqual(intervals, ((174, 334), (412, 512)))
        shifted = fixture([(100, 228), (124, 228)])
        self.assertEqual(trace(shifted, (0, 0), (1, 0), 0)[0],
                         trace(raised, (0, 0), (1, 0), 0)[0])

    def test_wad_door(self):
        world = load_map(ROOT / 'DOOM1.WAD')
        # Real E1M1 door sector 4, approached from its adjacent sector 3.
        pos, ray = (1528, -2496), (1, 0)
        sector = world.sector_at((pos[0] * 65536, pos[1] * 65536))
        self.assertEqual(sector, 3)
        self.assertEqual(world.heights[4], (0, 0))
        closed, ce = trace(world, pos, ray, sector)
        opened, oe = trace(world, pos, ray, sector, {4: 128})
        self.assertEqual(ce[0], (151, 'closed', 3, 4))
        self.assertEqual(oe[0], (151, 'portal', 3, 4))
        self.assertEqual(closed, ((0, 512),))
        self.assertNotEqual(opened, closed)
        self.assertTrue(any(e[0] == 152 and e[1] == 'portal' for e in oe))

    def test_native_subsector_all_movement_positions(self):
        world = load_map(ROOT / 'DOOM1.WAD')
        _, _, layers, _ = graph()
        positions = {state[:2] for layer in layers for state in layer}
        with tempfile.TemporaryDirectory(prefix='sector-native-') as tmp:
            lib = original_library(Path(tmp), world.nodes)
            for x, y in positions:
                original = lib.query(x, y)
                self.assertEqual(subsector(x, y, world.nodes), original)
                self.assertEqual(world.sector_at((x, y)), world.subsector_sectors[original])
        print(f'native DOOM BSP camera sectors={len(positions)} mismatches=0')

    def test_movement_portal_destinations(self):
        world = load_map(ROOT / 'DOOM1.WAD')
        spawn, _ = load(ROOT / 'DOOM1.WAD')
        _, _, layers, _ = graph()
        positions = {state[:2] for layer in layers for state in layer}
        count = skipped = 0
        for position in positions:
            origin = (position[0] / 65536, position[1] / 65536)
            for column in range(32):
                theta = math.radians(spawn[2])
                k = 1 - 2 * (column + .5) / 32
                direction = (math.cos(theta) - k * math.sin(theta),
                             math.sin(theta) + k * math.cos(theta))
                hits = intersections(origin, direction, world.edges)
                by_index = {edge.index: (i, distance) for i, (distance, edge) in enumerate(hits)}
                _, events = project(world, position, spawn[2], column)
                for index, kind, _, target in events:
                    if kind != 'portal':
                        continue
                    i, distance = by_index[index]
                    next_distance = hits[i + 1][0] if i + 1 < len(hits) else distance + 2
                    delta = min(1, (next_distance - distance) / 2)
                    # Coincident crossing events have no intervening sample.
                    if delta <= 1 / 65536:
                        skipped += 1
                        continue
                    point = tuple(round((origin[j] + (distance + delta) * direction[j]) * 65536)
                                  for j in (0, 1))
                    self.assertEqual(world.sector_at(point), target, (position, column, index))
                    count += 1
        self.assertGreater(count, 0)
        print(f'BSP portal destination checks={count} mismatches=0 coincident_skipped={skipped}')

if __name__ == '__main__': unittest.main(verbosity=2)
