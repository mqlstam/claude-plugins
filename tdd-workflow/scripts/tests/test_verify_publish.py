"""Named tests (§11), AST port check, real machine ID, HTTP/Token ports, and fixed cases for verify-state.py 1.23.0."""
from __future__ import annotations

import ast
import importlib.util
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent
PROOF_DIR = HERE / "proof"
HARNESS_DIR = PROOF_DIR / "harness"

for p in (str(SCRIPTS), str(HARNESS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import verify_verdict as vv  # noqa: E402
from logic_only import logic_only  # noqa: E402
import cases as proof_cases  # noqa: E402
import mutations as proof_mutations  # noqa: E402
from server import NotFound as HarnessNotFound, Server as HarnessServer, Unread as HarnessUnread, git as hgit, merge as hmerge, tree as htree  # noqa: E402
from world import World, commit as hcommit, edit as hedit, review_dir as hreview_dir  # noqa: E402


# Why the tests marked with it judge alike on every system: each varies what the rule judges
# over histories git has answered alike; git's shallow, partial and replaced objects, several
# merge bases, a second clone, merge drivers and the place run on every system in the tests
# left unmarked.
JUDGEMENT = "the rule's judgement over histories git has answered"


def _load_script(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


vs = _load_script("verify_state_real_test", "verify-state.py")



def _clean_env() -> dict[str, str]:
    ids = ("T3CODE_THREAD_ID", "CLAUDE_CODE_SESSION_ID")  # the tests' own conversation reads nothing
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k not in ids}
    env.update(
        LC_ALL="C",
        TZ="UTC",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_ATTR_NOSYSTEM="1",
        GIT_NO_REPLACE_OBJECTS="1",
        GIT_NO_LAZY_FETCH="1",
        GIT_ALLOW_PROTOCOL="file",
        GIT_TERMINAL_PROMPT="0",
        GIT_AUTHOR_NAME="Reader",
        GIT_AUTHOR_EMAIL="reader@example.invalid",
        GIT_AUTHOR_DATE="2001-02-03T04:05:06Z",
        GIT_COMMITTER_NAME="Reader",
        GIT_COMMITTER_EMAIL="reader@example.invalid",
        GIT_COMMITTER_DATE="2001-02-03T04:05:06Z",
    )
    return env


# Endoxia's main as GitHub answered it on 2026-12-14 (read-only): the queue and the required
# check from ruleset 26363474, whose one bypass is the admin role through a pull request.
QUEUE = {"type": "merge_queue", "ruleset_id": 26363474, "parameters": {"merge_method": "SQUASH"}}
REQUIRES_VERDICT = {"type": "required_status_checks", "ruleset_id": 26363474,
                    "parameters": {"required_status_checks": [{"context": "verify/verdict"}]}}
ADMIN_THROUGH_A_PR = {"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "pull_request"}


def _govern(w: World, rules: list[dict], rulesets: dict[int, dict]) -> None:
    """The answers of the world's server for the default branch's rules and its rulesets
    (INTERFACE section 4, `rules` and `ruleset`); a ruleset absent from `rulesets` answers
    without its bypass list, as GitHub answers a token without write access to it."""
    w.server.rules = lambda branch: [dict(rule) for rule in rules]
    w.server.ruleset = lambda rid: dict(rulesets.get(rid, {}))


def _merge_back(w: World, branch_commit: str) -> str:
    """Main takes a merge commit whose second parent is a branch (/hotfix's merge back, the
    admin's bypass through a pull request): H's merge base moves without H moving."""
    old = w.server.tip
    merged, conflicts = hmerge(w.remote, old, branch_commit)
    assert not conflicts
    tip = hcommit(w.remote, "merge back", merged, old, branch_commit)
    hgit(w.remote, "update-ref", "refs/heads/" + w.server.branch, tip, old)
    return tip


def _run_world(builder, *, rule=vs, seed=0):
    saved = os.environ.copy()
    with tempfile.TemporaryDirectory(prefix="named-world-", dir="/tmp") as root:
        try:
            env = _clean_env()
            env.update(HOME=root, XDG_CONFIG_HOME=str(Path(root) / ".config"))
            os.environ.clear()
            os.environ.update(env)
            # verify-state.py has no parser of a success's base: its world reads the one of
            # the verify_verdict it imports; a mutant of verify_verdict reads its own.
            w = World(Path(root), seed, rule, verdict=vs.verify_verdict if rule is vs else rule)
            builder(w)
            return w
        finally:
            os.environ.clear()
            os.environ.update(saved)


class RealMachineIdTest(unittest.TestCase):
    """Machine identifier is read from the real OS (Linux /etc/machine-id, macOS IOPlatformUUID),
    never from the environment (landing-v2 §4, §14)."""

    def test_reads_real_machine_id_and_ignores_environment(self):
        mid = vv.read_machine_id()
        self.assertIsInstance(mid, str)
        self.assertTrue(mid and len(mid) >= 8, f"unexpected machine id: {mid!r}")
        if sys.platform == "darwin":
            out = subprocess.check_output(
                ["/usr/sbin/ioreg", "-rd1", "-c", "IOPlatformExpertDevice"], text=True
            )
            self.assertIn(mid, out)
        else:
            expected = Path("/etc/machine-id").read_text(encoding="utf-8").strip()
            self.assertEqual(mid, expected)

        with mock.patch.dict(os.environ, {"MACHINE_ID": "forged", "HOSTNAME": "forged", "IOPLATFORMUUID": "forged"}):
            self.assertEqual(vv.read_machine_id(), mid)

    def test_missing_machine_id_refuses_covers_and_publish_but_withdraw_still_posts_failure(self):
        """Without the identifier no receipt is read, so `withdraw` stops after its first
        post: it holds every review of the clone and answers `incomplete` (INTERFACE section
        1, *Held*: a question this machine does not answer)."""

        def scenario(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            r = w.review(a)
            w.send(a)
            with mock.patch.object(vv, "read_machine_id", return_value=None):
                cov = vs.covers(str(w.dev), a, w.base, machine=None)
                self.assertFalse(cov["covered"])
                self.assertIn("machine identifier", cov["reason"])
                pub = vs.publish(str(w.dev), a, w.server, machine=None)
                self.assertEqual(pub["outcome"], "refused")
                self.assertFalse(pub["posted"])
                self.assertIn("machine identifier", pub["reason"])
                wd = vs.withdraw(str(w.dev), a, "bad", w.server, machine=None)
                self.assertEqual(wd["outcome"], "incomplete", wd["reason"])
                self.assertEqual(wd["failed"], [a])
                self.assertEqual(wd["marked"], [])
                self.assertEqual(w.server.verdict(a), "failure")
                self.assertIn("machine identifier", wd["reason"])
                self.assertEqual([(h["commit"], h["reviews"]) for h in wd["holds"]], [(a, [r])])

        _run_world(scenario)


class AstPortBoundaryTest(unittest.TestCase):
    """AST check (§4, §11): only designated ports touch bounded/urllib/time; no raw subprocess or
    sleep; sandbox git verbs are strictly from the allowlist; the clone itself is asked exactly
    the six locating things the module's docstring names (held closed)."""

    PORT_OWNERS = {"read_machine_id", "GitPort", "_Sandbox", "ApiHttp", "TokenPort", "GitHubServer"}
    FORBIDDEN_ROOTS = {"subprocess", "urllib", "time", "bounded"}
    EXPECTED_GITPORT_METHODS = {
        "common_git_dir": ["git", "-c", "safe.directory=*", "rev-parse", "--git-common-dir"],
        "resolve_head": ["git", "-c", "safe.directory=*", "rev-parse", "--verify", "HEAD^{commit}"],
        "resolve_commit": ["git", "-c", "safe.directory=*", "rev-parse", "--verify"],
        "origin_url": ["git", "-c", "safe.directory=*", "config", "--get", "remote.origin.url"],
        "push_url": ["git", "-c", "safe.directory=*", "remote", "get-url", "--push", "origin"],
        "tracking_tip": ["git", "-c", "safe.directory=*", "rev-parse", "--verify", "--quiet"],
    }

    def test_ports_and_git_verb_boundaries(self):
        source = (SCRIPTS / "verify_verdict.py").read_text(encoding="utf-8")
        tree = ast.parse(source, filename="verify_verdict.py")

        # No string-sniffed "(404)" decisions anywhere in verify_verdict.py.
        self.assertNotIn('"(404)"', source)

        # No `import subprocess` or `from subprocess import ...` anywhere in verify_verdict.py.
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotEqual(alias.name, "subprocess")
            elif isinstance(node, ast.ImportFrom):
                self.assertNotEqual(node.module, "subprocess")

        # Check every top-level function and class.
        gitport_methods_seen: set[str] = set()
        config_readers: list[str] = []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                owner = node.name

                # Hold GitPort's method set and exact clone commands closed (the six things).
                if owner == "GitPort" and isinstance(node, ast.ClassDef):
                    for item in node.body:
                        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            gitport_methods_seen.add(item.name)
                            self.assertIn(
                                item.name,
                                self.EXPECTED_GITPORT_METHODS,
                                f"unexpected GitPort method {item.name!r} widens clone calls",
                            )
                            expected_prefix = self.EXPECTED_GITPORT_METHODS[item.name]
                            found_call = False
                            for sub in ast.walk(item):
                                if (
                                    isinstance(sub, ast.Call)
                                    and self._root_name(sub.func) == "bounded"
                                    and sub.args
                                    and isinstance(sub.args[0], ast.List)
                                ):
                                    elems = [
                                        e.value for e in sub.args[0].elts
                                        if isinstance(e, ast.Constant) and isinstance(e.value, str)
                                    ]
                                    self.assertEqual(
                                        elems[: len(expected_prefix)],
                                        expected_prefix,
                                        f"GitPort.{item.name} command drifted: {elems!r}",
                                    )
                                    found_call = True
                            self.assertTrue(found_call, f"GitPort.{item.name} missing bounded.run call")

                # Track every method/function that accesses `<dir> / "config"`.
                for sub in ast.walk(node):
                    if (
                        isinstance(sub, ast.BinOp)
                        and isinstance(sub.op, ast.Div)
                        and isinstance(sub.right, ast.Constant)
                        and sub.right.value == "config"
                    ):
                        config_readers.append(owner)
                    if isinstance(sub, ast.Call):
                        # Never call sleep anywhere in verify_verdict.py.
                        if isinstance(sub.func, ast.Attribute) and sub.func.attr == "sleep":
                            self.fail(f"forbidden sleep call in {owner}")
                        if isinstance(sub.func, ast.Name) and sub.func.id == "sleep":
                            self.fail(f"forbidden sleep call in {owner}")

                        # Outside port owners, never reference bounded / urllib / time / subprocess.
                        root = self._root_name(sub.func)
                        if owner not in self.PORT_OWNERS and root in self.FORBIDDEN_ROOTS:
                            self.fail(f"non-port {owner} calls {root} at line {sub.lineno}")

                        # Inside _Sandbox, every `self.git("<verb>", ...)` uses an allowed verb,
                        # and no bounded.run passes cwd=clone.
                        if owner == "_Sandbox" and isinstance(sub.func, ast.Attribute) and sub.func.attr == "git":
                            if sub.args and isinstance(sub.args[0], ast.Constant) and isinstance(sub.args[0].value, str):
                                self.assertIn(sub.args[0].value, vv.SANDBOX_GIT_VERBS, f"line {sub.lineno}")
                        if owner == "_Sandbox" and root == "bounded":
                            for kw in sub.keywords:
                                if kw.arg == "cwd" and isinstance(kw.value, ast.Name):
                                    self.assertNotEqual(kw.value.id, "clone")

        self.assertEqual(gitport_methods_seen, set(self.EXPECTED_GITPORT_METHODS))
        # The 4th thing asked of the clone is reading common_dir / "config" for objectformat,
        # and only _Sandbox does it.
        self.assertEqual(config_readers, ["_Sandbox"])

    @staticmethod
    def _root_name(expr: ast.AST) -> str | None:
        while isinstance(expr, ast.Attribute):
            expr = expr.value
        return expr.id if isinstance(expr, ast.Name) else None


class NamedTestsSection11Test(unittest.TestCase):
    """Every named test in landing-v2.md §11's table, shown green on the real verify-state.py
    and red on its past mistake: the corresponding mutation (proof/harness/mutations.py)
    applied to a copy of verify_verdict.py, red for the property the mutation names."""

    @staticmethod
    def _named_property(case_name: str, mutation: str) -> str:
        """The property a mutation breaks on this world: the one its pinned world names, or
        the one property all its pinned worlds name."""
        pinned = proof_mutations.WITNESSES[mutation]
        here = {prop for world, prop in pinned if world == case_name}
        props = here or {prop for _, prop in pinned}
        assert len(props) == 1, (mutation, props)
        return props.pop()

    def _assert_case(self, case_name: str, *, mutation: str | None = None, expect_red: bool = False):
        rule = proof_mutations.load(mutation) if mutation is not None else vs
        w = _run_world(proof_cases.CASES[case_name], rule=rule)
        reds = [str(red) for red in w.problems]
        if expect_red:
            prop = self._named_property(case_name, mutation)
            self.assertIn(prop, {red.prop for red in w.problems},
                          f"expected {case_name} red for [{prop}] under {mutation}: {reds}")
        else:
            self.assertEqual(reds, [], f"{case_name} unexpectedly red: {reds}")
        return w

    @logic_only(JUDGEMENT)
    def test_stale_clone_base(self):
        self._assert_case("read-A", mutation="tracking-ref-base", expect_red=True)
        self._assert_case("read-A")

    def test_adoption_in_second_clone(self):
        self._assert_case("read-B", mutation="tracking-ref-base", expect_red=True)
        self._assert_case("read-B")

    @logic_only(JUDGEMENT)
    def test_own_squash_after_integration(self):
        w = self._assert_case("read-C")
        # The same change on another base keeps its verdict (rule 4): refused before 1.31.0.
        self.assertEqual(w.refusals, set())

    @logic_only(JUDGEMENT)
    def test_full_then_delta(self):
        def flow(w: World):
            v1 = w.change(w.base, "v1", {"a": "v1"})
            r1 = w.review(v1)
            v2 = w.change(v1, "v2", {"a": "v2", "b": "b1"})
            w.review(v2, after=r1)
            ans = w.publish(v2)
            self.assertEqual(ans["outcome"], "published")

        w = _run_world(flow)
        self.assertEqual(w.problems, [])

    def test_shallow_hides_merge_base(self):
        self._assert_case("shallow")

    def test_shallow_integration_receipt(self):
        self._assert_case("intbase", mutation="rule3-no-base", expect_red=True)
        self._assert_case("intbase")
        self._assert_case("shallowint")

    @logic_only(JUDGEMENT)
    def test_chain_through_integration_reparented(self):
        self._assert_case("legacy", mutation="integration-in-chain", expect_red=True)
        self._assert_case("legacy")

    def test_two_merge_bases_and_octopus(self):
        w = self._assert_case("multi")
        self.assertEqual(w.problems, [])

    def test_partial_clone(self):
        w = self._assert_case("partial")
        self.assertIn("partial", w.refusals)

    @logic_only(JUDGEMENT)
    def test_main_took_the_same_content_as_a_squash(self):
        w = self._assert_case("move")
        self.assertEqual(w.problems, [])

    @logic_only(JUDGEMENT)
    def test_main_gained_an_ancestor(self):
        def flow(w: World):
            a = w.change(w.base, "A", {"report": "report"})
            h = w.change(a, "H", {"report": None, "overview": "overview"})
            w.review(h)
            # Main gains A by a merge commit, as /hotfix's merge back does.
            w.advance(w.clean(w.track(), a, "J"), "merge-on-main")
            ans = w.publish(h)
            self.assertEqual(ans["outcome"], "refused")

        _run_world(flow)

    @logic_only(JUDGEMENT)
    def test_withdraw_reaches_the_review(self):
        self._assert_case("withdraw", mutation="withdraw-by-ancestry", expect_red=True)
        self._assert_case("withdraw")
        # All five sub-cases in one world: same tree recommitted, delta apart, clean merge on top,
        # head with second review of its own, head published from another clone.
        def all_five(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            r_a = w.review(a)
            w.publish(a)
            # 1. same tree recommitted
            same = hcommit(w.dev, "same", htree(w.dev, a), w.base)
            w.publish(same)
            # 2. delta committed apart
            k = hcommit(w.dev, "K", hedit(w.dev, a, {"g": "v2"}), w.base)
            w.review(k, after=r_a)
            w.publish(k)
            # 3. clean merge on top
            m = w.on_main({"m": "m1"})
            cm = w.clean(a, m)
            w.publish(cm)
            # 4. head with a second independent full review of its own
            own = hcommit(w.dev, "own", hedit(w.dev, a, {"own": "o1"}), w.base)
            w.review(own, after=r_a)
            w.review(own)  # independent full review
            w.publish(own)
            # 5. head published from another clone
            other = w.clone()
            other_h = w.change(w.base, "other", {"o": "x"}, repo=other)
            w.review(other_h, repo=other)
            w.publish(other_h, repo=other)

            ans = w.withdraw(a)
            self.assertEqual(ans["outcome"], "withdrawn")
            for h in (a, same, k, cm):
                self.assertIn(h, ans["failed"])
                self.assertEqual(w.server.verdict(h), "failure")
            self.assertIn(own, ans["kept"])
            self.assertEqual(w.server.verdict(own), "success")
            self.assertIn(other_h, ans["not_judged"])
            self.assertEqual(w.server.verdict(other_h), "success")
            self.assertIn(other_h, ans["pointers"])

        w = _run_world(all_five)
        self.assertEqual(w.problems, [])

    @logic_only(JUDGEMENT)
    def test_withdraw_from_a_clone_without_the_receipts(self):
        self._assert_case("withdraw-no-reviews", mutation="withdraw-needs-receipt", expect_red=True)
        w = self._assert_case("withdraw-no-reviews")
        self.assertEqual(w.problems, [])

    def test_receipt_believed_only_where_made(self):
        for case_name in ("copy-review", "copy-clone", "copy-machine"):
            self._assert_case(case_name, mutation="receipt-believed-anywhere", expect_red=True)
            self._assert_case(case_name)

    def test_merge_driver_out_of_reach(self):
        for case_name in ("clone-driver", "user-driver", "user-attributes", "git-environment"):
            self._assert_case(case_name, mutation="merge-in-clone", expect_red=True)
            self._assert_case(case_name)

    @logic_only(JUDGEMENT)
    def test_withdraw_marks_all_it_rests_on(self):
        for case_name in ("withdraw-clean-merge", "withdraw-delta-from-merge"):
            self._assert_case(case_name, mutation="withdraw-own-receipts", expect_red=True)
            self._assert_case(case_name)
        self._assert_case("withdraw-empty")

        def empty_on_clean_merge(w: World):
            a = w.change(w.base, "A", {"topic": "topic-em"})
            w.review(a)
            w.publish(a)
            cm = w.clean(a, w.on_main({"main": "main-em"}))
            empty = hcommit(w.dev, "empty", htree(w.dev, cm), cm)
            w.publish(empty)
            w.withdraw(empty)

        w_mut = _run_world(empty_on_clean_merge, rule=proof_mutations.load("withdraw-own-receipts"))
        self.assertIn(self._named_property("withdraw-clean-merge", "withdraw-own-receipts"),
                      {red.prop for red in w_mut.problems})
        w_ok = _run_world(empty_on_clean_merge)
        self.assertEqual(w_ok.problems, [])

    @logic_only(JUDGEMENT)
    def test_withdrawal_put_back(self):
        self._assert_case("withdraw-race", mutation="withdraw-reads-back-once", expect_red=True)
        self._assert_case("withdraw-race")
        self._assert_case("withdraw-contested")
        self._assert_case("publish-withdraw-race", mutation="publish-newest-only", expect_red=True)
        self._assert_case("publish-withdraw-race")
        self._assert_case("publish-over-failure", mutation="publish-newest-only", expect_red=True)
        self._assert_case("publish-over-failure")

    @logic_only(JUDGEMENT)
    def test_landed_on_another_base(self):
        mq = _load_script("merge_queue_for_v2", "merge-queue.py")
        wm = _load_script("wait_mergeable_for_v2", "wait-mergeable.py")
        head = "a" * 40
        merge_sha = "b" * 40

        # 1. Past mistake (no --base): wait-mergeable accepts a PR retargeted to `hotfix`.
        with mock.patch.object(wm, "read", return_value={
            "state": "OPEN", "mergeStateStatus": "CLEAN", "headRefOid": head, "baseRefName": "hotfix"
        }):
            old_code, _ = wm.wait("42", head, "o/r", 10, 1, queue=True, base=None)
            self.assertEqual(old_code, 0)
            new_code, new_line = wm.wait("42", head, "o/r", 10, 1, queue=True, base="main")
            self.assertEqual(new_code, 8)
            self.assertIn("base_moved", new_line)

        # 2. Past mistake (no --base): await exits 0 when PR merged into `hotfix`.
        def fake_gh(args, timeout=30):
            if args[:2] == ["repo", "view"]:
                return {"nameWithOwner": "o/r", "defaultBranchRef": {"name": "main"}}
            return {"data": {"repository": {"pullRequest": {
                "id": "PR_42", "state": "MERGED", "headRefOid": head, "baseRefName": "hotfix",
                "isInMergeQueue": False, "mergeCommit": {"oid": merge_sha},
                "autoMergeRequest": None, "mergeQueueEntry": None,
            }}}}

        with mock.patch.object(mq, "gh_json", fake_gh):
            old_code, _ = mq.await_merge("42", head, "o/r", 60, None, poll_s=1, base=None)
            self.assertEqual(old_code, 0)
            new_code, new_line = mq.await_merge("42", head, "o/r", 60, None, poll_s=1, base="main")
            self.assertEqual(new_code, 7)
            self.assertTrue(new_line.splitlines()[0].startswith(f"landed_elsewhere base=hotfix commit={merge_sha}"))

        # 3. Merged into the base it was given: exit 0.
        def fake_gh_main(args, timeout=30):
            if args[:2] == ["repo", "view"]:
                return {"nameWithOwner": "o/r", "defaultBranchRef": {"name": "main"}}
            return {"data": {"repository": {"pullRequest": {
                "id": "PR_42", "state": "MERGED", "headRefOid": head, "baseRefName": "main",
                "isInMergeQueue": False, "mergeCommit": {"oid": merge_sha},
                "autoMergeRequest": None, "mergeQueueEntry": None,
            }}}}

        with mock.patch.object(mq, "gh_json", fake_gh_main):
            ok_code, ok_line = mq.await_merge("42", head, "o/r", 60, None, poll_s=1, base="main")
            self.assertEqual((ok_code, ok_line), (0, f"merged={merge_sha} pr=42"))

    @logic_only(JUDGEMENT)
    def test_reader_named_by_shape(self):
        import re as _re

        # 1. Past mistake (1.22.4's provider list): refuses a Gemini read.
        pattern_1224 = _re.compile(r"^(native|attested:(codex|claude):[\w.:-]+)$")
        gemini_reader = "attested:gemini:gemini-4-neon:task-42"
        unknown_reader = "attested:acme:future-9:task-99"
        merging_reader = "reader:acme:future-9:sess-7"
        self.assertIsNone(pattern_1224.fullmatch(gemini_reader))
        self.assertIsNone(pattern_1224.fullmatch(unknown_reader))

        # 2. 1.23.0: one pattern in one place checks shape (1.22.5's shape extended by `reader`), never a provider list.
        self.assertIs(vs.REVIEWER_PATTERN, vv.REVIEWER_PATTERN)
        colon_model_reader = "attested:openrouter:deepseek/r1:free:verify-r1"
        slash_at_reader = "attested:zephyr-labs:quill/9-max@2:verify-r1"
        for valid in (
            "native",
            gemini_reader,
            unknown_reader,
            merging_reader,
            colon_model_reader,
            slash_at_reader,
            "attested:codex:verify-r1",  # earlier pre-1.22.5 form stays valid
        ):
            self.assertIsNotNone(vv.REVIEWER_PATTERN.fullmatch(valid), valid)
        for invalid in (
            "",
            "arbitrary",
            "attested:",
            "attested:codex",
            "reader:",
            "reader:onlyone",
            "attested::verify-r1",
            "attested:codex:gpt-6.3-astra::",
            "attested:codex:gpt-6.3-astra::verify-r1",
            "attested:openrouter:deepseek/r1:free:",
            "attested:f:m:has space",
        ):
            self.assertIsNone(vv.REVIEWER_PATTERN.fullmatch(invalid), invalid)

        # 3. review-end CLI records unknown provider/model as given, refuses bad shapes without naming providers.
        def run_cli(cwd: Path, *args: str):
            return subprocess.run(
                [sys.executable, str(SCRIPTS / "verify-state.py"), *args],
                cwd=str(cwd),
                capture_output=True,
                text=True,
                env=_clean_env(),
            )

        with tempfile.TemporaryDirectory(prefix="reader-shape-", dir="/tmp") as td:
            root = Path(td) / "repo"
            root.mkdir()
            hgit(root, "init", "-q", "-b", "main")
            (root / "a.txt").write_text("base\n")
            hgit(root, "add", "a.txt")
            hgit(root, "commit", "-q", "-m", "base")
            hgit(root, "update-ref", "refs/remotes/origin/main", "HEAD")
            hgit(root, "checkout", "-q", "-b", "feat")
            (root / "a.txt").write_text("changed\n")

            started = run_cli(root, "review-start", "--full")
            self.assertEqual(started.returncode, 0, started.stdout + started.stderr)
            rid = _re.search(r"review (\w+)", started.stdout).group(1)

            bad = run_cli(root, "review-end", rid, "READY", "--reviewer", "attested:codex", "--read-list", "none")
            self.assertEqual(bad.returncode, 1)
            for provider in ("codex", "claude", "gemini", "openai", "anthropic"):
                self.assertNotIn(provider, bad.stdout.lower(), bad.stdout)

            ok = run_cli(root, "review-end", rid, "READY", "--reviewer", unknown_reader, "--read-list", "none")
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            common = Path(os.path.realpath(hgit(root, "rev-parse", "--path-format=absolute", "--git-common-dir")))
            receipt = json.loads((common / "verify-reviews" / f"{rid}.receipt.json").read_text())
            self.assertEqual(receipt["reviewer"], unknown_reader)

            # Description carries form:provider:model without the task/session id (preserving colons in model ids).
            self.assertEqual(vv._reviewer_kind("native"), "native")
            self.assertEqual(vv._reviewer_kind(gemini_reader), "attested:gemini:gemini-4-neon")
            self.assertEqual(vv._reviewer_kind(unknown_reader), "attested:acme:future-9")
            self.assertEqual(vv._reviewer_kind(merging_reader), "reader:acme:future-9")
            self.assertEqual(vv._reviewer_kind(colon_model_reader), "attested:openrouter:deepseek/r1:free")
            self.assertEqual(vv._reviewer_kind(slash_at_reader), "attested:zephyr-labs:quill/9-max@2")
            self.assertNotIn("task-42", vv._reviewer_kind(gemini_reader))
            self.assertNotIn("sess-7", vv._reviewer_kind(merging_reader))
            self.assertNotIn("verify-r1", vv._reviewer_kind(colon_model_reader))

        # 4. covers, publish, and withdraw answer identically when every reader is renamed.
        def flow(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            w.review(a)
            w.publish(a)
            m = w.on_main({"m": "m1"})
            cm = w.clean(a, m)
            w.publish(cm)
            b = w.change(cm, "B", {"g": "v2"})
            w.review(b, start=cm)
            w.publish(b)
            w.withdraw(b)

        w0 = _run_world(flow, seed=7)
        # Replay with every reader shifted to another family/model.
        saved = os.environ.copy()
        with tempfile.TemporaryDirectory(prefix="named-world-", dir="/tmp") as root_td:
            try:
                env = _clean_env()
                env.update(HOME=root_td, XDG_CONFIG_HOME=str(Path(root_td) / ".config"))
                os.environ.clear()
                os.environ.update(env)
                w1 = World(Path(root_td), 7, vs, reader_shift=1, verdict=vs.verify_verdict)
                flow(w1)
            finally:
                os.environ.clear()
                os.environ.update(saved)
        self.assertEqual(w0.problems, [])
        self.assertEqual(w1.problems, [])
        self.assertEqual(w0.outcomes, w1.outcomes)
        self.assertTrue(w0.outcomes)

    @logic_only(JUDGEMENT)
    def test_far_ahead_and_unknown_commit(self):
        def flow(w: World):
            # 259 commits ahead of main (past GitHub's 250-commit single compare page).
            cur = w.base
            for i in range(259):
                cur = w.change(cur, f"c{i}", {f"f": f"v{i}"})
            w.review(cur)
            ans = w.publish(cur)
            self.assertEqual(ans["outcome"], "published")

            # Unknown commit (404): refused before any POST.
            absent = w.change(w.base, "unpushed", {"u": "only-local"})
            w.review(absent)
            ans2 = w.publish(absent, missing=True)
            self.assertEqual(ans2["outcome"], "refused")
            self.assertFalse(ans2["posted"])

        w = _run_world(flow)
        self.assertEqual(w.problems, [])

    def test_replace_ref_on_parent(self):
        def flow(w: World):
            good = w.change(w.base, "good", {"a": "good"})
            w.review(good)
            evil = w.change(w.base, "evil", {"a": "evil"})
            # Point a replace ref in the clone from evil -> good so the clone thinks evil has good's tree.
            hgit(w.dev, "update-ref", f"refs/replace/{evil}", good)
            ans = w.publish(evil)
            self.assertEqual(ans["outcome"], "refused")
            self.assertFalse(ans["posted"])

        w = _run_world(flow)
        self.assertEqual(w.problems, [])

    def test_shallow_file_whole_objects(self):
        def flow(w: World):
            m = w.on_main({"base": "m1"})
            a = w.change(m, "A", {"work": "w1"})
            w.review(a)
            m2 = w.on_main({"other": "m2"})
            cm = w.clean(a, m2)
            # Write a shallow file on a clone that still holds all objects: must still judge cleanly.
            (w.dev / ".git" / "shallow").write_text(f"{m}\n")
            ans = w.publish(cm)
            self.assertEqual(ans["outcome"], "published")
            self.assertEqual(ans["how"], "clean merge of main")

        w = _run_world(flow)
        self.assertEqual(w.problems, [])

    @logic_only(JUDGEMENT)
    def test_fork_head(self):
        def flow(w: World):
            # 1. Fork PR head: compare answers, pulls is empty (S6), branch_heads is empty -> refused, no POST.
            a = w.change(w.base, "A", {"f": "v1"})
            w.review(a)
            w.open_pull(a, fork=True)  # R holds a only as refs/pull/<n>/head
            self.assertEqual(w.server.pulls(a), [])
            self.assertEqual(w.server.branch_heads(a), [])
            ans = vs.publish(str(w.dev), a, w.server, machine="desktop")
            self.assertEqual(ans["outcome"], "refused")
            self.assertFalse(ans["posted"])
            self.assertIn("not the head of a branch of R", ans["reason"])
            self.assertIn("push the branch to R, then `publish` again", ans["reason"])
            self.assertIsNone(w.server.verdict(a))

            # 2. Commit strictly under a branch's head: branch moved on -> branch_heads is empty -> refused, no POST.
            b = w.change(a, "B", {"f": "v2"})
            w.send(b, branch="feature")
            self.assertEqual(w.server.branch_heads(b), ["feature"])
            self.assertEqual(w.server.branch_heads(a), [])
            ans2 = vs.publish(str(w.dev), a, w.server, machine="desktop")
            self.assertEqual(ans2["outcome"], "refused")
            self.assertFalse(ans2["posted"])
            self.assertIn("not the head of a branch of R", ans2["reason"])
            self.assertIsNone(w.server.verdict(a))

        w = _run_world(flow)
        self.assertEqual(w.problems, [])

    @logic_only(JUDGEMENT)
    def test_withdraw_again_completes(self):
        # §8 & §11: a withdraw cut off after writing marks (open_heads fails) is completed by
        # the next withdraw in that clone — both of the same commit and of another commit.
        def flow_same_commit(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            ra = w.review(a)
            w.publish(a)
            m = w.on_main({"m": "m1"})
            cm = w.clean(a, m)
            w.publish(cm)

            # First withdraw writes mark, then open_heads fails -> unread, cm still green.
            w.server.arm("open_heads", 1)
            ans1 = vs.withdraw(str(w.dev), a, "defect", w.server, machine="desktop")
            self.assertEqual(ans1["outcome"], "unread")
            self.assertEqual(ans1["marked"], [ra])
            self.assertEqual(w.server.verdict(a), "failure")
            self.assertEqual(w.server.verdict(cm), "success")

            # Second withdraw of the SAME commit completes the reach step over all marks on disk.
            # It computes without its own earlier marks, so it names what the first one marked
            # and writes nothing again (§8, "Run again after a cut").
            ans2 = vs.withdraw(str(w.dev), a, "defect", w.server, machine="desktop")
            self.assertEqual(ans2["outcome"], "withdrawn")
            self.assertEqual(ans2["marked"], [ra])
            self.assertIn(cm, ans2["failed"])
            self.assertEqual(w.server.verdict(cm), "failure")

        def flow_other_commit(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            ra = w.review(a)
            w.publish(a)
            m = w.on_main({"m": "m1"})
            cm = w.clean(a, m)
            w.publish(cm)

            b = w.change(m, "B", {"b": "b1"})
            w.review(b)
            w.publish(b)
            # Also a third unrelated green head that must stay green (kept).
            c = w.change(m, "C", {"c": "c1"})
            w.review(c)
            w.publish(c)

            w.server.arm("open_heads", 1)
            ans1 = vs.withdraw(str(w.dev), a, "defect-a", w.server, machine="desktop")
            self.assertEqual(ans1["outcome"], "unread")
            self.assertEqual(ans1["marked"], [ra])
            self.assertEqual(w.server.verdict(cm), "success")

            # Second withdraw of ANOTHER commit (b) in the same clone must fail both b and cm, keeping c.
            ans2 = vs.withdraw(str(w.dev), b, "defect-b", w.server, machine="desktop")
            self.assertEqual(ans2["outcome"], "withdrawn")
            self.assertEqual(ans2["failed"][0], b)
            self.assertIn(cm, ans2["failed"])
            self.assertIn(c, ans2["kept"])
            self.assertEqual(w.server.verdict(b), "failure")
            self.assertEqual(w.server.verdict(cm), "failure")
            self.assertEqual(w.server.verdict(c), "success")

        def flow_cut_between_posts(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            w.review(a)
            w.publish(a)
            m = w.on_main({"m": "m1"})
            h1 = w.clean(a, m)
            w.publish(h1)
            h2 = hcommit(w.dev, "same-tree", htree(w.dev, a), w.base)
            w.publish(h2)

            # Cut off post_status on the 3rd post (named commit a + h1 succeed; h2 fails).
            orig_post = w.server.post_status
            post_count = {"n": 0}

            def flaky_post(cid, state, desc, target_url=None):
                post_count["n"] += 1
                if post_count["n"] == 3:
                    raise HarnessUnread("cut between posts")
                return orig_post(cid, state, desc, target_url=target_url)

            w.server.post_status = flaky_post
            ans1 = vs.withdraw(str(w.dev), a, "defect", w.server, machine="desktop")
            self.assertEqual(ans1["outcome"], "unread")
            self.assertEqual(len(ans1["failed"]), 2)
            # Retry uncut: finishes remaining green head so end state matches uncut run.
            w.server.post_status = orig_post
            ans2 = vs.withdraw(str(w.dev), a, "defect", w.server, machine="desktop")
            self.assertEqual(ans2["outcome"], "withdrawn")
            for cid in (a, h1, h2):
                self.assertEqual(w.server.verdict(cid), "failure")

        for fn in (flow_same_commit, flow_other_commit, flow_cut_between_posts):
            w = _run_world(fn)
            self.assertEqual(w.problems, [])

    @logic_only(JUDGEMENT)
    def test_publish_cut_after_post_before_readback_reaches_uncut_end_state(self):
        def flow(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            w.review(a)
            w.send(a, branch="feat-a")
            w.server.add_pull(a)

            orig_statuses = w.server.statuses
            calls = {"n": 0}

            def fail_readback(cid):
                calls["n"] += 1
                if calls["n"] == 2:
                    raise HarnessUnread("readback cut")
                return orig_statuses(cid)

            w.server.statuses = fail_readback
            ans1 = vs.publish(str(w.dev), a, w.server, machine="desktop")
            self.assertEqual(ans1["outcome"], "unconfirmed")
            self.assertTrue(ans1["posted"])
            self.assertEqual(w.server.verdict(a), "success")

            w.server.statuses = orig_statuses
            ans2 = vs.publish(str(w.dev), a, w.server, machine="desktop")
            self.assertEqual(ans2["outcome"], "published")
            self.assertFalse(ans2["posted"])
            self.assertEqual(w.server.verdict(a), "success")

        w = _run_world(flow)
        self.assertEqual(w.problems, [])

    @logic_only(JUDGEMENT)
    def test_publish_puts_back_at_first_read(self):
        # §5 step 4 & §11: a failure under a newer success is an overwritten withdrawal;
        # publish puts failure back at step 4 using the same routine as step 6.
        def flow_overwritten_history(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            w.review(a)
            w.send(a, branch="feat-a")
            w.server.add_pull(a)

            # History (oldest -> newest): success, older failure, newer failure, success (newest).
            w.server.post_status(a, "success", "reviewed r0; native @ desktop:/repo")
            w.server.post_status(a, "failure", "withdrawn: older reason")
            w.server.post_status(a, "failure", "withdrawn: newest defect")
            w.server.post_status(a, "success", "reviewed r1; native @ desktop:/repo")
            self.assertEqual(w.server.verdict(a), "success")

            ans = vs.publish(str(w.dev), a, w.server, machine="desktop")
            self.assertEqual(ans["outcome"], "withdrawn")
            self.assertTrue(ans["posted"])
            self.assertEqual(w.server.verdict(a), "failure")
            self.assertEqual(w.server.newest(a)["description"], "withdrawn: newest defect")

            # Once failure is already newest: publish posts nothing and exits 4.
            posts_before = len(w.server.statuses(a))
            code, lines = vv.publish_cli(str(w.dev), a, server=w.server, repo="o/r", machine="desktop")
            self.assertEqual(code, 4, lines)
            self.assertEqual(len(w.server.statuses(a)), posts_before)

            # Same overwritten state through publish_cli directly exits 4 and puts failure back.
            w.server.post_status(a, "success", "re-overwritten")
            self.assertEqual(w.server.verdict(a), "success")
            code2, lines2 = vv.publish_cli(str(w.dev), a, server=w.server, repo="o/r", machine="desktop")
            self.assertEqual(code2, 4, lines2)
            self.assertEqual(w.server.verdict(a), "failure")
            self.assertEqual(w.server.newest(a)["description"], "withdrawn: newest defect")

        def flow_cutoff_after_competing_withdrawal(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            w.review(a)
            w.send(a, branch="feat-cut")
            w.server.add_pull(a)

            orig_statuses = w.server.statuses
            orig_post = w.server.post_status
            reads = {"n": 0}
            race_injected = {"done": False}

            def racing_post(cid, state, desc, target_url=None):
                if not race_injected["done"] and state == "success":
                    race_injected["done"] = True
                    # Competing withdrawal lands between step 4 read and step 5 POST.
                    orig_post(cid, "failure", "withdrawn: competing race")
                return orig_post(cid, state, desc, target_url=target_url)

            def cutoff_second_read(cid):
                reads["n"] += 1
                if reads["n"] == 2:
                    raise HarnessUnread("cut off before step 6 readback")
                return orig_statuses(cid)

            w.server.post_status = racing_post
            w.server.statuses = cutoff_second_read
            ans1 = vs.publish(str(w.dev), a, w.server, machine="desktop")
            self.assertEqual(ans1["outcome"], "unconfirmed")
            self.assertTrue(ans1["posted"])
            # Server is left with success newest over the competing failure.
            self.assertEqual(w.server.verdict(a), "success")

            # Retry publish cleanly: step 4 puts the withdrawal back and exits 4.
            w.server.post_status = orig_post
            w.server.statuses = orig_statuses
            code2, lines2 = vv.publish_cli(str(w.dev), a, server=w.server, repo="o/r", machine="desktop")
            self.assertEqual(code2, 4, lines2)
            self.assertEqual(w.server.verdict(a), "failure")
            self.assertEqual(w.server.newest(a)["description"], "withdrawn: competing race")

        def flow_restore_failure_or_readback_unconfirmed(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            w.review(a)
            w.send(a, branch="feat-unc")
            w.server.add_pull(a)

            w.server.post_status(a, "failure", "withdrawn: defect")
            w.server.post_status(a, "success", "overwrote")

            orig_post = w.server.post_status
            orig_statuses = w.server.statuses

            # 1. Restore POST raises Unread -> unconfirmed (posted=True), CLI exits 5.
            def fail_post(_cid, _state, _desc, target_url=None):
                raise HarnessUnread("post failed")

            w.server.post_status = fail_post
            code_p, _ = vv.publish_cli(str(w.dev), a, server=w.server, repo="o/r", machine="desktop")
            self.assertEqual(code_p, 5)
            ans_p = vs.publish(str(w.dev), a, w.server, machine="desktop")
            self.assertEqual(ans_p["outcome"], "unconfirmed")
            self.assertTrue(ans_p["posted"])

            # 2. Restore POST lands, follow-up read raises Unread -> unconfirmed (posted=True), CLI exits 5.
            w.server.post_status = orig_post
            reads = {"n": 0}

            def fail_second_read(cid):
                reads["n"] += 1
                if reads["n"] == 2:
                    raise HarnessUnread("readback failed")
                return orig_statuses(cid)

            w.server.statuses = fail_second_read
            code_r, _ = vv.publish_cli(str(w.dev), a, server=w.server, repo="o/r", machine="desktop")
            self.assertEqual(code_r, 5)

            # 3. Restore POST lands, another success beats it before follow-up read -> unconfirmed (exit 5).
            w.server.statuses = orig_statuses
            w.server.post_status(a, "success", "overwrote again")

            def overwritten_immediately(cid, state, desc, target_url=None):
                orig_post(cid, state, desc, target_url=target_url)
                if state == "failure":
                    orig_post(cid, "success", "another racer")

            w.server.post_status = overwritten_immediately
            code_s, _ = vv.publish_cli(str(w.dev), a, server=w.server, repo="o/r", machine="desktop")
            self.assertEqual(code_s, 5)
            w.server.post_status = orig_post

        for fn in (
            flow_overwritten_history,
            flow_cutoff_after_competing_withdrawal,
            flow_restore_failure_or_readback_unconfirmed,
        ):
            w = _run_world(fn)
            self.assertEqual(w.problems, [])

    @logic_only(JUDGEMENT)
    def test_description_keeps_the_place(self):
        # §5 step 5 & INTERFACE.md §4: whole when it fits; else path cut from left down to
        # MIN_PATH_TAIL (24); if still too long, reader name cut from right as `<start>...`;
        # only an overlong host falls back to a plain 140-char cut.
        rid = "0123456789abcdef"
        long_path = "/Users/miquelstam/worktrees/Endoxia/t3-d455f0cd/repo-step1/.git"
        short_path = "/tmp/repo/.git"
        long_reader = "attested:openrouter-enterprise:anthropic/claude-opus-4.6-thinking:tier-max-extended-2026:req-99"
        long_reader_kind = vv._reviewer_kind(long_reader)

        def make_receipts(reviewer: str):
            return {
                rid: vv._Receipt(
                    id=rid,
                    kind="full",
                    base="b" * 40,
                    tree="a" * 40,
                    predecessor=None,
                    merge=None,
                    parents=(),
                    verdict="READY",
                    reviewer=reviewer,
                    ended="2026-12-13T00:00:00Z",
                )
            }

        # 1. Short case: unchanged, whole.
        short_desc = vv._format_publish_description(
            "reviewed", [rid], make_receipts("native"), "desktop", short_path
        )
        self.assertEqual(short_desc, f"reviewed; review {rid}; native @ desktop:{short_path}")

        # 2. Long reader name (would leave < 24 chars of path under old code):
        #    <= 140 chars, holds ` @ desktop:`, ends with `...` + last 24 chars of path, reader ends with `...`.
        desc = vv._format_publish_description(
            "reviewed integration", [rid], make_receipts(long_reader), "desktop", long_path
        )
        self.assertLessEqual(len(desc), vv.DESCRIPTION_LIMIT)
        self.assertIn(" @ desktop:", desc)
        before_place, after_place = desc.split(" @ desktop:", 1)
        self.assertEqual(after_place, f"...{long_path[-24:]}")
        self.assertTrue(before_place.endswith("..."), before_place)
        self.assertIn(long_reader_kind[:16], before_place)

        # 3. Long reader name with a short path (< 24 chars): keeps the whole path (no `...` on path).
        desc_short_path = vv._format_publish_description(
            "reviewed integration", [rid], make_receipts(long_reader), "desktop", short_path
        )
        self.assertLessEqual(len(desc_short_path), vv.DESCRIPTION_LIMIT)
        before_s, after_s = desc_short_path.split(" @ desktop:", 1)
        self.assertEqual(after_s, short_path)
        self.assertTrue(before_s.endswith("..."), before_s)

        # 4. Path cut alone suffices (tail >= 24): reader name stays whole.
        mid_reader = "attested:gemini:gemini-4-neon:req-1"
        deep_path = "/var/folders/ab/cd/ef/gh/ij/kl/mn/op/qr/st/uv/wx/yz/endoxia-worktree/.git"
        desc_mid = vv._format_publish_description(
            "reviewed", [rid], make_receipts(mid_reader), "desktop", deep_path
        )
        self.assertLessEqual(len(desc_mid), vv.DESCRIPTION_LIMIT)
        before_m, after_m = desc_mid.split(" @ desktop:", 1)
        self.assertEqual(before_m, f"reviewed; review {rid}; attested:gemini:gemini-4-neon")
        self.assertTrue(after_m.startswith("..."))
        self.assertGreaterEqual(len(after_m) - 3, 24)
        self.assertTrue(deep_path.endswith(after_m[3:]))

        # 5. "No changes from base" form (no reader name): cuts path down to >= 24, plain cut only on huge host.
        desc_empty = vv._format_publish_description(
            "reviewed", [], {}, "desktop", "/x" * 60 + "/repo/.git"
        )
        self.assertLessEqual(len(desc_empty), vv.DESCRIPTION_LIMIT)
        _, after_e = desc_empty.split(" @ desktop:", 1)
        self.assertTrue(after_e.startswith("..."))
        self.assertGreaterEqual(len(after_e) - 3, 24)

        desc_huge_host = vv._format_publish_description(
            "reviewed", [rid], make_receipts(long_reader), "h" * 130, long_path
        )
        self.assertEqual(len(desc_huge_host), vv.DESCRIPTION_LIMIT)

    @logic_only(JUDGEMENT)
    def test_empty_commit_on_covered_head(self):
        def flow(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            w.review(a)
            empty = hcommit(w.dev, "empty", htree(w.dev, a), a)
            ans = w.publish(empty)
            self.assertEqual(ans["outcome"], "published")

        w = _run_world(flow)
        self.assertEqual(w.problems, [])

    @logic_only(JUDGEMENT)
    def test_eight_liveness_flows(self):
        def flow(w: World):
            # 1. Review then commit
            c1 = w.change(w.base, "c1", {"a": "1"})
            r1 = w.review(c1)
            self.assertEqual(w.publish(c1)["outcome"], "published")
            # 2. Fix before commit (NEEDS_FIX -> delta READY)
            c2 = w.change(w.base, "c2", {"b": "bad"})
            r2 = w.review(c2, verdict="NEEDS_FIX")
            c2_fix = w.change(w.base, "c2fix", {"b": "good"})
            w.review(c2_fix, after=r2)
            self.assertEqual(w.publish(c2_fix)["outcome"], "published")
            # 3. Clean integration
            m1 = w.on_main({"m1": "m1"})
            ci = w.clean(c1, m1)
            self.assertEqual(w.publish(ci)["outcome"], "published")
            # 4. Second integration
            m2 = w.on_main({"m2": "m2"})
            ci2 = w.clean(ci, m2)
            self.assertEqual(w.publish(ci2)["outcome"], "published")
            # 5. Fix after integration (delta starting from covered merge commit)
            fix = w.change(ci2, "fix", {"a": "2"})
            w.review(fix, start=ci2)
            self.assertEqual(w.publish(fix)["outcome"], "published")
            # 6. Own squash on unchanged base
            s1 = w.change(m2, "s1", {"s": "s1"})
            s2 = w.change(s1, "s2", {"s": "s2"})
            w.review(s2)
            squashed = hcommit(w.dev, "squashed", htree(w.dev, s2), m2)
            self.assertEqual(w.publish(squashed)["outcome"], "published")
            # 7. Adoption followed by full review
            pr1 = w.change(m2, "pr1", {"p": "p1"})
            sq = w.advance(pr1)
            w.track()
            pr2 = w.change(pr1, "pr2", {"p": "p2"})
            w.work_at(pr2)
            hgit(w.dev, "merge", "-q", "--no-ff", "-s", "ours", "-m", "adopt", sq)
            adopted = hgit(w.dev, "rev-parse", "HEAD")
            w.review(adopted)
            self.assertEqual(w.publish(adopted)["outcome"], "published")
            # 8. Reviewed conflict
            base_c = w.on_main({"x": "orig"})
            left = w.change(base_c, "left", {"x": "left"})
            rl = w.review(left)
            right = w.on_main({"x": "right"})
            resolved_tree = hedit(w.dev, left, {"x": "both"})
            mc = hcommit(w.dev, "resolved", resolved_tree, left, right)
            w.review(mc, integration=rl)
            self.assertEqual(w.publish(mc)["outcome"], "published")

        w = _run_world(flow)
        self.assertEqual(w.problems, [])


    @logic_only(JUDGEMENT)
    def test_a_success_names_its_base(self):
        """Every `success` names, as its `target_url`, the compare of exactly the diff it
        covers: R as GitHub names it, step 2's merge base B (here not main's tip) and H. A
        squash on main leaves B in place, so a retry posts nothing (landing-v2.md section 5
        steps 4 and 5; mutations `success-names-no-base`, `names-main-tip`)."""

        def flow(w: World):
            a = w.change(w.base, "A", {"f": "a1"})
            w.review(a)
            w.on_main({"m": "m1"})
            self.assertNotEqual(w.server.tip, w.base)
            w.server.full_name = lambda: "Owner-Renamed/repo.name"
            _govern(w, [QUEUE], {26363474: {"bypass_actors": [ADMIN_THROUGH_A_PR]}})
            w.open_pull(a)
            answer = vs.publish(str(w.dev), a, w.server, machine="desktop")
            url = w.server.newest(a).get("target_url")
            self.assertEqual(url, f"https://github.com/Owner-Renamed/repo.name/compare/{w.base}...{a}")
            self.assertEqual(vv.verdict_base(url, "Owner-Renamed/repo.name", a), w.base)
            self.assertEqual((answer["outcome"], answer["posted"], answer["base"]),
                             ("published", True, w.base), answer)
            # Main takes the same content as a squash: the base stays and so does the success.
            w.on_main({"n": "n1"})
            again = vs.publish(str(w.dev), a, w.server, machine="desktop")
            self.assertEqual((again["outcome"], again["posted"], again["base"]),
                             ("published", False, w.base), again)

        _run_world(flow)

    @logic_only(JUDGEMENT)
    def test_published_again_after_the_base_moved(self):
        """A merge commit on main moves H's merge base without H moving. The `success` posted
        before names the old base and never counts as already published: `publish` posts
        again at the new base when H is covered there, and refuses when it is not, leaving
        the old `success` naming its own base (section 4, "A base that moves under a head";
        section 5 steps 4 and 6; mutation `published-at-any-base`)."""

        def covered_at_the_new_base(w: World):
            x = w.change(w.base, "X", {"x": "x1"})
            first = w.review(x)
            h = w.change(x, "H", {"h": "h1"})
            w.review(h, after=first)
            _govern(w, [QUEUE], {26363474: {"bypass_actors": [ADMIN_THROUGH_A_PR]}})
            w.open_pull(h)
            before = vs.publish(str(w.dev), h, w.server, machine="desktop")
            self.assertEqual(before["outcome"], "published", before)
            _merge_back(w, x)
            answer = vs.publish(str(w.dev), h, w.server, machine="desktop")
            self.assertEqual((answer["outcome"], answer["posted"]), ("published", True), answer)
            self.assertEqual(answer["base"], x)
            name = w.server.full_name()
            self.assertEqual(vv.verdict_base(w.server.newest(h)["target_url"], name, h), x)

        def refused_at_the_new_base(w: World):
            x = w.change(w.base, "X", {"x": "x1"})
            h = w.change(x, "H", {"h": "h1"})
            w.review(h)  # one full review, from L's tree to H's
            _govern(w, [QUEUE], {26363474: {"bypass_actors": [ADMIN_THROUGH_A_PR]}})
            w.open_pull(h)
            self.assertEqual(vs.publish(str(w.dev), h, w.server, machine="desktop")["outcome"],
                             "published")
            _merge_back(w, x)
            answer = vs.publish(str(w.dev), h, w.server, machine="desktop")
            self.assertEqual((answer["outcome"], answer["posted"]), ("refused", False), answer)
            name = w.server.full_name()
            self.assertEqual(vv.verdict_base(w.server.newest(h)["target_url"], name, h), w.base)

        for flow in (covered_at_the_new_base, refused_at_the_new_base):
            with self.subTest(flow=flow.__name__):
                _run_world(flow)

    def test_the_verdict_url_parser_is_strict(self):
        """The one parser names a base only for exactly this R's compare of two full
        lowercase ids ending in H; every other URL names none (section 5 step 5, the
        orchestrator 2026-12-14: the suite's gate and the reporter call the same function)."""
        repo = "Owner-1/repo_name.x"
        base = "0123456789abcdef0123456789abcdef01234567"
        head = "89abcdef0123456789abcdef0123456789abcdef"
        url = vv.target_url(repo, base, head)
        self.assertEqual(url, f"https://github.com/{repo}/compare/{base}...{head}")
        self.assertEqual(vv.verdict_base(url, repo, head), base)
        compare = f"https://github.com/{repo}/compare/"
        names_none = {
            "another repository": (url, "Owner-1/other", head),
            "the repository in another case": (url, "owner-1/repo_name.x", head),
            "a repository that is no slug": (url.replace(repo, "Owner-1"), "Owner-1", head),
            "another head": (url, repo, "f" * 40),
            "a short base": (f"{compare}{base[:12]}...{head}", repo, head),
            "an upper-case base": (f"{compare}{base.upper()}...{head}", repo, head),
            "a 64-character base": (f"{compare}{base}{'0' * 24}...{head}", repo, head),
            "a short head": (vv.target_url(repo, base, head[:12]), repo, head[:12]),
            "an upper-case head": (vv.target_url(repo, base, head.upper()), repo, head.upper()),
            "a trailing slash": (url + "/", repo, head),
            "a query": (url + "?w=1", repo, head),
            "a fragment": (url + "#files", repo, head),
            "http": (url.replace("https://", "http://"), repo, head),
            "another host": (url.replace("//github.com/", "//github.example.com/"), repo, head),
            "the API host": (url.replace("//github.com/", "//api.github.com/repos/"), repo, head),
            "two dots": (f"{compare}{base}..{head}", repo, head),
            "four dots": (f"{compare}{base}....{head}", repo, head),
            "a path before the repository": (url.replace("github.com/", "github.com/x/"), repo, head),
            "no compare": (url.replace("/compare/", "/commit/"), repo, head),
            "an empty base": (f"{compare}...{head}", repo, head),
            "no URL": (None, repo, head),
            "an empty URL": ("", repo, head),
        }
        for name, args in names_none.items():
            with self.subTest(name):
                self.assertIsNone(vv.verdict_base(*args))

    @logic_only(JUDGEMENT)
    def test_an_ungoverned_repository_gets_no_success(self):
        """No `merge_queue` rule on the default branch, or a ruleset that lets an actor bypass
        it other than through a pull request: exit 6, nothing posted, the plain line and the
        merge line. A bypass list GitHub does not return: posted, `bypass=unread`, said.
        Either read failing: exit 2, nothing written. A withdrawal is put back first
        (landing-v2.md section 3 "Governed", section 5 steps 4 and 7; mutations
        `ungoverned-posts`, `bypass-always-ignored`)."""

        def setting(w: World) -> str:
            a = w.change(w.base, "A", {"f": "v1"})
            w.review(a)
            w.open_pull(a)
            return a

        def publish_cli(w: World, a: str):
            return vv.publish_cli(str(w.dev), a, server=w.server, repo="o/r", machine="desktop")

        merge_line = "merge: gh pr merge 1 -R o/r --squash --match-head-commit {}"

        def no_queue(w: World):
            a = setting(w)
            _govern(w, [REQUIRES_VERDICT], {})
            code, lines = publish_cli(w, a)
            self.assertEqual(code, 6, lines)
            self.assertEqual(w.server.newest(a), {})
            self.assertIn("verdict=ungoverned", lines[0])
            self.assertIn("queue=no required=yes governed=no bypass=-", lines[0])
            self.assertEqual(lines[1], "this repository is not governed: direct pushes bypass the gate "
                                       "(no merge_queue rule on main); nothing was posted, the review holds")
            self.assertEqual(lines[2:], [merge_line.format(a)])
            answer = vs.publish(str(w.dev), a, w.server, machine="desktop")
            self.assertEqual((answer["outcome"], answer["posted"], answer["base"], answer["bypass"]),
                             ("ungoverned", False, None, None), answer)

        def bypass_always(w: World):
            a = setting(w)
            _govern(w, [QUEUE, REQUIRES_VERDICT], {26363474: {"bypass_actors": [
                ADMIN_THROUGH_A_PR,
                {"actor_id": 9, "actor_type": "Integration", "bypass_mode": "always"}]}})
            code, lines = publish_cli(w, a)
            self.assertEqual(code, 6, lines)
            self.assertEqual(w.server.newest(a), {})
            self.assertIn("queue=yes required=yes governed=no bypass=read", lines[0])
            self.assertIn("(ruleset 26363474 lets Integration 9 bypass always)", lines[1])
            self.assertEqual(lines[2:], [merge_line.format(a)])

        def bypass_list_not_returned(w: World):
            a = setting(w)
            _govern(w, [QUEUE], {})
            code, lines = publish_cli(w, a)
            self.assertEqual(code, 0, lines)
            self.assertEqual(w.server.verdict(a), "success")
            self.assertIn("queue=yes required=no governed=yes bypass=unread", lines[0])
            self.assertEqual(lines[1], "who may push directly was not read (merge_queue in ruleset "
                                       "26363474; who may bypass ruleset 26363474 was not returned to "
                                       "this token)")
            self.assertEqual(lines[2:], [merge_line.format(a)])
            answer = vs.publish(str(w.dev), a, w.server, machine="desktop")
            self.assertEqual((answer["outcome"], answer["bypass"]), ("published", "unread"), answer)

        def a_read_fails(w: World):
            a = setting(w)
            for rules, ruleset in ((None, {}), ([QUEUE], None)):
                def unread(*_args):
                    raise HarnessUnread("rules 502")
                w.server.rules = unread if rules is None else (lambda branch: [dict(QUEUE)])
                w.server.ruleset = unread if ruleset is None else (lambda rid: {})
                code, lines = publish_cli(w, a)
                self.assertEqual(code, 2, lines)
                self.assertIn("reading the default branch's rules failed", lines[0])
                self.assertEqual(w.server.newest(a), {})

        def withdrawal_put_back_first(w: World):
            a = setting(w)
            w.server.put(a, "failure", "withdrawn: defect")
            w.server.put(a, "success", "overwrote")
            _govern(w, [], {})
            code, lines = publish_cli(w, a)
            self.assertEqual(code, 4, lines)
            self.assertEqual(w.server.newest(a)["state"], "failure")

        for flow in (no_queue, bypass_always, bypass_list_not_returned, a_read_fails,
                     withdrawal_put_back_first):
            with self.subTest(flow=flow.__name__):
                _run_world(flow)


class _FakeHTTPResponse:
    def __init__(self, payload, headers=None):
        self._body = json.dumps(payload).encode("utf-8")
        self.headers = headers or {}

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class GitHubHttpPortAndCliTest(unittest.TestCase):
    """Real GitHubServer HTTP pagination, S8 422 mapping, verdict-app.json token minting, and CLI exit codes."""

    def test_parse_github_repo(self):
        for url, expected in (
            ("git@github.com:EndoxiaBV/Endoxia.git", "EndoxiaBV/Endoxia"),
            ("ssh://git@github.com/EndoxiaBV/Endoxia.git", "EndoxiaBV/Endoxia"),
            ("https://github.com/mqlstam/claude-plugins.git", "mqlstam/claude-plugins"),
            ("https://x-access-token:tok@github.com/o/r", "o/r"),
            ("https://gitlab.com/o/r.git", None),
            ("", None),
        ):
            self.assertEqual(vv.parse_github_repo(url), expected, url)

    def test_s8_http_422_missing_commit_maps_to_not_found(self):
        def fake_urlopen(req, timeout=30):
            raise urllib.error.HTTPError(
                req.full_url,
                422,
                "Unprocessable Entity",
                {},
                io.BytesIO(b'{"message":"No commit found for SHA: deadbeef","status":"422"}'),
            )

        srv = vv.GitHubServer("o/r", "tok", identity_override="me", urlopen=fake_urlopen)
        with self.assertRaises(vv.NotFound):
            srv.post_status("0" * 40, "failure", "withdrawn")

    def test_pagination_follows_link_next_and_refuses_past_10_pages(self):
        calls = []

        def fake_urlopen(req, timeout=30):
            calls.append(req.full_url)
            page = len(calls)
            if page == 1:
                return _FakeHTTPResponse(
                    [{"context": "verify/verdict", "state": "success", "description": "p1", "creator": {"login": "u"}}],
                    headers={"Link": '<https://api.github.com/repos/o/r/commits/aaa/statuses?page=2>; rel="next"'},
                )
            return _FakeHTTPResponse(
                [{"context": "verify/verdict", "state": "failure", "description": "p2", "creator": {"login": "u"}}],
            )

        srv = vv.GitHubServer("o/r", "tok", identity_override="u", urlopen=fake_urlopen)
        got = srv.statuses("a" * 40)
        self.assertEqual([s["state"] for s in got], ["success", "failure"])
        self.assertEqual(len(calls), 2)

        # Past MAX_PAGES (10): raises Unread.
        def endless_urlopen(req, timeout=30):
            return _FakeHTTPResponse(
                [],
                headers={"Link": '<https://api.github.com/repos/o/r/commits/aaa/statuses?page=99>; rel="next"'},
            )

        srv2 = vv.GitHubServer("o/r", "tok", identity_override="u", urlopen=endless_urlopen)
        with self.assertRaises(vv.Unread):
            srv2.statuses("a" * 40)

    def test_graphql_open_heads_normalizes_uppercase_states(self):
        def fake_urlopen(req, timeout=30):
            return _FakeHTTPResponse({
                "data": {
                    "repository": {
                        "pullRequests": {
                            "pageInfo": {"hasNextPage": False, "endCursor": None},
                            "nodes": [
                                {
                                    "number": 7,
                                    "headRefOid": "a" * 40,
                                    "commits": {"nodes": [{"commit": {"oid": "a" * 40, "status": {"context": {
                                        "state": "SUCCESS", "targetUrl": f"https://github.com/o/r/compare/{'c' * 40}...{'a' * 40}"}}}}]},
                                },
                                {
                                    "number": 8,
                                    "headRefOid": "b" * 40,
                                    "commits": {"nodes": [{"commit": {"oid": "b" * 40, "status": {"context": {"state": "FAILURE"}}}}]},
                                },
                                {
                                    "number": 9,
                                    "headRefOid": "c" * 40,
                                    "commits": {"nodes": [{"commit": {"oid": "c" * 40, "status": None}}]},
                                },
                            ],
                        }
                    }
                }
            })

        srv = vv.GitHubServer("o/r", "tok", identity_override="u", urlopen=fake_urlopen)
        self.assertEqual(
            srv.open_heads(),
            [
                {"number": 7, "head": "a" * 40, "commit": "a" * 40, "verdict": "success",
                 "target_url": f"https://github.com/o/r/compare/{'c' * 40}...{'a' * 40}"},
                {"number": 8, "head": "b" * 40, "commit": "b" * 40, "verdict": "failure", "target_url": None},
                {"number": 9, "head": "c" * 40, "commit": "c" * 40, "verdict": None, "target_url": None},
            ],
        )

    def test_verdict_app_config_mode_600_and_real_openssl_jwt_mint(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = Path(tmp) / "verdict.pem"
            subprocess.run(
                ["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", str(key)],
                check=True, capture_output=True,
            )
            key.chmod(0o600)
            cfg = Path(tmp) / "verdict-app.json"
            cfg.write_text(json.dumps({
                "clientId": "Iv23verdict",
                "installationId": 999,
                "privateKeyPath": str(key),
                "repositories": ["EndoxiaBV/Endoxia"],
            }))
            # Mode 644 is refused out loud.
            cfg.chmod(0o644)
            with self.assertRaises(vv.ConfigError):
                vv.TokenPort.load_verdict_app(str(cfg))

            # Mode 600 succeeds and mints in memory using real openssl.
            cfg.chmod(0o600)
            requests_seen = []

            def fake_urlopen(req, timeout=30):
                requests_seen.append((req.get_method(), req.full_url, req.headers.get("Authorization")))
                if req.full_url.endswith("/access_tokens"):
                    return _FakeHTTPResponse({"token": "ghs_in_memory_only", "expires_at": "2099-01-01T00:00:00Z"})
                if req.full_url.endswith("/app"):
                    return _FakeHTTPResponse({"slug": "endoxia-verdict"})
                raise AssertionError(req.full_url)

            token, ident = vv.TokenPort.resolve("EndoxiaBV/Endoxia", verdict_app_path=str(cfg), urlopen=fake_urlopen)
            self.assertEqual(token, "ghs_in_memory_only")
            self.assertEqual(ident, "endoxia-verdict[bot]")
            self.assertEqual(len(requests_seen), 2)
            # No cache file created in tmp.
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["verdict-app.json", "verdict.pem"])

    def test_branch_heads_http_port_and_pagination(self):
        calls = []

        def fake_urlopen(req, timeout=30):
            calls.append(req.full_url)
            if len(calls) == 1:
                return _FakeHTTPResponse(
                    [{"name": "feat-a"}],
                    headers={"Link": '<https://api.github.com/repos/o/r/commits/aaa/branches-where-head?page=2>; rel="next"'},
                )
            return _FakeHTTPResponse([{"name": "feat-b"}])

        srv = vv.GitHubServer("o/r", "tok", identity_override="u", urlopen=fake_urlopen)
        self.assertEqual(srv.branch_heads("a" * 40), ["feat-a", "feat-b"])
        self.assertIn("/repos/o/r/commits/" + "a" * 40 + "/branches-where-head", calls[0])

    def test_publish_cli_pending_blocks_landing_until_the_missing_blob_returns(self):
        def run(w):
            _, head, twin, removed, _ = proof_cases.alternative_world(w, published=False)

            def publish():
                return vv.publish_cli(str(w.dev), head, server=w.server, machine=w.place(w.dev)[0])

            self.assertEqual(publish()[0], 0)  # H's review covers G
            with w.server.as_actor("other"):
                w.withdraw(twin)  # marks H's review; G's other way needs the removed blob
            code, lines = publish()
            self.assertEqual((code, w.server.verdict(head)), (8, "pending"))
            self.assertEqual(w.server.newest(head)["description"], vv.RECOVERY_DESCRIPTION)
            self.assertTrue(any(line.startswith("unanswered: ") and "origin-commit.py" in line for line in lines), lines)
            self.assertFalse(w.holds(w.dev))
            w.put_back(w.dev, removed)
            code, _ = publish()
            self.assertEqual((code, w.server.verdict(head)), (0, "success"))

        _run_world(run)

    def test_publish_cli_404_prints_push_url_via_typed_result(self):
        def flow(w: World):
            unpushed = w.change(w.base, "unpushed", {"u": "only-local"})
            w.review(unpushed)
            code, lines = vv.publish_cli(
                str(w.dev), unpushed, server=w.server, repo="EndoxiaBV/Endoxia", machine="desktop"
            )
            self.assertEqual(code, 3)
            self.assertTrue(any(line.startswith("push_url=") for line in lines), lines)

        _run_world(flow)

    def test_publish_cli_step7_reports_base_queue_required_governed_and_merge_line(self):
        def flow(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            w.review(a)
            w.send(a, branch="feat-a")
            w.server.add_pull(a, base="main")
            w.server.add_pull(a, base="release")

            # Step 7 reports step 4's read of the rules and sends no request of its own.
            _govern(w, [QUEUE, REQUIRES_VERDICT], {26363474: {"bypass_actors": [ADMIN_THROUGH_A_PR]}})
            code, lines = vv.publish_cli(str(w.dev), a, server=w.server, repo="EndoxiaBV/Endoxia", machine="desktop")
            self.assertEqual(code, 0)
            self.assertIn("verdict=published repo=EndoxiaBV/Endoxia", lines[0])
            self.assertIn(f"commit={a} base=main how=reviewed queue=yes required=yes governed=yes bypass=read",
                          lines[0])
            self.assertEqual(
                lines[1:],
                [f"merge: gh pr merge 1 -R EndoxiaBV/Endoxia --squash --match-head-commit {a}"],
                "only the PR targeting default branch main gets a merge line",
            )

            # Description on product path (machine=None) uses hostname and labels `reader:<family>:<model>`.
            b = w.change(w.base, "B", {"g": "v2"})
            rid = w.review(b)
            # Rewrite receipt to real machine id and reader reviewer.
            rec_path = hreview_dir(w.dev) / f"{rid}.receipt.json"
            rec = json.loads(rec_path.read_text())
            rec["reviewer"] = "reader:acme:future-9:coord-9"
            rec["origin"]["machine"] = vv.read_machine_id()
            rec_path.write_text(json.dumps(rec))
            w.send(b, branch="feat-b")
            code3, _ = vv.publish_cli(str(w.dev), b, server=w.server, repo="EndoxiaBV/Endoxia", machine=None)
            self.assertEqual(code3, 0)
            desc = w.server.newest(b)["description"]
            self.assertLessEqual(len(desc), vv.DESCRIPTION_LIMIT, desc)
            self.assertNotIn("coord-9", desc)
            head, at_host, place = desc.partition(f" @ {socket.gethostname()}:")
            self.assertTrue(at_host, desc)
            # INTERFACE §4: the place gives way first and the reader's name second, so the
            # name is whole unless the place is already down to `...` and its 24-character
            # tail (a CI runner's host name can be 60 characters long).
            reader = head.removeprefix(f"reviewed; review {rid}; ")
            if reader != "reader:acme:future-9":
                self.assertTrue(reader.endswith("..."), desc)
                self.assertTrue("reader:acme:future-9".startswith(reader[:-3]), desc)
                self.assertEqual(place[:3], "...", desc)
                self.assertEqual(len(place), 3 + vv.MIN_PATH_TAIL, desc)

        _run_world(flow)


if __name__ == "__main__":
    unittest.main()
