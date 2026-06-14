"""send-keys key-name -> byte translation.

Translates tmux key names to the bytes they emit. Unknown tokens (ordinary text)
pass through unchanged. Spec: tmux-translation "send-keys delivers literal text
and translated keys".
"""

from __future__ import annotations

_NAMED: dict[str, str] = {
    "enter": "\r",
    "c-m": "\r",
    "kpenter": "\r",
    "tab": "\t",
    "c-i": "\t",
    "space": " ",
    "bspace": "\x7f",
    "backspace": "\x7f",
    "escape": "\x1b",
    "esc": "\x1b",
    "c-[": "\x1b",
    "c-c": "\x03",
    "c-d": "\x04",
    "c-z": "\x1a",
    "c-l": "\x0c",
}


def translate_token(token: str) -> str:
    lowered = token.lower()
    if lowered in _NAMED:
        return _NAMED[lowered]
    # General C-<letter> control chars (C-a..C-z -> 0x01..0x1a).
    if len(token) == 3 and lowered[:2] == "c-" and token[2].isalpha():
        return chr(ord(token[2].upper()) - 64)
    return token
