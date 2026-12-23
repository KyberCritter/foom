#!/usr/bin/env python3
"""Verify collision_font GSUB predicate against HarfBuzz, CoreText, and native Doom.

Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""
import hashlib
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True

from fontTools.ttLib import TTFont
import uharfbuzz as hb

from build import build
from model import ROOT, decide, encode, fixture

EXPECTED_WAD_SHA256 = '1d7d43be501e67d927e415e0b8f3e29c3bf33075e859721816f652a526cac771'

CORETEXT_SWIFT = """\
import Foundation
import CoreText
import CoreGraphics

guard CommandLine.arguments.count == 3 else { fatalError("expected font and inputs file") }
let url = URL(fileURLWithPath: CommandLine.arguments[1]) as CFURL
guard let provider = CGDataProvider(url: url),
      let cgfont = CGFont(provider) else { fatalError("failed to load font") }
let font = CTFontCreateWithGraphicsFont(cgfont, 12, nil, nil)
let content = try String(contentsOfFile: CommandLine.arguments[2], encoding: .utf8)
for row in content.split(separator: "\\n") {
    let text = String(row)
    let attr = NSAttributedString(
        string: text,
        attributes: [NSAttributedString.Key(kCTFontAttributeName as String): font]
    )
    let runs = CTLineGetGlyphRuns(CTLineCreateWithAttributedString(attr)) as NSArray
    var glyphs = [Int]()
    for item in runs {
        let run = item as! CTRun
        let count = CTRunGetGlyphCount(run)
        var buffer = [CGGlyph](repeating: 0, count: count)
        CTRunGetGlyphs(run, CFRange(location: 0, length: count), &buffer)
        glyphs += buffer.map { Int($0) }
    }
    print(glyphs.map(String.init).joined(separator: " "))
}
"""


def compile_native(tmp):
    engine_dir = tmp / 'engine'
    engine_dir.mkdir()
    subprocess.run([str(ROOT / 'oracle/build'), str(engine_dir)], check=True, timeout=120)
    src = ROOT / 'DOOM/linuxdoom-1.10'
    native_obj = engine_dir / 'collision_native.o'
    native_bin = engine_dir / 'collision_native'
    subprocess.run(
        [
            os.environ.get('CC', 'cc'),
            '-w', '-DNORMALUNIX', '-DR_OK=4', '-std=gnu89', '-fcommon', '-fwrapv',
            '-ffunction-sections', '-fdata-sections',
            f'-I{ROOT / "oracle"}', f'-I{src}',
            '-c', str(Path(__file__).with_name('native.c')),
            '-o', str(native_obj),
        ],
        check=True,
        timeout=60,
    )
    objs = sorted(p for p in engine_dir.glob('*.o') if p.name != 'main.o')
    subprocess.run(
        [os.environ.get('CC', 'cc'), *(str(p) for p in objs), '-Wl,-dead_strip', '-lm',
         '-o', str(native_bin)],
        check=True,
        timeout=60,
    )
    return native_bin


def build_cases(f):
    in_xs = sorted({
        f.min_x,
        f.min_x + 1,
        f.min_x + f.radius // 2,
        f.contact_boundary - 1,
        f.contact_boundary,
        f.contact_boundary + 1,
        (f.contact_boundary + 1 + f.max_x) // 2,
        f.max_x - 1,
        f.max_x,
    })
    out_xs = sorted({
        0,
        1,
        f.min_x - 65536,
        f.min_x - 1,
        f.max_x + 1,
        f.line_x,
        f.line_x + f.radius,
        (1 << 31) - 1,
        1 << 31,
        (1 << 32) - 1,
    })
    in_hs = sorted({
        0,
        1,
        f.floor + f.player_height // 2,
        f.floor + f.player_height - 1,
        f.floor + f.player_height,
        f.floor + f.player_height + 1,
        f.max_ceiling - 1,
        f.max_ceiling,
    })
    out_hs = sorted({
        f.max_ceiling + 1,
        f.max_ceiling + 2,
        96,
        126,
        127,
    })

    in_range = [(x, h) for x in in_xs for h in in_hs]
    # Include every integer door height at the critical X boundary pair.
    for h in range(0, f.max_ceiling + 1):
        in_range.append((f.contact_boundary, h))
        in_range.append((f.contact_boundary + 1, h))
    # Seeded interior samples across the supported range.
    rng = random.Random(2026)
    for _ in range(40):
        in_range.append((rng.randint(f.min_x, f.max_x), rng.randint(0, f.max_ceiling)))
    in_range = list(dict.fromkeys(in_range))

    out_of_range = []
    # X out of range with valid heights.
    for x in out_xs:
        for h in (0, f.floor + f.player_height, f.max_ceiling):
            out_of_range.append((x, h))
    # Valid X with height out of range.
    for x in (f.min_x, f.contact_boundary, f.contact_boundary + 1, f.max_x):
        for h in out_hs:
            out_of_range.append((x, h))
    # Both out of range.
    out_of_range.extend([(0, 127), (f.min_x - 1, f.max_ceiling + 1), (f.max_x + 1, 127)])
    out_of_range = list(dict.fromkeys(out_of_range))

    return in_range, out_of_range


def run():
    wad_path = ROOT / 'DOOM1.WAD'
    wad_hash = hashlib.sha256(wad_path.read_bytes()).hexdigest()
    assert wad_hash == EXPECTED_WAD_SHA256, f'unexpected DOOM1.WAD sha256: {wad_hash}'

    with tempfile.TemporaryDirectory(prefix='collision-font-test-') as folder:
        tmp = Path(folder)
        font_path = tmp / 'collision.ttf'
        second_path = tmp / 'collision_second.ttf'
        f = build(font_path)
        build(second_path)
        assert font_path.read_bytes() == second_path.read_bytes(), 'build is not reproducible'

        ttf = TTFont(font_path)
        names = ttf.getGlyphOrder()
        hb_font = hb.Font(hb.Face(font_path.read_bytes()))

        def shape_hb(text, features=None):
            buf = hb.Buffer()
            buf.add_str(text)
            buf.guess_segment_properties()
            hb.shape(hb_font, buf, features if features is not None else {'liga': True})
            return [info.codepoint for info in buf.glyph_infos]

        in_range, out_of_range = build_cases(f)
        all_cases = in_range + out_of_range
        texts = [encode(x, h) for x, h in all_cases]

        # Confirm disabling liga leaves the raw input sequence unreduced.
        sample_text = encode(f.contact_boundary, 0)
        assert len(shape_hb(sample_text, {'liga': False})) == len(sample_text)

        # Check HarfBuzz against model.decide on every case.
        hb_gids = []
        counts = {'accept': 0, 'reject': 0, 'unsupported': 0}
        for (x, h), text in zip(all_cases, texts):
            gids = shape_hb(text)
            assert len(gids) == 1, (x, h, [names[g] for g in gids])
            actual = names[gids[0]]
            expected = decide(f, x, h)
            assert actual == expected, (x, h, actual, expected)
            counts[actual] += 1
            hb_gids.append(gids)

        # Check native C oracle (P_TryMove) on every in-range case.
        native_bin = compile_native(tmp)
        stdin_data = ''.join(f'{x} {h}\n' for x, h in in_range)
        proc = subprocess.run(
            [str(native_bin), str(wad_path)],
            input=stdin_data,
            text=True,
            capture_output=True,
            check=True,
            timeout=120,
        )
        native_lines = proc.stdout.splitlines()
        assert len(native_lines) == len(in_range), (len(native_lines), len(in_range))
        for (x, h), raw in zip(in_range, native_lines):
            assert raw in ('0', '1'), (x, h, raw)
            native_result = 'accept' if raw == '1' else 'reject'
            expected = decide(f, x, h)
            assert native_result == expected, (x, h, native_result, expected)

        # Verify key boundary transitions explicitly.
        assert decide(f, f.contact_boundary, 0) == 'accept'
        assert decide(f, f.contact_boundary + 1, 0) == 'reject'
        assert decide(f, f.contact_boundary + 1, f.player_height - 1) == 'reject'
        assert decide(f, f.contact_boundary + 1, f.player_height) == 'accept'
        assert decide(f, f.max_x, f.max_ceiling) == 'accept'
        assert decide(f, f.min_x - 1, f.max_ceiling) == 'unsupported'
        assert decide(f, f.max_x + 1, f.max_ceiling) == 'unsupported'
        assert decide(f, f.contact_boundary, f.max_ceiling + 1) == 'unsupported'

        print(
            f'PASS: reproducible font ({font_path.stat().st_size} bytes, {len(names)} glyphs); '
            f'fixture x=[{f.min_x}, {f.max_x}] contact={f.contact_boundary} '
            f'height=[0, {f.max_ceiling}] player_height={f.player_height}'
        )
        print(
            f'PASS: HarfBuzz matches model on {len(all_cases)} cases '
            f'(accept={counts["accept"]}, reject={counts["reject"]}, '
            f'unsupported={counts["unsupported"]}); liga=0 stays unreduced'
        )
        print(f'PASS: native DOOM P_TryMove matches model and HarfBuzz on {len(in_range)} in-range cases')

        # CoreText direct shaping check on macOS.
        if os.uname().sysname == 'Darwin':
            swift_file = tmp / 'coretext.swift'
            inputs_file = tmp / 'inputs.txt'
            swift_file.write_text(CORETEXT_SWIFT)
            inputs_file.write_text('\n'.join(texts) + '\n')
            env = os.environ.copy()
            env.setdefault('CLANG_MODULE_CACHE_PATH', str(tmp / 'swift-cache'))
            ct_proc = subprocess.run(
                ['swift', str(swift_file), str(font_path), str(inputs_file)],
                env=env,
                text=True,
                capture_output=True,
                check=True,
                timeout=120,
            )
            ct_lines = ct_proc.stdout.splitlines()
            assert len(ct_lines) == len(all_cases), (len(ct_lines), len(all_cases))
            for (x, h), line, expected_gids in zip(all_cases, ct_lines, hb_gids):
                actual_gids = [int(tok) for tok in line.split()]
                assert actual_gids == expected_gids, (x, h, actual_gids, expected_gids)
            print(f'PASS: CoreText matches HarfBuzz glyph IDs on all {len(all_cases)} cases')


if __name__ == '__main__':
    run()
