"""tmux verb -> herdr socket-call dispatch table.

Translated verbs: split-window, send-keys, capture-pane, display-message,
list-panes, list-windows, select-pane, select-window, kill-pane, kill-window,
resize-pane, rename-window, new-window, new-session, has-session.
No-op allowlist: select-layout, set-option/set, setw, source-file,
refresh-client, attach-session, detach-client, cosmetic select-pane -P/-T.
Unknown verbs hard-fail. Implemented in tasks 8.1-8.9.
Spec: tmux-translation (most requirements).
"""

from __future__ import annotations

# Verbs accepted as no-ops (exit 0, no state-changing socket call).
NOOP_VERBS: frozenset[str] = frozenset(
    {
        "select-layout",
        "set-option",
        "set",
        "set-window-option",
        "setw",
        "source-file",
        "refresh-client",
        "attach-session",
        "detach-client",
    }
)


def dispatch(verb: str, args: list[str]) -> int:  # pragma: no cover - stub
    raise NotImplementedError("verbs.dispatch — tasks 8.1-8.8")
