# E1M1 movement oracle (experimental)

This oracle runs the supplied id Software Linux DOOM 1.10 C engine and the local `../DOOM1.WAD`, not a movement reimplementation or a prerecorded animation. It starts a fresh single-player E1M1 game at skill 3 (Hurt Me Plenty), with monsters enabled, then calls the engine's `G_Ticker` once per character. A no-death E1M1 exit transcript is tested below; this is not yet a validated cross-platform DOOM conformance suite.

## Interface

On macOS with the command-line developer tools (`cc`), Python 3 and a little-endian 64-bit host:

```sh
./oracle/run 'w..f' > trace.jsonl
uv run --locked python oracle/test.py
```

Every run builds a fresh executable in a temporary directory, runs it, and removes that directory. The checkout and WAD are read-only. Runtime requires `DOOM/linuxdoom-1.10/` and `DOOM1.WAD` next to `oracle/`. Startup diagnostics go to stderr; stdout is newline-delimited JSON only. Nonzero exit indicates invalid input, a build failure, or engine failure. The wrapper accepts exactly one argument (the empty string is valid). Commands are case-sensitive ASCII, with **one tick per character**:

| Character | ticcmd |
|---|---|
| `w` | forwardmove +25 (ordinary walk speed) |
| `s` | forwardmove -25 |
| `.` | no input |
| `f` | attack button |
| `a` / `d` | strafe left / right, sidemove -24 / +24 |
| `W` / `S` | run forward / backward, forwardmove +50 / -50 |
| `A` / `D` | run strafe left / right, sidemove -40 / +40 |
| `q` / `e` | turn left / right, angleturn +640 / -640 |
| `u` | use button |

A record is emitted for the initial state (tick 0, `command: null`), then after each tick. Each subsequent `command` is the character just executed. `x`, `y`, `z`, `momx`, `momy`, `momz` are signed raw 16.16 fixed-point values (divide by 65536 for map units or map units per tick). `angle` is the engine's unsigned 32-bit full-circle angle. `subsector` is the zero-based index into the engine's loaded E1M1 subsector array, as attached to the player mobj, not a sector number. Example stdout on the supplied WAD and Apple Silicon macOS:

```jsonl
{"tick":0,"command":null,"x":69206016,"y":-236978176,"z":0,"momx":0,"momy":0,"momz":0,"angle":1073741824,"subsector":103}
{"tick":1,"command":"w","x":69205996,"y":-236926977,"z":0,"momx":-19,"momy":46399,"momz":0,"angle":1073741824,"subsector":103}
{"tick":2,"command":".","x":69205977,"y":-236880578,"z":0,"momx":-18,"momy":42049,"momz":0,"angle":1073741824,"subsector":103}
{"tick":3,"command":".","x":69205959,"y":-236838529,"z":0,"momx":-17,"momy":38106,"momz":0,"angle":1073741824,"subsector":103}
{"tick":4,"command":"f","x":69205942,"y":-236800423,"z":0,"momx":-16,"momy":34533,"momz":0,"angle":1073741824,"subsector":103}
```

The turn amount is fixed per character, rather than emulating the original
keyboard's turn acceleration. One character specifies one action, so actions
such as moving and firing cannot be combined in the same tick. Consecutive
`u` characters hold the use button: Doom requires releasing it before another
use action. Likewise, `f` holds attack, with the engine controlling firing
and ammunition consumption.

Set `ORACLE_OBSERVE=1` to append observational fields without changing the
original default records:

```sh
ORACLE_OBSERVE=1 ./oracle/run 'w..f'
uv run --locked python oracle/test_extended.py
```

The fields are engine state, not an event replay: `health`, `armor`, `bullets`,
`kills`, `items`, `playerstate` (0 live, 1 dead, 2 reborn), `cheats`,
`episode`, `map`, `skill` (1–5), `enemies_alive` and the sum `enemy_health`.
`enemies` contains `[engine_mobj_type, x, y, health]` for living
`MF_COUNTKILL` mobjs, in thinker order. `ceilings_changed` contains
`[sector_index, current_raw_ceiling_height]` for every ceiling differing
from its initial height; it is not restricted to doors and closed doors can
disappear from the list again. `items` is Doom's counted-item statistic,
not a count of every pickup; inventory changes can reveal other pickups.
`exit_pending` reports the engine's `ga_completed` action. The oracle emits
the record for the tick that queues this action and stops without processing
the next ticker or starting another level, even if more commands were supplied.
After death, the engine can interpret a later `u` as a request to reborn;
inspect `playerstate` if a single-life run matters.

`test_extended.py` uses only typed commands and exercises a live door, an
armor pickup, pistol ammunition consumption, enemy damage and a player kill,
and a separate player-death run. The door/combat prefix is compactly:
`w*80 d*28 .*20 w*50 e*25 w*35 u .*30 w*90 f*100`, where `*N` means
repeat the preceding character, with spaces omitted from the actual input.
The `u` at tick 239 opens a door; the pistol consumes ammunition, and a
monster dies by tick 459. This interaction test covers only a partial route.

## Full E1M1 regression

```sh
uv run --locked python oracle/test_e1m1.py
```

This test builds once in a temporary directory and runs a 1,774-character
transcript twice from fresh processes on the documented WAD, default HMP
skill, with monsters enabled. It uses the engine's standard running values
for uppercase movement; lowercase movement is unchanged. The compressed,
readable command transcript is in the test source, not a set of frames.
It follows the live north door, computer room, outer area, second door,
exit-room door and exit switch. It fires the pistol and finishes with three
kills, 15 bullets, and 27 health. The `u` at tick 1774 queues
`ga_completed` at the exit switch. The test asserts that every tick remains
alive in E1M1 with cheats disabled, checks door motion and intermediate
subsectors, compares the complete two traces, and supplies extra commands
to verify that none is executed after the exit. Expected output:

```text
PASS: HMP E1M1 exit at tick 1774; alive, no cheats or rebirth; no post-exit tick; deterministic replay
```

For manual iteration without recompiling each prefix, create a new empty
temporary directory, run `oracle/build /absolute/path/to/that/directory`,
then invoke its `oracle` executable with the WAD path and a command string.
The caller owns and must remove the temporary directory. The standard
`oracle/run` wrapper still builds and cleans up automatically.

## Provenance and scope

WAD tested: SHA-256 `1d7d43be501e67d927e415e0b8f3e29c3bf33075e859721816f652a526cac771`. Engine source used is the supplied `DOOM/linuxdoom-1.10/`, including player physics, mobj thinkers, level setup, collision and BSP logic. For additional identification, `p_user.c` SHA-256 is `ecb5bab44ab9326c9c0d14bd607bc49c669bf048eecda27f7dc4634023a6c4a4` and `p_mobj.c` is `21a39bdbd746d6fba38660500203216052f0723b8e0ab033ce2a650ada2b403f`. No WAD data or engine copies are distributed here. Upstream source notices remain untouched; see `../DOOM/LICENSE.TXT` for the engine license. Independent oracle code is copyright Scott Ratchford under `LICENSE` (MIT); a combined engine executable is subject to the upstream license. WAD distribution and conversion rights are not established by this test.

The build copies three upstream files into temporary storage and `port.py` applies checked 64-bit fixes: pointer-sized allocations, 32-bit on-disk texture field, pointer alignment, and a missing sprite-name sentinel. It links the remaining engine files directly, with headless sound/video/network and unused file/UI stubs. Sound is not rendered; engine sound propagation and thinkers remain active. RNG starts from the engine's reset state. Standard initialization and `G_InitNew` load the actual map; each command is placed directly into `netcmds` before `G_Ticker`. Each process starts over, rather than resuming state.

**Limitations:** Tested only on the stated macOS host; the build uses the Darwin linker and is not yet a Linux/Windows build. Legacy source assumes 32-bit behavior and includes undefined or implementation-defined C operations; the listed fixes and `-fwrapv` are not a complete port audit. Golden tests establish repeatability here, not agreement against original DOS DOOM or another independent port. One successful transcript does not cover all E1M1 routes, enemy behavior, doors, pickups, weapons, collisions or boundary cases. There is no arbitrary ticcmd injection, simultaneous action controls, checkpoints, or complete inventory export. Death and some combat and door behavior are exercised but are not independently validated. The full-run test enforces the documented WAD hash; the general runner does not. Using different source changes the reference.
