"""Reference FSM, source-derived timing, width/ammo encoding and fixture tests."""

from __future__ import annotations

import random
import unittest

from tests.support import DEFAULT_DOOM_SOURCE, load_cases, load_oracle_cases
from weaponfont.doom_source import load_pistol_timing
from weaponfont.model import (
    EVENTS,
    SHOT_BONUS,
    TICK_ADVANCE,
    AmmoExhaustedError,
    PistolMachine,
)


class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.timing = load_pistol_timing(DEFAULT_DOOM_SOURCE)
        cls.machine = PistolMachine(cls.timing)
        cls.cases_doc = load_cases()
        cls.cases = cls.cases_doc["cases"]
        cls.oracle_cases = load_oracle_cases()["cases"]

    def test_raise_and_first_fire_timing(self) -> None:
        m = self.machine
        self.assertEqual(m.initial_state, "up15")
        self.assertEqual(m.initial_ammo, 50)
        # Ticks 1..14 raise up14..up1; tick 15 resolves A_Raise into ready.
        states = m.simulate("." * 15).states
        self.assertEqual(states[0], "up14")
        self.assertEqual(states[13], "up1")
        self.assertEqual(states[14], "ready")
        # Holding f through raise: tick 15 A_WeaponReady starts S_PISTOL1.
        held = m.simulate("f" * 40)
        self.assertEqual(held.states[13], "up1")
        self.assertEqual(held.states[14], "p1_4")
        self.assertEqual(held.states[15], "p1_3")
        self.assertEqual(held.states[16], "p1_2")
        self.assertEqual(held.states[17], "p1_1")
        self.assertEqual(held.states[18], "p2_6")
        self.assertEqual(held.shot_ticks, (19, 33))
        self.assertEqual(held.ammo_remaining, 48)
        # S_PISTOL1(4) + S_PISTOL2(6) + S_PISTOL3(4) = 14 ticks per held shot.
        self.assertEqual(held.shot_ticks[1] - held.shot_ticks[0], 14)

    def test_early_fire_is_not_buffered(self) -> None:
        m = self.machine
        one = m.simulate("f")
        self.assertEqual(one.final_state, "up14")
        self.assertEqual(one.shot_ticks, ())
        early_released = m.simulate("f" * 14 + "." * 3)
        self.assertEqual(early_released.shot_ticks, ())
        self.assertEqual(early_released.ammo_remaining, 50)
        self.assertEqual(early_released.states[13], "up1")
        self.assertEqual(early_released.states[14:16], ("ready", "ready"))
        # If held through tick 15, the same prefix starts S_PISTOL1 instead.
        held_through = m.simulate("f" * 15 + "." * 3)
        self.assertEqual(held_through.states[14], "p1_4")
        self.assertEqual(held_through.final_state, "p1_1")

    def test_release_does_not_cancel_an_already_started_shot(self) -> None:
        m = self.machine
        sim = m.simulate("f" * 15 + "." * 12)
        self.assertEqual(sim.shot_ticks, (19,))
        self.assertEqual(sim.states[14], "p1_4")
        self.assertEqual(sim.states[15], "p1_3")
        self.assertEqual(sim.states[18], "p2_6")
        self.assertEqual(sim.ammo_remaining, 49)

    def test_refire_vs_recovery_at_s_pistol4_entry(self) -> None:
        m = self.machine
        # Held fire at S_PISTOL4 entry (tick 29) skips the 5-tick recovery.
        held = m.simulate("f" * 40)
        self.assertEqual(held.states[28], "p1_4")
        self.assertEqual(held.shot_ticks, (19, 33))

        # Released on tick 29: S_PISTOL4 tics 5..1 on ticks 29..33, then ready
        # on tick 34. Holding f from tick 30 fires immediately at tick 34.
        released = m.simulate("f" * 28 + "." + "f" * 12)
        self.assertEqual(released.states[28], "p4_5")
        self.assertEqual(released.states[29:34], ("p4_4", "p4_3", "p4_2", "p4_1", "p1_4"))
        self.assertEqual(released.shot_ticks, (19, 38))

        # A single f on tick 30, released on tick 31, is not remembered.
        ignored = m.simulate("f" * 28 + "." + "f" + "." * 12)
        self.assertEqual(ignored.states[29], "p4_4")
        self.assertEqual(ignored.states[30], "p4_3")
        self.assertEqual(ignored.shot_ticks, (19,))
        self.assertEqual(ignored.final_state, "ready")

    def test_tap_recovery_then_new_attack(self) -> None:
        m = self.machine
        tap = m.simulate("f" * 15 + "." * 20 + "f" + "." * 10)
        # Ready is reached at tick 34; tick 36 is the next f and starts attack.
        self.assertEqual(tap.states[33], "ready")
        self.assertEqual(tap.states[35], "p1_4")
        self.assertEqual(tap.shot_ticks, (19, 40))
        self.assertEqual(tap.ammo_remaining, 48)

    def test_barrier_resets_run_and_emits_base_glyph(self) -> None:
        m = self.machine
        sim = m.simulate("f" * 15 + " " + "f" * 20)
        self.assertEqual(sim.glyphs[15], "space")
        self.assertIsNone(sim.ticks[15].event)
        self.assertEqual(sim.states[15], "up15")
        self.assertEqual(sim.states[16], "up14")
        # First run had no shot before the barrier; second run's shot is tick 35.
        self.assertEqual(sim.shot_ticks, (35,))
        self.assertEqual(sim.width, 600 * 36 + 10)
        self.assertEqual(m.decode_width(sim.width).shots, 1)

    def test_every_fixture_matches_reference_model(self) -> None:
        self.assertGreaterEqual(len(self.cases), 16)
        m = self.machine
        for case in self.cases:
            with self.subTest(case=case["id"], text=case["text"]):
                sim = m.simulate(case["text"])
                self.assertEqual(case["shots"], sim.shots)
                self.assertEqual(case["shot_ticks"], list(sim.shot_ticks))
                self.assertEqual(case["ammo_remaining"], sim.ammo_remaining)
                self.assertEqual(case["width"], sim.width)
                self.assertEqual(case["final_state"], sim.final_state)
                self.assertEqual(case["final_glyph"], sim.final_glyph)
                self.assertEqual(case["states"], list(sim.states))
                self.assertEqual(case["glyphs"], list(sim.glyphs))
                self.assertEqual(case["advances"], list(sim.advances))
                self.assertEqual(
                    sim.width, TICK_ADVANCE * len(case["text"]) + SHOT_BONUS * sim.shots
                )

    def test_fsm_transition_table_not_keyed_by_transcripts(self) -> None:
        m = self.machine
        # 34 states reachable after a tick; 35 including the setup state up15.
        self.assertEqual(len(m.after_tick_states), 34)
        self.assertNotIn("up15", m.after_tick_states)
        self.assertEqual(len(m.reachable_glyphs), 65)
        # Three event/state pairs are unreachable by construction:
        # dot after entering S_PISTOL1 (only f starts it), f while ready (f fires),
        # and f while entering S_PISTOL4 (f would immediately refire).
        self.assertEqual(len(m.after_tick_states) * len(EVENTS) - 3, 65)
        for glyph in ("tick.f.up14", "tick.dot.ready", "tick.f.p2_6", "tick.dot.p2_6"):
            self.assertIn(glyph, m.reachable_glyphs)
        for glyph in ("tick.dot.p1_4", "tick.f.ready", "tick.f.p4_5"):
            self.assertNotIn(glyph, m.reachable_glyphs)
        table = m.transition_table()
        self.assertEqual(len(table), 68)  # every after-tick state x {f,.}
        self.assertEqual(len(m.start_transitions()), 2)  # up15 x {f,.}
        keys = [(row.previous_state, row.event) for row in table]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual({row.previous_state for row in table}, set(m.after_tick_states))
        for row in table + m.start_transitions():
            self.assertEqual(row.glyph, m.glyph_for(row.event, row.next_state))
            self.assertIn(row.glyph, m.reachable_glyphs)
            self.assertEqual(row.shot, 1 if row.next_state == m.shot_state else 0)
        self.assertEqual(sum(row.shot for row in table), 2)  # p1_1 -> p2_6, both events
        self.assertEqual(sum(row.shot for row in m.start_transitions()), 0)

    def test_prefix_causality_live_automaton(self) -> None:
        """Output at tick k must depend only on ticks 1..k, never the suffix."""
        m = self.machine
        rng = random.Random(20261223)
        texts = [case["text"] for case in self.cases if " " not in case["text"]]
        for _ in range(25):
            length = rng.choice([0, 1, 5, 14, 15, 19, 29, 40, 60, 90])
            texts.append("".join(rng.choice(EVENTS) for _ in range(length)))
        for text in texts:
            full = m.simulate(text)
            for end in range(len(text) + 1):
                prefix = text[:end]
                part = m.simulate(prefix)
                with self.subTest(text=text, end=end):
                    self.assertEqual(part.glyphs, full.glyphs[:end])
                    self.assertEqual(part.advances, full.advances[:end])
                    self.assertEqual(part.shot_ticks, tuple(t for t in full.shot_ticks if t <= end))
                    self.assertEqual(part.final_state, full.states[end - 1] if end else m.initial_state)
                    self.assertEqual(part.final_state, m.simulate(prefix).final_state)
                    # Shaping the prefix alone uses the same state as the prefix
                    # of a longer transcript (independent of the future suffix).
                    self.assertEqual(m.simulate(prefix).glyphs, part.glyphs)

    def test_width_encodes_ticks_shots_and_ammo(self) -> None:
        m = self.machine
        for text, shots, ammo in (
            ("", 0, 50),
            ("f" * 14 + "." * 3, 0, 50),
            ("f" * 40, 2, 48),
            ("f" * 75, 5, 45),
            ("f" * 28 + "." + "f" * 12, 2, 48),
        ):
            sim = m.simulate(text)
            self.assertEqual(sim.shots, shots)
            self.assertEqual(sim.ammo_remaining, ammo)
            decoded = m.decode_width(sim.width)
            self.assertEqual(decoded.tick_count, len(text))
            self.assertEqual(decoded.shots, shots)
            self.assertEqual(decoded.ammo_remaining, ammo)
            self.assertEqual(sim.width, 600 * len(text) + 10 * shots)
        for bad in (1, 5, 9, 605, 610_005):
            with self.subTest(width=bad), self.assertRaises(ValueError):
                m.decode_width(bad)
        with self.assertRaises(TypeError):
            m.decode_width(True)  # type: ignore[arg-type]

    def test_ammo_cap_leaves_no_ammo_behavior_unmodeled(self) -> None:
        m = self.machine
        # Shot k (1-based) occurs at tick 19 + 14*(k-1); 49th shot is tick 691.
        self.assertEqual(19 + 14 * 48, 691)
        almost = m.simulate("f" * 691)
        self.assertEqual(almost.shots, 49)
        self.assertEqual(almost.ammo_remaining, 1)
        self.assertEqual(almost.shot_ticks[-1], 691)
        self.assertEqual(len(almost.shot_ticks), 49)
        self.assertEqual(m.decode_width(almost.width).ammo_remaining, 1)
        # 50th shot (tick 705) would require the unmodeled P_CheckAmmo/fist path.
        with self.assertRaises(AmmoExhaustedError):
            m.simulate("f" * 705)
        # Width encoding could represent 50 shots, but the decode rejects it
        # because it is outside the modeled domain.
        with self.assertRaises(ValueError):
            m.decode_width(600 * 705 + 10 * 50)

    def test_oracle_fixture_expectations_match_model(self) -> None:
        m = self.machine
        for case in self.oracle_cases:
            with self.subTest(case=case["id"]):
                sim = m.simulate(case["text"])
                self.assertEqual(case["expected_shot_ticks"], list(sim.shot_ticks))
                self.assertEqual(case["expected_final_bullets"], sim.ammo_remaining)
                self.assertEqual(case["expected_initial_bullets"], sim.initial_ammo)
                self.assertEqual(case["unblocked"], True)
                self.assertNotIn(" ", case["text"])


if __name__ == "__main__":
    unittest.main()
