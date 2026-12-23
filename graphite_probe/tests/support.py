"""Shared helpers for Graphite Tick Probe tests."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from tickprobe.build_font import build_font, sha256_file
from tickprobe.toolchain import Toolchain, ToolchainError

ROOT = Path(__file__).resolve().parents[1]
BUILD_DIR = ROOT / "build"
FONT_PATH = BUILD_DIR / "GraphiteTickProbe.ttf"
CASES_PATH = ROOT / "tests" / "cases.json"
FRESH_CASES_PATH = ROOT / "tests" / "fresh_cases.json"


def require_toolchain() -> Toolchain:
    try:
        return Toolchain.from_root()
    except ToolchainError as exc:
        raise unittest.SkipTest(str(exc)) from exc


def ensure_font(toolchain: Toolchain) -> Path:
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    return build_font(FONT_PATH, toolchain.root)


def load_json(path: Path) -> dict:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def load_cases() -> dict:
    return load_json(CASES_PATH)


def load_fresh_cases() -> dict:
    return load_json(FRESH_CASES_PATH)


def font_sha256() -> str:
    return sha256_file(FONT_PATH)
