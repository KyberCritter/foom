"""Location and validation of the temporary Graphite toolchain.

No tool binaries live in the repository. ``tools/bootstrap_toolchain.sh``
builds them into a caller-supplied temporary directory and records the paths
resolved by this module. Set ``GRAPHITE_TOOLCHAIN`` to that directory.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


class ToolchainError(RuntimeError):
    pass


@dataclass(frozen=True)
class Toolchain:
    root: Path
    grcompiler: Path
    gdlpp: Path
    stddef_dir: Path
    hb_pick: Path
    gr2fonttest: Path
    icu_lib: Path

    @classmethod
    def from_root(cls, root: str | Path | Toolchain | None = None) -> Toolchain:
        if isinstance(root, cls):
            return root
        raw = root if root is not None else os.environ.get("GRAPHITE_TOOLCHAIN")
        if not raw:
            raise ToolchainError(
                "GRAPHITE_TOOLCHAIN is not set; run tools/bootstrap_toolchain.sh "
                "in an approved temp directory and point GRAPHITE_TOOLCHAIN at it"
            )
        path = Path(raw).expanduser().resolve()
        toolchain = cls(
            root=path,
            grcompiler=path / "grcompiler" / "bin" / "grcompiler",
            gdlpp=path / "grcompiler" / "bin" / "gdlpp",
            stddef_dir=path / "grcompiler" / "share" / "grcompiler",
            hb_pick=path / "hb_pick",
            gr2fonttest=path / "graphite2-build" / "gr2fonttest" / "gr2fonttest",
            icu_lib=path / "icu" / "lib",
        )
        missing = toolchain.missing()
        if missing:
            raise ToolchainError(
                "temporary Graphite toolchain is incomplete at "
                f"{path}; missing: {', '.join(missing)}"
            )
        return toolchain

    def required_paths(self) -> dict[str, Path]:
        return {
            "grcompiler": self.grcompiler,
            "gdlpp": self.gdlpp,
            "stddef.gdh directory": self.stddef_dir,
            "hb_pick": self.hb_pick,
            "gr2fonttest": self.gr2fonttest,
        }

    def missing(self) -> list[str]:
        return [
            label for label, path in self.required_paths().items() if not path.exists()
        ]

    def toolchain_env(self) -> dict[str, str]:
        """Environment additions needed by grcompiler and its preprocessor."""
        env = os.environ.copy()
        env["GDLPP"] = str(self.gdlpp)
        env["GDLPP_PREFS"] = f"-I{self.stddef_dir}"
        if self.icu_lib.is_dir():
            for key in ("DYLD_LIBRARY_PATH", "LD_LIBRARY_PATH"):
                existing = env.get(key, "")
                env[key] = (
                    f"{self.icu_lib}:{existing}" if existing else str(self.icu_lib)
                )
        return env
