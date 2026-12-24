# Dynamic E1M1 door in GSUB

This is a **source-only experiment**, not a playable font or a door collision
implementation. It computes the first door's changing state during text
shaping; it does not select frames from a recorded transcript. Each typed
command is processed by OpenType GSUB in order. The visible result is a
schematic door slab and, while waiting at the top, a shrinking timer bar.

## Composed fixed-camera viewport

`projected.py` builds a separate font that retains that schematic and appends
the sector-aware 32-column viewport from the read-only `view_font/` projector.
It uses the same `^`, `u` and `.` text and `calt` feature. Build and test it
from the repository root:

```sh
uv run --locked python door_font/projected.py /absolute/temporary/path/door-view.ttf
uv run --locked python door_font/test_projected.py
```

The builder compiles the native oracle in a temporary directory and obtains
its fixed camera from tick 238 of the real HMP route, immediately before the
first use. On the documented WAD this is raw 16.16 position
`(98059589, -165681567)`, angle `2.109375` degrees and subsector 3, in sector
3. Thirty of the 32 camera rays encounter door line 151 in the simplified
projector. The test confirms that the center ray classifies the actual line as
closed at the closed height and as a portal at the open height. This camera is
**fixed** for the entire font, even though the real player moves after tic
238. Use still abstracts an already-successful activation; there is no use
raycast, player movement, collision or obstruction in the font.

The font computes the door state from the text, not from stored frames. A
separate GSUB stage maps the final live state to an intermediate **height**
glyph, broadcasts it to 32 `(height, column)` selector glyphs, and substitutes
each selector with a reusable column outline. The height alone selects
geometry: direction, hold timer and input history do not select a frame.
`projection.height_to_columns(world, position, angle, heights)` is the
build-time projection interface; `HeightProjection.feature_lines()` defines
the corresponding height-to-selector-to-column GSUB interface. Heights are
enumerated in increasing order as `height_0`, `height_1`, etc.; these glyphs
are internal, not user-typed characters. On the supplied inputs, 35 height
values produce 1,120 selectors mapped to 366 reused shapes. This interface is
intended for later composition, but this font has only one camera: varying
position or heading still requires a new projection/build and is not computed
from movement.

The low opening begins below this nearby camera's visible window. Consequently
`^`, `^u`, and `^u...` legitimately have identical **viewport columns**,
although their GSUB door heights and schematic states differ. By opening tick
20, 23 viewport columns differ from the closed view. Hold and reversal are
driven by the same door machine; equal heights at different times reuse the
same projected shapes.

The current test output is:

```text
PASS: reproducible projected build; 440 original schematic outlines and metrics preserved
PASS: 6 native sequences, 1125 prefixes, 36000 positioned columns; line 151 visible in 30 columns
PASS: ^ vs ^u... columns identical (occluded); opening tick 20 changes 23 columns; 35 height values, 366 reused shapes
PASS: CoreText matches HarfBuzz glyph IDs and x positions for 56 prefixes
```

For every prefix of six real oracle sequences, the test compares the computed
door height against native sector-4 ceiling height and each shaped column
against `view_font/sector.py` projected at that height. It also checks each
column's horizontal position and advance, and compares CoreText and HarfBuzz
glyph IDs and positions for 56 selected prefixes. The projection expectation
uses the same projector as the builder; it is **not** an independent native
DOOM pixel comparison. CoreText is exercised through an API, not a GUI or
ordinary editor. The schematic outlines and metrics are checked against the
standalone build. Both fonts are temporary.

The viewport inherits `view_font/README.md`'s limitations: simplified portal
clipping and fixed eye height, no engine renderer comparison, textures,
sprites, moving actors, exact fixed-point projection, floor/ceiling rendering
or full visibility guarantees. Its COLRv0 backgrounds need a color-capable
renderer; the monochrome fallback shows wall silhouettes. No ordinary editor
or cross-run layout behavior has been tested.

## Build and try

Use Python with `fonttools` and `uharfbuzz` installed (for example in a
virtual environment outside the checkout). From the repository root:

```sh
uv run --locked python door_font/build.py /absolute/temporary/path/door.ttf
uv run --locked python door_font/test.py
```

The explicit output path is required. The generated font incorporates values
derived from `DOOM1.WAD`: keep it in temporary storage, do not check it in,
and do not assume permission to distribute it. The test builds both the font
and the existing native oracle in temporary directories. The native build is
currently macOS-specific and needs `cc`; the CoreText check additionally needs
Swift. Python dependencies tested: fontTools 4.69.1, uharfbuzz 0.57.0 / HarfBuzz
15.0.0, macOS arm64. The test also requires the exact documented WAD hash.

Apply the generated font with **contextual alternates (`calt`) enabled** to
one left-to-right shaping run. Enter `^` to start a closed door, then:

- `u`: one tick with the use button down;
- `.`: one tick with no use button.

For example `^u..` starts opening immediately; `^..u` opens two ticks later.
Consecutive `u` characters are a held button, not repeated press events. A
new `u` after at least one `.` is a fresh press; while the door is rising or
waiting it starts closing, and while closing it reverses upward. Each
character represents a simulation tick; wall-clock time and editor redraws do
not advance the door. Replacing or retyping text reshapes from the start.

**Activation is abstracted:** every fresh `u` is treated as a successful
native use on this door at the correct location and orientation. There is no
player position, raycast, collision, blocking actor, crushing/reopening on
obstruction, other map state, enemies or physical game clock in this font.
The input contract is exactly one initial `^` followed by `u` and `.` in one
run. Missing or repeated seeds, unsupported characters, fallback, line
breaks, directional changes, styling boundaries, or a disabled `calt` are not
supported and are not reliably flagged. Text is not a gameplay interface.

The schematic is positioned after the final command and moves horizontally as
the transcript grows; it is not a DOOM view. The earlier commands remain
visible. No ordinary editor has been tested, and caret behavior, visual
clipping, line wrapping, accessibility, caching and editing performance remain
unknown. The test shapes sequences up to 250 ticks; no maximum safe transcript
length or broader engine compatibility is established. Neither GSUB state
nor the schematic should be used as a save mechanism.

## Native data and timing

The test positions the player using the first 238 commands of
`oracle/test_e1m1.py`; the next `u` activates the actual E1M1 door on tic 239.
The oracle identifies this as sector 4. `model.parameters()` reads that
sector, its two-sided adjoining sector ceilings and normal-use linedefs from
the local WAD at build time. For the supplied WAD the closed floor/ceiling is
0 map units; the adjoining ceilings are 88 and 72, so the normal door top is
`min(88,72) - 4 = 68`. No map lumps or generated geometry are checked in.

The source derives `VDOORSPEED = 2*FRACUNIT` and `VDOORWAIT = 150` from
`DOOM/linuxdoom-1.10/p_spec.h` and the top margin from `p_doors.c`. The reduced
transition follows `EV_VerticalDoor` and `T_VerticalDoor` in `p_doors.c`,
`T_MovePlane` in `p_floor.c`, and held-use handling in `p_user.c`. On the
activation tick the newly added thinker already moves the ceiling by 2. The
engine uses **strict** overshoot comparisons: relative to the activation tick,
the height first reaches 68 at tick 34, enters hold with countdown 150 at tick
35, switches to down at tick 185, first drops at tick 186, reaches 0 at tick
219 and removes the thinker at tick 220. A fresh successful use and its door
movement occur within the same tick. The native trace observes ceiling height;
the timer and mode are internal GSUB/model states inferred from the upstream
thinker logic and timing, not separately exported by the oracle.

## State lane and verification

The font compiler reads local inputs and enumerates the reachable finite
states `(direction, ceiling height, hold countdown, use-held)`, not input
transcripts. On the supplied WAD there are 439 states. A single left-to-right
contextual GSUB pass combines the preceding state glyph with each raw command;
a later pass changes nonfinal state glyphs back to visible command tags. The
last state glyph draws the slab and countdown bar. Thus different input orders
and button-release patterns drive transitions at shaping time, without a
stored animation or a host-side state update. The `stNNNN` names are internal
compiler indexes, not a stable interchange format. These command tags provide
a possible lane boundary, but this font does not yet combine its lane with
movement, actor or other door lanes. Such composition requires careful helper
classification, context skipping, clustering and scaling tests; the current
single-glyph-per-tick encoding alone does not solve that problem.

On the local inputs, `python3 door_font/test.py` reports:

```text
PASS: 6 native door sequences, 1125 prefixes; GSUB height matches every oracle tick
PASS: reproducible font; 255 exhaustive short strings, 120 seeded varied strings, state/order/held-use and fresh shaping
PASS: 6 CoreText glyph sequences match HarfBuzz
```

The six live engine runs include delayed activation, held `u`, reversal during
opening, early closing during hold, automatic closing, and reopening during
closing. Every prefix is reshaped independently and its GSUB height is
compared with the oracle's sector-4 ceiling in raw 16.16 units. The test also
checks exact timer boundary states against the reduced model, clusters,
`calt` disabled, deterministic generation and selected fresh HarfBuzz and
CoreText replays. The short and randomized model tests share the compiler's
transition function; the native ceiling comparison is the independent
behavioral check. These are shaping API checks, not editor/rendering tests.
The port limitations in `oracle/README.md` still apply, and the reduced model
is not a validated replacement for all upstream door behavior.

## Provenance and rights

Local WAD SHA-256:
`1d7d43be501e67d927e415e0b8f3e29c3bf33075e859721816f652a526cac771`.
The experiment's independently authored code and drawing are copyright
Scott Ratchford under `LICENSE` (MIT). Its behavior is derived from id
Software's DOOM engine; preserve upstream notices and consult
`DOOM/LICENSE.TXT` for the GPLv2 engine license when distributing combined
work. The supplied shareware WAD has separate terms. Permission to distribute
WAD-derived font data has not been established. No upstream source, WAD data,
font binary or rendered frame sequence is included in `door_font/`.
