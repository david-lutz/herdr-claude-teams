"""§8 — verb handlers (spec: tmux-translation)."""

from __future__ import annotations

import pytest

from _fake_herdr import FakeHerdr
from herdr_claude_teams import shim, verbs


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
                            ["split-window", "-t", "%term_1", "-h", "-l", "70%", "-P", "-F", "#{pane_id}"])
        assert code == 0
        assert out.strip() == "%term_2"  # stable terminal id, not positional %wL-2
        p = split_params(fake)[0]
        assert p["direction"] == "right" and p["target_pane_id"] == "wL-1" and p["ratio"] == 0.7
        assert fake.state.pane("wL-1")["focused"] is True


def test_split_window_vertical_maps_to_down(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_1", "-v", "-P", "-F", "#{pane_id}"])
        assert split_params(fake)[0]["direction"] == "down"


def test_send_keys_literal_sends_verbatim_no_enter(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        code, _, _ = run(fake, monkeypatch, capsys,
                         ["send-keys", "-t", "%term_1", "-l", "--", "cd /x"])
        assert code == 0
        assert fake.state.pane_text["wL-1"] == "cd /x"


def test_send_keys_enter_translated(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["send-keys", "-t", "%term_1", "Enter"])
        assert fake.state.pane_text["wL-1"] == "\r"


def test_send_keys_injects_tmux_pane_into_launch(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys,
            ["send-keys", "-t", "%term_1", "-l", "--", "cd /x && env A=1 claude --foo"])
        assert "env TMUX_PANE=%term_1 A=1 claude --foo" in fake.state.pane_text["wL-1"]


def test_send_keys_does_not_inject_into_non_launch(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["send-keys", "-t", "%term_1", "-l", "--", "just some text"])
        assert fake.state.pane_text["wL-1"] == "just some text"


def test_capture_pane_prints_contents(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["send-keys", "-t", "%term_1", "-l", "--", "abc"])
        code, out, _ = run(fake, monkeypatch, capsys, ["capture-pane", "-t", "%term_1", "-p"])
        assert code == 0 and out == "abc"


def test_display_message_renders_window_target(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        code, out, _ = run(fake, monkeypatch, capsys,
                            ["display-message", "-t", "%term_1", "-p", "#{session_name}:#{window_index}"])
        assert code == 0 and out.strip() == "wL:1"


def test_list_panes_one_sigil_id_per_line(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_1", "-h", "-P", "-F", "#{pane_id}"])
        code, out, _ = run(fake, monkeypatch, capsys, ["list-panes", "-t", "wL:1", "-F", "#{pane_id}"])
        assert code == 0
        assert out.splitlines() == ["%term_1", "%term_2"]  # stable terminal ids


def test_kill_pane_closes(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_1", "-h", "-P", "-F", "#{pane_id}"])
        run(fake, monkeypatch, capsys, ["kill-pane", "-t", "%term_2"])
        assert fake.state.pane("wL-2") is None


def test_resize_pane_exits_zero(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        code, _, _ = run(fake, monkeypatch, capsys, ["resize-pane", "-t", "%term_1", "-x", "30%"])
        assert code == 0


def move_params(fake):
    return [p for (m, p) in fake.state.requests if m == "pane.move"]


def _scripted_layout(fake, *, ratio=0.3):
    area = {"x": 0, "y": 0, "width": 171, "height": 49}
    return {
        "area": dict(area),
        "focused_pane_id": "wL-1",
        "panes": [{"pane_id": p["pane_id"], "focused": p["focused"], "rect": dict(area)}
                  for p in fake.state.panes],
        "splits": [{"direction": "right", "id": "root", "ratio": ratio, "rect": dict(area)}],
        "tab_id": fake.state.tab, "workspace_id": fake.state.workspace, "zoomed": False,
    }


def test_select_layout_main_vertical_rebuilds_three_pane_stack(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_1", "-h"])  # wL-2
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_1", "-h"])  # wL-3
        fake.state.layout = _scripted_layout(fake, ratio=0.3)
        run(fake, monkeypatch, capsys, ["select-layout", "-t", "wL:1", "main-vertical"])
        moves = move_params(fake)
        assert len(moves) == 4  # eject wL-2, eject wL-3, reinsert wL-2, reinsert wL-3
        eject1, eject2, reinsert1, reinsert2 = moves
        assert eject1 == {"pane_id": "wL-2",
                           "destination": {"type": "new_tab", "workspace_id": "wL"}, "focus": False}
        assert eject2 == {"pane_id": "wL-3",
                           "destination": {"type": "new_tab", "workspace_id": "wL"}, "focus": False}
        assert reinsert1 == {"pane_id": "wL-2", "focus": False, "destination": {
            "type": "tab", "tab_id": "wL:1", "split": "right",
            "target_pane_id": "wL-1", "ratio": 0.3}}
        assert reinsert2 == {"pane_id": "wL-3", "focus": False, "destination": {
            "type": "tab", "tab_id": "wL:1", "split": "down",
            "target_pane_id": "wL-2", "ratio": 0.5}}


def test_select_layout_main_vertical_equal_division_five_panes(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        for _ in range(4):
            run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_1", "-h"])  # wL-2..wL-5
        fake.state.layout = _scripted_layout(fake, ratio=0.3)
        run(fake, monkeypatch, capsys, ["select-layout", "-t", "wL:1", "main-vertical"])
        moves = move_params(fake)
        assert len(moves) == 8  # 4 ejects + 4 reinsertions (first + 3 chained)
        reinsertions = moves[4:]
        assert reinsertions[0]["destination"]["ratio"] == 0.3  # preserved main_ratio
        assert [round(m["destination"]["ratio"], 4) for m in reinsertions[1:]] == [0.25, 0.3333, 0.5]
        assert [m["destination"]["target_pane_id"] for m in reinsertions] == \
            ["wL-1", "wL-2", "wL-3", "wL-4"]


@pytest.mark.parametrize("teammate_count", [0, 1])
def test_select_layout_main_vertical_noop_below_three_panes(monkeypatch, capsys, teammate_count):
    with FakeHerdr(leader_pane="wL-1") as fake:
        for _ in range(teammate_count):
            run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_1", "-h"])
        code, _, _ = run(fake, monkeypatch, capsys, ["select-layout", "-t", "wL:1", "main-vertical"])
        assert code == 0
        assert move_params(fake) == []


NOOP_INVOCATIONS = [
    ["select-layout", "-t", "wL:1", "tiled"],
    ["select-layout", "-t", "wL:1"],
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
        fake.state.fail("pane.read", code="herdr_busy", message="boom")
        code, _, err = run(fake, monkeypatch, capsys, ["capture-pane", "-t", "%term_1", "-p"])
        assert code == 1
        assert "herdr_busy" in err


def test_version_flag(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        code, out, _ = run(fake, monkeypatch, capsys, ["-V"])
        assert code == 0 and out.startswith("tmux ")


# --- §3 resolver (terminal_id -> current pane_id) --------------------

def test_resolve_target_hit_returns_current_pane_id(monkeypatch):
    with FakeHerdr(leader_pane="wL-1") as fake:
        monkeypatch.setenv("HERDR_SOCKET_PATH", fake.path)
        fake.state.handle("pane.split", {"target_pane_id": "wL-1"})  # wL-2 / term_2
        assert verbs.resolve_target("%term_2") == "wL-2"


def test_resolve_target_follows_renumbering(monkeypatch):
    with FakeHerdr(leader_pane="wL-1") as fake:
        monkeypatch.setenv("HERDR_SOCKET_PATH", fake.path)
        fake.state.handle("pane.split", {"target_pane_id": "wL-1"})  # term_2 -> wL-2
        fake.state.handle("pane.split", {"target_pane_id": "wL-1"})  # term_3 -> wL-3
        fake.state.handle("pane.close", {"pane_id": "wL-2"})  # renumber: term_3 -> wL-2
        assert verbs.resolve_target("%term_3") == "wL-2"


def test_resolve_target_miss_returns_none(monkeypatch):
    with FakeHerdr(leader_pane="wL-1") as fake:
        monkeypatch.setenv("HERDR_SOCKET_PATH", fake.path)
        assert verbs.resolve_target("%term_999") is None


# --- §4 vanished-pane handling (spec: tmux-translation) ---------------

def test_kill_pane_on_vanished_pane_is_benign_success(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        code, _, err = run(fake, monkeypatch, capsys, ["kill-pane", "-t", "%term_999"])
        assert code == 0
        assert err == ""
        assert "pane.close" not in fake.state.methods()  # no failing socket call


def test_capture_pane_on_vanished_pane_is_error(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        code, _, err = run(fake, monkeypatch, capsys, ["capture-pane", "-p", "-t", "%term_999"])
        assert code == 1
        assert err.strip() != ""


# --- §6 format-field guard (pane_id vs pane_index never cross) --------

def test_pane_context_maps_pane_id_to_terminal_and_index_to_positional():
    pane = {"pane_id": "wL-3", "terminal_id": "term_7", "tab_id": "wL:2", "workspace_id": "wL"}
    ctx = verbs._pane_context(pane)
    assert ctx["pane_id"] == "%term_7"  # stable terminal id
    assert ctx["pane_index"] == "3"  # positional index from pane_id
    assert ctx["window_id"] == "@wL:2"
    assert ctx["window_index"] == "2"
    assert ctx["session_id"] == "$wL"
    assert ctx["session_name"] == "wL"


def test_split_and_list_emit_terminal_ids_end_to_end(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        _, out, _ = run(fake, monkeypatch, capsys,
                        ["split-window", "-t", "%term_1", "-h", "-P", "-F", "#{pane_id}"])
        emitted = out.strip()
        teammate = fake.state.pane("wL-2")
        assert emitted == "%" + teammate["terminal_id"]  # terminal id...
        assert emitted != "%" + teammate["pane_id"]  # ...not the positional pane_id

        _, out, _ = run(fake, monkeypatch, capsys, ["list-panes", "-F", "#{pane_id}"])
        assert set(out.splitlines()) == {"%" + p["terminal_id"] for p in fake.state.panes}
