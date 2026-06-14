## Why

`herdr-claude-teams` currently exits with an error when invoked outside a herdr pane, making it impossible to use as a transparent drop-in wrapper for `claude` — e.g. in shell aliases, `$PATH`-based substitutions, or scripts that run in both herdr and non-herdr contexts. Falling back to a plain `claude` exec when the herdr environment is absent removes that friction with no downside.

## What Changes

- When `HERDR_ENV` or `HERDR_SOCKET_PATH` are absent (not in a herdr pane), `herdr-claude-teams` SHALL exec `claude` with all arguments unchanged and the environment unmodified, instead of exiting non-zero.
- The diagnostic error message for the non-herdr case is removed (no message printed).
- All herdr-specific setup (pane resolution, fake tmux env, shim, agent-teams flag) still only runs inside a herdr pane.

## Capabilities

### New Capabilities

*(none)*

### Modified Capabilities

- `teams-launcher`: The "Launcher requires a herdr pane environment" requirement changes — instead of exiting non-zero outside herdr, the launcher falls back to exec'ing `claude` unmodified.

## Impact

- `herdr_claude_teams/launcher.py` — the `main()` function's non-herdr branch changes from `return 2` to `os.execvp("claude", ["claude", *argv])`.
- `openspec/specs/teams-launcher/spec.md` — the "Invoked outside herdr" scenario needs updating.
- Tests for the non-herdr path need to verify the fallback exec rather than the error exit.
