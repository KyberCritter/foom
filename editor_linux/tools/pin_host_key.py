#!/usr/bin/env python3
"""Pin the temporary VM's SSH host key from the trusted virtiofs share.

The guest cloud-init runcmd writes /etc/ssh/ssh_host_ed25519_key.pub to the
host-owned virtiofs share before signalling readiness. This script validates
that public key, writes or verifies the matching IP entry in a local
known_hosts file, and refuses to continue if the pinned key conflicts.

The SSH client must still use StrictHostKeyChecking=yes against this file;
run_probe.sh does that and never disables host checking.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import os
import struct
import subprocess
from pathlib import Path


def fingerprint(blob: bytes) -> str:
    return "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")


def load_pubkey(path: Path) -> tuple[str, str, bytes]:
    if not path.is_file():
        raise FileNotFoundError(
            f"guest host public key not found in trusted share: {path} "
            "(wait for cloud-init to finish writing it)"
        )
    lines = [line.strip() for line in path.read_text().splitlines() if line.strip()]
    if len(lines) != 1:
        raise ValueError(f"expected exactly one public key line in {path}, got {len(lines)}")
    parts = lines[0].split()
    if len(parts) < 2 or parts[0] != "ssh-ed25519":
        raise ValueError(f"unexpected host key type in {path}: {lines[0]!r}")
    key_type, key_b64 = parts[0], parts[1]
    try:
        blob = base64.b64decode(key_b64, validate=True)
    except Exception as exc:
        raise ValueError(f"invalid base64 in host key {path}: {exc}") from exc
    if len(blob) < 8:
        raise ValueError("truncated SSH public key blob")
    (wire_len,) = struct.unpack(">I", blob[:4])
    if blob[4 : 4 + wire_len] != b"ssh-ed25519":
        raise ValueError("SSH blob type is not ssh-ed25519")
    key_offset = 4 + wire_len
    if len(blob) != key_offset + 4 + 32:
        raise ValueError(f"unexpected ed25519 public key length {len(blob)}")
    (key_len,) = struct.unpack(">I", blob[key_offset : key_offset + 4])
    if key_len != 32:
        raise ValueError(f"unexpected ed25519 key material length {key_len}")
    return key_type, key_b64, blob


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--share", type=Path, required=True)
    parser.add_argument("--host", default="192.168.64.2")
    parser.add_argument("--port", type=int, default=22)
    parser.add_argument("--known-hosts", type=Path, required=True)
    parser.add_argument("--force", action="store_true", help="replace a conflicting entry for this host")
    args = parser.parse_args(argv)

    pub_path = args.share / "ssh_host_ed25519_key.pub"
    key_type, key_b64, blob = load_pubkey(pub_path)
    host_field = args.host if args.port == 22 else f"[{args.host}]:{args.port}"
    entry = f"{host_field} {key_type} {key_b64}\n"

    known = args.known_hosts
    existing_lines: list[str] = []
    if known.exists():
        existing_lines = known.read_text().splitlines()
    conflicting = []
    matching = []
    for line in existing_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        fields = stripped.split()
        if len(fields) >= 3 and fields[0] == host_field:
            candidate = f"{fields[0]} {fields[1]} {fields[2]}"
            if candidate == entry.strip():
                matching.append(line)
            else:
                conflicting.append(line)

    if conflicting and not args.force:
        raise SystemExit(
            f"known_hosts conflict for {host_field} in {known}; refusing to replace pinned key. "
            "If this is genuinely a rebuilt VM, remove the entry or pass --force deliberately."
        )

    if conflicting and args.force:
        existing_lines = [
            line
            for line in existing_lines
            if not (
                line.strip()
                and not line.strip().startswith("#")
                and len(line.split()) >= 3
                and line.split()[0] == host_field
            )
        ]

    if not matching:
        known.parent.mkdir(parents=True, exist_ok=True)
        # Remove a conflicting line only if --force was explicitly passed above.
        if conflicting and args.force:
            known.write_text("\n".join(existing_lines) + ("\n" if existing_lines else ""))
        with open(known, "a", encoding="utf-8") as handle:
            handle.write(entry)
        os.chmod(known, 0o600)
        action = "pinned"
    else:
        action = "verified"

    if known.read_text().count(entry) != 1:
        raise SystemExit(f"failed to establish exactly one pinned entry for {host_field} in {known}")

    # Independent ssh-keygen lookup of the same file and host.
    lookup = host_field
    proc = subprocess.run(
        ["ssh-keygen", "-F", lookup, "-f", str(known)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0 or key_b64 not in proc.stdout:
        raise SystemExit(
            f"ssh-keygen could not verify pinned entry in {known}:\n{proc.stdout}\n{proc.stderr}"
        )

    print(f"{action} {host_field} ed25519 {fingerprint(blob)} in {known}")
    fp_file = args.share / "ssh_host_ed25519_key.fingerprint"
    if fp_file.is_file():
        guest_fp = fp_file.read_text().strip().split()[1]
        if guest_fp != fingerprint(blob):
            raise SystemExit(
                f"guest fingerprint file disagrees with public key: {guest_fp} != {fingerprint(blob)}"
            )
        print(f"guest fingerprint file agrees: {guest_fp}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
