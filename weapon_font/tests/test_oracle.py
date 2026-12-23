"""Compare ORACLE_OBSERVE=1 bullets/timing against the FSM and source timing.

Oracle builds into a temporary directory through oracle/build; oracle/ and the
WAD are read-only. Cases are restricted to fresh E1M1 spawn, HMP, only f/. and
are required to be unblocked (alive, health 100 throughout, zero kills, no exit
queued, single-bullet drops).
"""

from __future__ import annotations

import sys
import tempfile
import unittest

from tests.support import (
    DEFAULT_DOOM_SOURCE,
    ORACLE_BUILD,
    load_oracle_cases,
)
from weaponfont.doom_source import load_pistol_timing
from weaponfont.model import PistolMachine
from weaponfont.oracle import (
    WAD_PATH,
    build_oracle,
    compare_oracle_to_model,
    observe,
    summarize_oracle,
)


@unittest.skipUnless(sys.platform == "darwin", "the supplied oracle builds on macOS only")
class OracleObservationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not ORACLE_BUILD.is_file():
            raise unittest.SkipTest(f"oracle/build missing: {ORACLE_BUILD}")
        if not WAD_PATH.is_file():
            raise unittest.SkipTest(f"supplied WAD missing: {WAD_PATH}")
        cls.tmpdir = tempfile.TemporaryDirectory(prefix="weapon-oracle-")
        cls.oracle = build_oracle(cls.tmpdir.name)
        cls.machine = PistolMachine(load_pistol_timing(DEFAULT_DOOM_SOURCE))
        cls.cases = load_oracle_cases()["cases"]
        cls.observations = {
            case["id"]: observe(cls.oracle, case["text"]) for case in cls.cases
        }

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmpdir.cleanup()

    def test_oracle_observe_unblocked_cases_match_model_timing(self) -> None:
        self.assertGreaterEqual(len(self.cases), 10)
        for case in self.cases:
            summary = self.observations[case["id"]]
            with self.subTest(case=case["id"], text=case["text"]):
                # Unblocked definition for this probe.
                self.assertEqual(summary.unblocked_criteria_failures(), [])
                self.assertTrue(summary.unblocked)
                # Observed bullet drops equal the live model's shot ticks.
                self.assertEqual(compare_oracle_to_model(summary, self.machine), [])
                self.assertEqual(list(summary.shot_ticks), case["expected_shot_ticks"])
                self.assertEqual(summary.shots, len(case["expected_shot_ticks"]))
                self.assertEqual(summary.initial_bullets, case["expected_initial_bullets"])
                self.assertEqual(summary.initial_bullets, 50)
                self.assertEqual(
                    summary.final_bullets, case["expected_final_bullets"]
                )
                self.assertEqual(
                    [summary.min_health, summary.max_health], case["expected_health"]
                )
                self.assertEqual(summary.final_kills, case["expected_final_kills"])
                self.assertEqual(set(summary.playerstates), {0})
                self.assertFalse(summary.exit_pending)
                # ORACLE_OBSERVE=1 fields and record framing.
                self.assertEqual(len(summary.records), len(case["text"]) + 1)
                self.assertIsNone(summary.records[0]["command"])
                self.assertEqual(summary.records[0]["tick"], 0)
                for field in (
                    "bullets",
                    "health",
                    "kills",
                    "playerstate",
                    "exit_pending",
                    "enemies_alive",
                ):
                    self.assertIn(field, summary.records[0])
                # Shaper/model shot ticks also match the oracle expectation
                # cached in the fixture, not just this run's observation.
                self.assertEqual(
                    list(self.machine.expected_shot_ticks(case["text"])),
                    case["expected_shot_ticks"],
                )

    def test_early_fire_and_alternate_timing_are_observed(self) -> None:
        def bullets_at(summary, tick: int) -> int:
            return int(summary.records[tick]["bullets"])

        early = self.observations["oracle-early-f-no-shot"]
        self.assertEqual(early.drops, ())
        self.assertTrue(all(int(r["bullets"]) == 50 for r in early.records))

        held = self.observations["oracle-held-40"]
        self.assertEqual(held.shot_ticks, (19, 33))
        self.assertEqual(
            [bullets_at(held, t) for t in (0, 18, 19, 32, 33, 40)],
            [50, 50, 49, 49, 48, 48],
        )

        # Held fire skips S_PISTOL4 recovery and refires at 33; releasing on
        # the S_PISTOL4 entry tick defers the second shot to 38.
        held_refire = self.observations["oracle-held-40"]
        released_recovery = self.observations["oracle-release-p4-refire-later"]
        self.assertEqual(held_refire.shot_ticks[1], 33)
        self.assertEqual(released_recovery.shot_ticks, (19, 38))
        self.assertEqual(bullets_at(released_recovery, 33), 49)
        self.assertEqual(bullets_at(released_recovery, 38), 48)

        # A single f during recovery, released before ready, is not buffered.
        ignored = self.observations["oracle-early-f-recovery-ignored"]
        self.assertEqual(ignored.shot_ticks, (19,))
        self.assertEqual(ignored.final_bullets, 49)

        # Tap, recover, tap again.
        tapped = self.observations["oracle-tap-then-tap"]
        self.assertEqual(tapped.shot_ticks, (19, 40))
        self.assertEqual(tapped.final_bullets, 48)

        # Five-shot held burst.
        five = self.observations["oracle-held-75"]
        self.assertEqual(five.shot_ticks, (19, 33, 47, 61, 75))
        self.assertEqual(five.final_bullets, 45)

    def test_oracle_summary_helper_is_observation_not_assumption(self) -> None:
        # A synthetic record set checks that drop extraction is computed from
        # bullets, not inferred from the command string.
        records = (
            {"tick": 0, "command": None, "bullets": 50, "health": 100, "playerstate": 0, "kills": 0, "exit_pending": False},
            {"tick": 1, "command": "f", "bullets": 50, "health": 100, "playerstate": 0, "kills": 0, "exit_pending": False},
            {"tick": 2, "command": ".", "bullets": 49, "health": 100, "playerstate": 0, "kills": 0, "exit_pending": False},
        )
        summary = summarize_oracle("f.", records)
        self.assertEqual(summary.shot_ticks, (2,))
        self.assertEqual(summary.final_bullets, 49)
        self.assertTrue(summary.unblocked)
        self.assertNotEqual(
            compare_oracle_to_model(summary, self.machine), [], "f. cannot shoot at tick 2"
        )


if __name__ == "__main__":
    unittest.main()
