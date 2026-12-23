#!/usr/bin/env python3
"""Analyze the live GUI Writer run captured inside Xvfb in the temporary VM.

Inputs (host-shared directory):
  gui/snapshots/<step>.odt, optional <step>.clipboard.txt
  gui/screens/<step>.png             (Xvfb 1400x1000 screenshots)
  gui/pdf/<step>.pdf, gui/png/<step>.png (headless conversion/raster of ODTs)
  gui/gui_pdf_report.txt, gui/gui_environment.txt, gui/gui_run.log

Writes a source-readable evidence JSON. PDF/PNG/ODT artifacts stay in the
temporary directory and are not copied into the repository.
"""

from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analyze_outputs import parse_pdf_report, png_diff, png_stats, sha256

STEPS: list[tuple[str, str, bool]] = [
    ("00-empty", "", False),
    ("01-caret", "^", True),
    ("02-w", "^w", True),
    ("03-w-dot", "^w.", True),
    ("04-w-dot-dot", "^w..", True),
    ("05-backspace-one", "^w.", True),
    ("06-backspace-two", "^w", True),
    ("07-cleared", "", False),
    ("08-retype-caret", "^", True),
    ("09-retype-w", "^w", True),
    ("10-retype-w-dot", "^w.", True),
    ("11-retype-w-dot-dot", "^w..", True),
    ("12-empty-before-paste", "", False),
    ("13-paste-w-dot-dot", "^w..", True),
]
EXPECTED_TEXT = {name: text for name, text, _clip in STEPS}
NONEMPTY = [name for name, text, _clip in STEPS if text]
EMPTY = [name for name, text, _clip in STEPS if not text]
EXPECTED_FONT = "E1M1IntegratedProbe"


def odt_text(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        xml = archive.read("content.xml")
    root = ET.fromstring(xml)
    ns = {"office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0"}
    body = root.find(".//office:text", ns)
    if body is None:
        raise ValueError(f"no office:text in {path}")
    return "".join(body.itertext())


def screenshot_stats(path: Path) -> dict:
    image = Image.open(path).convert("RGB")
    colors = image.getcolors(maxcolors=10_000_000) or []
    palette_counts = {
        "sky_31_41_48": 0,
        "floor_56_48_41": 0,
        "wall_171_135_99": 0,
    }
    lookup = {
        (31, 41, 48): "sky_31_41_48",
        (56, 48, 41): "floor_56_48_41",
        (171, 135, 99): "wall_171_135_99",
    }
    for count, rgb in colors:
        if rgb in lookup:
            palette_counts[lookup[rgb]] = count
    return {
        "width": image.width,
        "height": image.height,
        "sha256": sha256(path),
        "file_bytes": path.stat().st_size,
        "palette_color_pixel_counts": palette_counts,
        "wall_pixels": palette_counts["wall_171_135_99"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--share", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)

    gui = args.share / "gui"
    pdf_report = parse_pdf_report((gui / "gui_pdf_report.txt").read_text())
    env_text = (gui / "gui_environment.txt").read_text()
    run_log = (gui / "gui_run.log").read_text()
    convert_log = (gui / "gui_pdf_convert.log").read_text()
    pdf_err = (
        (gui / "gui_pdf_report.err").read_text()
        if (gui / "gui_pdf_report.err").exists()
        else ""
    )

    snapshots: dict[str, dict] = {}
    screenshots: dict[str, dict] = {}
    for name, expected, has_clipboard in STEPS:
        odt_path = gui / "snapshots" / f"{name}.odt"
        screen_path = gui / "screens" / f"{name}.png"
        if not odt_path.is_file():
            raise FileNotFoundError(f"missing ODT snapshot: {odt_path}")
        if not screen_path.is_file():
            raise FileNotFoundError(f"missing screenshot: {screen_path}")
        text = odt_text(odt_path)
        clipboard_raw = None
        clipboard_path = gui / "snapshots" / f"{name}.clipboard.txt"
        if clipboard_path.is_file():
            clipboard_raw = clipboard_path.read_text()
        pdf_path = gui / "pdf" / f"{name}.pdf"
        png_path = gui / "png" / f"{name}.png"
        section = pdf_report.get(name, {})
        entry = {
            "expected_text": expected,
            "odt_text": text,
            "text_matches": text == expected,
            "clipboard_expected": has_clipboard,
            "clipboard_text": clipboard_raw,
            "clipboard_matches": (
                clipboard_raw == expected if clipboard_raw is not None else None
            ),
            "odt_bytes": odt_path.stat().st_size,
            "odt_sha256": sha256(odt_path),
            "pdf_file_present": pdf_path.is_file(),
            "pdfinfo": section.get("pdfinfo", {}),
            "pdffonts": section.get("pdffonts", []),
            "pdffonts_e1m1_lines": section.get("pdffonts", []),
            "pdftotext_lines": section.get("pdftotext_lines", []),
            "png_file_present": png_path.is_file(),
            "png": png_stats(png_path) if png_path.is_file() else None,
        }
        snapshots[name] = entry
        screenshots[name] = screenshot_stats(screen_path)

    pdf_pairs = [
        ("01-caret", "02-w"),
        ("02-w", "03-w-dot"),
        ("03-w-dot", "04-w-dot-dot"),
        ("01-caret", "04-w-dot-dot"),
        ("05-backspace-one", "03-w-dot"),
        ("06-backspace-two", "02-w"),
        ("07-cleared", "00-empty"),
        ("08-retype-caret", "01-caret"),
        ("09-retype-w", "02-w"),
        ("10-retype-w-dot", "03-w-dot"),
        ("11-retype-w-dot-dot", "04-w-dot-dot"),
        ("12-empty-before-paste", "00-empty"),
        ("13-paste-w-dot-dot", "04-w-dot-dot"),
        ("13-paste-w-dot-dot", "11-retype-w-dot-dot"),
    ]
    pdf_png_diffs = {
        f"{a}_vs_{b}": png_diff(gui / "png" / f"{a}.png", gui / "png" / f"{b}.png")
        for a, b in pdf_pairs
    }
    screen_pairs = [
        ("01-caret", "02-w"),
        ("02-w", "03-w-dot"),
        ("03-w-dot", "04-w-dot-dot"),
        ("01-caret", "04-w-dot-dot"),
        ("04-w-dot-dot", "13-paste-w-dot-dot"),
    ]
    screen_diffs = {
        f"{a}_vs_{b}": png_diff(gui / "screens" / f"{a}.png", gui / "screens" / f"{b}.png")
        for a, b in screen_pairs
    }

    def diff_count(key: str) -> int:
        return int(pdf_png_diffs[key]["differing_pixels"])

    def screen_diff_count(key: str) -> int:
        return int(screen_diffs[key]["differing_pixels"])

    checks = {
        "gui_environment_isolated_xvfb": "Xvfb" in env_text and "openbox" in env_text,
        "all_expected_odt_texts_match": all(
            snapshots[name]["text_matches"] for name, _text, _clip in STEPS
        ),
        "clipboard_texts_match_saved_odt": all(
            snapshots[name]["clipboard_matches"] is True
            for name, _text, has_clip in STEPS
            if has_clip
        ),
        "typed_characters_change_viewport": all(
            diff_count(key) > 0
            for key in (
                "01-caret_vs_02-w",
                "02-w_vs_03-w-dot",
                "03-w-dot_vs_04-w-dot-dot",
                "01-caret_vs_04-w-dot-dot",
            )
        ),
        "backspace_restores_previous_viewport": (
            diff_count("05-backspace-one_vs_03-w-dot") == 0
            and diff_count("06-backspace-two_vs_02-w") == 0
            and snapshots["05-backspace-one"]["odt_text"] == "^w."
            and snapshots["06-backspace-two"]["odt_text"] == "^w"
        ),
        "cleared_document_is_blank": (
            all(snapshots[name]["odt_text"] == "" for name in EMPTY)
            and all(
                snapshots[name]["png"]
                and snapshots[name]["png"]["non_background_pixels"] == 0
                for name in EMPTY
            )
        ),
        "fresh_retyping_matches_typed_viewport": all(
            diff_count(key) == 0
            for key in (
                "08-retype-caret_vs_01-caret",
                "09-retype-w_vs_02-w",
                "10-retype-w-dot_vs_03-w-dot",
                "11-retype-w-dot-dot_vs_04-w-dot-dot",
            )
        ),
        "paste_matches_typed_viewport": (
            diff_count("13-paste-w-dot-dot_vs_04-w-dot-dot") == 0
            and diff_count("13-paste-w-dot-dot_vs_11-retype-w-dot-dot") == 0
            and snapshots["13-paste-w-dot-dot"]["odt_text"] == "^w.."
        ),
        "nonempty_snapshots_embed_font_in_pdf": all(
            snapshots[name]["pdffonts_e1m1_lines"]
            and all(" yes " in line for line in snapshots[name]["pdffonts_e1m1_lines"])
            for name in NONEMPTY
        ),
        "nonempty_snapshots_render_colored_viewport": all(
            snapshots[name]["png"]
            and snapshots[name]["png"]["non_background_bbox_xyxy"] == [36, 36, 548, 292]
            and snapshots[name]["png"]["non_background_pixels"] == 131072
            for name in NONEMPTY
        ),
        "gui_screenshots_captured_1400x1000": all(
            screen["width"] == 1400 and screen["height"] == 1000
            for screen in screenshots.values()
        ),
        "gui_screenshots_show_viewport_for_nonempty": all(
            screenshots[name]["wall_pixels"] > 10000 for name in NONEMPTY
        ),
        "gui_screenshots_change_when_typing": all(
            screen_diff_count(key) > 0
            for key in (
                "01-caret_vs_02-w",
                "02-w_vs_03-w-dot",
                "03-w-dot_vs_04-w-dot-dot",
                "01-caret_vs_04-w-dot-dot",
            )
        ),
        "gui_screenshot_paste_matches_typed": (
            screen_diff_count("04-w-dot-dot_vs_13-paste-w-dot-dot") == 0
        ),
        "headless_conversion_exit_zero": "soffice_pdf_exit_code=0" in convert_log,
    }

    evidence = {
        "kind": "Linux LibreOffice Writer live GUI typing evidence in isolated Xvfb",
        "scope_note": (
            "An unmodified distro LibreOffice Writer GUI ran inside an isolated Xvfb :99 + openbox "
            "session in the local temporary Ubuntu arm64 VM. xdotool sent individual key presses to "
            "the focused Writer window. A disposable X11 clipboard inside Xvfb was used for paste; "
            "no Mac GUI, Mac clipboard, plugin, macro, or Writer behavior change was involved. "
            "Saved ODT snapshots were converted to PDF and rasterized headlessly for exact checks."
        ),
        "font_under_test": {
            "family": "E1M1 Integrated Probe",
            "font_sha256": sha256(args.share / "e1m1-integrated.ttf"),
            "font_size_bytes": (args.share / "e1m1-integrated.ttf").stat().st_size,
        },
        "environment": {
            line.split(":", 1)[0]: line.split(":", 1)[1].strip()
            for line in env_text.splitlines()
            if ":" in line and line.split(":", 1)[0] in {
                "hostname", "os", "machine", "kernel", "libreoffice-writer package",
                "xvfb package", "xdotool package", "xclip package", "imagemagick package",
                "openbox package", "font sha256", "screenshots", "X session / GUI",
            }
        },
        "run_log": run_log.splitlines(),
        "snapshots": snapshots,
        "screenshots": screenshots,
        "pdf_png_diffs": pdf_png_diffs,
        "screenshot_diffs": screen_diffs,
        "pdf_report_stderr_lines": len(pdf_err.splitlines()),
        "checks": checks,
        "all_checks_pass": all(checks.values()),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n")
    print(f"wrote {args.output}")
    for name, ok in checks.items():
        print(f"  {'PASS' if ok else 'FAIL'} {name}")
    print(f"all_checks_pass={evidence['all_checks_pass']}")
    return 0 if evidence["all_checks_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
