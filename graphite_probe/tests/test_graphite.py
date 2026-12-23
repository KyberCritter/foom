"""Graphite-path tests: HarfBuzz+Graphite2, standalone gr2fonttest, and model."""

from __future__ import annotations

import random
import unittest

from tests.support import (
    FONT_PATH,
    ensure_font,
    load_cases,
    load_fresh_cases,
    require_toolchain,
)
from tickprobe.model import (
    State,
    decode_advance,
    encode_advance,
    expected_graphite_layout,
    expected_total_width,
    walk,
)
from tickprobe.shape import (
    classify_result,
    decode_graphite_result,
    hb_pick_available_shapers,
    shape_gr2fonttest,
    shape_hb_pick,
)

TOOLCHAIN = None


def setUpModule() -> None:
    global TOOLCHAIN
    TOOLCHAIN = require_toolchain()
    ensure_font(TOOLCHAIN)


class GraphiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cases = load_cases()["cases"]
        cls.fresh_cases = load_fresh_cases()["cases"]
        cls.direct = {
            case["text"]: shape_hb_pick(
                FONT_PATH, case["text"], "graphite2", toolchain=TOOLCHAIN
            )
            for case in cls.cases
        }

    def shape(self, text: str, features=None, shaper: str = "graphite2"):
        return shape_hb_pick(
            FONT_PATH, text, shaper, toolchain=TOOLCHAIN, features=features
        )

    def test_shaper_list_and_versions(self) -> None:
        shapers = hb_pick_available_shapers(toolchain=TOOLCHAIN)
        self.assertIn("graphite2", shapers)
        self.assertIn("ot", shapers)
        self.assertNotIn("coretext", shapers)  # built without CoreText shaper
        result = self.direct["w..f"]
        self.assertEqual(result.engine_version, "12.1.0")
        self.assertEqual(classify_result(result), "graphite-arithmetic")

    def test_graphite_fixture_cases_match_model(self) -> None:
        for case in self.cases:
            with self.subTest(case=case["id"], text=case["text"]):
                text = case["text"]
                result = self.direct[text]
                self.assertTrue(result.glyphs or text == "")
                self.assertEqual(list(result.names), case["graphite_glyphs"])
                self.assertEqual(list(result.advances), case["advances"])
                self.assertEqual(result.width, case["width"])
                self.assertEqual(result.width, expected_total_width(text))
                self.assertEqual(list(result.clusters), list(range(len(text))))
                self.assertTrue(
                    all(g.x_offset == 0 and g.y_offset == 0 for g in result.glyphs)
                )
                if text == "":
                    self.assertEqual(classify_result(result), "empty")
                    continue
                self.assertEqual(classify_result(result), "graphite-arithmetic")
                decoded = decode_graphite_result(result)
                self.assertEqual(decoded["states"], case["states"])
                self.assertEqual(decoded["advances"], case["advances"])
                self.assertTrue(decoded["width_matches_reference"])

    def test_standalone_gr2fonttest_engine_matches_model(self) -> None:
        for case in self.cases:
            if case["text"] == "":
                # gr2fonttest prints its feature list instead of a width table
                # for empty text; empty is covered by HarfBuzz graphite2 above.
                continue
            with self.subTest(case=case["id"], text=case["text"]):
                result = shape_gr2fonttest(FONT_PATH, case["text"], toolchain=TOOLCHAIN)
                self.assertEqual(list(result.names), case["graphite_glyphs"])
                self.assertEqual(list(result.advances), case["advances"])
                self.assertEqual(result.width, case["width"])
                self.assertEqual(result.clusters, tuple(range(len(case["text"]))))
                self.assertEqual(classify_result(result), "graphite-arithmetic")
                self.assertEqual(
                    decode_graphite_result(result)["states"], case["states"]
                )
                hb_result = self.direct[case["text"]]
                self.assertEqual(result.names, hb_result.names)
                self.assertEqual(result.advances, hb_result.advances)
                self.assertEqual(result.width, hb_result.width)

    def test_key_signed_arithmetic_examples(self) -> None:
        w_dot_dot_f = self.shape("w..f")
        self.assertEqual(w_dot_dot_f.names, ("w", "period", "period", "f"))
        self.assertEqual(w_dot_dot_f.advances, (1607, 1707, 1807, 1703))
        self.assertEqual(w_dot_dot_f.width, 6824)
        self.assertEqual(
            decode_graphite_result(w_dot_dot_f)["states"],
            [[2, 2], [4, 2], [6, 2], [4, -2]],
        )
        w_dot_f = self.shape("w.f")
        self.assertEqual(w_dot_f.advances, (1607, 1707, 1603))
        self.assertEqual(w_dot_f.width, 4917)
        self.assertEqual(
            decode_graphite_result(w_dot_f)["states"],
            [[2, 2], [4, 2], [2, -2]],
        )
        self.assertEqual(w_dot_dot_f.width - w_dot_f.width, 1907)

        self.assertEqual(self.shape("wwww").width, 7786)
        self.assertEqual(
            decode_graphite_result(self.shape("wwww"))["states"],
            [[2, 2], [6, 4], [11, 5], [16, 5]],
        )
        ssss = self.shape("ssss")
        self.assertEqual(ssss.advances, (1403, 1201, 950, 700))
        self.assertEqual(ssss.width, 4254)
        self.assertEqual(
            decode_graphite_result(ssss)["states"],
            [[-2, -2], [-6, -4], [-11, -5], [-16, -5]],
        )
        # Signed arithmetic can produce negative per-glyph advances while the
        # total width remains positive for this bounded fixture.
        long_s = self.shape("ssssssss")
        self.assertEqual(long_s.advances[-2:], (-50, -300))
        self.assertEqual(long_s.width, 4554)
        self.assertEqual(decode_advance(long_s.advances[-1]), State(-36, -5))

    def test_feature_controls_and_namespaces(self) -> None:
        # Graphite "calc=off" disables all positioning passes -> base advances.
        for result in (
            self.shape("w..f", ["calc=off"]),
            shape_gr2fonttest(
                FONT_PATH, "w..f", toolchain=TOOLCHAIN, features=["calc=off"]
            ),
        ):
            self.assertEqual(result.names, ("w", "period", "period", "f"))
            self.assertEqual(result.advances, (600, 600, 600, 600))
            self.assertEqual(result.width, 2400)
            self.assertEqual(classify_result(result), "baseline")

        # OpenType "calt=0" does not disable Graphite: namespaces are separate.
        calt_off = self.shape("w..f", ["calt=0"])
        self.assertEqual(classify_result(calt_off), "graphite-arithmetic")
        self.assertEqual(calt_off.advances, (1607, 1707, 1807, 1703))
        self.assertEqual(calt_off.width, 6824)

        # Explicit on matches the default glyphs/advances/width.
        calc_on = self.shape("w..f", ["calc=on"])
        self.assertEqual(calc_on.names, self.direct["w..f"].names)
        self.assertEqual(calc_on.advances, self.direct["w..f"].advances)
        self.assertEqual(calc_on.width, self.direct["w..f"].width)
        self.assertEqual(classify_result(calc_on), "graphite-arithmetic")

    def test_graphite_fresh_retype_and_paste_equivalent(self) -> None:
        plan_checked = False
        for case in self.fresh_cases:
            with self.subTest(case=case["id"], mode=case["mode"]):
                prequel = self.shape(case["prequel"])
                self.assertEqual(prequel.text, case["prequel"])
                self.assertEqual(classify_result(prequel), "graphite-arithmetic")
                self.assertEqual(
                    decode_graphite_result(prequel)["states"],
                    [list(s.to_list()) for s in walk(case["prequel"])],
                )

                steps = (
                    case["typing_prefixes"]
                    if case["mode"] == "retype"
                    else [case["text"]]
                )
                step_results = []
                for prefix in steps:
                    result = self.shape(prefix)
                    self.assertEqual(classify_result(result), "graphite-arithmetic")
                    decoded = decode_graphite_result(result)
                    self.assertEqual(
                        decoded["states"], [list(s.to_list()) for s in walk(prefix)]
                    )
                    self.assertEqual(result.width, expected_total_width(prefix))
                    step_results.append(result)

                paste = self.shape(case["text"])
                direct = self.direct[case["text"]]
                typed = step_results[-1]
                self.assertEqual(paste, direct)
                self.assertEqual(typed, paste)
                self.assertEqual(typed.names, direct.names)
                self.assertEqual(typed.advances, direct.advances)
                self.assertEqual(typed.width, direct.width)

                if "expected_prefix_widths" in case:
                    plan_checked = True
                    self.assertEqual(
                        [result.width for result in step_results],
                        case["expected_prefix_widths"],
                    )
                    self.assertEqual(
                        [decode_graphite_result(result)["states"] for result in step_results],
                        case["expected_prefix_states"],
                    )
        self.assertTrue(plan_checked)

    def test_known_negative_origin_limitation_documented(self) -> None:
        # Once cumulative advance origin goes below zero (14 consecutive s
        # ticks here), raw Graphite2/gr2fonttest still matches the model, but
        # HarfBuzz's Graphite2 shim adjusts cluster advances/offsets.
        text = "s" * 14
        raw = shape_gr2fonttest(FONT_PATH, text, toolchain=TOOLCHAIN)
        self.assertEqual(raw.width, expected_total_width(text))
        self.assertEqual(raw.width, -2496)
        self.assertEqual(
            decode_graphite_result(raw)["states"],
            [list(s.to_list()) for s in walk(text)],
        )
        hb_graphite = self.shape(text)
        self.assertEqual(classify_result(hb_graphite), "other")
        self.assertNotEqual(hb_graphite.width, expected_total_width(text))
        self.assertEqual(hb_graphite.width, -3192)
        # The negative-width range is outside the supported/compared probe
        # domain; fixtures keep cumulative origins non-negative.

    def test_barriers_and_long_bounded_run(self) -> None:
        barrier = self.shape("w f")
        self.assertEqual(barrier.names, ("w", "space", "f"))
        self.assertEqual(barrier.advances, (1607, 600, 1505))
        self.assertEqual(barrier.width, 3712)
        decoded = decode_graphite_result(barrier)
        self.assertEqual(decoded["states"], [[2, 2], None, [0, 0]])
        self.assertEqual(decoded["command_runs"], ["w", "f"])

        # Non-command glyphs break the recurrence and keep their fixed advance.
        unknown = self.shape("wXf")
        self.assertEqual(unknown.names, ("w", ".notdef", "f"))
        self.assertEqual(unknown.advances, (1607, 600, 1505))
        self.assertEqual(unknown.width, 3712)

        long_text = "wf" * 100  # 200 ticks, bounded state, positive widths
        long_result = self.shape(long_text)
        self.assertEqual(len(long_result.glyphs), 200)
        names, advances = expected_graphite_layout(long_text)
        self.assertEqual(long_result.names, names)
        self.assertEqual(long_result.advances, advances)
        self.assertEqual(long_result.width, expected_total_width(long_text))
        self.assertGreater(long_result.width, 0)
        self.assertEqual(
            decode_graphite_result(long_result)["states"],
            [list(s.to_list()) for s in walk(long_text)],
        )

    def test_random_command_strings_match_model(self) -> None:
        rng = random.Random(20261223)
        alphabet = "wasdf."
        for index in range(40):
            length = rng.choice([0, 1, 2, 3, 4, 5, 7, 9, 12, 16, 24])
            text = "".join(rng.choice(alphabet) for _ in range(length))
            with self.subTest(index=index, text=text):
                result = self.shape(text)
                names, advances = expected_graphite_layout(text)
                self.assertEqual(result.names, names)
                self.assertEqual(result.advances, advances)
                self.assertEqual(result.width, sum(advances))
                if text:
                    decoded = decode_graphite_result(result)
                    self.assertEqual(
                        decoded["states"], [list(s.to_list()) for s in walk(text)]
                    )
                    self.assertEqual(
                        [g.advance for g in result.glyphs],
                        [encode_advance(s) for s in walk(text)],
                    )
                    self.assertEqual(result.width, expected_total_width(text))


if __name__ == "__main__":
    unittest.main()
