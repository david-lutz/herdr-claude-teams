# tmux Translation

## Purpose

The `tmux` shim translates the tmux commands Claude Code's agent-teams emits into herdr socket-API calls (newline-delimited JSON-RPC over `HERDR_SOCKET_PATH`), so teammates spawn as native herdr panes. It parses tmux arguments with per-verb flag semantics, maps herdr ids to/from tmux sigil ids, renders tmux `#{...}` format strings, and exits with tmux-shaped status codes.

## Requirements

### Requirement: Per-verb argument parsing

The shim SHALL parse tmux-style arguments using flag semantics that depend on the verb being invoked, distinguishing flags that take a value from boolean flags, and SHALL expand clustered single-character flags. In particular, `-l` SHALL be treated as a value flag (a size) for `split-window` and as a boolean flag (literal) for `send-keys`.

#### Scenario: `-l` is a size for split-window
- **WHEN** the shim parses `split-window -t %p -h -l 70% -P -F '#{pane_id}'`
- **THEN** `70%` is bound to `-l` as the split size
- **AND** `70%` is not interpreted as positional text or a separate verb

#### Scenario: `-l` is literal for send-keys
- **WHEN** the shim parses `send-keys -t %p -l -- "cd /x && claude"`
- **THEN** `-l` is recognized as the literal switch
- **AND** `cd /x && claude` is the literal payload, with `--` ending flag parsing

#### Scenario: Clustered single-character flags are expanded
- **WHEN** the shim parses a verb invoked with clustered flags such as `-vP`
- **THEN** the parser treats it as the separate flags `-v` and `-P`

### Requirement: tmux/herdr id translation

The shim SHALL present herdr ids to Claude as tmux-style sigil ids — `%` for panes, `@` for windows, `$` for sessions — and SHALL strip the sigil to recover the herdr id when Claude supplies an id as a target. Translation SHALL be deterministic and require no persisted state across invocations.

#### Scenario: Pane id is emitted with a sigil
- **WHEN** the shim outputs a herdr pane id `w<hex>-N` for a `#{pane_id}` field
- **THEN** the emitted value is `%w<hex>-N`

#### Scenario: Sigil target is resolved back to a herdr id
- **WHEN** Claude targets `-t %w<hex>-N`
- **THEN** the shim resolves the target to herdr pane id `w<hex>-N` for the socket call

#### Scenario: Round-trip stability
- **WHEN** an id the shim previously emitted is supplied back as a target in a later, separate invocation
- **THEN** it resolves to the same herdr pane without any saved mapping file

### Requirement: split-window creates a herdr pane and prints its id

The shim SHALL translate `split-window` into `pane.split` on the target pane (passed as `target_pane_id`), using the direction implied by `-h`/`-v` (`right`/`down`) and the size from `-l` when present, and SHALL print the new pane's sigil id to stdout when `-P -F '#{pane_id}'` is requested. The originally focused (leader) pane SHALL remain focused.

#### Scenario: Horizontal split prints the new pane id
- **WHEN** the shim handles `split-window -t %leader -h -l 70% -P -F '#{pane_id}'`
- **THEN** it calls `pane.split` with direction `right` targeting the leader pane
- **AND** it prints `%<new-pane-id>` to stdout
- **AND** the leader pane remains focused afterward

#### Scenario: Vertical split maps to direction down
- **WHEN** the shim handles `split-window -t %p -v -P -F '#{pane_id}'`
- **THEN** it calls `pane.split` with direction `down`

### Requirement: send-keys delivers literal text and translated keys

The shim SHALL translate `send-keys`. With `-l`, the payload SHALL be delivered verbatim to the target pane (no Enter). Without `-l`, each key token SHALL be translated through a key map covering at least `Enter`/`C-m`, `Tab`/`C-i`, `Space`, `BSpace`, `Escape`/`C-[`, `C-c`, `C-d`, `C-z`, `C-l`, and the translated bytes delivered to the target pane.

#### Scenario: Literal payload is sent verbatim
- **WHEN** the shim handles `send-keys -t %p -l -- "cd /x && env A=1 claude"`
- **THEN** the exact text `cd /x && env A=1 claude` is delivered to pane `%p`
- **AND** no Enter/newline is appended

#### Scenario: Named keys are translated
- **WHEN** the shim handles `send-keys -t %p Enter`
- **THEN** a carriage return is delivered to pane `%p`

#### Scenario: Key map is total over the supported set
- **WHEN** any token from the supported key set is sent without `-l`
- **THEN** it maps to its defined byte sequence
- **AND** no supported token is delivered as its literal name

### Requirement: Teammate launch receives its own TMUX_PANE

Because herdr does not auto-inject `TMUX_PANE` into a pane's process the way tmux does (confirmed: Claude's teammate `env` prefix sets neither `TMUX_PANE` nor `TMUX`), the shim SHALL ensure a teammate launched through the teammate-launch `send-keys` receives `TMUX_PANE` set to its own pane. When a `send-keys` literal payload is a teammate-launch command — an `env`-prefixed command line delivered to a target pane — the shim SHALL inject `TMUX_PANE=%<target-pane>` into that command's environment assignments. The shim SHALL NOT inject into `send-keys` payloads that are not teammate-launch commands.

#### Scenario: TMUX_PANE is injected into the teammate launch
- **WHEN** the shim handles `send-keys -t %p -l -- "cd /x && env A=1 <claude> <args>"`
- **THEN** the payload delivered to pane `%p` includes `TMUX_PANE=%p` among its `env` assignments
- **AND** the rest of the command line is preserved unchanged

#### Scenario: Non-launch payloads are not rewritten
- **WHEN** the shim handles a `send-keys -l` payload that is not an `env`-prefixed launch command (e.g. ordinary input text)
- **THEN** the payload is delivered verbatim with no `TMUX_PANE` injected

### Requirement: capture-pane returns pane contents on stdout

The shim SHALL translate `capture-pane -p` into a `pane.read` of the target pane and write the captured text to stdout. Visible capture SHALL map to the visible source. (Claude's agent-teams emits only `capture-pane -p -t <pane>`; scrollback-range and join flags are not used.)

#### Scenario: Print visible pane contents
- **WHEN** the shim handles `capture-pane -t %p -p`
- **THEN** it calls `pane.read` for pane `%p` with the visible source
- **AND** writes the returned text to stdout

### Requirement: display-message renders tmux format fields

The shim SHALL render `display-message -p <format>` by substituting the tmux `#{...}` fields it supports — at least `#{pane_id}`, `#{session_name}`, and `#{window_index}` — and writing the result to stdout. Unsupported fields SHALL render as empty strings rather than causing an error.

#### Scenario: Window target format is rendered
- **WHEN** the shim handles `display-message -t %p -p '#{session_name}:#{window_index}'`
- **THEN** it writes `<session_name>:<window_index>` for the target pane's window to stdout

#### Scenario: Unknown field renders empty
- **WHEN** a format references a `#{...}` field the shim does not support
- **THEN** that field renders as an empty string and no error is raised

### Requirement: list verbs enumerate panes and windows

The shim SHALL translate `list-panes` into `pane.list` and `list-windows` into `tab.list`, rendering each line per the requested `-F` format, one entry per line.

#### Scenario: list-panes prints one sigil id per line
- **WHEN** the shim handles `list-panes -t <window> -F '#{pane_id}'`
- **THEN** it prints each pane's `%<pane-id>` on its own line, in pane order

### Requirement: navigation and lifecycle verbs map to herdr operations

The shim SHALL translate the following verbs to herdr socket operations: `select-pane`→best-effort focus of the pane's tab (herdr exposes no absolute pane focus), `select-window`→tab focus, `kill-pane`→pane close, `kill-window`→tab close, `resize-pane`→pane resize, `rename-window`→tab rename, `new-window`→tab create, `new-session`→workspace create, and `has-session`→a workspace existence check.

#### Scenario: kill-pane closes the herdr pane
- **WHEN** the shim handles `kill-pane -t %p`
- **THEN** it calls `pane.close` for pane `%p`

#### Scenario: select-pane focuses the pane's tab (best-effort)
- **WHEN** the shim handles `select-pane -t %p` (without cosmetic `-P`/`-T`)
- **THEN** it focuses the tab containing pane `%p` via `tab.focus`
- **AND** exits zero (herdr has no absolute pane-focus operation to pin the specific pane)

### Requirement: cosmetic and option verbs are accepted as no-ops

The shim SHALL accept an allowlist of cosmetic/option verbs that have no herdr equivalent — at least `select-layout`, `set-option`/`set`, `set-window-option`/`setw`, `show-options`/`show`, `show-window-options`/`showw`, `source-file`, `refresh-client`, `attach-session`, `detach-client`, and `select-pane` invoked only with `-P`/`-T` (border/title) — and SHALL exit zero without making a state-changing socket call.

#### Scenario: select-layout is a no-op success
- **WHEN** the shim handles `select-layout -t <window> main-vertical`
- **THEN** it exits zero
- **AND** makes no state-changing socket call

#### Scenario: Allowlist is classified as no-ops over the set
- **WHEN** each verb in the cosmetic/option allowlist is invoked
- **THEN** every one exits zero as a no-op
- **AND** no verb outside the allowlist is treated as a no-op

### Requirement: tmux-shaped exit codes and error output

The shim SHALL exit zero on success (including no-op verbs) and exit non-zero with a short tmux-style message on stderr when a socket call fails or an unsupported verb is invoked. Unsupported verbs SHALL hard-fail rather than silently succeed.

#### Scenario: Socket failure surfaces as non-zero exit
- **WHEN** a translated socket call returns an error
- **THEN** the shim exits non-zero
- **AND** writes a diagnostic message to stderr

#### Scenario: Unsupported verb hard-fails
- **WHEN** the shim is invoked with a verb that is neither translated nor on the no-op allowlist
- **THEN** the shim exits non-zero with a message naming the unsupported verb

### Requirement: The teammate-launch sequence completes end to end

The shim SHALL support the full tmux sequence Claude's agent-teams emits to spawn a teammate, such that the sequence completes successfully against a herdr socket and yields a teammate pane.

#### Scenario: Full teammate flow against a fake herdr socket
- **WHEN** the sequence `display-message -p '#{session_name}:#{window_index}'`, `split-window -t %leader -h -l 70% -P -F '#{pane_id}'`, `select-layout main-vertical`, `resize-pane -t %leader -x 30%`, `list-panes -t <window> -F '#{pane_id}'` is run through the shim against a fake herdr socket
- **THEN** every command exits zero
- **AND** `split-window` prints the new pane's `%<id>`
- **AND** `list-panes` prints the leader and the new pane ids, one per line
- **AND** the leader pane remains focused
