"""Shaper interfaces for the stock-GSUB pistol state-machine font.

HarfBuzz is driven through uharfbuzz. The optional CoreText helper is a
separate system-shaper probe, not an editor test. Both shape one explicit LTR
Latin/English run at 1000 units/em.
"""

from __future__ import annotations

import functools
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import uharfbuzz as hb

from .model import PistolMachine, Simulation

PROBE_SCRIPT = "Latn"
PROBE_LANGUAGE = "en"
PROBE_DIRECTION = "ltr"
BASELINE_GLYPHS = {ord("f"): "f", ord("."): "period", ord(" "): "space"}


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
class ShapeResult:
    text: str
    shaper: str
    glyphs: tuple[ShapedGlyph, ...]
    width: int
    features: dict[str, int]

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
            "shaper": self.shaper,
            "features": dict(self.features),
            "width": self.width,
            "glyphs": [glyph.to_dict() for glyph in self.glyphs],
        }


@functools.lru_cache(maxsize=4)
def _load_font_data(font_path: str) -> bytes:
    return Path(font_path).read_bytes()


def shape_harfbuzz(
    font_path: str | Path,
    text: str,
    features: dict[str, int] | None = None,
) -> ShapeResult:
    """Shape with HarfBuzz (uharfbuzz) at font-unit scale."""
    features = dict(features if features is not None else {"calt": 1})
    data = _load_font_data(str(Path(font_path).resolve()))
    face = hb.Face(data)
    upem = int(face.upem)
    font = hb.Font(face)
    font.scale = (upem, upem)

    buffer = hb.Buffer()
    buffer.add_str(text)
    buffer.script = PROBE_SCRIPT
    buffer.language = PROBE_LANGUAGE
    buffer.direction = PROBE_DIRECTION
    hb.shape(font, buffer, features)

    infos = buffer.glyph_infos or []
    positions = buffer.glyph_positions or []
    glyphs: list[ShapedGlyph] = []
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
    return ShapeResult(
        text=text,
        shaper=f"uharfbuzz {hb.__version__} (HarfBuzz {hb.version_string()})",
        glyphs=tuple(glyphs),
        width=sum(g.advance for g in glyphs),
        features=features,
    )


def shape_coretext(
    font_path: str | Path,
    text: str,
    helper_path: str | Path,
) -> ShapeResult:
    """Shape through the compiled tools/coretext_shape.swift helper."""
    request = {
        "font": str(Path(font_path).resolve()),
        "cases": [{"id": "case", "text": text}],
    }
    proc = subprocess.run(
        [str(helper_path)],
        input=json.dumps(request),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"CoreText helper failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
        )
    response = json.loads(proc.stdout)
    raw = response["cases"][0]
    glyphs: list[ShapedGlyph] = []
    for run in raw["runs"]:
        for gid, advance, cluster in zip(
            run["glyphs"], run["advances"], run["clusters"]
        ):
            rounded = round(advance)
            if abs(advance - rounded) > 1e-6:
                raise ValueError(f"non-integral CoreText advance: {advance}")
            glyphs.append(
                ShapedGlyph(
                    gid=int(gid),
                    name=str(gid),  # resolved by tests via font glyph order
                    cluster=int(cluster),
                    advance=int(rounded),
                )
            )
    width = round(raw["width"])
    if abs(raw["width"] - width) > 1e-6:
        raise ValueError(f"non-integral CoreText width: {raw['width']}")
    return ShapeResult(
        text=text,
        shaper=f"CoreText ({response.get('osVersion', 'macOS')})",
        glyphs=tuple(glyphs),
        width=int(width),
        features={},
    )


def resolve_coretext_names(result: ShapeResult, glyph_order: list[str]) -> ShapeResult:
    glyphs = tuple(
        ShapedGlyph(
            gid=g.gid,
            name=glyph_order[g.gid] if 0 <= g.gid < len(glyph_order) else f"gid{g.gid}",
            cluster=g.cluster,
            advance=g.advance,
            x_offset=g.x_offset,
            y_offset=g.y_offset,
        )
        for g in result.glyphs
    )
    return ShapeResult(
        text=result.text,
        shaper=result.shaper,
        glyphs=glyphs,
        width=result.width,
        features=result.features,
    )


def classify_result(result: ShapeResult, machine: PistolMachine) -> str:
    if result.text == "":
        return "empty" if not result.glyphs else "other"
    expected = machine.simulate(result.text)
    if result.names == expected.glyphs and result.advances == expected.advances:
        return "weapon-fsm"
    if all(g.name in ("f", "period", "space", ".notdef") for g in result.glyphs) and all(
        g.advance == 600 for g in result.glyphs
    ):
        return "baseline"
    return "other"


def decode_result(result: ShapeResult, machine: PistolMachine) -> dict[str, Any]:
    """Validate a shaped result against the model and decode observables."""
    if result.text == "":
        if result.glyphs:
            raise ValueError(f"empty text shaped to unexpected glyphs: {result.names}")
        decode = machine.decode_width(0)
        return {
            "path": "empty",
            "text": "",
            "tick_count": 0,
            "shots": 0,
            "shot_ticks": [],
            "ammo_remaining": decode.ammo_remaining,
            "width": 0,
            "width_decode": {
                "tick_count": decode.tick_count,
                "shots": decode.shots,
                "ammo_remaining": decode.ammo_remaining,
            },
            "states": [],
            "final_state": machine.initial_state,
            "glyphs": [],
            "advances": [],
        }
    simulation: Simulation = machine.simulate(result.text)
    if result.names != simulation.glyphs:
        raise ValueError(
            "glyph sequence is not the stock-GSUB weapon FSM path:\n"
            f"  got:      {result.names}\n  expected: {simulation.glyphs}"
        )
    if result.advances != simulation.advances:
        raise ValueError(
            f"advances differ from model: {result.advances} != {simulation.advances}"
        )
    if result.width != simulation.width:
        raise ValueError(f"width {result.width} != model width {simulation.width}")
    if result.clusters != tuple(range(len(result.text))):
        raise ValueError(f"unexpected clusters: {result.clusters}")
    if any(g.x_offset or g.y_offset for g in result.glyphs):
        raise ValueError("unexpected non-zero glyph offsets")
    decoded = machine.decode_width(result.width)
    if (
        decoded.tick_count != len(result.text)
        or decoded.shots != simulation.shots
        or decoded.ammo_remaining != simulation.ammo_remaining
    ):
        raise ValueError(f"width decode mismatch: {decoded}")
    return {
        "path": "weapon-fsm",
        "text": result.text,
        "tick_count": len(result.text),
        "shots": simulation.shots,
        "shot_ticks": list(simulation.shot_ticks),
        "ammo_remaining": simulation.ammo_remaining,
        "width": result.width,
        "width_decode": {
            "tick_count": decoded.tick_count,
            "shots": decoded.shots,
            "ammo_remaining": decoded.ammo_remaining,
        },
        "states": list(simulation.states),
        "final_state": simulation.final_state,
        "final_glyph": simulation.final_glyph,
        "glyphs": list(result.names),
        "advances": list(result.advances),
    }
