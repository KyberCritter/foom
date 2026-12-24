#!/usr/bin/env python3
# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Build a local, ready-to-install FOOM E1M1 release bundle.

Produces (in `dist/` by default, or `--out DIR`):
  - FOOM-E1M1.ttf       Playable OpenType font compiled from local DOOM1.WAD
  - play_e1m1.rtf       Ready-to-open macOS TextEdit starter document (^ at 512 pt)
  - play_e1m1.fodt      Ready-to-open LibreOffice Writer starter document (^ at 512 pt)
  - LICENSE             MIT license for original FOOM work
  - DOOM_LICENSE.txt    GPLv2 license from DOOM/LICENSE.TXT
  - RELEASE_NOTES.txt   Controls, install/play guide, walkthrough, WAD notice

Never commit generated `.ttf` binaries or `dist/`; public redistribution of
WAD-derived font data requires permission under the shareware WAD terms.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent
FONT_FAMILY = "FOOM E1M1"
FONT_PS_NAME = "FOOME1M1-Regular"
FONT_STYLE_NAME = "FOOME1M1"
FONT_SIZE_PT = 512
INITIAL_TEXT = "^"
WALKTHROUGH = (
    "^ewewqqwwwwwwweweu.f..fwwwwewqwwwweewqqwef..fwwewwwwwwwwufafwfwfwfwwwufwfwfeeu"
)


def make_rtf(ps_name: str, size_pt: int, text: str) -> str:
    """Create a macOS TextEdit RTF using the font's PostScript name."""
    half_points = size_pt * 2
    escaped = text.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}")
    lines = [
        r"{\rtf1\ansi\ansicpg1252\cocoartf2909",
        r"\cocoatextscaling0\cocoaplatform0{\fonttbl\f0\fnil\fcharset0 " + ps_name + ";}",
        r"{\colortbl;\red255\green255\blue255;}",
        r"{\*\expandedcolortbl;;}",
        r"\paperw15840\paperh12240\margl720\margr720\margt720\margb720\vieww16000\viewh12000\viewkind0",
        r"\pard\pardirnatural\partightenfactor0\cbpat1",
        rf"\f0\fs{half_points} \cf0 {escaped}\par",
        "}",
    ]
    return "\n".join(lines) + "\n"


def make_fodt(font_family: str, font_style: str, size_pt: int, text: str) -> str:
    """Create a flat ODT document for LibreOffice Writer (512 pt, 0.5 in margins)."""
    size = f"{size_pt}pt"
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<office:document xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0"
 xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
 xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"
 xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"
 xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0"
 xmlns:xlink="http://www.w3.org/1999/xlink"
 xmlns:dc="http://purl.org/dc/elements/1.1/"
 xmlns:meta="urn:oasis:names:tc:opendocument:xmlns:meta:1.0"
 xmlns:number="urn:oasis:names:tc:opendocument:xmlns:datastyle:1.0"
 xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0"
 xmlns:loext="urn:org:documentfoundation:names:experimental:office:xmlns:loext:1.0"
 office:version="1.3" office:mimetype="application/vnd.oasis.opendocument.text">
 <office:meta>
  <dc:title>FOOM E1M1</dc:title>
  <meta:generator>build_release.py</meta:generator>
 </office:meta>
 <office:font-face-decls>
  <style:font-face style:name="{font_style}" svg:font-family="&apos;{font_family}&apos;" style:font-family-generic="swiss" style:font-pitch="variable"/>
 </office:font-face-decls>
 <office:styles>
  <style:default-style style:family="paragraph">
   <style:paragraph-properties fo:margin-top="0in" fo:margin-bottom="0in" fo:line-height="100%" style:writing-mode="lr-tb"/>
   <style:text-properties style:font-name="{font_style}" fo:font-family="&apos;{font_family}&apos;" fo:font-size="{size}" style:font-name-asian="{font_style}" style:font-size-asian="{size}" style:font-name-complex="{font_style}" style:font-size-complex="{size}"/>
  </style:default-style>
  <style:style style:name="Standard" style:family="paragraph" style:class="text">
   <style:paragraph-properties fo:margin-top="0in" fo:margin-bottom="0in" fo:line-height="100%" fo:text-align="start" fo:hyphenate="false"/>
   <style:text-properties style:font-name="{font_style}" fo:font-family="&apos;{font_family}&apos;" fo:font-size="{size}"/>
  </style:style>
 </office:styles>
 <office:automatic-styles>
  <style:style style:name="FoomPara" style:family="paragraph" style:parent-style-name="Standard">
   <style:paragraph-properties fo:margin-top="0in" fo:margin-bottom="0in" fo:line-height="100%" fo:text-align="start" fo:hyphenate="false" fo:keep-together="always"/>
   <style:text-properties style:font-name="{font_style}" fo:font-family="&apos;{font_family}&apos;" fo:font-size="{size}" style:font-name-asian="{font_style}" style:font-size-asian="{size}" style:font-name-complex="{font_style}" style:font-size-complex="{size}" fo:language="en" fo:country="US" style:language-asian="en" style:country-asian="US"/>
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
   <text:p text:style-name="FoomPara">{escape(text)}</text:p>
  </office:text>
 </office:body>
</office:document>
"""


def make_release_notes(stats: dict) -> str:
    return f"""FOOM E1M1 — Release Notes
=========================

A playable DOOM E1M1 inside a standard OpenType font (`FOOM-E1M1.ttf`) using
default-enabled GSUB `liga` rules, COLRv0 color layers, and monochrome `glyf`
fallback outlines.

Bundle contents
---------------
- FOOM-E1M1.ttf     Playable font (family: "{FONT_FAMILY}", PostScript: "{FONT_PS_NAME}")
- play_e1m1.rtf     macOS TextEdit starter document (^ at {FONT_SIZE_PT} pt)
- play_e1m1.fodt    LibreOffice Writer starter document (^ at {FONT_SIZE_PT} pt)
- LICENSE           MIT license for original FOOM code and design
- DOOM_LICENSE.txt  GPLv2 license from id Software DOOM 1.10 source
- RELEASE_NOTES.txt This file

Build metadata
--------------
- WAD SHA-256:  {stats['wad_sha256']}
- Font bytes:   {stats['font_bytes']}
- Total glyphs: {stats['total_glyphs']}
- GSUB lookups: {stats['total_gsub_lookups']} (feature: `{stats['feature']}`)
- COLRv0 base glyphs: {stats['colr_base_glyphs']} ({stats['palette_colors']} palette colors)

Install & play
--------------
macOS (TextEdit):
  1. Double-click `FOOM-E1M1.ttf` and click "Install Font" (Font Book).
     (Or copy it to `~/Library/Fonts/`.)
  2. Open `play_e1m1.rtf` in TextEdit. It starts with `^` at {FONT_SIZE_PT} pt.
  3. Place the cursor right after `^` and type commands (ligatures are on by default).
     Disable spell check / autocorrect if TextEdit rewrites characters.

Linux (LibreOffice Writer):
  1. Copy `FOOM-E1M1.ttf` to `~/.local/share/fonts/` and run `fc-cache -f`.
  2. Open `play_e1m1.fodt` in LibreOffice Writer. It starts with `^` at {FONT_SIZE_PT} pt.
  3. Place the cursor right after `^` and type commands. Standard ligatures
     (`liga`) must remain enabled.

Note: Backspace rewinds by one tick, and pasting a command string jumps
directly to that state. All commands must stay in a single shaping run (no line
breaks or font switches). On Apple CoreText, a single shaping run supports up to
10,240 input characters (10,239 command ticks after `^`).

Controls
--------
Every document begins with `^` (the seed character). Type lowercase commands:

  ^   Start / reset state (spawn in Hangar facing North)
  w   Move forward
  s   Move backward
  a   Strafe left
  d   Strafe right
  q   Turn left (45 degrees CCW)
  e   Turn right (45 degrees CW)
  u   Use (open facing door or press the E1M1 exit switch)
  f   Fire pistol (when ready or cooling down, and ammo > 0)
  .   Wait / idle tick (also Space; `…` auto-ellipsis counts as 3 ticks)
  (Uppercase W, A, S, D, Q, E, U, F also work identically to lowercase.)

Full E1M1 walkthrough
---------------------
Typing or pasting this 77-tick command string opens all 3 progression doors,
collects the Health Bonus and Shells, kills all 5 enemies, and presses the
E1M1 exit switch:

  {WALKTHROUGH}

Scope & limitations
-------------------
This font uses a discrete, WAD-verified 89-cell E1M1 navigation graph with 8
headings, 3 progression doors, 3 pickups, 5 enemies (2 Zombiemen, 2 Imps, 1
Shotgun Guy), pistol ammo/cooldown, HP/death, and the E1M1 exit switch, rendered
via a 32-column COLRv0 + monochrome raycaster and zero-advance overlays. It is not a port of continuous 16.16
fixed-point DOOM physics or full-resolution wall texturing. See `.agents/docs/RESEARCH.md`
in the repository for the exact architecture and separate research probes.

Licensing & public-redistribution notice
----------------------------------------
Original FOOM code, font architecture, and documentation are Copyright (c) 2026
Scott Ratchford and licensed under the MIT License (see `LICENSE`).

The separately supplied id Software DOOM engine source (`DOOM/`) is licensed
under the GNU General Public License v2 (see `DOOM_LICENSE.txt`).

IMPORTANT — Shareware WAD data:
`FOOM-E1M1.ttf` embeds level geometry, navigation graph, doors, enemies,
pickups, and rules compiled from the local shareware `DOOM1.WAD`. While the
unmodified shareware WAD itself is freely distributable, permission to publicly
redistribute modified/translated/derivative works — including WAD-derived font
glyphs and GSUB rules — is NOT confirmed under the shareware WAD terms.
Build `FOOM-E1M1.ttf` locally from your own copy of `DOOM1.WAD` and do not
commit or publicly redistribute the compiled `.ttf` without permission.
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_release(out_dir: Path) -> list[Path]:
    wad_path = ROOT / "DOOM1.WAD"
    if not wad_path.is_file():
        raise FileNotFoundError(
            f"Missing {wad_path}. Supply a local copy of shareware DOOM1.WAD to build FOOM-E1M1.ttf."
        )
    license_src = ROOT / "LICENSE"
    doom_license_src = ROOT / "DOOM" / "LICENSE.TXT"
    for src in (license_src, doom_license_src):
        if not src.is_file():
            raise FileNotFoundError(f"Missing required license file: {src}")

    out_dir.mkdir(parents=True, exist_ok=True)
    ttf_path = out_dir / "FOOM-E1M1.ttf"

    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(
        [sys.executable, str(ROOT / "e1m1_font" / "build.py"), str(ttf_path)],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    stats = json.loads(proc.stdout)

    rtf_path = out_dir / "play_e1m1.rtf"
    rtf_path.write_text(make_rtf(FONT_PS_NAME, FONT_SIZE_PT, INITIAL_TEXT), encoding="utf-8")

    fodt_path = out_dir / "play_e1m1.fodt"
    fodt_path.write_text(
        make_fodt(FONT_FAMILY, FONT_STYLE_NAME, FONT_SIZE_PT, INITIAL_TEXT), encoding="utf-8"
    )

    out_license = out_dir / "LICENSE"
    shutil.copy2(license_src, out_license)

    out_doom_license = out_dir / "DOOM_LICENSE.txt"
    shutil.copy2(doom_license_src, out_doom_license)

    notes_path = out_dir / "RELEASE_NOTES.txt"
    notes_path.write_text(make_release_notes(stats), encoding="utf-8")

    files = [ttf_path, rtf_path, fodt_path, out_license, out_doom_license, notes_path]
    print(f"Built FOOM E1M1 release bundle in {out_dir}")
    print(
        f"Font stats: {stats['font_bytes']} bytes, {stats['total_glyphs']} glyphs, "
        f"{stats['total_gsub_lookups']} GSUB lookups, {stats['build_seconds']}s build"
    )
    print("\nSHA-256  Bytes  File")
    for p in files:
        print(f"{sha256_file(p)}  {p.stat().st_size:>9}  {p.name}")
    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "dist",
        help="output directory for the release bundle (default: ./dist)",
    )
    args = parser.parse_args(argv)
    build_release(args.out.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
