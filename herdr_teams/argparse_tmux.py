"""Per-verb tmux argument parsing.

Flag semantics depend on the verb (e.g. `-l` is a size for split-window but the
literal switch for send-keys), and clustered single-char flags expand.
Implemented in tasks 4.1-4.2; spec: tmux-translation "Per-verb argument parsing".
"""

from __future__ import annotations


def parse(verb: str, args: list[str]):  # pragma: no cover - stub
    raise NotImplementedError("argparse_tmux.parse — task 4.2")
