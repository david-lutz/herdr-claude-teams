"""§3.1 — hermetic fake herdr socket server for tests.

Speaks the verified herdr envelope (newline-delimited JSON-RPC, success
``{"id","result":{"type":...}}`` / error ``{"id","error":{"code","message"}}``)
and models just enough pane/tab/workspace state to drive the shim. Records every
request for assertions.
"""

from __future__ import annotations

import json
import shutil
import socketserver
import tempfile
import threading
from pathlib import Path


class FakeHerdrState:
    def __init__(self, leader_pane: str = "wLEAD-1"):
        ws = leader_pane.split("-")[0]
        self.lock = threading.Lock()
        self.requests: list[tuple[str, dict]] = []
        self.workspace = ws
        self.tab = f"{ws}:1"
        self._term_counter = 0
        self.panes: list[dict] = [
            {
                "pane_id": leader_pane,
                "terminal_id": self._next_term(),
                "tab_id": self.tab,
                "workspace_id": ws,
                "focused": True,
            }
        ]
        self.pane_text: dict[str, str] = {}
        self.aliases: dict[str, str] = {}  # e.g. HERDR_PANE_ID "p_5" -> "wLEAD-1"
        self._errors: dict[str, dict] = {}  # method -> error to return
        self.layout: dict | None = None  # test-scripted `pane.layout` response
        self.extra_workspaces: list[dict] = []  # test-added sibling sessions

    # --- test helpers -------------------------------------------------
    def fail(self, method: str, code: str = "boom", message: str = "failure") -> None:
        self._errors[method] = {"code": code, "message": message}

    def methods(self) -> list[str]:
        return [m for m, _ in self.requests]

    def pane(self, pane_id: str) -> dict | None:
        return next((p for p in self.panes if p["pane_id"] == pane_id), None)

    # --- dispatch -----------------------------------------------------
    def handle(self, method: str, params: dict):
        with self.lock:
            self.requests.append((method, params))
            if method in self._errors:
                raise _RpcError(**self._errors[method])
            fn = getattr(self, "_m_" + method.replace(".", "_"), None)
            if fn is None:
                raise _RpcError("invalid_request", f"unknown method {method}")
            return fn(params)

    def _next_term(self) -> str:
        """Monotonic, never-reused stable id (mirrors herdr's ``term_…``)."""
        self._term_counter += 1
        return f"term_{self._term_counter}"

    def _next_index(self, tab_id: str, ws: str) -> str:
        """Positional pane_id: the next 1-based index within the tab."""
        n = sum(1 for p in self.panes if p["tab_id"] == tab_id)
        return f"{ws}-{n + 1}"

    def _renumber_tab(self, tab_id: str) -> None:
        """Compact survivors' positional pane_ids to 1..k, mirroring herdr 0.6.10.

        terminal_ids are untouched; pane_text and aliases follow the renamed
        pane_ids so reads/closes against survivors keep working.
        """
        remap: dict[str, str] = {}
        index = 0
        for p in self.panes:
            if p["tab_id"] != tab_id:
                continue
            index += 1
            new_id = f"{p['workspace_id']}-{index}"
            if new_id != p["pane_id"]:
                remap[p["pane_id"]] = new_id
                p["pane_id"] = new_id
        for old, new in remap.items():
            if old in self.pane_text:
                self.pane_text[new] = self.pane_text.pop(old)
        for alias, target in list(self.aliases.items()):
            if target in remap:
                self.aliases[alias] = remap[target]

    def _require_pane(self, pid: str) -> dict:
        pid = self.aliases.get(pid, pid)
        p = self.pane(pid)
        if p is None:
            raise _RpcError("pane_not_found", f"pane {pid} not found")
        return p

    def _m_ping(self, params):
        return {"type": "pong", "version": "0.6.10", "protocol": 13}

    def _m_pane_get(self, params):
        return {"type": "pane_info", "pane": dict(self._require_pane(params["pane_id"]))}

    def _m_pane_list(self, params):
        return {"type": "pane_list", "panes": [dict(p) for p in self.panes]}

    def _m_pane_split(self, params):
        target = params.get("target_pane_id")
        base = self._require_pane(target) if target else next(p for p in self.panes if p["focused"])
        pane = {
            "pane_id": self._next_index(base["tab_id"], base["workspace_id"]),
            "terminal_id": self._next_term(),
            "tab_id": base["tab_id"],
            "workspace_id": base["workspace_id"],
            "focused": bool(params.get("focus", False)),
        }
        if pane["focused"]:
            for p in self.panes:
                p["focused"] = False
        self.panes.append(pane)
        return {"type": "pane_info", "pane": dict(pane)}

    def _m_pane_send_text(self, params):
        self._require_pane(params["pane_id"])
        self.pane_text.setdefault(params["pane_id"], "")
        self.pane_text[params["pane_id"]] += params.get("text", "")
        return {"type": "ok"}

    def _m_pane_rename(self, params):
        pane = self._require_pane(params["pane_id"])
        pane["label"] = params.get("label")
        return {"type": "pane_info", "pane": dict(pane)}

    def _m_pane_send_keys(self, params):
        self._require_pane(params["pane_id"])
        return {"type": "ok"}

    def _m_pane_read(self, params):
        p = self._require_pane(params["pane_id"])
        return {
            "type": "pane_read",
            "read": {
                "pane_id": p["pane_id"],
                "text": self.pane_text.get(p["pane_id"], ""),
                "source": params.get("source", "visible"),
                "truncated": False,
            },
        }

    def _m_pane_resize(self, params):
        return {"type": "pane_resize", "resize": {}}

    def _m_pane_layout(self, params):
        if self.layout is not None:
            return {"type": "pane_layout", "layout": self.layout}
        # Default: no splits registered — every pane fills the whole area, so
        # any absolute-resize lookup finds no enclosing split and no-ops.
        area = {"x": 0, "y": 0, "width": 200, "height": 50}
        return {
            "type": "pane_layout",
            "layout": {
                "area": dict(area),
                "focused_pane_id": params["pane_id"],
                "panes": [{"pane_id": p["pane_id"], "focused": p["focused"], "rect": dict(area)}
                          for p in self.panes],
                "splits": [],
                "tab_id": self.tab, "workspace_id": self.workspace, "zoomed": False,
            },
        }

    def _m_pane_move(self, params):
        self._require_pane(params["pane_id"])
        return {"type": "pane_move", "move_result": {"changed": True}}

    def _m_pane_close(self, params):
        pid = self.aliases.get(params["pane_id"], params["pane_id"])
        tab_id = self._require_pane(pid)["tab_id"]
        self.panes = [p for p in self.panes if p["pane_id"] != pid]
        self.pane_text.pop(pid, None)
        self._renumber_tab(tab_id)
        return {"type": "ok"}

    def _m_tab_focus(self, params):
        return {"type": "ok"}

    def _m_tab_list(self, params):
        return {"type": "tab_list", "tabs": [{"tab_id": self.tab, "workspace_id": self.workspace}]}

    def _m_workspace_focus(self, params):
        return {"type": "ok"}

    def _m_workspace_list(self, params):
        return {
            "type": "workspace_list",
            "workspaces": [{"workspace_id": self.workspace, "label": "fake", "focused": True},
                            *self.extra_workspaces],
        }

    def add_workspace(self, workspace_id: str, label: str) -> None:
        """Test helper: register a sibling session for has-session/kill-session/list-sessions."""
        self.extra_workspaces.append({"workspace_id": workspace_id, "label": label, "focused": False})

    def _m_workspace_create(self, params):
        ws = f"w{len(self.extra_workspaces) + 1}"
        pane = {
            "pane_id": f"{ws}-1",
            "terminal_id": self._next_term(),
            "tab_id": f"{ws}:1",
            "workspace_id": ws,
            "focused": bool(params.get("focus", False)),
        }
        self.panes.append(pane)
        self.extra_workspaces.append(
            {"workspace_id": ws, "label": params.get("label", ws), "focused": False}
        )
        return {"type": "workspace_created", "workspace_id": ws, "root_pane": {"pane_id": pane["pane_id"]}}

    def _m_workspace_close(self, params):
        self.extra_workspaces = [w for w in self.extra_workspaces
                                  if w["workspace_id"] != params["workspace_id"]]
        return {"type": "ok"}


class _RpcError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class _Handler(socketserver.StreamRequestHandler):
    def handle(self):
        while True:
            line = self.rfile.readline()
            if not line:
                return
            req = json.loads(line.decode("utf-8"))
            rid = req.get("id")
            try:
                result = self.server.state.handle(req["method"], req.get("params", {}))
                resp = {"id": rid, "result": result}
            except _RpcError as e:
                resp = {"id": rid, "error": {"code": e.code, "message": e.message}}
            self.wfile.write((json.dumps(resp) + "\n").encode("utf-8"))
            self.wfile.flush()


class _Server(socketserver.ThreadingUnixStreamServer):
    allow_reuse_address = True

    def __init__(self, path: str, state: FakeHerdrState):
        self.state = state
        super().__init__(path, _Handler)


class FakeHerdr:
    """Context manager exposing ``.path`` (socket) and ``.state``."""

    def __init__(self, tmp_path: Path | None = None, leader_pane: str = "wLEAD-1"):
        # Short socket dir: macOS caps AF_UNIX paths at ~104 chars, and pytest's
        # tmp_path is too deep. tmp_path is accepted for call-site compatibility.
        self._dir = tempfile.mkdtemp(prefix="fh", dir="/tmp")
        self.path = str(Path(self._dir) / "h.sock")
        self.state = FakeHerdrState(leader_pane)
        self._server: _Server | None = None
        self._thread: threading.Thread | None = None

    def __enter__(self) -> "FakeHerdr":
        self._server = _Server(self.path, self.state)
        self._thread = threading.Thread(
            target=lambda: self._server.serve_forever(poll_interval=0.01), daemon=True
        )
        self._thread.start()
        return self

    def __exit__(self, *exc):
        assert self._server is not None
        self._server.shutdown()
        self._server.server_close()
        if self._thread:
            self._thread.join(timeout=2)
        shutil.rmtree(self._dir, ignore_errors=True)
