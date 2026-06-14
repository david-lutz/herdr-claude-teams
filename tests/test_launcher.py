"""§9 — launcher (spec: teams-launcher)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from _fake_herdr import FakeHerdr
from herdr_claude_teams import launcher


class _ExecCalled(Exception):
    def __init__(self, file, args, env):
        self.file, self.args, self.env = file, args, env


def _rec_exec(file, args, env):
    raise _ExecCalled(file, args, env)


def _herdr_env(monkeypatch, fake, tmp_path, pane_env_id="p_5"):
    fake.state.aliases[pane_env_id] = "wX-1"
    monkeypatch.setenv("HERDR_ENV", "1")
    monkeypatch.setenv("HERDR_SOCKET_PATH", fake.path)
    monkeypatch.setenv("HERDR_PANE_ID", pane_env_id)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / ".cache"))
    monkeypatch.setenv("PATH", "/usr/bin:/bin")


def test_fallback_execs_claude_outside_herdr(monkeypatch):
    monkeypatch.delenv("HERDR_ENV", raising=False)
    monkeypatch.delenv("HERDR_SOCKET_PATH", raising=False)
    called = []
    code = launcher.main([], _exec_plain=lambda file, args: called.append((file, args)))
    assert called == [("claude", ["claude"])]
    assert code == 127


def test_fallback_passes_argv_through(monkeypatch):
    monkeypatch.delenv("HERDR_ENV", raising=False)
    monkeypatch.delenv("HERDR_SOCKET_PATH", raising=False)
    called = []
    code = launcher.main(
        ["--version", "foo", "bar"],
        _exec_plain=lambda file, args: called.append((file, args)),
    )
    assert called == [("claude", ["claude", "--version", "foo", "bar"])]
    assert code == 127


def test_fallback_does_not_modify_env(monkeypatch):
    monkeypatch.delenv("HERDR_ENV", raising=False)
    monkeypatch.delenv("HERDR_SOCKET_PATH", raising=False)
    snapshot = dict(os.environ)
    env_at_call: dict = {}

    def rec_exec_plain(file, args):
        env_at_call.update(os.environ)

    launcher.main([], _exec_plain=rec_exec_plain)
    assert env_at_call == snapshot


def test_launcher_execs_claude_with_fake_tmux_env(monkeypatch, tmp_path):
    with FakeHerdr(leader_pane="wX-1") as fake:
        _herdr_env(monkeypatch, fake, tmp_path)
        with pytest.raises(_ExecCalled) as ei:
            launcher.main(["--resume", "foo"], _exec=_rec_exec)
        call = ei.value
        assert call.file == "claude"
        assert list(call.args) == ["claude", "--resume", "foo"]  # passthrough
        env = call.env
        assert env["TMUX_PANE"] == "%term_1"  # leader's stable terminal id, not %wX-1
        assert env["TMUX"].startswith(f"{fake.path},") and env["TMUX"].endswith(",herdr")
        assert env["CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS"] == "1"


def test_tmux_pane_uses_terminal_id_independent_of_focus_and_renumber(monkeypatch, tmp_path):
    with FakeHerdr(leader_pane="wX-1") as fake:
        _herdr_env(monkeypatch, fake, tmp_path)
        # A second pane is created and focused, then a renumber happens — none of
        # this changes the leader's stable terminal id.
        fake.state.handle("pane.split", {"target_pane_id": "wX-1", "focus": True})  # wX-2 / term_2
        fake.state.handle("pane.close", {"pane_id": "wX-2"})
        with pytest.raises(_ExecCalled) as ei:
            launcher.main([], _exec=_rec_exec)
        assert ei.value.env["TMUX_PANE"] == "%term_1"


def test_shim_dir_is_first_on_path_and_resolves_tmux(monkeypatch, tmp_path):
    with FakeHerdr(leader_pane="wX-1") as fake:
        _herdr_env(monkeypatch, fake, tmp_path)
        with pytest.raises(_ExecCalled) as ei:
            launcher.main([], _exec=_rec_exec)
        path_entries = ei.value.env["PATH"].split(os.pathsep)
        shim_dir = path_entries[0]
        assert (Path(shim_dir) / "tmux").exists()
        assert os.access(Path(shim_dir) / "tmux", os.X_OK)


def test_no_global_state_written(monkeypatch, tmp_path):
    with FakeHerdr(leader_pane="wX-1") as fake:
        _herdr_env(monkeypatch, fake, tmp_path)
        with pytest.raises(_ExecCalled):
            launcher.main([], _exec=_rec_exec)
    # Nothing written under HOME except the cache shim dir.
    assert not (tmp_path / ".zshrc").exists()
    assert not (tmp_path / ".claude").exists()
    assert not (tmp_path / ".config" / "herdr").exists()
    assert (tmp_path / ".cache" / "herdr-claude-teams" / "shim" / "tmux").exists()
