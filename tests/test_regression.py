"""§3.2 / §8.9 — end-to-end teammate tmux sequence (ported from cmux's tmux_sequence).

Drives the verbs Claude's agent-teams emits through the shim against the fake
herdr socket and asserts the tmux-shaped outputs. Spec: tmux-translation
"The teammate-launch sequence completes end to end".
"""

from __future__ import annotations

from _fake_herdr import FakeHerdr
from herdr_claude_teams import shim


def test_teammate_launch_sequence(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        monkeypatch.setenv("HERDR_SOCKET_PATH", fake.path)

        def run(argv):
            code = shim.main(argv)
            return code, capsys.readouterr().out

        # 1. locate the current window — session_name/window_index render the
        # real herdr labels (display-only; not an addressable -t target here,
        # unlike real tmux where session:window names double as targets).
        code, out = run(["display-message", "-t", "%term_1", "-p", "#{session_name}:#{window_index}"])
        assert code == 0 and out.strip() == "fake:1"

        # capture the opaque window id used to target subsequent calls
        code, out = run(["display-message", "-t", "%term_1", "-p", "#{window_id}"])
        assert code == 0
        window = out.strip()

        # 2. split an empty teammate pane, capture its id
        code, out = run(["split-window", "-t", "%term_1", "-h", "-l", "70%", "-P", "-F", "#{pane_id}"])
        assert code == 0
        new_pane = out.strip()
        assert new_pane == "%term_2"

        # 3. select-layout (no-op)
        code, _ = run(["select-layout", "-t", window, "main-vertical"])
        assert code == 0

        # 4. resize
        code, _ = run(["resize-pane", "-t", "%term_1", "-x", "30%"])
        assert code == 0

        # 5. enumerate panes
        code, out = run(["list-panes", "-t", window, "-F", "#{pane_id}"])
        assert code == 0
        assert out.splitlines() == ["%term_1", new_pane]

        # leader stays focused throughout
        assert fake.state.pane("wL-1")["focused"] is True


def test_sequential_teammate_teardown_closes_every_pane(monkeypatch, capsys):
    """Spec: tmux-translation "Sequential teammate teardown closes every pane".

    Reproduces the orphan-leak: closing the first teammate renumbers the second's
    positional pane_id, so a cached id strands at the second close. With stable
    terminal-id translation, both closes must succeed and only the leader remains.
    """
    with FakeHerdr(leader_pane="wL-1") as fake:
        monkeypatch.setenv("HERDR_SOCKET_PATH", fake.path)

        def run(argv):
            code = shim.main(argv)
            return code, capsys.readouterr().out

        # Discover the leader id the shim hands Claude, then spawn two teammates.
        _, out = run(["list-panes", "-F", "#{pane_id}"])
        leader = out.strip()
        _, a = run(["split-window", "-t", leader, "-h", "-P", "-F", "#{pane_id}"])
        _, b = run(["split-window", "-t", leader, "-h", "-P", "-F", "#{pane_id}"])
        teammate_a, teammate_b = a.strip(), b.strip()
        assert teammate_a != teammate_b

        # Claude tears down sequentially using the ids the shim previously emitted.
        code_a, _ = run(["kill-pane", "-t", teammate_a])
        code_b, _ = run(["kill-pane", "-t", teammate_b])

        assert code_a == 0
        assert code_b == 0  # must not strand on renumbering
        assert [p["pane_id"] for p in fake.state.panes] == ["wL-1"]  # only leader remains
