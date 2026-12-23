# Shared arithmetic over two successive BSP nodes

`shared_stages.py` constructs one standard GSUB font that tests actual E1M1
node 34 and, when that branch reaches it, node 33. They are consecutive
diagonal nodes with different origins and coefficients. One selector-driven
Boolean circuit and one set of wire glyphs is used for both decisions.

```sh
font_ticks/.venv/bin/python bsp/shared_stages.py --coretext
```

Omit `--coretext` outside macOS. `--count` builds and counts the abstract
circuit without compiling a font. The experiment reads the local WAD and
compiles the original local DOOM side routine in a temporary directory.
Dependencies and licensing are described in `README.md`.

## Node selection and exact arithmetic

The initial state is node 34, with selector bit 0. Its origin and coefficient
bits are expressed in the shared circuit as constants, selector, or inverted
selector, according to their values for nodes 34 and 33. After the first
decision changes the state, the font clears the circuit scratch wires and
sets the selector to 1 **only if the state is node 33**. It then evaluates
the same gate network a second time, and uses the result only for node 33.
On other first-node branches the second calculation is harmless but still
runs. The selector chooses between two compiled-in sets of constants; it is
not yet a general interface for arbitrary node-supplied bit vectors.

The arithmetic is the generic construction in `GENERIC_ROUTE.md`: wrapping
32-bit deltas, sign shortcut, signed widened shift/add products, independent
right shifts and signed comparison. A conditional multiplier bit can depend
on the selector. The resulting route stops at node 33's child or at the
other child of node 34; it does not route the rest of E1M1.

## Coordinate preservation

The input contains a node-state glyph, **one** copy of the eight big-endian
two's-complement coordinate-byte glyphs, and zeroed scratch-wire glyphs.
GSUB expands each byte into itself followed by eight bit-wire glyphs. Thus
the original byte glyphs survive in their original order, with bit marks
interleaved. The two evaluations reuse those same bit wires; resetting
scratch does not reset or recompute coordinates. Both test shapers verify
all eight preserved byte glyphs and all 64 expanded bit glyphs.

Unlike the previous axis route's contiguous byte layout, these preserved
bytes have interleaved marks. A combined axis implementation would need a
compatible filtering strategy or a conversion step. This probe does not
integrate the persistent movement lanes or axis route, and expects a caller
to supply initialized scratch and the starting state.

## Result

On the supplied E1M1 data, with fontTools 4.60.1, uharfbuzz 0.52.0 and
macOS 27.3:

```text
shared circuit nodes=34,33; wires=2051; gates=1986
built glyphs=4364 lookups=5983 font bytes=330988 build=3.70s
CoreText shared-stage cases=462; mismatches=0
cases=462 second-node visits=252; HarfBuzz mismatches=0; shape=8.483ms/case
first sides=[252, 210]; second sides when visited=[177, 75]
```

Cases are the union of both nodes' boundary, signed-extreme and deterministic
random samples from `diagonal_generic.py`. Expected routing is obtained from
the locally compiled original `R_PointOnSide` at each visited node. Both
outcomes of each node were exercised. The two shapers matched all final
states, byte glyphs and coordinate bit glyphs. The indicated time covers
only HarfBuzz shaping on one machine, not input construction or editor
latency; it varied between runs.

## Scaling limit of this implementation

The arithmetic **wire layout and the 1,986 single-substitution output-gate
lookups are shared**, but GSUB schedules two separately declared sets of
1,986 contextual gate lookups, one for each stage. The second set is not a
free reuse of a single lookup schedule. Reset, selection, conversion and
route lookups add to the count.

Even assuming this exact two-node circuit could be reused unchanged for
every diagonal, the same scheme for 64 evaluations would need at least
`1,986 × (1 shared set + 64 stage sets) = 129,090` gate-related lookups,
before conversion and routing: above the 16-bit OpenType lookup-count limit.
At 33 evaluations this lower bound is already 67,524. This is an estimate
for *this schedule*, not a font compiled with an invalid table and not a
proof that another shared schedule cannot fit. Moreover, supporting all
64 nodes' coefficients and origins would require a more general constant
input/selection mechanism, which is not included in that estimate.

Potential next work is a compact reusable schedule or staged interpreter
whose lookup count does not grow by the complete gate count per node. It
must retain the exact arithmetic and be verified in both engines before
being used to claim a complete BSP route. This result is not a full-map
traversal, editor test, movement integration, or gameplay.
