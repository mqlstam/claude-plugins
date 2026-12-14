"""Coverage, publication, and withdrawal for the verify/verdict commit status.

Implements landing-v2.md §§4, 5, 8, and 11.

Ports boundary (§11):
- Only the port classes/helpers (`GitPort`, `_Sandbox`, `ApiHttp`, `TokenPort`, `GitHubServer`,
  `read_machine_id`) invoke external processes (`bounded.run`), network (`urllib`),
  or clock (`time.time` for JWT iat/exp). `ApiHttp` follows a redirect only for a GET to
  api.github.com, so the token never leaves it.
- Every sandbox git call runs in an isolated empty bare repository with objects borrowed
  from the clone via `GIT_ALTERNATE_OBJECT_DIRECTORIES`, clean environment, and verbs
  restricted to `SANDBOX_GIT_VERBS`. Its one write is `review-start`'s question: the commit
  that does not exist yet, written into the sandbox's own object directory, never the clone's.
- The clone itself is asked six things that locate and decide nothing (§4, §11):
  1. common git directory (`rev-parse --git-common-dir`),
  2. commit a name stands for (`rev-parse --verify HEAD^{commit}` or `<rev>^{commit}`),
  3. `remote.origin.url` (`config --get remote.origin.url`),
  4. object format (read from `<common_dir>/config`),
  5. push URL for a 404 refusal (`remote get-url --push origin`),
  6. the commit it tracks as main (`origin/HEAD`, else `origin/main`) and the branch that ref
     names: the base `review-start --full` takes, and for a refusal's cure whether `git fetch
     origin` and `git remote set-head origin --auto` are part of it.
"""
from __future__ import annotations

import base64
import json
import os
import re
import socket
import stat
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bounded  # noqa: E402

CONTEXT = "verify/verdict"

# GitHub commit status description limit (docs.github.com, landing-v2.md §5 step 5).
DESCRIPTION_LIMIT = 140

# Minimum git_dir tail kept in status descriptions: a repository's directory name and `/.git` fit in 24.
MIN_PATH_TAIL = 24

# Recursion cap across merge parents (landing-v2.md §4: far above real branch merge counts,
# well below Python's recursion limit).
MERGE_DEPTH = 64

# Maximum failure posts per commit in withdraw including readback retries (landing-v2.md §8:
# an honest publisher restores failure itself, so 3 bounds a contesting poster, S7).
WITHDRAW_POST_LIMIT = 3

# Maximum list pages followed via Link: next or GraphQL cursor (landing-v2.md §5: past 1,000
# items on one commit is not a state this command guesses through; exits 2).
MAX_PAGES = 10

# GitHub REST and GraphQL maximum items per page.
PER_PAGE = 100

# Single HTTPS request bound: same 30 s as agent-github-token.py and merge-queue.py against
# 0.4-0.9 s measured GitHub API calls.
HTTP_TIMEOUT_S = 30

# Local git plumbing read bound: object-store reads take milliseconds; 30 s bounds a stuck disk.
GIT_TIMEOUT_S = 30

# RS256 signature bound: openssl finishes in milliseconds; same bound as agent-github-token.py.
OPENSSL_TIMEOUT_S = 30

# `gh auth token` bound: reads local config/keychain; 30 s ends a hung keychain prompt.
GH_TOKEN_TIMEOUT_S = 30

# macOS `ioreg` bound: reading IOPlatformUUID takes milliseconds; 10 s bounds a stuck call.
IOREG_TIMEOUT_S = 10

# GitHub's error message kept in a refusal: its messages are one sentence; 200 keeps the line readable.
REFUSAL_MESSAGE_LIMIT = 200

# GitHub REST API origin (constant host: GH_HOST cannot redirect API calls, landing-v2.md §7).
API_BASE = "https://api.github.com"
API_VERSION = "2022-11-28"
USER_AGENT = "claude-tdd-workflow/1.23.0"

# GitHub App JWT bounds: backdate 60 s for clock drift, expire at 9 min (GitHub max is 10 min).
JWT_BACKDATE_S = 60
JWT_LIFETIME_S = 540

# Verdict App config path (landing-v2.md §3.1: never reads github-app.json).
DEFAULT_VERDICT_APP_CONFIG = "~/.config/claude-tdd-workflow/verdict-app.json"

# Fixed allowlist of git verbs permitted inside the isolated bare sandbox (landing-v2.md §11).
SANDBOX_GIT_VERBS = frozenset({
    "init",
    "version",
    "rev-parse",
    "rev-list",
    "merge-base",
    "merge-tree",
    "ls-tree",
    "diff-tree",
    "cat-file",
    # review-start's question (§4): the commit of the tree under review on HEAD, which does
    # not exist yet, written into this repository's own objects and gone with it.
    "commit-tree",
})

# The commit review-start asks about is never seen by anyone: a fixed name, so git reads no
# identity, and a fixed date after every real commit's (2100-01-01), so git's date-ordered
# walks take it first, as they take any tip, and no clock is read.
QUESTION_COMMIT_ENV = {
    "GIT_AUTHOR_NAME": "review-start",
    "GIT_AUTHOR_EMAIL": "review-start@invalid",
    "GIT_AUTHOR_DATE": "@4102444800 +0000",
    "GIT_COMMITTER_NAME": "review-start",
    "GIT_COMMITTER_EMAIL": "review-start@invalid",
    "GIT_COMMITTER_DATE": "@4102444800 +0000",
}

_OID_RE = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
# The ids a `target_url` names: GitHub's (SHA-1, lowercase), and nothing else (§5 step 5).
_SHA1_RE = re.compile(r"[0-9a-f]{40}")
# One reviewer pattern in one place (1.22.5 shape extended by `reader`, landing-v2.md §4):
# `native`, or `attested:`/`reader:` then `<provider>:<model>:<clientRequestId>` (or `<session>`);
# each part a non-empty word T3 gives (letters, digits, `._-`, and `/@+` too), a model id may hold
# a `:` of its own. Earlier `attested:<provider>:<clientRequestId>` receipts stay valid.
REVIEWER_PATTERN = re.compile(
    r"^(?:native|(?:attested|reader):[A-Za-z0-9][\w.-]*(?::[\w.@/+-]+)+)$"
)
_IOPLATFORM_UUID_RE = re.compile(r'"IOPlatformUUID"\s*=\s*"([^"]+)"')
_LINK_NEXT_RE = re.compile(r'<([^>]+)>;\s*rel="next"')
_REPO_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")

_OPEN_HEADS_QUERY = (
    "query($owner:String!,$name:String!,$after:String){"
    "repository(owner:$owner,name:$name){"
    "pullRequests(states:OPEN,first:100,after:$after){"
    "pageInfo{hasNextPage endCursor}"
    "nodes{number headRefOid commits(last:1){nodes{commit{oid status{"
    'context(name:"verify/verdict"){state targetUrl}}}}}}}}}'
)


class NotFound(Exception):
    """GitHub answered that the repository does not hold this commit (404 / 422)."""


class Unread(Exception):
    """A GitHub request failed, timed out, returned invalid data, or exceeded MAX_PAGES."""


class Refused(Exception):
    """GitHub answered a status POST and recorded nothing (INTERFACE.md §4): a token without
    the permission, the 1,000-status limit, a redirect that is not followed for a POST."""


class ConfigError(Exception):
    """verdict-app.json exists but cannot be used: refused out loud, never ignored."""


def _is_error(exc: BaseException, name: str) -> bool:
    return type(exc).__name__ == name


def _is_full_oid(value: object) -> bool:
    return isinstance(value, str) and bool(_OID_RE.fullmatch(value))


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_github_repo(url: str | None) -> str | None:
    """Parse `owner/name` from a GitHub remote URL, or None if not a github.com URL."""
    if not url or not isinstance(url, str):
        return None
    raw = url.strip()
    match = re.match(r"^(?:ssh://)?git@github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$", raw)
    if not match:
        match = re.match(r"^https?://(?:[^/@]+@)?github\.com/([^/]+/[^/]+?)(?:\.git)?/?$", raw)
    if not match:
        return None
    slug = match.group(1)
    return slug if _REPO_SLUG_RE.fullmatch(slug) else None


def target_url(repo: str, base: str, head: str) -> str:
    """The `target_url` of every `success` `publish` posts: the compare of exactly the diff
    the verdict covers, B the merge base step 2 read (landing-v2.md §5 step 5)."""
    return f"https://github.com/{repo}/compare/{base}...{head}"


def verdict_base(url: object, repo: str, head: str) -> str | None:
    """The base a status's `target_url` names for this repository and head, or None.

    The one parser (landing-v2.md §5 step 5): `publish`, the suite's gate and the merge
    group's reporter all call it, so no two readers disagree on what a status names. A
    base is named only by exactly `target_url(repo, B, head)` with B and head two full
    40-character lowercase ids; anything else names none."""
    if not (isinstance(url, str) and isinstance(repo, str) and isinstance(head, str)):
        return None
    if not (_REPO_SLUG_RE.fullmatch(repo) and _SHA1_RE.fullmatch(head)):
        return None
    prefix, suffix = f"https://github.com/{repo}/compare/", f"...{head}"
    if not (url.startswith(prefix) and url.endswith(suffix)):
        return None
    base = url[len(prefix):len(url) - len(suffix)]
    return base if _SHA1_RE.fullmatch(base) else None


# --- machine identifier port ------------------------------------------------------


def read_machine_id() -> str | None:
    """Read the machine's identifier from the machine itself (§4), never from the environment."""
    if sys.platform == "darwin":
        res = bounded.run(
            ["/usr/sbin/ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
            IOREG_TIMEOUT_S,
            env={"PATH": "/usr/sbin:/usr/bin:/bin"},
        )
        if res.returncode != 0:
            return None
        match = _IOPLATFORM_UUID_RE.search(res.stdout)
        if match:
            val = match.group(1).strip()
            return val or None
        return None

    try:
        raw = Path("/etc/machine-id").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return raw or None


def _resolve_machine(machine: str | None) -> str | None:
    if machine is not None:
        return machine if isinstance(machine, str) and machine else None
    return read_machine_id()


# --- git port (locating calls + isolated bare sandbox) ----------------------------


def _clean_git_env() -> dict[str, str]:
    """Minimal environment so user HOME, global/system config, and GIT_* vars cannot reach git."""
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": "/nonexistent",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_SYSTEM": "/dev/null",
        "GIT_ATTR_NOSYSTEM": "1",
    }


class GitPort:
    """The clone's locating calls (§4, §11): the six things of the module docstring."""

    @staticmethod
    def common_git_dir(clone: str) -> Path | None:
        res = bounded.run(
            ["git", "-c", "safe.directory=*", "rev-parse", "--git-common-dir"],
            GIT_TIMEOUT_S,
            cwd=clone,
            env=_clean_git_env(),
        )
        if res.returncode != 0:
            return None
        raw = res.stdout.strip()
        if not raw:
            return None
        path = Path(raw)
        full = path if path.is_absolute() else Path(clone) / path
        return Path(os.path.realpath(str(full)))

    @staticmethod
    def resolve_head(clone: str) -> str | None:
        res = bounded.run(
            ["git", "-c", "safe.directory=*", "rev-parse", "--verify", "HEAD^{commit}"],
            GIT_TIMEOUT_S,
            cwd=clone,
            env=_clean_git_env(),
        )
        if res.returncode != 0:
            return None
        oid = res.stdout.strip()
        return oid if _is_full_oid(oid) else None

    @staticmethod
    def resolve_commit(clone: str, rev: str) -> str | None:
        if _is_full_oid(rev):
            return rev
        res = bounded.run(
            ["git", "-c", "safe.directory=*", "rev-parse", "--verify", f"{rev}^{{commit}}"],
            GIT_TIMEOUT_S,
            cwd=clone,
            env=_clean_git_env(),
        )
        if res.returncode != 0:
            return None
        oid = res.stdout.strip()
        return oid if _is_full_oid(oid) else None

    @staticmethod
    def origin_url(clone: str) -> str | None:
        res = bounded.run(
            ["git", "-c", "safe.directory=*", "config", "--get", "remote.origin.url"],
            GIT_TIMEOUT_S,
            cwd=clone,
            env=_clean_git_env(),
        )
        if res.returncode != 0:
            return None
        url = res.stdout.strip()
        return url or None

    @staticmethod
    def push_url(clone: str) -> str | None:
        """Read only for the step-2 404 refusal message (§5, §11)."""
        res = bounded.run(
            ["git", "-c", "safe.directory=*", "remote", "get-url", "--push", "origin"],
            GIT_TIMEOUT_S,
            cwd=clone,
            env=_clean_git_env(),
        )
        if res.returncode != 0:
            return None
        url = res.stdout.strip()
        return url or None

    @staticmethod
    def tracking_tip(clone: str) -> tuple[str | None, str | None, str | None]:
        """(ref, commit, branch) the clone tracks as main: `origin/HEAD`, else `origin/main`; or
        (None, None, None). `branch` is origin's branch the ref names: the one `origin/HEAD`
        points at, None when it points at none."""
        for ref in ("refs/remotes/origin/HEAD", "refs/remotes/origin/main"):
            res = bounded.run(
                ["git", "-c", "safe.directory=*", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
                GIT_TIMEOUT_S,
                cwd=clone,
                env=_clean_git_env(),
            )
            oid = res.stdout.strip() if res.returncode == 0 else ""
            if _is_full_oid(oid):
                named = bounded.run(
                    ["git", "-c", "safe.directory=*", "rev-parse", "--verify", "--quiet", "--symbolic-full-name", ref],
                    GIT_TIMEOUT_S,
                    cwd=clone,
                    env=_clean_git_env(),
                )
                full = named.stdout.strip() if named.returncode == 0 else ""
                branch = full.removeprefix("refs/remotes/origin/") if full.startswith("refs/remotes/origin/") else ""
                return ref, oid, (branch if branch and branch != "HEAD" else None)
        return None, None, None


class _Sandbox:
    """Empty bare repository in a temp dir reading objects only from the clone's object store."""

    def __init__(self, common_dir: Path) -> None:
        self.common_dir = common_dir
        self._tmp: tempfile.TemporaryDirectory[str] | None = None
        self._bare_dir: Path | None = None
        self._env: dict[str, str] = {}
        self._is_commit_cache: dict[str, bool] = {}
        self._tree_cache: dict[str, str | None] = {}
        self._parents_cache: dict[str, list[str] | None] = {}
        self._ancestor_cache: dict[tuple[str, str], tuple[bool, bool]] = {}
        self._merge_base_cache: dict[tuple[str, str], str | None] = {}
        self._merge_tree_cache: dict[tuple[str, str], tuple[bool, bool, str | None]] = {}
        # Every commit a whole walk reached, with its tree and parents: closed under parents.
        self._graph: dict[str, tuple[str, tuple[str, ...]]] = {}
        self._reach_cache: dict[str, frozenset[str]] = {}

    @staticmethod
    def _detect_object_format(common_dir: Path) -> str:
        """Read extensions.objectformat from common_dir/config so a sha256 clone gets a sha256 sandbox."""
        cfg_path = common_dir / "config"
        try:
            text = cfg_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return "sha1"
        in_extensions = False
        for raw_line in text.splitlines():
            line = raw_line.split("#", 1)[0].split(";", 1)[0].strip()
            if not line:
                continue
            if line.startswith("[") and line.endswith("]"):
                in_extensions = line[1:-1].strip().lower() == "extensions"
                continue
            if in_extensions and "=" in line:
                k, v = line.split("=", 1)
                if k.strip().lower() == "objectformat" and v.strip().lower() == "sha256":
                    return "sha256"
        return "sha1"

    def __enter__(self) -> _Sandbox:
        self._tmp = tempfile.TemporaryDirectory(prefix="verify-sandbox-")
        tmp_path = Path(self._tmp.name)
        empty_home = tmp_path / "home"
        empty_home.mkdir()
        self._bare_dir = tmp_path / "bare"
        self._env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(empty_home),
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_SYSTEM": "/dev/null",
            "GIT_ATTR_NOSYSTEM": "1",
            "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(self.common_dir / "objects"),
        }
        init_cmd = ["git", "init", "--bare", "-q", "--template=", "-b", "main"]
        if self._detect_object_format(self.common_dir) == "sha256":
            init_cmd.append("--object-format=sha256")
        init_cmd.append(str(self._bare_dir))
        init = bounded.run(
            init_cmd,
            GIT_TIMEOUT_S,
            cwd=tmp_path,
            env=self._env,
        )
        if init.returncode != 0:
            raise RuntimeError(f"failed to initialize bare sandbox: {init.stderr.strip()}")
        return self

    def __exit__(self, *_exc: object) -> None:
        if self._tmp is not None:
            self._tmp.cleanup()
            self._tmp = None

    def git(self, *args: str, extra_env: dict[str, str] | None = None):
        assert self._bare_dir is not None
        if not args or args[0] not in SANDBOX_GIT_VERBS:
            raise ValueError(f"disallowed sandbox git verb: {args[:1]!r}")
        return bounded.run(
            [
                "git",
                "--git-dir",
                str(self._bare_dir),
                "-c",
                "core.attributesFile=/dev/null",
                "-c",
                "core.commitGraph=false",
                *args,
            ],
            GIT_TIMEOUT_S,
            cwd=self._bare_dir,
            env={**self._env, **(extra_env or {})},
        )

    def make_commit(self, tree: str, parents: list[str]) -> str | None:
        """The commit of `tree` on `parents`, in this repository's own objects (review-start's question)."""
        if not _is_full_oid(tree) or not all(self.is_commit(p) for p in parents):
            return None
        args = [arg for parent in parents for arg in ("-p", parent)]
        res = self.git("commit-tree", tree, *args, "-m", "review-start question", extra_env=QUESTION_COMMIT_ENV)
        oid = res.stdout.strip() if res.returncode == 0 else ""
        return oid if _is_full_oid(oid) else None

    def has_shallow_file(self) -> bool:
        """Checked only after a bare-repo git call fails, to name it in the refusal (§5 step 2)."""
        shallow = self.common_dir / "shallow"
        try:
            return shallow.is_file() and shallow.stat().st_size > 0
        except OSError:
            return False

    def is_commit(self, oid: str) -> bool:
        if not _is_full_oid(oid):
            return False
        if oid not in self._is_commit_cache:
            res = self.git("cat-file", "-t", oid)
            self._is_commit_cache[oid] = res.returncode == 0 and res.stdout.strip() == "commit"
        return self._is_commit_cache[oid]

    def tree_of(self, oid: str) -> str | None:
        if not _is_full_oid(oid):
            return None
        if oid not in self._tree_cache:
            if not self.is_commit(oid):
                self._tree_cache[oid] = None
            else:
                res = self.git("rev-parse", f"{oid}^{{tree}}")
                tree = res.stdout.strip() if res.returncode == 0 else ""
                self._tree_cache[oid] = tree if _is_full_oid(tree) else None
        return self._tree_cache[oid]

    def parents_of(self, oid: str) -> list[str] | None:
        if not _is_full_oid(oid):
            return None
        if oid not in self._parents_cache:
            if not self.is_commit(oid):
                self._parents_cache[oid] = None
            else:
                res = self.git("rev-list", "--parents", "-n", "1", oid)
                if res.returncode != 0:
                    self._parents_cache[oid] = None
                else:
                    tokens = res.stdout.strip().split()
                    self._parents_cache[oid] = tokens[1:] if tokens and tokens[0] == oid else None
        return self._parents_cache[oid]

    def is_ancestor(self, ancestor: str, descendant: str) -> tuple[bool, bool]:
        """Returns (ok, is_ancestor). ok=False indicates missing objects or git error."""
        if not (_is_full_oid(ancestor) and _is_full_oid(descendant)):
            return False, False
        key = (ancestor, descendant)
        if key not in self._ancestor_cache:
            if not (self.is_commit(ancestor) and self.is_commit(descendant)):
                self._ancestor_cache[key] = (False, False)
            else:
                res = self.git("merge-base", "--is-ancestor", ancestor, descendant)
                if res.returncode == 0:
                    self._ancestor_cache[key] = (True, True)
                elif res.returncode == 1:
                    self._ancestor_cache[key] = (True, False)
                else:
                    self._ancestor_cache[key] = (False, False)
        return self._ancestor_cache[key]

    def _walk_whole(self, oid: str) -> str | None:
        """Puts every commit reachable from `oid` into the graph with one whole walk; None, or
        git's error (a missing object fails it). A whole walk has nothing to exclude, so no
        commit date can end it early: git's limited walk `B..H` stops by date and, on a
        history where a commit is dated after its descendants, takes ancestors of B for new
        ones (landing-v2.md §5 step 2)."""
        if oid in self._graph:
            return None
        res = self.git("rev-list", "--parents", "--format=%T", oid)
        if res.returncode != 0:
            return res.stderr.strip() or "git rev-list failed"
        found: dict[str, tuple[str, tuple[str, ...]]] = {}
        lines = res.stdout.splitlines()
        for header, tree in zip(lines[::2], lines[1::2]):
            word, commit, *parents = header.split()
            if word != "commit" or not _is_full_oid(commit) or not _is_full_oid(tree.strip()):
                return f"unreadable rev-list line {header!r}"
            found[commit] = (tree.strip(), tuple(parents))
        if oid not in found or any(p not in found for _tree, parents in found.values() for p in parents):
            return f"rev-list of {oid[:12]} did not reach every parent"
        self._graph.update(found)
        return None

    def _reachable(self, oid: str) -> frozenset[str]:
        """The commits reachable from `oid`, itself included; `oid` is in the graph."""
        if oid not in self._reach_cache:
            seen, todo = {oid}, [oid]
            while todo:
                for parent in self._graph[todo.pop()][1]:
                    if parent not in seen:
                        seen.add(parent)
                        todo.append(parent)
            self._reach_cache[oid] = frozenset(seen)
        return self._reach_cache[oid]

    def _between(self, base: str, head: str) -> tuple[list[tuple[str, str]] | None, str]:
        """The commits reachable from `head` and not from `base`, as (commit, tree), oldest
        first: every parent before its children, a commit's parents taken in their order. The
        set and the order come from the graph alone, never from a commit date. (None, why)
        when a walk fails."""
        if not (_is_full_oid(base) and _is_full_oid(head)):
            return None, "invalid commit id"
        for oid in (head, base):  # B under H is then in the graph already: one walk
            err = self._walk_whole(oid)
            if err is not None:
                return None, f"shallow clone ({err})" if self.has_shallow_file() else err
        seen = set(self._reachable(base))
        out: list[tuple[str, str]] = []
        if head in seen:
            return out, ""
        seen.add(head)
        stack = [(head, iter(self._graph[head][1]))]
        while stack:
            commit, parents = stack[-1]
            parent = next((p for p in parents if p not in seen), None)
            if parent is None:
                stack.pop()
                out.append((commit, self._graph[commit][0]))
            else:
                seen.add(parent)
                stack.append((parent, iter(self._graph[parent][1])))
        return out, ""

    def count_between(self, base: str, head: str) -> tuple[bool, int | None, str]:
        """How many commits are reachable from `head` and not from `base` (step 2's count)."""
        pairs, err = self._between(base, head)
        return (False, None, err) if pairs is None else (True, len(pairs), "")

    def ancestors_between(self, base: str, head: str) -> tuple[bool, list[tuple[str, str]]]:
        """The commits reachable from `head` and not from `base` as (commit, tree), oldest first."""
        pairs, _err = self._between(base, head)
        return (False, []) if pairs is None else (True, pairs)

    def merge_bases(self, a: str, b: str) -> tuple[bool, list[str]]:
        if not (_is_full_oid(a) and _is_full_oid(b)):
            return False, []
        if not (self.is_commit(a) and self.is_commit(b)):
            return False, []
        res = self.git("merge-base", "--all", a, b)
        if res.returncode != 0:
            return False, []
        bases = [line.strip() for line in res.stdout.splitlines() if _is_full_oid(line.strip())]
        return True, bases

    def unique_merge_base(self, a: str, b: str) -> str | None:
        if not (_is_full_oid(a) and _is_full_oid(b)):
            return None
        key = (a, b) if a <= b else (b, a)
        if key not in self._merge_base_cache:
            ok, bases = self.merge_bases(a, b)
            self._merge_base_cache[key] = bases[0] if ok and len(bases) == 1 else None
        return self._merge_base_cache[key]

    def merge_two_parents(self, p1: str, p2: str) -> tuple[bool, bool, str | None]:
        """Compute git's own merge of (p1, p2) with no config/attributes. Returns (ok, clean, tree)."""
        key = (p1, p2)
        if key not in self._merge_tree_cache:
            res = self.git("merge-tree", "--write-tree", "--name-only", "--no-messages", p1, p2)
            if res.returncode in (0, 1):
                lines = res.stdout.splitlines()
                tree = lines[0].strip() if lines else ""
                if _is_full_oid(tree):
                    self._merge_tree_cache[key] = (True, res.returncode == 0, tree)
                else:
                    self._merge_tree_cache[key] = (False, False, None)
            else:
                self._merge_tree_cache[key] = (False, False, None)
        return self._merge_tree_cache[key]

    def merge_two_parents_with_conflicts(
        self, p1: str, p2: str
    ) -> tuple[bool, bool, str | None, list[str]]:
        """As merge_two_parents, also returning the conflicted path list (for review-start --integration)."""
        res = self.git("merge-tree", "--write-tree", "--name-only", "--no-messages", p1, p2)
        if res.returncode not in (0, 1):
            return False, False, None, []
        lines = res.stdout.splitlines()
        tree = lines[0].strip() if lines else ""
        if not _is_full_oid(tree):
            return False, False, None, []
        conflicted = [line for line in lines[1:] if line] if res.returncode == 1 else []
        return True, res.returncode == 0, tree, conflicted

    def diff_paths(self, tree_a: str, tree_b: str) -> list[str]:
        if not (_is_full_oid(tree_a) and _is_full_oid(tree_b)):
            return []
        res = self.git(
            "diff-tree", "-r", "--name-only", "--no-renames", "--ignore-submodules=none", "-z",
            tree_a, tree_b,
        )
        if res.returncode != 0:
            return []
        return sorted(p for p in res.stdout.split("\0") if p)

    def ls_tree_entries(self, tree_oid: str) -> dict[str, tuple[str, str]]:
        """{path: (mode, oid)} for every entry in tree_oid."""
        if not _is_full_oid(tree_oid):
            return {}
        res = self.git("ls-tree", "-r", "-z", "--full-tree", tree_oid)
        if res.returncode != 0:
            return {}
        entries: dict[str, tuple[str, str]] = {}
        for record in res.stdout.split("\0"):
            if not record or "\t" not in record:
                continue
            meta, path = record.split("\t", 1)
            parts = meta.split(" ")
            if len(parts) == 3:
                entries[path] = (parts[0], parts[2])
        return entries

    def blob_text(self, blob_oid: str) -> str | None:
        if not _is_full_oid(blob_oid):
            return None
        res = self.git("cat-file", "blob", blob_oid)
        if res.returncode != 0:
            return None
        return res.stdout


# --- HTTPS port to api.github.com -------------------------------------------------


class ApiHttp:
    """Every request to GitHub goes through this opener (§5 step 5): a redirect is followed
    only for a GET and only to a URL under API_BASE, so the token never travels to another
    host and a POST is never replayed elsewhere. A redirect it does not follow comes back as
    the HTTP error it was (3xx): for a status POST that is a refusal, for a read an unread
    request."""

    class _Redirects(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if req.get_method() == "GET" and newurl.startswith(f"{API_BASE}/"):
                return super().redirect_request(req, fp, code, msg, headers, newurl)
            raise urllib.error.HTTPError(req.full_url, code, msg, headers, fp)

    @classmethod
    def urlopen(cls, request: urllib.request.Request, timeout: float):
        return urllib.request.build_opener(cls._Redirects).open(request, timeout=timeout)


# --- token & verdict-app.json port ------------------------------------------------


@dataclass(frozen=True)
class VerdictAppConfig:
    issuer: str
    installation_id: str
    private_key_path: str
    repositories: frozenset[str]
    bot_login: str | None = None

    def covers(self, repo: str | None) -> bool:
        return bool(repo) and repo.lower() in {r.lower() for r in self.repositories}


class TokenPort:
    """In-process GitHub token resolution: verdict-app.json or `gh auth token` (§3.1, §5)."""

    @staticmethod
    def _check_mode_600(path: str) -> None:
        st = os.stat(path)
        if st.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise ConfigError(
                f"{path} is readable by others (mode {stat.S_IMODE(st.st_mode):o}); chmod 600 it"
            )

    @classmethod
    def load_verdict_app(cls, path: str | None = None) -> VerdictAppConfig | None:
        cfg_path = os.path.expanduser(path or DEFAULT_VERDICT_APP_CONFIG)
        if not os.path.exists(cfg_path):
            return None
        cls._check_mode_600(cfg_path)
        try:
            with open(cfg_path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError) as exc:
            raise ConfigError(f"{cfg_path} is unreadable ({exc})") from exc
        if not isinstance(data, dict):
            raise ConfigError(f"{cfg_path} must contain a JSON object")
        issuer = data.get("clientId") or data.get("appId")
        missing = [k for k in ("installationId", "privateKeyPath", "repositories") if not data.get(k)]
        if not issuer:
            missing.append("clientId or appId")
        if missing:
            raise ConfigError(f"{cfg_path} lacks {', '.join(missing)}")
        repos = data["repositories"]
        if not isinstance(repos, list) or not all(
            isinstance(r, str) and _REPO_SLUG_RE.fullmatch(r) for r in repos
        ):
            raise ConfigError(f"{cfg_path}: repositories must be a list of owner/repo")
        key_path = os.path.expanduser(str(data["privateKeyPath"]))
        if not os.path.isfile(key_path):
            raise ConfigError(f"{cfg_path}: private key {key_path} is missing")
        cls._check_mode_600(key_path)
        bot_login = data.get("botLogin")
        if bot_login is not None and not isinstance(bot_login, str):
            raise ConfigError(f"{cfg_path}: botLogin must be a string")
        return VerdictAppConfig(
            issuer=str(issuer),
            installation_id=str(data["installationId"]),
            private_key_path=key_path,
            repositories=frozenset(repos),
            bot_login=bot_login or None,
        )

    @staticmethod
    def _b64(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")

    @classmethod
    def app_jwt(cls, config: VerdictAppConfig, now_fn=time.time) -> str:
        now = int(now_fn())
        header = cls._b64(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
        claims = {"iat": now - JWT_BACKDATE_S, "exp": now + JWT_LIFETIME_S, "iss": config.issuer}
        payload = cls._b64(json.dumps(claims, separators=(",", ":")).encode())
        signed = bounded.run_secret(
            ["openssl", "dgst", "-sha256", "-sign", config.private_key_path],
            OPENSSL_TIMEOUT_S,
            input=f"{header}.{payload}".encode("ascii"),
        )
        if signed.returncode != 0 or not signed.stdout:
            raise Unread(f"openssl could not sign with {config.private_key_path}")
        return f"{header}.{payload}.{cls._b64(signed.stdout)}"

    @classmethod
    def mint_installation_token(
        cls,
        config: VerdictAppConfig,
        repo: str,
        *,
        urlopen=ApiHttp.urlopen,
        now_fn=time.time,
    ) -> tuple[str, str]:
        """Mint an in-memory installation token and bot login (never printed or written to disk)."""
        jwt_token = cls.app_jwt(config, now_fn=now_fn)
        repo_name = repo.split("/", 1)[1]
        req = urllib.request.Request(
            f"{API_BASE}/app/installations/{config.installation_id}/access_tokens",
            method="POST",
            data=json.dumps({"repositories": [repo_name]}).encode("utf-8"),
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {jwt_token}",
                "X-GitHub-Api-Version": API_VERSION,
                "Content-Type": "application/json",
                "User-Agent": USER_AGENT,
            },
        )
        try:
            with urlopen(req, timeout=HTTP_TIMEOUT_S) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            code = exc.code
            try:
                exc.close()
            except OSError:
                pass
            raise Unread(f"GitHub refused verdict App installation token: HTTP {code}") from None
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise Unread(f"verdict App token exchange failed ({exc.__class__.__name__})") from None
        token = data.get("token") if isinstance(data, dict) else None
        if not isinstance(token, str) or not token:
            raise Unread("GitHub's verdict App token answer had no token")

        bot_login = config.bot_login
        if not bot_login:
            app_req = urllib.request.Request(
                f"{API_BASE}/app",
                method="GET",
                headers={
                    "Accept": "application/vnd.github+json",
                    "Authorization": f"Bearer {jwt_token}",
                    "X-GitHub-Api-Version": API_VERSION,
                    "User-Agent": USER_AGENT,
                },
            )
            try:
                with urlopen(app_req, timeout=HTTP_TIMEOUT_S) as resp:
                    app_data = json.loads(resp.read().decode("utf-8"))
            except (urllib.error.URLError, OSError, ValueError) as exc:
                raise Unread(f"verdict App identity lookup failed ({exc.__class__.__name__})") from None
            slug = app_data.get("slug") if isinstance(app_data, dict) else None
            if not isinstance(slug, str) or not slug:
                raise Unread("GitHub's /app answer had no slug")
            bot_login = f"{slug}[bot]"
        return token, bot_login

    @staticmethod
    def gh_auth_token() -> str:
        env = {k: v for k, v in os.environ.items() if k != "GH_HOST"}
        res = bounded.run_secret(
            ["gh", "auth", "token", "--hostname", "github.com"],
            GH_TOKEN_TIMEOUT_S,
            env=env,
        )
        token = res.stdout.decode("utf-8", errors="replace").strip()
        if res.returncode != 0 or not token:
            raise Unread("`gh auth token --hostname github.com` failed")
        return token

    @classmethod
    def resolve(
        cls,
        repo: str,
        *,
        verdict_app_path: str | None = None,
        urlopen=ApiHttp.urlopen,
        now_fn=time.time,
    ) -> tuple[str, str | None]:
        """Return (bearer_token, precomputed_identity_or_None)."""
        config = cls.load_verdict_app(verdict_app_path)
        if config is not None and config.covers(repo):
            return cls.mint_installation_token(config, repo, urlopen=urlopen, now_fn=now_fn)
        return cls.gh_auth_token(), None


# --- GitHub HTTPS port ------------------------------------------------------------


class GitHubServer:
    """Real GitHub API client implementing INTERFACE.md §4's server port."""

    def __init__(
        self,
        repo: str,
        token: str,
        *,
        identity_override: str | None = None,
        urlopen=ApiHttp.urlopen,
    ) -> None:
        if not _REPO_SLUG_RE.fullmatch(repo):
            raise ValueError(f"invalid repository slug: {repo!r}")
        self.repo = repo
        self._token = token
        self._identity: str | None = identity_override
        self._urlopen = urlopen
        self._repository_answer: dict | None = None

    def _headers(self, *, content_type: bool = False) -> dict[str, str]:
        hdrs = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self._token}",
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": USER_AGENT,
        }
        if content_type:
            hdrs["Content-Type"] = "application/json"
        return hdrs

    def _request_json(
        self,
        method: str,
        url: str,
        *,
        body: dict | None = None,
        status_post: bool = False,
    ) -> tuple[object, str | None]:
        if not url.startswith(f"{API_BASE}/"):
            raise Unread(f"refused non-GitHub API URL: {url}")
        raw_body = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            url,
            method=method,
            data=raw_body,
            headers=self._headers(content_type=body is not None),
        )
        try:
            with self._urlopen(req, timeout=HTTP_TIMEOUT_S) as resp:
                raw = resp.read().decode("utf-8")
                link_header = resp.headers.get("Link") if hasattr(resp, "headers") else None
        except urllib.error.HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.read().decode("utf-8", errors="replace")
            except OSError:
                pass
            finally:
                try:
                    exc.close()
                except OSError:
                    pass
            if exc.code == 404:
                raise NotFound(url) from None
            if status_post and exc.code == 422 and "No commit found for SHA" in err_body:
                raise NotFound(url) from None
            if status_post and exc.code < 500:
                raise Refused(self._refusal(exc.code, err_body, url)) from None
            raise Unread(f"GitHub HTTP {exc.code} on {method} {url}") from None
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            raise Unread(f"GitHub request failed ({exc.__class__.__name__})") from None
        try:
            data = json.loads(raw) if raw.strip() else None
        except ValueError as exc:
            raise Unread(f"GitHub returned invalid JSON ({exc})") from None
        next_url = None
        if isinstance(link_header, str):
            m = _LINK_NEXT_RE.search(link_header)
            if m:
                next_url = m.group(1)
        return data, next_url

    @staticmethod
    def _refusal(code: int, err_body: str, url: str) -> str:
        """GitHub's code and message for a POST it refused, with the cure where there is one."""
        try:
            message = json.loads(err_body).get("message")
        except (ValueError, AttributeError):
            message = None
        text = f"GitHub refused POST {url[len(API_BASE):]}: HTTP {code}"
        if isinstance(message, str) and message:
            text += f" {message[:REFUSAL_MESSAGE_LIMIT]}"
        if 300 <= code < 400:
            text += "; the repository has moved: correct `remote.origin.url`"
        return text

    def _get_paginated(self, path: str) -> list[dict]:
        sep = "&" if "?" in path else "?"
        url: str | None = f"{API_BASE}{path}{sep}per_page={PER_PAGE}"
        items: list[dict] = []
        for page in range(1, MAX_PAGES + 1):
            assert url is not None
            try:
                data, next_url = self._request_json("GET", url)
            except NotFound:
                raise Unread(f"GitHub HTTP 404 on GET {url}") from None
            if not isinstance(data, list):
                raise Unread(f"GitHub returned non-list for {path}")
            items.extend(x for x in data if isinstance(x, dict))
            if not next_url:
                return items
            if page >= MAX_PAGES:
                raise Unread(f"list at {path} exceeded {MAX_PAGES} pages ({MAX_PAGES * PER_PAGE} items)")
            url = next_url
        return items

    def _repository(self) -> dict:
        """`GET /repos/R`, read once: the default branch and the full name are one answer."""
        if self._repository_answer is None:
            try:
                data, _ = self._request_json("GET", f"{API_BASE}/repos/{self.repo}")
            except NotFound:
                raise Unread(f"repository {self.repo} not found") from None
            if not isinstance(data, dict):
                raise Unread(f"repository {self.repo} answer is not an object")
            self._repository_answer = data
        return self._repository_answer

    def default_branch(self) -> str:
        branch = self._repository().get("default_branch")
        if not isinstance(branch, str) or not branch:
            raise Unread(f"repository {self.repo} has no default_branch")
        return branch

    def full_name(self) -> str:
        name = self._repository().get("full_name")
        if not isinstance(name, str) or not _REPO_SLUG_RE.fullmatch(name):
            raise Unread(f"repository {self.repo} answer has no full_name")
        return name

    def compare(self, branch: str, head: str) -> dict:
        enc_branch = urllib.parse.quote(branch, safe="")
        data, _ = self._request_json(
            "GET", f"{API_BASE}/repos/{self.repo}/compare/{enc_branch}...{head}"
        )
        if not isinstance(data, dict):
            raise Unread("compare returned non-object")
        mb = (data.get("merge_base_commit") or {}).get("sha")
        ahead = data.get("ahead_by")
        if not _is_full_oid(mb) or not isinstance(ahead, int):
            raise Unread("compare answer lacked merge_base_commit.sha or ahead_by")
        return {"merge_base": mb, "ahead_by": ahead}

    def branch_heads(self, commit: str) -> list[str]:
        rows = self._get_paginated(f"/repos/{self.repo}/commits/{commit}/branches-where-head")
        return [
            row["name"]
            for row in rows
            if isinstance(row, dict) and isinstance(row.get("name"), str) and row["name"]
        ]

    def pulls(self, commit: str) -> list[dict]:
        rows = self._get_paginated(f"/repos/{self.repo}/commits/{commit}/pulls")
        out: list[dict] = []
        for pr in rows:
            num = pr.get("number")
            head_obj = pr.get("head") if isinstance(pr.get("head"), dict) else {}
            head_repo = (
                (head_obj.get("repo") or {}).get("full_name")
                if isinstance(head_obj.get("repo"), dict)
                else None
            )
            base_obj = pr.get("base") if isinstance(pr.get("base"), dict) else {}
            out.append({
                "number": int(num) if isinstance(num, int) else 0,
                "state": str(pr.get("state") or "").lower(),
                "head": str(head_obj.get("sha") or ""),
                "head_in_repo": bool(head_repo) and head_repo.lower() == self.repo.lower(),
                "base": str(base_obj.get("ref") or ""),
            })
        return out

    def statuses(self, commit: str) -> list[dict]:
        rows = self._get_paginated(f"/repos/{self.repo}/commits/{commit}/statuses")
        out: list[dict] = []
        for entry in rows:
            creator = entry.get("creator") if isinstance(entry.get("creator"), dict) else {}
            url = entry.get("target_url")
            out.append({
                "context": str(entry.get("context") or ""),
                "state": str(entry.get("state") or "").lower(),
                "description": str(entry.get("description") or ""),
                "target_url": url if isinstance(url, str) else None,
                "creator": str(creator.get("login") or ""),
            })
        return out

    def post_status(
        self, commit: str, state: str, description: str, target_url: str | None = None
    ) -> None:
        body = {"state": state, "context": CONTEXT, "description": description[:DESCRIPTION_LIMIT]}
        if target_url is not None:
            body["target_url"] = target_url
        self._request_json(
            "POST",
            f"{API_BASE}/repos/{self.repo}/statuses/{commit}",
            body=body,
            status_post=True,
        )

    def open_heads(self) -> list[dict]:
        owner, name = self.repo.split("/", 1)
        cursor: str | None = None
        out: list[dict] = []
        for page in range(1, MAX_PAGES + 1):
            variables: dict[str, object] = {"owner": owner, "name": name, "after": cursor}
            try:
                resp, _ = self._request_json(
                    "POST",
                    f"{API_BASE}/graphql",
                    body={"query": _OPEN_HEADS_QUERY, "variables": variables},
                )
            except NotFound:
                raise Unread("GitHub GraphQL endpoint returned 404") from None
            if not isinstance(resp, dict) or resp.get("errors") or not isinstance(resp.get("data"), dict):
                raise Unread("GitHub GraphQL open_heads returned errors")
            prs = ((resp["data"].get("repository") or {}).get("pullRequests")) or {}
            nodes = prs.get("nodes")
            if not isinstance(nodes, list):
                raise Unread("GitHub GraphQL open_heads lacked pullRequests.nodes")
            for node in nodes:
                if not isinstance(node, dict):
                    continue
                head_oid = node.get("headRefOid")
                num = node.get("number")
                commits_nodes = ((node.get("commits") or {}).get("nodes")) or []
                listed: str | None = None
                verdict: str | None = None
                target_url: str | None = None
                if commits_nodes and isinstance(commits_nodes[0], dict):
                    commit_obj = commits_nodes[0].get("commit") or {}
                    listed_oid = commit_obj.get("oid")
                    listed = listed_oid if isinstance(listed_oid, str) else None
                    status_obj = commit_obj.get("status") or {}
                    ctx_obj = status_obj.get("context") or {}
                    raw_state = ctx_obj.get("state")
                    if isinstance(raw_state, str) and raw_state:
                        lowered = raw_state.lower()
                        if lowered in ("success", "failure"):
                            verdict = lowered
                    raw_url = ctx_obj.get("targetUrl")
                    target_url = raw_url if isinstance(raw_url, str) and raw_url else None
                # The rule decides what an answer without a head or a listed commit means.
                out.append({
                    "number": int(num) if isinstance(num, int) else 0,
                    "head": head_oid if isinstance(head_oid, str) else None,
                    "commit": listed,
                    "verdict": verdict,
                    "target_url": target_url,
                })
            page_info = prs.get("pageInfo") or {}
            if not page_info.get("hasNextPage"):
                return out
            if page >= MAX_PAGES:
                raise Unread(f"open_heads exceeded {MAX_PAGES} pages ({MAX_PAGES * PER_PAGE} PRs)")
            cursor = page_info.get("endCursor")
            if not isinstance(cursor, str) or not cursor:
                raise Unread("open_heads pagination lacked endCursor")
        return out

    def identity(self) -> str:
        if self._identity is not None:
            return self._identity
        try:
            data, _ = self._request_json("GET", f"{API_BASE}/user")
        except NotFound:
            raise Unread("GitHub /user returned 404") from None
        login = data.get("login") if isinstance(data, dict) else None
        if not isinstance(login, str) or not login:
            raise Unread("GitHub /user answer had no login")
        self._identity = login
        return login

    def rules(self, branch: str) -> list[dict]:
        enc_branch = urllib.parse.quote(branch, safe="")
        rows = self._get_paginated(f"/repos/{self.repo}/rules/branches/{enc_branch}")
        return [
            {
                "type": row.get("type"),
                "ruleset_id": row.get("ruleset_id"),
                "parameters": row.get("parameters") if isinstance(row.get("parameters"), dict) else {},
            }
            for row in rows
        ]

    def ruleset(self, ruleset_id: int) -> dict:
        """One ruleset; `bypass_actors` only where GitHub returns it (to a token with write
        access to the ruleset), so its absence stays visible to the rule."""
        try:
            data, _ = self._request_json(
                "GET", f"{API_BASE}/repos/{self.repo}/rulesets/{int(ruleset_id)}"
            )
        except NotFound:
            raise Unread(f"GitHub HTTP 404 on ruleset {ruleset_id}") from None
        if not isinstance(data, dict):
            raise Unread(f"ruleset {ruleset_id} answer is not an object")
        if "bypass_actors" not in data:
            return {}
        actors = data["bypass_actors"]
        if not isinstance(actors, list):
            raise Unread(f"ruleset {ruleset_id} bypass_actors is not a list")
        return {
            "bypass_actors": [
                {
                    "actor_id": actor.get("actor_id"),
                    "actor_type": actor.get("actor_type"),
                    "bypass_mode": actor.get("bypass_mode"),
                }
                for actor in actors
                if isinstance(actor, dict)
            ]
        }


# --- receipt loading and pure coverage rule (§4) ----------------------------------


@dataclass(frozen=True)
class _Receipt:
    id: str
    kind: str
    base: str | None
    tree: str
    predecessor: str | None
    merge: str | None
    parents: tuple[str, ...]
    verdict: str
    reviewer: str
    ended: str
    # Marked by a `withdraw` in this clone: read only as evidence, so that a re-read whose
    # link is marked joins no chain (§4, the read chain).
    withdrawn: bool = False


def _read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _write_marker(path: Path, data: dict) -> None:
    """Write a withdrawal's marker once: a marker that exists is never written again, so it
    keeps the first commit whose withdrawal wrote it (landing-v2.md section 8)."""
    partial = path.with_name(f"{path.name}.{os.getpid()}.partial")
    partial.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    try:
        os.link(partial, path)
    except FileExistsError:
        pass
    finally:
        partial.unlink()


def _receipt_of(rid: str, request: dict, receipt: dict) -> _Receipt | None:
    """A receipt as the rule reads it from its request and its receipt, or None (§4)."""
    kind = request.get("kind")
    verdict = receipt.get("verdict")
    tree = request.get("tree")
    if kind not in ("full", "delta", "integration"):
        return None
    if verdict not in ("READY", "NEEDS_FIX"):
        return None
    if not isinstance(tree, str) or not tree or receipt.get("tree") != tree:
        return None
    base = request.get("base")
    if base is not None and not isinstance(base, str):
        return None
    predecessor = request.get("predecessor")
    if predecessor is not None and not isinstance(predecessor, str):
        predecessor = None
    merge = request.get("merge")
    if merge is not None and not isinstance(merge, str):
        merge = None
    raw_parents = request.get("parents")
    parents: tuple[str, ...] = ()
    if isinstance(raw_parents, list) and all(isinstance(p, str) for p in raw_parents):
        parents = tuple(raw_parents)
    reviewer = receipt.get("reviewer")
    ended = receipt.get("ended")
    return _Receipt(
        id=rid,
        kind=kind,
        base=base,
        tree=tree,
        predecessor=predecessor,
        merge=merge,
        parents=parents,
        verdict=verdict,
        reviewer=reviewer if isinstance(reviewer, str) else "",
        ended=ended if isinstance(ended, str) else "",
    )


def _load_receipts(
    common_dir: Path,
    *,
    machine: str,
    skipped_origins: list[str] | None = None,
) -> dict[str, _Receipt]:
    """Load ended receipts made in this clone on this machine (§4 belief 2), every one of
    them: a receipt marked in this clone is `withdrawn`."""
    reviews_dir = common_dir / "verify-reviews"
    if not reviews_dir.is_dir():
        return {}
    common_dir_real = os.path.realpath(str(common_dir))
    loaded: dict[str, _Receipt] = {}
    for receipt_path in sorted(reviews_dir.glob("*.receipt.json")):
        rid = receipt_path.name[: -len(".receipt.json")]
        if not rid:
            continue
        receipt = _read_json(receipt_path)
        request = _read_json(reviews_dir / f"{rid}.json")
        if receipt is None or request is None:
            continue
        if receipt.get("id") != rid or request.get("id") != rid:
            continue
        origin = receipt.get("origin")
        if not isinstance(origin, dict):
            if skipped_origins is not None:
                skipped_origins.append(f"{rid} (no origin)")
            continue
        orig_machine = origin.get("machine")
        orig_git_dir = origin.get("git_dir")
        if (
            not isinstance(orig_machine, str)
            or not orig_machine
            or not isinstance(orig_git_dir, str)
            or not orig_git_dir
        ):
            if skipped_origins is not None:
                skipped_origins.append(f"{rid} (invalid origin)")
            continue
        if orig_machine != machine or orig_git_dir != common_dir_real:
            if skipped_origins is not None:
                skipped_origins.append(f"{rid} @ {orig_machine}:{orig_git_dir}")
            continue
        parsed = _receipt_of(rid, request, receipt)
        if parsed is not None:
            withdrawn = (reviews_dir / f"{rid}.withdrawn.json").exists()
            loaded[rid] = replace(parsed, withdrawn=withdrawn)
    return loaded


def _as_if_unmarked(receipts: dict[str, _Receipt]) -> dict[str, _Receipt]:
    """The same receipts read as if none were marked: what a withdrawn commit rested on."""
    return {rid: replace(r, withdrawn=False) for rid, r in receipts.items()}


def _dedup_preserve(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _can_follow(prev: _Receipt, nxt: _Receipt) -> bool:
    """Whether receipt `nxt` may immediately follow `prev` in a read chain (§4)."""
    if nxt.kind == "integration":
        return False
    if prev.verdict == "NEEDS_FIX":
        return nxt.kind == "delta" and nxt.predecessor == prev.id and nxt.base == prev.tree
    return nxt.base == prev.tree


def _reread_lineage(receipts: dict[str, _Receipt], r: _Receipt) -> list[str]:
    """`r` and the NEEDS_FIX links it re-reads, oldest first (§4, the read chain).

    A re-read continues a NEEDS_FIX link (the pointer selects it) and was shown that link's
    own diff: the same first and the same last tree (the trees decide). It stands in the
    link's place in the chain, and the link stays in the evidence. A review that continues
    a NEEDS_FIX and was shown another diff is no re-read: a delta, or nothing.
    """
    lineage = [r.id]
    cur = r
    while cur.kind == "delta" and cur.predecessor in receipts and cur.predecessor not in lineage:
        link = receipts[cur.predecessor]
        if not (
            link.kind in ("full", "delta")
            and link.verdict == "NEEDS_FIX"
            and link.base == cur.base
            and link.tree == cur.tree
        ):
            break
        lineage.insert(0, link.id)
        cur = link
    return lineage


def _find_read_chain(
    receipts: dict[str, _Receipt], start_tree: str, target_tree: str
) -> list[str] | None:
    """Shortest valid read chain of receipt IDs from start_tree to target_tree, or None.

    Each node is a receipt; a re-read joins where the link it re-reads joins, and the
    chain names both (`_reread_lineage`). The lineages are read over every receipt, the
    withdrawn ones included, and one that holds a withdrawn receipt joins no chain.
    """
    if start_tree == target_tree:
        return []
    lineages: dict[str, list[str]] = {}
    for rid, r in receipts.items():
        lineage = _reread_lineage(receipts, r)
        if not any(receipts[link].withdrawn for link in lineage):
            lineages[rid] = lineage
    queue: deque[tuple[str, list[str]]] = deque()
    visited: set[str] = set()
    for rid in lineages:
        r = receipts[rid]
        if r.kind in ("full", "delta") and r.base == start_tree:
            visited.add(rid)
            queue.append((rid, lineages[rid]))
    while queue:
        prev_id, path = queue.popleft()
        prev = receipts[prev_id]
        if prev.verdict == "READY" and prev.tree == target_tree:
            return path
        for rid in lineages:
            if rid in visited:
                continue
            if any(_can_follow(prev, receipts[link]) for link in lineages[rid]):
                visited.add(rid)
                queue.append((rid, _dedup_preserve(path + lineages[rid])))
    return None


@dataclass(frozen=True)
class _Coverage:
    covered: bool
    rule: int | None
    how: str | None
    receipts: list[str]
    reason: str
    hit_depth_limit: bool = False

    def to_public(self) -> dict:
        return {
            "covered": self.covered,
            "how": self.how,
            "receipts": list(self.receipts),
            "reason": self.reason,
        }


def _not_covered(reason: str, *, hit_depth_limit: bool = False) -> _Coverage:
    return _Coverage(
        covered=False,
        rule=None,
        how=None,
        receipts=[],
        reason=reason,
        hit_depth_limit=hit_depth_limit,
    )


def _integration_reviews(receipts: dict[str, _Receipt], merged_tree: str, commit_tree: str) -> list[str]:
    """The READY integration reviews, not withdrawn, of a merge whose tree is `commit_tree`,
    each shown git's merge of its parents (`merged_tree`) against it (§4, rule 3)."""
    return [
        rid
        for rid, r in receipts.items()
        if r.kind == "integration"
        and not r.withdrawn
        and r.verdict == "READY"
        and r.base == merged_tree
        and r.tree == commit_tree
    ]


def _covers_at(
    sandbox: _Sandbox,
    receipts: dict[str, _Receipt],
    commit: str,
    base: str,
    depth: int,
    memo: dict[tuple[str, str], _Coverage],
    in_progress: set[tuple[str, str]],
    chain_cache: dict[tuple[str, str], list[str] | None],
) -> _Coverage:
    """Evaluate landing-v2.md §4 rules 1-3 for (commit, base)."""
    key = (commit, base)
    if key in memo:
        return memo[key]
    if key in in_progress:
        return _not_covered("cycle in coverage recursion")

    commit_tree = sandbox.tree_of(commit)
    if commit_tree is None:
        return _not_covered(f"commit {commit} not found in object store")
    base_tree = sandbox.tree_of(base)
    if base_tree is None:
        return _not_covered(f"base commit {base} not found in object store")

    ok_anc, is_anc = sandbox.is_ancestor(base, commit)
    if not ok_anc:
        msg = "failed to check ancestry of base and commit"
        if sandbox.has_shallow_file():
            msg = f"shallow clone ({msg})"
        return _not_covered(msg)
    if not is_anc:
        return _not_covered(f"base {base} is not an ancestor of {commit}")

    def find_chain(start_t: str, target_t: str) -> list[str] | None:
        ckey = (start_t, target_t)
        if ckey not in chain_cache:
            chain_cache[ckey] = _find_read_chain(receipts, start_t, target_t)
        return chain_cache[ckey]

    in_progress.add(key)
    try:
        # Rule 1a: X = B itself (includes empty chain when commit_tree == base_tree).
        direct_chain = find_chain(base_tree, commit_tree)
        if direct_chain is not None:
            cov = _Coverage(
                covered=True,
                rule=1,
                how="reviewed",
                receipts=list(direct_chain),
                reason=(
                    "tree equals base (empty read chain)"
                    if not direct_chain
                    else f"read chain from base: {', '.join(direct_chain)}"
                ),
            )
            memo[key] = cov
            return cov

        # Rule 1b: X is a strict ancestor of commit that is covered, with base(X) == base(commit).
        ok_log, ancestors = sandbox.ancestors_between(base, commit)
        if not ok_log:
            msg = "failed to walk commits between base and head"
            if sandbox.has_shallow_file():
                msg = f"shallow clone ({msg})"
            return _not_covered(msg)

        empty_fallback: _Coverage | None = None
        any_depth_limit = False
        for anc_commit, anc_tree in ancestors:
            if anc_commit == commit:
                continue
            chain = find_chain(anc_tree, commit_tree)
            if chain is None:
                continue
            anc_mb = sandbox.unique_merge_base(anc_commit, base)
            if anc_mb is None:
                continue
            if sandbox.tree_of(anc_mb) != base_tree:
                continue
            cov_anc = _covers_at(
                sandbox, receipts, anc_commit, anc_mb, depth, memo, in_progress, chain_cache
            )
            if cov_anc.hit_depth_limit:
                any_depth_limit = True
            if cov_anc.covered:
                if chain:
                    cov = _Coverage(
                        covered=True,
                        rule=1,
                        how="reviewed",
                        receipts=_dedup_preserve(cov_anc.receipts + chain),
                        reason=f"read chain from covered ancestor {anc_commit[:12]}: {', '.join(chain)}",
                    )
                    memo[key] = cov
                    return cov
                if empty_fallback is None:
                    empty_fallback = _Coverage(
                        covered=True,
                        rule=1,
                        how=cov_anc.how,
                        receipts=list(cov_anc.receipts),
                        reason=f"same tree and base as covered ancestor {anc_commit[:12]}",
                    )

        if empty_fallback is not None:
            memo[key] = empty_fallback
            return empty_fallback

        # Rules 2 and 3: commit is a merge of exactly two parents, second on main, first covered.
        parents = sandbox.parents_of(commit)
        if parents is not None and len(parents) == 2:
            if depth <= 0:
                return _not_covered(
                    f"merge recursion exceeded MERGE_DEPTH ({MERGE_DEPTH})",
                    hit_depth_limit=True,
                )
            p1, p2 = parents
            ok_p2, p2_on_main = sandbox.is_ancestor(p2, base)
            if not ok_p2:
                res = _not_covered(
                    "failed to check whether second parent is on main",
                    hit_depth_limit=any_depth_limit,
                )
                if not any_depth_limit:
                    memo[key] = res
                return res
            if p2_on_main:
                p1_mb = sandbox.unique_merge_base(p1, base)
                if p1_mb is not None:
                    cov_p1 = _covers_at(
                        sandbox,
                        receipts,
                        p1,
                        p1_mb,
                        depth - 1,
                        memo,
                        in_progress,
                        chain_cache,
                    )
                    if cov_p1.hit_depth_limit:
                        any_depth_limit = True
                    if cov_p1.covered:
                        ok_m, clean, merged_tree = sandbox.merge_two_parents(p1, p2)
                        if ok_m and clean and merged_tree == commit_tree:
                            cov = _Coverage(
                                covered=True,
                                rule=2,
                                how="clean merge of main",
                                receipts=list(cov_p1.receipts),
                                reason=f"clean merge of main {p2[:12]} into covered {p1[:12]}",
                            )
                            memo[key] = cov
                            return cov
                        if ok_m and merged_tree is not None:
                            for rid in _integration_reviews(receipts, merged_tree, commit_tree):
                                cov = _Coverage(
                                    covered=True,
                                    rule=3,
                                    how="reviewed integration",
                                    receipts=_dedup_preserve(cov_p1.receipts + [rid]),
                                    reason=f"integration receipt {rid} covers resolution of {p1[:12]} + {p2[:12]}",
                                )
                                memo[key] = cov
                                return cov
                            res = _not_covered(
                                f"rule 3: merge {commit[:12]} differs from git's clean merge of "
                                f"{p1[:12]} and {p2[:12]} and has no READY integration receipt",
                                hit_depth_limit=any_depth_limit,
                            )
                            if not any_depth_limit:
                                memo[key] = res
                            return res
                        res = _not_covered(
                            "git merge-tree failed (missing object or unrelated histories)",
                            hit_depth_limit=any_depth_limit,
                        )
                        if not any_depth_limit:
                            memo[key] = res
                        return res

        # Helpful diagnostic when a receipt ended on commit_tree from a different base tree.
        for rid, r in receipts.items():
            if (
                not r.withdrawn
                and r.verdict == "READY"
                and r.kind in ("full", "delta")
                and r.tree == commit_tree
                and r.base != base_tree
            ):
                res = _not_covered(
                    f"rule 1: receipt {rid} covers tree {commit_tree[:12]} from base "
                    f"{(r.base or '-')[:12]}, not base {base[:12]} (tree {base_tree[:12]})",
                    hit_depth_limit=any_depth_limit,
                )
                if not any_depth_limit:
                    memo[key] = res
                return res

        res = _not_covered(
            "rule 1: no read chain, clean merge of main, or reviewed integration covers commit",
            hit_depth_limit=any_depth_limit,
        )
        if not any_depth_limit:
            memo[key] = res
        return res
    finally:
        in_progress.discard(key)


def _evaluate_covers(
    sandbox: _Sandbox, receipts: dict[str, _Receipt], commit: str, base: str
) -> _Coverage:
    return _covers_at(sandbox, receipts, commit, base, MERGE_DEPTH, {}, set(), {})


def _covered_if_ready(
    sandbox: _Sandbox, receipts: dict[str, _Receipt], request: dict, commit: str, base: str
) -> _Coverage:
    """The rule asked about a review not yet read (§4): is `commit` covered at `base` if the
    review `request` describes, in review-start's shape, ended READY? review-start asks it of
    its own review, and a refusal of each review it could name."""
    # Named so, not by an id: no receipt of it exists, and the reason may name it.
    this_review = _receipt_of("(this review)", request, {"tree": request.get("tree"), "verdict": "READY"})
    if this_review is None:
        return _not_covered("this review's request is not one the rule reads")
    return _evaluate_covers(sandbox, {**receipts, this_review.id: this_review}, commit, base)


def _cure_candidates(
    sandbox: _Sandbox, receipts: dict[str, _Receipt], head: str, base: str, flag: str
):
    """The reviews a refusal of `head` at `base` could name, cheapest first (§4, "A refusal
    names the cure"), each as (review-start's request, its command, why it is that one).
    A generator: a later candidate is computed only when the rule refused every earlier one."""
    tree = sandbox.tree_of(head)
    base_tree = sandbox.tree_of(base)
    ok, line = sandbox.ancestors_between(base, head)
    line = line if ok else []

    # A delta continuing the newest NEEDS_FIX on head's line, when no review continues it. A
    # NEEDS_FIX that a review continues as the read chain reads it (a delta from its tree, or
    # a re-read of it) is answered, whatever that review ended: the course goes on from there.
    on_line = {anc_tree for _anc, anc_tree in line}
    answered: set[str] = set()
    for r in receipts.values():
        if r.withdrawn:
            continue
        link = receipts.get(r.predecessor or "")
        if link is not None and _can_follow(link, r):
            answered.add(link.id)
        answered.update(_reread_lineage(receipts, r)[:-1])
    newest_needs_fix = max(
        (
            r
            for r in receipts.values()
            if r.verdict == "NEEDS_FIX" and r.kind in ("full", "delta") and not r.withdrawn and r.tree in on_line
        ),
        key=lambda r: (r.ended, r.id),
        default=None,
    )
    if newest_needs_fix is not None and newest_needs_fix.id not in answered:
        link = newest_needs_fix
        # review-start makes it a re-read when nothing changed since the link.
        start = link.base if link.tree == tree else link.tree
        yield (
            {"kind": "delta", "tree": tree, "base": start, "predecessor": link.id},
            f"review-start --delta {link.id}{flag}",
            f"it continues review {link.id}, which ended NEEDS_FIX",
        )

    # The integration review of a merge that is not git's own clean merge of its parents.
    parents = sandbox.parents_of(head)
    if parents is not None and len(parents) == 2:
        ok_m, clean, merged = sandbox.merge_two_parents(*parents)
        if ok_m and merged is not None and not (clean and merged == tree):
            yield (
                {"kind": "integration", "tree": tree, "base": merged, "merge": head, "parents": list(parents)},
                f"review-start --integration{flag}",
                "git's own merge of its parents differs from it",
            )

    # A delta from the nearest commit under head that rule 1b could start from.
    memo: dict[tuple[str, str], _Coverage] = {}
    in_progress: set[tuple[str, str]] = set()
    chain_cache: dict[tuple[str, str], list[str] | None] = {}
    for anc_commit, anc_tree in reversed(line):
        if anc_commit == head:
            continue
        anc_mb = sandbox.unique_merge_base(anc_commit, base)
        if anc_mb is None or sandbox.tree_of(anc_mb) != base_tree:
            continue
        cov = _covers_at(sandbox, receipts, anc_commit, anc_mb, MERGE_DEPTH, memo, in_progress, chain_cache)
        if cov.covered:
            yield (
                {"kind": "delta", "tree": tree, "base": anc_tree},
                f"review-start --delta --from {anc_commit}{flag}",
                "the nearest covered commit under it",
            )
            break

    yield ({"kind": "full", "tree": tree, "base": base_tree}, f"review-start --full{flag}", None)


def _cure(
    sandbox: _Sandbox,
    receipts: dict[str, _Receipt],
    head: str,
    base: str,
    *,
    full_base: str | None,
    tracking_ref: str | None,
    tracked_branch: str | None,
    default_branch: str | None,
    named_commit: str | None,
) -> str:
    """What a refusal of `head` at `base` says to do (§4, "A refusal names the cure"): the
    first of `_cure_candidates` the rule accepts, or why it accepts none.

    The command carries `--commit <named_commit>`: `publish` names H always, since without
    it review-start reads the working tree, which a changed or untracked file makes another
    tree than H's; review-start names its own `--commit` again, and none when it was asked
    about the working tree, which has no commit to name. `git fetch origin` comes first when
    the merge base review-start asks at here (`full_base`) is not `base`; `git remote set-head
    origin --auto` joins it when the clone tracks no main, or tracks another branch than
    GitHub's default (`default_branch`, None where the caller did not read it), which a
    fetch does not move.
    """
    flag = f" --commit {named_commit}" if named_commit else ""
    steps, why = "", None
    set_head = "`git fetch origin`, `git remote set-head origin --auto`, then "
    if tracking_ref is None:
        steps = set_head
        why = f"this clone tracks no main (`origin/HEAD` or `origin/main`), the server's base is {base[:12]}"
    elif default_branch is not None and tracked_branch != default_branch:
        steps = set_head
        names = f"names branch {tracked_branch}" if tracked_branch else "names no branch"
        why = f"this clone's {tracking_ref.removeprefix('refs/remotes/')} {names}, GitHub's default branch is {default_branch}"
    elif full_base != base:
        steps = "`git fetch origin`, then "
        if full_base is None:
            why = (
                f"this clone's {tracking_ref.removeprefix('refs/remotes/')} shares more than one merge "
                f"base with it, the server's is {base[:12]}"
            )
        else:
            why = (
                f"this clone's {tracking_ref.removeprefix('refs/remotes/')} gives base {full_base[:12]}, "
                f"the server's is {base[:12]}"
            )
    cov = _not_covered("no review was asked about")
    for request, command, note in _cure_candidates(sandbox, receipts, head, base, flag):
        cov = _covered_if_ready(sandbox, receipts, request, head, base)
        if cov.covered:
            notes = "; ".join(n for n in (note, why) if n)
            return f"the review that would be accepted: {steps}`{command}`" + (f" ({notes})" if notes else "")
    # The last candidate is the full review: its reason is why no review is named.
    return f"no review would be accepted here ({cov.reason})"


def refusal_before_review(
    clone: str, sandbox: _Sandbox, machine: str | None, request: dict, head: str
) -> str | None:
    """review-start's question (§4): would a commit of the request's tree on `head` be covered
    if this review ended READY? None when it would; else the refusal, naming the cure.

    The receipts are this clone's plus this one; the base is taken as `--full` takes it.
    """
    if machine is None:
        return "missing machine identifier (/etc/machine-id or IOPlatformUUID); `publish` reads no receipts"
    tracking_ref, tip, _ = GitPort.tracking_tip(clone)
    if tip is None:
        return (
            "this clone tracks no main (`origin/HEAD` or `origin/main`), so the rule cannot be asked "
            "about this review at the base `publish` takes: `git fetch origin`, "
            "`git remote set-head origin --auto`, then the same `review-start` again"
        )
    tree = request.get("tree")
    commit = head if sandbox.tree_of(head) == tree else sandbox.make_commit(str(tree), [head])
    if commit is None:
        return f"cannot write the commit of tree {str(tree)[:12]} on {head[:12]} in the rule's repository"
    ok, bases = sandbox.merge_bases(commit, tip)
    if not ok or not bases:
        msg = f"cannot compute the merge base of {head[:12]} and {tracking_ref}"
        return f"shallow clone ({msg})" if sandbox.has_shallow_file() else msg
    if len(bases) > 1:
        return (
            f"{head[:12]} and {tracking_ref} have {len(bases)} merge bases, and `publish` refuses a "
            "commit with more than one; merge the tracked main in first"
        )
    receipts = _load_receipts(sandbox.common_dir, machine=machine)
    cov = _covered_if_ready(sandbox, receipts, request, commit, bases[0])
    if cov.covered:
        return None
    cure = _cure(
        sandbox,
        receipts,
        commit,
        bases[0],
        full_base=bases[0],
        tracking_ref=tracking_ref,
        tracked_branch=None,
        default_branch=None,
        named_commit=request.get("commitSnapshot"),
    )
    return (
        f"a commit of this tree on {head[:12]} would not be covered if this review ended READY "
        f"({cov.reason}); {cure}"
    )


def _nearest_receipt_diff(
    sandbox: _Sandbox, receipts: dict[str, _Receipt], commit_tree: str | None
) -> tuple[str | None, list[str]]:
    """For refusal diagnostics (§5 step 3): paths differing from the newest READY receipt."""
    if not commit_tree or not receipts:
        return None, []
    ready = [r for r in receipts.values() if r.verdict == "READY" and not r.withdrawn]
    if not ready:
        return None, []
    ready.sort(key=lambda r: (r.ended, r.id), reverse=True)
    best_id: str | None = None
    best_paths: list[str] | None = None
    for r in ready[:20]:
        paths = sandbox.diff_paths(r.tree, commit_tree)
        if best_paths is None or len(paths) < len(best_paths):
            best_id = r.id
            best_paths = paths
            if not paths:
                break
    return best_id, best_paths or []


def covers(
    clone: str,
    commit: str,
    base: str,
    *,
    machine: str | None = None,
) -> dict:
    """Judge whether `commit` is covered against merge base `base` using receipts in `clone`."""
    common_dir = GitPort.common_git_dir(clone)
    if common_dir is None:
        return _not_covered("clone is not a git repository").to_public()

    resolved_machine = _resolve_machine(machine)
    if resolved_machine is None:
        return _not_covered(
            "missing machine identifier (/etc/machine-id or IOPlatformUUID); no receipts read"
        ).to_public()

    with _Sandbox(common_dir) as sandbox:
        skipped_origins: list[str] = []
        receipts = _load_receipts(
            common_dir, machine=resolved_machine, skipped_origins=skipped_origins
        )
        cov = _evaluate_covers(sandbox, receipts, commit, base)
        out = cov.to_public()
        if not cov.covered and skipped_origins:
            out["reason"] = (
                f"{out['reason']} (ignored receipts from other places: {', '.join(skipped_origins)})"
            )
        return out


# --- publish (§5) -----------------------------------------------------------------


def _newest_verdict_status(statuses: list[dict]) -> dict | None:
    for entry in statuses:
        if entry.get("context") == CONTEXT:
            return entry
    return None


def _has_verdict_failure(statuses: list[dict]) -> bool:
    return any(
        entry.get("context") == CONTEXT and entry.get("state") == "failure"
        for entry in statuses
    )


def _newest_verdict_failure(statuses: list[dict]) -> dict | None:
    for entry in statuses:
        if entry.get("context") == CONTEXT and entry.get("state") == "failure":
            return entry
    return None


def _prior_publish_description(statuses: list[dict]) -> str | None:
    for entry in statuses:
        if entry.get("context") == CONTEXT and entry.get("state") == "success":
            desc = entry.get("description")
            if isinstance(desc, str) and desc:
                return desc
    return None


def _reviewer_kind(reviewer: str) -> str:
    """Form with provider and model, without the trailing clientRequestId/session id (§5 step 5)."""
    if reviewer == "native":
        return "native"
    parts = reviewer.split(":")
    if len(parts) >= 3 and parts[0] in ("attested", "reader"):
        return ":".join(parts[:-1])
    return reviewer or "unknown"


def _format_publish_description(
    how: str | None,
    receipt_ids: list[str],
    receipts: dict[str, _Receipt],
    place_host: str,
    git_dir: str,
) -> str:
    label = how or "reviewed"
    marker = f" @ {place_host}:"
    if not receipt_ids:
        head_prefix: str | None = None
        reader: str | None = None
        prefix = f"{label} (no changes from base)"
    else:
        root_id = receipt_ids[0]
        last_receipt = receipts.get(receipt_ids[-1]) or receipts.get(root_id)
        reader = _reviewer_kind(last_receipt.reviewer if last_receipt else "")
        head_prefix = f"{label}; review {root_id}; "
        prefix = f"{head_prefix}{reader}"

    full = f"{prefix}{marker}{git_dir}"
    if len(full) <= DESCRIPTION_LIMIT:
        return full

    avail = DESCRIPTION_LIMIT - len(prefix) - len(marker)
    if len(git_dir) > MIN_PATH_TAIL + 3 and avail >= MIN_PATH_TAIL + 3:
        return f"{prefix}{marker}...{git_dir[-(avail - 3):]}"

    min_path = f"...{git_dir[-MIN_PATH_TAIL:]}" if len(git_dir) > MIN_PATH_TAIL + 3 else git_dir

    if head_prefix is not None and reader is not None:
        tail_part = f"{marker}{min_path}"
        reader_avail = DESCRIPTION_LIMIT - len(head_prefix) - len(tail_part)
        if reader_avail >= 3:
            cut_reader = f"{reader[:reader_avail - 3]}..."
            return f"{head_prefix}{cut_reader}{tail_part}"
        return f"{head_prefix}...{tail_part}"[:DESCRIPTION_LIMIT]

    return f"{prefix}{marker}{min_path}"[:DESCRIPTION_LIMIT]


@dataclass(frozen=True)
class _BaseResolution:
    """Result of step 2 base resolution against the server and local sandbox."""

    status: str  # "ok" | "not_found" | "refused" | "unread"
    base: str | None = None
    reason: str = ""


@dataclass(frozen=True)
class _Governance:
    """Step 4's read of the default branch's rules (landing-v2.md §3, "Governed")."""

    governed: bool
    queue: bool
    required: bool  # the ruleset requires `verify/verdict`
    bypass: str | None  # "read" | "unread"; None when no ruleset was read
    read: str  # what was read, in words, for the report


def _read_governance(server, branch: str) -> _Governance:
    """Whether R is governed: D's active rules include `merge_queue`, and no ruleset that
    holds it lets an actor bypass it other than through a pull request, which would let
    that actor push directly. The port's `Unread` passes through to the caller."""
    rules = [r for r in server.rules(branch) if isinstance(r, dict)]
    required = any(
        r.get("type") == "required_status_checks"
        and any(
            isinstance(check, dict) and check.get("context") == CONTEXT
            for check in ((r.get("parameters") or {}).get("required_status_checks") or [])
        )
        for r in rules
    )
    queue_ids = [r.get("ruleset_id") for r in rules if r.get("type") == "merge_queue"]
    if not queue_ids:
        return _Governance(False, False, required, None, f"no merge_queue rule on {branch}")
    if any(not isinstance(rid, int) or isinstance(rid, bool) for rid in queue_ids):
        raise Unread(f"a merge_queue rule on {branch} names no ruleset")
    queue_rulesets = _dedup_preserve(queue_ids)
    direct: list[str] = []
    unread: list[str] = []
    for rid in queue_rulesets:
        answer = server.ruleset(rid)
        if not isinstance(answer, dict) or "bypass_actors" not in answer:
            unread.append(str(rid))
            continue
        for actor in answer["bypass_actors"] or []:
            mode = actor.get("bypass_mode") if isinstance(actor, dict) else None
            if mode != "pull_request":
                direct.append(
                    f"ruleset {rid} lets {actor.get('actor_type')} {actor.get('actor_id')} bypass {mode}"
                )
    bypass = "unread" if unread else "read"
    rulesets = ", ".join(str(rid) for rid in queue_rulesets)
    if direct:
        return _Governance(False, True, required, bypass, "; ".join(direct))
    if unread:
        return _Governance(
            True, True, required, bypass,
            f"merge_queue in ruleset {rulesets}; who may bypass ruleset {', '.join(unread)} "
            "was not returned to this token",
        )
    return _Governance(True, True, required, bypass, f"merge_queue in ruleset {rulesets}, bypassed only through a pull request")


@dataclass(frozen=True)
class _PublishResult:
    """Typed outcome of `_publish_core` (steps 1-6) for both INTERFACE.md and CLI."""

    outcome: str  # "published" | "ungoverned" | "refused" | "withdrawn" | "unconfirmed" | "unread"
    posted: bool = False
    how: str | None = None
    receipts: tuple[str, ...] = ()
    reason: str = ""
    head: str | None = None
    branch: str | None = None
    open_head_prs: tuple[dict, ...] = ()
    nearest_receipt_id: str | None = None
    nearest_diff_paths: tuple[str, ...] = ()
    not_on_server: bool = False
    base: str | None = None  # the base the confirmed `success` names (published)
    governance: _Governance | None = None  # step 4's read, once made

    def to_answer(self) -> dict:
        return {
            "outcome": self.outcome,
            "posted": self.posted,
            "base": self.base,
            "bypass": self.governance.bypass if self.governance is not None else None,
            "how": self.how,
            "receipts": list(self.receipts),
            "reason": self.reason,
        }


def _resolve_base_with_server(
    sandbox: _Sandbox, branch: str, commit: str, server
) -> _BaseResolution:
    """Step 2 base resolution."""
    try:
        cmp = server.compare(branch, commit)
    except Exception as exc:
        if _is_error(exc, "NotFound"):
            return _BaseResolution(status="not_found", reason=f"commit {commit} not found on server")
        if _is_error(exc, "Unread"):
            return _BaseResolution(status="unread", reason=f"compare failed: {exc}")
        raise

    base = cmp.get("merge_base") if isinstance(cmp, dict) else None
    ahead_by = cmp.get("ahead_by") if isinstance(cmp, dict) else None
    if not _is_full_oid(base) or not isinstance(ahead_by, int) or ahead_by < 0:
        return _BaseResolution(
            status="refused", reason="server compare returned invalid merge_base or ahead_by"
        )

    ok_anc, is_anc = sandbox.is_ancestor(base, commit)
    if not ok_anc:
        msg = f"cannot verify ancestry of {base[:12]} and {commit[:12]} in object store"
        if sandbox.has_shallow_file():
            msg = f"shallow clone ({msg})"
        return _BaseResolution(status="refused", reason=msg)
    if not is_anc:
        return _BaseResolution(
            status="refused",
            reason=f"server merge base {base[:12]} is not an ancestor of {commit[:12]}",
        )

    ok_cnt, local_count, err = sandbox.count_between(base, commit)
    if not ok_cnt or local_count is None:
        return _BaseResolution(
            status="refused", reason=f"failed to count {base[:12]}..{commit[:12]}: {err}"
        )
    # This clone's count is exact (whole walks): against an exact server count it differs only
    # when the server's B is one of several merge bases, at none of which H lands as reviewed
    # (whether GitHub's count is exact is landing-v2.md §14's; if not, a wrong reason, no success).
    if local_count != ahead_by:
        return _BaseResolution(
            status="refused",
            reason=(
                f"{commit[:12]} has several merge bases with {branch} (the server counts {ahead_by} "
                f"commits on it that {branch} lacks, this clone {local_count} from the base "
                f"{base[:12]} the server names), so no gate can land it at one base: merge "
                f"{branch} into it again"
            ),
        )
    return _BaseResolution(status="ok", base=base)


def _withdrawal_description(reason: str) -> str:
    """The description of a `failure` that withdraws a verdict, as `withdraw` words it (§8)."""
    return f"withdrawn: {reason}"[:DESCRIPTION_LIMIT]


def _overwritten_failure_description(statuses: list[dict]) -> str:
    """The newest `failure`'s own description, to put that withdrawal back (§5 steps 4 and 6)."""
    prior_fail = _newest_verdict_failure(statuses)
    prior_desc = prior_fail.get("description") if prior_fail is not None else ""
    return (
        prior_desc[:DESCRIPTION_LIMIT]
        if isinstance(prior_desc, str) and prior_desc
        else "withdrawn (restored after publish race)"
    )


def _mark_description(common_dir: Path, receipt_ids) -> str | None:
    """The withdrawal description for the first of these receipts marked in this clone, or None."""
    reviews = common_dir / "verify-reviews"
    for rid in receipt_ids:
        mark_path = reviews / f"{rid}.withdrawn.json"
        if mark_path.exists():
            reason = (_read_json(mark_path) or {}).get("reason")
            if not isinstance(reason, str) or not reason:
                reason = f"review {rid} was withdrawn in this clone"
            return _withdrawal_description(reason)
    return None


def _coverage_without_marks(
    sandbox: _Sandbox, common_dir: Path, machine: str, commit: str, base: str
) -> _Coverage:
    """`covers` with this clone's marks left out: what a withdrawn commit's coverage rested on."""
    unmarked = _as_if_unmarked(_load_receipts(common_dir, machine=machine))
    return _evaluate_covers(sandbox, unmarked, commit, base)


def _restore_overwritten_withdrawal(
    head: str,
    description: str,
    server,
    *,
    how: str | None,
    receipts: tuple[str, ...],
    branch: str,
    open_head_prs: tuple[dict, ...],
    posted_before: bool,
) -> _PublishResult:
    """Put a withdrawal back over a `success` (landing-v2.md §5 steps 3, 4 and 6).

    A `failure` that a newer `success` overwrote (step 4, step 6), or a review this commit's
    coverage needs that was marked in this clone (step 3, step 6): posts `failure` with the
    withdrawal's own description and reads back once more. `posted_before`: this call's
    own `success` was recorded already (step 6), so `posted` holds whatever happens here.
    """
    restore_desc = description[:DESCRIPTION_LIMIT]
    try:
        server.post_status(head, "failure", restore_desc)
    except Exception as exc:
        if _is_error(exc, "Refused") or _is_error(exc, "NotFound"):
            # Nothing was written: the `success` is still the newest.
            return _PublishResult(
                outcome="unconfirmed",
                posted=posted_before,
                how=how,
                receipts=receipts,
                head=head,
                branch=branch,
                open_head_prs=open_head_prs,
                reason=f"a withdrawal stands, but its failure was not recorded: {exc}",
            )
        if _is_error(exc, "Unread"):
            return _PublishResult(
                outcome="unconfirmed",
                posted=True,
                how=how,
                receipts=receipts,
                head=head,
                branch=branch,
                open_head_prs=open_head_prs,
                reason=f"overwritten withdrawal found, but restoring failure failed: {exc}",
            )
        raise
    try:
        restored = server.statuses(head)
    except Exception as exc:
        if _is_error(exc, "Unread"):
            return _PublishResult(
                outcome="unconfirmed",
                posted=True,
                how=how,
                receipts=receipts,
                head=head,
                branch=branch,
                open_head_prs=open_head_prs,
                reason=f"restored overwritten withdrawal, but readback failed: {exc}",
            )
        raise
    newest_restored = _newest_verdict_status(restored)
    if newest_restored is not None and newest_restored.get("state") == "failure":
        return _PublishResult(
            outcome="withdrawn",
            posted=True,
            how=how,
            receipts=receipts,
            head=head,
            branch=branch,
            open_head_prs=open_head_prs,
            reason="overwritten withdrawal restored and confirmed",
        )
    return _PublishResult(
        outcome="unconfirmed",
        posted=True,
        how=how,
        receipts=receipts,
        head=head,
        branch=branch,
        open_head_prs=open_head_prs,
        reason="overwritten withdrawal found, but readback after restoring failure did not show failure",
    )


def _withdrawn_here(
    head: str,
    server,
    description: str,
    *,
    how: str | None,
    receipts: tuple[str, ...],
    branch: str,
) -> _PublishResult:
    """§5 step 3: H's coverage needs a review withdrawn in this clone. A `success` that is the
    newest gets a `failure` over it; nothing else is posted."""
    try:
        statuses = server.statuses(head)
    except Exception as exc:
        if _is_error(exc, "Unread"):
            return _PublishResult(
                outcome="unread",
                how=how,
                receipts=receipts,
                head=head,
                branch=branch,
                reason=f"a review this commit needs was withdrawn here; statuses failed: {exc}",
            )
        raise
    newest = _newest_verdict_status(statuses)
    if newest is not None and newest.get("state") == "success":
        return _restore_overwritten_withdrawal(
            head,
            description,
            server,
            how=how,
            receipts=receipts,
            branch=branch,
            open_head_prs=(),
            posted_before=False,
        )
    return _PublishResult(
        outcome="withdrawn",
        posted=False,
        how=how,
        receipts=receipts,
        head=head,
        branch=branch,
        reason=f"a review this commit needs was withdrawn in this clone ({description})",
    )


def _withdrawn_since_judged(
    common_dir: Path, machine: str, head: str, base: str, cov: _Coverage
) -> str | None:
    """§5 step 6: the marks read again once a `success` stands. When a review the judgement
    used is marked now and H is no longer covered with the marks, the withdrawal's
    description; else None (`withdraw` keeps a head another review still covers)."""
    description = _mark_description(common_dir, cov.receipts)
    if description is None:
        return None
    with _Sandbox(common_dir) as sandbox:
        now = _evaluate_covers(sandbox, _load_receipts(common_dir, machine=machine), head, base)
    return None if now.covered else description


def _publish_core(
    clone: str,
    commit: str,
    server,
    *,
    machine: str | None = None,
) -> _PublishResult:
    """Run landing-v2.md §5 steps 1-6."""
    common_dir = GitPort.common_git_dir(clone)
    if common_dir is None:
        return _PublishResult(outcome="unread", reason="clone is not a git repository")

    resolved_machine = _resolve_machine(machine)
    if resolved_machine is None:
        return _PublishResult(
            outcome="refused",
            reason="missing machine identifier (/etc/machine-id or IOPlatformUUID); no receipts read",
        )

    head = GitPort.resolve_commit(clone, commit) if commit else GitPort.resolve_head(clone)
    if not head or not _is_full_oid(head):
        return _PublishResult(outcome="refused", reason=f"invalid commit id: {commit!r}")

    # Step 1: the default branch, and the repository's name as GitHub gives it (the `<R>` of
    # every `target_url`), from one answer.
    try:
        branch = server.default_branch()
        full_name = server.full_name()
    except Exception as exc:
        if _is_error(exc, "Unread"):
            return _PublishResult(
                outcome="unread", head=head, reason=f"reading the repository failed: {exc}"
            )
        raise

    with _Sandbox(common_dir) as sandbox:
        # Step 2: compare + local base verification.
        base_res = _resolve_base_with_server(sandbox, branch, head, server)
        if base_res.status != "ok" or base_res.base is None:
            outcome = "refused" if base_res.status == "not_found" else base_res.status
            return _PublishResult(
                outcome=outcome,
                head=head,
                branch=branch,
                reason=base_res.reason,
                not_on_server=(base_res.status == "not_found"),
            )

        # Step 3: covers(R, H).
        skipped_origins: list[str] = []
        receipts = _load_receipts(
            common_dir, machine=resolved_machine, skipped_origins=skipped_origins
        )
        cov = _evaluate_covers(sandbox, receipts, head, base_res.base)
        if not cov.covered:
            # Covered with this clone's marks left out: a review it needs was withdrawn here.
            cov_unmarked = _coverage_without_marks(
                sandbox, common_dir, resolved_machine, head, base_res.base
            )
            if cov_unmarked.covered:
                return _withdrawn_here(
                    head,
                    server,
                    _mark_description(common_dir, cov_unmarked.receipts)
                    or _withdrawal_description("a review this commit needs was withdrawn in this clone"),
                    how=cov_unmarked.how,
                    receipts=tuple(cov_unmarked.receipts),
                    branch=branch,
                )
            msg = cov.reason
            if skipped_origins:
                msg = f"{msg} (ignored receipts from other places: {', '.join(skipped_origins)})"
            # No review makes a commit publishable that is no branch's head (a fork's head
            # among them, step 4): asked before a cure is named, on the refusal path only.
            try:
                is_branch_head = bool(server.branch_heads(head))
            except Exception as exc:
                if _is_error(exc, "NotFound"):
                    is_branch_head = False
                elif _is_error(exc, "Unread"):
                    return _PublishResult(
                        outcome="unread",
                        head=head,
                        branch=branch,
                        reason=f"{msg}; whether it is the head of a branch of R could not be read: {exc}",
                    )
                else:
                    raise
            if is_branch_head:
                tracking_ref, tip, tracked_branch = GitPort.tracking_tip(clone)
                full_base = sandbox.unique_merge_base(head, tip) if tip else None
                cure = _cure(
                    sandbox,
                    receipts,
                    head,
                    base_res.base,
                    full_base=full_base,
                    tracking_ref=tracking_ref,
                    tracked_branch=tracked_branch,
                    default_branch=branch,
                    named_commit=head,
                )
            else:
                cure = (
                    "no review would be accepted here (not the head of a branch of R: push the "
                    "branch to R, then `publish` again)"
                )
            msg = f"{msg}; {cure}"
            nearest_id, nearest_paths = _nearest_receipt_diff(sandbox, receipts, sandbox.tree_of(head))
            return _PublishResult(
                outcome="refused",
                head=head,
                branch=branch,
                reason=msg,
                nearest_receipt_id=nearest_id,
                nearest_diff_paths=tuple(nearest_paths),
            )

    cov_receipts = tuple(cov.receipts)

    # Step 4: branches-where-head(H), pulls(H) for merge line, statuses(H).
    try:
        branch_names = server.branch_heads(head)
    except Exception as exc:
        if _is_error(exc, "NotFound"):
            branch_names = []
        elif _is_error(exc, "Unread"):
            return _PublishResult(
                outcome="unread",
                how=cov.how,
                receipts=cov_receipts,
                head=head,
                branch=branch,
                reason=f"branch_heads failed: {exc}",
            )
        else:
            raise

    if not branch_names:
        return _PublishResult(
            outcome="refused",
            how=cov.how,
            receipts=cov_receipts,
            head=head,
            branch=branch,
            reason="not the head of a branch of R: push the branch to R, then `publish` again",
        )

    try:
        prs = server.pulls(head)
    except Exception as exc:
        if _is_error(exc, "Unread"):
            return _PublishResult(
                outcome="unread",
                how=cov.how,
                receipts=cov_receipts,
                head=head,
                branch=branch,
                reason=f"pulls failed: {exc}",
            )
        raise

    open_head_prs = tuple(
        pr
        for pr in prs
        if pr.get("state") == "open" and pr.get("head") == head and pr.get("head_in_repo")
    )

    try:
        statuses = server.statuses(head)
    except Exception as exc:
        if _is_error(exc, "Unread"):
            return _PublishResult(
                outcome="unread",
                how=cov.how,
                receipts=cov_receipts,
                head=head,
                branch=branch,
                open_head_prs=open_head_prs,
                reason=f"statuses failed: {exc}",
            )
        raise

    newest = _newest_verdict_status(statuses)
    if _has_verdict_failure(statuses):
        if newest is not None and newest.get("state") == "failure":
            return _PublishResult(
                outcome="withdrawn",
                posted=False,
                how=cov.how,
                receipts=cov_receipts,
                head=head,
                branch=branch,
                open_head_prs=open_head_prs,
                reason="verify/verdict has a failure (withdrawn); final for this commit",
            )
        return _restore_overwritten_withdrawal(
            head,
            _overwritten_failure_description(statuses),
            server,
            how=cov.how,
            receipts=cov_receipts,
            branch=branch,
            open_head_prs=open_head_prs,
            posted_before=False,
        )

    # Whether R is governed (§3): after any withdrawal is put back, before any `success`.
    try:
        governance = _read_governance(server, branch)
    except Exception as exc:
        if _is_error(exc, "Unread"):
            return _PublishResult(
                outcome="unread",
                how=cov.how,
                receipts=cov_receipts,
                head=head,
                branch=branch,
                open_head_prs=open_head_prs,
                reason=f"reading the default branch's rules failed: {exc}",
            )
        raise
    if not governance.governed:
        return _PublishResult(
            outcome="ungoverned",
            how=cov.how,
            receipts=cov_receipts,
            head=head,
            branch=branch,
            open_head_prs=open_head_prs,
            governance=governance,
            reason=governance.read,
        )

    try:
        me = server.identity()
    except Exception as exc:
        if _is_error(exc, "Unread"):
            return _PublishResult(
                outcome="unread",
                how=cov.how,
                receipts=cov_receipts,
                head=head,
                branch=branch,
                open_head_prs=open_head_prs,
                governance=governance,
                reason=f"identity failed: {exc}",
            )
        raise

    def names_base(status: dict | None) -> bool:
        """A `success` of this identity that names step 2's B: judged at this base."""
        return (
            status is not None
            and status.get("state") == "success"
            and status.get("creator") == me
            and verdict_base(status.get("target_url"), full_name, head) == base_res.base
        )

    # Every answer from here carries step 4's read of the rules.
    def result(outcome: str, *, posted: bool, reason: str, **extra) -> _PublishResult:
        return _PublishResult(
            outcome=outcome,
            posted=posted,
            how=cov.how,
            receipts=cov_receipts,
            head=head,
            branch=branch,
            open_head_prs=open_head_prs,
            governance=governance,
            reason=reason,
            **extra,
        )

    def put_back(description: str, *, posted_before: bool) -> _PublishResult:
        return replace(
            _restore_overwritten_withdrawal(
                head,
                description,
                server,
                how=cov.how,
                receipts=cov_receipts,
                branch=branch,
                open_head_prs=open_head_prs,
                posted_before=posted_before,
            ),
            governance=governance,
        )

    if names_base(newest):
        # Published at this base already: a retry costs no write.
        withdrawn_desc = _withdrawn_since_judged(
            common_dir, resolved_machine, head, base_res.base, cov
        )
        if withdrawn_desc is not None:
            return put_back(withdrawn_desc, posted_before=False)
        return result(
            "published",
            posted=False,
            base=base_res.base,
            reason="already published by current identity at this base",
        )

    # Step 5: POST the status, naming the base it was judged at.
    # Product prints the host's name; property suite passes an explicit machine label (INTERFACE.md §4).
    place_host = machine if machine is not None else (socket.gethostname() or resolved_machine)
    common_dir_real = os.path.realpath(str(common_dir))
    description = _format_publish_description(
        cov.how, cov.receipts, receipts, place_host, common_dir_real
    )
    try:
        server.post_status(
            head, "success", description, target_url=target_url(full_name, base_res.base, head)
        )
    except Exception as exc:
        if _is_error(exc, "NotFound"):
            return result(
                "refused",
                posted=False,
                reason=f"commit {head} not found on server",
                not_on_server=True,
            )
        if _is_error(exc, "Refused"):
            # GitHub answered and recorded nothing: not a POST that may be posted.
            return result("unread", posted=False, reason=f"nothing was written: {exc}")
        if _is_error(exc, "Unread"):
            return result(
                "unconfirmed", posted=True, reason=f"post_status failed; status may be posted: {exc}"
            )
        raise

    # Step 6: readback confirmation.
    try:
        after = server.statuses(head)
    except Exception as exc:
        if _is_error(exc, "Unread"):
            return result(
                "unconfirmed",
                posted=True,
                reason=f"readback statuses failed; status may be posted: {exc}",
            )
        raise

    newest_after = _newest_verdict_status(after)
    if newest_after is not None and newest_after.get("state") == "failure":
        return result("withdrawn", posted=True, reason="withdrawal arrived before readback")
    if _has_verdict_failure(after):
        return put_back(_overwritten_failure_description(after), posted_before=True)

    if names_base(newest_after):
        # A `withdraw` in this clone between the judgement and the post: of two calls that
        # overlap, one sees the other (§5 step 6; it writes its marks before it reads the heads).
        withdrawn_desc = _withdrawn_since_judged(
            common_dir, resolved_machine, head, base_res.base, cov
        )
        if withdrawn_desc is not None:
            return put_back(withdrawn_desc, posted_before=True)
        return result("published", posted=True, base=base_res.base, reason="published and confirmed")

    if (
        newest_after is not None
        and newest_after.get("state") == "success"
        and newest_after.get("creator") == me
    ):
        return result(
            "unconfirmed",
            posted=True,
            reason=(
                "the newest success of this identity names another base than "
                f"{base_res.base[:12]}: another call judged it at another base"
            ),
        )
    return result(
        "unconfirmed", posted=True, reason="readback did not show success from current identity"
    )


def publish(
    clone: str,
    commit: str,
    server,
    *,
    machine: str | None = None,
) -> dict:
    """INTERFACE.md §4 entry point for publish (steps 1-6)."""
    return _publish_core(clone, commit, server, machine=machine).to_answer()


# --- withdraw (§8) ----------------------------------------------------------------


@dataclass(frozen=True)
class _MarkCollection:
    kind: str  # "marked" | "no_changes" | "uncovered"
    receipt_ids: tuple[str, ...] = ()
    detail: str = ""


@dataclass(frozen=True)
class _ReadbackResult:
    error: str | None = None
    unconfirmed: tuple[str, ...] = ()
    commit_prior_pointer: str | None = None
    refusals: tuple[str, ...] = ()  # GitHub refused a failure put back over a success


def _collect_receipts_to_mark(
    sandbox: _Sandbox,
    common_dir: Path,
    commit: str,
    base: str,
    *,
    machine: str,
) -> _MarkCollection:
    """Identify every receipt `commit`'s coverage rests on in this clone (§8), computed as if
    no review were marked: no marker counts, this commit's or another's ("Run again after a
    cut, and in any order"); only the receipts this loop has taken are left out."""
    marked: list[str] = []
    excluded: set[str] = set()
    first_skipped: list[str] = []

    while True:
        skipped: list[str] | None = first_skipped if not marked else None
        receipts = {
            rid: replace(r, withdrawn=rid in excluded)
            for rid, r in _load_receipts(common_dir, machine=machine, skipped_origins=skipped).items()
        }
        cov = _evaluate_covers(sandbox, receipts, commit, base)
        if not cov.covered:
            if not marked:
                detail = f"commit {commit[:12]} has no covering receipt in this clone ({cov.reason})"
                if first_skipped:
                    detail += f"; ignored receipts from other places: {', '.join(first_skipped)}"
                return _MarkCollection(kind="uncovered", detail=detail)
            return _MarkCollection(kind="marked", receipt_ids=tuple(marked))

        if not cov.receipts:
            if not marked:
                return _MarkCollection(
                    kind="no_changes",
                    detail=f"commit {commit[:12]} is covered with no receipts (no changes from base)",
                )
            return _MarkCollection(kind="marked", receipt_ids=tuple(marked))

        new_ids = [rid for rid in cov.receipts if rid not in excluded]
        if not new_ids:
            return _MarkCollection(kind="marked", receipt_ids=tuple(marked))
        marked.extend(new_ids)
        excluded.update(new_ids)


def _continues(receipts: dict[str, _Receipt], prev: _Receipt, nxt: _Receipt) -> bool:
    """Whether `nxt` continues `prev` in a course of reviews: it names `prev` and was
    shown what changed since (a link of the read chain), or re-reads it (§4)."""
    return nxt.predecessor == prev.id and (
        _can_follow(prev, nxt) or _reread_lineage(receipts, nxt)[-2:-1] == [prev.id]
    )


@dataclass(frozen=True)
class _CommitSet:
    """Of one commit at one base, what a withdrawal takes besides what `covers` used, and
    the commits under it its evidence starts from, each at its merge base with the base."""

    ids: tuple[str, ...]
    under: tuple[tuple[str, str], ...]
    note: str | None = None


def _commit_set(sandbox: _Sandbox, receipts: dict[str, _Receipt], commit: str, base: str) -> _CommitSet:
    """Every course that ends READY on `commit`'s tree and starts where coverage at `base`
    can start (§8, "What it marks"): a full review or a delta from the base's tree, or from
    the tree of a commit above the base, whose merge base with the base has the base's tree
    (where rule 1b starts a chain); and every integration review of a merge of the default
    branch, from git's merge of its parents (rule 3). A course is followed by what each
    review continues, never by trees: a second read of a change, continuing the same review
    as the first, covers nothing once that review is marked, yet joins a later review by its
    trees (the read of dd87f70, F2). One that starts on the commit's own tree shows no
    change. The commits under it are those its evidence starts from: a commit above the
    base where a course starts or that has its tree (rule 1b), and a merge's first parent
    (rules 2 and 3)."""
    commit_tree, base_tree = sandbox.tree_of(commit), sandbox.tree_of(base)
    courses: list[list[_Receipt]] = []
    for end in receipts.values():
        if end.verdict != "READY" or end.tree != commit_tree:
            continue
        course = [end]
        while course[0].predecessor in receipts:
            prev = receipts[course[0].predecessor]
            if prev in course or not _continues(receipts, prev, course[0]):
                break
            course.insert(0, prev)
        courses.append(course)
    # Where a course could start: a full review or a delta, as a read chain starts. Each
    # start above the base, with the commits above the base that have that tree.
    trees = {r.base for course in courses for r in course if r.kind in ("full", "delta")} | {commit_tree}
    starts: dict[str | None, list[tuple[str, str]]] = {base_tree: []}
    note = None
    ok, ancestors = sandbox.ancestors_between(base, commit)
    if not ok:
        note = (
            f"courses ending on {commit[:12]} that start above base {base[:12]} were not "
            "judged (failed to walk the commits between them)"
        )
    for anc_commit, anc_tree in ancestors:
        if anc_commit != commit and anc_tree != base_tree and anc_tree in trees:
            anc_mb = sandbox.unique_merge_base(anc_commit, base)
            if anc_mb is not None and sandbox.tree_of(anc_mb) == base_tree:
                starts.setdefault(anc_tree, []).append((anc_commit, anc_mb))
    ids: list[str] = []
    under: list[tuple[str, str]] = list(starts.get(commit_tree, []))
    for course in courses:
        first = next(
            (i for i, r in enumerate(course)
             if r.kind in ("full", "delta") and r.base in starts and r.base != commit_tree),
            None,
        )
        if first is not None:
            ids.extend(r.id for r in course[first:] if r.id not in ids)
            under.extend(u for u in starts[course[first].base] if u not in under)
    parents = sandbox.parents_of(commit)
    if parents is not None and len(parents) == 2 and sandbox.is_ancestor(parents[1], base) == (True, True):
        p1, p2 = parents
        ok_m, _clean, merged_tree = sandbox.merge_two_parents(p1, p2)
        if ok_m and merged_tree is not None and merged_tree != commit_tree:
            ids.extend(rid for rid in _integration_reviews(receipts, merged_tree, commit_tree) if rid not in ids)
        p1_mb = sandbox.unique_merge_base(p1, base)
        if p1_mb is not None and (p1, p1_mb) not in under:
            under.append((p1, p1_mb))
    return _CommitSet(ids=tuple(ids), under=tuple(under), note=note)


def _every_course(
    sandbox: _Sandbox, receipts: dict[str, _Receipt], commit: str, bases: list[str], marked: list[str]
) -> tuple[list[str], list[str]]:
    """What a withdrawal takes besides `marked`, what `covers` used (§8, "What it marks"):
    at each base, the commit's set (`_commit_set`); and, in turn, the set of each commit
    under it its evidence starts from, where what the withdrawal takes leaves that commit
    uncovered at its own merge base with the base, counted with no marks but these. A
    commit under it that keeps a cover of its own keeps it. Taking more only uncovers
    more, so it repeats until nothing more is taken, and the answer depends on no order.
    `receipts` are read as if no review were marked. Returns the ids and the notes."""
    sets: dict[tuple[str, str], _CommitSet] = {}

    def set_of(key: tuple[str, str]) -> _CommitSet:
        if key not in sets:
            sets[key] = _commit_set(sandbox, receipts, *key)
        return sets[key]

    taken = list(marked)
    entered = [(commit, base) for base in bases]
    for key in entered:
        taken.extend(rid for rid in set_of(key).ids if rid not in taken)
    grew = True
    while grew:
        grew = False
        now = {rid: replace(r, withdrawn=rid in taken) for rid, r in receipts.items()}
        for key in list(entered):
            for under in set_of(key).under:
                if under in entered:
                    continue
                if _evaluate_covers(sandbox, now, *under).covered:
                    continue
                entered.append(under)
                taken.extend(rid for rid in set_of(under).ids if rid not in taken)
                grew = True
    notes = _dedup_preserve([s.note for s in sets.values() if s.note])
    return [rid for rid in taken if rid not in marked], notes


def _named_base(sandbox: _Sandbox, url: object, repo: str, head: str) -> tuple[str | None, str | None]:
    """The base a `success` on `head` names (§8): the one parser accepts its URL (§5 step 5)
    and that base is under `head` in this clone. (None, why) when the parser reads a base
    that is not a commit of this clone or not under `head`, which names no base; (None, None)
    when the URL names none."""
    named = verdict_base(url, repo, head)
    if named is None:
        return None, None
    if not sandbox.is_commit(named):
        return None, f"a success names base {named[:12]}, which is not a commit of this clone"
    if sandbox.is_ancestor(named, head) != (True, True):
        return None, f"a success names base {named[:12]}, which is not an ancestor of {head[:12]}"
    return named, None


def _successes_naming(
    sandbox: _Sandbox, statuses: list[dict], repo: str, head: str
) -> Iterator[tuple[dict, str | None, str | None]]:
    """Each `success` on `head`, newest first, with the base it names and why it names
    none (`_named_base`)."""
    for status in statuses:
        if status.get("context") == CONTEXT and status.get("state") == "success":
            named, why = _named_base(sandbox, status.get("target_url"), repo, head)
            yield status, named, why


def _bases_judged_at(
    sandbox: _Sandbox, commit: str, current: _BaseResolution, statuses: list[dict], repo: str
) -> tuple[dict[str, list[str]], list[str]]:
    """The bases `withdraw` judges `commit` at (§8, "What it marks"), each with who named it,
    and why any is left out: the one GitHub names now, then each one a `success` on it
    names, whoever posted it (an unpinned gate takes anyone's). After a merge back moved its
    merge base, the review a success rested on covers it only at the base that success
    names. Who named a base is printed, so a withdrawal widened by a success naming an older
    ancestor shows why (§14)."""
    bases: dict[str, list[str]] = {}
    notes: list[str] = []
    if current.status == "ok" and current.base is not None:
        bases[current.base] = ["the base GitHub names now"]
    else:
        notes.append(f"cannot judge commit {commit[:12]} in this clone ({current.reason})")
    for status, named, why in _successes_naming(sandbox, statuses, repo, commit):
        if named is not None:
            who = f"a success from {status.get('creator') or 'a poster GitHub does not name'}"
            if who not in bases.setdefault(named, []):
                bases[named].append(who)
        elif why is not None and why not in notes:
            notes.append(why)
    return bases, notes


def _judged_at_line(bases: dict[str, list[str]]) -> str:
    """Each base judged at and who named it, for the printed answer."""
    return "judged at " + ", ".join(f"{base[:12]} ({'; '.join(who)})" for base, who in bases.items())


def _pointer(statuses: list[dict]) -> str:
    """The pointer a head not judged here carries: its newest verify/verdict description."""
    newest = _newest_verdict_status(statuses)
    desc = newest.get("description") if newest is not None else ""
    return desc if isinstance(desc, str) else ""


def _fetch_pointers(server, heads: list[str], pointers: dict[str, str]) -> str | None:
    """Populate `pointers[head]` for each head whose statuses this call has not read."""
    for head_oid in heads:
        try:
            pointers[head_oid] = _pointer(server.statuses(head_oid))
        except Exception as exc:
            if _is_error(exc, "Unread"):
                return f"statuses({head_oid[:12]}) failed while reading pointer: {exc}"
            raise
    return None


def _refusal_note(head: str, exc: Exception) -> str:
    """A `failure` GitHub answered and did not record: the commit's `success` stays its newest."""
    return f"{head[:12]} refused, nothing written, its success stays the newest: {exc}"


def _readback_failed(
    server,
    failed: list[str],
    named_commit: str,
    fail_desc: str,
    need_prior_pointer: bool,
) -> _ReadbackResult:
    """Read back newest verify/verdict on every failed commit, retrying up to WITHDRAW_POST_LIMIT.

    A `success` found there is never judged: once the call has posted on a commit, no later
    read decides that a `success` on it may stand (§8, "What it reads back"; judging one
    made a false success, the read of dd87f70, F4). A re-post GitHub refuses is named in
    `refusals` and the readback goes on to the next commit; `unconfirmed` holds the commits
    whose failures another poster's success followed every time."""
    unconfirmed: list[str] = []
    refusals: list[str] = []
    commit_prior_pointer: str | None = None
    for head_oid in failed:
        confirmed = refused = False
        for attempt in range(1, WITHDRAW_POST_LIMIT + 1):
            try:
                st_list = server.statuses(head_oid)
            except Exception as exc:
                if _is_error(exc, "Unread"):
                    return _ReadbackResult(
                        error=f"readback statuses({head_oid[:12]}) failed: {exc}",
                        unconfirmed=tuple(unconfirmed),
                        commit_prior_pointer=commit_prior_pointer,
                        refusals=tuple(refusals),
                    )
                raise
            if head_oid == named_commit and need_prior_pointer and commit_prior_pointer is None:
                commit_prior_pointer = _prior_publish_description(st_list)
            newest = _newest_verdict_status(st_list)
            if newest is not None and newest.get("state") == "failure":
                confirmed = True
                break
            if attempt < WITHDRAW_POST_LIMIT:
                try:
                    server.post_status(head_oid, "failure", fail_desc)
                except Exception as exc:
                    if _is_error(exc, "Unread"):
                        return _ReadbackResult(
                            error=f"retry post_status(failure) failed for {head_oid[:12]}: {exc}",
                            unconfirmed=tuple(unconfirmed),
                            commit_prior_pointer=commit_prior_pointer,
                            refusals=tuple(refusals),
                        )
                    if _is_error(exc, "Refused"):
                        refusals.append(_refusal_note(head_oid, exc))
                        refused = True
                        break
                    if _is_error(exc, "NotFound"):
                        break
                    raise
        if not confirmed and not refused:
            unconfirmed.append(head_oid)
    return _ReadbackResult(
        error=None,
        unconfirmed=tuple(unconfirmed),
        commit_prior_pointer=commit_prior_pointer,
        refusals=tuple(refusals),
    )


def withdraw(
    clone: str,
    commit: str,
    reason: str,
    server,
    *,
    machine: str | None = None,
) -> dict:
    """Run the landing-v2.md §8 withdrawal rule against `server`."""
    judged_at = ""  # the bases the commit was judged at and who named each, once judged

    def reply(
        outcome: str,
        *,
        marked: list[str] | None = None,
        failed: list[str] | None = None,
        kept: list[str] | None = None,
        not_judged: list[str] | None = None,
        pointers: dict[str, str] | None = None,
        msg: str = "",
    ) -> dict:
        return {
            "outcome": outcome,
            "marked": list(marked or []),
            "failed": list(failed or []),
            "kept": list(kept or []),
            "not_judged": list(not_judged or []),
            "pointers": dict(pointers or {}),
            "reason": "; ".join(part for part in (msg, judged_at) if part),
        }

    common_dir = GitPort.common_git_dir(clone)
    if common_dir is None:
        return reply("unread", msg="clone is not a git repository")
    if not _is_full_oid(commit):
        return reply("refused", msg=f"invalid commit id: {commit!r}")

    resolved_machine = _resolve_machine(machine)
    fail_desc = _withdrawal_description(reason)
    reviews_dir = common_dir / "verify-reviews"

    # Step 1 (What it posts first): post failure on the named commit before any mark.
    failed: list[str] = []
    marked_written: list[str] = []
    kept: list[str] = []
    not_judged: list[str] = []
    pointers: dict[str, str] = {}

    try:
        server.post_status(commit, "failure", fail_desc)
    except Exception as exc:
        if _is_error(exc, "NotFound"):
            return reply("refused", msg=f"commit {commit} not found on server")
        if _is_error(exc, "Refused"):
            return reply("unread", msg=f"nothing was written: {exc}")
        if _is_error(exc, "Unread"):
            return reply("unread", msg=f"post_status(failure) failed for {commit[:12]}: {exc}")
        raise
    failed.append(commit)

    # Step 2 (What it marks): find every receipt `commit`'s coverage rests on in this clone.
    pointer_owed = True  # nothing marked: the answer carries the commit's review pointer
    no_mark_detail = ""
    base_notes: list[str] = []  # bases a success names that name nothing here, and why
    to_fail: list[str] = []

    if resolved_machine is None:
        no_mark_detail = "missing machine identifier (/etc/machine-id or IOPlatformUUID); no receipts read"
    else:
        with _Sandbox(common_dir) as sandbox:
            branch: str | None = None
            repo: str | None = None
            if not sandbox.is_commit(commit):
                no_mark_detail = f"commit {commit[:12]} is not in this clone; review is elsewhere"
            else:
                try:
                    branch = server.default_branch()
                except Exception as exc:
                    if _is_error(exc, "Unread"):
                        return reply("unread", failed=failed, msg=f"default_branch failed: {exc}")
                    raise

                base_res = _resolve_base_with_server(sandbox, branch, commit, server)
                if base_res.status == "unread":
                    return reply("unread", failed=failed, msg=base_res.reason)
                try:
                    repo = server.full_name()
                    statuses = server.statuses(commit)
                except Exception as exc:
                    if _is_error(exc, "Unread"):
                        return reply(
                            "unread", failed=failed, msg=f"reading the bases its successes name failed: {exc}"
                        )
                    raise
                bases, base_notes = _bases_judged_at(sandbox, commit, base_res, statuses, repo)
                if bases:
                    judged_at = _judged_at_line(bases)
                # The union over those bases of what its coverage rests on and of every other
                # course that ends on its tree, each computed as if no review were marked;
                # uncovered only where no base covers it and no course ends on it.
                to_mark: list[str] = []
                details: list[str] = []
                kinds: set[str] = set()
                changed_at: list[str] = []  # the bases where it has changes: its courses count there
                for base in bases:
                    mc = _collect_receipts_to_mark(sandbox, common_dir, commit, base, machine=resolved_machine)
                    if mc.kind == "marked":
                        to_mark.extend(rid for rid in mc.receipt_ids if rid not in to_mark)
                    else:
                        kinds.add(mc.kind)
                        details.append(mc.detail if len(bases) == 1 else f"at base {base[:12]}: {mc.detail}")
                    if mc.kind != "no_changes":
                        changed_at.append(base)
                unmarked = _as_if_unmarked(_load_receipts(common_dir, machine=resolved_machine))
                courses, notes = _every_course(sandbox, unmarked, commit, changed_at, to_mark)
                to_mark.extend(courses)
                base_notes.extend(notes)
                if not to_mark:
                    no_mark_detail = "; ".join([*details, *base_notes]) + ("" if bases else "; review is unmarked")
                    # None is owed only where the commit has no changes from every base it
                    # was judged at: there it needed no review.
                    pointer_owed = kinds != {"no_changes"}
                # Every receipt this withdrawal marks, its markers written by an earlier run of
                # it included; only a missing marker is written.
                timestamp = _now_utc()
                for rid in to_mark:
                    _write_marker(
                        reviews_dir / f"{rid}.withdrawn.json",
                        {"id": rid, "reason": reason, "at": timestamp, "commit": commit},
                    )
                    marked_written.append(rid)

            # Step 3 (What it reaches, §8): runs whenever this clone holds ANY mark (not only
            # marks written in this call), comparing every green open head against receipts as if
            # none were marked vs as they are, so a second withdraw completes an interrupted one.
            has_any_marks = reviews_dir.is_dir() and any(reviews_dir.glob("*.withdrawn.json"))
            if has_any_marks:
                if branch is None:
                    try:
                        branch = server.default_branch()
                    except Exception as exc:
                        if _is_error(exc, "Unread"):
                            return reply(
                                "unread",
                                marked=marked_written,
                                failed=failed,
                                msg=f"default_branch failed: {exc}",
                            )
                        raise

                try:
                    open_prs = server.open_heads()
                except Exception as exc:
                    if _is_error(exc, "Unread"):
                        return reply(
                            "unread",
                            marked=marked_written,
                            failed=failed,
                            msg=f"open_heads failed: {exc}",
                        )
                    raise

                # Each green head, with the URL of the success that makes it green and the
                # head's statuses where this call has read them.
                green_heads: list[tuple[str, str | None, list[dict] | None]] = []
                seen_heads: set[str] = {commit}
                for entry in open_prs:
                    head_oid, listed = entry.get("head"), entry.get("commit")
                    if not _is_full_oid(head_oid):
                        return reply(
                            "unread",
                            marked=marked_written,
                            failed=failed,
                            msg=f"open_heads answered pull request #{entry.get('number')} without its head",
                        )
                    if head_oid in seen_heads:
                        continue
                    verdict, url, read = entry.get("verdict"), entry.get("target_url"), None
                    if listed != head_oid:
                        # The head's own statuses decide: the verdict was read from another
                        # commit of the pull request (S10 broken) or from none, never "not
                        # green".
                        try:
                            read = server.statuses(head_oid)
                        except Exception as exc:
                            if _is_error(exc, "NotFound"):
                                not_judged.append(head_oid)
                                seen_heads.add(head_oid)
                                continue
                            if _is_error(exc, "Unread"):
                                return reply(
                                    "unread",
                                    marked=marked_written,
                                    failed=failed,
                                    msg=f"statuses failed for open head {head_oid[:12]}: {exc}",
                                )
                            raise
                        newest = _newest_verdict_status(read)
                        verdict = newest.get("state") if newest is not None else None
                        url = newest.get("target_url") if newest is not None else None
                    if verdict == "success":
                        seen_heads.add(head_oid)
                        green_heads.append((head_oid, url, read))

                if green_heads and repo is None:
                    try:
                        repo = server.full_name()
                    except Exception as exc:
                        if _is_error(exc, "Unread"):
                            return reply(
                                "unread", marked=marked_written, failed=failed, msg=f"full_name failed: {exc}"
                            )
                        raise
                receipts_current = _load_receipts(common_dir, machine=resolved_machine)
                receipts_unmarked = _as_if_unmarked(receipts_current)

                def not_judged_here(head_oid: str, read: list[dict] | None) -> None:
                    """A head not judged carries its pointer, from statuses this call read."""
                    not_judged.append(head_oid)
                    if read is not None:
                        pointers[head_oid] = _pointer(read)

                for head_oid, url, read in green_heads:
                    if not sandbox.is_commit(head_oid):
                        not_judged_here(head_oid, read)
                        continue
                    # A success is true or false at the base it names: the head is judged at the
                    # base named by the newest success on it that names one. A success that
                    # names none (from before 1.23.0, a poster without a URL, or a base not
                    # under the head) is passed over, being no verdict a gate can take: another
                    # poster's without a URL, over a failure this call posted, would otherwise
                    # move the base a run after a cut judges at. The list gives the newest
                    # status only, so a head whose newest success names none costs one read.
                    base, _why = _named_base(sandbox, url, repo, head_oid)
                    if base is None:
                        if read is None:
                            try:
                                read = server.statuses(head_oid)
                            except Exception as exc:
                                if _is_error(exc, "NotFound"):
                                    not_judged.append(head_oid)
                                    continue
                                if _is_error(exc, "Unread"):
                                    return reply(
                                        "unread",
                                        marked=marked_written,
                                        failed=failed,
                                        kept=kept,
                                        not_judged=not_judged,
                                        pointers=pointers,
                                        msg=f"statuses failed for open head {head_oid[:12]}: {exc}",
                                    )
                                raise
                        base = next(
                            (named for _s, named, _w in _successes_naming(sandbox, read, repo, head_oid) if named),
                            None,
                        )
                    if base is None:
                        # No success on it names a base: judged at the base GitHub names now.
                        h_res = _resolve_base_with_server(sandbox, branch, head_oid, server)
                        if h_res.status == "unread":
                            return reply(
                                "unread",
                                marked=marked_written,
                                failed=failed,
                                kept=kept,
                                not_judged=not_judged,
                                pointers=pointers,
                                msg=f"compare failed for open head {head_oid[:12]}",
                            )
                        if h_res.status != "ok" or h_res.base is None:
                            not_judged_here(head_oid, read)
                            continue
                        base = h_res.base
                    cov_unmarked = _evaluate_covers(sandbox, receipts_unmarked, head_oid, base)
                    cov_current = _evaluate_covers(sandbox, receipts_current, head_oid, base)
                    if cov_unmarked.covered and not cov_current.covered:
                        to_fail.append(head_oid)
                    elif cov_current.covered:
                        kept.append(head_oid)
                    else:
                        not_judged_here(head_oid, read)

    # A failure GitHub refuses on an open head ends nothing (INTERFACE §4, `Refused`): that
    # head is named, keeps its success and stays out of `failed`; the other heads, the
    # pointers and the readback still run, and the answer is `unconfirmed`.
    refusals: list[str] = []
    for head_oid in to_fail:
        try:
            server.post_status(head_oid, "failure", fail_desc)
        except Exception as exc:
            if _is_error(exc, "NotFound"):
                not_judged.append(head_oid)
                continue
            if _is_error(exc, "Refused"):
                refusals.append(_refusal_note(head_oid, exc))
                continue
            if _is_error(exc, "Unread"):
                return reply(
                    "unread",
                    marked=marked_written,
                    failed=failed,
                    kept=kept,
                    not_judged=not_judged,
                    pointers=pointers,
                    msg="; ".join([f"post_status(failure) failed for {head_oid[:12]}: {exc}", *refusals]),
                )
            raise
        failed.append(head_oid)

    ptr_err = _fetch_pointers(server, [h for h in not_judged if h not in pointers], pointers)
    if ptr_err is not None:
        return reply(
            "unread",
            marked=marked_written,
            failed=failed,
            kept=kept,
            not_judged=not_judged,
            pointers=pointers,
            msg="; ".join([ptr_err, *refusals]),
        )

    # Step 4 (What it reads back): verify failure is newest verify/verdict on every commit in `failed`.
    rb = _readback_failed(
        server, failed, commit, fail_desc, need_prior_pointer=(not marked_written)
    )
    if rb.error is not None:
        return reply(
            "unread",
            marked=marked_written,
            failed=failed,
            kept=kept,
            not_judged=not_judged,
            pointers=pointers,
            msg="; ".join([rb.error, *refusals, *rb.refusals]),
        )
    if rb.unconfirmed or refusals or rb.refusals:
        superseded = (
            [f"readback did not show failure on: {', '.join(h[:12] for h in rb.unconfirmed)}"]
            if rb.unconfirmed
            else []
        )
        return reply(
            "unconfirmed",
            marked=marked_written,
            failed=failed,
            kept=kept,
            not_judged=not_judged,
            pointers=pointers,
            msg="; ".join([*superseded, *refusals, *rb.refusals]),
        )

    if not marked_written:
        msg = no_mark_detail
        if pointer_owed and rb.commit_prior_pointer:
            msg = f"{msg}; review pointer: {rb.commit_prior_pointer}"
        if len(failed) > 1:
            msg = f"{msg}; completed earlier withdrawal on {len(failed) - 1} open head(s)"
        return reply(
            "withdrawn",
            marked=[],
            failed=failed,
            kept=kept,
            not_judged=not_judged,
            pointers=pointers,
            msg=msg,
        )

    return reply(
        "withdrawn",
        marked=marked_written,
        failed=failed,
        kept=kept,
        not_judged=not_judged,
        pointers=pointers,
        msg="; ".join([f"marked {len(marked_written)} receipt(s), failed {len(failed)} commit(s)", *base_notes]),
    )


# --- CLI wrappers (step 7 reporting and exit codes) -------------------------------


def _build_real_server(
    clone: str,
    *,
    verdict_app_path: str | None = None,
    urlopen=ApiHttp.urlopen,
) -> tuple[str | None, GitHubServer | None, str | None]:
    url = GitPort.origin_url(clone)
    repo = parse_github_repo(url)
    if not repo:
        return None, None, f"cannot parse GitHub owner/repo from remote.origin.url ({url or 'missing'})"
    try:
        token, identity_override = TokenPort.resolve(
            repo, verdict_app_path=verdict_app_path, urlopen=urlopen
        )
    except (ConfigError, Unread) as exc:
        return repo, None, str(exc)
    return repo, GitHubServer(repo, token, identity_override=identity_override, urlopen=urlopen), None


def publish_cli(
    clone: str,
    commit: str | None = None,
    *,
    server=None,
    repo: str | None = None,
    machine: str | None = None,
    verdict_app_path: str | None = None,
    urlopen=ApiHttp.urlopen,
) -> tuple[int, list[str]]:
    """CLI publish: steps 1-7 with landing-v2.md §5 exit codes (0, 2, 3, 4, 5, 6)."""
    if server is None:
        repo, server, err = _build_real_server(
            clone, verdict_app_path=verdict_app_path, urlopen=urlopen
        )
        if err or server is None or repo is None:
            return 2, [f"verdict=unread reason={err}"]
    else:
        repo = repo or getattr(server, "repo", None) or parse_github_repo(GitPort.origin_url(clone)) or "unknown/repo"

    res = _publish_core(clone, commit or "", server, machine=machine)

    if res.outcome in ("published", "ungoverned"):
        # Step 7, reporting only: from step 4's read of the rules; no request is sent.
        assert res.head is not None and res.governance is not None
        rules = res.governance
        lines = [
            f"verdict={res.outcome} repo={repo} commit={res.head} base={res.branch} "
            f"how={res.how or 'reviewed'} queue={'yes' if rules.queue else 'no'} "
            f"required={'yes' if rules.required else 'no'} "
            f"governed={'yes' if rules.governed else 'no'} bypass={rules.bypass or '-'}"
        ]
        if not rules.governed:
            lines.append(
                f"this repository is not governed: direct pushes bypass the gate ({rules.read}); "
                "nothing was posted, the review holds"
            )
        elif rules.bypass == "unread":
            lines.append(f"who may push directly was not read ({rules.read})")
        for pr in res.open_head_prs:
            if pr.get("base") == res.branch and pr.get("number"):
                lines.append(
                    f"merge: gh pr merge {pr['number']} -R {repo} --squash --match-head-commit {res.head}"
                )
        return (0 if res.outcome == "published" else 6), lines

    if res.outcome == "refused":
        lines = [f"verdict=refused repo={repo} commit={res.head or commit or 'HEAD'} reason={res.reason}"]
        if res.not_on_server:
            push_url = GitPort.push_url(clone)
            if push_url:
                lines.append(f"push_url={push_url}")
        if res.nearest_receipt_id and res.nearest_diff_paths:
            lines.append(
                f"differs from nearest receipt {res.nearest_receipt_id} "
                f"({len(res.nearest_diff_paths)} path(s)):"
            )
            for p in res.nearest_diff_paths[:50]:
                lines.append(f"  {p}")
            if len(res.nearest_diff_paths) > 50:
                lines.append(f"  ... and {len(res.nearest_diff_paths) - 50} more")
        return 3, lines

    if res.outcome == "withdrawn":
        return 4, [f"verdict=withdrawn repo={repo} commit={res.head or commit or 'HEAD'} reason={res.reason}"]

    if res.outcome == "unconfirmed":
        may_be = "the status may be posted; " if res.posted else ""
        return 5, [
            f"verdict=unconfirmed repo={repo} commit={res.head or commit or 'HEAD'} "
            f"reason={res.reason}; {may_be}run `publish` again"
        ]

    return 2, [f"verdict=unread repo={repo} commit={res.head or commit or 'HEAD'} reason={res.reason}"]


def withdraw_cli(
    clone: str,
    commit_rev: str,
    reason: str,
    *,
    server=None,
    repo: str | None = None,
    machine: str | None = None,
    verdict_app_path: str | None = None,
    urlopen=ApiHttp.urlopen,
) -> tuple[int, list[str]]:
    """CLI withdraw: landing-v2.md §8 with exit codes (0, 2, 3, 5)."""
    if not reason or not reason.strip():
        return 2, ["refused: --reason must be non-empty"]
    oid = commit_rev if _is_full_oid(commit_rev) else GitPort.resolve_commit(clone, commit_rev)
    if not oid:
        return 3, [f"withdraw=refused commit={commit_rev} reason=invalid or unknown commit id"]

    if server is None:
        repo, server, err = _build_real_server(
            clone, verdict_app_path=verdict_app_path, urlopen=urlopen
        )
        if err or server is None or repo is None:
            return 2, [f"withdraw=unread commit={oid} reason={err}"]
    else:
        repo = repo or getattr(server, "repo", None) or parse_github_repo(GitPort.origin_url(clone)) or "unknown/repo"

    answer = withdraw(clone, oid, reason, server, machine=machine)
    outcome = answer["outcome"]
    lines = [
        f"withdraw={outcome} repo={repo} commit={oid} "
        f"marked={','.join(answer['marked']) or '-'} "
        f"failed={','.join(h[:12] for h in answer['failed']) or '-'} "
        f"kept={','.join(h[:12] for h in answer['kept']) or '-'} "
        f"not_judged={','.join(h[:12] for h in answer['not_judged']) or '-'}"
    ]
    if answer["reason"]:
        lines.append(f"reason: {answer['reason']}")
    for h in answer["not_judged"]:
        ptr = answer["pointers"].get(h, "")
        lines.append(f"not_judged {h}: {ptr or '(no verify/verdict description)'}")

    if outcome == "withdrawn":
        return 0, lines
    if outcome == "refused":
        return 3, lines
    if outcome == "unconfirmed":
        return 5, lines
    return 2, lines
