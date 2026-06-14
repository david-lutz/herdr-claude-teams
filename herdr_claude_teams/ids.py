"""tmux <-> herdr id translation.

The Claude-facing canonical **pane** id is the pane's stable ``terminal_id``
(``term_…``), which survives herdr's positional renumbering — so a cached id
never strands at teardown (design D1). Windows/sessions still use their herdr
socket form (tab ``w<hex>:N``, workspace ``w<hex>``). On the wire to Claude a
tmux sigil is prepended (``%`` pane / ``@`` window / ``$`` session) and stripped
when Claude supplies a target.

These helpers stay pure sigil string ops (no persisted state, design D4). A
``%<terminal_id>`` target must then be mapped to the pane's *current* herdr
``pane_id`` before a socket call; that resolution needs live state, so it lives
in ``verbs.resolve_target`` (design D5), not here.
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
