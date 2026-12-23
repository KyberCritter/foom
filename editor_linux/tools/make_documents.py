#!/usr/bin/env python3
"""Generate flat ODT (FODT) documents for LibreOffice Writer layout/PDF export.

Each document contains one text paragraph in the locally built
"E1M1 Integrated Probe" font at 512 pt on a Letter page with 0.5 in margins.
The input strings are ordinary text (for example ^w and ^w..); the font's GSUB
pipeline turns them into the 32-column viewport.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from xml.sax.saxutils import escape

FONT_NAME = "E1M1 Integrated Probe"
FONT_STYLE = "E1M1Integrated"
FONT_SIZE = "512pt"
PAGE_WIDTH = "8.5in"
PAGE_HEIGHT = "11in"
MARGIN = "0.5in"

DEFAULT_CASES = {
    "spawn": "^",
    "w": "^w",
    "w-dot-dot": "^w..",
    "www": "^www",
    "fifth-tick": "^wwwww",
}


def make_fodt(text: str) -> str:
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
  <dc:title>E1M1 integrated viewport probe: {escape(text)}</dc:title>
  <meta:generator>editor_linux/tools/make_documents.py</meta:generator>
 </office:meta>
 <office:font-face-decls>
  <style:font-face style:name="{FONT_STYLE}" svg:font-family="&apos;{FONT_NAME}&apos;" style:font-family-generic="swiss" style:font-pitch="variable"/>
 </office:font-face-decls>
 <office:styles>
  <style:default-style style:family="paragraph">
   <style:paragraph-properties fo:margin-top="0in" fo:margin-bottom="0in" fo:line-height="100%" style:writing-mode="lr-tb"/>
   <style:text-properties style:font-name="{FONT_STYLE}" fo:font-family="&apos;{FONT_NAME}&apos;" fo:font-size="{FONT_SIZE}" style:font-name-asian="{FONT_STYLE}" style:font-size-asian="{FONT_SIZE}" style:font-name-complex="{FONT_STYLE}" style:font-size-complex="{FONT_SIZE}"/>
  </style:default-style>
  <style:style style:name="Standard" style:family="paragraph" style:class="text">
   <style:paragraph-properties fo:margin-top="0in" fo:margin-bottom="0in" fo:line-height="100%" fo:text-align="start" fo:hyphenate="false"/>
   <style:text-properties style:font-name="{FONT_STYLE}" fo:font-family="&apos;{FONT_NAME}&apos;" fo:font-size="{FONT_SIZE}"/>
  </style:style>
 </office:styles>
 <office:automatic-styles>
  <style:style style:name="ProbePara" style:family="paragraph" style:parent-style-name="Standard">
   <style:paragraph-properties fo:margin-top="0in" fo:margin-bottom="0in" fo:line-height="100%" fo:text-align="start" fo:hyphenate="false" fo:keep-together="always"/>
   <style:text-properties style:font-name="{FONT_STYLE}" fo:font-family="&apos;{FONT_NAME}&apos;" fo:font-size="{FONT_SIZE}" style:font-name-asian="{FONT_STYLE}" style:font-size-asian="{FONT_SIZE}" style:font-name-complex="{FONT_STYLE}" style:font-size-complex="{FONT_SIZE}" fo:language="en" fo:country="US" style:language-asian="en" style:country-asian="US"/>
  </style:style>
  <style:page-layout style:name="pm1">
   <style:page-layout-properties fo:page-width="{PAGE_WIDTH}" fo:page-height="{PAGE_HEIGHT}" style:print-orientation="portrait" fo:margin-top="{MARGIN}" fo:margin-bottom="{MARGIN}" fo:margin-left="{MARGIN}" fo:margin-right="{MARGIN}"/>
  </style:page-layout>
 </office:automatic-styles>
 <office:master-styles>
  <style:master-page style:name="Standard" style:page-layout-name="pm1"/>
 </office:master-styles>
 <office:body>
  <office:text>
   <text:p text:style-name="ProbePara">{escape(text)}</text:p>
  </office:text>
 </office:body>
</office:document>
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for slug, text in DEFAULT_CASES.items():
        path = args.output_dir / f"{slug}.fodt"
        path.write_text(make_fodt(text), encoding="utf-8")
        print(f"wrote {path} text={text!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
