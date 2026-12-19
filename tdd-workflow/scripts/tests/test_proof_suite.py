"""The property suite (proof/) inside the unit run.

Every fixed case is judged on verify_verdict.py as it is, with its renamed replay, its
replay with other receipt ids and, for the cut-off class, every cut of it: on Linux every
case, in the macOS job (TDD_WORKFLOW_SYSTEM_ONLY=1) the cases whose behaviour the system
decides (cases.SYSTEM). The seed range and every mutation's
pinned worlds run in .github/workflows/tdd-workflow-proof.yml, the range in shards the
runner plans; what those jobs' verdicts rest on, when their workflow runs them, its one
verdict, and that section 6's list is the harness's, is held here."""

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HARNESS = Path(__file__).resolve().parent / "proof" / "harness"
if str(HARNESS) not in sys.path:
    sys.path.insert(0, str(HARNESS))

import generator  # noqa: E402
import mutations  # noqa: E402
import run  # noqa: E402
import trigger  # noqa: E402
from cases import CASES, SYSTEM  # noqa: E402
from logic_only import logic_only  # noqa: E402
from oracle import PROPERTIES  # noqa: E402

# The jobs of the proof workflow run on Linux alone.
ON_LINUX = "the proof workflow runs it on Linux alone"


class ProofSuiteTest(unittest.TestCase):
    def setUp(self):
        saved = os.environ.copy()

        def restore():
            os.environ.clear()
            os.environ.update(saved)

        self.addCleanup(restore)
        run.isolate()

    def test_fixed_cases_hold_on_the_rule(self):
        """Every fixed case; where TDD_WORKFLOW_SYSTEM_ONLY=1 (the macOS job,
        tests/logic_only.py) those whose behaviour the system decides (cases.SYSTEM, each
        with its reason): the rest is the same Python on the same git histories, judged on
        Linux."""
        rule = mutations.load(None)
        system_only = os.environ.get("TDD_WORKFLOW_SYSTEM_ONLY") == "1"
        for name, build in CASES.items():
            if system_only and name not in SYSTEM:
                continue
            with self.subTest(case=name):
                world = run.judge(name, build, rule, rename=True)
                self.assertEqual([str(red) for red in world.problems], [])


@logic_only(f"the runner's plan, counts and exit status over planted worlds; {ON_LINUX}")
class SeedRangeJobTest(unittest.TestCase):
    """The proof workflow runs the range in shards: the plan covers it exactly, and a shard
    is red on a red or an error, or when the seeds it judged are not the seeds it names,
    and green on honest refusals, which its summary counts."""

    def setUp(self):
        saved = os.environ.copy()

        def restore():
            os.environ.clear()
            os.environ.update(saved)

        self.addCleanup(restore)
        run.isolate()

    @staticmethod
    def seeds(shard):
        low, _, high = shard.partition("-")
        return list(range(int(low), int(high) + 1))

    def test_shards_cover_a_range_exactly(self):
        for start in (0, 1, 491):
            for length in range(1, 70):
                seeds = range(start, start + length)
                for count in range(1, length + 1):
                    with self.subTest(seeds=seeds, count=count):
                        parts = [self.seeds(shard) for shard in run.shards(seeds, count)]
                        self.assertEqual(len(parts), count)
                        self.assertEqual([s for part in parts for s in part], list(seeds))
                        sizes = [len(part) for part in parts]
                        self.assertLessEqual(max(sizes) - min(sizes), 1)

    def test_the_plan_job_prints_shards_that_cover_the_suites_own_range(self):
        # The plan job's own command, which names no range; GitHub turns its one line into
        # the shard matrix.
        plan = subprocess.run([sys.executable, str(HARNESS / "run.py"), "--plan", "8"],
                              capture_output=True, text=True, check=True)
        shards = json.loads(plan.stdout)
        self.assertEqual(len(shards), 8)
        self.assertEqual([s for shard in shards for s in self.seeds(shard)],
                         list(generator.RANGE))
        refused = subprocess.run([sys.executable, str(HARNESS / "run.py"), "--seeds", "0-3",
                                  "--plan", "6"], capture_output=True, text=True)
        self.assertEqual(refused.returncode, 2)

    def test_without_seeds_the_runner_judges_the_suites_own_range(self):
        with mock.patch.object(sys, "argv", ["run.py", "--no-cases"]):
            args = run.arguments()
        self.assertEqual([seed for part in args.selections for seed in part],
                         list(generator.RANGE))

    def shard(self, seeds, worlds):
        """Run `--seeds SEEDS --no-cases --summary FILE` over the given worlds, which stand
        in for the generator's: returns the exit status and the summary's text."""
        with tempfile.TemporaryDirectory() as tmp:
            summary = Path(tmp) / "summary.md"
            argv = ["run.py", "--seeds", seeds, "--no-cases", "--summary", str(summary)]
            with mock.patch.object(sys, "argv", argv):
                args = run.arguments()
            with contextlib.redirect_stdout(io.StringIO()):
                status, _ = run.run(args, worlds, mutations.load(None), "0" * 64)
            return status, summary.read_text()

    @staticmethod
    def quiet(world):
        pass

    @staticmethod
    def planted_red(world):
        world.red("planted red", "claim")

    @staticmethod
    def planted_refusal(world):
        world.refusals.add("copy-clone")

    def test_a_shard_that_judged_fewer_seeds_than_it_names_is_red(self):
        status, summary = self.shard("3-4", [(3, self.quiet)])
        self.assertEqual(status, 2)
        self.assertIn("Seeds named `3-4` (2), judged 1: **not the seeds named**.", summary)

    def test_honest_refusals_leave_a_shard_green(self):
        status, summary = self.shard("3-4", [(3, self.quiet), (4, self.planted_refusal)])
        self.assertEqual(status, 0)
        self.assertIn("Seeds named `3-4` (2), judged 2.", summary)
        self.assertIn("| Seeds | 2 | 2 | 0 | 0 | 1 |", summary)
        self.assertIn("copy-clone 1", summary)

    def test_a_red_turns_a_shard_red_and_names_its_command(self):
        status, summary = self.shard("3-4", [(3, self.quiet), (4, self.planted_red)])
        self.assertEqual(status, 1)
        self.assertIn("| Seeds | 2 | 1 | 1 | 0 | 0 |", summary)
        self.assertIn("--seeds 4-4", summary)
        self.assertIn("[claim] planted red", summary)

    def test_an_error_turns_a_shard_red(self):
        def broken(world):
            raise RuntimeError("planted harness error")

        status, summary = self.shard("3-4", [(3, broken), (4, self.quiet)])
        self.assertEqual(status, 2)
        self.assertIn("planted harness error", summary)


@logic_only(f"the runner's verdict over planted mutations and worlds; {ON_LINUX}")
class RegressionsJobTest(unittest.TestCase):
    """The proof workflow's mutations job runs `--regressions --mutation all`: red when a
    replacement does not apply exactly once, a mutation has no pinned world, a mutation is
    green on one of its pinned worlds or red there only for another property than the one
    that world names, or the rule is red on one; green when every mutation is red on each
    of its pinned worlds for its property and the rule green on each, which its summary
    says. Planted mutations and worlds stand in for section 6's."""

    PLANTED = "planted-mutation"

    def setUp(self):
        saved = os.environ.copy()

        def restore():
            os.environ.clear()
            os.environ.update(saved)

        self.addCleanup(restore)
        run.isolate()
        self.rule = mutations.load(None)
        # A replacement that applies and changes nothing the rule does: its first line again.
        first = mutations.RULE.read_text(encoding="utf-8").splitlines(keepends=True)[0]
        self.harmless = [(first, first + "# planted\n")]
        for patcher in (mock.patch.dict(mutations.MUTATIONS), mock.patch.dict(mutations._loaded)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def caught(self, world):
        """Red under the mutation, green on the rule as it is: a pinned world that holds."""
        if world.rule is not self.rule:
            world.red("planted: red under the mutation", "claim")

    @staticmethod
    def quiet(world):
        pass

    @staticmethod
    def always_red(world):
        world.red("planted: red on the rule too", "claim")

    def regress(self, replacements, witnesses):
        """Run the job's command over the planted mutation: the exit status and summary."""
        mutations.MUTATIONS[self.PLANTED] = replacements
        worlds = {"caught": self.caught, "quiet": self.quiet, "always-red": self.always_red}
        with tempfile.TemporaryDirectory() as tmp:
            summary = Path(tmp) / "summary.md"
            argv = ["run.py", "--regressions", "--mutation", "all", "--summary", str(summary)]
            with mock.patch.object(sys, "argv", argv):
                args = run.arguments()
            with contextlib.redirect_stdout(io.StringIO()):
                status = run.regressions(args, [self.PLANTED], witnesses=witnesses,
                                         resolve=lambda name: (name, worlds[name]))
            return status, summary.read_text()

    def test_a_mutation_red_on_every_pinned_world_leaves_the_job_green(self):
        status, summary = self.regress(self.harmless, {self.PLANTED: (("caught", "claim"),)})
        self.assertEqual(status, 0)
        self.assertIn("1 mutations: 1 red on every pinned world for its property, 0 not. 1 "
                      "distinct pinned worlds judged, the rule green on 1.", summary)
        self.assertIn(f"| `{self.PLANTED}` | caught (claim) | red on every pinned world |",
                      summary)

    def test_a_mutation_green_on_a_pinned_world_turns_the_job_red(self):
        status, summary = self.regress(self.harmless, {
            self.PLANTED: (("caught", "claim"), ("quiet", "claim"))})
        self.assertEqual(status, 1)
        self.assertIn(f"| `{self.PLANTED}` | caught (claim), quiet (claim) | green on quiet |",
                      summary)
        self.assertIn(f"--regressions --mutation {self.PLANTED}`", summary)

    def test_a_mutation_red_for_another_property_turns_the_job_red(self):
        status, summary = self.regress(self.harmless, {self.PLANTED: (("caught", "final"),)})
        self.assertEqual(status, 1)
        self.assertIn("red on caught for claim, not for final", summary)

    def test_the_rule_red_on_a_pinned_world_turns_the_job_red(self):
        status, summary = self.regress(self.harmless, {
            self.PLANTED: (("caught", "claim"), ("always-red", "claim"))})
        self.assertEqual(status, 1)
        self.assertIn("the rule is red on always-red: [claim] planted: red on the rule too",
                      summary)
        self.assertIn("the rule green on 1.", summary)

    def test_a_replacement_that_does_not_apply_exactly_once_turns_the_job_red(self):
        for old, found in (("planted text the rule does not hold\n", 0), ("\n\n", "times")):
            with self.subTest(found=found):
                mutations._loaded.pop(self.PLANTED, None)
                status, summary = self.regress([(old, "")],
                                               {self.PLANTED: (("caught", "claim"),)})
                self.assertEqual(status, 1)
                self.assertRegex(summary, rf"{self.PLANTED} does not apply: replacement 1 "
                                          rf"\(.*\) is found \d+ times, not once")
                if found == 0:
                    self.assertIn("is found 0 times", summary)

    def test_a_mutation_without_a_pinned_world_turns_the_job_red(self):
        for witnesses in ({}, {self.PLANTED: ()}):
            with self.subTest(witnesses=witnesses):
                status, summary = self.regress(self.harmless, witnesses)
                self.assertEqual(status, 1)
                self.assertIn(f"| `{self.PLANTED}` | none | {self.PLANTED} has no pinned world |",
                              summary)

    def test_a_world_that_errors_stops_the_job_as_an_error(self):
        def broken(world):
            raise RuntimeError("planted harness error")

        mutations.MUTATIONS[self.PLANTED] = self.harmless
        with tempfile.TemporaryDirectory() as tmp:
            summary = Path(tmp) / "summary.md"
            argv = ["run.py", "--regressions", "--mutation", "all", "--summary", str(summary)]
            with mock.patch.object(sys, "argv", argv):
                args = run.arguments()
            with contextlib.redirect_stdout(io.StringIO()):
                status = run.regressions(args, [self.PLANTED],
                                         witnesses={self.PLANTED: ((3, "claim"),)},
                                         resolve=lambda name: (name, broken))
            self.assertEqual(status, 2)
            self.assertIn("error on 3: RuntimeError: planted harness error", summary.read_text())


@logic_only("INTERFACE.md's table read against the harness's lists: text")
class SectionSixTest(unittest.TestCase):
    """INTERFACE.md section 6: the table is the list. A name there that the harness lacks,
    or one the harness holds that is not there, is red; each pinned world names a property
    the oracle knows."""

    PAGE = HARNESS.parent / "INTERFACE.md"

    def names(self):
        text = self.PAGE.read_text(encoding="utf-8")
        section = text[text.index("## 6."):text.index("## 7.")]
        return re.findall(r"^\| `([^`]+)` \|", section, re.M)

    def test_the_mutations_are_section_sixs_names(self):
        names = self.names()
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(sorted(mutations.MUTATIONS), sorted(names))
        self.assertEqual(sorted(mutations.WITNESSES), sorted(names))

    def test_each_pinned_world_names_a_property(self):
        """A pinned world is a fixed case, a seed, or a unit test of the plugin's own that
        exists, with the words of its property (run.py, `unit_problems`)."""
        for name, pinned in mutations.WITNESSES.items():
            with self.subTest(mutation=name):
                self.assertTrue(pinned)
                for world, prop in pinned:
                    self.assertIn(prop, PROPERTIES)
                    if isinstance(world, str) and world.startswith(mutations.UNIT):
                        self.assertIn(prop, mutations.UNIT_WORDS)
                        found = unittest.defaultTestLoader.loadTestsFromName(
                            world.removeprefix(mutations.UNIT))
                        self.assertEqual(found.countTestCases(), 1, world)
                        self.assertNotIn("_FailedTest", repr(found), world)
                    else:
                        self.assertTrue(world in CASES or isinstance(world, int))


@logic_only(f"trigger.py decides which jobs run; {ON_LINUX}")
class TriggerTest(unittest.TestCase):
    """The proof workflow reports on every change; its first job runs the shards and the
    mutations when the change touches a file a world loads or runs, the suite, the script
    that writes the receipts or the workflow (harness/trigger.py), and its last job is
    green only when that decision answered and every job it started passed. The decision
    is proven here on real diffs, also through the workflow's own step."""

    def scripts(self, files):
        """A scripts directory of these files, for the reach computation."""
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name, text in files.items():
            (tmp / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp / name).write_text(text, encoding="utf-8")
        return tmp

    def test_the_rule_and_what_it_imports_are_reached(self):
        reach = trigger.reached()
        self.assertIn(mutations.RULE, reach)
        self.assertIn(mutations.SCRIPTS / "bounded.py", reach)
        self.assertNotIn(mutations.SCRIPTS / "agent_app.py", reach)

    def test_a_package_the_rule_imports_is_reached_by_every_file_in_it(self):
        tmp = self.scripts({"rule.py": "from verdictlib import limit\n",
                            "verdictlib/__init__.py": "from .limits import limit\n",
                            "verdictlib/limits.py": "limit = 1\n"})
        reach = trigger.reached([tmp / "rule.py"], scripts=tmp, by_path={})
        self.assertEqual(reach, {tmp / "verdictlib/__init__.py", tmp / "verdictlib/limits.py"})

    def test_an_import_it_cannot_follow_stops_the_computation(self):
        for text in ("import verdict_helpers_nowhere\n",
                     "import importlib\nimportlib.import_module(name)\n",
                     "__import__(name)\n",
                     "import importlib.util\nimportlib.util.spec_from_file_location('m', p)\n"):
            with self.subTest(text=text):
                tmp = self.scripts({"rule.py": text})
                with self.assertRaises(trigger.Unresolved):
                    trigger.reached([tmp / "rule.py"], scripts=tmp, by_path={})

    @staticmethod
    def environment(**extra):
        """This process's environment without the job's own output file, which a test
        writing to it would change, and with what the step under test is given."""
        env = {k: v for k, v in os.environ.items() if k != "GITHUB_OUTPUT"}
        return {**env, **extra}

    def decide(self, repo, base, head):
        out = subprocess.run([sys.executable, str(HARNESS / "trigger.py"), base, head, str(repo)],
                             capture_output=True, text=True, check=True,
                             env=self.environment())
        return out.stdout.strip()

    @staticmethod
    def git(repo, *args):
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True,
                              text=True, check=True).stdout.strip()

    def test_the_decision_on_real_diffs(self):
        repo = Path(self.enterContext(tempfile.TemporaryDirectory()))
        cases = {
            "README.md": "run=false",
            "tdd-workflow/scripts/agent_app.py": "run=false",
            "tdd-workflow/scripts/tests/test_pr_review_flow.py": "run=false",
            # The unit witnesses of section 6 and the test modules they import.
            "tdd-workflow/scripts/tests/test_proof_witnesses.py": "run=true",
            "tdd-workflow/scripts/tests/test_verify_stopped_withdrawal.py": "run=true",
            "tdd-workflow/scripts/tests/test_verify_publish.py": "run=true",
            "tdd-workflow/scripts/verify_verdict.py": "run=true",
            "tdd-workflow/scripts/bounded.py": "run=true",
            "tdd-workflow/scripts/verify-state.py": "run=true",
            "tdd-workflow/scripts/tests/proof/INTERFACE.md": "run=true",
            "tdd-workflow/scripts/tests/proof/harness/oracle.py": "run=true",
            ".github/workflows/tdd-workflow-proof.yml": "run=true",
        }

        def git(*args):
            return self.git(repo, *args)

        git("init", "-q", "-b", "main")
        git("config", "user.name", "t")
        git("config", "user.email", "t@invalid")
        for path in cases:
            (repo / path).parent.mkdir(parents=True, exist_ok=True)
            (repo / path).write_text("one\n")
        git("add", "-A")
        git("commit", "-qm", "base")
        base = git("rev-parse", "HEAD")
        for path, expected in cases.items():
            with self.subTest(path=path):
                git("checkout", "-q", "-B", "change", base)
                (repo / path).write_text("two\n")
                git("commit", "-qam", "change " + path)
                self.assertEqual(self.decide(repo, base, git("rev-parse", "HEAD")), expected)
        # A push that starts a branch, or a base the clone lacks: nothing is left out.
        head = git("rev-parse", "HEAD")
        self.assertEqual(self.decide(repo, "0" * 40, head), "run=true")
        self.assertEqual(self.decide(repo, "1" * 40, head), "run=true")

    @classmethod
    def verdict(cls, run, **results):
        """The verdict job's command over these job results, the decision's answer `run`."""
        needs = {name: {"result": result, "outputs": {}} for name, result in results.items()}
        needs["changes"]["outputs"] = {} if run is None else {"run": run}
        proc = subprocess.run([sys.executable, str(HARNESS / "trigger.py"), "verdict"],
                              env=cls.environment(NEEDS=json.dumps(needs)),
                              capture_output=True, text=True)
        return proc.returncode

    def test_the_verdict_is_green_only_on_an_answer_and_every_job_it_started_passing(self):
        skipped = dict(plan="skipped", seeds="skipped", mutations="skipped")
        passed = dict(plan="success", seeds="success", mutations="success")
        self.assertEqual(self.verdict("false", changes="success", **skipped), 0)
        self.assertEqual(self.verdict("true", changes="success", **passed), 0)
        # The decision passed, but its answer is lost or not one of the two: the jobs were
        # skipped and prove nothing.
        for run in (None, "", "True", "true\n", "yes"):
            with self.subTest(run=run):
                self.assertEqual(self.verdict(run, changes="success", **skipped), 1)
        # The decision failed.
        self.assertEqual(self.verdict(None, changes="failure", **skipped), 1)
        self.assertEqual(self.verdict("true", changes="cancelled", **passed), 1)
        # It said run, and a job it starts did not pass, or did not run.
        for job in ("plan", "seeds", "mutations"):
            for result in ("failure", "cancelled", "skipped"):
                with self.subTest(job=job, result=result):
                    self.assertEqual(self.verdict("true", changes="success",
                                                  **{**passed, job: result}), 1)
        # It said do not run, and a job ran and failed all the same.
        self.assertEqual(self.verdict("false", changes="success",
                                      **{**skipped, "mutations": "failure"}), 1)

    WORKFLOW = ".github/workflows/tdd-workflow-proof.yml"

    def decide_step(self, text):
        """The decide step of the proof workflow as written: its `run:` line, the harness
        path the workflow's `env:` gives it, and the shell GitHub runs it in: `bash -eo
        pipefail` when the step or the workflow's defaults name `bash`, else `bash -e`."""
        step = text[text.index("        id: decide\n"):]
        step = step[:step.index("\n\n")]
        run_line = re.search(r"^        run: (.+)$", step, re.M).group(1)
        script = re.search(r"^  TRIGGER: (\S+)$", text, re.M).group(1)
        named = re.search(r"^ {8}shell: bash$", step, re.M) or re.search(
            r"^defaults:\n  run:\n    shell: bash$", text, re.M)
        shell = (["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c"] if named
                 else ["bash", "-e", "-c"])
        return run_line, script, shell

    def test_a_decision_that_fails_in_the_workflows_own_step_leaves_the_verdict_red(self):
        # A repository of this checkout's scripts and workflow, and a change that adds to
        # the rule an import the computation cannot follow: the step's own command, under
        # its own shell, in that repository, must fail and write no answer, and the verdict
        # over that is red.
        repo = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shutil.copytree(trigger.SCRIPTS, repo / "tdd-workflow/scripts",
                        ignore=shutil.ignore_patterns("__pycache__"))
        text = (trigger.ROOT / self.WORKFLOW).read_text(encoding="utf-8")
        (repo / self.WORKFLOW).parent.mkdir(parents=True)
        (repo / self.WORKFLOW).write_text(text, encoding="utf-8")
        self.git(repo, "init", "-q", "-b", "main")
        self.git(repo, "config", "user.name", "t")
        self.git(repo, "config", "user.email", "t@invalid")
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-qm", "base")
        base = self.git(repo, "rev-parse", "HEAD")
        rule = repo / "tdd-workflow/scripts/verify_verdict.py"
        rule.write_text("import verdict_helpers_nowhere\n" + rule.read_text(encoding="utf-8"),
                        encoding="utf-8")
        self.git(repo, "commit", "-qam", "an import the computation cannot follow")
        head = self.git(repo, "rev-parse", "HEAD")
        output = repo.parent / f"{repo.name}-output"
        self.addCleanup(output.unlink, missing_ok=True)
        output.write_text("")
        run_line, script, shell = self.decide_step(text)
        proc = subprocess.run([*shell, run_line], cwd=repo, capture_output=True, text=True,
                              env=self.environment(TRIGGER=script, BASE=base, HEAD=head,
                                                   GITHUB_OUTPUT=str(output)))
        self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("Unresolved", proc.stderr)
        self.assertEqual(output.read_text(), "")
        self.assertEqual(self.verdict(None, changes="failure", plan="skipped",
                                      seeds="skipped", mutations="skipped"), 1)


class SystemOnlyTest(unittest.TestCase):
    """The split of the unit run, checked where the tests run, whatever sets the variable
    (a workflow, a runner image, a reusable workflow): Linux runs every test, so its
    environment has no `TDD_WORKFLOW_SYSTEM_ONLY`, in CI and locally; the macOS job runs
    those a system can change alone, so its has `TDD_WORKFLOW_SYSTEM_ONLY=1`
    (tests/logic_only.py). A Mac outside GitHub Actions runs the whole suite."""

    def test_linux_runs_every_test_and_macos_those_a_system_can_change(self):
        # The variable's value alone in a failure, never the environment it stands in.
        if sys.platform.startswith("linux"):
            self.assertIsNone(os.environ.get("TDD_WORKFLOW_SYSTEM_ONLY"),
                              "Linux runs every test: nothing may set TDD_WORKFLOW_SYSTEM_ONLY")
        elif sys.platform == "darwin" and os.environ.get("GITHUB_ACTIONS") == "true":
            self.assertEqual(os.environ.get("TDD_WORKFLOW_SYSTEM_ONLY"), "1",
                             "macOS runs the tests a system can change: "
                             "TDD_WORKFLOW_SYSTEM_ONLY=1")


if __name__ == "__main__":
    unittest.main()
