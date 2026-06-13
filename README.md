# herdr-teams

Run Claude Code's experimental **agent-teams** feature inside
[herdr](https://github.com/ogulcancelik/herdr) — teammates spawn as native herdr
panes instead of tmux panes, with herdr's sidebar metadata, agent-state, and
notifications.

It works by putting a tiny `tmux` shim on `PATH`: Claude's agent-teams drives
teammates by shelling out to `tmux`, and the shim translates those tmux commands
into herdr socket-API calls. No real tmux is involved.

## Requirements

- macOS with **herdr** running (validated against herdr 0.6.10)
- **Claude Code** (validated against 2.1.174)
- Python ≥ 3.11 and [`uv`](https://docs.astral.sh/uv/) to install

## Install

```sh
uv tool install .          # from a clone of this repo
# or: uv tool install git+https://github.com/<you>/herdr-teams
```

This puts `herdr-teams` on your `PATH`.

## Usage

Inside a herdr pane, run `herdr-teams` **in place of `claude`** — all arguments
pass through:

```sh
herdr-teams                 # like `claude`
herdr-teams --resume        # args are forwarded unchanged
```

The launcher detects the herdr pane (via `HERDR_ENV` / `HERDR_SOCKET_PATH` /
`HERDR_PANE_ID`), fakes a tmux environment, enables agent-teams, installs the
shim, and execs `claude`. When Claude spawns a teammate it appears as a herdr
split. (Agent-teams is interactive-only; this has no effect in `claude -p`
headless mode, which uses in-process teammates.)

## How it works

```
herdr pane (you run herdr-teams)
  └─ exports TMUX/TMUX_PANE from HERDR_*, CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1,
     prepends a shim dir to PATH, execs claude
        claude → `tmux split-window …`, `send-keys …`, `capture-pane …`
              → shim `tmux` → JSON-RPC → herdr socket (pane.split / send_text / read …)
```

The teammate's own environment is delivered by Claude as an `env K=V…` prefix on
the command it types into the new pane; the shim additionally injects
`TMUX_PANE` (which real tmux would supply but herdr does not).

## Limitations

- **Interactive only** — the tmux teammate backend is gated to the herdr TUI; it
  is not exercised by `claude -p`.
- **One level of teammates** (MVP). Deeply nested teams are untested.
- **`capture-pane`** maps to `pane.read` (visible / recent); exact scrollback-range
  fidelity is provisional.
- **`select-pane`** is best-effort (focuses the pane's tab — herdr has no absolute
  pane focus).
- **Pane teardown can leak on sequential close.** herdr pane ids (`w<tab>-N`) are
  *positional* — closing one pane compacts the indices of its siblings. Claude's
  team teardown caches each teammate's pane id at spawn and closes panes in
  sequence, so closing the first pane renumbers the others; a later
  `kill-pane -t %…-N` then targets a now-stale index and fails with
  `pane_not_found`, orphaning that pane. Because teammates are launched by
  `send-keys` into the pane's shell (not as the pane's exec target), the orphan
  falls back to a live shell prompt instead of self-closing on agent exit.
  Real tmux `%id`s are stable/never-reused, which is what makes the same teardown
  safe there. Fixing it needs a stable pane handle from herdr (or an
  exec-launch model so panes self-close); the shim's `ids` translation is a pure
  sigil map and faithfully forwards whatever id stability herdr provides.
- macOS + herdr only.

## Uninstall / rollback

```sh
uv tool uninstall herdr-teams
rm -rf "${XDG_CACHE_HOME:-$HOME/.cache}/herdr-teams"   # the generated shim dir
```

herdr-teams writes nothing to your shell rc, herdr config, or `~/.claude`, so
there is no other state to undo.

## Development

```sh
uv sync                    # create the environment
./test                     # run the whole suite (uv run pytest)
HERDR_TEAMS_LIVE=1 ./test tests/test_live_smoke.py   # opt-in live smoke vs a real herdr
HERDR_TEAMS_DEBUG=/tmp/trace.log herdr-teams          # JSON trace of every shim call
```

Runtime is standard-library only (see `openspec/changes/herdr-teams/design.md`,
decision D2a); `uv` manages the dev environment.
