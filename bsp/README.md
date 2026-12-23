# Finite E1M1 subsector GSUB experiment

`check.py` reads the local `DOOM1.WAD`, computes a finite point-to-subsector
lookup independently, constructs an in-memory TrueType font with actual GSUB
single substitutions, and checks the shaped glyph IDs with HarfBuzz. It also
compiles the **actual** `R_PointOnSide`, `R_PointInSubsector` and `FixedMul`
function bodies from the local `DOOM/linuxdoom-1.10` sources into a temporary
library and compares against those routines. Neither the font nor the
WAD-derived sample data is saved in this directory.

Run from the repository root using a C compiler and a Python 3 environment
with fontTools and uharfbuzz. For example:

```sh
python -m pip install fonttools==4.60.1 uharfbuzz==0.52.0
python bsp/check.py
```

Observed with fontTools 4.60.1 and uharfbuzz 0.52.0:

```text
nodes=236 subsectors=237 grid=805 boundary_unique=2230 total_unique=3016
distinct subsectors reached=237; font bytes=44316
direct partition-side checks=2360; sampled line points with both sides=472
original DOOM mismatches=0; HarfBuzz GSUB mismatches=0 of 3016
```

## Representation and tests

Coordinates are signed DOOM 16.16 fixed-point integers. The input alphabet is
one BMP private-use character per **sampled coordinate pair**, assigned in
sorted `(x,y)` order starting at U+E000. A GSUB `liga` substitution maps each
input glyph directly to an output glyph named for its computed subsector
index. The test shapes the entire input alphabet and compares every output
glyph ID to the computed indices. The Python classifier is also checked at
each sampled coordinate against the original routine. This is a precomputed
lookup table, **not** a GSUB implementation of BSP traversal or general
coordinate arithmetic.

The points comprise a 128-map-unit grid spanning the node origins and, for
each partition, its origin and halfway point along its direction, each
accompanied by the four axis neighbours one fixed-point quantum (1/65536
map unit) away. The sets overlap, so their separate counts do not sum to the
total. At both points on every node's partition, all five side results are
also compared directly to the original `R_PointOnSide`, regardless of
whether that partition is traversed from the root. All 472 such groups
include points on both sides. This tests Doom's specific tie and fixed-point
rounding behavior, not an idealized real-number line test.

The temporary C harness supplies minimal node and subsector structures and
the WAD node fields; it does not initialize the full engine. The compiled
functions themselves are extracted without modification. Compilation uses
`-fwrapv`; as with the original engine's signed shifts, this experiment
assumes the behavior of the tested compiler/platform. This is not a proof
for arbitrary fixed-point input or other C implementations.

## Limits

Only these 3,016 coordinates are representable; every other position is
unsupported. The private-use characters encode whole positions, not separate
x and y digits, and no rules update position, process commands, traverse the
tree dynamically, render a scene, or implement collision, actors or doors.
Reaching every subsector in this sample does not establish complete map
coverage or gameplay. The generated font is tested in one HarfBuzz version,
not ordinary editors or multiple shaping engines. Feature settings and
private-use text handling can vary between applications. The test does not
establish that distributing WAD-derived substitutions is permitted.

## Licensing

The independent code and documentation here are MIT licensed; see `LICENSE`
and the Scott Ratchford credit there. At runtime the harness extracts and
compiles separately supplied id Software DOOM source, which remains subject
to its upstream GPL license and notices in `DOOM/`; this MIT license does not
relicense it. The WAD is separately licensed game data and is not included.
