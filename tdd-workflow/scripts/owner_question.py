"""A question to the owner goes on his list, or it is not sent (bash-shape-guard.py, rule 7).

`pnpm owner:dm` (Endoxia docs/runbooks/owner-dm.md) puts a question on one list, from which
the daily overview shows it, and by which his answer finds the thread that asked. The command
runs from the asking thread's own checkout, and one from before the list existed sends the
Slack message alone: such a question is in no overview, and his answer under it reaches nobody.

`refusal` names the same command from a current checkout on this machine. It is decided by
what the checkout's own command can do, never by a date or a version. Everything not read
here with certainty passes: an info, a dry run, a message file that something else in the
same command may write, a loop, another host. So does a question when the current checkout is
missing, or outside a T3 thread, where the current command takes no question: a question is
held up by one step, never lost.

Source: Endoxia slice 2003, design part 4.
Case: on 23 December five questions from two threads on older branches were on no list.
Lapses: when no checkout holds an `owner-dm.mjs` without the list.
"""
from __future__ import annotations

import json
import os
import re
import shlex

from shell_text import inert_regions, mask_inert, simple_commands
from shell_words import COMPUTED, Unreadable, Word, read_words

SCRIPT = os.path.join("scripts", "owner-dm.mjs")
# The module through which the command keeps the list: one that does not load it cannot.
LIST_MODULE = "lib/owner-questions.mjs"
# The checkout of main that Endoxia's worktree sweep renews on each machine.
CURRENT = os.path.join("~", ".cache", "endoxia", "sweep-checkout")
# A message is a header and at most six lines; a larger file is not one.
MAX_MESSAGE_BYTES = 64 * 1024

_NAME = re.compile(r"[A-Za-z_]\w*")
_ASSIGNMENT = re.compile(r"([A-Za-z_]\w*)=(.*)", re.S)
_PLAIN = re.compile(r"[\w@%+=:,./-]*")
_HEREDOC_FILE = (re.compile(r"\s*cat\s*>\s*(?P<file>[^\s<>|;&]+)\s*<<(?P<rest>[^\n]*)$"),
                 re.compile(r"\s*cat\s*<<(?P<rest>-?\s*['\"]?\w+['\"]?)\s*>\s*(?P<file>[^\s<>|;&]+)\s*$"))
# A heredoc that inert_regions bounds as bash does; another delimiter's lines would read as commands.
_HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)[A-Za-z_]\w*\1(?=[\s;&|<>)]|$)")
# Commands that write no file unless redirected. After any other, what a message file says is not known.
_READS = {"echo", "printf", "ls", "cat", "head", "tail", "wc", "jq", "grep", "test", "[", "true", ":", "date", "sleep",
          "mkdir", "set"}
_WRITES_TO = re.compile(r">(?!&|\s*/dev/null)")
# Words after which this reader no longer knows what runs, or where.
_LOSES_TRACK = {"if", "then", "elif", "else", "for", "while", "until", "do", "case", "select", "function",
                "{", "[[", "eval", "source", ".", "pushd", "popd"}


def _expand(text: str, known: dict[str, str]) -> str:
    """`text` with `~/` and the variables this command set to plain text written out."""
    out, i, quoted = [], 0, False
    while i < len(text):
        c = text[i]
        if c == "\\":
            out.append(text[i:i + 2])
            i += 2
            continue
        if c == "'" and not quoted:
            j = text.find("'", i + 1)
            j = len(text) if j < 0 else j + 1
            out.append(text[i:j])
            i = j
            continue
        if c == '"':
            quoted = not quoted
        if c == "~" and not quoted and (i == 0 or text[i - 1] in " \t=") and text[i + 1:i + 2] in ("/", "", " "):
            out.append(known["HOME"])
            i += 1
            continue
        if c == "$":
            braced = text[i + 1:i + 2] == "{"
            m = _NAME.match(text, i + (2 if braced else 1))
            if m and m.group() in known and (not braced or text[m.end():m.end() + 1] == "}"):
                out.append(known[m.group()])
                i = m.end() + (1 if braced else 0)
                continue
        out.append(c)
        i += 1
    return "".join(out)


def _invocation(words: list[str], cwd: str) -> tuple[str, list[str], str] | None:
    """(checkout, arguments, the directory it runs in) when these words start `owner:dm`."""
    i = 0
    while i < len(words) and _ASSIGNMENT.fullmatch(words[i]):
        i += 1
    if words[i:i + 1] == ["timeout"]:
        i += 1
        while i < len(words) and words[i].startswith("-"):
            i += 1
        i += 1
    rest = words[i:]
    if rest[:1] == ["node"] and len(rest) > 1 and os.path.basename(rest[1]) == "owner-dm.mjs":
        return os.path.dirname(os.path.dirname(os.path.join(cwd, rest[1]))), rest[2:], cwd
    if rest[:1] != ["pnpm"]:
        return None
    root, k = cwd, 1
    while k < len(rest) and rest[k] != "owner:dm":
        if rest[k] in ("-C", "--dir") and k + 1 < len(rest):
            root = os.path.join(cwd, rest[k + 1])
            k += 2
        elif rest[k] in ("-s", "--silent", "run"):
            k += 1
        else:
            return None
    if k == len(rest):
        return None
    arguments = rest[k + 1:]
    while not os.path.isfile(os.path.join(root, "package.json")):  # pnpm runs the nearest one's script, there
        if os.path.dirname(root) == root:
            return None
        root = os.path.dirname(root)
    return root, arguments[1:] if arguments[:1] == ["--"] else arguments, root


def _read(path: str) -> str | None:
    try:
        if not os.path.isfile(path):
            return None
        with open(path, encoding="utf-8") as f:
            return f.read(MAX_MESSAGE_BYTES)
    except (OSError, ValueError):
        return None


def _is_question(text: str | None) -> bool:
    try:
        message = json.loads(text or "")
    except ValueError:
        return False
    return isinstance(message, dict) and message.get("kind") == "question"


def _words(text: str) -> list[Word] | None:
    try:
        return read_words(text, 0)[0]
    except Unreadable:
        return None


def _only_reads(cmd: str) -> bool:
    """Whether nothing in this text, a command substitution's, can write a file."""
    masked = mask_inert(cmd)
    if _WRITES_TO.search(masked):
        return False
    for start, end, _ in simple_commands(masked):
        words = _words(cmd[start:end].strip())
        if words is None or words and (words[0].text not in _READS or not all(_only_reads(c) for w in words for c in w.commands)):
            return False
    return True


def _keeps_the_list(checkout: str) -> bool | None:
    """None when its command cannot be read."""
    source = None
    try:
        with open(os.path.join(checkout, SCRIPT), encoding="utf-8") as f:
            source = f.read()
    except (OSError, ValueError):
        return None
    return LIST_MODULE in source


def _unlisted(cmd: str, cwd: str, home: str) -> tuple[str, dict[str, str]] | None:
    """The first question this command sends from a checkout that keeps no list: that checkout
    and the arguments, their paths made absolute."""
    regions, masked = inert_regions(cmd), mask_inert(cmd)
    known = {"HOME": home}
    for m in re.finditer(r"(?<!<)<<(?!<)", masked):
        if not _HEREDOC.match(cmd, m.start()):
            return None
    closing = {r.end for r in regions if r.kind == "heredoc"}  # where the line that ends one starts
    files: dict[str, str] = {}  # what a heredoc of this command writes
    on_disk = True  # whether a file still says what it does now
    depth, before = 0, ""
    for start, end, after in simple_commands(masked):
        opened, after_or = depth, before == "||"
        depth += {"(": 1, ")": -1}.get(after, 0)
        before = after
        if depth < 0:  # a `case` branch or a function
            return None
        if start in closing or not masked[start:end].strip():  # a heredoc's lines, or nothing
            continue
        text = _expand(cmd[start:end], known)
        written = None if opened else next((m for m in (p.match(text) for p in _HEREDOC_FILE) if m), None)
        if written:
            body = next((r for r in regions if r.kind == "heredoc" and start <= r.anchor < end), None)
            target = _words(written["file"])
            literal = body is not None and target and COMPUTED not in target[0].text and (
                "'" in written["rest"] or '"' in written["rest"] or not re.search(r"[$`\\]", cmd[body.start:body.end]))
            if literal and not after_or:
                files[os.path.realpath(os.path.join(cwd, target[0].text))] = cmd[body.start:body.end]
            else:  # which file, or what it says, is not known
                files, on_disk = {}, False
            continue
        read = _words(text.lstrip("\n"))
        words = [COMPUTED] if read is None else [w.text for w in read]
        if not all(_only_reads(c) for w in read or () for c in w.commands):
            files, on_disk = {}, False
        if not words or (words[0] in _READS and not _WRITES_TO.search(masked[start:end])):
            continue
        if opened or words == [COMPUTED]:  # a subshell or a substitution changes files, never this shell
            files, on_disk = {}, False
            continue
        if words[0] in _LOSES_TRACK or words[0].startswith(COMPUTED):
            return None
        assigned = words[1:] if words[0] == "export" else words
        if all(_ASSIGNMENT.fullmatch(w) for w in assigned):
            for name, value in (_ASSIGNMENT.fullmatch(w).groups() for w in assigned):
                known.pop(name, None)
                if _PLAIN.fullmatch(value) and not after_or:
                    known[name] = value
            if "HOME" not in known:
                return None
            continue
        if words[0] == "cd":
            if len(words) != 2 or COMPUTED in words[1] or words[1] == "-" or after_or:
                return None
            cwd = os.path.normpath(os.path.join(cwd, words[1]))
            continue
        found = _invocation(words, cwd)
        if found is None:
            files, on_disk = {}, False
            continue
        checkout, arguments, directory = found
        options = dict(zip(arguments[::2], arguments[1::2]))
        if (len(arguments) % 2 or not set(options) <= {"--file", "--attach"} or "--file" not in options
                or any(COMPUTED in w for w in (checkout, *arguments))):
            continue  # a dry run, or what is not read here
        options = {k: os.path.normpath(os.path.join(directory, v)) for k, v in options.items()}
        file = os.path.realpath(options["--file"])
        message = files[file] if file in files else _read(file) if on_disk else None
        if _is_question(message) and _keeps_the_list(checkout) is False:
            return checkout, options
    return None


def refusal(cmd: str, cwd: str | None, env: dict[str, str]) -> str | None:
    if ("owner:dm" not in cmd and "owner-dm.mjs" not in cmd) or not cwd or not (env.get("T3CODE_THREAD_ID") or "").strip():
        return None
    home = env.get("HOME") or os.path.expanduser("~")
    found = _unlisted(cmd, cwd, home)
    if found is None:
        return None
    # Its real path: started through a link, the script does nothing and exits 0.
    current = os.path.realpath(CURRENT.replace("~", home, 1))
    if not _keeps_the_list(current):
        return None
    checkout, options = found
    command = shlex.join(["node", os.path.join(current, SCRIPT), *(w for o in options.items() for w in o)])
    return (
        f"Refused before running: the `owner:dm` of {checkout} is from before the owner's question list, so this "
        f"question would be in no daily overview and his answer under it would not be handed to this thread. "
        f"Nothing ran. Write the message file if this command was to do so, state the question's \"default\" and "
        f"\"undo\", and \"waits\" when it cannot be undone ({os.path.join(current, 'docs', 'runbooks', 'owner-dm.md')}), and send it with:\n  {command}"
    )
