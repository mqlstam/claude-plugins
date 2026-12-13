"""Reference implementation of the verify/verdict coverage, publish, and withdraw rules.

Implements landing-v2.md §§4, 5, and 8 against the interface in INTERFACE.md §§4 and 6.
Standard library only, Python 3.9+, real `git` as a child process, no network.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

CONTEXT = "verify/verdict"

# GitHub commit status descriptions are capped at 140 characters (landing-v2.md §5 step 5).
DESCRIPTION_LIMIT = 140

# Recursion limit across merge parents (landing-v2.md §4: bounded at 64 merges).
MERGE_DEPTH = 64

# Maximum failure posts per commit in withdraw, including retries on readback (landing-v2.md §8).
WITHDRAW_POST_LIMIT = 3

MUTATIONS = frozenset({
    "tree-binds",
    "tracking-ref-base",
    "merge-in-clone",
    "integration-in-chain",
    "rule3-no-base",
    "withdraw-by-ancestry",
    "withdraw-by-description",
    "chain-by-pointer",
    "adjacent-without-continuing",
    "receipt-believed-anywhere",
    "withdraw-needs-receipt",
    "withdraw-own-receipts",
    "withdraw-reads-back-once",
    "publish-newest-only",
})

_OID_RE = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
_IOPLATFORM_UUID_RE = re.compile(r'"IOPlatformUUID"\s*=\s*"([^"]+)"')

# Environment variables that redirect git away from cwd; stripped when running merge-in-clone.
_GIT_REDIRECT_VARS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_INDEX_FILE",
)


def _validate_mutation(mutation: str | None) -> None:
    if mutation is not None and mutation not in MUTATIONS:
        raise ValueError(f"unknown mutation: {mutation!r}")


def _is_error(exc: BaseException, name: str) -> bool:
    return type(exc).__name__ == name


def _is_full_oid(value: object) -> bool:
    return isinstance(value, str) and bool(_OID_RE.fullmatch(value))


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read_machine_id() -> str | None:
    """Read the machine's identifier from the machine itself (§4), never from the environment."""
    if sys.platform == "darwin":
        try:
            res = subprocess.run(
                ["/usr/sbin/ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
                env={"PATH": "/usr/sbin:/usr/bin:/bin"},
                capture_output=True,
                text=True,
            )
        except OSError:
            return None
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
    """Resolve an explicit machine label, or read from the machine itself when machine is None."""
    if machine is not None:
        return machine if isinstance(machine, str) and machine else None
    return _read_machine_id()


def _clean_git_env() -> dict[str, str]:
    """Minimal environment for locating calls so user HOME and GIT_* vars cannot reach them."""
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": "/nonexistent",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_SYSTEM": "/dev/null",
        "GIT_ATTR_NOSYSTEM": "1",
    }


def _clone_locating_env() -> dict[str, str]:
    """Clone-side environment used ONLY by merge-in-clone so user/clone config applies."""
    env = {k: v for k, v in os.environ.items() if k not in _GIT_REDIRECT_VARS}
    env.setdefault("PATH", "/usr/bin:/bin")
    return env


def _common_git_dir(clone: str) -> Path | None:
    """Ask the clone for its common git directory (one of the three locating calls in §4)."""
    res = subprocess.run(
        ["git", "-c", "safe.directory=*", "rev-parse", "--git-common-dir"],
        cwd=clone,
        env=_clean_git_env(),
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        return None
    raw = res.stdout.strip()
    if not raw:
        return None
    path = Path(raw)
    full = path if path.is_absolute() else Path(clone) / path
    return Path(os.path.realpath(str(full)))


def _resolve_head(clone: str) -> str | None:
    """Ask the clone what commit HEAD names when no commit was given (§4 locating call)."""
    res = subprocess.run(
        ["git", "-c", "safe.directory=*", "rev-parse", "--verify", "HEAD^{commit}"],
        cwd=clone,
        env=_clean_git_env(),
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        return None
    oid = res.stdout.strip()
    return oid if _is_full_oid(oid) else None


def _tracking_ref_commit(clone: str, branch: str | None) -> str | None:
    """Read refs/remotes/origin/<default> from the clone. Used ONLY by tracking-ref-base."""
    env = _clean_git_env()
    candidates: list[str] = []
    if branch:
        candidates.append(f"refs/remotes/origin/{branch}")
    else:
        sym = subprocess.run(
            ["git", "-c", "safe.directory=*", "symbolic-ref", "--quiet", "refs/remotes/origin/HEAD"],
            cwd=clone,
            env=env,
            capture_output=True,
            text=True,
        )
        if sym.returncode == 0 and sym.stdout.strip():
            candidates.append(sym.stdout.strip())
        candidates.append("refs/remotes/origin/main")
    for ref in candidates:
        res = subprocess.run(
            ["git", "-c", "safe.directory=*", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
            cwd=clone,
            env=env,
            capture_output=True,
            text=True,
        )
        if res.returncode == 0:
            oid = res.stdout.strip()
            if _is_full_oid(oid):
                return oid
    return None


class _Sandbox:
    """Empty bare repository in a temp dir reading objects only from the clone's object store."""

    def __init__(self, clone: str, common_dir: Path) -> None:
        self.clone = clone
        self.common_dir = common_dir
        self._tmp: tempfile.TemporaryDirectory[str] | None = None
        self._bare_dir: Path | None = None
        self._clone_obj_dir: Path | None = None
        self._env: dict[str, str] = {}
        self._is_commit_cache: dict[str, bool] = {}
        self._tree_cache: dict[str, str | None] = {}
        self._parents_cache: dict[str, list[str] | None] = {}
        self._ancestor_cache: dict[tuple[str, str], tuple[bool, bool]] = {}
        self._merge_base_cache: dict[tuple[str, str], str | None] = {}
        self._merge_tree_cache: dict[tuple[str, str, bool], tuple[bool, bool, str | None]] = {}

    def __enter__(self) -> _Sandbox:
        self._tmp = tempfile.TemporaryDirectory(prefix="verify-ref-")
        tmp_path = Path(self._tmp.name)
        empty_home = tmp_path / "home"
        empty_home.mkdir()
        self._bare_dir = tmp_path / "bare"
        self._clone_obj_dir = tmp_path / "clone-merge-objects"
        self._clone_obj_dir.mkdir()
        self._env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(empty_home),
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_SYSTEM": "/dev/null",
            "GIT_ATTR_NOSYSTEM": "1",
            "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(self.common_dir / "objects"),
        }
        init = subprocess.run(
            ["git", "init", "--bare", "-q", "--template=", "-b", "main", str(self._bare_dir)],
            cwd=tmp_path,
            env=self._env,
            capture_output=True,
            text=True,
        )
        if init.returncode != 0:
            raise RuntimeError(f"failed to initialize bare sandbox: {init.stderr.strip()}")
        return self

    def __exit__(self, *_exc: object) -> None:
        if self._tmp is not None:
            self._tmp.cleanup()
            self._tmp = None

    def git(self, *args: str) -> subprocess.CompletedProcess[str]:
        assert self._bare_dir is not None
        return subprocess.run(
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
            cwd=self._bare_dir,
            env=self._env,
            capture_output=True,
            text=True,
        )

    def has_shallow_file(self) -> bool:
        """Used only to improve refusal messages after a bare-repo git call fails."""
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

    def rev_list_count(self, base: str, head: str) -> tuple[bool, int | None, str]:
        if not (_is_full_oid(base) and _is_full_oid(head)):
            return False, None, "invalid commit id"
        res = self.git("rev-list", "--count", f"{base}..{head}")
        if res.returncode != 0:
            detail = res.stderr.strip() or "git rev-list failed"
            if self.has_shallow_file():
                detail = f"shallow clone ({detail})"
            return False, None, detail
        try:
            return True, int(res.stdout.strip()), ""
        except ValueError:
            return False, None, "non-integer rev-list count"

    def ancestors_between(self, base: str, head: str) -> tuple[bool, list[tuple[str, str]]]:
        """Commits in base..head as (commit_oid, tree_oid), oldest first."""
        res = self.git("log", "--reverse", "--format=%H %T", f"{base}..{head}")
        if res.returncode != 0:
            return False, []
        pairs: list[tuple[str, str]] = []
        for line in res.stdout.splitlines():
            parts = line.split()
            if len(parts) == 2 and _is_full_oid(parts[0]) and _is_full_oid(parts[1]):
                pairs.append((parts[0], parts[1]))
        return True, pairs

    def unique_merge_base(self, a: str, b: str) -> str | None:
        if not (_is_full_oid(a) and _is_full_oid(b)):
            return None
        key = (a, b) if a <= b else (b, a)
        if key not in self._merge_base_cache:
            if not (self.is_commit(a) and self.is_commit(b)):
                self._merge_base_cache[key] = None
            else:
                res = self.git("merge-base", "--all", a, b)
                if res.returncode != 0:
                    self._merge_base_cache[key] = None
                else:
                    bases = [line.strip() for line in res.stdout.splitlines() if line.strip()]
                    self._merge_base_cache[key] = (
                        bases[0] if len(bases) == 1 and _is_full_oid(bases[0]) else None
                    )
        return self._merge_base_cache[key]

    def merge_two_parents(
        self, p1: str, p2: str, *, in_clone: bool = False
    ) -> tuple[bool, bool, str | None]:
        """Compute git's merge of (p1, p2). Returns (ok, clean, merged_tree_oid).

        When in_clone=True (ONLY for mutation='merge-in-clone'), runs in the clone so its
        configuration, attributes, and shallow file apply, while redirecting written objects
        to our temporary directory so nothing is written into the clone.
        """
        key = (p1, p2, in_clone)
        if key not in self._merge_tree_cache:
            if in_clone:
                assert self._clone_obj_dir is not None
                env = _clone_locating_env()
                env["GIT_OBJECT_DIRECTORY"] = str(self._clone_obj_dir)
                env["GIT_ALTERNATE_OBJECT_DIRECTORIES"] = str(self.common_dir / "objects")
                res = subprocess.run(
                    ["git", "merge-tree", "--write-tree", "--name-only", "--no-messages", p1, p2],
                    cwd=self.clone,
                    env=env,
                    capture_output=True,
                    text=True,
                )
            else:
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


@dataclass(frozen=True)
class _Receipt:
    id: str
    kind: str
    base: str | None
    tree: str
    predecessor: str | None
    merge: str | None
    parents: tuple[str, ...]
    covering_review: str | None
    verdict: str
    reviewer: str
    ended: str


def _read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _write_json_atomic(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".partial")
    partial.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(partial, path)


def _load_receipts(
    common_dir: Path,
    *,
    machine: str | None,
    mutation: str | None = None,
    exclude_ids: set[str] | None = None,
    skipped_origins: list[str] | None = None,
) -> dict[str, _Receipt]:
    """Load ended, non-withdrawn receipts made in this clone from <common_dir>/verify-reviews/."""
    reviews_dir = common_dir / "verify-reviews"
    if not reviews_dir.is_dir():
        return {}
    excluded = exclude_ids or set()
    common_dir_real = os.path.realpath(str(common_dir))
    loaded: dict[str, _Receipt] = {}
    for receipt_path in sorted(reviews_dir.glob("*.receipt.json")):
        name = receipt_path.name
        rid = name[: -len(".receipt.json")]
        if not rid or rid in excluded:
            continue
        if (reviews_dir / f"{rid}.withdrawn.json").exists():
            continue
        receipt = _read_json(receipt_path)
        request = _read_json(reviews_dir / f"{rid}.json")
        if receipt is None or request is None:
            continue
        if receipt.get("id") != rid or request.get("id") != rid:
            continue
        if mutation != "receipt-believed-anywhere":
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
        kind = request.get("kind")
        verdict = receipt.get("verdict")
        tree = request.get("tree")
        if kind not in ("full", "delta", "integration"):
            continue
        if verdict not in ("READY", "NEEDS_FIX"):
            continue
        if not isinstance(tree, str) or not tree or receipt.get("tree") != tree:
            continue
        base = request.get("base")
        if base is not None and not isinstance(base, str):
            continue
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
        covering_review = request.get("coveringReview")
        if covering_review is not None and not isinstance(covering_review, str):
            covering_review = None
        reviewer = receipt.get("reviewer")
        ended = receipt.get("ended")
        loaded[rid] = _Receipt(
            id=rid,
            kind=kind,
            base=base,
            tree=tree,
            predecessor=predecessor,
            merge=merge,
            parents=parents,
            covering_review=covering_review,
            verdict=verdict,
            reviewer=reviewer if isinstance(reviewer, str) else "",
            ended=ended if isinstance(ended, str) else "",
        )
    return loaded


def _dedup_preserve(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _can_follow(
    sandbox: _Sandbox, prev: _Receipt, nxt: _Receipt, mutation: str | None
) -> bool:
    """Whether receipt `nxt` may immediately follow `prev` in a read chain."""
    if nxt.kind == "integration":
        if mutation != "integration-in-chain":
            return False
        if prev.verdict == "NEEDS_FIX" and nxt.predecessor != prev.id:
            return False
        if nxt.base == prev.tree:
            return True
        if nxt.covering_review == prev.id or nxt.predecessor == prev.id:
            return True
        if len(nxt.parents) == 2 and sandbox.tree_of(nxt.parents[0]) == prev.tree:
            return True
        return False

    # nxt.kind in ("full", "delta")
    if prev.verdict == "NEEDS_FIX":
        if mutation == "chain-by-pointer":
            return nxt.kind == "delta" and nxt.predecessor == prev.id
        if mutation == "adjacent-without-continuing":
            if nxt.base != prev.tree:
                return False
            return (nxt.kind == "delta" and nxt.predecessor == prev.id) or nxt.verdict == "READY"
        return nxt.kind == "delta" and nxt.predecessor == prev.id and nxt.base == prev.tree

    # prev.verdict == "READY"
    if mutation == "chain-by-pointer":
        return nxt.base == prev.tree or (nxt.kind == "delta" and nxt.predecessor == prev.id)
    return nxt.base == prev.tree


def _find_read_chain(
    sandbox: _Sandbox,
    receipts: dict[str, _Receipt],
    start_tree: str,
    target_tree: str,
    mutation: str | None,
) -> list[str] | None:
    """Shortest valid read chain of receipt IDs from start_tree to target_tree, or None."""
    if start_tree == target_tree:
        return []
    queue: deque[tuple[str, list[str]]] = deque()
    visited: set[str] = set()

    for rid, r in receipts.items():
        starts = False
        if r.kind in ("full", "delta") and r.base == start_tree:
            starts = True
        elif mutation == "integration-in-chain" and r.kind == "integration":
            if r.base == start_tree or (
                len(r.parents) == 2 and sandbox.tree_of(r.parents[0]) == start_tree
            ):
                starts = True
        if starts:
            visited.add(rid)
            queue.append((rid, [rid]))

    while queue:
        prev_id, path = queue.popleft()
        prev = receipts[prev_id]
        if prev.verdict == "READY" and prev.tree == target_tree:
            return path
        for rid, nxt in receipts.items():
            if rid in visited:
                continue
            if _can_follow(sandbox, prev, nxt, mutation):
                visited.add(rid)
                queue.append((rid, path + [rid]))
    return None


@dataclass(frozen=True)
class _Coverage:
    covered: bool
    rule: int | None  # 1, 2, or 3
    how: str | None
    receipts: list[str]
    own_receipts: list[str]
    first_parent: str | None
    empty_from: str | None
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
        own_receipts=[],
        first_parent=None,
        empty_from=None,
        reason=reason,
        hit_depth_limit=hit_depth_limit,
    )


def _predecessor_chain_to_full(
    receipts: dict[str, _Receipt], start_id: str
) -> list[str] | None:
    """1.22.1 predecessor walk used ONLY by mutation='tree-binds'."""
    chain: list[str] = []
    seen: set[str] = set()
    cur_id: str | None = start_id
    while cur_id:
        if cur_id in seen or cur_id not in receipts:
            return None
        seen.add(cur_id)
        cur = receipts[cur_id]
        chain.append(cur_id)
        if cur.kind == "full":
            chain.reverse()
            return chain
        if cur.kind == "integration":
            cur_id = cur.covering_review or cur.predecessor
        else:
            cur_id = cur.predecessor
    return None


def _covers_tree_binds(
    sandbox: _Sandbox,
    receipts: dict[str, _Receipt],
    commit: str,
    base: str,
    depth: int,
    in_progress: set[str],
) -> _Coverage:
    """1.22.1's tree-binding rule (mutation='tree-binds'): no base is compared."""
    if commit in in_progress:
        return _not_covered("cycle in commit ancestry")
    tree = sandbox.tree_of(commit)
    if tree is None:
        return _not_covered(f"commit {commit} not found in object store")

    in_progress.add(commit)
    try:
        # 1. A READY receipt whose predecessor chain reaches a full review has commit's tree.
        for rid, r in receipts.items():
            if r.verdict == "READY" and r.kind in ("full", "delta") and r.tree == tree:
                chain = _predecessor_chain_to_full(receipts, rid)
                if chain is not None:
                    return _Coverage(
                        covered=True,
                        rule=1,
                        how="reviewed",
                        receipts=chain,
                        own_receipts=chain,
                        first_parent=None,
                        empty_from=None,
                        reason=f"tree matches READY receipt {rid} reaching a full review (tree-binds)",
                    )

        # 2. Clean merge of main onto a covered commit, or 3. READY integration review naming commit.
        parents = sandbox.parents_of(commit)
        if parents is not None and len(parents) == 2 and depth > 0:
            p1, p2 = parents
            ok_main, on_main = sandbox.is_ancestor(p2, base) if sandbox.is_commit(base) else (False, False)
            if ok_main and on_main:
                cov_p1 = _covers_tree_binds(sandbox, receipts, p1, base, depth - 1, in_progress)
                if cov_p1.covered:
                    ok_m, clean, merged = sandbox.merge_two_parents(p1, p2, in_clone=False)
                    if ok_m and clean and merged == tree:
                        return _Coverage(
                            covered=True,
                            rule=2,
                            how="clean merge of main",
                            receipts=list(cov_p1.receipts),
                            own_receipts=[],
                            first_parent=p1,
                            empty_from=None,
                            reason="clean merge of main onto covered first parent (tree-binds)",
                        )
                    for rid, r in receipts.items():
                        if (
                            r.kind == "integration"
                            and r.verdict == "READY"
                            and r.merge == commit
                            and r.tree == tree
                        ):
                            return _Coverage(
                                covered=True,
                                rule=3,
                                how="reviewed integration",
                                receipts=_dedup_preserve(cov_p1.receipts + [rid]),
                                own_receipts=[rid],
                                first_parent=p1,
                                empty_from=None,
                                reason=f"integration receipt {rid} names merge commit (tree-binds)",
                            )

        # Also accept a READY integration review directly naming this commit and tree.
        for rid, r in receipts.items():
            if (
                r.kind == "integration"
                and r.verdict == "READY"
                and r.merge == commit
                and r.tree == tree
            ):
                return _Coverage(
                    covered=True,
                    rule=3,
                    how="reviewed integration",
                    receipts=[rid],
                    own_receipts=[rid],
                    first_parent=parents[0] if parents and len(parents) == 2 else None,
                    empty_from=None,
                    reason=f"integration receipt {rid} names commit (tree-binds)",
                )

        return _not_covered("no READY receipt covers this tree (tree-binds)")
    finally:
        in_progress.discard(commit)


def _covers_at(
    sandbox: _Sandbox,
    receipts: dict[str, _Receipt],
    commit: str,
    base: str,
    mutation: str | None,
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
            chain_cache[ckey] = _find_read_chain(sandbox, receipts, start_t, target_t, mutation)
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
                own_receipts=list(direct_chain),
                first_parent=None,
                empty_from=None,
                reason=(
                    "tree equals base (empty read chain)"
                    if not direct_chain
                    else f"read chain from base: {', '.join(direct_chain)}"
                ),
            )
            memo[key] = cov
            return cov

        # Rule 1b: X is a strict ancestor of commit that is covered, with base(X) == base(commit).
        # Every strict ancestor of commit outside base's ancestry lies in base..commit; any strict
        # ancestor inside base's ancestry whose base(X) == base_tree has tree(X) == base_tree,
        # which Rule 1a already checked.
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
            anc_base_tree = sandbox.tree_of(anc_mb)
            if anc_base_tree != base_tree:
                continue
            cov_anc = _covers_at(
                sandbox, receipts, anc_commit, anc_mb, mutation, depth, memo, in_progress, chain_cache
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
                        own_receipts=list(chain),
                        first_parent=None,
                        empty_from=None,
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
                        own_receipts=[],
                        first_parent=cov_anc.first_parent,
                        empty_from=anc_commit,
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
                res = _not_covered("failed to check whether second parent is on main")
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
                        mutation,
                        depth - 1,
                        memo,
                        in_progress,
                        chain_cache,
                    )
                    if cov_p1.hit_depth_limit:
                        any_depth_limit = True
                    if cov_p1.covered:
                        in_clone = mutation == "merge-in-clone"
                        ok_m, clean, merged_tree = sandbox.merge_two_parents(
                            p1, p2, in_clone=in_clone
                        )
                        if ok_m and clean and merged_tree == commit_tree:
                            cov = _Coverage(
                                covered=True,
                                rule=2,
                                how="clean merge of main",
                                receipts=list(cov_p1.receipts),
                                own_receipts=[],
                                first_parent=p1,
                                empty_from=None,
                                reason=f"clean merge of main {p2[:12]} into covered {p1[:12]}",
                            )
                            memo[key] = cov
                            return cov

                        # Rule 3: not git's clean merge; READY integration receipt required.
                        if mutation == "rule3-no-base":
                            for rid, r in receipts.items():
                                if (
                                    r.kind == "integration"
                                    and r.verdict == "READY"
                                    and r.merge == commit
                                    and list(r.parents) == [p1, p2]
                                    and r.tree == commit_tree
                                ):
                                    cov = _Coverage(
                                        covered=True,
                                        rule=3,
                                        how="reviewed integration",
                                        receipts=_dedup_preserve(cov_p1.receipts + [rid]),
                                        own_receipts=[rid],
                                        first_parent=p1,
                                        empty_from=None,
                                        reason=f"integration receipt {rid} matches merge and parents (rule3-no-base)",
                                    )
                                    memo[key] = cov
                                    return cov
                        elif ok_m and merged_tree is not None:
                            for rid, r in receipts.items():
                                if (
                                    r.kind == "integration"
                                    and r.verdict == "READY"
                                    and r.base == merged_tree
                                    and r.tree == commit_tree
                                ):
                                    cov = _Coverage(
                                        covered=True,
                                        rule=3,
                                        how="reviewed integration",
                                        receipts=_dedup_preserve(cov_p1.receipts + [rid]),
                                        own_receipts=[rid],
                                        first_parent=p1,
                                        empty_from=None,
                                        reason=f"integration receipt {rid} covers resolution of {p1[:12]} + {p2[:12]}",
                                    )
                                    memo[key] = cov
                                    return cov
                        else:
                            res = _not_covered("git merge-tree failed (missing object or unrelated histories)")
                            if not any_depth_limit:
                                memo[key] = res
                            return res

        res = _not_covered(
            "no read chain, clean merge of main, or reviewed integration covers commit",
            hit_depth_limit=any_depth_limit,
        )
        if not any_depth_limit:
            memo[key] = res
        return res
    finally:
        in_progress.discard(key)


def _evaluate_covers(
    sandbox: _Sandbox,
    receipts: dict[str, _Receipt],
    commit: str,
    base: str,
    mutation: str | None,
) -> _Coverage:
    if mutation == "tree-binds":
        return _covers_tree_binds(sandbox, receipts, commit, base, MERGE_DEPTH, set())
    return _covers_at(sandbox, receipts, commit, base, mutation, MERGE_DEPTH, {}, set(), {})


def covers(
    clone: str,
    commit: str,
    base: str,
    mutation: str | None = None,
    *,
    machine: str | None = None,
) -> dict:
    """Judge whether `commit` is covered against merge base `base` using receipts in `clone`."""
    _validate_mutation(mutation)
    common_dir = _common_git_dir(clone)
    if common_dir is None:
        return _not_covered("clone is not a git repository").to_public()

    resolved_machine = _resolve_machine(machine)
    if mutation != "receipt-believed-anywhere" and resolved_machine is None:
        return _not_covered(
            "missing machine identifier (/etc/machine-id or IOPlatformUUID); no receipts read"
        ).to_public()

    with _Sandbox(clone, common_dir) as sandbox:
        effective_base = base
        if mutation == "tracking-ref-base":
            tracking_tip = _tracking_ref_commit(clone, None)
            if tracking_tip is None:
                return _not_covered("tracking ref refs/remotes/origin/<default> not found").to_public()
            mb = sandbox.unique_merge_base(tracking_tip, commit)
            if mb is None:
                return _not_covered("no unique merge base with clone tracking ref").to_public()
            effective_base = mb

        skipped_origins: list[str] = []
        receipts = _load_receipts(
            common_dir,
            machine=resolved_machine,
            mutation=mutation,
            skipped_origins=skipped_origins,
        )
        cov = _evaluate_covers(sandbox, receipts, commit, effective_base, mutation)
        out = cov.to_public()
        if not cov.covered and skipped_origins:
            out["reason"] = (
                f"{out['reason']} (ignored receipts from other places: {', '.join(skipped_origins)})"
            )
        return out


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
    if reviewer == "native":
        return "native"
    parts = reviewer.split(":", 3)
    if len(parts) >= 3 and parts[0] in ("attested", "reader"):
        return f"{parts[0]}:{parts[1]}:{parts[2]}"
    return reviewer or "unknown"


def _format_publish_description(
    how: str | None,
    receipt_ids: list[str],
    receipts: dict[str, _Receipt],
    machine: str,
    git_dir: str,
) -> str:
    label = how or "reviewed"
    if not receipt_ids:
        prefix = f"{label} (no changes from base)"
    else:
        root_id = receipt_ids[0]
        last_receipt = receipts.get(receipt_ids[-1]) or receipts.get(root_id)
        kind = _reviewer_kind(last_receipt.reviewer if last_receipt else "")
        prefix = f"{label}; review {root_id}; {kind}"

    marker = f" @ {machine}:"
    full = f"{prefix}{marker}{git_dir}"
    if len(full) <= DESCRIPTION_LIMIT:
        return full

    # Path cut from the left when it does not fit (landing-v2.md §5 step 5).
    avail = DESCRIPTION_LIMIT - len(prefix) - len(marker)
    if avail >= 4:
        return f"{prefix}{marker}...{git_dir[-(avail - 3):]}"
    if avail > 0:
        return f"{prefix}{marker}{git_dir[-avail:]}"
    return full[:DESCRIPTION_LIMIT]


def _resolve_base_with_server(
    sandbox: _Sandbox,
    clone: str,
    branch: str,
    commit: str,
    server,
    mutation: str | None,
) -> tuple[str, str | None, str]:
    """Step 2 base resolution. Returns (status, base_oid, reason).

    status is one of: 'ok', 'refused', 'unread'.
    """
    try:
        cmp = server.compare(branch, commit)
    except Exception as exc:
        if _is_error(exc, "NotFound"):
            return "refused", None, f"commit {commit} not found on server (404)"
        if _is_error(exc, "Unread"):
            return "unread", None, f"compare failed: {exc}"
        raise

    if mutation == "tracking-ref-base":
        tracking_tip = _tracking_ref_commit(clone, branch)
        if tracking_tip is None:
            return "refused", None, f"tracking ref refs/remotes/origin/{branch} not found"
        mb = sandbox.unique_merge_base(tracking_tip, commit)
        if mb is None:
            return "refused", None, f"no unique merge base with refs/remotes/origin/{branch}"
        return "ok", mb, ""

    base = cmp.get("merge_base")
    ahead_by = cmp.get("ahead_by")
    if not _is_full_oid(base) or not isinstance(ahead_by, int) or ahead_by < 0:
        return "refused", None, "server compare returned invalid merge_base or ahead_by"

    ok_anc, is_anc = sandbox.is_ancestor(base, commit)
    if not ok_anc:
        msg = f"cannot verify ancestry of {base[:12]} and {commit[:12]} in object store"
        if sandbox.has_shallow_file():
            msg = f"shallow clone ({msg})"
        return "refused", None, msg
    if not is_anc:
        return "refused", None, f"server merge base {base[:12]} is not an ancestor of {commit[:12]}"

    ok_cnt, local_count, err = sandbox.rev_list_count(base, commit)
    if not ok_cnt or local_count is None:
        return "refused", None, f"failed to count {base[:12]}..{commit[:12]}: {err}"
    if local_count != ahead_by:
        return (
            "refused",
            None,
            f"commit count mismatch: local {local_count} != server ahead_by {ahead_by} "
            "(multiple merge bases or missing objects)",
        )
    return "ok", base, ""


def publish(
    clone: str,
    commit: str,
    server,
    mutation: str | None = None,
    *,
    machine: str | None = None,
) -> dict:
    """Run the landing-v2.md §5 publish steps 1-6 against `server`."""
    _validate_mutation(mutation)

    def reply(
        outcome: str,
        *,
        posted: bool = False,
        how: str | None = None,
        receipts_used: list[str] | None = None,
        reason: str = "",
    ) -> dict:
        return {
            "outcome": outcome,
            "posted": posted,
            "how": how,
            "receipts": list(receipts_used or []),
            "reason": reason,
        }

    common_dir = _common_git_dir(clone)
    if common_dir is None:
        return reply("unread", reason="clone is not a git repository")

    resolved_machine = _resolve_machine(machine)
    if mutation != "receipt-believed-anywhere" and resolved_machine is None:
        return reply(
            "refused",
            reason="missing machine identifier (/etc/machine-id or IOPlatformUUID); no receipts read",
        )

    head = commit if commit else _resolve_head(clone)
    if not head or not _is_full_oid(head):
        return reply("refused", reason=f"invalid commit id: {commit!r}")

    # Step 1: default branch from server.
    try:
        branch = server.default_branch()
    except Exception as exc:
        if _is_error(exc, "Unread"):
            return reply("unread", reason=f"default_branch failed: {exc}")
        raise

    with _Sandbox(clone, common_dir) as sandbox:
        # Step 2: compare + local base verification.
        status, base, reason = _resolve_base_with_server(
            sandbox, clone, branch, head, server, mutation
        )
        if status != "ok" or base is None:
            return reply(status, reason=reason)

        # Step 3: covers(R, H).
        skipped_origins: list[str] = []
        receipts = _load_receipts(
            common_dir,
            machine=resolved_machine,
            mutation=mutation,
            skipped_origins=skipped_origins,
        )
        cov = _evaluate_covers(sandbox, receipts, head, base, mutation)
        if not cov.covered:
            msg = cov.reason
            if skipped_origins:
                msg = f"{msg} (ignored receipts from other places: {', '.join(skipped_origins)})"
            return reply("refused", reason=msg)

    # Step 4: pulls(H), fork check, statuses(H).
    try:
        prs = server.pulls(head)
    except Exception as exc:
        if _is_error(exc, "Unread"):
            return reply("unread", how=cov.how, receipts_used=cov.receipts, reason=f"pulls failed: {exc}")
        raise

    open_head_prs = [pr for pr in prs if pr.get("state") == "open" and pr.get("head") == head]
    if any(not pr.get("head_in_repo") for pr in open_head_prs):
        return reply(
            "refused",
            how=cov.how,
            receipts_used=cov.receipts,
            reason="the head lives in a fork",
        )

    try:
        statuses = server.statuses(head)
    except Exception as exc:
        if _is_error(exc, "Unread"):
            return reply(
                "unread", how=cov.how, receipts_used=cov.receipts, reason=f"statuses failed: {exc}"
            )
        raise

    newest = _newest_verdict_status(statuses)
    if mutation == "publish-newest-only":
        if newest is not None and newest.get("state") == "failure":
            return reply(
                "withdrawn",
                posted=False,
                how=cov.how,
                receipts_used=cov.receipts,
                reason="verify/verdict is failure (withdrawn); never overwritten",
            )
    elif _has_verdict_failure(statuses):
        return reply(
            "withdrawn",
            posted=False,
            how=cov.how,
            receipts_used=cov.receipts,
            reason="verify/verdict has a failure (withdrawn); final for this commit",
        )

    try:
        me = server.identity()
    except Exception as exc:
        if _is_error(exc, "Unread"):
            return reply(
                "unread", how=cov.how, receipts_used=cov.receipts, reason=f"identity failed: {exc}"
            )
        raise

    if newest is not None and newest.get("state") == "success" and newest.get("creator") == me:
        return reply(
            "published",
            posted=False,
            how=cov.how,
            receipts_used=cov.receipts,
            reason="already published by current identity",
        )

    # Step 5: POST status.
    common_dir_real = os.path.realpath(str(common_dir))
    description = _format_publish_description(
        cov.how, cov.receipts, receipts, resolved_machine or "unknown", common_dir_real
    )
    try:
        server.post_status(head, "success", description)
    except Exception as exc:
        if _is_error(exc, "NotFound"):
            return reply(
                "refused",
                posted=False,
                how=cov.how,
                receipts_used=cov.receipts,
                reason=f"commit {head} not found on server (404)",
            )
        if _is_error(exc, "Unread"):
            return reply(
                "unconfirmed",
                posted=True,
                how=cov.how,
                receipts_used=cov.receipts,
                reason=f"post_status failed; status may be posted: {exc}",
            )
        raise

    # Step 6: readback confirmation.
    try:
        after = server.statuses(head)
    except Exception as exc:
        if _is_error(exc, "Unread"):
            return reply(
                "unconfirmed",
                posted=True,
                how=cov.how,
                receipts_used=cov.receipts,
                reason=f"readback statuses failed; status may be posted: {exc}",
            )
        raise

    newest_after = _newest_verdict_status(after)
    if newest_after is not None and newest_after.get("state") == "failure":
        return reply(
            "withdrawn",
            posted=True,
            how=cov.how,
            receipts_used=cov.receipts,
            reason="withdrawal arrived before readback",
        )
    if mutation != "publish-newest-only" and _has_verdict_failure(after):
        prior_fail = _newest_verdict_failure(after)
        prior_desc = prior_fail.get("description") if prior_fail is not None else ""
        restore_desc = (
            prior_desc[:DESCRIPTION_LIMIT]
            if isinstance(prior_desc, str) and prior_desc
            else "withdrawn (restored after publish race)"
        )
        try:
            server.post_status(head, "failure", restore_desc)
        except Exception as exc:
            if _is_error(exc, "NotFound") or _is_error(exc, "Unread"):
                return reply(
                    "unconfirmed",
                    posted=True,
                    how=cov.how,
                    receipts_used=cov.receipts,
                    reason=f"withdrawal found under posted success, but restoring failure failed: {exc}",
                )
            raise
        try:
            restored = server.statuses(head)
        except Exception as exc:
            if _is_error(exc, "Unread"):
                return reply(
                    "unconfirmed",
                    posted=True,
                    how=cov.how,
                    receipts_used=cov.receipts,
                    reason=f"restored failure after race, but readback failed: {exc}",
                )
            raise
        newest_restored = _newest_verdict_status(restored)
        if newest_restored is not None and newest_restored.get("state") == "failure":
            return reply(
                "withdrawn",
                posted=True,
                how=cov.how,
                receipts_used=cov.receipts,
                reason="withdrawal found under posted success; failure restored and confirmed",
            )
        return reply(
            "unconfirmed",
            posted=True,
            how=cov.how,
            receipts_used=cov.receipts,
            reason="withdrawal found under posted success, but readback after restoring failure did not show failure",
        )
    if (
        newest_after is not None
        and newest_after.get("state") == "success"
        and newest_after.get("creator") == me
    ):
        return reply(
            "published",
            posted=True,
            how=cov.how,
            receipts_used=cov.receipts,
            reason="published and confirmed",
        )
    return reply(
        "unconfirmed",
        posted=True,
        how=cov.how,
        receipts_used=cov.receipts,
        reason="readback did not show success from current identity",
    )


def _collect_receipts_to_mark(
    sandbox: _Sandbox,
    common_dir: Path,
    commit: str,
    base: str,
    mutation: str | None,
    *,
    machine: str | None,
    own_only: bool = False,
) -> tuple[str, list[str], str]:
    """Identify the receipts that `commit`'s coverage rests on (§8).

    When own_only=False (the rule), marks every receipt `covers` used (including receipts of
    commits under `commit` through rules 1b, 2, and 3) and repeats until `commit` is not covered.
    When own_only=True (withdraw-own-receipts and legacy withdraw-by-* mutations), marks only
    the commit's own receipts (the pass-2 rule).

    Returns (kind, receipt_ids, detail) where kind is one of:
    'marked', 'rests_on', 'no_changes', 'uncovered'.
    """
    marked: list[str] = []
    excluded: set[str] = set()
    first_skipped: list[str] = []

    while True:
        skipped: list[str] | None = first_skipped if not marked else None
        receipts = _load_receipts(
            common_dir,
            machine=machine,
            mutation=mutation,
            exclude_ids=excluded,
            skipped_origins=skipped,
        )
        cov = _evaluate_covers(sandbox, receipts, commit, base, mutation)
        if not cov.covered:
            if not marked:
                detail = f"commit {commit[:12]} has no covering receipt in this clone ({cov.reason})"
                if first_skipped:
                    detail += f"; ignored receipts from other places: {', '.join(first_skipped)}"
                return "uncovered", [], detail
            return "marked", marked, ""

        if own_only:
            if cov.rule == 2:
                if not marked:
                    target = cov.first_parent or "unknown"
                    return (
                        "rests_on",
                        [],
                        f"commit {commit[:12]} is a clean merge of main (rule 2) with no receipt of its own; "
                        f"rests on {target}",
                    )
                return "marked", marked, ""

            if not cov.own_receipts:
                if not marked:
                    if cov.empty_from:
                        return (
                            "rests_on",
                            [],
                            f"commit {commit[:12]} has no receipt of its own (same tree as {cov.empty_from}); "
                            f"rests on {cov.empty_from}",
                        )
                    return (
                        "no_changes",
                        [],
                        f"commit {commit[:12]} has no receipt of its own (tree equals base)",
                    )
                return "marked", marked, ""
            to_add = cov.own_receipts
        else:
            if not cov.receipts:
                if not marked:
                    return (
                        "no_changes",
                        [],
                        f"commit {commit[:12]} is covered with no receipts (no changes from base)",
                    )
                return "marked", marked, ""
            to_add = cov.receipts

        new_ids = [rid for rid in to_add if rid not in excluded]
        if not new_ids:
            return "marked", marked, ""
        marked.extend(new_ids)
        excluded.update(new_ids)


def _fetch_pointers(
    server, heads: list[str], pointers: dict[str, str]
) -> str | None:
    """Populate `pointers[head]` with the newest verify/verdict description, verbatim.

    Returns an error string on Unread, else None.
    """
    for head_oid in heads:
        try:
            st_list = server.statuses(head_oid)
        except Exception as exc:
            if _is_error(exc, "Unread"):
                return f"statuses({head_oid[:12]}) failed while reading pointer: {exc}"
            raise
        newest = _newest_verdict_status(st_list)
        desc = newest.get("description") if newest is not None else ""
        pointers[head_oid] = desc if isinstance(desc, str) else ""
    return None


def _readback_failed(
    server,
    failed: list[str],
    named_commit: str,
    fail_desc: str,
    need_prior_pointer: bool,
    *,
    max_posts: int = WITHDRAW_POST_LIMIT,
) -> tuple[str | None, list[str], str | None]:
    """Read back newest verify/verdict on every commit in `failed`, retrying up to `max_posts` posts (§8).

    Returns (unread_err, unconfirmed_heads, commit_prior_pointer).
    """
    unconfirmed: list[str] = []
    commit_prior_pointer: str | None = None
    for head_oid in failed:
        confirmed = False
        for attempt in range(1, max_posts + 1):
            try:
                st_list = server.statuses(head_oid)
            except Exception as exc:
                if _is_error(exc, "Unread"):
                    return (
                        f"readback statuses({head_oid[:12]}) failed: {exc}",
                        unconfirmed,
                        commit_prior_pointer,
                    )
                raise
            if head_oid == named_commit and need_prior_pointer and commit_prior_pointer is None:
                commit_prior_pointer = _prior_publish_description(st_list)
            newest = _newest_verdict_status(st_list)
            if newest is not None and newest.get("state") == "failure":
                confirmed = True
                break
            if attempt < max_posts:
                try:
                    server.post_status(head_oid, "failure", fail_desc)
                except Exception as exc:
                    if _is_error(exc, "Unread"):
                        return (
                            f"retry post_status(failure) failed for {head_oid[:12]}: {exc}",
                            unconfirmed,
                            commit_prior_pointer,
                        )
                    if _is_error(exc, "NotFound"):
                        break
                    raise
        if not confirmed:
            unconfirmed.append(head_oid)
    return None, unconfirmed, commit_prior_pointer


def withdraw(
    clone: str,
    commit: str,
    reason: str,
    server,
    mutation: str | None = None,
    *,
    machine: str | None = None,
) -> dict:
    """Run the landing-v2.md §8 withdrawal rule against `server`."""
    _validate_mutation(mutation)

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
            "reason": msg,
        }

    common_dir = _common_git_dir(clone)
    if common_dir is None:
        return reply("unread", msg="clone is not a git repository")
    if not _is_full_oid(commit):
        return reply("refused", msg=f"invalid commit id: {commit!r}")

    resolved_machine = _resolve_machine(machine)
    fail_desc = f"withdrawn: {reason}"[:DESCRIPTION_LIMIT]
    reviews_dir = common_dir / "verify-reviews"

    # Legacy mutations whose behaviour is pinned by INTERFACE.md §6 ("and to no others").
    if mutation in ("withdraw-by-ancestry", "withdraw-by-description"):
        if resolved_machine is None:
            return reply(
                "refused",
                msg="missing machine identifier (/etc/machine-id or IOPlatformUUID); no receipts read",
            )
        try:
            branch = server.default_branch()
        except Exception as exc:
            if _is_error(exc, "Unread"):
                return reply("unread", msg=f"default_branch failed: {exc}")
            raise

        with _Sandbox(clone, common_dir) as sandbox:
            status, base, err = _resolve_base_with_server(
                sandbox, clone, branch, commit, server, mutation
            )
            if status != "ok" or base is None:
                return reply(status, msg=err)

            mark_kind, to_mark, mark_detail = _collect_receipts_to_mark(
                sandbox,
                common_dir,
                commit,
                base,
                mutation,
                machine=resolved_machine,
                own_only=True,
            )
            if mark_kind != "marked":
                return reply("refused", msg=mark_detail)

            try:
                open_prs = server.open_heads()
            except Exception as exc:
                if _is_error(exc, "Unread"):
                    return reply("unread", msg=f"open_heads failed: {exc}")
                raise

            green_heads: list[str] = []
            seen_heads: set[str] = set()
            for entry in open_prs:
                head_oid = entry.get("head")
                if entry.get("verdict") == "success" and isinstance(head_oid, str) and head_oid not in seen_heads:
                    seen_heads.add(head_oid)
                    green_heads.append(head_oid)

            to_fail: list[str] = []
            kept: list[str] = []
            not_judged: list[str] = []
            pointers: dict[str, str] = {}

            if mutation == "withdraw-by-ancestry":
                for head_oid in green_heads:
                    if not sandbox.is_commit(head_oid):
                        not_judged.append(head_oid)
                        continue
                    ok_anc, is_anc = sandbox.is_ancestor(commit, head_oid)
                    if not ok_anc:
                        not_judged.append(head_oid)
                    elif is_anc:
                        to_fail.append(head_oid)
                    else:
                        kept.append(head_oid)
            else:  # withdraw-by-description
                for head_oid in green_heads:
                    try:
                        st_list = server.statuses(head_oid)
                    except Exception as exc:
                        if _is_error(exc, "Unread"):
                            return reply("unread", msg=f"statuses({head_oid[:12]}) failed: {exc}")
                        raise
                    newest = _newest_verdict_status(st_list)
                    desc = (newest.get("description") or "") if newest is not None else ""
                    if any(rid in desc for rid in to_mark):
                        to_fail.append(head_oid)
                    else:
                        kept.append(head_oid)

        if commit in to_fail:
            to_fail.remove(commit)
            to_fail.insert(0, commit)

        timestamp = _now_utc()
        marked_written: list[str] = []
        for rid in to_mark:
            _write_json_atomic(
                reviews_dir / f"{rid}.withdrawn.json",
                {"id": rid, "reason": reason, "at": timestamp},
            )
            marked_written.append(rid)

        failed: list[str] = []
        for head_oid in to_fail:
            try:
                server.post_status(head_oid, "failure", fail_desc)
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
                        msg=f"post_status(failure) failed for {head_oid[:12]}: {exc}",
                    )
                raise
            failed.append(head_oid)

        ptr_err = _fetch_pointers(server, not_judged, pointers)
        if ptr_err is not None:
            return reply(
                "unread",
                marked=marked_written,
                failed=failed,
                kept=kept,
                not_judged=not_judged,
                pointers=pointers,
                msg=ptr_err,
            )

        rb_err, unconfirmed_heads, _ = _readback_failed(
            server, failed, commit, fail_desc, False, max_posts=WITHDRAW_POST_LIMIT
        )
        if rb_err is not None:
            return reply(
                "unread",
                marked=marked_written,
                failed=failed,
                kept=kept,
                not_judged=not_judged,
                pointers=pointers,
                msg=rb_err,
            )
        if unconfirmed_heads:
            return reply(
                "unconfirmed",
                marked=marked_written,
                failed=failed,
                kept=kept,
                not_judged=not_judged,
                pointers=pointers,
                msg=f"readback did not show failure on: {', '.join(h[:12] for h in unconfirmed_heads)}",
            )
        return reply(
            "withdrawn",
            marked=marked_written,
            failed=failed,
            kept=kept,
            not_judged=not_judged,
            pointers=pointers,
            msg=f"marked {len(marked_written)} receipt(s), failed {len(failed)} commit(s)",
        )

    # Mutation withdraw-needs-receipt: refuse before posting anything if this clone lacks covering receipts.
    if mutation == "withdraw-needs-receipt":
        if resolved_machine is None:
            return reply(
                "refused",
                msg="missing machine identifier (/etc/machine-id or IOPlatformUUID); no receipts read",
            )
        try:
            branch = server.default_branch()
        except Exception as exc:
            if _is_error(exc, "Unread"):
                return reply("unread", msg=f"default_branch failed: {exc}")
            raise
        with _Sandbox(clone, common_dir) as sandbox:
            if not sandbox.is_commit(commit):
                return reply(
                    "refused",
                    msg=f"commit {commit[:12]} is not in this clone (withdraw-needs-receipt)",
                )
            status, base, err = _resolve_base_with_server(
                sandbox, clone, branch, commit, server, mutation
            )
            if status != "ok" or base is None:
                return reply(status, msg=err)
            mark_kind, _to_mark_check, mark_detail = _collect_receipts_to_mark(
                sandbox,
                common_dir,
                commit,
                base,
                mutation,
                machine=resolved_machine,
                own_only=False,
            )
            if mark_kind != "marked":
                return reply("refused", msg=mark_detail)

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
            return reply("refused", msg=f"commit {commit} not found on server (404)")
        if _is_error(exc, "Unread"):
            return reply("unread", msg=f"post_status(failure) failed for {commit[:12]}: {exc}")
        raise
    failed.append(commit)

    # Step 2 (What it marks): find every receipt `commit`'s coverage rests on in this clone and mark them.
    no_mark_kind = "uncovered"
    no_mark_detail = ""
    to_fail: list[str] = []

    if mutation != "receipt-believed-anywhere" and resolved_machine is None:
        no_mark_kind = "uncovered"
        no_mark_detail = "missing machine identifier (/etc/machine-id or IOPlatformUUID); no receipts read"
    else:
        with _Sandbox(clone, common_dir) as sandbox:
            if not sandbox.is_commit(commit):
                no_mark_kind = "uncovered"
                no_mark_detail = f"commit {commit[:12]} is not in this clone; review is elsewhere"
            else:
                try:
                    branch = server.default_branch()
                except Exception as exc:
                    if _is_error(exc, "Unread"):
                        return reply(
                            "unread",
                            failed=failed,
                            msg=f"default_branch failed: {exc}",
                        )
                    raise

                status, base, err = _resolve_base_with_server(
                    sandbox, clone, branch, commit, server, mutation
                )
                if status == "unread":
                    return reply("unread", failed=failed, msg=err)
                if status != "ok" or base is None:
                    no_mark_kind = "uncovered"
                    no_mark_detail = f"cannot judge commit {commit[:12]} in this clone ({err}); review is unmarked"
                else:
                    receipts_before = _load_receipts(
                        common_dir, machine=resolved_machine, mutation=mutation
                    )
                    mark_kind, to_mark, mark_detail = _collect_receipts_to_mark(
                        sandbox,
                        common_dir,
                        commit,
                        base,
                        mutation,
                        machine=resolved_machine,
                        own_only=(mutation == "withdraw-own-receipts"),
                    )
                    if mark_kind != "marked" or not to_mark:
                        no_mark_kind = mark_kind
                        no_mark_detail = mark_detail
                    else:
                        timestamp = _now_utc()
                        for rid in to_mark:
                            _write_json_atomic(
                                reviews_dir / f"{rid}.withdrawn.json",
                                {"id": rid, "reason": reason, "at": timestamp},
                            )
                            marked_written.append(rid)

                        # Step 3 (What it reaches): judge every other green open PR head with and without marks.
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

                        green_heads: list[str] = []
                        seen_heads: set[str] = {commit}
                        for entry in open_prs:
                            head_oid = entry.get("head")
                            if (
                                entry.get("verdict") == "success"
                                and isinstance(head_oid, str)
                                and head_oid not in seen_heads
                            ):
                                seen_heads.add(head_oid)
                                green_heads.append(head_oid)

                        receipts_after = _load_receipts(
                            common_dir, machine=resolved_machine, mutation=mutation
                        )
                        for head_oid in green_heads:
                            if not sandbox.is_commit(head_oid):
                                not_judged.append(head_oid)
                                continue
                            h_status, h_base, _h_err = _resolve_base_with_server(
                                sandbox, clone, branch, head_oid, server, mutation
                            )
                            if h_status == "unread":
                                return reply(
                                    "unread",
                                    marked=marked_written,
                                    failed=failed,
                                    kept=kept,
                                    not_judged=not_judged,
                                    pointers=pointers,
                                    msg=f"compare failed for open head {head_oid[:12]}",
                                )
                            if h_status != "ok" or h_base is None:
                                not_judged.append(head_oid)
                                continue
                            cov_before = _evaluate_covers(
                                sandbox, receipts_before, head_oid, h_base, mutation
                            )
                            cov_after = _evaluate_covers(
                                sandbox, receipts_after, head_oid, h_base, mutation
                            )
                            if cov_before.covered and not cov_after.covered:
                                to_fail.append(head_oid)
                            elif cov_before.covered and cov_after.covered:
                                kept.append(head_oid)
                            else:
                                not_judged.append(head_oid)

    for head_oid in to_fail:
        try:
            server.post_status(head_oid, "failure", fail_desc)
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
                    msg=f"post_status(failure) failed for {head_oid[:12]}: {exc}",
                )
            raise
        failed.append(head_oid)

    ptr_err = _fetch_pointers(server, not_judged, pointers)
    if ptr_err is not None:
        return reply(
            "unread",
            marked=marked_written,
            failed=failed,
            kept=kept,
            not_judged=not_judged,
            pointers=pointers,
            msg=ptr_err,
        )

    # Step 4 (What it reads back): verify failure is newest verify/verdict on every commit in `failed`.
    max_posts = 1 if mutation == "withdraw-reads-back-once" else WITHDRAW_POST_LIMIT
    rb_err, unconfirmed_heads, commit_prior_pointer = _readback_failed(
        server,
        failed,
        commit,
        fail_desc,
        need_prior_pointer=(not marked_written),
        max_posts=max_posts,
    )
    if rb_err is not None:
        return reply(
            "unread",
            marked=marked_written,
            failed=failed,
            kept=kept,
            not_judged=not_judged,
            pointers=pointers,
            msg=rb_err,
        )
    if unconfirmed_heads:
        return reply(
            "unconfirmed",
            marked=marked_written,
            failed=failed,
            kept=kept,
            not_judged=not_judged,
            pointers=pointers,
            msg=f"readback did not show failure on: {', '.join(h[:12] for h in unconfirmed_heads)}",
        )

    if not marked_written:
        msg = no_mark_detail
        if no_mark_kind == "uncovered" and commit_prior_pointer:
            msg = f"{msg}; review pointer: {commit_prior_pointer}"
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
        msg=f"marked {len(marked_written)} receipt(s), failed {len(failed)} commit(s)",
    )
