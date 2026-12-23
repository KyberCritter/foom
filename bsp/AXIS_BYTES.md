# Exact byte comparisons for axis-aligned BSP nodes

This experiment uses **four byte glyphs per coordinate**, rather than one
glyph for every allowed coordinate value. It builds two valid in-memory
OpenType fonts from the supplied local E1M1 nodes:

```sh
font_ticks/.venv/bin/python bsp/axis_bytes.py --coretext
font_ticks/.venv/bin/python bsp/axis_bytes.py --route --coretext
```

Omit `--coretext` outside macOS. Dependencies and licensing are as in
`README.md`; `axis_coretext.swift` requires macOS and Swift. The fonts and
CoreText test samples are written only inside a temporary directory.

## Integration contract

Each input is nine glyphs:

```text
node-state  X3 X2 X1 X0  Y3 Y2 Y1 Y0
```

Each axis is a signed **32-bit two's-complement DOOM 16.16 integer**. `X3`
and `Y3` are the most significant raw bytes, and `X0` and `Y0` the least
significant. All eight positions share the same 256 byte glyphs, named
`d0` through `d255`; their position supplies their significance. For example,
`-65536` is `FF FF 00 00` and `1` fixed-point quantum is `00 00 00 01`.
The experiment assigns private-use characters to the initial node state and
byte glyphs solely to drive the shaping tests. A movement implementation
would need to produce these exact glyph states in this order; no movement
integration is included.

Four sequential reverse-context GSUB stages compare the relevant axis against
the node's compile-time coordinate. The first stage orders byte values by
`byte XOR 0x80`, converting the sign byte's two's-complement ordering into
unsigned order. The remaining stages compare bytes as unsigned. A state
advances to the next stage only while the prefix is equal; otherwise it
immediately becomes the appropriate result. An exact four-byte equality
takes Doom's `<=` branch. This gives the same comparison as a signed 32-bit
integer for **any** eight input byte values; that conclusion is about the
comparison construction, not an exhaustive test of all 2^32 values.

In the default font all 172 nodes are independent inputs, and the output
state is `b0` or `b1`. In `--route`, each output is the chosen child state
instead. Four lookups per axis node are ordered parent before child, so the
font continues through subsequent axis-aligned nodes. It stops at either a
subsector glyph `sN` or an unresolved diagonal state `nN_0`. Coordinates
are untouched. All axis nodes, not just the root, are usable as starting
states, which also supports testing nodes behind diagonal partitions.

## Observed results

With fontTools 4.60.1, uharfbuzz 0.52.0, macOS 27.3 and the local WAD:

| Metric | Independent comparator | Axis-only routing |
|---|---:|---:|
| Axis nodes (vertical / horizontal) | 172 (81 / 91) | 172 (81 / 91) |
| Glyphs, including 256 byte glyphs | 947 | 1,248 |
| GSUB lookups | 4 | 688 |
| Reverse-substitution rules | 1,693 | 1,693 |
| Font bytes | 56,760 | 66,912 |
| Independently shaped cases | 9,282 | 9,282 |
| HarfBuzz mismatches vs original | 0 | 0 |
| CoreText mismatches vs original | 0 | 0 |

The route test visited 16,010 axis states across the 9,282 cases and produced
198 distinct diagonal-or-leaf outputs. Every case starts at one of the 172
axis nodes, including the root. At each visited axis node, its expected
branch comes from the locally compiled original `R_PointOnSide` function;
the comparison ends at the first diagonal or subsector. Cases include each
node's exact threshold, one 16.16 quantum on either side, signed extrema,
byte-carry boundaries, and 32 reproducible pseudorandom signed values per
node. The unused axis varies independently among edge values.

One local run measured 0.7 microseconds per HarfBuzz shape call for the
comparator and 1.7 microseconds for routing, excluding buffer setup, font
construction, oracle execution and Python overhead outside the timed call.
These are indicative single-machine measurements, not editor latency or
scalability ceilings. The fonts are ordinary valid fonts and are tested in
HarfBuzz and CoreText, but not in editors. `liga` must be enabled.

## Remaining work

The 64 diagonal nodes are explicitly unresolved. No full root-to-leaf result
is claimed when one is reached, and no continuous diagonal arithmetic,
movement, collision, frame rendering or gameplay is implemented. A future
integration needs to reconcile the diagonal comparison and movement glyph
representation with this byte layout and arrange lookup order across *both*
node types. The 688-lookup route demonstrates a cost of the straightforward
per-node schedule; it is not evidence that larger maps or richer arithmetic
fit font or shaping-engine limits. The distribution status of fonts derived
from the WAD remains unresolved.
