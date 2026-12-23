#!/usr/bin/env python3
"""Analyze outputs produced by tools/guest_probe.sh inside the Linux VM.

Reads only text logs, PDFs and PNGs from the host-shared output directory and
writes a source-readable JSON evidence report. PDFs/PNGs themselves stay in the
temporary VM directory and are not copied into the repository.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_documents import DEFAULT_CASES

EXPECTED_FONT = "E1M1IntegratedProbe"
VIEWPORT_SIZE = (512, 256)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_pdf_report(text: str) -> dict:
    """Parse the text log from pdfinfo/pdffonts/pdftotext/pdftoppm."""
    sections: dict[str, dict] = {}
    current: dict | None = None
    mode = ""
    for raw in text.splitlines():
        line = raw.rstrip("\n")
        if line.startswith("===== "):
            name = line[len("===== ") :].strip()
            current = {
                "pdfinfo": {},
                "pdffonts": [],
                "pdftotext_lines": [],
                "png_file_line": "",
                "png_ls": "",
            }
            sections[name] = current
            mode = ""
            continue
        if current is None:
            continue
        if line == "--- pdffonts":
            mode = "pdffonts"
        elif line.startswith("--- pdftotext"):
            mode = "pdftotext"
        elif line.lstrip("\x0c") == "--- png":
            mode = "png"
        elif line.startswith(("--- ", "command:")):
            mode = ""
        elif mode == "pdffonts":
            if EXPECTED_FONT in line:
                current["pdffonts"].append(line)
        elif mode == "pdftotext":
            if line.strip():
                current["pdftotext_lines"].append(line)
        elif mode == "png":
            if line.startswith("PNG image data"):
                current["png_file_line"] = line
            elif line and not current["png_ls"]:
                current["png_ls"] = line
        elif ":" in line and not line.startswith(" "):
            key, value = line.split(":", 1)
            current["pdfinfo"][key.strip()] = value.strip()
    return sections


def png_stats(path: Path) -> dict:
    image = Image.open(path).convert("RGB")
    pixels = image.load()
    background = image.getpixel((0, 0))
    non_background = 0
    xs: list[int] = []
    ys: list[int] = []
    for y in range(image.height):
        for x in range(image.width):
            if pixels[x, y] != background:
                non_background += 1
                xs.append(x)
                ys.append(y)
    bbox = [min(xs), min(ys), max(xs) + 1, max(ys) + 1] if xs else None
    colors = image.getcolors(maxcolors=10_000_000) or []
    top_colors = [
        {"count": count, "rgb": list(rgb)}
        for count, rgb in sorted(colors, key=lambda item: (-item[0], item[1]))[:8]
    ]
    return {
        "width": image.width,
        "height": image.height,
        "background_rgb": list(background),
        "non_background_pixels": non_background,
        "non_background_bbox_xyxy": bbox,
        "distinct_rgb_colors": len(colors),
        "top_colors": top_colors,
        "sha256": sha256(path),
        "file_bytes": path.stat().st_size,
    }


def png_diff(a: Path, b: Path) -> dict:
    ia = Image.open(a).convert("RGB")
    ib = Image.open(b).convert("RGB")
    if ia.size != ib.size:
        raise ValueError(f"PNG sizes differ: {ia.size} vs {ib.size}")
    pa, pb = ia.load(), ib.load()
    differing = 0
    bbox = [ia.width, ia.height, 0, 0]
    for y in range(ia.height):
        for x in range(ia.width):
            if pa[x, y] != pb[x, y]:
                differing += 1
                bbox[0] = min(bbox[0], x)
                bbox[1] = min(bbox[1], y)
                bbox[2] = max(bbox[2], x + 1)
                bbox[3] = max(bbox[3], y + 1)
    return {
        "differing_pixels": differing,
        "bbox_xyxy": bbox if differing else None,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--share", type=Path, required=True, help="host-shared VM directory")
    parser.add_argument("--output", type=Path, required=True, help="JSON report to write")
    args = parser.parse_args(argv)

    out = args.share / "out"
    env_text = (out / "linux_environment.txt").read_text()
    convert_text = (out / "soffice-convert.log").read_text()
    pdf_report_text = (out / "pdf_report.txt").read_text()
    pdf_report_err = (out / "pdf_report.err").read_text() if (out / "pdf_report.err").exists() else ""
    report = parse_pdf_report(pdf_report_text)

    slugs = list(DEFAULT_CASES)
    pdfs = {}
    pngs = {}
    for slug in slugs:
        pdf_path = out / f"{slug}.pdf"
        png_path = out / f"{slug}.png"
        if not pdf_path.is_file() or not png_path.is_file():
            raise FileNotFoundError(f"missing output for {slug}")
        section = report.get(slug, {})
        pngs[slug] = png_stats(png_path)
        pdfs[slug] = {
            "input_text": DEFAULT_CASES[slug],
            "pdf_bytes": pdf_path.stat().st_size,
            "pdf_sha256": sha256(pdf_path),
            "pdfinfo": section.get("pdfinfo", {}),
            "pdffonts_e1m1_lines": section.get("pdffonts", []),
            "pdftotext_lines": section.get("pdftotext_lines", []),
            "png_image_line": section.get("png_file_line", ""),
        }

    pairs = [
        ("spawn", "w"),
        ("w", "w-dot-dot"),
        ("w-dot-dot", "www"),
        ("www", "fifth-tick"),
        ("spawn", "w-dot-dot"),
        ("w", "www"),
    ]
    diffs = {
        f"{a}_vs_{b}": png_diff(out / f"{a}.png", out / f"{b}.png")
        for a, b in pairs
    }

    conversion_lines = [
        line.strip()
        for line in convert_text.splitlines()
        if "convert " in line or "soffice_exit_code" in line or "Writer document" in line
    ]
    env: dict[str, str] = {}
    env_keys = {
        "hostname",
        "uname",
        "os",
        "machine",
        "soffice",
        "libreoffice-writer package",
        "libreoffice-core package",
        "fontconfig package",
        "font sha256",
        "X session / GUI",
    }
    for line in env_text.splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            if key.strip() in env_keys:
                env[key.strip()] = value.strip()

    checks = {
        "soffice_exit_zero": "soffice_exit_code=0" in convert_text,
        "all_documents_converted_as_writer": all(
            f"/docs/{slug}.fodt as a Writer document ->" in convert_text
            and "writer_pdf_Export" in convert_text
            for slug in slugs
        ),
        "font_visible_to_fontconfig": "E1M1 Integrated Probe" in env_text,
        "fontconfig_match_is_e1m1": "e1m1-integrated.ttf" in env_text,
        "all_pdfs_have_correct_page": all(
            pdfs[slug]["pdfinfo"].get("Pages") == "1"
            and pdfs[slug]["pdfinfo"].get("Page size", "").startswith("612 x 792")
            for slug in slugs
        ),
        "all_pdfs_created_by_writer": all(
            pdfs[slug]["pdfinfo"].get("Creator") == "Writer"
            and "LibreOffice" in pdfs[slug]["pdfinfo"].get("Producer", "")
            for slug in slugs
        ),
        "all_pdfs_embed_font": all(
            pdfs[slug]["pdffonts_e1m1_lines"]
            and all(" yes " in line for line in pdfs[slug]["pdffonts_e1m1_lines"])
            for slug in slugs
        ),
        "text_recovers_original_input": all(
            (
                # The fifth tick is left unconsumed as a visible marker glyph by
                # the bounded four-tick font; pdftotext returns it on its own
                # line plus the shaped "^wwww" text, so all five w characters are
                # present but not as one contiguous string.
                ("w$" in pdfs[slug]["pdftotext_lines"] and "^wwww$" in pdfs[slug]["pdftotext_lines"])
                if slug == "fifth-tick"
                else any(DEFAULT_CASES[slug] in line for line in pdfs[slug]["pdftotext_lines"])
            )
            for slug in slugs
        ),
        "every_png_viewport_height_256": all(
            pngs[slug]["non_background_bbox_xyxy"]
            and pngs[slug]["non_background_bbox_xyxy"][3]
            - pngs[slug]["non_background_bbox_xyxy"][1]
            == VIEWPORT_SIZE[1]
            for slug in slugs
        ),
        "every_png_viewport_at_least_512_wide": all(
            pngs[slug]["non_background_bbox_xyxy"]
            and pngs[slug]["non_background_bbox_xyxy"][2]
            - pngs[slug]["non_background_bbox_xyxy"][0]
            >= VIEWPORT_SIZE[0]
            for slug in slugs
        ),
        "w_differs_from_w_dot_dot": diffs["w_vs_w-dot-dot"]["differing_pixels"] > 0,
        "spawn_differs_from_w": diffs["spawn_vs_w"]["differing_pixels"] > 0,
        "fifth_tick_differs_from_www": diffs["www_vs_fifth-tick"]["differing_pixels"] > 0,
    }

    evidence = {
        "kind": "Linux LibreOffice Writer headless layout/PDF export evidence",
        "not_live_typing": True,
        "scope_note": (
            "Documents were generated as FODT text files on the host and converted to PDF "
            "by the distro-packaged LibreOffice Writer in a temporary Ubuntu arm64 VM. "
            "No GUI, keyboard input, caret, live typing, incremental reshape or editor "
            "settings were exercised in this run."
        ),
        "font_under_test": {
            "generator": "view_font/integrated.py",
            "font_size_bytes": (args.share / "e1m1-integrated.ttf").stat().st_size,
            "font_sha256": sha256(args.share / "e1m1-integrated.ttf"),
            "family": "E1M1 Integrated Probe",
        },
        "vm_environment": env,
        "conversion_log_lines": conversion_lines,
        "pdfs": pdfs,
        "pngs": pngs,
        "png_diffs": diffs,
        "report_stderr_lines": len(pdf_report_err.splitlines()),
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
