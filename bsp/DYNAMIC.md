# Separate-axis dynamic BSP traversal

This experiment builds a real OpenType GSUB font from the locally supplied
E1M1 BSP. Unlike `check.py`'s point-to-leaf lookup, its rules represent
**individual node predicates** and follow the tree during shaping.

```sh
uv run --locked python bsp/dynamic.py
# On macOS with Swift and CoreText:
uv run --locked python bsp/dynamic.py --coretext
```

Requires the dependencies of the baseline `check.py`: Python, fontTools,
uharfbuzz, a C compiler, the local WAD and the local DOOM source. The optional
CoreText check also needs macOS and Swift. Font and samples exist only in
memory or a temporary directory; no generated map data or binaries are placed
in the source tree. The temporary original-engine harness comes from the
baseline and compiles function bodies from the separately licensed upstream
source; see `README.md` and `LICENSE`.

## Encoding and traversal

Each input is exactly three Unicode private-use characters: a root-node state,
one X value and one Y value. Each X and Y has its own glyph; coordinates are
signed 16.16 fixed-point values drawn from separate finite alphabets. Node and
leaf states are internal glyphs. A lookup for each reachable node substitutes
the current node to one of its children in the context of the following X and
Y glyphs:

```fea
rsub node' @x_values @y_values by child;
```

Classes describe the node's side predicate over the bounded Cartesian
coordinate alphabet. For each node, X values with identical Y-side sets are
grouped; the two possible Y classes select the two children. Rules are
computed from the node geometry and Doom's side arithmetic, **not** from
point-to-leaf results. Lookups are topologically ordered parent before child
so the state advances from the root to a leaf in one shaping pass. The X and
Y glyphs remain unchanged. We compare the resulting leaf and both axis glyphs
with the output of the original local `R_PointInSubsector`, with each point
shaped independently.

The coordinate alphabet contains a 256-map-unit grid spanning the node
origins and neighbourhoods of nine actual partition origins. For each of
three vertical, three horizontal and three diagonal partitions, the latter
consists of the origin and four axis neighbours one fixed-point quantum away.
These partitions were selected so that, among these five points, the
root-to-leaf paths visit that partition on both sides. Direct checks of all
45 node/point side results against original `R_PointOnSide` cover the
partition-line tie and its neighbours even where a point's own path does not
visit that node. The full Cartesian product of the resulting X and Y
alphabets is checked through the font.

## Observed result

On the supplied WAD and local DOOM source, fontTools 4.60.1, uharfbuzz
0.52.0 and macOS 27.3:

```text
CoreText independently shaped positions=1209; mismatches=0
reachable nodes=236; x values=39; y values=31; independent shapes=1209
boundary checks=45 (3 partitions per orientation, 5 points each)
glyphs=544; lookups=236; reverse rules=1357; classes=201; font bytes=36444
HarfBuzz traversal versus original DOOM mismatches=0
```

The CoreText check creates a `CTFont` from the generated font and inspects the
glyphs of independently shaped `CTLine`s. It is not an editor integration
test. Both shaping tests depend on standard `liga` being enabled; they do not
establish that an editor preserves private-use characters or shapes these
lookups in the same way.

## Limits

Only the finite Cartesian product of the selected 39 X and 31 Y values is
represented. Arbitrary 16.16 positions are not supported or quantized by the
font; callers must supply a represented value. The font carries no movement,
state persistence, collision, rendering, or gameplay. The partition-rule
compiler inherits the baseline's tested-platform assumptions about signed
fixed-point operations. More coordinates can increase class, rule and font
size substantially, and OpenType table limits or shaping-engine limits may
become binding. The two engine-level tests do not establish cross-editor or
cross-platform compatibility. WAD-derived font distribution permission
remains unconfirmed.
