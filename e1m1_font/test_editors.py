#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""End-to-end editor verification for FOOM E1M1 (macOS NSTextView + HarfBuzz).

Verifies:
  1. Live character-by-character typing of the full 77-tick E1M1 playthrough
     into an unmodified offscreen AppKit NSTextView (macOS TextEdit's engine),
     using process-scoped CTFontManagerRegisterFontsForURL(.process).
  2. Visual assertions at key milestones:
     spawn (^), pre_pickup (t=3), move/pickup (^ewew, t=4), door1_closed (t=16),
     door1_open (t=18), fire_flash (t=19), enemy1_dead (t=22), exit_room (t=76),
     win (t=77), and death_hp0.
  3. Live editing resilience in NSTextView:
     - Backspace rollback t=19 -> t=18 -> t=16 (pixel-identical to typed)
     - Full clear (selectAll + delete) + fresh retype of t=77 (pixel-identical)
     - Paste of full 77-tick playthrough via private NSPasteboard (pixel-identical)
     - Player death (hp_0) distinct red death screen
  4. Cross-engine HarfBuzz parity:
     100% identical glyph IDs, total advance (1024.0), and COLRv0 layer counts
     against CoreText across every milestone, the full 77-tick playthrough,
     and death_hp0.
  5. Starter document generation & validation:
     - .rtf for macOS TextEdit (512 pt, FOOM E1M1 / FOOME1M1-Regular, text '^')
       also loaded back into NSTextView and verified pixel-identical to spawn.
     - .fodt for Linux/Windows LibreOffice Writer (512 pt, FOOM E1M1, text '^').
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

from fontTools.ttLib import TTFont
import uharfbuzz as hb

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build as build_mod
import render as render_mod
import test_sim
import world as world_mod

FAMILY_NAME = 'FOOM E1M1'
PS_NAME = 'FOOME1M1-Regular'
STARTER_PT = 512
STARTER_TEXT = '^'


def make_starter_rtf(ps_name: str = PS_NAME, size_pt: int = STARTER_PT, text: str = STARTER_TEXT) -> str:
    """Generate a TextEdit-ready RTF document referencing FOOM E1M1."""
    if not re.fullmatch(r'[A-Za-z0-9_.-]+', ps_name):
        raise ValueError(f'Unsafe PostScript name: {ps_name}')
    half_pt = size_pt * 2
    escaped = text.replace('\\', '\\\\').replace('{', '\\{').replace('}', '\\}')
    return (
        '{\\rtf1\\ansi\\ansicpg1252\\cocoartf2909\n'
        '\\cocoatextscaling0\\cocoaplatform0'
        f'{{\\fonttbl\\f0\\fnil\\fcharset0 {ps_name};}}\n'
        '{\\colortbl;\\red255\\green255\\blue255;\\red0\\green0\\blue0;}\n'
        '{\\*\\expandedcolortbl;;\\cssrgb\\c0\\c0\\c0;}\n'
        '\\paperw15840\\paperh12240\\margl720\\margr720\\margt720\\margb720\\vieww16000\\viewh12000\\viewkind0\n'
        '\\pard\\tx720\\tx1440\\pardirnatural\\partightenfactor0\n'
        f'\\f0\\fs{half_pt} \\cf2 {escaped}}}\n'
    )


def make_starter_fodt(family_name: str = FAMILY_NAME, size_pt: int = STARTER_PT, text: str = STARTER_TEXT) -> str:
    """Generate a LibreOffice Writer flat ODT (FODT) document referencing FOOM E1M1."""
    style_name = 'FoomE1M1'
    size_str = f'{size_pt}pt'
    esc_family = escape(family_name)
    esc_text = escape(text)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<office:document xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0"
 xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
 xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0"
 xmlns:dc="http://purl.org/dc/elements/1.1/"
 xmlns:meta="urn:oasis:names:tc:opendocument:xmlns:meta:1.0"
 xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0"
 office:version="1.3" office:mimetype="application/vnd.oasis.opendocument.text">
 <office:meta>
  <dc:title>{esc_family} ({size_str})</dc:title>
  <meta:generator>e1m1_font/test_editors.py</meta:generator>
 </office:meta>
 <office:font-face-decls>
  <style:font-face style:name="{style_name}" svg:font-family="&apos;{esc_family}&apos;" style:font-family-generic="swiss" style:font-pitch="variable"/>
 </office:font-face-decls>
 <office:styles>
  <style:default-style style:family="paragraph">
   <style:paragraph-properties fo:margin-top="0in" fo:margin-bottom="0in" fo:line-height="100%" style:writing-mode="lr-tb"/>
   <style:text-properties style:font-name="{style_name}" fo:font-family="&apos;{esc_family}&apos;" fo:font-size="{size_str}" style:font-name-asian="{style_name}" style:font-size-asian="{size_str}" style:font-name-complex="{style_name}" style:font-size-complex="{size_str}"/>
  </style:default-style>
  <style:style style:name="Standard" style:family="paragraph" style:class="text">
   <style:paragraph-properties fo:margin-top="0in" fo:margin-bottom="0in" fo:line-height="100%" fo:text-align="start" fo:hyphenate="false"/>
   <style:text-properties style:font-name="{style_name}" fo:font-family="&apos;{esc_family}&apos;" fo:font-size="{size_str}"/>
  </style:style>
 </office:styles>
 <office:automatic-styles>
  <style:style style:name="GamePara" style:family="paragraph" style:parent-style-name="Standard">
   <style:paragraph-properties fo:margin-top="0in" fo:margin-bottom="0in" fo:line-height="100%" fo:text-align="start" fo:hyphenate="false" fo:keep-together="always"/>
   <style:text-properties style:font-name="{style_name}" fo:font-family="&apos;{esc_family}&apos;" fo:font-size="{size_str}" style:font-name-asian="{style_name}" style:font-size-asian="{size_str}" style:font-name-complex="{style_name}" style:font-size-complex="{size_str}"/>
  </style:style>
  <style:page-layout style:name="pm1">
   <style:page-layout-properties fo:page-width="11in" fo:page-height="8.5in" style:print-orientation="landscape" fo:margin-top="0.5in" fo:margin-bottom="0.5in" fo:margin-left="0.5in" fo:margin-right="0.5in"/>
  </style:page-layout>
 </office:automatic-styles>
 <office:master-styles>
  <style:master-page style:name="Standard" style:page-layout-name="pm1"/>
 </office:master-styles>
 <office:body>
  <office:text>
   <text:p text:style-name="GamePara">{esc_text}</text:p>
  </office:text>
 </office:body>
</office:document>
"""


def _validate_rtf_text(rtf: str) -> None:
    assert rtf.startswith('{\\rtf1'), 'RTF missing header'
    depth = 0
    escaped = False
    for ch in rtf:
        if escaped:
            escaped = False
            continue
        if ch == '\\':
            escaped = True
        elif ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            assert depth >= 0, 'Unbalanced RTF closing brace'
    assert depth == 0, f'Unbalanced RTF braces (final depth={depth})'
    assert f'\\fcharset0 {PS_NAME};' in rtf, 'RTF missing FOOME1M1-Regular font table entry'
    assert f'\\fs{STARTER_PT * 2} ' in rtf, f'RTF missing 512 pt (\\fs{STARTER_PT * 2})'
    assert f'\\cf2 {STARTER_TEXT}' in rtf, 'RTF missing initial ^ seed'


def _validate_fodt_text(fodt: str) -> None:
    root = ET.fromstring(fodt)
    ns = {
        'office': 'urn:oasis:names:tc:opendocument:xmlns:office:1.0',
        'style': 'urn:oasis:names:tc:opendocument:xmlns:style:1.0',
        'text': 'urn:oasis:names:tc:opendocument:xmlns:text:1.0',
        'fo': 'urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0',
        'svg': 'urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0',
    }
    assert root.attrib[f'{{{ns["office"]}}}mimetype'] == 'application/vnd.oasis.opendocument.text'
    ff = root.find('.//style:font-face', ns)
    assert ff is not None
    assert ff.attrib[f'{{{ns["svg"]}}}font-family'] == f"'{FAMILY_NAME}'"
    tp = root.find('.//office:automatic-styles//style:text-properties', ns)
    assert tp is not None
    assert tp.attrib[f'{{{ns["fo"]}}}font-size'] == f'{STARTER_PT}pt'
    assert tp.attrib[f'{{{ns["fo"]}}}font-family'] == f"'{FAMILY_NAME}'"
    para = root.find('.//office:body/office:text/text:p', ns)
    assert para is not None and para.text == STARTER_TEXT


def _pixel_diff(raw_a: bytes, raw_b: bytes, width: int, height: int, region: tuple[int, int, int, int] | None = None) -> int:
    """Count differing RGBA pixels between two top-down NSBitmapImageRep buffers."""
    if region is None:
        return sum(
            1 for i in range(0, len(raw_a), 4)
            if raw_a[i:i + 4] != raw_b[i:i + 4]
        )
    x0, y0, x1, y1 = region
    diff = 0
    for y in range(max(0, y0), min(height, y1)):
        row = y * width * 4
        for x in range(max(0, x0), min(width, x1)):
            p = row + x * 4
            if raw_a[p:p + 4] != raw_b[p:p + 4]:
                diff += 1
    return diff


def _avg_rgb(raw: bytes, width: int, height: int, region: tuple[int, int, int, int]) -> tuple[float, float, float]:
    """Compute average RGB over a top-down region in NSBitmapImageRep coordinates."""
    x0, y0, x1, y1 = region
    sr = sg = sb = cnt = 0
    for y in range(max(0, y0), min(height, y1)):
        row = y * width * 4
        for x in range(max(0, x0), min(width, x1)):
            p = row + x * 4
            sr += raw[p]
            sg += raw[p + 1]
            sb += raw[p + 2]
            cnt += 1
    return (sr / cnt, sg / cnt, sb / cnt) if cnt else (0.0, 0.0, 0.0)


def _find_death_cmds(w: world_mod.E1M1World) -> str:
    nav_d1, h_d1 = test_sim._nav_cmds(w, w.spawn_cell, world_mod.START_HEADING, 'c20', allow_doors=False)
    turn_d1 = test_sim._shortest_turn(h_d1, w.door_cells['d1']['c20'])
    seq = nav_d1 + turn_d1 + 'u.w' + ('.' * 55)
    assert w.run(seq)[12] == 'hp_0', f'Expected hp_0, got {w.run(seq)}'
    return seq


def _shape_hb_with_layers(
    hb_font: hb.Font,
    glyph_order: list[str],
    colr_layer_by_name: dict[str, int],
    text: str,
) -> tuple[list[int], list[float], list[int], float]:
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    t0 = time.perf_counter()
    hb.shape(hb_font, buf)
    ms = (time.perf_counter() - t0) * 1000.0
    ids = [info.codepoint for info in buf.glyph_infos]
    advs = [float(pos.x_advance) for pos in buf.glyph_positions]
    layers = [colr_layer_by_name.get(glyph_order[gid], 0) for gid in ids]
    return ids, advs, layers, ms


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dump-pngs', type=Path, default=None, help='optional dir to save NSTextView PNGs')
    args = parser.parse_args()

    w = world_mod.E1M1World()
    full_cmds, _ = test_sim.find_full_playthrough(w)
    death_cmds = _find_death_cmds(w)
    assert len(full_cmds) == 77, f'Expected 77-tick playthrough, got {len(full_cmds)}'
    assert full_cmds[:4] == 'ewew', f'Expected first 4 cmds ewew, got {full_cmds[:4]!r}'

    # Note: full_cmds[:4] == 'ewew' IS the Health Bonus #31 pickup tick (t=4).
    # We also capture pre_pickup at t=3 (^ewe) to verify the pickup transition explicitly.
    milestones = [
        {'label': 'spawn', 'tick': 0},
        {'label': 'pre_pickup', 'tick': 3},
        {'label': 'move', 'tick': 4},
        {'label': 'pickup', 'tick': 4},
        {'label': 'door1_closed', 'tick': 16},
        {'label': 'door1_open', 'tick': 18},
        {'label': 'fire_flash', 'tick': 19},
        {'label': 'enemy1_dead', 'tick': 22},
        {'label': 'exit_room', 'tick': 76},
        {'label': 'win', 'tick': 77},
    ]

    # Build starter RTF and FODT documents and validate their structure
    rtf_content = make_starter_rtf()
    fodt_content = make_starter_fodt()
    _validate_rtf_text(rtf_content)
    _validate_fodt_text(fodt_content)
    print('=== Starter Documents ===')
    print(f'  PASS: .rtf valid ({len(rtf_content)} bytes, {PS_NAME}, {STARTER_PT} pt, text={STARTER_TEXT!r})')
    print(f'  PASS: .fodt valid ({len(fodt_content)} bytes, {FAMILY_NAME}, {STARTER_PT} pt, text={STARTER_TEXT!r})')

    with tempfile.TemporaryDirectory(prefix='foom-e1m1-editor-') as td:
        td_path = Path(td)
        ttf_path = td_path / 'foom_e1m1.ttf'
        rtf_path = td_path / 'FOOM_E1M1.rtf'
        fodt_path = td_path / 'FOOM_E1M1.fodt'
        snap_dir = args.dump_pngs if args.dump_pngs is not None else td_path / 'snaps'
        snap_dir.mkdir(parents=True, exist_ok=True)
        raw_dir = td_path / 'raw'
        raw_dir.mkdir(parents=True, exist_ok=True)

        rtf_path.write_text(rtf_content, encoding='utf-8')
        fodt_path.write_text(fodt_content, encoding='utf-8')

        # Build playable TTF in temp directory (never committed)
        stats = build_mod.build_playable_font(ttf_path, world=w)
        print(f'\n=== Built Temporary Font ===')
        print(f'  bytes={stats["font_bytes"]}  glyphs={stats["total_glyphs"]}  build={stats["build_seconds"]}s  ps={PS_NAME}')

        # Compile editor_test.swift into temp dir
        swift_src = HERE / 'editor_test.swift'
        swift_bin = td_path / 'editor_test'
        swift_env = dict(os.environ)
        swift_env.setdefault('CLANG_MODULE_CACHE_PATH', '/tmp/swift-cache')
        subprocess.run(
            ['swiftc', '-O', str(swift_src), '-o', str(swift_bin)],
            check=True,
            env=swift_env,
        )

        # Write config and run offscreen NSTextView harness
        cfg_path = td_path / 'config.json'
        cfg_path.write_text(json.dumps({
            'psName': PS_NAME,
            'familyName': FAMILY_NAME,
            'fontSize': float(STARTER_PT),
            'fullCmds': full_cmds,
            'deathCmds': death_cmds,
            'milestones': milestones,
            'outDir': str(raw_dir),
            'dumpPngs': args.dump_pngs is not None,
            'rtfPath': str(rtf_path),
        }), encoding='utf-8')

        t0 = time.perf_counter()
        proc = subprocess.run(
            [str(swift_bin), str(ttf_path), str(cfg_path)],
            capture_output=True, text=True, env=swift_env,
        )
        run_s = time.perf_counter() - t0
        if proc.returncode != 0:
            raise RuntimeError(
                f'editor_test failed (exit {proc.returncode}):\n'
                f'STDERR:\n{proc.stderr}\nSTDOUT:\n{proc.stdout}'
            )
        report = json.loads(proc.stdout)

        # Copy PNGs if requested
        if args.dump_pngs is not None:
            for snap in report['snapshots']:
                p = snap.get('pngPath')
                if p:
                    dst = args.dump_pngs / Path(p).name
                    if Path(p).resolve() != dst.resolve():
                        dst.write_bytes(Path(p).read_bytes())
            if report.get('rtfCheck') and report['rtfCheck']['snapshot'].get('pngPath'):
                p = report['rtfCheck']['snapshot']['pngPath']
                dst = args.dump_pngs / Path(p).name
                if Path(p).resolve() != dst.resolve():
                    dst.write_bytes(Path(p).read_bytes())

        print(f'\n=== Offscreen AppKit NSTextView Harness ({run_s:.2f}s) ===')
        assert report['registered'] is True
        assert report['resolvedPSName'] == PS_NAME
        assert report['resolvedFamilyName'] == FAMILY_NAME
        assert report['clearVerified'] is True
        assert report['pasteMethod'] == 'atomic_insertText'
        print(
            f'  PASS: Process-scoped registration -> {report["resolvedFamilyName"]} / '
            f'{report["resolvedPSName"]} (COLRv0: {report["colrBaseGlyphCount"]} base glyphs, '
            f'{report["colrTableBytes"]} bytes)'
        )

        # Load snapshot buffers
        snaps = {s['label']: s for s in report['snapshots']}
        raws = {lbl: Path(s['rawPath']).read_bytes() for lbl, s in snaps.items()}
        bm_w = report['snapshots'][0]['width']
        bm_h = report['snapshots'][0]['height']

        # 1. Verify every milestone snapshot is non-blank and multi-color
        print('\n=== Live Typing Milestone Snapshots (NSTextView @ 512 pt) ===')
        req_labels = [
            'spawn', 'pre_pickup', 'move', 'pickup', 'door1_closed',
            'door1_open', 'fire_flash', 'enemy1_dead', 'exit_room', 'win', 'death_hp0',
        ]
        for lbl in req_labels:
            s = snaps[lbl]
            # 512x320 viewport = 163,840 px inside 544x352 white-backed view
            assert s['nontransparent'] == bm_w * bm_h, f'{lbl}: unexpected alpha'
            assert s['nonwhite'] >= 150_000, f'{lbl}: viewport looks blank ({s["nonwhite"]} nonwhite px)'
            assert s['uniqueColors'] >= 8, f'{lbl}: too few colors ({s["uniqueColors"]})'
            print(f'  {lbl:14s}: len={s["textLen"]:3d}  nonwhite={s["nonwhite"]:6d}  colors={s["uniqueColors"]:4d}')

        # Verify state transitions differ in rendered NSTextView pixels
        print('\n=== Rendered State Transition Checks (NSTextView) ===')
        def check_diff(a: str, b: str, desc: str, min_px: int = 500, region=None) -> int:
            d = _pixel_diff(raws[a], raws[b], bm_w, bm_h, region=region)
            print(f'  {a:14s} vs {b:14s}: {d:6d} diff px  ({desc})')
            assert d >= min_px, f'Expected >= {min_px} diff px for {desc}, got {d}'
            return d

        check_diff('spawn', 'move', 'spawn (^) -> move (^ewew)')
        check_diff('pre_pickup', 'pickup', 'pre_pickup (t=3) -> Health Bonus collected (t=4)')
        check_diff('move', 'door1_closed', 'move (t=4) -> Door 1 closed (t=16)')
        check_diff('door1_closed', 'door1_open', 'Door 1 closed (t=16) -> open (t=18)')
        check_diff('door1_open', 'fire_flash', 'Door 1 open (t=18) -> muzzle flash + E1 pain (t=19)')
        check_diff('fire_flash', 'enemy1_dead', 'fire_flash (t=19) -> E1 killed (t=22)')
        check_diff('enemy1_dead', 'exit_room', 'E1 dead (t=22) -> Exit room + switch (t=76)')
        check_diff('exit_room', 'win', 'Exit room + switch (t=76) -> Victory results screen (t=77)')
        check_diff('door1_open', 'death_hp0', 'Alive -> Player Death (hp_0)')

        # Verify move == pickup (both are ^ewew, t=4)
        assert _pixel_diff(raws['move'], raws['pickup'], bm_w, bm_h) == 0

        # Distinct red death screen check (top-down center viewport area)
        dead_rgb = _avg_rgb(raws['death_hp0'], bm_w, bm_h, (116, 80, 428, 220))
        win_rgb = _avg_rgb(raws['win'], bm_w, bm_h, (66, 80, 478, 220))
        assert dead_rgb[0] > dead_rgb[1] * 1.5 and dead_rgb[0] > dead_rgb[2] * 1.5, f'DEATH not red: {dead_rgb}'
        assert win_rgb[1] > win_rgb[0] * 1.3 and win_rgb[1] > win_rgb[2] * 1.3, f'WIN not green: {win_rgb}'
        print(
            f'  PASS: Status tints verified in NSTextView '
            f'(death_hp0 RGB={tuple(round(c, 1) for c in dead_rgb)}, '
            f'win RGB={tuple(round(c, 1) for c in win_rgb)})'
        )

        # 2. Live editing resilience (pixel-identical assertions)
        print('\n=== Live Editing Resilience (NSTextView) ===')
        resilience_pairs = [
            ('bs_t19_fire_flash', 'fire_flash', 'Fresh t=19 matches live-typed t=19'),
            ('bs_t18_door1_open', 'door1_open', 'Backspace t=19 -> t=18 matches live-typed t=18'),
            ('bs_t16_door1_closed', 'door1_closed', 'Backspace t=18 -> t=16 matches live-typed t=16'),
            ('retype_win', 'win', 'Clear (selectAll+delete) + retype t=77 matches typed t=77'),
            ('paste_win', 'win', 'Paste full 77-tick playthrough matches typed t=77'),
        ]
        for a, b, desc in resilience_pairs:
            d = _pixel_diff(raws[a], raws[b], bm_w, bm_h)
            print(f'  {a:20s} == {b:14s}: {d} diff px  ({desc})')
            assert d == 0, f'Resilience failure ({desc}): {d} diff px'

        # 3. RTF starter document loaded in NSTextView matches typed spawn pixel-for-pixel
        rc = report['rtfCheck']
        assert rc is not None
        assert rc['string'] == STARTER_TEXT
        assert rc['fontPSName'] == PS_NAME
        assert rc['fontFamilyName'] == FAMILY_NAME
        assert abs(rc['fontSize'] - STARTER_PT) < 1e-3
        rtf_raw = Path(rc['snapshot']['rawPath']).read_bytes()
        d_rtf = _pixel_diff(rtf_raw, raws['spawn'], bm_w, bm_h)
        print(f'  {"rtf_spawn":20s} == {"spawn":14s}: {d_rtf} diff px  (Starter .rtf loads & renders identically)')
        assert d_rtf == 0, f'Starter RTF render mismatch: {d_rtf} diff px'

        # 4. Cross-engine HarfBuzz parity (glyph IDs, total advance 1024.0, COLRv0 layer counts)
        print('\n=== Cross-Engine HarfBuzz vs CoreText Parity ===')
        tt = TTFont(ttf_path)
        glyph_order = tt.getGlyphOrder()
        colr_layer_by_name = {
            name: len(layers)
            for name, layers in tt['COLR'].ColorLayers.items()
        }
        hb_font = hb.Font(hb.Face(hb.Blob(ttf_path.read_bytes())))

        texts_by_label = {m['label']: '^' + full_cmds[:m['tick']] for m in milestones}
        texts_by_label['death_hp0'] = '^' + death_cmds

        for sh in report['shapes']:
            lbl = sh['label']
            text = texts_by_label[lbl]
            hb_ids, hb_advs, hb_layers, hb_ms = _shape_hb_with_layers(
                hb_font, glyph_order, colr_layer_by_name, text
            )
            assert hb_ids == sh['ids'], f'Glyph ID mismatch on {lbl}'
            assert len(hb_advs) == len(sh['advances'])
            assert all(abs(a - b) < 1e-6 for a, b in zip(hb_advs, sh['advances'])), f'Advance mismatch on {lbl}'
            assert abs(sum(hb_advs) - render_mod.VIEW_W) < 1e-6, f'HB total advance {sum(hb_advs)} != {render_mod.VIEW_W}'
            assert abs(sh['totalAdvance'] - render_mod.VIEW_W) < 1e-6, f'CT total advance {sh["totalAdvance"]} != {render_mod.VIEW_W}'
            assert hb_layers == sh['colrLayerCounts'], f'COLRv0 layer count mismatch on {lbl}'
            assert sh['layoutManagerGlyphCount'] == len(hb_ids), (
                f'NSLayoutManager glyph count mismatch on {lbl}: {sh["layoutManagerGlyphCount"]} != {len(hb_ids)}'
            )
            if lbl == 'win':
                hb_names = [glyph_order[i] for i in hb_ids]
                ct_names = [glyph_order[i] for i in sh['ids']]
                assert hb_names[-10] == 'ov_win_stats_i2_k5', (
                    f'HarfBuzz win Pk slot = {hb_names[-10]!r}, expected ov_win_stats_i2_k5'
                )
                assert ct_names[-10] == 'ov_win_stats_i2_k5', (
                    f'CoreText win Pk slot = {ct_names[-10]!r}, expected ov_win_stats_i2_k5'
                )
                assert hb_names[-1] == 'ov_time_2' and ct_names[-1] == 'ov_time_2', (
                    f'win TIME slot = {hb_names[-1]!r}/{ct_names[-1]!r}, expected ov_time_2'
                )
                print('  PASS: win emits ov_win_stats_i2_k5 + ov_time_2 in both HarfBuzz and CoreText.')
            print(
                f'  {lbl:14s}: glyphs={len(hb_ids):4d}  adv={sum(hb_advs):6.1f}  '
                f'colr_layers={sum(hb_layers):4d}  HB={hb_ms:5.2f}ms  CT={sh["ms"]:5.2f}ms  MATCH'
            )

        print('\nALL EDITOR VERIFICATION CHECKS PASSED.')


if __name__ == '__main__':
    main()
