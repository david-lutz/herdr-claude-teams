"""tmux `#{...}` format-string rendering for display-message / list-* -F.

Supports at least #{pane_id}, #{session_name}, #{window_index}; unknown fields
render empty (tmux-like). Implemented in tasks 7.1-7.2.
Spec: tmux-translation "display-message renders tmux format fields".
"""

from __future__ import annotations


def render(fmt: str, context: dict[str, str]) -> str:  # pragma: no cover - stub
    raise NotImplementedError("format.render — task 7.2")
