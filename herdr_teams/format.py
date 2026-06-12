"""tmux ``#{...}`` format-string rendering for display-message / list-* ``-F``.

Substitutes supported fields from a context mapping; unknown fields render as the
empty string (tmux-like) rather than erroring.
Spec: tmux-translation "display-message renders tmux format fields".
"""

from __future__ import annotations

import re

_FIELD = re.compile(r"#\{([^}]*)\}")


def render(fmt: str, context: dict[str, str]) -> str:
    return _FIELD.sub(lambda m: context.get(m.group(1), ""), fmt)
