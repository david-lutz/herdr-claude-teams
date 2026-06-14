"""§7 — format renderer and key map (spec: tmux-translation)."""

from __future__ import annotations

import pytest

from herdr_claude_teams import format as fmt
from herdr_claude_teams import keys


def test_window_target_format_renders():
    ctx = {"session_name": "herdr", "window_index": "0", "pane_id": "%w1-1"}
    assert fmt.render("#{session_name}:#{window_index}", ctx) == "herdr:0"


def test_pane_id_field_renders():
    assert fmt.render("#{pane_id}", {"pane_id": "%w1-2"}) == "%w1-2"


def test_unknown_field_renders_empty():
    assert fmt.render("a#{nope}b", {"pane_id": "%w1-1"}) == "ab"


def test_mixed_literal_and_fields():
    ctx = {"pane_id": "%w1-1", "window_index": "3"}
    assert fmt.render("win#{window_index}/#{pane_id}!", ctx) == "win3/%w1-1!"


SUPPORTED_KEYS = {
    "Enter": "\r",
    "C-m": "\r",
    "Tab": "\t",
    "C-i": "\t",
    "Space": " ",
    "BSpace": "\x7f",
    "Escape": "\x1b",
    "C-[": "\x1b",
    "C-c": "\x03",
    "C-d": "\x04",
    "C-z": "\x1a",
    "C-l": "\x0c",
}


@pytest.mark.parametrize("name,expected", list(SUPPORTED_KEYS.items()))
def test_named_keys_translate(name, expected):
    assert keys.translate_token(name) == expected


def test_key_map_is_total_over_supported_set():
    """No supported key token is ever delivered as its literal name."""
    for name in SUPPORTED_KEYS:
        assert keys.translate_token(name) != name


def test_ordinary_text_passes_through():
    assert keys.translate_token("hello") == "hello"
