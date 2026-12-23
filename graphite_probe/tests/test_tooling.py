"""Reproducible-build, CLI, table, metadata and source-only tests."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from fontTools.ttLib import TTFont

from tests.support import (
    FONT_PATH,
    ROOT,
    ensure_font,
    font_sha256,
    require_toolchain,
)
from tickprobe.build_font import sha256_file
from tickprobe.shape import hb_pick_available_shapers

TOOLCHAIN = None


def setUpModule() -> None:
    global TOOLCHAIN
    TOOLCHAIN = require_toolchain()
    ensure_font(TOOLCHAIN)


class ToolingTests(unittest.TestCase):
    def run_cli(self, *args: str, env_extra: dict[str, str] | None = None):
        env = os.environ.copy()
        env["GRAPHITE_TOOLCHAIN"] = str(TOOLCHAIN.root)
        if env_extra:
            env.update(env_extra)
        return subprocess.run(
            [sys.executable, "-m", "tickprobe", *args],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )

    def test_two_clean_builds_are_byte_identical(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "one" / "GraphiteTickProbe.ttf"
            second = Path(tmp) / "two" / "GraphiteTickProbe.ttf"
            for seed, output in (("1", first), ("987654", second)):
                proc = self.run_cli(
                    "build",
                    "--toolchain",
                    str(TOOLCHAIN.root),
                    "--output",
                    str(output),
                    env_extra={"PYTHONHASHSEED": seed},
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertIn("sha256=", proc.stdout)
                self.assertTrue(output.is_file())
            self.assertEqual(first.read_bytes(), second.read_bytes())
            self.assertEqual(sha256_file(first), sha256_file(second))
            self.assertEqual(sha256_file(first), font_sha256())

    def test_probe_cli_selects_both_paths_on_same_font(self) -> None:
        features = {
            "graphite2": {
                "path": "graphite-arithmetic",
                "names": ["w", "period", "period", "f"],
                "advances": [1607, 1707, 1807, 1703],
                "width": 6824,
                "states": [[2, 2], [4, 2], [6, 2], [4, -2]],
            },
            "ot": {
                "path": "gsub-control",
                "names": ["control.w", "control.idle", "control.idle", "control.f"],
                "advances": [600, 600, 600, 600],
                "width": 2400,
            },
            "uharfbuzz": {
                "path": "gsub-control",
                "names": ["control.w", "control.idle", "control.idle", "control.f"],
                "advances": [600, 600, 600, 600],
                "width": 2400,
            },
        }
        for shaper, expected in features.items():
            with self.subTest(shaper=shaper):
                proc = self.run_cli(
                    "probe",
                    "w..f",
                    "--shaper",
                    shaper,
                    "--font",
                    str(FONT_PATH),
                    "--json",
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                payload = json.loads(proc.stdout)
                self.assertEqual(payload["input"], "w..f")
                self.assertEqual(payload["path"], expected["path"])
                glyphs = payload["result"]["glyphs"]
                self.assertEqual([g["name"] for g in glyphs], expected["names"])
                self.assertEqual([g["advance"] for g in glyphs], expected["advances"])
                self.assertEqual(payload["result"]["width"], expected["width"])
                if shaper == "graphite2":
                    self.assertEqual(
                        payload["decoded"]["states"], expected["states"]
                    )
                    self.assertTrue(
                        payload["decoded"]["width_matches_reference"]
                    )
                    self.assertEqual(payload["reference_width"], 6824)
                else:
                    self.assertTrue(payload["decoded"]["static_mapping_matches"])
                    if shaper == "uharfbuzz":
                        self.assertNotIn("graphite2", payload["available_shapers"])
                    else:
                        self.assertIn("graphite2", payload["available_shapers"])
        self.assertIn("graphite2", hb_pick_available_shapers(toolchain=TOOLCHAIN))

        # calc=off through the Graphite-aware HarfBuzz gives the baseline.
        proc = self.run_cli(
            "probe",
            "w..f",
            "--shaper",
            "graphite2",
            "--feature",
            "calc=off",
            "--font",
            str(FONT_PATH),
            "--json",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["path"], "baseline")
        self.assertEqual(payload["result"]["width"], 2400)
        self.assertEqual(
            [g["advance"] for g in payload["result"]["glyphs"]],
            [600, 600, 600, 600],
        )

        # calt=0 through OT gives the baseline.
        proc = self.run_cli(
            "probe",
            "w..f",
            "--shaper",
            "ot",
            "--feature",
            "calt=0",
            "--font",
            str(FONT_PATH),
            "--json",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["path"], "baseline")

    def test_font_contains_both_graphite_tables_and_gsub_control(self) -> None:
        font = TTFont(FONT_PATH)
        tables = set(font.keys())
        for required in ("GSUB", "Silf", "Glat", "Gloc", "Feat", "Sill"):
            self.assertIn(required, tables)
        self.assertNotIn("GPOS", tables)
        self.assertNotIn("morx", tables)
        self.assertNotIn("fvar", tables)
        self.assertEqual(
            font.getGlyphOrder(),
            [
                ".notdef",
                "space",
                "period",
                "w",
                "a",
                "s",
                "d",
                "f",
                "control.w",
                "control.a",
                "control.s",
                "control.d",
                "control.f",
                "control.idle",
            ],
        )
        gsub = font["GSUB"].table
        features = [rec.FeatureTag for rec in gsub.FeatureList.FeatureRecord]
        self.assertEqual(features, ["calt"])
        self.assertEqual(
            sorted(
                rec.ScriptTag for rec in gsub.ScriptList.ScriptRecord
            ),
            ["DFLT", "latn"],
        )
        # Base advances remain ordinary 600-unit cells in hmtx; Graphite
        # positioning overrides them at shaping time only.
        for name in font.getGlyphOrder():
            self.assertEqual(font["hmtx"][name][0], 600)
        self.assertEqual(font["post"].formatType, 2.0)
        # Fixed head timestamps (fontTools reports no low-timestamp change).
        self.assertEqual(font["head"].created, 3_850_070_400)
        self.assertEqual(font["head"].modified, 3_850_070_400)

    def test_font_metadata_and_source_tree_are_clean(self) -> None:
        font = TTFont(FONT_PATH)
        name = font["name"]
        self.assertEqual(name.getDebugName(1), "Graphite Tick Probe")
        self.assertEqual(name.getDebugName(4), "Graphite Tick Probe Regular")
        self.assertEqual(name.getDebugName(6), "GraphiteTickProbe-Regular")
        self.assertIn("Scott Ratchford", name.getDebugName(0) or "")
        self.assertIn("MIT License", name.getDebugName(13) or "")
        self.assertIn("Scott Ratchford", name.getDebugName(13) or "")
        self.assertIn("synthetic", (name.getDebugName(10) or "").lower())
        self.assertNotIn("OFL", name.getDebugName(13) or "")

        forbidden_suffixes = {
            ".ttf",
            ".otf",
            ".ttc",
            ".woff",
            ".woff2",
            ".so",
            ".dylib",
            ".a",
            ".o",
            ".exe",
        }
        ignored_dirs = {".venv", "build", "__pycache__", ".ruff_cache", ".git"}
        binaries: list[str] = []
        for path in ROOT.rglob("*"):
            if not path.is_file():
                continue
            if any(part in ignored_dirs for part in path.relative_to(ROOT).parts):
                continue
            if path.suffix.lower() in forbidden_suffixes or path.name in {
                "hb_pick",
                "grcompiler",
                "gdlpp",
                "gr2fonttest",
            }:
                binaries.append(str(path.relative_to(ROOT)))
        self.assertEqual(binaries, [], f"binary artifacts found in source tree: {binaries}")


if __name__ == "__main__":
    unittest.main()
