#!/usr/bin/env python3
"""Render a prepared RTF in unmodified TextEdit with a temporary test font.

Copyright (c) 2026 Scott Ratchford. MIT license (see LICENSE).

This is a host-rendering probe, NOT a typing or paste automation tool.  It:
  * refuses to run if TextEdit is already open or an output/font path exists;
  * creates the temporary font with O_CREAT|O_EXCL in the user's Fonts
    directory, records its device/inode, and registers that exact file with
    CoreText at session scope;
  * writes prepared RTF, PNG, and evidence files to OUT using exclusive
    creation (OUT must be outside the repository);
  * asks NSWorkspace to open a NEW TextEdit application instance and keeps the
    helper process holding that exact NSRunningApplication instance;
  * captures only a layer-0 window owned by that returned PID and titled with
    the prepared RTF filename;
  * terminates only that NSRunningApplication through normal terminate() (no
    signals, no forced kill, no PID scanning), unregisters the font, and
    unlinks the font only if the path still has the recorded inode.

No clipboard, keyboard events, AppleEvents, or application preferences are used
or changed.  If exact ownership or cleanup cannot be confirmed, the probe
reports failure and leaves the foreign object untouched.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import select
import stat
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
HELPER = HERE / "editor_host.swift"


def run(command: list[str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(command, text=True, capture_output=True, **kwargs)


def helper(*arguments: str, timeout: float = 30.0) -> str:
    process = run(["swift", str(HELPER), *arguments], timeout=timeout)
    if process.returncode != 0:
        raise RuntimeError(f"editor_host.swift {' '.join(arguments)} failed: {process.stderr.strip()}")
    return process.stdout


def textedit_pids() -> set[int]:
    """Read-only preflight: used only to refuse to run when TextEdit is open."""
    process = run(["pgrep", "-x", "TextEdit"])
    return {int(line) for line in process.stdout.split() if line.strip().isdigit()}


def lookup(ps_name: str) -> list[str]:
    return [line.strip() for line in helper("lookup", ps_name).splitlines()]


def readline_with_timeout(stream, timeout: float) -> str | None:
    ready, _, _ = select.select([stream], [], [], timeout)
    if not ready:
        return None
    return stream.readline()


def reserve_file(path: Path, data: bytes | None = None) -> int:
    """Create *path* exclusively and return its open write descriptor.

    Refuses to follow a pre-existing symlink and never truncates a file created
    by another process.  The caller owns and closes the returned descriptor.
    """
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(path, flags, 0o644)
    try:
        if data is not None:
            view = memoryview(data)
            while view:
                written = os.write(fd, view)
                view = view[written:]
            os.fsync(fd)
    except BaseException:
        os.close(fd)
        raise
    return fd


def rtf_escape(text: str) -> str:
    if "\n" in text or "\r" in text:
        raise ValueError("each --line must be a single line")
    escaped = []
    for char in text:
        if char in "\\{}":
            escaped.append("\\" + char)
        elif 32 <= ord(char) < 127:
            escaped.append(char)
        else:
            value = ord(char)
            if value > 0xFFFF:
                raise ValueError("non-BMP text is not needed for this probe")
            escaped.append(f"\\u{value if value < 32768 else value - 65536}?")
    return "".join(escaped)


def make_rtf(ps_name: str, size_pt: float, lines: list[str], background: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", ps_name):
        raise ValueError("unsafe PostScript name")
    half_points = round(size_pt * 2)
    out = [
        r"{\rtf1\ansi\ansicpg1252\cocoartf2909",
        r"\cocoatextscaling0\cocoaplatform0{\fonttbl\f0\fnil\fcharset0 " + ps_name + ";}",
        r"{\colortbl;\red255\green255\blue255;\red255\green255\blue255;}",
        r"{\*\expandedcolortbl;;\red255\green255\blue255;}",
    ]
    for line in lines:
        paragraph = r"\pard\pardirnatural\partightenfactor0"
        if background == "white":
            paragraph += r"\cbpat1"
        out.append(paragraph)
        out.append(rf"\f0\fs{half_points} \cf0 {rtf_escape(line)}\par")
    out.append("}")
    return "\n".join(out) + "\n"


def analyze_png(path: Path) -> dict:
    from PIL import Image

    image = Image.open(path).convert("RGB")
    width, height = image.size
    colors = image.getcolors(width * height) or []
    top = sorted(((count, rgb) for count, rgb in colors), reverse=True)[:12]
    return {
        "size": [width, height],
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "top_colors": [{"count": count, "rgb": list(rgb)} for count, rgb in top],
    }


def finish_font_helper(process) -> str:
    """Ask the register helper to unregister, or kill only that helper."""
    if process is None:
        return ""
    try:
        if process.poll() is None:
            process.stdin.write("\n")
            process.stdin.flush()
            process.stdin.close()
        out, _ = process.communicate(timeout=20)
        return out.strip()
    except Exception:
        if process.poll() is None:
            process.kill()  # our Swift helper process only, never TextEdit
        try:
            process.communicate(timeout=5)
        except Exception:
            pass
        return ""


def finish_open_helper(process) -> dict:
    """Request normal termination of the held NSRunningApplication instance."""
    if process is None:
        return {"attempted": False}
    try:
        if process.poll() is None:
            process.stdin.write("\n")
            process.stdin.flush()
            process.stdin.close()
        out, err = process.communicate(timeout=25)
        lines = [line for line in out.splitlines() if line.strip()]
        if not lines:
            return {"attempted": False, "error": "helper returned no termination record", "stderr": err.strip()}
        record = json.loads(lines[-1])
        record["attempted"] = True
        record["helper_stderr"] = err.strip()
        return record
    except Exception as exc:
        if process.poll() is None:
            process.kill()  # our helper process only; the app instance is left alone
        try:
            process.communicate(timeout=5)
        except Exception:
            pass
        return {"attempted": False, "error": repr(exc), "note": "owned app instance was not force-terminated"}


def path_inode_status(path: Path, expected_inode: tuple[int, int] | None) -> str:
    """Return owned, missing, or replaced without modifying the path."""
    if expected_inode is None:
        return "never_owned"
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "unreadable"
    if stat.S_ISREG(info.st_mode) and (info.st_dev, info.st_ino) == expected_inode:
        return "owned"
    return "replaced"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("font", type=Path, help="already-built test font")
    parser.add_argument("--out", type=Path, required=True, help="temporary evidence directory outside the repository")
    parser.add_argument("--ps-name", required=True, help="font PostScript name (and temporary filename stem)")
    parser.add_argument("--family", required=True, help="expected font family name")
    parser.add_argument("--line", action="append", default=[], help="prepared RTF paragraph; repeat for multiple rows")
    parser.add_argument("--size-pt", type=float, default=36.0, help="font size in points")
    parser.add_argument("--background", choices=("none", "white"), default="none")
    parser.add_argument("--name", default="prepared-textedit", help="RTF filename stem shown in the window title")
    parser.add_argument("--wait", type=float, default=8.0, help="maximum seconds to wait for the owned document window")
    args = parser.parse_args(argv)

    if sys.platform != "darwin":
        raise SystemExit("textedit_probe.py requires macOS")
    if not args.line:
        parser.error("give at least one --line")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", args.name):
        parser.error("--name must contain only letters, digits, underscore, dot, or dash")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", args.ps_name):
        parser.error("--ps-name must contain only letters, digits, underscore, dot, or dash")
    if args.size_pt <= 0:
        parser.error("--size-pt must be positive")

    font = args.font.expanduser().resolve()
    if not font.is_file():
        raise SystemExit(f"font not found: {font}")
    out = args.out.expanduser().resolve()
    if out == ROOT or ROOT in out.parents:
        raise SystemExit("refusing to write GUI evidence inside the repository; choose a temporary directory outside it")

    user_fonts = Path.home() / "Library" / "Fonts"
    dest = user_fonts / f"{args.ps_name}.ttf"
    before_pids = textedit_pids()
    if before_pids:
        raise SystemExit(f"quit TextEdit first; existing pid(s): {sorted(before_pids)}")
    if dest.exists() or dest.is_symlink():
        raise SystemExit(f"refusing to touch existing font path: {dest}")
    if not user_fonts.parent.is_dir():
        raise SystemExit(f"missing parent directory: {user_fonts.parent}")

    # Claim all output paths without replacing anything that already exists.
    out.mkdir(parents=True, exist_ok=True)
    rtf = out / f"{args.name}.rtf"
    png = out / f"{args.name}.png"
    evidence_path = out / "evidence.json"
    for target in (rtf, png, evidence_path):
        if target.exists() or target.is_symlink():
            raise SystemExit(f"refusing to overwrite existing evidence path: {target}")

    font_bytes = font.read_bytes()
    rtf_text = make_rtf(args.ps_name, args.size_pt, args.line, args.background)
    evidence_fd: int | None = None
    try:
        rtf_fd = reserve_file(rtf, rtf_text.encode("ascii"))
        os.close(rtf_fd)
        png_fd = reserve_file(png)  # placeholder owned here; screencapture fills it
        os.close(png_fd)
        evidence_fd = reserve_file(evidence_path)
    except FileExistsError as exc:
        raise SystemExit(f"refusing to overwrite concurrently created evidence path: {exc.filename}") from exc

    fonts_dir_owned = False
    font_owned = False
    font_inode: tuple[int, int] | None = None
    register_helper = None
    open_helper = None
    owned_app: dict | None = None
    evidence: dict = {
        "tool": "motion_display/textedit_probe.py",
        "host": "/System/Applications/TextEdit.app",
        "test_kind": "prepared RTF host rendering; not key-by-key typing, paste, or editing",
        "font_source": str(font),
        "font_sha256": hashlib.sha256(font_bytes).hexdigest(),
        "ps_name": args.ps_name,
        "family": args.family,
        "size_pt": args.size_pt,
        "prepared_lines": args.line,
        "background": args.background,
        "rtf": str(rtf),
        "screenshot": str(png),
        "evidence": str(evidence_path),
        "preexisting_textedit_pids": sorted(before_pids),
        "temporary_font_path": str(dest),
        "output_ownership": "rtf, png placeholder, and evidence.json created with O_CREAT|O_EXCL",
    }
    error_message: str | None = None
    exit_code = 0
    cleanup_ok = True

    try:
        evidence["trust_before"] = helper("trust").splitlines()

        # Claim the Fonts directory only if this probe creates it.
        if user_fonts.exists() or user_fonts.is_symlink():
            if not user_fonts.is_dir():
                raise RuntimeError(f"user Fonts path is not a directory: {user_fonts}")
        else:
            try:
                os.mkdir(user_fonts, 0o755)
                fonts_dir_owned = True
            except FileExistsError:
                fonts_dir_owned = False
        evidence["fonts_dir_owned_by_probe"] = fonts_dir_owned

        # Create the temporary font with exclusive open; record device/inode.
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        font_fd = os.open(dest, flags, 0o644)
        font_owned = True
        try:
            info = os.fstat(font_fd)
            font_inode = (info.st_dev, info.st_ino)
            view = memoryview(font_bytes)
            while view:
                written = os.write(font_fd, view)
                view = view[written:]
            os.fsync(font_fd)
        finally:
            os.close(font_fd)
        status = path_inode_status(dest, font_inode)
        if status != "owned":
            raise RuntimeError(f"temporary font path changed immediately after exclusive creation: {status}")
        evidence["temporary_font_ownership"] = {
            "created_exclusively": True,
            "device": font_inode[0],
            "inode": font_inode[1],
            "bytes": len(font_bytes),
            "sha256": hashlib.sha256(font_bytes).hexdigest(),
        }

        register_helper = subprocess.Popen(
            ["swift", str(HELPER), "register", str(dest)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        first_line = readline_with_timeout(register_helper.stdout, 30.0)
        evidence["register_reply"] = (first_line or "").strip()
        if evidence["register_reply"] != "REGISTERED":
            raise RuntimeError(f"session font registration failed: {evidence['register_reply'] or 'timeout'}")
        evidence["lookup_while_registered"] = lookup(args.ps_name)

        # Launch a new TextEdit instance and hold its exact NSRunningApplication.
        open_helper = subprocess.Popen(
            ["swift", str(HELPER), "open", str(rtf)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        launched_line = readline_with_timeout(open_helper.stdout, 45.0)
        if not launched_line:
            raise RuntimeError("NSWorkspace open helper timed out without returning an application instance")
        launched = json.loads(launched_line)
        evidence["nsrunningapplication"] = launched
        if launched.get("error"):
            raise RuntimeError(f"NSWorkspace open failed: {launched['error']}")
        owned_app = launched
        owned_pid = int(launched.get("pid", -1))
        if owned_pid <= 0 or owned_pid in before_pids:
            raise RuntimeError(f"NSWorkspace returned an invalid or pre-existing PID: {launched}")
        if launched.get("bundleIdentifier") != "com.apple.TextEdit":
            raise RuntimeError(f"NSWorkspace opened unexpected application: {launched}")
        if launched.get("bundleURL") != "/System/Applications/TextEdit.app":
            raise RuntimeError(f"NSWorkspace opened unexpected bundle path: {launched}")

        # Only a window owned by that exact PID and titled with our RTF counts.
        deadline = time.monotonic() + max(1.0, args.wait)
        matching = []
        seen_windows = []
        while time.monotonic() < deadline:
            seen_windows = []
            for line in helper("windows").splitlines():
                if line.strip():
                    seen_windows.append(json.loads(line))
            matching = [
                record for record in seen_windows
                if record.get("pid") == owned_pid
                and record.get("name") == rtf.name
                and record.get("layer") == 0
                and record.get("bounds", {}).get("Width", 0) > 100
                and record.get("bounds", {}).get("Height", 0) > 100
            ]
            if matching:
                break
            time.sleep(0.25)
        evidence["textedit_windows_seen"] = seen_windows
        evidence["owned_windows_matching"] = matching
        if not matching:
            raise RuntimeError(
                f"no layer-0 window owned by pid {owned_pid} titled {rtf.name!r} appeared within {args.wait}s"
            )
        window = max(matching, key=lambda item: item["bounds"].get("Width", 0) * item["bounds"].get("Height", 0))
        evidence["captured_window"] = window
        if window.get("pid") != owned_pid or window.get("name") != rtf.name:
            raise RuntimeError("selected window does not have the exact owned PID and RTF title")

        capture = run(["screencapture", "-x", "-l", str(window["id"]), str(png)])
        evidence["screencapture_returncode"] = capture.returncode
        evidence["screencapture_stderr"] = capture.stderr.strip()
        if capture.returncode != 0 or not png.is_file() or png.stat().st_size == 0:
            raise RuntimeError(f"screencapture failed: {capture.stderr.strip()}")
        evidence["screenshot_info"] = analyze_png(png)

        evidence["trust_while_running"] = helper("trust").splitlines()
        evidence["appleevents_preflight_while_running"] = helper("aecheck").strip()
    except Exception as exc:
        error_message = f"{type(exc).__name__}: {exc}"
        exit_code = 1
        print(error_message, file=sys.stderr)
    finally:
        cleanup: dict = {}
        cleanup["owned_app_termination"] = finish_open_helper(open_helper)
        if owned_app is not None:
            termination = cleanup["owned_app_termination"]
            if not (termination.get("attempted") and termination.get("isTerminated") is True):
                cleanup_ok = False
                cleanup["owned_app_note"] = "normal termination of the owned instance was not confirmed; no signal or PID fallback was used"

        # Unregister only while the path still belongs to this probe's inode.
        if register_helper is not None:
            status_now = path_inode_status(dest, font_inode)
            try:
                reply = finish_font_helper(register_helper)
            except Exception:
                reply = ""
            if not reply:
                if status_now == "owned":
                    try:
                        reply = helper("unregister", str(dest)).strip()
                    except Exception as exc:
                        reply = f"UNREGISTERED fallback failed: {exc}"
                else:
                    reply = "UNREGISTERED not attempted: temporary font path is not owned by this probe"
            cleanup["unregister_reply"] = reply
            if "UNREGISTERED true" not in reply:
                cleanup_ok = False
        else:
            cleanup["unregister_reply"] = "UNREGISTERED not_started"

        status_now = path_inode_status(dest, font_inode)
        if font_owned:
            if status_now == "owned":
                try:
                    os.unlink(dest)
                    cleanup["temporary_font_removed"] = True
                    cleanup["temporary_font_cleanup_note"] = "unlinked only after device/inode matched"
                except OSError as exc:
                    cleanup["temporary_font_removed"] = False
                    cleanup["temporary_font_cleanup_error"] = str(exc)
                    cleanup_ok = False
            elif status_now == "missing":
                cleanup["temporary_font_removed"] = False
                cleanup["temporary_font_cleanup_note"] = "path already absent; nothing unlinked"
            else:
                cleanup["temporary_font_removed"] = False
                cleanup["temporary_font_cleanup_note"] = "path inode changed or unreadable; left untouched"
                cleanup_ok = False
        else:
            cleanup["temporary_font_removed"] = False
            cleanup["temporary_font_cleanup_note"] = "font file was not created by this probe; nothing unlinked"

        if fonts_dir_owned:
            try:
                os.rmdir(user_fonts)
                cleanup["fonts_dir_removed"] = True
            except OSError as exc:
                cleanup["fonts_dir_removed"] = False
                cleanup["fonts_dir_cleanup_note"] = f"left in place: {exc}"
        else:
            cleanup["fonts_dir_removed"] = False
            cleanup["fonts_dir_cleanup_note"] = "directory was not created by this probe; left in place"

        try:
            cleanup["lookup_after_unregister"] = lookup(args.ps_name)
        except Exception as exc:
            cleanup["lookup_after_unregister"] = []
            cleanup["lookup_error"] = str(exc)
            cleanup_ok = False
        cleanup["ok"] = cleanup_ok
        evidence["cleanup"] = cleanup
        if error_message is not None:
            evidence["error"] = error_message
        evidence["exit_code"] = exit_code if cleanup_ok else 1
        payload = (json.dumps(evidence, indent=2, sort_keys=True) + "\n").encode("utf-8")
        try:
            if evidence_fd is not None:
                view = memoryview(payload)
                while view:
                    written = os.write(evidence_fd, view)
                    view = view[written:]
                os.fsync(evidence_fd)
                os.close(evidence_fd)
                evidence_fd = None
        except OSError as exc:
            cleanup_ok = False
            error_message = f"cannot write evidence file: {exc}"
            exit_code = 1
        print(payload.decode("utf-8"), end="")
    if not cleanup_ok:
        exit_code = 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
