"""Reproducible build, CLI, metadata/attribution and source-tree checks."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from fontTools.ttLib import TTFont

from tests.support import FONT_PATH, ROOT, ensure_font, font_sha256
from weaponfont.build_font import sha256_file


def setUpModule() -> None:
    ensure_font()


class ToolingTests(unittest.TestCase):
    def run_cli(self, *args: str, env_extra: dict[str, str] | None = None):
        env = os.environ.copy()
        if env_extra:
            env.update(env_extra)
        return subprocess.run(
            [sys.executable, "-m", "weaponfont", *args],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )

    def test_two_clean_builds_are_byte_identical(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "one" / "PistolTickProbe.ttf"
            second = Path(tmp) / "two" / "PistolTickProbe.ttf"
            for seed, output in (("1", first), ("987654", second)):
                proc = self.run_cli(
                    "build",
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

    def test_probe_cli_and_calt_off_baseline(self) -> None:
        text = "f" * 19
        proc = self.run_cli("probe", text, "--font", str(FONT_PATH), "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["path"], "weapon-fsm")
        glyphs = payload["result"]["glyphs"]
        self.assertEqual(len(glyphs), 19)
        self.assertEqual(glyphs[14]["name"], "tick.f.p1_4")
        self.assertEqual(glyphs[18]["name"], "tick.f.p2_6")
        self.assertEqual(glyphs[18]["advance"], 610)
        self.assertTrue(all(g["advance"] == 600 for g in glyphs[:18]))
        self.assertEqual(payload["result"]["width"], 11410)
        decoded = payload["decoded"]
        self.assertEqual(decoded["shot_ticks"], [19])
        self.assertEqual(decoded["shots"], 1)
        self.assertEqual(decoded["ammo_remaining"], 49)
        self.assertEqual(decoded["final_glyph"], "tick.f.p2_6")
        self.assertEqual(
            decoded["width_decode"],
            {"tick_count": 19, "shots": 1, "ammo_remaining": 49},
        )

        baseline = self.run_cli(
            "probe", text, "--font", str(FONT_PATH), "--calt", "0", "--json"
        )
        self.assertEqual(baseline.returncode, 0, baseline.stderr)
        baseline_payload = json.loads(baseline.stdout)
        self.assertEqual(baseline_payload["path"], "baseline")
        self.assertEqual(
            [g["name"] for g in baseline_payload["result"]["glyphs"]], ["f"] * 19
        )
        self.assertEqual(baseline_payload["result"]["width"], 19 * 600)
        self.assertNotIn("decoded", baseline_payload)

    def test_timing_cli_reports_source_derived_values(self) -> None:
        proc = self.run_cli("timing")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(
            data["states"],
            {"p1_tics": 4, "p2_tics": 6, "p3_tics": 4, "p4_tics": 5},
        )
        self.assertEqual(data["raise"]["raise_steps_before_tick_1"], 15)
        self.assertEqual(data["initial_ammo"], 50)
        self.assertEqual(data["max_shots_modeled"], 49)
        self.assertEqual(data["first_shot_tick_when_held"], [19])
        self.assertEqual(data["held_fire_shots_ticks_first_40"], [19, 33])
        self.assertEqual(data["early_f_released_before_ready_shot_ticks"], [])
        self.assertEqual(data["gsub_transition_rows"], 68)
        self.assertEqual(data["gsub_start_rows"], 2)
        self.assertEqual(data["gsub_output_glyphs"], 65)

    def test_metadata_preserves_mit_and_upstream_attribution(self) -> None:
        font = TTFont(FONT_PATH)
        name = font["name"]
        self.assertEqual(name.getDebugName(1), "Pistol Tick Probe")
        self.assertEqual(name.getDebugName(4), "Pistol Tick Probe Regular")
        self.assertEqual(name.getDebugName(6), "PistolTickProbe-Regular")
        copyright_text = name.getDebugName(0) or ""
        description = name.getDebugName(10) or ""
        license_text = name.getDebugName(13) or ""
        self.assertIn("Scott Ratchford", copyright_text)
        self.assertIn("MIT", copyright_text)
        self.assertIn("DOOM 1.10", copyright_text)
        self.assertIn("GPL", copyright_text)
        self.assertIn("DOOM/LICENSE.TXT", copyright_text)
        self.assertIn("stock-GSUB", description)
        self.assertIn("synthetic", description.lower())
        self.assertIn("MIT", license_text)
        self.assertIn("Scott Ratchford", license_text)
        self.assertIn("id Software", license_text)
        self.assertIn("GNU GPL v2", license_text)
        self.assertNotIn("OFL", license_text)
        notice = (ROOT / "NOTICE").read_text()
        self.assertIn("id Software", notice)
        self.assertIn("GNU General Public License version 2", notice)
        self.assertIn("Scott Ratchford", notice)
        self.assertIn("MIT License", notice)

    def test_source_tree_contains_no_binaries_or_wad_data(self) -> None:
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
            ".wad",
            ".lmp",
            ".png",
        }
        ignored_dirs = {".venv", "build", "__pycache__", ".ruff_cache", ".git"}
        found: list[str] = []
        for path in ROOT.rglob("*"):
            if not path.is_file():
                continue
            if any(part in ignored_dirs for part in path.relative_to(ROOT).parts):
                continue
            if path.suffix.lower() in forbidden_suffixes:
                found.append(str(path.relative_to(ROOT)))
        self.assertEqual(found, [], f"binary or WAD artifacts in source tree: {found}")


if __name__ == "__main__":
    unittest.main()
