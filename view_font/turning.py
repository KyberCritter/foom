#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Build combined legacy four-tick and turn/strafe three-tick font."""
import argparse
from pathlib import Path

from view import ROOT, N
from integrated import compile_font
from sector import load_map, project
from turn_model import COMMANDS, graph


def build(path):
    initial, sine, layers, edges = graph()
    world = load_map(ROOT / 'DOOM1.WAD')
    cameras = sorted({(s[0], s[1], s[4]) for layer in layers for (s, legacy) in layer})
    indices = {camera: i for i, camera in enumerate(cameras)}
    states = {name: indices[(s[0], s[1], s[4])]
              for layer in layers for (s, legacy), name in layer.items()}
    mapping = {(i, c): project(world, (x, y), angle * (360.0 / 2**32), c)[0]
               for i, (x, y, angle) in enumerate(cameras) for c in range(N)}
    shapes = compile_font(path, layers, edges, cameras, mapping, states, COMMANDS,
                          family='E1M1 Turn Probe', ps_name='E1M1TurnProbe')
    return initial, sine, layers, cameras, mapping, shapes


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('font', type=Path)
    path = parser.parse_args().font
    initial, sine, layers, cameras, mapping, shapes = build(path)
    print(f'layer_states={[len(layer) for layer in layers]} cameras={len(cameras)} selectors={len(mapping)} outlines={len(shapes)} bytes={path.stat().st_size}')

if __name__ == '__main__': main()
