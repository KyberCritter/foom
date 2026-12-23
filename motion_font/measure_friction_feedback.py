#!/usr/bin/env python3
"""Measure repeated preserving-scan friction font size and shaping."""
import json
import os
from collections import Counter
from pathlib import Path
import subprocess
import tempfile
import time

from fontTools.ttLib import TTFont
import uharfbuzz as hb
from friction_feedback import build, decode


def run():
    with tempfile.TemporaryDirectory() as temp:
        for ticks in (4, 8, 16, 32, 64, 72, 80, 96, 112, 120, 128):
            path = Path(temp) / f"f{ticks}.ttf"
            row = {"ticks": ticks}
            try:
                start = time.perf_counter()
                build(path, -2147483648, ticks)
                row["build_seconds"] = round(time.perf_counter() - start, 3)
                tt = TTFont(path)
                names = tt.getGlyphOrder()
                row["font_bytes"] = path.stat().st_size
                row["gsub_bytes"] = len(tt.getTableData("GSUB"))
                row["lookups"] = len(tt["GSUB"].table.LookupList.Lookup)
                row["glyphs"] = len(names)
                font = hb.Font(hb.Face(path.read_bytes()))
                buf = hb.Buffer()
                text = "^" + ".f" * (ticks // 2)
                buf.add_str(text)
                buf.guess_segment_properties()
                start = time.perf_counter()
                hb.shape(font, buf)
                row["hb_ms"] = round((time.perf_counter() - start) * 1000, 3)
                result = [names[g.codepoint] for g in buf.glyph_infos]
                expected = -2147483648
                for _ in range(ticks):
                    expected = (29 * expected) >> 5
                row["hb_done"] = result.count("done")
                try:
                    row["hb_correct"] = decode(result) == (expected, ticks)
                except ValueError:
                    row["hb_correct"] = False
                    row["hb_top_glyphs"] = Counter(result).most_common(8)
                    short = hb.Buffer()
                    short.add_str("^")
                    short.guess_segment_properties()
                    hb.shape(font, short)
                    row["hb_seed_only"] = [names[g.codepoint] for g in short.glyph_infos]
                if os.uname().sysname == "Darwin":
                    proc = subprocess.run(["swift", str(Path(__file__).with_name("coretext.swift")),
                                           str(path), text], capture_output=True, text=True, check=True)
                    ct = [names[i] for i in json.loads(proc.stdout)]
                    row["coretext_done"] = ct.count("done")
                    try:
                        row["coretext_correct"] = decode(ct) == (expected, ticks)
                    except ValueError:
                        row["coretext_correct"] = False
                        row["coretext_top_glyphs"] = Counter(ct).most_common(8)
                    row["engines_identical"] = result == ct
            except Exception as exc:
                row["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
            print(json.dumps(row), flush=True)


if __name__ == "__main__":
    run()
