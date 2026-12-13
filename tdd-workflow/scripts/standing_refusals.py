"""The owner's standing refusals: commands the project's rules forbid outright, read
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
        if _ASSIGNMENT.match(w) or w in _CONTROL:
            i += 1
        elif name in _WRAPPERS:
            takes = _WRAPPERS[name]
            i += 1
            while i < len(words) and (words[i].startswith("-") or (name == "env" and _ASSIGNMENT.match(words[i]))):
                if name == "env" and words[i] in ("-C", "--chdir") and i + 1 < len(words):
                    moved = words[i + 1]
                elif name == "env" and words[i].startswith(("--chdir=", "-C")) and len(words[i]) > 2:
                    moved = words[i].split("=", 1)[1] if words[i].startswith("--") else words[i][2:]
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
    if not path or re.search(r"[$`*?]", path):
        return None
    path = os.path.expanduser(path)
    joined = path if os.path.isabs(path) else os.path.join(base, path) if _readable(base) else None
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


# A command's possible shell states are carried as a set, never one guessed: past this
# many the directory is unreadable. Each `cd` at most triples them (moved logically,
# moved physically, failed); 64 holds three cds that each cross a link.
MAX_STATES = 64

# Forms whose directory change this reader does not follow. A guarded verb after one of
# them is refused (see `refusal`); every other command is read as before.
_LOOPS = {"while", "until", "for", "select", "case"}
_LOOP_ENDS = {"done", "esac"}
# Compound commands: whether a body runs, and the status it leaves, is the condition's.
# A `cd` or `exit` inside one may not have run, so it adds its outcomes to the states
# instead of replacing them.
_OPENERS = _LOOPS | {"if", "{"}
_CLOSERS = _LOOP_ENDS | {"fi", "}"}
_DIR_STACK = {"popd", "pushd"}
_SOURCE = {"source", "."}
_EXITS = {"exit", "return", "logout"}


class State(NamedTuple):
    """One way the shell can be at a point of the command: its directory, the directory
    `cd -` returns to, and whether the last command succeeded (`&&` / `||` read it)."""
    here: str | None
    before: str | None
    ok: bool


def _bounded(states: set[State]) -> set[State]:
    if len(states) <= MAX_STATES:
        return states
    lost = _unread(f"more than {MAX_STATES} directories this command can be in")
    return {State(lost, lost, ok) for ok in (True, False)}


def _cd(state: State, words: list[str], cdpath: bool) -> set[State]:
    """Where a `cd`/`pushd <dir>` can leave the shell: moved, read logically (bash's
    default) and physically (`cd -P`, `set -P`), or failed and unmoved. Which of the two
    readings the shell uses is its own state; both are kept, so none has to be guessed."""
    here, before = state.here, state.before
    prog = os.path.basename(words[0])
    flags = list(itertools.takewhile(lambda w: w.startswith("-") and w not in ("-", "--"), words[1:]))
    rest = words[1 + len(flags):]
    rest = rest[1:] if rest[:1] == ["--"] else rest
    failed = State(here, before, False)
    if prog == "pushd" and (flags or not rest or re.fullmatch(r"[+-]\d+", rest[0])):
        return {State(_unread("`pushd` without a directory"), here, True), failed}
    target = rest[0] if rest else "~"
    if target == "-":
        moved = [before, _canon(before) if _readable(before) else before]
    elif cdpath and not target.startswith(("/", "./", "../", "~")) and target not in (".", ".."):
        moved = [_unread("`cd` with CDPATH set")]
    else:
        logical = _resolve(here, target, logical=True)
        physical = _resolve(here, target)
        if logical is None:
            moved = [here if here is not None and not _readable(here) else _unread("`cd` to a computed path")]
        else:
            moved = [logical, _canon(physical)]
    return {State(m, here, True) for m in moved} | {failed}


def _read(text: str, states: set[State], remote: bool, depth: int) -> tuple[list[Cmd], set[State]]:
    """Every simple command `text` runs, with each directory it can run in, and the
    states the shell can be in after it."""
    if depth > 4:
        return [], states
    tag = next(_TAGS)
    text, substituted, _end = _scan(text, 0, False, tag)
    masked = mask_inert(text)
    code = mask_inert(text, keep=lambda _c, r: r.kind in ("single", "double"))
    heredocs = [r for r in inert_regions(text) if r.kind == "heredoc"]
    parsed = []
    for start, end, sep in simple_commands(masked):
        raw, redirects = _words(code[start:end])
        words, moved = _strip(raw)
        parsed.append((raw, words, redirects, moved, start, end, sep))
    out: list[Cmd] = []
    stack: list[tuple[set[State], set[State]]] = []  # per open subshell: (skipped, entered)
    pipe: tuple[set[State], set[State]] = (set(), set())
    loops = 0  # open while/until/for/select/case: a cd in them repeats or branches unseen
    nest = 0  # open compound commands of any kind
    poison: str | None = None  # a function or sourced file: any later word can move the shell
    cdpath = bool(os.environ.get("CDPATH"))
    skip_close = False
    for k, (raw, words, redirects, moved, start, end, sep) in enumerate(parsed):
        prev = parsed[k - 1][6] if k else None
        leading = list(itertools.takewhile(lambda w: w in _CONTROL or w in _OPENERS or w in _CLOSERS
                                           or w == "function", raw))
        loops += sum(w in _LOOPS for w in leading)
        nest += sum(w in _OPENERS for w in leading)
        maybe = nest > 0 or "!" in leading  # this segment's effect may not happen as written
        if "function" in leading or (len(words) == 1 and sep == "(" and k + 1 < len(parsed)
                                     and not parsed[k + 1][1] and parsed[k + 1][6] == ")"):
            poison = "a function this command defines"
            skip_close = sep == "("
        if any(w.startswith("CDPATH=") for w in raw) or (words[:1] == ["export"] and
                                                         any(w.startswith("CDPATH") for w in words[1:])):
            cdpath = True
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
        # A substitution runs first, in a subshell, in the directory its command runs in.
        for m in _PLACEHOLDER.finditer(text, start, end):
            if int(m.group(1)) == tag:
                out += _read(substituted[int(m.group(2))], active, remote, depth + 1)[0]
        own = sep not in ("|", "|&", "&") and prev not in ("|", "|&") and not remote
        prog = os.path.basename(words[0]) if words else ""
        if not words:
            # An assignment's status is its substitution's (`x=$(cd y) || ...`); a keyword's
            # is its body's.
            after = {State(s.here, s.before, ok) for s in active for ok in (True, False)}
        elif prog in ("cd", "pushd", "popd") and own:
            if poison or loops > 0 or prog == "popd":
                form = poison or ("a `cd` inside a loop or `case`" if loops > 0 else "`popd`")
                after = {State(_unread(form), s.here, ok) for s in active for ok in (True, False)}
            else:
                after = set().union(*(_cd(s, words, cdpath) for s in active)) if active else set()
            if maybe:
                after = {State(s.here, s.before, ok) for s in after | active for ok in (True, False)}
        elif prog in _EXITS and own:
            after = {State(s.here, s.before, ok) for s in active for ok in (True, False)} if maybe else set()
        else:
            dirs = {s.here for s in active}
            for here in dirs:
                if poison:
                    run_dir = _unread(poison)
                elif not _readable(here) or moved is None:
                    run_dir = here if here is not None else _unread("the session's directory")
                else:
                    run_dir = _resolve(here, moved) if moved else here
                    run_dir = run_dir or _unread("`env -C` to a computed path")
                readable = _readable(run_dir)
                pipe_to: list[list[str]] = []
                j = k
                while parsed[j][6] in ("|", "|&") and j + 1 < len(parsed):
                    j += 1
                    if parsed[j][1]:
                        pipe_to.append(parsed[j][1])
                out.append(Cmd(words, redirects, run_dir if readable else None, remote, pipe_to,
                               None if readable else run_dir[1:]))
                for body, child_remote in _handed_on(words, text, heredocs, start, end, prog, remote):
                    if prog == "eval":
                        continue
                    child_dir = None if child_remote else run_dir
                    fresh = {State(child_dir, _unread("`cd -` in a new shell"), True)}
                    out += _read(body, fresh, child_remote, depth + 1)[0]
            if prog == "eval" and own:
                # eval runs its text in this shell: its cds move the caller.
                cmds, after = _read(" ".join(words[1:]), active, remote, depth + 1)
                out += cmds
            else:
                after = {State(s.here, s.before, ok) for s in active for ok in (True, False)}
            if prog in _SOURCE and own:
                poison = "a file run with `source`"
        if poison:
            after = {State(_unread(poison), _unread(poison), s.ok) for s in after}
        loops -= sum(w in _LOOP_ENDS for w in leading)
        nest -= sum(w in _CLOSERS for w in leading)
        states = _bounded(skipped | after)
        if sep == "(" and not skip_close:
            stack.append((skipped, active))
            states = active
        elif sep == ")":
            if skip_close:
                skip_close = False
            elif stack:
                outside, entered = stack.pop()
                states = _bounded(outside | {State(s.here, s.before, ok) for s in entered for ok in (True, False)})
    return out, states


def _handed_on(words, text, heredocs, start, end, prog, remote) -> list[tuple[str, bool]]:
    """Texts this command hands to a shell: (text, runs on another host)."""
    inner: list[tuple[str, bool]] = []
    if prog in _SHELLS:
        for i, w in enumerate(words[1:], 1):
            if re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", w) and i + 1 < len(words):
                inner.append((words[i + 1], remote))
                break
        else:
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
               "the directory in the command itself: {instead}, after `cd` only to literal paths")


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
        why = git_rule(cmd, resolver, session) or worktree_rm_rule(cmd, resolver)
        if why:
            return why
        if session_guarded:
            for rule in SESSION_RULES:
                why = rule(cmd)
                if why:
                    return why
    return None
