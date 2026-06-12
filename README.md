# herdr-teams

Run Claude Code's agent-teams feature inside [herdr](https://github.com/ogulcancelik/herdr)
by shimming `tmux` onto herdr's socket API — teammates spawn as native herdr panes.

> Status: in development. Planning lives in `openspec/changes/herdr-teams/`.
> Full install/usage/uninstall docs are tracked by task 11.3.

## Development

```sh
uv sync     # create the environment
./test      # run the test suite
```

Runtime is standard-library only (see `design.md` D2a); `uv` manages the dev environment.
