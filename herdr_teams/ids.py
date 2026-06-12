"""tmux <-> herdr id translation.

Canonical id is the herdr socket form (`w<hex>-N` pane, `w<hex>:N` tab,
`w<hex>` workspace); the sigil (`%`/`@`/`$`) is added on the wire to Claude and
stripped on input. Stateless per call. Implemented in tasks 5.1-5.2.
Spec: tmux-translation "tmux/herdr id translation".
"""

from __future__ import annotations


def to_tmux_pane(herdr_id: str) -> str:  # pragma: no cover - stub
    raise NotImplementedError("ids.to_tmux_pane — task 5.2")


def from_tmux_target(target: str) -> str:  # pragma: no cover - stub
    raise NotImplementedError("ids.from_tmux_target — task 5.2")
