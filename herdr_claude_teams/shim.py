"""tmux shim entry point: ``python -m herdr_claude_teams.shim <tmux-args>``.

Strips leading tmux global options, dispatches the verb to a herdr translation,
and exits with a tmux-shaped status (0 success / non-zero + stderr on socket
failure or unknown verb). Per-call hot path — standard library only.
"""

from __future__ import annotations

import sys

from . import trace, verbs
from .socket_client import HerdrError

_GLOBAL_VALUE_FLAGS = {"-L", "-S", "-f", "-T"}
_VERSION = "tmux 3.5a"


def _split_global_opts(argv: list[str]) -> tuple[str | None, list[str]]:
    i, n = 0, len(argv)
    while i < n:
        arg = argv[i]
        if arg == "-V":
            return ("__version__", [])
        if arg.startswith("-") and arg != "-":
            i += 2 if arg in _GLOBAL_VALUE_FLAGS else 1
            continue
        return (arg, argv[i + 1 :])
    return (None, [])


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    trace.log("argv", argv=argv)
    verb, verb_args = _split_global_opts(argv)
    code = _run(verb, verb_args)
    trace.log("exit", verb=verb, code=code)
    return code


def _run(verb: str | None, verb_args: list[str]) -> int:
    if verb == "__version__":
        sys.stdout.write(_VERSION + "\n")
        return 0
    if verb is None:
        return 0
    try:
        return verbs.dispatch(verb, verb_args)
    except verbs.UnsupportedVerb as exc:
        sys.stderr.write(f"tmux shim: unsupported tmux command: {exc}\n")
        return 1
    except HerdrError as exc:
        sys.stderr.write(f"tmux shim: {exc}\n")
        return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv[1:]))
