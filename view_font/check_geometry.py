#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Independent implicit-line/ray check of the compiler's wall selection."""
import math
from view import ROOT, POSITIONS, HEADINGS, N, load, column


def reference(origin, direction, walls):
    x, y = origin
    dx, dy = direction
    candidates = []
    for idx, (ax, ay), (bx, by), floor, ceiling in walls:
        # A*x + B*y = C; check candidate point lies inside the segment box.
        a, b = by - ay, ax - bx
        den = a * dx + b * dy
        if abs(den) < 1e-10:
            continue
        t = (a * (ax - x) + b * (ay - y)) / den
        px, py = x + t * dx, y + t * dy
        if (t > 1e-7 and min(ax, bx) - 1e-7 <= px <= max(ax, bx) + 1e-7
                and min(ay, by) - 1e-7 <= py <= max(ay, by) + 1e-7):
            candidates.append((t, idx))
    return min(candidates) if candidates else None


def main():
    spawn, walls = load(ROOT / 'DOOM1.WAD')
    mismatches = no_hit = 0
    for pi, (ox, oy) in enumerate(POSITIONS):
        for hi, heading in enumerate(HEADINGS):
            angle = math.radians(heading)
            for ci in range(N):
                k = 1 - 2 * (ci + .5) / N
                d = (math.cos(angle) - k * math.sin(angle), math.sin(angle) + k * math.cos(angle))
                expected = reference((spawn[0] + ox, spawn[1] + oy), d, walls)
                _, actual = column(spawn, walls, pi, hi, ci)
                if expected is None:
                    no_hit += 1
                    mismatches += actual is not None
                elif actual is None or abs(actual[0] - expected[0]) > 1e-6:
                    print('difference', pi, hi, ci, expected, actual)
                    mismatches += 1
    print(f'independent implicit-line ray checks=2304 mismatches={mismatches} no_hit={no_hit}')
    if mismatches: raise SystemExit(1)

if __name__ == '__main__': main()
