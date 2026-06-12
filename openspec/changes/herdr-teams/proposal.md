## Why

Claude Code's experimental agent-teams feature spawns teammate agents by shelling out to `tmux` (its `teammateMode` defaults to `auto`, which resolves to the `tmux` backend whenever a tmux session is detected). herdr is a terminal agent multiplexer, not tmux, so today a Claude session running inside herdr cannot spawn teammates as herdr panes — the team feature is unavailable or falls back to opaque in-process teammates with no visible panes.

A thin `tmux`-compatibility shim — the same trick `cmux claude-teams` uses — makes Claude believe it is inside tmux and translates the tmux commands it issues into herdr's socket API. Teammates then appear as native herdr panes with herdr's sidebar metadata, agent-state detection, and notifications, with no real tmux involved.

## What Changes

- Add a `herdr-teams` launcher command that, when run inside a herdr pane, fakes a tmux environment (`TMUX`, `TMUX_PANE`) derived from the `HERDR_*` env vars herdr injects per pane, enables Claude's agent-teams (`CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`), prepends a private shim directory to `PATH`, and execs `claude`. Faking `TMUX` makes `teammateMode: auto` select the tmux backend.
- Add a shim `tmux` executable (placed first on `PATH`) that intercepts the tmux verbs Claude emits and translates them into herdr socket calls over the local Unix socket (`HERDR_SOCKET_PATH`). Supported verbs: `split-window`, `send-keys`, `capture-pane`, `display-message`, `list-panes`, `list-windows`, `select-pane`, `select-window`, `kill-pane`, `kill-window`, `resize-pane`, `rename-window`, `new-window`, `new-session`, `has-session`. Layout/option verbs (`select-layout`, `set-option`/`set`/`setw`, `source-file`, `refresh-client`, `attach-session`, `detach-client`) and cosmetic `select-pane -P/-T` are accepted as no-ops.
- The shim renders tmux `#{...}` format strings (e.g. `#{pane_id}`, `#{session_name}:#{window_index}`) and maps herdr ids to tmux-style sigil ids (`%` pane / `@` window / `$` session) so Claude's stored pane references round-trip correctly.

Non-goals (this change): in-process `teammateMode` (we target the tmux backend only); nested teams beyond one level of teammates; platforms other than macOS + herdr; upstreaming the shim into herdr itself.

## Capabilities

### New Capabilities
- `teams-launcher`: the `herdr-teams` entry point — derive and export the fake tmux environment from `HERDR_*`, enable agent-teams, install the shim on `PATH`, and exec `claude`.
- `tmux-translation`: the shim `tmux` executable — argument parsing with per-verb flag semantics, herdr socket JSON-RPC client, tmux↔herdr id mapping, `#{...}` format rendering, and the verb→socket-call dispatch table (including no-op verbs).

### Modified Capabilities
<!-- None. This is a greenfield project; openspec/specs/ is empty. -->

## Impact

- **New project** (currently empty repo): introduces a Python package/executables for the launcher and the `tmux` shim, plus a test suite. Tooling: `uv`-managed dev environment (lockfile, test runner, packaging); runtime is stdlib-only (the per-call shim runs under plain `python3`, not `uv run`).
- **External dependencies (runtime contracts, not code deps)**: herdr's socket API (newline-delimited JSON-RPC at `HERDR_SOCKET_PATH`; methods `pane.split`, `pane.send_text`, `pane.send_keys`, `pane.read`, `pane.list`, `pane.focus`, `pane.resize`, `pane.close`, `tab.*`, `workspace.*`) and Claude Code's agent-teams tmux contract (the exact verbs/flags it emits). Both are external surfaces that can change across versions; validated against herdr 0.6.10 and Claude Code 2.1.174.
- **Risks to resolve in design** (spikes, non-blocking): (1) herdr exposes multiple id forms — `HERDR_PANE_ID` is `p_N`-style while socket/CLI ids are `w<hex>-N` (pane) and `w<hex>:N` (tab); the shim must confirm whether `pane.split -t` accepts `p_N` or needs a `p_N → w<hex>-N` resolve. (2) Nested teams need a per-teammate `TMUX_PANE`, which real tmux auto-sets but herdr does not.
