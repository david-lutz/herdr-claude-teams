"""herdr-claude-teams: run Claude Code agent-teams inside herdr.

Two pieces (see openspec/changes/herdr-teams/design.md):
  - launcher (`herdr-claude-teams`): fakes a tmux environment for the leader and execs claude.
  - shim (`python -m herdr_claude_teams.shim`): translates tmux verbs into herdr socket calls.

Runtime is standard-library only (design D2a); `uv` manages the dev environment.
"""

__version__ = "0.0.1"
