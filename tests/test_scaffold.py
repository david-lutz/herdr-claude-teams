"""Scaffold smoke tests (§2): the package imports and the shim dir materializes.

Behavioral tests for parsing/ids/verbs/launcher arrive in §4+.
"""

from __future__ import annotations

import importlib
import os
import sys

import pytest

MODULES = [
    "herdr_claude_teams",
    "herdr_claude_teams.argparse_tmux",
    "herdr_claude_teams.ids",
    "herdr_claude_teams.socket_client",
    "herdr_claude_teams.format",
    "herdr_claude_teams.keys",
    "herdr_claude_teams.verbs",
    "herdr_claude_teams.shim",
    "herdr_claude_teams.launcher",
]


@pytest.mark.parametrize("name", MODULES)
def test_module_imports(name):
    assert importlib.import_module(name) is not None


def test_materialize_shim_dir_writes_executable_tmux(tmp_path):
    from herdr_claude_teams.launcher import materialize_shim_dir

    shim = materialize_shim_dir(tmp_path / "shimbin", python="/usr/bin/python3")

    assert shim.name == "tmux"
    assert os.access(shim, os.X_OK), "generated tmux shim must be executable"
    body = shim.read_text(encoding="utf-8")
    assert body.startswith("#!/bin/sh")
    assert 'exec "/usr/bin/python3" -m herdr_claude_teams.shim "$@"' in body


def test_materialize_shim_dir_defaults_to_current_interpreter(tmp_path):
    from herdr_claude_teams.launcher import materialize_shim_dir

    shim = materialize_shim_dir(tmp_path / "shimbin")

    assert sys.executable in shim.read_text(encoding="utf-8")
