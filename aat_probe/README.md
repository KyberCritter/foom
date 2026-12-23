# AAT `morx` state-table probe (`aat_probe/`)

Source-only experiment for the Apple AAT alternative named in `PLAN.md`.
Original work, MIT License, Copyright (c) 2026 Scott Ratchford.

This is **not DOOM gameplay**. It is a tiny, independently testable finite-state
recurrence built from a hand-assembled AAT `morx` contextual state table, used
to answer one question: can an AAT extended state table carry a small state
forward across every typed glyph in a single shaping run, including idle `.` and
other typed characters, and do macOS CoreText and HarfBuzz agree?

## Verdict

**Yes, for the probe.** The same generated TTF shapes identically to the
independent Python reference in both macOS CoreText and HarfBuzz on all 15 test
strings, including `w..f`, long idle runs, spaces, digits and unknown keys.
When GSUB `ccmp` and `morx` coexist in the same font, **both engines apply
`morx` and do not apply GSUB**. GSUB is still fully active in a GSUB-only
control font, so the precedence result is not caused by an inactive GSUB table.

This shows that an AAT state table can act as a per-run clock/state recurrence
in the two tested shapers. It does **not** show editor compatibility, state
across separate shaping runs or edits, or a complete game engine; see the
editor/shaper distinction and Limits below.

## Editor vs shaper distinction

- **Tested: CoreText shaper/layout.** `coretext_shape.swift` calls
  `CTLineCreateWithAttributedString` and reads `CTRun` glyph IDs/advances
  directly. CoreText is the Apple layout engine used behind Cocoa text views,
  but this probe does not open TextEdit, Pages, Xcode, Safari, or any other
  editor and does not test their run splitting, caching, redraw, or feature
  defaults. It also does not test a real GUI text editor at all.
- **Tested: HarfBuzz shaper.** `run_probe.py` uses `uharfbuzz` (`hb.shape`)
  with `Buffer.add_str` + `guess_segment_properties()`. This is the shaping
  library only; an editor embedding HarfBuzz may differ in how it creates
  buffers/runs and what features it enables.
- **Not tested: editors.** No ordinary editor was instrumented. In particular,
  editor behavior with AAT fonts on non-Apple platforms, editor-specific
  reshaping while typing, caret/selection handling, and line/run boundaries
  remain unverified. AAT `morx` is native on Apple platforms and supported by
  HarfBuzz, so editors on other platforms (e.g. Windows/Linux builds without
  HarfBuzz AAT support) would not be expected to run it.

## Recurrence

State `(x, v, k)`:

- `x` in `0..7`: position on an 8-cell ring, modulo 8
- `v` in `-1, 0, +1`: momentum
- `k` in `0..2`: firing cool-down timer

Initial state: `(0, 0, 0)`. Each typed character advances exactly one tick:

| input glyph | effect on velocity | effect on cool-down | position |
|---|---|---|---|
| `w` | `v = +1` | decays by 1 (floor 0) | `x = (x+v) mod 8` |
| `s` | `v = -1` | decays by 1 (floor 0) | `x = (x+v) mod 8` |
| `f` | unchanged | `k = 2` | `x = (x+v) mod 8` |
| `.` | unchanged (idle) | decays by 1 (floor 0) | `x = (x+v) mod 8` |
| any other typed char | unchanged (idle) | decays by 1 (floor 0) | `x = (x+v) mod 8` |

There are `8 * 3 * 3 = 72` model states. Each input glyph is substituted by one
state glyph `st_<x>_<p|z|m>_<k>` whose outline draws the state as 3 cells, e.g.
`4+2`; the glyph ID is the exact observable in both shapers. All glyphs have
800-unit advance at 1000 upem, so glyph ID and outline, not width, carry state.
The 72 state glyphs are glyph IDs `6..77`; input glyphs are IDs `1..5`
(`in_w`, `in_s`, `in_f`, `in_dot`, `in_other`).

Example `w..f`:

```
tick 0: input w -> state (1,+1,0) -> st_1_p_0  (glyph 21)
tick 1: input . -> state (2,+1,0) -> st_2_p_0  (glyph 30)
tick 2: input . -> state (3,+1,0) -> st_3_p_0  (glyph 39)
tick 3: input f -> state (4,+1,2) -> st_4_p_2  (glyph 50)
```

Every `.` advances `x` by the retained momentum and decays `k`.

## Files

| Path | Purpose |
|---|---|
| `aat_probe/model.py` | Pure-Python reference recurrence and state/glyph naming |
| `aat_probe/build_morx.py` | Builds the TTF in memory and hand-packs the `morx` contextual table; writes fonts only to the requested output dir |
| `aat_probe/coretext_shape.swift` | CoreText CTLine/CTRun glyph probe |
| `aat_probe/run_probe.py` | Builds fonts in a temp dir, runs reference, HarfBuzz and CoreText, checks precedence/reset/determinism |
| `aat_probe/requirements.txt` | Python packages used by the probe |
| `aat_probe/LICENSE` | MIT license |

No font binary, compiled binary, WAD-derived data, or generated full JSON
results file is stored in `aat_probe/`. Generated TTFs and optional JSON output
go to temporary paths and are reproducible with `build_morx.py` /
`run_probe.py`.

## Reproduce

```sh
cd aat_probe
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python run_probe.py --json-out "${TMPDIR:-/tmp}/aat_probe_results.json"
```

`--json-out` is optional and writes the full reproducibility JSON outside the
source tree (to `$TMPDIR`, or `/tmp` if unset). `run_probe.py` compiles
`coretext_shape.swift` with `swiftc` into the temporary build directory, so
`swiftc` (Xcode Command Line Tools) is needed for CoreText. Pass
`--keep-dir DIR` to keep the generated TTFs for inspection; otherwise the
temporary build directory is removed.

## Exact recorded results

Environment of the recorded run:

- macOS `27.3` (Darwin arm64; CoreText via Swift `Apple Swift version 6.4.4`)
- HarfBuzz engine `15.0.0` (`hb.version_string()`), Python `uharfbuzz` package `0.57.0`
- fontTools `4.69.1`, Python `3.15.3`

Generated temporary fonts:

- `probe-morx.ttf`: 26,912 bytes, 78 glyphs, tables `morx` only
- `probe-gsub.ttf`: 24,756 bytes, 84 glyphs, `GSUB` control only
- `probe-morx-gsub.ttf`: 28,052 bytes, 84 glyphs, both `GSUB` and `morx`

### `morx`-only matrix

All 15 cases matched the reference in **both** HarfBuzz and CoreText, with
expected glyph IDs and advances (HarfBuzz 800 units, CoreText 80.0 at 100pt);
all non-empty CoreText cases produced one run. Selected exact outputs:

| input | expected = HarfBuzz = CoreText glyph IDs | states |
|---|---|---|
| `w..f` | `[21, 30, 39, 50]` | `1+0, 2+0, 3+0, 4+2` |
| `w...` | `[21, 30, 39, 48]` | `1+0, 2+0, 3+0, 4+0` |
| `.` | `[9]` | `0=0` |
| `....` | `[9, 9, 9, 9]` | `0=0` each |
| `ws..` | `[21, 6, 69, 60]` | `1+0, 0-0, 7-0, 6-0` |
| `s...` | `[69, 60, 51, 42]` | `7-0, 6-0, 5-0, 4-0` |
| `f.ws` | `[11, 10, 21, 6]` | `0=2, 0=1, 1+0, 0-0` |
| `w.w.f...` | `[21, 30, 39, 48, 59, 67, 75, 12]` | `1+0, 2+0, 3+0, 4+0, 5+2, 6+1, 7+0, 0+0` |
| `..f` | `[9, 9, 11]` | fresh-run `0=0, 0=0, 0=2` |
| `w` + 16 `.` | `[21, 30, 39, 48, 57, 66, 75, 12, 21, 30, 39, 48, 57, 66, 75, 12, 21]` | two wraps around the ring |
| `wa.x` | `[21, 30, 39, 48]` | `a`, `x` are idle ticks |
| `w a.f` | `[21, 30, 39, 48, 59]` | space is an idle tick; one line/run |
| `123?` | `[9, 9, 9, 9]` | digits/`?` are idle ticks |
| `W..` | `[9, 9, 9]` | uppercase `W` is "other", not `w` |
| empty | `[]` | 0 runs in CoreText |

### GSUB-only control

`probe-gsub.ttf` maps inputs through `ccmp` to `gsub_*` marker glyphs
(ID 78 `gsub_w`, 79 `gsub_s`, 80 `gsub_f`, 81 `gsub_dot`, 82 `gsub_other`),
and would map any state glyph to 83 `gsub_marker` if it ran after `morx`.
Both engines applied GSUB:

| input | expected | HarfBuzz | CoreText |
|---|---|---|---|
| `w..f` | `[78, 81, 81, 80]` | `[78, 81, 81, 80]` PASS | `[78, 81, 81, 80]` PASS |
| `ws..` | `[78, 79, 81, 81]` | `[78, 79, 81, 81]` PASS | `[78, 79, 81, 81]` PASS |
| `123?` | `[82, 82, 82, 82]` | `[82, 82, 82, 82]` PASS | `[82, 82, 82, 82]` PASS |

HarfBuzz with `ccmp` disabled on the GSUB-only font returns the original input
glyphs `[1, 4, 4, 3]` for `w..f`, confirming the GSUB feature control works.

### GSUB + `morx` coexistence (precedence)

On `probe-morx-gsub.ttf`, both CoreText and HarfBuzz returned the `morx` state
glyphs for `w..f`, `ws..` and `123?`:

- `w..f`: HarfBuzz `[21, 30, 39, 50]`, CoreText `[21, 30, 39, 50]`; no
  `gsub_*` glyph appears (including no `gsub_marker` ID 83).
- `ws..`: both `[21, 6, 69, 60]`; no GSUB glyphs.
- `123?`: both `[9, 9, 9, 9]`; no GSUB glyphs.

So **CoreText and HarfBuzz both give `morx` precedence over GSUB** in this
font. HarfBuzz feature probes on the coexistence font (`ccmp=0`, `morx=0`,
`ccmp=1`, `morx=1`) all still returned `[21, 30, 39, 50]`; in this build the
`morx`/`ccmp` feature overrides did not switch the shaping path.

### Run state, reset and determinism

- HarfBuzz, same font object, separate buffers: `w` then `..` gives `[21]` then
  `[9, 9]`, whereas one buffer `w..` gives `[21, 30, 39]`. State resets at each
  shaping run; no state is stored in the font or between buffers.
- Three repeated shapes of `w..f`: HarfBuzz `[21, 30, 39, 50]` x3; CoreText
  `[21, 30, 39, 50]` x3.

## AAT format notes that mattered

- With fontTools there is no high-level `morx` builder; `build_morx.py` packs
  the table bytes directly from Apple's TrueType Reference Manual and wraps
  them in a plain `DefaultTable("morx")`.
- **Reserved states:** AAT state tables reserve state 0 (start of text) and
  state 1 (start of line). Putting model state 0 at AAT state 0 caused the
  first glyph to be classified from the wrong row in HarfBuzz (e.g. `.` and
  `a` at the start incorrectly advanced as if state `(0,-1,0)`). Fix: AAT state
  rows 0 and 1 both implement `(0,0,0)`, and model state `sid` lives in AAT
  state `2 + sid` (74 rows total).
- The contextual subtable uses coverage `0x00000001` (horizontal, ascending
  layout order, type 1), `subFeatureFlags = 1`, chain `defaultFlags = 1`, and
  `nFeatureEntries = 0` (no `feat` table). Both engines still enabled the chain
  by default.
- Class lookup is an AAT LookupTable format 8 (`firstGlyph=1`, 5 values:
  w→4, s→5, f→6, `.`→7, other→1). Predefined classes 0/1/2/3 are end-of-text,
  out-of-bounds, deleted, end-of-line.
- Entries are `(newState, flags=0, markIndex=0xFFFF, currentIndex=modelStateId)`.
  `newState` is the zero-based row index; `currentIndex` indexes the array of
  uint32 offsets at the substitution table base. Each of the 72 output states
  has one format-8 lookup mapping input glyph IDs `1..5` to state glyph `6+sid`.
  On the first glyph after the reserved-state fix, no `setMark`/`dontAdvance`
  flag is needed.

## Limits / what this does not establish

- **No editor test.** Only CoreText and HarfBuzz shaping were run (see the
  editor/shaper distinction above); ordinary-editor support is unverified.
- **Per-run state only.** State is reconstructed from the single run's glyph
  stream and resets at run boundaries (line breaks, separate paragraphs, or
  any editor reshaping split). There is no persistence across a fresh document
  or between separate buffers.
- **Finite toy state, not a game.** 72 states encode position on a ring,
  momentum, and a 3-tick cool-down; this is not DOOM state, E1M1, WAD data, or
  a renderer. A real engine would need far more state than 72 states and an
  output/rendering mechanism, and any plan relying on AAT `morx` would need
  Apple/HarfBuzz-capable editors plus a compatible non-AAT path for other
  editors to satisfy `PLAN.md`'s cross-engine requirement.
- **No persistence or feedback across edits.** As with GSUB computational
  fonts, the host re-shapes the text; the font cannot feed its state back into
  the application or mutate the backing text.
- **State is exposed as helper glyph IDs/outlines**, not as hidden text;
  editors may display or select it as glyphs.

## License

MIT. Copyright (c) 2026 Scott Ratchford. See `LICENSE`.
