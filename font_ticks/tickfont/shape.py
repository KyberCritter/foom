"""HarfBuzz shaping interface for TickTags Prototype.

The probe passes one LTR Latin/English run to HarfBuzz's ``hb_shape`` and
reports glyph names, advances and clusters. This is a *shaper* interface.
It says nothing about how an editor divides text into runs, where it places
the caret, whether an IME composes input, or how a text view wraps and copies.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import uharfbuzz as hb

from .model import (
    TAG_TO_CHAR,
    TICK_ADVANCE,
    State,
    expected_glyph_names,
    pack_width,
    text_from_tag_names,
    unpack_width,
)

# HarfBuzz shapes all probe cases as one Latin/English LTR run. This matches
# the CoreText helper's single attributed string and keeps tests deterministic.
PROBE_SCRIPT = "Latn"
PROBE_LANGUAGE = "en"
PROBE_DIRECTION = "ltr"


@dataclass(frozen=True)
class ShapedGlyph:
    glyph_id: int
    name: str
    cluster: int
    advance: int
    x_offset: int = 0
    y_offset: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "glyph_id": self.glyph_id,
            "name": self.name,
            "cluster": self.cluster,
            "advance": self.advance,
            "x_offset": self.x_offset,
            "y_offset": self.y_offset,
        }


@dataclass(frozen=True)
class ShapeResult:
    text: str
    glyphs: tuple[ShapedGlyph, ...]
    width: int
    features: dict[str, int]

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(glyph.name for glyph in self.glyphs)

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "features": dict(self.features),
            "width": self.width,
            "glyphs": [glyph.to_dict() for glyph in self.glyphs],
        }


def load_harfbuzz_font(font_path: str | Path) -> tuple[hb.Font, int]:
    """Load a font file and return ``(hb.Font, upem)`` at font-unit scale."""
    data = Path(font_path).read_bytes()
    face = hb.Face(data)
    upem = int(face.upem)
    font = hb.Font(face)
    font.scale = (upem, upem)
    return font, upem


def shape_data(
    font_data: bytes,
    text: str,
    features: dict[str, int] | None = None,
    *,
    script: str = PROBE_SCRIPT,
    language: str = PROBE_LANGUAGE,
) -> ShapeResult:
    """Shape *text* from raw font bytes in one explicit LTR run."""
    features = dict(features or {})
    face = hb.Face(font_data)
    upem = int(face.upem)
    font = hb.Font(face)
    font.scale = (upem, upem)

    buffer = hb.Buffer()
    buffer.add_str(text)
    buffer.script = script
    buffer.language = language
    buffer.direction = PROBE_DIRECTION
    hb.shape(font, buffer, features)

    glyphs: list[ShapedGlyph] = []
    infos = buffer.glyph_infos or []
    positions = buffer.glyph_positions or []
    for info, pos in zip(infos, positions):
        name = font.get_glyph_name(info.codepoint)
        if not name:
            name = f"gid{info.codepoint}"
        glyphs.append(
            ShapedGlyph(
                glyph_id=int(info.codepoint),
                name=name,
                cluster=int(info.cluster),
                advance=int(pos.x_advance),
                x_offset=int(pos.x_offset),
                y_offset=int(pos.y_offset),
            )
        )
    width = sum(glyph.advance for glyph in glyphs)
    return ShapeResult(
        text=text,
        glyphs=tuple(glyphs),
        width=width,
        features=features,
    )


def shape_file(
    font_path: str | Path,
    text: str,
    features: dict[str, int] | None = None,
) -> ShapeResult:
    return shape_data(Path(font_path).read_bytes(), text, features)


def decode_normalized(result: ShapeResult) -> dict[str, Any]:
    """Inspect a ``calt``-on HarfBuzz result as normalized tags + final state.

    Raises ValueError if the glyph sequence is not in the normalized form
    (for example, when contextual alternates were disabled).
    """
    names = list(result.names)
    if result.text == "":
        if names:
            raise ValueError(f"empty text shaped to unexpected glyphs: {names}")
        return {
            "ticks": "",
            "tick_count": 0,
            "tick_tags": [],
            "normalized_glyphs": [],
            "state": None,
            "width": result.width,
            "width_tick_count": 0,
            "width_state": None,
            "width_matches_state": True,
        }

    if len(names) < 2:
        raise ValueError(f"expected at least a tag and a state glyph, got {names}")
    tag_names, state_name = names[:-1], names[-1]
    for name in tag_names:
        if name not in TAG_TO_CHAR:
            raise ValueError(f"non-tag glyph in final history: {name!r} ({names})")
    if not state_name.startswith("state."):
        raise ValueError(f"missing final state glyph in {names}")
    ticks = text_from_tag_names(tag_names)
    state = State.from_glyph_name(state_name)
    if state_name != state.glyph_name:
        raise ValueError(f"non-canonical state glyph name: {state_name!r}")
    if ticks != result.text:
        raise ValueError(
            f"tag sequence spells {ticks!r}, but input text was {result.text!r}"
        )

    # Every command tag must carry exactly one tick advance; the final state
    # glyph carries its packed state advance. This is the width contract.
    tag_advances = [glyph.advance for glyph in result.glyphs[:-1]]
    state_advance = result.glyphs[-1].advance
    if any(advance != TICK_ADVANCE for advance in tag_advances):
        raise ValueError(f"tag advances do not equal {TICK_ADVANCE}: {tag_advances}")
    if state_advance != state.advance:
        raise ValueError(
            f"state {state_name} advance {state_advance} != expected {state.advance}"
        )
    if any(glyph.x_offset or glyph.y_offset for glyph in result.glyphs):
        raise ValueError("unexpected non-zero glyph offsets in TickTags result")

    width_tick_count, width_state = unpack_width(result.width)
    expected_names = expected_glyph_names(ticks)
    if result.names != expected_names:
        raise ValueError(
            f"glyph sequence differs from reference model: {result.names} != {expected_names}"
        )
    if pack_width(len(ticks), state) != result.width:
        raise ValueError("width does not match pack_width(tick_count, state)")

    clusters = [glyph.cluster for glyph in result.glyphs]
    expected_clusters = list(range(len(ticks))) + [len(ticks) - 1]
    if clusters != expected_clusters:
        raise ValueError(f"unexpected cluster mapping: {clusters} != {expected_clusters}")

    return {
        "ticks": ticks,
        "tick_count": len(ticks),
        "tick_tags": tag_names,
        "normalized_glyphs": names,
        "state": {
            "x": state.x,
            "y": state.y,
            "flag": state.flag,
            "code": state.code,
            "glyph": state.glyph_name,
            "advance": state.advance,
        },
        "width": result.width,
        "width_tick_count": width_tick_count,
        "width_state": None if width_state is None else width_state.glyph_name,
        "width_matches_state": width_state == state and width_tick_count == len(ticks),
        "clusters": clusters,
    }


def shape_and_decode(
    font_path: str | Path,
    text: str,
    features: dict[str, int] | None = None,
) -> tuple[ShapeResult, dict[str, Any]]:
    result = shape_file(font_path, text, features)
    return result, decode_normalized(result)


def hb_version() -> str:
    return str(hb.version_string())
