#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Render the full 85-tick FOOM E1M1 win run as an animated GIF.

Each frame is the 640x400 viewport drawn directly from the playable COLRv0 font
by macOS CoreText, with one strip underneath showing the command prefix typed
so far. There is no surrounding chrome, HUD text, caption, or statistics: only
the gameplay and the typed letters.

Usage:
    PYTHONDONTWRITEBYTECODE=1 editor_linux/.venv/bin/python \
        e1m1_font/make_walkthrough_gif.py

    # Reuse an already-built font and keep the composed frames:
    PYTHONDONTWRITEBYTECODE=1 editor_linux/.venv/bin/python \
        e1m1_font/make_walkthrough_gif.py \
        --ttf dist/FOOM-E1M1.ttf --out dist/FOOM-E1M1-walkthrough.gif
"""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageStat

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import build as build_mod
import test_sim
import world as world_mod

# Canvas: gameplay viewport on top, typed-command strip underneath.
CANVAS_W, CANVAS_H = 640, 458
VIEW_W, VIEW_H = 640, 400
STRIP_TOP = VIEW_H
TEXT_X = 10
TEXT_CY = 429

BG = '#0a0c10'
SEP = '#1c222d'
TEXT = '#e8edf4'
AMBER = '#f2b84b'

MENLO = '/System/Library/Fonts/Menlo.ttc'
F_CMD = ImageFont.truetype(MENLO, 12, index=0)

# Swift helper: draw each prefix with CoreText at 640 pt (the viewport's 1024
# font-unit advance becomes 640 px and its 640-unit height becomes 400 px).
_SWIFT_SOURCE = r'''
import Foundation
import CoreText
import CoreGraphics
import ImageIO
import UniformTypeIdentifiers

struct Req: Codable {
    let text: String
    let pngPath: String
}

let fontPath = CommandLine.arguments[1]
let jsonPath = CommandLine.arguments[2]
let width = 640
let height = 400
guard let provider = CGDataProvider(filename: fontPath),
      let cgFont = CGFont(provider) else {
    fputs("Failed to load font: \(fontPath)\n", stderr)
    exit(2)
}
let reqs = try JSONDecoder().decode([Req].self, from: Data(contentsOf: URL(fileURLWithPath: jsonPath)))
let ctFont = CTFontCreateWithGraphicsFont(cgFont, CGFloat(width), nil, nil)
let cs = CGColorSpaceCreateDeviceRGB()
for req in reqs {
    guard let ctx = CGContext(
        data: nil,
        width: width,
        height: height,
        bitsPerComponent: 8,
        bytesPerRow: width * 4,
        space: cs,
        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
    ) else { exit(3) }
    ctx.setShouldAntialias(true)
    ctx.setAllowsAntialiasing(true)
    ctx.textPosition = CGPoint(x: 0, y: 0)
    let attr = NSAttributedString(
        string: req.text,
        attributes: [NSAttributedString.Key(kCTFontAttributeName as String): ctFont]
    )
    let line = CTLineCreateWithAttributedString(attr)
    CTLineDraw(line, ctx)
    guard let img = ctx.makeImage() else { exit(4) }
    let url = URL(fileURLWithPath: req.pngPath) as CFURL
    guard let dest = CGImageDestinationCreateWithURL(url, UTType.png.identifier as CFString, 1, nil) else { exit(5) }
    CGImageDestinationAddImage(dest, img, nil)
    if !CGImageDestinationFinalize(dest) { exit(6) }
}
print("rendered \(reqs.count) frames")
'''

# Extra dwell time (milliseconds) for moments worth reading or watching.
EVENT_DWELL_MS = {
    0: 1400,
    4: 520,
    17: 280,
    18: 420,
    19: 280,
    22: 620,
    34: 460,
    36: 280,
    39: 620,
    50: 560,
    51: 280,
    52: 420,
    53: 280,
    56: 280,
    59: 620,
    65: 600,
    72: 280,
    73: 420,
    74: 280,
    77: 280,
    80: 620,
    82: 500,
    85: 3800,
}

BASE_DELAY_MS = {
    'w': 110,
    'a': 100,
    's': 100,
    'd': 100,
    'q': 90,
    'e': 90,
    'u': 120,
    'f': 260,
    '.': 100,
}


def compose_frame(viewport: Image.Image, t: int, typed: str) -> Image.Image:
    """Place the font-rendered viewport above the typed command prefix."""
    img = Image.new('RGB', (CANVAS_W, CANVAS_H), BG)
    img.paste(viewport.convert('RGB'), (0, 0))
    d = ImageDraw.Draw(img)
    d.line([(0, STRIP_TOP), (CANVAS_W, STRIP_TOP)], fill=SEP, width=1)

    adv = F_CMD.getlength('M')
    assert TEXT_X + adv * len(typed) + 8 <= CANVAS_W, f'Typed line overflows at tick {t}'
    for i, ch in enumerate(typed):
        d.text((TEXT_X + i * adv, TEXT_CY), ch, font=F_CMD,
               fill=AMBER if i == len(typed) - 1 else TEXT, anchor='lm')
    cursor_x = round(TEXT_X + len(typed) * adv + 1)
    d.rectangle([cursor_x, TEXT_CY - 8, cursor_x + 2, TEXT_CY + 8], fill=AMBER)
    return img


def frame_delays_ms(cmds: str) -> list[int]:
    """Per-frame GIF delays: brisk travel, then dwell on pickups/hits/door/win."""
    delays: list[int] = []
    for t in range(len(cmds) + 1):
        if t == len(cmds):
            base = 0
        else:
            base = BASE_DELAY_MS.get(cmds[t], 110)
        delay = EVENT_DWELL_MS.get(t, base)
        delays.append(int(round(delay / 10.0) * 10))
    return delays


def build_gif(frames: list[Image.Image], delays: list[int], out_path: Path,
              palette_colors: int = 128) -> dict:
    """Quantize to one global palette and write an optimized, looping GIF."""
    # Sample every event plus evenly spaced travel frames so the palette covers
    # all game colors (browns, greens, muzzle orange, HUD yellow, win tint...).
    sample_ticks = sorted(set(
        list(EVENT_DWELL_MS.keys())
        + list(range(0, len(frames), 4))
    ))
    cols = 4
    rows = math.ceil(len(sample_ticks) / cols)
    sample = Image.new('RGB', (CANVAS_W * cols, CANVAS_H * rows), BG)
    for i, t in enumerate(sample_ticks):
        sample.paste(frames[t].convert('RGB'), ((i % cols) * CANVAS_W, (i // cols) * CANVAS_H))
    pal_ref = sample.quantize(colors=palette_colors, method=Image.Quantize.MEDIANCUT,
                              dither=Image.Dither.NONE)
    qframes = [f.convert('RGB').quantize(palette=pal_ref, dither=Image.Dither.NONE) for f in frames]
    qframes[0].save(
        out_path,
        format='GIF',
        save_all=True,
        append_images=qframes[1:],
        duration=delays,
        loop=0,
        optimize=True,
        disposal=1,
    )
    return {
        'bytes': out_path.stat().st_size,
        'frames': len(qframes),
        'duration_ms': sum(delays),
        'palette_colors': palette_colors,
        'sample_frames': len(sample_ticks),
    }


def render_viewport_frames(ttf_path: Path, frames_dir: Path, prefixes: list[str]) -> list[Path]:
    """Compile the CoreText helper and draw each command prefix to a PNG."""
    frames_dir.mkdir(parents=True, exist_ok=True)
    swift_src = frames_dir / 'render_frames.swift'
    swift_bin = frames_dir / 'render_frames'
    req_path = frames_dir / 'requests.json'
    swift_src.write_text(_SWIFT_SOURCE, encoding='utf-8')
    out_paths: list[Path] = []
    reqs = []
    for t, text in enumerate(prefixes):
        png = frames_dir / f'tick_{t:02d}.png'
        out_paths.append(png)
        reqs.append({'text': text, 'pngPath': str(png)})
    req_path.write_text(json.dumps(reqs), encoding='utf-8')

    env = dict(os.environ)
    env.setdefault('CLANG_MODULE_CACHE_PATH', str(Path(tempfile.gettempdir()) / 'foom-swift-cache'))
    Path(env['CLANG_MODULE_CACHE_PATH']).mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ['swiftc', '-O', str(swift_src), '-o', str(swift_bin)],
        check=True, env=env,
    )
    proc = subprocess.run(
        [str(swift_bin), str(ttf_path), str(req_path)],
        check=True, capture_output=True, text=True, env=env,
    )
    print(f'CoreText: {proc.stdout.strip()}')
    missing = [p for p in out_paths if not p.is_file()]
    if missing:
        raise RuntimeError(f'CoreText helper did not write {len(missing)} frame(s): {missing[:3]}')
    return out_paths


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--ttf', type=Path, default=None,
                        help='use an already-built FOOM E1M1 font instead of rebuilding')
    parser.add_argument('--out', type=Path, default=ROOT / 'dist' / 'FOOM-E1M1-walkthrough.gif',
                        help='output GIF path (default: dist/FOOM-E1M1-walkthrough.gif)')
    parser.add_argument('--keep-frames', type=Path, default=None,
                        help='optional directory to keep the composed full-resolution PNG frames')
    parser.add_argument('--palette-colors', type=int, default=128, choices=(64, 128, 256),
                        help='global GIF palette size (default: 128)')
    args = parser.parse_args()

    if sys.platform != 'darwin':
        raise SystemExit('CoreText viewport rendering requires macOS.')

    w = world_mod.E1M1World()
    cmds, events = test_sim.find_full_playthrough(w)
    total = len(cmds)
    assert total == 85, f'Expected the 85-tick reference run, got {total}'
    final = w.initial_state
    for ch in cmds:
        final = w.step(final, ch)
    assert final[0] == 'c_win', f'Run did not reach the exit: {final}'
    assert final[5] == 'pk_111', f'Run missed a pickup: {final}'
    assert all(final[i] == f'e{eid}_dead' for i, eid in zip((7, 8, 9, 10), ('1', '2', '3', '4'))), (
        f'Run missed an enemy: {final}'
    )
    print(f'Walkthrough: ^ + {total} ticks -> {final[0]}, {len(events)} milestone events')

    prefixes = ['^' + cmds[:t] for t in range(total + 1)]
    delays = frame_delays_ms(cmds)

    with tempfile.TemporaryDirectory(prefix='foom-walkthrough-gif-') as td:
        td_path = Path(td)
        if args.ttf is None:
            ttf_path = td_path / 'FOOM-E1M1.ttf'
            t0 = time.perf_counter()
            font_stats = build_mod.build_playable_font(ttf_path, world=w)
            print(f'Built font: {font_stats["font_bytes"]} bytes in {time.perf_counter() - t0:.2f}s')
        else:
            ttf_path = args.ttf.resolve()
            if not ttf_path.is_file():
                raise SystemExit(f'Font not found: {ttf_path}')
        raw_dir = td_path / 'view'
        view_paths = render_viewport_frames(ttf_path, raw_dir, prefixes)
        viewports = [Image.open(p) for p in view_paths]
        assert all(v.size == (VIEW_W, VIEW_H) for v in viewports), 'Unexpected viewport size'
        frames = [compose_frame(viewports[t], t, prefixes[t]) for t in range(total + 1)]

        if args.keep_frames is not None:
            args.keep_frames.mkdir(parents=True, exist_ok=True)
            for t, frame in enumerate(frames):
                frame.save(args.keep_frames / f'frame_{t:02d}.png')

        args.out.parent.mkdir(parents=True, exist_ok=True)
        info = build_gif(frames, delays, args.out, palette_colors=args.palette_colors)

    # Verify the saved GIF reads back cleanly and ends on the win screen.
    with Image.open(args.out) as im:
        assert im.size == (CANVAS_W, CANVAS_H), f'Unexpected GIF size: {im.size}'
        assert im.n_frames == total + 1, f'Expected {total + 1} GIF frames, got {im.n_frames}'
        assert im.info.get('loop') == 0, 'GIF is not set to loop forever'
        total_ms = 0
        for i in range(im.n_frames):
            im.seek(i)
            total_ms += int(im.info.get('duration', 0))
        im.seek(im.n_frames - 1)
        final_frame = im.convert('RGB')
        final_frame.load()
    diff = sum(ImageStat.Stat(ImageChops.difference(final_frame, frames[-1].convert('RGB'))).mean) / 3.0
    assert diff < 4.0, f'Final GIF frame differs from composed win frame (mean abs diff {diff:.2f})'

    print(
        f'Wrote {args.out} — {info["bytes"] / 1024:.0f} KiB, {info["frames"]} frames, '
        f'{total_ms / 1000:.1f}s, loop forever, {info["palette_colors"]}-color palette'
    )
    print('  layout: 640x400 gameplay viewport + typed command prefix')
    print(f'  start: tick 00 "{prefixes[0]}"')
    print(f'  end:   tick {total:02d} "{prefixes[-1]}"')
    print(f'  win frame mean abs diff vs. source composite: {diff:.2f}/255')


if __name__ == '__main__':
    main()
