#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""End-to-end verification for the complete playable FOOM E1M1 COLRv0 font.

Verifies:
  1. Deterministic byte-identical font build (SHA-256 match).
  2. HarfBuzz vs Apple CoreText 100% identical glyph IDs AND advance positions
     across all key milestones of the 77-tick E1M1 playthrough + player death.
  3. Total shaped line advance equals exactly 1024 font units on every prefix
     (0..77) of the full playthrough.
  4. Offscreen CoreText COLRv0 bitmap rendering assertions (non-blank colors,
     distinct pixel changes for movement, closed vs open door, door raising,
     pistol ready vs muzzle flash, alive vs dead enemy, uncollected vs collected
     pickups, victory banner, death banner).
  5. Monochrome fallback outlines present in `glyf` (no solid black boxes for
     status screen tints).
  6. Font size, glyph count, build time, and HarfBuzz/CoreText shaping latency
     benchmarks at 77, 500, 1000, and 2000 ticks.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from fontTools.ttLib import TTFont
import uharfbuzz as hb

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build as build_mod
import render as render_mod
import test_sim
import world as world_mod

# Swift helper for BOTH glyph ID + advance verification AND offscreen RGBA bitmap rendering
_SWIFT_SOURCE = r'''
import Foundation
import CoreText
import CoreGraphics
import ImageIO
import UniformTypeIdentifiers

struct ShapeResult: Codable {
    let ids: [UInt16]
    let advances: [Double]
    let count: Int
    let ms: Double
    let totalAdvance: Double
}

struct BitmapStats: Codable {
    let label: String
    let width: Int
    let height: Int
    let nontransparent: Int
    let uniqueColors: Int
    let pngPath: String?
}

let mode = CommandLine.arguments[1]
let fontPath = CommandLine.arguments[2]
let jsonPath = CommandLine.arguments[3]

guard let provider = CGDataProvider(filename: fontPath),
      let cgFont = CGFont(provider) else {
    fputs("Failed to load font: \(fontPath)\n", stderr)
    exit(2)
}

let rawData = try Data(contentsOf: URL(fileURLWithPath: jsonPath))

if mode == "shape" {
    let texts = try JSONDecoder().decode([String].self, from: rawData)
    let repeats = Int(ProcessInfo.processInfo.environment["CT_REPEATS"] ?? "1") ?? 1
    let onlyTail = Int(ProcessInfo.processInfo.environment["CT_ONLY_TAIL"] ?? "0") ?? 0
    let ctFont = CTFontCreateWithGraphicsFont(cgFont, 1024, nil, nil)
    var results: [ShapeResult] = []
    for text in texts {
        var times: [Double] = []
        var lastIds: [UInt16] = []
        var lastAdvs: [Double] = []
        var totalAdv: Double = 0
        var totalCount = 0
        for _ in 0..<repeats {
            let attr = NSAttributedString(
                string: text,
                attributes: [NSAttributedString.Key(kCTFontAttributeName as String): ctFont]
            )
            let t0 = DispatchTime.now().uptimeNanoseconds
            let line = CTLineCreateWithAttributedString(attr)
            let t1 = DispatchTime.now().uptimeNanoseconds
            times.append(Double(t1 - t0) / 1_000_000.0)
            var ids: [UInt16] = []
            var advs: [Double] = []
            var sumAdv: Double = 0
            for item in CTLineGetGlyphRuns(line) as NSArray {
                let run = item as! CTRun
                let n = CTRunGetGlyphCount(run)
                var glyphs = [CGGlyph](repeating: 0, count: n)
                var advances = [CGSize](repeating: .zero, count: n)
                CTRunGetGlyphs(run, CFRange(location: 0, length: 0), &glyphs)
                CTRunGetAdvances(run, CFRange(location: 0, length: 0), &advances)
                for i in 0..<n {
                    ids.append(UInt16(glyphs[i]))
                    let ax = Double(advances[i].width)
                    advs.append(ax)
                    sumAdv += ax
                }
            }
            totalCount = ids.count
            totalAdv = sumAdv
            if onlyTail > 0 && ids.count > onlyTail {
                lastIds = Array(ids.suffix(onlyTail))
                lastAdvs = Array(advs.suffix(onlyTail))
            } else {
                lastIds = ids
                lastAdvs = advs
            }
        }
        times.sort()
        results.append(ShapeResult(
            ids: lastIds,
            advances: lastAdvs,
            count: totalCount,
            ms: times[times.count / 2],
            totalAdvance: totalAdv
        ))
    }
    let out = try JSONEncoder().encode(results)
    print(String(data: out, encoding: .utf8)!)
} else if mode == "render" {
    struct RenderReq: Codable {
        let label: String
        let text: String
        let rawPath: String
        let pngPath: String?
    }
    let reqs = try JSONDecoder().decode([RenderReq].self, from: rawData)
    // 1:1 font unit scale: viewport is 1024x640, padded slightly for safety
    let width = 1044
    let height = 660
    let ctFont = CTFontCreateWithGraphicsFont(cgFont, 1024, nil, nil)
    let cs = CGColorSpaceCreateDeviceRGB()
    var stats: [BitmapStats] = []
    for req in reqs {
        var pixels = [UInt8](repeating: 0, count: width * height * 4)
        var ctxOut: CGContext? = nil
        pixels.withUnsafeMutableBytes { raw in
            let ctx = CGContext(
                data: raw.baseAddress,
                width: width,
                height: height,
                bitsPerComponent: 8,
                bytesPerRow: width * 4,
                space: cs,
                bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
            )!
            ctx.textPosition = CGPoint(x: 10, y: 10)
            let attr = NSAttributedString(
                string: req.text,
                attributes: [NSAttributedString.Key(kCTFontAttributeName as String): ctFont]
            )
            let line = CTLineCreateWithAttributedString(attr)
            CTLineDraw(line, ctx)
            if let pngPath = req.pngPath, let img = ctx.makeImage() {
                let url = URL(fileURLWithPath: pngPath) as CFURL
                if let dest = CGImageDestinationCreateWithURL(url, UTType.png.identifier as CFString, 1, nil) {
                    CGImageDestinationAddImage(dest, img, nil)
                    CGImageDestinationFinalize(dest)
                }
            }
            ctxOut = ctx
        }
        _ = ctxOut
        try Data(pixels).write(to: URL(fileURLWithPath: req.rawPath))
        var nz = 0
        var colors = Set<UInt32>()
        for i in stride(from: 0, to: pixels.count, by: 4) {
            if pixels[i + 3] != 0 {
                nz += 1
                let c = (UInt32(pixels[i]) << 24) | (UInt32(pixels[i + 1]) << 16)
                      | (UInt32(pixels[i + 2]) << 8) | UInt32(pixels[i + 3])
                colors.insert(c)
            }
        }
        stats.append(BitmapStats(
            label: req.label,
            width: width,
            height: height,
            nontransparent: nz,
            uniqueColors: colors.count,
            pngPath: req.pngPath
        ))
    }
    let out = try JSONEncoder().encode(stats)
    print(String(data: out, encoding: .utf8)!)
} else {
    fputs("Unknown mode: \(mode)\n", stderr)
    exit(2)
}
'''


def _shape_hb(hb_font: hb.Font, text: str) -> tuple[list[int], list[float], float]:
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    t0 = time.perf_counter()
    hb.shape(hb_font, buf)
    ms = (time.perf_counter() - t0) * 1000.0
    ids = [info.codepoint for info in buf.glyph_infos]
    advs = [float(pos.x_advance) for pos in buf.glyph_positions]
    return ids, advs, ms


def _run_swift_json(bin_path: Path, mode: str, ttf_path: Path, payload, env_extra: dict[str, str] | None = None):
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as tf:
        json.dump(payload, tf)
        json_path = Path(tf.name)
    env = dict(__import__('os').environ)
    if env_extra:
        env.update(env_extra)
    try:
        proc = subprocess.run(
            [str(bin_path), mode, str(ttf_path), str(json_path)],
            capture_output=True, text=True, check=True, env=env,
        )
    finally:
        json_path.unlink(missing_ok=True)
    return json.loads(proc.stdout)


def _pixel_diff(raw_a: bytes, raw_b: bytes, width: int, height: int, region: tuple[int, int, int, int] | None = None) -> int:
    """Count differing RGBA pixels between two CoreGraphics buffers.

    `region` is (x0, y0_bottom, x1, y1_bottom) in font/CoreGraphics coordinates
    (with the +10 padding offset already applied).
    """
    if region is None:
        x0, y0, x1, y1 = 0, 0, width, height
    else:
        rx0, ry0, rx1, ry1 = region
        x0, y0, x1, y1 = 10 + rx0, 10 + ry0, 10 + rx1, 10 + ry1
    diff = 0
    # CGContext buffer is top-down row order: row 0 is top (y = height - 1)
    for gy in range(max(0, y0), min(height, y1)):
        row_idx = height - 1 - gy
        base = row_idx * width * 4
        for gx in range(max(0, x0), min(width, x1)):
            p = base + gx * 4
            if raw_a[p:p + 4] != raw_b[p:p + 4]:
                diff += 1
    return diff


def _avg_rgb(raw: bytes, width: int, height: int, region: tuple[int, int, int, int]) -> tuple[float, float, float]:
    rx0, ry0, rx1, ry1 = region
    x0, y0, x1, y1 = 10 + rx0, 10 + ry0, 10 + rx1, 10 + ry1
    sr = sg = sb = cnt = 0
    for gy in range(max(0, y0), min(height, y1)):
        row_idx = height - 1 - gy
        base = row_idx * width * 4
        for gx in range(max(0, x0), min(width, x1)):
            p = base + gx * 4
            if raw[p + 3] > 0:
                sr += raw[p]
                sg += raw[p + 1]
                sb += raw[p + 2]
                cnt += 1
    if cnt == 0:
        return (0.0, 0.0, 0.0)
    return (sr / cnt, sg / cnt, sb / cnt)


def _find_death_cmds(w: world_mod.E1M1World) -> str:
    nav_d1, h_d1 = test_sim._nav_cmds(w, w.spawn_cell, world_mod.START_HEADING, 'c20', allow_doors=False)
    turn_d1 = test_sim._shortest_turn(h_d1, w.door_cells['d1']['c20'])
    seq = nav_d1 + turn_d1 + 'u.w' + ('.' * 55)
    assert w.run(seq)[12] == 'hp_0', f'Expected death state hp_0, got {w.run(seq)}'
    return seq


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dump-pngs', type=Path, default=None, help='optional dir to save milestone PNGs')
    args = parser.parse_args()

    w = world_mod.E1M1World()
    full_cmds, events = test_sim.find_full_playthrough(w)
    death_cmds = _find_death_cmds(w)
    assert len(full_cmds) == 77, f'Expected 77-tick playthrough, got {len(full_cmds)}'
    # Same winning route with 35 extra idle inputs before the exit switch:
    # 112 inputs total -> floor(112 / 35) = 3 seconds -> TIME overlay 0:03.
    delayed_win_cmds = full_cmds[:-1] + ('.' * 35) + 'u'
    st_delayed = w.run(delayed_win_cmds)
    assert len(delayed_win_cmds) == 112 and st_delayed[0] == 'c_win' and st_delayed[12] != 'hp_0'
    assert st_delayed[14] == 'ts_3', f'Expected ts_3 for 112 inputs, got {st_delayed[14]}'

    # Regression check (Bug 1): every pose (cell x 8 headings) has 32/32 non-empty columns
    # and no waypoint is within 4 units of any linedef.
    import wad as wad_mod
    rc = render_mod.E1M1Raycaster(w.wad)
    empty_poses = []
    for c in w.cells:
        md = min(wad_mod._point_to_seg_dist(c.x, c.y, *w.wad.linedef_coords(ld)) for ld in w.wad.linedefs)
        assert md >= 4.0, f'Waypoint {c.id} ({c.x}, {c.y}) is too close to linedef: {md:.2f}'
        for h in range(world_mod.NUM_HEADINGS):
            cols, _ = rc.cast_pose(c.x, c.y, h)
            if any(not col[0] for col in cols):
                empty_poses.append((c.id, h))
    assert not empty_poses, f'Empty wall columns found in poses: {empty_poses[:10]}'
    print(f'  PASS: All {len(w.cells) * world_mod.NUM_HEADINGS} poses have 32/32 non-empty wall columns and >= 4u linedef clearance.')

    # Regression check: enemy overlay ink must never spill into a raycast column
    # that is closer than the enemy's depth (per-column depth clipping).
    assets = render_mod.RenderAssets(w)
    _layer_rects: dict[str, list[tuple[int, int, int, int]]] = {}

    def _ink_rects(glyph_name: str) -> list[tuple[int, int, int, int]]:
        coords = getattr(assets.glyf[glyph_name], 'coordinates', ())
        rects = []
        for i in range(0, len(coords), 4):
            pts = coords[i:i + 4]
            xs = [p[0] + render_mod.VIEW_W for p in pts]
            ys = [p[1] for p in pts]
            rects.append((min(xs), min(ys), max(xs), max(ys)))
        return rects

    checked_occurrences = 0
    for (cid, h), ev_map in sorted(assets.pose_enemy_vis.items()):
        dists = assets.pose_hit_dists[(cid, h)]
        cell = w.cell_by_id[cid]
        for eid, (sig, _gate) in ev_map.items():
            e = w.enemy_by_id[eid]
            depth, _lat = render_mod._world_to_camera(cell.x, cell.y, h, e.x, e.y)
            kind = build_mod._enemy_sprite_kind(eid)
            for vis_kind in ('alive', 'wind', 'pain', 'atk', 'dead'):
                gname = assets.enemy_overlays[(kind, vis_kind, *sig)]
                if gname == 'blank':
                    continue
                checked_occurrences += 1
                for layer_name, _color in assets.colr.get(gname, []):
                    if layer_name not in _layer_rects:
                        _layer_rects[layer_name] = _ink_rects(layer_name)
                    for x0, _y0, x1, _y1 in _layer_rects[layer_name]:
                        col_lo = max(0, int(x0 // render_mod.COL_W))
                        col_hi = min(render_mod.NUM_COLS - 1, int((x1 - 1) // render_mod.COL_W))
                        for col in range(col_lo, col_hi + 1):
                            assert dists[col] >= depth - 1.0, (
                                f'Enemy overlay {gname} at pose {(cid, h)} ({eid}) inks column {col} '
                                f'(hit_dist={dists[col]:.1f} < depth={depth:.1f} - 1.0)'
                            )
    print(
        f'  PASS: {checked_occurrences} enemy overlay occurrences across {len(assets.pose_enemy_vis)} poses '
        f'respect per-column depth clipping.'
    )

    with tempfile.TemporaryDirectory(prefix='foom-e1m1-font-') as td:
        td_path = Path(td)
        ttf_a = td_path / 'foom_e1m1_a.ttf'
        ttf_b = td_path / 'foom_e1m1_b.ttf'

        # 1. Deterministic byte-identical build check
        stats_a = build_mod.build_playable_font(ttf_a, world=w)
        stats_b = build_mod.build_playable_font(ttf_b, world=w)
        sha_a = hashlib.sha256(ttf_a.read_bytes()).hexdigest()
        sha_b = hashlib.sha256(ttf_b.read_bytes()).hexdigest()
        assert sha_a == sha_b, f'Non-deterministic build: {sha_a} != {sha_b}'
        print('=== Build Stats ===')
        print(json.dumps(stats_a, indent=2))
        print(f'  PASS: Deterministic reproducible build (SHA-256={sha_a[:16]}...)')

        # Sanity-check tables: COLR, CPAL, GSUB (`liga`), glyf fallback
        tt = TTFont(ttf_a)
        glyph_order = tt.getGlyphOrder()
        assert 'COLR' in tt and 'CPAL' in tt and 'GSUB' in tt
        feat_tags = [fr.FeatureTag for fr in tt['GSUB'].table.FeatureList.FeatureRecord]
        assert feat_tags == ['liga'], f'Expected feature [liga], got {feat_tags}'
        glyf = tt['glyf']
        # Column glyphs must have non-empty fallback outlines
        col_glyphs = [g for g in glyph_order if g.startswith('col_')]
        assert all(glyf[g].numberOfContours > 0 for g in col_glyphs), 'Empty column fallback outline'
        # Death & victory banners must NOT have full-viewport solid tint rectangle in fallback glyf
        dead_g = glyf['ov_hp_0_dead']
        assert dead_g.numberOfContours > 0
        # Full tint covers [-1024..0] x [128..640]; fallback should be much narrower than full 1024
        assert not (dead_g.xMin == -1024 and dead_g.xMax == 0 and dead_g.yMax == 640), (
            'Death tint leaked into monochrome fallback glyf!'
        )
        # Bug 4: verify every ov_hp_{v}_{phase} fallback outline covers HP bar + pistol bounds
        for v in range(1, world_mod.MAX_HP + 1):
            for phase in ('ready', 'fire', 'cool'):
                ov_g = glyf[f'ov_hp_{v}_{phase}']
                assert ov_g.numberOfContours > 0, f'Empty fallback contour on ov_hp_{v}_{phase}'
                assert ov_g.xMin <= -1000 and ov_g.yMin <= 32, f'ov_hp_{v}_{phase} missing HP bar bounds'
        # Victory HUD overlays keep HUD bounds, stay non-empty, and carry no full-viewport tint
        for v in range(1, world_mod.MAX_HP + 1):
            win_g = glyf[f'ov_hp_{v}_win']
            assert win_g.numberOfContours > 0, f'Empty fallback contour on ov_hp_{v}_win'
            assert win_g.xMin <= -1000 and win_g.yMin <= 32, f'ov_hp_{v}_win missing HUD bounds'
            assert not (win_g.xMin == -1024 and win_g.xMax == 0 and win_g.yMax == 640), (
                f'Full-viewport tint leaked into ov_hp_{v}_win fallback!'
            )
            assert win_g.xMax < 0, f'ov_hp_{v}_win fallback spans full viewport width'
        # Results screen overlays: all 24 ov_win_stats_i{I}_k{K} glyphs exist with
        # non-empty fallback contours (no tint rect) and distinct COLRv0 layer geometry.
        colr_layers = tt['COLR'].ColorLayers
        win_stat_names = [f'ov_win_stats_i{i}_k{k}' for i in range(4) for k in range(6)]
        win_stat_geom: dict[tuple, str] = {}
        for name in win_stat_names:
            assert name in glyph_order, f'Missing results overlay glyph {name}'
            g = glyf[name]
            assert g.numberOfContours > 0, f'Empty fallback outline on {name}'
            assert not (g.xMin == -1024 and g.xMax == 0 and g.yMax == 640), (
                f'Tint rect leaked into monochrome fallback glyf of {name}'
            )
            layers = colr_layers.get(name, [])
            assert layers, f'Missing COLRv0 layers on {name}'
            assert any(ly.colorID == render_mod.C_TINT_WIN for ly in layers), (
                f'{name} missing green C_TINT_WIN backdrop layer'
            )
            geom = tuple((ly.colorID, tuple(glyf[ly.name].coordinates)) for ly in layers)
            assert geom not in win_stat_geom, (
                f'{name} has identical COLRv0 geometry to {win_stat_geom.get(geom)}'
            )
            win_stat_geom[geom] = name
        assert len(win_stat_geom) == 24, f'Expected 24 distinct results overlays, got {len(win_stat_geom)}'

        # Dynamic TIME overlays: one zero-advance M:SS glyph per input-tick second.
        time_names = [f'ov_time_{sec}' for sec in range(world_mod.MAX_TIME_SECONDS + 1)]
        assert len(time_names) == 293, f'Expected 293 TIME overlays, got {len(time_names)}'
        for name in time_names:
            assert name in glyph_order, f'Missing results TIME overlay glyph {name}'
            assert glyf[name].numberOfContours > 0, f'Empty fallback outline on {name}'
            assert colr_layers.get(name), f'Missing COLRv0 layers on {name}'
        # '0:02' (77 inputs) and '0:03' (112 inputs) must differ geometrically.
        assert glyf['ov_time_2'].coordinates != glyf['ov_time_3'].coordinates

        # Audit ResolveWinStats subtables: every (items, kills) combination maps to
        # the matching ov_win_stats_i{I}_k{K} glyph.
        liga_indices = tt['GSUB'].table.FeatureList.FeatureRecord[0].Feature.LookupListIndex
        assert len(liga_indices) == 13, f'Expected 13 liga lookups, got {len(liga_indices)}'
        lookups_list = tt['GSUB'].table.LookupList.Lookup
        resolve_win_lk = lookups_list[liga_indices[4]]
        win_stat_map: dict[tuple[int, int], str] = {}
        for st_sub in resolve_win_lk.SubTable:
            inner = getattr(st_sub, 'ExtSubTable', st_sub)
            if inner.BacktrackCoverage[-1].glyphs != ['pose_win']:
                continue
            inp_glyphs = list(inner.InputCoverage[0].glyphs)
            assert inp_glyphs, 'Empty ResolveWinStats input coverage'
            items_count = int(inp_glyphs[0].split('_')[-1], 2).bit_count()
            assert all(
                int(g.split('_')[-1], 2).bit_count() == items_count for g in inp_glyphs
            ), f'Mixed item counts in ResolveWinStats input: {inp_glyphs}'
            la_covs = inner.LookAheadCoverage
            assert len(la_covs) == 6, f'Expected 6 lookahead slots, got {len(la_covs)}'
            kills_count = 0
            for i in range(5):
                eid = f'e{i + 1}'
                la_glyphs = set(la_covs[1 + i].glyphs)
                if la_glyphs == {f'{eid}_dead'}:
                    kills_count += 1
                else:
                    assert f'{eid}_dead' not in la_glyphs, (
                        f'Unexpected mixed dead/alive lookahead for {eid}: {sorted(la_glyphs)[:4]}'
                    )
                    assert la_glyphs, f'Empty alive lookahead for {eid}'
            helper_idx = inner.SubstLookupRecord[0].LookupListIndex
            helper_lk = lookups_list[helper_idx]
            helper_sub = getattr(helper_lk.SubTable[0], 'ExtSubTable', helper_lk.SubTable[0])
            assert type(helper_sub).__name__ == 'SingleSubst', (
                f'Expected SingleSubst helper, got {type(helper_sub).__name__}'
            )
            mapping = helper_sub.mapping
            targets = {mapping[g] for g in inp_glyphs}
            assert len(targets) == 1, f'Inconsistent targets in ResolveWinStats helper: {targets}'
            key = (items_count, kills_count)
            target = next(iter(targets))
            if key in win_stat_map:
                assert win_stat_map[key] == target, (
                    f'Conflicting ResolveWinStats targets for {key}: '
                    f'{win_stat_map[key]!r} vs {target!r}'
                )
            else:
                win_stat_map[key] = target
        assert len(win_stat_map) == 24, f'Expected 24 ResolveWinStats combos, got {len(win_stat_map)}'
        assert len(resolve_win_lk.SubTable) == 128, (
            f'Expected 4*32=128 ResolveWinStats subtables, got {len(resolve_win_lk.SubTable)}'
        )
        for items_count in range(4):
            for kills_count in range(6):
                key = (items_count, kills_count)
                expected = f'ov_win_stats_i{items_count}_k{kills_count}'
                assert win_stat_map.get(key) == expected, (
                    f'ResolveWinStats {key} -> {win_stat_map.get(key)!r}, expected {expected!r}'
                )

        # Confirm ResolvePickups never matches results overlays (inputs are raw pk_* only)
        resolve_pk_lk = lookups_list[liga_indices[5]]
        win_stat_set = set(win_stat_names)
        for st_sub in resolve_pk_lk.SubTable:
            inner = getattr(st_sub, 'ExtSubTable', st_sub)
            for cov in inner.InputCoverage:
                overlap = win_stat_set & set(cov.glyphs)
                assert not overlap, f'ResolvePickups input coverage includes {sorted(overlap)[:3]}'

        # Audit ResolveTime: one pose_win-gated rule maps every ts_N state to ov_time_N.
        resolve_time_lk = lookups_list[liga_indices[10]]
        assert len(resolve_time_lk.SubTable) == 1, 'Expected single ResolveTime rule'
        time_inner = getattr(resolve_time_lk.SubTable[0], 'ExtSubTable', resolve_time_lk.SubTable[0])
        assert time_inner.BacktrackCoverage[-1].glyphs == ['pose_win']
        assert set(time_inner.InputCoverage[0].glyphs) == set(w.lane_states()[14])
        time_helper_idx = time_inner.SubstLookupRecord[0].LookupListIndex
        time_helper = lookups_list[time_helper_idx]
        time_sub = getattr(time_helper.SubTable[0], 'ExtSubTable', time_helper.SubTable[0])
        assert type(time_sub).__name__ == 'SingleSubst'
        for sec in range(world_mod.MAX_TIME_SECONDS + 1):
            assert time_sub.mapping[f'ts_{sec}'] == f'ov_time_{sec}', (
                f'ResolveTime ts_{sec} -> {time_sub.mapping.get(f"ts_{sec}")!r}'
            )
        # BlankTimer clears both timer state lanes on non-results screens.
        blank_timer_lk = lookups_list[liga_indices[11]]
        blank_sub = getattr(blank_timer_lk.SubTable[0], 'ExtSubTable', blank_timer_lk.SubTable[0])
        assert type(blank_sub).__name__ == 'SingleSubst'
        assert all(blank_sub.mapping[s] == 'blank' for s in w.lane_states()[13] + w.lane_states()[14])

        # Bug 4: audit ResolveHP covers 100% of poses for every alive HP state and phase
        resolve_hp_lk = lookups_list[liga_indices[9]]
        all_pose_names = {f'pose_{c.id}_h{h}' for c in w.cells for h in range(world_mod.NUM_HEADINGS)}
        covered_poses = set()
        for st_sub in resolve_hp_lk.SubTable:
            inner = getattr(st_sub, 'ExtSubTable', st_sub)
            if len(inner.BacktrackCoverage) == 11:
                covered_poses.update(inner.BacktrackCoverage[-1].glyphs)
        missing_poses = all_pose_names - covered_poses
        assert not missing_poses, f'ResolveHP missing poses: {sorted(missing_poses)[:10]}'
        print(
            f'  PASS: COLRv0 + CPAL + GSUB(liga) + monochrome fallback + 24 distinct results overlays '
            f'+ ResolveWinStats mapping + ResolveHP 100% pose coverage verified ({len(col_glyphs)} unique columns).'
        )

        # Compile Swift CoreText harness
        swift_src = td_path / 'ct_verify.swift'
        ct_bin = td_path / 'ct_verify'
        swift_src.write_text(_SWIFT_SOURCE, encoding='utf-8')
        subprocess.run(['swiftc', '-O', str(swift_src), '-o', str(ct_bin)], check=True)

        # Build HarfBuzz font
        hb_font = hb.Font(hb.Face(hb.Blob(ttf_a.read_bytes())))

        # 2. Define key milestones across the full 77-tick playthrough + death
        milestones: list[tuple[str, str]] = [
            ('spawn', ''),
            ('w1', 'w'),
            ('w1_idle2', 'w..'),
            ('w2', 'ww'),
            ('t03_pre_pk0', full_cmds[:3]),      # facing Health Bonus pk0 uncollected
            ('t04_got_pk0', full_cmds[:4]),      # collected pk0!
            ('t16_d1_closed', full_cmds[:16]),   # facing closed Door 1
            ('t17_d1_opening', full_cmds[:17]),  # pressing u -> Door 1 raising (o1)
            ('t18_d1_open', full_cmds[:18]),     # open Door 1 -> see E1 alive in next room!
            ('t19_fire_flash', full_cmds[:19]),  # pistol fire + muzzle flash + E1 pain
            ('t20_cool', full_cmds[:20]),        # pistol cool
            ('t22_e1_dead', full_cmds[:22]),     # E1 killed (dead corpse)
            ('t44_e2_dead', full_cmds[:44]),     # E2 killed in Zigzag room
            ('t54_pre_pk1', full_cmds[:54]),     # approaching Shells pk1 uncollected
            ('t55_got_pk1', full_cmds[:55]),     # collected Shells pk1 + ammo refill
            ('t57_shotgun_hit', full_cmds[:57]), # Door 2 open, Shotgun Guy e5 hit
            ('t59_e5_dead', full_cmds[:59]),     # Shotgun Guy dead
            ('t60_dark', full_cmds[:60]),        # Dark room
            ('t74_e4_dead', full_cmds[:74]),     # Exit room, E4 killed
            ('t76_exit_switch', full_cmds[:76]), # facing exit switch (hline 330)
            ('t77_win', full_cmds),              # Victory results screen (c_win, 0:02)
            ('t112_win_late', delayed_win_cmds), # Same win after 35 idle ticks (0:03)
            ('death_hp0', death_cmds),           # Player death (hp_0)
        ]

        # Exit switch overlay must be projected for the exit-cell west view and
        # the victory pose (which reuses that viewport before results overlay).
        sw_c61 = assets.pose_switch_overlays.get('pose_c61_h4')
        sw_win = assets.pose_switch_overlays.get('pose_win')
        assert sw_c61 and sw_c61 != 'blank', 'Missing exit switch overlay on pose_c61_h4'
        assert sw_win == sw_c61, f'pose_win switch overlay {sw_win!r} != pose_c61_h4 {sw_c61!r}'
        sw_colors = {cid for _layer, cid in assets.colr[sw_c61]}
        assert render_mod.C_RED in sw_colors and render_mod.C_GREEN in sw_colors, (
            f'Exit switch overlay missing red switch / green panel colors: {sw_colors}'
        )
        sw_boxes = [box for box, name in assets.switch_overlays.items() if name == sw_c61]
        assert sw_boxes, 'Exit switch overlay registration missing from switch_overlays'
        # Shotgun Guy (e5) overlay art must be registered and used in projected views.
        assert any(k[0] == 'shotgun' for k in assets.enemy_overlays), 'Missing Shotgun Guy overlays'
        print(
            f'  PASS: Exit switch overlay {sw_c61} registered for pose_c61_h4/pose_win '
            f'(box={sw_boxes}) and Shotgun Guy overlays present.'
        )

        # HarfBuzz vs CoreText 100% identical glyph IDs AND advance positions!
        print(f'\n=== HarfBuzz vs CoreText Exact Agreement ({len(milestones)} milestones) ===')
        m_texts = ['^' + cmds for _, cmds in milestones]
        ct_results = _run_swift_json(ct_bin, 'shape', ttf_a, m_texts)
        for (label, cmds), text, ct_r in zip(milestones, m_texts, ct_results):
            hb_ids, hb_advs, _ = _shape_hb(hb_font, text)
            ct_ids = ct_r['ids']
            ct_advs = ct_r['advances']
            assert hb_ids == ct_ids, (
                f'Glyph ID mismatch on {label}:\n'
                f'  HB tail: {[glyph_order[i] for i in hb_ids[-13:]]}\n'
                f'  CT tail: {[glyph_order[i] for i in ct_ids[-13:]]}'
            )
            assert len(hb_advs) == len(ct_advs) and all(abs(a - b) < 1e-6 for a, b in zip(hb_advs, ct_advs)), (
                f'Advance mismatch on {label}: HB={sum(hb_advs)} CT={sum(ct_advs)}'
            )
            assert abs(sum(hb_advs) - render_mod.VIEW_W) < 1e-6, (
                f'Expected total advance {render_mod.VIEW_W}, got {sum(hb_advs)} on {label}'
            )
            # Check output length = 15*t + 32 cols + 13 overlays = 15*t + 45
            exp_len = 15 * len(cmds) + 45
            assert len(hb_ids) == exp_len, f'{label}: expected {exp_len} glyphs, got {len(hb_ids)}'
            tail = [glyph_order[i] for i in hb_ids[-13:]]
            if label == 't77_win':
                ct_tail = [glyph_order[i] for i in ct_ids[-13:]]
                assert tail[3] == 'ov_win_stats_i2_k5', (
                    f'HarfBuzz t77_win Pk slot = {tail[3]!r}, expected ov_win_stats_i2_k5'
                )
                assert ct_tail[3] == 'ov_win_stats_i2_k5', (
                    f'CoreText t77_win Pk slot = {ct_tail[3]!r}, expected ov_win_stats_i2_k5'
                )
                assert tail[11] == 'blank' and tail[12] == 'ov_time_2', (
                    f't77_win timer slots = {tail[11]!r}/{tail[12]!r}, expected blank/ov_time_2'
                )
                assert ct_tail[11] == 'blank' and ct_tail[12] == 'ov_time_2', (
                    f'CoreText t77_win timer slots = {ct_tail[11]!r}/{ct_tail[12]!r}'
                )
                print('  PASS: t77_win emits ov_win_stats_i2_k5 + ov_time_2 (77 inputs) in HarfBuzz and CoreText.')
            if label == 't112_win_late':
                assert tail[12] == 'ov_time_3', (
                    f't112_win_late TIME slot = {tail[12]!r}, expected ov_time_3 (112 inputs)'
                )
                print('  PASS: t112_win_late emits ov_time_3 (112 inputs, +35 idle ticks) in HarfBuzz and CoreText.')
            if label == 't76_exit_switch':
                assert tail[11] == 'blank' and tail[12] == 'blank', (
                    f'Non-win timer slots must be blank: {tail[11]!r}/{tail[12]!r}'
                )
            print(f'  {label:16s} (t={len(cmds):2d}): len={len(hb_ids):4d} adv={sum(hb_advs):6.1f}  ov={tail}')
        print(f'  PASS: 100% identical glyph IDs & advances across all {len(milestones)} milestones!')

        # Verify ALL 78 prefixes (0..77) of the full playthrough in HarfBuzz
        for k in range(len(full_cmds) + 1):
            hb_ids, hb_advs, _ = _shape_hb(hb_font, '^' + full_cmds[:k])
            assert len(hb_ids) == 15 * k + 45
            assert abs(sum(hb_advs) - render_mod.VIEW_W) < 1e-6
            # Every column slot should be a col_* glyph
            col_slice = [glyph_order[i] for i in hb_ids[15 * k:15 * k + 32]]
            assert all(g.startswith('col_') for g in col_slice), f'Non-column at t={k}: {col_slice[:4]}'
        print(f'  PASS: All {len(full_cmds) + 1} playthrough prefixes shape cleanly to 32 columns + 13 overlays (adv=1024).')

        # 3. Offscreen CoreText COLRv0 bitmap rendering assertions
        print('\n=== CoreText Offscreen COLRv0 Bitmap Checks ===')
        png_dir = args.dump_pngs
        if png_dir is not None:
            png_dir.mkdir(parents=True, exist_ok=True)
        render_reqs = []
        raw_paths: dict[str, Path] = {}
        for label, cmds in milestones:
            raw_p = td_path / f'{label}.rgba'
            raw_paths[label] = raw_p
            png_p = str(png_dir / f'{label}.png') if png_dir is not None else None
            render_reqs.append({'label': label, 'text': '^' + cmds, 'rawPath': str(raw_p), 'pngPath': png_p})

        bm_stats = _run_swift_json(ct_bin, 'render', ttf_a, render_reqs)
        stats_by_label = {s['label']: s for s in bm_stats}
        raw_by_label = {label: p.read_bytes() for label, p in raw_paths.items()}
        bm_w = bm_stats[0]['width']
        bm_h = bm_stats[0]['height']

        for label, _ in milestones:
            st = stats_by_label[label]
            # Full viewport + HUD is 1024 x 640 = 655,360 pixels
            assert st['nontransparent'] >= 640000, f'{label}: too few opaque pixels ({st["nontransparent"]})'
            assert st['uniqueColors'] >= 6, f'{label}: too few distinct colors ({st["uniqueColors"]})'
        print(
            f'  PASS: All {len(milestones)} rendered bitmaps are non-blank & multi-color '
            f'(nontransparent={stats_by_label["spawn"]["nontransparent"]}, '
            f'colors={stats_by_label["spawn"]["uniqueColors"]}..{max(s["uniqueColors"] for s in bm_stats)}).'
        )

        # Specific visual difference assertions
        def check_diff(a: str, b: str, desc: str, region=None, min_px: int = 100) -> int:
            d = _pixel_diff(raw_by_label[a], raw_by_label[b], bm_w, bm_h, region=region)
            print(f'  {a:16s} vs {b:16s}: {d:7d} differing px  ({desc})')
            assert d >= min_px, f'Expected >= {min_px} differing pixels for {desc}, got {d}'
            return d

        check_diff('spawn', 'w1', 'spawn -> ^w forward step', region=(0, 128, 1024, 640))
        check_diff('w1', 'w2', '^w -> ^ww forward step', region=(0, 128, 1024, 640))
        # Discrete cell model note: ^w vs ^w.. has no momentum drift, so verify identical pose explicitly
        d_idle = _pixel_diff(raw_by_label['w1'], raw_by_label['w1_idle2'], bm_w, bm_h)
        print(f'  {"w1":16s} vs {"w1_idle2":16s}: {d_idle:7d} differing px  (discrete cell model: no momentum drift on ..)')
        assert d_idle == 0, f'Expected identical discrete cell pose for ^w vs ^w.., got {d_idle} diff px'

        check_diff('t16_d1_closed', 't17_d1_opening', 'Door 1 closed -> raising half-open', region=(0, 128, 1024, 640))
        check_diff('t16_d1_closed', 't18_d1_open', 'Door 1 closed -> open (next room + E1)', region=(0, 128, 1024, 640))
        check_diff('t18_d1_open', 't19_fire_flash', 'Pistol ready -> fire muzzle flash + E1 pain', region=(300, 128, 724, 420))
        check_diff('t19_fire_flash', 't20_cool', 'Pistol fire -> cool recoil recovery', region=(300, 128, 724, 420))
        check_diff('t18_d1_open', 't22_e1_dead', 'E1 alive -> dead corpse', region=(0, 128, 1024, 640))
        check_diff('t03_pre_pk0', 't04_got_pk0', 'Health Bonus pk0 uncollected -> collected', region=(0, 128, 1024, 640))
        check_diff('t54_pre_pk1', 't55_got_pk1', 'Shells pk1 uncollected -> collected + HUD ammo', region=(0, 0, 1024, 640))
        check_diff('t76_exit_switch', 't77_win', 'Exit switch room -> E1M1 CLEARED results screen', region=(0, 128, 1024, 640))
        check_diff('t77_win', 't112_win_late', 'TIME row 0:02 -> 0:03 after 35 extra input ticks', region=(760, 232, 940, 284))
        check_diff('t18_d1_open', 'death_hp0', 'Alive -> DEAD banner', region=(0, 128, 1024, 640))
        check_diff('t74_e4_dead', 't76_exit_switch', 'Turn to face exit switch panel', region=(400, 180, 620, 400), min_px=500)
        check_diff('t57_shotgun_hit', 't59_e5_dead', 'Shotgun Guy alive/pain -> dead corpse', region=(0, 128, 1024, 640), min_px=20)

        # Verify Death banner is distinctly RED and Victory banner is distinctly GREEN
        dead_rgb = _avg_rgb(raw_by_label['death_hp0'], bm_w, bm_h, (200, 260, 824, 500))
        win_rgb = _avg_rgb(raw_by_label['t77_win'], bm_w, bm_h, (100, 260, 924, 500))
        assert dead_rgb[0] > dead_rgb[1] * 1.5 and dead_rgb[0] > dead_rgb[2] * 1.5, f'DEAD banner not red: {dead_rgb}'
        assert win_rgb[1] > win_rgb[0] * 1.3 and win_rgb[1] > win_rgb[2] * 1.3, f'WIN banner not green: {win_rgb}'
        print(f'  PASS: Status banner tints verified (DEAD avg RGB={tuple(round(c,1) for c in dead_rgb)}, WIN avg RGB={tuple(round(c,1) for c in win_rgb)}).')

        # 4. Performance benchmarks (77, 500, 1000, 2000 ticks)
        print('\n=== Shaping Latency Benchmarks ===')
        bench_seqs = [
            (f'full_playthrough ({len(full_cmds)} ticks)', full_cmds),
            ('500 ticks', (full_cmds + '.' * 500)[:500]),
            ('1000 ticks', (full_cmds + '.' * 1000)[:1000]),
            ('2000 ticks', (full_cmds + '.' * 2000)[:2000]),
        ]
        bench_texts = ['^' + s for _, s in bench_seqs]
        ct_bench = _run_swift_json(ct_bin, 'shape', ttf_a, bench_texts, {'CT_REPEATS': '5', 'CT_ONLY_TAIL': '45'})
        for (label, cmds), text, ct_r in zip(bench_seqs, bench_texts, ct_bench):
            hb_times = []
            last_ids = []
            last_advs = []
            for _ in range(5):
                ids, advs, ms = _shape_hb(hb_font, text)
                hb_times.append(ms)
                last_ids = ids
                last_advs = advs
            hb_times.sort()
            hb_med = hb_times[len(hb_times) // 2]
            ct_med = ct_r['ms']
            assert last_ids[-45:] == ct_r['ids'], f'Tail mismatch on {label}'
            assert abs(sum(last_advs) - render_mod.VIEW_W) < 1e-6
            assert abs(ct_r['totalAdvance'] - render_mod.VIEW_W) < 1e-6
            print(f'  {label:28s}: HB={hb_med:6.2f} ms  CT={ct_med:6.2f} ms  out_glyphs={ct_r["count"]}')


if __name__ == '__main__':
    main()
