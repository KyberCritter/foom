"""Shared helpers for weapon_font tests."""

from __future__ import annotations

import json
from pathlib import Path

from weaponfont.build_font import build_font, sha256_file
from weaponfont.doom_source import DEFAULT_DOOM_SOURCE, load_pistol_timing
from weaponfont.model import PistolMachine

ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ROOT.parent
BUILD_DIR = ROOT / "build"
FONT_PATH = BUILD_DIR / "PistolTickProbe.ttf"
CASES_PATH = ROOT / "tests" / "cases.json"
ORACLE_CASES_PATH = ROOT / "tests" / "oracle_cases.json"
CORETEXT_HELPER = BUILD_DIR / "coretext_shape"
CORETEXT_SOURCE = ROOT / "tools" / "coretext_shape.swift"
ORACLE_BUILD = REPO_ROOT / "oracle" / "build"
WAD_PATH = REPO_ROOT / "DOOM1.WAD"


def load_json(path: Path) -> dict:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def load_cases() -> dict:
    return load_json(CASES_PATH)


def load_oracle_cases() -> dict:
    return load_json(ORACLE_CASES_PATH)


def ensure_font() -> Path:
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    return build_font(FONT_PATH, DEFAULT_DOOM_SOURCE)


def machine() -> PistolMachine:
    return PistolMachine(load_pistol_timing(DEFAULT_DOOM_SOURCE))


def font_sha256() -> str:
    return sha256_file(FONT_PATH)
