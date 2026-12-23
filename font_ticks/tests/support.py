"""Shared fixtures and font-building helpers for the test suite."""

from __future__ import annotations

import json
from pathlib import Path

from tickfont.build_font import build_font, sha256_file

ROOT = Path(__file__).resolve().parents[1]
BUILD_DIR = ROOT / "build"
FONT_PATH = BUILD_DIR / "TickTags.ttf"
CASES_PATH = ROOT / "tests" / "cases.json"
FRESH_CASES_PATH = ROOT / "tests" / "fresh_text_cases.json"


def ensure_font() -> Path:
    """Rebuild build/TickTags.ttf so tests never run against a stale binary."""
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    return build_font(FONT_PATH)


def load_json(path: Path) -> dict:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def load_cases() -> dict:
    return load_json(CASES_PATH)


def load_fresh_cases() -> dict:
    return load_json(FRESH_CASES_PATH)


def font_sha256() -> str:
    return sha256_file(FONT_PATH)
