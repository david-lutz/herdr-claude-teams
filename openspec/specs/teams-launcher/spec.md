# Teams Launcher

## Purpose

The `herdr-claude-teams` launcher prepares a herdr pane to run Claude Code's agent-teams feature: it verifies it is running inside herdr, fakes a tmux environment for the leader (so `teammateMode: auto` selects the tmux backend), enables agent-teams, installs the `tmux` shim ahead of any real tmux on `PATH`, and execs `claude`. It mutates only the exec'd `claude` process environment.

## Requirements

### Requirement: Launcher requires a herdr pane environment

The `herdr-claude-teams` launcher operates in two modes based on the execution environment. Inside a herdr pane (detected by `HERDR_ENV=1` together with a non-empty `HERDR_SOCKET_PATH`), it configures the full herdr environment and execs `claude`. Outside a herdr pane, it SHALL exec `claude` directly with all arguments unchanged and the environment unmodified — no error, no diagnostic message.

#### Scenario: Invoked inside a herdr pane

- **WHEN** `herdr-claude-teams` runs with `HERDR_ENV=1` and a reachable `HERDR_SOCKET_PATH`
- **THEN** the launcher proceeds to configure the environment and exec `claude`

#### Scenario: Invoked outside herdr — graceful fallback

- **WHEN** `herdr-claude-teams` runs with `HERDR_ENV` unset, or `HERDR_SOCKET_PATH` empty/unset
- **THEN** the launcher execs `claude` with all arguments forwarded and the environment unchanged
- **AND** the launcher exits with zero or the exit status of `claude`, not a launcher-specific error code
- **AND** no diagnostic message is printed to stderr

#### Scenario: Outside-herdr fallback passes argv through

- **WHEN** `herdr-claude-teams --version foo bar` is run outside a herdr pane
- **THEN** `claude` is exec'd with arguments `--version foo bar`

#### Scenario: Outside-herdr fallback does not modify environment

- **WHEN** `herdr-claude-teams` runs outside a herdr pane
- **THEN** `TMUX_PANE`, `TMUX`, `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS`, and `PATH` are NOT modified in the environment handed to `claude`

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

### Requirement: Launcher enables agent-teams and installs the shim on PATH

The launcher SHALL set `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1` and SHALL prepend a private shim directory — containing an executable named `tmux` — to `PATH`, so that Claude's `tmux` invocations resolve to the shim before any real `tmux`.

#### Scenario: agent-teams flag is set
- **WHEN** the launcher configures the environment
- **THEN** `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1` is present in the environment handed to `claude`

#### Scenario: shim precedes real tmux on PATH
- **WHEN** the launcher configures `PATH`
- **THEN** the shim directory is the first entry on `PATH`
- **AND** resolving `tmux` against that `PATH` yields the shim's `tmux`, not any system `tmux`

### Requirement: Launcher execs claude with passthrough arguments

The launcher SHALL replace its own process with `claude`, forwarding all of its own command-line arguments unchanged, so that flags such as `--version` or a starting prompt behave exactly as they would for a direct `claude` invocation.

#### Scenario: Arguments are forwarded
- **WHEN** `herdr-claude-teams --version foo bar` is run inside a herdr pane
- **THEN** `claude` is exec'd with arguments `--version foo bar`

#### Scenario: Exit status comes from claude
- **WHEN** the exec'd `claude` process exits with a given status
- **THEN** the `herdr-claude-teams` process exits with that same status

### Requirement: Launcher does not configure teammate panes

The launcher SHALL configure the leader environment only. It SHALL NOT modify shell startup files, herdr configuration, or any teammate pane's environment, relying on Claude to deliver each teammate's environment via its own command-line `env` prefix.

#### Scenario: No global state is mutated
- **WHEN** the launcher runs to completion
- **THEN** no shell rc file, herdr config file, or `~/.claude` file has been written or modified
- **AND** the only environment changes are scoped to the exec'd `claude` process
