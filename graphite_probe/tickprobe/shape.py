"""Shaper interfaces for the same Graphite-and-GSUB Tick Probe font.

Three independent probes are exposed:

* HarfBuzz built WITH Graphite2 (``tools/hb_pick.c``): can force
  ``graphite2``, force ``ot``, or leave shaper selection automatic.
* System ``uharfbuzz`` wheel: its HarfBuzz reports no graphite2 shaper, so it
  exercises the OpenType/GSUB path in this same font.
* Graphite2's standalone ``gr2fonttest`` engine: parses the Graphite tables
  directly, without HarfBuzz or GSUB.
"""

from __future__ import annotations

import ctypes
import functools
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import uharfbuzz as hb

from .model import (
    BASE_GLYPHS,
    COMMAND_CHARS,
    CONTROL_GLYPHS,
    State,
    decode_advance,
    expected_control_layout,
    expected_graphite_layout,
    expected_total_width,
)
from .toolchain import Toolchain

PROBE_DIRECTION = "ltr"
PROBE_SCRIPT = "Latn"
PROBE_LANGUAGE = "en"

BASE_GLYPH_SET = set(BASE_GLYPHS.values())
CONTROL_GLYPH_SET = set(CONTROL_GLYPHS.values())


@dataclass(frozen=True)
class ShapedGlyph:
    gid: int
    name: str
    cluster: int
    advance: int
    x_offset: int = 0
    y_offset: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "gid": self.gid,
            "name": self.name,
            "cluster": self.cluster,
            "advance": self.advance,
            "x_offset": self.x_offset,
            "y_offset": self.y_offset,
        }


@dataclass(frozen=True)
class ProbeResult:
    text: str
    requested_shaper: str
    shaper_family: str
    glyphs: tuple[ShapedGlyph, ...]
    width: int
    features: tuple[str, ...] = ()
    engine_version: str = ""
    available_shapers: tuple[str, ...] = ()

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(glyph.name for glyph in self.glyphs)

    @property
    def advances(self) -> tuple[int, ...]:
        return tuple(glyph.advance for glyph in self.glyphs)

    @property
    def clusters(self) -> tuple[int, ...]:
        return tuple(glyph.cluster for glyph in self.glyphs)

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "requested_shaper": self.requested_shaper,
            "shaper_family": self.shaper_family,
            "engine_version": self.engine_version,
            "available_shapers": list(self.available_shapers),
            "features": list(self.features),
            "width": self.width,
            "glyphs": [glyph.to_dict() for glyph in self.glyphs],
        }


def _clean_features(features: dict[str, int] | list[str] | tuple[str, ...] | None):
    if features is None:
        return []
    if isinstance(features, dict):
        return [f"{tag}={int(value)}" for tag, value in features.items()]
    return [str(item) for item in features]


def shape_hb_pick(
    font_path: str | Path,
    text: str,
    shaper: str = "graphite2",
    toolchain: str | Path | None = None,
    features: dict[str, int] | list[str] | tuple[str, ...] | None = None,
) -> ProbeResult:
    """Shape with HarfBuzz built with Graphite2, selecting the shaper explicitly.

    ``shaper`` is ``"graphite2"``, ``"ot"`` or ``"auto"``. In ``"auto"`` mode
    HarfBuzz's own shaper order decides; in our build that selects Graphite.
    """
    tc = Toolchain.from_root(toolchain)
    feature_args = _clean_features(features)
    command = [
        str(tc.hb_pick),
        str(font_path),
        text,
        shaper,
        *feature_args,
    ]
    proc = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"hb_pick failed ({proc.returncode}) for shaper={shaper!r}, "
            f"text={text!r}:\nstdout: {proc.stdout}\nstderr: {proc.stderr}"
        )
    raw = json.loads(proc.stdout)
    if not raw.get("shaped"):
        raise RuntimeError(f"hb_pick reported shaped=false: {raw}")
    glyphs = tuple(
        ShapedGlyph(
            gid=int(item["gid"]),
            name=str(item["name"]),
            cluster=int(item["cluster"]),
            advance=int(item["advance"]),
            x_offset=int(item["x_offset"]),
            y_offset=int(item["y_offset"]),
        )
        for item in raw["glyphs"]
    )
    return ProbeResult(
        text=text,
        requested_shaper=shaper,
        shaper_family=f"HarfBuzz {raw['hb_version']} (shaper list selects {shaper})",
        glyphs=glyphs,
        width=int(raw["width"]),
        features=tuple(feature_args),
        engine_version=str(raw["hb_version"]),
        available_shapers=tuple(hb_pick_available_shapers(toolchain=toolchain)),
    )


def hb_pick_available_shapers(
    toolchain: str | Path | None = None,
) -> tuple[str, ...]:
    tc = Toolchain.from_root(toolchain)
    proc = subprocess.run(
        [str(tc.hb_pick), "--list-shapers"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"hb_pick --list-shapers failed: {proc.stderr}")
    return tuple(json.loads(proc.stdout))


@functools.lru_cache(maxsize=1)
def uharfbuzz_available_shapers() -> tuple[str, ...]:
    """Ask the bundled uharfbuzz shared library for its HarfBuzz shaper list."""
    package_dir = Path(hb.__file__).resolve().parent
    candidates = sorted(package_dir.glob("_harfbuzz*.so")) + sorted(
        package_dir.glob("_harfbuzz*.dylib")
    )
    if not candidates:
        raise RuntimeError(f"could not find uharfbuzz shared library in {package_dir}")
    lib = ctypes.CDLL(str(candidates[0]))
    lib.hb_shape_list_shapers.restype = ctypes.POINTER(ctypes.c_char_p)
    array = lib.hb_shape_list_shapers()
    shapers: list[str] = []
    index = 0
    while array[index]:
        shapers.append(array[index].decode("utf-8"))
        index += 1
    return tuple(shapers)


def shape_uharfbuzz(
    font_path: str | Path,
    text: str,
    features: dict[str, int] | list[str] | tuple[str, ...] | None = None,
) -> ProbeResult:
    """Shape with the uharfbuzz wheel, which has no Graphite2 shaper."""
    feature_list = _clean_features(features)
    hb_features: dict[str, int] = {}
    for item in feature_list:
        tag, _, value = item.partition("=")
        lowered = value.lower()
        if lowered in ("", "on", "true"):
            hb_features[tag] = 1
        elif lowered in ("off", "false"):
            hb_features[tag] = 0
        else:
            hb_features[tag] = int(value)

    data = Path(font_path).read_bytes()
    face = hb.Face(data)
    upem = int(face.upem)
    font = hb.Font(face)
    font.scale = (upem, upem)

    buffer = hb.Buffer()
    buffer.add_str(text)
    buffer.script = PROBE_SCRIPT
    buffer.language = PROBE_LANGUAGE
    buffer.direction = PROBE_DIRECTION
    hb.shape(font, buffer, hb_features)

    glyphs: list[ShapedGlyph] = []
    infos = buffer.glyph_infos or []
    positions = buffer.glyph_positions or []
    for info, pos in zip(infos, positions):
        name = font.get_glyph_name(info.codepoint) or f"gid{info.codepoint}"
        glyphs.append(
            ShapedGlyph(
                gid=int(info.codepoint),
                name=name,
                cluster=int(info.cluster),
                advance=int(pos.x_advance),
                x_offset=int(pos.x_offset),
                y_offset=int(pos.y_offset),
            )
        )
    return ProbeResult(
        text=text,
        requested_shaper="uharfbuzz",
        shaper_family=f"uharfbuzz {hb.__version__} (HarfBuzz {hb.version_string()}, no Graphite2 shaper)",
        glyphs=tuple(glyphs),
        width=sum(glyph.advance for glyph in glyphs),
        features=tuple(feature_list),
        engine_version=str(hb.version_string()),
        available_shapers=tuple(uharfbuzz_available_shapers()),
    )


_GR2_ROW = re.compile(
    r"^\s*(\d+)\s+(\d+)\s+-?\d+@-?\d+,-?\d+\s+"
    r"(-?[\d.]+)\s+(-?[\d.]+)\s+(\d+)\s+(\d+)\s+"
)
_GR2_WIDTH = re.compile(r"Advance width\s*=\s*(-?[\d.]+)")


def parse_gr2fonttest(
    output: str, glyph_order: list[str]
) -> tuple[tuple[ShapedGlyph, ...], int]:
    """Parse gr2fonttest -pt 1000 output.

    gr2fonttest reports glyph IDs, x/y positions and total advance width, not
    per-glyph advances. Per-glyph advances are derived as position differences
    and (for the last glyph) total width minus last position.
    """
    rows: list[tuple[int, int, int]] = []
    total_width: int | None = None
    for line in output.splitlines():
        match = _GR2_ROW.match(line)
        if match:
            position_index = int(match.group(1))
            gid = int(match.group(2))
            x = float(match.group(3))
            y = float(match.group(4))
            if abs(y) > 1e-6:
                raise ValueError(f"unexpected non-zero y position in gr2fonttest: {line}")
            rows.append((position_index, gid, round(x)))
            continue
        width_match = _GR2_WIDTH.search(line)
        if width_match:
            total_width = round(float(width_match.group(1)))
    if total_width is None:
        raise ValueError(f"gr2fonttest output has no advance width:\n{output}")
    if not rows:
        return (), total_width
    rows.sort(key=lambda row: row[0])
    if [row[0] for row in rows] != list(range(len(rows))):
        raise ValueError(f"unexpected gr2fonttest positions: {rows}")
    xs = [row[2] for row in rows]
    advances = [xs[i + 1] - xs[i] for i in range(len(rows) - 1)]
    advances.append(total_width - xs[-1])
    glyphs = tuple(
        ShapedGlyph(
            gid=gid,
            name=glyph_order[gid] if 0 <= gid < len(glyph_order) else f"gid{gid}",
            cluster=index,
            advance=advance,
        )
        for index, ((_pos, gid, _x), advance) in enumerate(zip(rows, advances))
    )
    return glyphs, total_width


def shape_gr2fonttest(
    font_path: str | Path,
    text: str,
    toolchain: str | Path | None = None,
    features: dict[str, int] | list[str] | tuple[str, ...] | None = None,
) -> ProbeResult:
    """Shape with Graphite2's standalone gr2fonttest at 1000 pt (font units)."""
    tc = Toolchain.from_root(toolchain)
    from fontTools.ttLib import TTFont

    glyph_order = TTFont(font_path).getGlyphOrder()
    feature_args = _clean_features(features)
    command = [str(tc.gr2fonttest), "-pt", "1000"]
    for item in feature_args:
        command += ["-feat", item]
    command += [str(font_path), text]
    # The table printed by gr2fonttest is the data source; do not pass -noprint.
    proc = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"gr2fonttest failed ({proc.returncode}) for text={text!r}:\n"
            f"{proc.stdout}\n{proc.stderr}"
        )
    glyphs, width = parse_gr2fonttest(proc.stdout, glyph_order)
    return ProbeResult(
        text=text,
        requested_shaper="gr2fonttest",
        shaper_family="Graphite2 gr2fonttest (Graphite engine directly, no HarfBuzz/GSUB)",
        glyphs=glyphs,
        width=width,
        features=tuple(feature_args),
        engine_version="graphite2 1.3.15 gr2fonttest",
    )


def classify_result(result: ProbeResult) -> str:
    """Classify a shaping result as Graphite arithmetic, GSUB control or baseline."""
    names = result.names
    if result.text == "":
        if names:
            raise ValueError(f"empty text produced glyphs: {names}")
        return "empty"
    if any(name in CONTROL_GLYPH_SET for name in names):
        return "gsub-control"
    if all(name in BASE_GLYPH_SET or name in ("space", ".notdef") for name in names):
        if all(g.advance == 600 for g in result.glyphs):
            return "baseline"
        expected_names, expected_advances = expected_graphite_layout(result.text)
        if names == expected_names and result.advances == expected_advances:
            return "graphite-arithmetic"
    return "other"


def decode_graphite_result(result: ProbeResult) -> dict[str, Any]:
    """Decode per-tick states from a Graphite-arithmetic path result."""
    if classify_result(result) != "graphite-arithmetic":
        raise ValueError(
            f"result is not the Graphite arithmetic path: {classify_result(result)}"
        )
    states: list[State | None] = []
    for ch, glyph in zip(result.text, result.glyphs):
        if ch in COMMAND_CHARS:
            states.append(decode_advance(glyph.advance))
        else:
            states.append(None)
    command_runs = "".join(ch if ch in COMMAND_CHARS else " " for ch in result.text)
    return {
        "path": "graphite-arithmetic",
        "text": result.text,
        "glyphs": list(result.names),
        "advances": list(result.advances),
        "width": result.width,
        "states": [None if s is None else s.to_list() for s in states],
        "command_runs": command_runs.split(),
        "width_matches_reference": result.width == expected_total_width(result.text),
    }


def decode_control_result(result: ProbeResult) -> dict[str, Any]:
    """Describe a GSUB control result."""
    if classify_result(result) != "gsub-control":
        raise ValueError(f"result is not the GSUB control path: {classify_result(result)}")
    expected_names, expected_advances = expected_control_layout(result.text)
    return {
        "path": "gsub-control",
        "text": result.text,
        "glyphs": list(result.names),
        "advances": list(result.advances),
        "width": result.width,
        "static_mapping_matches": (
            result.names == expected_names
            and result.advances == expected_advances
            and result.width == 600 * len(result.text)
        ),
    }
