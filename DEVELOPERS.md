# Developing FOOM

## Build

Install uv and use Python 3.11 or later. Place the local shareware
`DOOM1.WAD` in the repository root. The expected WAD is 4,196,020 bytes
and has SHA-256
`1d7d43be501e67d927e415e0b8f3e29c3bf33075e859721816f652a526cac771`.
Place the DOOM 1.10 source tree under `DOOM/` for its GPLv2 license and
the native research probes.

```sh
uv run --locked build_release.py
```

uv creates the project environment and installs the dependencies from
`uv.lock`. Pass `--out /path/to/dir` to change the output directory. The
default is `dist/`, which contains the font, the RTF and FODT starter
documents, the licenses, and the release notes.

FOOM uses a discrete navigation graph with 89 cells that the compiler
verifies against the WAD. CoreText supports up to 10,240 input characters
in one run, including the initial caret. See the [research notes](.agents/docs/RESEARCH.md)
and [computational font notes](.agents/docs/computational-fonts.md) for the
experiments that informed the design.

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

## Repository layout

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

Run these commands from the repository root. On macOS, the tests use Swift and CoreText.

```sh
# Playable E1M1 simulation and full COLRv0 font checks (HarfBuzz + CoreText)
CLANG_MODULE_CACHE_PATH=/tmp/swift-cache uv run --locked python e1m1_font/test_sim.py
CLANG_MODULE_CACHE_PATH=/tmp/swift-cache uv run --locked python e1m1_font/test_font.py

# Release bundle builder (writes to dist/ or --out DIR)
uv run --locked python build_release.py --out /tmp/foom-release-check

# Key supporting research probes
CLANG_MODULE_CACHE_PATH=/tmp/swift-cache uv run --locked python coupled_probe/test.py
CLANG_MODULE_CACHE_PATH=/tmp/swift-cache uv run --locked python collision_font/test.py
CLANG_MODULE_CACHE_PATH=/tmp/swift-cache uv run --locked python bsp/delta_scan.py --coretext
CLANG_MODULE_CACHE_PATH=/tmp/swift-cache uv run --locked python bsp/carry_scan.py --coretext
CLANG_MODULE_CACHE_PATH=/tmp/swift-cache uv run --locked python enemy_font/test_scene.py
CLANG_MODULE_CACHE_PATH=/tmp/swift-cache uv run --locked python world_font/test.py
CLANG_MODULE_CACHE_PATH=/tmp/swift-cache uv run --locked python motion_font/test_turning_grounded.py
CLANG_MODULE_CACHE_PATH=/tmp/swift-cache uv run --locked python view_font/test_grounded_view.py
```
