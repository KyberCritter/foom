#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Lower-bound glyph cost of this selector layout for uniform four ticks."""
from sector import load_map, project
from turn_model import COMMANDS, inputs, step
from view import ROOT, N


def main():
    initial, sine = inputs()
    layers = [{initial}]
    for _ in range(4):
        layers.append({step(state, command, sine) for state in layers[-1] for command in COMMANDS})
    cameras = sorted({(s[0], s[1], s[4]) for layer in layers for s in layer})
    # Matches compile_font: three utility glyphs, commands, layered states,
    # camera expansion glyphs, and one selector per (camera,column).
    base = 3 + len(COMMANDS) + sum(map(len, layers)) + len(cameras) * (N + 1)
    print(f'layer_states={[len(layer) for layer in layers]} cameras={len(cameras)} selectors={len(cameras)*N} base_glyphs={base} outline_budget={65535-base}', flush=True)
    world = load_map(ROOT / 'DOOM1.WAD')
    shapes = set()
    for count, (x, y, angle) in enumerate(cameras, 1):
        for c in range(N):
            shapes.add(project(world, (x, y), angle * (360.0 / 2**32), c)[0])
        if base + len(shapes) > 65535:
            print(f'exceeded_true_type_glyph_limit_at_camera={count} outlines_at_least={len(shapes)} minimum_glyphs={base+len(shapes)}')
            return
    print(f'complete_outlines={len(shapes)} glyphs={base+len(shapes)}')

if __name__ == '__main__': main()
