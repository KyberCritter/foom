# Weapon Font — stock-GSUB DOOM 1.10 pistol psprite state machine

Source-only probe for the smallest valid **stock OpenType GSUB** in-font pistol state machine matching the supplied DOOM 1.10 weapon psprite timings and fire-button semantics.

Inputs are `f` (attack button held for this tick) and `.` (attack button released for this tick). Every input character is one `G_Ticker` tick. The font's GSUB `calt` lookup is a live finite-state machine over the DOOM pistol states, not a lookup keyed by complete transcripts:

- early `f` during the 15-tick weapon raise is not buffered;
- `.` releases attack, but does not cancel an already-started `S_PISTOL1…2` shot;
- holding `f` through the `S_PISTOL4` entry tick restarts attack immediately and skips recovery;
- releasing on that tick enters the 5-tick recovery and delays the next shot;
- ammo is consumed on the tick `S_PISTOL2` is entered (the `A_FirePistol` action), and remaining ammo is recoverable from run width.

The font is synthetic and probe-only. It has no aiming, hit detection, enemy, sound, sprite, door, pickup, movement, or level logic, and no WAD data. See [Limits](#limits-and-non-claims).

Independent code, font generation and tests are MIT licensed (`LICENSE`, Copyright © 2026 Scott Ratchford). Pistol timing constants are read at build time from the local supplied id Software DOOM 1.10 source; upstream attribution and license references are preserved in [`NOTICE`](NOTICE) and font name metadata. No DOOM source code or WAD data is copied into this directory.

## Source-derived timing (DOOM 1.10)

[`weaponfont/doom_source.py`](weaponfont/doom_source.py) parses the local `../DOOM/linuxdoom-1.10/` files at build time:

| Item | Source | Value |
| --- | --- | --- |
| `S_PISTOL1` tics / action / next | `info.c` + `d_items.c` | 4 / `NULL` / `S_PISTOL2` |
| `S_PISTOL2` tics / action / next | `info.c` | 6 / `A_FirePistol` / `S_PISTOL3` |
| `S_PISTOL3` tics / action / next | `info.c` | 4 / `NULL` / `S_PISTOL4` |
| `S_PISTOL4` tics / action / next | `info.c` | 5 / `A_ReFire` / `S_PISTOL` |
| `S_PISTOL` ready | `info.c` | 1 tic, `A_WeaponReady`, self-loop |
| `S_PISTOLUP` raise | `info.c` | 1 tic, `A_Raise`, self-loop |
| `S_PISTOLFLASH` | `info.c` | 7 tics, `A_Light1` (not modeled) |
| `RAISESPEED`, `WEAPONBOTTOM`, `WEAPONTOP` | `p_pspr.c` | `6`, `128`, `32` |
| Initial raise position | `P_BringUpWeapon` + `A_Raise` | `128 - 6 = 122` |
| Raise ticks remaining before tick 1 | geometric derivation | 15 (`122 -> 116 -> … -> 38 -> 32`) |
| Initial pistol ammo | `g_game.c` `G_PlayerReborn` | 50 |

The build fails concretely if any source file or expected state/action constant is missing or inconsistent. It does not copy those files.

## Exact tick semantics modeled

At the start of tick 1, the weapon psprite is in `S_PISTOLUP` with `sy = 122`, `tics = 1`: `P_SetupPsprites` entered the upstate and its `A_Raise` already ran once during setup.

Each tick ends with `P_MovePsprites` decrementing the current psprite's `tics`; when it reaches 0, `P_SetPsprite(nextstate)` runs the next state's action immediately.

| FSM state after a tick | Engine state | Next tick behavior |
| --- | --- | --- |
| `up15` … `up2` | `S_PISTOLUP` (remaining raise steps) | `up{k}` → `up{k-1}`; held `f` is ignored |
| `up1` | last raise step | On next tick `A_Raise` reaches `WEAPONTOP` and enters `S_PISTOL`; its `A_WeaponReady` sees that tick's button: `f` → `p1_4`, `.` → `ready` |
| `ready` | `S_PISTOL` | `f` → `p1_4` (fires immediately); `.` → `ready` |
| `p1_4` … `p1_1` | `S_PISTOL1` tics 4…1 | Wait `p1_tics`; `p1_1` → `p2_6` and **consumes one bullet** |
| `p2_6` … `p2_1` | `S_PISTOL2` tics 6…1 | `p2_1` → `p3_4`; shot occurred on entry to `p2_6` |
| `p3_4` … `p3_1` | `S_PISTOL3` tics 4…1 | `p3_1` → `S_PISTOL4` whose `A_ReFire` runs now: `f` → `p1_4` immediately, `.` → `p4_5` |
| `p4_5` … `p4_1` | `S_PISTOL4` recovery tics 5…1 | On expiry, `S_PISTOL` + `A_WeaponReady`: `f` → `p1_4`, `.` → `ready` |

Consequences verified against the oracle:

- Held fire from tick 1 reaches `p1_4` at tick 15, consumes its first bullet at **tick 19**, and every **14 ticks** after: `19, 33, 47, 61, 75, …`.
- `f*14 + .*3` reaches `ready` at tick 15 with **no shot**. Early fire is never buffered.
- `f*15 + .*12` still consumes a bullet at tick 19: releasing on tick 16 does not cancel the already-started attack.
- `f*28 + . + f*12` releases on the `S_PISTOL4` entry tick (tick 29), enters recovery, then refires when recovery ends; second shot is **tick 38**, not 33.
- `f*28 + . + f + .*12` presses `f` only during recovery and releases it before ready; no second shot.
- Once ready, `f` fires immediately on that tick's `A_WeaponReady`, and recovery is 5 ticks when fire is absent at the refire check.

`attackdown`, `refire`, and `P_GunShot` RNG are not needed for pistol ammo/state timing. For the pistol, `A_WeaponReady`'s attackdown condition is always true because the missile launcher and BFG exception does not apply; `refire` only affects accuracy/spread, not timing or ammo. They are therefore not modeled.

## Stock-GSUB encoding

The font is a 69-glyph TTF with only standard `GSUB`, `cmap`, `glyf`, `hmtx`, `name`, `post` and related tables. No GDEF, GPOS, COLR, `morx`, `fvar`, or font-embedded program/script logic is used.

- Base glyphs: `.notdef`, `space`, `period`, `f`. `cmap` maps U+0066 `f` → `f`, U+002E `.` → `period`, space → `space`. Other characters become `.notdef`.
- 65 reachable output glyphs named `tick.<event>.<state>`, where event is `f` or `dot` and state is the resulting weapon state. Examples: `tick.f.up14`, `tick.dot.ready`, `tick.f.p1_4`, `tick.f.p2_6`, `tick.dot.p4_5`.
- The initial state `up15` is not reachable after any tick, so it has no output glyph. Of 34 after-tick states × 2 events, three pairs are unreachable and have no glyph:
  - `tick.dot.p1_4`: only `f` can start `S_PISTOL1`;
  - `tick.f.ready`: `f` at ready fires instead of staying ready;
  - `tick.f.p4_5`: `f` on `S_PISTOL4` entry refires immediately.
- One chained-contextual lookup `Step` (type 6, flag 0, class-based format 2) contains **68 contextual rules** (34 after-tick states × 2 events) plus **2 start-of-run fallback rules** (`up15` × 2 events).
- 65 nested single-substitution lookups (type 1) implement each reachable `(event, next state)` pair. They map raw `f`/`period` to the target `tick.*` glyph.
- `feature calt { lookup Step; } calt;` is registered for `DFLT` and `latn`. The feature list is exactly `[("calt", [65])]`.
- There is no IgnoreMarks helper here: every output glyph is a state-carrying base glyph. The backtrack class `@state_<S>` for each previous state contains its reachable `tick.f.<S>` / `tick.dot.<S>` glyph(s).
- Rules are left to right: tick 1 has no preceding state glyph and uses a start fallback (`f`/`.` → `up14`); each tick's output becomes the backtrack for the next raw input glyph. A space or unsupported glyph breaks the state class and resets the next tick to `up15`. This is a live automaton, not a table keyed by whole transcripts: no rule encodes a suffix, and output for ticks `1..k` is identical whether the transcript ends at `k` or continues.

GSUB totals: **66 lookups** (65 nested single + 1 Step), **70 rule rows** in the live transition automaton, **69 glyphs**. The font is about 13 KB.

### Width exposes tick count, shots, and ammo

Every output glyph has advance 600 font units, except the shot state `p2_6`, which has advance 610. `p2_6` is entered only on the tick `A_FirePistol` runs, so for any tick sequence in the modeled domain:

```text
width = 600 * tick_count + 10 * shots
tick_count = width // 600
shots = (width % 600) // 10
ammo_remaining = 50 - shots
```

Examples:

| Text | Shot ticks | Ammo remaining | Width | Final glyph |
| --- | --- | ---: | ---: | --- |
| empty | — | 50 | 0 | — |
| `f` | — | 50 | 600 | `tick.f.up14` |
| `f*14 + .*3` | — | 50 | 10200 | `tick.dot.ready` |
| `f*19` | `19` | 49 | 11410 | `tick.f.p2_6` |
| `f*40` | `19, 33` | 48 | 24020 | `tick.f.p3_3` |
| `f*28 + . + f*12` | `19, 38` | 48 | 24620 | `tick.f.p2_3` |
| `f*75` | `19, 33, 47, 61, 75` | 45 | 45050 | `tick.f.p2_6` |

With `calt=0` the base glyphs `f`/`period` pass through at 600 units each and no state or shot bonus is produced.

## Reproducible build and interfaces

Requirements: Python 3.10+ (tested 3.15.3), `fonttools==4.60.1`, `uharfbuzz==0.52.0`; macOS with `swiftc` for CoreText tests; the local `../DOOM/linuxdoom-1.10/` source for build; `../oracle/` + `../DOOM1.WAD` for oracle comparison tests.

```sh
cd weapon_font
make test          # builds the font and runs all 32 tests
make build         # writes build/PistolTickProbe.ttf (ignored by git)
make test-model    # timing source + FSM/model tests; no oracle or shaper needed
make test-font     # HarfBuzz + CoreText
make test-oracle   # builds oracle in a temp dir, runs ORACLE_OBSERVE=1 cases
make probe         # HarfBuzz probe of f*19
```

Direct commands:

```sh
.venv/bin/python -m weaponfont build --output build/PistolTickProbe.ttf \
    [--doom-source ../DOOM/linuxdoom-1.10]
.venv/bin/python -m weaponfont timing
.venv/bin/python -m weaponfont probe 'fffffffffffffffffff' --json
.venv/bin/python -m weaponfont probe 'fffffffffffffffffff' --calt 0 --json
.venv/bin/python -m weaponfont oracle 'fffffffffffffff....' \
    --oracle-binary /path/to/temp/oracle --json
```

`probe` shapes one explicit LTR Latin/English run with HarfBuzz at font-unit scale. `--json` returns shaper, features, `path` (`weapon-fsm`, `baseline`, `empty`, or `other`), glyph list with names/clusters/advances/offsets, width, and for `weapon-fsm` the decoded `shots`, `shot_ticks`, `ammo_remaining`, `states`, `final_state`, `final_glyph`, and width decode.

`oracle` runs the supplied oracle with `ORACLE_OBSERVE=1`, derives bullet-drop ticks from its observed `bullets` field, compares them with the FSM, and reports model/observer mismatches and the unblocked criteria.

Builds are deterministic: fixed timestamps, deterministic glyph/lookup order. Two clean builds under different `PYTHONHASHSEED` values are byte-identical:

```text
built build/PistolTickProbe.ttf sha256=94eb2a37f5fa1c42f8719694ff743cc44f4622d13a6f61bffbef1007eb3886c2
```

### Python interfaces

- `weaponfont.doom_source`: `load_pistol_timing(source_dir=None) -> PistolTiming`, `parse_states(...)`, `DoomState`. `PistolTiming` exposes `p1_tics..p4_tics`, `raise_speed`, `weapon_bottom`, `weapon_top`, `initial_sy`, `raise_steps`, `initial_ammo`, state names, and selected `DoomState` definitions.
- `weaponfont.model`: `PistolMachine(timing)`, `Tick`, `Simulation`, `Transition`, `WidthDecode`, `AmmoExhaustedError`, constants `EVENTS=("f",".")`, `TICK_ADVANCE=600`, `SHOT_BONUS=10`.
  - `machine.transition(state, event) -> (next_state, shot)`
  - `machine.simulate(text) -> Simulation` with `.glyphs`, `.advances`, `.states`, `.shot_ticks`, `.shots`, `.ammo_remaining`, `.width`, `.final_state`, `.final_glyph`
  - `machine.decode_width(width) -> WidthDecode`
  - `machine.transition_table()`, `machine.start_transitions()`, `machine.reachable_glyphs`, `machine.after_tick_states`, `machine.glyph_for(event, state)`
- `weaponfont.build_font`: `build_font(output_path, doom_source=None) -> Path`; `build_feature_source(machine)` returns the generated GSUB feature text; `build_font_bytes(...)` builds in memory.
- `weaponfont.shape`: `shape_harfbuzz(font_path, text, features=None) -> ShapeResult`; `shape_coretext(font_path, text, helper_path)`; `resolve_coretext_names(...)`; `classify_result(result, machine)`; `decode_result(result, machine)`.
- `weaponfont.oracle`: `build_oracle(temp_dir) -> Path`; `run_oracle_observe(oracle_binary, commands, wad_path=...)`; `summarize_oracle(...) -> OracleSummary`; `observe(...)`; `compare_oracle_to_model(summary, machine) -> list[str]`.
- `weaponfont.__main__`: `python -m weaponfont build|timing|probe|oracle`.

### CoreText helper

[`tools/coretext_shape.swift`](tools/coretext_shape.swift) is a system-CoreText `CTLine`/`CTRun` probe. Tests compile it into ignored `build/coretext_shape` with `swiftc -O`. It maps glyph IDs through the TTF glyph order, checks advances and width at 1000 pt (= font units), and compares every fixture plus alternate-timing prefixes against HarfBuzz and the model. It is a shaper probe, not an editor test.

## Oracle comparison (`ORACLE_OBSERVE=1`)

The optional oracle tests compile the supplied oracle into a fresh temporary directory through `../oracle/build` (read-only), then run fresh oracle processes with `ORACLE_OBSERVE=1` for each case. The oracle itself is not modified. `tests/oracle_cases.json` contains 10 stationary, spawn-only `f`/`.` transcripts; for every case the oracle must satisfy the **unblocked** criteria used here:

- every record has `playerstate == 0` (live);
- `health` is 100 at every tick (no damage);
- final `kills == 0`;
- `exit_pending` is false at every record;
- every bullet drop is exactly one bullet, and `bullets` is 50 at tick 0.

Observed `ORACLE_OBSERVE=1` bullets and timing compared with the source-derived FSM:

| Case | Ticks | Oracle bullet-drop ticks | Oracle final bullets | Model width | Model final state | Unblocked |
| --- | ---: | --- | ---: | ---: | --- | --- |
| early `f`, released before ready (`f*14 + .*3`) | 17 | — | 50 | 10200 | `ready` | yes |
| first shot, release after start (`f*15 + .*12`) | 27 | `19` | 49 | 16210 | `p3_2` | yes |
| held `f*40` | 40 | `19, 33` | 48 | 24020 | `p3_3` | yes |
| release at P4 entry, re-hold (`f*28 + . + f*12`) | 41 | `19, 38` | 48 | 24620 | `p2_3` | yes |
| single `f` during recovery, released (`f*28 + . + f + .*12`) | 42 | `19` | 49 | 25210 | `ready` | yes |
| tap, recover, tap (`f*15 + .*20 + f + .*10`) | 46 | `19, 40` | 48 | 27620 | `p3_4` | yes |
| held `f*75` | 75 | `19, 33, 47, 61, 75` | 45 | 45050 | `p2_6` | yes |
| two held bursts (`f*20 + .*20 + f*20`) | 60 | `19, 45, 59` | 47 | 36030 | `p2_5` | yes |
| release, short re-hold (`f*28 + . + f*8`) | 37 | `19` | 49 | 22210 | `p1_1` | yes |
| release after start, later burst (`f*16 + .*20 + f*20`) | 56 | `19, 41, 55` | 47 | 33630 | `p2_5` | yes |

All 10 comparisons pass with no model/oracle mismatches. For `f*15 + .*12`, the oracle record for tick 18 still has 50 bullets, tick 19 has 49, and every later tick stays at 49. For held `f*40`, tick 32 has 49 bullets and tick 33 has 48. For the P4-release case, tick 33 has 49 bullets while tick 38 has 48, demonstrating that the observed engine timing distinguishes recovery from immediate refire. These are observations from the engine's `bullets` field under `ORACLE_OBSERVE=1`, not a replayed table.

The oracle comparison is deliberately limited to stationary, unblocked spawn cases with no enemy damage/kill and no exit. It does not establish hit detection, aiming, blocked shots, or general combat.

## Tests and exact results

Final local run (macOS 27.3 arm64, Apple Clang 21, Python 3.15.3, fontTools 4.60.1, uharfbuzz 0.52.0 / HarfBuzz 12.1.0):

```sh
cd weapon_font
make clean && make test
```

Result:

```text
built build/PistolTickProbe.ttf sha256=94eb2a37f5fa1c42f8719694ff743cc44f4622d13a6f61bffbef1007eb3886c2
Ran 32 tests in 4.079s
OK
```

| Group | Tests | Result |
| --- | ---: | --- |
| `tests.test_source` | 4 | Source files present; state durations 4/6/4/5 and actions match; raise constants 6/128/32 → `initial_sy` 122 → 15 raise ticks; initial ammo 50; missing source diagnostics |
| `tests.test_model` | 12 | Raise, first shot tick 19, held period 14, early-f non-buffering, release-does-not-cancel, P4 refire vs recovery (33 vs 38), tap timing, barrier reset, all 16 fixtures, 68+2-rule FSM table structure, prefix causality, width/ammo decode, 49-shot cap / 50th-shot rejection |
| `tests.test_font` | 8 | 6 HarfBuzz tests: 16 fixtures, `calt=0` baseline, prefix causality in shaper, 60 random transcripts, alternate timing, 69-glyph/66-lookup/one-Feature GSUB structure; 2 CoreText tests: 16 fixtures plus alternate-timing boundary prefixes, no skips on this host |
| `tests.test_oracle` | 3 | 10 `ORACLE_OBSERVE=1` unblocked cases exactly match model shot ticks/final bullets; explicit early/release/refire/recovery timing checks; helper derives drops from observed bullets |
| `tests.test_tooling` | 5 | Byte-identical clean builds across two `PYTHONHASHSEED` values; CLI probe and `calt=0` baseline; source timing CLI; MIT + DOOM/GPL attribution in name table and `NOTICE`; no font/binary/WAD files in source tree |

Fixtures: 16 explicit cases in [`tests/cases.json`](tests/cases.json) and 10 oracle cases in [`tests/oracle_cases.json`](tests/oracle_cases.json). `uvx ruff check weaponfont tests` passes.

## Limits and non-claims

- **No aiming, hit logic, or enemies.** The font never reads player angle, maps, line-of-fire blockers, enemy positions, damage, or RNG. A shot is modeled only as `A_FirePistol`'s bullet decrement and state transition. Pistol spread/accuracy (`refire`, `P_GunShot`) is omitted.
- **No-ammo behavior is not modeled.** Starting ammo is 50 and shots are tracked while at least one bullet remains. `P_CheckAmmo` failure, lowering `S_PISTOLDOWN`, switching to the fist, firing with zero bullets, and related pickups/weapon switching are out of scope. The model accepts up to 49 shots (ammo 50 → 1) and raises `AmmoExhaustedError` for a 50th shot; the font itself does not enforce exhaustion, so transcripts beyond this domain do not represent DOOM behavior.
- **Input alphabet is only `f` and `.`.** Space or another unsupported character is a barrier: the run resets to `up15` and emits a 600-unit `space`/`.notdef` glyph. Other oracle inputs (`w`, `a`, `s`, `d`, `q`, `e`, `u`, uppercase movement, `BT_USE`, weapon changes) are not modeled. In particular, holding `f` is the only fire-button input; there is no simultaneous move-and-fire tick.
- **Weapon psprite only.** Weapon bob (`sx`/`sy` ready bobbing), raise/lower screen coordinates, muzzle flash psprite/light (`S_PISTOLFLASH`, `S_LIGHTDONE`), player attack states, sound, and rendering are not modeled. Only psprite state timing, attack-button decisions, `A_FirePistol` ammo decrement, and recovery/refire transitions are.
- **GSUB feature behavior.** The state machine runs only when contextual alternates (`calt`) are enabled by the shaper; with `calt=0` the font is a flat baseline. No editor/GUI behavior, wrapping, caret placement, IME, font fallback, or cross-platform editor compatibility is established. Tests cover HarfBuzz and system CoreText shaper calls only.
- **Oracle scope.** Oracle tests use fresh E1M1, skill 3, `ORACLE_OBSERVE=1`, no movement, and cases selected to remain alive, undamaged, with zero kills and no exit. They compare observed bullet-drop ticks and counts; they do not expose the engine's internal psprite state directly. The unblocked label is a definition of this test set, not a claim about general E1M1 combat or blocked lines of fire.
- **Build-time source dependency.** The font generator reads local DOOM 1.10 files at build time; those files are not bundled here. If the upstream source changes, the generated font changes. WAD data is read only by the oracle during optional tests and is never embedded in the font.

## Provenance and attribution

- Independent original work: Copyright © 2026 Scott Ratchford, MIT License (`LICENSE`).
- DOOM source and game data are Copyright (C) 1993-1996 id Software, Inc. The local DOOM source is under the GNU GPL v2 (`../DOOM/LICENSE.TXT`). This directory reads numeric state/timing constants from that local source at build time and preserves attribution in [`NOTICE`](NOTICE) and the generated font's `name` table (copyright, description, license description). No DOOM source files, sprites, sounds, maps, or WAD bytes are copied or redistributed here.
- The supplied `oracle/` harness is independent work by Scott Ratchford (MIT); oracle tests only read and execute it in a temporary directory and do not modify it.
- No GitHub Actions workflow or git/index change is included.

## Files

```text
weapon_font/
  .gitignore
  LICENSE                         MIT, Copyright (c) 2026 Scott Ratchford
  NOTICE                          MIT code + upstream id Software DOOM GPLv2 attribution
  Makefile                        venv, build, test, probe, clean
  README.md
  requirements.txt                fonttools==4.60.1, uharfbuzz==0.52.0
  weaponfont/
    __init__.py
    __main__.py                   python -m weaponfont build|timing|probe|oracle
    doom_source.py                read pistol timings from local DOOM 1.10 source
    model.py                      live pistol FSM + width/ammo encoding
    build_font.py                 outlines + generated stock-GSUB lookup -> TTF
    shape.py                      HarfBuzz/CoreText probes and decode/classify
    oracle.py                     temp oracle build + ORACLE_OBSERVE=1 comparison
  tools/
    coretext_shape.swift          system CoreText shaper helper
  tests/
    cases.json                    16 explicit transcripts with state/glyph/width expectations
    oracle_cases.json             10 ORACLE_OBSERVE=1 unblocked cases
    support.py
    test_source.py
    test_model.py
    test_font.py                  HarfBuzz + CoreText
    test_oracle.py
    test_tooling.py
```

No font binary, `.ttf`, `.wad`, sprite/sound data, or GitHub Actions workflow is present in the source tree; `build/` and `.venv/` are ignored.
