#!/usr/bin/env python3
"""Whether a branch lands through GitHub's merge queue, and the wait for a queued PR.

    python3 merge-queue.py mode --repo owner/name [--branch B]
        Exit 0, `merge_queue=required branch=<B>`: the branch's active rules include a
        `merge_queue` rule (REST `GET /repos/{o}/{r}/rules/branches/{B}`), so a PR lands
        by `gh pr merge`, which then adds it to the queue, and a push to it is refused.
        Exit 1, `merge_queue=none branch=<B>`: land directly, as before. Exit 2,
        `merge_queue=gone`: a repository declared to need a queue has none; stop.
        Exit 2, `merge_queue=off`: the rule is there and the queue is switched off; stop.
        Exit 2: GitHub could not be read. The skills STOP and report: a guess of
        "direct" in a queue repo pushes into a refusal, a guess of "queue" in a direct
        repo waits for a queue that never merges.
        <B> defaults to the repository's default branch.

    python3 merge-queue.py await <PR> --head <SHA> --slice-min <m> --repo owner/name [--base <branch>] [--until <epoch>]
        Waits until the queue has merged the PR, in background slices (up to
        BACKGROUND_SLICE_MIN = 28 min). Exit status and the first line:
          0  `merged=<merge commit> pr=<PR>`: the queue landed it into `--base`
             (when given); <merge commit> is the commit on main, read from the PR or,
             before its state turns MERGED, from its `MergedEvent`.
          7  `landed_elsewhere base=<X> commit=<sha>`: the PR merged, but into
             another branch than `--base`; report it first, undo nothing yourself.
          8  `base_moved`: open PR no longer targets the expected branch. Stop.
          3  `removed pr=<PR> state=<…> queued=no auto_merge=off reason=<r>`: GitHub
             records that the PR left the queue without merging. <r> is the reason of
             the newest `RemovedFromMergeQueueEvent` since its newest enqueue
             (`failed_checks`, `merge_conflict`, `manual`, …), else `auto_merge_disabled`
             or `closed`, else `unrecorded`: out of the queue, open or closed, with no
             record at all for UNRECORDED_S. A read in which the entry is gone but the
             PR is not MERGED yet is no removal: a `MergedEvent` resolves it to 0 (or
             7), a removal for reason `merged` waits for the merge. Followed by what
             the merge group's workflow runs of this PR show: the runs that did not
             succeed (`merge_group_run=…`), or `merge_group_runs=running` (the
             group's runs had not finished when the PR left), `none`, `no-failure`,
             or `unread` (not readable, or not among the newest runs read).
             A group that failed for ANOTHER queued PR is rebuilt by GitHub with
             this PR still queued: that is not a removal and the wait goes on.
          4  `head_moved pr=<PR> head=<…>`: the PR's head is not <SHA>; someone pushed.
          5  `merge_queue_await_deadline merge not observed …`: the bound passed
             (below) without a read that saw the merge; the line names the entry's
             state and position as last read. It is not done.
          6  `merge_queue_still_queued … --until <epoch>`: the slice ended, the bound
             has not: run the same command again with that `--until`.
          2  usage, or `merge_queue_await unread …`: no read of the PR answered in
             the whole slice, or its queue could not be read at the first call. Nothing
             about the PR is claimed; run the same command again (with the `--until`
             the line names, when it names one).
        A PR not in the queue yet but with auto-merge enabled (it waits for its own
        required check before GitHub adds it) is waited for too.

    python3 merge-queue.py queued <PR> --repo owner/name
        Whether the PR is in the queue or waiting to enter it (auto-merge on). Exit 0
        `queued=yes pr=<PR>`, 1 `queued=no pr=<PR>`, 2 `gh` failed. /ship reads it
        before it pushes the landing's integration of main: a push evicts a queued PR.

    python3 merge-queue.py dequeue <PR> --repo owner/name
        Takes the PR out of the queue (GraphQL `dequeuePullRequest`) and turns off a
        pending auto-merge (`disablePullRequestAutoMerge`), so a push to its branch
        cannot land under the old enqueue. Not a release: it un-queues. Exit 0 did it,
        1 nothing was queued or pending, 2 `gh` failed.

`--repo` is required on every subcommand: without it gh acts on its default
repository, which need not be the one the PR lives in (a fork, `gh repo
set-default`), and a wait reported another repository's merge (landing-v2-read #3).

Why the wait is sliced (release-run.py, "a release wait that cannot outlive its
call"): Claude Code stops a foreground Bash call at 10 minutes and a background one
dies with its session (run 39507708450, 2026-10-20). So `await` refuses to run without
`--slice-min` (at most `FOREGROUND_SLICE_MIN`), and the bound is an absolute `--until`
the first call derives and prints, so every slice measures against the same bound.

What GitHub does that this relies on (docs.github.com, merge queue and GraphQL
reference, read 2026-11-02, unless marked): `isInMergeQueue`, `mergeQueueEntry
{state position}` and `autoMergeRequest` on the PR; a failing required check in the
group removes the PR and turns its auto-merge off; a push to a queued PR evicts it
(community reports, not documented).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import queued_repos  # noqa: E402

# One slice of a background queue wait: 28 min fits under the harness's 30-min default
# background command timeout and above the 23.7-min measured queue median (landing-v2 §12).
BACKGROUND_SLICE_MIN = 28

# One GraphQL read per poll. Mergeability polls every 5 s (wait-mergeable.py); a queued
# PR waits for its merge group's proof, minutes long, so 30 s makes 6x fewer reads per
# minute (120 an hour, far inside GitHub's 5,000) and still notices a merge well under
# a minute after it, against a proof that takes several.
POLL_S = 30

# The longest a `gh` call may take: the same 30 s release-run.py measured against
# (`gh` reads of 0.4-0.9 s from this machine, 2026-10-20). Near a stop a call gets less.
GH_CALL_TIMEOUT_S = 30

# GitHub's dispatch of a merge group: the queue creates the group branch and starts its
# workflow runs. Reasoned, not measured: GitHub registers a run 3-22 s after its event
# (release-run.py FIND_DEADLINE_S, 45 tag pushes), and five minutes leaves room for a
# queue that waits to fill a group (`minimumEntriesToMergeWaitTime`) on a quiet repo.
DISPATCH_GRACE_S = 5 * 60

# Read in one page: GitHub's REST maximum per page (docs.github.com, "Using pagination
# in the REST API"). A queue's newest merge-group runs, of every workflow, are on it.
RUNS_PER_PAGE = 100

# The repository rules of one branch fit one page of the same REST maximum: a ruleset
# holds a handful of rule types, and a branch rarely matches more than a few rulesets.
RULES_PER_PAGE = 100

# A PR read out of the queue with nothing in its timeline saying why is called removed
# only after this long. GitHub writes a merge's removal (reason `merged`) and its
# MergedEvent within 1 s of each other (84 merges in EndoxiaBV/Endoxia, read
# 2026-12-20), so a record still absent two polls later is not a merge being written.
UNRECORDED_S = 2 * POLL_S

# The newest timeline events of the kinds below, in one page: the newest enqueue and
# everything since it are in it (a PR is enqueued a handful of times at most).
TIMELINE_LAST = 30

NOT_SUCCEEDED = ("failure", "timed_out", "cancelled", "startup_failure", "action_required")

PR_QUERY = (
    "query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name){"
    "pullRequest(number:$number){id state headRefOid baseRefName isInMergeQueue "
    "mergeCommit{oid} autoMergeRequest{enabledAt} "
    "mergeQueueEntry{state position enqueuedAt estimatedTimeToMerge} "
    f"timelineItems(last:{TIMELINE_LAST},itemTypes:[ADDED_TO_MERGE_QUEUE_EVENT,REMOVED_FROM_MERGE_QUEUE_EVENT,"
    "AUTO_MERGE_ENABLED_EVENT,AUTO_MERGE_DISABLED_EVENT,MERGED_EVENT,CLOSED_EVENT]){nodes{__typename "
    "... on RemovedFromMergeQueueEvent{reason} "
    "... on MergedEvent{mergeRefName commit{oid}}}}}}}"
)
QUEUE_QUERY = (
    "query($owner:String!,$name:String!,$branch:String!){repository(owner:$owner,name:$name){"
    "mergeQueue(branch:$branch){configuration{checkResponseTimeout mergeMethod maximumEntriesToBuild} "
    "entries(first:1){totalCount}}}}"
)
DEQUEUE_MUTATION = (
    "mutation($id:ID!){dequeuePullRequest(input:{id:$id}){mergeQueueEntry{state position}}}"
)
DISABLE_AUTO_MERGE_MUTATION = (
    "mutation($id:ID!){disablePullRequestAutoMerge(input:{pullRequestId:$id}){pullRequest{number}}}"
)


def _call_timeout(stop: float, now: float) -> float:
    """release-run.py's rule: a call may start up to the stop and run one call past it."""
    if now > stop:
        return 0.0
    return min(GH_CALL_TIMEOUT_S, stop + GH_CALL_TIMEOUT_S - now)


def gh_json(args: list[str], timeout: float = GH_CALL_TIMEOUT_S) -> object | None:
    """`gh <args>` parsed as JSON, or None when it failed, timed out or had no time."""
    if timeout <= 0:
        return None
    try:
        out = subprocess.run(["gh", *args], capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    try:
        return json.loads(out.stdout.decode("utf-8"))
    except ValueError:
        return None


def _graphql(query: str, fields: dict[str, str], ints: dict[str, str] | None = None,
             timeout: float = GH_CALL_TIMEOUT_S) -> dict | None:
    """The `data` of a GraphQL request, None when it failed or GitHub answered errors."""
    args = ["api", "graphql", "-f", f"query={query}"]
    for key, value in fields.items():
        args += ["-f", f"{key}={value}"]
    for key, value in (ints or {}).items():
        args += ["-F", f"{key}={value}"]
    got = gh_json(args, timeout)
    if not isinstance(got, dict) or got.get("errors") or not isinstance(got.get("data"), dict):
        return None
    return got["data"]


def repo_info(repo: str, timeout: float = GH_CALL_TIMEOUT_S) -> tuple[str, str] | None:
    """(owner/name, default branch) of `repo`."""
    got = gh_json(["repo", "view", repo, "--json", "nameWithOwner,defaultBranchRef"],
                  timeout)
    if not isinstance(got, dict) or not got.get("nameWithOwner"):
        return None
    return str(got["nameWithOwner"]), str((got.get("defaultBranchRef") or {}).get("name") or "")


def _split(slug: str) -> tuple[str, str]:
    owner, name = slug.split("/", 1)
    return owner, name


# --- mode -------------------------------------------------------------------------

def mode(repo: str, branch: str | None) -> tuple[int, str]:
    info = repo_info(repo)
    if info is None:
        return 2, "merge_queue=unknown: `gh repo view` failed; STOP and report, never guess the path"
    slug, default = info
    branch = branch or default
    if not branch:
        return 2, f"merge_queue=unknown repo={slug}: no default branch read; pass --branch"
    rules = gh_json(["api", f"repos/{slug}/rules/branches/{branch}?per_page={RULES_PER_PAGE}"])
    if not isinstance(rules, list):
        return 2, (f"merge_queue=unknown repo={slug} branch={branch}: the branch's rules could not be "
                   "read; STOP and report, never guess the path")
    if any(isinstance(r, dict) and r.get("type") == "merge_queue" for r in rules):
        owner, name = _split(slug)
        data = _graphql(queued_repos.IS_ON_QUERY, {"owner": owner, "name": name, "branch": branch})
        stop = queued_repos.off(slug, branch, queued_repos.is_on({"data": data}))
        if stop:
            return 2, f"merge_queue=off branch={branch} repo={slug}: {stop}"
        return 0, f"merge_queue=required branch={branch} repo={slug}"
    if queued_repos.requires_queue(slug):
        return 2, f"merge_queue=gone branch={branch} repo={slug}: {queued_repos.gone(slug, branch)}"
    return 1, f"merge_queue=none branch={branch} repo={slug}"


# --- await ------------------------------------------------------------------------

def read_pr(slug: str, pr: str, timeout: float) -> dict | None:
    owner, name = _split(slug)
    data = _graphql(PR_QUERY, {"owner": owner, "name": name}, {"number": pr}, timeout)
    node = ((data or {}).get("repository") or {}).get("pullRequest")
    return node if isinstance(node, dict) else None


def read_queue(slug: str, branch: str, timeout: float) -> dict | None:
    owner, name = _split(slug)
    data = _graphql(QUEUE_QUERY, {"owner": owner, "name": name, "branch": branch}, None, timeout)
    queue = ((data or {}).get("repository") or {}).get("mergeQueue")
    return queue if isinstance(queue, dict) else None


def derive_until(view: dict, queue: dict, wall_now: float) -> float | None:
    """The absolute bound of the wait, read once at its first call.

    Worst case, every group ahead of this PR runs to the queue's check timeout once
    before this PR's own group is built, and that group runs to the timeout too:
    (position) x checkResponseTimeout + one checkResponseTimeout for this entry, plus
    DISPATCH_GRACE_S for GitHub to start the groups. GraphQL's `checkResponseTimeout`
    is in SECONDS, whatever its description says: EndoxiaBV/Endoxia's ruleset reads
    `check_response_timeout_minutes: 338` over REST and `checkResponseTimeout: 20280`
    over GraphQL (both read 2026-12-12). The position is read once, here,
    and never re-derived: a queue that moves only shortens the real wait. `position`
    counts from 1 at the head (if it counts from 0 the bound is one timeout tighter
    and still covers every group ahead: GitHub does not say which). A PR not in the
    queue yet (auto-merge waits for its own required check) joins behind every entry
    now queued, and its own check gets one more timeout."""
    timeout_s = (queue.get("configuration") or {}).get("checkResponseTimeout")
    if not isinstance(timeout_s, int) or timeout_s <= 0:
        return None
    entry = view.get("mergeQueueEntry") or {}
    if isinstance(entry.get("position"), int):
        ahead = max(0, entry["position"])
        own_check = 0
    else:
        ahead = int(((queue.get("entries") or {}).get("totalCount")) or 0)
        own_check = 1
    return wall_now + (ahead + 1 + own_check) * timeout_s + DISPATCH_GRACE_S


def _timeline(view: dict) -> list[dict]:
    return [n for n in ((view.get("timelineItems") or {}).get("nodes") or []) if isinstance(n, dict)]


def merge_record(view: dict) -> dict | None:
    """The PR's MergedEvent from the same read, or None. A PR merges once, so one
    anywhere in the timeline is its merge."""
    return next((n for n in _timeline(view) if n.get("__typename") == "MergedEvent"), None)


def why_it_left(view: dict) -> tuple[str, dict]:
    """What GitHub's timeline records about a PR read out of the queue and not merged
    (merge_record is judged first): ("merging", the removal for reason `merged`),
    ("removed", {"reason": …}) or ("unrecorded", {}).

    Everything counts only since the PR's newest enqueue (an earlier enqueue's removal
    is history), newest first. The nodes come oldest first; the order of a merge's own
    events varies (in EndoxiaBV/Endoxia the removal comes before, between or after
    Merged and Closed), so a `merged` removal may be read before its MergedEvent."""
    nodes = _timeline(view)
    kind = lambda n: n.get("__typename")  # noqa: E731
    starts = [i for i, n in enumerate(nodes) if kind(n) in ("AddedToMergeQueueEvent", "AutoMergeEnabledEvent")]
    since = nodes[starts[-1] + 1:] if starts else nodes
    removals = [n for n in since if kind(n) == "RemovedFromMergeQueueEvent"]
    if removals:
        reason = str(removals[-1].get("reason") or "unread")
        return ("merging", removals[-1]) if reason.lower() == "merged" else ("removed", {"reason": reason})
    if any(kind(n) == "AutoMergeDisabledEvent" for n in since):
        return "removed", {"reason": "auto_merge_disabled"}
    if any(kind(n) == "ClosedEvent" for n in since):
        return "removed", {"reason": "closed"}
    return "unrecorded", {}


def _same(head: str, other: str) -> bool:
    return bool(other) and (other.startswith(head) or head.startswith(other))


def _stamp(text: object) -> datetime | None:
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None


def failing_group_runs(slug: str, pr: str, base: str, enqueued_at: str | None, stop: float,
                       clock=time.monotonic) -> list[str]:
    """The workflow runs of this PR's newest merge group since its enqueue that did not
    succeed, one line each; or one line saying what is known instead.

    `enqueued_at` is the entry's `enqueuedAt` as last read: a group created before it
    belongs to an earlier enqueue of the same PR and explains nothing now. Unread, the
    newest group is named with the warning that it may be an earlier one's. Both reads
    share one budget, ending at `stop` (the caller's slice plus one call), so this never
    holds the slice past what a single read may."""
    prefix = f"gh-readonly-queue/{base}/pr-{pr}-"
    since = _stamp(enqueued_at) if enqueued_at else None
    left = lambda: min(GH_CALL_TIMEOUT_S, stop - clock())  # noqa: E731
    runs = gh_json(["api", f"repos/{slug}/actions/runs?event=merge_group&per_page={RUNS_PER_PAGE}",
                    "--jq", "[.workflow_runs[] | {name, head_branch, head_sha, status, conclusion, "
                            "html_url, created_at}]"], left())
    if not isinstance(runs, list):
        return [f"merge_group_runs=unread: read `gh run list --event merge_group -R {slug} --limit 200`"]
    mine = [r for r in runs if isinstance(r, dict) and str(r.get("head_branch") or "").startswith(prefix)]
    if since is not None:
        mine = [r for r in mine if (_stamp(r.get("created_at")) or since) >= since]
    if not mine:
        # The page holds the newest runs: on a full one, this PR's may be just past it.
        if len(runs) >= RUNS_PER_PAGE:
            return [f"merge_group_runs=unread: no run of {prefix}* among the newest {RUNS_PER_PAGE} merge "
                    f"group runs; read `gh run list --event merge_group -R {slug} --limit 500`"]
        return [f"merge_group_runs=none for {prefix}*{' since ' + enqueued_at if since else ''}: no group "
                "of this PR ran a workflow (a conflict with main, a timeout before dispatch, or a manual "
                "dequeue)"]
    # This PR's newest run is on the page (every newer run is), so its group's commit is
    # known; the group itself is read whole by that commit, never judged from the page.
    newest = max(mine, key=lambda r: str(r.get("created_at") or ""))
    sha = str(newest.get("head_sha") or "")
    read_group = f"read `gh run list -R {slug} --commit {sha}`"
    group = gh_json(["api", f"repos/{slug}/actions/runs?event=merge_group&head_sha={sha}&per_page={RUNS_PER_PAGE}",
                     "--jq", "[.workflow_runs[] | {name, head_branch, head_sha, status, conclusion, "
                             "html_url, created_at}]"], left())
    group = [r for r in group if isinstance(r, dict)] if isinstance(group, list) else None
    if not group or len(group) >= RUNS_PER_PAGE:
        return [f"merge_group_runs=unread group={newest.get('head_branch')}: its runs could not be read "
                f"whole; {read_group}"]
    bad = [r for r in group if r.get("status") == "completed" and r.get("conclusion") in NOT_SUCCEEDED]
    running = [r for r in group if r.get("status") != "completed"]
    states = ", ".join(sorted({f"{r.get('name')}={r.get('conclusion') or r.get('status')}" for r in group}))
    lines = [f"merge_group_run={r.get('html_url')} name={r.get('name')} conclusion={r.get('conclusion')}"
             for r in sorted(bad, key=lambda r: str(r.get("name")))]
    if running:
        # Reported beside a failure too: an unfinished required run may be what removed it.
        lines.append(f"merge_group_runs=running group={newest.get('head_branch')} ({states}): the group's runs "
                     f"had not finished when the PR left the queue; read them once they end: {read_group}")
    if not lines:
        lines.append(f"merge_group_runs=no-failure group={newest.get('head_branch')} ({states}): GitHub "
                     "removed the PR for another reason (a check that never reported, a conflict, a dequeue)")
    if since is None:
        # Whatever the group shows, it may be an earlier enqueue's.
        lines.append(f"merge_group_runs=enqueue-unread group created {newest.get('created_at')}: this "
                     "entry's enqueue time was not read, so the group may be an earlier enqueue's")
    return lines


def await_merge(pr: str, head: str, repo: str, slice_s: float, until: float | None,
                poll_s: float = POLL_S, deadline_s: float | None = None,
                clock=time.monotonic, sleep=time.sleep, wall=time.time,
                base: str | None = None) -> tuple[int, str]:
    start = clock()
    slice_end = start + slice_s
    info = repo_info(repo, _call_timeout(slice_end, clock()))
    if info is None:
        return 2, "merge_queue_await unread: `gh repo view` failed; run the same command again"
    slug = info[0]
    state, position, entry_state = "unknown", "-", "-"
    # The entry's enqueue time as last read: a removal is explained only by a group
    # built since (an earlier enqueue's failed group is not this one's cause).
    enqueued_at: str | None = None
    # Whether any read of the PR answered in this slice: a slice that read nothing
    # claims nothing about the PR (landing-v2-read #13).
    answered = False
    # When a read first saw the PR out of the queue with no record of why (UNRECORDED_S).
    out_since: float | None = None
    while True:
        view = read_pr(slug, pr, _call_timeout(slice_end, clock()))
        if view is not None:
            answered = True
            state = str(view.get("state") or "unknown")
            entry = view.get("mergeQueueEntry") or {}
            entry_state = str(entry.get("state") or "-")
            position = str(entry.get("position") if entry.get("position") is not None else "-")
            enqueued_at = str(entry.get("enqueuedAt") or "") or enqueued_at
            current = str(view.get("headRefOid") or "")
            # A merge is a merge whether the state says it yet or only its MergedEvent
            # does (the entry leaves and the state turns MERGED in the same second, not
            # atomically): both are judged here, before the head and the open base.
            recorded = merge_record(view) if state != "MERGED" else None
            merged = state == "MERGED" or recorded is not None
            if merged:
                if recorded is None:
                    merge_oid = (view.get("mergeCommit") or {}).get("oid") or "-"
                    actual_base = str(view.get("baseRefName") or "")
                else:
                    merge_oid = (recorded.get("commit") or {}).get("oid") or "-"
                    actual_base = str(recorded.get("mergeRefName") or "")
                if base is not None and actual_base != base:
                    drift = f" head_moved head={current or '-'} expected_head={head}" if not _same(head, current) else ""
                    return 7, (f"landed_elsewhere base={actual_base or '-'} commit={merge_oid} pr={pr}{drift} "
                               f"(expected {base}): PR merged into {actual_base or '-'}, not {base}; "
                               "report it first and undo nothing yourself")
            if not _same(head, current):
                return 4, (f"head_moved pr={pr} head={current or '-'} (expected {head}) state={state}: "
                           "someone pushed; STOP and report the unreviewed head")
            if merged:
                return 0, f"merged={merge_oid} pr={pr}"
            if state == "OPEN" and base is not None and view.get("baseRefName") != base:
                return 8, (f"base_moved pr={pr} base={view.get('baseRefName') or '-'} "
                           f"expected={base}. Stop and report the changed target.")
            pending = bool(view.get("isInMergeQueue")) or view.get("autoMergeRequest") is not None
            out = state != "OPEN" or not pending
            why, record = why_it_left(view) if out else ("queued", {})
            if why == "unrecorded":
                out_since = clock() if out_since is None else out_since
                if clock() - out_since >= UNRECORDED_S:
                    why, record = "removed", {"reason": "unrecorded"}
            else:
                out_since = None
            if why in ("merging", "unrecorded"):
                # Not a verdict: the merge being written, or a record not there yet.
                entry_state = "left:merged" if why == "merging" else "left:unrecorded"
            if why == "removed":
                lines = [f"removed pr={pr} state={state} queued=no auto_merge=off reason={record['reason']}"]
                lines += failing_group_runs(slug, pr, str(view.get("baseRefName") or ""), enqueued_at,
                                            slice_end + GH_CALL_TIMEOUT_S, clock)
                return 3, "\n".join(lines)
            if until is None:
                # Still waiting: the bound, read once (a verdict above needs none).
                if deadline_s is not None:
                    until = wall() + deadline_s
                else:
                    queue = read_queue(slug, str(view.get("baseRefName") or ""), _call_timeout(slice_end, clock()))
                    until = derive_until(view, queue, wall()) if queue else None
                    if until is None:
                        return 2, (f"merge_queue_await unread pr={pr}: the queue of "
                                   f"{view.get('baseRefName')} or its checkResponseTimeout could not be read")
        now = clock()
        at_bound = until is not None and wall() >= until
        if not answered and (at_bound or now >= slice_end):
            again = f"; run this same command again with --until {until:.0f}" if until is not None else \
                "; run this same command again"
            return 2, (f"merge_queue_await unread pr={pr}: no read of the PR answered in this slice, so "
                       f"nothing about it is known{again}")
        if at_bound:
            return 5, (f"merge_queue_await_deadline merge not observed pr={pr} state={state} "
                       f"entry={entry_state} position={position} (as last read): the bound derived from the "
                       "queue's check timeout passed; this is not done")
        if now >= slice_end:
            left = max(0.0, until - wall())
            return 6, (f"merge_queue_still_queued pr={pr} state={state} entry={entry_state} "
                       f"position={position} {left / 60:.0f}min left of the bound: run this same "
                       f"command again with --until {until:.0f}")
        pause = min(poll_s, slice_end - now)
        if until is not None:
            pause = min(pause, max(0.0, until - wall()))
        sleep(max(pause, 0.0))


# --- queued -----------------------------------------------------------------------

def queued(pr: str, repo: str) -> tuple[int, str]:
    info = repo_info(repo)
    if info is None:
        return 2, "queued unread: `gh repo view` failed"
    view = read_pr(info[0], pr, GH_CALL_TIMEOUT_S)
    if view is None or not view.get("id"):
        return 2, f"queued unread: PR {pr} of {info[0]} could not be read"
    if view.get("isInMergeQueue") or view.get("autoMergeRequest") is not None:
        return 0, f"queued=yes pr={pr}"
    return 1, f"queued=no pr={pr}"


# --- dequeue ----------------------------------------------------------------------

def dequeue(pr: str, repo: str) -> tuple[int, str]:
    info = repo_info(repo)
    if info is None:
        return 2, "dequeue failed: `gh repo view` failed"
    slug = info[0]
    view = read_pr(slug, pr, GH_CALL_TIMEOUT_S)
    if view is None or not view.get("id"):
        return 2, f"dequeue failed: PR {pr} of {slug} could not be read"
    done = []
    if view.get("isInMergeQueue"):
        if _graphql(DEQUEUE_MUTATION, {"id": str(view["id"])}) is None:
            return 2, f"dequeue failed: `dequeuePullRequest` for PR {pr} answered an error"
        done.append("removed from the merge queue")
    if view.get("autoMergeRequest") is not None:
        if _graphql(DISABLE_AUTO_MERGE_MUTATION, {"id": str(view["id"])}) is None:
            return 2, f"dequeue failed: `disablePullRequestAutoMerge` for PR {pr} answered an error"
        done.append("auto-merge turned off")
    if not done:
        return 1, f"dequeued=nothing pr={pr}: it was neither queued nor waiting to be"
    return 0, f"dequeued pr={pr}: " + ", ".join(done) + "; land it again with `gh pr merge` once pushed"


# --- entry point ------------------------------------------------------------------

def _bound(text: str) -> float:
    value = float(text)
    if not (math.isfinite(value) and value > 0):
        raise argparse.ArgumentTypeError(f"{text!r} is not a finite number above 0")
    return value


def _repo(text: str) -> str:
    # Never empty: gh reads an absent repository as its default one (landing-v2-read #3).
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", text):
        raise argparse.ArgumentTypeError(f"{text!r} is not owner/name")
    return text


def _pr(text: str) -> str:
    if not re.fullmatch(r"\d+", text):
        raise argparse.ArgumentTypeError(f"{text!r} is not a PR number")
    return text


def _branch(text: str) -> str:
    if not text or any(ch.isspace() for ch in text):
        raise argparse.ArgumentTypeError(f"{text!r} is not a branch name")
    return text


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("mode")
    m.add_argument("--repo", required=True, type=_repo, help="owner/name of the repository (origin's)")
    m.add_argument("--branch")
    a = sub.add_parser("await")
    a.add_argument("pr", type=_pr)
    a.add_argument("--head", required=True)
    a.add_argument("--repo", required=True, type=_repo, help="owner/name of the PR's repository (as `publish` printed it)")
    a.add_argument("--base", type=_branch, help="expected base branch (`publish` prints `base=`); exits 7 if merged elsewhere")
    a.add_argument("--slice-min", type=float,
                   help=f"required: end this call after this long with exit 6 (at most {BACKGROUND_SLICE_MIN})")
    a.add_argument("--until", type=_bound, help="the absolute bound (epoch s) the first call printed")
    a.add_argument("--deadline-s", type=_bound, help="override the derived bound (tests)")
    a.add_argument("--poll-s", type=_bound, default=POLL_S)
    q = sub.add_parser("queued")
    q.add_argument("pr", type=_pr)
    q.add_argument("--repo", required=True, type=_repo, help="owner/name of the PR's repository")
    d = sub.add_parser("dequeue")
    d.add_argument("pr", type=_pr)
    d.add_argument("--repo", required=True, type=_repo, help="owner/name of the PR's repository (as `publish` printed it)")
    args = ap.parse_args(argv)
    if args.cmd == "await" and not (args.slice_min and 0 < args.slice_min <= BACKGROUND_SLICE_MIN):
        a.error(f"--slice-min is required, above 0 and at most {BACKGROUND_SLICE_MIN}: run `await` in the "
                f"background with `--slice-min {BACKGROUND_SLICE_MIN}`; on exit 6 run the same command again "
                "with the --until it prints")
    if args.cmd == "mode":
        code, line = mode(args.repo, args.branch)
    elif args.cmd == "await":
        code, line = await_merge(args.pr, args.head, args.repo, args.slice_min * 60, args.until,
                                 args.poll_s, args.deadline_s, base=args.base)
    elif args.cmd == "queued":
        code, line = queued(args.pr, args.repo)
    else:
        code, line = dequeue(args.pr, args.repo)
    print(line, flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
