"""Same-font switching tests: Graphite arithmetic vs. GSUB control."""

from __future__ import annotations

import unittest

from tests.support import (
    FONT_PATH,
    ensure_font,
    load_cases,
    load_fresh_cases,
    require_toolchain,
)
from tickprobe.model import (
    expected_control_layout,
    expected_graphite_layout,
    walk,
)
from tickprobe.shape import (
    classify_result,
    decode_control_result,
    decode_graphite_result,
    hb_pick_available_shapers,
    shape_hb_pick,
    shape_uharfbuzz,
    uharfbuzz_available_shapers,
)

TOOLCHAIN = None


def setUpModule() -> None:
    global TOOLCHAIN
    TOOLCHAIN = require_toolchain()
    ensure_font(TOOLCHAIN)


class SwitchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cases = load_cases()["cases"]
        cls.fresh_cases = load_fresh_cases()["cases"]

    def hb(self, text: str, shaper: str, features=None):
        return shape_hb_pick(
            FONT_PATH, text, shaper, toolchain=TOOLCHAIN, features=features
        )

    def test_uharfbuzz_has_no_graphite_and_uses_gsub_control(self) -> None:
        shapers = uharfbuzz_available_shapers()
        self.assertNotIn("graphite2", shapers)
        self.assertIn("ot", shapers)
        result = shape_uharfbuzz(FONT_PATH, "w..f", {"calt": 1})
        self.assertEqual(
            result.names, ("control.w", "control.idle", "control.idle", "control.f")
        )
        self.assertEqual(result.advances, (600, 600, 600, 600))
        self.assertEqual(result.width, 2400)
        self.assertEqual(classify_result(result), "gsub-control")
        decoded = decode_control_result(result)
        self.assertTrue(decoded["static_mapping_matches"])

    def test_one_harfbuzz_binary_selects_graphite2_or_ot_on_same_font(self) -> None:
        shapers = hb_pick_available_shapers(toolchain=TOOLCHAIN)
        self.assertIn("graphite2", shapers)
        self.assertIn("ot", shapers)

        graphite = self.hb("w..f", "graphite2")
        ot = self.hb("w..f", "ot")
        auto = self.hb("w..f", "auto")
        self.assertEqual(graphite.names, ("w", "period", "period", "f"))
        self.assertEqual(graphite.advances, (1607, 1707, 1807, 1703))
        self.assertEqual(graphite.width, 6824)
        self.assertEqual(classify_result(graphite), "graphite-arithmetic")

        self.assertEqual(
            ot.names, ("control.w", "control.idle", "control.idle", "control.f")
        )
        self.assertEqual(ot.advances, (600, 600, 600, 600))
        self.assertEqual(ot.width, 2400)
        self.assertEqual(classify_result(ot), "gsub-control")

        # HarfBuzz's automatic shaper order chooses Graphite when available.
        self.assertEqual(classify_result(auto), "graphite-arithmetic")
        self.assertEqual(auto.names, graphite.names)
        self.assertEqual(auto.advances, graphite.advances)
        self.assertEqual(auto.width, graphite.width)
        self.assertNotEqual(graphite.names, ot.names)
        self.assertNotEqual(graphite.width, ot.width)

    def test_all_fixture_cases_switch_to_static_gsub_control_without_graphite(
        self,
    ) -> None:
        for case in self.cases:
            with self.subTest(case=case["id"], text=case["text"]):
                text = case["text"]
                for label, result in (
                    ("hb ot", self.hb(text, "ot")),
                    ("uharfbuzz", shape_uharfbuzz(FONT_PATH, text, {"calt": 1})),
                ):
                    self.assertEqual(
                        list(result.names), case["control_glyphs"], label
                    )
                    self.assertEqual(
                        list(result.advances), case["control_advances"], label
                    )
                    self.assertEqual(result.width, case["control_width"], label)
                    self.assertEqual(result.width, 600 * len(text), label)
                    self.assertEqual(
                        list(result.clusters), list(range(len(text))), label
                    )
                    if text:
                        self.assertEqual(classify_result(result), "gsub-control", label)
                        decoded = decode_control_result(result)
                        self.assertTrue(decoded["static_mapping_matches"], label)
                        names, advances = expected_control_layout(text)
                        self.assertEqual(result.names, names, label)
                        self.assertEqual(result.advances, advances, label)
                    else:
                        self.assertEqual(classify_result(result), "empty", label)

    def test_feature_namespaces_are_separate_per_shaper(self) -> None:
        # OT path: calc is irrelevant; calt=0 returns base glyphs at 600.
        ot_ignores_calc = self.hb("w..f", "ot", ["calc=off"])
        self.assertEqual(classify_result(ot_ignores_calc), "gsub-control")
        self.assertEqual(ot_ignores_calc.width, 2400)
        ot_calt_off = self.hb("w..f", "ot", ["calt=0"])
        self.assertEqual(ot_calt_off.names, ("w", "period", "period", "f"))
        self.assertEqual(ot_calt_off.advances, (600, 600, 600, 600))
        self.assertEqual(classify_result(ot_calt_off), "baseline")
        uhb_calc_off = shape_uharfbuzz(FONT_PATH, "w..f", {"calc": 0, "calt": 1})
        self.assertEqual(classify_result(uhb_calc_off), "gsub-control")
        uhb_calt_off = shape_uharfbuzz(FONT_PATH, "w..f", {"calt": 0})
        self.assertEqual(classify_result(uhb_calt_off), "baseline")

        # Graphite path: calt is irrelevant; calc=off returns base glyphs at 600.
        graphite_ignores_calt = self.hb("w..f", "graphite2", ["calt=0"])
        self.assertEqual(classify_result(graphite_ignores_calt), "graphite-arithmetic")
        self.assertEqual(graphite_ignores_calt.width, 6824)
        graphite_calc_off = self.hb("w..f", "graphite2", ["calc=off"])
        self.assertEqual(classify_result(graphite_calc_off), "baseline")
        self.assertEqual(graphite_calc_off.advances, (600, 600, 600, 600))
        self.assertEqual(graphite_calc_off.width, 2400)

    def test_fresh_text_retype_paste_switch_on_same_font(self) -> None:
        for case in self.fresh_cases:
            with self.subTest(case=case["id"], mode=case["mode"]):
                text = case["text"]
                prequel = case["prequel"]
                steps = (
                    case["typing_prefixes"]
                    if case["mode"] == "retype"
                    else [text]
                )

                # Graphite path in a fresh buffer after the prequel.
                g_pre = self.hb(prequel, "graphite2")
                decode_graphite_result(g_pre)
                g_steps = [self.hb(prefix, "graphite2") for prefix in steps]
                g_paste = self.hb(text, "graphite2")
                g_direct = g_steps[-1]
                for prefix, result in zip(steps, g_steps):
                    self.assertEqual(classify_result(result), "graphite-arithmetic")
                    self.assertEqual(
                        decode_graphite_result(result)["states"],
                        [list(s.to_list()) for s in walk(prefix)],
                    )
                    self.assertEqual(
                        result.names, expected_graphite_layout(prefix)[0]
                    )
                self.assertEqual(g_steps[-1], g_paste)
                self.assertEqual(g_direct.names, g_paste.names)
                self.assertEqual(g_direct.advances, g_paste.advances)
                self.assertEqual(g_direct.width, g_paste.width)
                if "expected_prefix_widths" in case:
                    self.assertEqual(
                        [r.width for r in g_steps], case["expected_prefix_widths"]
                    )

                # GSUB control path: HB forced to ot and Graphite-less uharfbuzz.
                ot_pre = self.hb(prequel, "ot")
                self.assertEqual(classify_result(ot_pre), "gsub-control")
                ot_steps = [self.hb(prefix, "ot") for prefix in steps]
                ot_paste = self.hb(text, "ot")
                uhb_steps = [
                    shape_uharfbuzz(FONT_PATH, prefix, {"calt": 1})
                    for prefix in steps
                ]
                uhb_paste = shape_uharfbuzz(FONT_PATH, text, {"calt": 1})
                for prefix, ot_result, uhb_result in zip(steps, ot_steps, uhb_steps):
                    names, advances = expected_control_layout(prefix)
                    for result in (ot_result, uhb_result):
                        self.assertEqual(classify_result(result), "gsub-control")
                        self.assertEqual(result.names, names)
                        self.assertEqual(result.advances, advances)
                        self.assertEqual(result.width, 600 * len(prefix))
                self.assertEqual(ot_steps[-1], ot_paste)
                self.assertEqual(uhb_steps[-1], uhb_paste)
                self.assertEqual(ot_paste.names, uhb_paste.names)
                self.assertEqual(ot_paste.advances, uhb_paste.advances)
                self.assertEqual(ot_paste.width, uhb_paste.width)

                # The two paths really differ on the same font.
                self.assertNotEqual(g_paste.names, ot_paste.names)
                self.assertNotEqual(g_paste.width, ot_paste.width)

    def test_space_barrier_switches_path_consistently(self) -> None:
        graphite = self.hb("w f", "graphite2")
        self.assertEqual(graphite.names, ("w", "space", "f"))
        self.assertEqual(graphite.advances, (1607, 600, 1505))
        self.assertEqual(graphite.width, 3712)
        self.assertEqual(
            decode_graphite_result(graphite)["states"], [[2, 2], None, [0, 0]]
        )
        for result in (self.hb("w f", "ot"), shape_uharfbuzz(FONT_PATH, "w f")):
            self.assertEqual(result.names, ("control.w", "space", "control.f"))
            self.assertEqual(result.advances, (600, 600, 600))
            self.assertEqual(result.width, 1800)
            self.assertEqual(classify_result(result), "gsub-control")


if __name__ == "__main__":
    unittest.main()
