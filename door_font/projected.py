#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Build a temporary WAD-derived door-state plus sector viewport font."""
import argparse
import sys
from pathlib import Path
sys.dont_write_bytecode = True
from projection import build_projected

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='temporary output font path')
    args = parser.parse_args()
    p, states, view = build_projected(args.output)
    print(f'door_states={len(states)} heights={len(view.heights)} columns=32 '
          f'reusable_shapes={len(view.shape_names)} line151_visible_columns={len(view.visibility)}')
