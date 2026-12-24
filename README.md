# FOOM

Playable DOOM E1M1 inside a standard OpenType font (`FOOM-E1M1.ttf`), running in
ordinary text editors with default-enabled GSUB `liga` shaping — no plugins,
scripts, browser, or custom editor required.

Typing commands after `^` drives a coupled 15-lane E1M1 simulation directly in
OpenType GSUB and renders a 32-column first-person COLRv0 viewport (with
monochrome `glyf` fallback outlines), live door/exit-switch/pickup/enemy
overlays, pistol and muzzle flash, numeric health/ammo HUD, and death/victory
screens.

> **Scope note:** The playable font compiles a discrete, WAD-verified 89-cell
> E1M1 navigation graph rather than continuous 16.16 fixed-point DOOM physics.
> See [RESEARCH.md](RESEARCH.md) for the separate arithmetic, BSP, collision,
> RNG, and live-editor feasibility probes.

## Quickstart

### Prerequisites

- Local shareware `DOOM1.WAD` in the repository root (4,196,020 bytes, SHA-256
  `1d7d43be501e67d927e415e0b8f3e29c3bf33075e859721816f652a526cac771`).
- Python environment with `fontTools` and `uharfbuzz` (e.g.
  `editor_linux/.venv/bin/python`).

### 1. Build the local release bundle

```sh
PYTHONDONTWRITEBYTECODE=1 editor_linux/.venv/bin/python build_release.py
```

Pass `--out /path/to/dir` to write elsewhere. By default, `build_release.py`
creates `dist/` (gitignored) containing:

- `FOOM-E1M1.ttf` — playable font (2,562,772 bytes, 20,045 glyphs, 1,567 GSUB lookups)
- `play_e1m1.rtf` — macOS TextEdit starter document (`^` in `FOOM E1M1` at 512 pt)
- `play_e1m1.fodt` — LibreOffice Writer starter document (`^` in `FOOM E1M1` at 512 pt)
- `LICENSE` — MIT license for original FOOM work
- `DOOM_LICENSE.txt` — GPLv2 license from `DOOM/LICENSE.TXT`
- `RELEASE_NOTES.txt` — controls, install guide, walkthrough, and WAD notice

### 2. Install the font

- **macOS:** Double-click `dist/FOOM-E1M1.ttf` and click **Install Font** in
  Font Book (or copy to `~/Library/Fonts/`).
- **Linux:** Copy `dist/FOOM-E1M1.ttf` to `~/.local/share/fonts/` and run
  `fc-cache -f`.

### 3. Open and play

- **macOS TextEdit:** Open `dist/play_e1m1.rtf`. Place the cursor after `^`
  and type commands. Standard ligatures (`liga`) are enabled by default; turn
  off spell check / autocorrect if it alters typed letters.
- **LibreOffice Writer:** Open `dist/play_e1m1.fodt`. Place the cursor after
  `^` and type commands with standard ligatures enabled.

Backspace rewinds by one tick, and pasting a command string jumps directly to
that state. All commands must remain in a single shaping run. On Apple
CoreText, a single run supports up to 10,240 input characters (10,239 ticks
after `^`).

### Controls

| Key | Action |
| --- | --- |
| `^` | Start / seed (Hangar spawn, facing North) |
| `w` | Move forward |
| `s` | Move backward |
| `a` | Strafe left |
| `d` | Strafe right |
| `q` | Turn left (45° CCW) |
| `e` | Turn right (45° CW) |
| `u` | Use (open facing door or press the E1M1 exit switch) |
| `f` | Fire pistol (when ready and ammo > 0) |
| `.` | Wait / idle tick (advances doors, weapon cooldown, and enemy timers) |

### Full E1M1 walkthrough (77 ticks)

Paste this string after installing the font to open all 3 progression doors,
collect the Health Bonus and Shells, kill all 5 enemies, and activate the exit
switch:

```text
^ewewqqwwwwwwweweu.f..fwwwwewqwwwweewqqwef..fwwewwwwwwwwufafwfwfwfwwwufwfwfeeu
```

## Architecture

`e1m1_font/build.py` compiles a deterministic OpenType font using the
default-enabled `liga` feature:

1. **`Expand`** (`MultipleSubst`): expands `^` and each command into 15 lane slots.
2. **`TickStep`** (single `ChainContextSubst` lookup): steps all 15 coupled
   lanes left-to-right in one pass — `Cell` (89 WAD-verified cells + `c_win`),
   `Heading` (8 directions), `Door1`/`Door2`/`Door3` (E1M1 sectors 4, 76, 81),
   `Pickups` (3-bit mask), `Weapon` (pistol ready/fire/cool + ammo 0–15),
   `E1`–`E5` (two Zombiemen, two Imps, and one Shotgun Guy), `HP` (0–12),
   and `TimeFrac`/`TimeSec` (command inputs counted as DOOM 35 Hz tics for the
   dynamic results-screen TIME value, formatted `M:SS`).
3. **`HideNonFinal`** (`ChainContextSubst`): hides non-final tick glyphs with
   zero-advance `blank`.
4. **`CombinePose`** (`LigatureSubst`): combines `Cell` + `Heading` into a pose
   glyph (or `pose_win`).
5. **`ResolveWinStats` / `ResolvePickups` / `ResolveEnemies` / `ResolveDoors` /
   `ResolveWeapon` / `ResolveHP` / `ResolveTime`**: resolve door-aware,
   zero-advance COLRv0 + monochrome overlays for sprites (including the Shotgun
   Guy), doors, the exit switch panel, pistol/muzzle flash, HUD bars, 24
   results-screen stat combos, dynamic `M:SS` TIME values, and DEAD/WIN banners.
   `BlankTimer` clears the timer lanes outside the win screen.
6. **`RenderViewport`** (`MultipleSubst`): expands the final pose into 32
   deduplicated COLRv0 + fallback wall/floor/ceiling columns (total advance
   1,024 font units).

### Repository layout & research probes

| Directory | Purpose |
| --- | --- |
| `e1m1_font/` | Playable FOOM E1M1 font compiler (`build.py`, `render.py`, `sim_build.py`, `world.py`, `wad.py`) and tests |
| `coupled_probe/` | Single-lookup coupled multi-lane GSUB prototype and scaling/engine-limit benchmarks |
| `motion_font/` | Bounded movement, factored 32-bit GSUB arithmetic, friction scan, and turning/strafe probes |
| `bsp/` | E1M1 BSP routing, axis/diagonal circuits, `delta_scan.py`, and `carry_scan.py` |
| `collision_font/` | Bounded E1M1 linedef 151 door collision predicate checked against native `P_TryMove` |
| `door_font/` | Dynamic sector-4 door timer and projected-column GSUB probes |
| `weapon_font/` | Source-derived pistol timing state machine |
| `enemy_font/` | Zombieman damage/pain probes and connected pistol + zombieman + shared DOOM RNG scene |
| `world_font/` | Independent door + pistol lanes using `UseMarkFilteringSet` |
| `view_font/` | Static, integrated, turning, and grounded 32-column viewport probes |
| `editor_linux/` | Ubuntu LibreOffice Writer batch PDF and live Xvfb GUI typing/editing verification |
| `motion_display/` | macOS TextEdit prepared-RTF diagnostic and viewport rendering tests |
| `oracle/` | Native DOOM 1.10 C reference harness and full-level regression |

## Verification

Run commands from the repository root with `PYTHONDONTWRITEBYTECODE=1` and
`CLANG_MODULE_CACHE_PATH=/tmp/swift-cache` (on macOS):

```sh
# Playable E1M1 simulation and full COLRv0 font checks (HarfBuzz + CoreText)
PYTHONDONTWRITEBYTECODE=1 CLANG_MODULE_CACHE_PATH=/tmp/swift-cache editor_linux/.venv/bin/python e1m1_font/test_sim.py
PYTHONDONTWRITEBYTECODE=1 CLANG_MODULE_CACHE_PATH=/tmp/swift-cache editor_linux/.venv/bin/python e1m1_font/test_font.py

# Release bundle builder (writes to dist/ or --out DIR)
PYTHONDONTWRITEBYTECODE=1 editor_linux/.venv/bin/python build_release.py --out /tmp/foom-release-check

# Key supporting research probes
PYTHONDONTWRITEBYTECODE=1 CLANG_MODULE_CACHE_PATH=/tmp/swift-cache editor_linux/.venv/bin/python coupled_probe/test.py
PYTHONDONTWRITEBYTECODE=1 CLANG_MODULE_CACHE_PATH=/tmp/swift-cache editor_linux/.venv/bin/python collision_font/test.py
PYTHONDONTWRITEBYTECODE=1 CLANG_MODULE_CACHE_PATH=/tmp/swift-cache editor_linux/.venv/bin/python bsp/delta_scan.py --coretext
PYTHONDONTWRITEBYTECODE=1 CLANG_MODULE_CACHE_PATH=/tmp/swift-cache editor_linux/.venv/bin/python bsp/carry_scan.py --coretext
PYTHONDONTWRITEBYTECODE=1 CLANG_MODULE_CACHE_PATH=/tmp/swift-cache editor_linux/.venv/bin/python enemy_font/test_scene.py
PYTHONDONTWRITEBYTECODE=1 CLANG_MODULE_CACHE_PATH=/tmp/swift-cache editor_linux/.venv/bin/python world_font/test.py
PYTHONDONTWRITEBYTECODE=1 CLANG_MODULE_CACHE_PATH=/tmp/swift-cache editor_linux/.venv/bin/python motion_font/test_turning_grounded.py
PYTHONDONTWRITEBYTECODE=1 CLANG_MODULE_CACHE_PATH=/tmp/swift-cache editor_linux/.venv/bin/python view_font/test_grounded_view.py
```

## Licensing & distribution status

- **Original FOOM code, architecture, and docs:** Copyright (c) 2026 Scott
  Ratchford, [MIT License](LICENSE).
- **id Software DOOM 1.10 source (`DOOM/`):** GNU General Public License v2
  (`DOOM/LICENSE.TXT`; gitignored, not committed here).
- **WAD-derived font binaries (`.ttf`):** **Never commit or publicly
  redistribute compiled WAD-derived `.ttf` files.** While unmodified shareware
  `DOOM1.WAD` is freely distributable, permission to publicly redistribute
  E1M1 geometry, navigation data, and rules compiled into font glyphs/GSUB
  tables is not confirmed under the shareware WAD terms. Build locally from
  your own copy of `DOOM1.WAD`. See [RESEARCH.md](RESEARCH.md#release-evidence).
