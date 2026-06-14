## Context

`herdr-claude-teams` is a thin launcher that wraps `claude` with herdr-specific env setup (fake tmux env, agent-teams flag, shim on PATH). Currently `launcher.main()` returns exit code 2 with a diagnostic message when the herdr environment signals are absent (`HERDR_ENV=1` and `HERDR_SOCKET_PATH`). This hard failure prevents using `herdr-claude-teams` as a transparent alias or PATH-level substitute for `claude` in mixed environments.

The change is entirely contained to `launcher.py` — one branch in `main()`. The spec at `openspec/specs/teams-launcher/spec.md` needs its "outside herdr" scenario updated.

## Goals / Non-Goals

**Goals:**
- When not in a herdr pane, exec `claude` with argv unchanged and environment unmodified.
- No diagnostic message printed in the fallback path.
- Existing in-herdr behavior is unchanged.

**Non-Goals:**
- No retry, no partial env injection, no logging on the fallback path.
- No change to behavior when herdr env is present but the socket is unreachable (that is a separate error path, unchanged).

## Decisions

### D1: Use `os.execvp` (not `os.execvpe`) for the fallback

In the herdr path, `build_env` constructs a mutated environment and `_exec` receives it explicitly (`os.execvpe`). For the fallback, the environment is passed through unchanged — `os.execvp` inherits the calling process environment directly and is the correct call. This also means the `_exec` test double used in existing tests is not involved; the fallback needs its own injectable hook if we want to unit-test it.

**Alternative considered:** Reuse `_exec` with `dict(os.environ)` passed explicitly. Rejected because it would contaminate the fallback path with a copy operation and makes the intent less clear; `execvp` is the natural call for "inherit env as-is".

### D2: No message on fallback

Printing a notice ("not in herdr, running plain claude") would be surprising to callers using `herdr-claude-teams` as a transparent alias. Silent fallback is the right UX here — the tool behaves like `claude` from the caller's perspective.

**Alternative considered:** Print to stderr. Rejected — it would break scripts that capture stderr, and the fallback is expected/benign.

### D3: Socket resolution errors remain fatal

If `HERDR_ENV=1` and `HERDR_SOCKET_PATH` is set but `pane.get` fails, the launcher still exits non-zero. Only the "not in herdr at all" case gets the graceful fallback. This preserves the diagnostic value of the socket error.

## Risks / Trade-offs

- [Risk] Silent fallback could mask misconfiguration (e.g., forgotten herdr env). → Acceptable: the user explicitly opted into using this tool; if herdr is missing, running plain `claude` is the least-surprise outcome.
- [Risk] `_exec` injection in tests doesn't cover the `execvp` fallback. → Mitigation: add a separate `_exec_plain` parameter to `main()` (defaulting to `os.execvp`) for testability, mirroring the existing `_exec` pattern.

## Migration Plan

1. Update `launcher.main()`: replace the `return 2` branch with `_exec_plain("claude", ["claude", *argv])`.
2. Update `openspec/specs/teams-launcher/spec.md`: revise the "Invoked outside herdr" scenario.
3. Update `tests/test_launcher.py`: replace `test_guard_refuses_outside_herdr` to assert the fallback exec is called with the correct args and the unmodified environment.

Rollback: revert the single branch in `launcher.py`. No data migration, no infra change.

## Open Questions

*(none)*
