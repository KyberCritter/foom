#!/usr/bin/env python3
"""End-to-end GSUB, original engine fixture, HarfBuzz and CoreText tests."""
import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path
sys.dont_write_bytecode = True
import uharfbuzz as hb
from fontTools.ttLib import TTFont
from scene_build import build
from model import ROOT, SOURCE


def compile_native(tmp):
    subprocess.run([str(ROOT / "oracle/build"), str(tmp)], check=True)
    flags = ["-w", "-DNORMALUNIX", "-DR_OK=4", "-std=gnu89", "-fcommon",
             "-fwrapv", "-ffunction-sections", "-fdata-sections",
             "-I" + str(ROOT / "oracle"), "-I" + str(SOURCE)]
    overrides = [
        ("p_inter.c", "fixture_inter.o", ["-DP_SpawnMobj=SceneSpawn"]),
        ("p_pspr.c", "fixture_pspr.o", ["-DP_AimLineAttack=SceneAim", "-DP_LineAttack=SceneLine",
                                      "-DP_NoiseAlert=SceneNoise", "-DS_StartSound=SceneSound"]),
        ("info.c", "fixture_info.o", ["-DA_Chase=SceneIdle", "-DA_Look=SceneIdle",
                                     "-DA_Pain=SceneIdle", "-DA_Scream=SceneScream"]),
    ]
    for source, output, macros in overrides:
        subprocess.run(["cc", *flags, *macros, "-c", str(SOURCE / source),
                        "-o", str(tmp / output)], check=True)
    subprocess.run(["cc", *flags, "-c", str(ROOT / "enemy_font/scene_native.c"),
                    "-o", str(tmp / "fixture.o")], check=True)
    excluded = {"main.o", "p_inter.c.o", "p_pspr.c.o", "info.c.o"}
    objects = [str(p) for p in tmp.glob("*.o") if p.name not in excluded]
    exe = tmp / "scene-native"
    subprocess.run(["cc", *objects, "-Wl,-dead_strip", "-lm", "-o", str(exe)], check=True)
    return exe


def run():
    with tempfile.TemporaryDirectory(prefix="enemy-scene-") as folder:
        tmp = Path(folder)
        path = tmp / "scene.ttf"
        scene, weapons, actors = build(path)
        names = TTFont(path).getGlyphOrder()
        font = hb.Font(hb.Face(path.read_bytes()))
        exe = compile_native(tmp)
        rand = random.Random(2026)
        cases = ["", "." * 40, "f" * 90, "f" * 15 + "." * 40,
                 "f" * 28 + "." + "f" * 60, "." * 20 + "f" + "." * 70,
                 "f" * 15 + "." * 20 + "f" * 40]
        cases += ["".join(rand.choices("f.", k=rand.randrange(20, 100))) for _ in range(40)]
        shaper_cases = []
        shot_count = pain_ticks = death_ticks = spread_count = 0
        for text in cases:
            out = subprocess.run([str(exe), text], text=True, capture_output=True, check=True)
            lines = out.stdout.splitlines()
            assert len(lines) == len(text)
            b = hb.Buffer()
            b.add_str("^" + text)
            b.guess_segment_properties()
            hb.shape(font, b)
            glyphs = [names[x.codepoint] for x in b.glyph_infos]
            assert len(glyphs) == 2 * (len(text) + 1), (text, glyphs)
            weapon, actor = scene.initial_weapon, scene.initial_actor
            assert glyphs[:2] == [f"w{weapons.index(weapon):03d}", f"a{actors.index(actor):03d}"]
            for i, (event, line) in enumerate(zip(text, lines)):
                weapon = scene.weapon_step(weapon, event)
                actor = scene.actor_step(actor, weapon[2])
                assert glyphs[2*i+2:2*i+4] == [f"w{weapons.index(weapon):03d}",
                                                f"a{actors.index(actor):03d}"], (text, i)
                ws, refire, fired, health, phase, tics, rng = line.split()
                native = ((ws, bool(int(refire)), weapon[2] if int(fired) else "none"),
                          (int(health), phase, int(tics), int(rng)))
                assert native == (weapon, actor), (text, i, native, weapon, actor)
                assert bool(int(fired)) == (weapon[2] != "none")
                shot_count += int(fired)
                spread_count += weapon[2] == "spread"
                pain_ticks += "PAIN" in phase
                death_ticks += "DIE" in phase
            shaper_cases.append({"id": str(len(shaper_cases)), "text": "^" + text})
        assert shot_count and spread_count and pain_ticks and death_ticks
        # Directly compare every glyph, not just final metrics, in both engines.
        helper = tmp / "coretext"
        subprocess.run(["swiftc", "-O", str(ROOT / "weapon_font/tools/coretext_shape.swift"),
                        "-o", str(helper)], check=True)
        request = json.dumps({"font": str(path), "cases": shaper_cases})
        result = subprocess.run([str(helper)], input=request, text=True,
                                capture_output=True, check=True)
        response = json.loads(result.stdout)
        for item in response["cases"]:
            b = hb.Buffer()
            b.add_str(item["text"])
            b.guess_segment_properties()
            hb.shape(font, b)
            h = [x.codepoint for x in b.glyph_infos]
            c = [g for run in item["runs"] for g in run["glyphs"]]
            assert c == h, (item["text"], c, h)
        print(f"PASS: {len(cases)} scenes, native every tick, HarfBuzz and CoreText all glyphs; "
              f"{len(weapons)} weapon, {len(actors)} actor/RNG states")


if __name__ == "__main__":
    run()
