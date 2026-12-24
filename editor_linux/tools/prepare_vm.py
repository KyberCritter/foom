#!/usr/bin/env python3
"""Prepare a temporary local Ubuntu arm64 VM for the LibreOffice Writer probe.

Everything is written inside --work-dir. No global install, user account on
the Mac, GUI window, or cloud resource is created. On macOS the helper is
ad-hoc signed with the Virtualization entitlement, which is enough to run a
local VM without a paid developer account.

Steps:
  1. Download pinned Ubuntu 24.04 (Noble) arm64 cloud image if not present and
     verify its SHA-256.
  2. Convert qcow2 (including compressed clusters) to a raw disk and extend it.
  3. Generate a throw-away SSH key and a NoCloud cloud-init seed ISO.
     cloud-init uses the image's default "ubuntu" user, installs the distro
     LibreOffice Writer and Poppler packages, and mounts the shared directory
     as /mnt/host (virtiofs tag "hostshare").
  4. Compile and ad-hoc sign tools/vz_runner.swift.
  5. Print the command that starts the headless VM.
"""

from __future__ import annotations

import argparse
import hashlib
import struct
import subprocess
import zlib
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
UBUNTU_IMAGE_URL = (
    "https://cloud-images.ubuntu.com/noble/20261215/"
    "noble-server-cloudimg-arm64.img"
)
UBUNTU_IMAGE_SHA256 = "988fa609ca9078ab9374d7574adb0c86ff108340a1afd24e1131018dcf9fb6c5"
DISK_SIZE_GB = 20


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def convert_qcow2(src: Path, dst: Path, size_gb: int) -> None:
    """Convert a qcow2 v3 image (standard and compressed clusters) to raw."""
    with open(src, "rb") as handle:
        header = handle.read(112)
        fields = struct.unpack(">IIQIIQIIQQIIQQQQII", header[:104])
        (
            magic,
            version,
            backing_off,
            _backing_size,
            cluster_bits,
            virtual_size,
            crypt_method,
            l1_size,
            l1_off,
            _rt_off,
            _rt_clusters,
            nb_snapshots,
            _snap_off,
            incompat,
            _compat,
            _autoclear,
            _refcount_order,
            _header_len,
        ) = fields
        if magic != 0x514649FB or version != 3:
            raise ValueError(f"not a qcow2 v3 image: {src}")
        if backing_off or crypt_method or nb_snapshots:
            raise ValueError("backing files, encryption and snapshots are unsupported")
        if incompat & ~0x1F:
            raise ValueError(f"unsupported qcow2 incompatible features: {incompat:#x}")
        if incompat & (1 << 3):
            raise ValueError("non-default compression type is unsupported")
        if incompat & (1 << 4):
            raise ValueError("extended L2 entries are unsupported")
        cluster = 1 << cluster_bits
        l2_entries = cluster // 8
        handle.seek(l1_off)
        l1 = struct.unpack(f">{l1_size}Q", handle.read(8 * l1_size))
        copied = compressed = zero = 0
        with open(dst, "wb") as out:
            out.truncate(virtual_size)
            for i, l1_entry in enumerate(l1):
                if l1_entry & (1 << 62):
                    raise ValueError("compressed L1 entries are unexpected")
                l2_offset = l1_entry & 0x00FFFFFFFFFFFE00
                if l2_offset == 0:
                    continue
                handle.seek(l2_offset)
                l2 = struct.unpack(f">{l2_entries}Q", handle.read(cluster))
                for j, entry in enumerate(l2):
                    guest_offset = (i * l2_entries + j) * cluster
                    if entry & (1 << 62):
                        x = 62 - (cluster_bits - 8)
                        compressed_offset = entry & ((1 << x) - 1)
                        additional = (entry >> x) & 0xFF
                        nbytes = (additional + 1) * 512 - (compressed_offset % 512)
                        handle.seek(compressed_offset)
                        compressed_bytes = handle.read(nbytes)
                        data = zlib.decompress(compressed_bytes, -15)
                        if len(data) != cluster:
                            raise ValueError("compressed cluster did not expand to one cluster")
                        out.seek(guest_offset)
                        out.write(data)
                        compressed += 1
                    else:
                        data_offset = entry & 0x00FFFFFFFFFFFE00
                        if data_offset == 0 or (entry & 1):
                            # Unallocated or explicit zero cluster; sparse output is zero.
                            zero += 1
                            continue
                        handle.seek(data_offset)
                        out.seek(guest_offset)
                        out.write(handle.read(cluster))
                        copied += 1
    with open(dst, "r+b") as out:
        out.truncate(size_gb * 1024**3)
    print(
        f"converted {src.name}: copied={copied} compressed={compressed} "
        f"zero/unallocated={zero} raw_size={size_gb}G"
    )


def make_seed_iso(
    work_dir: Path, public_key: str, instance_id: str = "editor-linux-001"
) -> Path:
    import pycdlib

    seed = work_dir / "seed"
    seed.mkdir(exist_ok=True)
    (seed / "meta-data").write_text(
        f"instance-id: {instance_id}\nlocal-hostname: editor-linux-test\n"
    )
    user_data = f"""#cloud-config
hostname: editor-linux-test
manage_etc_hosts: true
disable_root: true
users:
  - name: ubuntu
    gecos: Ubuntu
    groups: [adm, sudo]
    sudo: ALL=(ALL) NOPASSWD:ALL
    shell: /bin/bash
    lock_passwd: true
    ssh_authorized_keys:
      - {public_key}
ssh_pwauth: false
package_update: true
package_upgrade: false
packages:
  - openssh-server
  - libreoffice-writer
  - poppler-utils
  - python3
  - curl
  - xvfb
  - xdotool
  - xclip
  - x11-utils
  - imagemagick
  - openbox
  - dbus-x11
  - x11-apps
runcmd:
  - [ sh, -c, "mkdir -p /mnt/host; (modprobe virtiofs 2>/dev/null || true); (mount -t virtiofs hostshare /mnt/host 2>/tmp/hostshare-mount.err || true); if mountpoint -q /mnt/host; then cat /etc/ssh/ssh_host_ed25519_key.pub > /mnt/host/ssh_host_ed25519_key.pub; ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub > /mnt/host/ssh_host_ed25519_key.fingerprint; date -u > /mnt/host/cloud-init-ready; cp /var/log/cloud-init-output.log /mnt/host/cloud-init-output.log 2>/dev/null || true; fi; date -u > /var/tmp/cloud-init-done" ]
"""
    (seed / "user-data").write_text(user_data)
    iso_path = work_dir / "seed.iso"
    iso = pycdlib.PyCdlib()
    iso.new(interchange_level=3, joliet=3, rock_ridge="1.09", vol_ident="cidata")
    for name, iso_name in (("user-data", "USERDATA.;1"), ("meta-data", "METADATA.;1")):
        iso.add_file(
            str(seed / name),
            iso_path=f"/{iso_name}",
            rr_name=name,
            joliet_path=f"/{name}",
        )
    iso.write(str(iso_path))
    iso.close()
    return iso_path


def ensure_key(work_dir: Path) -> Path:
    key = work_dir / "id_ed25519"
    if not key.exists():
        subprocess.run(
            ["ssh-keygen", "-t", "ed25519", "-N", "", "-f", str(key), "-C", "editor-linux-test"],
            check=True,
            capture_output=True,
            text=True,
        )
    return key


def compile_runner(work_dir: Path, force: bool = False) -> Path:
    binary = work_dir / "vz_runner"
    source = TOOLS_DIR / "vz_runner.swift"
    if force or not binary.exists() or source.stat().st_mtime > binary.stat().st_mtime:
        subprocess.run(
            ["swiftc", "-O", str(source), "-o", str(binary)],
            check=True,
        )
    entitlements = work_dir / "vz.entitlements"
    entitlements.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
        '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0"><dict>'
        "<key>com.apple.security.virtualization</key><true/>"
        "</dict></plist>\n"
    )
    subprocess.run(
        ["codesign", "--force", "--sign", "-", "--entitlements", str(entitlements), str(binary)],
        check=True,
        capture_output=True,
        text=True,
    )
    return binary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--image", type=Path, default=None, help="existing qcow2 (otherwise download pinned image)")
    parser.add_argument("--disk-gb", type=int, default=DISK_SIZE_GB)
    parser.add_argument("--force", action="store_true", help="rebuild disk/seed/runner")
    args = parser.parse_args(argv)
    work = args.work_dir.resolve()
    work.mkdir(parents=True, exist_ok=True)
    share = work / "host_share"
    share.mkdir(exist_ok=True)

    qcow2 = args.image.resolve() if args.image else work / "noble-server-cloudimg-arm64.img"
    disk = work / "disk.raw"
    if args.force or not disk.exists():
        if not qcow2.exists():
            print(f"downloading pinned Ubuntu image to {qcow2}")
            subprocess.run(["curl", "-fL", "--retry", "3", "-o", str(qcow2), UBUNTU_IMAGE_URL], check=True)
        digest = sha256_file(qcow2)
        if digest != UBUNTU_IMAGE_SHA256:
            raise SystemExit(
                f"Ubuntu image SHA-256 mismatch: got {digest}, expected {UBUNTU_IMAGE_SHA256}"
            )
        convert_qcow2(qcow2, disk, args.disk_gb)
    else:
        print(f"disk exists: {disk}")

    ensure_key(work)
    public_key = (work / "id_ed25519.pub").read_text().strip()
    seed_iso = work / "seed.iso"
    if args.force or not seed_iso.exists():
        seed_iso = make_seed_iso(work, public_key)
    print(f"seed ISO: {seed_iso}")

    runner = compile_runner(work, force=args.force)
    print(f"runner: {runner}")
    print("\nStart the VM (background):")
    print(
        f'  cd {work} && nohup ./vz_runner --disk disk.raw --seed seed.iso '
        f'--var-store efi.bin --console console.log --share {share} '
        f'--timeout 3600 > runner.log 2>&1 &'
    )
    print(
        "Wait until host_share/cloud-init-ready and host_share/ssh_host_ed25519_key.pub exist. "
        "Then pin the guest host key and run tools/run_probe.sh (which verifies the pin)."
    )
    print(
        "  uv run --locked python tools/pin_host_key.py --share \"$VM_DIR/host_share\" "
        "--host 192.168.64.2 --known-hosts \"$VM_DIR/known_hosts\""
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
