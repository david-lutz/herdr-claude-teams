"""tmux ``#{...}`` format-string rendering for display-message / list-* ``-F``.

Substitutes supported fields from a context mapping; unknown fields render as the
empty string (tmux-like) rather than erroring.
Spec: tmux-translation "display-message renders tmux format fields".
"""

from __future__ import annotations

import re

# man tmux, FORMATS section's variable table: the documented single-character
# shorthand aliases for the long #{field} form. Only these nine are handled —
# no #(shell), #[style], #{?...} conditionals, loops, or modifiers: none are
# evidenced as ever issued by Claude Code's Agent Teams.
_SHORT_ALIASES: dict[str, str] = {
    "D": "pane_id",
    "F": "window_flags",
    "H": "host",
    "h": "host_short",
    "I": "window_index",
    "P": "pane_index",
    "S": "session_name",
    "T": "pane_title",
    "W": "window_name",
}

_FIELD = re.compile(r"#\{([^}]*)\}|#([%s])" % re.escape("".join(_SHORT_ALIASES)))


def render(fmt: str, context: dict[str, str]) -> str:
    def _sub(m: re.Match[str]) -> str:
        field = m.group(1)
        if field is None:
            field = _SHORT_ALIASES[m.group(2)]
        return context.get(field, "")

    return _FIELD.sub(_sub, fmt)


def fields_referenced(fmt: str) -> set[str]:
    """Long-form field names a format string actually touches (either syntax).

    Lets a caller skip fetching an expensive-to-resolve context field (e.g. a
    workspace/tab label needing its own RPC round trip) when the format
    string never references it.
    """
    fields = set()
    for m in _FIELD.finditer(fmt):
        fields.add(m.group(1) if m.group(1) is not None else _SHORT_ALIASES[m.group(2)])
    return fields
