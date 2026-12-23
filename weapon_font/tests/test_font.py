"""HarfBuzz and CoreText tests for the stock-GSUB pistol state-machine font."""

from __future__ import annotations

import random
import shutil
import subprocess
import sys
import unittest

from fontTools.ttLib import TTFont

from tests.support import (
    CORETEXT_HELPER,
    CORETEXT_SOURCE,
    FONT_PATH,
    ROOT,
    ensure_font,
    load_cases,
    machine,
)
from weaponfont.model import EVENTS, SHOT_BONUS, TICK_ADVANCE
from weaponfont.shape import (
    classify_result,
    decode_result,
    resolve_coretext_names,
    shape_coretext,
    shape_harfbuzz,
)


def setUpModule() -> None:
    ensure_font()


class HarfBuzzFontTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.m = machine()
        cls.cases = load_cases()["cases"]
        cls.direct = {
            case["text"]: shape_harfbuzz(FONT_PATH, case["text"], {"calt": 1})
            for case in cls.cases
        }

    def test_every_fixture_shapes_to_live_fsm_sequence(self) -> None:
        for case in self.cases:
            with self.subTest(case=case["id"], text=case["text"]):
                result = self.direct[case["text"]]
                if case["text"]:
                    self.assertEqual(classify_result(result, self.m), "weapon-fsm")
                else:
                    self.assertEqual(classify_result(result, self.m), "empty")
                self.assertEqual(list(result.names), case["glyphs"])
                self.assertEqual(list(result.advances), case["advances"])
                self.assertEqual(result.width, case["width"])
                self.assertEqual(list(result.clusters), list(range(len(case["text"]))))
                self.assertTrue(
                    all(g.x_offset == 0 and g.y_offset == 0 for g in result.glyphs)
                )
                if case["text"]:
                    decoded = decode_result(result, self.m)
                    self.assertEqual(decoded["shots"], case["shots"])
                    self.assertEqual(decoded["shot_ticks"], case["shot_ticks"])
                    self.assertEqual(decoded["ammo_remaining"], case["ammo_remaining"])
                    self.assertEqual(decoded["final_state"], case["final_state"])
                    self.assertEqual(decoded["final_glyph"], case["final_glyph"])
                    self.assertEqual(decoded["states"], case["states"])
                    self.assertTrue(
                        decoded["width_decode"]["tick_count"] == len(case["text"])
                        and decoded["width_decode"]["shots"] == case["shots"]
                        and decoded["width_decode"]["ammo_remaining"]
                        == case["ammo_remaining"]
                    )

    def test_calt_off_is_flat_baseline(self) -> None:
        for text in ("", "f", "f" * 19, "f" * 40, "." * 17, "f" * 15 + " " + "f" * 20):
            with self.subTest(text=text):
                result = shape_harfbuzz(FONT_PATH, text, {"calt": 0})
                expected_names = tuple(
                    {"f": "f", ".": "period", " ": "space"}.get(ch, ".notdef")
                    for ch in text
                )
                self.assertEqual(result.names, expected_names)
                self.assertEqual(result.advances, (TICK_ADVANCE,) * len(text))
                self.assertEqual(result.width, TICK_ADVANCE * len(text))
                self.assertEqual(
                    classify_result(result, self.m), "baseline" if text else "empty"
                )

    def test_prefix_causality_in_shaper(self) -> None:
        # Output for ticks 1..k is identical whether the transcript ends at k
        # or continues with an arbitrary suffix. This is live state, not a
        # lookup of complete transcripts.
        for text in (
            "f" * 40,
            "f" * 28 + "." + "f" * 12,
            "f" * 15 + "." * 20 + "f" + "." * 10,
            "f" * 15 + " " + "f" * 20,
            ".".join(["f" * 15 + "." * 12] * 2),
        ):
            full = shape_harfbuzz(FONT_PATH, text, {"calt": 1})
            for end in range(len(text) + 1):
                prefix = text[:end]
                prefix_result = shape_harfbuzz(FONT_PATH, prefix, {"calt": 1})
                with self.subTest(text=text, end=end):
                    self.assertEqual(prefix_result.names, full.names[:end])
                    self.assertEqual(prefix_result.advances, full.advances[:end])
                    self.assertEqual(
                        prefix_result.width, sum(full.advances[:end])
                    )
                    self.assertEqual(
                        decode_result(prefix_result, self.m)["final_state"],
                        decode_result(full, self.m)["states"][end - 1]
                        if end
                        else self.m.initial_state,
                    )

    def test_random_transcripts_match_model(self) -> None:
        rng = random.Random(20261223)
        for index in range(60):
            length = rng.choice([0, 1, 2, 5, 10, 14, 15, 19, 29, 40, 60, 90, 140])
            text = "".join(rng.choice(EVENTS) for _ in range(length))
            with self.subTest(index=index, text=text):
                result = shape_harfbuzz(FONT_PATH, text, {"calt": 1})
                sim = self.m.simulate(text)
                self.assertEqual(result.names, sim.glyphs)
                self.assertEqual(result.advances, sim.advances)
                self.assertEqual(result.width, sim.width)
                self.assertEqual(
                    result.width, TICK_ADVANCE * len(text) + SHOT_BONUS * sim.shots
                )
                if text:
                    decoded = decode_result(result, self.m)
                    self.assertEqual(decoded["shot_ticks"], list(sim.shot_ticks))
                    self.assertEqual(decoded["ammo_remaining"], sim.ammo_remaining)
                else:
                    self.assertEqual(result.glyphs, ())

    def test_alternate_fire_timing_examples_in_shaper(self) -> None:
        cases = {
            "f" * 14 + "." * 3: (),
            "f" * 15 + "." * 12: (19,),
            "f" * 40: (19, 33),
            "f" * 28 + "." + "f" * 12: (19, 38),
            "f" * 28 + "." + "f" + "." * 12: (19,),
            "f" * 15 + "." * 20 + "f" + "." * 10: (19, 40),
        }
        for text, expected_shots in cases.items():
            with self.subTest(text=text):
                decoded = decode_result(shape_harfbuzz(FONT_PATH, text), self.m)
                self.assertEqual(decoded["shot_ticks"], list(expected_shots))
                self.assertEqual(decoded["ammo_remaining"], 50 - len(expected_shots))
        # Held fire vs recovery timing shifts the second shot from 33 to 38.
        held = decode_result(shape_harfbuzz(FONT_PATH, "f" * 40), self.m)
        recovered = decode_result(
            shape_harfbuzz(FONT_PATH, "f" * 28 + "." + "f" * 12), self.m
        )
        self.assertEqual(held["shot_ticks"][1], 33)
        self.assertEqual(recovered["shot_ticks"][1], 38)

    def test_gsub_structure_is_small_stock_fsm(self) -> None:
        font = TTFont(FONT_PATH)
        self.assertEqual(
            sorted(font.keys()),
            [
                "GSUB",
                "GlyphOrder",
                "OS/2",
                "cmap",
                "glyf",
                "head",
                "hhea",
                "hmtx",
                "loca",
                "maxp",
                "name",
                "post",
            ],
        )
        self.assertEqual(len(font.getGlyphOrder()), 69)
        self.assertEqual(font.getGlyphOrder()[:4], [".notdef", "space", "period", "f"])
        for name in self.m.reachable_glyphs:
            self.assertIn(name, font.getGlyphOrder())
        for name in ("tick.dot.p1_4", "tick.f.ready", "tick.f.p4_5"):
            self.assertNotIn(name, font.getGlyphOrder())
        gsub = font["GSUB"].table
        self.assertEqual(len(gsub.LookupList.Lookup), 66)
        single = [l for l in gsub.LookupList.Lookup if l.LookupType == 1]
        chained = [l for l in gsub.LookupList.Lookup if l.LookupType == 6]
        self.assertEqual((len(single), len(chained)), (65, 1))
        self.assertTrue(all(l.LookupFlag == 0 for l in gsub.LookupList.Lookup))
        step = chained[0]
        self.assertEqual(step.LookupFlag, 0)
        self.assertEqual(len(step.SubTable), 1)
        self.assertEqual(step.SubTable[0].Format, 2)  # compact class-based chained context
        self.assertEqual(
            [(r.FeatureTag, list(r.Feature.LookupListIndex)) for r in gsub.FeatureList.FeatureRecord],
            [("calt", [65])],
        )
        self.assertEqual(
            sorted(r.ScriptTag for r in gsub.ScriptList.ScriptRecord), ["DFLT", "latn"]
        )
        # Only the shot state carries the 10-unit width bonus.
        bonus = [name for name in font.getGlyphOrder() if font["hmtx"][name][0] == 610]
        self.assertEqual(sorted(bonus), ["tick.dot.p2_6", "tick.f.p2_6"])
        for name in font.getGlyphOrder():
            if name not in bonus:
                self.assertEqual(font["hmtx"][name][0], 600)
        self.assertEqual(font["post"].formatType, 2.0)
        self.assertEqual(font["cmap"].getBestCmap(), {32: "space", 46: "period", 102: "f"})


@unittest.skipUnless(sys.platform == "darwin", "CoreText is macOS-only")
class CoreTextFontTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.swiftc = shutil.which("swiftc")
        if not cls.swiftc:
            raise unittest.SkipTest("swiftc not found; cannot build CoreText helper")
        build = subprocess.run(
            [cls.swiftc, "-O", str(CORETEXT_SOURCE), "-o", str(CORETEXT_HELPER)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if build.returncode != 0:
            raise RuntimeError(f"swiftc failed:\n{build.stdout}\n{build.stderr}")
        cls.m = machine()
        cls.cases = load_cases()["cases"]
        cls.glyph_order = TTFont(FONT_PATH).getGlyphOrder()

    def shape(self, text: str):
        return resolve_coretext_names(
            shape_coretext(FONT_PATH, text, CORETEXT_HELPER), self.glyph_order
        )

    def test_coretext_matches_harfbuzz_and_model(self) -> None:
        for case in self.cases:
            with self.subTest(case=case["id"], text=case["text"]):
                ct = self.shape(case["text"])
                hb = shape_harfbuzz(FONT_PATH, case["text"], {"calt": 1})
                self.assertEqual(ct.names, tuple(case["glyphs"]))
                self.assertEqual(ct.names, hb.names)
                self.assertEqual(ct.advances, tuple(case["advances"]))
                self.assertEqual(ct.advances, hb.advances)
                self.assertEqual(ct.width, case["width"])
                self.assertEqual(ct.width, hb.width)
                if case["text"]:
                    self.assertEqual(classify_result(ct, self.m), "weapon-fsm")
                    decoded = decode_result(ct, self.m)
                    self.assertEqual(decoded["shot_ticks"], case["shot_ticks"])
                    self.assertEqual(decoded["ammo_remaining"], case["ammo_remaining"])
                else:
                    self.assertEqual(classify_result(ct, self.m), "empty")

    def test_coretext_early_and_alternate_timing_prefixes(self) -> None:
        texts = (
            "f" * 14 + "." * 3,
            "f" * 15 + "." * 12,
            "f" * 40,
            "f" * 28 + "." + "f" * 12,
            "f" * 28 + "." + "f" + "." * 12,
            "f" * 15 + "." * 20 + "f" + "." * 10,
        )
        for text in texts:
            with self.subTest(text=text):
                full = self.shape(text)
                sim = self.m.simulate(text)
                self.assertEqual(full.names, sim.glyphs)
                self.assertEqual(full.advances, sim.advances)
                self.assertEqual(full.width, sim.width)
                # Check boundary prefixes around readiness, shot, and refire.
                for end in sorted({0, 1, 14, 15, 19, 29, 33, 34, len(text)} & set(range(len(text) + 1))):
                    prefix = self.shape(text[:end])
                    self.assertEqual(prefix.names, sim.glyphs[:end])
                    self.assertEqual(prefix.advances, sim.advances[:end])


if __name__ == "__main__":
    unittest.main()
