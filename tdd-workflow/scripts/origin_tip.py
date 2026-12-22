"""The commit a branch of origin is at now, fetched by its id, so that no ref every checkout
of a clone shares moves: the logic `origin-commit.py` prints and `verify-state.py` takes as main
when no `--main` is named.

Every worktree of a clone shares its refs. A `git fetch origin` moves every
`refs/remotes/origin/*`, and `git fetch origin <branch>` still moves `origin/<branch>`: git
moves a ref by compare-and-swap, so a lane whose fetch runs while another lane's moves the same
ref fails ("cannot lock ref", "incorrect old value provided"), and a reader of the ref sees
whatever the last fetch of any lane left. Here origin is asked which commit the branch is at
(`ls-remote`), and that commit is fetched by its id with no destination: it is then in the
clone's objects, and a caller merges, compares or reviews against that id. The fetch writes no
ref, no tag (`--no-tags`), no `FETCH_HEAD` (`--no-write-fetch-head`; it is per worktree, but
the primary checkout is every session's without one), does not update `origin/<branch>` on the
side (`--refmap=`), and starts no `gc --auto` that would lock `packed-refs` under another lane
(`--no-auto-maintenance`).
"""
from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bounded  # noqa: E402

# Asking origin which commit a branch is at is one round trip; 60 s is a network that answers.
LS_REMOTE_TIMEOUT_S = 60
# A first fetch into a clone that is far behind carries the history it lacks: 10 minutes covers
# a large repository over a slow link, and a hung transfer still ends.
FETCH_TIMEOUT_S = 600
# A local object lookup.
LOCAL_TIMEOUT_S = 30

FETCH_FLAGS = ("--quiet", "--no-tags", "--no-write-fetch-head", "--no-auto-maintenance", "--refmap=")
OID = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")


def _env() -> dict[str, str]:
    """The caller's environment, so git reaches origin as the caller does (its credentials, its
    SSH agent), with messages in English."""
    return {**os.environ, "LC_ALL": "C"}


def _git(args: list[str], timeout: float, cwd: str | None):
    return bounded.run(["git", *args], timeout, cwd=cwd, env=_env())


def _said(res) -> str:
    """What git said on failing, all of it on one line: its last line alone can lose the cause
    (`fatal: '<x>' does not appear to be a git repository` comes before the advice)."""
    lines = [line.strip() for line in (res.stderr or "").strip().splitlines() if line.strip()]
    return " / ".join(lines) if lines else f"exit {res.returncode}"


def has_commit(oid: str, cwd: str | None = None) -> bool:
    return _git(["cat-file", "-e", f"{oid}^{{commit}}"], LOCAL_TIMEOUT_S, cwd).returncode == 0


def default_branch(cwd: str | None = None) -> tuple[str | None, str | None]:
    """(origin's default branch, None) or (None, why it could not be read)."""
    res = _git(["ls-remote", "--symref", "origin", "HEAD"], LS_REMOTE_TIMEOUT_S, cwd)
    if res.returncode != 0:
        return None, f"`git ls-remote --symref origin HEAD` failed: {_said(res)}"
    for line in res.stdout.splitlines():
        found = re.match(r"^ref: refs/heads/(\S+)\tHEAD$", line)
        if found:
            return found.group(1), None
    return None, "origin names no default branch (`git ls-remote --symref origin HEAD` printed no `ref:` line)"


def branch_tip(branch: str, cwd: str | None = None) -> tuple[str | None, str | None, bool]:
    """(the commit origin's `branch` is at, None, False), or (None, why, absent): absent is True
    when origin answered and holds no such branch."""
    ref = f"refs/heads/{branch}"
    res = _git(["ls-remote", "origin", ref], LS_REMOTE_TIMEOUT_S, cwd)
    if res.returncode != 0:
        return None, f"`git ls-remote origin {ref}` failed: {_said(res)}", False
    for line in res.stdout.splitlines():
        oid, _, name = line.partition("\t")
        if name == ref and OID.match(oid):
            return oid, None, False
    return None, f"origin holds no branch {branch}", True


def fetch_by_id(oids: list[str], cwd: str | None = None) -> tuple[str | None, bool]:
    """Fetch those of `oids` this clone lacks, by id: (None, False), or (why not, whether git
    failed rather than origin lacking a commit)."""
    missing = [oid for oid in oids if not has_commit(oid, cwd)]
    if not missing:
        return None, False
    res = _git(["fetch", *FETCH_FLAGS, "origin", *missing], FETCH_TIMEOUT_S, cwd)
    if res.returncode != 0:
        return f"`git fetch origin <id>` failed: {_said(res)}", True
    absent = [oid for oid in missing if not has_commit(oid, cwd)]
    if absent:
        return f"the fetch did not bring {', '.join(oid[:12] for oid in absent)}", False
    return None, False


def current(branch: str | None = None, cwd: str | None = None) -> tuple[str | None, str | None, str | None, bool]:
    """(commit, branch, None, False): origin's `branch` (its default branch when None) is at
    commit, now in this clone; or (None, branch, why, git_failed)."""
    if branch is None:
        branch, why = default_branch(cwd)
        if branch is None:
            return None, None, why, True
    tip, why, absent = branch_tip(branch, cwd)
    if tip is None:
        return None, branch, why, not absent
    why, git_failed = fetch_by_id([tip], cwd)
    if why is not None:
        return None, branch, why, git_failed
    return tip, branch, None, False
