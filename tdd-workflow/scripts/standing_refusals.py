"""Standing refusals: commands the project's rules forbid outright, read
from the command text by bash-shape-guard.py (rule 5), in the process that hook
already runs, so they cost no extra start per Bash call.

ADVISORY, NOT A BOUNDARY, like the rest of that hook: shell is Turing-complete, and
this reads the shapes agents write, not every way to spell them. A path or value
computed when the command runs (`cd "$WT"`, `git -C "$X"`) cannot be read and passes,
except where named below.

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
        (`git worktree remove --force`, or `rm -r` of a worktree's directory). A separate
        clone under ~/scratch goes with `rm -r` once nothing in it would be lost
        (`_only_in_clone`).
      - A fetch from a short name into `refs/remotes/` (`_pruned_target`): git then
        deletes the reference every worktree shares.
      - A hook bypass on what is pushed: `git push` past its hooks (`--no-verify`,
        `-c core.hooksPath=`, `HUSKY=0`) and setting core.hooksPath, which switches the
        push's hook off for good. A commit may skip its hooks (`--no-verify`, `commit
        -n`, `-c core.hooksPath=`, `commit-tree`) where the checkout has a pre-push
        hook: that hook runs the same checks over every commit a push adds, however the
        commit was made. Where it has none (an older branch, no install), or where the
        checkout cannot be read, the commit's own hooks are the only ones and stay. Such
        a commit is pushed from a checkout whose hook runs too: git runs the hooks of the
        checkout a push starts in, and says nothing where there are none, so a push is
        refused there when what it pushes carries the hook file (`_unchecked_push`).
  * Every other rule applies when the session itself runs in a guarded repository.
    The one on reading an environment (env_reads.py) also reads the script files a command
    runs when the agent wrote them; not a repository's own scripts, one already on another
    host, or what a program prints of its own settings.
"""
from __future__ import annotations

import bisect
import functools
import itertools
import json
import os
import re
import shlex
import stat
import subprocess
import time
from typing import NamedTuple

import env_reads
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
        # One command is read several times (`refusal`); a clone is asked once.
        self.only_in_clone = functools.lru_cache(maxsize=None)(self._only_in_clone)
        self._clones_read_by: float | None = None

    def checkout(self, path: str | None) -> Checkout | None:
        if not path:
            return None
        if path not in self._cache:
            self._cache[path] = self._read(path)
        return self._cache[path]

    def _only_in_clone(self, root: str) -> list[str]:
        if self._clones_read_by is None:
            self._clones_read_by = time.monotonic() + _CLONES_READ_S
        return _only_in_clone(root, self._clones_read_by)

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
    env: tuple[str, ...] = ()  # the assignments before it (`X=1 git …`, `env X=1 git …`) and exported earlier
    end: list[tuple[str, str]] = []  # the redirections of the last command in its pipeline
    captured: bool = False  # inside a `$(…)`: its output does not join the output of the command around it
    line: int = 1  # the line of the text it stands on
    host: str = ""  # the ssh destination it runs on, with the options that reach it
    sudo: bool = False
    container: str = ""  # the container a `docker exec` runs it in; only the environment rule reads those
    script: str = ""  # the code a `node -e` runs
    around: str = ""  # the whole text run in that container
    at: str = ""  # the directory a `cd` in the command moved it to, on the host it runs on
    argument: bool = False  # the words after a script (`bash x.sh <words>`): perhaps a command, perhaps its data
    word_of: tuple[str, ...] = ()  # the command whose word it prints, as the `cat` in `ssh box "$(cat f)"`


class Script(NamedTuple):
    """A script file a command runs: its text is read for what it prints."""
    path: str
    text: str
    runs: Cmd  # the command that runs it
    remote: bool


_UNKNOWN = "\0unknown"
_REDIRECT_OP = re.compile(r"^(?:\d*|&)?(?:>>?|>\||<|<<-?|<<<|&>>?|>&|<>)$")
_CONTROL = {"if", "then", "elif", "else", "while", "until", "do", "{", "}", "!", "time", "done", "fi"}
# Programs that run the command in their arguments once (option words skipped; the
# ones taking a value as the next word listed).
_WRAPPERS = {
    "env": {"-u", "--unset", "-C", "--chdir", "-S", "--split-string"},
    "command": set(), "builtin": set(), "exec": {"-a"}, "nohup": set(), "nice": {"-n"},
    "sudo": {"-u", "-g", "-h", "-p", "-C", "-U", "-r", "-t", "-D"},
    "timeout": {"-s", "--signal", "-k", "--kill-after"}, "stdbuf": set(), "ionice": {"-c", "-n", "-p"},
    "xargs": {"-a", "-d", "-E", "-I", "-J", "-L", "-n", "-P", "-R", "-S", "-s"},
    "setsid": set(), "caffeinate": set(), "chronic": set(),
}
_SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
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


_QUOTED = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"|\\.", re.S)


def _words(seg: str) -> tuple[list[str], list[tuple[str, str]]]:
    # Inside double quotes the shell drops the backslash of `\$` and "\`"; shlex keeps it. In single quotes it stays.
    seg = _QUOTED.sub(lambda m: re.sub(r"\\(.)", lambda e: e[1] if e[1] in "$`" else e[0], m[0], flags=re.S)
                      if m[0][0] == '"' else m[0], seg)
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
            if not (tok.endswith("&") and (target.isdigit() or target == "-")) and (
                    tok == "<" or not tok.startswith("<")):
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


def _stdout_moved(redirects: list[tuple[str, str]]) -> bool:
    """Whether standard output goes anywhere else, /dev/null included."""
    return _to_stdout_file([(op, "file" if target == "/dev/null" else target) for op, target in redirects])


def _strip(words: list[str]) -> tuple[list[str], str | None, tuple[str, ...]]:
    """The words from the program a simple command runs, and the directory an
    `env -C` / `env --chdir` moves it to (None when it does not move it), and the
    assignments it runs under."""
    moved = None
    env: list[str] = []
    i = 0
    while i < len(words):
        w = words[i]
        name = os.path.basename(w)
        if _ASSIGNMENT.match(w) or w in _CONTROL:
            env += [w] if w not in _CONTROL else []
            i += 1
        elif name in _WRAPPERS:
            takes = _WRAPPERS[name]
            i += 1
            while i < len(words) and (words[i].startswith("-") or (name == "env" and _ASSIGNMENT.match(words[i]))):
                if name == "env" and words[i] in ("-C", "--chdir") and i + 1 < len(words):
                    moved = words[i + 1]
                elif name == "env" and words[i].startswith(("--chdir=", "-C")) and len(words[i]) > 2:
                    moved = words[i].split("=", 1)[1] if words[i].startswith("--") else words[i][2:]
                env += [words[i]] if _ASSIGNMENT.match(words[i]) else []
                i += 2 if words[i] in takes else 1
            if name == "timeout" and i < len(words):
                i += 1  # the duration
        else:
            break
    return words[i:], moved, tuple(env)


def _resolve(base: str | None, path: str, logical: bool = False) -> str | None:
    """`path` from `base`. The kernel resolves `..` after the symlink before it (`git -C
    link/..`, `rm -r link/../x` act on the link target's parent), so `..` is kept for the
    resolver's realpath; only the shell's own `cd`, which is logical (`cd -L`), collapses
    it here."""
    if not path or re.search(r"[$`*?]", path) or base == _UNKNOWN:
        return None
    path = os.path.expanduser(path)
    joined = path if os.path.isabs(path) else os.path.join(base, path) if base else None
    if joined is None:
        return None
    return os.path.normpath(joined) if logical else joined


_HEREDOC_START = re.compile(r"<<(-?)[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")


def _heredoc_bodies(text: str, i: int, pending: list[tuple[str, bool]]) -> int:
    """The offset past the bodies of the heredocs `pending`, read from `i` (the
    start of the line after their `<<WORD`)."""
    n = len(text)
    for word, dash in pending:
        while i < n:
            end = text.find("\n", i)
            end = n if end == -1 else end
            line = text[i:end]
            i = end + 1
            if (line.lstrip("\t") if dash else line) == word:
                break
    pending.clear()
    return min(i, n)


def _placeholder(tag: int, index: int, body: str) -> str:
    """One word standing for a substitution's output: computed (it starts with `$`),
    and naming the body's words, so `ssh "$(boxes login production corpus)"` still
    reads which box it reaches. `tag` names the reading that made it: a text handed
    on to a shell carries its parent's placeholders, already read there."""
    return f"$SUB{tag}x{index}:" + re.sub(r"[^\w.:@-]+", "-", body)[:200]


_PLACEHOLDER = re.compile(r"\$SUB(\d+)x(\d+):")
_TAGS = itertools.count()


def _scan(text: str, start: int, inner: bool, tag: int = 0) -> tuple[str, list[str], int]:
    """Read `text` from `start` as the shell does, lifting out every command
    substitution (`$(...)`, backticks; inside double quotes too, never inside single
    quotes or a heredoc body): returns the text with each replaced by a placeholder, their
    bodies, and, for `inner`, the offset of the `)` that closes the substitution."""
    out: list[str] = []
    bodies: list[str] = []
    pending: list[tuple[str, bool]] = []
    i, n, dq, depth = start, len(text), False, 0
    while i < n:
        c = text[i]
        if c == "\\":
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
        elif text.startswith("$(", i) and not text.startswith("$((", i):
            _o, _b, close = _scan(text, i + 2, True)
            bodies.append(text[i + 2:close])
            out.append(_placeholder(tag, len(bodies) - 1, bodies[-1]))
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
            pending.append((m.group(3), m.group(1) == "-"))
            out.append(m.group(0))
            i = m.end()
        elif c == "\n" and pending:
            j = _heredoc_bodies(text, i + 1, pending)
            out.append(text[i:j])
            i = j
        elif inner and c in "()":
            depth += 1 if c == "(" else -1
            if depth < 0:
                return "".join(out), bodies, i
            out.append(c)
            i += 1
        else:
            out.append(c)
            i += 1
    return "".join(out), bodies, n


# Every combination of logical and physical is read for this many of a command's `cd`s
# (16 readings); past them the rest are read all logical and all physical. Four cds that
# each cross a link and then `..` are more than an agent's command holds.
MIXED_CDS = 4


class CdReading:
    """Which `cd`s a reading takes physically (`cd -P`, `set -P`): bit i of `mask` for the
    i-th cd met, nested readings included. `seen` counts the cds met, `missing` says that
    one named a directory that is not there. With `fails` such a cd fails, as it does in
    the shell: the commands after it run where the shell already was."""

    def __init__(self, mask: int = 0, fails: bool = False):
        self.mask, self.seen, self.fails, self.missing = mask, 0, fails, False
        self.scripts: list[Script] = []

    def physical(self) -> bool:
        taken = bool(self.mask >> self.seen & 1)
        self.seen += 1
        return taken


def _reads_script(text: str) -> bool:
    """Whether `text` runs a shell that reads its commands from standard input (`bash -s`, `cd x && sudo bash`)."""
    for start, end, _sep in simple_commands(mask_inert(text)):
        words = _strip(_words(text[start:end])[0])[0]
        if not words or os.path.basename(words[0]) not in _SHELLS:
            continue
        args = iter(words[1:])
        for w in args:
            if not w.startswith(("-", "+")) or re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", w):
                break  # a script file, or its commands in the next word
            if w == "-s":
                return True
            if re.fullmatch(r"[-+][A-Za-z]*[oO]", w):
                next(args, None)  # the option's name (`-euo pipefail`)
        else:
            return True
    return False


_BLOCKS = {"{", "do", "if", "}", "done", "fi"}


def _pipeline(parsed: list, k: int) -> tuple[list[list[str]], list[tuple[str, str]], int]:
    """The later commands of the pipeline of command `k`, the redirections of its last one, and its place."""
    pipe_to, j = [], k
    while parsed[j][5] in ("|", "|&") and j + 1 < len(parsed):
        j += 1
        if parsed[j][0]:
            pipe_to.append(parsed[j][0])
    return pipe_to, parsed[j][1], j


def _uncalled(text: str, programs: list[str]) -> list[tuple[int, int]]:
    """The bodies of the functions no command of `text` calls by itself: `get() { grep … .env; }` with
    `X=$(get PORT)` prints nothing."""
    spans = []
    for m in re.finditer(r"([\w-]+)\s*\(\s*\)\s*\{", text):
        depth, i = 1, m.end()
        while i < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
        if programs.count(m.group(1)) <= 1:  # its definition reads as one
            spans.append((m.start(), i))
    return spans


_SCRIPT_MAX_BYTES = 64 * 1024  # an agent's own script is a few KB; a larger one is a tool or data, and slow to read
_SCRIPT_TRIGGER = re.compile(r"\benv\b|printenv|environ|\.env|docker|\bdeclare\b|\bexport\s*(?:-p|$|[|;&)\n])", re.M)


def _script_text(path: str, cwd: str | None, written: dict[str, str]) -> str | None:
    """The text of a script an agent wrote itself: a heredoc of the same command, or a file outside
    every checkout (a repository's own scripts are reviewed there)."""
    if os.path.basename(path) in written:
        return written[os.path.basename(path)]
    full = _resolve(cwd, path)
    if not full or not os.path.isfile(full) or os.path.getsize(full) > _SCRIPT_MAX_BYTES or not os.access(full, os.R_OK):
        return None
    at = os.path.dirname(_canon(full))
    while at != os.path.dirname(at):
        if os.path.exists(os.path.join(at, ".git")):
            return None
        at = os.path.dirname(at)
    with open(full, encoding="utf-8", errors="replace") as f:
        return f.read()


class _FailedCd:
    """What still runs after a `cd` that failed. `cd x && a; b` skips a and runs b, `cd x ||
    exit; b` runs nothing more. A level is the number of groups and blocks open around a command."""

    def __init__(self):
        self.errexit = False
        self.cut: int | None = None  # the level of an `&&` chain that stopped
        self.branch: int | None = None  # the level of a `|| …` that is running
        self.gone: int | None = None  # the subshells open where the shell left

    def skips(self, before: str, level: int, subshells: int) -> bool:
        """Whether the command after the separator `before` does not run."""
        if self.gone is not None and subshells < self.gone:
            self.gone = None  # only the subshell left
        if self.gone is not None:
            return True
        ends = before in (";", "\n", "&")
        if self.branch is not None and (level < self.branch or level == self.branch and ends):
            self.branch = None
        if self.cut is not None:
            if level < self.cut:
                self.cut = level  # `(cd x && a) && b`: the group failed with it
            elif level == self.cut and (ends or before == "||"):
                self.cut = None
        return self.cut is not None

    def met(self, after: str, level: int, subshells: int) -> None:
        """A cd failed, with the separator `after` behind it."""
        if after == "&&":
            self.cut = level
        elif after == "||":
            self.branch = level
        elif self.errexit:
            self.gone = subshells

    def ran(self, words: list[str], subshells: int) -> None:
        if words[0] == "set" and any(re.fullmatch(r"-[a-z]*e[a-z]*|errexit", w) for w in words[1:]):
            self.errexit = True
        elif self.branch is not None and words[0] in ("exit", "return", "continue", "break"):
            self.gone = subshells


def commands(text: str, cwd: str | None, remote: bool = False, depth: int = 0,
             reading: CdReading | None = None, env: tuple[str, ...] = ()) -> list[Cmd]:
    """Every simple command `text` runs, in order, with the directory it runs in, each `cd`
    taken logically (bash's default) or physically as `reading` says, and the assignments
    it runs under, `env` those of the shell that runs `text`."""
    if depth > 4:
        return []
    reading = reading or CdReading()
    tag = next(_TAGS)
    text, substituted, _end = _scan(text, 0, False, tag)
    masked = mask_inert(text)
    code = mask_inert(text, keep=lambda _c, r: r.kind in ("single", "double"))
    heredocs = [r for r in inert_regions(text) if r.kind == "heredoc"]
    segs = simple_commands(masked)
    parsed: list[tuple[list[str], list[tuple[str, str]], str | None, int, int, str]] = []
    envs: list[tuple[str, ...]] = []
    sudos: list[bool] = []
    tested: list[bool] = []  # an `if`, `while` or `!` reads how it ended
    opened: list[list[str]] = []  # the words that open or close a block before each command
    written: dict[str, str] = {}  # the files this text writes with a heredoc
    for start, end, sep in segs:
        words, redirects = _words(code[start:end])
        typed = words
        words, moved, own = _strip(words)
        before_it = [os.path.basename(w) for w in typed[:len(typed) - len(words)]]
        if not words and "env" in before_it and not {"-v", "-V", "--version", "--help"} & set(typed):
            words = ["env"]  # run without a command it prints the environment
        elif not words and before_it[-1:] != [] and "xargs" in before_it:
            words = typed[before_it.index("xargs"):]  # run without a command it prints what it reads
        sudos.append("sudo" in before_it)
        tested.append(bool({"if", "elif", "while", "until", "!"} & set(typed[:len(typed) - len(words)])))
        opened.append([w for w in itertools.takewhile(lambda w: w in _CONTROL, typed) if w in _BLOCKS])
        parsed.append((words, redirects, moved, start, end, sep))
        if words and os.path.basename(words[0]) in ("cat", "tee"):
            body = next((text[r.start:r.end] for r in heredocs if start <= r.anchor < end), None)
            for target in [t for op, t in redirects if ">" in op] + (
                    [w for w in words[1:] if not w.startswith("-")] if words[0] == "tee" else []):
                if body is not None:
                    written[os.path.basename(target)] = body
        if words[:1] == ["export"]:
            env += tuple(w for w in words[1:] if _ASSIGNMENT.match(w))
        envs.append(env + own)
    # Where each line of the text as typed ends: a substitution's own lines count at its place.
    breaks = sorted([m.start() for m in re.finditer("\n", text)] + [
        m.start() for m in _PLACEHOLDER.finditer(text) if int(m.group(1)) == tag
        for _ in range(substituted[int(m.group(2))].count("\n"))])
    out: list[Cmd] = []
    here, before = cwd, cwd
    stack: list[tuple[str | None, str | None, int, bool]] = []
    blocks: list[int] = []  # where in `out` each open `{`, `do` and `if` starts
    closed_at, reader = -2, ""  # the last closed `(…)`, and what reads the open `<(…)`
    there = ""  # where a `cd` moved it, on the host it runs on
    bodies = _uncalled(text, [w[0] for w, *_rest in parsed if w])
    failed = _FailedCd()

    def regroup(first: int, k: int, own: list[tuple[str, str]]) -> None:
        """A group's own redirection and pipe (`{ …; } > f`, `(…) | sort`) hold for each command in it."""
        after = _pipeline(parsed, k)
        own = [(op, target) for op, target in own if ">" in op]  # its input is read by whichever command asks first
        if after[0] or own or after[1]:
            for i, c in enumerate(out[first:], first):
                if not c.captured and not _stdout_moved(c.end):
                    out[i] = c._replace(pipe_to=c.pipe_to + after[0], end=c.end + after[1], redirects=c.redirects + (
                        [] if c.pipe_to or after[0] else own))

    def closed(group, k: int) -> tuple[str | None, str | None]:
        nonlocal closed_at
        closed_at = k
        if k + 1 < len(parsed) and not parsed[k + 1][0]:
            regroup(group[2], k + 1, parsed[k + 1][1])
        if group[3]:
            out[group[2]:] = [c._replace(captured=True) for c in out[group[2]:]]
        return group[0], group[1]

    for k, (words, redirects, moved, start, end, sep) in enumerate(parsed):
        if k and parsed[k - 1][5] == "(":
            # `source <(…)`, `done < <(…)`: what is in it is read, not printed, unless a printer reads it.
            if parsed[k - 1][0]:
                reader = os.path.basename(parsed[k - 1][0][0])
            elif opened[k - 1] or closed_at != k - 2:  # else a second `<(…)` of the same command
                reader = ""
            stack.append((here, before, len(out), text[:start].endswith("<(") and reader not in env_reads._READERS))
        pipe_to, last_end, j = _pipeline(parsed, k)
        skipped = reading.fails and k and failed.skips(parsed[k - 1][5], len(stack) + len(blocks), len(stack))
        for w in opened[k]:
            if w in ("{", "do", "if"):
                blocks.append(len(out))
            elif blocks:
                regroup(blocks.pop(), k, redirects)
        if skipped:
            if sep == ")" and stack:
                here, before = closed(stack.pop(), k)
            continue
        line = 1 + bisect.bisect_left(breaks, start)
        # A substitution runs first, in the directory its command runs in.
        for m in _PLACEHOLDER.finditer(text, start, end):
            if int(m.group(1)) == tag:
                # `echo "$(…)"` prints it, into its own pipe; any other command uses it.
                shown = bool(words) and os.path.basename(words[0]) in ("echo", "printf") and not _stdout_moved(redirects)
                body = re.sub(r"^\s*<\s*([^<(\s]\S*)\s*$", r"cat \1", substituted[int(m.group(2))])  # `$(<f)` is `$(cat f)`
                out += [c._replace(captured=c.captured or not shown, line=line, word_of=c.word_of or tuple(
                    words if any(m.group(0) in w for w in words) else ()),
                                   pipe_to=c.pipe_to + (pipe_to if shown else [])) for c in commands(
                    body, None if here == _UNKNOWN else here, remote, depth + 1, reading,
                    envs[k])]
        if not words:
            if sep == ")" and stack:
                here, before = closed(stack.pop(), k)
            continue
        if words == ["env"] and (parsed[j][5] == ")" and not stack or text[:start].endswith("=(")):
            continue  # a pattern of a `case` (`env | */env)`) or a list's first word (`RUN=(env A=1)`), no command
        prog = os.path.basename(words[0])
        failed.ran(words, len(stack))
        if prog in ("cd", "pushd") and not remote:
            if sep not in ("|", "|&", "&") and not (k and parsed[k - 1][5] in ("|", "|&")):
                flags = list(itertools.takewhile(lambda w: w.startswith("-") and w not in ("-", "--"), words[1:]))
                rest = words[1 + len(flags):]
                rest = rest[1:] if rest[:1] == ["--"] else rest
                target = rest[0] if rest else "~"
                physical = reading.physical()
                new = before if target == "-" else _resolve(here, target, logical=not physical)
                missing = bool(new) and new != _UNKNOWN and not tested[k] and not os.path.isdir(new)
                reading.missing = reading.missing or missing
                if missing and reading.fails:
                    failed.met(sep, len(stack) + len(blocks), len(stack))
                else:
                    # A physical `cd` leaves the shell in the link's target, so later `..` start there.
                    here, before = (_canon(new) if new and new != _UNKNOWN and physical else new) or _UNKNOWN, here
            if sep == ")" and stack:
                here, before = closed(stack.pop(), k)
            continue
        if here == _UNKNOWN:
            run_dir = None
        elif moved is not None:
            run_dir = _resolve(here, moved) if moved else here
        else:
            run_dir = here
        if prog == "cd" and remote:
            target = next((w for w in words[1:] if not w.startswith("-")), "~")
            there = target if target.startswith(("/", "~", "$")) or not there else os.path.join(there, target)
        elif not remote and run_dir and run_dir != cwd:
            there = run_dir
        host = env_reads.docker_host(words, envs[k]) if prog in ("docker", "docker-compose") else ""
        this = Cmd(words, redirects, run_dir, remote, pipe_to, envs[k], parsed[j][1], line=line, sudo=sudos[k],
                   host=host, at=there, captured=any(a <= start < b for a, b in bodies))
        stdin = [text[r.start:r.end] for r in heredocs if start <= r.anchor < end]
        this = this._replace(script=env_reads.program_text(words, stdin))
        out.append(this)
        elevated = sudos[k]
        ran: list[tuple[str, bool]] = []  # the script files it runs, and whether on another host
        # Texts this command hands to a shell.
        inner: list[tuple[str, bool]] = []
        handed = None  # the one that is the words after a script
        if prog in _SHELLS:
            for i, w in enumerate(words[1:], 1):
                if re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", w) and i + 1 < len(words):
                    inner.append((words[i + 1], remote))
                    break
            else:
                script = next((w for w in words[1:] if not w.startswith(("-", "+"))), None)
                if script is None:
                    inner += [(body, remote) for body in stdin]
                    ran += [(target, remote) for op, target in redirects if op in ("<", "0<")]
                else:
                    ran.append((script, remote))
                if script and len(words) > words.index(script) + 1:  # `bash scripts/wt.sh <command>`
                    handed = shlex.join(words[words.index(script) + 1:])
                    inner.append((handed, remote))
        elif prog in ("source", ".") and len(words) > 1 and not env_reads.is_env_file(words[1]) or (
                "/" in words[0] and words[0].endswith(".sh")):
            ran.append((words[1] if prog in ("source", ".") else words[0], remote))
        elif prog == "ssh":
            _forwards, at, i = _ssh_options(words)
            rest = words[i:]
            host = env_reads.ssh_destination(words, at)
            elevated = _reads_script(" ".join(rest)) and re.search(r"\bsudo\b", " ".join(rest)) is not None
            if rest:
                inner.append((" ".join(rest), True))
            if not rest or _reads_script(" ".join(rest)):
                inner += [(body, True) for body in stdin]
                ran += [(target, True) for op, target in redirects if op in ("<", "0<")]
                if k and parsed[k - 1][5] == "|" and parsed[k - 1][0][:1] == ["cat"]:
                    ran += [(w, True) for w in parsed[k - 1][0][1:]]
        elif prog == "eval":
            inner.append((" ".join(words[1:]), remote))
        elif _PYTHON.match(prog) or prog == "agent-github-token.py":
            k2 = 1 if _PYTHON.match(prog) else 0
            if k2 < len(words) and os.path.basename(words[k2]) == "agent-github-token.py" \
                    and k2 + 2 < len(words) and words[k2 + 1] == "run":
                inner.append((shlex.join(words[k2 + 2:]), remote))
        for path, is_remote in ran:
            # On another host `bash <file>` runs a file of that host; one sent on standard input is ours.
            if not remote and not reading.mask and (body := _script_text(path, run_dir, written)) is not None:
                reading.scripts.append(Script(path, body, this._replace(host=host, sudo=elevated), is_remote))
        within = env_reads.container_command(words)
        if within:
            command = shlex.join(within[1])
            for body in [command, *(stdin if _reads_script(command) else [])]:
                for c in commands(body, None, True, depth + 1, CdReading(), ()):
                    moved_on = c.captured or _stdout_moved(c.end)
                    out.append(c._replace(
                        container=within[0], host=host, around=body, script=env_reads.program_text(c.words, stdin), line=line,
                        sudo=sudos[k], pipe_to=c.pipe_to + ([] if moved_on else pipe_to),
                        end=c.end + ([] if moved_on else parsed[j][1]),
                        redirects=c.redirects + ([] if c.pipe_to or pipe_to else redirects)))
        for body, is_remote in inner:
            for n, c in enumerate(commands(body, None if is_remote else run_dir, is_remote, depth + 1, reading, envs[k])):
                # What reaches its standard output goes where the command that runs it sends its own.
                if not c.captured and not _stdout_moved(c.end):
                    c = c._replace(pipe_to=c.pipe_to + pipe_to, end=c.end + parsed[j][1],
                                   redirects=c.redirects + ([] if c.pipe_to or pipe_to else redirects))
                out.append(c._replace(line=line, host=c.host or host, at=c.at or ("" if prog == "ssh" or c.remote and not remote else there),
                                      argument=c.argument or not n and body is handed,
                                      captured=c.captured or this.captured,
                                      sudo=c.sudo or sudos[k] or elevated and body in stdin))
        if sep == ")" and stack:
            here, before = closed(stack.pop(), k)
    return out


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
            here = _resolve(here, args[i + 1]) if args[i + 1] else here
            i += 2
        elif a == "-c" and i + 1 < len(args):
            cfg.append(args[i + 1])
            i += 2
        elif a in ("--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"):
            if a == "--work-tree" and i + 1 < len(args):
                here = _resolve(here, args[i + 1])
            i += 2
        else:
            if a.startswith("--work-tree="):
                here = _resolve(here, a.split("=", 1)[1])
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


_HOOKS_PATH = re.compile(r"^\s*hookspath\s*=\s*(\S+)\s*$", re.M | re.I)


def has_pre_push_hook(co: Checkout) -> bool:
    """Whether a push from this checkout runs a pre-push hook of the repository's: git's
    hooks directory holds one, and where that is husky's (`.husky/_`, whose every hook only
    starts the file of its name beside it, and which an install makes) that file is there too."""
    try:
        with open(os.path.join(co.primary, ".git", "config")) as f:
            named = _HOOKS_PATH.findall(f.read())
    except OSError:
        return False
    hooks = os.path.join(co.root, named[-1]) if named else os.path.join(co.primary, ".git", "hooks")
    hook = os.path.join(hooks, "pre-push")
    if not os.access(hook, os.X_OK):
        return False
    husky = os.path.basename(hooks.rstrip("/")) == "_"
    return not husky or os.path.isfile(os.path.join(os.path.dirname(hooks.rstrip("/")), "pre-push"))


_PUSH_TAKES = frozenset({"-o", "--push-option", "--repo", "--receive-pack", "--exec"})
_HOOK_FILE = ".husky/pre-push"


def _pushed(args: list[str]) -> list[str]:
    """What a `git push` pushes, as revisions of its checkout: a refspec's source, or HEAD
    where the command names none. A deletion pushes nothing."""
    if "-d" in args or "--delete" in args:
        return []
    named, i = [], 0
    while i < len(args):
        if not args[i].startswith("-"):
            named.append(args[i])
        i += 2 if args[i] in _PUSH_TAKES else 1
    sources = [spec.lstrip("+").split(":", 1)[0] for spec in named[1:]]
    return [s for s in sources if s] if sources else ["HEAD"]


def _unchecked_push(args: list[str], co: Checkout) -> str | None:
    """The revision a push from `co` would send past the repository's own pre-push hook: `co`
    runs none (an older branch, no install), and the pushed tree carries the hook's file, so
    its commits may have skipped theirs. One that cannot be read here (computed, or made by
    the same command) is judged by HEAD and by the remote's main branch."""
    def git(*words: str) -> bool:
        try:
            return subprocess.run(["git", "-C", co.root, *words], capture_output=True, timeout=5).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False
    pushed = _pushed(args)
    if not pushed or has_pre_push_hook(co):
        return None
    for source in pushed:
        known = git("rev-parse", "--verify", "--quiet", "--end-of-options", source + "^{commit}")
        for rev in (source,) if known else ("HEAD", "refs/remotes/origin/main"):
            if git("cat-file", "-e", f"{rev}:{_HOOK_FILE}"):
                return source
    return None


def _pruned_target(args: list[str]) -> tuple[str, str] | None:
    """(source, target) of a fetch that writes `refs/remotes/…` from a short name (`main`, `pull/5/head`). git 2.53.0 with
    `fetch.prune` deletes that target when it is up to date; origin/main went twice on 2026-12-23."""
    if "--no-prune" in args:
        return None
    for arg in args:
        source, colon, target = arg.partition(":")
        if colon and target.startswith("refs/remotes/") and not re.match(r"\+?(?:refs/|[0-9a-f]{40}$|$)", source):
            return source, target
    return None


def git_rule(cmd: Cmd, resolver: Resolver, session: Checkout | None) -> str | None:
    if cmd.remote or os.path.basename(cmd.words[0]) != "git":
        return None
    sub, args, cfg, here = _git(cmd)
    if sub is None or _help(args):
        return None
    co = resolver.checkout(here) if here else None
    repo_guarded = co.guarded if co else bool(session and session.guarded and here is None)

    # Hook bypass: what is pushed, and a commit no push would check.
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
        elif sub == "push" and "HUSKY=0" in cmd.env:
            bypass = "`HUSKY=0 git push`"
        if bypass and sub not in ("push", "config") and co and has_pre_push_hook(co):
            bypass = None  # the push runs these checks over every commit it adds
        if bypass and sub in ("push", "config"):
            return (f"{bypass} keeps the repository's checks off what is pushed. Commits may skip their hooks "
                    f"in a checkout with a pre-push hook, because the push checks them; so push with plain "
                    f"`git push`, and if its hook fails, fix what it names")
        if bypass:
            return (f"{bypass} skips the repository's git hooks, and no pre-push hook that would check the commit "
                    f"later was found where it runs. Commit with `git commit` and let the hooks run, or run it "
                    f"(by a literal path) in a checkout that has `.husky/pre-push` and an install; if a hook "
                    f"fails, fix what it names, or stop and say why it cannot run")

    if co is None or not co.guarded:
        return None
    if sub == "fetch" and not _is_scratch(co.primary) and (lost := _pruned_target(args)):
        source, target = lost
        return (f"`git fetch … {source}:{target}` can delete `{target}`, which every worktree here reads: with "
                f"`fetch.prune` on, git takes the target of a short name for one that is gone from the remote. "
                f"Run the same command as `git fetch --no-prune …`, or fetch `{source.lstrip('+')}` without a target")
    unchecked = _unchecked_push(args, co) if sub == "push" else None
    if unchecked:
        return (f"no pre-push hook runs in {co.root}, and what this pushes (`{unchecked}`) comes from a branch "
                f"that has one: its commits may have skipped their hooks, and nothing here would check them. "
                f"No install is needed: push the same commit from another worktree of this clone (`git worktree "
                f"list`) that has `{_HOOK_FILE}` and its packages, `cd <that worktree> && git push origin "
                f"<commit id>:refs/heads/<branch>`. Or make this checkout so: `bash scripts/worktree-deps.sh` "
                f"installs, and merging main brings the file")
    if sub == "worktree" and args[:1] and args[0] in ("remove", "rm") and \
            (_long(args[1:], "--force", 3) or "f" in _short_flags(args[1:])):
        return _FORCED_REMOVAL.format(what=f"`git worktree {' '.join(args)}`")
    if co.is_primary:
        what = _moves_or_discards(sub, args, here)
        if what:
            return (f"`git {sub}` {what} of the primary checkout ({co.root}), which every thread without a "
                    f"worktree of its own and every release share; git does not guard it. Do this in a "
                    f"worktree of your own (the project's way to make one, or `git worktree add <dir> <rev>`)")
    return None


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


def _moves_or_discards(sub: str, args: list[str], here: str) -> str | None:
    """What `git <sub> <args>` does to a checkout's HEAD or files, when it moves or
    discards them; None for what only adds to them (commit, merge, pull) or reads."""
    if sub in ("checkout", "switch"):
        return "moves the HEAD or replaces files"
    if sub == "reset":
        if _long(args, "--hard", 4) or _long(args, "--keep", 3) or _long(args, "--merge", 4):
            return "discards the uncommitted work"
        cut = args.index("--") if "--" in args else len(args)
        named = [a for a in args[:cut] if not a.startswith("-")]
        # One name and no path: a commit moves the HEAD, a path only unstages (git
        # itself refuses a name that is both). A commit and paths only unstage.
        if len(named) == 1 and cut == len(args) and not os.path.lexists(os.path.join(here, named[0])):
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


def _own_clone(co: Checkout) -> bool:
    """A separate clone an agent made in its scratch directory: `.git` is its own directory."""
    return co.root == co.primary and os.path.join(co.root, "").startswith(_canon_roots(SCRATCH_ROOTS[:1]))


# For every clone one command names, together: a hook past its own 10 seconds refuses
# nothing. The slowest of 40 real clones took 0.7 s (2026-12-25).
_CLONES_READ_S = 6


def _only_in_clone(root: str, deadline: float) -> list[str]:
    """What `rm -r` of the clone at `root` would lose for good, each as a phrase; ignored
    files (packages, builds) do not count. What git does not answer by `deadline` counts as work."""
    def git(*words: str) -> str:
        left = deadline - time.monotonic()
        if left <= 0:
            raise subprocess.TimeoutExpired("git", _CLONES_READ_S)
        out = subprocess.run(["git", "--no-optional-locks", "-C", root, *words], capture_output=True, text=True,
                             errors="replace", timeout=left, check=True)
        return out.stdout.strip("\n")

    held = []
    try:
        changed = git("status", "--porcelain", "--untracked-files=normal", "--ignore-submodules=none").splitlines()
        if changed:
            held.append(f"{len(changed)} uncommitted or untracked file(s), such as `{changed[0][3:]}`")
        if stashes := git("stash", "list").splitlines():
            held.append(f"{len(stashes)} stash(es)")
        if linked := len(re.findall("^worktree ", git("worktree", "list", "--porcelain"), re.M)) - 1:
            held.append(f"{linked} linked worktree(s) (`git worktree list`)")
        if (n := git("rev-list", "--count", "HEAD", "--branches", "--not", "--remotes")) != "0":
            held.append(f"{n} commit(s) of its HEAD or branches that no remote branch of it has")
        # A stash whose reflog is gone is in no list: only its ref still names it.
        named = ["--exclude=refs/stash"] if stashes else []
        if (n := git("rev-list", "--count", *named, "--all", "--not", "HEAD", "--branches", "--remotes")) != "0":
            held.append(f"{n} commit(s) that only its tags or other refs name (for tags the remote has too, `git fetch origin "
                        f"'refs/tags/*:refs/remotes/origin/tags/*'` there shows that)")
    except (OSError, subprocess.SubprocessError) as exc:
        held.append(f"something git could not read there ({type(exc).__name__})")
    return held


def worktree_rm_rule(cmd: Cmd, resolver: Resolver) -> str | None:
    """`rm -r` of a worktree's (or the primary checkout's) directory: a removal that
    git never gets to refuse. An agent's own clone is judged by what is in it."""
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
        path = _resolve(cmd.cwd, a.rstrip("/") or a)
        if not path or (os.path.islink(path) and not a.endswith("/")):
            continue
        co = resolver.checkout(path) if os.path.isdir(path) else None
        if co and co.guarded and co.root == _canon(path):
            if _own_clone(co):
                held = resolver.only_in_clone(co.root)
                if not held:
                    continue
                return (f"`rm {' '.join(args)}` deletes the clone {co.root} with what only it holds: "
                        f"{'; '.join(held)}. If it is yours, push what must stay and discard the rest there with "
                        f"git, then remove it; otherwise leave it")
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


_PRINTERS = {"cat", "bat", "less", "more", "head", "tail", "nl", "strings", "xxd", "od", "tac", "batcat"}


# docker's and compose's own options that take the next word as their value.
_DOCKER_TAKES = {"--context", "-c", "--host", "-H", "--config", "--log-level", "-l", "--tlscacert", "--tlscert",
                 "--tlskey"}
_COMPOSE_TAKES = {"-f", "--file", "-p", "--project-name", "--profile", "--env-file", "--project-directory", "--ansi",
                  "--parallel", "--progress"}
# `docker compose config` with one of these prints names, hashes or `${NAME}`, never a value it filled in.
_COMPOSE_NAMES_ONLY = {"--no-interpolate", "-q", "--quiet", "--services", "--images", "--volumes", "--networks",
                       "--profiles", "--models", "--hash", "-o", "--output"}
_SHOWS_ALL = _PRINTERS | {"tee", "sort", "sed", "awk", "cut"}  # pass (most of) what they read on
_SECRET_FIELDS = r"(?:Env|Cmd|Entrypoint|Healthcheck(?!\.(?:Interval|Timeout|Retries|Start)))"
_EVENTS_FORM = ("`docker events --filter type=container --filter event=start --filter event=die --format "
                "'{{.Time}} {{.Action}} {{.Actor.Attributes.name}}'`")


def _after_options(words: list[str], takes: set[str]) -> list[str]:
    """`words` from the first one that is neither an option nor an option's value."""
    i = 0
    while i < len(words) and words[i].startswith("-"):
        i += 2 if words[i] in takes else 1
    return words[i:]


def _values(args: list[str], short: str, long: str) -> list[str]:
    """Each value given to the option `short` / `long`, in every spelling docker reads."""
    out = []
    for i, a in enumerate(args):
        if a in (short, long):
            out += args[i + 1:i + 2]
        elif a.startswith(long + "="):
            out.append(a[len(long) + 1:])
        elif short and a.startswith(short) and not a.startswith("--"):
            out.append(a[len(short):].removeprefix("="))
    return out


def _next(cmd: Cmd) -> tuple[str, list[str]]:
    """The program the output is piped to, and its arguments."""
    return (os.path.basename(cmd.pipe_to[0][0]), cmd.pipe_to[0][1:]) if cmd.pipe_to else ("", [])


def _counts_only(cmd: Cmd) -> bool:
    """Whether the pipeline ends in a number or an exit code (`… | grep -c X`) or a hash."""
    prog, args = (os.path.basename(cmd.pipe_to[-1][0]), cmd.pipe_to[-1][1:]) if cmd.pipe_to else ("", [])
    return prog in ("wc", "sha256sum", "md5sum", "cksum") or prog in ("grep", "egrep", "rg") and any(
        a in ("--quiet", "--count") or re.fullmatch(r"-[A-Za-z]*[qc][A-Za-z]*", a) for a in args)


def _picks_lines(stage: list[str]) -> bool:
    """Whether a command keeps named lines (`grep '^PORT='`, `sed -n …p`, `awk '$1=="PORT"'`) or names only
    (`cut -d= -f1`, `sed 's/=.*//'`)."""
    prog, args = os.path.basename(stage[0]), stage[1:]
    if prog in ("grep", "egrep", "rg"):
        return not any(a == "--invert-match" or re.fullmatch(r"-[A-Za-z]*v[A-Za-z]*", a) for a in args)
    return prog == "sed" and ("-n" in args or "s/=.*//" in args) or prog == "cut" and "-d=" in args and "-f1" in args \
        or prog in ("awk", "gawk") and any("==" in a for a in args)


def _splits_lines(stage: list[str]) -> bool:
    prog = os.path.basename(stage[0])
    return prog == "tr" or prog == "jq" and any(a.endswith(".[]") for a in stage[1:])


def _prints_whole(cmd: Cmd) -> bool:
    """Whether what reads a rendered compose file prints a service of it whole."""
    prog, args = _next(cmd)
    if prog in ("jq", "yq"):
        return any(re.fullmatch(r"\.|(?:.*\|\s*)?\.services(?:\.[\w-]+|\[[^\]]*\])?|.*\.environment", a)
                   for a in args)
    return prog in _SHOWS_ALL or _PYTHON.match(prog) is not None and "json.tool" in args or \
        prog in ("grep", "egrep", "rg") and not _picks_lines(cmd.pipe_to[0])


def _picks_matches(cmd: Cmd) -> bool:
    prog, args = _next(cmd)
    return prog in ("grep", "egrep") and any(re.fullmatch(r"-[A-Za-z]*o[A-Za-z]*", a) for a in args)


def _unnamed_field(template: str) -> str | None:
    """What a `docker inspect` template prints that can carry a secret, or None."""
    if template.strip() == "json":
        return "json"
    depth = 0  # inside a `range` or `with`, `.` is that element, no longer the container
    for action in re.findall(r"\{\{-?(.*?)-?\}\}", template, re.S):
        by_name = re.search(r"index\s+\$?\.Config\s+[\"`]" + _SECRET_FIELDS + r"\b", action)
        bare = re.sub(r"index\s+\$?\.Config\s+[\"`]\w+[\"`]", "", action) if not by_name else action
        bare = re.sub(r"\"[^\"]*\"|`[^`]*`", "", bare)
        word = bare.split()[:1]
        if word in (["if"], ["else"], ["len"]):  # tests or counts, prints no value
            depth += bool(depth and word == ["if"])
            continue
        field = by_name or re.search(r"(?<!\w)\.Config\." + _SECRET_FIELDS + r"(?!\w)|(?<!\w)\.Config(?![.\w])|"
                                     r"\.Args\b", bare)
        if field:
            return field.group(0)
        if re.search(r"\$(?![.\w])", bare) or not depth and re.search(r"(?<![\w.$)\]])\.(?![.\w])", bare):
            return "{{" + action + "}}"
        depth += word in (["range"], ["with"])
        depth -= bool(depth and word == ["end"])
    return None


def docker_print_rule(cmd: Cmd) -> str | None:
    """A docker command that prints a container's environment or commands whole, where a password can stand."""
    w = cmd.words
    prog = os.path.basename(w[0])
    if prog not in ("docker", "docker-compose") or _help(w) or _stdout_moved(cmd.redirects) or _stdout_moved(cmd.end) or \
            _counts_only(cmd):
        return None
    rest = ["compose", *w[1:]] if prog == "docker-compose" else _after_options(w[1:], _DOCKER_TAKES)
    if rest[:1] == ["compose"]:
        rest = _after_options(rest[1:], _COMPOSE_TAKES)
        return _compose_config(cmd, rest[1:]) if rest[:1] in (["config"], ["convert"]) else None
    kind = rest[0] if rest[1:2] in (["inspect"], ["events"]) else ""
    if (kind, *rest[bool(kind):][:1]) in (("", "events"), ("system", "events")):
        return _events(rest[1 + bool(kind):])
    if (kind, *rest[bool(kind):][:1]) in (("", "inspect"), ("container", "inspect")):
        return _inspect(cmd, rest[1 + bool(kind):], kind)
    return None


def _compose_config(cmd: Cmd, args: list[str]) -> str | None:
    names_only = any(a.split("=", 1)[0] in _COMPOSE_NAMES_ONLY for a in args)
    if "--environment" in args and any(map(_picks_lines, cmd.pipe_to)):
        return None
    if names_only or cmd.pipe_to and not _prints_whole(cmd):
        return None  # a reader such as `jq '.services.x.image'` picks what it prints
    return ("`docker compose config` prints every value it fills in, secrets included. Use `docker compose config "
            "--no-interpolate`, or for one value `docker compose config --format json | jq '.services.<name>.image'`")


def _events(args: list[str]) -> str | None:
    filters = [f.split("=", 1) for f in _values(args, "-f", "--filter") if "=" in f]
    kinds = {v for k, v in filters if k == "type"}
    events = [v for k, v in filters if k == "event"]
    if kinds and "container" not in kinds or events and not any(v.startswith("exec") for v in events):
        return None
    return ("`docker events` without an event filter (or with an `exec` event) prints the whole command of every "
            "health check and `docker exec`, passwords in it included. Name the events you want: " + _EVENTS_FORM)


def _inspect(cmd: Cmd, args: list[str], kind: str) -> str | None:
    kinds = _values(args, "", "--type")
    if kinds and kinds[-1] != "container":
        return None
    formats = _values(args, "-f", "--format")
    names = [a for i, a in enumerate(args) if not a.startswith("-") and (
        not i or args[i - 1] not in ("--type", "-f", "--format"))]
    if not (kind or kinds) and names and all(re.search(r"[/:@]", n[1:]) and "$" not in n for n in names):
        return None  # an image reference: no container's name holds `/`, `:` or `@`
    if not formats:
        what = "`docker inspect` without `--format`"
    else:
        # `{{range .Config.Env}}{{if eq … "PORT"}}` picks one value itself.
        field = _unnamed_field(re.sub(r"range\s+\.Config\.Env\s*-?\}\}\s*(?=\{\{-?\s*if\b)", "range .Mounts}}",
                                      formats[-1]))
        by_line = field and ".Config.Env" in field and (re.search(r"println|\\n", formats[-1]) or any(
            map(_splits_lines, cmd.pipe_to)))
        if not field or by_line and any(map(_picks_lines, cmd.pipe_to)) or _picks_matches(cmd):
            return None
        what = f"`{field}` in this `docker inspect`"
    return (f"{what} prints a container's environment, command or health check, passwords in it included. Name the "
            "fields you need: `docker inspect --format '{{.State.Status}} {{.Image}}' <container>`, never `{{json .}}`, "
            "`.Config`, `.Config.Env`, `.Config.Cmd`, `.Config.Entrypoint`, `.Config.Healthcheck` or `.Args`. One "
            "environment value: `--format '{{range .Config.Env}}{{println .}}{{end}}' <container> | grep '^PORT='`; an "
            "image, network or volume: `docker image|network|volume inspect <name>`")


# A name of every lane's: a file directly under the system's /tmp. `$$` or another expansion in
# the name is not read, and passes.
_SHARED_TMP = re.compile(r"^(?:/private)?/tmp/[^/$`*?]+$")
_FEEDERS = {"cat", "sed", "head", "tail", "envsubst", "zcat", "gunzip", "gzip", "base64"}  # print a file on into a pipe
_REMOTE_PATH = re.compile(r"^(?:rsync://|[^/:]+:)")
# The options that take the next word as their value, of scp(1), rsync(1) and psql(1).
_COPY_TAKES = {"scp": ("cDFiJloPSX", set()), "rsync": ("efTBM", {"--" + o for o in (
    "exclude include exclude-from include-from files-from filter rsh rsync-path password-file log-file chmod chown "
    "bwlimit timeout partial-dir backup-dir compare-dest copy-dest link-dest temp-dir max-size min-size port info "
    "out-format suffix").split()})}
_PSQL_TAKES = "cdfFhLopPRTUv"


def _sender(words: list[str]) -> list[str]:
    """The words from the program on that runs what it is given on a server or in a database, also behind
    a wrapper script or `pnpm … exec` (`bash scripts/x.sh ssh box`); empty when there is none."""
    if not words:
        return []
    prog = os.path.basename(words[0])
    if prog in ("ssh", "psql") or prog == "pnpm" and "corpus:ask" in words or \
            prog in ("docker", "podman", "docker-compose") and env_reads.container_command(words):
        return words
    if prog in _SHELLS or prog.endswith(".sh") or prog == "pnpm" and "exec" in words:
        k = next((i for i, w in enumerate(words) if i and os.path.basename(w) in ("ssh", "psql", "docker")), None)
        return _sender(words[k:]) if k else []
    return []


def _psql_files(args: list[str]) -> list[str]:
    """The files of `-f f`, `-Atf f`, `-ff` and `--file=f`."""
    out = _values(args, "", "--file")
    for i, a in enumerate(args):
        taker = re.match(rf"-[^-{_PSQL_TAKES}]*([{_PSQL_TAKES}])(.*)", a, re.S)
        if taker and taker[1] == "f":
            out += [taker[2]] if taker[2] else args[i + 1:i + 2]
    return out


def _copy_words(prog: str, args: list[str]) -> tuple[list[str], list[str]]:
    """The operands of an scp or rsync, and its options in their order: each letter, and each long one in full."""
    letters, long = _COPY_TAKES[prog]
    operands, options, i = [], [], 0
    while i < len(args):
        a = args[i]
        if a.startswith("--"):
            options.append(a)
            i += a in long
        elif a.startswith("-") and len(a) > 1:
            taker = re.search(f"[{letters}]", a)
            options += a[1:taker.start() if taker else None]
            i += bool(taker) and taker.end() == len(a)
        else:
            operands.append(a)
        i += 1
    return operands, options


def _copied_to_a_host(prog: str, args: list[str], cwd: str | None) -> list[str]:
    """The files an scp or rsync copies to a host. A folder is no shared name: agents keep one of their own."""
    operands, flags = _copy_words(prog, args)
    if not operands or not _REMOTE_PATH.match(operands[-1]):
        return []

    def folder(a: str) -> bool:
        path = _resolve(cwd, a) or a
        return a.endswith("/") or os.path.isdir(path) or not os.path.exists(path) and (
            prog == "rsync" or "r" in flags) and not os.path.splitext(a)[1]
    return [a for a in operands[:-1] if not folder(a)]


def shared_tmp_rule(cmd: Cmd) -> str | None:
    """A file directly under /tmp sent to a server. Two lanes sent another lane's file on 2026-12-29: it stood
    there under the same name as another user's, so `cat > /tmp/q1.sql` was denied and the next line sent it.
    So a write of the file in the same command does not make it one's own."""
    if cmd.remote:
        return None
    prog = os.path.basename(cmd.words[0])
    read = [t for op, t in cmd.redirects if op in ("<", "0<")]
    to = _sender(cmd.words)
    if prog in _COPY_TAKES:
        to, read = cmd.words, _copied_to_a_host(prog, cmd.words[1:], cmd.cwd)
    elif to and os.path.basename(to[0]) == "psql":
        read += _psql_files(to[1:])
    elif not to and prog in _FEEDERS:
        # `xargs -I{} ssh {}` takes words from the pipe, not a script.
        to = next(filter(None, (_sender(w) for w in cmd.pipe_to if not any("{}" in a for a in w))), [])
        # As a word: its whole content (`$(cat f)`, `$(cat f | base64)`), not a line or a count of it.
        whole = all(os.path.basename(w[0]) in ("cat", "envsubst", "base64", "gzip") for w in [cmd.words, *cmd.pipe_to])
        to = to or (_sender(list(cmd.word_of)) if whole else [])
        read += cmd.words[1:]
    if not to:
        return None
    path = next((p for p in (_resolve(cmd.cwd, t, logical=True) for t in read) if p and _SHARED_TMP.match(p)), None)
    if not path:
        return None
    name = os.path.basename(to[0])
    name = "corpus:ask" if name == "pnpm" else f"{name} {'exec' if 'exec' in to else 'run'}" if name in (
        "docker", "podman", "docker-compose") else name
    inline = "" if prog in _COPY_TAKES else f"write the content in the command (`{name} … <<'EOF'`), or "
    return (f"this gives {path} to `{name}`, and a name directly under /tmp is shared by every chat on this machine: "
            "when another chat has a file of that name, its content can go out in place of yours. Instead, "
            f"{inline}keep the file in a folder of your own: `node scripts/scratch-owner.mjs mark <name>` makes one "
            "and prints its path")


_SYSTEM_FOLDER = re.compile(r"^(?:/private)?/(?:tmp|var|var/tmp|etc|usr|home|opt)$|^/$")
# What an rsync option switches on or off, in the order given: p(erms), o(wner), g(roup), A(CLs), r(ecursion).
_RSYNC_KEEPS = {"a": "pogr", "--archive": "pogr", "p": "p", "--perms": "p", "A": "pA", "--acls": "pA", "o": "o",
                "--owner": "o", "g": "g", "--group": "g", "r": "r", "--recursive": "r", "d": "r", "--dirs": "r"}
_RSYNC_DROPS = {"--no-perms": "p", "--no-p": "p", "--no-owner": "o", "--no-o": "o", "--no-group": "g", "--no-g": "g",
                "--no-acls": "A", "--no-A": "A", "--no-recursive": "r", "--no-r": "r"}
_RSYNC_SPARES = {"n", "--dry-run", "--list-only", "--files-from", "--server"}  # nothing written, or only listed files


def _onto_the_target(source: str, options: set[str]) -> bool:
    """Whether an rsync source stands for the target folder itself: `x/`, `x/.`, `.`. With -R its path is made
    under the target, from the last `/./` on, so there only `.` does, and the `.` that `./x` starts with."""
    path = _REMOTE_PATH.sub("", source)
    if not options & {"R", "--relative"}:
        return bool(re.search(r"(?:^|/)\.{0,2}$", path))
    _, marked, rest = path.rpartition("/./")
    if marked:
        return rest in ("", ".")
    return path in (".", "./") or path.startswith("./") and "--no-implied-dirs" not in options


def system_folder_rule(cmd: Cmd) -> str | None:
    """An rsync that gives a shared system folder the owner or mode of its source. On 2026-12-07 `rsync -a bin/
    host:/tmp/`, as root, very likely did so to a server's /tmp: apt could not check a signature for three weeks."""
    if os.path.basename(cmd.words[0]) != "rsync":
        return None
    operands, options = _copy_words("rsync", cmd.words[1:])
    named = {o.split("=")[0] for o in options}
    if len(operands) < 2 or _RSYNC_SPARES & named:
        return None
    keeps: set[str] = set()
    for o in options:
        keeps = (keeps | set(_RSYNC_KEEPS.get(o, ""))) - set(_RSYNC_DROPS.get(o, ""))
    source = next((s for s in operands[:-1] if _onto_the_target(s, named)), None)
    if source is None or "r" not in keeps or keeps == {"r"}:
        return None
    host = _REMOTE_PATH.match(operands[-1])
    to = operands[-1][host.end():] if host else operands[-1]
    if operands[-1].startswith("rsync://") or to.startswith(":"):  # a module of an rsync server, not a path
        return None
    if not to.startswith("/"):
        to = "" if host else os.path.join(cmd.at if cmd.remote else cmd.cwd or "", to)
    if not _SYSTEM_FOLDER.match(re.sub(r"^//+", "/", os.path.normpath(to))):
        return None
    return (f"this rsync gives {operands[-1]} itself the owner, group or mode of {source}: a source ending in `/` "
            "(with -R, one that starts with `./`) stands for the target folder, and -a, -p, -o, -g and -A keep those. A shared system folder with another "
            "owner or mode breaks what relies on it, such as the system's updates. Copy into a folder of your own "
            f"under it, or put `--no-perms --no-owner --no-group{' --no-acls' * ('A' in keeps)} --omit-dir-times` after the option that keeps them "
            "(before it, they do nothing)")


_TMP_FOLDER = re.compile(r"^(?:/private)?/(?:var/)?tmp$")


def _broad(name: str) -> bool:
    """Whether a file name with a wildcard starts with too little to be one chat's own: `x.*`, `p5*`, `*`. Two
    characters is where the record put it: of 40 such deletes the three that matched another chat's files had one
    or two before the wildcard, and none of three or more did. A name with an expansion (`x.$$*`) is not judged."""
    fixed = re.split(r"[*?\[]", name)[0]
    return fixed != name and len(fixed) <= 2 and not re.search(r"[$`\0]", name)


def wide_tmp_delete_rule(cmd: Cmd) -> str | None:
    """A delete of files directly under /tmp by a short wildcard. Every chat of a machine writes there under one
    user, so on 2026-12-29 one lane's `rm /tmp/x.*` took other lanes' files along."""
    prog, args = os.path.basename(cmd.words[0]), cmd.words[1:]
    base = (cmd.at if cmd.remote else cmd.cwd) or ""

    def under_tmp(path: str) -> str | None:
        folder, name = os.path.split(os.path.join(base, path).rstrip("/"))
        return name if _TMP_FOLDER.match(os.path.normpath(folder)) else None

    if prog == "rm":
        wide = [a for a in args if not a.startswith("-") and _broad(under_tmp(a) or "")]
    elif prog == "find" and ("-delete" in args or any(
            a in ("-exec", "-execdir") and os.path.basename(b) == "rm" for a, b in zip(args, args[1:]))):
        tests = list(itertools.dropwhile(lambda a: a in ("-L", "-H", "-P"), args))
        roots = list(itertools.takewhile(lambda a: not a.startswith(("-", "(", "!")), tests)) or ["."]
        wide = [a for a in roots if _broad(under_tmp(a) or "")]
        if any(_TMP_FOLDER.match(os.path.normpath(os.path.join(base, a))) for a in roots):
            # What `! -name` names is spared. The names of one find all have to hold, so one of one's own is enough.
            names = [v for before, a, v in zip(["", *tests], tests, tests[1:])
                     if a in ("-name", "-iname") and before not in ("!", "-not")]
            short = [v for v in names if _broad(v)]
            wide += short if len(short) == len(names) or {"-o", "-or"} & set(tests) else []
    else:
        return None
    if not wide:
        return None
    return (f"`{wide[0]}` directly under /tmp can also match files of other chats, which work there under the same "
            "user. Delete your own files by their full name, or by a wildcard that starts with a name only you use. "
            "Next time keep them in a folder of your own (`mktemp -d`), and delete that folder")


_INTERPRETERS = re.compile(r"^(?:python[\d.]*|node|tsx|bun|deno|(?:ba|z|da|k)?sh)$")
_RUNNERS = {"pnpm", "npx", "uv", "uvx", "corepack"}
# Per interpreter: the options that take the next word as their value, and those after which no file is run
# (a program in the command, a module, a check of the syntax).
_SHELL_RUN = re.compile(r"^(?:[-+][A-Za-z]*[oO]|--rcfile|--init-file)$"), re.compile(r"^-[A-Za-z]*[cn][A-Za-z]*$")
_PYTHON_RUN = re.compile(r"^-[A-Za-z]*[XW]$"), re.compile(r"^-[A-Za-z]*[cm]$")
_NODE_RUN = (re.compile(r"^(?:-[rC]|--(?:require|import|loader|experimental-loader|conditions|env-file|tsconfig))$"),
             re.compile(r"^(?:-[cep]|-pe|--(?:eval|print|check)(?:=.*)?)$", re.S))
_REPLACERS = {"rm", "unlink", "mv", "ln", "install"}  # put another file in the place of one they cannot write
_SUDO_WRITERS = _REPLACERS | {"cp", "tee", "chown", "chmod", "truncate", "dd", "sed"}


def _scripts_run(cmd: Cmd, words: list[str]) -> list[str]:
    """The files whose text a command runs: `bash f`, `node --import tsx f`, `source f`, `python3 - < f`, `./f`."""
    prog = os.path.basename(words[0])
    if prog in ("source", "."):
        return words[1:2]
    if not _INTERPRETERS.match(prog):
        # `slot.sh --hold 5 bash f`, `pnpm exec tsx f`: a file behind a wrapper counts when an interpreter is named.
        wraps = cmd.argument or prog in _RUNNERS or prog.endswith(".sh")
        k = next((i for i, w in enumerate(words) if i and _INTERPRETERS.match(os.path.basename(w))), None)
        behind = _scripts_run(cmd, words[k:]) if wraps and k else []
        return behind + ([words[0]] if "/" in words[0] and not cmd.argument and _executable(cmd, words[0]) else [])
    takes, no_file = _SHELL_RUN if prog in _SHELLS else _PYTHON_RUN if prog.startswith("python") else _NODE_RUN
    args = iter(words[1:])
    for a in args:
        if no_file.match(a):
            return []
        if a == "-" or prog in _SHELLS and a == "-s":
            break  # the program is its standard input, what follows are arguments
        if takes.match(a):
            next(args, None)
        elif a[:1] not in ("-", "+") and (prog, a) not in (("deno", "run"), ("bun", "run"), ("tsx", "watch")):
            return [a]
    return [t for op, t in cmd.redirects if op in ("<", "0<")]


def _executable(cmd: Cmd, word: str) -> bool:
    """Whether a file named as a program can run as one; a list's first word (`F=(/tmp/a.txt …)`) cannot."""
    path = _resolve(cmd.cwd, word, logical=True)
    return bool(path) and os.access(path, os.X_OK)


def _another_users(path: str) -> bool:
    """Whether a file stands there that is not this user's and that this user cannot write."""
    try:
        return os.stat(path).st_uid != os.geteuid() and not os.access(path, os.W_OK)
    except OSError:
        return False


def _replaceable(path: str) -> bool:
    """Whether this user may remove or rename over another user's file: not in a sticky /tmp, as most are."""
    folder = os.path.dirname(path)
    try:
        about = os.stat(folder)
    except OSError:
        return False
    return os.access(folder, os.W_OK) and (about.st_uid == os.geteuid() or not about.st_mode & stat.S_ISVTX)


def foreign_script(cmds: list[Cmd]) -> str | None:
    """Running a file directly under /tmp that another user left there. On 2026-12-29 `cat > /tmp/wd.sh` was
    denied by an old file of root, and the next line ran that one. Only the file's owner is asked: which of this
    user's chats wrote a file stands in transcripts of up to 390 MB, too slow to read before every command."""
    replaced: set[str] = set()  # by an earlier command, so what runs is no longer what stands there now
    denied: set[str] = set()
    for cmd in cmds:
        if cmd.remote or cmd.container:
            continue
        prog = os.path.basename(cmd.words[0])
        for path in (_resolve(cmd.cwd, f, logical=True) for f in _scripts_run(cmd, cmd.words)):
            if path and _SHARED_TMP.match(path) and path not in replaced and (not cmd.sudo or path in denied) \
                    and _another_users(path):
                return (f"this runs {path}, a file another user of this machine left there: you cannot write it, so "
                        "your own script does not get there and the old one runs. Keep the script in a folder of your "
                        "own: `node scripts/scratch-owner.mjs mark <name>` makes one and prints its path. Leave the "
                        "old file where it is")
        named = {p for w in cmd.words[1:] if (p := _resolve(cmd.cwd, w, logical=True)) and _SHARED_TMP.match(p)}
        if cmd.sudo:
            replaced |= named if prog in _SUDO_WRITERS else set()
        elif prog in _REPLACERS or prog == "cp" and _short_flags(cmd.words[1:]) & {"f"}:
            replaced |= {p for p in named if _replaceable(p)}
        else:
            denied |= {_resolve(cmd.cwd, t, logical=True) for op, t in cmd.redirects if ">" in op} | (
                named if prog in ("tee", "cp") else set())
    return None


SESSION_RULES = (pkill_rule, secrets_prune_rule, docker_prune_rule, ssh_forward_rule, cutover_lock_rule,
                 approval_file_rule, key_to_disk_rule, shared_tmp_rule, system_folder_rule, wide_tmp_delete_rule)

# Words without which no rule can fire: a command naming none of them is not read.
_TRIGGER = re.compile(r"git|\brm\b|pkill|killall|secrets|docker|ssh|corpus-cutover|release-approval|keys|"
                      r"/tmp\b|psql|\bscp\b|rsync|corpus:ask|get-secret-value|create-access-key|\.env|operator\.env|\b(?:print)?env\b|environ|"
                      r"\b(?:export|declare|typeset) -[px]\b|\b(?:ba|z|da|k)?sh\b|\bps\s|\bsystemctl\b|"
                      r"\b(?:export|set|declare)\s*(?:$|[|;&)\n])")


def _print_refusal(cmd: Cmd, repository: env_reads.Repository, typed: bool = True) -> str | None:
    if cmd.captured or _stdout_moved(cmd.redirects) or _stdout_moved(cmd.end):
        env = None
    else:
        env = env_reads.refusal(cmd, repository, typed)
    return env or (None if cmd.container else docker_print_rule(cmd))


def _with_arguments(cmd: Cmd, script: Script) -> Cmd:
    """`docker compose "$@"` in a script with the words the script was given."""
    given_here = ("$@", "$*", "${@}", "${*}")
    if cmd.words[0] in given_here or not set(given_here) & set(cmd.words):
        return cmd  # `exec "$@"`: the command it was given is read where it was typed
    given = script.runs.words
    at = next((i for i, w in enumerate(given) if os.path.basename(w) == os.path.basename(script.path)), None)
    if at is None:
        return cmd
    words = [a for w in cmd.words for a in (given[at + 1:] if w in given_here else [w])]
    return cmd._replace(words=words) if words else cmd


def _script_refusal(script: Script, repository: env_reads.Repository, depth: int = 0) -> str | None:
    """What a script an agent wrote prints, named by its line and never by its text. The other rules
    stay with the command the agent types."""
    reading, runs = CdReading(), script.runs
    if not _SCRIPT_TRIGGER.search(script.text):
        return None
    for cmd in commands(script.text, None if script.remote else runs.cwd, script.remote, reading=reading):
        cmd = _with_arguments(cmd, script)
        if not cmd.captured and not _stdout_moved(cmd.end):
            cmd = cmd._replace(pipe_to=cmd.pipe_to + runs.pipe_to, end=cmd.end + runs.end,
                               redirects=cmd.redirects + ([] if cmd.pipe_to or runs.pipe_to else runs.redirects))
        why = _print_refusal(cmd._replace(host=cmd.host or runs.host, sudo=cmd.sudo or runs.sudo), repository, False)
        if why:
            return f"line {cmd.line} of {script.path}: {why}"
    if depth < 2:
        for nested in reading.scripts:
            why = _script_refusal(nested, repository, depth + 1)
            if why:
                return why
    return None


_TO_FILE = (">", ">>", ">|", "1>", "1>>", "&>", "&>>", ">&")
_SHOWS_FILE = env_reads._READERS | {"jq", "yq", "gojq"}


def _rendered_to(cmd: Cmd) -> tuple[Cmd, str] | None:
    """A command that writes its output to a file, as it would run without that, and the file."""
    for i, stage in enumerate(cmd.pipe_to):  # `… | tee f >/dev/null`
        files = [w for w in stage[1:] if not w.startswith("-")]
        if os.path.basename(stage[0]) == "tee" and files:
            return cmd._replace(pipe_to=cmd.pipe_to[:i], redirects=[], end=[]), files[0]
    target = next((t for op, t in reversed(cmd.end if cmd.pipe_to else cmd.redirects) if op in _TO_FILE and not t.isdigit()), None)
    if target:
        return cmd._replace(redirects=[], end=[]), target
    if "compose" in cmd.words[0:4] or os.path.basename(cmd.words[0]) == "docker-compose":
        named = _values(cmd.words, "-o", "--output")
        if named and {"config", "convert"} & set(cmd.words):
            drop = {i + d for i, w in enumerate(cmd.words) if w in ("-o", "--output") for d in (0, 1)}
            return cmd._replace(words=[w for i, w in enumerate(cmd.words) if i not in drop
                                       and not re.match(r"--output=|-o.", w)]), named[-1]
    return None


def _shown_after(cmds: list[Cmd], scripts: list[Script], repository: env_reads.Repository) -> str | None:
    """A print that is refused, made in two steps: `docker compose config > f; cat f`. The
    reader of the file is judged as if the first command were piped to it, so a reader that picks passes."""
    by_command = [(s.runs, s) for s in scripts]
    for k, cmd in enumerate(cmds):
        written = _rendered_to(cmd)
        if not written or written[1].startswith(("/dev/", "&")):
            continue
        plain, target = written
        file = _resolve(cmd.cwd, target)

        def same(w: str, cwd: str | None) -> bool:
            return os.path.normpath(w) == os.path.normpath(target) or bool(file) and _resolve(cwd, w) == file

        for reader in cmds[k + 1:]:
            if reader.words in cmd.pipe_to and reader.line == cmd.line and reader.end == cmd.end:
                continue  # its own pipeline
            into = [r for r in reader.redirects if r[0] in _TO_FILE and ">>" not in r[0] and same(r[1], reader.cwd)]
            # `{ env; date; } > f` is one redirection, the same object in each command of the group.
            if any(r is not own for r in into for own in cmd.redirects if own[1] == target) and \
                    not any(r is own for r in into for own in cmd.redirects):
                break  # written anew: what is shown after this is another output
            shows = os.path.basename(reader.words[0]) in _SHOWS_FILE or reader.words[1:3] == ["-m", "json.tool"]
            if not shows or reader.host != cmd.host or \
                    reader.captured or _stdout_moved(reader.redirects) or _stdout_moved(reader.end):
                continue
            left = [w for w in reader.words[1:] if not same(w, reader.cwd)]
            fed = any(op == "<" and same(t, reader.cwd) for op, t in reader.redirects)
            if len(left) == len(reader.words) - 1 and not fed:
                continue
            piped = [*plain.pipe_to, [reader.words[0], *left], *reader.pipe_to]
            why = _print_refusal(plain._replace(pipe_to=piped, end=[]), repository)
            for runs, script in by_command if not why else ():
                if runs.redirects == cmd.redirects and runs.line == cmd.line:
                    why = why or _script_refusal(script._replace(runs=runs._replace(
                        redirects=[], pipe_to=piped, end=[])), repository)
            if why:
                return f"this writes {target} and then shows it: {why}"
    return None


def refusal(command: str, cwd: str | None, resolver: Resolver | None = None) -> str | None:
    """The first standing refusal `command` meets, run from `cwd`, or None."""
    if not command or not _TRIGGER.search(command):
        return None
    resolver = resolver or Resolver()
    if not resolver.guarded:
        return None
    session = resolver.checkout(cwd)
    session_guarded = bool(session and session.guarded)
    # Whether a `cd` follows links (`cd -P`, `set -P`, `set -o physical`, and every spelling
    # of those through flags, `cd -`, substitutions and eval) is shell state this reader
    # does not replay: it reads each cd both ways and refuses what any combination reaches.
    first = CdReading()
    readings = [commands(command, cwd, reading=first)]
    mixed = min(first.seen, MIXED_CDS)
    readings += [commands(command, cwd, reading=CdReading(mask)) for mask in range(1, 2 ** mixed)]
    if first.seen > mixed:
        readings.append(commands(command, cwd, reading=CdReading(-1)))
    # A cd to a directory that is not there now fails, unless the command makes it first:
    # what then still runs, runs where the shell already was.
    stayed = [commands(command, cwd, reading=CdReading(mask, fails=True)) for mask in (0, -1)] if first.missing else []
    for cmd, stays in itertools.chain(((c, False) for r in readings for c in r), ((c, True) for r in stayed for c in r)):
        if cmd.container:
            continue
        why = git_rule(cmd, resolver, session) or worktree_rm_rule(cmd, resolver)
        if why:
            return why + (". This command first changes to a directory that does not exist now. When that `cd` "
                          "fails, the rest runs in the directory the shell is already in: join them with "
                          "`cd <directory> && …`, so that nothing runs when it fails") * stays
        if session_guarded:
            for rule in SESSION_RULES:
                if stays and rule in (system_folder_rule, wide_tmp_delete_rule):
                    continue  # `mkdir x; cd x; rm *` runs in x: only an absolute path counts, read above
                why = rule(cmd)
                if why:
                    return why
    if not session_guarded:
        return None
    try:
        why = foreign_script(readings[0]) if "tmp" in command else None
    except Exception:  # noqa: BLE001  a crash here leaves the environment rule to read the command
        why = None
    if why:
        return why
    repository = env_reads.Repository(session.root)
    # A crash on an odd command lets that command go on: this guards against a slip, and must not stop
    # work it cannot read. The rules above have had their say by then.
    try:
        for cmd in readings[0]:
            why = _print_refusal(cmd, repository)
            if why:
                return why
        for script in first.scripts:
            why = _script_refusal(script, repository)
            if why:
                return why
        why = _shown_after(readings[0], first.scripts, repository)
        if why:
            return why
    except Exception:  # noqa: BLE001
        return None
    return None
