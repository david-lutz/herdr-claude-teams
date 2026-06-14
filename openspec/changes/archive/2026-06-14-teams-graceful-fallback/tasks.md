## 1. Tests First

- [x] 1.1 Rename `test_guard_refuses_outside_herdr` → `test_fallback_execs_claude_outside_herdr` and update it to assert the fallback exec is called with `("claude", ["claude"])` and the original unmodified environment, and that the return value is not an error code
- [x] 1.2 Add a test `test_fallback_passes_argv_through` — outside herdr, non-empty argv is forwarded unchanged to the fallback exec
- [x] 1.3 Add a test `test_fallback_does_not_modify_env` — outside herdr, the env dict passed to the fallback exec equals the original `os.environ` snapshot (no TMUX_PANE, TMUX, etc.)

## 2. Implementation

- [x] 2.1 Add `_exec_plain` parameter to `launcher.main()` (defaults to `os.execvp`), mirroring the existing `_exec` pattern
- [x] 2.2 Replace the `return 2` non-herdr branch in `launcher.main()` with `_exec_plain("claude", ["claude", *argv])` followed by `return 127` (unreachable sentinel, matching the existing pattern)
- [x] 2.3 Run the full test suite and confirm all tests pass

## 3. Spec Update

- [x] 3.1 Sync delta spec to `openspec/specs/teams-launcher/spec.md` by running `/opsx:sync-specs` (or manually apply the MODIFIED requirement — replace the "Invoked outside herdr" scenario with the four new scenarios from the delta spec)
