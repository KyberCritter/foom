#!/usr/bin/env python3
"""Measure generated size and shaper behavior at increasing word widths."""
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
import time

from fontTools.ttLib import TTFont
import uharfbuzz as hb
from adder import build, decode, encode


def run():
    results = []
    with tempfile.TemporaryDirectory() as temp:
        for bits in (32, 64, 128, 256, 512):
            path = Path(temp) / f"a{bits}.ttf"
            start = time.perf_counter()
            build(path, bits)
            build_s = time.perf_counter() - start
            tt = TTFont(path)
            names = tt.getGlyphOrder()
            size = len(path.read_bytes())
            gsub_size = len(tt.getTableData("GSUB"))
            font = hb.Font(hb.Face(path.read_bytes()))
            rng = random.Random(bits)
            pairs = [((1 << bits) - 1, 1), (1 << (bits - 1), (1 << bits) - 1)]
            pairs += [(rng.getrandbits(bits), rng.getrandbits(bits)) for _ in range(8)]
            texts = [encode(a, b, bits) for a, b in pairs]
            outputs = []
            start = time.perf_counter()
            for text in texts:
                buf = hb.Buffer()
                buf.add_str(text)
                buf.guess_segment_properties()
                hb.shape(font, buf)
                outputs.append([names[g.codepoint] for g in buf.glyph_infos])
            shape_ms = (time.perf_counter() - start) * 1000 / len(texts)
            def correct(out, a, b):
                try:
                    val, carry = decode(out, bits)
                except ValueError:
                    return False
                mask = (1 << bits) - 1
                total = a + b
                signed = (total & mask) - ((1 << bits) if total & (1 << (bits - 1)) else 0)
                return (val, carry) == (signed, total >> bits)
            hb_ok = sum(correct(out, *pair) for out, pair in zip(outputs, pairs))
            row = {"bits": bits, "font_bytes": size, "gsub_bytes": gsub_size,
                   "glyphs": len(names), "lookups": len(tt["GSUB"].table.LookupList.Lookup),
                   "build_seconds": round(build_s, 3), "harfbuzz_ms_per_shape": round(shape_ms, 3),
                   "harfbuzz_pass": hb_ok, "cases": len(pairs)}
            if os.uname().sysname == "Darwin":
                proc = subprocess.run(["swift", str(Path(__file__).with_name("coretext.swift")),
                                       str(path), *texts], capture_output=True, text=True)
                if proc.returncode:
                    row["coretext_error"] = proc.stderr[-500:]
                else:
                    lines = proc.stdout.splitlines()
                    ct = [[names[i] for i in json.loads(line)] for line in lines]
                    row["coretext_pass"] = sum(correct(out, *pair) for out, pair in zip(ct, pairs))
                    row["coretext_cases_returned"] = len(ct)
                    row["engines_identical"] = ct == outputs
            results.append(row)
        # Many independent words in one shaping run. This is not a recurrence:
        # each seed resets carry and the words do not consume prior outputs.
        path = Path(temp) / "parallel.ttf"
        build(path)
        names = TTFont(path).getGlyphOrder()
        font = hb.Font(hb.Face(path.read_bytes()))
        parallel = []
        word = encode(0xffffffff, 1)
        for count in (1, 10, 100, 125, 126, 127, 128, 129, 150, 200, 250, 500, 1000, 2000, 4000, 8000, 10000):
            text = word * count
            buffer = hb.Buffer()
            buffer.add_str(text)
            buffer.guess_segment_properties()
            start = time.perf_counter()
            try:
                hb.shape(font, buffer)
            except MemoryError:
                parallel.append({"words": count, "input_chars": len(text),
                                 "harfbuzz_error": "uharfbuzz MemoryError",
                                 "harfbuzz_ms": round((time.perf_counter() - start) * 1000, 3)})
                continue
            elapsed = (time.perf_counter() - start) * 1000
            output = [names[g.codepoint] for g in buffer.glyph_infos]
            expected_word = ["out0"] * 32 + ["carry1"]
            row = {"words": count, "input_chars": len(text),
                   "harfbuzz_ms": round(elapsed, 3),
                   "harfbuzz_correct": output == expected_word * count,
                   "output_glyphs": len(output)}
            # Stay below platform command-line argument-size limits.
            if os.uname().sysname == "Darwin" and count <= 1000:
                proc = subprocess.run(["swift", str(Path(__file__).with_name("coretext.swift")),
                                       str(path), text], capture_output=True, text=True)
                if proc.returncode:
                    row["coretext_error"] = proc.stderr[-500:]
                else:
                    glyphs = [names[i] for i in json.loads(proc.stdout)]
                    row["coretext_correct"] = glyphs == expected_word * count
                    row["coretext_output_glyphs"] = len(glyphs)
            parallel.append(row)
    print(json.dumps({"widths": results, "parallel_words": parallel}, indent=2))


if __name__ == "__main__":
    run()
