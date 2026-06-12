"""send-keys key-name -> byte translation.

Covers Enter/C-m, Tab/C-i, Space, BSpace, Escape/C-[, C-c, C-d, C-z, C-l, ...
Implemented in tasks 7.3-7.4. Spec: tmux-translation "send-keys delivers literal
text and translated keys".
"""

from __future__ import annotations


def translate_token(token: str) -> str:  # pragma: no cover - stub
    raise NotImplementedError("keys.translate_token — task 7.4")
