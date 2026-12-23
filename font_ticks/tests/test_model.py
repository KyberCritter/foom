"""Reference-model and fixture consistency tests (no font needed)."""

from __future__ import annotations

import unittest

from tests.support import load_cases, load_fresh_cases
from tickfont.model import (
    ALL_STATES,
    COMMANDS,
    STATE_ADVANCE_MIN,
    STATE_ADVANCE_STEP,
    STATE_COUNT,
    TICK_ADVANCE,
    UPM,
    State,
    expected_glyph_names,
    pack_width,
    state_from_advance,
    step,
    tag_glyph_name,
    text_from_tag_names,
    unpack_width,
    walk,
)


class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cases = load_cases()["cases"]
        cls.fresh = load_fresh_cases()["cases"]

    def test_constants_are_packed_safely(self) -> None:
        self.assertEqual(UPM, 1000)
        self.assertEqual(TICK_ADVANCE, 600)
        self.assertEqual(STATE_COUNT, 32)
        max_advance = max(state.advance for state in ALL_STATES)
        min_advance = min(state.advance for state in ALL_STATES)
        self.assertEqual(min_advance, STATE_ADVANCE_MIN)
        self.assertEqual(max_advance, STATE_ADVANCE_MIN + STATE_ADVANCE_STEP * 31)
        self.assertLess(max_advance, TICK_ADVANCE)

    def test_state_codes_round_trip(self) -> None:
        seen = set()
        for code in range(STATE_COUNT):
            state = State.from_code(code)
            self.assertEqual(state.code, code)
            self.assertEqual(State.from_glyph_name(state.glyph_name), state)
            self.assertEqual(state_from_advance(state.advance), state)
            self.assertEqual(
                state.advance, STATE_ADVANCE_MIN + STATE_ADVANCE_STEP * code
            )
            seen.add((state.x, state.y, state.flag))
        self.assertEqual(len(seen), STATE_COUNT)

    def test_walk_is_one_transition_per_tick(self) -> None:
        state = State()
        for index, ch in enumerate("w..f"):
            state = step(state, ch)
            self.assertEqual(walk("w..f")[index], state)
        self.assertEqual(state, State(0, 1, 1))
        states = walk("w..f")
        self.assertEqual(states[0], states[1])
        self.assertEqual(states[1], states[2])
        self.assertEqual(states[2], State(0, 1, 0))
        self.assertEqual(states[3], State(0, 1, 1))

    def test_clamping_and_flag(self) -> None:
        self.assertEqual(walk("wwww")[-1], State(0, 3, 0))
        self.assertEqual(walk("ssss")[-1], State(0, 0, 0))
        self.assertEqual(walk("dddd")[-1], State(3, 0, 0))
        self.assertEqual(walk("aaaa")[-1], State(0, 0, 0))
        self.assertEqual(walk("ff")[-1], State(0, 0, 0))
        self.assertEqual(walk("f")[-1], State(0, 0, 1))
        self.assertEqual(walk("....")[-1], State(0, 0, 0))

    def test_plan_example_width_and_sequence(self) -> None:
        ticks = "w..f"
        state = walk(ticks)[-1]
        self.assertEqual(expected_glyph_names(ticks), (
            "tag.w", "tag.idle", "tag.idle", "tag.f", "state.x0y1f1"
        ))
        self.assertEqual(pack_width(4, state), 2610)
        self.assertEqual(unpack_width(2610), (4, state))
        # One fewer tick keeps the same final state but loses 600 units.
        self.assertEqual(pack_width(3, state), 2010)
        self.assertEqual(unpack_width(2010), (3, state))

    def test_tag_names_round_trip_to_ticks(self) -> None:
        for ch in COMMANDS:
            self.assertEqual(text_from_tag_names([tag_glyph_name(ch)]), ch)
        with self.assertRaises(ValueError):
            text_from_tag_names(["state.x0y0f0"])

    def test_every_fixture_matches_reference_model(self) -> None:
        for case in self.cases:
            with self.subTest(case=case["id"]):
                text = case["text"]
                states = walk(text)
                state = states[-1] if states else None
                self.assertEqual(case["ticks"], text)
                self.assertEqual(case["tick_count"], len(text))
                self.assertEqual(
                    case["normalized_glyphs"], list(expected_glyph_names(text))
                )
                if state is None:
                    self.assertIsNone(case["state"])
                    self.assertEqual(case["width"], 0)
                    self.assertEqual(unpack_width(0), (0, None))
                else:
                    self.assertEqual(
                        case["state"],
                        {
                            "x": state.x,
                            "y": state.y,
                            "flag": state.flag,
                            "code": state.code,
                        },
                    )
                    self.assertEqual(case["width"], pack_width(len(text), state))
                    self.assertEqual(unpack_width(case["width"]), (len(text), state))

    def test_width_rejects_invalid_encodings(self) -> None:
        for bad in (1, 9, 11, 599, 600, 609, 931, 1200, -600):
            with self.subTest(width=bad), self.assertRaises(ValueError):
                unpack_width(bad)

    def test_fresh_fixture_inputs_are_valid(self) -> None:
        valid = set(COMMANDS)
        for case in self.fresh:
            with self.subTest(case=case["id"]):
                self.assertTrue(set(case["prequel"]) <= valid)
                self.assertTrue(set(case["text"]) <= valid)
                for prefix in case.get("typing_prefixes", []):
                    self.assertTrue(set(prefix) <= valid)
                if case["mode"] == "retype":
                    self.assertTrue(case.get("typing_prefixes"))
                    self.assertEqual(case["typing_prefixes"][-1], case["text"])
                else:
                    self.assertEqual(case["mode"], "paste")


if __name__ == "__main__":
    unittest.main()
