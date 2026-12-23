"""Height-only GSUB viewport stage using the read-only view_font projector.

Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE. Generated shapes depend
on the user's WAD; they are neither saved as source nor licensed by this file.
"""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from fontTools.colorLib.builder import buildCOLR, buildCPAL
from fontTools.pens.ttGlyphPen import TTGlyphPen
from model import ROOT, parameters, states

# view_font is read-only. Suppress bytecode there and in its BSP dependency.
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'view_font'))
from view import N, W, HEIGHT, HORIZON, rect
from sector import load_map, project

# Actual E1M1 route prefix immediately before the first successful use.
CAMERA_PREFIX = 'w'*80 + 'd'*28 + '.'*20 + 'w'*50 + 'e'*25 + 'w'*35


def camera_from_engine(engine):
    """Obtain the real unobstructed player camera, not a baked WAD coordinate."""
    result = subprocess.run([str(engine), str(ROOT / 'DOOM1.WAD'), CAMERA_PREFIX],
                            capture_output=True, text=True, check=True, timeout=120,
                            env={**os.environ, 'ORACLE_OBSERVE': '1'})
    frames = [json.loads(line) for line in result.stdout.splitlines()]
    if len(frames) != len(CAMERA_PREFIX) + 1:
        raise ValueError('native camera prefix did not complete')
    frame = frames[-1]
    if (frame['tick'] != 238 or frame['episode'] != 1 or frame['map'] != 1
            or frame['skill'] != 3 or frame['playerstate'] != 0 or frame['cheats']):
        raise ValueError('invalid native camera')
    return frame


def height_to_columns(world, position, angle, heights, sector=4):
    """Projection interface: (height, column) -> reusable interval shape.

    Height is in map units and the fixed-point position is supplied separately;
    this stage does not know about command history, timers or door states.
    """
    return {(height, col): project(world, position, angle, col, {sector: height})[0]
            for height in heights for col in range(N)}


@dataclass
class HeightProjection:
    camera: dict
    heights: list
    mapping: dict
    shape_names: dict
    visibility: tuple

    def add_glyphs(self, names, glyphs, metrics):
        extra = ['view_sky', 'view_floor']
        extra += [f'height_{i}' for i in range(len(self.heights))]
        extra += [f'pick_{i}_{c}' for i in range(len(self.heights)) for c in range(N)]
        extra += list(self.shape_names.values())
        if set(extra) & set(names):
            raise ValueError('projection glyph name collision')
        names.extend(extra)
        blank = TTGlyphPen(None).glyph()
        for name in extra:
            glyphs[name] = blank
            metrics[name] = (0, 0)
        glyphs['view_sky'] = rect(0, HORIZON, W, HEIGHT)
        glyphs['view_floor'] = rect(0, 0, W, HORIZON)
        for intervals, name in self.shape_names.items():
            pen = TTGlyphPen(None)
            for bottom, top in intervals:
                pen.moveTo((0, bottom)); pen.lineTo((W, bottom))
                pen.lineTo((W, top)); pen.lineTo((0, top)); pen.closePath()
            glyphs[name] = pen.glyph()
            metrics[name] = (W, 0)

    def feature_lines(self, state_names, ordered, initial):
        """State -> height glyph -> 32 indexed selectors -> shared columns."""
        indices = {height: i for i, height in enumerate(self.heights)}
        lines = ['lookup HeightState {']
        for name, state in [('seed', initial)] + list(zip(state_names, ordered)):
            # Retain the original schematic and command glyph as-is.
            lines.append(f' sub {name} by {name} height_{indices[state[1]]};')
        lines += ['} HeightState;', 'lookup BroadcastHeight {']
        for i in range(len(self.heights)):
            lines.append(f' sub height_{i} by ' + ' '.join(f'pick_{i}_{c}' for c in range(N)) + ';')
        lines += ['} BroadcastHeight;', 'lookup ProjectColumn {']
        for i, height in enumerate(self.heights):
            for col in range(N):
                lines.append(f' sub pick_{i}_{col} by {self.shape_names[self.mapping[height, col]]};')
        lines.append('} ProjectColumn;')
        return lines

    def add_color(self, font):
        font['COLR'] = buildCOLR({name: [('view_sky', 0), ('view_floor', 1), (name, 2)]
                                  for name in self.shape_names.values()}, version=0)
        font['CPAL'] = buildCPAL([[(.12, .16, .19, 1), (.22, .19, .16, 1), (.67, .53, .39, 1)]])


def from_camera(frame):
    p = parameters()
    heights = sorted({s[1] for s in states(p)})
    position = (frame['x'], frame['y'])
    angle = frame['angle'] * (360.0 / (1 << 32))
    world = load_map(ROOT / 'DOOM1.WAD')
    if world.sector_at(position) != 3:
        raise ValueError('native camera is not in expected neighboring sector')
    visibility = tuple(c for c in range(N)
                       if any(event[0] == 151 for event in
                              project(world, position, angle, c, {4: p.floor})[1]))
    if not visibility:
        raise ValueError('selected camera does not see door line 151')
    mapping = height_to_columns(world, position, angle, heights)
    shapes = sorted(set(mapping.values()))
    if all(mapping[p.floor, c] == mapping[p.top, c] for c in range(N)):
        raise ValueError('door height does not affect this camera')
    return HeightProjection(frame, heights, mapping,
                            {shape: f'wall_{i}' for i, shape in enumerate(shapes)}, visibility)


def build_projected(output, engine=None):
    # Import after this module is initialized to keep the schematic independent.
    from build import build
    if engine is None:
        with tempfile.TemporaryDirectory(prefix='door-camera-') as directory:
            subprocess.run([str(ROOT / 'oracle/build'), directory], check=True, timeout=120)
            frame = camera_from_engine(Path(directory) / 'oracle')
    else:
        frame = camera_from_engine(engine)
    projection = from_camera(frame)
    params, ordered = build(output, projection=projection)
    return params, ordered, projection
