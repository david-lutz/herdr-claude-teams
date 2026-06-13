## 1. Test harness models terminal_id + renumbering

- [x] 1.1 In `tests/_fake_herdr.py`, attach a stable `terminal_id` (`term_<n>`, monotonic, never reused) to every pane created in `__init__` and `_m_pane_split`, and return it on `pane.get` / `pane.list` pane dicts.
- [x] 1.2 Change `_m_pane_close` to **renumber surviving siblings' positional `pane_id`s** (compact indices within the tab) to mirror herdr 0.6.10, while keeping each pane's `terminal_id` unchanged.
- [x] 1.3 Add a unit test asserting the fake's renumber behavior directly: after closing a middle pane, a survivor's `pane_id` index shifts down but its `terminal_id` is stable.

## 2. Reproduce the teardown leak (RED)

- [x] 2.1 Add a regression test for `tmux-translation` "Sequential teammate teardown closes every pane": spawn leader + two teammates through the shim, capture each emitted `%<id>`, then `kill-pane` the first followed by the second.
- [x] 2.2 Confirm this test **fails today** (second close hits `pane_not_found` / pane orphaned), pinning the bug before any fix.

## 3. Stable-id translation in the shim (GREEN)

- [x] 3.1 In `herdr_teams/ids.py`, make the canonical Claude-facing pane id the pane's `terminal_id`: `to_tmux_pane` emits `%<terminal_id>` (keep the pure sigil helpers I/O-free).
- [x] 3.2 Add a resolver (`resolve_target(target, *, socket) -> pane_id`) that strips the sigil and maps a `terminal_id` to the pane's current `pane_id` via a live `pane.list`; return a sentinel/None when no live pane matches.
- [x] 3.3 Decide the resolver's home so `ids.py` stays free of socket I/O (thin layer used by verb handlers); unit-test it: hit resolves to current `pane_id`, miss returns the not-found sentinel.

## 4. Verb handlers resolve targets and tolerate closed panes

- [x] 4.1 Route every `-t %<id>` handler in `herdr_teams/verbs.py` (`_kill_pane`, `_capture_pane`, `_send_keys`, `_resolve_pane`, `_select_pane`, `_resize_pane`, …) through the resolver before building socket params.
- [x] 4.2 Make `_kill_pane` treat an unresolvable target as a benign success (exit 0, no socket call) per spec; keep non-destructive verbs surfacing a non-zero error on a vanished target.
- [x] 4.3 Fix `_pane_context` so `#{pane_id}` renders the `terminal_id` while `#{pane_index}` still derives from the positional `pane_id`; both fields read from their own source on the pane dict.
- [x] 4.4 Turn the section-2 regression GREEN; add the spec's "kill-pane on a vanished pane is benign" and "read of a vanished pane is an error" scenarios as tests.

## 5. Launcher uses the leader's terminal_id

- [x] 5.1 In `herdr_teams/launcher.py`, derive `TMUX_PANE` in `build_env` from the leader pane's `terminal_id` (from the `pane.get` result) instead of the positional `pane_id`.
- [x] 5.2 Update the launcher test to assert `TMUX_PANE == %<leader-terminal-id>` and that it is independent of focus/renumbering.

## 6. Format-field regression guard

- [x] 6.1 Add a `format`/context test over the full `_pane_context` map proving `#{pane_id}` → `%<terminal_id>` and `#{pane_index}` → positional index, so the two never get crossed.
- [x] 6.2 Verify `split-window -P -F '#{pane_id}'` and `list-panes -F '#{pane_id}'` both emit terminal ids end-to-end against the fake socket.

## 7. Docs and finish

- [x] 7.1 Remove the "Pane teardown can leak on sequential close" bullet from `README.md` Limitations (now fixed), keeping any residual `send-keys`-exec caveat if still accurate.
- [x] 7.2 Run the full suite (`./test`) green; confirm the live smoke path (`HERDR_TEAMS_LIVE=1`) still passes where available.
- [x] 7.3 Final pass: confirm no per-call resolve regressions in hot paths and note the future herdr stable-handle API as the simplification that would drop the extra `pane.list`.
