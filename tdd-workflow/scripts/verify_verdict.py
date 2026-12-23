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
  6. the commit it tracks as main (`origin/HEAD`, else `origin/main`): the main `review-start`
     takes only when its caller names none with `--main` and origin cannot be asked (else it
     takes origin's default branch now, fetched by id: `origin_tip`). A refusal's cure never
     reads it: it names the server's base as `--main`.
"""
from __future__ import annotations

import base64
import fcntl
import hashlib
import json
import http.client
import os
import re
import secrets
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
from contextlib import contextmanager, suppress
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bounded  # noqa: E402
import queued_repos  # noqa: E402

CONTEXT = "verify/verdict"

# GitHub commit status description limit (docs.github.com, landing-v2.md §5 step 5).
DESCRIPTION_LIMIT = 140

# Minimum git_dir tail kept in status descriptions: a repository's directory name and `/.git` fit in 24.
MIN_PATH_TAIL = 24

# Rules 2 and 3 are tried only for a commit with at most this many two-parent commits between
# its base and it (landing-v2.md §4): twice the most measured, 47 between `origin/main` and a
# branch on one of Endoxia's 556 remote branches (2026-12-16); one frame of recursion each.
MERGE_DEPTH = 128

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

# git's modes for a path that is not there and for a submodule, whose id is no object here.
NO_MODE = "000000"
GITLINK_MODE = "160000"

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


class Unanswered(Exception):
    """git did not answer a question the judgement needs: a missing object, a shallow edge,
    a failed or stuck call (landing-v2.md §8, "When it stops: a hold"). Every sandbox method
    raises it, and never for a "no": "not an ancestor" and "several merge bases" are answers."""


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
        self._tree_cache: dict[str, str] = {}
        self._parents_cache: dict[str, list[str]] = {}
        self._ancestor_cache: dict[tuple[str, str], bool] = {}
        self._merge_base_cache: dict[tuple[str, str], str | None] = {}
        self._merge_tree_cache: dict[tuple[str, str], tuple[bool, str]] = {}
        # Every commit a whole walk reached, with its tree and parents: closed under parents.
        self._graph: dict[str, tuple[str, tuple[str, ...]]] = {}
        # The trees those commits name that this clone does not hold (a `--filter` clone).
        self._missing_trees: set[str] = set()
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

    def git(self, *args: str, extra_env: dict[str, str] | None = None, stdin: str | None = None):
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
            input=stdin,
        )

    def has_shallow_file(self) -> bool:
        """Checked only after a bare-repo git call fails, to name it in the answer (§5 step 2)."""
        shallow = self.common_dir / "shallow"
        try:
            return shallow.is_file() and shallow.stat().st_size > 0
        except OSError:
            return False

    def _unanswered(self, question: str, res=None) -> Unanswered:
        """The question git did not answer, with its error, and the shallow file named."""
        detail = (res.stderr.strip() if res is not None else "") or ""
        why = f"git did not answer {question}" + (f" ({detail})" if detail else "")
        return Unanswered(f"shallow clone: {why}" if self.has_shallow_file() else why)

    def _held(self, oid: str) -> None:
        """A question about a commit the clone does not hold has no answer here."""
        if not self.is_commit(oid):
            raise Unanswered(f"commit {oid[:12]} is not in this clone")

    def make_commit(self, tree: str, parents: list[str]) -> str:
        """The commit of `tree` on `parents`, in this repository's own objects (review-start's question)."""
        for parent in parents:
            self._held(parent)
        args = [arg for parent in parents for arg in ("-p", parent)]
        res = self.git("commit-tree", tree, *args, "-m", "review-start question", extra_env=QUESTION_COMMIT_ENV)
        oid = res.stdout.strip() if res.returncode == 0 else ""
        if not _is_full_oid(oid):
            raise self._unanswered(f"the commit of tree {tree[:12]}", res)
        return oid

    def is_commit(self, oid: str) -> bool:
        """Whether the clone holds `oid` as a commit: a missing object is a "no"."""
        if not _is_full_oid(oid):
            return False
        if oid not in self._is_commit_cache:
            res = self.git("cat-file", "--batch-check", stdin=f"{oid}\n")
            words = res.stdout.split()
            if res.returncode != 0 or len(words) < 2 or words[0] != oid:
                raise self._unanswered(f"whether {oid[:12]} is a commit", res)
            self._is_commit_cache[oid] = words[1] == "commit"
        return self._is_commit_cache[oid]

    def tree_of(self, oid: str) -> str:
        """The tree of commit `oid`, which this clone holds: a commit names its tree's id
        whether or not the tree is here, and no question about a tree that is not is answered."""
        if oid not in self._tree_cache:
            if oid in self._graph:
                tree = self._graph[oid][0]
                if tree in self._missing_trees:
                    raise Unanswered(f"the tree {tree[:12]} of {oid[:12]} is not in this clone")
                self._tree_cache[oid] = tree
            else:
                self._held(oid)
                res = self.git("rev-parse", f"{oid}^{{tree}}")
                tree = res.stdout.strip()
                if res.returncode != 0 or not _is_full_oid(tree):
                    raise self._unanswered(f"the tree of {oid[:12]}", res)
                self._tree_cache[oid] = tree
        return self._tree_cache[oid]

    def parents_of(self, oid: str) -> list[str]:
        if oid in self._graph:
            return list(self._graph[oid][1])
        if oid not in self._parents_cache:
            self._held(oid)
            res = self.git("rev-list", "--parents", "-n", "1", oid)
            tokens = res.stdout.strip().split()
            if res.returncode != 0 or not tokens or tokens[0] != oid:
                raise self._unanswered(f"the parents of {oid[:12]}", res)
            self._parents_cache[oid] = tokens[1:]
        return list(self._parents_cache[oid])

    def is_ancestor(self, ancestor: str, descendant: str) -> bool:
        """Whether `ancestor` is under `descendant`. A commit this clone lacks is under it only
        where the clone's history of `descendant` is not whole: git's whole walk shows it is
        not there, or does not answer (a shallow clone's edge)."""
        key = (ancestor, descendant)
        if key not in self._ancestor_cache:
            self._held(descendant)
            if not self.is_commit(ancestor):
                self._walk_whole(descendant)
                self._ancestor_cache[key] = False
                return False
            res = self.git("merge-base", "--is-ancestor", ancestor, descendant)
            if res.returncode not in (0, 1):
                raise self._unanswered(f"whether {ancestor[:12]} is under {descendant[:12]}", res)
            self._ancestor_cache[key] = res.returncode == 0
        return self._ancestor_cache[key]

    def _walk_whole(self, oid: str) -> None:
        """Puts every commit reachable from `oid` into the graph with one whole walk. A whole
        walk has nothing to exclude, so no commit date can end it early: git's limited walk
        `B..H` stops by date and, on a history where a commit is dated after its descendants,
        takes ancestors of B for new ones (landing-v2.md §5 step 2)."""
        if oid in self._graph:
            return
        self._held(oid)
        res = self.git("rev-list", "--parents", "--format=%T", oid)
        if res.returncode != 0:
            raise self._unanswered(f"the history of {oid[:12]}", res)
        found: dict[str, tuple[str, tuple[str, ...]]] = {}
        lines = res.stdout.splitlines()
        for header, tree in zip(lines[::2], lines[1::2]):
            word, commit, *parents = header.split()
            if word != "commit" or not _is_full_oid(commit) or not _is_full_oid(tree.strip()):
                raise Unanswered(f"git answered an unreadable rev-list line {header!r}")
            found[commit] = (tree.strip(), tuple(parents))
        if oid not in found or any(p not in found for _tree, parents in found.values() for p in parents):
            raise Unanswered(f"git's walk of {oid[:12]} did not reach every parent")
        trees = sorted({tree for tree, _parents in found.values()})
        res = self.git("cat-file", "--batch-check", stdin="".join(f"{tree}\n" for tree in trees))
        held = res.stdout.splitlines()
        if res.returncode != 0 or len(held) != len(trees):
            raise self._unanswered(f"which trees of the history of {oid[:12]} this clone holds", res)
        self._missing_trees.update(tree for tree, line in zip(trees, held) if line.split()[-1] == "missing")
        self._graph.update(found)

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

    def ancestors_between(self, base: str, head: str) -> list[tuple[str, str]]:
        """The commits reachable from `head` and not from `base`, as (commit, tree), oldest
        first: every parent before its children, a commit's parents taken in their order. The
        set and the order come from the graph alone, never from a commit date."""
        for oid in (head, base):  # B under H is then in the graph already: one walk
            self._walk_whole(oid)
        seen = set(self._reachable(base))
        out: list[tuple[str, str]] = []
        if head in seen:
            return out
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
        return out

    def merge_bases(self, a: str, b: str) -> list[str]:
        """Every merge base of `a` and `b`; none for unrelated histories."""
        self._held(a)
        self._held(b)
        res = self.git("merge-base", "--all", a, b)
        bases = [line.strip() for line in res.stdout.splitlines() if _is_full_oid(line.strip())]
        if res.returncode == 1 and not res.stdout.strip():
            return []
        if res.returncode != 0 or not bases:
            raise self._unanswered(f"the merge bases of {a[:12]} and {b[:12]}", res)
        return bases

    def unique_merge_base(self, a: str, b: str) -> str | None:
        """The one merge base of `a` and `b`, or None where they have several or none."""
        key = (a, b) if a <= b else (b, a)
        if key not in self._merge_base_cache:
            bases = self.merge_bases(a, b)
            self._merge_base_cache[key] = bases[0] if len(bases) == 1 else None
        return self._merge_base_cache[key]

    def merge_two_parents(self, p1: str, p2: str) -> tuple[bool, str]:
        """git's own merge of (p1, p2) with no config/attributes: (clean, tree)."""
        key = (p1, p2)
        if key not in self._merge_tree_cache:
            clean, tree, _conflicted = self.merge_two_parents_with_conflicts(p1, p2)
            self._merge_tree_cache[key] = (clean, tree)
        return self._merge_tree_cache[key]

    def merge_two_parents_with_conflicts(self, p1: str, p2: str) -> tuple[bool, str, list[str]]:
        """As merge_two_parents, also returning the conflicted path list (for review-start --integration)."""
        res = self.git("merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", p1, p2)
        lines = res.stdout.split("\0")
        tree = lines[0].strip() if lines else ""
        if res.returncode not in (0, 1) or not _is_full_oid(tree):
            raise self._unanswered(f"git's merge of {p1[:12]} and {p2[:12]}", res)
        conflicted = [line for line in lines[1:] if line] if res.returncode == 1 else []
        return res.returncode == 0, tree, conflicted

    def diff_paths(self, tree_a: str, tree_b: str) -> list[str]:
        res = self.git(
            "diff-tree", "-r", "--name-only", "--no-renames", "--ignore-submodules=none", "-z",
            tree_a, tree_b,
        )
        if res.returncode != 0:
            raise self._unanswered(f"the paths between trees {tree_a[:12]} and {tree_b[:12]}", res)
        return sorted(p for p in res.stdout.split("\0") if p)

    def changes(self, tree_a: str, tree_b: str) -> dict[str, tuple[str, str, str, str]]:
        """{path: (mode in a, mode in b, oid in a, oid in b)} for every path that differs, zeros
        where it is absent. A rename is the path that went and the path that came."""
        res = self.git(
            "diff-tree", "-r", "--raw", "--no-abbrev", "--no-renames", "--ignore-submodules=none", "-z",
            tree_a, tree_b,
        )
        parts = res.stdout.split("\0")
        if res.returncode != 0 or len(parts) % 2 == 0:
            raise self._unanswered(f"the changes between trees {tree_a[:12]} and {tree_b[:12]}", res)
        found: dict[str, tuple[str, str, str, str]] = {}
        for meta, path in zip(parts[::2], parts[1::2]):
            words = meta.lstrip(":").split(" ")
            if len(words) != 5:
                raise Unanswered(f"git answered an unreadable diff-tree line {meta!r}")
            found[path] = (words[0], words[1], words[2], words[3])
        return found

    def entry(self, tree_oid: str, path: str) -> str | None:
        """The mode, type and id of `path` in the tree, or None where the tree has none."""
        res = self.git("ls-tree", "-z", "--full-tree", tree_oid, "--", path)
        if res.returncode != 0:
            raise self._unanswered(f"{path} in tree {tree_oid[:12]}", res)
        return next((rec.split("\t", 1)[0] for rec in res.stdout.split("\0") if rec.endswith("\t" + path)), None)

    def holding(self, trees: list[str], wanted: list[tuple[str, str | None]]) -> list[str]:
        """The trees this clone holds in which every (path, blob id) of `wanted` is so (None: no
        such path), asked in one call: a quick "no" for most, never the judgement."""
        if not trees:
            return []
        lines = [line for tree in trees for line in (tree, *(f"{tree}:{path}" for path, _oid in wanted))]
        res = self.git("cat-file", "--batch-check=%(objectname)", stdin="".join(f"{line}\n" for line in lines))
        answers = res.stdout.splitlines()
        if res.returncode != 0 or len(answers) != len(lines):
            raise self._unanswered("which reviewed trees hold the changed files", res)
        step = len(wanted) + 1
        return [
            tree for k, tree in enumerate(trees)
            if answers[k * step] == tree
            and all(
                answer.endswith(" missing") if oid is None else answer == oid
                for (_path, oid), answer in zip(wanted, answers[k * step + 1:(k + 1) * step])
            )
        ]

    def ls_tree_entries(self, tree_oid: str) -> dict[str, tuple[str, str]]:
        """{path: (mode, oid)} for every entry in tree_oid."""
        res = self.git("ls-tree", "-r", "-z", "--full-tree", tree_oid)
        if res.returncode != 0:
            raise self._unanswered(f"the entries of tree {tree_oid[:12]}", res)
        entries: dict[str, tuple[str, str]] = {}
        for record in res.stdout.split("\0"):
            if not record or "\t" not in record:
                continue
            meta, path = record.split("\t", 1)
            parts = meta.split(" ")
            if len(parts) == 3:
                entries[path] = (parts[0], parts[2])
        return entries

    def blob_text(self, blob_oid: str) -> str:
        res = self.git("cat-file", "blob", blob_oid)
        if res.returncode != 0:
            raise self._unanswered(f"the contents of blob {blob_oid[:12]}", res)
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
        except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as exc:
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
            except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as exc:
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
        token: str | None = None,
        *,
        identity_override: str | None = None,
        urlopen=ApiHttp.urlopen,
        credentials=None,
    ) -> None:
        """`credentials`, where no token is given: what resolves (token, identity or None)
        at the first request."""
        if not _REPO_SLUG_RE.fullmatch(repo):
            raise ValueError(f"invalid repository slug: {repo!r}")
        self.repo = repo
        self._token = token
        self._credentials = credentials
        self._identity: str | None = identity_override
        self._urlopen = urlopen
        self._repository_answer: dict | None = None

    def _bearer(self) -> str:
        """The token, resolved at the first request. A call makes that request holding the
        clone's lock, so no command line asks GitHub anything, a token included, before the
        lock is its own (INTERFACE.md section 2)."""
        if self._token is None:
            try:
                self._token, identity = self._credentials()
            except ConfigError as exc:
                raise Unread(f"no GitHub token: {exc}") from None
            if self._identity is None:
                self._identity = identity
        return self._token

    def _headers(self, *, content_type: bool = False) -> dict[str, str]:
        hdrs = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self._bearer()}",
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
            except (OSError, http.client.HTTPException):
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
        except (urllib.error.URLError, OSError, http.client.HTTPException, UnicodeError) as exc:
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
                        if lowered in ("success", "failure", "pending"):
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
        self._bearer()  # an App's token names its identity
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

    def queue_on(self, branch: str) -> bool | None:
        """Whether the branch's merge queue is on (`queued_repos.py`); None where GitHub did not say."""
        owner, name = self.repo.split("/", 1)
        asked = {"query": queued_repos.IS_ON_QUERY, "variables": {"owner": owner, "name": name, "branch": branch}}
        try:
            answer, _ = self._request_json("POST", f"{API_BASE}/graphql", body=asked)
        except (NotFound, Unread, Refused):
            return None
        return queued_repos.is_on(answer)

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
    marked: bool = False
    # The commits whose standing holds list it (§8, "When it stops: a hold").
    held_by: tuple[str, ...] = ()
    # The commit the review was made on: where that left main, the whole change under review starts.
    head: str = ""
    # Files the reader read beyond the change and named at `review-end --read-list` (rule 4).
    read: tuple[str, ...] = ()

    @property
    def withdrawn(self) -> bool:
        """Read as a marked one is: marked, or held (§8; `every` reads neither)."""
        return self.marked or bool(self.held_by)


def _read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _write_marker(path: Path, data: dict) -> None:
    """Write a withdrawal's marker or hold once: one that exists is never written again, so a
    marker keeps the first commit whose withdrawal wrote it and a hold its first reviews
    (landing-v2.md section 8)."""
    partial = path.with_name(f"{path.name}.{os.getpid()}.partial")
    partial.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    try:
        os.link(partial, path)
    except FileExistsError:
        pass
    finally:
        partial.unlink()


# The holder's label: pid, command and start time fit in far less.
LOCK_HOLDER_READ = 4096


@contextmanager
def clone_lock(common_dir: Path, command: str) -> Iterator[str | None]:
    """One call at a time in a clone (INTERFACE.md section 1): `publish`, `withdraw` and every
    command that writes a review, a mark or a hold lock the common git directory itself for
    their whole run, with `flock` on a read-only descriptor of their own, which the kernel
    drops with the process, however it ends. No file can be removed or replaced to let a
    second holder in: the directory stands as long as the clone does. POSIX record locks
    would let a second call of the same process through. Yields None while held; to a
    command that finds it taken, at once and without waiting, why it is `busy`: the
    holder's pid, command and start time from `verify-verdict.lock`, the label the holder
    writes and empties before it lets the lock go, or that the holder is unknown where the
    label is gone, empty or unreadable, or names a process that has ended (a holder killed,
    or a lock some other tool took)."""
    label = common_dir / "verify-verdict.lock"
    fd = os.open(common_dir, os.O_RDONLY)
    held = False
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            try:
                with open(label, "rb") as f:
                    holder = json.loads(f.read(LOCK_HOLDER_READ))
            except (OSError, ValueError):
                holder = None
            named = (
                f"pid {holder['pid']}, `{holder.get('command', '?')}`, since {holder.get('since', '?')}"
                if isinstance(holder, dict) and _alive(holder.get("pid"))
                else "holder unknown (its label verify-verdict.lock is gone, empty or unreadable, "
                "or names a process that has ended)"
            )
            yield f"another command holds this clone's lock: {named}; run the same command again when that one has ended"
            return
        held = True
        label.write_text(json.dumps({"pid": os.getpid(), "command": command, "since": _now_utc()}), encoding="utf-8")
        yield None
    finally:
        try:
            if held:
                # A label left unemptied names an ended process, which `busy` reads as unknown.
                with suppress(OSError):
                    label.write_text("", encoding="utf-8")
        finally:
            os.close(fd)


def _alive(pid) -> bool:
    """Whether a process of that id runs now; signal 0 sends nothing, it only asks."""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True  # it runs, as another user
    except (OSError, OverflowError):
        return False
    return True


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
    read = receipt.get("read", [])
    if not isinstance(read, list) or not all(isinstance(path, str) for path in read):
        return None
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
        head=str(request.get("commitSnapshot") or request.get("head") or ""),
        read=tuple(read),
    )


def hold_cure(commit: str) -> str:
    """What completes the withdrawal of `commit` (INTERFACE.md section 4, a hold's `cure`)."""
    return (
        f"fetch the history (`origin-commit.py --commit {commit}`, which moves no ref, or "
        f"git fetch --unshallow origin in a shallow clone), "
        f"then run withdraw {commit} again and publish again each head it lists"
    )


def _pending_description(commit: str) -> str:
    """The description of a `pending` a hold of `commit` posts (INTERFACE.md section 4)."""
    c12 = commit[:12]
    return f"withdrawal of {c12} incomplete: fetch the history, run withdraw {c12} again, then publish"


# A hold's id: 64 random bits, which no two holds (of one clone or of two) share in any
# number of holds a repository sees.
HOLD_ID = re.compile(r"[0-9a-f]{16}")


# A hold's place: 64 bits of its digest, as many as its id has.
HOLD_PLACE_DIGITS = 16


def hold_target_url(repo: str, hold: dict) -> str | None:
    """The `target_url` of every `pending` a hold posts (INTERFACE.md section 4): its commit
    and its place, the one thing that says which clone's hold put it, since two clones may
    each hold one commit and post as one identity, and a copy of a clone carries its hold
    file. The place is the SHA-256 of the hold's id, its origin's machine label and its
    origin's git directory, one per line, as bytes (the path as the file system's), read
    from the hold file, so every `pending` of one hold carries one link wherever it was
    posted. None for a hold that names no id or no full origin."""
    origin = hold.get("origin") or {}
    if not hold.get("id") or not origin.get("machine"):
        return None
    lines = b"\n".join(
        (hold["id"].encode("utf-8"), origin["machine"].encode("utf-8"), os.fsencode(origin["git_dir"]))
    )
    place = hashlib.sha256(lines).hexdigest()[:HOLD_PLACE_DIGITS]
    return f"https://github.com/{repo}/commit/{hold['commit']}#verify-hold-{place}"


def _hold_is_here(hold: dict, here: dict) -> bool:
    """Whether a hold is the calling clone's to end, and its `pending`s its own (INTERFACE.md
    section 1, *Held* (iii)): it names an id, and its origin, the machine label and the real
    common git directory of the call that wrote it, is this call's (`here`, as a receipt's
    `origin` names a clone)."""
    return bool(hold["id"]) and here["machine"] is not None and hold["origin"] == here


def _hold_origin_question(hold: dict) -> str:
    """The question a hold of the named commit that is not this call's puts to the clone."""
    origin = hold["origin"] or {}
    return (
        f"whether the hold of {hold['commit'][:12]} standing here was written here: it was written in "
        f"{origin.get('git_dir') or 'unknown'} on machine {origin.get('machine') or 'unknown'}"
        + ("" if hold["id"] else ", and it names no id")
    )


def _hold_origin_cure(hold: dict) -> str:
    """The cure of a `withdraw` that is not at its commit's hold's origin (INTERFACE.md section
    1, *Held* (iii)): the same call where the hold was written."""
    origin = hold["origin"] or {}
    return (
        f"run withdraw {hold['commit']} in {origin.get('git_dir') or 'unknown'} "
        f"on machine {origin.get('machine') or 'unknown'}"
    )


def _released_description(commit: str, head: str) -> str:
    """The `pending` a whole withdrawal of `commit` puts over its own hold's on a head that is
    not this clone's to judge (INTERFACE.md section 1, *Held* (iii))."""
    return f"withdrawal of {commit[:12]} complete: publish {head[:12]} again where it was published"


def _receipt_ids(reviews_dir: Path) -> list[str]:
    """The id of every receipt file in the directory."""
    if not reviews_dir.is_dir():
        return []
    return [p.name[: -len(".receipt.json")] for p in sorted(reviews_dir.glob("*.receipt.json"))]


def _read_holds(reviews_dir: Path) -> list[dict]:
    """The standing holds, oldest first: each hold file as `{commit, id, origin, reason, at,
    reviews, unanswered}` (`id` empty where the file names none; `origin` `{machine, git_dir}`,
    `machine` None where the stopped call had no label, and None where the file names no git
    directory). A hold file that cannot be read holds every review the directory has now: a
    hold is never read as gone."""
    if not reviews_dir.is_dir():
        return []
    holds: list[dict] = []
    for path in sorted(reviews_dir.glob("*.hold.json")):
        commit = path.name[: -len(".hold.json")]
        data = _read_json(path) or {}
        reviews = data.get("reviews")
        if data.get("commit") != commit or not isinstance(reviews, list) or not all(
            isinstance(rid, str) for rid in reviews
        ):
            data = {"reason": "an unreadable hold file", "reviews": _receipt_ids(reviews_dir)}
        hold_id = data.get("id")
        origin = data.get("origin") if isinstance(data.get("origin"), dict) else {}
        machine, git_dir = origin.get("machine"), origin.get("git_dir")
        holds.append({
            "commit": commit,
            "id": hold_id if isinstance(hold_id, str) and HOLD_ID.fullmatch(hold_id) else "",
            "origin": (
                {"machine": machine if isinstance(machine, str) and machine else None, "git_dir": git_dir}
                if isinstance(git_dir, str) and git_dir
                else None
            ),
            "reason": data.get("reason") if isinstance(data.get("reason"), str) else "",
            "at": data.get("at") if isinstance(data.get("at"), str) else "",
            "reviews": list(data["reviews"]),
            "unanswered": data.get("unanswered") if isinstance(data.get("unanswered"), list) else [],
        })
    holds.sort(key=lambda h: (h["at"], h["commit"]))
    return holds


def standing_holds(common_dir: Path) -> list[dict]:
    """The clone's standing holds as every answer names them (INTERFACE.md section 4)."""
    return _public_holds(_read_holds(common_dir / "verify-reviews"))


def _public_holds(holds: list[dict]) -> list[dict]:
    """Holds as `_read_holds` reads them, in the shape every answer names them."""
    return [
        {"commit": h["commit"], "reason": h["reason"], "reviews": list(h["reviews"]), "cure": hold_cure(h["commit"])}
        for h in holds
    ]


def hold_lines(holds: list[dict]) -> list[str]:
    """One line per standing hold, at the head of every command's answer (§8, "Never silent")."""
    return [
        f"hold: the withdrawal of {h['commit']} is not complete ({h['reason']}); "
        f"held reviews: {', '.join(h['reviews']) or '-'}; cure: {h['cure']}"
        for h in holds
    ]


def _load_receipts(
    common_dir: Path,
    *,
    machine: str,
    skipped_origins: list[str] | None = None,
) -> dict[str, _Receipt]:
    """Load ended receipts made in this clone on this machine (§4 belief 2), every one of
    them: a receipt marked in this clone is `marked`, one a standing hold lists `held_by`
    that hold's commit. The one reader of marks and holds for the rule (§8)."""
    reviews_dir = common_dir / "verify-reviews"
    if not reviews_dir.is_dir():
        return {}
    holds = _read_holds(reviews_dir)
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
            loaded[rid] = replace(
                parsed,
                marked=(reviews_dir / f"{rid}.withdrawn.json").exists(),
                held_by=tuple(h["commit"] for h in holds if rid in h["reviews"]),
            )
    return loaded


def _as_if_unmarked(receipts: dict[str, _Receipt]) -> dict[str, _Receipt]:
    """The same receipts read as if none were marked or held: what a withdrawn commit rested on."""
    return {rid: replace(r, marked=False, held_by=()) for rid, r in receipts.items()}


def _without_holds(receipts: dict[str, _Receipt]) -> dict[str, _Receipt]:
    """The same receipts with their marks and without their holds."""
    return {rid: replace(r, held_by=()) for rid, r in receipts.items()}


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
    receipts: dict[str, _Receipt], start_tree: str, target_tree: str, *, every: bool = False,
    closed: frozenset[str] = frozenset(),
) -> list[str] | None:
    """Shortest valid read chain of receipt IDs from start_tree to target_tree, or None.
    With `every`, every link of any such chain: each receipt reached from start_tree that
    reaches a READY end on target_tree (§8, "What it marks").

    Each node is a receipt; a re-read joins where the link it re-reads joins, and the
    chain names both (`_reread_lineage`). The lineages are read over every receipt, the
    withdrawn ones included, and one that holds a withdrawn receipt joins no chain. Nor does a
    READY review that ends on a tree in `closed`: an open finding's (`_open_findings`).
    """
    if start_tree == target_tree:
        return []
    lineages: dict[str, list[str]] = {}
    for rid, r in receipts.items():
        lineage = _reread_lineage(receipts, r)
        is_closed = r.verdict == "READY" and r.tree in closed
        if not is_closed and not any(receipts[link].withdrawn for link in lineage):
            lineages[rid] = lineage
    queue: deque[tuple[str, list[str]]] = deque()
    visited: set[str] = set()
    follows: dict[str, list[str]] = {}  # each receipt reached, and those it follows (read with `every`)
    for rid in lineages:
        r = receipts[rid]
        if r.kind in ("full", "delta") and r.base == start_tree:
            visited.add(rid)
            queue.append((rid, lineages[rid]))
    while queue:
        prev_id, path = queue.popleft()
        prev = receipts[prev_id]
        if prev.verdict == "READY" and prev.tree == target_tree and not every:
            return path
        for rid in lineages:
            if rid in visited and not every:
                continue
            if any(_can_follow(prev, receipts[link]) for link in lineages[rid]):
                follows.setdefault(rid, []).append(prev_id)
                if rid not in visited:
                    visited.add(rid)
                    queue.append((rid, _dedup_preserve(path + lineages[rid])))
    if not every:
        return None
    on_a_chain: set[str] = set()
    back = [rid for rid in visited if receipts[rid].verdict == "READY" and receipts[rid].tree == target_tree]
    while back:
        rid = back.pop()
        if rid not in on_a_chain:
            on_a_chain.add(rid)
            back.extend(follows.get(rid, []))
    if not on_a_chain:
        return None
    return _dedup_preserve([link for rid in lineages if rid in on_a_chain for link in lineages[rid]])


def _open_findings(receipts: dict[str, _Receipt]) -> list[_Receipt]:
    """The reviews that ended NEEDS_FIX and that no READY re-read settled, newest first. Each
    closes the change it was shown to every way of coverage, whatever another review of that
    change ended (the orchestrator, 2026-12-23: a commit whose own later review found a fault
    was still covered by the earlier READY). Only this clone's reviews are known."""
    settled = {
        link
        for r in receipts.values() if r.verdict == "READY"
        for lineage in [_reread_lineage(receipts, r)] if not any(receipts[link].withdrawn for link in lineage)
        for link in lineage
    }
    return sorted(
        (
            r for r in receipts.values()
            if r.verdict == "NEEDS_FIX" and r.kind in ("full", "delta") and r.base is not None
            and not r.withdrawn and r.id not in settled
        ),
        key=lambda r: (r.ended, r.id), reverse=True,
    )


def _findings_on(
    sandbox: _Sandbox, receipts: dict[str, _Receipt], base: str, commit_tree: str
) -> list[_Receipt]:
    """The open findings on what `commit_tree` changes over `base`, newest first: those on the very
    contents of `commit_tree`, else those shown the same change (rule 4's comparison), or the last
    step of it: what the reviewed commit changed over where it left main is the whole change."""
    base_tree = sandbox.tree_of(base)
    if base_tree == commit_tree:
        return []
    findings = _open_findings(receipts)
    on = [r for r in findings if r.tree == commit_tree]
    if on or not findings:
        return on
    change = sandbox.changes(base_tree, commit_tree)
    _starts, ends = _trees_with(sandbox, change, [], [r.tree for r in findings])
    shown: list[tuple[_Receipt, str]] = []
    for r in findings:
        if r.tree in ends:
            shown.append((r, str(r.base)))
            try:
                left_main = sandbox.unique_merge_base(r.head, base)
                shown += [(r, sandbox.tree_of(left_main))] if left_main else []
            except Unanswered:
                pass  # the reviewed commit is gone from this clone: only the trees it was shown are left
    starts, _ends = _trees_with(sandbox, change, [start for _r, start in shown], ends)
    same = {r.id for r, start in shown if start in starts and sandbox.changes(start, r.tree) == change}
    return [r for r in findings if r.id in same]


def _findings_under(sandbox: _Sandbox, receipts: dict[str, _Receipt], head: str, base: str):
    """Each open finding on head's change, or on the change of the commit that head, a merge of
    main, was made from, with that commit: no other review is accepted while one is open."""
    at: str | None = head
    while at is not None:
        at_base = sandbox.unique_merge_base(at, base)
        if at_base is not None:
            for finding in _findings_on(sandbox, receipts, at_base, sandbox.tree_of(at)):
                yield at, finding
        parents = sandbox.parents_of(at)
        at = parents[0] if len(parents) == 2 else None


def _finding_reason(finding: _Receipt) -> str:
    return (
        f"review {finding.id} ended NEEDS_FIX on this change and no READY re-read settled it, so no "
        "other review of the change covers it"
    )


@dataclass(frozen=True)
class _Coverage:
    covered: bool
    rule: int | None
    how: str | None
    receipts: list[str]
    reason: str
    unanswered: tuple[str, ...] = ()  # what git did not answer: the judgement stopped there

    def to_public(self) -> dict:
        return {
            "covered": self.covered,
            "how": self.how,
            "receipts": list(self.receipts),
            "reason": self.reason,
        }


def _not_covered(reason: str) -> _Coverage:
    return _Coverage(covered=False, rule=None, how=None, receipts=[], reason=reason)


def _integration_reviews(receipts: dict[str, _Receipt], merged_tree: str, commit_tree: str) -> list[str]:
    """The READY integration reviews, not withdrawn, of a merge whose tree is `commit_tree`,
    each shown git's merge of its parents (`merged_tree`) against it (§4, rule 3). An integration
    review has no re-read: only one that ended after the last NEEDS_FIX on the merge settles it."""
    shown = [
        r for r in receipts.values()
        if r.kind == "integration" and not r.withdrawn and r.base == merged_tree and r.tree == commit_tree
    ]
    rejected = [r.ended for r in shown if r.verdict == "NEEDS_FIX"]
    return [r.id for r in shown if r.verdict == "READY" and all(_is_after(r.ended, at) for at in rejected)]


def _is_after(ended: str, other: str) -> bool:
    """Whether `ended` is later than `other`; a time that cannot be read is never later."""
    try:
        return datetime.fromisoformat(ended) > datetime.fromisoformat(other)
    except (ValueError, TypeError):
        return False


def _trees_with(
    sandbox: _Sandbox, change: dict[str, tuple[str, str, str, str]], starts: list[str], ends: list[str]
) -> tuple[list[str], list[str]]:
    """Which of `starts` and `ends` can be the two trees of `change`: a few of its files, each
    asked by its blob in one call, rule out most."""
    blobs = [(path, e) for path, e in change.items() if "\n" not in path and GITLINK_MODE not in e[:2]][:8]
    came = sandbox.holding(_dedup_preserve(ends), [(path, e[3] if e[1] != NO_MODE else None) for path, e in blobs])
    if not came:
        return [], []
    return sandbox.holding(
        _dedup_preserve(starts), [(path, e[2] if e[0] != NO_MODE else None) for path, e in blobs]
    ), came


def _same_change_chains(
    sandbox: _Sandbox, receipts: dict[str, _Receipt], base_tree: str, commit_tree: str, find_chain, every: bool,
    closed: frozenset[str] = frozenset(),
) -> list[list[str]]:
    """Rule 4: the read chains of the same change on another base (the owner, 2026-12-23): after a
    rebase, a squash or a new base no chain starts at this base's tree. One is the same change where
    it changed exactly the files this commit changes over its base, each with the same contents and
    the same mode before and after. So a file main changed, moved or removed since, a generated one
    too, is another change. Every other file a review of the chain recorded as read (`read`) must be
    in this commit as it was where the chain ended. What this clone cannot show is not the same."""
    change = sandbox.changes(base_tree, commit_tree)
    chains: list[list[str]] = []
    if not change:
        return chains
    links = [r for r in receipts.values() if r.kind in ("full", "delta") and r.base is not None and not r.withdrawn]
    starts, ends = _trees_with(
        sandbox, change, [str(r.base) for r in links], [r.tree for r in links if r.verdict == "READY"]
    )
    read_from: dict[str, set[str]] = {}
    for r in links:
        read_from.setdefault(r.tree, set()).add(str(r.base))
    for end in ends:
        # Only a tree some links lead from to this end can start a chain: thousands of pairs else.
        leads, back = {end}, [end]
        while back:
            back.extend(new := read_from.get(back.pop(), set()) - leads)
            leads |= new
        for start in starts:
            if start not in leads or (start, end) == (base_tree, commit_tree) or not find_chain(start, end):
                continue
            try:
                if sandbox.changes(start, end) != change:
                    continue
                # Only the reviews between the two trees can be in the chain.
                differs = {
                    path for path in {p for r in links if r.tree in leads for p in r.read}
                    if sandbox.entry(end, path) != sandbox.entry(commit_tree, path)
                }
            except Unanswered:
                continue
            chain = find_chain(start, end)
            if differs:
                # A review that read one of them is no link here; its lineage is still read.
                chain = _find_read_chain(
                    {rid: replace(r, marked=r.marked or not differs.isdisjoint(r.read)) for rid, r in receipts.items()},
                    start, end, every=every, closed=closed,
                )
            if chain:
                chains.append(chain)
                if not every:
                    return chains
    return chains


def _covers_at(
    sandbox: _Sandbox,
    receipts: dict[str, _Receipt],
    commit: str,
    base: str,
    memo: dict[tuple[str, str], _Coverage],
    in_progress: set[tuple[str, str]],
    chain_cache: dict[tuple[str, str], list[str] | None],
    *,
    every: bool = False,
    findings: bool = True,
) -> _Coverage:
    """Evaluate landing-v2.md §4 rules 1-3, and rule 4 (`_same_change_chains`), for (commit, base):
    the first way found answers.
    With `every`, each "there is" is read as "every": the traversal goes on past the first
    way, and the answer holds every review of every way, its every chain and integration
    review (§8, "What it marks"). `publish` stops at the first; `withdraw` takes them all.
    An open finding on the commit's change closes every way (`_open_findings`). With `every`, or
    without `findings`, the question is what a cover rests on, and no finding is asked for.

    The answer is a function of the commit, the base and the receipts, so it is remembered,
    with what git did not answer (`Unanswered`): the judgement stops at this commit, which in
    first mode is not covered and with `every` keeps the ways found, and the answer says what
    went unanswered (§8, "When it stops: a hold")."""
    key = (commit, base)
    if key in memo:
        return memo[key]
    if key in in_progress:
        return _not_covered("cycle in coverage recursion")

    findings = findings and not every
    closed = frozenset(r.tree for r in _open_findings(receipts)) if findings else frozenset()

    def find_chain(start_t: str, target_t: str) -> list[str] | None:
        ckey = (start_t, target_t)
        if ckey not in chain_cache:
            chain_cache[ckey] = _find_read_chain(receipts, start_t, target_t, every=every, closed=closed)
        return chain_cache[ckey]

    # With `every`: the ways found so far, and every review of them. In both modes: what git
    # did not answer, here or under it.
    ways: list[_Coverage] = []
    taken: list[str] = []
    unanswered: list[str] = []

    def found(cov: _Coverage) -> _Coverage | None:
        """A way: the answer, unless every way is asked for."""
        if not every:
            memo[key] = cov
            return cov
        ways.append(cov)
        taken.extend(rid for rid in cov.receipts if rid not in taken)
        return None

    def under(cov: _Coverage) -> _Coverage:
        """The answer for a commit under it, whose unanswered questions are this one's too."""
        unanswered.extend(part for part in cov.unanswered if part not in unanswered)
        return cov

    def no_further_way(res: _Coverage) -> _Coverage:
        """`res`, or with `every` the ways found and every review of them; remembered."""
        if every and ways:
            res = replace(
                ways[0], receipts=list(taken), reason=f"{len(ways)} way(s), the first: {ways[0].reason}"
            )
        res = replace(res, unanswered=tuple(unanswered))
        memo[key] = res
        return res

    in_progress.add(key)
    try:
        commit_tree = sandbox.tree_of(commit)
        base_tree = sandbox.tree_of(base)
        if not sandbox.is_ancestor(base, commit):
            return no_further_way(_not_covered(f"base {base} is not an ancestor of {commit}"))
        for finding in _findings_on(sandbox, receipts, base, commit_tree) if findings else []:
            return no_further_way(_not_covered(_finding_reason(finding)))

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
            answer = found(cov)
            if answer is not None:
                return answer

        # Rule 1b: X is a strict ancestor of commit that is covered, with base(X) == base(commit).
        ancestors = sandbox.ancestors_between(base, commit)
        empty_fallback: _Coverage | None = None
        for anc_commit, anc_tree in ancestors:
            if anc_commit == commit:
                continue
            chain = find_chain(anc_tree, commit_tree)
            if chain is None:
                continue
            try:
                # An ancestor git does not answer for is one way less, not the end of the
                # search: another may still cover the commit.
                anc_mb = sandbox.unique_merge_base(anc_commit, base)
                if anc_mb is None or sandbox.tree_of(anc_mb) != base_tree:
                    continue
            except Unanswered as exc:
                unanswered.append(f"at {anc_commit[:12]}: {exc}")
                continue
            cov_anc = under(
                _covers_at(sandbox, receipts, anc_commit, anc_mb, memo, in_progress, chain_cache, every=every, findings=findings)
            )
            if cov_anc.covered:
                if chain:
                    cov = _Coverage(
                        covered=True,
                        rule=1,
                        how="reviewed",
                        receipts=_dedup_preserve(cov_anc.receipts + chain),
                        reason=f"read chain from covered ancestor {anc_commit[:12]}: {', '.join(chain)}",
                    )
                    answer = found(cov)
                    if answer is not None:
                        return answer
                    continue
                same_tree = _Coverage(
                    covered=True,
                    rule=1,
                    how=cov_anc.how,
                    receipts=list(cov_anc.receipts),
                    reason=f"same tree and base as covered ancestor {anc_commit[:12]}",
                )
                if every:
                    found(same_tree)
                elif empty_fallback is None:
                    empty_fallback = same_tree

        if empty_fallback is not None:
            memo[key] = empty_fallback
            return empty_fallback

        # Rules 2 and 3: commit is a merge of exactly two parents, second on main, first
        # covered; tried only within the bound, a property of the commit and its base (§4).
        parents = sandbox.parents_of(commit)
        refusal: str | None = None
        if len(parents) == 2:
            merges = sum(1 for anc_commit, _t in ancestors if len(sandbox.parents_of(anc_commit)) == 2)
            if merges > MERGE_DEPTH:
                refusal = (
                    f"{merges} merges between base and commit, more than {MERGE_DEPTH}: "
                    "only a read chain covers it (rule 1)"
                )
        if refusal is None and len(parents) == 2:
            p1, p2 = parents
            if sandbox.is_ancestor(p2, base):
                p1_mb = sandbox.unique_merge_base(p1, base)
                if p1_mb is not None:
                    cov_p1 = under(
                        _covers_at(sandbox, receipts, p1, p1_mb, memo, in_progress, chain_cache, every=every, findings=findings)
                    )
                    if cov_p1.covered:
                        clean, merged_tree = sandbox.merge_two_parents(p1, p2)
                        if clean and merged_tree == commit_tree:
                            cov = _Coverage(
                                covered=True,
                                rule=2,
                                how="clean merge of main",
                                receipts=list(cov_p1.receipts),
                                reason=f"clean merge of main {p2[:12]} into covered {p1[:12]}",
                            )
                            answer = found(cov)
                            if answer is not None:
                                return answer
                        else:
                            for rid in _integration_reviews(receipts, merged_tree, commit_tree):
                                cov = _Coverage(
                                    covered=True,
                                    rule=3,
                                    how="reviewed integration",
                                    receipts=_dedup_preserve(cov_p1.receipts + [rid]),
                                    reason=f"integration receipt {rid} covers resolution of {p1[:12]} + {p2[:12]}",
                                )
                                answer = found(cov)
                                if answer is not None:
                                    return answer
                            refusal = (
                                f"rule 3: merge {commit[:12]} differs from git's clean merge of "
                                f"{p1[:12]} and {p2[:12]} and has no READY integration receipt"
                            )

        # Rule 4: the same change, read on another base.
        for chain in _same_change_chains(sandbox, receipts, base_tree, commit_tree, find_chain, every, closed):
            cov = _Coverage(
                covered=True,
                rule=4,
                how="same change reviewed",
                receipts=list(chain),
                reason=f"the same change, read on another base: {', '.join(chain)}",
            )
            answer = found(cov)
            if answer is not None:
                return answer
        if refusal is not None:
            return no_further_way(_not_covered(refusal))

        # Helpful diagnostic when a receipt ended on commit_tree from a different base tree.
        for rid, r in receipts.items():
            if (
                not r.withdrawn
                and r.verdict == "READY"
                and r.kind in ("full", "delta")
                and r.tree == commit_tree
                and r.base != base_tree
            ):
                return no_further_way(
                    _not_covered(
                        f"rule 1: receipt {rid} covers tree {commit_tree[:12]} from base "
                        f"{(r.base or '-')[:12]}, not base {base[:12]} (tree {base_tree[:12]}), "
                        "and what changed over that base is another change (rule 4)"
                    )
                )

        return no_further_way(
            _not_covered("rule 1: no read chain, clean merge of main, reviewed integration or same change read "
                         "on another base covers commit")
        )
    except Unanswered as exc:
        stop = f"at {commit[:12]}: {exc}"
        unanswered.append(stop)
        return no_further_way(_not_covered(stop))
    finally:
        in_progress.discard(key)


def _evaluate_covers(
    sandbox: _Sandbox, receipts: dict[str, _Receipt], commit: str, base: str, *, findings: bool = True
) -> _Coverage:
    return _covers_at(sandbox, receipts, commit, base, {}, set(), {}, findings=findings)


def _covered_if_ready(
    sandbox: _Sandbox, receipts: dict[str, _Receipt], request: dict, commit: str, base: str
) -> _Coverage:
    """The rule asked about a review not yet read (§4): is `commit` covered at `base` if the
    review `request` describes, in review-start's shape, ended READY? review-start asks it of
    its own review, and a refusal of each review it could name. The re-read of an open finding is
    accepted for settling it: what the commit needs after that, `publish` names next."""
    for _at, finding in _findings_under(sandbox, receipts, commit, base) if request.get("predecessor") else ():
        if (request["predecessor"], request.get("base"), request.get("tree")) == (finding.id, finding.base, finding.tree):
            return _Coverage(covered=True, rule=None, how="settles a finding", receipts=[finding.id], reason=None)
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
    line = sandbox.ancestors_between(base, head)

    # A re-read of an open finding: no other review is accepted while it is open.
    for at, finding in _findings_under(sandbox, receipts, head, base):
        yield (
            {"kind": "delta", "tree": finding.tree, "base": finding.base, "predecessor": finding.id},
            f"review-start --delta {finding.id}" + (flag if at == head else f" --commit {at}"),
            f"it re-reads review {finding.id}, which ended NEEDS_FIX on this change, with the author's "
            "answer to each finding",
        )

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
    if len(parents) == 2:
        clean, merged = sandbox.merge_two_parents(*parents)
        if not (clean and merged == tree):
            yield (
                {"kind": "integration", "tree": tree, "base": merged, "merge": head, "parents": list(parents)},
                f"review-start --integration --main {base}{flag}",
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
        cov = _covers_at(sandbox, receipts, anc_commit, anc_mb, memo, in_progress, chain_cache)
        if cov.covered:
            yield (
                {"kind": "delta", "tree": tree, "base": anc_tree},
                f"review-start --delta --from {anc_commit}{flag}",
                "the nearest covered commit under it",
            )
            break

    yield ({"kind": "full", "tree": tree, "base": base_tree}, f"review-start --full --main {base}{flag}", None)


def lacking_refusal(unanswered) -> str:
    """The refusal where this clone did not answer a question the judgement needs: it names no
    review, for none would cure it (INTERFACE section 1, *The cure holds*), but what went
    unanswered and the fetch that answers it. Only an answered "no" names a review."""
    return (
        f"no review would be accepted here: this clone lacks what the judgement needs "
        f"({'; '.join(unanswered)}); fetch it ({FETCH_BY_ID}), then run this again"
    )


def _cure(
    sandbox: _Sandbox,
    receipts: dict[str, _Receipt],
    head: str,
    base: str,
    *,
    named_commit: str | None,
) -> tuple[str, tuple[str, ...]]:
    """What a refusal of `head` at `base` says to do (§4, "A refusal names the cure"): the
    first of `_cure_candidates` the rule accepts, or why it accepts none; and what git did
    not answer on the way, each a question of the refusal (*An answer keeps its stop*).

    The command carries `--commit <named_commit>`: `publish` names H always, since without
    it review-start reads the working tree, which a changed or untracked file makes another
    tree than H's; review-start names its own `--commit` again, and none when it was asked
    about the working tree, which has no commit to name. A full or integration review names
    `--main <base>`, the base the rule judges at, so the review starts at that base whatever
    this clone's `origin/*` refs hold: no fetch that moves them is part of a cure.
    """
    flag = f" --commit {named_commit}" if named_commit else ""
    cov = _not_covered("no review was asked about")
    try:
        for request, command, note in _cure_candidates(sandbox, receipts, head, base, flag):
            cov = _covered_if_ready(sandbox, receipts, request, head, base)
            if cov.covered:
                return f"the review that would be accepted: `{command}`" + (f" ({note})" if note else ""), ()
            if cov.unanswered:
                return lacking_refusal(cov.unanswered), tuple(cov.unanswered)
    except Unanswered as exc:
        return lacking_refusal([str(exc)]), (str(exc),)
    # The last candidate is the full review: its reason is why no review is named.
    return f"no review would be accepted here ({cov.reason})", ()


NO_MAIN_CURE = (
    "name it: `origin-commit.py` prints origin's default branch, fetched by its id, and "
    "`review-start ... --main <that id>` takes it"
)


def main_of(clone: str, main: str | None) -> tuple[str | None, str | None]:
    """(the commit review-start takes as main, its name): `main` when given (`--main`, or
    origin's default branch as `review-start` read it now), else what this clone tracks as main (`origin/HEAD`, else `origin/main`), else
    (None, None)."""
    if main is not None:
        return main, f"main {main[:12]}"
    ref, tip, _ = GitPort.tracking_tip(clone)
    return tip, ref


def refusal_before_review(
    clone: str, sandbox: _Sandbox, machine: str | None, request: dict, head: str, main: str | None = None
) -> str | None:
    """review-start's question (§4): would a commit of the request's tree on `head` be covered
    if this review ended READY? None when it would; else the refusal, naming the cure.

    The receipts are this clone's plus this one; the base is taken as `--full` takes it, at
    `main` (`--main`) or the main this clone tracks. A question git does not answer raises
    `Unanswered`, which review-start refuses on.
    """
    if machine is None:
        return "missing machine identifier (/etc/machine-id or IOPlatformUUID); `publish` reads no receipts"
    tip, main_name = main_of(clone, main)
    if tip is None:
        return (
            "origin's default branch could not be read and this clone tracks no main (`origin/HEAD` "
            f"or `origin/main`), so the rule cannot be asked about this review at the base `publish` takes: {NO_MAIN_CURE}"
        )
    # A re-read shows the finding's own trees; the commit asked about is head's.
    tree = request.get("ofTree") or request.get("tree")
    commit = head if sandbox.tree_of(head) == tree else sandbox.make_commit(str(tree), [head])
    bases = sandbox.merge_bases(commit, tip)
    if not bases:
        return f"{head[:12]} and {main_name} have no merge base"
    if len(bases) > 1:
        return (
            f"{head[:12]} and {main_name} have {len(bases)} merge bases, and `publish` refuses a "
            "commit with more than one; merge in the commit `origin-commit.py` prints first"
        )
    receipts = _load_receipts(sandbox.common_dir, machine=machine)
    cov = _covered_if_ready(sandbox, receipts, request, commit, bases[0])
    if cov.covered:
        return None
    # The same `covers` as `publish` step 3: a hold in the way is named with its cure (§8).
    free = _covered_if_ready(sandbox, _without_holds(receipts), request, commit, bases[0])
    held = _holding(receipts, free.receipts) if free.covered else []
    cure, _ = _cure(  # review-start's refusal is its text, which names what git did not answer
        sandbox,
        receipts,
        commit,
        bases[0],
        named_commit=request.get("commitSnapshot"),
    )
    if held:
        return (
            f"a commit of this tree on {head[:12]} would be covered if this review ended READY only "
            f"with {_held_reviews_line(receipts, free.receipts, held[0])}: {hold_cure(held[0])}; or {cure}"
        )
    if cov.unanswered:
        return f"whether a commit of this tree on {head[:12]} would be covered is not answered here; " + (
            lacking_refusal(cov.unanswered)
        )
    return (
        f"a commit of this tree on {head[:12]} would not be covered if this review ended READY "
        f"({cov.reason}); {cure}"
    )


def _holding(receipts: dict[str, _Receipt], receipt_ids) -> list[str]:
    """The commits whose standing holds list a review among `receipt_ids`, in order."""
    return _dedup_preserve([c for rid in receipt_ids if rid in receipts for c in receipts[rid].held_by])


def _held_reviews_line(receipts: dict[str, _Receipt], receipt_ids, hold_commit: str) -> str:
    """Which reviews of a cover the hold of `hold_commit` holds, in words."""
    ids = [rid for rid in receipt_ids if rid in receipts and hold_commit in receipts[rid].held_by]
    return f"review(s) {', '.join(ids)} held by the withdrawal of {hold_commit}, which is not complete"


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
        try:
            paths = sandbox.diff_paths(r.tree, commit_tree)
        except Unanswered:
            continue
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
        return {**_not_covered("clone is not a git repository").to_public(), "holds": [],
                "unanswered": [_not_a_clone(clone, "it")]}

    resolved_machine = _resolve_machine(machine)
    if resolved_machine is None:
        out = _not_covered("missing machine identifier (/etc/machine-id or IOPlatformUUID); no receipts read").to_public()
        return {**out, "holds": standing_holds(common_dir), "unanswered": [_no_machine("it")]}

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
        return {**out, "holds": standing_holds(common_dir),
                "unanswered": [{"question": q, "cure": _fetch_cure("it")} for q in cov.unanswered]}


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

    status: str  # "ok" | "not_found" | "refused" | "unread" | "stopped" (git did not answer)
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

    outcome: str  # "published" | "ungoverned" | "refused" | "withdrawn" | "held" | "pending" | "unconfirmed" | "unread" | "busy"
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
    unanswered: tuple[dict, ...] = ()  # each question not answered, with its cure

    def to_answer(self) -> dict:
        return {
            "outcome": self.outcome,
            "posted": self.posted,
            "base": self.base,
            "bypass": self.governance.bypass if self.governance is not None else None,
            "how": self.how,
            "receipts": list(self.receipts),
            "reason": self.reason,
            "unanswered": list(self.unanswered),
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

    # A question git does not answer is no refusal of the commit: `withdraw` stops on it (§8).
    try:
        if not sandbox.is_ancestor(base, commit):
            return _BaseResolution(
                status="refused",
                reason=f"server merge base {base[:12]} is not an ancestor of {commit[:12]}",
            )
        local_count = len(sandbox.ancestors_between(base, commit))
    except Unanswered as exc:
        return _BaseResolution(status="stopped", base=base, reason=f"the base {base[:12]} GitHub names: {exc}")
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


RECOVERY_DESCRIPTION = "Review evidence missing after withdrawal. Fetch the history and publish again."


# How a clone that lacks history gets it without moving a ref every worktree of the clone
# shares (`origin-commit.py`): a `git fetch origin` would move every `origin/*`, and fails
# when another lane's fetch moves one of them at the same moment.
FETCH_BY_ID = (
    "`origin-commit.py` for origin's default branch and `origin-commit.py --commit <id>` for a "
    "commit named here, each fetched by its id; git fetch --unshallow origin in a shallow clone; "
    "a clone made with --filter needs one made without it"
)


def _fetch_cure(command: str) -> str:
    """The cure of a question this clone did not answer: the fetch, then the same command."""
    return f"fetch the history ({FETCH_BY_ID}), then run {command} again"


class _Asked:
    """The server as one call asks it: each request GitHub leaves unanswered is a question the
    call's answer names with `cure`, whatever its outcome (*An answer keeps its stop*)."""

    def __init__(self, server, cure: str):
        self._server, self._cure = server, cure
        self.questions: list[dict] = []

    def __getattr__(self, name: str):
        request = getattr(self._server, name)

        def asked(*args, **kwargs):
            try:
                return request(*args, **kwargs)
            except Exception as exc:
                if _is_error(exc, "Unread"):
                    self.questions.append({"question": f"GitHub's answer to {name}: {exc}", "cure": self._cure})
                raise

        return asked


@dataclass(frozen=True)
class _Claim:
    """What this clone shows of the one thing a `success` on a commit at a base claims
    (INTERFACE.md section 1, the invariant): the clone's reviews cover it there, none of them
    marked or held here."""

    state: str  # "shown" | "false" | "held" | "cannot" | "unshown"
    cov: _Coverage  # the judgement the state rests on: its way, or why there is none
    hold: str | None = None  # the hold whose `pending` it gets: "held", and "cannot" while one stands
    unanswered: tuple[str, ...] = ()  # what git did not answer


def _judge_claim(
    sandbox: _Sandbox, receipts: dict[str, _Receipt], holds: list[dict], commit: str, base: str
) -> _Claim:
    """`shown`: covered by a way with no review marked or held, whichever evaluation finds it
    (git may answer one evaluation and not an earlier one: the lock holds the plugin's
    commands, not git's). Where a mark or a hold stands: `held` when covered with the held
    reviews and not without them; `false` when one way covers it as if unmarked and the walk
    with the marks and holds is whole and finds no way; `cannot` when git did not answer what
    would tell, held up and never failed (*Cannot tell is `pending`*), the pending the oldest
    standing hold's (the first of `holds`): a call that cannot walk rules no held review out.
    `unshown`: not covered, and no mark or hold takes a way from it."""
    live = _evaluate_covers(sandbox, receipts, commit, base)
    if live.covered:
        return _Claim("shown", live)
    if not holds and not any(r.marked for r in receipts.values()):
        return _Claim("unshown", live, unanswered=live.unanswered)
    # What a mark or a hold took is asked of the evidence alone: an open finding is neither.
    if _evaluate_covers(sandbox, receipts, commit, base, findings=False).covered:
        # A finding is in the way, or git answered this evaluation and not the first: ask again.
        again = _evaluate_covers(sandbox, receipts, commit, base) if live.unanswered else live
        if again.covered:
            return _Claim("shown", again)
        if again.unanswered:
            return _Claim("cannot", again, holds[0]["commit"] if holds else None, again.unanswered)
        return _Claim("unshown", again)
    with_marks = _evaluate_covers(sandbox, _without_holds(receipts), commit, base, findings=False)
    if with_marks.covered:
        holding = _holding(receipts, with_marks.receipts)
        if not holding:
            return _Claim("shown", with_marks)
        # What the live walk did not get answered stays a question beside `held` (*An answer
        # keeps its stop*).
        return _Claim("held", with_marks, holding[0], live.unanswered)
    free = _evaluate_covers(sandbox, _as_if_unmarked(receipts), commit, base, findings=False)
    if free.covered and not with_marks.unanswered:
        return _Claim("false", free)
    unanswered = tuple(_dedup_preserve([*live.unanswered, *with_marks.unanswered, *free.unanswered]))
    if unanswered:
        return _Claim("cannot", live, holds[0]["commit"] if holds else None, unanswered)
    return _Claim("unshown", live)


def _put_over_success(
    head: str,
    state: str,
    description: str,
    server,
    *,
    confirmed: str,
    reason: str,
    how: str | None,
    receipts: tuple[str, ...],
    branch: str,
    open_head_prs: tuple[dict, ...],
    posted_before: bool,
    unanswered: tuple[dict, ...] = (),
    hold_url: str | None = None,
) -> _PublishResult:
    """Put a withdrawal's `failure`, or a hold's or a recovery's `pending`, over a `success`
    (landing-v2.md §5 steps 3, 4 and 6, §8) and read it back once: `confirmed` when it is the
    newest (`withdrawn` when a `failure` is). A `failure` the readback shows under the call's
    `pending` is final (*Final*) and is put back over it. `posted_before`: this call's own
    `success` was recorded already (step 6), so `posted` holds whatever happens here.
    `hold_url`: the `target_url` of a hold's `pending` (`hold_target_url`)."""

    def answer(outcome: str, posted: bool, why: str) -> _PublishResult:
        return _PublishResult(
            outcome=outcome,
            posted=posted,
            how=how,
            receipts=receipts,
            head=head,
            branch=branch,
            open_head_prs=open_head_prs,
            reason=f"{reason}; {why}",
            unanswered=unanswered,
        )

    try:
        server.post_status(head, state, description[:DESCRIPTION_LIMIT], target_url=hold_url)
    except Exception as exc:
        if _is_error(exc, "Refused") or _is_error(exc, "NotFound"):
            # Nothing was written: the `success` is still the newest.
            return answer("unconfirmed", posted_before, f"its {state} was not recorded: {exc}")
        if _is_error(exc, "Unread"):
            return answer("unconfirmed", True, f"posting its {state} failed: {exc}")
        raise
    try:
        restored = server.statuses(head)
    except Exception as exc:
        if _is_error(exc, "Unread"):
            return answer("unconfirmed", True, f"its {state} was posted, but the readback failed: {exc}")
        raise
    newest = (_newest_verdict_status(restored) or {}).get("state")
    if newest == "failure":
        return answer("withdrawn", True, f"its {state} was put over the success, and a failure is the newest")
    if state == "pending" and _has_verdict_failure(restored):
        return _put_over_success(
            head, "failure", _overwritten_failure_description(restored), server, confirmed="withdrawn",
            reason=f"{reason}; a failure stands under its pending, final for this commit", how=how,
            receipts=receipts, branch=branch, open_head_prs=open_head_prs, posted_before=True,
            unanswered=unanswered,
        )
    if newest == state:
        return answer(confirmed, True, f"its {state} was put over the success and confirmed")
    return answer("unconfirmed", True, f"the readback after posting its {state} did not show it")


def _final(
    head: str,
    statuses: list[dict],
    server,
    *,
    how: str | None,
    receipts: tuple[str, ...],
    branch: str | None,
    open_head_prs: tuple[dict, ...] = (),
    posted_before: bool = False,
    unanswered: tuple[dict, ...] = (),
) -> _PublishResult | None:
    """A `failure` among H's statuses is final for H (*Final*): `withdrawn` where it is the
    newest, else put back over what stands; None where no failure stands."""
    if not _has_verdict_failure(statuses):
        return None
    if (_newest_verdict_status(statuses) or {}).get("state") == "failure":
        return _PublishResult(
            outcome="withdrawn", posted=posted_before, how=how, receipts=receipts, head=head, branch=branch,
            open_head_prs=open_head_prs, reason="verify/verdict has a failure (withdrawn); final for this commit",
            unanswered=unanswered,
        )
    return _put_over_success(
        head, "failure", _overwritten_failure_description(statuses), server, confirmed="withdrawn",
        reason="a failure stands among its statuses, final for this commit", how=how, receipts=receipts,
        branch=branch or "", open_head_prs=open_head_prs, posted_before=posted_before, unanswered=unanswered,
    )


def _refused(server, **fields) -> _PublishResult:
    """A refusal of H, after the one read of H's statuses this call makes: a `failure` among
    them answers in its place (*Final*)."""
    refusal = _PublishResult(outcome="refused", **fields)
    try:
        statuses = server.statuses(refusal.head)
    except Exception as exc:
        if _is_error(exc, "Unread"):
            return replace(refusal, reason=f"{refusal.reason}; whether a failure stands on it was not read: {exc}")
        raise
    final = _final(refusal.head, statuses, server, how=refusal.how, receipts=refusal.receipts,
                   branch=refusal.branch, unanswered=refusal.unanswered)
    return final or refusal


def _correct(
    head: str,
    server,
    claim: _Claim,
    *,
    base: str,
    repo: str,
    common_dir: Path,
    receipts: dict[str, _Receipt],
    holds: list[dict],
    branch: str,
) -> _PublishResult:
    """§5 step 3 where a mark or a hold stands and the claim is not shown: a `failure` among
    H's statuses is final and is put back (*Final*); else the claim's correction goes over a
    `success` that is the newest: `failure` where it is false, the hold's `pending` where it
    needs a held review or cannot be told while a hold stands, the recovery's `pending` where
    it cannot be told without one. A `success` the gate cannot take (it names another base)
    claims nothing and owes none where the claim cannot be told: that refusal names the fetch."""
    cov = claim.cov
    unanswered = tuple({"question": q, "cure": _fetch_cure(f"publish {head}")} for q in claim.unanswered)

    def answer(outcome: str, reason: str) -> _PublishResult:
        return _PublishResult(outcome=outcome, how=cov.how, receipts=tuple(cov.receipts), head=head,
                              branch=branch, reason=reason, unanswered=unanswered)

    hold_url = None
    if claim.state == "false":
        state, confirmed, reason = "failure", "withdrawn", "a review this commit needs was withdrawn in this clone"
        description = _mark_description(common_dir, cov.receipts) or _withdrawal_description(reason)
    elif claim.hold is not None:
        state, confirmed, description = "pending", "held", _pending_description(claim.hold)
        hold_url = hold_target_url(repo, next(h for h in holds if h["commit"] == claim.hold))
        reason = (
            _held_reason(receipts, cov.receipts, claim.hold)
            if claim.state == "held"
            else f"{lacking_refusal(claim.unanswered)}; while the withdrawal of {claim.hold} is not complete, "
            f"its cover may need a review it holds: {hold_cure(claim.hold)}"
        )
    else:
        state, confirmed, description = "pending", "pending", RECOVERY_DESCRIPTION
        reason = lacking_refusal(claim.unanswered)
    try:
        statuses = server.statuses(head)
    except Exception as exc:
        if _is_error(exc, "Unread"):
            return answer("unread", f"{reason}; statuses failed: {exc}")
        raise
    final = _final(head, statuses, server, how=cov.how, receipts=tuple(cov.receipts), branch=branch,
                   unanswered=unanswered)
    if final is not None:
        return final
    newest = _newest_verdict_status(statuses) or {}
    if newest.get("state") == "success":
        if claim.state == "cannot" and verdict_base(newest.get("target_url"), repo, head) != base:
            return answer("refused", reason)
    elif newest.get("state") == "pending" and state == "pending":
        return answer(confirmed, f"{reason}; a pending stands already")
    else:
        return answer({"false": "withdrawn", "held": "held"}.get(claim.state, "refused"), reason)
    return _put_over_success(
        head, state, description, server, confirmed=confirmed, reason=reason, how=cov.how,
        receipts=tuple(cov.receipts), branch=branch, open_head_prs=(), posted_before=False,
        unanswered=unanswered, hold_url=hold_url,
    )


def _held_reason(receipts: dict[str, _Receipt], receipt_ids, hold_commit: str) -> str:
    """Why `publish` answers `held`, with the hold's cure (§5 step 3)."""
    return f"its cover needs {_held_reviews_line(receipts, receipt_ids, hold_commit)}: {hold_cure(hold_commit)}"


def _publish_core(
    clone: str,
    commit: str,
    server,
    *,
    machine: str | None = None,
) -> _PublishResult:
    """Run landing-v2.md §5 steps 1-6, holding the clone's lock (*One call at a time*)."""
    common_dir = GitPort.common_git_dir(clone)
    if common_dir is None:
        return _PublishResult(outcome="unread", reason="clone is not a git repository",
                              unanswered=(_not_a_clone(clone, "publish"),))
    with clone_lock(common_dir, f"publish {commit or 'HEAD'}") as busy:
        if busy is not None:
            return _PublishResult(outcome="busy", reason=busy)
        asked = _Asked(server, f"run publish {commit or 'HEAD'} again")
        res = _publish_locked(clone, common_dir, commit, asked, machine=machine)
        return replace(res, unanswered=(*res.unanswered, *asked.questions))


def _not_a_clone(clone: str, command: str) -> dict:
    """The question of a call made outside a clone, and its cure."""
    return {"question": f"the git directory of {clone}", "cure": f"run {command} in a clone of the repository"}


def _no_machine(command: str) -> dict:
    """The question of a call on a machine with no identifier, and its cure."""
    return {"question": "the machine identifier (/etc/machine-id or IOPlatformUUID)",
            "cure": f"give this machine one, then run {command} again"}


def _publish_locked(
    clone: str,
    common_dir: Path,
    commit: str,
    server,
    *,
    machine: str | None,
) -> _PublishResult:
    """§5 steps 1-6. The clone's reviews, marks and holds are read once, at the start: under
    the lock nothing changes them, so no step reads them again."""
    head = GitPort.resolve_commit(clone, commit) if commit else GitPort.resolve_head(clone)
    if not head or not _is_full_oid(head):
        return _PublishResult(outcome="refused", reason=f"invalid commit id: {commit!r}")

    resolved_machine = _resolve_machine(machine)
    if resolved_machine is None:
        return _refused(
            server,
            head=head,
            reason="missing machine identifier (/etc/machine-id or IOPlatformUUID); no receipts read",
            unanswered=(_no_machine(f"publish {head}"),),
        )
    skipped_origins: list[str] = []
    receipts = _load_receipts(common_dir, machine=resolved_machine, skipped_origins=skipped_origins)
    holds = _read_holds(common_dir / "verify-reviews")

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
        if base_res.status == "stopped" and base_res.base is not None and (
            holds or any(r.marked for r in receipts.values())
        ):
            cannot = _Claim(
                "cannot", _not_covered(base_res.reason), holds[0]["commit"] if holds else None, (base_res.reason,)
            )
            return _correct(head, server, cannot, base=base_res.base, repo=full_name, common_dir=common_dir,
                             receipts=receipts, holds=holds, branch=branch)
        if base_res.status in ("unread", "not_found"):
            # GitHub did not answer, or has no such commit: no statuses of it to read.
            return _PublishResult(
                outcome="unread" if base_res.status == "unread" else "refused",
                head=head,
                branch=branch,
                reason=base_res.reason,
                not_on_server=(base_res.status == "not_found"),
            )
        if base_res.status != "ok" or base_res.base is None:
            stopped = base_res.status == "stopped"
            return _refused(
                server,
                head=head,
                branch=branch,
                reason=lacking_refusal([base_res.reason]) if stopped else base_res.reason,
                unanswered=(
                    ({"question": base_res.reason, "cure": _fetch_cure(f"publish {head}")},) if stopped else ()
                ),
            )

        # Step 3: covers(R, H), with this clone's marks and holds (§5 step 3, §8).
        claim = _judge_claim(sandbox, receipts, holds, head, base_res.base)
        cov = claim.cov
        if claim.state in ("false", "held", "cannot"):
            return _correct(head, server, claim, base=base_res.base, repo=full_name, common_dir=common_dir,
                             receipts=receipts, holds=holds, branch=branch)
        if claim.state == "unshown":
            msg = cov.reason
            if skipped_origins:
                msg = f"{msg} (ignored receipts from other places: {', '.join(skipped_origins)})"
            if claim.unanswered:
                return _refused(
                    server,
                    head=head,
                    branch=branch,
                    reason=lacking_refusal(claim.unanswered),
                    unanswered=tuple(
                        {"question": q, "cure": _fetch_cure(f"publish {head}")} for q in claim.unanswered
                    ),
                )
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
                cure, questions = _cure(sandbox, receipts, head, base_res.base, named_commit=head)
            else:
                cure, questions = (
                    "no review would be accepted here (not the head of a branch of R: push the "
                    "branch to R, then `publish` again)"
                ), ()
            msg = f"{msg}; {cure}"
            nearest_id, nearest_paths = _nearest_receipt_diff(sandbox, receipts, sandbox.tree_of(head))
            return _refused(
                server,
                head=head,
                branch=branch,
                reason=msg,
                nearest_receipt_id=nearest_id,
                nearest_diff_paths=tuple(nearest_paths),
                unanswered=tuple({"question": q, "cure": _fetch_cure(f"publish {head}")} for q in questions),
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
        return _refused(
            server,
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

    def final(read: list[dict], *, posted_before: bool) -> _PublishResult | None:
        return _final(head, read, server, how=cov.how, receipts=cov_receipts, branch=branch,
                      open_head_prs=open_head_prs, posted_before=posted_before)

    before = final(statuses, posted_before=False)
    if before is not None:
        return before
    newest = _newest_verdict_status(statuses)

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

    if names_base(newest):
        # Published at this base already: a retry costs no write. A `pending` newest is no
        # verdict, so this never answers from a `success` under it.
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
            return result("unread", posted=False, reason=f"nothing was written: {exc}", unanswered=(
                {"question": f"the status GitHub refused on {head[:12]}: {exc}",
                 "cure": f"resolve what GitHub refused, then run publish {head} again"},))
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

    taken = final(after, posted_before=True)
    if taken is not None:
        return replace(taken, governance=governance)
    newest_after = _newest_verdict_status(after)
    if names_base(newest_after):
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
    return {**_publish_core(clone, commit, server, machine=machine).to_answer(), "holds": _holds_of(clone)}


def _holds_of(clone: str) -> list[dict]:
    """The clone's standing holds when a call ends, as every answer names them."""
    common_dir = GitPort.common_git_dir(clone)
    return standing_holds(common_dir) if common_dir is not None else []


# --- withdraw (§8) ----------------------------------------------------------------


@dataclass(frozen=True)
class _MarkCollection:
    kind: str  # "marked" | "no_changes" | "uncovered"
    receipt_ids: tuple[str, ...] = ()
    detail: str = ""
    unanswered: tuple[str, ...] = ()  # what git did not answer: the call stops (§8)


@dataclass(frozen=True)
class _ReadbackResult:
    error: str | None = None
    unconfirmed: tuple[str, ...] = ()
    commit_prior_pointer: str | None = None
    restored: tuple[str, ...] = ()
    refusals: tuple[str, ...] = ()  # GitHub refused a status put back over a success


def _receipts_to_mark(
    sandbox: _Sandbox, receipts: dict[str, _Receipt], skipped: list[str], commit: str, base: str
) -> _MarkCollection:
    """Every review of every way `commit` is covered at `base` in this clone (§8, "What it
    marks"): `covers` that does not stop at the first way, with every review read as if
    unmarked and unheld, this commit's or another's ("Run again after a cut, and in any
    order"); `skipped` names the receipts made elsewhere."""
    cov = _covers_at(sandbox, _as_if_unmarked(receipts), commit, base, {}, set(), {}, every=True)
    if not cov.covered:
        detail = f"commit {commit[:12]} has no covering receipt in this clone ({cov.reason})"
        if skipped:
            detail += f"; ignored receipts from other places: {', '.join(skipped)}"
        return _MarkCollection(kind="uncovered", detail=detail, unanswered=cov.unanswered)
    if not cov.receipts:
        return _MarkCollection(
            kind="no_changes",
            detail=f"commit {commit[:12]} is covered with no receipts (no changes from base)",
            unanswered=cov.unanswered,
        )
    return _MarkCollection(kind="marked", receipt_ids=tuple(cov.receipts), unanswered=cov.unanswered)


def _named_base(sandbox: _Sandbox, url: object, repo: str, head: str) -> tuple[str | None, str | None]:
    """The base a `success` on `head` names (§8): the one parser accepts its URL (§5 step 5)
    and that base is under `head` in this clone. (None, why) when git shows that base is not
    under `head`, which names no base; (None, None) when the URL names none. Where git does
    not answer whether it is under `head`, there is no answer: `Unanswered`."""
    named = verdict_base(url, repo, head)
    if named is None:
        return None, None
    if not sandbox.is_ancestor(named, head):
        return None, f"a success names base {named[:12]}, which is not an ancestor of {head[:12]}"
    return named, None


def _successes_naming(
    sandbox: _Sandbox, statuses: list[dict], repo: str, head: str
) -> Iterator[tuple[dict, str | None, str | None]]:
    """Each `success` on `head`, newest first, with the base it names and why it names
    none (`_named_base`, which may raise `Unanswered`)."""
    for status in statuses:
        if status.get("context") == CONTEXT and status.get("state") == "success":
            named, why = _named_base(sandbox, status.get("target_url"), repo, head)
            yield status, named, why


def _bases_judged_at(
    sandbox: _Sandbox, commit: str, current: _BaseResolution, statuses: list[dict], repo: str
) -> tuple[dict[str, list[str]], list[str], list[str]]:
    """The bases `withdraw` judges `commit` at (§8, "What it marks"), each with who named it,
    why any is left out, and what went unanswered: the one GitHub names now, then each one a
    `success` on it names, whoever posted it (an unpinned gate takes anyone's). After a merge
    back moved its merge base, the review a success rested on covers it only at the base that
    success names. Who named a base is printed, so a withdrawal widened by a success naming an
    older ancestor shows why (§14). A base that cannot be judged for want of an answer stops
    the call (*Held*)."""
    bases: dict[str, list[str]] = {}
    notes: list[str] = []
    unanswered: list[str] = []
    if current.status == "ok" and current.base is not None:
        bases[current.base] = ["the base GitHub names now"]
    elif current.status == "stopped":
        unanswered.append(current.reason)
    else:
        notes.append(f"not judged at the base GitHub names now ({current.reason})")
    for status in statuses:
        if status.get("context") != CONTEXT or status.get("state") != "success":
            continue
        try:
            named, why = _named_base(sandbox, status.get("target_url"), repo, commit)
        except Unanswered as exc:
            if str(exc) not in unanswered:
                unanswered.append(str(exc))
            continue
        if named is not None:
            who = f"a success from {status.get('creator') or 'a poster GitHub does not name'}"
            if who not in bases.setdefault(named, []):
                bases[named].append(who)
        elif why is not None and why not in notes:
            notes.append(why)
    return bases, notes, unanswered


def _judged_at_line(bases: dict[str, list[str]]) -> str:
    """Each base judged at and who named it, for the printed answer."""
    return "judged at " + ", ".join(f"{base[:12]} ({'; '.join(who)})" for base, who in bases.items())


@dataclass(frozen=True)
class _Observation:
    state: str | None
    url: str | None
    final: bool


def _observe(read, state=None, url=None):
    """History supersedes a list entry. Only success can name a base.
    An older failure is final even when this head otherwise needs no scan."""
    if read is not None:
        newest = _newest_verdict_status(read) or {}
        state = newest.get("state")
        # A history read always uses the complete success scan in judge.
        url = None
    return _Observation(state, url if state == "success" else None,
                        state == "failure" or (read is not None and _has_verdict_failure(read)))


def _pointer(statuses: list[dict]) -> str:
    """The pointer a head not judged here carries: its newest verify/verdict description."""
    newest = _newest_verdict_status(statuses)
    desc = newest.get("description") if newest is not None else ""
    return desc if isinstance(desc, str) else ""


def _refusal_note(head: str, exc: Exception) -> str:
    """A status GitHub answered and did not record: the commit's `success` stays its newest."""
    return f"{head[:12]} refused, nothing written, its success stays the newest: {exc}"


def _read_back(
    server,
    posted: list[tuple[str, str, str, str | None]],
    named_commit: str,
    need_prior_pointer: bool,
) -> _ReadbackResult:
    """Read back the newest verify/verdict on every commit the call posted on, as (commit,
    state, description, target_url), retrying up to WITHDRAW_POST_LIMIT posts in all, each
    re-post the status as it was posted.

    The newest must be `failure`, or after a `pending` `pending` or `failure`. A `success`
    found there is never judged: once the call has posted on a commit, no later read decides
    that a `success` on it may stand (§8, "What it reads back"; judging one made a false
    success, the read of dd87f70, F4). A re-post GitHub refuses is named in `refusals` and the
    readback goes on to the next commit; `unconfirmed` holds the commits whose status another
    poster's success followed every time."""
    unconfirmed: list[str] = []
    refusals: list[str] = []
    commit_prior_pointer: str | None = None
    errors = []
    restored = []
    for head_oid, state, description, url in posted:
        originally_pending = state == "pending"
        errors_before = len(errors)
        confirmed = refused = False
        stands = ("failure",) if state == "failure" else ("pending", "failure")
        for attempt in range(1, WITHDRAW_POST_LIMIT + 1):
            try:
                st_list = server.statuses(head_oid)
            except Exception as exc:
                if _is_error(exc, "Unread"):
                    errors.append(f"readback statuses({head_oid[:12]}) failed: {exc}")
                    break
                raise
            if head_oid == named_commit and need_prior_pointer and commit_prior_pointer is None:
                commit_prior_pointer = _prior_publish_description(st_list)
            if state == "pending" and _has_verdict_failure(st_list):
                state, description, url = "failure", _overwritten_failure_description(st_list), None
                stands = ("failure",)
            newest = _newest_verdict_status(st_list)
            if newest is not None and newest.get("state") in stands:
                confirmed = True
                break
            if attempt < WITHDRAW_POST_LIMIT:
                try:
                    server.post_status(head_oid, state, description, target_url=url)
                    if state == "failure" and originally_pending and head_oid not in restored:
                        restored.append(head_oid)
                except Exception as exc:
                    if _is_error(exc, "Unread"):
                        errors.append(f"retry post_status({state}) failed for {head_oid[:12]}: {exc}")
                        break
                    if _is_error(exc, "Refused"):
                        refusals.append(_refusal_note(head_oid, exc))
                        refused = True
                        break
                    if _is_error(exc, "NotFound"):
                        break
                    raise
        # A failed request is unread. A separate head's exhausted contest
        # must still be reported even if this readback was interrupted.
        if not confirmed and not refused and len(errors) == errors_before:
            unconfirmed.append(head_oid)
    return _ReadbackResult(
        error="; ".join(errors) or None,
        unconfirmed=tuple(unconfirmed),
        commit_prior_pointer=commit_prior_pointer,
        restored=tuple(restored),
        refusals=tuple(refusals),
    )


def _withdraw_answer(outcome: str, reason: str, holds: list[dict]) -> dict:
    """A `withdraw` answer (INTERFACE.md section 4), before the call wrote or judged anything."""
    return {
        "outcome": outcome,
        "marked": [],
        "failed": [],
        "pending": [],
        "kept": [],
        "not_judged": [],
        "republish": [],
        "released": [],
        "pointers": {},
        "reason": reason,
        "holds": _public_holds(holds),
        "unanswered": [],
    }


def withdraw(
    clone: str,
    commit: str,
    reason: str,
    server,
    *,
    machine: str | None = None,
) -> dict:
    """Run the landing-v2.md §8 withdrawal rule against `server`, holding the clone's lock
    (*One call at a time*)."""
    common_dir = GitPort.common_git_dir(clone)
    if common_dir is None:
        return {**_withdraw_answer("unread", "clone is not a git repository", []),
                "unanswered": [_not_a_clone(clone, f"withdraw {commit}")]}
    with clone_lock(common_dir, f"withdraw {commit}") as busy:
        if busy is not None:
            return _withdraw_answer("busy", busy, _read_holds(common_dir / "verify-reviews"))
        asked = _Asked(server, f"run withdraw {commit} again")
        answer = _withdraw_locked(common_dir, commit, reason, asked, machine=machine)
        return {**answer, "unanswered": [*answer["unanswered"], *asked.questions]}


def _withdraw_locked(
    common_dir: Path,
    commit: str,
    reason: str,
    server,
    *,
    machine: str | None,
) -> dict:
    """§8 steps 1-4. The clone's reviews, marks and holds are read once, at the start: under
    the lock only this call changes them, and it keeps what it writes in memory."""
    reviews_dir = common_dir / "verify-reviews"
    holds = _read_holds(reviews_dir)
    held_reviews = _receipt_ids(reviews_dir)
    any_mark = reviews_dir.is_dir() and any(reviews_dir.glob("*.withdrawn.json"))
    resolved_machine = _resolve_machine(machine)
    # Where this call runs, as a receipt's `origin` names a clone; a hold it writes names it.
    here = {"machine": resolved_machine, "git_dir": os.path.realpath(str(common_dir))}
    skipped: list[str] = []
    receipts = (
        _load_receipts(common_dir, machine=resolved_machine, skipped_origins=skipped)
        if resolved_machine is not None
        else {}
    )
    judged_at = ""  # the bases the commit was judged at and who named each, once judged
    # What the call wrote and found, named in every answer (INTERFACE.md section 4).
    failed: list[str] = []
    marked_written: list[str] = []
    pending: list[str] = []
    kept: list[str] = []
    not_judged: list[str] = []
    republish: list[str] = []
    released: list[str] = []
    pointers: dict[str, str] = {}
    questions: list[dict] = []  # each question the call did not get answered, with its cure

    def reply(outcome: str, msg: str = "") -> dict:
        return {
            **_withdraw_answer(outcome, "; ".join(part for part in (msg, judged_at) if part), holds),
            "marked": list(marked_written),
            "failed": list(failed),
            "pending": list(pending),
            "kept": list(kept),
            "not_judged": list(not_judged),
            "republish": list(republish),
            "released": list(released),
            "pointers": dict(pointers),
            "unanswered": list(questions),
        }

    if not _is_full_oid(commit):
        return reply("refused", f"invalid commit id: {commit!r}")
    fail_desc = _withdrawal_description(reason)

    # Step 1 (What it posts first): post failure on the named commit before any mark.
    try:
        server.post_status(commit, "failure", fail_desc)
    except Exception as exc:
        if _is_error(exc, "NotFound"):
            return reply("refused", f"commit {commit} not found on server")
        if _is_error(exc, "Refused"):
            questions.append({"question": f"the failure GitHub refused on {commit[:12]}: {exc}",
                              "cure": f"resolve what GitHub refused, then run withdraw {commit} again"})
            return reply("unread", f"nothing was written: {exc}")
        if _is_error(exc, "Unread"):
            return reply("unread", f"post_status(failure) failed for {commit[:12]}: {exc}")
        raise
    failed.append(commit)

    # Step 2 (What it marks): every receipt `commit`'s coverage rests on in this clone. Every
    # question its judgement puts after the first post is answered, or the call stops (§8,
    # "When it stops: a hold").
    unanswered: list[str] = []
    server_unread = ""  # the server did not answer a read of the judgement: `unread`
    pointer_owed = True  # nothing marked: the answer carries the commit's review pointer
    no_mark_detail = ""
    base_notes: list[str] = []  # bases a success names that name nothing here, and why
    to_mark: list[str] = []
    to_fail: list[str] = []
    to_pend: list[tuple[str, str | None]] = []  # (head, the hold whose pending it gets, or none)
    to_release: list[str] = []  # heads whose `pending` from this call's own hold it replaces
    errors: list[str] = []  # the requests of step 3 and the readback that failed

    with _Sandbox(common_dir) as sandbox:
        branch: str | None = None
        repo: str | None = None
        try:
            in_clone = resolved_machine is not None and sandbox.is_commit(commit)
        except Unanswered as exc:
            unanswered.append(str(exc))
            in_clone = False
        if resolved_machine is None:
            no_mark_detail = "missing machine identifier (/etc/machine-id or IOPlatformUUID); no receipts read"
            unanswered.append("the machine identifier (/etc/machine-id or IOPlatformUUID)")
        elif not in_clone:
            no_mark_detail = f"commit {commit[:12]} is not in this clone; review is elsewhere"
            if not unanswered:
                unanswered.append(f"commit {commit[:12]}, which is not in this clone")
        else:
            statuses: list[dict] = []
            base_res = _BaseResolution(status="unread")
            try:
                branch = server.default_branch()
                base_res = _resolve_base_with_server(sandbox, branch, commit, server)
                if base_res.status == "unread":
                    server_unread = base_res.reason
                else:
                    repo = server.full_name()
                    statuses = server.statuses(commit)
            except Exception as exc:
                if not _is_error(exc, "Unread"):
                    raise
                server_unread = f"reading the bases its successes name failed: {exc}"
            if server_unread:
                unanswered.append(f"the server ({server_unread})")
            else:
                assert repo is not None
                bases, base_notes, stops = _bases_judged_at(sandbox, commit, base_res, statuses, repo)
                unanswered.extend(stops)
                if bases:
                    judged_at = _judged_at_line(bases)
                # The union over those bases of every review of every way it is covered,
                # each computed as if no review were marked or held; uncovered only where no
                # base covers it.
                details: list[str] = []
                kinds: set[str] = set()
                for base in bases:
                    mc = _receipts_to_mark(sandbox, receipts, skipped, commit, base)
                    unanswered.extend(f"at base {base[:12]}, {part}" for part in mc.unanswered)
                    if mc.kind == "marked":
                        to_mark.extend(rid for rid in mc.receipt_ids if rid not in to_mark)
                    else:
                        kinds.add(mc.kind)
                        details.append(mc.detail if len(bases) == 1 else f"at base {base[:12]}: {mc.detail}")
                if not to_mark:
                    no_mark_detail = "; ".join([*details, *base_notes]) + ("" if bases else "; review is unmarked")
                    # None is owed only where the commit has no changes from every base it
                    # was judged at: there it needed no review.
                    pointer_owed = kinds != {"no_changes"}
        if not server_unread:  # the server's question is its request's own (`_Asked`)
            questions.extend({"question": q, "cure": hold_cure(commit)} for q in unanswered)

        # In this order: the hold of a stopped call, its marks, its corrections, and only in a
        # whole call whose every correction was confirmed the removal of this commit's hold,
        # its last write, so that a run after a cut still finds the hold that put its
        # `pending` (*Held* (iii)). A clone with no review holds none.
        hold_path = reviews_dir / f"{commit}.hold.json"
        # This call's own hold: the hold of this commit standing in this clone as the call
        # read it, never a description, which another clone's hold of it may have put. One
        # written at another origin, or naming no id or no full origin, is a question of this
        # clone that no call here answers: the call stops, ends no hold and takes none of its
        # `pending`s as its own, and its cure is the call at the origin (*Held* (iii)).
        own_hold = next((h for h in holds if h["commit"] == commit), None)
        off_origin = own_hold is not None and not _hold_is_here(own_hold, here)
        if off_origin:
            unanswered.append(_hold_origin_question(own_hold))
            questions.append({"question": unanswered[-1], "cure": _hold_origin_cure(own_hold)})
        stopped = bool(unanswered) and (bool(held_reviews) or own_hold is not None)
        if stopped and own_hold is None:
            written = {"commit": commit, "id": secrets.token_hex(8), "origin": dict(here), "reason": reason,
                       "at": _now_utc(), "reviews": held_reviews, "unanswered": unanswered}
            _write_marker(hold_path, written)
            holds.append(written)
        # Every receipt this withdrawal marks, its markers written by an earlier run of it
        # included; only a missing marker is written.
        timestamp = _now_utc()
        for rid in to_mark:
            _write_marker(
                reviews_dir / f"{rid}.withdrawn.json",
                {"id": rid, "reason": reason, "at": timestamp, "commit": commit},
            )
            marked_written.append(rid)
        # A whole call judges the heads against the holds of other commits; its own stands in
        # the clone until its last write, and in the answer wherever the call ends short.
        ends_hold = not unanswered and own_hold is not None
        own_at = holds.index(own_hold) if ends_hold else 0
        if ends_hold:
            holds.remove(own_hold)
        # The receipts as this call judges them: its marks, and the holds of other commits.
        receipts = {
            rid: replace(
                r,
                marked=r.marked or rid in to_mark,
                held_by=tuple(h["commit"] for h in holds if rid in h["reviews"]),
            )
            for rid, r in receipts.items()
        }

        # Step 3 (What it reaches, §8): every green open head while this clone holds ANY mark
        # or hold (not only this call's, and the hold this call removed), and in a whole call
        # every head whose newest is `pending` while it holds a review, each judged as the call
        # last read it (*One observation per head*), so a second withdraw completes an
        # interrupted one.
        scan_green = any_mark or bool(marked_written) or bool(holds) or ends_hold
        if scan_green or held_reviews:
            try:
                if branch is None:
                    branch = server.default_branch()
                open_prs = server.open_heads()
            except Exception as exc:
                if not _is_error(exc, "Unread"):
                    raise
                errors.append(f"reading the open heads failed: {exc}")
                open_prs = []  # the named commit's readback still runs

            # Each green head, with the URL of the success that makes it green and the head's
            # statuses where this call has read them; in a whole call, each head a `pending`
            # holds up, judged as a green one is (*Held* (iii)).
            work: list[tuple[str, str | None, list[dict] | None, str]] = []
            seen_heads: set[str] = {commit}
            for entry in open_prs:
                head_oid, listed = entry.get("head"), entry.get("commit")
                if not _is_full_oid(head_oid):
                    errors.append(f"open_heads answered pull request #{entry.get('number')} without its head")
                    questions.append({"question": errors[-1], "cure": f"run withdraw {commit} again"})
                    continue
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
                        if _is_error(exc, "Unread"):
                            errors.append(f"statuses failed for open head {head_oid[:12]}: {exc}")
                            continue
                        raise
                observation = _observe(read, verdict, url)
                if observation.final:
                    seen_heads.add(head_oid)
                    if observation.state != "failure":
                        to_fail.append(head_oid)
                elif (observation.state == "success" and scan_green) or (observation.state == "pending" and not stopped):
                    seen_heads.add(head_oid)
                    work.append((head_oid, observation.url, read, observation.state))

            if work and repo is None:
                try:
                    repo = server.full_name()
                except Exception as exc:
                    if not _is_error(exc, "Unread"):
                        raise
                    errors.append(f"full_name failed: {exc}")
                    work.clear()
            def judge(head_oid: str, url: str | None, read: list[dict] | None):
                """How a head stands here, as the call last read it: ("kept" | "failure" |
                "held" | "cannot" | "not_judged" | "absent", the hold whose `pending` it gets,
                read, what git did not answer), or ("unread", why, read, ())."""
                if read is not None and _observe(read).final:
                    return "failure", None, read, ()
                cannot_hold = holds[0]["commit"] if holds else None
                try:
                    if not sandbox.is_commit(head_oid):
                        return "absent", None, read, ()
                    # A success is true or false at the base it names: the head is judged at
                    # the base named by the newest success on it that names one. A success
                    # that names none (from before 1.23.0, a poster without a URL, or a base
                    # not under the head) is passed over, being no verdict a gate can take:
                    # another poster's without a URL, over a failure this call posted, would
                    # otherwise move the base a run after a cut judges at. The list gives the
                    # newest status only, so a head whose newest success names none costs one
                    # read.
                    assert repo is not None
                    base, _why = _named_base(sandbox, url, repo, head_oid)
                    if base is None:
                        if read is None:
                            try:
                                read = server.statuses(head_oid)
                            except Exception as exc:
                                if _is_error(exc, "Unread"):
                                    return "unread", f"statuses failed for open head {head_oid[:12]}: {exc}", read, ()
                                raise
                            if _observe(read).final:
                                return "failure", None, read, ()
                        base = next(
                            (named for _s, named, _w in _successes_naming(sandbox, read, repo, head_oid) if named),
                            None,
                        )
                    if base is None:
                        # No success on it names a base: judged at the base GitHub names now.
                        assert branch is not None
                        h_res = _resolve_base_with_server(sandbox, branch, head_oid, server)
                        if h_res.status == "unread":
                            return "unread", f"compare failed for open head {head_oid[:12]}", read, ()
                        if h_res.status == "stopped":
                            return "cannot", cannot_hold, read, (h_res.reason,)
                        if h_res.status != "ok" or h_res.base is None:
                            return "not_judged", None, read, ()
                        base = h_res.base
                except Unanswered as exc:
                    return "cannot", cannot_hold, read, (str(exc),)
                if resolved_machine is None:
                    return "cannot", cannot_hold, read, ()
                claim = _judge_claim(sandbox, receipts, holds, head_oid, base)
                how = {"shown": "kept", "false": "failure", "unshown": "not_judged"}.get(claim.state, claim.state)
                return how, claim.hold, read, claim.unanswered

            def not_judged_here(head_oid: str, read: list[dict] | None) -> None:
                """A head not judged carries its pointer, from statuses this call read."""
                not_judged.append(head_oid)
                if read is not None:
                    pointers[head_oid] = _pointer(read)

            # A whole call ends its own hold: the `pending` that hold put on a head, which its
            # `target_url` names by the hold's place (another clone's hold of this commit posts
            # the same description), is replaced where this clone does not judge the head again
            # (*Held* (iii)).
            own_url = hold_target_url(repo, own_hold) if ends_hold and repo and own_hold else None

            for head_oid, url, read, state in work:
                how, hold, read, stops = judge(head_oid, url, read)
                if read is None and (
                    (how in ("not_judged", "absent") and state == "success")
                    or (own_url and state == "pending" and how in ("not_judged", "absent", "held", "cannot"))
                ):
                    # Its pointer, or whose `pending` it carries, comes from its own statuses,
                    # the call's last read of it, which it is judged from.
                    try:
                        read = server.statuses(head_oid)
                    except Exception as exc:
                        if not _is_error(exc, "Unread"):
                            raise
                        errors.append(f"statuses({head_oid[:12]}) failed while reading its pointer: {exc}")
                        if state == "success":
                            not_judged.append(head_oid)
                        continue
                    how, hold, read, stops = judge(head_oid, None, read)
                state = _observe(read, state, url).state
                if how == "unread":
                    errors.append(str(hold))
                    if state == "success" and holds:
                        # A green head it holds and cannot judge, while a hold stands (*Held* (ii)).
                        to_pend.append((head_oid, holds[0]["commit"]))
                    continue
                # What git did not answer about the head: an object the clone lacks, which the
                # fetch brings, whatever hold's `pending` the head gets (that hold is named in
                # `holds` with its own cure; *An answer keeps its stop*).
                cure = _fetch_cure(f"publish {head_oid}")
                questions.extend({"question": f"at open head {head_oid[:12]}, {q}", "cure": cure} for q in stops)
                if how == "failure":
                    if state != "failure":
                        to_fail.append(head_oid)
                elif state not in ("pending", "success"):
                    not_judged_here(head_oid, read)
                elif how == "kept":
                    (republish if state == "pending" else kept).append(head_oid)
                elif state == "pending" and own_url and (_newest_verdict_status(read or []) or {}).get(
                    "target_url"
                ) == own_url:
                    # The `pending` names a withdrawal that is complete. A standing hold that
                    # holds the head up, or may (the clone cannot tell it while that hold
                    # stands: `cannot`, the oldest), gives its own, whose cure brings the head
                    # back to a whole call; a head whose commit is absent, or that it cannot
                    # walk whole while no other hold stands, gets the fetch's (*Cannot tell is
                    # `pending`*); one it walked whole and does not cover is not its own, and
                    # is released, to be published again where it was.
                    if how in ("held", "cannot") and hold is not None:
                        to_pend.append((head_oid, hold))
                    elif how in ("cannot", "absent") or stops:
                        to_pend.append((head_oid, None))
                        if how == "absent":
                            questions.append({"question": f"at open head {head_oid[:12]}, commit {head_oid[:12]} "
                                              "is not in this clone", "cure": cure})
                    else:
                        to_release.append(head_oid)
                elif how in ("held", "cannot"):
                    if state == "success":
                        to_pend.append((head_oid, hold))
                elif state == "success":
                    not_judged_here(head_oid, read)

    # A status GitHub refuses on an open head ends nothing (INTERFACE §4, `Refused`): that
    # head is named, keeps its success and stays out of `failed` and `pending`; the other
    # heads, the pointers and the readback still run, and the answer is `unconfirmed`.
    refusals: list[str] = []

    def hold_pending(c: str | None) -> tuple[str, str | None]:
        """The `pending` the hold of `c` in this clone posts, with its `target_url`; the
        fetch's, with none, where no hold gives it."""
        if c is None:
            return RECOVERY_DESCRIPTION, None
        assert repo is not None  # a head is judged only once the repository is named
        return _pending_description(c), hold_target_url(repo, next(h for h in holds if h["commit"] == c))

    # Each (commit, state, description, target_url) the call posted.
    posted: list[tuple[str, str, str, str | None]] = [(commit, "failure", fail_desc, None)]
    for head_oid, state, description, url, into in [
        *((h, "failure", fail_desc, None, failed) for h in to_fail),
        *((h, "pending", *hold_pending(c), pending) for h, c in to_pend),
        *((h, "pending", _released_description(commit, h), None, released) for h in to_release),
    ]:
        try:
            server.post_status(head_oid, state, description, target_url=url)
        except Exception as exc:
            if _is_error(exc, "NotFound"):
                not_judged.append(head_oid)
                continue
            if _is_error(exc, "Refused"):
                refusals.append(_refusal_note(head_oid, exc))
                continue
            if _is_error(exc, "Unread"):
                errors.append(f"post_status({state}) failed for {head_oid[:12]}: {exc}")
                continue
            raise
        into.append(head_oid)
        posted.append((head_oid, state, description, url))

    # Step 4 (What it reads back): `failure` (or `pending`) is the newest verify/verdict on
    # every commit the call posted on.
    rb = _read_back(server, posted, commit, need_prior_pointer=(not marked_written))
    failed.extend(rb.restored)
    if rb.error is not None:
        errors.append(rb.error)
    # The call's last write: its own hold ends only where every correction was confirmed.
    # Otherwise it stands, and the answer, `unconfirmed` or `unread` (they come before
    # `incomplete`), names it and the posts not confirmed (*Held* (iii)).
    hold_stands: list[str] = []
    if ends_hold and (rb.unconfirmed or refusals or rb.refusals or errors):
        holds.insert(own_at, own_hold)
        hold_stands.append(f"its hold stands until every correction is confirmed: run withdraw {commit} again")
    elif ends_hold:
        hold_path.unlink(missing_ok=True)
    if rb.unconfirmed or refusals or rb.refusals:
        superseded = (
            [f"readback did not show it on: {', '.join(h[:12] for h in rb.unconfirmed)}"]
            if rb.unconfirmed
            else []
        )
        return reply("unconfirmed", "; ".join([*superseded, *refusals, *rb.refusals, *hold_stands]))
    if errors:
        return reply("unread", "; ".join([*errors, *hold_stands]))
    if server_unread:
        return reply("unread", server_unread)

    summary = (
        f"marked {len(marked_written)} receipt(s), failed {len(failed)} commit(s)"
        + (f", pending {len(pending)} head(s)" if pending else "")
    )
    if stopped:
        cure = _hold_origin_cure(own_hold) if off_origin else hold_cure(commit)
        return reply("incomplete", "; ".join([summary, f"not answered: {'; '.join(unanswered)}", f"cure: {cure}"]))

    completed = (["its hold is removed"] if ends_hold else []) + (
        [f"publish again: {', '.join(republish) or '-'}"] if ends_hold or republish else []
    )
    if not marked_written:
        msg = no_mark_detail
        if pointer_owed and rb.commit_prior_pointer:
            msg = f"{msg}; review pointer: {rb.commit_prior_pointer}"
        if len(failed) > 1:
            msg = f"{msg}; completed earlier withdrawal on {len(failed) - 1} open head(s)"
        return reply("withdrawn", "; ".join([msg, *completed]))

    return reply("withdrawn", "; ".join([summary, *base_notes, *completed]))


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
    return repo, GitHubServer(repo, urlopen=urlopen, credentials=lambda: TokenPort.resolve(
        repo, verdict_app_path=verdict_app_path, urlopen=urlopen)), None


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
    """CLI publish: steps 1-7 with landing-v2.md §5 exit codes (0, 2, 3, 4, 5, 6, 7 for
    `held`, 8 for `pending`, 9 for `busy`); each standing hold is named first (§8, "Never
    silent"), and each question the call did not get answered last, with its cure."""
    if server is None:
        repo, server, err = _build_real_server(
            clone, verdict_app_path=verdict_app_path, urlopen=urlopen
        )
        if err or server is None or repo is None:
            return 2, hold_lines(_holds_of(clone)) + [f"verdict=unread reason={err}"]
    else:
        repo = repo or getattr(server, "repo", None) or parse_github_repo(GitPort.origin_url(clone)) or "unknown/repo"

    res = _publish_core(clone, commit or "", server, machine=machine)
    code, lines = _publish_report(res, clone, commit, repo, getattr(server, "queue_on", None))
    return code, hold_lines(_holds_of(clone)) + lines + unanswered_lines(res.unanswered)


def unanswered_lines(unanswered) -> list[str]:
    """One line per question a call did not get answered, with its cure (INTERFACE.md section
    1, *An answer keeps its stop*)."""
    return [f"unanswered: {u['question']}; cure: {u['cure']}" for u in unanswered]


def _publish_report(
    res: _PublishResult, clone: str, commit: str | None, repo: str, queue_on=None
) -> tuple[int, list[str]]:
    """Step 7: the exit code and the lines of one `publish` answer. A merge line for a branch whose
    rules ask for a queue is printed only when `queue_on` says that queue is on."""
    if res.outcome in ("published", "ungoverned"):
        # Step 7, reporting only: from step 4's read of the rules.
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
        if not rules.queue and queued_repos.requires_queue(repo):
            return 10, [*lines, f"queue=gone: {queued_repos.gone(repo, str(res.branch))}"]
        landing = [pr["number"] for pr in res.open_head_prs if pr.get("base") == res.branch and pr.get("number")]
        if landing and rules.queue and queue_on is not None:
            stop = queued_repos.off(repo, str(res.branch), queue_on(str(res.branch)))
            if stop:
                return 10, [*lines, f"queue=off: {stop}"]
        for number in landing:
            lines.append(f"merge: gh pr merge {number} -R {repo} --squash --match-head-commit {res.head}")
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

    if res.outcome == "held":
        return 7, [f"verdict=held repo={repo} commit={res.head or commit or 'HEAD'} reason={res.reason}"]

    if res.outcome == "pending":
        return 8, [f"verdict=pending repo={repo} commit={res.head or commit or 'HEAD'} reason={res.reason}"]

    if res.outcome == "busy":
        return 9, [f"verdict=busy repo={repo} commit={res.head or commit or 'HEAD'} reason={res.reason}"]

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
    """CLI withdraw: landing-v2.md §8 with exit codes (0, 2, 3, 5, 7 for `incomplete`, 9 for
    `busy`); each standing hold is named first (§8, "Never silent"), and each question the
    call did not get answered last, with its cure."""
    if not reason or not reason.strip():
        return 2, hold_lines(_holds_of(clone)) + ["refused: --reason must be non-empty"]
    oid = commit_rev if _is_full_oid(commit_rev) else GitPort.resolve_commit(clone, commit_rev)
    if not oid:
        return 3, hold_lines(_holds_of(clone)) + [
            f"withdraw=refused commit={commit_rev} reason=invalid or unknown commit id: "
            f"fetch it first (`origin-commit.py --commit <its full id>`)"
        ]

    if server is None:
        repo, server, err = _build_real_server(
            clone, verdict_app_path=verdict_app_path, urlopen=urlopen
        )
        if err or server is None or repo is None:
            return 2, hold_lines(_holds_of(clone)) + [f"withdraw=unread commit={oid} reason={err}"]
    else:
        repo = repo or getattr(server, "repo", None) or parse_github_repo(GitPort.origin_url(clone)) or "unknown/repo"

    answer = withdraw(clone, oid, reason, server, machine=machine)
    outcome = answer["outcome"]
    lines = hold_lines(answer["holds"]) + [
        f"withdraw={outcome} repo={repo} commit={oid} "
        f"marked={','.join(answer['marked']) or '-'} "
        f"failed={','.join(h[:12] for h in answer['failed']) or '-'} "
        f"pending={','.join(h[:12] for h in answer['pending']) or '-'} "
        f"kept={','.join(h[:12] for h in answer['kept']) or '-'} "
        f"not_judged={','.join(h[:12] for h in answer['not_judged']) or '-'}"
    ]
    if answer["reason"]:
        lines.append(f"reason: {answer['reason']}")
    for h in answer["not_judged"]:
        ptr = answer["pointers"].get(h, "(description unread, rerun withdraw)")
        lines.append(f"not_judged {h}: {ptr or '(no verify/verdict description)'}")
    for h in answer["republish"]:
        lines.append(f"publish again {h}: no hold holds it up now and it is covered here")
    for h in answer["released"]:
        lines.append(f"released {h}: the withdrawal that held it up is complete; publish it again where it was published")

    codes = {"withdrawn": 0, "refused": 3, "unconfirmed": 5, "incomplete": 7, "busy": 9}
    return codes.get(outcome, 2), lines + unanswered_lines(answer["unanswered"])
