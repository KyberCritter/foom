"""Tests that DOOM 1.10 pistol constants are read from local source at build time."""

from __future__ import annotations

import tempfile
import unittest

from tests.support import REPO_ROOT
from weaponfont.doom_source import DEFAULT_DOOM_SOURCE, load_pistol_timing


class DoomSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.timing = load_pistol_timing(DEFAULT_DOOM_SOURCE)

    def test_expected_source_tree_is_present(self) -> None:
        self.assertEqual(DEFAULT_DOOM_SOURCE, REPO_ROOT / "DOOM" / "linuxdoom-1.10")
        for name in ("info.c", "d_items.c", "p_pspr.c", "g_game.c"):
            self.assertTrue((DEFAULT_DOOM_SOURCE / name).is_file(), name)
        self.assertTrue((REPO_ROOT / "DOOM" / "LICENSE.TXT").is_file())

    def test_pistol_state_durations_and_actions(self) -> None:
        t = self.timing
        self.assertEqual((t.p1_tics, t.p2_tics, t.p3_tics, t.p4_tics), (4, 6, 4, 5))
        self.assertEqual(t.upstate, "S_PISTOLUP")
        self.assertEqual(t.downstate, "S_PISTOLDOWN")
        self.assertEqual(t.readystate, "S_PISTOL")
        self.assertEqual(t.atkstate, "S_PISTOL1")
        self.assertEqual(t.flashstate, "S_PISTOLFLASH")

        up = t.state("S_PISTOLUP")
        self.assertEqual((up.tics, up.action, up.nextstate), (1, "A_Raise", "S_PISTOLUP"))
        ready = t.state("S_PISTOL")
        self.assertEqual(
            (ready.tics, ready.action, ready.nextstate),
            (1, "A_WeaponReady", "S_PISTOL"),
        )
        s1 = t.state("S_PISTOL1")
        self.assertEqual((s1.tics, s1.action, s1.nextstate), (4, "NULL", "S_PISTOL2"))
        s2 = t.state("S_PISTOL2")
        self.assertEqual(
            (s2.tics, s2.action, s2.nextstate), (6, "A_FirePistol", "S_PISTOL3")
        )
        s3 = t.state("S_PISTOL3")
        self.assertEqual((s3.tics, s3.action, s3.nextstate), (4, "NULL", "S_PISTOL4"))
        s4 = t.state("S_PISTOL4")
        self.assertEqual((s4.tics, s4.action, s4.nextstate), (5, "A_ReFire", "S_PISTOL"))
        flash = t.state("S_PISTOLFLASH")
        self.assertEqual((flash.tics, flash.action), (7, "A_Light1"))

    def test_raise_geometry_and_initial_ammo(self) -> None:
        t = self.timing
        self.assertEqual(t.raise_speed, 6)
        self.assertEqual(t.weapon_bottom, 128)
        self.assertEqual(t.weapon_top, 32)
        # P_BringUpWeapon sets 128, then P_SetPsprite(S_PISTOLUP) runs A_Raise once.
        self.assertEqual(t.initial_sy, 122)
        # 122 -> 116 -> ... -> 38 -> 32 takes 15 tick-end A_Raise calls.
        self.assertEqual(t.raise_steps, 15)
        self.assertEqual(t.initial_ammo, 50)

    def test_missing_source_fails_concretely(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError) as ctx:
                load_pistol_timing(tmp)
            self.assertIn("info.c", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
