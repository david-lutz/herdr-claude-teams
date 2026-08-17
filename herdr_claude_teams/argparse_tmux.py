"""Per-verb tmux argument parsing.

Flag semantics depend on the verb (e.g. `-l` is a *size* value for split-window
but the *literal* boolean switch for send-keys), so value-vs-boolean flag tables
are per-verb. Clustered single-char flags expand (`-vP` -> `-v -P`), `--` ends
flag parsing. Spec: tmux-translation "Per-verb argument parsing".
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Verb aliases tmux accepts -> canonical verb name.
ALIASES: dict[str, str] = {
    "splitw": "split-window",
    "send": "send-keys",
    "capturep": "capture-pane",
    "display": "display-message",
    "displayp": "display-message",
    "lsp": "list-panes",
    "lsw": "list-windows",
    "selectp": "select-pane",
    "selectw": "select-window",
    "killp": "kill-pane",
    "killw": "kill-window",
    "resizep": "resize-pane",
    "renamew": "rename-window",
    "neww": "new-window",
    "new": "new-session",
    "has": "has-session",
    "respawnp": "respawn-pane",
}

# canonical verb -> flags that consume a following value.
_VALUE_FLAGS: dict[str, set[str]] = {
    "split-window": {"-t", "-l", "-p", "-c", "-F", "-e", "-x", "-y"},
    "send-keys": {"-t", "-N"},
    "respawn-pane": {"-t", "-c", "-e"},
    "capture-pane": {"-t", "-S", "-E", "-b"},
    "display-message": {"-t", "-F", "-c"},
    "list-panes": {"-t", "-F", "-f"},
    "list-windows": {"-t", "-F", "-f"},
    "select-pane": {"-t", "-T", "-P"},
    "select-window": {"-t"},
    "select-layout": {"-t"},
    "kill-pane": {"-t"},
    "kill-window": {"-t"},
    "resize-pane": {"-t", "-x", "-y"},
    "rename-window": {"-t"},
    "new-window": {"-t", "-n", "-c", "-F", "-e"},
    "new-session": {"-s", "-n", "-c", "-F", "-x", "-y", "-e", "-t"},
    "has-session": {"-t"},
    "kill-session": {"-t"},
    "list-sessions": {"-F"},
}

# canonical verb -> boolean flags (present/absent, no value).
_BOOL_FLAGS: dict[str, set[str]] = {
    "split-window": {"-h", "-v", "-d", "-b", "-P", "-I", "-f", "-Z"},
    "send-keys": {"-l", "-H", "-M", "-R", "-K", "-F"},
    "capture-pane": {"-p", "-J", "-e", "-C", "-N", "-a", "-q", "-P", "-T"},
    "display-message": {"-p", "-a", "-I", "-N", "-v", "-L"},
    "list-panes": {"-a", "-s"},
    "list-windows": {"-a"},
    "select-pane": {"-L", "-R", "-U", "-D", "-l", "-d", "-e", "-g", "-m", "-M", "-Z"},
    "select-window": {"-l", "-n", "-p", "-T", "-a"},
    "select-layout": {"-E", "-n", "-o", "-p"},
    "kill-pane": {"-a"},
    "kill-window": {"-a"},
    "resize-pane": {"-L", "-R", "-U", "-D", "-Z", "-M", "-T"},
    "rename-window": set(),
    "new-window": {"-a", "-d", "-k", "-P", "-b", "-S"},
    "new-session": {"-d", "-A", "-D", "-P", "-E", "-X"},
    "has-session": set(),
    "respawn-pane": {"-k"},
}


def canonical_verb(verb: str) -> str:
    return ALIASES.get(verb, verb)


@dataclass
class Parsed:
    options: dict[str, list[str]] = field(default_factory=dict)
    bools: set[str] = field(default_factory=set)
    positional: list[str] = field(default_factory=list)

    def value(self, flag: str) -> str | None:
        vals = self.options.get(flag)
        return vals[-1] if vals else None

    def values(self, flag: str) -> list[str]:
        return list(self.options.get(flag, ()))

    def has(self, flag: str) -> bool:
        return flag in self.bools or flag in self.options

    def _add(self, flag: str, value: str) -> None:
        self.options.setdefault(flag, []).append(value)


def parse(verb: str, args: list[str]) -> Parsed:
    cverb = canonical_verb(verb)
    value_flags = _VALUE_FLAGS.get(cverb, set())
    bool_flags = _BOOL_FLAGS.get(cverb, set())

    parsed = Parsed()
    i, n = 0, len(args)
    end_of_flags = False
    while i < n:
        arg = args[i]
        if end_of_flags or arg == "-" or not arg.startswith("-"):
            # Once the first non-flag positional appears, tmux stops parsing
            # flags entirely (non-permuting getopt behavior) — everything
            # after is the shell-command and ITS OWN args verbatim, e.g.
            # `split-window -h -t X jcode -C dir` must not have jcode's own
            # -C swallowed as an unrecognized tmux boolean flag (it was,
            # before this fix — silently dropped, corrupting the command).
            end_of_flags = True
            parsed.positional.append(arg)
            i += 1
            continue
        if arg == "--":
            end_of_flags = True
            i += 1
            continue
        if arg in value_flags:
            parsed._add(arg, args[i + 1] if i + 1 < n else "")
            i += 2 if i + 1 < n else 1
            continue
        if arg in bool_flags:
            parsed.bools.add(arg)
            i += 1
            continue
        if arg[1] != "-":  # cluster of single-char flags, maybe ending in a value flag
            cluster = arg[1:]
            consumed_next = False
            for j, ch in enumerate(cluster):
                flag = "-" + ch
                if flag in value_flags:
                    rest = cluster[j + 1 :]
                    if rest:
                        parsed._add(flag, rest)
                    elif i + 1 < n:
                        parsed._add(flag, args[i + 1])
                        consumed_next = True
                    else:
                        parsed._add(flag, "")
                    break
                parsed.bools.add(flag)  # known or unknown boolean
            i += 2 if consumed_next else 1
            continue
        parsed.bools.add(arg)  # unknown long flag
        i += 1
    return parsed
