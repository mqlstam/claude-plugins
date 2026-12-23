"""A repository that lands only through a merge queue does not land when GitHub names none.

2026-12-23, 00:29Z: the organisation fell to GitHub's free plan. The queue rule and main's protection
were gone, `publish` printed `queue=no` with a merge line, and under the standing approval
`gh pr merge` would have landed unproven work at once."""
import importlib.util
import json
import os
import subprocess
import sys
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(os.path.dirname(HERE), file))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


gate = load("gate_qg", "release-approval-gate.py")
mq = load("mq_qg", "merge-queue.py")
import verify_verdict as vv  # noqa: E402

SHA = "55b8d916e3c46924168b23005aaeca765af5ba6f"
MERGE = f"gh pr merge 5101 -R EndoxiaBV/Endoxia --squash --match-head-commit {SHA}"
QUEUE = [{"type": "merge_queue", "ruleset_id": 1}]


class Resolver:
    def actions(self, _name):
        return ("merge", "push-main")

    def __getattr__(self, _name):
        return lambda *_a, **_k: ()


def decide(cmd, rules, origin="https://github.com/EndoxiaBV/Endoxia.git"):
    """The gate's answer under a standing approval of every merge. `rules`: what GitHub says, None: nothing."""
    asked = []

    def run(argv, **_k):
        asked.append(argv)
        if argv[0] == "gh":
            out = (1, "") if rules is None else (0, json.dumps(rules))
        elif "get-url" in argv or "remote" in argv:
            out = (0, origin + "\n")
        else:
            out = (0, "")
        return subprocess.CompletedProcess(argv, out[0], out[1], "")

    class World(gate.World):
        def standing_actions(self, _resolver):
            return frozenset({"merge", "push-main"})

        def remote_slug(self, _directory, _remote):
            return "endoxiabv/endoxia" if "Endoxia" in origin else "someone/other"

    return gate.decide_bash({"tool_input": {"command": cmd}, "cwd": "/repo"}, Resolver(), branch_of=lambda _d: "t3/x",
                            scope=gate.GUARD_ALL, history_scope=gate.GUARD_ALL, world=World(run=run)), asked


class QueueGoneTest(unittest.TestCase):
    def test_a_merge_is_refused_when_the_queue_is_gone_whatever_approves_it(self):
        for cmd in (MERGE, f"gh api -X PUT repos/EndoxiaBV/Endoxia/pulls/5101/merge -f sha={SHA}", "git push origin HEAD:main",
                    "gh api -X PATCH repos/EndoxiaBV/Endoxia/git/refs/heads/main -f sha=" + SHA,
                    "gh api -X PUT repos/EndoxiaBV/Endoxia/contents/a.md -f message=x -f content=eA== -f branch=main",
                    "gh api -X PUT repos/EndoxiaBV/Endoxia/contents/a.md -f message=x -f content=eA=="):
            reason, _ = decide(cmd, [])
            self.assertIn("names none on main now: STOP", reason or "", cmd)
            self.assertIsNone(decide(cmd, QUEUE)[0], cmd)

    def test_an_answer_github_did_not_give_is_no_queue_either(self):
        self.assertIn("could not be read from GitHub", decide(MERGE, None)[0])
        self.assertIn("could not be read from GitHub", decide(MERGE, {"message": "API rate limit exceeded"})[0])

    def test_a_repository_that_needs_none_lands_as_before_and_is_not_asked_about(self):
        reason, asked = decide("gh pr merge 34 -R mqlstam/claude-plugins --squash", [])
        self.assertIsNone(reason)
        self.assertEqual(asked, [])

    def test_a_push_is_placed_by_its_path_when_the_host_is_not_githubs_name(self):
        for remote, lands in (("git@github-work:mqlstam/claude-plugins.git", True),
                              ("https://gitlab.com/someone/thing.git", True), ("/srv/git/thing.git", True),
                              ("git@github-work:EndoxiaBV/Endoxia.git", False), ("work:Endoxia", False)):
            world = gate.World(run=lambda argv, **_k: subprocess.CompletedProcess(
                argv, 0, "[]" if argv[0] == "gh" else remote + "\n", ""))
            why = world.queue_problem(None, HERE, "origin")
            self.assertEqual(why is None, lands, (remote, why))
        self.assertIn("push to its URL", why)
        self.assertIn("`-R owner/name`", world.queue_problem(None, gate.UNRESOLVED_DIR, None))

    def test_mode_and_publish_name_no_direct_route(self):
        def gh(args, *_a):
            return [] if args[0] == "api" else {"nameWithOwner": gh.repo, "defaultBranchRef": {"name": "main"}}

        with unittest.mock.patch.object(mq, "gh_json", gh):
            gh.repo = "EndoxiaBV/Endoxia"
            code, line = mq.mode(gh.repo, None)
            self.assertEqual((code, line.split()[0]), (2, "merge_queue=gone"))
            gh.repo = "mqlstam/claude-plugins"
            self.assertEqual(mq.mode(gh.repo, None)[0], 1)
        result = vv._PublishResult(outcome="ungoverned", head=SHA, branch="main", open_head_prs=[{"base": "main", "number": 5101}],
                                   governance=vv._Governance(False, False, False, None, "no merge_queue rule on main"))
        code, lines = vv._publish_report(result, HERE, None, "EndoxiaBV/Endoxia")
        self.assertEqual(code, 10)
        self.assertFalse([line for line in lines if line.startswith("merge:")], lines)
        self.assertIn("queue=gone", lines[-1])
        self.assertEqual(vv._publish_report(result, HERE, None, "o/r")[0], 6)


if __name__ == "__main__":
    unittest.main()
