"""One simple command's words as bash makes them, with what bash computes marked.

The release gate reads a push with it (`release-approval-gate.py`, `_feature_push`): where a push
goes is decided by its words, not by how they are quoted. A reader of its own beside shlex, because
shlex drops the difference between `'$X'` (three characters) and `"$X"` (whatever X holds), and
splits `$(cat f)` at its blank.
"""
from __future__ import annotations

from typing import NamedTuple

COMPUTED = "\0"  # stands in a word where bash puts what it computes


class Word(NamedTuple):
    text: str  # quotes removed; COMPUTED for each expansion, and for an unquoted glob, brace or tilde
    commands: tuple[str, ...]  # the text of each command substitution in it


class Unreadable(Exception):
    pass


def _closing(cmd: str, i: int, opener: str, closer: str) -> int:
    """The index of the `closer` that ends the group whose first character inside is at `i`."""
    depth = 1
    while i < len(cmd):
        c = cmd[i]
        if c == "\\":
            i += 1
        elif c == "'":
            i = cmd.find("'", i + 1)
            if i < 0:
                break
        elif c == '"':
            i += 1
            while i < len(cmd) and cmd[i] != '"':
                if cmd.startswith("$(", i):
                    i = _closing(cmd, i + 2, "(", ")")
                i += 2 if cmd[i] == "\\" else 1
        elif c == opener:
            depth += 1
        elif c == closer:
            depth -= 1
            if not depth:
                return i
        i += 1
    raise Unreadable(f"no `{closer}`")


def read_words(cmd: str, start: int) -> tuple[list[Word], int]:
    """The words of the simple command that starts at `start`, and where it ends: the separator,
    the comment or the end of the text. Its output redirections are left out: where the output
    goes changes nothing it does. Raises Unreadable for what is not read here
    (an input redirection, a process substitution, an unbalanced quote)."""
    words: list[Word] = []
    text: str | None = None
    commands: list[str] = []
    target = False  # the next word is a redirection's file
    i, n = start, len(cmd)

    def close() -> None:
        nonlocal text, commands, target
        if text is not None:
            if not target:
                words.append(Word(text, tuple(commands)))
            elif commands:
                raise Unreadable("a command in a redirection")
            target = False
        text, commands = None, []

    def expansion(i: int) -> int:
        """Past the expansion at `i` (`$` or a backtick), its commands kept."""
        nonlocal text
        text = (text or "") + COMPUTED
        if cmd[i] == "`":
            j = cmd.find("`", i + 1)
            if j < 0:
                raise Unreadable("no closing backtick")
            commands.append(cmd[i + 1:j])
            return j + 1
        if cmd.startswith("$(", i):
            j = _closing(cmd, i + 2, "(", ")")
            commands.append(cmd[i + 2:j])
            return j + 1
        if cmd.startswith("${", i):
            j = _closing(cmd, i + 2, "{", "}")
            if "$(" in cmd[i:j] or "`" in cmd[i:j]:
                raise Unreadable("a command inside `${…}`")
            return j + 1
        if cmd[i + 1:i + 2] in ("'", '"'):
            raise Unreadable("`$'…'`")
        i += 1
        if i < n and (cmd[i].isalpha() or cmd[i] == "_"):
            while i < n and (cmd[i].isalnum() or cmd[i] == "_"):
                i += 1
            return i
        return i + 1 if i < n and cmd[i] in "0123456789?@*#!$-" else i

    while i < n:
        c = cmd[i]
        if c in " \t":
            close()
        elif c == "\\":
            if cmd[i + 1:i + 2] == "\n":
                i += 2
                continue
            text = (text or "") + cmd[i + 1:i + 2]
            i += 1
        elif c == "'":
            j = cmd.find("'", i + 1)
            if j < 0:
                raise Unreadable("no closing quote")
            text = (text or "") + cmd[i + 1:j]
            i = j
        elif c == '"':
            text = text or ""
            i += 1
            while i < n and cmd[i] != '"':
                if cmd[i] in "$`":
                    i = expansion(i)
                elif cmd[i] == "\\" and cmd[i + 1:i + 2] in ("$", "`", '"', "\\", "\n"):
                    text += "" if cmd[i + 1] == "\n" else cmd[i + 1]
                    i += 2
                else:
                    text += cmd[i]
                    i += 1
            if i >= n:
                raise Unreadable("no closing quote")
        elif c in "$`":
            i = expansion(i)
            continue
        elif c == ">" or (c == "&" and cmd[i + 1:i + 2] == ">"):
            if text is not None and not (c == ">" and text.isdigit()):
                close()
            if target:
                raise Unreadable("a redirection without a file")
            text, commands = None, []  # `2` of `2>` is no word
            i += 2 if c == "&" else 1
            i += 1 if cmd[i:i + 1] in (">", "|") else 0
            if cmd[i:i + 1] == "&":
                i += 1
            if cmd[i:i + 1] == "(":
                raise Unreadable("a process substitution")
            target = True
            continue
        elif c in "<(":
            raise Unreadable(f"`{c}`")
        elif c in ";|&\n)":
            break
        elif c == "#" and text is None:
            break
        elif c in "*?[{" or (c == "~" and text is None):
            text = (text or "") + COMPUTED
        else:
            text = (text or "") + c
        i += 1
    close()
    if target:
        raise Unreadable("a redirection without a file")
    return words, i
