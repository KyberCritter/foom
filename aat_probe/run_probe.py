#!/usr/bin/env python3
"""Run the AAT 'morx' probe against the reference model, HarfBuzz and CoreText.

MIT License. Copyright (c) 2026 Scott Ratchford.

Generated TTFs live only in a temporary directory (or --keep-dir); no font
binary belongs in the repository.

Usage:
  python run_probe.py [--json-out /tmp/aat_probe_results.json] [--keep-dir DIR]
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build_morx  # noqa: E402
import model  # noqa: E402
import uharfbuzz as hb  # noqa: E402
from fontTools.ttLib import TTFont  # noqa: E402

# Text sequences: every character is one shaping input and one tick.
TESTS = [
    ("w..f", "PLAN.md example: forward tick, two idles, fire"),
    ("w...", "idle keeps forward momentum across three ticks"),
    (".", "single idle from rest: tick happens, state stays (0,0,0)"),
    ("....", "four idles from rest"),
    ("ws..", "w then s reverses momentum; idles continue backwards"),
    ("s...", "reverse then idles wraps modulo 8"),
    ("f.ws", "fire cooldown decays on idle; w/s overwrite momentum"),
    ("w.w.f...", "mixed keys, cooldown decay and ring wrap"),
    ("..f", "fresh run starting with two idles then fire"),
    ("w" + "." * 16, "one forward tick followed by 16 idle ticks (two full wraps)"),
    ("wa.x", "other typed inputs ('a', 'x') are idle ticks"),
    ("w a.f", "space is an idle input; still one line"),
    ("123?", "digits and punctuation are idle inputs"),
    ("W..", "uppercase W is 'other' (idle), not 'w'"),
    ("", "empty run"),
]


def load_glyph_names(ttf_path: Path) -> list[str]:
    tt = TTFont(ttf_path)
    return list(tt.getGlyphOrder())


def hb_shape(font, text: str) -> dict:
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf)
    infos = buf.glyph_infos or []
    positions = buf.glyph_positions or []
    return {
        "glyphs": [int(i.codepoint) for i in infos],
        "clusters": [int(i.cluster) for i in infos],
        "advances": [int(p.x_advance) for p in positions],
        "direction": str(buf.direction),
        "script": str(buf.script),
    }


def compile_coretext(tmp_dir: Path) -> Path:
    exe = tmp_dir / "coretext_shape"
    src = HERE / "coretext_shape.swift"
    subprocess.run(
        ["swiftc", "-O", str(src), "-o", str(exe)],
        check=True,
        capture_output=True,
        text=True,
    )
    return exe


def coretext_shape(exe: Path, ttf_path: Path, text: str) -> dict:
    proc = subprocess.run(
        [str(exe), str(ttf_path), text],
        check=True,
        capture_output=True,
        text=True,
    )
    data = json.loads(proc.stdout)
    runs = data["runs"]
    glyphs: list[int] = []
    advances: list[float] = []
    indices: list[int] = []
    for run in runs:
        glyphs.extend(run["glyphs"])
        advances.extend(run["advances"])
        indices.extend(run["string_indices"])
    return {
        "glyphs": glyphs,
        "advances": advances,
        "string_indices": indices,
        "run_count": len(runs),
    }


def expected_gsub_ids(text: str, name_to_id: dict[str, int]) -> list[int]:
    table = {
        "w": "gsub_w",
        "s": "gsub_s",
        "f": "gsub_f",
        ".": "gsub_dot",
    }
    return [name_to_id[table.get(ch, "gsub_other")] for ch in text]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json-out", default=None)
    ap.add_argument("--keep-dir", default=None, help="leave generated fonts here")
    args = ap.parse_args()

    if args.keep_dir:
        build_dir = Path(args.keep_dir)
        build_dir.mkdir(parents=True, exist_ok=True)
        cleanup = False
    else:
        build_dir = Path(tempfile.mkdtemp(prefix="aat_probe_build_"))
        cleanup = True

    try:
        # Build fonts.
        variants = {
            "morx": (True, False),
            "gsub": (False, True),
            "morx+gsub": (True, True),
        }
        fonts = {}
        names = {}
        for label, (with_morx, with_gsub) in variants.items():
            fname = {
                "morx": "probe-morx.ttf",
                "gsub": "probe-gsub.ttf",
                "morx+gsub": "probe-morx-gsub.ttf",
            }[label]
            path = build_dir / fname
            font_obj = build_morx.build_font(with_morx, with_gsub)
            font_obj.save(path)
            fonts[label] = path
            names[label] = load_glyph_names(path)

        # Compile the CoreText probe once.
        coretext_exe = compile_coretext(build_dir)

        # Versions / environment.
        hb_blob = hb.Blob.from_file_path(str(fonts["morx"]))
        hb_face = hb.Face(hb_blob)
        hb_font = hb.Font(hb_face)
        hb_fonts = {
            label: hb.Font(hb.Face(hb.Blob.from_file_path(str(path))))
            for label, path in fonts.items()
        }

        env = {
            "macos": platform.mac_ver()[0],
            "arch": platform.machine(),
            "swift": subprocess.run(
                ["swift", "--version"], capture_output=True, text=True, check=True
            ).stdout.splitlines()[0],
            "harfbuzz_engine": hb.version_string(),
            "uharfbuzz_package": hb.__version__,
            "fonttools": __import__("fontTools").version,
            "python": platform.python_version(),
            "coretext_swift_probe": "coretext_shape.swift",
        }

        # --- morx-only matrix (main evidence) ---
        results = []
        for text, note in TESTS:
            expected_names = model.expected_glyph_names(text)
            expected_ids = [names["morx"].index(n) for n in expected_names]
            hb_res = hb_shape(hb_fonts["morx"], text)
            ct_res = coretext_shape(coretext_exe, fonts["morx"], text)
            results.append(
                {
                    "text": text,
                    "note": note,
                    "expected_names": expected_names,
                    "expected_ids": expected_ids,
                    "expected_advances": [800] * len(expected_ids),
                    "hb": hb_res,
                    "coretext": ct_res,
                    "hb_match": hb_res["glyphs"] == expected_ids,
                    "coretext_match": ct_res["glyphs"] == expected_ids,
                    "hb_advances_match": hb_res["advances"] == [800] * len(expected_ids),
                    "coretext_advances_match": ct_res["advances"] == [80.0] * len(expected_ids),
                    "coretext_single_run": ct_res["run_count"] == (1 if text else 0),
                }
            )

        # --- GSUB-only control ---
        gsub_control = {}
        for text in ("w..f", "ws..", "123?"):
            exp = expected_gsub_ids(text, {n: i for i, n in enumerate(names["gsub"])})
            gsub_control[text] = {
                "expected_ids": exp,
                "hb": hb_shape(hb_fonts["gsub"], text),
                "coretext": coretext_shape(coretext_exe, fonts["gsub"], text),
            }
            gsub_control[text]["hb_match"] = gsub_control[text]["hb"]["glyphs"] == exp
            gsub_control[text]["coretext_match"] = (
                gsub_control[text]["coretext"]["glyphs"] == exp
            )

        # --- morx + GSUB coexistence (precedence) ---
        coexistence = {}
        for text in ("w..f", "ws..", "123?"):
            exp = [
                names["morx+gsub"].index(n)
                for n in model.expected_glyph_names(text)
            ]
            gsub_marker_ids = {
                n: i
                for i, n in enumerate(names["morx+gsub"])
                if n.startswith("gsub_")
            }
            hb_res = hb_shape(hb_fonts["morx+gsub"], text)
            ct_res = coretext_shape(coretext_exe, fonts["morx+gsub"], text)
            marker_set = set(gsub_marker_ids.values())
            coexistence[text] = {
                "morx_expected_ids": exp,
                "hb": hb_res,
                "coretext": ct_res,
                "hb_matches_morx": hb_res["glyphs"] == exp,
                "coretext_matches_morx": ct_res["glyphs"] == exp,
                "hb_has_gsub_glyphs": any(g in marker_set for g in hb_res["glyphs"]),
                "coretext_has_gsub_glyphs": any(
                    g in marker_set for g in ct_res["glyphs"]
                ),
            }

        # --- HarfBuzz GSUB-off / AAT-feature attempts on coexistence font ---
        feature_probe = {}
        for feats in (None, {"ccmp": 0}, {"morx": 0}, {"ccmp": 1}, {"morx": 1}):
            buf = hb.Buffer()
            buf.add_str("w..f")
            buf.guess_segment_properties()
            hb.shape(hb_fonts["morx+gsub"], buf, features=feats)
            feature_probe[str(feats)] = [int(i.codepoint) for i in buf.glyph_infos]

        # --- Fresh-run reset in HarfBuzz: two buffers on the same font object ---
        reset_probe = {
            "first_buffer_w": hb_shape(hb_font, "w")["glyphs"],
            "second_buffer_dots": hb_shape(hb_font, "..")["glyphs"],
            "single_buffer_w_dotdot": hb_shape(hb_font, "w..")["glyphs"],
            "expected_fresh_w": [
                names["morx"].index(n) for n in model.expected_glyph_names("w")
            ],
            "expected_fresh_dots": [
                names["morx"].index(n) for n in model.expected_glyph_names("..")
            ],
            "expected_single_buffer": [
                names["morx"].index(n) for n in model.expected_glyph_names("w..")
            ],
        }

        # --- Determinism: repeat each shaper on w..f ---
        determinism = {
            "hb_runs": [hb_shape(hb_fonts["morx"], "w..f")["glyphs"] for _ in range(3)],
            "coretext_runs": [
                coretext_shape(coretext_exe, fonts["morx"], "w..f")["glyphs"]
                for _ in range(3)
            ],
        }

        all_morx_match = all(
            r["hb_match"] and r["coretext_match"]
            and r["hb_advances_match"] and r["coretext_advances_match"]
            and r["coretext_single_run"]
            for r in results
        )
        gsub_control_ok = all(
            v["hb_match"] and v["coretext_match"] for v in gsub_control.values()
        )
        precedence_morx = all(
            v["hb_matches_morx"]
            and v["coretext_matches_morx"]
            and not v["hb_has_gsub_glyphs"]
            and not v["coretext_has_gsub_glyphs"]
            for v in coexistence.values()
        )

        report = {
            "env": env,
            "font_files": {k: v.name for k, v in fonts.items()},
            "variants": {
                "morx": {"tables": ["morx"], "glyphs": len(names["morx"])},
                "gsub": {"tables": ["GSUB"], "glyphs": len(names["gsub"])},
                "morx+gsub": {"tables": ["GSUB", "morx"], "glyphs": len(names["morx+gsub"])},
            },
            "tests": results,
            "gsub_control": gsub_control,
            "coexistence": coexistence,
            "hb_feature_probe_on_morx_gsub": feature_probe,
            "hb_reset_probe": reset_probe,
            "determinism": determinism,
            "summary": {
                "morx_only_all_match": all_morx_match,
                "gsub_only_control_ok": gsub_control_ok,
                "morx_plus_gsub_prefers_morx": precedence_morx,
                "hb_precedence": "morx" if precedence_morx else "mixed/other",
                "coretext_precedence": "morx" if precedence_morx else "mixed/other",
            },
        }

        # Console report
        print("== Environment ==")
        for k, v in env.items():
            print(f"{k}: {v}")
        print()
        print("== Generated fonts (temporary) ==")
        for label, path in fonts.items():
            print(f"{label}: {path} ({path.stat().st_size} bytes, glyphs={len(names[label])})")
        print()
        print("== morx-only: reference vs HarfBuzz vs CoreText ==")
        print(f"{'text':<22} {'expected (glyph IDs)':<38} {'HB':<10} {'CT':<10} {'CT runs':<7} {'adv ok':<7} note")
        for r in results:
            disp = r["text"] if len(r["text"]) <= 20 else r["text"][:17] + "..."
            adv_ok = r["hb_advances_match"] and r["coretext_advances_match"]
            print(
                f"{disp!r:<22} {str(r['expected_ids']):<38} "
                f"{'PASS' if r['hb_match'] else 'FAIL':<10} "
                f"{'PASS' if r['coretext_match'] else 'FAIL':<10} "
                f"{r['coretext']['run_count']:<7} {('yes' if adv_ok else 'NO'):<7} {r['note']}"
            )
        print()
        print("== Idle/momentum trace for w..f (expected) ==")
        print("states:", model.trace_strings("w..f"))
        print("names :", model.expected_glyph_names("w..f"))
        print(
            "HB    :",
            [names["morx"][g] for g in results[0]["hb"]["glyphs"]],
        )
        print(
            "CT    :",
            [names["morx"][g] for g in results[0]["coretext"]["glyphs"]],
        )
        print()
        print("== GSUB-only control ==")
        for text, v in gsub_control.items():
            print(
                f"{text!r}: expected={v['expected_ids']} HB={v['hb']['glyphs']} "
                f"({v['hb_match']}) CT={v['coretext']['glyphs']} ({v['coretext_match']})"
            )
        print()
        print("== GSUB + morx coexistence (precedence) ==")
        for text, v in coexistence.items():
            print(
                f"{text!r}: morx-expected={v['morx_expected_ids']} "
                f"HB={v['hb']['glyphs']} HB_morx={v['hb_matches_morx']} HB_gsub_glyphs={v['hb_has_gsub_glyphs']} "
                f"CT={v['coretext']['glyphs']} CT_morx={v['coretext_matches_morx']} CT_gsub_glyphs={v['coretext_has_gsub_glyphs']}"
            )
        print()
        print("== HarfBuzz feature probe on morx+gsub ==")
        for feats, glyphs in feature_probe.items():
            print(f"features={feats}: {glyphs} -> {[names['morx+gsub'][g] for g in glyphs]}")
        print()
        print("== HarfBuzz fresh-buffer reset ==")
        print(reset_probe)
        print()
        print("== Determinism (3 repeats, w..f) ==")
        print(determinism)
        print()
        print("== Summary ==")
        print(json.dumps(report["summary"], indent=2))

        if args.json_out:
            Path(args.json_out).write_text(json.dumps(report, indent=2) + "\n")
            print(f"\nwrote {args.json_out}")

        if not (all_morx_match and gsub_control_ok and precedence_morx):
            sys.exit(1)
    finally:
        if cleanup:
            shutil.rmtree(build_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
