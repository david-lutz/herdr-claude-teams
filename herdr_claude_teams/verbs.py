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
        "pane_title": pane.get("label") or "",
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
    v = v / 100.0 if v > 1 else v
    # tmux's -l/-p size the *new* pane (man tmux, new-pane section); herdr's
    # pane.split ratio sizes the *source* (target) pane instead — invert so
    # e.g. `-h -l 70%` still gives the new pane 70%, not the source pane.
    return round(1.0 - v, 4)


def _print(text: str, *, newline: bool = True) -> None:
    sys.stdout.write(text + ("\n" if newline else ""))


def _inject_tmux_pane(text: str, pane_sigil: str) -> str:
    """8.2a: splice TMUX_PANE into a teammate-launch `cd … && env …` payload."""
    marker = " && env "
    if text.startswith("cd ") and marker in text:
        head, sep, rest = text.partition(marker)
        return f"{head}{sep}TMUX_PANE={pane_sigil} {rest}"
    return text


def _exec_replace(text: str) -> str:
    """Prefix the actual launched program (not `cd`) with `exec`, so the shell
    process typing this command is replaced by it rather than just running it
    as a foreground job.

    Real tmux's `respawn-pane -k` is a genuine process-replacement primitive
    (kill what's running, start the new command AS the pane's root process).
    herdr's socket API has no equivalent RPC, so `-k` is emulated by typing
    keystrokes into the pane's still-running shell (see _respawn_pane) — which
    means without this, the launched agent runs as an ordinary foreground job
    of that shell. The shell itself never exits, so herdr correctly never
    auto-closes the pane when the agent quits (unlike real tmux, where the
    agent IS the pane's root process and its exit closes the pane).

    `exec cd <dir> && ...` would NOT replace anything — `cd` is a shell
    builtin, and `exec`ing a builtin just runs it in place, leaving the shell
    alive for the `&&`'d command that follows. So `exec` has to prefix the
    command AFTER the `cd <dir> && `, not the whole string: `cd <dir> && exec
    env TMUX_PANE=... <binary> <args>`. `env` itself execs its target without
    forking, so the net effect is the shell's PID becomes the real agent
    process, exactly matching real tmux's respawn-pane -k semantics.

    Falls back to prefixing the whole string when there's no `cd ... && `
    prefix (defensive default; no observed caller omits it).
    """
    marker = " && "
    if marker in text:
        head, sep, rest = text.partition(marker)
        return f"{head}{sep}exec {rest}"
    return f"exec {text}"


# --- handlers --------------------------------------------------------

def _split_window(parsed) -> int:
    direction = "right" if parsed.has("-h") else "down"
    # tmux's trailing positional is a shell-command to run directly in the
    # new pane (e.g. jcode's `split-window -h -t <p> -c <cwd> <jcode-binary>
    # <args>`) — a call shape Claude Code's Agent Teams never uses (it splits
    # first, then launches via a separate respawn-pane/send-keys call).
    # Space-joined, not "".join like respawn-pane/send-keys below: those are
    # always called with the whole command pre-joined as ONE argv element by
    # their only observed caller; this is the first path that legitimately
    # receives a real multi-token argv (jcode's own "$@" expansion).
    command = " ".join(parsed.positional)
    # focus: Claude Code's Agent Teams never passes a trailing command and
    # relies on the coordinator staying focused (tested behavior below,
    # unchanged — it tracks teammate pane IDs itself, not tmux "current
    # pane" state, so this is purely cosmetic for that caller). Only when a
    # trailing command IS present (the jcode shape) does this follow real
    # tmux's default-focus-follows-split semantics (-d suppresses it) — the
    # jcode swarm hook relies on that: it calls bare `select-pane -T <title>`
    # with no -t right after split-window, expecting real tmux's "current
    # pane" to mean the pane just created.
    focus = (not parsed.has("-d")) if command else False
    params: dict = {"direction": direction, "focus": focus}
    target = parsed.value("-t")
    if target:
        params["target_pane_id"] = _require_target(target)
    ratio = _ratio(parsed)
    if ratio is not None:
        params["ratio"] = ratio
    cwd = parsed.value("-c")
    if cwd:
        params["cwd"] = cwd
    result = call("pane.split", params)
    pane = result["pane"]
    # herdr's pane.split has no equivalent "launch this" param, so deliver
    # the command as typed input followed by Enter — same mechanism
    # _respawn_pane already uses for "run this in an existing pane".
    if command:
        call("pane.send_text", {"pane_id": pane["pane_id"], "text": command + "\r"})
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


def _respawn_pane(parsed) -> int:
    """Observed live 2026-08-16 against Claude Code 2.1.233: agent-teams now
    launches the teammate via `respawn-pane -t <newpane> <cmd>` as a single
    call, not the `send-keys -l` + `send-keys Enter` pair the rest of this
    module (and the openspec teams-launcher trace) was built against — a
    behavior change since this shim's original validation against Claude
    Code 2.1.174.

    UPDATE (observed live 2026-08-18 against Claude Code 2.1.234): agent-teams'
    preceding `split-window` call now carries a trailing `-- cat` placeholder
    command instead of leaving the new pane at an idle shell prompt (real
    tmux idiom: hold the pane open with a blocking no-op process until the
    real command is ready). `_split_window` types that placeholder command in
    as keystrokes, so by the time `respawn-pane -k` arrives, `cat` is a real
    foreground process actively reading the pane's stdin — the "nothing
    running to kill" assumption this handler originally shipped with no
    longer holds. Delivering the new command as typed input straight to that
    pane, as before, lands the text in `cat`'s stdin instead of a shell
    prompt: `cat` just echoes it back verbatim, and the real command never
    runs (confirmed live: pane showed the literal launch command as text, no
    TUI, no process in `ps aux`).

    herdr's socket API still exposes no "kill the running process, keep the
    pane" primitive, so `-k` is emulated with the closest available
    primitive: a Ctrl-C keystroke (same `C-c` -> `\\x03` translation
    `_send_keys` already uses), sent as its own `pane.send_text` call before
    the command. This is a safe no-op when the pane genuinely is idle (Ctrl-C
    at a bare prompt just redraws it) and correctly interrupts a blocking
    placeholder like `cat` otherwise — covering both the pre- and
    post-2.1.234 call shapes without needing to distinguish them. `-c`/`-e`
    are still parsed (so they don't corrupt the positional command) but not
    acted on — no observed caller sets them.

    UPDATE (2026-08-25): even with the Ctrl-C interrupt above, the pane's
    shell process itself never dies — the launch command is still delivered
    as ordinary keystrokes, so the agent runs as the shell's *foreground job*,
    not as the pane's actual root process. Real tmux's respawn-pane -k is a
    genuine process-replacement primitive (kill what's running, start the new
    command AS the pane's root process, same as exec) — herdr has no RPC
    equivalent, so this emulates it by prefixing the launched program with
    `exec` (see _exec_replace) when `-k` is present. Once the agent is running
    via exec, there's no shell left underneath it in that pane; when the
    agent exits, herdr sees the pane's actual root process die and correctly
    auto-closes + reflows the layout, matching real tmux. Only applied on the
    -k path — split-window's own trailing-command delivery (_split_window,
    the jcode-swarm shape) never process-replaced under real tmux either, so
    it's deliberately left untouched.

    Trade-off, not hidden: if the exec'd command fails to start (bad path,
    missing binary), the shell is already gone — no fallback prompt left in
    that pane to see the error or retry. This matches real tmux's respawn-pane
    -k in the same failure case, so it isn't a regression, just a
    user-visible behavior change from the shim's previous (accidentally more
    forgiving) behavior.
    """
    target = parsed.value("-t") or ""
    pane_id = _require_target(target)
    command = "".join(parsed.positional)
    if not command:
        return 0
    if parsed.has("-k"):
        call("pane.send_text", {"pane_id": pane_id, "text": keys.translate_token("C-c")})
    text = _inject_tmux_pane(command, ids.to_tmux_pane(ids.from_tmux_target(target)))
    if parsed.has("-k"):
        text = _exec_replace(text)
    call("pane.send_text", {"pane_id": pane_id, "text": text + "\r"})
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
    if parsed.value("-P"):  # cosmetic style -> no-op
        return 0
    title = parsed.value("-T")
    if title is not None:
        target = parsed.value("-t")
        if target:
            pane_id = _require_target(target)
        else:
            # jcode's swarm spawn hook calls `select-pane -T <title>` with no
            # -t right after split-window, expecting real tmux's "current
            # pane" default to mean the pane just created. herdr has no
            # client-side "current pane" concept to mirror that, but
            # pane.split above sets focus on the new pane (unless -d), so the
            # currently-focused pane IS the one just created — use that.
            focused = next(
                (p for p in call("pane.list", {})["panes"] if p.get("focused")), None
            )
            pane_id = focused["pane_id"] if focused else None
        if pane_id:
            call("pane.rename", {"pane_id": pane_id, "label": title})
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


def _rect_contains(outer: dict, inner: dict) -> bool:
    return (
        outer["x"] <= inner["x"]
        and outer["y"] <= inner["y"]
        and outer["x"] + outer["width"] >= inner["x"] + inner["width"]
        and outer["y"] + outer["height"] >= inner["y"] + inner["height"]
    )


def _absolute_cells(raw: str, *, window_cells: int) -> float | None:
    """man tmux resize-pane: -x/-y are lines/columns, or `%` of the *window* size."""
    raw = raw.strip()
    try:
        if raw.endswith("%"):
            return float(raw[:-1]) / 100.0 * window_cells
        return float(raw)
    except ValueError:
        return None


def _resize_pane_absolute(pane_id: str, raw_value: str, *, axis: str) -> int:
    """axis: 'x' (width, left/right splits) or 'y' (height, top/bottom splits)."""
    dim = "width" if axis == "x" else "height"
    coord = "x" if axis == "x" else "y"
    split_dir = "right" if axis == "x" else "down"
    layout = call("pane.layout", {"pane_id": pane_id})["layout"]
    pane_rect = next((p["rect"] for p in layout["panes"] if p["pane_id"] == pane_id), None)
    if pane_rect is None:
        return 0
    candidates = [
        s for s in layout["splits"]
        if s["direction"] == split_dir and _rect_contains(s["rect"], pane_rect)
    ]
    if not candidates:
        return 0  # no enclosing split on this axis — nothing to resize against
    split = min(candidates, key=lambda s: s["rect"]["width"] * s["rect"]["height"])
    split_rect = split["rect"]
    target_cells = _absolute_cells(raw_value, window_cells=layout["area"][dim])
    if target_cells is None:
        return 0
    target_pane_share = target_cells / split_rect[dim]
    pane_is_source = pane_rect[coord] == split_rect[coord]
    target_source_ratio = target_pane_share if pane_is_source else 1.0 - target_pane_share
    delta = target_source_ratio - split["ratio"]
    if abs(delta) < 1e-4:
        return 0  # already at (or within noise of) the target
    direction = ("right" if delta > 0 else "left") if axis == "x" else ("down" if delta > 0 else "up")
    call("pane.resize", {"pane_id": pane_id, "direction": direction, "amount": abs(delta)})


def _select_layout(parsed) -> int:
    """Rebuild a tab's non-main panes into a real tmux main-vertical column.

    Only ``main-vertical`` is implemented (the one shape Claude Code's Agent
    Teams is observed to request); anything else stays a no-op, same as
    before this handler existed.
    """
    if len(parsed.positional) != 1 or parsed.positional[0] != "main-vertical":
        return 0
    target = parsed.value("-t")
    if not target:
        return 0
    tab_id = ids.from_tmux_target(target)
    # herdr's real positional pane_id is "w<ws>:p<n>" (e.g. "wN:p3"), not the
    # fake test harness's "wL-<n>" — extract the trailing digits either way
    # rather than assuming a separator (live-test-caught: the old rsplit("-")
    # crashed with ValueError on every real call, silently killing the shim
    # process before it ever reached pane.move).
    panes = sorted(
        (p for p in call("pane.list", {})["panes"] if p.get("tab_id") == tab_id),
        key=lambda p: int(re.search(r"(\d+)$", p["pane_id"]).group()),
    )
    if len(panes) < 3:
        return 0  # leader + 0 or 1 teammate is already a valid main-vertical shape
    main, stack = panes[0], panes[1:]
    layout = call("pane.layout", {"pane_id": main["pane_id"]})["layout"]
    area = layout["area"]
    root_split = next(s for s in layout["splits"] if s["rect"] == area)
    main_ratio = root_split["ratio"]  # preserve the leader's current width
    ws = layout["workspace_id"]

    for p in stack:
        call("pane.move", {
            "pane_id": p["pane_id"],
            "destination": {"type": "new_tab", "workspace_id": ws},
            "focus": False,
        })

    call("pane.move", {
        "pane_id": stack[0]["pane_id"],
        "destination": {
            "type": "tab", "tab_id": tab_id, "split": "right",
            "target_pane_id": main["pane_id"], "ratio": main_ratio,
        },
        "focus": False,
    })
    tail = stack[0]["pane_id"]

    n = len(stack)
    for i in range(1, n):
        call("pane.move", {
            "pane_id": stack[i]["pane_id"],
            "destination": {
                "type": "tab", "tab_id": tab_id, "split": "down",
                "target_pane_id": tail, "ratio": 1.0 / (n - i + 1),
            },
            "focus": False,
        })
        tail = stack[i]["pane_id"]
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
    pane_id = _require_target(parsed.value("-t") or "")
    if parsed.value("-x"):
        return _resize_pane_absolute(pane_id, parsed.value("-x"), axis="x")
    if parsed.value("-y"):
        return _resize_pane_absolute(pane_id, parsed.value("-y"), axis="y")
    return 0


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


def _find_workspace(target: str, workspaces: list[dict]) -> dict | None:
    """Resolve a tmux session target to its workspace — by real herdr ``label``
    (what every external caller passes, e.g. "agenta") or, for callers that
    already have the opaque id, by ``workspace_id`` directly."""
    return next(
        (w for w in workspaces
         if w.get("label", w["workspace_id"]) == target or w["workspace_id"] == target),
        None,
    )


def _has_session(parsed) -> int:
    target = ids.from_tmux_target(parsed.value("-t") or "")
    if not target:
        return 0
    workspaces = call("workspace.list", {})["workspaces"]
    return 0 if _find_workspace(target, workspaces) else 1


def _kill_session(parsed) -> int:
    target = ids.from_tmux_target(parsed.value("-t") or "")
    if not target:
        return 0
    match = _find_workspace(target, call("workspace.list", {})["workspaces"])
    if match is None:
        return 0  # idempotent teardown, same D3 convention as kill-pane
    call("workspace.close", {"workspace_id": match["workspace_id"]})
    return 0


def _list_sessions(parsed) -> int:
    fmt_str = parsed.value("-F") or "#{session_name}"
    for w in call("workspace.list", {})["workspaces"]:
        ctx = {
            "session_name": w.get("label", w["workspace_id"]),
            "session_id": ids.to_tmux_session(w["workspace_id"]),
        }
        _print(fmt.render(fmt_str, ctx))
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
    "select-layout": _select_layout,
    "kill-pane": _kill_pane,
    "kill-window": _kill_window,
    "resize-pane": _resize_pane,
    "rename-window": _rename_window,
    "new-window": _new_window,
    "new-session": _new_session,
    "has-session": _has_session,
    "kill-session": _kill_session,
    "list-sessions": _list_sessions,
    "respawn-pane": _respawn_pane,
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
