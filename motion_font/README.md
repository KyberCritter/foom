# Bounded movement-in-GSUB experiment

This is a research test, **not a playable DOOM font**. It builds a real TTF
from the local `DOOM1.WAD` and `DOOM/linuxdoom-1.10/tables.c`; neither map
data nor generated fonts belong in source control. Install Python packages
`fonttools` and `uharfbuzz`, then from the repository root:

```sh
uv run --locked python motion_font/build.py /some/temporary/directory/motion.ttf
MOTION_ORACLE=oracle/run uv run --locked python motion_font/test_motion.py
```

The generated `.ttf.json` alongside the font maps glyph names to the four
signed 16.16 state integers `(x, y, momx, momy)`. This sidecar is a test
instrument, not something the font or an editor uses to compute transitions.
Don't distribute it without considering the same WAD terms as the font.

Shape `^` followed by up to **four** characters from `w`, `s`, `.`, `f`.
The leading `^` seeds the spawn state; each of four successive GSUB ligature
lookups combines the current state glyph with one input glyph. `w` and `s`
apply the oracle's forward/backward thrust, `.` and `f` have no movement
input. The generated transition graph merges identical states at each tick;
it is generated from movement rules, not a transcript/frame lookup. State
is entirely in the shaped glyph. The final glyph can be inspected with the
sidecar; all outlines are blank. A fifth command remains unconsumed, which
the harness checks, but it is **not visually flagged**. Invalid text and
missing seed are unsupported. This is not a useful editor interface.

The model assumes a grounded player, unchanged spawn angle, unobstructed
movement, and no external actor forces. It implements fixed-point thrust,
position, stop threshold and friction from the upstream engine for this
bounded region; it does not implement collision, map movement, gravity,
turning, enemies, firing effects, doors, pickups, or drawing. `f` is included
only as a no-movement tick, not as combat. Four ticks is an explicit
empirical test boundary, not a proof that all possible inputs remain safe in
the actual map. The WAD and source must be the same inputs as the oracle;
changing them requires rerunning the comparisons.

Tests enumerate all 341 transcripts of length 0–4 over the four commands,
compare HarfBuzz output to the independently evaluated reduced rule, reshape
in a fresh buffer, and check deterministic builds and the fifth-tick limit.
With `MOTION_ORACLE` set, eight transcripts are checked at every prefix
against JSON lines from the actual engine, including tick zero. The oracle
command must accept one transcript argument and emit one JSON object per
tick with `x`, `y`, `momx`, `momy`. On macOS, seven strings are shaped with
CoreText and compared with HarfBuzz, including overflow. This comparison uses
the shaping APIs directly, not text editors; it does not establish editor,
platform, or full-game compatibility.

Independent experiment code is MIT licensed, copyright Scott Ratchford
(see `LICENSE`). Movement behavior and the fine-angle table are from id
Software's DOOM source, distributed under GPLv2; see the upstream source
and its license. WAD data is supplied locally and has separate terms; rights
to distribute generated fonts incorporating its data are unresolved.

## Factored arithmetic follow-up

`adder.py` builds a separate TTF containing a 32-bit ripple-carry adder. It
does not require the WAD. The text representation is a carry seed `c`, then
32 pairs of operand bits, least significant first: `a`/`b` encode a zero/one
bit of the first operand and `d`/`e` encode a zero/one bit of the second.
Each of 32 successive pairs of GSUB lookups consumes the carry and next two
bits, uses the eight one-bit full-adder cases, and expands the result to a
sum bit and the next carry. It uses 13 glyphs irrespective of word width;
neither full words nor complete inputs are enumerated. The 32 output bits
are interpreted as a two's-complement signed integer; the final carry is an
**unsigned** carry-out, not a signed overflow indicator. Addition wraps
modulo 2^32, which also applies to raw signed 16.16 values.

Run, from the repository root:

```sh
uv run --locked python motion_font/adder.py /some/temporary/directory/adder.ttf
uv run --locked python motion_font/test_adder.py
uv run --locked python motion_font/measure_adder.py
```

The tests compare 2,175 deterministic operand pairs against Python integer
arithmetic, including all carry boundaries, signed limits, negative values,
wrapping and 2,048 seeded random pairs. All 65,536 possible eight-bit operand
pairs are also checked in HarfBuzz. On macOS, 255 of the 32-bit pairs are
also shaped with CoreText and compared exactly to HarfBuzz and the reference.
The tests include two independent additions in one run, malformed/extra input
rejection by the decoder, and deterministic generation. Output bits are
decoded for inspection by the harness; addition itself is done by GSUB. The
outlines are blank and this encoded input is not a gameplay interface.

One measurement on macOS 27.3, arm64, uharfbuzz 0.52.0 / HarfBuzz 12.1.0,
fontTools 4.60.1, used 10 inputs at each width:

| Bits | Lookups | Glyphs | TTF bytes | GSUB bytes | HB ms/shape | HB / CoreText correct |
|---:|---:|---:|---:|---:|---:|:---|
| 32 | 64 | 13 | 1,388 | 466 | 0.014 | 10/10 each |
| 64 | 128 | 13 | 1,644 | 722 | 0.023 | 10/10 each |
| 128 | 256 | 13 | 2,160 | 1,234 | 0.053 | 10/10 each |
| 256 | 512 | 13 | 3,184 | 2,258 | 0.152 | 10/10 each |
| 512 | 1,024 | 13 | 5,232 | 4,306 | 0.488 | 10/10 each |

The generator's 512-bit cap is an artificial experiment limit, not a proven
shaper limit. Size growth here benefits from fontTools sharing identical
subtables; two lookup passes are still performed per bit. Timings are rough
single-process API timings, not editor latency. In one long-run test of
independent 32-bit additions, both engines succeeded at 150 words (9,750
input characters), but CoreText returned all 13,000 input glyphs unprocessed
at 200 words while HarfBuzz produced the expected 6,600 glyphs. HarfBuzz
also succeeded at 8,000 words (520,000 characters); at 10,000 words the
Python binding raised `MemoryError`. These are observed cases, not proven
thresholds or general limits; `measure_adder.py` reproduces them and reports
additional sizes. Neither direct shaping test establishes behavior in editors.

This is **only an addition primitive**, not yet a factored movement replay.
In particular, friction needs signed widened multiplication/shift and the
grounded stop rule; feeding the resulting position and momentum back into
the next tick requires arranging/interleaving bit glyphs for subsequent
operations without an external decoder or a transcript-dependent expansion.
The current adder consumes interleaved operands and produces contiguous
result bits, so independent parallel additions do not demonstrate that
feedback. The separate recurrence experiment below addresses feedback for a
simpler recurrence; it is not an E1M1 replay.

## Factored in-font feedback

`recurrence.py` builds another TTF with a **toy**, single-axis, two-register
recurrence. It is not DOOM movement. After seed `^`, each ordinary character
`w`, `s`, `.`, or `f` performs one tick:

```
momentum = signed32(momentum + (1 for w, -1 for s, 0 otherwise))
position = signed32(position + momentum)
```

These are raw integer units (which can be viewed as 16.16 storage); thrust is
not DOOM's, and neither friction nor the two-axis stopping rule is present.
The default initial state is zero; `--x` and `--momentum` choose build-time
initial values. There is no WAD dependency or map data in this experiment.
There is no external arithmetic or decoder between ticks: the test decoder
reads the resulting glyphs only after shaping finishes. Unrecognized input
and commands beyond the font's configured tick budget remain unconsumed;
`decode` rejects them. Glyph outlines are blank, so this is not an editor UI.

The preserving-scan cell contract for other components is:

* One root, then exactly 32 cells, least significant bit first, then one
  ignorable `done` glyph per consumed tick. A stable cell `vXY` contains
  position bit X and momentum bit Y, each 0 or 1. Thus the two lanes occupy
  each cell jointly, rather than separate runs of operand glyphs.
* On each tick, the root temporarily encodes the chosen operation and initial
  momentum/position carries. A single left-to-right contextual scan reads
  the preceding root or already-processed cell and replaces the next `vXY`
  with a temporary cell containing its new X/Y and outgoing carries. A
  cleanup pass restores stable `vXY` cells and the root. The next tick reads
  those same cells; no per-command register block is expanded.
* The tick is marked first as a **non-ignorable** pending glyph, then
  converted to an ignorable consumed marker. This prevents a single lookup
  from consuming multiple identical adjacent commands. GDEF mark handling and
  `IgnoreMarks` are part of the contract.

The `moving` backend keeps the earlier moving-carry implementation for
comparison. Use `--method scan` to choose the preserving scan:

```sh
uv run --locked python motion_font/recurrence.py /some/temporary/directory/scan.ttf --method scan --ticks 128
uv run --locked python motion_font/test_recurrence.py
uv run --locked python motion_font/measure_recurrence.py --method scan
uv run --locked python motion_font/measure_recurrence.py --method moving
```

Both backends passed the same four-bit exhaustive command sequences, signed
32-bit boundary cases, and every prefix of 156 twelve-tick sequences in
HarfBuzz. CoreText matched HarfBuzz and the exact reference on 65 sequences
per backend. The scan backend also passed 28 full 128-tick sequences in both
engines. These are API shaping tests, not editor tests.

Example measurements on the environment recorded above (two sequences per
size, so timings are indicative):

| Backend | Tick budget | TTF bytes | GSUB lookups | HB ms/shape | HB / CoreText correct |
|:---|---:|---:|---:|---:|:---|
| moving | 32 | 31,860 | 2,305 | 0.418 | 2/2 each |
| scan | 32 | 31,348 | 673 | 0.165 | 2/2 each |
| moving | 64 | 60,596 | 4,609 | 0.943 | 2/2 each |
| scan | 64 | 59,956 | 1,345 | 0.345 | 2/2 each |
| scan | 128 | 117,176 | 2,689 | 0.747 | 2/2 each |

The scan is one *contextual traversal* per tick, not one compiled lookup:
fontTools emits additional helper lookups, for 1 + 21 per tick in this
build. Tick budget is unrolled at font generation and file size scales
linearly; 128 is the generator's current explicit cap, not an established
shaper limit. A command beyond the budget is not computed. The 128-tick
tests do not prove arbitrary editor compatibility or full-game scalability.

For a future exact grounded DOOM path, `p_mobj.c` defines friction as
`0xe800`, and upstream `m_fixed.c` multiplies in `long long` and shifts by
16. On the tested arithmetic-right-shift platform this is `(29*v) >> 5`,
with a widened signed product. The upstream stop condition checks **both**
axes against `0x1000` and requires no forward or sideways input. Neither
that operation nor its map/actor conditions have been implemented here.

## Signed friction scan and feedback

`friction.py` builds a standalone, factored GSUB implementation of the
upstream friction multiplication: for a signed 32-bit input `v`, it computes
`(29 * v) >> 5`, using arithmetic right shift and a sufficiently wide product.
It does not model any other part of a DOOM tick. Input is `^`, 32 bits
least-significant first (`a` is zero, `b` is one), and `#`. A root, 32 bit
cells, and five temporary sign-extension cells form the register. A
left-to-right contextual scan calculates the next product bit from the
carry, a four-bit source history, and the still-unmodified input bit five
positions ahead. This calculates bits 5 through 36 of the signed product,
including sign extension and negative rounding. It does not enumerate words.

`friction_feedback.py` composes that scan across `.`, `f` input characters.
The signed initial momentum is supplied at font generation using `--initial`.
Each character applies unconditional friction to the previous glyph-resident
result; no external code participates between ticks. The persistent layout is
root, 32 momentum bit cells, end marker, and consumed input markers. Five
sign-extension scratch glyphs are expanded from the end marker for each
operation, then collapsed. The scan and initialization wrappers use shared,
explicitly named nested single-substitution helpers. A pending non-mark
prevents repeated adjacent commands from being consumed together.

**This is not a DOOM replay or a complete grounded movement recurrence.**
Neither font calculates thrust, position, the speed cap, collision, or the
two-axis stop test. In particular unconditional friction is wrong where the
engine would stop both axes: with no movement input and both momenta below the
stop threshold, DOOM sets both to zero, whereas applying this friction to
`-1` leaves `-1`. `.` and `f` here select identical arithmetic steps, not
faithful idle or fire ticks. The `w` and `s` commands are unsupported.
Consequently no native-oracle E1M1 prefix comparison is claimed for this
feedback font. The standalone multiplication *is* compared directly with
the actual upstream `FixedMul` compiled from `m_fixed.c`.

```sh
uv run --locked python motion_font/friction.py /some/temporary/directory/friction.ttf
uv run --locked python motion_font/friction_feedback.py /some/temporary/directory/feedback.ttf --initial -100000 --ticks 64
uv run --locked python motion_font/test_friction.py
uv run --locked python motion_font/test_friction_feedback.py
uv run --locked python motion_font/measure_friction_feedback.py
```

The standalone HarfBuzz scan matched both Python integer arithmetic and the
compiled upstream `FixedMul(v, 0xe800)` for 20,673 signed cases, including
extrema, all low five-bit patterns, and random inputs. CoreText matched
HarfBuzz and the reference on 321 selected cases. Feedback tests checked all
prefixes through 16 ticks for 18 initial values, plus all prefixes through 32
ticks from the minimum signed value in both engines. The tests cover
deterministic builds and rejection of incomplete/over-budget output.

Example one-sequence measurements on macOS 27.3 arm64, uharfbuzz 0.52.0 /
HarfBuzz 12.1.0:

| Budget | TTF bytes | Lookups | HB time | HarfBuzz / CoreText |
|---:|---:|---:|---:|:---|
| 16 | 21,336 | 401 | 1.34 ms | correct / correct |
| 32 | 29,432 | 609 | 2.64 ms | correct / correct |
| 64 | 45,624 | 1,025 | 5.49 ms | correct / correct |
| 96 | 61,816 | 1,441 | 9.24 ms | correct / correct |
| 112 | 69,916 | 1,649 | 10.86 ms | correct / correct |
| 120 | 73,964 | 1,753 | — | unprocessed / correct |
| 128 | 78,012 | 1,857 | — | unprocessed / correct |

At 120 and 128, HarfBuzz returned the original seed and commands rather
than applying the substitutions; even the seed alone was unprocessed with
the 120-tick font. CoreText completed both sampled cases. The cause and
exact boundary are unknown: this is a reproducible compatibility failure
for these particular fonts, not a general HarfBuzz tick limit. The generator
cap of 128 is independent of that observation. In this build the lookup count
grows as 193 + 13 per tick, despite shared nested helpers; this and the
shaper discrepancy are blockers for scaling toward the 1,774-tick target.

## Eight-tick composed grounded movement

`grounded.py` now composes two position/momentum lanes with the friction
scan into a separate TTF. This is an **open-ground, fixed-spawn-heading,
eight-tick experiment**, not a full DOOM implementation. Build it from the
local WAD and source and run the actual-engine comparisons:

```sh
uv run --locked python motion_font/grounded.py /some/temporary/directory/grounded.ttf --ticks 8
MOTION_ORACLE=oracle/run uv run --locked python motion_font/test_grounded.py
```

`^` seeds the E1M1 player-one start followed by up to eight `w`, `s`, `.`,
or `f` ticks. The build reads the spawn and fine-angle table locally; neither
the resulting WAD-derived glyph data nor the generated font should be
checked in. The fixed heading is not changed by these commands. The font
uses +25/-25 forward thrust with the upstream fine-angle fixed-point
multiplications, adds the resulting momentum to each position, then either
sets *both* momenta to zero when the no-input, strict two-axis stop test is
met or applies the signed widened friction scan to each axis. `f` is only
modeled as a no-movement-input tick; weapon and actor effects are outside
the model.

Each axis is a persistent sequence of 32 least-significant-first cells
containing position and momentum bits. Static adjacent glyphs carry the
corresponding positive/negative thrust bits. A preserving carry scan composes
thrust and position update; shared named nested substitutions are used by
successive contextual passes. The two lane anchors are classified against
the stop threshold jointly. If friction is selected, each axis uses a
temporary five-cell sign extension and the widened friction scan, returning
to the same lane layout before the next command. Consumed commands are GDEF
marks. No external arithmetic or decoder participates between ticks; the
test decoder only reads the final cells.

`test_grounded.py` checks 13 representative sequences and **104 prefix
comparisons** against `oracle/run`, including forward, reverse, repeated
idle/fire, alternating direction, and stop cases. CoreText and HarfBuzz
matched on all 81 distinct tested prefixes. It also tests signed strict stop
boundaries for both axes with synthetic one-tick initial states, deterministic
generation, and unconsumed ninth/invalid commands. All 104 native comparisons
passed on the supplied local inputs. For *any* eight ticks from this spawn,
a conservative eight-times-maximum-thrust bound is below `MAXMOVE/2`, so
neither the upstream `MAXMOVE` clamp nor its movement subdivision can trigger
in that interval. The generated font does not implement those paths for
arbitrary longer runs or arbitrary starting momentum.

On macOS 27.3 arm64 with fontTools 4.60.1 and uharfbuzz 0.52.0 / HarfBuzz
12.1.0, one eight-tick build was 98,396 bytes (91,904 bytes GSUB), with 420
glyphs and 785 lookups; a 100-shape HarfBuzz measurement of `^wfs..w.f`
averaged about 7.0 ms per shape. FontTools loaded the generated font with
checksum checking, and both shaping APIs produced the matching glyphs.
OpenType Sanitizer was not available, so this is **not** an OTS-validation
claim or an editor compatibility result.

The font has no collision, wall sliding, doors, actors, gravity, or
independent angle changes, and it cannot detect that a command would hit a
wall. Native-oracle comparison fails at the first divergent prefix; only the
reported prefixes have been compared, not every possible eight-character
input. Do not extrapolate this result to an untested collision-dependent
input or beyond eight ticks. A ninth command remains unconsumed and the test
decoder rejects it, but the blank outlines do not provide a visible warning.
No full E1M1 route or 1,774-tick claim follows from this result.
