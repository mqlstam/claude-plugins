"""A held merge queue takes a pull request only from the thread that holds it.

2026-12-23, 22:25Z: a lane's /ship queued #5351 into a queue another thread had closed. What must
hold: every way into the queue is refused to a thread that is not the holder, a forgotten hold
ends, and a hold GitHub does not show is never read as an open queue."""
import argparse
import contextlib
import json
import os
import subprocess
import sys
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_queue_gone import QUEUE, SHA, Resolver, gate, said  # noqa: E402

import queue_hold  # noqa: E402

NOW = 1_800_000_000.0
HOLDER, LANE = "mcp:6c52dafe", "mcp:lane"
REPO = "EndoxiaBV/Endoxia"
MERGE = f"gh pr merge 5351 -R {REPO} --squash --match-head-commit {SHA}"
ENQUEUE = "gh api graphql -f query='mutation{enqueuePullRequest(input:{pullRequestId:\"x\"}){clientMutationId}}'"


def hold(mode, until=NOW + 3600):
    return queue_hold.Hold(mode, HOLDER, "mac", "a release", until, HOLDER).dump()


def as_thread(name):
    return unittest.mock.patch.dict(os.environ, {"T3CODE_THREAD_ID": name})


def decide(call, variable, thread=LANE):
    """The gate's answer under a standing approval. `variable`: its value, "" none, None unreadable."""
    reads = []

    def run(argv, **_k):
        if any("actions/variables" in a for a in argv):
            reads.append(argv)
            code, out = (1, "") if variable is None else (0, variable)
        else:
            code, out = 0, json.dumps(said(True) if "graphql" in argv else QUEUE)
        return subprocess.CompletedProcess(argv, code, out, "")

    class World(gate.World):
        def standing_actions(self, _resolver):
            return frozenset({"merge"})

        def repo_slug(self, _directory):
            return REPO.lower()

    world = World(run=run, wall=lambda: NOW)
    with as_thread(thread):
        return gate.decide_bash({"tool_input": {"command": call}, "cwd": "/repo"}, Resolver(), branch_of=lambda _d: "x",
                                scope=gate.GUARD_ALL, history_scope=gate.GUARD_ALL, world=world), len(reads)


class GateTest(unittest.TestCase):
    def test_another_thread_queues_by_no_route_and_is_told_whom_to_send_it_to(self):
        for mode in queue_hold.MODES:
            for call in (MERGE, MERGE + " --auto", f"gh api -X PUT repos/{REPO}/pulls/5351/merge -f sha={SHA}"):
                reason, reads = decide(call, hold(mode))
                self.assertIn(f"threadId `{HOLDER}`, environmentId `mac`", reason or "", (mode, call))
                self.assertEqual(reads, 1)
        self.assertIsNotNone(decide(ENQUEUE, "")[0])  # no thread enqueues by GraphQL, held or not
        self.assertIn(f"PR 5351 and its full READY head {SHA}", decide(MERGE, hold("holder"))[0])

    def test_the_holder_queues_in_holder_mode_and_nobody_in_closed(self):
        for call in (MERGE, MERGE + " > /tmp/enq-5351.log 2>&1"):
            self.assertIsNone(decide(call, hold("holder"), HOLDER)[0], call)
            self.assertIn("itself included", decide(call, hold("closed"), HOLDER)[0] or "", call)

    def test_no_hold_and_an_ended_one_are_an_open_queue(self):
        for variable in ("", hold("closed", NOW), hold("holder", NOW - 1)):
            self.assertEqual(decide(MERGE, variable), (None, 1))

    def test_a_hold_that_cannot_be_read_refuses_everyone(self):
        for variable in (None, "not json", "[]", hold("closed").replace("closed", "shut")):
            for thread in (LANE, HOLDER):
                reason = decide(MERGE, variable, thread)[0] or ""
                self.assertIn("could not be read", reason, variable)
                self.assertIn("once more" if variable is None else "repairs it with `set`", reason)

    def test_a_repository_without_a_queue_is_never_asked(self):
        self.assertEqual(decide(MERGE.replace(REPO, "mqlstam/claude-plugins"), None), (None, 0))


class T3ToolTest(unittest.TestCase):
    """T3 Code's own merge tool asks for no approval, verdict or hold: /ship is the one door."""

    def reason(self, said, *cwd_repos):
        scope = gate.RepoScope({REPO.lower()}, slugs_of_dir=lambda _d: frozenset(cwd_repos))
        return gate.decide_t3_merge({"tool_input": {"expectedHeadSha": SHA, **said}, "cwd": "/repo"}, scope) or ""

    def test_a_guarded_repository_is_refused_to_every_thread_and_pointed_to_ship(self):
        for said, *here in (({"repository": REPO, "number": 5351},), ({"repository": f"https://github.com/{REPO}"},),
                            ({"number": 5351, "auto": True}, REPO.lower()), ({}, REPO.lower(), "someone/fork")):
            self.assertIn("only through /ship", self.reason(said, *here), said)

    def test_another_repository_is_unchanged_also_from_a_guarded_session(self):
        self.assertEqual(self.reason({"repository": "mqlstam/claude-plugins", "number": 1}, REPO.lower()), "")
        self.assertEqual(self.reason({"number": 1}, "mqlstam/claude-plugins"), "")

    def test_a_repository_that_cannot_be_told_is_refused(self):
        for said, *here in (({"number": 1},), ({"environmentId": "mac"}, "mqlstam/claude-plugins"),
                            ({"repository": "$R"}, "mqlstam/claude-plugins")):
            self.assertIn("cannot be told", self.reason(said, *here), said)


class CommandTest(unittest.TestCase):
    """The command against a variable kept in memory, as `gh` writes and reads it."""

    def setUp(self):
        self.value = ""

    def gh(self, args):
        if args[0] == "api":
            return 0, self.value
        self.value = args[args.index("--body") + 1] if args[1] == "set" else ""
        return 0, ""

    def run_as(self, thread, line, now=NOW):
        seen = argparse.Namespace()
        real = queue_hold.run
        with as_thread(thread), unittest.mock.patch.object(queue_hold, "_this_environment", lambda: "mac"), \
                unittest.mock.patch.object(queue_hold, "run", lambda a: setattr(seen, "got", real(a, self.gh, now)) or seen.got), \
                contextlib.redirect_stdout(None):
            queue_hold.main([*line.split(), "--repo", REPO])
        return seen.got

    def test_only_the_holder_changes_a_hold_unless_it_is_taken_by_name(self):
        self.assertEqual(self.run_as(HOLDER, "set --mode closed --for 1h --reason release")[0], 0)
        kept = self.value
        for line in ("clear", "extend --for 2h", "set --mode holder --for 1h --reason mine"):
            self.assertEqual(self.run_as(LANE, line)[0], 1)
            self.assertEqual(self.value, kept)
        self.assertEqual(self.run_as(LANE, f"set --mode holder --for 1h --reason mine --from {HOLDER}")[0], 0)
        self.assertEqual(queue_hold.parse(self.value).thread, LANE)

    def test_the_thread_that_set_a_hold_for_another_changes_its_mode_and_not_its_holder(self):
        self.run_as(LANE, f"set --mode closed --for 5h --reason release --holder {HOLDER} --environment mac")
        self.run_as(LANE, "set --mode holder --for 5h --reason release")
        until = queue_hold.parse(self.value).until
        self.run_as(HOLDER, "extend --for 1h")
        kept = queue_hold.parse(self.value)
        self.assertEqual((kept.mode, kept.thread, kept.until), ("holder", HOLDER, until))

    def test_show_says_who_may_queue_and_warns_before_the_end(self):
        self.run_as(HOLDER, "set --mode holder --for 1h --reason release")
        self.assertEqual(self.run_as(LANE, "show")[0], 3)
        code, text = self.run_as(HOLDER, "show", NOW + 45 * 60)
        self.assertEqual((code, "ends_in=15min" in text), (0, True))
        self.run_as(HOLDER, "extend --for 2h", NOW + 45 * 60)
        self.assertEqual(self.run_as(LANE, "show", NOW + 2 * 3600)[0], 3)
        self.assertEqual(self.run_as(LANE, "show", NOW + 3 * 3600)[0], 0)

    def test_a_value_that_is_no_hold_is_cleared_and_not_left_blocking(self):
        self.value = "not json"
        self.assertEqual(self.run_as(LANE, "show")[0], 2)
        self.assertEqual((self.run_as(LANE, "clear")[0], self.value), (0, ""))


if __name__ == "__main__":
    unittest.main()
