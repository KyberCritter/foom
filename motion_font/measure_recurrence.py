#!/usr/bin/env python3
"""Observe recurrence size, shaping speed, and shaper agreement by tick limit."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from fontTools.ttLib import TTFont
from recurrence import build, decode
from test_recurrence import Font, reference


def run(method):
    results = []
    with tempfile.TemporaryDirectory() as temp:
        for ticks in (4, 8, 12, 16, 24, 32, 48, 64, 72, 80, 96, 128):
            path = Path(temp) / f"t{ticks}.ttf"
            row = {"method": method, "ticks": ticks}
            start = time.perf_counter()
            try:
                build(path, ticks=ticks, method=method)
                row["build_seconds"] = round(time.perf_counter() - start, 3)
                tt = TTFont(path)
                row["font_bytes"] = path.stat().st_size
                row["gsub_bytes"] = len(tt.getTableData("GSUB"))
                row["glyphs"] = len(tt.getGlyphOrder())
                row["lookups"] = len(tt["GSUB"].table.LookupList.Lookup)
                font = Font(path)
                texts = ["w" * ticks, ("ws.f" * ((ticks + 3) // 4))[:ticks]]
                start = time.perf_counter()
                outputs = [font.shape(text) for text in texts]
                row["hb_ms_per_shape"] = round((time.perf_counter() - start) * 1000 / len(texts), 3)
                row["hb_pass"] = sum(decode(g) == reference(s) for g, s in zip(outputs, texts))
                if os.uname().sysname == "Darwin":
                    script = Path(__file__).with_name("coretext.swift")
                    p = subprocess.run(["swift", str(script), str(path), *["^" + s for s in texts]],
                                       text=True, capture_output=True, check=True)
                    ct = [[font.names[i] for i in json.loads(line)] for line in p.stdout.splitlines()]
                    row["coretext_outputs"] = len(ct)
                    row["coretext_match"] = ct == outputs
                    row["coretext_pass"] = sum(decode(g) == reference(s) for g, s in zip(ct, texts))
            except Exception as exc:
                row["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
            results.append(row)
            print(json.dumps(row), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--method", choices=("moving", "scan"), default="scan")
    run(parser.parse_args().method)
