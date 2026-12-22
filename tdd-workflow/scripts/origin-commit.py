#!/usr/bin/env python3
"""The commit a branch of origin is at now, fetched by its id, so that no ref every checkout
of this clone shares moves.

    origin-commit.py [<branch>]        origin's <branch> (its default branch when none is
                                       named): print the commit it is at, fetched by id
    origin-commit.py --commit <id>...  fetch each full commit id this clone lacks, by id,
                                       and print it

Every worktree of a clone shares its refs. A `git fetch origin` moves every
`refs/remotes/origin/*`, and `git fetch origin <branch>` still moves `origin/<branch>`: git
moves a ref by compare-and-swap, so a lane whose fetch runs while another lane's moves the same
ref fails ("cannot lock ref", "incorrect old value provided"), and a reader of the ref sees
whatever the last fetch of any lane left. This asks origin which commit the branch is at
(`ls-remote`), fetches that commit by its id with no destination, and prints it: the commit is
then in the clone's objects, and a caller merges, compares or reviews against that id. The fetch
writes no ref, no tag (`--no-tags`), no `FETCH_HEAD` (`--no-write-fetch-head`; it is per
worktree, but the primary checkout is every session's without one), does not update
`origin/<branch>` on the side (`--refmap=`), and starts no `gc --auto` that would lock
`packed-refs` under another lane (`--no-auto-maintenance`).

Exit 0 with the id on stdout; 1 when origin holds no such branch, or names a commit the fetch
did not bring; 2 when git could not ask origin or fetch (its message on stderr), or on usage.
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
    SSH agent), with messages in English, which `_no_branch` reads."""
    return {**os.environ, "LC_ALL": "C"}


def _git(args: list[str], timeout: float):
    return bounded.run(["git", *args], timeout, env=_env())


def _last_line(res) -> str:
    lines = (res.stderr or "").strip().splitlines()
    return lines[-1] if lines else f"exit {res.returncode}"


def has_commit(oid: str) -> bool:
    return _git(["cat-file", "-e", f"{oid}^{{commit}}"], LOCAL_TIMEOUT_S).returncode == 0


def default_branch() -> tuple[str | None, str | None]:
    """(origin's default branch, None) or (None, why it could not be read)."""
    res = _git(["ls-remote", "--symref", "origin", "HEAD"], LS_REMOTE_TIMEOUT_S)
    if res.returncode != 0:
        return None, f"`git ls-remote --symref origin HEAD` failed: {_last_line(res)}"
    for line in res.stdout.splitlines():
        found = re.match(r"^ref: refs/heads/(\S+)\tHEAD$", line)
        if found:
            return found.group(1), None
    return None, "origin names no default branch (`git ls-remote --symref origin HEAD` printed no `ref:` line)"


def branch_tip(branch: str) -> tuple[str | None, str | None, bool]:
    """(the commit origin's `branch` is at, None, False), or (None, why, absent): absent is True
    when origin answered and holds no such branch."""
    ref = f"refs/heads/{branch}"
    res = _git(["ls-remote", "origin", ref], LS_REMOTE_TIMEOUT_S)
    if res.returncode != 0:
        return None, f"`git ls-remote origin {ref}` failed: {_last_line(res)}", False
    for line in res.stdout.splitlines():
        oid, _, name = line.partition("\t")
        if name == ref and OID.match(oid):
            return oid, None, False
    return None, f"origin holds no branch {branch}", True


def fetch_by_id(oids: list[str]) -> str | None:
    """Fetch those of `oids` this clone lacks, by id; None, or why not."""
    missing = [oid for oid in oids if not has_commit(oid)]
    if not missing:
        return None
    res = _git(["fetch", *FETCH_FLAGS, "origin", *missing], FETCH_TIMEOUT_S)
    if res.returncode != 0:
        return f"`git fetch origin <id>` failed: {_last_line(res)}"
    absent = [oid for oid in missing if not has_commit(oid)]
    if absent:
        return f"the fetch did not bring {', '.join(oid[:12] for oid in absent)}"
    return None


def main(argv: list[str]) -> int:
    args = argv[1:]
    if args[:1] == ["--commit"]:
        oids = args[1:]
        if not oids or not all(OID.match(oid) for oid in oids):
            print("refused: --commit takes one or more full commit ids", file=sys.stderr)
            return 2
        why = fetch_by_id(oids)
        if why is not None:
            print(f"refused: {why}", file=sys.stderr)
            return 2 if why.startswith("`") else 1
        print("\n".join(oids))
        return 0
    if len(args) > 1 or (args and args[0].startswith("-")):
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    if args:
        branch = args[0]
    else:
        branch, why = default_branch()
        if branch is None:
            print(f"refused: {why}", file=sys.stderr)
            return 2
    tip, why, absent = branch_tip(branch)
    if tip is None:
        print(f"refused: {why}", file=sys.stderr)
        return 1 if absent else 2
    why = fetch_by_id([tip])
    if why is not None:
        print(f"refused: {why}", file=sys.stderr)
        return 2 if why.startswith("`") else 1
    print(tip)
    print(f"origin's {branch} is at {tip}, fetched by its id; no ref moved", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
