## Context

`herdr-teams` is a `tmux`-shaped shim: Claude's agent-teams backend runs real
`tmux` verbs (`split-window`, `send-keys`, `kill-pane`, …), which the shim
translates into herdr JSON-RPC calls. Today the id layer (`herdr_teams/ids.py`)
is a **pure sigil map** (design D4): the Claude-facing `%<id>` is just herdr's
`pane_id` (`w<tab>-N`) with a `%` prepended, and a supplied `-t %…` target is the
same string with the sigil stripped.

herdr's `pane_id` is **positional**: `N` is a pane index within the tab, and herdr
**renumbers siblings when a pane closes**. Claude caches each teammate's pane id
at spawn and closes panes **sequentially** at teardown, so the first `kill-pane`
shifts the indices of the rest; the next cached `%…-N` then resolves to a stale
index and herdr returns `pane_not_found`. The pane is never closed, and because
teammates are launched by `send-keys` into the pane's shell (not as the pane's
exec target), the orphan drops to a live shell prompt instead of self-closing.
This was reproduced live against herdr 0.6.10 and is currently documented in the
README as a known limitation.

herdr also exposes a **`terminal_id`** (`term_…`) on each pane that is stable
across renumbering. But the state-changing/read methods (`pane.get`,
`pane.read`, `pane.close`, `pane.send_text`, …) key off `pane_id` only — they do
not accept `terminal_id`. `pane.list` is the one call that returns both, so it is
the bridge between the stable id and the current positional id.

## Goals / Non-Goals

**Goals:**
- Make the Claude-facing canonical pane id **stable across renumbering**, so a
  cached `%<id>` never strands at teardown.
- Keep the shim **stateless** (no persisted id map) — consistent with design D4.
- Reproduce the sequential-teardown leak in the hermetic test harness, then prove
  it fixed, treating the filter "which panes survive teardown" as an assertion
  over the whole set, not a single `kill-pane` success.
- Make `kill-pane` on an already-gone pane a **benign success** (idempotent
  teardown), not a hard error.

**Non-Goals:**
- Changing how Claude launches teammates (we don't control the `send-keys` exec
  model; panes still won't self-close on agent exit).
- Upstream herdr changes. A stable pane handle accepted directly by
  `pane.get/close/read` would let us drop the per-call resolve; that is a future
  simplification, noted but out of scope.
- New tmux verbs or capabilities.

## Decisions

### D1 — Canonical Claude-facing id becomes `terminal_id`
The shim emits `%<terminal_id>` wherever it renders `#{pane_id}` (`split-window
-P`, `list-panes -F`, `display-message`), and the launcher derives the leader's
`TMUX_PANE` from the leader pane's `terminal_id`. Claude therefore only ever
holds stable ids; renumbering becomes invisible to it.

*Alternatives considered:*
- *Keep `pane_id`, make herdr stable* — rejected; we don't control herdr 0.6.10.
- *Client-side persisted `terminal_id ↔ pane_id` map* — rejected; reintroduces
  state (violates D4) and a cached map goes stale on renumber, which is the very
  failure we're removing.

### D2 — Resolve `terminal_id → current pane_id` per verb, at call time
Every handler that carries a `-t %<id>` target resolves it through a fresh
`pane.list` immediately before the socket call, mapping the stable
`terminal_id` to the pane's *current* `pane_id`, then issues the existing call
(`pane.close`, `pane.read`, …) with that `pane_id`. Resolution reads live state,
so renumbering between spawn and teardown cannot strand a target.

*Alternatives considered:*
- *Cache the resolution* — rejected; identical to what Claude already does and
  what breaks.
- *Dedicated `pane.resolve`/`terminal_id`-accepting RPC* — does not exist in
  herdr 0.6.10; would be the cleaner path if upstream adds it.

*Trade-off:* one extra `pane.list` round-trip per targeted verb. At agent-teams
call volume this is negligible; flagged in Risks.

### D3 — Resolution miss is benign for close, an error otherwise
If a `terminal_id` resolves to no current pane, `kill-pane` treats it as
already-closed and returns exit 0 (teardown is idempotent — Claude may legitimately
close a pane that herdr already reaped). For read/get/send/resize, a miss is a
genuine `pane_not_found`-shaped error, because the target really is gone.

### D4 — Keep the positional `pane_id` available alongside the stable id
`_pane_context` still derives `#{pane_index}` from the positional `pane_id`
(`pane_id.rsplit("-")[-1]`) while `#{pane_id}` now renders the `terminal_id`. The
pane dict from herdr carries both fields, so the context builder reads each from
its own source; the sigil helpers in `ids.py` stay pure and unchanged for the
`%`/`@`/`$` prefixing.

### D5 — Where resolution lives
The pure sigil functions remain in `ids.py`. The new `terminal_id → pane_id`
resolution requires a socket call, so it lives in a thin resolver used by the
verb handlers (a `resolve_target(target, *, socket) -> pane_id` helper), keeping
`ids.py` free of I/O. The handlers already call `ids.from_tmux_target`; they gain
one resolution step before building params.

### D6 — Test fake must model stability *and* renumbering
The hermetic fake (`tests/_fake_herdr.py`) currently assigns monotonic
`pane_id`s and never renumbers on close, so it cannot reproduce the bug. It will:
(a) attach a stable `terminal_id` to every pane and return it from `pane.list`,
(b) **renumber sibling `pane_id`s on `pane.close`** to mirror herdr 0.6.10, and
(c) gain a regression test that spawns a leader + two teammates, captures their
`terminal_id`s, closes the first, and asserts the second still closes cleanly —
i.e. the whole teammate set is gone after teardown, with no `pane_not_found`.

## Risks / Trade-offs

- **Extra `pane.list` per targeted verb** → low volume at agent-teams cadence;
  negligible. A future herdr stable-handle API removes it entirely (D2 alt).
- **`pane.list` snapshot races under concurrency** (pane closes between resolve
  and call) → mitigated by D3: resolve immediately before the call, and treat a
  close on a vanished pane as benign success.
- **`terminal_id` field name/format assumption** (`term_…`) → must be verified
  against live herdr 0.6.10 before coding (see Open Questions); the fake should
  mirror whatever the real field is named.
- **Format-field regressions** — `#{pane_index}` and friends must keep reading the
  positional `pane_id` while `#{pane_id}` flips to `terminal_id` (D4). A format
  test over the full context map guards this.

## Migration Plan

1. **Prerequisite:** the `herdr-teams` change is archived first, so its
   `tmux-translation` / `teams-launcher` specs live in `openspec/specs/` and this
   change can edit them as deltas.
2. Land the fake-socket model changes (terminal_id + renumber-on-close) and the
   failing teardown regression first (reproduce the leak), then the shim changes
   to make it pass — strict TDD.
3. **Rollback:** revert to the pure-sigil id map; the README known-limitation
   note stays accurate, so there is no doc drift to undo.

## Open Questions

- Exact herdr 0.6.10 field name and value format for the stable id
  (`terminal_id` vs `term_id`; `term_` prefix?) — verify against a live socket
  before implementing.
- Is `terminal_id` guaranteed **never reused** (not just stable while alive)? If
  herdr can recycle a `term_…` after close, D3's benign-miss handling needs a
  recency guard. *(Curiosity poke — confirm with herdr maintainers / live probe.)*
- Should `list-panes -F #{pane_id}` over many panes resolve once (it already has
  the full `pane.list`) rather than re-listing per row? Likely yes — the list
  handlers already hold the snapshot, so resolution there is free.
