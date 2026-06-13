## MODIFIED Requirements

### Requirement: Launcher fakes a tmux environment for the leader

The launcher SHALL export, into the `claude` process environment only, a `TMUX_PANE` of the form `%<leader-terminal-id>` and a `TMUX` value of the form `<socket-path>,<pid>,<session>`, so that Claude's `teammateMode: auto` resolves to the tmux backend. The leader pane SHALL be resolved by calling `pane.get` with `HERDR_PANE_ID` (the per-pane id herdr injects), and the leader's **stable `terminal_id`** from that result SHALL be used as the `TMUX_PANE` identity — independent of which pane is focused and stable across pane renumbering.

#### Scenario: tmux env is exported before exec
- **WHEN** the launcher has resolved the leader pane
- **THEN** `TMUX_PANE` is set to the leader's `terminal_id` prefixed with `%`
- **AND** `TMUX` is set to `<HERDR_SOCKET_PATH>,<launcher-pid>,<session-token>`
- **AND** both values are present in the environment handed to `claude`

#### Scenario: Leader pane resolved from HERDR_PANE_ID
- **WHEN** the launcher calls `pane.get` with `HERDR_PANE_ID`
- **THEN** the leader's stable `terminal_id` from the result is used for `TMUX_PANE`
- **AND** the result does not depend on the focused pane
