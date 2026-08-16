"""tmux verb -> herdr socket-call dispatch.

Each handler translates one tmux verb into herdr socket calls (via
``socket_client``), printing tmux-shaped stdout where the verb produces output.
Unknown verbs raise ``UnsupportedVerb``; cosmetic/option verbs are no-ops.
Spec: tmux-translation.
"""

from __future__ import annotations

import os
import re
import sys

from . import format as fmt
from . import ids, keys, trace
from .argparse_tmux import canonical_verb, parse
from .socket_client import HerdrError, call

# Verbs accepted as no-ops (exit 0, no state-changing socket call).
NOOP_VERBS: frozenset[str] = frozenset(
    {
        "select-layout",
        "set-option",
        "set",
        "set-window-option",
        "setw",
        "show-options",
        "show",
        "show-window-options",
        "showw",
        "source-file",
        "refresh-client",
        "attach-session",
        "detach-client",
    }
)


class UnsupportedVerb(Exception):
    pass


# --- helpers ---------------------------------------------------------

def resolve_target(target: str, *, socket_path: str | None = None) -> str | None:
    """Map a ``%<terminal_id>`` pane target to the pane's current herdr ``pane_id``.

    Reads live state via ``pane.list`` immediately before use (design D2), so
    herdr renumbering between spawn and teardown cannot strand a cached id.
    Returns ``None`` when no live pane carries that ``terminal_id`` (design D3:
    the caller decides whether a miss is benign). Lives here, not in ``ids``, to
    keep the sigil helpers free of socket I/O (design D5).

    Future simplification: a herdr RPC that accepts the stable handle directly
    (``pane.get``/``close``/``read`` keyed by ``terminal_id``) would drop this
    extra ``pane.list`` round-trip entirely (design D2 alternative).
    """
    term_id = ids.from_tmux_target(target)
    for pane in call("pane.list", {}, socket_path=socket_path)["panes"]:
        if pane.get("terminal_id") == term_id:
            return pane["pane_id"]
    return None


def _require_target(target: str) -> str:
    """Resolve a pane target or raise ``pane_not_found`` (non-destructive verbs).

    Per design D3, a vanished target is a genuine error for read/send/resize/
    select — only ``kill-pane`` treats a miss as benign.
    """
    pane_id = resolve_target(target)
    if pane_id is None:
        raise HerdrError("pane_not_found", f"pane {target} not found")
    return pane_id


def _trailing_index(herdr_id: str) -> str:
    """Positional index from a herdr id — "wN:p3" -> "3", "wM:t1" -> "1".

    Extracts the trailing digit run rather than assuming a fixed separator:
    real herdr ids are "w<ws>:p<n>"/"w<ws>:t<n>", not the hyphen-separated
    "wL-<n>" the older code (and the fake test harness) assumed.
    """
    match = re.search(r"(\d+)$", herdr_id)
    return match.group() if match else herdr_id


def _workspace_labels() -> dict[str, str]:
    """workspace_id -> its real herdr ``label`` (tmux session_name)."""
    return {w["workspace_id"]: w.get("label", w["workspace_id"])
            for w in call("workspace.list", {})["workspaces"]}


def _tab_labels() -> dict[str, str]:
    """tab_id -> its real herdr ``label`` (tmux window_name)."""
    return {t["tab_id"]: t.get("label", "") for t in call("tab.list", {})["tabs"]}


def _labels_for(fmt_str: str) -> tuple[dict[str, str], dict[str, str]]:
    """Fetch workspace/tab label maps only if ``fmt_str`` actually needs them.

    session_name/window_name are the workspace's/tab's real human label
    (e.g. "agenta"), not the opaque herdr workspace_id/tab_id ("wQ") — a
    caller like `tmux display-message -p '#S'` expects the former. Resolving
    either costs an extra RPC round trip (workspace.list/tab.list), so this
    is skipped entirely for the common case (e.g. `-F '#{pane_id}'`, the real
    Claude Code split-window sequence) that never references them.
    """
    referenced = fmt.fields_referenced(fmt_str)
    workspace_labels = _workspace_labels() if "session_name" in referenced else {}
    tab_labels = _tab_labels() if "window_name" in referenced else {}
    return workspace_labels, tab_labels


def _pane_context(
    pane: dict,
    *,
    workspace_labels: dict[str, str] | None = None,
    tab_labels: dict[str, str] | None = None,
) -> dict[str, str]:
    pane_id = pane["pane_id"]
    tab_id = pane.get("tab_id", "")
    ws = pane.get("workspace_id", "")
    workspace_labels = workspace_labels or {}
    tab_labels = tab_labels or {}
    return {
        "pane_id": ids.to_tmux_pane(pane["terminal_id"]),
        "pane_index": _trailing_index(pane_id),
        "window_id": ids.to_tmux_window(tab_id),
        "window_index": _trailing_index(tab_id) if tab_id else "0",
        "window_name": tab_labels.get(tab_id, ws),
        "session_name": workspace_labels.get(ws, ws),
        "session_id": ids.to_tmux_session(ws),
    }


def _ratio(parsed) -> float | None:
    raw = parsed.value("-l") or parsed.value("-p")
    if not raw:
        return None
    raw = raw.strip().rstrip("%")
    try:
        v = float(raw)
    except ValueError:
        return None
    return v / 100.0 if v > 1 else v


def _print(text: str, *, newline: bool = True) -> None:
    sys.stdout.write(text + ("\n" if newline else ""))


def _inject_tmux_pane(text: str, pane_sigil: str) -> str:
    """8.2a: splice TMUX_PANE into a teammate-launch `cd … && env …` payload."""
    marker = " && env "
    if text.startswith("cd ") and marker in text:
        head, sep, rest = text.partition(marker)
        return f"{head}{sep}TMUX_PANE={pane_sigil} {rest}"
    return text


# --- handlers --------------------------------------------------------

def _split_window(parsed) -> int:
    direction = "right" if parsed.has("-h") else "down"
    params: dict = {"direction": direction, "focus": False}  # keep leader focused
    target = parsed.value("-t")
    if target:
        params["target_pane_id"] = _require_target(target)
    ratio = _ratio(parsed)
    if ratio is not None:
        params["ratio"] = ratio
    result = call("pane.split", params)
    pane = result["pane"]
    if parsed.has("-P"):
        fmt_str = parsed.value("-F") or "#{pane_id}"
        workspace_labels, tab_labels = _labels_for(fmt_str)
        ctx = _pane_context(pane, workspace_labels=workspace_labels, tab_labels=tab_labels)
        _print(fmt.render(fmt_str, ctx))
    return 0


def _send_keys(parsed) -> int:
    target = parsed.value("-t") or ""
    pane_id = _require_target(target)
    if parsed.has("-l"):
        text = "".join(parsed.positional)
        # Inject the stable Claude-facing id, not the resolved positional pane_id.
        text = _inject_tmux_pane(text, ids.to_tmux_pane(ids.from_tmux_target(target)))
    else:
        text = "".join(keys.translate_token(tok) for tok in parsed.positional)
    call("pane.send_text", {"pane_id": pane_id, "text": text})
    return 0


def _capture_pane(parsed) -> int:
    pane_id = _require_target(parsed.value("-t") or "")
    source = "recent" if parsed.value("-S") else "visible"
    params = {"pane_id": pane_id, "source": source, "format": "text", "strip_ansi": True}
    result = call("pane.read", params)
    _print(result["read"].get("text", ""), newline=False)
    return 0


def _resolve_pane(target: str) -> dict:
    return call("pane.get", {"pane_id": _require_target(target)})["pane"]


def _display_message(parsed) -> int:
    if not parsed.has("-p"):
        return 0
    fmt_str = parsed.value("-F") or (parsed.positional[-1] if parsed.positional else "")
    # man tmux: with no -t, display-message operates on the client's current
    # pane/session — $TMUX_PANE (exported by launcher.py's build_env for
    # exactly this) is that current pane, not an empty context.
    target = parsed.value("-t") or os.environ.get("TMUX_PANE")
    if target:
        workspace_labels, tab_labels = _labels_for(fmt_str)
        context = _pane_context(_resolve_pane(target), workspace_labels=workspace_labels, tab_labels=tab_labels)
    else:
        context = {}
    _print(fmt.render(fmt_str, context))
    return 0


def _list_panes(parsed) -> int:
    fmt_str = parsed.value("-F") or "#{pane_id}"
    target = ids.from_tmux_target(parsed.value("-t") or "")
    panes = call("pane.list", {})["panes"]
    workspace_labels, tab_labels = _labels_for(fmt_str)
    for pane in panes:
        if target and pane.get("tab_id") != target and pane.get("workspace_id") != target:
            continue
        ctx = _pane_context(pane, workspace_labels=workspace_labels, tab_labels=tab_labels)
        _print(fmt.render(fmt_str, ctx))
    return 0


def _list_windows(parsed) -> int:
    fmt_str = parsed.value("-F") or "#{window_id}"
    target = ids.from_tmux_target(parsed.value("-t") or "")
    ws = target.split(":", 1)[0].split("-", 1)[0] if target else None
    tabs = call("tab.list", {"workspace_id": ws} if ws else {})["tabs"]
    referenced = fmt.fields_referenced(fmt_str)
    workspace_labels = _workspace_labels() if "session_name" in referenced else {}
    for tab in tabs:
        ctx = {
            "window_id": ids.to_tmux_window(tab["tab_id"]),
            "window_index": _trailing_index(tab["tab_id"]),
            "window_name": tab.get("label", ""),
            "session_name": workspace_labels.get(tab.get("workspace_id", ""), tab.get("workspace_id", "")),
        }
        _print(fmt.render(fmt_str, ctx))
    return 0


def _select_pane(parsed) -> int:
    if parsed.value("-P") or parsed.value("-T"):  # cosmetic style/title -> no-op
        return 0
    target = parsed.value("-t")
    if target:
        pane = _resolve_pane(target)
        call("tab.focus", {"tab_id": pane["tab_id"]})  # best-effort: no absolute pane focus
    return 0


def _select_window(parsed) -> int:
    target = ids.from_tmux_target(parsed.value("-t") or "")
    if target:
        call("tab.focus", {"tab_id": target})
    return 0


def _kill_pane(parsed) -> int:
    pane_id = resolve_target(parsed.value("-t") or "")
    if pane_id is None:
        return 0  # idempotent teardown: pane already reaped (design D3)
    call("pane.close", {"pane_id": pane_id})
    return 0


def _kill_window(parsed) -> int:
    call("tab.close", {"tab_id": ids.from_tmux_target(parsed.value("-t") or "")})
    return 0


def _resize_pane(parsed) -> int:
    for flag, direction in (("-L", "left"), ("-R", "right"), ("-U", "up"), ("-D", "down")):
        if parsed.has(flag):
            params = {"pane_id": _require_target(parsed.value("-t") or ""), "direction": direction}
            if parsed.positional:
                try:
                    params["amount"] = float(parsed.positional[0])
                except ValueError:
                    pass
            call("pane.resize", params)
            return 0
    return 0  # -x/-y absolute resize has no clean herdr mapping; cosmetic no-op


def _rename_window(parsed) -> int:
    title = " ".join(parsed.positional).strip()
    call("tab.rename", {"tab_id": ids.from_tmux_target(parsed.value("-t") or ""), "label": title})
    return 0


def _new_window(parsed) -> int:
    target = ids.from_tmux_target(parsed.value("-t") or "")
    ws = target.split(":", 1)[0].split("-", 1)[0] if target else None
    params = {"focus": False}
    if ws:
        params["workspace_id"] = ws
    if parsed.value("-n"):
        params["label"] = parsed.value("-n")
    result = call("tab.create", params)
    if parsed.has("-P"):
        _print(ids.to_tmux_pane(result["root_pane"]["pane_id"]))
    return 0


def _new_session(parsed) -> int:
    params = {"focus": False}
    if parsed.value("-s") or parsed.value("-n"):
        params["label"] = parsed.value("-s") or parsed.value("-n")
    result = call("workspace.create", params)
    if parsed.has("-P"):
        _print(ids.to_tmux_pane(result["root_pane"]["pane_id"]))
    return 0


def _has_session(parsed) -> int:
    target = ids.from_tmux_target(parsed.value("-t") or "")
    ws = target.split(":", 1)[0].split("-", 1)[0] if target else None
    workspaces = call("workspace.list", {})["workspaces"]
    if ws and not any(w["workspace_id"] == ws for w in workspaces):
        return 1
    return 0


_HANDLERS = {
    "split-window": _split_window,
    "send-keys": _send_keys,
    "capture-pane": _capture_pane,
    "display-message": _display_message,
    "list-panes": _list_panes,
    "list-windows": _list_windows,
    "select-pane": _select_pane,
    "select-window": _select_window,
    "kill-pane": _kill_pane,
    "kill-window": _kill_window,
    "resize-pane": _resize_pane,
    "rename-window": _rename_window,
    "new-window": _new_window,
    "new-session": _new_session,
    "has-session": _has_session,
}


def dispatch(verb: str, args: list[str]) -> int:
    cverb = canonical_verb(verb)
    trace.log("verb", verb=cverb, args=args)
    if cverb in NOOP_VERBS:
        return 0
    handler = _HANDLERS.get(cverb)
    if handler is None:
        raise UnsupportedVerb(cverb)
    return handler(parse(cverb, args))
