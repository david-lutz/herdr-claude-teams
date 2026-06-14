"""§5 — id sigil translation (spec: tmux-translation)."""

from __future__ import annotations

import pytest

from herdr_claude_teams import ids


def test_pane_id_emitted_with_sigil():
    assert ids.to_tmux_pane("w65405755275111-2") == "%w65405755275111-2"


def test_sigil_target_stripped_back_to_herdr_id():
    assert ids.from_tmux_target("%w65405755275111-2") == "w65405755275111-2"


def test_round_trip_is_stable_without_state():
    for hid in ("w0-1", "wABCDEF-12", "w1-2"):
        assert ids.from_tmux_target(ids.to_tmux_pane(hid)) == hid


def test_window_and_session_sigils():
    assert ids.to_tmux_window("w1:1") == "@w1:1"
    assert ids.to_tmux_session("w1") == "$w1"
    assert ids.from_tmux_target("@w1:1") == "w1:1"
    assert ids.from_tmux_target("$w1") == "w1"


def test_emit_is_idempotent():
    assert ids.to_tmux_pane("%w1-1") == "%w1-1"


@pytest.mark.parametrize("target", ["current", "left", "w1:1"])
def test_unsigiled_targets_pass_through(target):
    assert ids.from_tmux_target(target) == target
