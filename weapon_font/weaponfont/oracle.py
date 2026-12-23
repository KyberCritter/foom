"""Read-only harness for the supplied DOOM oracle (oracle/build, oracle main).

Builds the oracle into a caller-supplied temporary directory and runs it with
ORACLE_OBSERVE=1. This module never writes inside oracle/ and never edits the
oracle sources.
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .model import PistolMachine

REPO_ROOT = Path(__file__).resolve().parents[2]
ORACLE_BUILD = REPO_ROOT / "oracle" / "build"
WAD_PATH = REPO_ROOT / "DOOM1.WAD"


@dataclass(frozen=True)
class BulletDrop:
    tick: int
    amount: int
    before: int
    after: int


@dataclass(frozen=True)
class OracleSummary:
    commands: str
    records: tuple[dict[str, Any], ...]
    initial_bullets: int
    final_bullets: int
    drops: tuple[BulletDrop, ...]
    min_health: int
    max_health: int
    final_kills: int
    playerstates: tuple[int, ...]
    exit_pending: bool

    @property
    def shot_ticks(self) -> tuple[int, ...]:
        return tuple(drop.tick for drop in self.drops)

    @property
    def shots(self) -> int:
        return self.initial_bullets - self.final_bullets

    @property
    def unblocked(self) -> bool:
        """Stationary, alive, undamaged, no kills and no exit queued.

        This is the narrow reproducible class this probe compares against:
        fresh E1M1 spawn, HMP skill, only f/. commands. It is not a claim
        about blocked lines of fire, combat damage, or general gameplay.
        """
        return (
            self.unblocked_criteria_failures() == []
        )

    def unblocked_criteria_failures(self) -> list[str]:
        failures: list[str] = []
        if any(state != 0 for state in self.playerstates):
            failures.append(f"playerstate not always live: {sorted(set(self.playerstates))}")
        if self.min_health != 100 or self.max_health != 100:
            failures.append(f"health changed: {self.min_health}..{self.max_health}")
        if self.final_kills != 0:
            failures.append(f"kills={self.final_kills}, expected 0")
        if self.exit_pending:
            failures.append("exit_pending became true")
        if any(drop.amount != 1 for drop in self.drops):
            failures.append(f"non-unit bullet drop: {self.drops}")
        return failures


def build_oracle(build_dir: str | Path) -> Path:
    """Build the oracle executable into an existing temporary directory."""
    build_dir = Path(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)
    if not ORACLE_BUILD.is_file():
        raise FileNotFoundError(f"oracle/build not found: {ORACLE_BUILD}")
    proc = subprocess.run(
        [str(ORACLE_BUILD), str(build_dir)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    binary = build_dir / "oracle"
    if proc.returncode != 0 or not binary.is_file():
        raise RuntimeError(
            f"oracle build failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
        )
    return binary


def run_oracle_observe(
    oracle_binary: str | Path,
    commands: str,
    wad_path: str | Path = WAD_PATH,
    timeout: int = 120,
) -> tuple[dict[str, Any], ...]:
    """Run oracle with ORACLE_OBSERVE=1 and return all JSON records."""
    env = os.environ.copy()
    env["ORACLE_OBSERVE"] = "1"
    proc = subprocess.run(
        [str(oracle_binary), str(wad_path), commands],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"oracle failed (rc={proc.returncode}) for {commands!r}:\n{proc.stderr[-2000:]}"
        )
    records: list[dict[str, Any]] = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if line:
            records.append(json.loads(line))
    expected_records = len(commands) + 1
    if len(records) != expected_records:
        raise ValueError(
            f"oracle returned {len(records)} records, expected {expected_records} for {commands!r}"
        )
    for index, record in enumerate(records):
        if record.get("tick") != index:
            raise ValueError(f"oracle tick mismatch at record {index}: {record}")
        expected_command = None if index == 0 else commands[index - 1]
        if record.get("command") != expected_command:
            raise ValueError(
                f"oracle command mismatch at tick {index}: "
                f"{record.get('command')!r} != {expected_command!r}"
            )
    return tuple(records)


def summarize_oracle(commands: str, records: tuple[dict[str, Any], ...]) -> OracleSummary:
    drops: list[BulletDrop] = []
    previous_bullets = int(records[0]["bullets"])
    initial_bullets = previous_bullets
    healths: list[int] = []
    playerstates: list[int] = []
    exit_pending = False
    for record in records:
        bullets = int(record["bullets"])
        if bullets < previous_bullets:
            drops.append(
                BulletDrop(
                    tick=int(record["tick"]),
                    amount=previous_bullets - bullets,
                    before=previous_bullets,
                    after=bullets,
                )
            )
        previous_bullets = bullets
        healths.append(int(record["health"]))
        playerstates.append(int(record["playerstate"]))
        exit_pending = exit_pending or bool(record.get("exit_pending", False))
    return OracleSummary(
        commands=commands,
        records=records,
        initial_bullets=initial_bullets,
        final_bullets=previous_bullets,
        drops=tuple(drops),
        min_health=min(healths),
        max_health=max(healths),
        final_kills=int(records[-1]["kills"]),
        playerstates=tuple(playerstates),
        exit_pending=exit_pending,
    )


def observe(
    oracle_binary: str | Path,
    commands: str,
    wad_path: str | Path = WAD_PATH,
) -> OracleSummary:
    records = run_oracle_observe(oracle_binary, commands, wad_path)
    return summarize_oracle(commands, records)


def compare_oracle_to_model(
    summary: OracleSummary, machine: PistolMachine
) -> list[str]:
    """Return a list of mismatches between oracle bullets/timing and model."""
    simulation = machine.simulate(summary.commands)
    failures: list[str] = []
    if summary.initial_bullets != simulation.initial_ammo:
        failures.append(
            f"initial bullets {summary.initial_bullets} != {simulation.initial_ammo}"
        )
    if summary.final_bullets != simulation.ammo_remaining:
        failures.append(
            f"final bullets {summary.final_bullets} != {simulation.ammo_remaining}"
        )
    if summary.shot_ticks != simulation.shot_ticks:
        failures.append(
            f"shot ticks {summary.shot_ticks} != model {simulation.shot_ticks}"
        )
    if summary.shots != simulation.shots:
        failures.append(f"shots {summary.shots} != model {simulation.shots}")
    if any(drop.amount != 1 for drop in summary.drops):
        failures.append(f"expected single-bullet drops, got {summary.drops}")
    return failures
