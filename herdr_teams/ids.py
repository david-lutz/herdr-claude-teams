"""tmux <-> herdr id translation.

Canonical id is the herdr socket form: pane ``w<hex>-N``, tab (window)
``w<hex>:N``, workspace (session) ``w<hex>``. On the wire to Claude the tmux
sigil is prepended (``%`` pane / ``@`` window / ``$`` session) and stripped when
Claude supplies a target. Pure functions, no persisted state (design D4).
Spec: tmux-translation "tmux/herdr id translation".
"""

from __future__ import annotations

PANE_SIGIL = "%"
WINDOW_SIGIL = "@"
SESSION_SIGIL = "$"
_SIGILS = (PANE_SIGIL, WINDOW_SIGIL, SESSION_SIGIL)


def _with_sigil(sigil: str, herdr_id: str) -> str:
    return herdr_id if herdr_id.startswith(sigil) else sigil + herdr_id


def to_tmux_pane(herdr_id: str) -> str:
    return _with_sigil(PANE_SIGIL, herdr_id)


def to_tmux_window(herdr_id: str) -> str:
    return _with_sigil(WINDOW_SIGIL, herdr_id)


def to_tmux_session(herdr_id: str) -> str:
    return _with_sigil(SESSION_SIGIL, herdr_id)


def from_tmux_target(target: str) -> str:
    """Strip a leading tmux sigil to recover the herdr id.

    Targets without a sigil (names, ``session:window`` forms, ``current``) are
    returned unchanged for the caller to interpret.
    """
    if target[:1] in _SIGILS:
        return target[1:]
    return target
