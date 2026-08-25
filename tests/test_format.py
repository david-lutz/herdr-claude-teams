"""format.py — tmux #{...} / short-alias rendering and fields_referenced().

Spec: tmux-translation "display-message renders tmux format fields".
"""

from __future__ import annotations

from herdr_claude_teams import format as fmt

CONTEXT = {
    "pane_id": "%term_1",
    "window_flags": "*",
    "host": "myhost.local",
    "host_short": "myhost",
    "window_index": "2",
    "pane_index": "3",
    "session_name": "fake",
    "pane_title": "bash",
    "window_name": "editor",
}


def test_long_form_field_renders():
    assert fmt.render("#{session_name}", CONTEXT) == "fake"


def test_unknown_long_form_field_renders_empty():
    assert fmt.render("#{nonexistent}", CONTEXT) == ""


def test_all_short_aliases_render_same_as_long_form():
    # man tmux FORMATS table: #D #F #H #h #I #P #S #T #W
    cases = {
        "#D": "pane_id",
        "#F": "window_flags",
        "#H": "host",
        "#h": "host_short",
        "#I": "window_index",
        "#P": "pane_index",
        "#S": "session_name",
        "#T": "pane_title",
        "#W": "window_name",
    }
    for alias, field in cases.items():
        assert fmt.render(alias, CONTEXT) == CONTEXT[field]


def test_short_alias_mixed_with_long_form_and_literal_text():
    assert fmt.render("#S:#{window_index} (#T)", CONTEXT) == "fake:2 (bash)"


def test_unrecognized_hash_sequence_left_unmatched_chars_pass_through():
    # '#Z' isn't a documented alias and isn't '#{...}' — regex doesn't match it,
    # so it's untouched (matches tmux's literal-passthrough-of-unknown behavior
    # closely enough for our evidenced-fields-only scope).
    assert fmt.render("#Z", CONTEXT) == "#Z"


def test_fields_referenced_long_form():
    assert fmt.fields_referenced("#{pane_id}:#{session_name}") == {"pane_id", "session_name"}


def test_fields_referenced_short_alias_form():
    assert fmt.fields_referenced("#S:#I") == {"session_name", "window_index"}


def test_fields_referenced_mixed_form():
    assert fmt.fields_referenced("#{pane_id} #S") == {"pane_id", "session_name"}


def test_fields_referenced_empty_for_no_fields():
    assert fmt.fields_referenced("just literal text") == set()
