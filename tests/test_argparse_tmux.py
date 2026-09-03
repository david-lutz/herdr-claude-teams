"""§4 — per-verb tmux argument parsing (spec: tmux-translation)."""

from __future__ import annotations

import pytest

from herdr_claude_teams.argparse_tmux import canonical_verb, parse


def test_l_is_a_size_for_split_window():
    p = parse("split-window", ["-t", "%0", "-h", "-l", "70%", "-P", "-F", "#{pane_id}"])
    assert p.value("-l") == "70%"
    assert p.value("-t") == "%0"
    assert p.value("-F") == "#{pane_id}"
    assert p.has("-h") and p.has("-P")
    assert "70%" not in p.positional


def test_l_is_literal_switch_for_send_keys():
    p = parse("send-keys", ["-t", "%1", "-l", "--", "cd /x && claude"])
    assert p.has("-l")
    assert p.value("-t") == "%1"
    assert p.positional == ["cd /x && claude"]


def test_double_dash_ends_flag_parsing():
    p = parse("send-keys", ["-t", "%1", "--", "-l", "-not-a-flag"])
    assert p.positional == ["-l", "-not-a-flag"]
    assert not p.has("-l")


def test_first_positional_ends_flag_parsing_non_permuting():
    # Real tmux/getopt non-permuting behavior: once the shell-command starts,
    # its OWN flags (e.g. jcode's `-C`, unrelated to split-window's flags)
    # must not be swallowed as further tmux flags. Before this fix, `-C` here
    # was silently dropped as an unrecognized boolean, corrupting the command.
    p = parse("split-window", ["-t", "%0", "-h", "-c", "/tmp/x", "jcode", "-C", "/tmp/x", "-p", "openai"])
    assert p.value("-t") == "%0" and p.value("-c") == "/tmp/x" and p.has("-h")
    assert p.positional == ["jcode", "-C", "/tmp/x", "-p", "openai"]


def test_clustered_single_char_flags_expand():
    p = parse("split-window", ["-vP"])
    assert p.has("-v") and p.has("-P")


def test_clustered_value_flag_takes_rest_as_value():
    # -l attached to its value inside a cluster
    p = parse("split-window", ["-hl70%"])
    assert p.has("-h")
    assert p.value("-l") == "70%"


def test_alias_resolves_to_canonical_flag_table():
    # `splitw` is split-window, so -l is a value flag, not boolean
    p = parse("splitw", ["-l", "50%"])
    assert p.value("-l") == "50%"


@pytest.mark.parametrize(
    "alias,canonical",
    [
        ("splitw", "split-window"),
        ("send", "send-keys"),
        ("capturep", "capture-pane"),
        ("displayp", "display-message"),
        ("lsp", "list-panes"),
        ("lsw", "list-windows"),
        ("killp", "kill-pane"),
        ("resizep", "resize-pane"),
        ("neww", "new-window"),
        ("new", "new-session"),
        ("has", "has-session"),
        ("split-window", "split-window"),
    ],
)
def test_alias_table(alias, canonical):
    assert canonical_verb(alias) == canonical


def test_l_classifier_over_the_verb_set():
    """`-l` must classify correctly across verbs, not just one example."""
    # value-flag verbs: -l consumes the next token
    for verb in ("split-window", "splitw"):
        p = parse(verb, ["-l", "10"])
        assert p.value("-l") == "10", verb
        assert p.positional == [], verb
    # boolean verbs: -l is a switch, the token stays positional
    for verb in ("send-keys", "select-pane", "select-window"):
        p = parse(verb, ["-l", "10"])
        assert p.has("-l"), verb
        assert p.positional == ["10"], verb
