# Bounded movement-in-GSUB experiment

This is a research test, **not a playable DOOM font**. It builds a real TTF
from the local `DOOM1.WAD` and `DOOM/linuxdoom-1.10/tables.c`; neither map
data nor generated fonts belong in source control. Install Python packages
`fonttools` and `uharfbuzz`, then from the repository root:

```sh
python3 motion_font/build.py /some/temporary/directory/motion.ttf
MOTION_ORACLE=oracle/run python3 motion_font/test_motion.py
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
python3 motion_font/adder.py /some/temporary/directory/adder.ttf
python3 motion_font/test_adder.py
python3 motion_font/measure_adder.py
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
feedback. No more-than-four-command E1M1 replay or engine comparison is
claimed for this primitive.
