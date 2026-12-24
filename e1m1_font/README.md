# FOOM E1M1 — Single Playable OpenType Font

A single deterministic OpenType font (`FOOM E1M1` / `FOOME1M1-Regular`) that plays through DOOM shareware E1M1 from spawn to the exit switch using only standard `GSUB` (`liga`) lookups and `COLRv0` (`COLR`/`CPAL`) color glyphs, with monochrome fallback outlines in `glyf`.

> **WAD redistribution notice:** Map geometry, navigation edges, progression doors, exit switch, enemies, and pickups are extracted from `DOOM1.WAD` (id Software shareware WAD, SHA-256 `1d7d43be...`). Do not commit WAD-derived `.ttf` binaries to the repository; all tests and builds write `.ttf` files to temporary directories.

## Controls

Type `^` to seed the game state at E1M1 spawn, then type single-character commands (one character = one simulation tick):

| Key | Action |
| --- | --- |
| `^` | Seed initial state (Hangar spawn `c00`, facing North, HP `10/12`, ammo `8/15`) |
| `w` / `s` | Move forward / backward along walkable E1M1 edges |
| `a` / `d` | Strafe left / right |
| `q` / `e` | Turn left / right (45° increments, 8 headings `h0..h7`) |
| `u` | Use facing progression door (when adjacent) or E1M1 exit switch |
| `f` | Fire pistol (consumes 1 ammo, muzzle flash, hits nearest aimed enemy with LOS) |
| `.` | Wait / idle tick (advances door timers, weapon cooldown, and enemy attacks) |

Reference start-to-exit playthrough (77 ticks, 78 input characters including `^`):

```text
^ewewqqwwwwwwweweu.f..fwwwwewqwwwweewqqwef..fwwewwwwwwwwufafwfwfwfwwwufwfwfeeu
```

## WAD-Extracted E1M1 World

Extracted directly from `DOOM1.WAD` via `wad.py` and verified inside E1M1 floor sectors (ceiling gap ≥ 56 units) by `world.py`:

- **Map graph:** 89 walkable cells (`c00..c88`, including the eight-cell computer-room loop around the central platform) plus `c_win` spanning the Hangar, Computer room, Zigzag nukage room, Dark room, and Exit room.
- **Spawn & Exit:** Player 1 spawn at `(1056, -3616)` facing North (`h2`); exit switch linedef 330 at `(2912, -4800)–(2912, -4736)` activated by facing West (`h4`) from `c61` (`3008, -4768`) and pressing `u`.
- **Progression doors (3):**
  - `d1`: sector 4 (lines 151/152, Hangar → Computer room)
  - `d2`: sector 76 (lines 340/341, Zigzag → Dark room)
  - `d3`: sector 81 (lines 324/325, Dark room → Exit room)
  - Each door holds open for 16 ticks before closing and re-blocking movement and LOS.
- **Pickups (3, single-use, 3-bit mask):**
  - `pk0`: Health Bonus (thing #31, Hangar east wing `c07`, `+2` HP, capped at `12`)
  - `pk1`: Shells (thing #43, before Door 2 `c52`, `+8` ammo, capped at `15`)
  - `pk2`: Medikit (thing #19, Dark room `c56`, `+4` HP, capped at `12`)
- **Enemies (5):**
  - `e1`: Zombieman (thing #87, Computer room, 2 HP, 1 dmg)
  - `e2`: Zombieman (thing #10, Zigzag room, 2 HP, 1 dmg)
  - `e3`: Imp (thing #16, Dark room, 3 HP, 2 dmg)
  - `e4`: Imp (thing #63, Exit room, 3 HP, 2 dmg; options=12, UV/MP)
  - `e5`: Shotgun Guy (thing #112, Dark room elevated platform, 2 HP, 2 dmg; options=12, UV/MP)

## Architecture

Compiled under OpenType feature `liga` (enabled by default in macOS TextEdit 1.21 / AppKit `NSTextView` and LibreOffice Writer 24.2.7.2):

1. **`Expand`** (`MultipleSubst`): expands `^` and each command character into **15 simulation lane slots** per tick: `(Cell, Heading, Door1, Door2, Door3, Pickups, Weapon, E1, E2, E3, E4, E5, HP, TimeFrac, TimeSec)`. Each command input counts as one DOOM 35 Hz tic; the winning input is counted and the timer freezes on `c_win`.
2. **`TickStep`** (single `ChainContextSubst` Format 3 lookup, 4,192 subtables): scans left-to-right across all ticks, reading prior-tick and already-updated current-tick slots so doors block LOS/shots, pickups heal/refill ammo, pistol hits apply, and enemy attacks damage HP on the same tick.
3. **`HideNonFinal`** (`ChainContextSubst`): replaces every non-final tick's 15 state glyphs with zero-advance `blank` (avoiding CoreText's `<GID:65535>` sentinel emitted by `NULL` deletion).
4. **`CombinePose`** (`LigatureSubst`): combines `Cell + Heading` into one of 713 poses (`89 × 8 = 712` plus `pose_win`).
5. **`ResolveWinStats` / `ResolvePickups` / `ResolveEnemies` / `ResolveDoors`** (`ChainContextSubst`, door-aware): replace remaining state slots with zero-advance (`advanceWidth = 0`) overlay glyphs. `ResolveWinStats` provides 24 results-screen overlays (4 item counts × 6 kill counts); `ResolveEnemies` draws Zombieman, Imp, and Shotgun Guy sprites projected per pose; `ResolveDoors` draws closed/half-open door panels and the exit switch panel (`SW1STRTN` on linedef 330) on the views that face it, and `ResolvePickups` draws pickups quantized to left/center/right × near/mid/far bins.
6. **`ResolveWeapon`** (`SingleSubst`) & **`ResolveHP`** (`ChainContextSubst`): overlay the HUD numeric ammo readout (`0..15`), HUD numeric health readout, foreground pistol (`ready` / `fire` muzzle flash / `cool`), and status banners (`DEAD` red tint on `hp_0`, results screen on `pose_win`).
7. **`ResolveTime`** (`ChainContextSubst`) & **`BlankTimer`** (`SingleSubst`): on `pose_win`, replace the final `TimeSec` state with the matching zero-advance `M:SS` TIME overlay (`ov_time_{sec}`, `sec = floor(inputs / 35)`); outside the win screen, `BlankTimer` hides both timer lanes. The displayed value is computed from command inputs, never a fixed value.
8. **`RenderViewport`** (`MultipleSubst`): expands each pose into **32 deduplicated raycast column glyphs** (`32` font units wide each, total line advance **1,024.0** font units, viewport `y ∈ [128, 640]`, HUD bar `y ∈ [0, 128]`, `UPM = 1024`).

Color output uses a 28-color `COLRv0`/`CPAL` palette (26 opaque + 2 translucent status tints). All column and overlay glyphs carry monochrome fallback outlines in `glyf`; full-viewport status tint rectangles are excluded from `glyf` so monochrome renderers do not turn `DEAD`/`WIN` screens into solid black boxes.

## Files

- `wad.py`: Reads `DOOM1.WAD` geometry, sectors, linedefs, doors, things, and exit switch.
- `world.py`: Builds the WAD-verified 89-cell navigation graph, LOS tables, and pure-Python 15-lane reference simulation.
- `sim_build.py`: Standalone simulation-only GSUB compiler (no renderer).
- `render.py`: Sector-aware 32-column raycaster, sprite/door/exit-switch/HUD overlays (including Shotgun Guy art and the 24-combo results screen), `COLRv0` layers, and monochrome fallback outlines.
- `build.py`: Complete deterministic compiler combining the 15-lane simulation and `COLRv0` renderer.
- `test_sim.py`: Simulation correctness across start-to-exit playthrough, edge cases, fuzzing, HarfBuzz/CoreText parity, and scaling.
- `test_font.py`: Deterministic build SHA-256 check, table/fallback checks, 22-milestone + 78-prefix HarfBuzz vs CoreText parity, offscreen CoreText bitmap diffs (including Shotgun Guy and exit switch), and shaping benchmarks.
- `editor_test.swift`: Offscreen unmodified AppKit `NSTextView` harness (process-scoped `CTFontManagerRegisterFontsForURL(..., .process, ...)`, no `~/Library/Fonts`, no GUI windows, no `NSPasteboard.general`).
- `test_editors.py`: Live typing, Backspace rollback, clear+retype, atomic bulk insert (`insertText`), death screen, starter `.rtf`/`.fodt` checks, and HarfBuzz vs CoreText parity (including `COLRv0` layer counts).

## Commands

```sh
# Build the playable font into a temp directory
PYTHONDONTWRITEBYTECODE=1 editor_linux/.venv/bin/python e1m1_font/build.py /tmp/foom_e1m1.ttf

# End-to-end font build, CoreText bitmap, parity, and benchmark checks
PYTHONDONTWRITEBYTECODE=1 CLANG_MODULE_CACHE_PATH=/tmp/swift-cache \
  editor_linux/.venv/bin/python e1m1_font/test_font.py

# Offscreen AppKit NSTextView live editing + HarfBuzz parity + starter doc checks
PYTHONDONTWRITEBYTECODE=1 CLANG_MODULE_CACHE_PATH=/tmp/swift-cache \
  editor_linux/.venv/bin/python e1m1_font/test_editors.py

# Optional: dump NSTextView milestone PNGs
PYTHONDONTWRITEBYTECODE=1 CLANG_MODULE_CACHE_PATH=/tmp/swift-cache \
  editor_linux/.venv/bin/python e1m1_font/test_editors.py --dump-pngs /tmp/foom-e1m1-snaps
```

## Observed Metrics

From `e1m1_font/test_font.py` on Apple Silicon macOS:

| Metric | Value |
| --- | --- |
| Build time | `4.761 s` |
| Font size (deterministic) | `2,562,772` bytes (SHA-256 prefix `8e9587d815cb0c80`) |
| `GSUB` table size | `390,206` bytes |
| `COLR` table size | `284,956` bytes (`7,377` base glyphs, `28` palette colors) |
| Total glyphs | `20,045` (`713` poses, `6,150` unique columns) |
| Overlays | `224` door, `9` switch, `27` pickup, `530` enemy, `293` TIME |
| Total `GSUB` lookups (incl. helpers) | `1,567` |
| Rules | `4,192` `TickStep`, `24` pickup, `555` enemy, `246` door, `73` HP |

Shaping latency (median of 5 runs):

| Sequence | Output Glyphs | HarfBuzz | CoreText |
| --- | ---: | ---: | ---: |
| 77 ticks (full playthrough) | `1,200` | `5.62 ms` | `12.73 ms` |
| 500 ticks | `7,545` | `25.36 ms` | `64.85 ms` |
| 1,000 ticks | `15,045` | `48.67 ms` | `127.47 ms` |
| 2,000 ticks | `30,045` | `94.62 ms` | `270.50 ms` |

## Editor Verification Results

From `e1m1_font/test_editors.py` (unmodified offscreen AppKit `NSTextView` at `512 pt`, `544×352` canvas with `512×320` viewport, `163,840` nonwhite px per frame):

- **Live typing milestones:** `spawn` (`^`), `pre_pickup` (`t=3`), `move`/`pickup` (`^ewew`, `t=4`), `door1_closed` (`t=16`), `door1_open` (`t=18`), `fire_flash` (`t=19`), `enemy1_dead` (`t=22`), `exit_room` (`t=76`, facing the exit switch), `win` (`t=77`), and `death_hp0` all rendered non-blank, multi-color (`72..144` anti-aliased colors), and distinct across every state transition (`2,175` to `132,676` differing px).
- **Status screen tints:** `death_hp0` avg RGB `(134.7, 55.2, 52.9)` (red), `win` avg RGB `(33.3, 80.3, 42.9)` (green).
- **Editing resilience (exact `0 diff px` vs live-typed snapshots):**
  - Backspace rollback `t=19 → t=18 → t=16`
  - Full clear (`selectAll` + `delete`) + fresh retype of `t=77` (`win`)
  - Atomic bulk insert (`insertText`) of the full 77-tick playthrough (no system pasteboard touched)
  - Generated starter `.rtf` (`378` bytes, `FOOME1M1-Regular`, `512 pt`, text `^`) reloaded into `NSTextView` matches typed `spawn`
- **Cross-engine parity:** HarfBuzz and CoreText produced identical glyph IDs, total advance (`1024.0`), `NSLayoutManager` glyph counts, and `COLRv0` layer counts (`284..311` total layers per frame) across all milestones, `win` (`1,200` glyphs, including `ov_time_2`), and `death_hp0` (`1,110` glyphs).
- **Starter `.fodt`:** Generated valid OpenDocument flat XML (`2,846` bytes, `FOOM E1M1`, `512 pt`, text `^`) matching LibreOffice Writer's schema.

## Scope & Limitations

- **Discrete 89-cell navigation, not 16.16 DOOM physics:** Movement steps between 89 WAD-verified E1M1 nodes with 8 quantized headings (`45°`). There is no sub-cell momentum or sliding (`^w` and `^w..` render identically when no timer changes).
- **Quantized combat & visuals:** Sprites and doors are projected to discrete left/center/right × near/mid/far overlay bins; walls are untextured flat-shaded vertical columns quantized to `4` font units; only the pistol and 5 scripted route enemies are modeled.
- **CoreText shaping length cap:** CoreText stops shaping runs above `10,240` input characters (see `coupled_probe/README.md`), far beyond the 78-character reference E1M1 playthrough.
- **Sandbox paste note:** `test_editors.py` tests bulk paste via `NSTextView.insertText` (one atomic `NSTextStorage` edit transaction) rather than `NSPasteboard.general`, so it never alters the user's clipboard or depends on the `pboard` daemon inside a sandbox.
- **LibreOffice GUI not executed here:** `test_editors.py` validates the generated `.fodt` XML schema for LibreOffice Writer; interactive GUI rendering was not run in this macOS harness.
