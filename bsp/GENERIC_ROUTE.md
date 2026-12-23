# Generic diagonal arithmetic and partial hybrid route

These experiments preserve the independent axis and diagonal probes. They
read the local WAD and compile the local original DOOM routines at runtime;
they leave no generated font or WAD-derived table in the source tree.

```sh
font_ticks/.venv/bin/python bsp/diagonal_generic.py --coretext
font_ticks/.venv/bin/python bsp/diagonal_generic.py --census
font_ticks/.venv/bin/python bsp/hybrid_route.py --coretext
```

Omit `--coretext` outside macOS. The generic probe also accepts `--nodes`
followed by local node indices. See `README.md`, `AXIS_BYTES.md` and
`DIAGONAL_BITS.md` for dependencies, licensing and the existing layouts.

## Generic signed product

The circuit retains the original 32-bit wrapped coordinate deltas and Doom's
sign shortcut. On the multiply path, each signed delta is sign-extended to
48 bits and multiplied by the corresponding signed node coefficient using
constant shift/add; negative coefficients negate the 48-bit result. Modular
48-bit arithmetic suffices because bits 16–47 of the signed product are
exactly the 32 bits obtained by arithmetic right shift 16 followed by
conversion to `fixed_t`. The two products are shifted **separately**, then
compared as signed 32-bit values. This construction handles non-power-of-two
coefficients and the result truncation; it does not compare unshifted cross
products.

On the local E1M1, five independently compiled node fonts gave the following
results with fontTools 4.60.1, uharfbuzz 0.52.0 and macOS 27.3. The
coefficients are `(node.dx >> 16, node.dy >> 16)`. All 367 cases per node
matched the original `R_PointOnSide` in **both** HarfBuzz and CoreText.

| Node | Coefficients | Wires | GSUB lookups | Font bytes | HarfBuzz ms/case |
|---:|---:|---:|---:|---:|---:|
| 4 | (-40, -288) | 907 | 1,702 | 146,032 | 0.500 |
| 33 | (-240, 64) | 938 | 1,764 | 151,208 | 0.542 |
| 34 | (-64, -136) | 763 | 1,414 | 128,232 | 0.342 |
| 35 | (152, 64) | 639 | 1,166 | 115,692 | 0.284 |
| 36 | (-280, -40) | 1,077 | 2,042 | 167,072 | 0.693 |

Cases include actual partition-line samples and axis-neighbouring quanta,
signed extremes, reproducible random inputs and wrapped delta cases. For
each node there were 29–31 shifted-product ties and 10–11 cases where
comparing the unshifted products would disagree. Timings measure only the
HarfBuzz call and are not editor latency.

## One-font partial routing

`hybrid_route.py` builds one font combining the existing axis route with the
generic circuit for diagonal node 52, whose coefficients are (-144, 40).
It computes that circuit before traversal, then schedules its state
substitution at the node's topological position among the axis lookups.
Feature lookup declaration order matters: a first attempt that declared the
diagonal lookup after the axis lookups stopped at its axis child; placing
the lookup in actual parent-before-child order fixed that failure.

The input contains a state and the eight byte glyphs used by axis routing,
then an anchor, a **second explicit copy** of those bytes, and initialized
scratch lanes. The second copy is expanded to circuit bits, leaving the first
copy intact for later axis nodes. The caller currently supplies both copies;
the font does not make them or check that they agree. The diagonal circuit
is evaluated unconditionally even for paths that never visit node 52.
Existing private-use assignments are font-local, and this test does not
establish an interface to persistent movement state.

Observed with both HarfBuzz and CoreText:

```text
CoreText hybrid cases=734; mismatches=0
selected diagonal=52; x/y coefficient=(-144,40)
glyphs=2797 lookups=2127 font bytes=209564
independent cases=734 diagonal visits=456 subsector outputs=386; HarfBuzz mismatches=0
root-start cases=367; chosen diagonal visits=89; original R_PointInSubsector leaf checks=76
```

Half the inputs start at the root; the other half start at node 52 to
exercise its decisions directly. The oracle uses the original
`R_PointOnSide` at every visited node. When the partial route stops at an
unimplemented diagonal, the expected result is that unresolved node, not a
leaf. For every root-start case that does reach a leaf, it additionally
checks the original `R_PointInSubsector`. The test also verifies that the
first copy of the eight coordinate bytes survives shaping.

## Why this is not an all-node route

No combined all-diagonal font was built. A reproducible census of the current
independent circuit construction for all 64 diagonals reports 49,353 wires
and 45,257 gates. Giving each circuit its own two glyphs per wire would
require 98,706 binary-wire glyphs before routing or byte glyphs, exceeding
OpenType's 16-bit glyph-count limit. With the fontTools encoding observed
here, the gate lookups alone are estimated at 90,514, also exceeding a
16-bit lookup count. The census does not compile an invalid font, and this
is **not** a proof that a shared, staged or otherwise redesigned
implementation cannot fit. It explains why simply combining these
independent circuits cannot be the full route.

Potential next steps include shared/reusable scratch wires, node-dependent
constants, fewer gate lookups, stage-by-depth scheduling, and an in-font
coordinate-copy or persistent-bit interface. Such a design would need its own
size and latency measurements and full oracle checks. The present hybrid
font stops at 63 of the 64 diagonal nodes, has not been tested in editors,
and does not establish complete traversal, movement or gameplay.
