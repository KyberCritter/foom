# Coupled Multi-Lane FST Probe

This directory prototypes and stress-tests a single-lookup, bidirectionally coupled 6-lane finite-state transducer in standard OpenType GSUB across both HarfBuzz (`uharfbuzz`) and Apple CoreText.

## Files

- `model.py`: Pure-Python reference model for the 6-lane state machine.
- `build.py`: Compiles the state machine into a TTF containing only standard OpenType GSUB lookups (writes to an explicit temporary path; no `.ttf` files are stored in the repo).
- `coretext.swift`: Batch CoreText shaping and latency harness (reads JSON input strings from stdin to avoid argv limits).
- `test.py`: Prefix-by-prefix correctness checks, random fuzzing, `RenderFinal` verification, scaling benchmarks (100 to 32,000 ticks), `HideNonFinal` delete-mode comparison, and CoreText's exact input-length cap probe.

## Architecture

Input alphabet: `^` (seed) plus commands `w`, `s`, `a`, `d`, `q`, `e`, `u`, `f`, `.`.

Per-tick slot order: **`(pos, door, weapon, enemy, pickup, hp)`**.
`weapon` is placed before `enemy`, and `enemy` and `pickup` are placed before `hp`, so firing registers hits, enemy attacks deal damage, and stepping onto the pickup heals on the **same tick**.

State counts (additive instead of Cartesian product):
- `Pos`: 29 (`p{0..6}_{E,N,W,S}`, `p_win`)
- `Door`: 25 (`d_closed`, `d_o1`, `d_o2`, `d_open_0..19`, `d_c1`, `d_c2`)
- `Weapon`: 4 (`w_ready`, `w_fire`, `w_cool1`, `w_cool2`)
- `Enemy`: 16 (`e_dead`, `e_{1..3}_{0,1,2,3,atk}`)
- `Pickup`: 3 (`pk_present`, `pk_just_got`, `pk_gone`)
- `HP`: 11 (`hp_0..hp_10`)
- Total lane-state glyphs: **88** (vs. `29 × 25 × 4 × 16 × 3 × 11 = 1,531,200` combined states).

Top-level lookups in `feature calt`:
1. **`Expand`** (GSUB Type 2 `MultipleSubst`, index 0): expands `^` to the 6 initial state glyphs and each command to 6 raw command-slot glyphs.
2. **`TickStep`** (ONE GSUB Type 6 `ChainContextSubst` Format 3 lookup, index 89, 339 subtables, backtrack length 6): scans left-to-right across every tick's 6 slots, reading prior-tick slots and already-updated current-tick slots via glyph classes (`@Any...`, `@DoorOpen`, `@PosAimPastDoor`, etc.). Calls 88 nested Type 1 `SingleSubst` helper lookups.
3. **`HideNonFinal`** (GSUB Type 6 `ChainContextSubst` Format 3, index 91, 1 subtable, lookahead length 6): replaces every state glyph followed by 6 state glyphs with zero-advance `blank` (or deletes via `NULL` when `--hide-mode delete`), leaving only the final tick visible.
4. **`RenderFinal`** (GSUB Type 2 `MultipleSubst`, index 92, 29 rules, optional): expands the final `Pos` glyph into 32 positioned mock viewport column glyphs (`x` advance `30` units each) alongside the 5 remaining HUD/state glyphs.

## Bidirectional Couplings Verified

- **`Pos` ↔ `Door`**: closed door blocks `3 ↔ 4` movement; `u` opens the door only when adjacent (`x ∈ {3, 4}`) and alive; door holds open 20 ticks, closes, re-blocks, and can reopen during closing.
- **`Pos` + `Weapon` ↔ `Enemy`**: `f` fires with cooldown; hits require facing `E`, `x ∈ {0..5}`, and line of sight (past the door or door open); 3 hits kill `Enemy` and stop further damage.
- **`Pos` ↔ `Pickup`**: stepping onto `x = 2` collects the medkit once (`pk_just_got` → `pk_gone`) and heals `+3` HP (capped at `hp_10`).
- **`Enemy` ↔ `HP`**: while alive and player is in view, `Enemy` attacks on a timer (`-1` HP down to `hp_0`); at `hp_0`, all movement, turning, use, and fire stop.
- **`Pos` + `u` → `p_win`**: only `p6_E` + `u` while alive transitions to `p_win`, freezing player, enemy, and HP.

## Compiled Font Metrics (`render=True, hide_mode=blank`)

| Metric | Value |
| --- | --- |
| Font size | 20,916 bytes |
| GSUB table size | 15,428 bytes |
| Total glyphs | 129 |
| State glyphs | 88 |
| Top-level `calt` lookups | 4 (`[0, 89, 91, 92]`) |
| Total GSUB lookups (incl. nested helpers) | 93 |
| `Expand` rules | 10 |
| `TickStep` rules / Format 3 subtables | 339 |
| Nested `Set_*` helper lookups | 88 |
| `RenderFinal` rules | 29 |

## Correctness Results

- **257 prefix checks** across 7 scenarios: exact match in both HarfBuzz and CoreText.
- **25 random fuzz sequences** (40–140 ticks): exact match in both HarfBuzz and CoreText.
- **`RenderFinal`**: exact 32 positioned viewport columns (`+30.0` font-unit spacing) + 5 HUD/state glyphs verified in both HarfBuzz and CoreText.

## Scaling & Latency (`render=True, hide_mode=blank`)

Measured on Apple Silicon macOS with `swiftc -O` (`CTLineCreateWithAttributedString` timing only, median of 5 runs up to 2,000 ticks, 3 runs at 2,500–3,000, 1 run above).

| Ticks | Input Chars | Expanded Glyphs | Output Glyphs | HarfBuzz | CoreText |
| ---: | ---: | ---: | ---: | --- | --- |
| 100 | 101 | 606 | 637 | OK (0.33 ms) | OK (0.87 ms) |
| 500 | 501 | 3,006 | 3,037 | OK (1.60 ms) | OK (4.33 ms) |
| 1,000 | 1,001 | 6,006 | 6,037 | OK (3.14 ms) | OK (8.76 ms) |
| 1,500 | 1,501 | 9,006 | 9,037 | OK (4.81 ms) | OK (13.21 ms) |
| 2,000 | 2,001 | 12,006 | 12,037 | OK (6.33 ms) | OK (18.37 ms) |
| 2,500 | 2,501 | 15,006 | 15,037 | OK (7.90 ms) | OK (22.47 ms) |
| 3,000 | 3,001 | 18,006 | 18,037 | OK (9.61 ms) | OK (26.75 ms) |
| 4,000 | 4,001 | 24,006 | 24,037 | OK (12.91 ms) | OK (37.15 ms) |
| 5,000 | 5,001 | 30,006 | 30,037 | OK (15.99 ms) | OK (46.70 ms) |
| 8,000 | 8,001 | 48,006 | 48,037 | OK (25.79 ms) | OK (79.39 ms) |
| **10,239** | **10,240** | **61,440** | **61,471** | **OK** | **OK** (exact max) |
| 10,240 | 10,241 | 61,446 | 10,241 (CT) | OK | **FAIL** (unshaped input) |
| 12,000 | 12,001 | 72,006 | 72,037 | OK (38.52 ms) | FAIL (0.78 ms, 12,001) |
| 16,000 | 16,001 | 96,006 | 96,037 | OK (51.59 ms) | — |
| 24,000 | 24,001 | 144,006 | 144,037 | OK (76.33 ms) | — |
| 32,000 | 32,001 | 192,006 | 192,037 | OK (101.33 ms) | — |

Both shapers scale **strictly linearly** (`~3.2 µs/tick` in HarfBuzz, `~9.1 µs/tick` in CoreText). Neither hit HarfBuzz `max_ops` or truncated output at any tested length.

## Key Engine Findings

1. **CoreText's hard limit is `10,240` (`10 × 1024`) input glyphs per shaping run — NOT expanded glyph count.**
   Testing a standalone `MultipleSubst` expansion `a -> b × k` confirmed:
   - `k = 2`: PASS at 10,240 chars (20,480 expanded), FAIL at 10,241.
   - `k = 3`: PASS at 10,240 chars (30,720 expanded), FAIL at 10,241.
   - `k = 4`: PASS at 10,240 chars (40,960 expanded), FAIL at 10,241.
   - `k = 6`: PASS at 10,240 chars (61,440 expanded), FAIL at 10,241.
   - `k = 8`: PASS at 10,240 chars (81,920 expanded), FAIL at 10,241.
   - `k = 10`: PASS at 10,240 chars (102,400 expanded), FAIL at 10,241.

   This explains why the earlier adder probe in [the research notes](../.agents/docs/RESEARCH.md) passed at 150 words (9,750 input chars) and returned unchanged glyphs at 200 words (13,000 input chars). Because `Expand` maps 1 input character to 6 lane glyphs, this architecture supports **10,239 ticks** in CoreText (~5.8× the 1,774-tick E1M1 run) without needing slot compression.

2. **`HideNonFinal` delete mode (`sub @AllState by NULL;`) emits a sentinel glyph in CoreText.**
   - HarfBuzz cleanly deleted all non-final glyphs (exact output count `37` at all lengths 100–2,500).
   - CoreText collapsed deleted glyphs down to **1** leading `<GID:65535>` (`0xFFFF`) sentinel (`count = 38`), while the remaining 37 viewport + HUD glyphs matched exactly.
   - Using zero-advance `blank` (`--hide-mode blank`) produces identical, sentinel-free results in both shapers with identical latency.

## Reproduction

```sh
PYTHONDONTWRITEBYTECODE=1 CLANG_MODULE_CACHE_PATH=/tmp/swift-cache \
  uv run --locked python coupled_probe/test.py
```

To build a temporary font directly:

```sh
PYTHONDONTWRITEBYTECODE=1 uv run --locked python coupled_probe/build.py /tmp/coupled.ttf
```
