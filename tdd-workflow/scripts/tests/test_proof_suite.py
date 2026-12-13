"""The property suite (proof/) inside the unit run.

Every fixed case is judged on verify_verdict.py as it is, with its renamed replay and, for
the cut-off class, every cut of it. Every mutation of INTERFACE.md section 6 applies to a
copy of the rule and turns each of its pinned worlds red while the rule keeps that world
green. The seed range runs by hand: `harness/run.py --seeds 0-490` (see SUITE-NOTES)."""

import os
import sys
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
