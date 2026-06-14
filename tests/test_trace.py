"""§10 — HERDR_CLAUDE_TEAMS_DEBUG-gated trace (design D10)."""

from __future__ import annotations

import json

from _fake_herdr import FakeHerdr
from herdr_claude_teams import shim


def _events(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_trace_records_argv_verb_rpc_and_exit(monkeypatch, tmp_path, capsys):
    trace_file = tmp_path / "trace.log"
    with FakeHerdr(leader_pane="wL-1") as fake:
        monkeypatch.setenv("HERDR_SOCKET_PATH", fake.path)
        monkeypatch.setenv("HERDR_CLAUDE_TEAMS_DEBUG", str(trace_file))
        shim.main(["split-window", "-t", "%term_1", "-h", "-P", "-F", "#{pane_id}"])

    events = _events(trace_file)
    kinds = [e["event"] for e in events]
    assert "argv" in kinds
    assert "verb" in kinds
    assert "rpc" in kinds
    assert "exit" in kinds
    rpc_methods = [e["method"] for e in events if e["event"] == "rpc"]
    assert rpc_methods == ["pane.list", "pane.split"]  # resolve target, then split
    exit_ev = next(e for e in events if e["event"] == "exit")
    assert exit_ev["code"] == 0


def test_trace_is_noop_when_unset(monkeypatch, tmp_path, capsys):
    trace_file = tmp_path / "trace.log"
    with FakeHerdr(leader_pane="wL-1") as fake:
        monkeypatch.setenv("HERDR_SOCKET_PATH", fake.path)
        monkeypatch.delenv("HERDR_CLAUDE_TEAMS_DEBUG", raising=False)
        shim.main(["list-panes", "-F", "#{pane_id}"])
    assert not trace_file.exists()
