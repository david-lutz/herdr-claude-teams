## Why

Interactive validation of `herdr-teams` (the agent-teams tmux shim) confirmed a teammate-teardown **orphan-leak bug**, root cause verified against herdr 0.6.10:

- herdr pane ids (`w<tab>-N`) are **positional and renumber on close** — closing pane `-2` renumbers its sibling `-3` to `-2`.
- Claude's agent-teams caches each teammate's pane id at spawn and closes them **sequentially** at teardown. After the first `kill-pane`, the next cached id (`%…-3`) targets a now-renumbered/stale index → herdr returns `pane_not_found` → that pane is **orphaned**.
- Because teammates are launched by `send-keys` into the pane's shell (not as the pane's exec target), an orphaned pane falls back to a live shell prompt instead of self-closing.

Real tmux `%id`s are stable and never reused, which is what makes the identical teardown safe there. The shim must provide that same stability. `terminal_id` (`term_…`) **is** stable across renumbering — but `pane.get`/`pane.read`/`pane.close` accept only `pane_id`/`p_N`, not `terminal_id`.

This is a reliability defect (leaked panes per team teardown). The MVP `herdr-teams` change ships the working happy path with this documented as a known limitation; this change fixes the root cause.

## What Changes

- Make the **Claude-facing canonical pane id the stable `terminal_id`** instead of the positional `pane_id`: the shim emits `%<terminal_id>` for `#{pane_id}` (and `split-window -P`, `list-panes -F`), and the launcher derives `TMUX_PANE` from the leader's `terminal_id`.
- On every verb that carries a `-t %<id>` target, **resolve `terminal_id → current pane_id` via `pane.list`** before the socket call, so renumbering can't strand a cached id. (Trades the stateless pure-sigil id layer for one resolve call per verb — acceptable at agent-teams call volume.)
- Update the fake herdr socket and tests to model `terminal_id` stability and renumbering, including a regression that reproduces the sequential-teardown leak and proves it is fixed.

Out of scope: changing how Claude launches teammates (we don't control the `send-keys` exec model); upstream herdr changes (a stable pane handle in herdr would let us drop the per-call resolve — note as a future simplification).

## Capabilities

### New Capabilities
<!-- None. -->

### Modified Capabilities
- `tmux-translation`: the id-translation requirement changes — canonical Claude-facing id becomes the stable `terminal_id` with per-call `terminal_id → pane_id` resolution (was: pure sigil map over the positional `pane_id`).
- `teams-launcher`: the leader's `TMUX_PANE` is derived from the leader pane's `terminal_id` rather than its positional `pane_id`.

## Impact

- **Depends on** the `herdr-teams` change being archived first (so its `tmux-translation` / `teams-launcher` specs live in `openspec/specs/` for delta editing).
- **Code:** `herdr_teams/ids.py` (canonical form + resolver), verb handlers' target resolution in `herdr_teams/verbs.py`, `herdr_teams/launcher.py` (leader id), the test fake socket, and new teardown regression tests.
- **Performance:** one extra `pane.list` round-trip per targeted verb. Low volume; negligible. A future herdr stable-handle API would remove it.
- **Risk:** `pane.list` resolution must handle a `terminal_id` that no longer exists (already-closed pane) gracefully — `kill-pane` on a vanished pane should be a benign success, not a hard error.
