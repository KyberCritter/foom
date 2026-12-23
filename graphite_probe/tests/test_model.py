"""Reference-model tests for the synthetic signed tick recurrence."""

from __future__ import annotations

import unittest

from tests.support import load_cases, load_fresh_cases
from tickprobe.model import (
    ADV_BASE,
    BASE_GLYPHS,
    COMMAND_CHARS,
    CONTROL_GLYPHS,
    PSCALE,
    TICK_ADVANCE,
    UPM,
    V_OFFSET,
    VMAX,
    State,
    decode_advance,
    encode_advance,
    expected_control_layout,
    expected_control_width,
    expected_glyph_names,
    expected_graphite_layout,
    expected_total_width,
    step,
    walk,
    walk_runs,
)


class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cases_doc = load_cases()
        cls.cases = cls.cases_doc["cases"]
        cls.fresh = load_fresh_cases()["cases"]

    def test_constants(self) -> None:
        self.assertEqual(UPM, 1000)
        self.assertEqual(TICK_ADVANCE, 600)
        self.assertEqual(VMAX, 5)
        self.assertEqual(PSCALE, 50)
        self.assertEqual(ADV_BASE, 1500)
        self.assertEqual(V_OFFSET, 5)
        self.assertEqual(set(COMMAND_CHARS), set("wasdf."))
        self.assertEqual(set(BASE_GLYPHS), set("wasdf."))
        self.assertEqual(set(CONTROL_GLYPHS), set("wasdf."))

    def test_encode_decode_round_trip_for_signed_states(self) -> None:
        for position in range(-40, 41):
            for velocity in range(-VMAX, VMAX + 1):
                state = State(position, velocity)
                advance = encode_advance(state)
                self.assertEqual(decode_advance(advance), state)
        for bad in (1516, 1515, 1521, 1485):
            with self.subTest(advance=bad), self.assertRaises(ValueError):
                decode_advance(bad)
        with self.assertRaises(TypeError):
            decode_advance(True)  # type: ignore[arg-type]

    def test_plan_shape_uses_both_idle_ticks(self) -> None:
        states = walk("w..f")
        self.assertEqual(
            states,
            (State(2, 2), State(4, 2), State(6, 2), State(4, -2)),
        )
        self.assertEqual(states[0], states[1 - 1])
        self.assertEqual(encode_advance(states[0]), 1607)
        self.assertEqual(encode_advance(states[1]), 1707)
        self.assertEqual(encode_advance(states[2]), 1807)
        self.assertEqual(encode_advance(states[3]), 1703)
        self.assertEqual(expected_total_width("w..f"), 6824)
        self.assertEqual(
            expected_glyph_names("w..f"), ("w", "period", "period", "f")
        )

        short = walk("w.f")
        self.assertEqual(short, (State(2, 2), State(4, 2), State(2, -2)))
        self.assertEqual(expected_total_width("w.f"), 4917)
        # One fewer tick gives a different signed position and width.
        self.assertEqual(short[-1].velocity, states[-1].velocity)
        self.assertEqual(short[-1].position, states[-1].position - 2)
        self.assertEqual(expected_total_width("w..f") - expected_total_width("w.f"), 1907)
        self.assertEqual(expected_total_width("w...f"), 8831)

    def test_clamping_and_reversal(self) -> None:
        self.assertEqual(
            walk("wwww"),
            (State(2, 2), State(6, 4), State(11, 5), State(16, 5)),
        )
        self.assertEqual(
            walk("ssss"),
            (State(-2, -2), State(-6, -4), State(-11, -5), State(-16, -5)),
        )
        self.assertEqual(
            walk("dddd"),
            (State(3, 3), State(8, 5), State(13, 5), State(18, 5)),
        )
        self.assertEqual(
            walk("aaaa"),
            (State(-3, -3), State(-8, -5), State(-13, -5), State(-18, -5)),
        )
        self.assertEqual(walk("ff"), (State(0, 0), State(0, 0)))
        self.assertEqual(walk("wf"), (State(2, 2), State(0, -2)))
        self.assertEqual(walk("wfd"), (State(2, 2), State(0, -2), State(1, 1)))
        self.assertEqual(
            walk("wwf."),
            (State(2, 2), State(6, 4), State(2, -4), State(-2, -4)),
        )
        with self.assertRaises(ValueError):
            step(State(0, 0), "x")

    def test_every_fixture_matches_reference_model(self) -> None:
        self.assertGreaterEqual(len(self.cases), 20)
        for case in self.cases:
            with self.subTest(case=case["id"], text=case["text"]):
                text = case["text"]
                states = walk(text)
                advances = tuple(encode_advance(state) for state in states)
                self.assertEqual(case["states"], [list(s.to_list()) for s in states])
                self.assertEqual(case["advances"], list(advances))
                self.assertEqual(case["width"], sum(advances))
                self.assertEqual(case["width"], expected_total_width(text))
                self.assertEqual(case["graphite_glyphs"], list(expected_glyph_names(text)))
                control_names, control_advances = expected_control_layout(text)
                self.assertEqual(case["control_glyphs"], list(control_names))
                self.assertEqual(case["control_advances"], list(control_advances))
                self.assertEqual(case["control_width"], expected_control_width(text))
                self.assertEqual(case["control_width"], TICK_ADVANCE * len(text))

    def test_negative_incremental_advances_are_representable(self) -> None:
        text = "ssssssss"
        states = walk(text)
        advances = [encode_advance(state) for state in states]
        self.assertEqual(states[-1], State(-36, -5))
        self.assertEqual(advances, [1403, 1201, 950, 700, 450, 200, -50, -300])
        self.assertEqual(sum(advances), 4554)
        self.assertEqual(decode_advance(-300), State(-36, -5))

    def test_barriers_reset_the_run(self) -> None:
        self.assertEqual(walk_runs("w f"), (walk("w"), walk("f")))
        self.assertEqual(walk_runs("w.. f"), (walk("w.."), walk("f")))
        names, advances = expected_graphite_layout("w f")
        self.assertEqual(names, ("w", "space", "f"))
        self.assertEqual(advances, (1607, 600, 1505))
        self.assertEqual(expected_total_width("w f"), 3712)
        names, advances = expected_graphite_layout("wXf")
        self.assertEqual(names, ("w", ".notdef", "f"))
        self.assertEqual(advances, (1607, 600, 1505))
        names, advances = expected_graphite_layout("w.. f")
        self.assertEqual(names, ("w", "period", "period", "space", "f"))
        self.assertEqual(advances, (1607, 1707, 1807, 600, 1505))
        self.assertEqual(expected_total_width("w.. f"), 7226)
        control_names, control_advances = expected_control_layout("w f")
        self.assertEqual(control_names, ("control.w", "space", "control.f"))
        self.assertEqual(control_advances, (600, 600, 600))
        self.assertEqual(expected_control_width("w f"), 1800)

    def test_fresh_fixture_inputs_and_plan_prefixes(self) -> None:
        valid = set(COMMAND_CHARS)
        for case in self.fresh:
            with self.subTest(case=case["id"]):
                self.assertTrue(set(case["prequel"]) <= valid)
                self.assertTrue(set(case["text"]) <= valid)
                prefixes = case.get("typing_prefixes", [])
                if case["mode"] == "retype":
                    self.assertTrue(prefixes)
                    self.assertEqual(prefixes[-1], case["text"])
                else:
                    self.assertEqual(case["mode"], "paste")
                for prefix in prefixes:
                    self.assertTrue(set(prefix) <= valid)
        plan = next(
            case for case in self.fresh
            if case["id"] == "fresh-retype-plan-example"
        )
        self.assertEqual(
            [expected_total_width(prefix) for prefix in plan["typing_prefixes"]],
            plan["expected_prefix_widths"],
        )
        self.assertEqual(
            [[list(s.to_list()) for s in walk(prefix)] for prefix in plan["typing_prefixes"]],
            plan["expected_prefix_states"],
        )


if __name__ == "__main__":
    unittest.main()
