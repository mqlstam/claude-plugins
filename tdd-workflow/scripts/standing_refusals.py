"""The owner's standing refusals: commands the project's rules forbid outright, read
from the command text by bash-shape-guard.py (rule 5), in the process that hook
already runs, so they cost no extra start per Bash call.

ADVISORY, NOT A BOUNDARY, like the rest of that hook: shell is Turing-complete, and
this reads the shapes agents write, not every way to spell them. The directory a git
or rm verb runs in is read over a closed set of forms (`_read`). Where another form
decides it (`cd "$WT"`, `eval`, a function), a verb that moves or discards a checkout
or removes a worktree is refused rather than guessed, and every other command is
read as before. An `rm` operand computed when the command runs (`rm -rf "$T"`) is a
value, not a directory, and passes.

Why these exist: each rule was stated in the guarded repository's CLAUDE.md, a
`.claude/rules/` file or a memory note, and repeated to agents after a violation,
several times over (audit 2026-12-12). A rule in text reaches the main session at
best; 70% of measured refusals of the other rules came from subagents.

Where they apply. A guarded repository is one named in release-approval-gate.json's
`guardedRepos` (the owner's production repository). The other repositories on this
machine are left alone: their sessions keep their own habits.

  * Git rules are judged on the checkout the command acts on: the session's
    directory, moved by `cd <literal>` and `git -C <literal>`. The owner decided on
    2026-12-12 that git's own refusals protect the other lanes (it refuses a branch
    another worktree holds, a switch that would overwrite uncommitted changes, the
    removal of a worktree that holds uncommitted work), so only what git does not
    guard is refused:
      - In the PRIMARY checkout of a guarded repository, the one every thread
        without a worktree of its own and every release share: a command that
        moves its HEAD or discards its files or uncommitted work (checkout,
        switch, reset to a revision or --hard, stash, clean -f, restore of the
        working tree).
      - Anywhere in a guarded repository: removing a worktree past git's refusal
        (`git worktree remove --force`, or `rm -r` of a worktree's directory).
      - Every hook bypass (`--no-verify`, `commit -n`, `-c core.hooksPath=`,
        setting core.hooksPath, `commit-tree`), in every checkout, scratch
        included: the hook rule has no scratch exception (memory, fourth and fifth
        time). When the checkout cannot be read, the session's own repository
        decides.
  * Every other rule applies when the session itself runs in a guarded repository.
"""
from __future__ import annotations

import functools
import itertools
import json
import os
import re
import shlex
from typing import NamedTuple

from shell_text import inert_regions, mask_inert, simple_commands

HOME = os.path.expanduser("~")
# Directories that hold what an agent makes for itself: a checkout or worktree there
# is its own. `~/scratch` is the convention the repository's sweep reads; the rest
# are the system's temporary and cache roots. Listed in any form: they are compared
# canonically (`_canon`), so macOS's /tmp and /var/folders are their /private targets.
SCRATCH_ROOTS = tuple(os.path.join(p, "") for p in (
    os.path.join(HOME, "scratch"), os.path.join(HOME, ".cache"), "/tmp", "/var/folders"))
_CONFIG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "release-approval-gate.json")


def _guarded_repos() -> frozenset[str]:
    try:
        with open(_CONFIG) as f:
            return frozenset(r.lower() for r in json.load(f).get("guardedRepos", []))
    except (OSError, ValueError):
        return frozenset()


_REMOTE_URL = re.compile(r"^\s*url\s*=\s*(\S+)", re.M)
_REPO_NAME = re.compile(r"[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$")


def _canon(path: str) -> str:
    """The one form a path takes inside the resolver: absolute, symlinks resolved. git
    writes resolved paths into `.git` files and `commondir`; a path given by a command
    or the harness need not be resolved (macOS's /var/folders is /private/var/folders).
    Every comparison of checkouts and roots is made in this form."""
    return os.path.realpath(path)


class Checkout(NamedTuple):
    """Both paths are canonical (`_canon`)."""
    root: str  # the working tree's top directory
    primary: str  # the working tree of the repository's primary checkout
    guarded: bool

    @property
    def is_primary(self) -> bool:
        """The repository's primary checkout (a separate clone under a scratch root is
        its own primary, but no one else's)."""
        return self.root == self.primary and not _is_scratch(self.root)


@functools.lru_cache(maxsize=4)
def _canon_roots(roots: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(os.path.join(_canon(r), "") for r in roots)


def _is_scratch(path: str) -> bool:
    """`path` (canonical) lies under a scratch root."""
    return os.path.join(path, "").startswith(_canon_roots(SCRATCH_ROOTS))


class Resolver:
    """Reads which checkout a directory is in, from the files git keeps (no git
    process): `.git` as a directory (a primary checkout) or a file naming the
    worktree's git dir, whose `commondir` leads to the repository's config."""

    def __init__(self, guarded: frozenset[str] | None = None):
        self.guarded = _guarded_repos() if guarded is None else guarded
        self._cache: dict[str, Checkout | None] = {}

    def checkout(self, path: str | None) -> Checkout | None:
        if not path:
            return None
        if path not in self._cache:
            self._cache[path] = self._read(path)
        return self._cache[path]

    def _read(self, path: str) -> Checkout | None:
        d = _canon(path)
        while True:
            dot = os.path.join(d, ".git")
            if os.path.isdir(dot):
                return Checkout(d, d, self._names_guarded(dot))
            if os.path.isfile(dot):
                try:
                    with open(dot) as f:
                        gitdir = f.read().split("gitdir:", 1)[1].strip()
                    gitdir = _canon(os.path.join(d, gitdir))
                    common = gitdir
                    if os.path.isfile(os.path.join(gitdir, "commondir")):
                        with open(os.path.join(gitdir, "commondir")) as f:
                            common = _canon(os.path.join(gitdir, f.read().strip()))
                except (OSError, IndexError):
                    return None
                primary = os.path.dirname(common) if os.path.basename(common) == ".git" else common
                return Checkout(d, primary, self._names_guarded(common))
            parent = os.path.dirname(d)
            if parent == d:
                return None
            d = parent

    def _names_guarded(self, common: str) -> bool:
        try:
            with open(os.path.join(common, "config")) as f:
                config = f.read()
        except OSError:
            return False
        for url in _REMOTE_URL.findall(config):
            m = _REPO_NAME.search(url)
            if m and m.group(1).lower() in self.guarded:
                return True
        return False


# ---------------------------------------------------------------------------
# Reading the command: simple commands with their words and redirections, the
# directory each runs in, and the texts handed to a shell (`bash -c`, `ssh host
# '...'`, `eval`, a heredoc on a shell's standard input), read recursively.
# ---------------------------------------------------------------------------

class Cmd(NamedTuple):
    words: list[str]  # from the program on: wrappers, assignments, control words removed
    redirects: list[tuple[str, str]]  # (operator, target) of each file redirection
    cwd: str | None  # the directory it runs in; None when computed at runtime
    remote: bool  # inside a text an `ssh` runs on another host
    pipe_to: list[list[str]]  # the words of each later command in its pipeline
    unread: str | None = None  # when `cwd` is None: the form that made it unreadable
    poisoned: bool = False  # after a form that can change what any later word runs


def _unread(form: str) -> str:
    """A directory the reader cannot place, carrying the form that made it so."""
    return "\0" + form


def _readable(d: str | None) -> bool:
    return bool(d) and not d.startswith("\0")
_REDIRECT_OP = re.compile(r"^(?:\d*|&)?(?:>>?|>\||<|<<-?|<<<|&>>?|>&|<>)$")
_CONTROL = {"if", "then", "elif", "else", "while", "until", "do", "{", "}", "!", "time", "done", "fi"}
# Programs that run the command in their arguments once (option words skipped; the
# ones taking a value as the next word listed).
_WRAPPERS = {
    "env": set(),  # read by `_strip` itself: -C moves the program, -S splits its words
    "command": set(), "builtin": set(), "exec": {"-a"}, "nohup": set(), "nice": {"-n"},
    "sudo": {"-u", "-g", "-h", "-p", "-C", "-U", "-r", "-t", "-D"},
    "timeout": {"-s", "--signal", "-k", "--kill-after"}, "stdbuf": set(), "ionice": {"-c", "-n", "-p"},
    "xargs": {"-a", "-d", "-E", "-I", "-J", "-L", "-n", "-P", "-R", "-S", "-s"},
    "setsid": set(), "caffeinate": set(), "chronic": set(),
}
_SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\[[^]]*\])?\+?=")
_PYTHON = re.compile(r"^python(?:\d+(?:\.\d+)*)?$")
# ssh(1) options that take a value as the next word.
_SSH_WITH_VALUE = set("BbcDEeFIiJLlmOoPpQRSWw")


def _ssh_options(w: list[str]) -> tuple[bool, int, int]:
    """Whether an ssh command's options ask for a local forward (`-L`, in a cluster
    such as `-fNL`, or `-o LocalForward=`), the index of its destination, and the
    index where the remote command starts. OpenSSH reads options after the
    destination too (`ssh host -N -L ...`), up to the first other word."""
    i, forwards, host = 1, False, None
    while i < len(w):
        a = w[i]
        if a == "--":
            i += 1
            if host is None and i < len(w):
                host, i = i, i + 1
            break
        if a.startswith("-") and len(a) > 1:
            letters = a[1:]
            for pos, ch in enumerate(letters):
                forwards = forwards or ch == "L"
                if ch in _SSH_WITH_VALUE:
                    if pos == len(letters) - 1 and i + 1 < len(w):
                        i += 1  # the value is the next word
                        forwards = forwards or (ch == "o" and w[i].lower().startswith("localforward"))
                    break
            i += 1
        elif host is None:
            host, i = i, i + 1
        else:
            break
    return forwards, len(w) if host is None else host, i


def _words(seg: str) -> tuple[list[str], list[tuple[str, str]]]:
    lexer = shlex.shlex(seg, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""  # comments are masked before this; `fix#42` is one word
    try:
        tokens = list(lexer)
    except ValueError:
        tokens = seg.split()
    words: list[str] = []
    redirects: list[tuple[str, str]] = []
    k = 0
    while k < len(tokens):
        tok = tokens[k]
        if _REDIRECT_OP.match(tok) and not tok.isdigit():
            target = tokens[k + 1] if k + 1 < len(tokens) else ""
            if words and words[-1].isdigit() and len(words[-1]) == 1:
                tok = words.pop() + tok  # `2>/dev/null`: the descriptor, not an argument
            if not (tok.endswith("&") and (target.isdigit() or target == "-")) and not tok.startswith("<"):
                redirects.append((tok, target))
            k += 2
            continue
        words.append(tok)
        k += 1
    return words, redirects


def _to_stdout_file(redirects: list[tuple[str, str]]) -> bool:
    """Whether standard output goes to a file (`>f`, `1>>f`, `&>f`, `>& f`), not
    /dev/null; a redirection of standard error alone does not count."""
    for op, target in redirects:
        if target in ("/dev/null", "/dev/stderr", "/dev/stdout"):
            continue
        if op.lstrip("1") in (">", ">>", ">|") or op.startswith("&>") or op == ">&":
            return True
    return False


def _strip(words: list[str]) -> tuple[list[str], str | None]:
    """The words from the program a simple command runs, and the directory an
    `env -C` / `env --chdir` moves it to (None when it does not move it)."""
    moved = None
    i = 0
    while i < len(words):
        w = words[i]
        name = os.path.basename(w)
        if w == "time":
            i += 1
            while i < len(words) and words[i] in ("-p", "--"):
                i += 1
        elif _ASSIGNMENT.match(w) or w in _CONTROL:
            i += 1
        elif name == "env":
            i += 1
            while i < len(words):
                a = words[i]
                if _ASSIGNMENT.match(a):
                    i += 1
                    continue
                if a == "--":
                    i += 1
                    break
                if not a.startswith("-") or a == "-":
                    break
                key, value, letter = a, None, ""
                if a.startswith("--"):
                    key, eq, value = a.partition("=")
                    letter = {"--chdir": "C", "--split-string": "S", "--unset": "u"}.get(key, "")
                    value = value if eq else None
                else:
                    pos = next((p for p, ch in enumerate(a[1:], 1) if ch in "CSu"), None)
                    if pos is not None:
                        letter, value = a[pos], a[pos + 1:] or None
                if letter and value is None:
                    value = words[i + 1] if i + 1 < len(words) else ""
                    i += 1
                i += 1
                if letter == "C":
                    moved = value if moved is None or os.path.isabs(value) else os.path.join(moved, value)
                elif letter == "S":
                    try:
                        split = shlex.split(value)
                    except ValueError:
                        split = value.split()
                    inner, inner_moved = _strip(split + words[i:])
                    if inner_moved is not None:
                        moved = inner_moved if moved is None or os.path.isabs(inner_moved) \
                            else os.path.join(moved, inner_moved)
                    return inner, moved
        elif name in _WRAPPERS:
            takes = _WRAPPERS[name]
            i += 1
            while i < len(words) and words[i].startswith("-"):
                i += 2 if words[i] in takes else 1
            if name == "timeout" and i < len(words):
                i += 1  # the duration
        else:
            break
    return words[i:], moved


def _resolve(base: str | None, path: str, logical: bool = False) -> str | None:
    """`path` from `base`. The kernel resolves `..` after the symlink before it (`git -C
    link/..`, `rm -r link/../x` act on the link target's parent), so `..` is kept for the
    resolver's realpath; only the shell's own `cd`, which is logical (`cd -L`), collapses
    it here."""
    if not path or re.search(r"[$`*?[{]", path) or (path.startswith("~") and path != "~"
                                                     and not path.startswith("~/")):
        return None  # computed when the command runs: a variable, a glob, a brace, `~-`, `~+`, `~user`
    path = os.path.expanduser(path)
    joined = path if os.path.isabs(path) else os.path.join(base, path) if _readable(base) else None
    if joined is None:
        return None
    return os.path.normpath(joined) if logical else joined


_HEREDOC_START = re.compile(r"<<(-?)[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")


def _heredoc_bodies(text: str, i: int, pending: list[tuple[str, bool, bool]], found: list[str]) -> int:
    """The offset past the bodies of the heredocs `pending` (word, `<<-`, quoted), read
    from `i` (the start of the line after their `<<WORD`). The substitutions in an
    unquoted one's body, which the shell runs, are added to `found`."""
    n = len(text)
    for word, dash, quoted in pending:
        first = i
        while i < n:
            end = text.find("\n", i)
            end = n if end == -1 else end
            line = text[i:end]
            i = end + 1
            if (line.lstrip("\t") if dash else line) == word:
                break
        else:
            line = ""  # unterminated: the shell reads the body to the end
        if not quoted:
            found += _substitutions(text[first:max(first, i - len(line) - 1)])
    pending.clear()
    return min(i, n)


def _substitutions(body: str) -> list[str]:
    """The command substitutions an unquoted heredoc body runs."""
    out: list[str] = []
    i, n = 0, len(body)
    while i < n:
        if body[i] == "\\":
            i += 2
        elif body.startswith("$(", i):
            _o, _b, close, _d, _c = _scan(body, i + 2, True)
            out.append(body[i + 2:close])
            i = close + 1
        elif body[i] == "`":
            j = i + 1
            while j < n and body[j] != "`":
                j += 2 if body[j] == "\\" else 1
            out.append(body[i + 1:j])
            i = j + 1
        else:
            i += 1
    return out


def _placeholder(tag: int, index: int, body: str) -> str:
    """One word standing for a substitution's output: computed (it starts with `$`),
    and naming the body's words, so `ssh "$(boxes login production corpus)"` still
    reads which box it reaches. `tag` names the reading that made it: a text handed
    on to a shell carries its parent's placeholders, already read there."""
    return f"$SUB{tag}x{index}:" + re.sub(r"[^\w.:@-]+", "-", body)[:200]


_PLACEHOLDER = re.compile(r"\$SUB(\d+)x(\d+):")
_TAGS = itertools.count()


def _scan(text: str, start: int, inner: bool, tag: int = 0) -> tuple[str, list[str], int, list[str], bool]:
    """Read `text` from `start` as the shell does, lifting out every command
    substitution (`$(...)`, `$((...))` read as one too, backticks; inside double quotes
    too, never inside single quotes): returns the text with each replaced by a
    placeholder, their bodies, for `inner` the offset of the `)` that closes the
    substitution, the substitutions in unquoted heredoc bodies, and whether a `case`
    stood in a substitution (its `a)` closes the substitution here early, as it does not
    in bash)."""
    out: list[str] = []
    bodies: list[str] = []
    deferred: list[str] = []
    pending: list[tuple[str, bool, bool]] = []
    i, n, dq, depth, case = start, len(text), False, 0, False
    while i < n:
        c = text[i]
        if c == "\\" and text[i + 1:i + 2] == "\n":
            i += 2  # a line continuation joins the two lines
        elif c == "\\":
            out.append(text[i:i + 2])
            i += 2
        elif c == "'" and not dq:
            j = text.find("'", i + 1)
            j = n - 1 if j == -1 else j
            out.append(text[i:j + 1])
            i = j + 1
        elif c == '"':
            dq = not dq
            out.append(c)
            i += 1
        elif text.startswith("$(", i) or (not dq and text[i:i + 2] in ("<(", ">(")):
            # A process substitution runs its body in a subshell too; its word is a path.
            _o, _b, close, _d, inner_case = _scan(text, i + 2, True)
            case = case or inner_case
            bodies.append(text[i + 2:close])
            out.append(("" if c == "$" else c) + _placeholder(tag, len(bodies) - 1, bodies[-1]))
            i = close + 1
        elif c == "`":
            j = i + 1
            while j < n and text[j] != "`":
                j += 2 if text[j] == "\\" else 1
            bodies.append(text[i + 1:j])
            out.append(_placeholder(tag, len(bodies) - 1, bodies[-1]))
            i = j + 1
        elif dq:
            out.append(c)
            i += 1
        elif c == "#" and (i == start or text[i - 1] in " \t\n;&|("):
            j = text.find("\n", i)
            j = n if j == -1 else j
            out.append(text[i:j])
            i = j
        elif text.startswith("<<", i) and not text.startswith("<<<", i) and _HEREDOC_START.match(text, i):
            m = _HEREDOC_START.match(text, i)
            pending.append((m.group(3), m.group(1) == "-", bool(m.group(2))))
            out.append(m.group(0))
            i = m.end()
        elif c == "\n" and pending:
            j = _heredoc_bodies(text, i + 1, pending, deferred)
            out.append(text[i:j])
            i = j
        elif inner and c in "()":
            depth += 1 if c == "(" else -1
            if depth < 0:
                return "".join(out), bodies, i, deferred, case
            out.append(c)
            i += 1
        else:
            if inner and not dq and re.match(r"case[ \t\n]", text[i:i + 5]) and (i == start or text[i - 1] in " \t\n;&|("):
                case = True
            out.append(c)
            i += 1
    return "".join(out), bodies, n, deferred, case


# A command's possible shell states are carried as a set, never one guessed: past this
# many the directory is unreadable. Each `cd` at most triples them (moved logically,
# moved physically, failed); 64 holds three cds that each cross a link.
MAX_STATES = 64
# Texts nested in texts (a substitution in a `bash -c` in an `ssh`) are read this deep.
# Agents' commands nest two or three.
MAX_DEPTH = 8
# The program word of a stand-in command for a text this reader could not split into
# commands (nested deeper than MAX_DEPTH, or a `case` in a substitution): its other word
# is the text, and a text naming git or rm there is refused.
UNPARSED = "\0unparsed"
# In such a text, the words of a guarded verb anywhere (its commands are not known).
_GUARDED_VERB = re.compile(r"\bgit\b.*\b(?:checkout|switch|reset|stash|clean|restore|rm|worktree)\b|"
                           r"\brm\b.*\s-[A-Za-z]*[rR]|\brm\b.*--recursive", re.S)

# The closed set this reader follows (orchestrator, 2026-12-13): a literal `cd` (and
# `cd -`), `exit`, `;` `&&` `||` `|` `&`, subshells, command and process substitutions, the texts
# handed to a shell, and external programs with their wrappers. Inside a compound
# command or after `!`, a `cd` leaves the directory unreadable, and `pushd`/`popd`
# always do. Each form below can move this shell or change what a later word runs:
# after it, every directory of the rest of the text is unreadable ("poison"), so a
# guarded verb there is refused, never guessed.
# Reserved words, read only where bash reads them: at the start of a command, or after
# a word that a command follows (`then cd`, `! cd`). Each opener is matched with its
# closer; a `&&`/`||` before an opener gates the whole compound.
_CLOSER_OF = {"if": "fi", "while": "done", "until": "done", "for": "done", "select": "done", "{": "}"}
_CLOSERS = set(_CLOSER_OF.values())
_RESERVED = set(_CLOSER_OF) | _CLOSERS | {"then", "elif", "else", "do", "!", "time", "case", "esac",
                                         "function", "in"}
_COMMAND_FOLLOWS = {"!", "time", "if", "then", "elif", "else", "while", "until", "do", "{"}
_UNFOLLOWED = {
    "eval": "`eval`", "source": "a file run with `source`", ".": "a file run with `.`", "exec": "`exec`",
    "command": "`command`", "builtin": "`builtin`", "shopt": "`shopt`", "trap": "`trap`",
    "enable": "`enable`", "alias": "`alias`", "coproc": "`coproc`",
}
# What `cd` and `~` read besides their words.
_SENSITIVE = {"CDPATH", "HOME", "OLDPWD", "PWD"}
_ASSIGNERS = {"export", "declare", "typeset", "local", "readonly", "unset", "read", "mapfile", "readarray",
              "getopts", "printf", "let"}
_DIR_STACK = {"pushd", "popd"}


class State(NamedTuple):
    """One way the shell can be at a point of the command: its directory, the directory
    `cd -` returns to, and whether the last command succeeded (`&&` / `||` read it)."""
    here: str
    before: str
    ok: bool


def _bounded(states: set[State]) -> set[State]:
    if len(states) <= MAX_STATES:
        return states
    lost = _unread(f"more than {MAX_STATES} directories this command can be in")
    return {State(lost, lost, ok) for ok in (True, False)}


def _either(states: set[State]) -> set[State]:
    """The same directories, the last command having succeeded or failed."""
    return {State(s.here, s.before, ok) for s in states for ok in (True, False)}


def _lost(states: set[State], form: str) -> set[State]:
    """Moved somewhere this reader cannot place, or failed and unmoved."""
    return {State(_unread(form), s.here, ok) for s in states for ok in (True, False)} | \
        {State(s.here, s.before, False) for s in states}


def _cd(state: State, args: list[str], cdpath: bool) -> set[State]:
    """Where a literal `cd` can leave the shell: moved, read logically (bash's default)
    and physically (`cd -P`, `set -P`), or failed and unmoved. Which of the two readings
    the shell uses is its own state; both are kept, so none has to be guessed."""
    here, before = state.here, state.before
    flags = list(itertools.takewhile(lambda w: w.startswith("-") and w not in ("-", "--"), args))
    rest = args[len(flags):]
    rest = rest[1:] if rest[:1] == ["--"] else rest
    failed = State(here, before, False)
    target = rest[0] if rest else "~"
    if target == "-":
        moved = [before, _canon(before) if _readable(before) else before]
    elif cdpath and not target.startswith(("/", "./", "../", "~")) and target not in (".", ".."):
        moved = [_unread("`cd` with CDPATH set")]
    else:
        logical = _resolve(here, target, logical=True)
        physical = _resolve(here, target)
        if logical is None:
            moved = [here if not _readable(here) else _unread("`cd` to a computed path")]
        else:
            moved = [logical, _canon(physical)]
    return {State(m, here, True) for m in moved} | {failed}


def _keywords(masked_seg: str) -> list[str]:
    """The reserved words a simple command starts with, read from its text with quoted
    parts blanked, so a quoted `'fi'` is a word, never a keyword."""
    out: list[str] = []
    for t in masked_seg.split():
        if t in _RESERVED and (not out or out[-1] in _COMMAND_FOLLOWS):
            out.append(t)
        elif out[-1:] == ["time"] and t in ("-p", "--"):
            out.append(t)
        else:
            break
    return out


def _sets_sensitive(words: list[str]) -> str | None:
    """The variable among `_SENSITIVE` that one of `words` names (`HOME=x`, `CDPATH+=x`,
    `read HOME`, `export CDPATH`), or None."""
    for w in words:
        name = re.split(r"\+?=|\[", w, maxsplit=1)[0]
        if name in _SENSITIVE:
            return name
    return None


def _read(text: str, states: set[State], remote: bool, depth: int,
          poison: str | None = None) -> tuple[list[Cmd], set[State]]:
    """Every simple command `text` runs, with each directory it can run in, and the
    states the shell can be in after it. `poison` names a form already met that this
    reader does not follow: every directory in `text` is then unreadable."""
    if depth > MAX_DEPTH:
        return [Cmd([UNPARSED, text], [], None, remote, [], f"texts nested more than {MAX_DEPTH} deep",
                    True)], set()
    tag = next(_TAGS)
    text, substituted, _end, deferred, case = _scan(text, 0, False, tag)
    unparsed = []
    if case:
        poison = poison or "`case` in a command substitution"
        unparsed = [Cmd([UNPARSED, text], [], None, remote, [], "`case` in a command substitution", True)]
    # An escaped character is a word's, never an operator (`echo \)`).
    masked = re.sub(r"\\.", "  ", mask_inert(text), flags=re.S)
    code = mask_inert(text, keep=lambda _c, r: r.kind in ("single", "double"))
    heredocs = [r for r in inert_regions(text) if r.kind == "heredoc"]
    parsed = []
    for start, end, sep in simple_commands(masked):
        raw, redirects = _words(code[start:end])
        words, moved = _strip(raw)
        parsed.append((raw, words, redirects, moved, start, end, sep))
    out: list[Cmd] = unparsed
    for body in deferred:
        lost = _unread("a command substitution in a heredoc")
        out += _read(body, {State(lost, lost, True)}, remote, depth + 1, poison)[0]
    stack: list[tuple[set[State], set[State]]] = []  # per open subshell: (skipped, entered)
    pipe: tuple[set[State], set[State]] = (set(), set())
    blocks: list[tuple[str, set[State]]] = []  # open compounds: (closer, states its gate kept out)
    cdpath = bool(os.environ.get("CDPATH"))
    skip_close = False
    for k, (raw, words, redirects, moved, start, end, sep) in enumerate(parsed):
        prev = parsed[k - 1][6] if k else None
        exited = False
        keywords = _keywords(masked[start:end])
        lead = raw[:len(keywords)]
        lead += list(itertools.takewhile(lambda w: bool(_ASSIGNMENT.match(w)), raw[len(lead):]))
        shell_prog = raw[len(lead)] if len(raw) > len(lead) else ""
        if prev in ("|", "|&"):
            active, skipped = pipe[1], pipe[0]
        elif prev == "&&":
            active, skipped = {s for s in states if s.ok}, {s for s in states if not s.ok}
        elif prev == "||":
            active, skipped = {s for s in states if not s.ok}, {s for s in states if s.ok}
        else:
            active, skipped = states, set()
        if sep in ("|", "|&") and prev not in ("|", "|&"):
            pipe = (skipped, active)
        own = sep not in ("|", "|&", "&") and prev not in ("|", "|&") and not remote
        rejoin: set[State] = set()  # kept out of a compound that closes here, with their own status
        before = states
        if not poison and ((prev in ("|", "|&") and any(kw in _CLOSER_OF for kw in keywords))
                           or (sep in ("|", "|&") and any(kw in _CLOSERS for kw in keywords))):
            poison = "a compound command in a pipeline"
        for kw in keywords:
            if kw in _CLOSER_OF:
                blocks.append((_CLOSER_OF[kw], skipped))  # a gate before the compound keeps out all of it
                skipped = set()
            elif kw in _CLOSERS:
                if blocks and blocks[-1][0] == kw:
                    rejoin |= blocks.pop()[1]
                elif not poison:
                    poison = f"a `{kw}` this reader could not match"
        compound = bool(blocks)
        if not poison:
            name = _sets_sensitive([w for w in lead if _ASSIGNMENT.match(w)]) or \
                (_sets_sensitive(raw[len(lead) + 1:]) if shell_prog in _ASSIGNERS else None)
            if "function" in keywords or (len(raw) - len(lead) == 1 and sep == "(" and k + 1 < len(parsed)
                                      and not parsed[k + 1][0] and parsed[k + 1][6] == ")"):
                poison, skip_close = "a function this command defines", sep == "("
            elif "case" in keywords:
                poison = "`case`"
            elif shell_prog in _UNFOLLOWED:
                poison = _UNFOLLOWED[shell_prog]
            elif name:
                poison = f"setting `{name}`"
        # A substitution runs first, in a subshell, in the directory its command runs in.
        for m in _PLACEHOLDER.finditer(text, start, end):
            if int(m.group(1)) == tag:
                out += _read(substituted[int(m.group(2))], active, remote, depth + 1, poison)[0]
        if not raw:
            after = active  # the space around a subshell's parentheses: no command of its own
        elif shell_prog == "cd" and (own or compound):
            # A compound command's body runs on across `;`, in a pipeline stage too.
            if compound or "!" in keywords:
                after = _lost(active, "a `cd` inside a compound command" if compound else "`! cd`") | _either(active)
            else:
                after = set().union(*(_cd(s, raw[len(lead) + 1:], cdpath) for s in active))
        elif shell_prog in _DIR_STACK and (own or compound):
            after = _lost(active, f"`{shell_prog}`")
        elif shell_prog == "exit" and own and not compound and "!" not in keywords and not poison:
            after = set()
            exited = True
        elif not words:
            after = _either(active)  # assignments and keywords: the status is a substitution's or a body's
        else:
            prog = os.path.basename(words[0])
            for here in {s.here for s in active}:
                if poison:
                    run_dir = _unread(poison)
                elif moved is not None:
                    run_dir = _resolve(here, moved) or (here if not _readable(here)
                                                        else _unread("`env -C` to a computed path"))
                else:
                    run_dir = here
                readable = _readable(run_dir)
                pipe_to: list[list[str]] = []
                j = k
                while parsed[j][6] in ("|", "|&") and j + 1 < len(parsed):
                    j += 1
                    if parsed[j][1]:
                        pipe_to.append(parsed[j][1])
                out.append(Cmd(words, redirects, run_dir if readable else None, remote, pipe_to,
                               None if readable else run_dir[1:], bool(poison)))
                for body, child_remote in _handed_on(words, text, code, heredocs, start, end, prog, remote):
                    fresh = {State(_unread("the session's directory on another host") if child_remote else run_dir,
                                   _unread("`cd -` in a new shell"), True)}
                    out += _read(body, fresh, child_remote, depth + 1, poison)[0]
            after = _either(active)
        after |= rejoin
        if poison:
            after = {State(_unread(poison), _unread(poison), s.ok) for s in after}
        states = _bounded(skipped | after)
        if before and not states and not exited:
            # Only a followed `exit` ends the shell; any other loss is this reader's.
            lost = _unread("a form this reader lost track of")
            states = {State(lost, lost, ok) for ok in (True, False)}
        if sep == "(" and not skip_close:
            stack.append((skipped, active))
            states = active
        elif sep == ")":
            if skip_close:
                skip_close = False
            elif stack:
                outside, entered = stack.pop()
                states = _bounded(outside | _either(entered))
    return out, states


def _herestring(seg: str) -> str | None:
    """The text a `<<<` here-string in `seg` gives, or None."""
    lexer = shlex.shlex(seg, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        tokens = list(lexer)
    except ValueError:
        return None
    for i, tok in enumerate(tokens[:-1]):
        if tok == "<<<":
            return tokens[i + 1]
    return None


def _handed_on(words, text, code, heredocs, start, end, prog, remote) -> list[tuple[str, bool]]:
    """Texts this command hands to a shell: (text, runs on another host)."""
    inner: list[tuple[str, bool]] = []
    if prog in _SHELLS:
        flag = next((i for i, w in enumerate(words[1:], 1) if re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", w)), None)
        if flag is not None:
            # bash reads options after `-c` too; the command is the first other word.
            j = flag + 1
            while j < len(words):
                w = words[j]
                if w == "--":
                    j += 1
                    break
                if w in ("-o", "+o", "-O", "+O"):
                    j += 2
                elif w.startswith(("-", "+")) and len(w) > 1:
                    j += 1
                else:
                    break
            if j < len(words):
                inner.append((words[j], remote))
        else:
            herestring = _herestring(code[start:end])
            if herestring is not None:
                inner.append((herestring, remote))
            script = next((w for w in words[1:] if not w.startswith(("-", "+"))), None)
            if script is None:
                inner += [(text[r.start:r.end], remote) for r in heredocs if start <= r.anchor < end]
            elif len(words) > words.index(script) + 1:  # `bash scripts/wt.sh <command>`
                inner.append((shlex.join(words[words.index(script) + 1:]), remote))
    elif prog == "ssh":
        _forwards, _host, i = _ssh_options(words)
        rest = words[i:]
        if rest:
            inner.append((" ".join(rest), True))
        else:
            inner += [(text[r.start:r.end], True) for r in heredocs if start <= r.anchor < end]
    elif prog == "eval":
        inner.append((" ".join(words[1:]), remote))
    elif _PYTHON.match(prog) or prog == "agent-github-token.py":
        k2 = 1 if _PYTHON.match(prog) else 0
        if k2 < len(words) and os.path.basename(words[k2]) == "agent-github-token.py" \
                and k2 + 2 < len(words) and words[k2 + 1] == "run":
            inner.append((shlex.join(words[k2 + 2:]), remote))
    return inner


def commands(text: str, cwd: str | None) -> list[Cmd]:
    """Every simple command `text` runs from `cwd`, once per directory it can run in."""
    start = cwd if cwd else _unread("the session's directory")
    return _read(text, {State(start, _unread("`cd -` to a directory set before this command"), True)},
                 False, 0)[0]


# ---------------------------------------------------------------------------
# The rules. Each returns the refusal's text (what happened, what to do instead),
# or None.
# ---------------------------------------------------------------------------

_HOOK_RUNNERS = {"commit", "merge", "push", "rebase", "am", "cherry-pick", "revert", "pull"}


def _git(cmd: Cmd) -> tuple[str | None, list[str], list[str], str | None]:
    """(subcommand, its arguments, -c settings, the directory git acts on)."""
    args, cfg, here = cmd.words[1:], [], cmd.cwd
    i = 0
    while i < len(args) and args[i].startswith("-"):
        a = args[i]
        if a == "-C" and i + 1 < len(args):
            # After a form that can redefine `git`, its -C decides nothing.
            here = None if cmd.poisoned else _resolve(here, args[i + 1]) if args[i + 1] else here
            i += 2
        elif a == "-c" and i + 1 < len(args):
            cfg.append(args[i + 1])
            i += 2
        elif a in ("--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"):
            if a == "--work-tree" and i + 1 < len(args):
                here = None if cmd.poisoned else _resolve(here, args[i + 1])
            i += 2
        else:
            if a.startswith("--work-tree="):
                here = None if cmd.poisoned else _resolve(here, a.split("=", 1)[1])
            i += 1
    if i >= len(args):
        return None, [], cfg, here
    return args[i], args[i + 1:], cfg, here


def _short_flags(args: list[str], takes: str = "", optional: str = "",
                 long_takes: frozenset[str] = frozenset()) -> set[str]:
    """The letters of every short-option cluster (`-qn` -> q, n). A cluster is read
    up to the first letter that takes a value: `takes` letters take the next word
    when they end the cluster (`-m "-n is ..."`), `optional` letters only an attached
    one (`-uno`). The word after a `long_takes` option (`--message X`) is a value."""
    out: set[str] = set()
    skip = False
    for a in args:
        if skip:
            skip = False
            continue
        if a == "--":
            break
        if a in long_takes:
            skip = True
        elif a.startswith("-") and not a.startswith("--") and len(a) > 1:
            for pos, ch in enumerate(a[1:], 1):
                out.add(ch)
                if ch in takes:
                    skip = pos == len(a) - 1
                    break
                if ch in optional:
                    break
    return out


# git(1) options whose value may follow as the next word, per subcommand read here.
_COMMIT_TAKES = frozenset({"--message", "--file", "--author", "--date", "--template", "--reuse-message",
                           "--reedit-message", "--fixup", "--squash", "--trailer", "--cleanup",
                           "--pathspec-from-file"})


def _help(args: list[str]) -> bool:
    return "--help" in args or "-h" in args


def git_rule(cmd: Cmd, resolver: Resolver, session: Checkout | None) -> str | None:
    if cmd.remote or os.path.basename(cmd.words[0]) != "git":
        return None
    sub, args, cfg, here = _git(cmd)
    if sub is None or _help(args):
        return None
    co = resolver.checkout(here) if here else None
    repo_guarded = co.guarded if co else bool(session and session.guarded and here is None)

    # Hook bypass: every checkout of a guarded repository.
    if repo_guarded:
        bypass = None
        if sub in _HOOK_RUNNERS and "--no-verify" in args:
            bypass = f"`git {sub} --no-verify`"
        elif sub == "commit" and "n" in _short_flags(args, takes="mFCct", optional="uS", long_takes=_COMMIT_TAKES):
            bypass = "`git commit -n` (`--no-verify`)"
        elif sub in _HOOK_RUNNERS and any(c.lower().startswith("core.hookspath=") for c in cfg):
            bypass = "`git -c core.hooksPath=`"
        elif sub == "config" and any(a.lower() == "core.hookspath" for a in args) and \
                len([a for a in args if not a.startswith("-")]) >= 2 and "--unset" not in args:
            bypass = "setting `core.hooksPath`"
        elif sub == "commit-tree":
            bypass = "`git commit-tree` (a commit no hook ran on)"
        if bypass:
            return (f"{bypass} skips the repository's git hooks, and the rule is never, not even on a local "
                    f"or scratch commit. Commit with porcelain `git commit` and let the hooks run; if one "
                    f"fails, fix what it names, or stop and say why it cannot run")

    forced = sub == "worktree" and args[:1] and args[0] in ("remove", "rm") and \
        (_long(args[1:], "--force", 3) or "f" in _short_flags(args[1:]))
    if here is None:
        if forced or _moves_or_discards(sub, args, None):
            form = cmd.unread if cmd.cwd is None else "`git -C` or `--work-tree` to a computed path"
            return _UNREADABLE.format(what=f"`git {sub}`", form=form,
                                      instead=f"`git -C <absolute path> {sub} …`")
        return None
    if co is None or not co.guarded:
        return None
    if forced:
        return _FORCED_REMOVAL.format(what=f"`git worktree {' '.join(args)}`")
    if co.is_primary:
        what = _moves_or_discards(sub, args, here)
        if what:
            return (f"`git {sub}` {what} of the primary checkout ({co.root}), which every thread without a "
                    f"worktree of its own and every release share; git does not guard it. Do this in a "
                    f"worktree of your own (the project's way to make one, or `git worktree add <dir> <rev>`)")
    return None


# The reader follows a closed set of forms (`_read`); a guarded verb whose directory
# another form decides is refused rather than guessed (orchestrator, 2026-12-13).
_UNREADABLE = ("{what} would run in a directory this guard cannot read ({form}), and it moves or discards a "
               "checkout or removes a worktree, so it may act on the primary checkout every lane shares. Put "
               "the directory in the command itself ({instead}) and run it as a command of its own, or after "
               "`cd` only to literal paths. A directory computed in the same line (`D=$(mktemp -d); cd $D`) "
               "cannot be read: make it in one call and name its literal path in the next")


# Why only these two (owner, 2026-12-12): git already refuses what would overwrite
# another lane's work; these are what it does not guard.
_FORCED_REMOVAL = ("{what} removes a worktree past git's own refusal, and that refusal is what keeps another "
                   "lane's uncommitted work. Remove it without --force; if git refuses, the work in it is "
                   "someone's: commit and push it if it is yours, otherwise leave it")


def _long(args: list[str], option: str, shortest: int) -> bool:
    """Whether `option` is given before any `--`, git taking any unambiguous prefix
    of a long option (`--for` is `--force`); `shortest` is the shortest it takes."""
    for a in args:
        if a == "--":
            return False
        name = a.split("=", 1)[0]
        if a.startswith("--") and len(name) >= shortest and option.startswith(name):
            return True
    return False


def _moves_or_discards(sub: str, args: list[str], here: str | None) -> str | None:
    """What `git <sub> <args>` does to a checkout's HEAD or files, when it moves or
    discards them; None for what only adds to them (commit, merge, pull) or reads.
    `here` None: the directory is unknown, and a name that may be a path is taken as a
    revision."""
    if sub in ("checkout", "switch"):
        return "moves the HEAD or replaces files"
    if sub == "reset":
        if _long(args, "--hard", 4) or _long(args, "--keep", 3) or _long(args, "--merge", 4):
            return "discards the uncommitted work"
        cut = args.index("--") if "--" in args else len(args)
        named = [a for a in args[:cut] if not a.startswith("-")]
        # One name and no path: a commit moves the HEAD, a path only unstages (git
        # itself refuses a name that is both). A commit and paths only unstage.
        if len(named) == 1 and cut == len(args) and not (here and os.path.lexists(os.path.join(here, named[0]))):
            return "moves the HEAD"
        return None
    if sub == "stash" and not (args[:1] and args[0] in ("list", "show", "create", "export")):
        return "takes away or replaces the uncommitted work"
    if sub == "clean":
        flags = _short_flags(args, takes="e", long_takes=frozenset({"--exclude"}))
        dry = ("n" in flags or _long(args, "--dry-run", 3)) and not _long(args, "--no-dry-run", 6)
        if not dry:
            return "deletes the untracked files"
    if sub == "restore":
        flags = _short_flags(args, takes="s", long_takes=frozenset({"--source", "--pathspec-from-file"}))
        staged = "S" in flags or _long(args, "--staged", 4)
        worktree = "W" in flags or _long(args, "--worktree", 3)
        if worktree or not staged:
            return "discards the uncommitted changes"
    if sub == "rm" and ("f" in _short_flags(args) or _long(args, "--force", 3)) and not _long(args, "--cached", 3):
        return "deletes modified files"
    return None


def worktree_rm_rule(cmd: Cmd, resolver: Resolver) -> str | None:
    """`rm -r` of a worktree's (or the primary checkout's) directory: a removal that
    git never gets to refuse."""
    if cmd.remote or os.path.basename(cmd.words[0]) != "rm":
        return None
    args = cmd.words[1:]
    flags = args[:args.index("--")] if "--" in args else args
    if not any(a in ("-r", "-R", "--recursive") or re.fullmatch(r"-[A-Za-z]*[rR][A-Za-z]*", a) for a in flags):
        return None
    operands = False
    for a in args:
        if a == "--" and not operands:
            operands = True
            continue
        if a.startswith("-") and not operands:
            continue
        if cmd.poisoned and not re.search(r"[$`]", a):
            # After a form that can redefine `rm`, no literal operand is read.
            return _UNREADABLE.format(what=f"`rm {' '.join(args)}`", form=cmd.unread,
                                      instead="`rm -r <absolute path>`")
        path = _resolve(cmd.cwd, a.rstrip("/") or a)
        if not path:
            # A relative operand in a directory the reader cannot place is refused; an
            # operand computed when the command runs (`rm -rf "$T"`) is not a directory
            # change, and passes as the module says.
            if cmd.cwd is None and not os.path.isabs(os.path.expanduser(a)) and not re.search(r"[$`*?]", a):
                return _UNREADABLE.format(what=f"`rm {' '.join(args)}`", form=cmd.unread,
                                          instead="`rm -r <absolute path>`")
            continue
        if os.path.islink(path) and not a.endswith("/"):
            continue
        co = resolver.checkout(path) if os.path.isdir(path) else None
        if co and co.guarded and co.root == _canon(path):
            return _FORCED_REMOVAL.format(what=f"`rm {' '.join(args)}`")
    return None


_PKILL_WITH_VALUE = {"-P", "--parent", "-g", "--pgroup", "-s", "--session", "-u", "--euid", "-U", "--uid",
                     "-G", "--group", "-t", "--terminal", "-F", "--pidfile", "--signal", "--ns", "--nslist",
                     "-q", "--queue"}


def pkill_rule(cmd: Cmd) -> str | None:
    prog = os.path.basename(cmd.words[0])
    if cmd.remote or prog not in ("pkill", "killall"):
        return None
    args = cmd.words[1:]
    i, operands = 0, []
    while i < len(args):
        a = args[i]
        if a == "--":
            operands += args[i + 1:]
            break
        if a.startswith("-") and len(a) > 1:
            i += 2 if a in _PKILL_WITH_VALUE else 1
            continue
        operands.append(a)
        i += 1
    if not operands or _help(args) or "-V" in args or "--version" in args:
        return None
    if "-0" in args or any(args[k] == "--signal" and args[k + 1:k + 2] == ["0"] for k in range(len(args))):
        return None  # signal 0 asks whether a process exists; it stops nothing
    return (f"`{prog} {' '.join(args)}` matches every process with that name or pattern on this machine, and "
            f"other chats run the same scripts. Stop only what is yours: the pid or process group you "
            f"started (`kill <pid>`, `pkill -P <pid>`), or the pids from `pgrep -f` whose cwd is your own "
            f"worktree")


def secrets_prune_rule(cmd: Cmd) -> str | None:
    w = cmd.words
    prog = os.path.basename(w[0])
    k = 1
    while k < len(w) and w[k].startswith("-"):  # `pnpm -s`, `node --no-warnings`
        k += 1
    if prog == "pnpm" and w[k:k + 1] == ["run"]:
        k += 1
    is_secrets = (prog == "pnpm" and w[k:k + 1] == ["secrets"]) or \
        (prog == "node" and k < len(w) and os.path.basename(w[k]) == "secrets.mjs")
    if not is_secrets or w[k + 1:k + 2] != ["prune"] or "--dry-run" in w or _help(w):
        return None
    env = None
    for k, a in enumerate(w):
        if a == "--env" and k + 1 < len(w):
            env = w[k + 1]
        elif a.startswith("--env="):
            env = a.split("=", 1)[1]
    if env is not None and not re.search(r"[$`]|prod|staging", env):
        return None
    return ("`secrets prune` on production or staging is the owner's, and only after the release that stops "
            "reading the name is in production. Say which names are left over (`--dry-run` lists them) and "
            "leave the prune to him")


def docker_prune_rule(cmd: Cmd) -> str | None:
    w = cmd.words
    if cmd.remote or os.path.basename(w[0]) != "docker" or w[1:3] != ["system", "prune"] or _help(w):
        return None
    return ("`docker system prune` removes the stopped containers, networks and build cache of every "
            "worktree's stack on this machine. Tear down your own stack with `scripts/teardown-worktree.sh`; "
            "for disk space, `docker image prune` or `docker builder prune`")


_CORPUS_HOST = re.compile(r"(?:^|@)(?:endoxia-)?corpus(?:[.:]|$)|\bcorpus\b")


def ssh_forward_rule(cmd: Cmd) -> str | None:
    w = cmd.words
    if os.path.basename(w[0]) != "ssh":
        return None
    forwards, i, _cmd = _ssh_options(w)
    host = w[i] if i < len(w) else ""
    if not forwards or not _CORPUS_HOST.search(host):
        return None
    return (f"an own `ssh -L` to the corpus box ({host}) is refused. Reach the production corpus only through "
            f"`pnpm corpus:tunnel` or `pnpm corpus:ask`")


_REMOVERS = {"rm", "unlink", "mv", "shred", "truncate"}


def cutover_lock_rule(cmd: Cmd) -> str | None:
    if os.path.basename(cmd.words[0]) not in _REMOVERS:
        return None
    if not any(os.path.basename(a) == ".corpus-cutover.lock" for a in cmd.words[1:]):
        return None
    return ("removing the corpus cutover lock lets a release and another corpus command change the corpus at "
            "once. Run your command under `corpus-cutover.sh hold -- <command>`; the lock frees itself when "
            "its holder ends")


APPROVAL_FILE = re.compile(r"(?:^|/)claude-tdd-workflow/release-approval\.json$")
_WRITERS = {"rm", "unlink", "mv", "tee", "truncate", "shred", "chmod", "chown", "ln", "touch", "install",
            "sed", "perl"}


def approval_file_rule(cmd: Cmd) -> str | None:
    prog = os.path.basename(cmd.words[0])
    args = cmd.words[1:]
    written = any(APPROVAL_FILE.search(t) for op, t in cmd.redirects if ">" in op)
    if prog in _WRITERS and not (prog in ("sed", "perl") and not any(a.startswith("-i") for a in args)):
        written = written or any(APPROVAL_FILE.search(a) for a in args)
    elif prog == "cp":
        operands = [a for a in args if not a.startswith("-")]
        written = written or bool(operands and APPROVAL_FILE.search(operands[-1]))
    elif prog == "dd":
        written = written or any(a.startswith("of=") and APPROVAL_FILE.search(a) for a in args)
    if not written:
        return None
    return ("~/.config/claude-tdd-workflow/release-approval.json is the owner's alone: no agent creates, edits "
            "or removes it. Read it if you need to, and ask the owner for a change")


def _fetches_key(w: list[str]) -> str | None:
    prog = os.path.basename(w[0])
    if prog == "az" and "keys" in w and "list" in w[w.index("keys"):]:
        return "az … keys list"
    if prog == "aws" and "secretsmanager" in w and "get-secret-value" in w:
        return "aws secretsmanager get-secret-value"
    if prog == "aws" and "iam" in w and "create-access-key" in w:
        return "aws iam create-access-key"
    return None


def key_to_disk_rule(cmd: Cmd) -> str | None:
    fetch = _fetches_key(cmd.words)
    if not fetch:
        return None
    if not _to_stdout_file(cmd.redirects) and not any(os.path.basename(w[0]) == "tee" for w in cmd.pipe_to):
        return None
    return (f"`{fetch}` writes a provider key into a file of your own, outside the secret store. Use the key "
            f"through `pnpm operator-env exec` or `pnpm secrets`, or run the probe through the staging stack; "
            f"if neither works, stop and say so")


_ENV_FILE = re.compile(r"^(?:\.env(?:\.[\w.-]+)?|operator\.env)$")
_ENV_EXAMPLE = re.compile(r"\.(?:example|sample|template|dist|defaults)$")
_PRINTERS = {"cat", "bat", "less", "more", "head", "tail", "nl", "strings", "xxd", "od", "tac", "batcat"}


def env_print_rule(cmd: Cmd) -> str | None:
    prog = os.path.basename(cmd.words[0])
    if prog not in _PRINTERS:
        return None
    if _to_stdout_file(cmd.redirects):
        return None  # a copy, not a print
    nxt = cmd.pipe_to[0] if cmd.pipe_to else []
    if prog == "cat" and nxt and os.path.basename(nxt[0]) in ("grep", "egrep", "rg") and not any(
            w == "-v" or w == "--invert-match" or re.fullmatch(r"-[A-Za-z]*v[A-Za-z]*", w) for w in nxt[1:]):
        return None  # `cat f | grep KEY` selects lines as `grep KEY f` does; `grep -v` masks afterwards
    for a in cmd.words[1:]:
        base = os.path.basename(a)
        if _ENV_FILE.match(base) and not _ENV_EXAMPLE.search(base):
            return (f"`{prog} {a}` prints every value of an env file, secrets included, and masking the "
                    f"output afterwards still prints them. Read only the keys you need: "
                    f"`grep -E '^(HOST|PORT)=' {a}`, presence with `grep -c '^NAME=' {a}`, names with "
                    f"`cut -d= -f1 {a}`")
    return None


SESSION_RULES = (pkill_rule, secrets_prune_rule, docker_prune_rule, ssh_forward_rule, cutover_lock_rule,
                 approval_file_rule, key_to_disk_rule, env_print_rule)

# Words without which no rule can fire: a command naming none of them is not read.
_TRIGGER = re.compile(r"git|\brm\b|pkill|killall|secrets|docker|ssh|corpus-cutover|release-approval|keys|"
                      r"get-secret-value|create-access-key|\.env|operator\.env")


def refusal(command: str, cwd: str | None, resolver: Resolver | None = None) -> str | None:
    """The first standing refusal `command` meets, run from `cwd`, or None."""
    if not command or not _TRIGGER.search(command):
        return None
    resolver = resolver or Resolver()
    if not resolver.guarded:
        return None
    session = resolver.checkout(cwd)
    session_guarded = bool(session and session.guarded)
    for cmd in commands(command, cwd):
        if cmd.words[0] == UNPARSED:
            if _GUARDED_VERB.search(cmd.words[1]):
                return (f"This guard cannot split this command into its commands ({cmd.unread}), so it cannot "
                        f"tell where its git or rm runs. Run that git or rm as a command of its own, with the "
                        f"directory in it: `git -C <absolute path> …` or `rm -r <absolute path>`")
            continue
        why = git_rule(cmd, resolver, session) or worktree_rm_rule(cmd, resolver)
        if why:
            return why
        if session_guarded:
            for rule in SESSION_RULES:
                why = rule(cmd)
                if why:
                    return why
    return None
