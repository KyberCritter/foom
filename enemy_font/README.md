# Confirmed-hit zombieman GSUB experiment

This source-only, nonvisual font computes a **single actor's health and coarse
living/pain/dead phase** from events, using ordinary OpenType contextual GSUB
(`calt`). It targets the `MT_POSSESSED` zombieman, DoomEd number 3004. The test
checks that the local E1M1 THINGS contains one at (2912, -2816), angle 90,
with options 15 (including Hurt Me Plenty). It does not track its position or
simulate an encounter with that particular instance. No WAD contents are
included in this directory.

Text starts with `^`. Each following character is an **event**, not a game
tic or keyboard control:

| Event | Meaning |
|---|---|
| `a`, `b`, `c` | confirmed hit for 5, 10, 15 damage, no new pain |
| `A`, `B`, `C` | same damage, confirmed pain if the hit is nonlethal |
| `r` | externally confirmed pain completion |
| `.` | no state change |

For example `^Ab` ends at health 5 in pain; `^Ar` ends at health 15
living; `^cc` ends at health -10 dead. A hit without pain does not cancel
existing pain. Lethal hits ignore the requested pain and subsequent hits do
nothing. The health retains the original negative lethal value. The phase
does not distinguish regular vs extreme death, animation frames, or corpse
physics; `r` is not a timed Doom state transition. On a real hit the pain
outcome is random, not a player choice.

The build reads spawn health and pain threshold from the locally supplied
GPLv2 id Software source. It compiles a small per-actor state lane, not a
transcript or world-frame table; the glyphs are intentionally blank and named
for test inspection. It does not use a random lane. The six hit events encode
the already-resolved pistol damage and pain result; the animation phase and
recovery timing are deliberately abstract. Nothing here derives visibility,
aiming, raycasts, projectile physics, movement, AI, target acquisition, drops,
attack timing, or the shared random stream. A single character is not
necessarily a Doom tick.

## Run

From the repository root on macOS, with `cc`, the local
`DOOM/linuxdoom-1.10`, `DOOM1.WAD`, and Python packages from
`font_ticks/requirements.txt`:

```sh
python3 -m pip install -r font_ticks/requirements.txt
python3 enemy_font/build.py /absolute/temporary/path/enemy.ttf
python3 enemy_font/test.py
```

The test builds into a temporary directory, checks the E1M1 actor, and shapes
all prefixes of 585 exhaustive transcripts of length 0–3 plus 100 seeded
longer transcripts with HarfBuzz. It compares each prefix with a C fixture
calling the original `P_DamageMobj`, `P_KillMobj`, `P_SetMobjState`, actor
definitions and `P_Random`. Its null source/inflictor deliberately excludes
thrust and retargeting; it substitutes only the dropped-clip spawn and manually
sets the RNG index before each hit to produce the encoded outcome. It reads
the local random table to validate those two indices against pain chance.
`r` manually moves the fixture out of pain. This is a source-routine
comparison, **not** a native E1M1 replay, global RNG-order test, or proof of
editor compatibility. The test also depends on the macOS-specific
`oracle/build` linker flags.

## Integration boundary

A future composition must preserve a shared ordered tick stream and keep
separate movement, door, pistol and per-enemy lanes. A hit resolver would
combine pistol firing events and ammunition with movement position, geometry,
door openness, enemy position, aim and the correctly shared RNG stream; only
then can it emit the damage/pain event consumed here. A timed actor-state lane
could replace the externally supplied `r`. No such connector is implemented,
and independently selecting events is not play. Cross-engine shaping and
editable presentation remain unverified.

Independent code is MIT, copyright Scott Ratchford; see `LICENSE`. Behaviour
and the linked test routines are derived from id Software's DOOM source,
distributed under its GPLv2 license; retain its notices and license for
combined distribution. Generated output is experimental and not committed.
