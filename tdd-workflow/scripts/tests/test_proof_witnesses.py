"""Pinned worlds of INTERFACE section 6 that the harness cannot judge: the builder's deep
worlds (stopped-withdrawal-decision.md, `dp-two-routes` and `dp-shallow-first`), where the
oracle's search of every set of marks does not end. Each runs `publish F` then `withdraw F`
on the rule and holds the two depth properties on what they answer, and on nothing else,
so that a mutant red here is red for that property (run.py, `unit_problems`). The
builder's own tests of these worlds assert the bound's refusal first. And the cure's own
walk, which the oracle does not make: a refusal names the question its cure met."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from logic_only import logic_only  # noqa: E402
from test_verify_publish import _run_world, vv  # noqa: E402
from server import blobs, merge  # noqa: E402
from world import commit, edit  # noqa: E402
# The module, never its classes: a test class imported here would run here again.
import test_verify_stopped_withdrawal as stopped  # noqa: E402


@logic_only("the depth bound counts merges once git has answered; the mutations job judges "
            "these pinned worlds on Linux")
class DepthWitnessTest(unittest.TestCase):
    """What `publish F` named is taken by `withdraw F`, and each review it took alone leaves
    F uncovered or covered only on what it took: over the bound, where `covers(F)` refuses."""

    def depth(self):
        """The builder's world methods; their assertions are the two properties."""
        return stopped.DepthIsTheQuestionsTest("test_two_routes_over_the_bound")

    def test_two_routes(self):
        """`dp-two-routes`: F has MERGE_DEPTH + 4 merges under it, two routes to C."""
        depth = self.depth()

        def build(w):
            _c, f = depth._two_routes(w, vv.MERGE_DEPTH - 2)
            depth._published_then_withdrawn(w, f)

        _run_world(build)

    def test_shallow_first(self):
        """`dp-shallow-first`: a short dead route first (S, no integration review), a long
        live one second (D1, D), to F (the builder's `test_a_short_dead_route_first`)."""
        depth = self.depth()

        def build(w):
            at = stopped._dated(w)

            def change(parent, subject, *others):
                at()
                return w.change(parent, subject, {subject: f"dp-{subject}"}, *others)

            r0 = change(w.base, "R0")
            covering = w.review(r0)
            r = change(r0, "R", w.base)
            w.review(r, integration=covering)
            w.review(r)
            below = r
            for level in range(vv.MERGE_DEPTH - 1):
                below = change(below, f"T{level}", w.base)
                w.review(below, integration=covering)
            a = below
            c = change(change(a, "Q"), "C", w.base)
            w.review(c, start=a)
            s = change(c, "S", w.base)
            d1 = change(c, "D1", w.base)
            w.review(d1, integration=covering)
            d = change(d1, "D", w.base)
            w.review(d, integration=covering)
            f = change(s, "F", d)
            w.review(f, start=s)
            w.review(f, start=d)
            depth._published_then_withdrawn(w, f)

        _run_world(build)



@logic_only("an object taken out of the clone is held on macOS by the fixed case "
            "alternative-before; the mutations job judges this pinned world on Linux")
class CureQuestionWitnessTest(unittest.TestCase):
    """Section 1, An answer keeps its stop (the read of 0378cc0, F9), on the walk the
    oracle does not make: the cure's. A refusal whose cure meets what git does not answer
    names that question in `unanswered`. The world is the builder's
    (`test_verify_recovery.RefusalKeepsItsStop`); here it holds that property alone."""

    def test_the_cure_names_its_question(self):
        """H, the resolution of a conflict merge of B into W, has no review, and W's
        `item` blob is taken out of the clone: `covers` walks H whole and refuses it, and
        the cure it names needs git's merge of W and B, which git cannot make here."""
        answers = []

        def build(w):
            s = w.on_main({"item": "old"}, "S")
            work = w.change(s, "W", {"item": "ours"})
            b = w.on_main({"item": "theirs"}, "B")
            proposal, _ = merge(w.dev, work, b)
            h = commit(w.dev, "H", edit(w.dev, proposal, {"item": "resolved"}), work, b)
            w.send(h, branch="topic")
            w.remove_object(w.dev, blobs(w.dev, work)["item"])
            answers.append(w.publish(h, pull=False))

        _run_world(build)
        [answer] = answers
        self.assertEqual(answer["outcome"], "refused", answer)
        self.assertTrue(answer["unanswered"],
                        f"the refusal names no question the cure met: {answer['reason']}")


if __name__ == "__main__":
    unittest.main()
