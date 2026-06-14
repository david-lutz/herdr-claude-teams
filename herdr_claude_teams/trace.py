"""HERDR_CLAUDE_TEAMS_DEBUG-gated structured trace.

When ``HERDR_CLAUDE_TEAMS_DEBUG`` is set (to a file path, or ``1`` for a default file in
the temp dir), each call appends a JSON line. Unset -> a single env check, no I/O.
Spec/design: design D10. Implemented in task 10.1.
"""

from __future__ import annotations

import json
import os
import tempfile
import time


def target() -> str | None:
    value = os.environ.get("HERDR_CLAUDE_TEAMS_DEBUG")
    if not value:
        return None
    if value == "1":
        return os.path.join(tempfile.gettempdir(), "herdr-claude-teams-trace.log")
    return value


def log(event: str, **fields) -> None:
    path = target()
    if not path:
        return
    record = {"t": round(time.time(), 3), "event": event, **fields}
    try:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, default=str) + "\n")
    except OSError:
        pass
