#!/usr/bin/env python3
"""Wait until GitHub has settled a PR's mergeability for the commit just pushed.

    python3 wait-mergeable.py <pr> --head <sha> --repo owner/name [--base <branch>] [--queue]

Run it with `run_in_background: true` and act on the completion notification.
`--queue` when the base branch requires a merge queue (`publish` printed `queue=yes`).
`--repo` is required: gh's default repository need not be the PR's (a fork, `gh repo
set-default`), and a state read there belongs to another PR. `publish` prints `repo=`.
`--base` refuses a PR whose base branch was retargeted to another branch before the merge
call (exit 8, `base_moved`, or `landed_elsewhere` if already merged into another branch).

Why: GitHub recomputes mergeability in the background after every push. Until it
has, `mergeStateStatus` reads UNKNOWN, or still describes the PREVIOUS head, and a
`gh pr merge` in that window answers "merge conflicts" for a branch that has
none. That race made push-to-merge p90 26.6 min (devstudy report, 2026-10-07):
the merge failed, the session merged main again, re-ran the whole gate, and
raced again. A state counts only once `headRefOid` is the commit we pushed.

Exit status and the last line printed (`merge_state=<STATE> head=<sha>`):
  0  CLEAN or HAS_HOOKS: merge now, in the same minute.
  3  DIRTY or BEHIND: main moved or conflicts. Take main's commit from
     `origin-commit.py <base>` and merge that id in (never `origin/main`, a ref every
     worktree's fetch moves).
  4  BLOCKED: a required check or review is missing. Report it; do not force.
  5  merge_state_wait_deadline: GitHub had not settled the state by the bound.
  6  UNSTABLE at the bound: mergeable, but a check that is not required is
     failing or still pending. Name it (`gh pr checks <pr>`) when you merge.
  7  the PR is no longer open (merged or closed): read `gh pr view`.
  8  the PR's base branch is not `--base` (retargeted before the merge, or already
     merged into another branch): STOP and report.
  2  usage, or `gh` could not be run.

With `--queue` the queue, not this PR, builds on main, so two states change:
  0  also BEHIND: the queue tests this PR on top of current main; bringing the
     branch up to date would only make a new head (and cost a GitHub approval).
  4  BLOCKED only at the bound: until the PR's own required check has passed it reads
     BLOCKED, and enabling auto-merge then can be refused (GitHub regression, community
     #190610, 2026-03), so it is polled until CLEAN. At the bound, read `gh pr checks`.
  3  DIRTY only: conflicts, which the queue cannot build.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time

# The longest this waits for GitHub to settle. Measured in this machine's Claude
# Code transcripts, 2026-09-01 to 2026-10-12 (the owner's own ships): of 7 times a
# PR was read as UNKNOWN and read again later, 6 had settled within 26 s (p50 14 s);
# the 7th was only read again after 447 s, an upper bound rather than a settle
# time. 180 s is about 7x the longest observed settle, so a slow recompute still
# passes, and a state that does not settle is reported within three minutes
# instead of turning into another round of the race. Re-derive when a wait here
# reaches the bound and the state settles shortly after.
DEADLINE_S = 180

# One `gh pr view` per poll: 36 reads at most, far inside GitHub's 5,000 an hour,
# and a settled state is noticed within 5 s, under the 14 s median settle.
POLL_S = 5

SETTLED = {"CLEAN": 0, "HAS_HOOKS": 0, "DIRTY": 3, "BEHIND": 3, "BLOCKED": 4}
# A queued landing: BEHIND is fine, BLOCKED is not final (a required check may be pending).
SETTLED_QUEUE = {"CLEAN": 0, "HAS_HOOKS": 0, "BEHIND": 0, "DIRTY": 3}


def read(pr: str, repo: str) -> dict | None:
    cmd = ["gh", "pr", "view", pr, "--json", "state,mergeStateStatus,headRefOid,baseRefName,mergeCommit", "--repo", repo]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    try:
        return json.loads(out.stdout)
    except ValueError:
        return None


def wait(pr: str, head: str, repo: str, deadline_s: float, poll_s: float,
         clock=time.monotonic, sleep=time.sleep, queue: bool = False,
         base: str | None = None) -> tuple[int, str]:
    end = clock() + deadline_s
    settled = SETTLED_QUEUE if queue else SETTLED
    last = "UNKNOWN"
    last_head = "-"
    while True:
        view = read(pr, repo)
        if view is not None:
            last_head = str(view.get("headRefOid") or "-")
            actual_base = str(view.get("baseRefName") or "")
            if view.get("state") == "MERGED" and base is not None and actual_base != base:
                merge_id = (view.get("mergeCommit") or {}).get("oid") or "-"
                moved = "" if last_head.startswith(head) or head.startswith(last_head) else f"head_moved expected_head={head} "
                return 8, (f"landed_elsewhere base={actual_base or '-'} commit={merge_id} pr={pr} {moved}"
                           f"head={last_head} (expected {base}): PR merged into "
                           f"{actual_base or '-'}, not {base}; STOP and report")
            if view.get("state") != "OPEN":
                return 7, f"pr_state={view.get('state')} head={last_head}"
            if base is not None and actual_base != base:
                return 8, (f"base_moved pr={pr} base={actual_base or '-'} (expected {base}) "
                           f"head={last_head}: PR targets {actual_base or '-'}, not {base}; "
                           "STOP and report")
            if last_head.startswith(head) or head.startswith(last_head):
                last = str(view.get("mergeStateStatus") or "UNKNOWN")
                if last in settled:
                    return settled[last], f"merge_state={last} head={last_head}"
        if clock() >= end:
            if last == "UNSTABLE":
                return 6, f"merge_state=UNSTABLE head={last_head}"
            if queue and last == "BLOCKED":
                return 4, (f"merge_state=BLOCKED head={last_head} after={deadline_s:g}s: a required "
                           "check or review is still missing; read `gh pr checks`")
            return 5, (f"merge_state_wait_deadline merge_state={last} head={last_head} "
                       f"after={deadline_s:g}s (expected head {head})")
        sleep(poll_s)


def _repo(text: str) -> str:
    # Never empty: gh reads an absent repository as its default one.
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", text):
        raise argparse.ArgumentTypeError(f"{text!r} is not owner/name")
    return text


def _branch(text: str) -> str:
    if not text or any(ch.isspace() for ch in text):
        raise argparse.ArgumentTypeError(f"{text!r} is not a branch name")
    return text


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pr")
    ap.add_argument("--head", required=True, help="the commit just pushed")
    ap.add_argument("--repo", required=True, type=_repo, help="owner/name of the PR's repository (`publish` prints it)")
    ap.add_argument("--base", type=_branch, help="expected base branch (`publish` prints `base=`); refuses a retargeted PR")
    ap.add_argument("--deadline-s", type=float, default=DEADLINE_S)
    ap.add_argument("--poll-s", type=float, default=POLL_S)
    ap.add_argument("--queue", action="store_true",
                    help="the base branch lands through a merge queue (`publish` printed `queue=yes`)")
    args = ap.parse_args(argv)
    code, line = wait(args.pr, args.head, args.repo, args.deadline_s, args.poll_s,
                      queue=args.queue, base=args.base)
    print(line, flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
