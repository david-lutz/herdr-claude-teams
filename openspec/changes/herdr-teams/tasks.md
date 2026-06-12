# Implementation Tasks

TDD throughout: for every behavior, write the failing test first, run it, add the minimal code to pass, rerun, then refactor. The spikes in section 1 may simplify later sections (notably the id layer), so do them first.

## 1. Spikes (resolve before designing the id layer)

- [x] 1.1 Spike A — id form: probe whether `pane.split -t`, `pane.send_text`, and `pane.read` accept the `HERDR_PANE_ID` (`p_N`) form. **RESULT:** all three accept `p_N` (herdr 0.6.10); bogus id → `pane_not_found`. Canonical stays `w<hex>-N` (responses use it). Recorded in design D4.
- [x] 1.2 Spike B — leader resolve: confirm how `herdr-teams` identifies its own pane. **RESULT:** `pane.get($HERDR_PANE_ID)` returns the canonical `w<hex>-N` + `tab_id` + `workspace_id` — no focus assumption (probe pane was `focused:false`). Supersedes the focused-pane plan. Recorded in design D4.
- [x] 1.3 Spike — teammate env prefix: record whether the teammate-launch `env K=V…` prefix includes `TMUX_PANE`. **RESULT (static, Claude 2.1.174):** prefix sets `TMUX` but NOT `TMUX_PANE`; Claude relies on real tmux auto-injecting it. herdr won't → shim should inject `TMUX_PANE=%<new-pane>` into the teammate `send-keys` payload. Decision on adding to specs/tasks is pending (see design Open Questions). Live logging-tmux confirmation still wanted.
- [ ] 1.4 Spike — capture-pane usage: determine whether Claude relies on scrollback ranges (`-S/-E`) or only visible/recent capture. **STATUS: deferred to §11.2 (interactive).** Not statically extractable, and a live-run spike proved the tmux backend is unreachable headlessly — `teammateMode: auto` picks the in-process `Agent` backend in `-p` mode and forcing `tmux` hits a TTY-only setup dialog. MVP provisional mapping recorded in design Open Questions; confirm during interactive validation.

## 2. Project scaffolding

- [x] 2.1 Initialize the project with `uv` (`pyproject.toml` + committed `uv.lock`); create the `herdr_teams/` package with module stubs: `shim`, `launcher`, `argparse_tmux`, `ids`, `socket_client`, `format`, `keys`, `verbs`. Runtime deps empty (stdlib-only per design D2a).
- [x] 2.2 Add the test harness (`pytest` as a uv dev dependency) and a `./test` entry that runs the whole suite via `uv run` and returns its exit code.
- [x] 2.3 Add the two on-PATH executables: the `herdr-teams` console entry point (pyproject `[project.scripts]`) and `launcher.materialize_shim_dir()`, which generates a `tmux` shim that execs the interpreter directly (`sys.executable -m herdr_teams.shim "$@"`, no `uv run` in the per-call path, per D2a).

## 3. Fake herdr socket + regression spine

- [x] 3.1 Build a hermetic fake herdr socket server (newline-delimited JSON-RPC) answering at least `pane.split`, `pane.list`, `pane.read`, `pane.send_text`, `pane.send_keys`, `pane.focus`, `pane.resize`, `pane.close`, and the focused-pane query, with inspectable recorded requests.
- [x] 3.2 Write the FAILING end-to-end regression (ported from cmux's `tmux_sequence`): drive `display-message → split-window → select-layout → resize-pane → list-panes` through the shim against the fake socket; assert `%paneid` outputs, one-id-per-line `list-panes`, and that the leader stays focused. (Covers `tmux-translation`: teammate-launch sequence.)

## 4. Argument parser (per-verb flag semantics)

- [x] 4.1 Failing tests over a SET of invocations: `-l 70%` binds as size for `split-window`; `-l` is the literal switch for `send-keys`; `--` ends flag parsing; clustered `-vP` expands to `-v -P`. (Covers `tmux-translation`: per-verb argument parsing.)
- [x] 4.2 Implement the per-verb parser (value-flags vs bool-flags table + clustered-flag expansion) to pass 4.1.

## 5. Id translation

- [x] 5.1 Failing tests: pane id renders as `%<id>`; `-t %<id>` strips back to the herdr id; an emitted id supplied in a later separate invocation resolves with no persisted state. (Covers `tmux-translation`: id translation.)
- [x] 5.2 Implement the sigil map (`%`/`@`/`$`) and id canonicalization per the Spike-A outcome.

## 6. Socket client

- [x] 6.1 Failing tests against the fake socket: a request/response round-trip; an `{"error":…}` reply surfaces as a Python-side failure; connect uses `HERDR_SOCKET_PATH`.
- [x] 6.2 Implement the newline-delimited JSON-RPC client (one connect per call, no shared state).

## 7. Format renderer and key map

- [x] 7.1 Failing tests: `#{session_name}:#{window_index}` renders for a target pane's window; `#{pane_id}` renders `%<id>`; an unknown `#{…}` field renders empty. (Covers `tmux-translation`: display-message.)
- [x] 7.2 Implement the `#{…}` substitutor.
- [x] 7.3 Failing tests over the SET of supported keys (`Enter`/`C-m`, `Tab`/`C-i`, `Space`, `BSpace`, `Escape`/`C-[`, `C-c`/`C-d`/`C-z`/`C-l`): each maps to its byte sequence; no supported token is delivered as its literal name. (Covers `tmux-translation`: send-keys key map.)
- [x] 7.4 Implement the key map.

## 8. Verb handlers

- [x] 8.1 `split-window` → `pane.split`: `-h`→right, `-v`→down, `-l` size honored, prints `%<new-id>` for `-P -F '#{pane_id}'`, leader stays focused. (Tests then impl.)
- [x] 8.2 `send-keys`: `-l -- "<text>"` → `pane.send_text` verbatim with no Enter; non-literal key tokens → translated bytes delivered. (Tests then impl.)
- [x] 8.2a `send-keys` TMUX_PANE injection: when a literal payload is a teammate-launch command (`cd … && env … <claude> …` targeting a pane), splice `TMUX_PANE=%<target-pane>` into its `env` assignments; leave non-launch payloads verbatim. Test as a classifier over launch vs non-launch payloads. (Covers `tmux-translation`: teammate TMUX_PANE. Confirm heuristic against the §1.4 live-run capture.)
- [x] 8.3 `capture-pane -p` → `pane.read` to stdout; visible vs recent/recent-unwrapped source mapping per Spike 1.4. (Tests then impl.)
- [x] 8.4 `display-message -p <fmt>` → render via section 7 to stdout. (Tests then impl.)
- [x] 8.5 `list-panes` → `pane.list` and `list-windows` → `tab.list`, one `-F`-formatted entry per line. (Tests then impl.)
- [x] 8.6 Navigation/lifecycle: `select-pane`→focus, `select-window`→tab focus, `kill-pane`→close, `kill-window`→tab close, `resize-pane`→resize, `rename-window`→tab rename, `new-window`→tab create, `new-session`→workspace create, `has-session`→existence check. (Tests then impl.)
- [x] 8.7 No-op allowlist (`select-layout`, `set-option`/`set`, `setw`, `source-file`, `refresh-client`, `attach-session`, `detach-client`, cosmetic `select-pane -P/-T`): classified as no-op-success over the SET; nothing outside the allowlist is treated as a no-op. (Tests then impl.)
- [x] 8.8 Exit/stderr contract: success → exit 0; socket error → non-zero + stderr message; unsupported verb → non-zero naming the verb. (Tests then impl.)
- [x] 8.9 Run the section-3 regression and confirm it now passes.

## 9. Launcher

- [ ] 9.1 herdr-env guard: proceeds with `HERDR_ENV=1` + reachable socket; exits non-zero without exec when absent. (Tests then impl. Covers `teams-launcher`: env guard.)
- [ ] 9.2 Resolve the leader socket pane id (focused-pane query, Spike-B fallback) and export `TMUX_PANE=%<id>` and `TMUX=<sock>,<pid>,<session>`. (Tests then impl.)
- [ ] 9.3 Set `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1` and prepend the shim dir to `PATH`; assert `tmux` resolves to the shim. (Tests then impl.)
- [ ] 9.4 Exec `claude` with argument passthrough and propagate its exit status. (Tests then impl.)
- [ ] 9.5 Assert no shell rc / herdr config / `~/.claude` file is written (no-global-state guarantee). (Tests then impl.)

## 10. Observability

- [ ] 10.1 `HERDR_TEAMS_DEBUG`-gated trace: each invocation appends raw argv → parsed verb/flags → socket method+params → result/exit. (Tests then impl.)

## 11. Integration and release

- [ ] 11.1 Live smoke test: against the running herdr socket, exercise create/split/read/close in a throwaway workspace and clean it up.
- [ ] 11.2 Manual end-to-end (interactive — the only way to exercise the tmux backend): run `herdr-teams` in a real herdr pane, have Claude spawn a real teammate, confirm it appears as a herdr pane; record validated herdr + Claude Code versions. Also run once with a logging fake `tmux` ahead of the shim on PATH to capture the real verb/flag sequence and CLOSE spikes 1.3 (confirm no `TMUX_PANE` in the env prefix) and 1.4 (`capture-pane` flags); reconcile against the shim's verb table and the 8.2a heuristic.
- [ ] 11.3 README: install (via `uv`), usage (`herdr-teams` in place of `claude`), uninstall, the documented capture-pane/nested-team limitations, and rollback (nothing global to undo).
