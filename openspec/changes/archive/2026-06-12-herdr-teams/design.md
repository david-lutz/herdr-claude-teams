## Context

Claude Code's agent-teams `tmux` backend (verified in the Claude Code 2.1.174 binary) drives teammates by shelling out to `tmux`. The observed teammate-launch sequence is:

```
display-message -p '#{session_name}:#{window_index}'        # locate current window
split-window -t %leader -h -l 70% -P -F '#{pane_id}'        # make an EMPTY pane, capture id
send-keys -t %newpane -l -- "cd <dir> && env <K=V…> <claude> <args>"
send-keys -t %newpane Enter                                 # launch teammate
capture-pane -t %newpane -p                                 # leader watches teammate
select-layout … / resize-pane … / select-pane -P/-T …      # cosmetic
```

Two facts from this session's ground-truthing shape the whole design:

1. **Claude delivers the teammate's environment itself**, as an `env K=V …` prefix on the command it types into the new pane (`getEnvironmentOverrides` → the rendered prefix). It does **not** rely on the pane inheriting env.
2. **herdr does not propagate a pane's live env to panes split from it** (probe-confirmed): a split pane is a fresh login shell carrying only the `HERDR_*` vars herdr injects (`HERDR_ENV=1`, `HERDR_SOCKET_PATH`, `HERDR_PANE_ID`).

Because of (1), fact (2) is harmless: we never need to make herdr carry our environment to teammates. This collapses the design to two pieces — a launcher that fakes tmux for the leader, and a `tmux` shim that translates verbs to herdr's socket API.

herdr's transport is newline-delimited JSON-RPC over a Unix socket at `HERDR_SOCKET_PATH` (`{"id","method","params"}` → `{"result"}`/`{"error"}`), the same protocol the installed `herdr:claude` agent-state hook uses. Validated against herdr 0.6.10.

```
┌─ herdr pane (leader) ─ env: HERDR_ENV=1, HERDR_SOCKET_PATH, HERDR_PANE_ID ─┐
│  herdr-teams launcher                                                      │
│   ├─ resolve leader pane id ──▶ TMUX_PANE="%<pane-id>"                     │
│   ├─ TMUX="$HERDR_SOCKET_PATH,$$,herdr"                                    │
│   ├─ CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1   (auto → tmux backend)        │
│   ├─ PATH="<shimdir>:$PATH"                                                │
│   └─ exec claude                                                          │
│         │ claude emits tmux verbs                                         │
│         ▼                                                                  │
│   shim `tmux`  ──parse→translate→──  JSON-RPC ──▶ HERDR_SOCKET_PATH        │
│   (renders #{…}, maps ids, exits with tmux-ish code/stderr)               │
└────────────────────────────────────────────────────────────────────────────┘
   teammate pane is born EMPTY by pane.split; Claude's send-keys'd
   `env K=V… claude …` line configures the teammate — no shim state needed.
```

## Goals / Non-Goals

**Goals:**
- Run `herdr-teams` inside a herdr pane and have Claude's agent-teams spawn teammates as native herdr panes.
- Translate the tmux verbs Claude actually emits with high enough fidelity that the teammate flow completes unmodified.
- Stay non-invasive: no edits to shell rc files, herdr config, or `~/.claude`; nothing global to roll back.
- Be debuggable: every shim invocation can be traced (verb in → socket call → result).

**Non-Goals:**
- In-process `teammateMode` (we target the tmux backend only).
- Nested teams (a teammate spawning its own sub-teammates) for the MVP.
- Faithful emulation of tmux beyond the verbs/flags Claude uses.
- Cross-platform / non-herdr multiplexers; upstreaming into herdr.

## Decisions

### D1 — One Python package, two entry points
The translation logic (arg parsing, id mapping, format rendering, verb dispatch, socket client) lives in one importable, unit-testable module. Two thin executables front it:
- `herdr-teams` — the launcher.
- a generated `tmux` shim placed in a private dir, which execs the package's shim entry (`python3 -m herdr_teams.shim "$@"`).

*Why:* keeps all behavior in one tested codebase; the on-PATH file just has to be named `tmux`. *Alternative considered:* a single multi-call binary à la cmux's `cmux __tmux-compat` — rejected only because we have no compiled-binary toolchain here; the package achieves the same separation.

### D2 — Python + raw-socket JSON-RPC
*Why:* no toolchain to install (`python3` present; `cargo`/`rustc` absent); matches herdr's own `sh`+`python3` integration style; the shim is exec'd a handful of times per teammate action, so ~30 ms startup is invisible. Raw socket = one `connect` per call, full control over params, no second process. *Alternatives:* Rust (fastest, single binary, but toolchain + build step for negligible latency benefit); shelling out to the `herdr` CLI (simpler to read, but adds the herdr binary's startup per call and is limited to what the CLI surfaces).

### D2a — uv for the dev environment; stdlib-only at runtime
`uv` manages the project: virtualenv, dependency/lock resolution (`pyproject.toml` + `uv.lock`), the test runner (`uv run`), and packaging. *Why:* fast, reproducible, single-tool dev workflow with a committed lockfile. **Runtime is deliberately decoupled from uv:** the on-PATH `tmux` shim is exec'd once per tmux call by Claude (and teammate panes may not carry project context or have `uv` on PATH), so the generated shim invokes the module with plain `python3 -m herdr_teams.shim` and the translation/launcher code uses only the Python standard library (`socket`, `json`, `sys`, `os`). uv is therefore a build/test-time dependency, never a per-call runtime hop. *Alternatives:* `uv run` in the shim (rejected — adds env-resolution latency to every tmux call and a hard `uv` dependency inside teammate panes); plain `venv`/`pip` (works, but slower and without uv's lockfile ergonomics). *Consequence:* runtime third-party dependencies SHALL stay empty — anything that would require a non-stdlib import at runtime needs to revisit this decision.

### D3 — Per-verb argument parsing
The parser is told, per verb, which flags take a value vs. are boolean, and it expands clustered single-char flags (`-vP`). This is mandatory because flag meaning is verb-dependent: `-l` is a **size** for `split-window` (`-l 70%`) but the **literal** switch for `send-keys`. A single global flag table would mis-parse `-l 70%` as text to send. *Mirrors* the structure cmux's compat layer needed for the same reason.

### D4 — Canonical id = herdr socket pane id; sigil at the boundary
Internally the shim uses herdr's socket pane id (`w<hex>-N`); on the wire to Claude it prefixes the tmux sigil (`%` pane, `@` window, `$` session) and strips it on the way back. The launcher resolves the **leader's** socket pane id by querying herdr for the focused pane at startup (the pane the user ran `herdr-teams` in is focused), avoiding the `HERDR_PANE_ID` (`p_N`) form entirely for socket calls.

*Why this over using `p_N` directly:* socket *responses* (`pane.split`, `pane.list`) return the `w<hex>-N` form, so `w<hex>-N` is the natural canonical and emitting it everywhere keeps Claude's view internally consistent. Translation stays **stateless per call** (no shared map, no race surface across concurrent splits).

**Spike-resolved (herdr 0.6.10):**
- *Spike A — `p_N` acceptance:* CONFIRMED. `pane.split`, `pane.send_text`, and `pane.read` all accept the `HERDR_PANE_ID` (`p_N`) form as a target; a bogus id returns a clean `{"code":"pane_not_found"}`. So the shim may accept either form on input, but still emits `w<hex>-N` (responses use it).
- *Spike B — leader resolve:* SOLVED more robustly than the focused-pane plan. `pane.get($HERDR_PANE_ID)` returns the canonical `w<hex>-N` pane id **plus** its `tab_id` and `workspace_id`. The launcher resolves itself this way — **no focus assumption** (the probe pane reported `focused:false`, proving a focus-based resolve would misfire when the user isn't looking at the pane). This supersedes the "focused-pane query" wording above.

### D5 — Leader-only environment; teammates self-configure
The launcher sets the fake-tmux env on the **leader process only**. Teammates receive their env from Claude's own `env K=V …` send-keys prefix, so the shim does nothing special at teammate-launch time beyond faithfully delivering the typed text. *Rejected alternatives:* per-pane shell-init derivation, a teammate wrapper command, or herdr session-env injection — all unnecessary given the verified launch mechanism, and all more invasive (rc edits / global state).

### D6 — send-keys: split literal vs. keys
- `send-keys -t P -l -- "<text>"` → `pane.send_text(P, text)` verbatim, no Enter.
- `send-keys -t P <key>…` (non-literal) → translate each token through a key map (`Enter`/`C-m`→`\r`, `Tab`/`C-i`, `Space`, `BSpace`, `Escape`/`C-[`, `C-c`/`C-d`/`C-z`/`C-l`, …) and deliver. Each shim invocation is independent; Claude sends the command body and `Enter` as separate calls, which we handle as separate translations.

### D7 — capture-pane → pane.read
`capture-pane -p` (print) → `pane.read` returning text on stdout. Map `-S/-E` scrollback ranges to `--source recent` + `--lines`; `-J` (join wrapped) to `recent-unwrapped` vs `recent`. Visible-only capture maps to `--source visible`. Fidelity is "good enough for Claude's polling"; exact scrollback-range semantics are documented as a known gap.

### D8 — display-message: minimal `#{…}` renderer
Implement substitution for the fields Claude uses: `#{pane_id}`, `#{session_name}`, `#{window_index}` (and `#{window_id}`/`#{pane_index}` if observed). `session_name` is a fixed token; `window_index` derives from the herdr tab. Unknown fields render empty (tmux-like) rather than erroring.

### D9 — tmux-shaped exit codes and stderr
Claude checks `code !== 0` and surfaces `stderr` on tmux failures. The shim exits `0` on success (including no-op verbs), and non-zero with a short tmux-style stderr message on socket errors or genuinely unknown verbs. Known cosmetic/option verbs are an explicit no-op allowlist; unknown verbs **hard-fail** (visible) rather than silently succeeding, so missing coverage surfaces during testing instead of corrupting the team flow.

### D10 — Observability via per-call trace log
Gated by an env flag (e.g. `HERDR_TEAMS_DEBUG`), each invocation appends a structured line: raw argv → parsed verb/flags → resolved socket method+params → result/exit. *Why:* the design is coupled to two external contracts (Claude's tmux usage, herdr's API) that drift across versions; a replayable trace is the fastest way to localize a break. OpenTelemetry is deferred (out of MVP scope) but the trace shape is chosen to map cleanly onto spans later.

### D11 — Test spine: fake herdr socket + ported regression
A hermetic fake herdr socket server (à la cmux's `FakeCmuxState`) answers the JSON-RPC methods. The first failing test ports cmux's `tmux_sequence` regression to herdr: drive `display-message → split-window → select-layout → resize-pane → list-panes` and assert the `%paneid` stdout and that the leader stays focused. Pure units (arg parser, key map, `#{…}` renderer, id mapping) are tested as classifiers over **sets** of inputs, not single examples.

## Verified herdr socket contract (0.6.10)

Captured from the live socket and by logging the `herdr` CLI's own wire format:

- **Envelope:** request `{"id","method","params"}`; success `{"id","result":{"type":…,…}}`; error `{"id","error":{"code","message"}}` (no `ok` wrapper).
- **`pane.split` targets via `target_pane_id`, NOT `pane_id`** — `{target_pane_id, direction:"right"|"down", ratio?:float, focus?:bool}` → `{type:"pane_info", pane:{pane_id,tab_id,workspace_id,…}}`. (A `pane_id` field is silently ignored, which makes the split fall back to the *focused* pane — a latent bug avoided. `--current` omits `target_pane_id`.)
- **`pane.send_text`** `{pane_id, text}` → `{type:"ok"}`; **`pane.send_keys`** `{pane_id, keys:[…]}` → `{type:"ok"}`.
- **`pane.read`** `{pane_id, source:"visible"|"recent"|"recent_unwrapped"|"detection", lines, format:"text"|"ansi", strip_ansi:bool}` → `{type:"pane_read", read:{text, truncated, revision, …}}` (text at `result.read.text`).
- **`pane.close`** `{pane_id}`; **`pane.get`** `{pane_id}` → `{type:"pane_info", pane:{…}}`; **`pane.resize`** `{pane_id?, direction, amount?}` → `{type:"pane_resize", resize:{…}}`.
- **`pane.list`** → `{type:"pane_list", panes:[{pane_id, tab_id, workspace_id, focused, …}]}`.
- **`workspace.create`** → `{type:"workspace_created", workspace, root_pane, tab}`; **`tab.create`** `{workspace_id,…}` → `{type:"tab_created", tab, root_pane}`; **`tab.list`** `{workspace_id}` → `{type:"tab_list", tabs:[…]}`; **`workspace.list`** → `{type:"workspace_list", workspaces:[…]}`.
- **No absolute pane focus.** Methods include `pane.focus_direction` (directional), `tab.focus`, `workspace.focus`, but no "focus pane by id". `select-pane -t` is therefore best-effort: focus the pane's tab/workspace (it cannot pin a specific sibling pane). Not load-bearing for the teammate flow, since each verb carries its own `-t` target.

## Risks / Trade-offs

- **Coupling to Claude Code's tmux usage** (verbs/flags can change across versions) → regression test mirroring the observed sequence + D10 trace log; document the validated Claude version.
- **Coupling to herdr's socket API** → thin client isolated behind one module; a smoke test against the live socket; document the validated herdr version; surface protocol/version on connect.
- **id-form ambiguity (`p_N` vs `w<hex>-N`)** → D4 defaults to the documented `w` form; spike `p_N` acceptance early to possibly simplify.
- **Nested teams need per-teammate `TMUX_PANE`** (herdr doesn't auto-set it) → out of scope for MVP; *future mitigation:* the shim can append `TMUX_PANE=%<newpane>` to the `env K=V…` text it sees in the teammate-launch `send-keys`, since it already knows the new pane id.
- **capture-pane range/wrapping fidelity** → map common flags; document gaps; revisit if Claude relies on precise scrollback ranges.
- **Unknown-verb hard-fail could break on a benign unforeseen verb** → accepted trade-off (visibility over silent corruption); the no-op allowlist absorbs the known-benign ones, and D10 makes any hard-fail obvious. (Interactive validation surfaced one such verb, `show-options`/`show -gv focus-events`; Claude tolerates the non-zero exit, treating the option as unset. Now added to the no-op allowlist.)
- **Pane teardown leaks orphans (CONFIRMED §11.2, root cause verified).** herdr pane ids (`w<tab>-N`) are **positional and renumber on close** — closing pane `-2` renumbers the sibling `-3` to `-2`. Claude caches each teammate's pane id at spawn and closes them sequentially, so the second `kill-pane -t %…-N` hits a now-stale index → `pane_not_found`, orphaning that pane; and because teammates are launched by `send-keys` into the pane's shell (not as the pane's exec target), the orphan falls back to a live shell prompt instead of self-closing. Real tmux `%id`s are stable/never-reused, which is what makes the same teardown safe there. `terminal_id` (`term_…`) **is** stable across renumbering, but `pane.get`/`pane.read`/`pane.close` accept only `pane_id`/`p_N`, not `terminal_id`. → *Proper fix:* make the Claude-facing canonical id the stable `terminal_id`, resolving `terminal_id → current pane_id` via `pane.list` on each `-t` target (trades the stateless pure-sigil id layer for one resolve call per verb). Tracked as a follow-up; the happy-path spawn flow works today.

## Migration Plan

- **Install:** ship the Python package + a `herdr-teams` entry point; on first run (or an `install` step) it materializes the private shim dir containing the `tmux` launcher. No writes outside the package's own dir.
- **Use:** inside a herdr pane, run `herdr-teams` in place of `claude`.
- **Rollback:** stop using it / uninstall the package and remove the shim dir. Because nothing global is mutated (no rc files, no herdr config, no `~/.claude` changes), rollback is complete and side-effect-free.

## Open Questions

- ~~**Spike A (id form):**~~ RESOLVED (herdr 0.6.10) — `pane.split`/`send_text`/`read` accept the `p_N` form; bogus ids return `{"code":"pane_not_found"}`. Canonical stays `w<hex>-N` because responses use it. See D4.
- ~~**Spike B (leader resolve):**~~ RESOLVED — launcher resolves via `pane.get($HERDR_PANE_ID)` → `w<hex>-N` + `tab_id` + `workspace_id`; no focus assumption (probe pane reported `focused:false`). See D4.
- ~~**Env prefix contents:**~~ RESOLVED + CONFIRMED interactively (§11.2). Claude's teammate `env K=V…` prefix is `env CLAUDECODE=1 CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1 <claude> --agent-id …` — it sets **neither `TMUX_PANE` nor `TMUX`**. The shim's task-8.2a `TMUX_PANE` injection is therefore correct and load-bearing for any teammate that touches tmux.
- ~~**capture-pane usage:**~~ RESOLVED + CONFIRMED interactively (§11.2). Claude emits only `capture-pane -p -t %<pane>` — no `-S/-E` scrollback ranges, no `-J`. The shim's `-p` → `pane.read` (visible) mapping is exactly right; no range handling needed.

**Constraint — the tmux teammate backend is interactive-TUI-only.** A live-run spike confirmed that in headless `-p` mode, `teammateMode: auto` resolves to the **in-process** backend (`TeamCreate`/`Agent`/`SendMessage`), never calling tmux — and forcing `tmux` mode hits an interactive setup dialog (`tmuxAvailable` → install/use-tmux/cancel) that defaults to cancelled without a TTY. Consequence: (1) `herdr-teams` is inherently an interactive-session tool (correct — it runs inside a herdr pane); (2) the automated test suite drives the **shim** directly with the known tmux sequence (§3.2) rather than trying to capture it from a live Claude; (3) empirical verification of the real Claude→tmux traffic (1.3 confirm, 1.4) happens during interactive validation with the fake-tmux logger on PATH (§11.2).
- **window/session verbs:** OPEN (low risk) — in leader mode Claude stays within the current window (splits only); confirm `new-window`/`new-session` are never hit so their tab/workspace mapping can stay minimal.
