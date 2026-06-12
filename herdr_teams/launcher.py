"""`herdr-teams` launcher entry point.

Inside a herdr pane: resolves the leader pane (pane.get($HERDR_PANE_ID)), exports
a fake tmux environment, enables agent-teams, prepends the shim dir to PATH, and
execs claude. Launch behavior is implemented in tasks 9.x; the shim-dir
materialization below is the §2.3 deliverable.
"""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

SHIM_NAME = "tmux"


def materialize_shim_dir(target_dir: str | os.PathLike[str], *, python: str | None = None) -> Path:
    """Write an executable ``tmux`` shim into ``target_dir`` and return its path.

    The shim execs the current interpreter (so ``herdr_teams`` is importable)
    against the shim module — plain interpreter invocation, no ``uv run`` in the
    per-call path (design D2a).
    """
    interpreter = python or sys.executable
    shim_dir = Path(target_dir)
    shim_dir.mkdir(parents=True, exist_ok=True)
    shim_path = shim_dir / SHIM_NAME
    shim_path.write_text(
        f'#!/bin/sh\nexec "{interpreter}" -m herdr_teams.shim "$@"\n',
        encoding="utf-8",
    )
    shim_path.chmod(shim_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return shim_path


def main() -> int:  # pragma: no cover - stub
    raise SystemExit("herdr-teams: launcher not implemented yet — tasks 9.x")


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
