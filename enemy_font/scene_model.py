"""Stationary isolated pistol scene, independent code MIT Scott Ratchford."""
import re
import sys
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "weapon_font"))
from weaponfont.doom_source import load_pistol_timing, parse_states
from weaponfont.model import PistolMachine
from model import SOURCE, constants


class Scene:
    def __init__(self):
        self.weapon = PistolMachine(load_pistol_timing(SOURCE))
        self.health, self.chance = constants()
        source = (SOURCE / "m_random.c").read_text()
        body = source.split("rndtable[256] = {", 1)[1].split("}", 1)[0]
        self.rng = list(map(int, re.findall(r"\d+", body)))
        assert len(self.rng) == 256
        assert re.search(r"prndindex\s*=\s*\(prndindex\s*\+\s*1\)\s*&\s*0xff", source)
        pspr = (SOURCE / "p_pspr.c").read_text()
        assert re.search(r"damage\s*=\s*5\s*\*\s*\(P_Random\s*\(\s*\)\s*%\s*3\s*\+\s*1\)", pspr)
        assert re.search(r"angle\s*\+=\s*\(P_Random\(\)-P_Random\(\)\)<<18", pspr)
        assert "P_GunShot (player->mo, !player->refire)" in pspr
        enemy = (SOURCE / "p_enemy.c").read_text()
        scream = enemy.split("void A_Scream (mobj_t* actor)", 1)[1].split("void A_XScream", 1)[0]
        assert re.search(r"sfx_podth1\s*\+\s*P_Random\s*\(\s*\)\s*%\s*3", scream)
        inter = (SOURCE / "p_inter.c").read_text()
        assert re.search(r"target->tics\s*-=\s*P_Random\(\)\s*&\s*3", inter)
        self.states = parse_states((SOURCE / "info.c").read_text())
        names = ["S_POSS_PAIN", "S_POSS_PAIN2"] + [f"S_POSS_DIE{i}" for i in range(1, 6)]
        self.rows = {name: self.states[name] for name in names}
        assert [self.rows[n].action for n in names] == [
            "NULL", "A_Pain", "NULL", "A_Scream", "A_Fall", "NULL", "NULL"]
        assert self.rows["S_POSS_DIE5"].tics == -1
        self.initial_weapon = (self.weapon.initial_state, False, "none")
        # actor: health, actor phase, tics, P_Random index; living is an
        # intentional idle stand-in for the unsimulated chase/stand states.
        self.initial_actor = (self.health, "living", -1, 0)

    def weapon_step(self, w, char):
        state, refire, _ = w
        after, shot = self.weapon.transition(state, char)
        if state == "p3_1":
            refire = char == "f"
        return after, refire, ("spread" if refire else "accurate") if shot else "none"

    def actor_step(self, actor, shot):
        health, phase, tics, index = actor
        def rand():
            nonlocal index
            index = (index + 1) & 255
            return self.rng[index]
        # The encounter's shot resolver stops on death. Weapon timing continues
        # as an independent diagnostic; it is not a postmortem RNG simulation.
        if shot != "none" and health > 0:
            damage = 5 * (rand() % 3 + 1)
            if shot == "spread":
                rand(); rand()
            health -= damage
            if health <= 0:
                phase = "S_POSS_DIE1"
                tics = max(1, self.rows[phase].tics - (rand() & 3))
            elif rand() < self.chance:
                phase = "S_POSS_PAIN"
                tics = self.rows[phase].tics
        if phase != "living" and tics != -1:
            tics -= 1
            if tics == 0:
                nextstate = self.rows[phase].nextstate
                if nextstate == "S_POSS_RUN1":
                    phase, tics = "living", -1
                else:
                    phase = nextstate
                    tics = self.rows[phase].tics
                    if self.rows[phase].action == "A_Scream":
                        rand()
        return health, phase, tics, index

    @staticmethod
    def closure(initial, inputs, transition):
        seen, queue = {initial}, deque([initial])
        while queue:
            state = queue.popleft()
            for value in inputs:
                new = transition(state, value)
                if new not in seen:
                    seen.add(new)
                    queue.append(new)
        return sorted(seen, key=repr)
