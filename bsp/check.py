#!/usr/bin/env python3
"""Finite E1M1 point-to-subsector GSUB experiment; see README.md."""
import ctypes
import io
import os
from pathlib import Path
import struct
import subprocess
import tempfile

from fontTools.fontBuilder import FontBuilder
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.pens.ttGlyphPen import TTGlyphPen
import uharfbuzz as hb

ROOT = Path(__file__).resolve().parent.parent
UNIT = 65536


def wad_lumps(path):
    data = path.read_bytes()
    magic, count, directory = struct.unpack_from("<4sii", data)
    assert magic in (b"IWAD", b"PWAD")
    entries = [struct.unpack_from("<ii8s", data, directory + 16 * i)
               for i in range(count)]
    start = next(i for i, (_, _, name) in enumerate(entries)
                 if name.rstrip(b"\0") == b"E1M1")
    lumps = {}
    for offset, length, name in entries[start + 1:]:
        name = name.rstrip(b"\0").decode("ascii")
        if name in ("THINGS", "LINEDEFS", "SIDEDEFS", "VERTEXES",
                    "SEGS", "SSECTORS", "NODES", "SECTORS", "REJECT", "BLOCKMAP"):
            lumps[name] = data[offset:offset + length]
        else:
            break
    return lumps


def nodes_from_wad(data):
    assert len(data) % 28 == 0
    result = []
    for i in range(0, len(data), 28):
        values = struct.unpack_from("<hhhh8hHH", data, i)
        result.append((*(v * UNIT for v in values[:4]), *values[-2:]))
    return result


def _s32(value):
    value &= 0xffffffff
    return value - 0x100000000 if value & 0x80000000 else value


def side(x, y, node):
    nx, ny, ndx, ndy, _, _ = node
    if ndx == 0:
        return int(ndy > 0) if x <= nx else int(ndy < 0)
    if ndy == 0:
        return int(ndx < 0) if y <= ny else int(ndx > 0)
    dx, dy = _s32(x - nx), _s32(y - ny)
    if (ndy ^ ndx ^ dx ^ dy) & 0x80000000:
        return int(bool((ndy ^ dx) & 0x80000000))
    left = _s32(((ndy >> 16) * dx) >> 16)
    right = _s32((dy * (ndx >> 16)) >> 16)
    return int(right >= left)


def subsector(x, y, nodes):
    if not nodes:
        return 0
    index = len(nodes) - 1
    while not index & 0x8000:
        node = nodes[index]
        index = node[4 + side(x, y, node)]
    return index & 0x7fff


def original_library(directory, nodes):
    # Compile the actual function bodies from the local GPL source, without
    # copying upstream source into this independent workstream.
    main = (ROOT / "DOOM/linuxdoom-1.10/r_main.c").read_text()
    fixed = (ROOT / "DOOM/linuxdoom-1.10/m_fixed.c").read_text()
    on_side = main[main.index("int\nR_PointOnSide\n"):main.index("\n\nint\nR_PointOnSegSide")]
    point = main[main.index("subsector_t*\nR_PointInSubsector\n"):main.index("\n\n\n//\n// R_SetupFrame")]
    mul = fixed[fixed.index("fixed_t\nFixedMul\n"):fixed.index("\n\n\n//\n// FixedDiv")]
    preamble = """
#include <stdint.h>
typedef int32_t fixed_t;
#define FRACBITS 16
#define NF_SUBSECTOR 0x8000
typedef struct { fixed_t x,y,dx,dy; unsigned short children[2]; } node_t;
typedef struct { int unused; } subsector_t;
static node_t storage[65536], *nodes = storage;
static subsector_t subs[32768], *subsectors = subs;
static int numnodes;
"""
    wrapper = """
void add_node(int x,int y,int dx,int dy,int a,int b) {
  node_t *n=&storage[numnodes++];
  n->x=x; n->y=y; n->dx=dx; n->dy=dy;
  n->children[0]=a; n->children[1]=b;
}
int query(int x,int y) { return (int)(R_PointInSubsector(x,y)-subsectors); }
int query_side(int i,int x,int y) { return R_PointOnSide(x,y,&nodes[i]); }
"""
    cfile, library = directory / "original.c", directory / "original.dylib"
    cfile.write_text(preamble + mul + on_side + point + wrapper)
    subprocess.run([os.environ.get("CC", "cc"), "-shared", "-fPIC", "-O0",
                    "-fwrapv", str(cfile), "-o", str(library)], check=True)
    lib = ctypes.CDLL(str(library))
    lib.add_node.argtypes = [ctypes.c_int] * 6
    lib.query.argtypes = [ctypes.c_int] * 2
    lib.query.restype = ctypes.c_int
    lib.query_side.argtypes = [ctypes.c_int] * 3
    lib.query_side.restype = ctypes.c_int
    for node in nodes:
        lib.add_node(*node)
    return lib


def sample_points(nodes):
    # A coarse fixed grid spanning the nodes, plus samples at and immediately
    # either side of each partition origin and a second point on its line.
    xs = [n[0] // UNIT for n in nodes]
    ys = [n[1] // UNIT for n in nodes]
    grid = {(x * UNIT, y * UNIT)
            for x in range((min(xs) // 128) * 128, max(xs) + 128, 128)
            for y in range((min(ys) // 128) * 128, max(ys) + 128, 128)}
    boundary = set()
    for x, y, dx, dy, _, _ in nodes:
        for px, py in ((x, y), (x + dx // 2, y + dy // 2)):
            for ox, oy in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)):
                boundary.add((px + ox, py + oy))
    return sorted(grid | boundary), len(grid), len(boundary)


def make_font(points, results):
    assert len(points) <= 0x1900  # BMP private-use area E000..F8FF
    inputs = [f"p{i}" for i in range(len(points))]
    outputs = [f"s{i}" for i in sorted(set(results))]
    order = [".notdef"] + inputs + outputs
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap({0xE000 + i: name for i, name in enumerate(inputs)})
    pen = TTGlyphPen(None)
    empty = pen.glyph()
    fb.setupGlyf({name: empty for name in order})
    fb.setupHorizontalMetrics({name: (500, 0) for name in order})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "BSP finite test", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    fb.setupMaxp()
    rules = "\n".join(f"sub {name} by s{result};"
                      for name, result in zip(inputs, results))
    addOpenTypeFeaturesFromString(fb.font, "feature liga {\n" + rules + "\n} liga;")
    stream = io.BytesIO()
    fb.font.save(stream)
    return stream.getvalue(), order


def main():
    lumps = wad_lumps(ROOT / "DOOM1.WAD")
    nodes = nodes_from_wad(lumps["NODES"])
    num_subsectors = len(lumps["SSECTORS"]) // 4
    points, grid_count, boundary_count = sample_points(nodes)
    results = [subsector(x, y, nodes) for x, y in points]
    assert all(0 <= result < num_subsectors for result in results)
    with tempfile.TemporaryDirectory(prefix="doom-bsp-") as tmp:
        original = original_library(Path(tmp), nodes)
        mismatches = [(p, r, original.query(*p)) for p, r in zip(points, results)
                      if r != original.query(*p)]
        side_checks = 0
        crossings = 0
        for i, node in enumerate(nodes):
            x, y, dx, dy = node[:4]
            for px, py in ((x, y), (x + dx // 2, y + dy // 2)):
                neighbours = [(px + ox, py + oy)
                              for ox, oy in ((0, 0), (-1, 0), (1, 0),
                                             (0, -1), (0, 1))]
                sides = [side(a, b, node) for a, b in neighbours]
                assert sides == [original.query_side(i, a, b) for a, b in neighbours]
                side_checks += len(sides)
                crossings += len(set(sides)) == 2
    assert not mismatches, mismatches[:10]
    font_bytes, order = make_font(points, results)
    face = hb.Face(font_bytes)
    font = hb.Font(face)
    buffer = hb.Buffer()
    buffer.add_str("".join(chr(0xE000 + i) for i in range(len(points))))
    buffer.guess_segment_properties()
    hb.shape(font, buffer, {"liga": True})
    actual = [order[info.codepoint] for info in buffer.glyph_infos]
    expected = [f"s{r}" for r in results]
    assert actual == expected
    print(f"nodes={len(nodes)} subsectors={num_subsectors} grid={grid_count} "
          f"boundary_unique={boundary_count} total_unique={len(points)}")
    print(f"distinct subsectors reached={len(set(results))}; font bytes={len(font_bytes)}")
    print(f"direct partition-side checks={side_checks}; sampled line points with both sides={crossings}")
    print(f"original DOOM mismatches=0; HarfBuzz GSUB mismatches=0 of {len(points)}")


if __name__ == "__main__":
    main()
