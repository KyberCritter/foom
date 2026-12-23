"""System CoreText shaper tests (macOS only), compared against HarfBuzz.

These tests call CoreText's CTLine/CTRun API through tools/coretext_shape.swift.
They are shaper-level checks only, not tests of TextEdit, NSTextView, Safari,
WKWebView, IME composition, line wrapping or any other editor behavior.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest

from fontTools.ttLib import TTFont

from tests.support import (
    BUILD_DIR,
    FONT_PATH,
    ROOT,
    ensure_font,
    load_cases,
    load_fresh_cases,
)
from tickfont.build_font import PS_NAME
from tickfont.model import expected_glyph_names, pack_width, unpack_width, walk
from tickfont.shape import decode_normalized, shape_file

SWIFT_SOURCE = ROOT / "tools" / "coretext_shape.swift"
HELPER = BUILD_DIR / "coretext_shape"
CALT_ON = {"calt": 1}


def _int_close(value: float, label: str) -> int:
    rounded = round(value)
    if abs(value - rounded) > 1e-6:
        raise AssertionError(f"{label} is not an integral font-unit value: {value!r}")
    return rounded


@unittest.skipUnless(sys.platform == "darwin", "CoreText is available on macOS only")
class CoreTextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        ensure_font()
        cls.swiftc = shutil.which("swiftc")
        if not cls.swiftc:
            raise unittest.SkipTest("swiftc not found; cannot build CoreText helper")
        BUILD_DIR.mkdir(parents=True, exist_ok=True)
        build = subprocess.run(
            [cls.swiftc, "-O", str(SWIFT_SOURCE), "-o", str(HELPER)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if build.returncode != 0:
            raise RuntimeError(f"swiftc failed:\n{build.stdout}\n{build.stderr}")
        cls.cases = load_cases()["cases"]
        cls.fresh_cases = load_fresh_cases()["cases"]
        cls.glyph_order = TTFont(FONT_PATH).getGlyphOrder()

    @classmethod
    def run_cases(cls, cases: list[dict]) -> tuple[dict, dict]:
        request = {
            "font": str(FONT_PATH.resolve()),
            "cases": [{"id": item["id"], "text": item["text"]} for item in cases],
        }
        proc = subprocess.run(
            [str(HELPER)],
            input=json.dumps(request),
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if proc.returncode != 0:
            raise AssertionError(
                f"CoreText helper failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
            )
        response = json.loads(proc.stdout)
        return response, {case["id"]: case for case in response["cases"]}

    @classmethod
    def flatten(cls, raw: dict) -> dict:
        """Turn one CoreText helper case into names/advances/clusters/width."""
        names: list[str] = []
        advances: list[int] = []
        clusters: list[int] = []
        positions: list[int] = []
        for run in raw["runs"]:
            if run["fontName"] != PS_NAME:
                raise AssertionError(
                    f"CoreText used font {run['fontName']!r}, expected {PS_NAME!r}"
                )
            for gid in run["glyphs"]:
                names.append(cls.glyph_order[gid])
            advances.extend(
                _int_close(value, "advance") for value in run["advances"]
            )
            clusters.extend(run["clusters"])
            positions.extend(
                _int_close(value, "position") for value in run["positions"]
            )
        width = _int_close(raw["width"], "line width")
        # With no GPOS in the prototype, cumulative advances equal positions.
        running = 0
        for advance, position in zip(advances, positions):
            if running != position:
                raise AssertionError(
                    f"CoreText position {position} != cumulative advance {running}"
                )
            running += advance
        if running != width:
            raise AssertionError(f"CoreText advance sum {running} != line width {width}")
        return {
            "text": raw["text"],
            "names": tuple(names),
            "advances": advances,
            "clusters": clusters,
            "width": width,
            "run_count": len(raw["runs"]),
            "raw": raw,
        }

    def test_coretext_matches_harfbuzz_and_model_for_fixture_cases(self) -> None:
        response, by_id = self.run_cases(
            [{"id": case["id"], "text": case["text"]} for case in self.cases]
        )
        self.assertIn("osVersion", response)
        self.assertEqual(response["fontSize"], 1000.0)
        for case in self.cases:
            with self.subTest(case=case["id"], text=case["text"]):
                core = self.flatten(by_id[case["id"]])
                hb = shape_file(FONT_PATH, case["text"], CALT_ON)
                info = decode_normalized(hb)
                if case["text"]:
                    self.assertEqual(core["run_count"], 1)
                self.assertEqual(core["names"], tuple(case["normalized_glyphs"]))
                self.assertEqual(core["names"], hb.names)
                self.assertEqual(core["names"], expected_glyph_names(case["text"]))
                self.assertEqual(core["advances"], [g.advance for g in hb.glyphs])
                self.assertEqual(
                    core["clusters"], [g.cluster for g in hb.glyphs]
                )
                self.assertEqual(core["width"], hb.width)
                self.assertEqual(core["width"], case["width"])
                self.assertEqual(unpack_width(core["width"])[0], case["tick_count"])
                self.assertEqual(info["tick_count"], len(case["text"]))

    def test_coretext_fresh_text_retype_and_paste_equivalent(self) -> None:
        batch: list[dict] = []
        for case in self.fresh_cases:
            cid = case["id"]
            batch.append({"id": f"{cid}:prequel", "text": case["prequel"]})
            if case["mode"] == "retype":
                for index, prefix in enumerate(case["typing_prefixes"]):
                    batch.append({"id": f"{cid}:step{index}", "text": prefix})
            else:
                batch.append({"id": f"{cid}:step0", "text": case["text"]})
            batch.append({"id": f"{cid}:paste", "text": case["text"]})
            batch.append({"id": f"{cid}:direct", "text": case["text"]})

        _response, by_id = self.run_cases(batch)
        for case in self.fresh_cases:
            cid = case["id"]
            text = case["text"]
            with self.subTest(case=cid, mode=case["mode"]):
                prequel = self.flatten(by_id[f"{cid}:prequel"])
                self.assertEqual(prequel["text"], case["prequel"])

                steps = case["typing_prefixes"] if case["mode"] == "retype" else [text]
                step_results = []
                for index, prefix in enumerate(steps):
                    core_step = self.flatten(by_id[f"{cid}:step{index}"])
                    hb_step = shape_file(FONT_PATH, prefix, CALT_ON)
                    decode_normalized(hb_step)
                    self.assertEqual(core_step["names"], hb_step.names)
                    self.assertEqual(core_step["width"], hb_step.width)
                    self.assertEqual(
                        core_step["advances"], [g.advance for g in hb_step.glyphs]
                    )
                    self.assertEqual(
                        core_step["clusters"], [g.cluster for g in hb_step.glyphs]
                    )
                    self.assertEqual(
                        core_step["width"],
                        pack_width(len(prefix), walk(prefix)[-1]),
                    )
                    step_results.append(core_step)

                paste = self.flatten(by_id[f"{cid}:paste"])
                direct = self.flatten(by_id[f"{cid}:direct"])
                typed = step_results[-1]
                self.assertEqual(paste["names"], direct["names"])
                self.assertEqual(paste["width"], direct["width"])
                self.assertEqual(typed["names"], paste["names"])
                self.assertEqual(typed["advances"], paste["advances"])
                self.assertEqual(typed["clusters"], paste["clusters"])
                self.assertEqual(typed["width"], paste["width"])
                self.assertEqual(typed["run_count"], 1)

                # The retype result equals a fresh direct shape of the same text.
                hb_direct = shape_file(FONT_PATH, text, CALT_ON)
                self.assertEqual(paste["names"], hb_direct.names)
                self.assertEqual(paste["width"], hb_direct.width)

                if text == "w..f" and case.get("typing_prefixes") == [
                    "w", "w.", "w..", "w..f"
                ]:
                    self.assertEqual(
                        [item["width"] for item in step_results],
                        [650, 1250, 1850, 2610],
                    )
                    self.assertEqual(
                        [item["names"][-1] for item in step_results],
                        [
                            "state.x0y1f0",
                            "state.x0y1f0",
                            "state.x0y1f0",
                            "state.x0y1f1",
                        ],
                    )
                    self.assertEqual(step_results[1]["width"] - step_results[0]["width"], 600)
                    self.assertEqual(step_results[2]["width"] - step_results[1]["width"], 600)


if __name__ == "__main__":
    unittest.main()
