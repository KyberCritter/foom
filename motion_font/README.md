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
