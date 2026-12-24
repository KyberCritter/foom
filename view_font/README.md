# E1M1 column viewport probe

## Eight-tick persistent movement with viewport

`grounded_view.py` builds a third, independently named single font. Ordinary
`^w..` and up to eight commands from `w`, `s`, `.`, and `f` shape into
sector-aware wall columns. At build time it calls the **unchanged**
`motion_font/grounded.py` generator and appends viewport lookups after its
persistent GSUB movement program. No runtime input rewriting, helper,
transcript table or enumerated numeric-state graph is used. `f` is a
no-movement tick only, not functioning combat.

The existing arithmetic program maintains both signed 16.16 positions and
momenta as least-significant-bit-first glyph registers. The appended GSUB
classifier reads six final **Y position** bits (bits 17–22); this selects
one of 64 two-map-unit bins. Each bin expands to 32 column selectors, which
substitute reusable sector-aware column outlines. Y is represented by the
bin center for drawing; X is fixed to the WAD spawn X, and heading is fixed
to the spawn heading. The register bits themselves are neither quantized nor
replaced: only the `ay` anchor is replaced by the column glyphs. A color
renderer receives COLRv0 layers; ordinary outlines provide wall-only
fallback. The background and sector-renderer limitations described below
still apply.

For the supplied WAD, the unique 128-map-unit bin window covers
`-3680 <= Y < -3552`. Outside that window the six-bit classifier wraps,
not clamps; it is not a general renderer. Exhaustively evaluating the
**reduced model** from rest over `w/s/.` for up to eight ticks (where `f`
is equivalent to `.`) reaches 24 bins. In that calculation Y error from bin
centering is at most one map unit; X moves by at most 597 raw 16.16 units
(about 0.0092 map unit), which the renderer ignores. These are bounds on the
model's sampled motion, not a guarantee that approximated rays or sector
classification remain correct at a boundary. The model remains
fixed-heading, grounded and unobstructed; no collision, moving doors,
actors, firing, turns, changes of floor height during motion or gameplay are
implemented. A ninth command is unconsumed and appears as a marker;
unsupported characters are not simulated.

Build and test from the repository root, using the local WAD, Doom source,
fontTools and uharfbuzz; macOS Swift is needed for CoreText:

```sh
PYTHONDONTWRITEBYTECODE=1 uv run --locked python view_font/grounded_view.py "$TMPDIR/e1m1-grounded-view.ttf"
MOTION_ORACLE=oracle/run PYTHONDONTWRITEBYTECODE=1 uv run --locked python -u view_font/test_grounded_view.py
```

Observed with fontTools 4.69.1 and uharfbuzz 0.57.0 on macOS:

```text
model unique_states=6430 reachable_bins=24 raw_dx=[-597,541] raw_dy=[-1491711,1491668] max_y_quantization_raw=65536
font bytes=229164 glyphs=3436 bins=64 selectors=2048 outlines=902
HarfBuzz prefixes=89 raw_register_mismatches=0 column_mismatches=0 fresh_reshape_mismatches=0 original_grounded_stream_mismatches=0
^w vs ^w.. changed_columns=29
over_budget_and_invalid=unconsumed_and_decoder_rejected
CoreText prefixes=89 complete_glyph_stream_mismatches=0 columns_checked=2848
engine_oracle transcripts=13 prefix_checks=104 raw_mismatches=0 column_mismatches=0
CoreText bitmap ^w_nontransparent=131072 ^w.._nontransparent=131072 differing_pixels=1552 ^w.._colors=7
```

The 89 fresh inputs include every prefix of the grounded experiment's 13
sample strings and a witness for each reachable Y bin. HarfBuzz checks the
raw position/momentum registers against the reduced model, the 32 selected
columns against the bin's geometry, and the register glyph stream against
the original grounded font after restoring its `ay` anchor. CoreText matches
the complete HarfBuzz glyph stream. The engine oracle checks all 104
prefixes of the 13 representative transcripts against actual Doom raw
position and momentum, and checks the column selection from the reported Y.
It does not compare rendered images to the Doom engine. The offscreen
CoreText bitmap comparison verifies nonblank, differing output, not editor
behavior or native-renderer equivalence. With `MOTION_ORACLE` unset the
engine comparison is skipped; CoreText checks require macOS.

The local WAD and original Doom source are build inputs only. The movement
model and fine-angle table derive from upstream GPLv2 code; see
`motion_font/README.md` and `DOOM/LICENSE.TXT`. WAD redistribution/conversion
rights remain unresolved. No WAD-derived font or data is checked in.

## Turning and strafing combined font

`turning.py` builds a second, independently named single font that includes
both the earlier legacy movement path and native-style turning and strafing.
Shape a fresh `^` followed by:

- Up to **four** commands from `.`, `f`, `s`, `w`; or
- Up to **three** commands from `.`, `f`, `s`, `w`, `q`, `e`, `a`, `d`.

`q` turns left by +640 and `e` right by -640 in the oracle's `angleturn`
units per tick; `a` and `d` apply sidemove -24 and +24, respectively. The
underlying angle is Doom's unsigned 32-bit full circle, so a turn is
`640 << 16`, or 3.515625 degrees. Each character is one action per tick;
simultaneous turn and movement are not expressible. `.`, `f`, `s`, and `w`
keep the earlier meanings, including `f` being movement-idle rather than
functional firing. For example, `^qwa` turns, walks in the new direction,
then strafes left. Heading is used in both movement and sector-aware
projection, whose approximation limits remain those described below.

If any of the first four commands uses `q/e/a/d`, a fourth command is
**unconsumed** and appears as a small marker after the three-tick view.
Legacy-only four-tick inputs remain supported; a fifth command is similarly
unconsumed. Invalid input, text-run splitting, edits and gameplay remain
unsupported. The single-font graph tracks `(x,y,momx,momy,angle)` plus a
legacy eligibility bit, not transcripts. After the final transition it
discards momentum, selects `(x,y,angle)`, expands to per-column selectors,
and substitutes reusable sector-aware column glyphs. No external runtime
renderer or input rewriting is used.

From the repository root, with the dependencies and local inputs described
below:

```sh
PYTHONDONTWRITEBYTECODE=1 uv run --locked python view_font/turning.py "$TMPDIR/e1m1-turn.ttf"
MOTION_ORACLE=oracle/run PYTHONDONTWRITEBYTECODE=1 uv run --locked python -u view_font/test_turning.py
PYTHONDONTWRITEBYTECODE=1 uv run --locked python -u view_font/measure_turning.py
```

On macOS, fontTools 4.69.1 and uharfbuzz 0.57.0, the tests reported:

```text
font bytes=328600 glyphs=12654 layer_states=[1, 7, 46, 296, 81] cameras=345 selectors=11040 outlines=827
HarfBuzz prefixes=841 exact_columns=26912 mismatches=0 fresh_reshape_mismatches=0
^q vs ^e changed_columns=32
overflow=unconsumed_command_marker cases=4
legacy_model_and_columns prefixes=341 mismatches=0
CoreText prefixes=841 exact_columns=26912 mismatches=0
engine_oracle transcripts=17 prefix_checks=63 state_and_angle_mismatches=0 column_mismatches=0
CoreText bitmap ^q_nontransparent=131072 ^e_nontransparent=131072 differing_pixels=8912 ^e_colors=7
```

All 841 supported strings were reshaped in fresh buffers, with each column
compared to the calculated camera's primitive and with exact CoreText versus
HarfBuzz glyph agreement. All 341 legacy strings also matched the earlier
movement model and sector-column geometry. The engine test checks all 63
prefixes of 17 representative strings against actual Doom `(x,y,momx,momy,
angle)`, then compares the font's columns with those selected by the
engine-reported camera. It is not a native-renderer image comparison. As
before, the reduced model assumes unobstructed grounded motion with no
external forces; collisions, variable height, enemies and arbitrary other
inputs are not modeled. The bitmap test is offscreen and does not establish
editor behavior. With `MOTION_ORACLE` unset the engine check is skipped, and
the CoreText checks require macOS.

The shorter extended limit is an explicit **implementation bound**, not a
general proof that four-tick turning is impossible in fonts. With the
current one-glyph-per-camera-column selector layout, the uniform four-tick
eight-command graph measured:

```text
layer_states=[1, 7, 45, 291, 1881] cameras=1881 selectors=60192 base_glyphs=64309 outline_budget=1226
exceeded_true_type_glyph_limit_at_camera=890 outlines_at_least=1227 minimum_glyphs=65536
```

`measure_turning.py` stops when its lower bound exceeds the 65,535-glyph
TrueType limit; it does not build that oversized font or establish a shaper's
runtime limit. A different factored layout could change this result. The
turn model uses movement equations and the fine-angle table from the local
upstream Doom source; see the GPLv2 and WAD caveats below. No generated font
or map-derived data is checked in.

## Integrated movement and viewport

`integrated.py` builds a **single font** that shapes ordinary text such as
`^w..` into the viewport. With ligatures enabled, `^` seeds the player-one
spawn and up to four following characters from `w`, `s`, `.`, and `f` drive
the bounded movement graph from `motion_font/model.py`. The resulting numeric
position selects the view in the same GSUB pipeline; no runtime script,
encoded viewport text, or custom renderer is involved. The example
`^w` versus `^w..` includes movement from momentum on the two idle ticks.
`f` is an idle movement tick here, **not firing**. The spawn heading stays
fixed; there is no turning.

The four transition lookups operate on full `(x, y, momx, momy)` states. Only
after the last applicable transition, GSUB maps each state to its exact
16.16 `(x, y)` coordinate, discarding momentum for drawing. A multiple
substitution expands that coordinate to 32 `(coordinate, column)` selector
glyphs, and a final lookup maps each selector to a reusable outline. Thus
neither the viewport glyphs nor the geometry lookup are keyed by complete
transcripts or complete movement states. The generated font for the supplied
data has 121 layer states, 81 coordinates, 2,592 selectors and 167 reused
column outlines. The view uses one-font-unit edge quantization, not the static
probe's coarser eight-unit quantization.

For this bounded experiment only: shape `^` followed by zero to four of
those commands, with `liga` enabled. A fifth command is not simulated and
remains as a small visible marker after the viewport; invalid input, missing
seed, line wrapping, reshaping across editor runs, cursor placement and edits
within text are not solved. The viewport cannot establish gameplay, collision,
actors, door simulation, firing, variable heading or longer replay. Its
sector-aware wall projection remains deliberately approximate as described
below.
Neither distributing the font derived from the WAD nor movement-table data
has been cleared.

Build and run from the repository root, with `fonttools`, `uharfbuzz`, the
local `DOOM1.WAD`, the local Doom source, a C compiler, and macOS Swift for
CoreText tests:

```sh
PYTHONDONTWRITEBYTECODE=1 uv run --locked python view_font/integrated.py "$TMPDIR/e1m1-integrated.ttf"
MOTION_ORACLE=oracle/run PYTHONDONTWRITEBYTECODE=1 uv run --locked python -u view_font/test_integrated.py
PYTHONDONTWRITEBYTECODE=1 uv run --locked python -u view_font/test_sector.py
```

Observed with fontTools 4.69.1 and uharfbuzz 0.57.0 on macOS:

```text
ticks=4 graph_states=121 coordinates=81 selectors=2592 outlines=167 bytes=74596
independent ray distance checks=2592 mismatches=0
HarfBuzz prefixes=341 exact_columns=10912 mismatches=0 fresh_reshape_mismatches=0
^w vs ^w.. changed_columns=26
fifth_tick=unconsumed visible_command_marker
CoreText prefixes=341 exact_columns=10912 mismatches=0
engine_oracle transcripts=8 prefix_checks=34 state_mismatches=0 column_mismatches=0
CoreText bitmap ^w_nontransparent=131072 ^w.._nontransparent=131072 differing_pixels=1456 ^w.._colors=7
BSP portal destination checks=6127 mismatches=0 coincident_skipped=0
native DOOM BSP camera sectors=81 mismatches=0
Ran 5 tests ... OK
```

The test shapes all 341 bounded prefixes afresh and compares every output
glyph against the corresponding coordinate's columns, including exact
HarfBuzz/CoreText agreement. The preserved ray-distance check compares the
old **one-sided-wall subset** at all 81 coordinates against a separate
implicit-line implementation; it does not validate the new portal rendering.
The sector tests compare sampled portal destinations with the BSP sector on
the other side of each crossing, and compare the original Doom BSP routine
with all 81 camera subsectors. Analytic fixtures check transparent, partially
open and closed door openings, steps, and camera height; a separate real-WAD
fixture checks E1M1's closed door sector 4 and an explicit open override.
The oracle
executes the original engine for eight representative transcripts and checks
all 34 prefixes' position and momentum, then checks the shaped columns
against the engine's reported coordinates. It does not compare rendered
pixels against the engine.

### Sector projection and explicit door state

`sector.py` reuses the WAD reader and the earlier `bsp/check.py` fixed-point
BSP classifier. For each camera coordinate, it obtains the player sector
from the first seg's sidedef in the containing subsector, sets eye height to
that sector's floor plus 41 map units, sorts intersected linedefs by camera
depth, and walks connected front/back sectors. A two-sided opening is
`[max(floor), min(ceiling)]`. Projected lower/upper wall segments are clipped
to the current vertical window; the window is then clipped to the opening.
One-sided or closed openings terminate the ray. Multiple visible intervals
become separate contours of the reusable column glyph, over fixed-color sky and
floor background layers.

`build(path, ceilings={sector_index: height, ...})` and the command-line
`--ceiling SECTOR=HEIGHT` supply **build-time** sector ceiling state in map
units. For example:

```sh
PYTHONDONTWRITEBYTECODE=1 uv run --locked python view_font/integrated.py "$TMPDIR/open-door.ttf" --ceiling 4=128
```

The supplied WAD's sector 4 has floor and default ceiling 0; at the separately
tested point `(1528,-2496)`, setting its ceiling to 128 changes line 151 from
a closed barrier to an open portal. The 81 movement positions face away from
or cannot see that door: the override has no demonstrated effect on the
bounded font's output. This option does not identify doors automatically,
animate them, accept state at shape time, or ensure that the specified height
is a physically valid Doom door target. Heights below the selected sector's
floor and invalid sector indices are rejected.

This is not a Doom view renderer: no textures, lighting, sprites, masked
middle textures, real projected floor/ceiling planes, sky rules, fixed-point
view-angle/projection rounding, wall pegging or visplane clipping. The
constant sky/floor background is not a representation of sector planes.
It assumes a standing eye 41 units above the current floor, ignores the
engine's bob and changing view height, and does not simulate moving sector
geometry. Coincident vertex events are handled by a deterministic
sector-connectivity order; tangencies and complex simultaneous crossings
are not generally resolved or proven correct. No native Doom rendered
view or native ray-cast comparison was made; the BSP comparison only checks
classification and does not establish render equivalence.

The bitmap test uses CoreText and CoreGraphics with a 512-point font in an
offscreen RGBA context, without opening an editor or changing app settings.
It counts nontransparent pixels, distinct nontransparent RGBA values and
pixels differing between the two inputs; antialiasing contributes to the
color count. It demonstrates nonblank, state-dependent rasterization on that
system, not editor compatibility or an independent geometry/color oracle.
Without `MOTION_ORACLE`, that part of the test reports a skip. Non-macOS
systems skip the CoreText checks. The integrated font reads the existing MIT
movement model and the original id Software fine-angle table; the latter and
underlying movement behavior retain their upstream GPLv2 attribution and
license as documented in `motion_font/README.md`. The WAD is separate.

## Earlier static viewport probe

This source-only experiment generates a font which assembles a 32-column,
first-person **static** view using standard `liga` GSUB. It does not implement
movement, ticks, gameplay, doors, actors, textures, or the Doom renderer. It
reads the local `DOOM1.WAD` at build time; no WAD-derived font or data is
checked in. Whether redistribution of the resulting WAD-derived font is
permitted remains unresolved; do not treat this as a distributable game.

## Build and test

From the repository root, with Python 3 and a macOS Swift toolchain for the
CoreText check:

```sh
uv run --locked python view_font/view.py --font /tmp/e1m1-columns.ttf \
  --sample /tmp/e1m1-view.txt --coretext-cases /tmp/e1m1-cases.txt
uv run --locked python view_font/check_geometry.py
swift view_font/coretext.swift /tmp/e1m1-columns.ttf /tmp/e1m1-cases.txt
```

Observed on macOS, fontTools 4.69.1 and uharfbuzz 0.57.0:

```text
spawn=(1056, -3616, 90) positions=9 headings=8 columns=32 walls=302 reusable_shapes=105 font_bytes=20464
HarfBuzz states=72 columns=2304 mismatches=0
independent implicit-line ray checks=2304 mismatches=0 no_hit=0
CoreText states=72 columns=2304 mismatches=0
```

The sample is the spawn position looking **east**, not the spawn heading of
90 degrees. Install the locally generated font and use it on the sample text
in a ligature-enabled editor to try it. Color-capable COLRv0 renderers should
show sky, ground, and wall; an ordinary-outline fallback shows only the wall
silhouettes. These are expectations from the font tables, not editor or color
rasterization test results. No live editor was tested here. The PUA characters
are not intended to be typed individually, and the sample's backing text is
96 characters, not 32.

## Input contract for a future simulation

One viewport is 32 consecutive triplets `(position, heading, column)`. Each
triplet shapes into one reusable outline. Position characters are U+E000 to
U+E008, row-major offsets `(dx,dy)` with each coordinate in `[-16, 0, 16]`
relative to the WAD player-one spawn, `dy` outermost. Heading characters
U+E100 to U+E107 are `0, 45, ... 315` degrees, counterclockwise from east.
Column characters U+E200 to U+E21F go left to right. The sample is
`(U+E004 U+E100 U+E200) ... (U+E004 U+E100 U+E21F)`.

Position and heading are independent inputs, not a joint character or a
whole-frame glyph. Each of 2,304 GSUB ligatures selects one of 105 wall
geometry glyphs (numbers for the supplied WAD). COLRv0 layers add fixed sky
and ground. A movement implementation would need to compute/encode the same
position and heading independently for every triplet **inside the shaping
pipeline**, or devise a compatible broadcast mechanism. This probe does not
perform that propagation, and an external script generating new text is not a
solution to the ordinary-editor gameplay requirement. Unsupported states have
no behavior; no interpolation, collision or update rules are implied.

## Geometry and evidence limits

The builder reads the E1M1 spawn, vertices, linedefs, sidedefs and sectors. It
casts rays through a 90-degree horizontal field of view against all one-sided
linedefs, chooses the nearest intersection, projects that wall's sector floor
and ceiling with a fixed eye height of 41 above assumed zero spawn floor, and
quantizes vertical edges to eight font units. Two-sided linedefs are entirely
transparent, including doors and height changes. Thus the geometry can be
wrong even near the start, and wall clipping, sector visibility, floor/ceiling
heights along a ray and the original engine's projection are not represented.
The eye assumption is not dynamically tied to subsector or sector floor.

`check_geometry.py` independently solves the implicit line equation and tests
bounding boxes, comparing nearest ray distances for all 2,304 inputs. It uses
the same WAD parser and wall subset, so it does not independently verify WAD
interpretation, wall heights or Doom engine visibility. Shared-vertex ties can
select different linedef IDs; the test compares distance, not identity. The
endpoint tolerance in the builder matters: without it two rays missed a
shared endpoint and incorrectly hit distant walls. The HarfBuzz and CoreText
checks compare shaped glyph IDs against the compiler's expected primitives;
they establish neither pixel/color output nor editing behavior. They do not
constitute an engine comparison.

## License

Independent sources are MIT, copyright Scott Ratchford; see `LICENSE`. The
WAD is separate game data and is not relicensed or included here.
