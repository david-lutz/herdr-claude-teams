"""§11.1 — live smoke test against a real herdr server.

Opt-in (set ``HERDR_CLAUDE_TEAMS_LIVE=1``) so the default suite stays hermetic and does
not mutate a running herdr session. Exercises create/split/read/close in a
throwaway workspace and restores the prior focus.
"""

from __future__ import annotations

import os

import pytest

from herdr_claude_teams import socket_client as sc

pytestmark = pytest.mark.skipif(
    not os.environ.get("HERDR_CLAUDE_TEAMS_LIVE"),
    reason="set HERDR_CLAUDE_TEAMS_LIVE=1 to run against a real herdr server",
)


def _reachable() -> bool:
    try:
        sc.call("ping")
        return True
    except Exception:
        return False


def test_live_create_split_read_close():
    if not _reachable():
        pytest.skip("no reachable herdr socket")

    focused_before = [p for p in sc.call("pane.list")["panes"] if p.get("focused")]

    ws = sc.call("workspace.create", {"label": "herdr-claude-teams-smoke", "focus": False})
    ws_id = ws["workspace"]["workspace_id"]
    root = ws["root_pane"]["pane_id"]
    try:
        split = sc.call("pane.split", {"target_pane_id": root, "direction": "right", "focus": False})
        new_pane = split["pane"]["pane_id"]
        # The target_pane_id is honored: the split lands in OUR workspace.
        assert new_pane.split("-")[0] == ws_id

        read = sc.call(
            "pane.read",
            {"pane_id": root, "source": "visible", "lines": 2, "format": "text", "strip_ansi": True},
        )
        assert "text" in read["read"]

        sc.call("pane.close", {"pane_id": new_pane})
    finally:
        sc.call("workspace.close", {"workspace_id": ws_id})
        if focused_before:
            sc.call("workspace.focus", {"workspace_id": focused_before[0]["workspace_id"]})
