# FOOM feasibility log

A shaping-engine test shows
what happened to a string passed to the engine. An editor test must also show
that the app preserves the command history while typing, editing, and wrapping.
Neither kind of test alone establishes a playable E1M1 run.

## Local test inputs

- `DOOM/`: [id Software's DOOM source](https://github.com/id-Software/DOOM) at
  `a77dfb96cb91780ca334d0d4cfd86957558007e0`.
- `DOOM1.WAD`: the supplied 4,196,020-byte IWAD, SHA-256
  `1d7d43be501e67d927e415e0b8f3e29c3bf33075e859721816f652a526cac771`.
- The tests below were run on Apple Silicon macOS 27.3, with Apple Clang 21.0.0
  for the C reference and the system CoreText where indicated. Each experiment
  links to its reproduction instructions.

## Candidate execution paths

| Path | What it can test | Known constraint |
| --- | --- | --- |
| OpenType GSUB | Replay typed commands from a shaping run, with helper glyphs carrying intermediate values | A new shaping run cannot see the previous run's state. Measure usable run length and replay cost in each target editor. |
| TrueType glyph programs | Compute the outline of one glyph | [OpenType permits glyph caching and storage resets](https://learn.microsoft.com/en-us/typography/opentype/spec/ttch01#glyph-programs-and-persistence). State written by one glyph is unsuitable for replay across editors. |
| Apple AAT `morx` | Scan glyphs with an [extended state table](https://developer.apple.com/fonts/TrueType-Reference-Manual/RM06/Chap6morx.html) | Evaluate as an Apple layout path; a second path is still needed for editors that do not support AAT. |
| Graphite | Evaluate [arithmetic in shaping rules](https://github.com/silnrsi/graphite/blob/master/src/inc/opcodes.h) | Requires a Graphite-enabled host. An arithmetic test would not establish compatibility with default OpenType editors. |

## One tag per tick

The [tick-tag font](../../font_ticks/README.md) uses `IgnoreMarks` to scan command
tags past zero-advance helpers. `w..f` yields four tags, including distinct
idle tags at clusters 1 and 2. It measures 2,610 font units, which decodes to
four ticks and the expected final synthetic state. `w.f` has the same state
and measures 2,010 units. All 24 tests passed, including HarfBuzz and CoreText
fresh-buffer replays; an 801-tick run passed in HarfBuzz. The width encoding
assumes one command-only shaping run. These tests did not measure an editor's
wrapping, caret placement, or incremental edits.

## E1M1 subsectors

The [finite BSP experiment](../../bsp/README.md) shaped 3,016 sampled E1M1 coordinates
in HarfBuzz. The result matched the original DOOM routine at every sample, and
the samples reached all 237 subsectors. Another 2,360 comparisons checked
individual partition decisions near boundaries. Each font input represents a
whole sampled coordinate pair, so the result establishes a baseline for BSP
tests; the font does not traverse the tree or accept positions between samples.
The [dynamic BSP experiment](../../bsp/DYNAMIC.md) instead shapes separate X and Y
glyphs. Its 236 node lookups traverse the tree and matched DOOM on all 1,209
represented coordinates in both HarfBuzz and CoreText. The 36,444-byte font
supports 39 X and 31 Y values, with 45 direct partition boundary checks.
Neither experiment measured editor behavior.

The [byte-coordinate routing font](../../bsp/AXIS_BYTES.md) accepts signed 32-bit
16.16 coordinates. It matched the original routine on 9,282 routes in each
shaper. Its 688 lookups route through all 172 axis-aligned nodes and stop
explicitly at a leaf or one of the 64 unresolved diagonal nodes.
The [diagonal circuit](../../bsp/DIAGONAL_BITS.md) matched 327 cases on each of four
diagonal nodes in both shapers, including wrapped coordinates and ties in
the separately shifted products. Those nodes share coefficients of ±16.
The [generic diagonal and hybrid experiments](../../bsp/GENERIC_ROUTE.md) also
matched DOOM on five non-power-of-two coefficient pairs (367 cases each in
both shapers). A combined font routed through the axis nodes and one generic
diagonal in 734 tests; it still stops at the other 63 diagonals. A census
showed that combining separate circuits for all diagonals would exceed
OpenType's glyph and lookup counts. A [shared circuit](../../bsp/SHARED_STAGES.md)
then routed two consecutive diagonal nodes in one font and matched the
native routine in 462 cases on both shapers. It shares output-gate lookups
but duplicates each stage's contextual schedule. The E1M1 tree has at most
18 visits along a structural path and at most 11 diagonal visits; this
does not show that the general staged circuit meets the lookup limits.

## Near-spawn movement

The [engine oracle](../../oracle/README.md) replays one typed command per tic in the
supplied engine. The [movement font](../../motion_font/README.md) uses GSUB state
transitions for up to four commands near the spawn. For `w..`, the engine and
font agreed on position `(69205959, -236838529)` and momentum `(-17, 38106)`,
as raw signed 16.16 values. Both idle ticks advance position and friction.

HarfBuzz passed all 341 supported inputs against the reduced motion model,
including fresh reshaping. Eight transcripts matched the engine at every
prefix. Seven inputs also matched CoreText. These are direct shaper tests on
macOS; the font's glyphs are blank. The movement graph assumes fixed facing
and clear ground, and `f` advances time without modeling the attack. The fifth
command remains unconsumed. Neither experiment tests a playable level.

The [extended engine oracle](../../oracle/README.md) adds turn, strafe, and use
commands. A typed test opens a door, collects armor, uses ammunition, and
records enemy damage and a kill. A separate test observes player death.
The [full-level engine regression](../../oracle/test_e1m1.py) completed E1M1 on
Hurt Me Plenty at tick 1,774, with three kills and 27 health. Two fresh
replays matched exactly. The test rejects cheats, death, rebirth and any
post-exit tick. These native engine results are a reference for the font.

The [factored GSUB adder](../../motion_font/README.md#factored-arithmetic-follow-up)
adds signed 32-bit values with separate bit and carry glyphs; HarfBuzz passed
2,175 operand pairs and CoreText passed 255 selected pairs. At 150 independent
words (9,750 characters) in one run, both worked. At 200 (13,000 characters),
CoreText returned the input glyphs unchanged. HarfBuzz completed 8,000 words
and the Python binding reported an error at 10,000. Those are observations
for valid adder inputs through the APIs; they are not editor limits.
The adder has not yet been connected to friction or tick-to-tick feedback.
The [preserving-scan recurrence](../../motion_font/README.md#factored-in-font-feedback)
then demonstrated feedback with an in-font register block: 28 sequences of
128 ticks passed in both shapers. It models toy thrust and position updates.
It does not yet implement DOOM thrust, friction, stopping, or collision.
The [signed friction scan](../../motion_font/README.md#signed-friction-scan-and-feedback)
matched upstream `FixedMul` for 20,673 values. Both shapers applied its
unconditional friction feedback through 112 tested steps. With the
120-step font, HarfBuzz left even the seed unprocessed; CoreText passed the
sample. The cause remains unknown. The two-axis stopping rule, thrust, and
position updates were then combined with widened friction in the
[eight-tick movement font](../../motion_font/README.md#eight-tick-composed-grounded-movement).
All 104 checked prefixes matched the native engine, and both shapers agreed
on 81 distinct prefixes. A ninth command remains unconsumed. This font keeps
a fixed heading and does not detect or simulate collisions or actors.

## Dynamic door

The [sector-4 door font](../../door_font/README.md) applies opening, holding,
closing, and reversal during shaping. Six typed sequences provided 1,125
prefix comparisons with the native engine; every ceiling height matched.
CoreText matched HarfBuzz on six sequences. `u` represents a successful use
at the correct location, and the font does not check range, collision, or
obstruction. A composed font projects the computed door height into a
32-column view from the native route's pre-use camera. Six replays verified
36,000 positioned columns, and 56 selected prefixes matched in CoreText
and HarfBuzz. Opening tick 20 changes 23 columns. The camera is fixed, and
the projected columns were checked against the simplified projector rather
than original DOOM pixels.

## Pistol timing

The [pistol timing font](../../weapon_font/README.md) advances original
source-derived weapon states under held or released fire. All 32 tests
passed. For ten stationary spawn inputs, shot ticks and bullet counts
matched the native engine. Held fire first consumes a bullet at tick 19,
then every 14 ticks; releasing at tick 29 changes the second shot from
tick 33 to tick 38. The font does not simulate aiming, hits, enemies,
damage, or running out of ammunition.

The [zombieman font](../../enemy_font/README.md) consumes explicit confirmed-hit
and pain-recovery events. Every prefix of 685 HarfBuzz transcripts matched
a fixture calling the original DOOM damage routines. The fixture controls
the pain RNG outcome; it does not test a native encounter, shared RNG,
aiming, timed recovery, or enemy AI. The pistol and enemy state machines
are not connected.

## First-person viewport

The [column viewport font](../../view_font/README.md) composes 32 reusable wall
columns from locally supplied E1M1 geometry. It matched the compiler on
2,304 shaped columns in each of HarfBuzz and CoreText across 72 represented
position/heading pairs. An independent geometry check agreed on all 2,304
nearest-ray distances for the static probe's subset of one-sided walls.
In the integrated font, `^w..` drives the four-tick motion graph directly to
the viewport in the same GSUB pipeline. All 341 bounded inputs matched in both
shapers, and 34 prefix checks matched the native engine's near-spawn position
and momentum. With sector-aware projection the inputs `^w` and `^w..`
differed by 26 columns and 1,456 pixels in an offscreen CoreText raster.
All 6,127 sampled portal destinations matched the BSP check, and all 81
camera positions matched the native BSP. The renderer remains approximate;
door state is build-time only. Fixed heading, no actors, and a four-tick
cap prevent gameplay; this viewport test did not use a live editor.

The [turning and strafing viewport](../../view_font/README.md#turning-and-strafing-combined-font)
adds the oracle's `q/e/a/d` controls for up to three ticks while preserving
341 legacy inputs. HarfBuzz and CoreText matched all 841 supported inputs,
and the native engine matched 63 sampled prefixes for position, momentum,
and angle. A census of the current four-tick selector layout exceeded
TrueType's glyph count. It did not test an oversized font or establish an
engine-wide four-tick restriction.

## Ordinary editor rendering

Unmodified TextEdit 1.21 on macOS 27.3 rendered the
[motion diagnostic](../../motion_display/README.md#what-was-actually-done-in-textedit-and-what-was-not)
in a prepared RTF. It displayed different position and momentum for `^`
and `^w..` in both the color and plain fonts. The diagnostic has ten
passing automated tests, including readable FreeType and CoreText rasters.
The RTF check did not type or edit the text in TextEdit, and used the
numeric diagnostic. A second
[prepared-RTF test](../../motion_display/README.md#integrated-e1m1-viewport-in-textedit-prepared-rtf-not-typing)
in the same unmodified TextEdit rendered the first-person viewport itself.
Compared with `^w`,
`^w..` changed 26 of 32 columns and 4,672 screenshot pixels in the viewport.
All 32 column silhouettes in both inputs matched the expected shaped
outlines. Neither test exercised live typing, pasting, or editing. Other
editors and operating systems remain unverified for live input.

Ubuntu 24.04.5 arm64 ran unmodified LibreOffice Writer 24.2.7.2 in a local
VM. Writer laid out and exported five prepared documents with the same
74,596-byte font tested in TextEdit (SHA-256
`91acb162d06a2c6c707969a6e989d092b59cc2e8ecdcf29f2367875e71e2fa69`).
All 13 evidence checks passed, including font embedding, backing text,
the color viewport, and the fifth-command marker. The `^w` and `^w..` PDFs
differed in 1,456 viewport pixels at 72 dpi. Writer ran in headless
PDF-export mode, so this verifies a second OS's document layout only.

## AAT and Graphite alternatives

The [AAT probe](../../aat_probe/README.md) uses a small synthetic state machine.
CoreText and HarfBuzz agreed with the reference on all 15 inputs, including
`w..f`, for which each idle tick emitted its own state. Separate buffers
reset the state. In a font containing both `morx` and GSUB, both tested shapers
used `morx`; adding the tables together did not cause them to run in series.
This was a direct shaping test and did not use E1M1 data or an editor.

The [Graphite probe](../../graphite_probe/README.md) put a synthetic signed
recurrence and a standard GSUB control in the same font. All 27 tests
passed. For `w..f`, Graphite computed `(2,2)`, `(4,2)`, `(6,2)`, and
`(4,-2)`; OpenType returned the static control glyphs. The control proves
selection of a fallback path, not equivalent gameplay. A long backwards
sequence exposed a separate limit: at 14 `s` ticks, raw Graphite2 returned
advance `-2496`, while HarfBuzz's Graphite2 adapter returned `-3192`.
No editor or non-macOS host was tested for this probe.

## Additional component probes

- **E1M1 line-151 door collision ([`collision_font/`](../../collision_font/README.md)):**
  Encodes a fixed-point candidate move against E1M1 linedef 151 (sector 4
  normal door, `x ∈ [97517568, 100663295]`, contact `99614720`, integer door
  ceiling height `0..68`, player height `56`) in stock GSUB `liga` lookups
  (1,115 glyphs, 33,808 bytes). Passed 284 HarfBuzz/CoreText cases (`liga=0`
  remained unreduced) and matched native DOOM `P_TryMove` on all 234 in-range
  cases. Single vertical midpoint only; not a general collision engine.
- **Compact BSP diagonal deltas & carry scans (`bsp/delta_scan.py`, `bsp/carry_scan.py`):**
  `delta_scan.py` selects signed-wrap 32-bit X/Y deltas for all 64 diagonal
  E1M1 BSP nodes using node-selected bit flips and a compact carry scan,
  passing 3,072 cases across both HarfBuzz and CoreText (with native side
  cross-checks). `carry_scan.py` verifies a 48-bit carry scan across 1,127
  cases in both HarfBuzz and CoreText.
- **Bounded turning/strafe & grounded viewport (`motion_font/turning_grounded.py`, `view_font/grounded_view.py`):**
  `turning_grounded.py` extends bounded 8-tick grounded GSUB motion with
  `q/e` turning (5 headings around spawn) and `a/d/A/D` strafing derived from
  `DOOM1.WAD` and `tables.c`. `grounded_view.py` appends a 64-bin Y-position
  viewport classifier onto the unchanged 8-tick persistent `grounded.py`
  register font (229,164 bytes, 3,436 glyphs), matching HarfBuzz and CoreText
  on all 89 prefixes (2,848 columns) and `oracle/run` on 104 prefix checks
  (fixed heading, X ignored within 597 raw units, 128-unit Y window).
- **Connected enemy scene & independent world lanes (`enemy_font/scene_build.py`, `world_font/`):**
  `enemy_font/scene_build.py` couples a pistol lane and a zombieman lane with
  the shared DOOM RNG index inside stock GSUB `calt`; `enemy_font/test_scene.py`
  verified 47 scenes tick-by-tick against native DOOM routines, HarfBuzz, and
  CoreText (covering shots, spread, pain, and death). `world_font/` combines
  independent sector-4 door and pistol lanes using `UseMarkFilteringSet` across
  60+ mixed sequences in HarfBuzz and CoreText.

## Live GUI editor typing (Linux LibreOffice Writer)

In the same isolated Ubuntu 24.04.5 arm64 environment, unmodified LibreOffice
Writer 24.2.7.2 was driven inside an isolated Xvfb `:99` + openbox GUI session
with `xdotool` and `xclip` using the 74,596-byte `E1M1 Integrated Probe` font
(SHA-256 `91acb162d06a2c6c707969a6e989d092b59cc2e8ecdcf29f2367875e71e2fa69`).
All **15/15** evidence checks passed in
[`editor_linux/results/linux_libreoffice_writer_live_gui.json`](../../editor_linux/results/linux_libreoffice_writer_live_gui.json),
confirming live character typing changes the rendered viewport, Backspace
restores the exact previous viewport (0 differing pixels vs. the earlier
snapshot), clearing yields a blank page, fresh retyping matches, and clipboard
pasting matches live typing in both saved ODT text and rendered pixels.

## Single-lookup coupled multi-lane GSUB (`coupled_probe/`)

The [coupled multi-lane FST probe](../../coupled_probe/README.md) replaces separate
per-lane passes with a single left-to-right `TickStep` `ChainContextSubst`
Format 3 lookup reading both prior-tick and already-updated current-tick lane
slots via glyph classes. A 6-lane prototype (`pos`, `door`, `weapon`, `enemy`,
`pickup`, `hp`) uses 88 lane-state glyphs instead of 1,531,200 Cartesian
states (20,916 bytes, 93 total GSUB lookups, 339 `TickStep` subtables).

- Passed 257 prefix checks and 25 random fuzz runs in both HarfBuzz and
  CoreText, plus 32-column `RenderFinal` output verification.
- Scaling is linear (~3.2 µs/tick HarfBuzz, ~9.1 µs/tick CoreText).
- **HarfBuzz** succeeded through **32,000 ticks** (192,001 expanded glyphs,
  101.33 ms) with no truncation.
- **CoreText** revealed a hard cap of exactly **10,240 input characters**
  (`10 × 1024`) per shaping run — independent of `MultipleSubst` expansion
  factor — yielding **10,239 ticks** after `^` (~5.8× the 1,774-tick native
  E1M1 run).
- `HideNonFinal` delete mode (`NULL`) emits a leading `<GID:65535>` sentinel in
  CoreText; replacing hidden glyphs with zero-advance `blank` yields identical
  output in both shapers.

## Playable FOOM E1M1 font (`e1m1_font/`)

Applying the single-lookup coupled architecture to local `DOOM1.WAD` data,
`e1m1_font/build.py` compiles a complete playable E1M1 OpenType font under
default-enabled `liga`:

- **15 coupled lanes:** `Cell` (89 WAD-verified cells + `c_win`), `Heading`
  (8 directions), 3 progression doors (sectors 4, 76, 81), 3 pickups (Health
  Bonus #31, Shells #43, Medikit #19), pistol (`ready`/`fire`/`cool` + ammo
  0–15), 5 enemies (Zombiemen #87/#10, Imps #16/#63, Shotgun Guy #112),
  player `HP` (0–12, with death freeze at `hp_0` and exit switch linedef 330 →
  `c_win`), and `TimeFrac`/`TimeSec` input-tick counters (each command input
  counts as one 35 Hz DOOM tic; the results screen displays dynamic `M:SS`).
- **Rendering:** 32-column deduplicated COLRv0 + monochrome `glyf` raycaster
  (fixed 1,024-unit line advance) with door-aware zero-advance overlays for
  doors, the exit switch panel, pickups, enemies (including the Shotgun Guy),
  pistol/muzzle flash, HUD HP/ammo bars, 24 results-screen stat combos, 293
  dynamic TIME overlays, and DEAD/WIN banners.
- **Metrics & speed:** 2,562,772 bytes (~2.44 MiB), 20,045 glyphs, 1,567 GSUB
  lookups, deterministic SHA-256
  `8e9587d815cb0c80716759638d491f856809677ae32a0af5693d63b1b66208d8` (4.76 s
  build).
- **Honest scope:** Gameplay runs on a **discrete, WAD-verified 89-cell
  navigation graph** with 8 headings and quantized timers/combat — not
  continuous 16.16 fixed-point DOOM physics, subsector rendering, or full
  enemy AI. The font is built locally via `build_release.py` and is not
  committed to the repository.

## Release evidence

Independent original project work is credited to Scott Ratchford under the
[MIT License](../../LICENSE). The separately supplied
[id Software engine source](https://github.com/id-Software/DOOM) has a GPLv2
license. The WAD is separate game data, not covered by that engine license.

Debian's [shareware WAD copyright file](https://sources.debian.org/src/doom-wad-shareware/1.9.fixed-4/debian/copyright/)
quotes John Carmack's clarification that the shareware WAD is freely
distributable. The same file says Debian made no changes other than
decompressing it and reproduces the license's restriction on modifications,
translations, and derivative works. The [Debian source tarball](https://deb.debian.org/debian/pool/non-free/d/doom-wad-shareware/doom-wad-shareware_1.9.fixed-4.debian.tar.xz)
contains the same notice at `debian/copyright`. This supports redistribution of
the unmodified data; it does not establish permission for E1M1 compiled into
font glyphs and rules. Permission covering that release format is still needed.
