"""§8 — verb handlers (spec: tmux-translation)."""

from __future__ import annotations

import pytest

from _fake_herdr import FakeHerdr
from herdr_teams import shim


def run(fake, monkeypatch, capsys, argv):
    monkeypatch.setenv("HERDR_SOCKET_PATH", fake.path)
    code = shim.main(argv)
    cap = capsys.readouterr()
    return code, cap.out, cap.err


def split_params(fake):
    return [p for (m, p) in fake.state.requests if m == "pane.split"]


def test_split_window_horizontal_prints_new_pane_and_keeps_leader(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        code, out, _ = run(fake, monkeypatch, capsys,
                            ["split-window", "-t", "%wL-1", "-h", "-l", "70%", "-P", "-F", "#{pane_id}"])
        assert code == 0
        assert out.strip() == "%wL-2"
        p = split_params(fake)[0]
        assert p["direction"] == "right" and p["target_pane_id"] == "wL-1" and p["ratio"] == 0.7
        assert fake.state.pane("wL-1")["focused"] is True


def test_split_window_vertical_maps_to_down(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%wL-1", "-v", "-P", "-F", "#{pane_id}"])
        assert split_params(fake)[0]["direction"] == "down"


def test_send_keys_literal_sends_verbatim_no_enter(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        code, _, _ = run(fake, monkeypatch, capsys,
                         ["send-keys", "-t", "%wL-1", "-l", "--", "cd /x"])
        assert code == 0
        assert fake.state.pane_text["wL-1"] == "cd /x"


def test_send_keys_enter_translated(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["send-keys", "-t", "%wL-1", "Enter"])
        assert fake.state.pane_text["wL-1"] == "\r"


def test_send_keys_injects_tmux_pane_into_launch(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys,
            ["send-keys", "-t", "%wL-1", "-l", "--", "cd /x && env A=1 claude --foo"])
        assert "env TMUX_PANE=%wL-1 A=1 claude --foo" in fake.state.pane_text["wL-1"]


def test_send_keys_does_not_inject_into_non_launch(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["send-keys", "-t", "%wL-1", "-l", "--", "just some text"])
        assert fake.state.pane_text["wL-1"] == "just some text"


def test_capture_pane_prints_contents(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["send-keys", "-t", "%wL-1", "-l", "--", "abc"])
        code, out, _ = run(fake, monkeypatch, capsys, ["capture-pane", "-t", "%wL-1", "-p"])
        assert code == 0 and out == "abc"


def test_display_message_renders_window_target(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        code, out, _ = run(fake, monkeypatch, capsys,
                            ["display-message", "-t", "%wL-1", "-p", "#{session_name}:#{window_index}"])
        assert code == 0 and out.strip() == "wL:1"


def test_list_panes_one_sigil_id_per_line(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%wL-1", "-h", "-P", "-F", "#{pane_id}"])
        code, out, _ = run(fake, monkeypatch, capsys, ["list-panes", "-t", "wL:1", "-F", "#{pane_id}"])
        assert code == 0
        assert out.splitlines() == ["%wL-1", "%wL-2"]


def test_kill_pane_closes(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%wL-1", "-h", "-P", "-F", "#{pane_id}"])
        run(fake, monkeypatch, capsys, ["kill-pane", "-t", "%wL-2"])
        assert fake.state.pane("wL-2") is None


def test_resize_pane_exits_zero(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        code, _, _ = run(fake, monkeypatch, capsys, ["resize-pane", "-t", "%wL-1", "-x", "30%"])
        assert code == 0


NOOP_INVOCATIONS = [
    ["select-layout", "-t", "wL:1", "main-vertical"],
    ["set-option", "-g", "status", "off"],
    ["set", "foo", "bar"],
    ["setw", "x", "y"],
    ["source-file", "/tmp/x"],
    ["refresh-client"],
    ["attach-session", "-t", "x"],
    ["detach-client"],
    ["show", "-gv", "focus-events"],  # observed live in §11.2
    ["show-options", "-g"],
]


@pytest.mark.parametrize("argv", NOOP_INVOCATIONS)
def test_noop_verbs_succeed_without_socket_calls(monkeypatch, capsys, argv):
    with FakeHerdr(leader_pane="wL-1") as fake:
        code, _, _ = run(fake, monkeypatch, capsys, argv)
        assert code == 0
        assert fake.state.requests == []


def test_unknown_verb_hard_fails(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        code, _, err = run(fake, monkeypatch, capsys, ["frobnicate", "-x"])
        assert code == 1
        assert "frobnicate" in err


def test_socket_error_surfaces_nonzero(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        fake.state.fail("pane.close", code="pane_not_found", message="gone")
        code, _, err = run(fake, monkeypatch, capsys, ["kill-pane", "-t", "%wL-9"])
        assert code == 1
        assert "pane_not_found" in err


def test_version_flag(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        code, out, _ = run(fake, monkeypatch, capsys, ["-V"])
        assert code == 0 and out.startswith("tmux ")
