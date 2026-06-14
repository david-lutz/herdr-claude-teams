"""`herdr-claude-teams` launcher entry point.

Inside a herdr pane: resolves the leader pane (``pane.get($HERDR_PANE_ID)``),
exports a fake tmux environment, enables agent-teams, prepends the shim dir to
PATH, and execs ``claude``. Leader-only environment (design D5) — no shell rc,
herdr config, or ``~/.claude`` is touched. Spec: teams-launcher.
"""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

from . import ids, socket_client

SHIM_NAME = "tmux"


def materialize_shim_dir(target_dir: str | os.PathLike[str], *, python: str | None = None) -> Path:
    """Write an executable ``tmux`` shim into ``target_dir`` and return its path.

    Execs the current interpreter against the shim module — plain interpreter
    invocation, no ``uv run`` in the per-call path (design D2a).
    """
    interpreter = python or sys.executable
    shim_dir = Path(target_dir)
    shim_dir.mkdir(parents=True, exist_ok=True)
    shim_path = shim_dir / SHIM_NAME
    shim_path.write_text(
        f'#!/bin/sh\nexec "{interpreter}" -m herdr_claude_teams.shim "$@"\n',
        encoding="utf-8",
    )
    shim_path.chmod(shim_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return shim_path


def default_shim_dir(env: dict | None = None) -> Path:
    env = env if env is not None else os.environ
    base = env.get("XDG_CACHE_HOME") or os.path.join(env.get("HOME", ""), ".cache")
    return Path(base) / "herdr-claude-teams" / "shim"


def in_herdr(env: dict) -> bool:
    return env.get("HERDR_ENV") == "1" and bool(env.get("HERDR_SOCKET_PATH"))


def resolve_leader_pane(env: dict) -> dict:
    """Resolve the running pane to its canonical herdr pane via HERDR_PANE_ID."""
    result = socket_client.call(
        "pane.get",
        {"pane_id": env.get("HERDR_PANE_ID")},
        socket_path=env["HERDR_SOCKET_PATH"],
    )
    return result["pane"]


def build_env(env: dict, leader_pane: dict, *, shim_dir: str, pid: int) -> dict:
    socket_path = env["HERDR_SOCKET_PATH"]
    new = dict(env)
    new["TMUX_PANE"] = ids.to_tmux_pane(leader_pane["terminal_id"])
    new["TMUX"] = f"{socket_path},{pid},herdr"
    new["CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS"] = "1"
    new["PATH"] = f"{shim_dir}{os.pathsep}{env.get('PATH', '')}"
    return new


def main(argv: list[str] | None = None, *, _exec=os.execvpe) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    env = dict(os.environ)

    if not in_herdr(env):
        sys.stderr.write(
            "herdr-claude-teams: must be run inside a herdr pane "
            "(HERDR_ENV / HERDR_SOCKET_PATH not set)\n"
        )
        return 2

    try:
        leader = resolve_leader_pane(env)
    except Exception as exc:  # noqa: BLE001 - report and refuse to launch
        sys.stderr.write(f"herdr-claude-teams: could not resolve leader pane: {exc}\n")
        return 2

    shim_dir = default_shim_dir(env)
    materialize_shim_dir(shim_dir)
    new_env = build_env(env, leader, shim_dir=str(shim_dir), pid=os.getpid())

    _exec("claude", ["claude", *argv], new_env)
    # Only reached if exec returns (e.g. claude not found, or a test double).
    sys.stderr.write("herdr-claude-teams: failed to exec claude\n")
    return 127


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
