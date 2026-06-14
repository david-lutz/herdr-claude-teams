"""Newline-delimited JSON-RPC client for the herdr Unix socket.

One connect per call, no shared state (design D4). Resolves the socket from the
``socket_path`` argument or ``HERDR_SOCKET_PATH``. Request
``{"id","method","params"}`` -> success ``result`` payload, or raises
``HerdrError`` on an ``{"error":...}`` reply.
"""

from __future__ import annotations

import itertools
import json
import os
import socket

from . import trace

_ids = itertools.count(1)


class HerdrError(Exception):
    """A herdr socket call returned an ``{"error": ...}`` reply."""

    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


def resolve_socket_path(socket_path: str | None = None) -> str:
    path = socket_path or os.environ.get("HERDR_SOCKET_PATH")
    if not path:
        raise RuntimeError("HERDR_SOCKET_PATH is not set and no socket_path given")
    return path


def call(
    method: str,
    params: dict | None = None,
    *,
    socket_path: str | None = None,
    timeout: float = 5.0,
) -> dict:
    path = resolve_socket_path(socket_path)
    request = {"id": f"herdr-claude-teams:{next(_ids)}", "method": method, "params": params or {}}
    trace.log("rpc", method=method, params=params or {})

    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect(path)
        sock.sendall((json.dumps(request) + "\n").encode("utf-8"))
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = sock.recv(65536)
            if not chunk:
                break
            buf += chunk
    finally:
        sock.close()

    response = json.loads(buf.decode("utf-8"), strict=False)
    error = response.get("error")
    if error:
        trace.log("rpc_error", method=method, code=error.get("code"))
        raise HerdrError(error.get("code", "error"), error.get("message", ""))
    result = response.get("result", {})
    trace.log("rpc_result", method=method, type=result.get("type") if isinstance(result, dict) else None)
    return result
