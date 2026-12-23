# TickTags Prototype

Source-only OpenType experiment for the **“Keep a tag for every tick”** idea in [`PLAN.md`](../PLAN.md) and the Geist Proof notes in [`computational-fonts.md`](../computational-fonts.md).

The font gives every input character its own command tag, computes a small **synthetic** state left-to-right through helper glyphs, and exposes:

- an inspectable normalized glyph sequence: one `tag.<command>` per tick, followed by one `state.xXyYfF` glyph;
- a measurable run width that decodes to both the tick count and the final synthetic state;
- a `calt=0` baseline with ordinary glyphs and no tags or state.

This is a prototype of the mechanism, not a game. It contains no Doom engine, no map, no enemies, no WAD-derived data, and no scripted frames. The synthetic state is clearly labelled below and in the font metadata. The `oracle/` engine-reference work is separate and is not used here.

Original work is MIT licensed; see [`LICENSE`](LICENSE) (Copyright © 2026 Scott Ratchford).

## Quick start

Requirements: Python 3.10+ (tested with 3.15.3), the pinned packages in [`requirements.txt`](requirements.txt), and macOS with Swift/CoreText for the optional CoreText tests.

```sh
cd font_ticks
make test          # creates .venv if needed, builds, runs all tests
make build         # builds build/TickTags.ttf
make probe         # prints the HarfBuzz probe for w..f
```

`build/`, `.venv/` and `__pycache__/` are ignored by [`font_ticks/.gitignore`](.gitignore). The source tree has no font binaries; the TTF is always produced by the Python build script.

Equivalent direct commands without `make`:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m tickfont build --output build/TickTags.ttf
.venv/bin/python -m unittest discover -s tests -t . -v
```

## Input alphabet and synthetic state

Only six ASCII characters are commands. Every character is one tick, including `.`:

| Input | Command | Effect on synthetic state |
| --- | --- | --- |
| `w` | north | `y = min(3, y + 1)` |
| `s` | south | `y = max(0, y - 1)` |
| `a` | west | `x = max(0, x - 1)` |
| `d` | east | `x = min(3, x + 1)` |
| `f` | flag | `flag = flag XOR 1` |
| `.` | idle | state unchanged, but a tick still happens |

The state is a walker on a 4×4 grid plus one flag bit. Initial state is `(x=0, y=0, flag=0)`. There are 32 states. The state code is:

```text
code = 16*flag + 4*y + x        # 0..31
```

Examples:

| Text | Ticks | Normalized glyph sequence (HarfBuzz names) | Width | Final state |
| --- | ---: | --- | ---: | --- |
| `w..f` | 4 | `tag.w tag.idle tag.idle tag.f state.x0y1f1` | 2610 | `x=0 y=1 flag=1` (code 20) |
| `w.f` | 3 | `tag.w tag.idle tag.f state.x0y1f1` | 2010 | same state, one fewer tick |
| `w...f` | 5 | `tag.w tag.idle tag.idle tag.idle tag.f state.x0y1f1` | 3210 | same state, two extra ticks over `w.f` |
| `....` | 4 | `tag.idle tag.idle tag.idle tag.idle state.x0y0f0` | 2410 | unchanged, four ticks retained |
| `wasdf.` | 6 | `tag.w tag.a tag.s tag.d tag.f tag.idle state.x1y0f1` | 3780 | `x=1 y=0 flag=1` (code 17) |

`w..f` keeps both idle ticks as separate `tag.idle` glyphs. It is not collapsed to `w.f`: the tag count is four, the width difference is exactly 600 font units, and `width // 600` is 4 rather than 3.

### Width rule

For a non-empty command-only string shaped as one run:

```text
tick tag advance   = 600 font units
state glyph advance = 10 + 10 * state_code       # 10..320 units, strictly below 600
total width         = 600 * tick_count + state glyph advance
```

The two quantities can be read from total width alone:

```text
tick_count  = width // 600
state_code  = ((width % 600) - 10) // 10
```

For example, `w..f` has width `4*600 + (10 + 10*20) = 2610`; `w.f` has `3*600 + 210 = 2010`. Because the state advance is always below one tick advance, a dropped tick always lowers `width // 600` by one. The state glyph has zero ink; its advance is what makes the state measurable and inspectable. Width measurement remains harness/debug output, not an input path back into an editor run.

Empty text has width 0 and produces no glyphs. Spaces and unsupported characters are **run barriers** (see [Limits](#limits-and-non-claims)).

## How the font computes it

The font is a TTF with `cmap`, `glyf`, `hmtx`, `name`, `post` (format 2, glyph names retained), `GDEF`, and `GSUB`. There is no GPOS, no `fvar`, no COLR, no TrueType instruction logic, and no scripted state outside the text buffer. `calt` is the only feature, registered for `DFLT` and `latn`.

The `calt` feature has four top-level lookups, applied in order:

1. **`Init`** (multiple substitution, no IgnoreMarks): each base command glyph becomes `tag.<command> slot`. `slot` is a zero-advance, zero-ink helper declared as the **only GDEF mark** (class 3). Every final tag and state glyph is a GDEF base glyph.
2. **`Step`** (chained contextual, **`lookupflag IgnoreMarks`**): walks left to right over the command tags while ignoring the interleaved `slot` marks. It rewrites each `tag.<command>` into an intermediate `tick.<command>.sNN` annotated with the state after that tick, using the immediately preceding annotated tick as backtrack. The 32×6 state transitions are compiled as 192 contextual rules plus 6 run-start fallback rules. Slot marks are skipped, not matched.
3. **`Finalize`** (chained contextual, **`lookupflag IgnoreMarks`**): lookahead over the intermediate tick glyphs, still skipping `slot` marks, distinguishes non-last from last ticks. Non-last ticks become plain `tag.<command>`; the last tick becomes `tag.<command> state.xXyYfF`. The single final state glyph is emitted only here.
4. **`Cleanup`** (ligature, deliberately **no IgnoreMarks**): ligates every `tag.<command> slot` pair and `state.* slot` pair to remove the helper marks. The final buffer is exactly one command tag per tick, then one final state glyph.

So the helpers are visible in intermediate glyph IDs and are skipped by the two `IgnoreMarks` passes, but never remain in the final normalized sequence.

Font inventory and table facts (built output):

- 239 glyphs: 8 base/space/`.notdef`, 6 final tags, 6×32 = 192 intermediate tick glyphs, 32 final state glyphs, 1 `slot` mark.
- 208 GSUB lookups total: 198 single, 7 multiple, 2 chained-contextual, 1 ligature. Only the four `Init`, `Step`, `Finalize`, `Cleanup` lookups are referenced by `calt`; the others are nested helpers.
- GDEF has exactly one mark glyph: `slot`. Only `Step` and `Finalize` have the `IgnoreMarks` flag (`0x0008`).
- `post` format 2.0 keeps glyph names, so `tag.idle`, `tick.w.s04`, `state.x0y1f1`, etc. are inspectable in shaping output.
- With `calt=0`, the cmap glyphs (`w`, `a`, `s`, `d`, `f`, `period`) pass through with width `600 × characters`; there are no `tag.*` or `state.*` glyphs.

## Interfaces

### Build and command-line probe

```sh
.venv/bin/python -m tickfont build --output build/TickTags.ttf
.venv/bin/python -m tickfont probe w..f --font build/TickTags.ttf
.venv/bin/python -m tickfont probe w..f --font build/TickTags.ttf --json
.venv/bin/python -m tickfont probe w..f --font build/TickTags.ttf --calt 0 --json
```

`probe` shapes one LTR `Latn`/`en` run with HarfBuzz at units-per-em scale and prints glyph names, cluster indices, advances, total width, decoded tick count/state, and the width-only decode. `--json` returns the full machine-readable record (`result.glyphs`, `normalized.*`). With `--calt 0`, the raw baseline is returned and no normalized decode is attempted.

Builds are reproducible: timestamps are fixed, glyph/lookup order is deterministic, and two builds under different `PYTHONHASHSEED` values are byte-identical.

### Python library

From `tickfont`:

- `tickfont.model`: pure reference model. `State`, `step(state, ch)`, `walk(text)`, `expected_glyph_names(text)`, `pack_width(n, state)`, `unpack_width(width)`, `COMMANDS`, constants.
- `tickfont.build_font.build_font(output_path) -> Path`; `build_feature_source()` returns the generated feature text; `sha256_file(path)`.
- `tickfont.shape.shape_file(font_path, text, features=None) -> ShapeResult` and `shape_data(font_bytes, text, features=None)` use `uharfbuzz`/HarfBuzz `hb_shape`.
  - `ShapeResult` fields: `text`, `glyphs` (tuple of `ShapedGlyph(glyph_id, name, cluster, advance, x_offset, y_offset)`), `width`, `features`; `.names`.
  - Features are OpenType tags and integer values, e.g. `{"calt": 1}` or `{"calt": 0}`.
- `tickfont.shape.decode_normalized(result) -> dict` validates and decodes a `calt`-on result into:
  - `ticks`, `tick_count`, `tick_tags`, `normalized_glyphs`;
  - `state` (`x`, `y`, `flag`, `code`, `glyph`, `advance`);
  - `width`, `width_tick_count`, `width_state`, `width_matches_state`, `clusters`.
  It raises `ValueError` if the glyph sequence, advances, clusters, width or state glyph do not satisfy the contract (including for a `calt=0` result).
- `tickfont.shape.hb_version()` returns the underlying HarfBuzz version string.

The probe deliberately shapes one explicit LTR Latin/English run on a fresh `hb.Buffer` per call. That is the shaper-level “fresh document” in the automated tests.

### CoreText helper

[`tools/coretext_shape.swift`](tools/coretext_shape.swift) is a small system-CoreText probe, not an editor test. Build and run it with a JSON request on stdin:

```sh
swiftc -O tools/coretext_shape.swift -o build/coretext_shape
build/coretext_shape <<'JSON'
{"font":"/absolute/path/to/font_ticks/build/TickTags.ttf",
 "cases":[{"id":"plan","text":"w..f"}]}
JSON
```

Response shape:

```json
{
  "osVersion": "…",
  "fontSize": 1000.0,
  "cases": [
    {
      "id": "plan",
      "text": "w..f",
      "width": 2610.0,
      "runs": [
        {
          "fontName": "TickTagsPrototype-Regular",
          "glyphs": [13, 11, 11, 10, 226],
          "advances": [600.0, 600.0, 600.0, 600.0, 210.0],
          "positions": [0.0, 600.0, 1200.0, 1800.0, 2400.0],
          "clusters": [0, 1, 2, 3, 3],
          "advanceWidth": 2610.0
        }
      ]
    }
  ]
}
```

Glyph IDs are font glyph IDs (map them through the TTF glyph order for names). At size 1000 points, one point equals one font unit for this 1000-UPM font. Each request case constructs a fresh `CTFont` and `CTLine`; `tests/test_coretext.py` verifies one run, the `TickTagsPrototype-Regular` font, glyph IDs/names, advances, positions, clusters and width against HarfBuzz and the reference model.

### Test fixtures

- [`tests/cases.json`](tests/cases.json): 14 explicit inputs (empty, single idle, `w..f`, `w.f`, `w...f`, clamps, flag toggles, mixed strings) with expected tick count, state, width and normalized glyph sequence.
- [`tests/fresh_text_cases.json`](tests/fresh_text_cases.json): fresh-document inputs. Each case shapes a `prequel` first, then retypes a sequence of prefixes or pastes the target into a new buffer. The `w..f` retype case records widths `[650, 1250, 1850, 2610]`; the two intermediate idle ticks each add 600 units while the state remains `state.x0y1f0`. A separate edit case types `w.d`, replaces it with `w.`, then finishes `w..f`. Equivalent retype and paste inputs are asserted to produce identical results.

## Automated tests and last local results

Run all tests:

```sh
make test
# or
.venv/bin/python -m unittest discover -s tests -t . -v
```

Individual groups:

```sh
.venv/bin/python -m unittest tests.test_model -v
.venv/bin/python -m unittest tests.test_harfbuzz -v
.venv/bin/python -m unittest tests.test_coretext -v
.venv/bin/python -m unittest tests.test_tooling -v
```

Last verified in this workspace (macOS 27.3 arm64, Python 3.15.3, fontTools 4.60.1, uharfbuzz 0.52.0 with HarfBuzz 12.1.0, Apple Swift 6.4.4):

```text
Ran 24 tests in 1.248s
OK
```

| Group | Tests | Result |
| --- | ---: | --- |
| `tests.test_model` | 9 | all pass |
| `tests.test_harfbuzz` | 10 | all pass; 14 fixture cases, all 32 synthetic states, `calt=0` baseline, 150 random strings, an 801-tick run, 6 fresh retype/paste cases |
| `tests.test_coretext` | 2 | all pass on this macOS host; 14 fixture cases plus 6 fresh retype/paste cases; no skips |
| `tests.test_tooling` | 3 | all pass; byte-identical clean builds under two `PYTHONHASHSEED` values and CLI JSON checks |

Deterministic build on the verified run:

```text
built build/TickTags.ttf sha256=3b1b6ac1408310317d943109fe269c3d13a895644b2de88f6bccce2cae3f59f6
```

Useful direct probes:

```sh
.venv/bin/python -m tickfont probe w..f --font build/TickTags.ttf
.venv/bin/python -m tickfont probe w.f  --font build/TickTags.ttf
.venv/bin/python -m tickfont probe w..f --font build/TickTags.ttf --calt 0
```

Expected `w..f` probe (HarfBuzz):

```text
tag.w        cluster=0 advance=600
tag.idle     cluster=1 advance=600
tag.idle     cluster=2 advance=600
tag.f        cluster=3 advance=600
state.x0y1f1 cluster=3 advance=210
width: 2610 font units
tick_count: 4 ('w..f')
state: x=0 y=1 flag=1 (code 20, state.x0y1f1)
width decodes to: ticks=4 state=state.x0y1f1
```

The test suite does not use a standalone `hb-shape` binary. The HarfBuzz results come from `uharfbuzz` 0.52.0, which links HarfBuzz 12.1.0 (`hb.version_string()` reports `12.1.0`). The CoreText tests compile and call `tools/coretext_shape.swift`; the font was accepted by both engines.

## Shaper results vs. editor behavior

What the automated tests establish:

- HarfBuzz `hb_shape` and macOS CoreText, given this font and one explicit LTR run, return the same normalized glyph sequences, advances, clusters and widths for all fixture and fresh-text inputs.
- Fresh buffers in the shaping engine are pure functions of the text. Shaping a prequel, then typing prefixes in new buffers, produces the same final result as pasting the same target text into a new buffer. `calt=0` returns the ordinary baseline.
- The width rule and glyph sequence can be inspected programmatically, and `w..f` retains both idle ticks in both engines tested.

What the automated tests do **not** establish (editor behavior):

- How any actual text editor itemizes the string into shaping runs. Script changes, style spans, fallback, spellcheck/autocorrect, IME composition, line breaking, or `contenteditable` structure can split runs or feed different text to the shaper. Because `Step` falls back to the initial state at a run start, a split run would restart the synthetic state and emit another state glyph.
- Caret movement, selection, wrapping, scrolling, clipboard/copy, undo, incremental relayout, font caching, accessibility or textarea `value`. An editor's text value remains the original characters; shaped glyph IDs are not clipboard text.
- Browser, TextEdit, Pages, Word, VS Code or any specific editor. No GUI editor was automated here. The CoreText helper is the system shaper API, not an editor harness.
- Width rounding at arbitrary CSS/editor font sizes, subpixel advances, or measuring editor line width from the DOM. The tests shape at units-per-em / 1000-point scale where advances are exact integers.
- Cross-platform behavior of CoreText alternatives (DirectWrite, Skia, browser shapers). Only HarfBuzz and this macOS CoreText host were tested.

[`demo/probe.html`](demo/probe.html) is an optional **manual** observation page: serve `font_ticks/` over HTTP (for example `python3 -m http.server 8000` and open `http://localhost:8000/demo/probe.html`), type or paste commands, and compare the browser's canvas width decode with the displayed reference sequence. It is not part of the automated suite and makes no claim about the host textarea's caret/layout behavior.

For a real editor check, use a fresh document, set the font to “TickTags Prototype”, type `w..f` and `w.f`, then create another fresh document (or clear the buffer), retype or paste `w..f`, and compare displayed width, caret position and copy/paste text. Record the editor name/version and any run splits or dropped ticks. A width equal to 2610 font units at a known font size is the positive signal; a smaller tick count or repeated final state glyphs indicates a run split or dropped input.

## Limits and non-claims

- **Synthetic, not a game.** The stretch feature is simple state feedback for the per-tick immutable history: each final tick keeps its own `tag.*` glyph, and the final `state.xXyYfF` glyph plus the width remainder expose the synthetic state. There are no enemies, map, renderer, scripted frames or gameplay claims. No engine output or WAD data was consulted for this prototype.
- **Immutable per tick, but not persistent across edits.** A shaped run keeps one tag per input tick through every pass; intermediate `tick.*` annotations are replaced by plain final tags that are never collapsed or merged. Re-shaping or editing re-runs the computation from the current text. There is no storage across separate shaping runs, and width-decode code is outside the font.
- **Run boundaries.** Spaces and unsupported characters are not commands. They pass through (space with advance 600; unknown characters via `.notdef`) and break state accumulation. For example, `w.. f` normalizes to `tag.w tag.idle tag.idle state.x0y1f0 space tag.f state.x0y0f1`, width 3220. The single-run width formula applies only to non-empty command-only runs.
- **Finite synthetic state.** Only 32 states and six commands are compiled. The implementation is a lookup table, not a general-purpose programming environment.
- **Scope of the font formats.** Only standard OpenType GSUB/GDEF is used; Graphite, Apple `morx`, COLR, variable fonts, and HarfBuzz Wasm are out of scope. The prototype has not been tested in Windows/Linux shapers, AAT-only stacks, or a shipping editor.
- **Source-only.** No font binary is part of the source tree; `build/TickTags.ttf` is generated and ignored. No GitHub Actions workflow or git/index modification is included.

## Files

```text
font_ticks/
  LICENSE                       MIT, Copyright (c) 2026 Scott Ratchford
  Makefile                      venv, build, test, probe, clean targets
  README.md                     this document
  requirements.txt              pinned fontTools and uharfbuzz
  .gitignore                    ignores .venv/, build/, caches
  tickfont/
    __init__.py
    __main__.py                 python -m tickfont build|probe
    model.py                    command alphabet, synthetic state, width rules
    build_font.py               outlines, generated feature text, deterministic TTF build
    shape.py                    HarfBuzz shaping + normalized decode interface
  tools/
    coretext_shape.swift        system CoreText shaping probe (JSON stdin/stdout)
  tests/
    cases.json                  14 explicit fixture inputs and expected outputs
    fresh_text_cases.json       fresh-buffer retype/paste-equivalent inputs
    support.py                  shared fixture and build helpers
    test_model.py               reference model and fixture checks
    test_harfbuzz.py            HarfBuzz shape/decode/fresh-text/table checks
    test_coretext.py            CoreText vs HarfBuzz vs model checks (macOS)
    test_tooling.py             reproducible builds and CLI checks
  demo/
    probe.html                  optional manual browser probe (not automated)
```
