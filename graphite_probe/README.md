# Graphite Tick Probe

Source-only probe for the **Graphite arithmetic alternative** in [`PLAN.md`](../PLAN.md) and [`RESEARCH.md`](../RESEARCH.md): can ordinary Graphite rules do useful signed tick arithmetic, and does the same font switch to a standard GSUB control in a shaper without Graphite?

The answer established here is **yes for both, at shaper level, with an important compatibility limit**:

1. Ordinary Graphite positioning rules with user-defined slot attributes compute a signed recurrence (velocity clamp, reversal, idle ticks, signed position) and expose the state after every tick through per-glyph advances.
2. One TTF contains both the Graphite tables and a GSUB `calt` control. A HarfBuzz build with Graphite2 selects Graphite by default or when forced (`graphite2`); the same binary forced to `ot`, and a Graphite-less `uharfbuzz` wheel, both skip the Graphite tables and run the GSUB control instead.
3. Most ordinary editors and browsers do not ship a Graphite shaper; they will take the GSUB control path, **not** the arithmetic path. The control is a static `control.*` mapping, not an arithmetic fallback.

This is a synthetic recurrence probe, not a game, not DOOM, and not a scripted frame. It uses no WAD, engine, oracle, or other project directory. Original work is MIT licensed; see [`LICENSE`](LICENSE) (Copyright © 2026 Scott Ratchford).

## Result at a glance

For `w..f` on the same built font:

| Shaper path | Glyphs | Per-glyph advances | Width | What it means |
| --- | --- | --- | ---: | --- |
| Graphite (`hb_pick … graphite2`, `auto`, or `gr2fonttest`) | `w period period f` | `1607, 1707, 1807, 1703` | 6824 | Graphite arithmetic: states `(p,v)` after each tick are `(2,2) (4,2) (6,2) (4,-2)` |
| GSUB control (`hb_pick … ot`, `uharfbuzz` wheel) | `control.w control.idle control.idle control.f` | `600, 600, 600, 600` | 2400 | Static OpenType control mapping; no recurrence |
| Baseline (`calc=off` in Graphite, or `calt=0` in OT) | `w period period f` | `600, 600, 600, 600` | 2400 | Base font, feature disabled |

`w.f` distinguishes the two arithmetic shapes:

| Text | Graphite states after each tick | Graphite advances | Graphite width | GSUB control width |
| --- | --- | --- | ---: | ---: |
| `w.f` | `(2,2) (4,2) (2,-2)` | `1607, 1707, 1603` | 4917 | 1800 |
| `w..f` | `(2,2) (4,2) (6,2) (4,-2)` | `1607, 1707, 1807, 1703` | 6824 | 2400 |

Both idle ticks in `w..f` are real ticks: each retains velocity `+2` long enough to advance position by `+2`, and the later `f` reversal sees the resulting different position. The Graphite width difference is 1907 units, not zero.

More signed examples (Graphite path; all match both HarfBuzz+Graphite2 and standalone Graphite2 `gr2fonttest`):

| Text | Decoded `(p, v)` after each tick | Per-glyph advances | Total width |
| --- | --- | --- | ---: |
| `wwww` | `(2,2) (6,4) (11,5) (16,5)` | `1607, 1809, 2060, 2310` | 7786 |
| `ssss` | `(-2,-2) (-6,-4) (-11,-5) (-16,-5)` | `1403, 1201, 950, 700` | 4254 |
| `ssssssss` | reaches `(-36,-5)` | `1403, 1201, 950, 700, 450, 200, -50, -300` | 4554 |
| `wf` | `(2,2) (0,-2)` | `1607, 1503` | 3110 |
| `wfd` | `(2,2) (0,-2) (1,1)` | `1607, 1503, 1556` | 4666 |
| `wwf.` | `(2,2) (6,4) (2,-4) (-2,-4)` | `1607, 1809, 1601, 1401` | 6418 |

`ssssssss` demonstrates signed negative per-glyph advances (`-50`, `-300`) while its total width remains positive; the decoded states are still exact.

## The synthetic recurrence

Input alphabet: `w a s d f .`. Each character is one tick. Initial state is `(position=0, velocity=0)`.

| Input | Velocity rule |
| --- | --- |
| `w` | `v = clamp(v + 2, -5, 5)` |
| `s` | `v = clamp(v - 2, -5, 5)` |
| `d` | `v = clamp(v + 3, -5, 5)` |
| `a` | `v = clamp(v - 3, -5, 5)` |
| `f` | `v = -v` (reverse, then move) |
| `.` | `v = v` (idle, then still move) |

Every tick then applies `position = position + velocity`. Thus idle ticks and reversal ticks still affect position. A space or unsupported glyph ends the current run and resets the recurrence for the next command glyph.

Each command glyph's advance packs the state after its tick:

```text
advance = 1500 + 50 * position + velocity + 5
```

Decoding uses nearest-50 rounding:

```text
x = advance - 1500 - 5
position = (x + 25) // 50
velocity = x - 50 * position
```

The `+5` keeps the velocity remainder in `[0, 10]`; position may be negative. The encoded advance is always unambiguous for `velocity ∈ [-5, 5]` because intervals are 50 units apart and only 11 units wide. The total run width is the sum of per-glyph advances; with this recurrence there is no separate tick-count floor formula, but advancing the text advances every per-tick state and total width.

## Source layout in the font

[`graphite/tick_recurrence.gdl`](graphite/tick_recurrence.gdl) is the complete Graphite source. It has one boolean-valued feature `calc` (id `"calc"`, default `on`) and four positioning passes:

1. **Pass 1** initializes every command slot from its glyph attribute `impulse`: `vel = impulse; posn = impulse;`. This is the first-tick state for a run.
2. **Pass 2** updates velocity from the immediately preceding command slot (`@1.vel`) using `clsThrust` (add impulse + clamp with `min`/`max`) and `gF` (`vel = -@1.vel`). The pre-context `clsCmd _` makes the rule fail at a run start or after a barrier.
3. **Pass 3** accumulates position: `clsCmd { posn = @1.posn + vel; } / clsCmd _;`. This reads the updated velocity and the preceding updated position, left to right.
4. **Pass 4** writes `advance.x = (1500 + posn * 50 + vel + 5) * 1m;` on every command slot, making the arithmetic observable through normal glyph advances.

The `* 1m` suffix only marks the value as scaled for the compiler; `MUnits` is the default 1000, so the numeric value is unchanged and grcompiler emits no scaled-number warning.

The Graphite compiler emits `Silf` (4.0), `Glat`, `Gloc`, `Feat` (2.0) and `Sill` (1.0). The built TTF also keeps the fontTools-generated `GSUB` table. The full table list is:

```text
Feat Glat Gloc GSUB GlyphOrder OS/2 Silf Sill cmap glyf head hhea hmtx loca maxp name post
```

There is no GPOS, `morx`, `fvar`, or color table. The font has 14 glyphs: bases `.notdef space period w a s d f`, and control glyphs `control.w control.a control.s control.d control.f control.idle`. `post` format 2 preserves glyph names. Base `hmtx` advances are all 600; Graphite pass 4 changes advances only during shaping.

### GSUB control path

The base TTF defines a single GSUB lookup under `calt` (registered for `DFLT` and `latn`):

```text
sub w by control.w;  sub a by control.a;  sub s by control.s;
sub d by control.d;  sub f by control.f;  sub period by control.idle;
```

Space and other non-command glyphs are untouched. All control glyphs have advance 600 and the same visible block letterform as their base glyph. This path is intentionally a **static control** that makes the shaper's path choice visible; it does not compute arithmetic, velocity, or position.

The two features live in separate namespaces:

- `calc=off` disables Graphite positioning (base glyphs, 600 units). `calt=0` has no effect on a Graphite shaper, because GSUB is not run on that path.
- `calt=0` disables GSUB control mapping (base glyphs, 600 units). `calc=off` has no effect on an OT/uharfbuzz shaper, because Graphite is absent.

## Reproducible toolchain (temporary, no global installs)

No Graphite tools were installed globally and no tool binaries are checked in. The pinned toolchain can be built from source inside any caller-supplied temporary directory:

```sh
cd graphite_probe
export GRAPHITE_TOOLCHAIN=/path/inside/approved/temp/graphite_toolchain
tools/bootstrap_toolchain.sh
```

The script creates a toolchain-local Python venv for `cmake==3.31.6`, builds ICU 78.1 from a SHA-256-checked GitHub source tarball into `$GRAPHITE_TOOLCHAIN/icu`, clones pinned tags into `$GRAPHITE_TOOLCHAIN/src`, and builds everything under `$GRAPHITE_TOOLCHAIN`. It does not use Homebrew installs, system package managers, `/usr/local`, or any shared system library paths.

Pinned inputs:

| Component | Version / commit | Source |
| --- | --- | --- |
| cmake | 3.31.6 (toolchain venv) | PyPI wheel |
| ICU | 78.1; tarball SHA-256 `6217f58ca39b23127605cfc6c7e0d3475fe4b0d63157011383d716cb41617886` | `unicode-org/icu` release 78.1 |
| grcompiler | v5.2.1, `0f3b355a25b67d4a2d6ad9a926f53b6cb7087c18` | `silnrsi/grcompiler` |
| graphite2 | 1.3.15, `ca8d821e60a15b6c24e404c9086992c975d8e1cf` | `silnrsi/graphite` |
| HarfBuzz | 12.1.0, `a790c38b782f9d8e6f0299d2837229e5726fc669` | `harfbuzz/harfbuzz` |

grcompiler 5.2.1 calls `FetchContent_Declare(icu URL ${ICU_URL})` even when using a local ICU, which newer CMake rejects because the URL is empty. The bootstrap script guards that line in the temporary source checkout before configuring; no compiler source is modified in the project tree.

Outputs used by the tests:

```text
$GRAPHITE_TOOLCHAIN/grcompiler/bin/grcompiler         grcompiler 5.2.1
$GRAPHITE_TOOLCHAIN/grcompiler/bin/gdlpp              preprocessor
$GRAPHITE_TOOLCHAIN/grcompiler/share/grcompiler/stddef.gdh
$GRAPHITE_TOOLCHAIN/graphite2-build/gr2fonttest/gr2fonttest   Graphite2 1.3.15
$GRAPHITE_TOOLCHAIN/hb_pick                           HarfBuzz 12.1.0 + Graphite2 shaper helper
$GRAPHITE_TOOLCHAIN/icu/lib                           ICU 78.1 (DYLD/LD_LIBRARY_PATH for grcompiler)
$GRAPHITE_TOOLCHAIN/env.sh                            environment helper
```

`hb_pick` is compiled from [`tools/hb_pick.c`](tools/hb_pick.c). It links a static HarfBuzz built with `HB_HAVE_GRAPHITE2=ON` and no CoreText/Freetype/GLib/ICU shaper dependencies. Its shaper list is `["graphite2","ot","fallback"]`. HarfBuzz's `auto` selection uses its own order, which chooses `graphite2` for this font.

A clean bootstrap from an empty temporary directory was verified in 55 seconds on this host. The project-local Python environment uses `requirements.txt` (`fonttools==4.60.1`, `uharfbuzz==0.52.0`). `uharfbuzz`'s bundled HarfBuzz reports shapers `["ot","coretext","fallback"]` and no `graphite2`, so it serves as an independent Graphite-less shaper probe.

## Build and interfaces

```sh
export GRAPHITE_TOOLCHAIN=/path/inside/approved/temp/graphite_toolchain
make test          # builds the font and runs all 27 tests
make build         # writes build/GraphiteTickProbe.ttf
make test-model    # reference model only; no toolchain needed
make probe         # JSON probe of w..f with Graphite2
```

Direct commands:

```sh
.venv/bin/python -m tickprobe build --toolchain "$GRAPHITE_TOOLCHAIN" \
    --output build/GraphiteTickProbe.ttf
.venv/bin/python -m tickprobe probe w..f --shaper graphite2
.venv/bin/python -m tickprobe probe w..f --shaper ot
.venv/bin/python -m tickprobe probe w..f --shaper auto
.venv/bin/python -m tickprobe probe w..f --shaper uharfbuzz
.venv/bin/python -m tickprobe probe w..f --shaper graphite2 --feature calc=off
.venv/bin/python -m tickprobe probe w..f --shaper ot --feature calt=0
```

`probe` accepts `--json` for the complete object: requested shaper, shaper family/version, available shaper list, features, selected path (`graphite-arithmetic`, `gsub-control`, `baseline`, `empty`, or `other`), glyph list with names/clusters/advances/offsets, width, and decoded states when the arithmetic path ran.

The build writes only to the ignored `build/` directory (or a caller-specified output path). Builds are reproducible: two clean builds under different `PYTHONHASHSEED` values are byte-identical. On the verified build:

```text
built build/GraphiteTickProbe.ttf sha256=62597128e5b9d176694b0970a9326560301165f8615507511a40423eb44f5cba
```

### Python interfaces

- `tickprobe.model`: `State`, `step`, `walk`, `walk_runs`, `encode_advance`, `decode_advance`, `decode_advances`, `expected_glyph_names`, `expected_graphite_layout`, `expected_control_layout`, `expected_total_width`, `expected_control_width`; constants `UPM`, `TICK_ADVANCE`, `VMAX`, `PSCALE`, `ADV_BASE`, `V_OFFSET`, `BASE_GLYPHS`, `CONTROL_GLYPHS`.
- `tickprobe.build_font.build_font(output_path, toolchain=None) -> Path`, `build_base_font_bytes()`, `sha256_file(path)`.
- `tickprobe.toolchain.Toolchain.from_root(root=None)` resolves `GRAPHITE_TOOLCHAIN` (or a supplied path/Toolchain) and checks all required tools; `ToolchainError` explains what is missing.
- `tickprobe.shape`: `ProbeResult`, `ShapedGlyph`, and the shaper wrappers:
  - `shape_hb_pick(font_path, text, shaper="graphite2", toolchain=None, features=None)` — shaper is `graphite2`, `ot`, or `auto`; features are HarfBuzz strings such as `calc=off`, `calt=0`.
  - `shape_uharfbuzz(font_path, text, features=None)` — Graphite-less uharfbuzz/HarfBuzz; features may be HarfBuzz strings or a dict.
  - `shape_gr2fonttest(font_path, text, toolchain=None, features=None)` — standalone Graphite2 engine; parses its position table and derives per-glyph advances from positions and total advance width.
  - `classify_result(result)`, `decode_graphite_result(result)`, `decode_control_result(result)`, `uharfbuzz_available_shapers()`, `hb_pick_available_shapers(toolchain=None)`.
- `tickprobe.__main__`: `python -m tickprobe build|probe`.

`ProbeResult` exposes `text`, `requested_shaper`, `shaper_family`, `glyphs`, `width`, `features`, `engine_version`, `available_shapers`, and convenience properties `.names`, `.advances`, `.clusters`.

### Raw probe examples

`hb_pick` on the Graphite path:

```json
{"requested_shaper":"graphite2","shaped":true,"hb_version":"12.1.0","upem":1000,
 "glyphs":[
  {"gid":3,"name":"w","cluster":0,"advance":1607,"x_offset":0,"y_offset":0},
  {"gid":2,"name":"period","cluster":1,"advance":1707,"x_offset":0,"y_offset":0},
  {"gid":2,"name":"period","cluster":2,"advance":1807,"x_offset":0,"y_offset":0},
  {"gid":7,"name":"f","cluster":3,"advance":1703,"x_offset":0,"y_offset":0}],
 "width":6824}
```

The same `hb_pick` and same font with shaper `ot`:

```json
{"requested_shaper":"ot","shaped":true,"hb_version":"12.1.0","upem":1000,
 "glyphs":[
  {"gid":8,"name":"control.w","cluster":0,"advance":600,"x_offset":0,"y_offset":0},
  {"gid":13,"name":"control.idle","cluster":1,"advance":600,"x_offset":0,"y_offset":0},
  {"gid":13,"name":"control.idle","cluster":2,"advance":600,"x_offset":0,"y_offset":0},
  {"gid":12,"name":"control.f","cluster":3,"advance":600,"x_offset":0,"y_offset":0}],
 "width":2400}
```

Standalone `gr2fonttest -pt 1000 build/GraphiteTickProbe.ttf w..f`:

```text
pos  gid   attach       x      y  ins bw  chars     Unicode
00     3  -1@0,0      0.0    0.0   1  30   0  0       77   77
01     2  -1@0,0   1607.0    0.0   1  30   1  1       2e   2e
02     2  -1@0,0   3314.0    0.0   1  30   2  2       2e   2e
03     7  -1@0,0   5121.0    0.0   1  30   3  3       66   66
Advance width = 6824.0
```

Per-glyph advances in the test parser are the position differences plus `6824 - 5121 = 1703`.

## Tests and exact results

Final local run (macOS 27.3 arm64; Python 3.15.3; fontTools 4.60.1; uharfbuzz 0.52.0 with HarfBuzz 12.1.0; Apple Clang 21; temporary toolchain built by the script above):

```sh
cd graphite_probe
export GRAPHITE_TOOLCHAIN=/path/inside/approved/temp/graphite_toolchain
make clean && make test
```

Result:

```text
built build/GraphiteTickProbe.ttf sha256=62597128e5b9d176694b0970a9326560301165f8615507511a40423eb44f5cba
Ran 27 tests in 1.342s
OK
```

| Group | Tests | What passed |
| --- | ---: | --- |
| `tests.test_graphite` | 9 | HarfBuzz+Graphite2, standalone `gr2fonttest`, 20 fixture cases, 40 random command strings, 200-tick bounded `wf…` run, feature controls, fresh retype/paste, and the negative-origin limitation below |
| `tests.test_model` | 8 | Pure reference recurrence, encode/decode round trip for positions ±40 and velocities −5…+5, barrier resets, fixtures and fresh prefixes |
| `tests.test_switch` | 6 | Same font under `graphite2` vs `ot` vs `auto` in one HB binary; `uharfbuzz` (no Graphite) → static GSUB control; feature namespaces; all fixtures; fresh retype/paste on both paths; space barrier |
| `tests.test_tooling` | 4 | Byte-identical clean builds under two `PYTHONHASHSEED` values; CLI JSON for all three shaper paths and feature-off baselines; table/metadata checks; no binary artifacts in the source tree |

The source-tree check confirms that only source/text files are present outside `.venv/` and `build/`; generated `.ttf`, tool binaries, and `.a` libraries are absent.

### Fresh-text retype/paste-equivalent inputs

[`tests/fresh_cases.json`](tests/fresh_cases.json) has 6 cases: the `w..f` retype/paste pair, an edit case that types `w.d`, deletes the `d` to leave `w.`, then finishes `w..f` (with its paste partner), and a negative `ssss` retype/paste pair. Every case shapes a `prequel` first, then shapes prefixes in new processes/buffers or pastes the target into a fresh buffer. For the plan example:

```text
Graphite prefixes:   w        w.            w..                  w..f
Graphite states:     (2,2)    (2,2)(4,2)    (2,2)(4,2)(6,2)      (2,2)(4,2)(6,2)(4,-2)
Graphite widths:     1607     3314          5121                 6824
GSUB control widths: 600      1200          1800                 2400
```

The final retype result, the pasted result, and a direct fresh shape are identical byte-for-byte at the `ProbeResult` level on each path, and differ between the Graphite and GSUB paths as expected. Like all tests here, this is a shaper-level fresh-buffer check, not an editor guarantee.

## Limitations and failure modes

1. **Graphite requires a Graphite shaper.** HarfBuzz wheels usually do not include Graphite2 (this `uharfbuzz` build does not), browsers generally lack Graphite, and CoreText was not built or tested with it. In those environments this font yields the static `control.*` GSUB path or baseline behavior, never the arithmetic path. A font alone cannot make an ordinary editor run Graphite.
2. **The GSUB control is not arithmetic.** It maps each command to a fixed `control.*` glyph with advance 600. It does not carry state and does not approximate the recurrence. It is a path indicator/control, not a fallback implementation of the probe.
3. **Negative cumulative origins diverge in HarfBuzz's Graphite2 shim.** Raw Graphite2 (`gr2fonttest`) continues to return the model's signed arithmetic with negative positions. For example, 14 consecutive `s` ticks give model/raw-Graphite width `-2496` with last advance `-1800`; the same font through HarfBuzz's `graphite2` shaper reports width `-3192` and adjusts glyph advances/offsets once the cluster origin crosses below zero (20 ticks: model/raw `-18546`, HarfBuzz `-69968`). The tests deliberately keep every fixture's cumulative origin non-negative (the longest pure-negative fixture, 8 `s` ticks, ends at total width `4554` and per-glyph origin `4854`). Treat the probe as reliable only while cumulative origins and total advances stay non-negative in HarfBuzz's Graphite2 shaper; `test_known_negative_origin_limitation_documented` pins this behavior for Graphite2 1.3.15 / HarfBuzz 12.1.0.
4. **32-bit VM, 16-bit slot state.** Graphite2's VM stack values are 32-bit signed (`Machine.h` `typedef int32 stack_t`); add/sub/mul use 32-bit wrapping (`opcodes.h` `binop`), division is signed truncation and aborts on zero or `INT32_MIN / -1`, and only 32-bit integers/no floats are available in GDL. In Graphite2 1.3.15 the per-slot user attributes (`Slot::m_userAttr`) and the `setAttr` value parameter are 16-bit, so this probe's `posn`, `vel`, and `advance.x` are limited to the signed 16-bit range even though intermediate expressions are 32-bit. The fixture states and advances are far inside that range; overflow/truncation at the 16-bit boundary was not tested.
5. **Finite rules, not a general interpreter.** The recurrence is compiled into four positioning passes and five rule forms. It cannot branch on arbitrary memory, read external data, or keep state between shaping runs. A space, unsupported glyph, or shaper run boundary resets the run. There is no persistent map, enemy, or frame state; no gameplay claim is made.
6. **Per-tick state is only an advance.** The probe exposes arithmetic as glyph positions/advances and glyph names. User attributes are private to shaping and are not accessible to an editor's text model, clipboard, DOM, or caret logic. The GSUB path cannot read Graphite user attributes; conversion from the arithmetic output into real engine state would remain harness work outside the font.
7. **Format/length limits.** This uses Graphite2's `Silf` 4.0 output and requires a Graphite2-compatible engine. The tests cover 20 fixture cases, 40 random strings up to 24 ticks, and a bounded 200-tick `wf` run; they do not establish arbitrary-length behavior, Windows/Linux shapers, or any editor's wrapping/caret/IME behavior. No CoreText test was performed for this probe.
8. **Same visible base glyphs on two paths.** Graphite arithmetic leaves base glyph names (`w period period f`) and changes advances; the GSUB control leaves `control.*` names and fixed 600 advances. A tool that strips glyph names or ignores advances could make the paths look similar; the automated tests inspect both names and advances.

## Source documentation and code references

The toolchain's own documentation and source were used to design the probe; no documentation is vendored here.

- GDL documentation (`grcompiler` v5.2.1, `doc/GDL.pdf`):
  - §3.6 Feature Table — feature declarations, settings and defaults (`calc`).
  - §4.1.6 Passes, §4.1.7 Rule ordering — four left-to-right passes and rule priority.
  - §6.3 User-definable Slot Attributes — `user1…` attributes for passing state between passes.
  - §7.1.2 `advance (adv)` — `advance.x` controls the distance to the next glyph.
  - §7.2 Attribute Table — user attributes in positioning tables.
  - §6.4 Backing up the Stream Position — not used here; the recurrence only scans forward.
- Graphite2 1.3.15 (`silnrsi/graphite`, commit `ca8d821…`):
  - `src/inc/Machine.h`: `typedef int32 stack_t` (line 116).
  - `src/inc/opcodes.h`: `binop`/`sbinop` macros (lines 47–48), `add`/`sub`/`mul`/`div_`/`min_`/`max_`/`neg` (lines 98–127).
  - `src/Slot.cpp` / `src/inc/Slot.h`: `getAttr`/`setAttr` and `int16 *m_userAttr` for user-defined slot attributes; `setAttr` takes an `int16 value`.
  - `src/inc/Position.h`: glyph positions/advances are stored as float.
- HarfBuzz 12.1.0 (`harfbuzz/harfbuzz`, commit `a790c38…`):
  - `src/hb-graphite2.cc`: Graphite2 shaper; derives cluster advances and offsets from Graphite slot origins. This is where the negative-origin divergence described above appears.
  - `src/hb-ot-shape.cc` / GSUB application: OT shaper ignores the Graphite tables and runs `GSUB` only.

## Files

```text
graphite_probe/
  .gitignore
  LICENSE                         MIT, Copyright (c) 2026 Scott Ratchford
  Makefile                        venv, tools, build, test, probe, clean
  README.md                       this document
  requirements.txt                fonttools==4.60.1, uharfbuzz==0.52.0
  graphite/
    tick_recurrence.gdl           source GDL: feature calc, 4 positioning passes
  tickprobe/
    __init__.py
    __main__.py                   python -m tickprobe build|probe
    model.py                      reference recurrence + advance packing/decoding
    build_font.py                 deterministic base TTF + GSUB calt + grcompiler
    toolchain.py                  temporary toolchain path resolution
    shape.py                      hb_pick / uharfbuzz / gr2fonttest interfaces
  tools/
    bootstrap_toolchain.sh        pinned temp-only build of cmake/ICU/grcompiler/graphite2/HarfBuzz
    hb_pick.c                     HarfBuzz shaper-selection JSON probe
  tests/
    cases.json                    20 explicit fixture cases with states, advances, widths
    fresh_cases.json              6 fresh-buffer retype/paste cases
    support.py
    test_model.py
    test_graphite.py
    test_switch.py
    test_tooling.py
```

No `.ttf`, `.a`, `.dylib`, tool binary, WAD-derived data, or GitHub Actions workflow is present under `graphite_probe/`. The toolchain and generated font live only in temporary/ignored directories.
