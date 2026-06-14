#!/usr/bin/env python3
"""Summarize a HERDR_CLAUDE_TEAMS_DEBUG trace to close spikes 1.3 and 1.4.

Usage:
    python3 scripts/analyze_trace.py [tracefile]   # default: /tmp/herdr-claude-teams-trace.log

Reads the JSON trace the shim writes (one object per line) and reports the tmux
verb sequence, the exact `capture-pane` invocations (spike 1.4), and the
`send-keys` teammate-launch lines with whether Claude's own `env` prefix
included `TMUX_PANE` (spike 1.3 — expected: it does not).
"""

from __future__ import annotations

import json
import sys
from collections import Counter

path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/herdr-claude-teams-trace.log"

try:
    events = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
except FileNotFoundError:
    sys.exit(f"no trace file at {path} — run herdr-claude-teams with HERDR_CLAUDE_TEAMS_DEBUG={path}")

argvs = [e["argv"] for e in events if e.get("event") == "argv" and e.get("argv")]

_GLOBAL_VALUE_FLAGS = {"-L", "-S", "-f", "-T"}


def verb(a: list[str]) -> str:
    """First non-global-option token (mirrors the shim's global-opt stripping)."""
    i = 0
    while i < len(a):
        tok = a[i]
        if tok == "-V":
            return "-V"
        if tok.startswith("-") and tok != "-":
            i += 2 if tok in _GLOBAL_VALUE_FLAGS else 1
            continue
        return tok
    return ""


print(f"# {len(argvs)} tmux invocations from {path}\n")

print("## verb sequence (counts)")
for name, count in Counter(verb(a) for a in argvs).most_common():
    print(f"  {count:3}  {name}")

print("\n## capture-pane invocations  (spike 1.4: which flags?)")
caps = [a for a in argvs if verb(a) == "capture-pane"]
for a in caps or [["<none captured>"]]:
    print("  ", a)

print("\n## send-keys teammate launches  (spike 1.3: TMUX_PANE in Claude's env prefix?)")
launches = [a for a in argvs if verb(a) == "send-keys" and any("env " in tok for tok in a)]
for a in launches or [["<none captured>"]]:
    joined = " ".join(a)
    verdict = "HAS TMUX_PANE" if "TMUX_PANE=" in joined else "NO TMUX_PANE (as expected)"
    print(f"  [{verdict}]\n   {a}")

print("\n## full argv log")
for a in argvs:
    print("  ", a)
