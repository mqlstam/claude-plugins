r"""A message to the owner goes through a command that keeps his question list (bash-shape-guard.py, rule 7).

`pnpm owner:dm` (Endoxia docs/runbooks/owner-dm.md) runs from the asking thread's own checkout.
One from before the list sends the Slack message alone: a question is then in no overview, and
his answer under it reaches nobody. Such a command is refused, whatever it sends, and the
refusal names the current one on this machine, which takes the same message. What the
checkout's own command can do decides, never a date or a version.

It passes where nothing better can be named or known: no current checkout, outside a T3 thread
(the current command takes no question there), a folder the command's text does not give, or a
checkout that an earlier part of the command may have changed.

Source: Endoxia slice 2003, design part 4.
Case: on 23 December five questions from two threads on older branches were on no list.
Lapses: when this prints nothing on the Mac and on the worker; then remove the rule.
    git -C ~/Endoxia worktree list --porcelain | sed -n 's|^worktree \(.*\)|\1/scripts/owner-dm.mjs|p' |
      tr '\n' '\0' | xargs -0 grep -sL lib/owner-questions.mjs
"""
from __future__ import annotations

import os
import re

from shell_text import mask_inert
from standing_refusals import Cmd, _resolve, commands

SCRIPT = os.path.join("scripts", "owner-dm.mjs")
# The module through which the command keeps the list: one that does not load it cannot.
LIST_MODULE = "lib/owner-questions.mjs"
# The checkout of main that Endoxia's worktree sweep renews on each machine.
CURRENT = os.path.join(".cache", "endoxia", "sweep-checkout")
# A heredoc whose end the shell reader finds; the text of another would read as commands.
_HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)[A-Za-z_]\w*\1(?=[\s;&|<>)]|$)")

# What git does to the files of a checkout: after it, what is on disk now says nothing.
_RENEWS = {"merge", "pull", "checkout", "switch", "reset", "rebase"}


def _checkout(cmd: Cmd) -> str | None:
    """The checkout whose `owner:dm` this command starts."""
    words, here = cmd.words, cmd.cwd
    if cmd.remote or here is None or len(words) < 2:
        return None
    if words[0] == "node" and os.path.basename(words[1]) == "owner-dm.mjs":
        script = _resolve(here, words[1])
        return script and os.path.dirname(os.path.dirname(os.path.normpath(script)))
    if words[0] != "pnpm" or "owner:dm" not in words:
        return None
    options = iter(words[1:words.index("owner:dm")])
    for word in options:
        if word in ("-C", "--dir"):
            here = _resolve(here, next(options, ""))
        elif word not in ("-s", "--silent", "run"):
            return None
    if not here or not os.path.isdir(here):  # one the command itself may make
        return None
    while here and not os.path.isfile(os.path.join(here, "package.json")):  # pnpm runs the nearest one's
        here = os.path.dirname(here) if os.path.dirname(here) != here else None
    return here


def _keeps_the_list(checkout: str) -> bool | None:
    """None when it has no command that can be read."""
    try:
        with open(os.path.join(checkout, SCRIPT), encoding="utf-8") as f:
            return LIST_MODULE in f.read()
    except (OSError, ValueError):
        return None


def _old_checkout(cmd: str, cwd: str | None) -> str | None:
    """The first checkout without the list whose `owner:dm` this text starts, as far as it is read with certainty."""
    # `$'…'` and other heredocs are not read as the shell does: their text would read as commands.
    if "$'" in cmd or any(not _HEREDOC.match(cmd, m.start()) for m in re.finditer(r"(?<!<)<<(?!<)", mask_inert(cmd))):
        return None
    for c in commands(cmd, cwd):
        renews = c.words[0] == "git" and _RENEWS.intersection(c.words) and "--" not in c.words  # `checkout -- <file>`
        if renews or c.words[0] == "popd":
            return None
        checkout = _checkout(c)
        if checkout and _keeps_the_list(checkout) is False:
            return checkout
    return None


def refusal(cmd: str, cwd: str | None, env: dict[str, str]) -> str | None:
    if not (env.get("T3CODE_THREAD_ID") or "").strip():
        return None
    old = _old_checkout(cmd, cwd)
    # Its real path: an `owner-dm.mjs` started through the link can end 0 with nothing sent (slice 1897).
    current = os.path.realpath(os.path.join(env.get("HOME") or os.path.expanduser("~"), CURRENT))
    if old is None or not _keeps_the_list(current):
        return None
    return (
        f"Refused before running: the `owner:dm` of {old} is from before the owner's question list: a question it "
        f"sends is in no daily overview, and his answer reaches no thread. Nothing ran. Send the same message, its "
        f"files by full path, with:\n"
        f"  node {os.path.join(current, SCRIPT)} --file <message.json>\n"
        f"A question also states its \"default\" and \"undo\" ({os.path.join(current, 'docs', 'runbooks', 'owner-dm.md')})."
    )
