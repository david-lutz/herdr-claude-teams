# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this project does

`herdr-claude-teams` is a thin Python wrapper around `claude` that makes Claude Code's experimental agent-teams feature work inside [herdr](https://github.com/ogulcancelik/herdr). It works by writing a fake `tmux` binary to a cache directory and prepending it to `PATH` before exec-ing `claude`. When Claude's agent-teams backend shells out to `tmux`, the shim intercepts and translates those calls into herdr's Unix socket JSON-RPC API. No real tmux is involved.

## Commands

```sh
uv sync                        # create / update the venv
./test                         # run the entire suite
./test tests/test_verbs.py     # run a single file
./test -k test_split_window    # run matching tests

# Opt-in live smoke test (requires a running herdr instance)
HERDR_CLAUDE_TEAMS_LIVE=1 ./test tests/test_live_smoke.py

# Debug trace: every shim call is written as a JSON line
HERDR_CLAUDE_TEAMS_DEBUG=/tmp/trace.log herdr-claude-teams
HERDR_CLAUDE_TEAMS_DEBUG=1    # writes to $TMPDIR/herdr-claude-teams-trace.log
```

The runtime has **no dependencies** — stdlib only. Do not add runtime deps without revisiting design decision D2a.

## Architecture

### Execution flow

```
herdr-claude-teams (CLI)
  └─ launcher.py:main()
       ├─ in_herdr()? → no  → exec plain claude (graceful fallback)
       └─ yes
            ├─ resolve_leader_pane() via socket_client (pane.get)
            ├─ materialize_shim_dir() → writes shim/tmux (a shell script: python -m herdr_claude_teams.shim)
            ├─ build_env() → sets TMUX, TMUX_PANE, CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1, PATH
            └─ os.execvpe("claude", ...)

claude → calls `tmux split-window …`, `tmux send-keys …`, etc.
  └─ shim/tmux (python -m herdr_claude_teams.shim)
       └─ shim.py → argparse_tmux.py → verbs.py → socket_client.py → herdr Unix socket
```

### Module responsibilities

| Module | Role |
|---|---|
| `launcher.py` | Entry point. Detects herdr, materializes shim, sets env, execs claude. |
| `shim.py` | `tmux` CLI: strips global opts, calls `verbs.dispatch`. |
| `verbs.py` | One handler per tmux verb. Translates to herdr socket calls. Contains `resolve_target()` (live `pane.list` lookup). |
| `argparse_tmux.py` | Per-verb flag tables (value vs. boolean) and clustered-flag expansion. `-l` means different things per verb. |
| `ids.py` | Pure sigil helpers: `terminal_id ↔ %<id>`, `tab_id ↔ @<id>`, `workspace_id ↔ $<id>`. No socket I/O here. |
| `socket_client.py` | One connect-per-call newline-delimited JSON-RPC client. Raises `HerdrError` on `{"error":...}` replies. |
| `keys.py` | Translates tmux key names (e.g. `Enter`, `C-c`) to byte sequences. |
| `format.py` | Renders tmux `#{field}` format strings from a context dict. Unknown fields → empty string. |
| `trace.py` | Append-only JSON-line debug log, gated on `HERDR_CLAUDE_TEAMS_DEBUG`. Zero overhead when unset. |

### Key design decisions (referenced in code comments)

- **D1** — Claude-facing pane id is the pane's stable `terminal_id` (e.g. `term_3`), not herdr's positional `pane_id` (e.g. `wL-2`). This survives herdr renumbering when sibling panes close.
- **D2** — `terminal_id` is resolved to the current `pane_id` via a live `pane.list` call immediately before every socket operation. No cached mapping. Resolution lives in `verbs.resolve_target()`, not in `ids.py`.
- **D3** — `kill-pane` treats a missing target as benign (idempotent teardown). All other verbs (`send-keys`, `capture-pane`, `resize-pane`, `select-pane`) raise `HerdrError("pane_not_found")` on a miss.
- **D4** — One Unix socket connection per call; no shared connection state across shim invocations.
- **D5** — `ids.py` is pure string manipulation (no I/O). Socket calls stay in `verbs.py`.

### Testing approach

Tests use `FakeHerdr` (`tests/_fake_herdr.py`) — a hermetic `socketserver.ThreadingUnixStreamServer` that speaks the herdr JSON-RPC protocol and tracks in-memory pane/tab/workspace state. It mirrors herdr 0.6.10's pane renumbering behavior (`_renumber_tab`). Tests assert on `FakeHerdr.state.requests` (recorded RPC calls) and `FakeHerdr.state.pane_text` (accumulated `send_text` payloads).

The socket dir is always under `/tmp` (not pytest's tmp_path) because macOS caps `AF_UNIX` paths at ~104 characters and pytest's temp paths are too deep.

### Specs and change workflow

`openspec/specs/` holds the authoritative specs for each component:
- `specs/teams-launcher/spec.md` — launcher behavior, environment contract
- `specs/tmux-translation/spec.md` — verb translation, id mapping, arg parsing

`openspec/changes/archive/` holds completed change packages (proposal + design + delta-specs + tasks). Active in-flight changes live under `openspec/changes/` (non-archived). When starting a new change, use the `/openspec-new-change` skill.

