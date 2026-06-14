## MODIFIED Requirements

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
