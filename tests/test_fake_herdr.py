"""§1 — the fake herdr socket models terminal_id stability + renumber-on-close.

These assert the harness itself, since the teardown-leak regression (§2) can only
be reproduced once the fake mirrors herdr 0.6.10's positional renumbering.
"""

from __future__ import annotations

from _fake_herdr import FakeHerdrState


def _split(state, base="wL-1"):
    return state.handle("pane.split", {"target_pane_id": base})["pane"]


def test_panes_carry_a_stable_monotonic_terminal_id():
    state = FakeHerdrState(leader_pane="wL-1")
    assert state.pane("wL-1")["terminal_id"] == "term_1"
    a = _split(state)
    b = _split(state)
    assert (a["pane_id"], a["terminal_id"]) == ("wL-2", "term_2")
    assert (b["pane_id"], b["terminal_id"]) == ("wL-3", "term_3")


def test_terminal_id_is_returned_on_get_and_list():
    state = FakeHerdrState(leader_pane="wL-1")
    _split(state)
    got = state.handle("pane.get", {"pane_id": "wL-2"})["pane"]
    listed = {p["pane_id"]: p["terminal_id"] for p in state.handle("pane.list", {})["panes"]}
    assert got["terminal_id"] == "term_2"
    assert listed == {"wL-1": "term_1", "wL-2": "term_2"}


def test_close_renumbers_survivors_but_keeps_terminal_id():
    state = FakeHerdrState(leader_pane="wL-1")
    _split(state)  # wL-2 / term_2
    b = _split(state)  # wL-3 / term_3
    assert (b["pane_id"], b["terminal_id"]) == ("wL-3", "term_3")

    state.handle("pane.close", {"pane_id": "wL-2"})  # close the middle pane

    survivors = {p["terminal_id"]: p["pane_id"] for p in state.handle("pane.list", {})["panes"]}
    # term_3's positional index shifted down from wL-3 to wL-2; the stable id held.
    assert survivors == {"term_1": "wL-1", "term_3": "wL-2"}


def test_terminal_id_is_never_reused_after_close():
    state = FakeHerdrState(leader_pane="wL-1")
    _split(state)  # term_2
    state.handle("pane.close", {"pane_id": "wL-2"})
    c = _split(state)
    assert c["terminal_id"] == "term_3"  # not term_2 recycled
