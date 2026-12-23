# E1M1 column viewport probe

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
python3 -m pip install fonttools==4.69.1 uharfbuzz==0.57.0
python3 view_font/view.py --font /tmp/e1m1-columns.ttf \
  --sample /tmp/e1m1-view.txt --coretext-cases /tmp/e1m1-cases.txt
python3 view_font/check_geometry.py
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
