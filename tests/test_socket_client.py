"""§6 — herdr socket client (spec: tmux-translation socket calls)."""

from __future__ import annotations

import pytest

from _fake_herdr import FakeHerdr
from herdr_claude_teams import socket_client


def test_round_trip_ping(tmp_path):
    with FakeHerdr(tmp_path) as fake:
        result = socket_client.call("ping", socket_path=fake.path)
        assert result["type"] == "pong"
        assert fake.state.methods() == ["ping"]


def test_error_reply_raises_herdr_error(tmp_path):
    with FakeHerdr(tmp_path) as fake:
        fake.state.fail("pane.close", code="pane_not_found", message="nope")
        with pytest.raises(socket_client.HerdrError) as ei:
            socket_client.call("pane.close", {"pane_id": "wLEAD-9"}, socket_path=fake.path)
        assert ei.value.code == "pane_not_found"


def test_uses_env_socket_path(tmp_path, monkeypatch):
    with FakeHerdr(tmp_path) as fake:
        monkeypatch.setenv("HERDR_SOCKET_PATH", fake.path)
        result = socket_client.call("pane.list")
        assert result["type"] == "pane_list"


def test_missing_socket_path_raises(monkeypatch):
    monkeypatch.delenv("HERDR_SOCKET_PATH", raising=False)
    with pytest.raises(RuntimeError):
        socket_client.call("ping")
