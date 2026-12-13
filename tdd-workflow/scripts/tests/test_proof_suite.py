"""The property suite (proof/) inside the unit run.

Every fixed case is judged on verify_verdict.py as it is, with its renamed replay and, for
the cut-off class, every cut of it, on both systems. The seed range and every mutation's
pinned worlds run in .github/workflows/tdd-workflow-proof.yml, the range in shards the
runner plans; what those jobs' verdicts rest on, and when that workflow runs at all, is
held here."""

import ast
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HARNESS = Path(__file__).resolve().parent / "proof" / "harness"
if str(HARNESS) not in sys.path:
    sys.path.insert(0, str(HARNESS))

import mutations  # noqa: E402
import run  # noqa: E402
from cases import CASES  # noqa: E402


class ProofSuiteTest(unittest.TestCase):
    def setUp(self):
        saved = os.environ.copy()

        def restore():
            os.environ.clear()
            os.environ.update(saved)

        self.addCleanup(restore)
        run.isolate()

    @staticmethod
    def ordinary(world):
        return [why for exceptional, why in world.problems if not exceptional]

    def test_fixed_cases_hold_on_the_rule(self):
        rule = mutations.load(None)
        for name, build in CASES.items():
            with self.subTest(case=name):
                world = run.judge(name, build, rule, rename=True)
                self.assertEqual(self.ordinary(world), [])


class SeedRangeJobTest(unittest.TestCase):
    """The proof workflow runs the range in shards: the plan covers it exactly, and a shard
    is red on an ordinary red or an error, or when the seeds it judged are not the seeds it
    names, and green on exceptional reds and honest refusals, which its summary counts."""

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

    def test_the_plan_job_prints_shards_that_cover_its_range(self):
        # The plan job's own command; GitHub turns its one line into the shard matrix.
        plan = subprocess.run([sys.executable, str(HARNESS / "run.py"), "--seeds", "0-672",
                               "--plan", "8"], capture_output=True, text=True, check=True)
        shards = json.loads(plan.stdout)
        self.assertEqual(len(shards), 8)
        self.assertEqual([s for shard in shards for s in self.seeds(shard)], list(range(673)))
        refused = subprocess.run([sys.executable, str(HARNESS / "run.py"), "--seeds", "0-3",
                                  "--plan", "6"], capture_output=True, text=True)
        self.assertEqual(refused.returncode, 2)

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
        world.red("planted ordinary red")

    @staticmethod
    def planted_exceptional(world):
        world.exceptional = True
        world.red("planted red after a direct push to main")

    @staticmethod
    def planted_refusal(world):
        world.refusals.add("copy-clone")

    def test_a_shard_that_judged_fewer_seeds_than_it_names_is_red(self):
        status, summary = self.shard("3-4", [(3, self.quiet)])
        self.assertEqual(status, 2)
        self.assertIn("Seeds named `3-4` (2), judged 1: **not the seeds named**.", summary)

    def test_exceptional_reds_and_honest_refusals_leave_a_shard_green(self):
        status, summary = self.shard("3-5", [(3, self.quiet), (4, self.planted_exceptional),
                                             (5, self.planted_refusal)])
        self.assertEqual(status, 0)
        self.assertIn("Seeds named `3-5` (3), judged 3.", summary)
        self.assertIn("| Seeds | 3 | 2 | 0 | 1 | 0 | 1 |", summary)
        self.assertIn("copy-clone 1", summary)

    def test_an_ordinary_red_turns_a_shard_red_and_names_its_command(self):
        status, summary = self.shard("3-4", [(3, self.quiet), (4, self.planted_red)])
        self.assertEqual(status, 1)
        self.assertIn("| Seeds | 2 | 1 | 1 | 0 | 0 | 0 |", summary)
        self.assertIn("--seeds 4-4", summary)
        self.assertIn("planted ordinary red", summary)

    def test_an_error_turns_a_shard_red(self):
        def broken(world):
            raise RuntimeError("planted harness error")

        status, summary = self.shard("3-4", [(3, broken), (4, self.quiet)])
        self.assertEqual(status, 2)
        self.assertIn("planted harness error", summary)


class RegressionsJobTest(unittest.TestCase):
    """The proof workflow's mutations job runs `--regressions --mutation all`: red when a
    replacement does not apply exactly once, a mutation has no pinned world, a mutation is
    green on one of its pinned worlds, or the rule is red on one; green when every mutation
    is red on each of its pinned worlds and the rule green on each, which its summary says.
    Planted mutations and worlds stand in for section 6's."""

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
            world.red("planted: red under the mutation")

    @staticmethod
    def quiet(world):
        pass

    @staticmethod
    def always_red(world):
        world.red("planted: red on the rule too")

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
        status, summary = self.regress(self.harmless, {self.PLANTED: ("caught",)})
        self.assertEqual(status, 0)
        self.assertIn("1 mutations: 1 red on every pinned world, 0 not. 1 distinct pinned "
                      "worlds judged, the rule green on 1.", summary)
        self.assertIn(f"| `{self.PLANTED}` | caught | red on every pinned world |", summary)

    def test_a_mutation_green_on_a_pinned_world_turns_the_job_red(self):
        status, summary = self.regress(self.harmless, {self.PLANTED: ("caught", "quiet")})
        self.assertEqual(status, 1)
        self.assertIn(f"| `{self.PLANTED}` | caught, quiet | green on quiet |", summary)
        self.assertIn(f"--regressions --mutation {self.PLANTED}`", summary)

    def test_the_rule_red_on_a_pinned_world_turns_the_job_red(self):
        status, summary = self.regress(self.harmless, {self.PLANTED: ("caught", "always-red")})
        self.assertEqual(status, 1)
        self.assertIn("the rule is red on always-red: planted: red on the rule too", summary)
        self.assertIn("the rule green on 1.", summary)

    def test_a_replacement_that_does_not_apply_exactly_once_turns_the_job_red(self):
        for old, found in (("planted text the rule does not hold\n", 0), ("\n\n", "times")):
            with self.subTest(found=found):
                mutations._loaded.pop(self.PLANTED, None)
                status, summary = self.regress([(old, "")], {self.PLANTED: ("caught",)})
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
                status = run.regressions(args, [self.PLANTED], witnesses={self.PLANTED: (3,)},
                                         resolve=lambda name: (name, broken))
            self.assertEqual(status, 2)
            self.assertIn("error on 3: RuntimeError: planted harness error", summary.read_text())


class RangeTriggerTest(unittest.TestCase):
    """The proof workflow runs when its path filter names a changed file: for pull requests
    and for pushes, the filter names every file under tdd-workflow/scripts/ outside tests/
    that a world loads or runs. That set is computed, not listed: from the harness's own
    modules and the rule `mutations.load` copies, every local module each imports and every
    script each names outside its docstrings (a script run as a subprocess is named), then
    the same for each Python file reached, by AST."""

    WORKFLOW = mutations.SCRIPTS.parents[1] / ".github" / "workflows" / "tdd-workflow-proof.yml"

    @staticmethod
    def reached():
        scripts = mutations.SCRIPTS
        files = {path.name: path for path in scripts.iterdir() if path.is_file()}
        modules = {path.stem: path for path in files.values() if path.suffix == ".py"}
        named = re.compile(r"(?<![\w.-])(" + "|".join(map(re.escape, sorted(files))) + r")(?![\w.-])")
        todo, seen, found = [*sorted(HARNESS.glob("*.py")), mutations.RULE], set(), set()
        while todo:
            path = todo.pop()
            if path in seen:
                continue
            seen.add(path)
            tree = ast.parse(path.read_text(encoding="utf-8"))
            docstrings = {id(node.body[0].value) for node in ast.walk(tree)
                          if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                                               ast.AsyncFunctionDef))
                          and node.body and isinstance(node.body[0], ast.Expr)
                          and isinstance(node.body[0].value, ast.Constant)}
            for node in ast.walk(tree):
                hits = []
                if isinstance(node, ast.Import):
                    hits = [alias.name.partition(".")[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
                    hits = [node.module.partition(".")[0]]
                # A module beside the importing file is found first (sys.path[0]).
                hits = [modules[name] for name in hits if name in modules and (
                    path.parent == scripts or not (path.parent / f"{name}.py").exists())]
                if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                        and id(node) not in docstrings):
                    hits += [files[name] for name in named.findall(node.value)]
                for hit in hits:
                    found.add(hit)
                    if hit.suffix == ".py":
                        todo.append(hit)
        return found

    def filters(self):
        """The `paths:` lists of the workflow's `on:` events, read line by line."""
        events, event, listing, inside = {}, None, False, False
        for line in self.WORKFLOW.read_text(encoding="utf-8").splitlines():
            if re.fullmatch(r"\S.*", line):
                event, listing = None, False
                inside = line.rstrip() == "on:"
            elif inside and re.fullmatch(r"  (\w+):.*", line):
                event, listing = line.strip().split(":")[0], False
            elif event and line.strip() == "paths:":
                listing = True
                events[event] = []
            elif event and listing and line.strip().startswith("- "):
                events[event].append(line.strip()[2:].strip())
            elif listing and line.strip():
                listing = False
        return events

    @staticmethod
    def matches(pattern, path):
        """GitHub's filter glob: `**` crosses directories, `*` does not."""
        regex = "".join(".*" if part == "**" else "[^/]*" if part == "*" else re.escape(part)
                        for part in re.split(r"(\*\*|\*)", pattern))
        return re.fullmatch(regex, path) is not None

    def test_the_proof_workflow_runs_on_every_file_a_world_loads_or_runs(self):
        reached = self.reached()
        self.assertIn(mutations.RULE, reached)
        root = mutations.SCRIPTS.parents[1]
        needed = sorted(path.relative_to(root).as_posix() for path in reached)
        filters = self.filters()
        self.assertEqual(sorted(filters), ["pull_request", "push"])
        for event, patterns in filters.items():
            with self.subTest(event=event):
                missed = [path for path in needed
                          if not any(self.matches(pattern, path) for pattern in patterns)]
                self.assertEqual(missed, [], f"{event} paths miss what a world loads or runs")


if __name__ == "__main__":
    unittest.main()
