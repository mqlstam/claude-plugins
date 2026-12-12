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
    directory, moved by `cd <literal>` and `git -C <literal>`.
      - The shared-tree rules (stash, checkout, switch, reset --hard, clean -f)
        refuse in a SHARED checkout of a guarded repository: its primary checkout,
        or a worktree the harness made for a session (`.t3/worktrees/`,
        `.claude/worktrees/`), which the session's subagents share. A checkout an
        agent made for itself anywhere else (`git worktree add --detach
        ~/scratch/<task>/wt <rev>`, the way the rules name) is its own and passes.
        One exception, LANE_MAY_NAME_ITS_BRANCH below: a session names a new branch
        in its own worktree.
      - Branch deletion (`branch -d/-D/-f`) refuses where the branch refs are
        shared: any checkout whose repository is the primary one (a scratch
        worktree of it included); a separate scratch clone has its own refs.
      - `worktree remove` refuses for a harness worktree, a primary checkout, or a
        path it cannot read; an agent's own worktree elsewhere passes.
      - Force push and every hook bypass (`--no-verify`, `commit -n`, `-c
        core.hooksPath=`, setting core.hooksPath, `commit-tree`) refuse in every
        checkout of a guarded repository, scratch included: the remote is shared,
        and the hook rule has no scratch exception (memory, fourth and fifth time).
        When the checkout cannot be read, the session's own repository decides.
  * Every other rule applies when the session itself runs in a guarded repository.
"""
from __future__ import annotations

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
# are the system's temporary and cache roots.
SCRATCH_ROOTS = tuple(os.path.join(p, "") for p in (
    os.path.join(HOME, "scratch"), os.path.join(HOME, ".cache"), "/tmp", "/private/tmp", "/var/folders"))
# Worktrees a harness makes for one session or thread (T3 Code, Claude Code): the
# session and every subagent it starts work in them.
HARNESS_WORKTREES = ("/.t3/worktrees/", "/.claude/worktrees/")

_CONFIG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "release-approval-gate.json")


def _guarded_repos() -> frozenset[str]:
    try:
        with open(_CONFIG) as f:
            return frozenset(r.lower() for r in json.load(f).get("guardedRepos", []))
    except (OSError, ValueError):
        return frozenset()


_REMOTE_URL = re.compile(r"^\s*url\s*=\s*(\S+)", re.M)
_REPO_NAME = re.compile(r"[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$")


class Checkout(NamedTuple):
    root: str  # the working tree's top directory
    primary: str  # the working tree of the repository's primary checkout
    guarded: bool

    @property
    def shared_tree(self) -> bool:
        return _is_harness(self.root) or (self.root == self.primary and not _is_scratch(self.root))

    @property
    def shared_refs(self) -> bool:
        return not _is_scratch(self.primary)


def _is_scratch(path: str) -> bool:
    return os.path.join(path, "").startswith(SCRATCH_ROOTS)


def _is_harness(path: str) -> bool:
    return any(h in os.path.join(path, "") for h in HARNESS_WORKTREES)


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
        d = os.path.abspath(path)
        while True:
            dot = os.path.join(d, ".git")
            if os.path.isdir(dot):
                return Checkout(d, d, self._names_guarded(dot))
            if os.path.isfile(dot):
                try:
                    with open(dot) as f:
                        gitdir = f.read().split("gitdir:", 1)[1].strip()
                    gitdir = os.path.join(d, gitdir)
                    common = gitdir
                    if os.path.isfile(os.path.join(gitdir, "commondir")):
                        with open(os.path.join(gitdir, "commondir")) as f:
                            common = os.path.normpath(os.path.join(gitdir, f.read().strip()))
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
    # Its arguments or its repository are not all in the text: an `xargs` appends words,
    # a `GIT_DIR=`/`GIT_WORK_TREE=` assignment names another checkout.
    opaque: bool = False
    # Every directory a `cd`/`pushd` earlier in the same text went to (None: computed).
    # A `cd` inside a subshell is read as the parent's, so a rule that trusts `cwd`
    # checks all of them.
    cds: tuple[str | None, ...] = ()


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


_OPAQUE_ASSIGNMENT = re.compile(r"^GIT_(?:DIR|WORK_TREE|COMMON_DIR|INDEX_FILE)=")


def _strip(words: list[str]) -> tuple[list[str], bool, bool]:
    """The words from the program a simple command runs, whether an `env -C` /
    `env --chdir` moved it somewhere this reading does not follow, and whether it is
    opaque (Cmd.opaque)."""
    moved = opaque = False
    i = 0
    while i < len(words):
        w = words[i]
        name = os.path.basename(w)
        if _ASSIGNMENT.match(w) or w in _CONTROL:
            opaque = opaque or bool(_OPAQUE_ASSIGNMENT.match(w))
            i += 1
        elif name in _WRAPPERS:
            takes = _WRAPPERS[name]
            opaque = opaque or name == "xargs"
            i += 1
            while i < len(words) and (words[i].startswith("-") or (name == "env" and _ASSIGNMENT.match(words[i]))):
                opaque = opaque or bool(_OPAQUE_ASSIGNMENT.match(words[i]))
                if name == "env" and words[i] in ("-C", "--chdir") or words[i].startswith("--chdir="):
                    moved = True
                i += 2 if words[i] in takes else 1
            if name == "timeout" and i < len(words):
                i += 1  # the duration
        else:
            break
    return words[i:], moved, opaque


def _resolve(base: str | None, path: str) -> str | None:
    if not path or re.search(r"[$`*?]", path) or base == _UNKNOWN:
        return None
    path = os.path.expanduser(path)
    if os.path.isabs(path):
        return os.path.normpath(path)
    return os.path.normpath(os.path.join(base, path)) if base else None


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


def commands(text: str, cwd: str | None, remote: bool = False, depth: int = 0) -> list[Cmd]:
    """Every simple command `text` runs, in order, with the directory it runs in."""
    if depth > 4:
        return []
    tag = next(_TAGS)
    text, substituted, _end = _scan(text, 0, False, tag)
    masked = mask_inert(text)
    code = mask_inert(text, keep=lambda _c, r: r.kind in ("single", "double"))
    heredocs = [r for r in inert_regions(text) if r.kind == "heredoc"]
    segs = simple_commands(masked)
    parsed: list[tuple[list[str], list[tuple[str, str]], bool, int, int, str]] = []
    for start, end, sep in segs:
        words, redirects = _words(code[start:end])
        words, moved, opaque = _strip(words)
        parsed.append((words, redirects, (moved, opaque), start, end, sep))
    out: list[Cmd] = []
    here = cwd
    cds: list[str | None] = []
    for k, (words, redirects, (moved, opaque), start, end, sep) in enumerate(parsed):
        # A substitution runs first, in the directory its command runs in.
        for m in _PLACEHOLDER.finditer(text, start, end):
            if int(m.group(1)) == tag:
                out += commands(substituted[int(m.group(2))], None if here == _UNKNOWN else here, remote, depth + 1)
        if not words:
            continue
        pipe_to: list[list[str]] = []
        j = k
        while parsed[j][5] in ("|", "|&") and j + 1 < len(parsed):
            j += 1
            if parsed[j][0]:
                pipe_to.append(parsed[j][0])
        prog = os.path.basename(words[0])
        if prog in ("cd", "pushd") and not remote:
            target = next((w for w in words[1:] if not w.startswith("-")), "~")
            here = _resolve(here, target) or _UNKNOWN
            cds.append(None if here == _UNKNOWN else here)
            continue
        run_dir = None if (moved or here == _UNKNOWN) else here
        out.append(Cmd(words, redirects, run_dir, remote, pipe_to, opaque, tuple(cds)))
        # Texts this command hands to a shell.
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
        for body, is_remote in inner:
            out += commands(body, None if is_remote else run_dir, is_remote, depth + 1)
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
            here = _resolve(here, args[i + 1])
            i += 2
        elif a == "-c" and i + 1 < len(args):
            cfg.append(args[i + 1])
            i += 2
        elif a in ("--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"):
            here = None if a in ("--git-dir", "--work-tree") else here
            i += 2
        else:
            if a.startswith(("--git-dir=", "--work-tree=")):
                here = None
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
_BRANCH_TAKES = frozenset({"--sort", "--format", "--contains", "--no-contains", "--merged", "--no-merged",
                           "--points-at", "--set-upstream-to"})
_PUSH_TAKES = frozenset({"--push-option", "--repo", "--receive-pack", "--exec"})


def _help(args: list[str]) -> bool:
    return "--help" in args or "-h" in args


# The orchestrator's call (2026-12-12, reported to the owner; False restores 1.17.0):
# a session may create a new branch in its OWN worktree, `git switch -c <new>
# [<start>]` or `git checkout -b <new> [<start>]`, the way lanes have started their
# work (the 2026-12-12 replay: ~300 such commands, nearly all in the session's own
# harness worktree). CLAUDE.md forbids checkout and switch because in a shared tree
# they discard another agent's uncommitted edits or move a branch under it. This
# form does neither: the branch is new, and git refuses to switch when a local change
# would be overwritten, carrying the others along. It stays refused in the primary
# checkout (every session there would find itself on the new branch), in a worktree
# other than the session's own, and with any option that discards or merges local
# changes, resets an existing branch (`-C`, `-B`), detaches, or names paths.
LANE_MAY_NAME_ITS_BRANCH = True
_CREATE = {"switch": ("c", "--create"), "checkout": ("b", None)}


def _names_new_branch(sub: str, args: list[str]) -> bool:
    """Whether `git <sub> <args>` only creates a new branch, at HEAD or a start
    point: the create option, at most one start point, nothing but quiet/track, and
    no word computed when it runs (it could expand to an option)."""
    letter, long = _CREATE[sub]
    name, rest, i = None, [], 0
    while i < len(args):
        a = args[i]
        if a in ("-q", "--quiet", "-t", "--track", "--no-track") or a.startswith("--track="):
            i += 1
        elif (a.startswith("-") and not a.startswith("--") and a[-1] == letter and set(a[1:-1]) <= {"q"}) \
                or a == long:
            if name is not None or i + 1 >= len(args):
                return False
            name, i = args[i + 1], i + 2
        elif long and a.startswith(long + "="):
            name, i = a.split("=", 1)[1], i + 1
        elif a.startswith("-" + letter) and len(a) > 2:  # `-cnew`: the name attached
            if name is not None:
                return False
            name, i = a[2:], i + 1
        elif a.startswith("-"):
            return False
        else:
            rest.append(a)
            i += 1
    return (bool(name) and not name.startswith("-") and len(rest) <= 1
            and not any(re.search(r"[$`{}*?\[]", w) for w in args))  # expanded by the shell


def _lane_names_its_branch(cmd: Cmd, sub: str, args: list[str], co: Checkout, session: Checkout | None,
                           resolver: Resolver) -> bool:
    """LANE_MAY_NAME_ITS_BRANCH, judged only where the text shows all of it: not
    opaque, and every `cd` before it stayed in the session's own worktree."""
    if not (LANE_MAY_NAME_ITS_BRANCH and co.root != co.primary and session is not None
            and session.root == co.root and not cmd.opaque and _names_new_branch(sub, args)):
        return False
    for d in cmd.cds:
        c = resolver.checkout(d) if d else None
        if c is None or c.root != session.root:
            return False
    return True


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
        if sub == "push":
            forced = ("--force" in args or "f" in _short_flags(args, takes="o", long_takes=_PUSH_TAKES)
                      or any(a.startswith("+") for a in args))
            if forced:
                return ("`git push --force` (or `-f`, or a `+refspec`) overwrites the remote branch whatever "
                        "it holds now. For your own branch push with `--force-with-lease=<branch>:<sha you "
                        "expect there>`, or push under a new branch name")

    if co is None or not co.guarded:
        return None
    where = co.root
    if sub == "branch":
        flags = _short_flags(args, takes="u", long_takes=_BRANCH_TAKES)
        deletes = {"--delete", "--force"} & set(args) or {"d", "D", "f"} & flags
        if deletes and co.shared_refs:
            return (f"`git branch -d/-D/-f` deletes or moves a branch every checkout of this repository "
                    f"shares ({co.primary}). Leave local branches alone; /ship deletes a merged PR's remote "
                    f"branch")
        return None
    if sub == "worktree" and args[:1] and args[0] in ("remove", "rm"):
        targets = [a for a in args[1:] if not a.startswith("-")]
        for t in targets:
            path = _resolve(here, t)
            if path and (_is_harness(path) or path == co.primary and not _is_scratch(path)):
                return (f"`git worktree remove {t}` removes a checkout a session or thread works in: the "
                        f"harness's worktree folders hold the sessions' own. Leave those to the harness and "
                        f"the sweep, and make your own worktrees under ~/scratch/<task>/, where removing "
                        f"them is yours")
        return None
    if not co.shared_tree:
        return None
    if sub == "stash" and not (args[:1] and args[0] in ("list", "show", "create")):
        why = "`git stash` takes uncommitted work out of a checkout other sessions and subagents work in"
        instead = "Commit your work on your branch, or save it as a patch (`git diff > ~/scratch/<task>/x.patch`)"
    elif sub in ("checkout", "switch"):
        if _lane_names_its_branch(cmd, sub, args, co, session, resolver):
            return None
        why = f"`git {sub}` changes the branch or the files of a checkout other sessions and subagents work in"
        instead = ("Stay on your branch: read another revision with `git show <rev>:<path>`, resolve a "
                   "conflict by editing the file, publish under another name with `git push -u origin "
                   "HEAD:refs/heads/<name>`, and work on another commit or branch in your own checkout "
                   "(`git worktree add -b <branch> ~/scratch/<task>/wt <rev>`)")
        if LANE_MAY_NAME_ITS_BRANCH and co.root != co.primary:
            instead += (". To name a new branch for your work in your session's own worktree, run `git switch "
                        "-c <new-branch> [<start>]` from that worktree, with no other option")
    elif sub == "reset" and "--hard" in args:
        why = "`git reset --hard` discards the uncommitted work of a checkout other sessions and subagents work in"
        instead = ("Undo your own commit with `git revert`, and work on another commit in your own checkout "
                   "(`git worktree add --detach ~/scratch/<task>/wt <rev>`)")
    elif sub == "clean" and ("f" in _short_flags(args, takes="e") or "--force" in args) \
            and not ("n" in _short_flags(args, takes="e") or "--dry-run" in args):
        why = "`git clean -f` deletes untracked files of a checkout other sessions and subagents work in"
        instead = "Remove the files you made yourself, by name"
    else:
        return None
    return f"{why} ({where}). {instead}"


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
_TRIGGER = re.compile(r"git|pkill|killall|secrets|docker|ssh|corpus-cutover|release-approval|keys|"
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
        why = git_rule(cmd, resolver, session)
        if why:
            return why
        if session_guarded:
            for rule in SESSION_RULES:
                why = rule(cmd)
                if why:
                    return why
    return None
