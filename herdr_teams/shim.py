"""tmux shim entry point: `python -m herdr_teams.shim <tmux-args>`.

Parses the tmux invocation, dispatches to a verb handler, and exits with a
tmux-shaped status (0 success / non-zero + stderr on failure or unknown verb).
Wired up in tasks 8.x. This is the per-call hot path — standard library only.
"""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - stub
    raise NotImplementedError("shim.main — tasks 8.x")


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv[1:]))
