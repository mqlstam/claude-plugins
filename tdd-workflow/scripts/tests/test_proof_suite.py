"""The property suite (proof/) inside the unit run.

Every fixed case is judged on verify_verdict.py as it is, with its renamed replay and, for
the cut-off class, every cut of it. Every mutation of INTERFACE.md section 6 applies to a
copy of the rule and turns each of its pinned worlds red while the rule keeps that world
green. The seed range runs in .github/workflows/tdd-workflow-proof.yml, in shards the
runner plans; what that job's verdict rests on is held here too."""

import contextlib
import io
import json
import os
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

    def test_every_mutation_is_red_on_its_pinned_worlds(self):
        rule = mutations.load(None)
        for name in mutations.MUTATIONS:
            with self.subTest(mutation=name):
                mutant = mutations.load(name)  # DoesNotApply names the replacement
                self.assertTrue(mutations.WITNESSES.get(name), f"{name} has no pinned world")
                for witness in mutations.WITNESSES[name]:
                    world, build = run.world_of(witness)
                    red = run.judge(world, build, mutant, rename=False)
                    self.assertTrue(self.ordinary(red), f"{name} is green on {witness}")
                    green = run.judge(world, build, rule, rename=False)
                    self.assertEqual(green.problems, [], f"the rule is red on {witness}")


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


if __name__ == "__main__":
    unittest.main()
