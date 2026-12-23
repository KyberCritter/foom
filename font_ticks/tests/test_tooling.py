"""Reproducible-build and CLI interface tests."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.support import ROOT, ensure_font, font_sha256
from tickfont.build_font import sha256_file


class ToolingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        ensure_font()

    def test_two_clean_builds_are_byte_identical(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "one" / "TickTags.ttf"
            second = Path(tmp) / "two" / "TickTags.ttf"
            for seed, output in (("1", first), ("987654", second)):
                env = os.environ.copy()
                env["PYTHONHASHSEED"] = seed
                proc = subprocess.run(
                    [sys.executable, "-m", "tickfont", "build", "--output", str(output)],
                    cwd=ROOT,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=60,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertIn("sha256=", proc.stdout)
                self.assertTrue(output.is_file())
            self.assertEqual(first.read_bytes(), second.read_bytes())
            self.assertEqual(sha256_file(first), sha256_file(second))
            self.assertEqual(sha256_file(first), font_sha256())

    def test_probe_cli_json_interface(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "tickfont",
                "probe",
                "w..f",
                "--font",
                "build/TickTags.ttf",
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["input"], "w..f")
        self.assertEqual(payload["features"], {"calt": 1})
        self.assertEqual(payload["result"]["width"], 2610)
        self.assertEqual(
            [glyph["name"] for glyph in payload["result"]["glyphs"]],
            ["tag.w", "tag.idle", "tag.idle", "tag.f", "state.x0y1f1"],
        )
        normalized = payload["normalized"]
        self.assertEqual(normalized["tick_count"], 4)
        self.assertEqual(normalized["ticks"], "w..f")
        self.assertEqual(normalized["state"]["code"], 20)
        self.assertEqual(normalized["width_tick_count"], 4)
        self.assertEqual(normalized["width_state"], "state.x0y1f1")
        self.assertTrue(normalized["width_matches_state"])

    def test_probe_cli_calt_off(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "tickfont",
                "probe",
                "w..f",
                "--font",
                "build/TickTags.ttf",
                "--calt",
                "0",
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["features"], {"calt": 0})
        self.assertEqual(
            [glyph["name"] for glyph in payload["result"]["glyphs"]],
            ["w", "period", "period", "f"],
        )
        self.assertEqual(payload["result"]["width"], 2400)
        self.assertNotIn("normalized", payload)


if __name__ == "__main__":
    unittest.main()
