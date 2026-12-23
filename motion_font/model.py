"""Bounded DOOM movement experiment. Copyright 2026 Scott Ratchford. MIT."""
import re
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMMANDS = ".fsw"
LIMIT = 4


def inputs(wad=ROOT / "DOOM1.WAD", source=ROOT / "DOOM/linuxdoom-1.10/tables.c"):
    data = Path(wad).read_bytes()
    magic, count, directory = struct.unpack_from("<4sii", data)
    if magic not in (b"IWAD", b"PWAD") or count <= 0:
        raise ValueError("not a WAD")
    entries = [struct.unpack_from("<ii8s", data, directory + i * 16) for i in range(count)]
    names = [n.rstrip(b"\0") for _, _, n in entries]
    start = names.index(b"E1M1")
    if names[start + 1] != b"THINGS":
        raise ValueError("E1M1 THINGS must follow map marker")
    offset, size, _ = entries[start + 1]
    if size % 10:
        raise ValueError("invalid THINGS")
    things = [struct.unpack_from("<hhhhh", data, p) for p in range(offset, offset + size, 10)]
    starts = [t for t in things if t[3] == 1]
    if len(starts) != 1:
        raise ValueError("expected one player-one start")
    x, y, angle, _, _ = starts[0]
    text = Path(source).read_text()
    match = re.search(r"int\s+finesine\[10240\]\s*=\s*\{(.*?)\}", text, re.S)
    if not match:
        raise ValueError("cannot find upstream finesine table")
    sine = [int(n) for n in re.findall(r"-?\d+", match.group(1))]
    if len(sine) != 10240:
        raise ValueError("invalid sine table")
    index = (angle // 45) * 1024
    return (x << 16, y << 16, 0, 0), (sine[index + 2048], sine[index])


def step(state, command, trig):
    """P_Thrust then unobstructed grounded P_XYMovement, signed fixed point."""
    if command not in COMMANDS:
        raise ValueError("unsupported command")
    x, y, mx, my = state
    forward = {"w": 25, "s": -25, ".": 0, "f": 0}[command]
    mx += (forward * 2048 * trig[0]) >> 16
    my += (forward * 2048 * trig[1]) >> 16
    x += mx
    y += my
    if -4096 < mx < 4096 and -4096 < my < 4096 and not forward:
        mx = my = 0
    else:
        mx, my = (mx * 0xe800) >> 16, (my * 0xe800) >> 16
    return x, y, mx, my
