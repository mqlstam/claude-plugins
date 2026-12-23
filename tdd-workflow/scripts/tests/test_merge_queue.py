"""Tests for merge-queue.py and wait-mergeable.py's --queue mode (slice 989)."""
import importlib.util
import io
import os
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SCRIPTS, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


mq = load("merge_queue", "merge-queue.py")
wm = load("wait_mergeable_q", "wait-mergeable.py")

HEAD = "abc1234def"
M = "f" * 40
WALL0 = 1_800_000_000.0


class Clock:
    """One clock for monotonic and wall time, advanced by sleep."""

    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def wall(self):
        return WALL0 + self.t

    def sleep(self, s):
        self.t += s


def pr(state="OPEN", head=HEAD, queued=True, auto=False, position=2, entry="QUEUED", merge=None,
       enqueued="2026-11-02T09:00:00Z", base="main", timeline=None):
    """One read of the PR. `timeline` is its queue events, oldest first; a PR read out of
    the queue gets, unless given, the record of a failed merge group (a genuine removal)."""
    if timeline is None:
        timeline = [added()] if queued or auto or state == "MERGED" else [added(), removed("failed_checks")]
    return {"id": "PR_1", "state": state, "headRefOid": head, "baseRefName": base,
            "isInMergeQueue": queued, "mergeCommit": {"oid": merge} if merge else None,
            "autoMergeRequest": {"enabledAt": "2026-11-02T10:00:00Z"} if auto else None,
            "mergeQueueEntry": {"state": entry, "position": position, "enqueuedAt": enqueued} if queued else None,
            "timelineItems": {"nodes": timeline}}


def added(at="2026-11-02T09:00:00Z"):
    return {"__typename": "AddedToMergeQueueEvent", "createdAt": at}


def removed(reason, at="2026-11-02T10:00:00Z"):
    return {"__typename": "RemovedFromMergeQueueEvent", "createdAt": at, "reason": reason}


def merged_event(commit=M, ref="main", at="2026-11-02T10:00:00Z"):
    return {"__typename": "MergedEvent", "createdAt": at, "mergeRefName": ref, "commit": {"oid": commit}}


def closed(at="2026-11-02T10:00:00Z"):
    return {"__typename": "ClosedEvent", "createdAt": at}


def queue(timeout_s=3600, total=3):
    return {"configuration": {"checkResponseTimeout": timeout_s, "mergeMethod": "SQUASH"},
            "entries": {"totalCount": total}}


class FakeGh:
    """What `gh` answers, routed by the call; `prs` is the sequence of PR reads."""

    def __init__(self, prs, queue_answer=None, runs=None, rules=None, repo=("o/r", "main"),
                 mutation_ok=True):
        self.prs = list(prs)
        self.queue = queue_answer if queue_answer is not None else queue()
        self.runs = runs
        self.rules = rules
        self.repo = repo
        self.mutation_ok = mutation_ok
        self.calls = []

    def __call__(self, args, timeout=30):
        self.calls.append(args)
        if args[:2] == ["repo", "view"]:
            return None if self.repo is None else {"nameWithOwner": self.repo[0],
                                                   "defaultBranchRef": {"name": self.repo[1]}}
        if args[:2] == ["api", "graphql"]:
            query = args[3]
            if "mutation" in query:
                return {"data": {"x": {}}} if self.mutation_ok else {"errors": [{"message": "no"}]}
            if mq.queued_repos.IS_ON_QUERY in query:
                return {"data": {"repository": {"pullRequests": {"nodes": [{"isMergeQueueEnabled": True}]}}}}
            if "mergeQueue(branch" in query:
                return {"data": {"repository": {"mergeQueue": self.queue}}}
            view = self.prs.pop(0) if len(self.prs) > 1 else self.prs[0]
            return None if view is None else {"data": {"repository": {"pullRequest": view}}}
        if args[0] == "api" and "/rules/branches/" in args[1]:
            return self.rules
        if args[0] == "api" and "actions/runs?event=merge_group" in args[1]:
            if "head_sha=" in args[1] and isinstance(self.runs, list):
                sha = args[1].split("head_sha=", 1)[1].split("&", 1)[0]
                return [r for r in self.runs if r.get("head_sha") == sha]
            return self.runs
        raise AssertionError(f"unexpected gh call {args}")


def run_await(gh, slice_s=540, until=None, deadline_s=None, poll_s=30, base=None):
    clock = Clock()
    with unittest.mock.patch.object(mq, "gh_json", gh):
        result = mq.await_merge("12", HEAD, "o/r", slice_s, until, poll_s, deadline_s,
                                clock=clock.now, sleep=clock.sleep, wall=clock.wall, base=base)
    return result, clock.t


class ModeTest(unittest.TestCase):
    def mode(self, gh, branch=None):
        with unittest.mock.patch.object(mq, "gh_json", gh):
            return mq.mode("o/r", branch)

    def test_a_merge_queue_rule_is_required(self):
        gh = FakeGh([None], rules=[{"type": "pull_request"}, {"type": "merge_queue", "parameters": {}}])
        self.assertEqual(self.mode(gh), (0, "merge_queue=required branch=main repo=o/r"))
        self.assertIn("repos/o/r/rules/branches/main?per_page=100", gh.calls[1][1])

    def test_no_queue_rule_is_direct(self):
        gh = FakeGh([None], rules=[{"type": "required_status_checks"}])
        self.assertEqual(self.mode(gh, "release")[0], 1)
        self.assertIn("rules/branches/release", gh.calls[1][1])
        self.assertEqual(self.mode(FakeGh([None], rules=[]))[0], 1)

    def test_unreadable_github_is_never_a_guess(self):
        code, line = self.mode(FakeGh([None], rules=None))
        self.assertEqual(code, 2)
        self.assertIn("never guess", line)
        self.assertEqual(self.mode(FakeGh([None], repo=None))[0], 2)


class AwaitTest(unittest.TestCase):
    def test_open_retarget_voids_the_queue_instruction(self):
        for queued in (True, False):
            (code, line), _ = run_await(FakeGh([pr(queued=queued, base="hotfix")]), base="main")
            self.assertEqual(code, 8)
            self.assertIn("base_moved", line)


    def test_merged_names_the_merge_commit(self):
        (code, line), waited = run_await(FakeGh([pr(), pr(), pr(state="MERGED", queued=False, merge=M)]))
        self.assertEqual((code, line, waited), (0, f"merged={M} pr=12", 60))

    def test_auto_merge_waiting_for_its_own_check_keeps_waiting(self):
        gh = FakeGh([pr(queued=False, auto=True), pr(), pr(state="MERGED", queued=False, merge=M)])
        (code, _), _ = run_await(gh)
        self.assertEqual(code, 0)

    def test_removed_from_the_queue_names_the_failing_group_run(self):
        runs = [
            {"name": "Merge result proof", "head_branch": "gh-readonly-queue/main/pr-12-aaa", "head_sha": "s1",
             "status": "completed", "conclusion": "failure", "html_url": "https://x/runs/1",
             "created_at": "2026-11-02T10:00:00Z"},
            {"name": "Merge result proof", "head_branch": "gh-readonly-queue/main/pr-12-bbb", "head_sha": "s2",
             "status": "completed", "conclusion": "failure", "html_url": "https://x/runs/2",
             "created_at": "2026-11-02T11:00:00Z"},
            {"name": "Lint", "head_branch": "gh-readonly-queue/main/pr-12-bbb", "head_sha": "s2",
             "status": "completed", "conclusion": "success", "html_url": "https://x/runs/3",
             "created_at": "2026-11-02T11:00:01Z"},
            {"name": "Merge result proof", "head_branch": "gh-readonly-queue/main/pr-120-ccc", "head_sha": "s3",
             "status": "completed", "conclusion": "failure", "html_url": "https://x/runs/4",
             "created_at": "2026-11-02T12:00:00Z"},
        ]
        (code, line), _ = run_await(FakeGh([pr(), pr(queued=False)], runs=runs))
        self.assertEqual(code, 3)
        lines = line.splitlines()
        self.assertEqual(lines[0], "removed pr=12 state=OPEN queued=no auto_merge=off reason=failed_checks")
        self.assertEqual(lines[1:], ["merge_group_run=https://x/runs/2 name=Merge result proof conclusion=failure"],
                         "the newest group of THIS PR only (pr-120 is another PR)")

    def test_removed_without_a_readable_run_says_so(self):
        (code, line), _ = run_await(FakeGh([pr(queued=False)], runs=None))
        self.assertEqual(code, 3)
        self.assertIn("merge_group_runs=unread", line)
        (code, line), _ = run_await(FakeGh([pr(queued=False)], runs=[]))
        self.assertIn("merge_group_runs=none", line)

    def test_a_closed_pr_is_removed(self):
        (code, line), _ = run_await(FakeGh([pr(state="CLOSED", queued=False)], runs=[]))
        self.assertEqual(code, 3)
        self.assertIn("state=CLOSED", line)

    def test_a_moved_head_stops_the_wait(self):
        (code, line), _ = run_await(FakeGh([pr(head="0ther")]))
        self.assertEqual(code, 4)
        self.assertIn("head_moved pr=12 head=0ther", line)

    def test_the_slice_ends_with_a_resumable_bound(self):
        (code, line), waited = run_await(FakeGh([pr()]), slice_s=90)
        self.assertEqual((code, waited), (6, 90))
        # Position 2 behind a 60 min timeout: (2 + 1) x 60 min + 5 min grace.
        until = WALL0 + 3 * 3600 + 300
        self.assertIn(f"--until {until:.0f}", line)
        self.assertIn("merge_queue_still_queued pr=12 state=OPEN entry=QUEUED position=2", line)
        # The next slice carries the same bound and ends at it with exit 5.
        (code, line), waited = run_await(FakeGh([pr()]), until=WALL0 + 120)
        self.assertEqual((code, waited), (5, 120))
        self.assertIn("merge_queue_await_deadline merge not observed pr=12 state=OPEN entry=QUEUED position=2",
                      line)

    def test_a_pr_not_queued_yet_joins_behind_every_entry(self):
        until = mq.derive_until(pr(queued=False, auto=True), queue(timeout_s=600, total=3), WALL0)
        # Three entries ahead, its own group, its own PR check: 5 x 10 min + grace.
        self.assertEqual(until, WALL0 + 5 * 600 + mq.DISPATCH_GRACE_S)
        self.assertIsNone(mq.derive_until(pr(), {"configuration": {}}, WALL0))

    def test_a_verdict_needs_no_queue_to_be_read(self):
        # Live, 2026-11-02: an already-merged PR read as exit 2 when the queue was
        # asked for its bound first.
        gh = FakeGh([pr(state="MERGED", queued=False, merge=M)], queue_answer={"configuration": {}})
        (code, line), _ = run_await(gh)
        self.assertEqual((code, line), (0, f"merged={M} pr=12"))
        (code, _), _ = run_await(FakeGh([pr(queued=False)], queue_answer={"configuration": {}}, runs=[]))
        self.assertEqual(code, 3)

    def test_an_unreadable_queue_config_stops_at_the_first_call(self):
        (code, line), _ = run_await(FakeGh([pr()], queue_answer={"configuration": {}}))
        self.assertEqual(code, 2)
        self.assertIn("checkResponseTimeout", line)

    def test_the_deadline_override_and_the_poll(self):
        (code, _), waited = run_await(FakeGh([pr()]), deadline_s=65)
        self.assertEqual((code, waited), (5, 65))
        self.assertEqual(mq.POLL_S, 30)

    def test_github_silent_for_a_whole_slice_is_not_a_verdict(self):
        (code, line), waited = run_await(FakeGh([None]), slice_s=60)
        self.assertEqual((code, waited), (2, 60))

    def test_await_requires_a_bounded_background_slice(self):
        for argv in (["await", "12", "--head", HEAD, "--repo", "o/r"],
                     ["await", "12", "--head", HEAD, "--repo", "o/r", "--slice-min", "29"]):
            with unittest.mock.patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit) as ctx:
                mq.main(argv)
            self.assertEqual(ctx.exception.code, 2)
        gh = FakeGh([pr(state="MERGED", queued=False, merge=M)])
        with unittest.mock.patch.object(mq, "gh_json", gh), unittest.mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(mq.main(["await", "12", "--head", HEAD, "--repo", "o/r", "--base", "main",
                                      "--slice-min", "28"]), 0)

    def test_landed_on_another_base_exits_nonzero_with_landed_elsewhere_first(self):
        # Retargeted after settle and merged into another branch (landing-v2 §3, §11).
        (code, line), _ = run_await(
            FakeGh([pr(state="MERGED", queued=False, merge=M, base="hotfix")]), base="main"
        )
        self.assertEqual(code, 7)
        self.assertTrue(line.splitlines()[0].startswith(f"landed_elsewhere base=hotfix commit={M}"), line)
        (code, line), _ = run_await(
            FakeGh([pr(state="MERGED", head="other", queued=False, merge=M, base="hotfix")]), base="main"
        )
        self.assertEqual(code, 7)
        self.assertTrue(line.startswith(f"landed_elsewhere base=hotfix commit={M}"))
        self.assertIn("head_moved", line)
        self.assertIn("other", line)
        # Merged into the base it was given: exit 0.
        (code, line), _ = run_await(
            FakeGh([pr(state="MERGED", queued=False, merge=M, base="main")]), base="main"
        )
        self.assertEqual((code, line), (0, f"merged={M} pr=12"))


class MergedWhileReadOutOfTheQueueTest(unittest.TestCase):
    """EndoxiaBV/Endoxia #4764, 2026-12-20 06:48:49Z: one read saw the entry gone and the
    PR still OPEN, and 1.24.0 reported `removed` for a PR the queue had merged. GitHub's
    record of why the entry left decides; a read of the PR's state alone does not."""

    def test_a_merge_recorded_before_the_state_turns_merged_is_exit_0(self):
        # #4764's own timeline: added, merged into main, closed, removed (reason merged).
        out = pr(queued=False, timeline=[added(), merged_event(), closed(), removed("merged")])
        (code, line), waited = run_await(FakeGh([pr(), out]))
        self.assertEqual((code, line, waited), (0, f"merged={M} pr=12", 30))

    def test_a_removal_for_a_merge_waits_for_the_merge_commit(self):
        # In 22 of 100 Endoxia PRs the `merged` removal is recorded before the MergedEvent.
        out = pr(queued=False, timeline=[added(), removed("merged")])
        gh = FakeGh([pr(), out, pr(state="MERGED", queued=False, merge=M)])
        (code, line), waited = run_await(gh)
        self.assertEqual((code, line, waited), (0, f"merged={M} pr=12", 60))

    def test_the_recorded_merge_keeps_the_base_check(self):
        # Retargeted to hotfix and merged there, read before the state turns MERGED:
        # GitHub's shape then has baseRefName = mergeRefName = hotfix. It is landed
        # elsewhere (7), never base_moved (8), and a moved head is named, as for MERGED.
        out = pr(queued=False, base="hotfix", timeline=[added(), merged_event(ref="hotfix"), removed("merged")])
        (code, line), _ = run_await(FakeGh([out]), base="main")
        self.assertEqual(code, 7)
        self.assertTrue(line.startswith(f"landed_elsewhere base=hotfix commit={M} pr=12 (expected main)"), line)
        moved = pr(queued=False, base="hotfix", head="0ther", timeline=[added(), merged_event(ref="hotfix")])
        (code, line), _ = run_await(FakeGh([moved]), base="main")
        self.assertEqual(code, 7)
        self.assertIn("head_moved head=0ther", line)
        into_hotfix = pr(queued=False, base="hotfix",
                         timeline=[added(), merged_event(ref="hotfix"), removed("merged")])
        (code, line), _ = run_await(FakeGh([into_hotfix]), base="hotfix")
        self.assertEqual((code, line), (0, f"merged={M} pr=12"))

    def test_a_genuine_removal_is_still_exit_3_with_github_s_reason(self):
        for reason in ("failed_checks", "merge_conflict", "manual"):
            out = pr(queued=False, timeline=[added(), removed(reason)])
            (code, line), waited = run_await(FakeGh([pr(), out], runs=[]))
            self.assertEqual((code, waited), (3, 30), reason)
            self.assertEqual(line.splitlines()[0],
                             f"removed pr=12 state=OPEN queued=no auto_merge=off reason={reason}")

    def test_an_earlier_enqueue_s_merged_removal_does_not_hide_this_one(self):
        # Removed (merged) is read only after the newest enqueue; before it, it is history.
        out = pr(queued=False, timeline=[added("2026-11-02T08:00:00Z"), removed("merged", "2026-11-02T08:30:00Z"),
                                          added(), removed("failed_checks")])
        (code, line), _ = run_await(FakeGh([out], runs=[]))
        self.assertEqual(code, 3)
        self.assertIn("reason=failed_checks", line.splitlines()[0])

    def test_a_closed_pr_without_a_merge_is_removed(self):
        out = pr(state="CLOSED", queued=False, timeline=[added(), removed("manual"), closed()])
        (code, line), _ = run_await(FakeGh([out], runs=[]))
        self.assertEqual(code, 3)
        self.assertIn("state=CLOSED", line)
        self.assertIn("reason=manual", line)

    def test_a_pr_out_of_the_queue_with_no_record_is_removed_only_after_the_record_bound(self):
        # Never queued, or GitHub wrote nothing: a merge being written shows within 1 s,
        # so only a record still absent after UNRECORDED_S is called a removal.
        (code, line), waited = run_await(FakeGh([pr(queued=False, timeline=[])], runs=[]))
        self.assertEqual(code, 3)
        self.assertGreaterEqual(waited, mq.UNRECORDED_S)
        self.assertLess(waited, mq.UNRECORDED_S + mq.POLL_S + 1)
        self.assertIn("reason=unrecorded", line.splitlines()[0])
        # A merge that shows up inside that bound is the merge.
        gh = FakeGh([pr(queued=False, timeline=[added()]), pr(state="MERGED", queued=False, merge=M)])
        (code, line), _ = run_await(gh)
        self.assertEqual((code, line), (0, f"merged={M} pr=12"))


class Fixes1223Test(unittest.TestCase):
    """The five 1.22.3 defects of 1.22.1 (landing-v2 §15 rows 3, 12, 13; the read's unit row)."""

    def test_the_queue_timeout_is_read_as_seconds(self):
        # Recorded live, EndoxiaBV/Endoxia 2026-12-12: GraphQL checkResponseTimeout 20280,
        # REST check_response_timeout_minutes 338 (= 20280 s). Position 1: its own group
        # and the one ahead, 2 x 20280 s, plus the dispatch grace: 40,860 s, not 2,433,900.
        until = mq.derive_until(pr(position=1), queue(timeout_s=20280, total=1), WALL0)
        self.assertEqual(until - WALL0, 40_860)

    def test_every_subcommand_refuses_to_run_without_repo(self):
        # gh's default repository held the same PR number, merged: 1.22.1 reported it.
        # `mode` and `queued` read it too until 1.22.4.
        for argv in (["await", "12", "--head", HEAD, "--slice-min", "9"], ["dequeue", "12"], ["queued", "12"],
                     ["mode"], ["mode", "--branch", "main"]):
            gh = FakeGh([pr(state="MERGED", queued=False, merge=M)])
            with unittest.mock.patch.object(mq, "gh_json", gh), \
                    unittest.mock.patch("sys.stderr", io.StringIO()), \
                    unittest.mock.patch("sys.stdout", io.StringIO()):
                with self.assertRaises(SystemExit, msg=argv) as ctx:
                    mq.main(argv)
            self.assertEqual(ctx.exception.code, 2)
            self.assertEqual(gh.calls, [], "nothing is read before the repository is named")

    def test_await_reads_the_repository_it_was_given(self):
        gh = FakeGh([pr(state="MERGED", queued=False, merge=M)])
        with unittest.mock.patch.object(mq, "gh_json", gh), unittest.mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(mq.main(["await", "12", "--head", HEAD, "--slice-min", "9", "--repo", "R/r"]), 0)
        self.assertEqual(gh.calls[0][:3], ["repo", "view", "R/r"])

    def test_wait_mergeable_refuses_to_run_without_repo(self):
        reads = []
        with unittest.mock.patch.object(wm, "read", lambda *a: reads.append(a) or
                                        {"state": "OPEN", "mergeStateStatus": "CLEAN", "headRefOid": HEAD}), \
                unittest.mock.patch("sys.stderr", io.StringIO()), unittest.mock.patch("sys.stdout", io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                wm.main(["12", "--head", HEAD])
        self.assertEqual((ctx.exception.code, reads), (2, []))

    def test_wait_mergeable_reads_the_named_repository(self):
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            raise OSError("no gh here")

        with unittest.mock.patch.object(wm.subprocess, "run", fake_run):
            wm.read("12", "R/r")
        self.assertEqual(calls[0][-2:], ["--repo", "R/r"])

    @staticmethod
    def run_(name, branch, sha, status, conclusion, created, url="https://x/runs/9"):
        return {"name": name, "head_branch": branch, "head_sha": sha, "status": status,
                "conclusion": conclusion, "html_url": url, "created_at": created}

    def test_a_removal_while_the_groups_run_is_going_is_reported_as_running(self):
        runs = [self.run_("Merge result proof", "gh-readonly-queue/main/pr-12-bbb", "s2", "in_progress", None,
                          "2026-11-02T11:00:00Z"),
                self.run_("Lint", "gh-readonly-queue/main/pr-12-bbb", "s2", "completed", "success",
                          "2026-11-02T11:00:01Z")]
        (code, line), _ = run_await(FakeGh([pr(queued=False)], runs=runs))
        self.assertEqual(code, 3)
        self.assertIn("merge_group_runs=running group=gh-readonly-queue/main/pr-12-bbb", line)
        self.assertNotIn("no-failure", line)

    def test_a_group_not_on_the_page_read_is_unread_not_absent(self):
        others = [self.run_("Proof", f"gh-readonly-queue/main/pr-{900 + i}-x", f"o{i}", "completed", "success",
                            f"2026-11-02T12:{i // 60:02d}:{i % 60:02d}Z") for i in range(mq.RUNS_PER_PAGE)]
        (code, line), _ = run_await(FakeGh([pr(queued=False)], runs=others))
        self.assertEqual(code, 3)
        self.assertIn("merge_group_runs=unread: no run of gh-readonly-queue/main/pr-12-*", line)
        # The reviewer's case: this PR's lint on the page, another PR's run, then this
        # PR's failing proof past the page. The group is read whole by its commit.
        lint = self.run_("Lint", "gh-readonly-queue/main/pr-12-bbb", "s2", "completed", "success",
                         "2026-11-02T13:00:00Z")
        proof = self.run_("Merge result proof", "gh-readonly-queue/main/pr-12-bbb", "s2", "completed", "failure",
                          "2026-11-02T10:59:59Z", url="https://x/runs/101")
        gh = FakeGh([pr(queued=False)], runs=[lint, *others[:-1], proof])
        page = gh.runs[:mq.RUNS_PER_PAGE]
        real = gh.__call__

        def first_page_only(args, timeout=30):
            if args[0] == "api" and "event=merge_group&per_page" in args[1]:
                gh.calls.append(args)
                return page
            return real(args, timeout)

        (code, line), _ = run_await(first_page_only)
        self.assertEqual(code, 3)
        self.assertIn("merge_group_run=https://x/runs/101 name=Merge result proof conclusion=failure", line)
        self.assertNotIn("no-failure", line)

    def test_an_earlier_enqueues_group_does_not_explain_this_removal(self):
        # Failed at 10:00, enqueued again at 13:00, removed before a group was dispatched.
        old = self.run_("Merge result proof", "gh-readonly-queue/main/pr-12-aaa", "s1", "completed", "failure",
                        "2026-11-02T10:00:00Z")
        (code, line), _ = run_await(FakeGh([pr(enqueued="2026-11-02T13:00:00Z"), pr(queued=False)], runs=[old]))
        self.assertEqual(code, 3)
        self.assertIn("merge_group_runs=none for gh-readonly-queue/main/pr-12-* since 2026-11-02T13:00:00Z", line)
        self.assertNotIn("runs/9", line)

    def test_a_group_named_without_the_enqueue_time_says_it_may_be_older(self):
        old = self.run_("Merge result proof", "gh-readonly-queue/main/pr-12-aaa", "s1", "completed", "failure",
                        "2026-11-02T10:00:00Z")
        (code, line), _ = run_await(FakeGh([pr(queued=False)], runs=[old]))
        self.assertIn("merge_group_run=https://x/runs/9", line)
        self.assertIn("merge_group_runs=enqueue-unread", line)

    def test_the_removal_report_stays_inside_one_call_past_the_slice(self):
        # Removal seen at the slice's last read; each read takes all the time it is given.
        clock = Clock()
        failed = self.run_("Merge result proof", "gh-readonly-queue/main/pr-12-bbb", "s2", "completed", "failure",
                           "2026-11-02T11:00:00Z")
        gh = FakeGh([pr(), pr(queued=False)], runs=[failed])

        def slow(args, timeout=30):
            if args[0] == "api" and "actions/runs" in args[1]:
                clock.t += max(0.0, min(29.99, timeout))
                if timeout <= 0:
                    return None
            return gh(args, timeout)

        with unittest.mock.patch.object(mq, "gh_json", slow):
            code, line = mq.await_merge("12", HEAD, "o/r", 540, WALL0 + 9999, 539.9, None,
                                        clock=clock.now, sleep=clock.sleep, wall=clock.wall)
        self.assertEqual(code, 3)
        self.assertLessEqual(clock.t, 540 + mq.GH_CALL_TIMEOUT_S)

    def test_any_group_read_without_the_enqueue_time_carries_the_warning(self):
        ok = self.run_("Merge result proof", "gh-readonly-queue/main/pr-12-aaa", "s1", "completed", "success",
                       "2026-11-02T10:00:00Z")
        (code, line), _ = run_await(FakeGh([pr(queued=False)], runs=[ok]))
        self.assertIn("merge_group_runs=no-failure", line)
        self.assertIn("merge_group_runs=enqueue-unread", line)
        going = self.run_("Merge result proof", "gh-readonly-queue/main/pr-12-aaa", "s1", "in_progress", None,
                          "2026-11-02T10:00:00Z")
        (code, line), _ = run_await(FakeGh([pr(queued=False)], runs=[going]))
        self.assertIn("merge_group_runs=running", line)
        self.assertIn("merge_group_runs=enqueue-unread", line)

    def test_a_failure_does_not_hide_a_run_still_going(self):
        runs = [self.run_("Optional lint", "gh-readonly-queue/main/pr-12-bbb", "s2", "completed", "failure",
                          "2026-11-02T11:00:00Z"),
                self.run_("Merge result proof", "gh-readonly-queue/main/pr-12-bbb", "s2", "in_progress", None,
                          "2026-11-02T11:00:01Z")]
        (code, line), _ = run_await(FakeGh([pr(), pr(queued=False)], runs=runs))
        self.assertIn("merge_group_run=https://x/runs/9 name=Optional lint conclusion=failure", line)
        self.assertIn("merge_group_runs=running", line)
        self.assertNotIn("enqueue-unread", line)

    def test_an_empty_repo_is_refused(self):
        for argv in (["await", "12", "--head", HEAD, "--slice-min", "9", "--repo", ""], ["dequeue", "12", "--repo", ""],
                     ["queued", "12", "--repo", ""], ["mode", "--repo", ""]):
            gh = FakeGh([pr(state="MERGED", queued=False, merge=M)])
            with unittest.mock.patch.object(mq, "gh_json", gh), \
                    unittest.mock.patch("sys.stderr", io.StringIO()), \
                    unittest.mock.patch("sys.stdout", io.StringIO()):
                with self.assertRaises(SystemExit, msg=argv):
                    mq.main(argv)
            self.assertEqual(gh.calls, [])
        with unittest.mock.patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit):
            wm.main(["12", "--head", HEAD, "--repo", ""])

    def test_a_slice_without_one_answered_read_is_unread(self):
        # A continuation (its --until printed before) whose every PR read fails: 1.22.1
        # said `merge_queue_still_queued … state=unknown`.
        until = WALL0 + 3600
        (code, line), waited = run_await(FakeGh([None]), slice_s=90, until=until)
        self.assertEqual((code, waited), (2, 90))
        self.assertIn("merge_queue_await unread pr=12", line)
        self.assertIn(f"--until {until:.0f}", line)
        self.assertNotIn("still_queued", line)

    def test_the_bound_never_claims_the_pr_did_not_merge(self):
        # Every read failing up to the bound: unread, never NOT MERGED.
        (code, line), _ = run_await(FakeGh([None]), until=WALL0 + 120)
        self.assertEqual(code, 2)
        self.assertNotIn("NOT MERGED", line)
        # Reads that answered, then the bound: the merge was not observed.
        (code, line), _ = run_await(FakeGh([pr()]), until=WALL0 + 120)
        self.assertEqual(code, 5)
        self.assertIn("merge not observed", line)
        self.assertNotIn("NOT MERGED", line)


class DequeueTest(unittest.TestCase):
    def dequeue(self, gh):
        with unittest.mock.patch.object(mq, "gh_json", gh):
            return mq.dequeue("12", "o/r")

    def test_dequeues_and_turns_auto_merge_off(self):
        gh = FakeGh([pr(auto=True)])
        code, line = self.dequeue(gh)
        self.assertEqual(code, 0)
        self.assertIn("removed from the merge queue, auto-merge turned off", line)
        mutations = [c[3] for c in gh.calls if c[:2] == ["api", "graphql"] and "mutation" in c[3]]
        self.assertEqual(len(mutations), 2)
        self.assertIn("dequeuePullRequest", mutations[0])
        self.assertIn("disablePullRequestAutoMerge", mutations[1])

    def test_nothing_queued(self):
        self.assertEqual(self.dequeue(FakeGh([pr(queued=False)]))[0], 1)

    def test_a_refused_mutation_is_reported(self):
        self.assertEqual(self.dequeue(FakeGh([pr()], mutation_ok=False))[0], 2)


class QueuedTest(unittest.TestCase):
    def queued(self, gh):
        with unittest.mock.patch.object(mq, "gh_json", gh):
            return mq.queued("12", "o/r")

    def test_in_the_queue_or_waiting_to_enter_it(self):
        self.assertEqual(self.queued(FakeGh([pr()])), (0, "queued=yes pr=12"))
        self.assertEqual(self.queued(FakeGh([pr(queued=False, auto=True)])), (0, "queued=yes pr=12"))

    def test_not_queued(self):
        self.assertEqual(self.queued(FakeGh([pr(queued=False)])), (1, "queued=no pr=12"))

    def test_an_unread_pr_is_no_answer(self):
        self.assertEqual(self.queued(FakeGh([None]))[0], 2)
        self.assertEqual(self.queued(FakeGh([pr()], repo=None))[0], 2)

    def test_it_never_mutates(self):
        gh = FakeGh([pr(auto=True)])
        self.queued(gh)
        self.assertFalse([c for c in gh.calls if c[:2] == ["api", "graphql"] and "mutation" in c[3]])


class WaitMergeableQueueTest(unittest.TestCase):
    def run_wait(self, seq, deadline=180, queue=True, base=None):
        clock = Clock()
        it = iter(seq)
        with unittest.mock.patch.object(wm, "read", lambda *_a: next(it, seq[-1])):
            return wm.wait("12", HEAD, "o/r", deadline, 5, clock=clock.now, sleep=clock.sleep,
                           queue=queue, base=base), clock.t

    @staticmethod
    def view(state, base="main", pr_state="OPEN"):
        return {"state": pr_state, "mergeStateStatus": state, "headRefOid": HEAD, "baseRefName": base}

    def test_retargeted_pr_is_refused_before_merge(self):
        (code, line), _ = self.run_wait([self.view("CLEAN", base="hotfix")], base="main")
        self.assertEqual(code, 8)
        self.assertIn("base_moved", line)
        self.assertIn("base=hotfix", line)
        (code, line), _ = self.run_wait([self.view("CLEAN", base="main")], base="main")
        self.assertEqual(code, 0)
        # Already merged into another base: landed_elsewhere.
        (code, line), _ = self.run_wait([self.view("CLEAN", base="hotfix", pr_state="MERGED")], base="main")
        self.assertEqual(code, 8)
        self.assertTrue(line.startswith("landed_elsewhere base=hotfix"), line)
        view = dict(self.view("CLEAN", base="hotfix", pr_state="MERGED"),
                    headRefOid="other", mergeCommit={"oid": M})
        (code, line), _ = self.run_wait([view], base="main")
        self.assertEqual(code, 8)
        self.assertTrue(line.startswith(f"landed_elsewhere base=hotfix commit={M}"))
        self.assertIn("head_moved", line)
        self.assertIn("head=other", line)

    def test_behind_is_fine_in_a_queue(self):
        (code, line), _ = self.run_wait([self.view("BEHIND")])
        self.assertEqual((code, line.split()[0]), (0, "merge_state=BEHIND"))
        (code, _), _ = self.run_wait([self.view("BEHIND")], queue=False)
        self.assertEqual(code, 3, "the direct path is unchanged")

    def test_blocked_waits_for_the_own_check_then_reports_at_the_bound(self):
        (code, _), waited = self.run_wait([self.view("BLOCKED"), self.view("BLOCKED"), self.view("CLEAN")])
        self.assertEqual((code, waited), (0, 10))
        (code, line), waited = self.run_wait([self.view("BLOCKED")], deadline=20)
        self.assertEqual((code, waited), (4, 20))
        self.assertIn("merge_state=BLOCKED", line)

    def test_dirty_is_still_a_conflict(self):
        (code, _), _ = self.run_wait([self.view("DIRTY")])
        self.assertEqual(code, 3)


class SkillContractTest(unittest.TestCase):
    """The landing skills publish verify/verdict, pass --base to both waits, and use the
    28-minute background slice (landing-v2 §3, §12)."""

    @staticmethod
    def skill(name):
        with open(os.path.join(os.path.dirname(SCRIPTS), "skills", name, "SKILL.md")) as fh:
            return " ".join(fh.read().split())

    def test_every_landing_skill_uses_publish_base_and_28_min_slice(self):
        for name in ("ship", "merge", "quickship"):
            text = self.skill(name)
            self.assertIn("verify-state.py publish", text, name)
            self.assertIn("--base <base>", text, name)
            self.assertIn("--slice-min 28", text, name)
            self.assertIn("landed_elsewhere", text, name)
            self.assertIn("merge-queue.py dequeue <PR>", text, name)
            self.assertNotIn("gh pr merge <PR> --auto", text, name)

    def test_ship_and_merge_enqueue_with_the_reviewed_merge_command(self):
        for name in ("ship", "merge"):
            text = self.skill(name)
            self.assertIn("wait-mergeable.py <PR> --repo", text, name)
            self.assertIn("--head <SHA> --base <base> --queue", text, name)
            self.assertIn("gh pr merge <PR> -R", text, name)
            self.assertIn("--squash --match-head-commit <SHA>", text, name)
            self.assertIn("merge-queue.py await <PR> --repo", text, name)
            self.assertIn("--head <SHA> --base <base> --slice-min 28", text, name)

    def test_ship_checks_the_pr_on_current_main_once_before_the_queue(self):
        ship = self.skill("ship")
        self.assertIn("queue=yes", ship)
        self.assertIn("pre-queue-check.md", ship)
        self.assertIn("A head that fails the check is fixed, never queued.", ship)
        self.assertIn("A push to a PR that is in the queue takes it out of the queue", ship)
        with open(os.path.join(os.path.dirname(SCRIPTS), "skills", "ship", "pre-queue-check.md")) as fh:
            check = " ".join(fh.read().split())
        self.assertIn("landing runs that same check once more, on the PR merged with current main", check)

    def test_quickship_lands_through_its_own_branch_and_pr(self):
        text = self.skill("quickship")
        self.assertIn("release-actions: push-main | merge", text)
        self.assertIn("git push origin <C>:refs/heads/quickship/<S>", text)
        self.assertIn("gh pr create -R <REPO> --base main --head quickship/<S>", text)
        self.assertIn("gh pr merge <PR> -R <REPO> --squash --match-head-commit <C>", text)
        self.assertIn("`<P>` is `<M>`", text)
        self.assertIn("Only main, in the primary checkout.", text)


if __name__ == "__main__":
    unittest.main()
