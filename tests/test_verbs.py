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
        # tmux -l 70% sizes the NEW pane at 70%; herdr's pane.split ratio
        # sizes the SOURCE pane, so the translated ratio is inverted (0.3).
        assert p["direction"] == "right" and p["target_pane_id"] == "wL-1" and p["ratio"] == 0.3
        assert fake.state.pane("wL-1")["focused"] is True


def test_split_window_ratio_inversion_is_symmetric(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys,
            ["split-window", "-t", "%term_1", "-h", "-p", "30", "-P", "-F", "#{pane_id}"])
        assert split_params(fake)[0]["ratio"] == 0.7


def test_split_window_vertical_maps_to_down(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_1", "-v", "-P", "-F", "#{pane_id}"])
        assert split_params(fake)[0]["direction"] == "down"


def test_split_window_passes_cwd_through(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys,
            ["split-window", "-t", "%term_1", "-h", "-c", "/tmp/jcodetest"])
        assert split_params(fake)[0]["cwd"] == "/tmp/jcodetest"


def test_split_window_with_trailing_command_spawns_it_and_follows_focus(monkeypatch, capsys):
    # jcode's swarm hook shape: `split-window -h -t <p> -c <cwd> <bin> <args>`
    # — a command directly on split-window, no separate respawn-pane step.
    with FakeHerdr(leader_pane="wL-1") as fake:
        code, _, _ = run(fake, monkeypatch, capsys,
                          ["split-window", "-t", "%term_1", "-h", "-c", "/tmp/x", "jcode", "-C", "/tmp/x"])
        assert code == 0
        assert fake.state.pane_text["wL-2"] == "jcode -C /tmp/x\r"
        # real tmux default (no -d): focus follows the new pane when a
        # command was launched into it — distinct from the no-command
        # Claude Code shape, which keeps the leader focused (tests above).
        assert fake.state.pane("wL-2")["focused"] is True
        assert fake.state.pane("wL-1")["focused"] is False


def test_split_window_with_command_and_dash_d_keeps_leader_focused(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys,
            ["split-window", "-d", "-t", "%term_1", "-h", "jcode"])
        assert fake.state.pane("wL-1")["focused"] is True


def test_split_window_no_command_keeps_old_focus_behavior(monkeypatch, capsys):
    # No trailing command (Claude Code's own shape) -> unchanged from before
    # this file's jcode-support changes: leader stays focused regardless.
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_1", "-h"])
        assert fake.state.pane("wL-1")["focused"] is True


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


def test_respawn_pane_delivers_command_with_enter(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_1", "-h", "-P", "-F", "#{pane_id}"])
        code, _, _ = run(fake, monkeypatch, capsys,
                          ["respawn-pane", "-t", "%term_2", "cd /x && claude"])
        assert code == 0
        assert fake.state.pane_text["wL-2"] == "cd /x && claude\r"


def test_respawn_pane_injects_tmux_pane_into_launch(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_1", "-h", "-P", "-F", "#{pane_id}"])
        run(fake, monkeypatch, capsys,
            ["respawn-pane", "-t", "%term_2", "cd /x && env A=1 claude --foo"])
        assert "env TMUX_PANE=%term_2 A=1 claude --foo" in fake.state.pane_text["wL-2"]
        assert fake.state.pane_text["wL-2"].endswith("\r")


def test_respawn_pane_k_and_c_flags_do_not_corrupt_target(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_1", "-h", "-P", "-F", "#{pane_id}"])
        code, _, _ = run(fake, monkeypatch, capsys,
                          ["respawn-pane", "-k", "-c", "/tmp", "-t", "%term_2", "cd /x && claude"])
        assert code == 0
        # -k now sends a Ctrl-C interrupt before the command (see below) —
        # -c is still parsed-but-ignored and must not leak into pane_text.
        assert fake.state.pane_text["wL-2"] == "\x03cd /x && claude\r"


def test_respawn_pane_dash_k_sends_ctrl_c_before_command_as_separate_call(monkeypatch, capsys):
    # Observed live 2026-08-18 against Claude Code 2.1.234: agent-teams'
    # split-window now leaves a real `cat` placeholder process running (not
    # an idle shell), so respawn-pane -k must actually interrupt it before
    # the new command, or the command lands in cat's stdin and just gets
    # echoed back instead of executing. Emulated via a Ctrl-C keystroke
    # (herdr's socket API has no native "kill current process" primitive) —
    # sent as its OWN pane.send_text call, not concatenated into one string,
    # so a real terminal actually processes the interrupt before the text.
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_1", "-h", "-P", "-F", "#{pane_id}"])
        fake.state.requests.clear()
        code, _, _ = run(fake, monkeypatch, capsys,
                          ["respawn-pane", "-k", "-t", "%term_2", "cd /x && claude"])
        assert code == 0
        sends = [p for (m, p) in fake.state.requests if m == "pane.send_text"]
        assert len(sends) == 2
        assert sends[0] == {"pane_id": "wL-2", "text": "\x03"}
        assert sends[1] == {"pane_id": "wL-2", "text": "cd /x && claude\r"}


def test_respawn_pane_without_dash_k_sends_no_interrupt(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_1", "-h", "-P", "-F", "#{pane_id}"])
        fake.state.requests.clear()
        code, _, _ = run(fake, monkeypatch, capsys,
                          ["respawn-pane", "-t", "%term_2", "cd /x && claude"])
        assert code == 0
        sends = [p for (m, p) in fake.state.requests if m == "pane.send_text"]
        assert len(sends) == 1
        assert sends[0] == {"pane_id": "wL-2", "text": "cd /x && claude\r"}


def test_respawn_pane_no_command_is_noop(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_1", "-h", "-P", "-F", "#{pane_id}"])
        code, _, _ = run(fake, monkeypatch, capsys, ["respawn-pane", "-t", "%term_2"])
        assert code == 0
        assert "wL-2" not in fake.state.pane_text


def test_respawnp_alias_resolves(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_1", "-h", "-P", "-F", "#{pane_id}"])
        code, _, _ = run(fake, monkeypatch, capsys, ["respawnp", "-t", "%term_2", "claude"])
        assert code == 0
        assert fake.state.pane_text["wL-2"] == "claude\r"


def test_capture_pane_prints_contents(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["send-keys", "-t", "%term_1", "-l", "--", "abc"])
        code, out, _ = run(fake, monkeypatch, capsys, ["capture-pane", "-t", "%term_1", "-p"])
        assert code == 0 and out == "abc"


def test_display_message_renders_window_target(monkeypatch, capsys):
    """session_name renders the workspace's real herdr label ("fake" here),
    not the opaque workspace_id ("wL") — the bug this fix corrects."""
    with FakeHerdr(leader_pane="wL-1") as fake:
        code, out, _ = run(fake, monkeypatch, capsys,
                            ["display-message", "-t", "%term_1", "-p", "#{session_name}:#{window_index}"])
        assert code == 0 and out.strip() == "fake:1"


def test_display_message_defaults_to_tmux_pane_env_when_no_dash_t(monkeypatch, capsys):
    """man tmux: with no -t, display-message operates on the client's current
    pane — the shim's launcher exports $TMUX_PANE for exactly this."""
    with FakeHerdr(leader_pane="wL-1") as fake:
        monkeypatch.setenv("TMUX_PANE", "%term_1")
        code, out, _ = run(fake, monkeypatch, capsys,
                            ["display-message", "-p", "#{session_name}:#{window_index}"])
        assert code == 0 and out.strip() == "fake:1"


def test_display_message_no_dash_t_and_no_tmux_pane_renders_empty_context(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        monkeypatch.delenv("TMUX_PANE", raising=False)
        code, out, _ = run(fake, monkeypatch, capsys,
                            ["display-message", "-p", "#{session_name}"])
        assert code == 0 and out.strip() == ""


def test_list_panes_one_sigil_id_per_line(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_1", "-h", "-P", "-F", "#{pane_id}"])
        code, out, _ = run(fake, monkeypatch, capsys, ["list-panes", "-t", "wL:1", "-F", "#{pane_id}"])
        assert code == 0
        assert out.splitlines() == ["%term_1", "%term_2"]  # stable terminal ids


def test_select_pane_title_with_explicit_target_renames(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        code, _, _ = run(fake, monkeypatch, capsys, ["select-pane", "-t", "%term_1", "-T", "hello"])
        assert code == 0
        assert fake.state.pane("wL-1")["label"] == "hello"


def test_select_pane_title_no_target_renames_focused_pane(monkeypatch, capsys):
    # jcode's swarm hook shape: bare `select-pane -T <title>` right after a
    # split-window that launched a command — no -t at all, relies on real
    # tmux's "current pane" meaning the pane just created.
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_1", "-h", "jcode"])
        code, _, _ = run(fake, monkeypatch, capsys, ["select-pane", "-T", "swarm-agent-1"])
        assert code == 0
        assert fake.state.pane("wL-2")["label"] == "swarm-agent-1"
        assert fake.state.pane("wL-1").get("label") is None  # leader untouched


def test_select_pane_title_no_target_and_nothing_focused_is_noop(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        fake.state.pane("wL-1")["focused"] = False  # nothing focused at all
        code, _, _ = run(fake, monkeypatch, capsys, ["select-pane", "-T", "orphan"])
        assert code == 0
        assert fake.state.pane("wL-1").get("label") is None


def test_select_pane_dash_p_still_noop(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        code, _, _ = run(fake, monkeypatch, capsys, ["select-pane", "-t", "%term_1", "-P", "bg=red"])
        assert code == 0
        assert fake.state.pane("wL-1").get("label") is None


def test_list_panes_pane_title_field_reflects_rename(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["select-pane", "-t", "%term_1", "-T", "coordinator"])
        code, out, _ = run(fake, monkeypatch, capsys,
                            ["list-panes", "-a", "-F", "#{pane_id} #{pane_title}"])
        assert code == 0
        assert out.strip() == "%term_1 coordinator"


def test_list_panes_pane_title_empty_when_unset(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        code, out, _ = run(fake, monkeypatch, capsys, ["list-panes", "-F", "#{pane_title}"])
        assert code == 0
        assert out.strip() == ""


def test_kill_pane_closes(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_1", "-h", "-P", "-F", "#{pane_id}"])
        run(fake, monkeypatch, capsys, ["kill-pane", "-t", "%term_2"])
        assert fake.state.pane("wL-2") is None


def test_resize_pane_exits_zero(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        code, _, _ = run(fake, monkeypatch, capsys, ["resize-pane", "-t", "%term_1", "-x", "30%"])
        assert code == 0


def resize_params(fake):
    return [p for (m, p) in fake.state.requests if m == "pane.resize"]


def _right_split_layout(fake, *, ratio=0.3):
    # Matches the real herdr `pane.layout` shape captured live: leader (source,
    # left) at ratio's share, teammate (non-source, right) with the remainder.
    area = {"x": 0, "y": 0, "width": 171, "height": 49}
    leader_w = round(ratio * area["width"])
    return {
        "area": dict(area),
        "focused_pane_id": "wL-1",
        "panes": [
            {"pane_id": "wL-1", "focused": True,
             "rect": {"x": 0, "y": 0, "width": leader_w, "height": 49}},
            {"pane_id": "wL-2", "focused": False,
             "rect": {"x": leader_w, "y": 0, "width": 171 - leader_w, "height": 49}},
        ],
        "splits": [{"direction": "right", "id": "split_0_root", "ratio": ratio, "rect": dict(area)}],
        "tab_id": fake.state.tab, "workspace_id": fake.state.workspace, "zoomed": False,
    }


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


def test_resize_pane_absolute_x_source_pane_percentage(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        fake.state.layout = _right_split_layout(fake, ratio=0.3)
        run(fake, monkeypatch, capsys, ["resize-pane", "-t", "%term_1", "-x", "50%"])
        p = resize_params(fake)[0]
        assert p["pane_id"] == "wL-1" and p["direction"] == "right"
        assert p["amount"] == pytest.approx(0.2, abs=1e-3)


def test_resize_pane_absolute_x_non_source_pane_percentage(monkeypatch, capsys):
    # wL-2 is the non-source (right) side of the split — its share is
    # (1 - splits[].ratio), so this must NOT be treated as if -x's percentage
    # were already the source ratio (that would give amount=0.1, not 0.3).
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_1", "-h"])  # creates wL-2
        fake.state.layout = _right_split_layout(fake, ratio=0.3)
        run(fake, monkeypatch, capsys, ["resize-pane", "-t", "%term_2", "-x", "40%"])
        p = resize_params(fake)[0]
        assert p["pane_id"] == "wL-2" and p["direction"] == "right"
        assert p["amount"] == pytest.approx(0.3, abs=1e-3)


def test_resize_pane_absolute_y_percentage(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        area = {"x": 0, "y": 0, "width": 171, "height": 49}
        fake.state.layout = {
            "area": dict(area),
            "focused_pane_id": "wL-1",
            "panes": [
                {"pane_id": "wL-1", "focused": True,
                 "rect": {"x": 0, "y": 0, "width": 171, "height": 20}},
                {"pane_id": "wL-2", "focused": False,
                 "rect": {"x": 0, "y": 20, "width": 171, "height": 29}},
            ],
            "splits": [{"direction": "down", "id": "split_0_root", "ratio": 0.4, "rect": dict(area)}],
            "tab_id": fake.state.tab, "workspace_id": fake.state.workspace, "zoomed": False,
        }
        run(fake, monkeypatch, capsys, ["resize-pane", "-t", "%term_1", "-y", "70%"])
        p = resize_params(fake)[0]
        assert p["direction"] == "down"
        assert p["amount"] == pytest.approx(0.3, abs=1e-3)


def test_resize_pane_absolute_cells_no_percent_sign(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        fake.state.layout = _right_split_layout(fake, ratio=0.3)  # split rect == area, width 171
        run(fake, monkeypatch, capsys, ["resize-pane", "-t", "%term_1", "-x", "60"])
        p = resize_params(fake)[0]
        # 60 raw columns / 171 total = target share ~0.351, current ratio 0.3
        assert p["direction"] == "right"
        assert p["amount"] == pytest.approx(60 / 171 - 0.3, abs=1e-3)


def test_resize_pane_absolute_percentage_uses_window_area_not_immediate_split(monkeypatch, capsys):
    # Three-pane nested layout: root right-split (leader | stack), stack itself
    # right-split into mid/right panes — the nested split's rect (width 120) is
    # narrower than the window area (width 171). man tmux: -x's `%` is a
    # percentage of the *window*, not of whichever split the pane happens to
    # border, so this must resolve against `area`, not the nested split's rect.
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_1", "-h"])  # creates wL-2
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_2", "-h"])  # creates wL-3
        area = {"x": 0, "y": 0, "width": 171, "height": 49}
        fake.state.layout = {
            "area": dict(area),
            "focused_pane_id": "wL-1",
            "panes": [
                {"pane_id": "wL-1", "focused": True,
                 "rect": {"x": 0, "y": 0, "width": 51, "height": 49}},
                {"pane_id": "wL-2", "focused": False,
                 "rect": {"x": 51, "y": 0, "width": 60, "height": 49}},
                {"pane_id": "wL-3", "focused": False,
                 "rect": {"x": 111, "y": 0, "width": 60, "height": 49}},
            ],
            "splits": [
                {"direction": "right", "id": "split_0_root", "ratio": 0.3, "rect": dict(area)},
                {"direction": "right", "id": "split_1_stack", "ratio": 0.5,
                 "rect": {"x": 51, "y": 0, "width": 120, "height": 49}},
            ],
            "tab_id": fake.state.tab, "workspace_id": fake.state.workspace, "zoomed": False,
        }
        run(fake, monkeypatch, capsys, ["resize-pane", "-t", "%term_2", "-x", "20%"])
        p = resize_params(fake)[0]
        assert p["pane_id"] == "wL-2" and p["direction"] == "left"
        # area-based: 0.2*171/120 - 0.5 = -0.215. A split-rect-based bug would
        # instead give -0.3 (0.2 - 0.5) — the two must not coincide.
        assert p["amount"] == pytest.approx(0.215, abs=1e-3)


def test_resize_pane_absolute_no_enclosing_split_on_axis_is_noop(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        fake.state.layout = _right_split_layout(fake, ratio=0.3)  # only a "right" split exists
        code, _, _ = run(fake, monkeypatch, capsys, ["resize-pane", "-t", "%term_1", "-y", "50%"])
        assert code == 0
        assert resize_params(fake) == []


def test_resize_pane_absolute_delta_below_epsilon_is_noop(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        fake.state.layout = _right_split_layout(fake, ratio=0.3)
        run(fake, monkeypatch, capsys, ["resize-pane", "-t", "%term_1", "-x", "30%"])
        assert resize_params(fake) == []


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


def test_select_layout_main_vertical_survives_base36_pane_ids(monkeypatch, capsys):
    """A tab whose pane counter has passed decimal 9 uses base-36 continuation
    ids ("pA", "pB", ...) — confirmed live 2026-08-25 by driving a real herdr
    workspace's counter past 9 via repeated splits. The old decimal-only
    ``int(re.search(r"(\\d+)$", ...).group())`` sort key raised AttributeError
    on any id with no trailing decimal digit at all, silently killing the
    handler before any pane.move call — this is what broke the real agenta
    session's layout. Sort order (not just crash-freedom) must also stay
    correct once ids run 1..9, A, B, C.
    """
    with FakeHerdr(leader_pane="wL-1") as fake:
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_1", "-h"])
        run(fake, monkeypatch, capsys, ["split-window", "-t", "%term_1", "-h"])
        # Relabel the fake harness's decimal ids to the real base-36 shape a
        # long-lived tab would actually have at this point in its history.
        fake.state.panes[0]["pane_id"] = "wL-9"
        fake.state.panes[1]["pane_id"] = "wL-A"
        fake.state.panes[2]["pane_id"] = "wL-B"
        fake.state.layout = _scripted_layout(fake, ratio=0.3)
        fake.state.layout["focused_pane_id"] = "wL-9"
        code, _, _ = run(fake, monkeypatch, capsys, ["select-layout", "-t", "wL:1", "main-vertical"])
        assert code == 0
        moves = move_params(fake)
        assert len(moves) == 4
        eject1, eject2, reinsert1, reinsert2 = moves
        # main = wL-9 (lowest ordinal), stack = wL-A, wL-B in that order —
        # proves base-36 parsing, not just crash-freedom (a naive fallback
        # to 0 for every non-decimal id would produce reinsert order based
        # on list order alone, which happens to coincide here only for A
        # before B; the real assertion is that wL-9 is correctly first).
        assert eject1["pane_id"] == "wL-A"
        assert eject2["pane_id"] == "wL-B"
        assert reinsert1["destination"]["target_pane_id"] == "wL-9"
        assert reinsert2["destination"]["target_pane_id"] == "wL-A"


def test_positional_ordinal_orders_base36_after_decimal():
    from herdr_claude_teams.verbs import _positional_ordinal
    assert _positional_ordinal("wL:p9") < _positional_ordinal("wL:pA")
    assert _positional_ordinal("wL:pA") < _positional_ordinal("wL:pB")
    assert _positional_ordinal("wL:pB") < _positional_ordinal("wL:pC")
    assert _positional_ordinal("wL-9") == 9
    assert _positional_ordinal("wL-A") == 10
    assert _positional_ordinal("wL:p!!!") == 0  # no trailing alphanumeric run at all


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


def test_pane_context_index_from_real_herdr_colon_pane_id_format():
    # Real herdr positional pane_id is "w<ws>:p<n>" (e.g. "wN:p3"), not the
    # fake harness's hyphen-separated "wL-<n>" — a real trace caught the old
    # rsplit("-", 1) leaving "wN:p3" as pane_index verbatim instead of "3".
    pane = {"pane_id": "wN:p3", "terminal_id": "term_9", "tab_id": "wN:t1", "workspace_id": "wN"}
    ctx = verbs._pane_context(pane)
    assert ctx["pane_index"] == "3"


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


# --- §9 session-lifecycle verbs (has-session/kill-session/list-sessions) ---
#
# External callers (~/Claude/bin/agent-start.sh, stop, daily-maintenance.sh,
# tile) always pass the real session *name* (herdr's `label`, e.g. "agenta"),
# never the opaque `workspace_id` ("wQ") — a real herdr trace confirmed
# `has-session -t agenta` always returned "not found" even when the workspace
# genuinely existed, because the old code matched the target against
# `workspace_id` instead of `label`.

def test_has_session_matches_by_real_label_not_opaque_id(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        fake.state.add_workspace("wOTHER", "agenta")
        code, _, _ = run(fake, monkeypatch, capsys, ["has-session", "-t", "agenta"])
        assert code == 0  # found by label
        code, _, _ = run(fake, monkeypatch, capsys, ["has-session", "-t", "wOTHER"])
        assert code == 0  # also found by opaque id, for callers that already have it
        code, _, _ = run(fake, monkeypatch, capsys, ["has-session", "-t", "nonexistent"])
        assert code == 1


def test_has_session_current_workspace_by_own_label(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        code, _, _ = run(fake, monkeypatch, capsys, ["has-session", "-t", "fake"])
        assert code == 0  # FakeHerdrState's own workspace label is "fake"


def test_kill_session_closes_by_label(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        fake.state.add_workspace("wOTHER", "agenta")
        code, _, _ = run(fake, monkeypatch, capsys, ["kill-session", "-t", "agenta"])
        assert code == 0
        assert ("workspace.close", {"workspace_id": "wOTHER"}) in fake.state.requests
        # gone from a subsequent has-session check
        code, _, _ = run(fake, monkeypatch, capsys, ["has-session", "-t", "agenta"])
        assert code == 1


def test_kill_session_on_vanished_session_is_benign_success(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        code, _, err = run(fake, monkeypatch, capsys, ["kill-session", "-t", "nonexistent"])
        assert code == 0 and err == ""
        assert "workspace.close" not in fake.state.methods()


# 2026-09-03 — new-session unconditionally minted a fresh top-level workspace
# on every call, with no check for an existing workspace already holding that
# label (unlike has-session/kill-session, which already resolve by label via
# _find_workspace). Confirmed live in herdr-server.log 2026-08-31 06:43-06:50:
# Agent Teams retrying `new-session -s <name>` after a teammate pane died
# minted three separate duplicate-labeled workspaces in ~7 minutes, one per
# retry. Real tmux refuses a duplicate `new-session -s X` outright.

def test_new_session_creates_workspace_when_label_is_free(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        code, out, _ = run(fake, monkeypatch, capsys, ["new-session", "-s", "closefix", "-P"])
        assert code == 0
        assert out.strip()  # printed the new pane's tmux-shaped id
        assert ("workspace.create", {"focus": False, "label": "closefix"}) in fake.state.requests
        assert any(w["label"] == "closefix" for w in fake.state.extra_workspaces)


def test_new_session_duplicate_label_is_refused_not_duplicated(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        fake.state.add_workspace("wEXISTING", "closefix")
        code, out, err = run(fake, monkeypatch, capsys, ["new-session", "-s", "closefix"])
        assert code == 1
        assert "duplicate session: closefix" in err
        assert out == ""
        # no second workspace was minted — still exactly the one pre-seeded
        assert [w["workspace_id"] for w in fake.state.extra_workspaces] == ["wEXISTING"]
        assert "workspace.create" not in fake.state.methods()


def test_new_session_retry_loop_no_longer_multiplies_workspaces(monkeypatch, capsys):
    """Regression for the actual 2026-08-31 incident: three retries of the
    same `new-session -s <name>` (Agent Teams recreating a dead teammate)
    must land on one workspace, not three."""
    with FakeHerdr(leader_pane="wL-1") as fake:
        first, _, _ = run(fake, monkeypatch, capsys, ["new-session", "-s", "prcheck"])
        second, _, _ = run(fake, monkeypatch, capsys, ["new-session", "-s", "prcheck"])
        third, _, _ = run(fake, monkeypatch, capsys, ["new-session", "-s", "prcheck"])
        assert (first, second, third) == (0, 1, 1)
        assert len([w for w in fake.state.extra_workspaces if w["label"] == "prcheck"]) == 1


def test_list_sessions_one_real_label_per_line(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        fake.state.add_workspace("wA", "agenta")
        fake.state.add_workspace("wB", "agentb")
        code, out, _ = run(fake, monkeypatch, capsys, ["list-sessions", "-F", "#{session_name}"])
        assert code == 0
        assert set(out.splitlines()) == {"fake", "agenta", "agentb"}
