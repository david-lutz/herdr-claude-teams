"""§3.2 / §8.9 — end-to-end teammate tmux sequence (ported from cmux's tmux_sequence).

Drives the verbs Claude's agent-teams emits through the shim against the fake
herdr socket and asserts the tmux-shaped outputs. Spec: tmux-translation
"The teammate-launch sequence completes end to end".
"""

from __future__ import annotations

from _fake_herdr import FakeHerdr
from herdr_teams import shim


def test_teammate_launch_sequence(monkeypatch, capsys):
    with FakeHerdr(leader_pane="wL-1") as fake:
        monkeypatch.setenv("HERDR_SOCKET_PATH", fake.path)

        def run(argv):
            code = shim.main(argv)
            return code, capsys.readouterr().out

        # 1. locate the current window
        code, out = run(["display-message", "-t", "%wL-1", "-p", "#{session_name}:#{window_index}"])
        assert code == 0 and out.strip() == "wL:1"
        window = out.strip()

        # 2. split an empty teammate pane, capture its id
        code, out = run(["split-window", "-t", "%wL-1", "-h", "-l", "70%", "-P", "-F", "#{pane_id}"])
        assert code == 0
        new_pane = out.strip()
        assert new_pane == "%wL-2"

        # 3. select-layout (no-op)
        code, _ = run(["select-layout", "-t", window, "main-vertical"])
        assert code == 0

        # 4. resize
        code, _ = run(["resize-pane", "-t", "%wL-1", "-x", "30%"])
        assert code == 0

        # 5. enumerate panes
        code, out = run(["list-panes", "-t", window, "-F", "#{pane_id}"])
        assert code == 0
        assert out.splitlines() == ["%wL-1", new_pane]

        # leader stays focused throughout
        assert fake.state.pane("wL-1")["focused"] is True
