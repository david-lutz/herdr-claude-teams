"""Newline-delimited JSON-RPC client for the herdr Unix socket.

One connect per call, no shared state (design D4). Connects to HERDR_SOCKET_PATH.
Request: {"id","method","params"} -> response {"result"} / {"error"}.
Implemented in tasks 6.1-6.2. Spec: tmux-translation socket calls.
"""

from __future__ import annotations


class HerdrError(Exception):
    """A herdr socket call returned an {"error": ...} reply."""


def call(method: str, params: dict | None = None, *, socket_path: str | None = None):  # pragma: no cover - stub
    raise NotImplementedError("socket_client.call — task 6.2")
