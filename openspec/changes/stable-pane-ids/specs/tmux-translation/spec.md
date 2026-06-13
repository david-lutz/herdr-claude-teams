## MODIFIED Requirements

### Requirement: tmux/herdr id translation

The shim SHALL present herdr panes to Claude using each pane's **stable `terminal_id`** as the canonical pane identity, emitted as a tmux-style sigil id — `%` for panes, `@` for windows, `$` for sessions. When Claude supplies a `%<terminal_id>` pane target, the shim SHALL strip the sigil and resolve the `terminal_id` to the pane's **current** herdr `pane_id` via a live `pane.list` lookup immediately before the socket call. Translation SHALL be deterministic, SHALL require no persisted state across invocations, and SHALL remain correct across herdr pane renumbering: closing one pane MUST NOT strand a previously emitted id for any surviving pane.

#### Scenario: Pane id is emitted as the stable terminal id
- **WHEN** the shim outputs a pane for a `#{pane_id}` field
- **THEN** the emitted value is `%<terminal_id>` for that pane
- **AND** the value is unchanged after a sibling pane is closed

#### Scenario: Sigil target is resolved to the current pane id
- **WHEN** Claude targets `-t %<terminal_id>`
- **THEN** the shim resolves it via `pane.list` to that pane's current herdr `pane_id`
- **AND** issues the socket call against the current `pane_id`

#### Scenario: Resolution is stable across renumbering
- **WHEN** a pane id the shim previously emitted is supplied back as a target after a sibling pane has been closed (renumbering the survivors' positional `pane_id`s)
- **THEN** it resolves to the same pane it originally identified
- **AND** no saved mapping file is used

## ADDED Requirements

### Requirement: Targeted verbs tolerate an already-closed pane on close

Because team teardown may target a pane herdr has already reaped, the shim SHALL treat a `kill-pane` whose target no longer resolves to a live pane as an idempotent success — exit zero with no error. For non-destructive targeted verbs (`capture-pane`, `display-message`, `select-pane`, `send-keys`, `resize-pane`), an unresolvable target SHALL surface as a non-zero error, because the pane is genuinely gone.

#### Scenario: kill-pane on a vanished pane is a benign success
- **WHEN** the shim handles `kill-pane -t %<terminal_id>` for a pane that no longer exists
- **THEN** it exits zero
- **AND** raises no error and makes no failing socket call

#### Scenario: Read of a vanished pane is an error
- **WHEN** the shim handles `capture-pane -p -t %<terminal_id>` for a pane that no longer exists
- **THEN** it exits non-zero
- **AND** writes a diagnostic message to stderr

### Requirement: Sequential teammate teardown closes every pane

When Claude closes multiple teammate panes in sequence using the ids the shim previously emitted, every targeted pane SHALL be closed, regardless of herdr renumbering between closes. No surviving teammate pane SHALL be left orphaned because an earlier close renumbered the positional ids.

#### Scenario: Closing the first teammate does not strand the second
- **WHEN** a leader plus two teammate panes exist, the shim emitted each teammate's `%<terminal_id>`, and the shim then handles `kill-pane` for the first teammate followed by `kill-pane` for the second
- **THEN** both teammate panes are closed
- **AND** neither close fails with `pane_not_found`
- **AND** only the leader pane remains
