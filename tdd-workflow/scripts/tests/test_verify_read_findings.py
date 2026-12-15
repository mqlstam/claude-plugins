"""The full read of step 1 (READ-RULE findings F1 to F7 and its doubts), each held by a
named test on the real rule: real git in a scratch world under /tmp and the property
suite's server model, never GitHub."""
from __future__ import annotations

import http.server
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from test_verify_publish import (  # noqa: E402
    ADMIN_THROUGH_A_PR, QUEUE, _FakeHTTPResponse, _govern, _merge_back, _run_world, vs, vv,
)
import bounded  # noqa: E402  (the scripts directory, put on the path by the line above)
from server import NotFound as HarnessNotFound, Unread as HarnessUnread  # noqa: E402
from world import World, commit as hcommit, edit as hedit  # noqa: E402
from server import git as hgit, merge as hmerge, tree as htree  # noqa: E402


def _marks(w: World) -> set[str]:
    return {p.name[: -len(".withdrawn.json")] for p in (w.dev / ".git" / "verify-reviews").glob("*.withdrawn.json")}


class RereadTest(unittest.TestCase):
    def test_reread_settles_a_second_needs_fix(self):
        """F1: a re-read of a NEEDS_FIX joins the chain where that review joined, at any
        place in the course; it is one only by its trees, settles the one review it
        continues, and both stay in the evidence (§4 the read chain, INTERFACE "Ended")."""

        def covered(w, head):
            return vs.covers(str(w.dev), head, w.base, machine="desktop")

        def course_full_delta_reread(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            full = w.review(a, "NEEDS_FIX")
            b = w.change(a, "B", {"f": "v2"})
            delta = w.review(b, "NEEDS_FIX", after=full)
            reread = w.review(b, "READY", after=delta, reread=True)
            cov = covered(w, b)
            self.assertTrue(cov["covered"], cov["reason"])
            # (c) nothing leaves the evidence: the rejected review and its re-read, in order.
            self.assertEqual(cov["receipts"], [full, delta, reread])
            w.publish(b)
            self.assertEqual(w.server.verdict(b), "success")
            # (c) a withdrawal marks both.
            answer = w.withdraw(b)
            self.assertEqual(answer["outcome"], "withdrawn")
            self.assertEqual(set(answer["marked"]), {full, delta, reread})
            self.assertEqual(_marks(w), {full, delta, reread})

        def course_reread_needs_fix_then_reread_ready(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            full = w.review(a, "NEEDS_FIX")
            b = w.change(a, "B", {"f": "v2"})
            delta = w.review(b, "NEEDS_FIX", after=full)
            first = w.review(b, "NEEDS_FIX", after=delta, reread=True)
            second = w.review(b, "READY", after=first, reread=True)
            cov = covered(w, b)
            self.assertTrue(cov["covered"], cov["reason"])
            self.assertEqual(cov["receipts"], [full, delta, first, second])

        def course_reread_of_the_first_link(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            full = w.review(a, "NEEDS_FIX")
            reread = w.review(a, "READY", after=full, reread=True)
            cov = covered(w, a)
            self.assertTrue(cov["covered"], cov["reason"])
            self.assertEqual(cov["receipts"], [full, reread])

        def ready_with_those_trees_that_does_not_continue_it(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            full = w.review(a, "NEEDS_FIX")
            b = w.change(a, "B", {"f": "v2"})
            w.review(b, "NEEDS_FIX", after=full)
            other = w.change(w.base, "O", {"o": "o1"})
            unrelated = w.review(other)
            # The same first and last tree as the delta's, but it continues no review, or
            # another one: it settles nothing.
            w.review(b, "READY", start=a)
            w.review(b, "READY", start=a, after=unrelated)
            cov = covered(w, b)
            self.assertFalse(cov["covered"], cov["receipts"])

        def limit_a_another_diff_is_no_reread(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            full = w.review(a, "NEEDS_FIX")
            b = w.change(a, "B", {"f": "v2"})
            delta = w.review(b, "NEEDS_FIX", after=full)
            # Continues the delta and starts where it started, but ends on another tree.
            c = w.change(a, "C", {"f": "v3"})
            w.review(c, "READY", after=delta, start=a)
            self.assertFalse(covered(w, c)["covered"])
            self.assertFalse(covered(w, b)["covered"])

        def limit_b_an_earlier_needs_fix_stays_open(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            w.review(a, "NEEDS_FIX")
            b = w.change(a, "B", {"f": "v2"})
            # A delta from the commit, not continuing the full review, then its re-read.
            loose = w.review(b, "NEEDS_FIX", start=a)
            w.review(b, "READY", after=loose, reread=True)
            cov = covered(w, b)
            self.assertFalse(cov["covered"], cov["receipts"])

        for flow in (
            course_full_delta_reread,
            course_reread_needs_fix_then_reread_ready,
            course_reread_of_the_first_link,
            ready_with_those_trees_that_does_not_continue_it,
            limit_a_another_diff_is_no_reread,
            limit_b_an_earlier_needs_fix_stays_open,
        ):
            with self.subTest(flow=flow.__name__):
                w = _run_world(flow, rule=vs)
                self.assertEqual([str(red) for red in w.problems], [])

    def test_a_reread_has_no_place_without_its_link(self):
        """D1 of the delta read: A rests on a full NEEDS_FIX and its re-read; a fix B rests on
        a delta continuing that same full review. Once the full review is marked, whether by
        the withdrawal of B or by a `withdraw` cut off after writing that one mark, A is
        covered by nothing (§4 the read chain, INTERFACE "Ended"): `withdraw` fails it and
        `publish` of A in that clone answers `withdrawn`."""
        dev = "desktop"

        def course(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            full = w.review(a, "NEEDS_FIX")
            reread = w.review(a, "READY", after=full, reread=True)
            w.publish(a)
            b = w.change(a, "B", {"f": "v2"})
            delta = w.review(b, "READY", after=full)
            w.publish(b)
            self.assertEqual((w.server.verdict(a), w.server.verdict(b)), ("success", "success"))
            return a, b, full, reread, delta

        def mark_only(w: World, rid: str):
            # What a `withdraw` cut off after its first mark write leaves in the clone.
            path = w.dev / ".git" / "verify-reviews" / f"{rid}.withdrawn.json"
            path.write_text(json.dumps({"id": rid, "reason": "cut off", "at": "2100-01-01T00:00:00Z"}))

        def uncovered(w: World, a: str):
            cov = vs.covers(str(w.dev), a, w.base, machine=dev)
            self.assertFalse(cov["covered"], cov["receipts"])

        def withdrawal_of_the_fix(w: World):
            a, b, full, reread, delta = course(w)
            answer = w.withdraw(b)
            self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
            # [full, delta] by the pointer, and [full + its re-read, delta] by the trees: the
            # re-read goes with the review it settled (withdraw-takes-decision.md, section 1).
            self.assertEqual(set(answer["marked"]), {full, reread, delta})
            self.assertEqual(answer["failed"], [b, a])
            self.assertEqual(answer["kept"], [])
            uncovered(w, a)
            again = vs.publish(str(w.dev), a, w.server, machine=dev)
            self.assertEqual(again["outcome"], "withdrawn", again["reason"])
            self.assertEqual(w.server.verdict(a), "failure")

        def only_the_links_mark_then_withdraw_again(w: World):
            a, b, full, _reread, _delta = course(w)
            mark_only(w, full)
            uncovered(w, a)
            answer = w.withdraw(b)
            self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
            self.assertEqual(answer["failed"], [b, a])
            self.assertEqual(answer["kept"], [])
            self.assertEqual(w.server.verdict(a), "failure")

        def only_the_links_mark_then_publish(w: World):
            a, _b, full, _reread, _delta = course(w)
            mark_only(w, full)
            answer = vs.publish(str(w.dev), a, w.server, machine=dev)
            self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
            self.assertEqual(w.server.verdict(a), "failure")

        for flow in (
            withdrawal_of_the_fix,
            only_the_links_mark_then_withdraw_again,
            only_the_links_mark_then_publish,
        ):
            with self.subTest(flow=flow.__name__):
                w = _run_world(flow, rule=vs)
                self.assertEqual([str(red) for red in w.problems], [])


def _markers(w: World) -> dict[str, dict]:
    return {p.name[: -len(".withdrawn.json")]: json.loads(p.read_text())
            for p in (w.dev / ".git" / "verify-reviews").glob("*.withdrawn.json")}


class RunAgainTest(unittest.TestCase):
    def test_withdraw_run_again_marks_what_one_call_marks(self):
        """A marker names the commit whose withdrawal wrote it, and `withdraw` of a commit
        computes what to mark as if no review were marked: run again after its process ended
        between two mark writes, or run twice, it marks exactly what one uncut call marks; a
        marker is never written again (landing-v2.md section 8, "Run again after a cut, and
        in any order"; INTERFACE section 2, the marker)."""
        dev = "desktop"

        def course(w: World, two_fulls: bool):
            a = w.change(w.base, "A", {"f": "v1"})
            full = w.review(a)
            if two_fulls:
                w.review(a)
            b = w.change(a, "B", {"f": "v2"})
            w.review(b, after=full)
            w.publish(b)
            return b

        def uncut(two_fulls: bool):
            seen = {}

            def flow(w: World):
                b = course(w, two_fulls)
                answer = w.withdraw(b)
                self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
                seen.update(order=answer["marked"], marks=set(_markers(w)))

            _run_world(flow)
            return seen

        def cut_after_the_first_mark(two_fulls: bool):
            one = uncut(two_fulls)
            self.assertGreater(len(one["order"]), 1, one)

            def flow(w: World):
                b = course(w, two_fulls)
                first = one["order"][0]
                # What the call ended between two of its writes leaves: its first marker.
                (w.dev / ".git" / "verify-reviews" / f"{first}.withdrawn.json").write_text(json.dumps(
                    {"id": first, "reason": "review retracted", "at": "2100-01-01T00:00:00Z", "commit": b}))
                answer = w.withdraw(b)
                self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
                markers = _markers(w)
                self.assertEqual(set(markers), one["marks"])
                self.assertEqual({m["commit"] for m in markers.values()}, {b})

            return flow

        def one_full_review(w: World):
            cut_after_the_first_mark(False)(w)

        def two_full_reviews(w: World):
            cut_after_the_first_mark(True)(w)

        def run_twice(w: World):
            b = course(w, False)
            w.withdraw(b)
            first = _markers(w)
            self.assertEqual({m["commit"] for m in first.values()}, {b})
            answer = w.withdraw(b)
            self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
            self.assertEqual(_markers(w), first)

        def another_commits_mark(w: World):
            # A is read by f1; B by f1 and a delta d continuing it, and by a full review f2 of
            # its own. The withdrawal of A marks f1; the withdrawal of B counts no mark, so it
            # lists all three, writes d's and f2's markers, and leaves f1's naming A.
            a = w.change(w.base, "A", {"f": "v1"})
            f1 = w.review(a)
            b = w.change(a, "B", {"f": "v2"})
            d = w.review(b, after=f1)
            f2 = w.review(b)
            w.publish(a)
            w.publish(b)
            self.assertEqual(w.withdraw(a)["marked"], [f1])
            answer = w.withdraw(b)
            self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
            self.assertEqual(set(answer["marked"]), {f1, d, f2})
            markers = _markers(w)
            self.assertEqual({rid: m["commit"] for rid, m in markers.items()}, {f1: a, d: b, f2: b})
            self.assertFalse(vs.covers(str(w.dev), b, w.base, machine=dev)["covered"])

        for flow in (one_full_review, two_full_reviews, run_twice, another_commits_mark):
            with self.subTest(flow=flow.__name__):
                w = _run_world(flow, rule=vs)
                self.assertEqual([str(red) for red in w.problems], [])

    def test_withdrawals_in_any_order_mark_the_same(self):
        """What a commit's withdrawal marks does not depend on which withdrawals came before
        it: A by a full review f1, B by a delta d continuing f1 and by a full review f2 of
        its own; `withdraw B` marks f1, d and f2 whether or not `withdraw A` ran first, so a
        later full review of A's tree never joins d to cover B's tree again (the read of
        f98686f, R4, the reader's history s4; landing-v2.md section 8, "Run again after a
        cut, and in any order")."""

        def order(first_a: bool):
            def flow(w: World):
                a = w.change(w.base, "A", {"f": "v1"})
                f1 = w.review(a)
                b = w.change(a, "B", {"f": "v2"})
                d = w.review(b, after=f1)
                f2 = w.review(b)
                w.publish(a)
                w.publish(b)
                if first_a:
                    self.assertEqual(w.withdraw(a)["outcome"], "withdrawn")
                answer = w.withdraw(b)
                self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
                self.assertEqual(set(answer["marked"]), {f1, d, f2})
                markers = _markers(w)
                self.assertEqual({rid: m["commit"] for rid, m in markers.items()},
                                 {f1: a if first_a else b, d: b, f2: b})
                w.review(a)  # a new full review of A's tree, READY
                again = hcommit(w.dev, "B again", htree(w.dev, b), a)
                w.send(again, branch="again")
                answer = vs.publish(str(w.dev), again, w.server, machine="desktop")
                self.assertEqual(answer["outcome"], "withdrawn", answer)

            return flow

        for first_a in (False, True):
            with self.subTest(withdraw_a_first=first_a):
                w = _run_world(order(first_a), rule=vs)
                self.assertEqual([str(red) for red in w.problems], [])


class WithdrawAtNamedBasesTest(unittest.TestCase):
    def test_withdraw_judges_at_the_bases_its_successes_name(self):
        """`withdraw` judges the commit at the base GitHub names now and at each base a
        `success` on it names, and marks the union. A on L, H on A, a full review r of H at
        L; H and H2 (H's tree committed again on L) published on r; main takes A by a merge
        back, so H's merge base moves to A, where nothing covers it: `withdraw H` still
        marks r, found at the base H's success names, and fails H2, which r alone kept
        green (the read of 6292351, F1; landing-v2.md section 8, "What it marks"). With one
        success naming the base GitHub names now, it marks what it marked before."""

        def moved_base(w: World):
            a = w.change(w.base, "A", {"hotfix": "a1"})
            h = w.change(a, "H", {"feature": "h1"})
            r = w.review(h)
            w.publish(h)
            h2 = hcommit(w.dev, "H2", htree(w.dev, h), w.base)
            w.publish(h2)
            self.assertEqual(w.server.verdict(h2), "success")
            w.advance(w.clean(w.track(), a, "merge back"), "merge-on-main")
            self.assertEqual(hgit(w.remote, "merge-base", w.server.tip, h), a)
            answer = w.withdraw(h)
            self.assertEqual((answer["outcome"], answer["marked"]), ("withdrawn", [r]), answer["reason"])
            self.assertEqual(answer["failed"], [h, h2])
            self.assertEqual(w.server.verdict(h2), "failure")

        def usual_path(w: World):
            a = w.change(w.base, "A", {"hotfix": "a1"})
            h = w.change(a, "H", {"feature": "h1"})
            r = w.review(h)
            w.publish(h)
            answer = w.withdraw(h)
            self.assertEqual((answer["outcome"], answer["marked"], answer["failed"]), ("withdrawn", [r], [h]))
            self.assertEqual({rid: m["commit"] for rid, m in _markers(w).items()}, {r: h})

        for flow in (moved_base, usual_path):
            with self.subTest(flow=flow.__name__):
                w = _run_world(flow, rule=vs)
                self.assertEqual([str(red) for red in w.problems], [])

    def test_the_answer_names_each_base_and_who_named_it(self):
        """Any poster's `success` naming an older ancestor widens a withdrawal, and the clone
        cannot tell such a base from one a gate once took (landing-v2.md section 14), so the
        answer names each base it judged at and who named it. H on the hotfix commit A,
        published at L; a merge back moves its merge base to A, and a colleague's `success`
        names A: the answer names A as the base GitHub names now and as the colleague's, and
        L as the publisher's (the read of 2ad6d9e, F8)."""

        def flow(w: World):
            a = w.change(w.base, "A", {"hotfix": "a1"})
            h = w.change(a, "H", {"feature": "h1"})
            w.review(h)
            w.publish(h)
            publisher = w.server.newest(h)["creator"]
            w.advance(w.clean(w.track(), a, "merge back"), "merge-on-main")
            with w.server.as_actor("colleague"):
                w.server.put(h, "success", "looks good to me", vv.target_url(w.server.name, a, h))
            answer = w.withdraw(h)
            self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
            self.assertIn(f"judged at {a[:12]} (the base GitHub names now; a success from colleague), "
                          f"{w.base[:12]} (a success from {publisher})", answer["reason"])

        w = _run_world(flow, rule=vs)
        self.assertEqual([str(red) for red in w.problems], [])

    def test_bases_of_different_kinds_keep_the_review_pointer(self):
        """Nothing marked, the answer of a commit uncovered at a base carries its review
        pointer, also where another base it is judged at gives "no changes": H, with L2's
        tree on L2, has no changes there; a colleague's `success` names L, under L2, where H
        is uncovered (the read of 2ad6d9e, its third doubt)."""

        def flow(w: World):
            l2 = w.on_main({"later": "d1"})
            h = hcommit(w.dev, "H", htree(w.dev, l2), l2)
            w.send(h)
            with w.server.as_actor("colleague"):
                w.server.put(h, "success", "colleague's verdict", vv.target_url(w.server.name, w.base, h))
            answer = w.withdraw(h)
            self.assertEqual((answer["outcome"], answer["marked"]), ("withdrawn", []), answer["reason"])
            self.assertIn("no changes from base", answer["reason"])
            self.assertIn("review pointer: colleague's verdict", answer["reason"])

        w = _run_world(flow, rule=vs)
        self.assertEqual([str(red) for red in w.problems], [])


def _one_traversal(test: unittest.TestCase, w: World, machine: str = "desktop") -> None:
    """`covers` and what a withdrawal takes are one traversal (landing-v2.md section 8, "What
    it marks"): for every commit of the clone at every commit under it, with the receipts as
    they are and as if none were marked, `covers` is covered exactly when a way exists, and
    the receipts it names are among the ways'. `publish` stops at the first way."""
    common_dir = vv.GitPort.common_git_dir(str(w.dev))
    commits = hgit(w.dev, "rev-list", "--all").split()
    loaded = vv._load_receipts(common_dir, machine=machine)
    with vv._Sandbox(common_dir) as sandbox:
        for receipts in (loaded, vv._as_if_unmarked(loaded)):
            for head in commits:
                for base in commits:
                    if sandbox.is_ancestor(base, head) != (True, True):
                        continue
                    first = vv._evaluate_covers(sandbox, receipts, head, base)
                    every = vv._covers_at(sandbox, receipts, head, base, vv.MERGE_DEPTH, {}, set(), {}, every=True)
                    where = f"{head[:12]} at {base[:12]}: {first.reason} / {every.reason}"
                    test.assertEqual(first.covered, every.covered, where)
                    test.assertLessEqual(set(first.receipts), set(every.receipts), where)


class EveryWayTest(unittest.TestCase):
    """At each base it judges, `withdraw` takes every review of every way the commit is
    covered there, each review read as unmarked, and nothing else (landing-v2.md section 8,
    "What it marks"; INTERFACE section 1 (b); withdraw-takes-decision.md). A read chain joins
    its links by their trees; a pointer only selects what answers a NEEDS_FIX."""

    def test_a_twin_delta_is_marked(self):
        """Two deltas of A..H both continuing the full review r0 of A: each is a chain from
        L's tree to H's with r0. `withdraw H` marks all three, whether H was published before
        the second delta or after it (the read of dd87f70, F2, `rd4-two-deltas`)."""

        def flow(publish_before_second: bool):
            def run(w: World):
                a = w.change(w.base, "A", {"work": "a1"})
                r0 = w.review(a)
                h = w.change(a, "H", {"more": "h1"})
                first = w.review(h, after=r0)
                if publish_before_second:
                    w.publish(h)
                second = w.review(h, after=r0)
                if not publish_before_second:
                    w.publish(h)
                answer = w.withdraw(h)
                self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
                self.assertEqual(set(answer["marked"]), {r0, first, second})
                self.assertEqual({rid: m["commit"] for rid, m in _markers(w).items()},
                                 {r0: h, first: h, second: h})
                _one_traversal(self, w)

            return run

        for before in (False, True):
            with self.subTest(publish_before_second=before):
                w = _run_world(flow(before), rule=vs)
                self.assertEqual([str(red) for red in w.problems], [])

    def test_a_twin_delta_never_covers_the_tree_again(self):
        """The same twins on A, published: after `withdraw H`, A is reviewed in full again
        and H's tree is committed again on A. No delta of A..H is left to join that review
        by its trees, so H2 is not published (the read of dd87f70, F2,
        `rd4-two-deltas-stacked`: at dd87f70 it published on the new review and the twin)."""

        def flow(w: World):
            a = w.change(w.base, "A", {"work": "a1"})
            r0 = w.review(a)
            w.publish(a)
            h = w.change(a, "H", {"more": "h1"})
            w.review(h, after=r0)
            w.review(h, after=r0)
            w.publish(h)
            answer = w.withdraw(h)
            self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
            w.review(a)
            h2 = hcommit(w.dev, "H2", htree(w.dev, h), a)
            answer = w.publish(h2)
            self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
            self.assertNotEqual(w.server.verdict(h2), "success")
            _one_traversal(self, w)

        w = _run_world(flow, rule=vs)
        self.assertEqual([str(red) for red in w.problems], [])

    def test_a_chain_from_a_commit_above_the_base_is_marked(self):
        """A chain may start at the tree of a covered commit above the base (rule 1b): beside
        r0 and the delta continuing it, a delta from A's tree that continues no review is a
        way with A's own way, and is marked."""

        def flow(w: World):
            a = w.change(w.base, "A", {"work": "a1"})
            r0 = w.review(a)
            h = w.change(a, "H", {"more": "h1"})
            continuing = w.review(h, after=r0)
            from_a = w.review(h, start=a)
            w.publish(h)
            answer = w.withdraw(h)
            self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
            self.assertEqual(set(answer["marked"]), {r0, continuing, from_a})
            _one_traversal(self, w)

        w = _run_world(flow, rule=vs)
        self.assertEqual([str(red) for red in w.problems], [])

    def test_links_join_by_their_trees(self):
        """A by two full reviews r0 and r1, H by a delta continuing r0. The delta starts on
        A's tree, where r1 ended READY, so [r1, delta] is a read chain as much as [r0, delta]:
        the pointer selects nothing after a READY link. `withdraw H` takes all three, and A
        is covered by neither afterwards (withdraw-takes-decision.md, section 1)."""

        def flow(w: World):
            a = w.change(w.base, "A", {"work": "a1"})
            r0 = w.review(a)
            r1 = w.review(a)
            h = w.change(a, "H", {"more": "h1"})
            d = w.review(h, after=r0)
            w.publish(h)
            answer = w.withdraw(h)
            self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
            self.assertEqual(set(answer["marked"]), {r0, r1, d})
            cov = vs.covers(str(w.dev), a, w.base, machine="desktop")
            self.assertFalse(cov["covered"], cov["receipts"])
            _one_traversal(self, w)

        w = _run_world(flow, rule=vs)
        self.assertEqual([str(red) for red in w.problems], [])

    def test_a_chain_from_below_the_base_is_not_marked(self):
        """A commit that a merge of the default branch into the work left below the base is
        not above it: W on L by a full review, main moves to L2 and is merged into the work
        (M), and H on M has only a delta from W's tree. H's base is L2, where W's merge base
        has L's tree, so that delta starts nowhere rule 1b lets a chain start at L2: H is
        uncovered and nothing is marked (the read of bfca75d, S1)."""

        def flow(w: World):
            work = w.change(w.base, "W", {"work": "w1"})
            w.review(work)
            l2 = w.on_main({"later": "l2"})
            m = w.clean(work, l2, "merge main into the work")
            h = w.change(m, "H", {"more": "h1"})
            w.review(h, start=work)
            w.send(h)
            self.assertEqual(hgit(w.remote, "merge-base", w.server.tip, h), l2)
            answer = w.withdraw(h)
            self.assertEqual((answer["outcome"], answer["marked"]), ("withdrawn", []), answer["reason"])
            _one_traversal(self, w)

        w = _run_world(flow, rule=vs)
        self.assertEqual([str(red) for red in w.problems], [])

    def test_a_squash_of_a_chain_joined_by_trees_is_refused_again(self):
        """A on L by a full review r0; H on A by a delta from A's tree (d1, which continues no
        review); S, H's tree committed on L (the branch squashed), is covered by the chain
        [r0, d1] joined by its trees. `withdraw S` takes both, and S2, H's tree on L again,
        is not published on them (the read of 01973fa, S1, `rd5-squash-again`)."""

        def flow(w: World):
            a = w.change(w.base, "A", {"work": "sq-a"})
            r0 = w.review(a)
            h = w.change(a, "H", {"more": "sq-h"})
            d1 = w.review(h, start=a)
            s = hcommit(w.dev, "S", htree(w.dev, h), w.base)
            w.publish(s)
            answer = w.withdraw(s)
            self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
            self.assertEqual(set(answer["marked"]), {r0, d1})
            s2 = hcommit(w.dev, "S2", htree(w.dev, h), w.base)
            self.assertEqual(w.publish(s2)["outcome"], "withdrawn")
            self.assertNotEqual(w.server.verdict(s2), "success")
            _one_traversal(self, w)

        _run_world(flow, rule=vs)

    def test_a_reviewed_exact_revert_is_taken_with_its_chain(self):
        """A by r0; Q on A by x after r0; A2, A's tree again on Q, by y after x; H on A2 by z
        after y. [r0, z] and [r0, x, y, z] are both read chains to H's tree (a chain may pass
        a tree more than once), so `withdraw H` takes all four (withdraw-takes-decision.md,
        `dz-loop-in-course`)."""

        def flow(w: World):
            a = w.change(w.base, "A", {"work": "lp-a"})
            r0 = w.review(a)
            q = w.change(a, "Q", {"tmp": "lp-q"})
            x = w.review(q, after=r0)
            a2 = hcommit(w.dev, "A2", htree(w.dev, a), q)
            y = w.review(a2, after=x)
            h = w.change(a2, "H", {"more": "lp-h"})
            z = w.review(h, after=y)
            w.publish(h)
            answer = w.withdraw(h)
            self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
            self.assertEqual(set(answer["marked"]), {r0, x, y, z})
            _one_traversal(self, w)

        w = _run_world(flow, rule=vs)
        self.assertEqual([str(red) for red in w.problems], [])


class UnderItTest(unittest.TestCase):
    """A way goes down through the commits under the named one: a chain from a covered
    commit above the base (rule 1b), a merge's first parent (rules 2 and 3), each with every
    way that commit is covered. So a withdrawal takes what any of them used, and a review no
    way of the named commit uses stays (landing-v2.md section 8, "What it marks"; INTERFACE
    section 1 (b); withdraw-takes-decision.md; the builder's probes at 8803365)."""

    def test_twin_deltas_under_a_clean_merge_are_taken(self):
        """W by r0; W2 by two deltas both continuing r0; M, a clean merge of main into W2,
        is published and withdrawn. Rule 2 goes through W2, which has two ways, so both
        deltas are taken with r0. After W is reviewed again, the same merge committed again
        is not published on a delta (probe 1)."""

        def flow(w: World):
            work = w.change(w.base, "W", {"work": "w1"})
            r0 = w.review(work)
            w2 = w.change(work, "W2", {"more": "w2"})
            first = w.review(w2, after=r0)
            second = w.review(w2, after=r0)
            l2 = w.on_main({"later": "l2"})
            m = w.clean(w2, l2, "merge main")
            w.publish(m)
            answer = w.withdraw(m)
            self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
            self.assertEqual(set(answer["marked"]), {r0, first, second})
            w.review(work)
            again = hcommit(w.dev, "M again", htree(w.dev, m), w2, l2)
            self.assertEqual(w.publish(again)["outcome"], "withdrawn")
            self.assertNotEqual(w.server.verdict(again), "success")
            _one_traversal(self, w)

        w = _run_world(flow, rule=vs)
        self.assertEqual([str(red) for red in w.problems], [])

    def test_every_integration_review_of_a_merge_is_taken(self):
        """M, a merge of main into W committed with a resolution of its own, read by two
        integration reviews: each is a way with W's, and both are marked. After W is
        reviewed again, the same tree committed again as a merge of the same parents is not
        published on the other (probe 2)."""

        def flow(w: World):
            work = w.change(w.base, "W", {"work": "w1"})
            rw = w.review(work)
            l2 = w.on_main({"later": "l2"})
            clean = w.clean(work, l2, "clean merge")
            m = hcommit(w.dev, "M", hedit(w.dev, clean, {"resolution": "x1"}), work, l2)
            i1 = w.review(m, integration=rw)
            i2 = w.review(m, integration=rw)
            w.publish(m)
            answer = w.withdraw(m)
            self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
            self.assertEqual(set(answer["marked"]), {rw, i1, i2})
            w.review(work)
            again = hcommit(w.dev, "M again", htree(w.dev, m), work, l2)
            self.assertEqual(w.publish(again)["outcome"], "withdrawn")
            self.assertNotEqual(w.server.verdict(again), "success")
            _one_traversal(self, w)

        w = _run_world(flow, rule=vs)
        self.assertEqual([str(red) for red in w.problems], [])

    def test_a_full_review_does_not_hide_the_other_ways(self):
        """W by rw; M, a clean merge of main into W, also reviewed in full at L2 (rm). M is
        covered by rm (rule 1) and by rule 2 through W: `withdraw M` takes both, and the same
        merge committed again is not published on W's review (withdraw-takes-decision.md,
        `ways-first-rule-only`)."""

        def flow(w: World):
            work = w.change(w.base, "W", {"work": "fr-w"})
            rw = w.review(work)
            l2 = w.on_main({"later": "fr-l2"})
            m = w.clean(work, l2, "merge main")
            rm = w.review(m)
            w.publish(m)
            answer = w.withdraw(m)
            self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
            self.assertEqual(set(answer["marked"]), {rw, rm})
            again = hcommit(w.dev, "M again", htree(w.dev, m), work, l2)
            self.assertEqual(w.publish(again)["outcome"], "withdrawn")
            self.assertNotEqual(w.server.verdict(again), "success")
            _one_traversal(self, w)

        w = _run_world(flow, rule=vs)
        self.assertEqual([str(red) for red in w.problems], [])

    def test_twin_deltas_under_a_chain_from_an_ancestor_are_taken(self):
        """K by rk; A by two deltas both continuing rk; H by a delta from A's tree, a chain
        from A, which is covered two ways: all four are taken (probe 3)."""

        def flow(w: World):
            k = w.change(w.base, "K", {"work": "k1"})
            rk = w.review(k)
            a = w.change(k, "A", {"more": "a1"})
            first = w.review(a, after=rk)
            second = w.review(a, after=rk)
            h = w.change(a, "H", {"top": "h1"})
            dh = w.review(h, start=a)
            w.publish(h)
            answer = w.withdraw(h)
            self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
            self.assertEqual(set(answer["marked"]), {rk, first, second, dh})
            _one_traversal(self, w)

        w = _run_world(flow, rule=vs)
        self.assertEqual([str(red) for red in w.problems], [])

    def test_twins_under_a_delta_that_names_one_are_both_taken(self):
        """K by rk; A by two deltas both continuing rk (dA1, dA2); H by a delta continuing
        dA2. That delta starts on A's tree, where dA1 ended READY too, so both twins are on
        a way: all four are taken, and after K is reviewed again, A2, A's tree on K, is not
        published on dA1 (the read of 01973fa, R1, `rd5-twins-pointer-1-again`)."""

        def flow(w: World):
            k = w.change(w.base, "K", {"work": "tp-k"})
            rk = w.review(k)
            a = w.change(k, "A", {"more": "tp-a"})
            twins = [w.review(a, after=rk), w.review(a, after=rk)]
            h = w.change(a, "H", {"top": "tp-h"})
            dh = w.review(h, after=twins[1])
            w.publish(h)
            answer = w.withdraw(h)
            self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
            self.assertEqual(set(answer["marked"]), {rk, *twins, dh})
            w.review(k)
            a2 = hcommit(w.dev, "A2", htree(w.dev, a), k)
            self.assertEqual(w.publish(a2)["outcome"], "withdrawn")
            self.assertNotEqual(w.server.verdict(a2), "success")
            _one_traversal(self, w)

        w = _run_world(flow, rule=vs)
        self.assertEqual([str(red) for red in w.problems], [])

    def test_a_commit_reviewed_twice_under_it_loses_both_reviews(self):
        """A by two full reviews r0 and r1; H by a delta from A's tree. [r0, delta] and
        [r1, delta] are both ways, so all three are taken and A is published on neither: no
        reading of the withdrawal makes exactly one review of L..A wrong, and keeping one
        depended on the receipt ids (probe 4, `rd4-reviewed-twice-under`;
        withdraw-takes-decision.md, section 2)."""

        def flow(w: World):
            a = w.change(w.base, "A", {"work": "a1"})
            r0 = w.review(a)
            r1 = w.review(a)
            h = w.change(a, "H", {"more": "h1"})
            d = w.review(h, start=a)
            w.publish(h)
            answer = w.withdraw(h)
            self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
            self.assertEqual(set(answer["marked"]), {r0, r1, d})
            self.assertEqual(w.publish(a)["outcome"], "withdrawn")
            self.assertNotEqual(w.server.verdict(a), "success")
            _one_traversal(self, w)

        _run_world(flow, rule=vs)

    def test_a_delta_from_a_commit_not_covered_stays(self):
        """U is not reviewed; H on U by a delta from U's tree and by a full review. The delta
        starts on a commit that is covered no way, so it is on no way of H: `withdraw H`
        takes the full review only (withdraw-takes-decision.md, `dz-dangling-own`)."""

        def flow(w: World):
            u = w.change(w.base, "U", {"work": "dg-u"})
            h = w.change(u, "H", {"more": "dg-h"})
            w.review(h, start=u)
            full = w.review(h)
            w.publish(h)
            answer = w.withdraw(h)
            self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
            self.assertEqual(answer["marked"], [full])
            _one_traversal(self, w)

        _run_world(flow, rule=vs)

    def test_a_review_no_way_uses_stands_apart(self):
        """A by a full review, published; H on A by a full review only, from L's tree. No
        chain to H's tree joins A's review, so `withdraw H` takes H's review alone, and A
        stays green and covered (withdraw-takes-decision.md, section 2: requirement 2 in the
        form that holds)."""

        def flow(w: World):
            a = w.change(w.base, "A", {"work": "sa-a"})
            ra = w.review(a)
            w.publish(a)
            h = w.change(a, "H", {"more": "sa-h"})
            rh = w.review(h)
            w.publish(h)
            answer = w.withdraw(h)
            self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
            self.assertEqual(answer["marked"], [rh])
            self.assertEqual(w.server.verdict(a), "success")
            cov = vs.covers(str(w.dev), a, w.base, machine="desktop")
            self.assertEqual((cov["covered"], cov["receipts"]), (True, [ra]), cov["reason"])
            _one_traversal(self, w)

        w = _run_world(flow, rule=vs)
        self.assertEqual([str(red) for red in w.problems], [])


class OpenHeadAtItsNamedBaseTest(unittest.TestCase):
    def test_an_open_head_is_judged_where_its_success_was_judged(self):
        """A `success` is true or false at the base it names: `withdraw` judges a green open
        head at the base its newest `success` names. G, H's tree committed on the hotfix
        commit A, is green on H's review r at L; a merge back moves G's merge base to A,
        where r covers it neither way. `withdraw H` fails G (judged at L, where r alone
        covered it) instead of leaving it green on a withdrawn review. Through the real port
        the URL comes in the GraphQL list: G's statuses are not read to judge it. A green head whose
        success names the base it has now is judged as before: H2 on r fails, K on a review
        of its own stays (the builder's world at 7bae021; landing-v2.md section 8, "What it
        reaches"; INTERFACE section 1, Withdrawn (b))."""

        def moved_base(port: bool):
            def flow(w: World):
                a = w.change(w.base, "A", {"hotfix": "a1"})
                h = w.change(a, "H", {"feature": "h1"})
                r = w.review(h)
                w.publish(h)
                g = hcommit(w.dev, "G", htree(w.dev, h), a)  # H's tree on A: covered by r at L
                w.publish(g)
                w.advance(w.clean(w.track(), a, "merge back"), "merge-on-main")
                self.assertEqual(hgit(w.remote, "merge-base", w.server.tip, g), a)
                if port:
                    # Each statuses read, with the verdict the commit had when it was read.
                    read, statuses = [], w.server.statuses
                    w.server.statuses = lambda commit: (read.append((commit, w.server.verdict(commit))),
                                                        statuses(commit))[1]
                    server = vv.GitHubServer("o/r", "tok", urlopen=_ForgeOverHttp(w.server))
                    answer = vs.withdraw(str(w.dev), h, "review retracted", server, machine="desktop")
                    self.assertNotIn((g, "success"), read)  # judged from the list: no read of its own
                else:
                    answer = w.withdraw(h)
                self.assertEqual((answer["outcome"], answer["marked"]), ("withdrawn", [r]), answer["reason"])
                self.assertEqual((answer["failed"], answer["not_judged"]), ([h, g], []))
                self.assertEqual(w.server.verdict(g), "failure")
            return flow

        def usual_path(w: World):
            a = w.change(w.base, "A", {"hotfix": "a1"})
            h = w.change(a, "H", {"feature": "h1"})
            r = w.review(h)
            w.publish(h)
            h2 = hcommit(w.dev, "H2", htree(w.dev, h), w.base)
            w.publish(h2)
            k = w.change(w.base, "K", {"other": "k1"})
            w.review(k)
            w.publish(k)
            answer = w.withdraw(h)
            self.assertEqual((answer["outcome"], answer["marked"]), ("withdrawn", [r]), answer["reason"])
            self.assertEqual((answer["failed"], answer["kept"], answer["not_judged"]), ([h, h2], [k], []))

        for name, flow in (("moved_base", moved_base(False)), ("moved_base_real_port", moved_base(True)),
                           ("usual_path", usual_path)):
            with self.subTest(flow=name):
                w = _run_world(flow, rule=vs)
                self.assertEqual([str(red) for red in w.problems], [])

    def test_a_base_not_under_the_head_is_named_by_no_success(self):
        """A success names a base when the one parser reads it and the base is under the head
        in this clone; one whose base is not (another poster's: an unpinned gate takes
        anyone's) names none and is passed over. H2, H's tree committed again on L, is green
        on H's review r; another poster's newer success on H2 names a later commit of main,
        or a commit this clone lacks. `withdraw H` judges H2 where its own success names, and
        fails it instead of leaving it green on a withdrawn review (landing-v2.md section 8,
        "What it reaches"; INTERFACE section 1, Withdrawn (b))."""

        def foreign(base_of):
            def flow(w: World):
                h = w.change(w.base, "H", {"feature": "h1"})
                r = w.review(h)
                w.publish(h)
                h2 = hcommit(w.dev, "H2", htree(w.dev, h), w.base)
                w.publish(h2)
                later = w.on_main({"later": "d1"})
                with w.server.as_actor("another-poster"):
                    w.server.put(h2, "success", "another poster's verdict",
                                 vv.target_url(w.server.name, base_of(later), h2))
                answer = w.withdraw(h)
                self.assertEqual((answer["outcome"], answer["marked"]), ("withdrawn", [r]), answer["reason"])
                self.assertEqual((answer["failed"], answer["not_judged"]), ([h, h2], []))
                self.assertEqual(w.server.verdict(h2), "failure")
            return flow

        for name, base_of in (("a_later_commit_of_main", lambda later: later),
                              ("a_commit_the_clone_lacks", lambda later: "e" * 40)):
            with self.subTest(base=name):
                w = _run_world(foreign(base_of), rule=vs)
                self.assertEqual([str(red) for red in w.problems], [])

    def test_a_success_that_names_no_base_is_passed_over(self):
        """An open head is judged at the base named by the newest `success` on it that names
        one; a `success` that names none is passed over, being no verdict a gate can take. G,
        H's tree committed on the hotfix commit A, is green on H's review r at L.
        - A colleague's `success` without a URL lands on G before a merge back moves G's
          merge base to A: `withdraw H` judges G at L, where r alone covered it, and fails
          it, instead of leaving it not judged at A (the read of 2ad6d9e, F6). Through the
          real port the list gives no URL for G's newest status, which costs one read of
          G's statuses.
        - Run again after a colleague's `success` without a URL landed over the `failure` the
          first run posted on G: the rerun judges G at the same base and fails it again,
          as the uncut call did (F5).
        - A head no `success` on it names a base for (H2, H's tree on L, green only on a
          colleague's `success` without a URL) is judged at the base GitHub names now.
        (landing-v2.md section 8, "What it reaches"; INTERFACE section 1, Withdrawn.)"""

        def moved(w: World):
            a = w.change(w.base, "A", {"hotfix": "a1"})
            h = w.change(a, "H", {"feature": "h1"})
            r = w.review(h)
            w.publish(h)
            g = hcommit(w.dev, "G", htree(w.dev, h), a)  # H's tree on A: covered by r at L
            w.publish(g)
            return a, h, g, r

        def merge_back(w: World, a: str, g: str):
            w.advance(w.clean(w.track(), a, "merge back"), "merge-on-main")
            self.assertEqual(hgit(w.remote, "merge-base", w.server.tip, g), a)

        def colleague(w: World, commit: str):
            with w.server.as_actor("colleague"):
                w.server.put(commit, "success", "looks good to me", None)

        def colleague_before_the_merge_back(port: bool):
            def flow(w: World):
                a, h, g, r = moved(w)
                colleague(w, g)
                merge_back(w, a, g)
                if port:
                    # Each statuses read, with the verdict the commit had when it was read.
                    read, statuses = [], w.server.statuses
                    w.server.statuses = lambda commit: (read.append((commit, w.server.verdict(commit))),
                                                        statuses(commit))[1]
                    server = vv.GitHubServer("o/r", "tok", urlopen=_ForgeOverHttp(w.server))
                    answer = vs.withdraw(str(w.dev), h, "review retracted", server, machine="desktop")
                    self.assertEqual(read.count((g, "success")), 1)
                else:
                    answer = w.withdraw(h)
                self.assertEqual((answer["outcome"], answer["marked"]), ("withdrawn", [r]), answer["reason"])
                self.assertEqual((answer["failed"], answer["not_judged"]), ([h, g], []))
                self.assertEqual(w.server.verdict(g), "failure")
            return flow

        def rerun_after_a_colleague_over_the_failure(w: World):
            a, h, g, r = moved(w)
            merge_back(w, a, g)
            self.assertEqual(w.withdraw(h)["failed"], [h, g])
            colleague(w, g)
            answer = w.withdraw(h)
            self.assertEqual((answer["outcome"], answer["marked"]), ("withdrawn", [r]), answer["reason"])
            self.assertEqual((answer["failed"], answer["not_judged"]), ([h, g], []))
            self.assertEqual(w.server.verdict(g), "failure")

        def no_success_names_a_base(w: World):
            h = w.change(w.base, "H", {"feature": "h1"})
            r = w.review(h)
            w.publish(h)
            h2 = hcommit(w.dev, "H2", htree(w.dev, h), w.base)
            w.open_pull(h2)
            colleague(w, h2)
            answer = w.withdraw(h)
            self.assertEqual((answer["outcome"], answer["marked"]), ("withdrawn", [r]), answer["reason"])
            self.assertEqual((answer["failed"], answer["not_judged"]), ([h, h2], []))

        for name, flow in (("colleague_before_the_merge_back", colleague_before_the_merge_back(False)),
                           ("colleague_before_the_merge_back_real_port", colleague_before_the_merge_back(True)),
                           ("rerun_after_a_colleague_over_the_failure", rerun_after_a_colleague_over_the_failure),
                           ("no_success_names_a_base", no_success_names_a_base)):
            with self.subTest(flow=name):
                w = _run_world(flow, rule=vs)
                self.assertEqual([str(red) for red in w.problems], [])

    def test_a_head_not_judged_takes_its_pointer_from_the_statuses_read(self):
        """A head not judged here carries the pointer of the statuses the call read to judge
        it, not of a second read. K, a change on L no review here covers, is green only on a
        colleague's `success` without a URL: `withdraw H` reads K's statuses once, finds no
        `success` naming a base, judges K at the base GitHub names now, covered neither way,
        and points to the colleague's verdict (the read of bfca75d, its second doubt)."""

        def flow(w: World):
            h = w.change(w.base, "H", {"feature": "h1"})
            w.review(h)
            w.publish(h)
            k = w.change(w.base, "K", {"other": "k1"})
            w.open_pull(k)
            with w.server.as_actor("colleague"):
                w.server.put(k, "success", "colleague's verdict", None)
            read, statuses = [], w.server.statuses
            w.server.statuses = lambda commit: (read.append(commit), statuses(commit))[1]
            answer = vs.withdraw(str(w.dev), h, "review retracted", w.server, machine="desktop")
            self.assertEqual((answer["outcome"], answer["failed"], answer["not_judged"]), ("withdrawn", [h], [k]),
                             answer["reason"])
            self.assertEqual(answer["pointers"], {k: "colleague's verdict"})
            self.assertEqual(read.count(k), 1)

        _run_world(flow, rule=vs)


class ReadbackFightsEverySuccessTest(unittest.TestCase):
    def test_a_success_over_the_calls_failure_is_fought(self):
        """Once the call has posted on a commit, no later read decides that a `success` on
        it may stand: the readback posts `failure` again over every `success` it finds on a
        commit it failed, whatever that `success` names (landing-v2.md section 8, "What it
        reads back"). G, H's tree committed on the hotfix commit A, is green on H's review r
        at L; a merge back moves G's merge base to A, and `withdraw H` fails G, judged at L.
        Just after that `failure` a colleague's `success` lands on G naming A, where r
        counts for nothing: the call fights it, and G ends on `failure` and in `failed`.
        The `failure` under that `success` is final for G, so it is no verdict G keeps (the
        read of dd87f70, F3). A call cut off before its readback and run again reads that
        `success` before it judges, finds G not resting on r at A and leaves it: the race
        INTERFACE section 1 names under *Cut off, then run again*, the one difference it
        accepts."""

        def moved(w: World):
            a = w.change(w.base, "A", {"hotfix": "a1"})
            h = w.change(a, "H", {"feature": "h1"})
            r = w.review(h)
            w.publish(h)
            g = hcommit(w.dev, "G", htree(w.dev, h), a)  # H's tree on A: covered by r at L
            w.publish(g)
            w.advance(w.clean(w.track(), a, "merge back"), "merge-on-main")
            return h, g, r, vv.target_url(w.server.name, a, g)

        def colleague(w: World, g: str, url: str):
            with w.server.as_actor("colleague"):
                w.server.put(g, "success", "published concurrently", url)

        def uncut(w: World):
            h, g, r, url = moved(w)

            def intervene(commit_id, state):
                if commit_id != g or state != "failure":
                    w.server.after_post = intervene
                    return
                colleague(w, g, url)

            w.server.after_post = intervene
            answer = w.withdraw(h)
            self.assertEqual((answer["outcome"], answer["marked"]), ("withdrawn", [r]), answer["reason"])
            self.assertEqual((answer["failed"], answer["kept"], answer["not_judged"]), ([h, g], [], []))
            # Newest first: the call's failure put back over the colleague's success.
            states = [s["state"] for s in w.server.history[g] if s["context"] == "verify/verdict"]
            self.assertEqual(states[:3], ["failure", "success", "failure"])

        def cut_before_its_readback_then_run_again(w: World):
            h, g, r, url = moved(w)
            # What a call cut off after its failure on G leaves: that failure, and the
            # colleague's success over it.
            self.assertEqual(w.withdraw(h)["failed"], [h, g])
            colleague(w, g, url)
            answer = w.withdraw(h)
            self.assertEqual((answer["outcome"], answer["failed"], answer["not_judged"]),
                             ("withdrawn", [h], [g]), answer["reason"])
            self.assertEqual(w.server.verdict(g), "success")

        for flow in (uncut, cut_before_its_readback_then_run_again):
            with self.subTest(flow=flow.__name__):
                _run_world(flow, rule=vs)


# The requests of the server port (INTERFACE.md section 4), each one a point between which
# another session's command can run.
PORT_METHODS = ("default_branch", "full_name", "compare", "pulls", "branch_heads", "statuses",
                "rules", "ruleset", "post_status", "open_heads", "identity")


class _Between:
    """The server as `publish` sees it: before or after its request number `point // 2`,
    `act` runs once (another session in the same clone), on the server itself."""

    def __init__(self, server, point, act):
        self._server, self._point, self._act = server, point, act
        self.requests = 0

    def _fire(self, at):
        if at == self._point and self._act is not None:
            act, self._act = self._act, None
            act()

    def __getattr__(self, name):
        target = getattr(self._server, name)
        if name not in PORT_METHODS:
            return target

        def request(*args, **kwargs):
            number = self.requests
            self.requests += 1
            self._fire(2 * number)
            try:
                return target(*args, **kwargs)
            finally:
                self._fire(2 * number + 1)

        return request


class PublishSeesWithdrawalTest(unittest.TestCase):
    def test_publish_sees_a_withdrawal_made_in_this_clone(self):
        """F2: a `withdraw` of another commit resting on the same review, run in the same clone
        at each point between two requests of `publish`: when both have ended, the head has no
        `success` (INTERFACE "Withdrawn" (c), design section 5 steps 3 and 6)."""

        def setting(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            w.review(a)
            w.open_pull(a)
            # The same tree committed again on main: it rests on the same review.
            h2 = hcommit(w.dev, "h2", htree(w.dev, a), w.base)
            w.open_pull(h2)
            return a, h2

        counted = {}

        def count(w: World):
            a, h2 = setting(w)
            between = _Between(w.server, -1, None)
            self.assertEqual(vs.publish(str(w.dev), h2, between, machine="desktop")["outcome"], "published")
            counted["requests"] = between.requests

        _run_world(count)
        points = range(2 * counted["requests"] + 1)
        self.assertGreater(len(points), 10)
        for point in points:
            answers = {}

            def raced(w: World):
                a, h2 = setting(w)

                def withdraw_a():
                    answers["withdraw"] = vs.withdraw(str(w.dev), a, "bad review", w.server,
                                                      machine="desktop")

                between = _Between(w.server, point, withdraw_a)
                answers["publish"] = vs.publish(str(w.dev), h2, between, machine="desktop")
                if "withdraw" not in answers:  # the point after publish's last request
                    withdraw_a()
                answers["newest"] = (w.server.verdict(a), w.server.verdict(h2))

            with self.subTest(point=point):
                _run_world(raced)
                self.assertEqual(answers["withdraw"]["outcome"], "withdrawn", answers)
                self.assertEqual(answers["newest"][0], "failure", answers)
                self.assertNotEqual(answers["newest"][1], "success", answers)

        def marked_after_it_went_green(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            w.review(a)
            w.open_pull(a)
            h2 = hcommit(w.dev, "h2", htree(w.dev, a), w.base)
            # A branch of R with no pull request: `withdraw` reaches open pull requests only.
            w.send(h2, branch="h2-branch")
            self.assertEqual(w.publish(h2, pull=False)["outcome"], "published")
            answer = w.withdraw(a)
            self.assertEqual(answer["outcome"], "withdrawn")
            self.assertEqual(w.server.verdict(h2), "success")
            code, lines = vv.publish_cli(str(w.dev), h2, server=w.server, repo="o/r", machine="desktop")
            self.assertEqual(code, 4, lines)
            self.assertEqual(w.server.verdict(h2), "failure")
            self.assertEqual(w.server.newest(h2)["description"], "withdrawn: review retracted")
            # Run again: the failure stands, nothing more is posted.
            posted = len(w.server.history[h2])
            code, lines = vv.publish_cli(str(w.dev), h2, server=w.server, repo="o/r", machine="desktop")
            self.assertEqual(code, 4, lines)
            self.assertEqual(len(w.server.history[h2]), posted)

        w = _run_world(marked_after_it_went_green)
        self.assertEqual([str(red) for red in w.problems], [])


class _ForgeOverHttp:
    """GitHub's REST and GraphQL answers for the suite's server model, so that the real
    `GitHubServer` port and its HTTP mapping run against the rule. `refuse(commit, state)`
    returns an HTTP status code for a status POST of that state on that commit that GitHub
    answers and does not record, or None."""

    def __init__(self, server, repo="o/r"):
        self.server, self.repo, self.refuse = server, repo, lambda commit, state: None
        # The commit GitHub lists last for a pull request (`commits(last:1)`): its head
        # when S10 holds; a test may name another commit of it, or none (None). Its head
        # (`headRefOid`) likewise: a test may answer none.
        self.listed = lambda pr: pr.get("commit", pr["head"])
        self.head = lambda pr: pr["head"]
        self.prefix = f"{vv.API_BASE}/repos/{repo}"

    @staticmethod
    def _error(url, code, body):
        return urllib.error.HTTPError(url, code, "answer", {}, io.BytesIO(json.dumps(body).encode()))

    def __call__(self, req, timeout=30):
        url = req.full_url.split("?", 1)[0]
        method = req.get_method()
        s = self.server
        try:
            if method == "POST" and url == f"{vv.API_BASE}/graphql":
                nodes = []
                for pr in s.open_heads():
                    listed = self.listed(pr)
                    newest = s.newest(listed) if listed else {}
                    state = newest.get("state")
                    context = {"state": state.upper(), "targetUrl": newest.get("target_url")} if state else None
                    commits = [{"commit": {"oid": listed, "status": {"context": context} if context else None}}]
                    nodes.append({"number": pr["number"], "headRefOid": self.head(pr),
                                  "commits": {"nodes": commits if listed else []}})
                return _FakeHTTPResponse({"data": {"repository": {"pullRequests": {
                    "pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": nodes}}}})
            if method == "POST" and url.startswith(f"{self.prefix}/statuses/"):
                body = json.loads(req.data)
                code = self.refuse(url.rsplit("/", 1)[1], body["state"])
                if code is not None:
                    raise self._error(req.full_url, code, {"message": f"refused by the forge ({code})"})
                s.post_status(url.rsplit("/", 1)[1], body["state"], body["description"],
                              target_url=body.get("target_url"))
                return _FakeHTTPResponse({"state": body["state"]})
            if method == "GET" and url == f"{vv.API_BASE}/user":
                return _FakeHTTPResponse({"login": s.identity()})
            if method == "GET" and url == self.prefix:
                return _FakeHTTPResponse({"default_branch": s.default_branch(),
                                          "full_name": s.full_name()})
            if method == "GET" and url.startswith(f"{self.prefix}/rules/branches/"):
                return _FakeHTTPResponse([
                    {"type": r["type"], "ruleset_id": r["ruleset_id"], "parameters": r["parameters"],
                     "ruleset_source_type": "Repository", "ruleset_source": self.repo}
                    for r in s.rules(urllib.parse.unquote(url.rsplit("/", 1)[1]))])
            if method == "GET" and url.startswith(f"{self.prefix}/rulesets/"):
                rid = int(url.rsplit("/", 1)[1])
                answer = {"id": rid, "name": "main merge queue", "target": "branch",
                          "enforcement": "active", **s.ruleset(rid)}
                return _FakeHTTPResponse(answer)
            if method == "GET" and url.startswith(f"{self.prefix}/compare/"):
                branch, head = url.rsplit("/", 1)[1].split("...")
                answer = s.compare(branch, head)
                return _FakeHTTPResponse({"merge_base_commit": {"sha": answer["merge_base"]},
                                          "ahead_by": answer["ahead_by"]})
            if method == "GET" and url.startswith(f"{self.prefix}/commits/"):
                commit, what = url[len(self.prefix) + len("/commits/"):].split("/", 1)
                if what == "branches-where-head":
                    return _FakeHTTPResponse([{"name": n} for n in s.branch_heads(commit)])
                if what == "pulls":
                    return _FakeHTTPResponse([
                        {"number": p["number"], "state": p["state"],
                         "head": {"sha": p["head"], "repo": {"full_name": self.repo if p["head_in_repo"] else "fork/r"}},
                         "base": {"ref": p["base"]}} for p in s.pulls(commit)])
                if what == "statuses":
                    return _FakeHTTPResponse([
                        {"context": e["context"], "state": e["state"], "description": e["description"],
                         "target_url": e.get("target_url"), "creator": {"login": e["creator"]}}
                        for e in s.statuses(commit)])
        except HarnessNotFound:
            raise self._error(req.full_url, 404, {"message": "Not Found"}) from None
        except HarnessUnread:
            raise urllib.error.URLError("the forge did not answer") from None
        raise AssertionError(f"request outside the port's shapes: {method} {req.full_url}")


class BaseAndRulesThroughTheRealPortTest(unittest.TestCase):
    def test_the_base_and_the_rules_ride_the_real_port(self):
        """Through the real `GitHubServer` and GitHub's JSON: the `success` carries its
        `target_url` in the POST body and is read back from the statuses list, R in it is
        GitHub's `full_name` from the one repository answer, a ruleset answered without
        `bypass_actors` is `bypass=unread`, and no `merge_queue` rule is `ungoverned`
        (INTERFACE section 4; landing-v2.md section 3 "Governed", section 5 steps 4 to 6)."""

        def flow(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            w.review(a)
            w.open_pull(a)
            w.server.full_name = lambda: "Owner/Renamed"
            forge = _ForgeOverHttp(w.server)

            _govern(w, [QUEUE], {})
            answer = vs.publish(str(w.dev), a, vv.GitHubServer("o/r", "tok", urlopen=forge),
                                machine="desktop")
            self.assertEqual(w.server.newest(a).get("target_url"),
                             f"https://github.com/Owner/Renamed/compare/{w.base}...{a}")
            self.assertEqual((answer["outcome"], answer["base"], answer["bypass"]),
                             ("published", w.base, "unread"), answer)

            _govern(w, [QUEUE], {26363474: {"bypass_actors": [ADMIN_THROUGH_A_PR]}})
            again = vs.publish(str(w.dev), a, vv.GitHubServer("o/r", "tok", urlopen=forge),
                               machine="desktop")
            self.assertEqual((again["outcome"], again["posted"], again["bypass"]),
                             ("published", False, "read"), again)

            b = w.change(w.base, "B", {"g": "g1"})
            w.review(b)
            w.open_pull(b)
            _govern(w, [], {})
            ungoverned = vs.publish(str(w.dev), b, vv.GitHubServer("o/r", "tok", urlopen=forge),
                                    machine="desktop")
            self.assertEqual((ungoverned["outcome"], ungoverned["posted"]), ("ungoverned", False),
                             ungoverned)
            self.assertEqual(w.server.newest(b), {})

        _run_world(flow)


class OpenHeadsTest(unittest.TestCase):
    def test_open_heads_are_read_by_their_own_commit(self):
        """F3: `withdraw` reads each open pull request's verdict from the commit GitHub lists
        last for it. When that is another commit than the head (a pull request past GitHub's
        commit list), the head's own statuses decide: a green head losing its review is
        failed, never passed over as "not green", also when the answer names no listed commit
        (the delta read's Q1). Only an answer without its head is unread (INTERFACE §4
        `open_heads`, S10; landing-v2.md section 8)."""

        def setting(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            first = w.review(a)
            h = w.change(a, "H", {"g": "v2"})
            w.review(h, after=first)
            w.open_pull(h)
            w.publish(h)
            self.assertEqual(w.server.verdict(h), "success")
            return a, h, _ForgeOverHttp(w.server)

        def listed_is_another_commit(w: World):
            a, h, forge = setting(w)
            forge.listed = lambda pr: a  # the head's parent, which holds no verdict
            answer = vs.withdraw(str(w.dev), a, "defect", vv.GitHubServer("o/r", "tok", urlopen=forge),
                                 machine="desktop")
            self.assertEqual(answer["outcome"], "withdrawn", answer)
            self.assertIn(h, answer["failed"])
            self.assertEqual(w.server.verdict(h), "failure")

        def listed_commit_missing(w: World):
            a, h, forge = setting(w)
            forge.listed = lambda pr: None
            answer = vs.withdraw(str(w.dev), a, "defect", vv.GitHubServer("o/r", "tok", urlopen=forge),
                                 machine="desktop")
            self.assertEqual(answer["outcome"], "withdrawn", answer)
            self.assertIn(h, answer["failed"])
            self.assertEqual(w.server.verdict(h), "failure")

        def head_missing(w: World):
            a, h, forge = setting(w)
            forge.head = lambda pr: None
            answer = vs.withdraw(str(w.dev), a, "defect", vv.GitHubServer("o/r", "tok", urlopen=forge),
                                 machine="desktop")
            self.assertEqual(answer["outcome"], "unread", answer)
            self.assertIn("without its head", answer["reason"])
            self.assertEqual(w.server.verdict(h), "success")

        for flow in (listed_is_another_commit, listed_commit_missing, head_missing):
            with self.subTest(flow=flow.__name__):
                _run_world(flow)

    def test_the_query_asks_for_the_listed_commit(self):
        body = {"data": {"repository": {"pullRequests": {
            "pageInfo": {"hasNextPage": False, "endCursor": None},
            "nodes": [{"number": 7, "headRefOid": "a" * 40, "commits": {"nodes": [{"commit": {
                "oid": "b" * 40, "status": {"context": {"state": "SUCCESS"}}}}]}}]}}}}
        sent = []

        def urlopen(req, timeout=30):
            sent.append(json.loads(req.data)["query"])
            return _FakeHTTPResponse(body)

        heads = vv.GitHubServer("o/r", "tok", urlopen=urlopen).open_heads()
        self.assertEqual(heads, [{"number": 7, "head": "a" * 40, "commit": "b" * 40, "verdict": "success",
                                  "target_url": None}])
        self.assertIn("commit{oid ", sent[0])


class RefusedPostTest(unittest.TestCase):
    def test_refused_post_is_not_unconfirmed(self):
        """F4: a POST GitHub answers without recording is `unread` with GitHub's code (a
        `success` or a first `failure`), or `unconfirmed` (a failure put back), never "may be
        posted"; `posted` does not count it. An unanswered POST stays unconfirmed."""

        def setting(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            w.review(a)
            w.open_pull(a)
            forge = _ForgeOverHttp(w.server)
            return a, forge, vv.GitHubServer("o/r", "tok", urlopen=forge)

        def refused_success(w: World):
            a, forge, github = setting(w)
            for code, says in ((403, "HTTP 403 refused by the forge (403)"),
                               (422, "HTTP 422 refused by the forge (422)"),
                               (307, "the repository has moved: correct `remote.origin.url`")):
                forge.refuse = lambda commit, state, code=code: code
                answer = vs.publish(str(w.dev), a, github, machine="desktop")
                self.assertEqual(answer["outcome"], "unread", answer)
                self.assertFalse(answer["posted"])
                self.assertIn(says, answer["reason"])
                self.assertIsNone(w.server.verdict(a))
                exit_code, lines = vv.publish_cli(str(w.dev), a, server=github, repo="o/r", machine="desktop")
                self.assertEqual(exit_code, 2, lines)
                self.assertIn(says, lines[0])
                self.assertNotIn("may be posted", lines[0])
            # A server error is no answer: the POST may be recorded.
            forge.refuse = lambda commit, state: 503
            answer = vs.publish(str(w.dev), a, github, machine="desktop")
            self.assertEqual((answer["outcome"], answer["posted"]), ("unconfirmed", True))

        def refused_put_back(w: World):
            a, forge, github = setting(w)
            w.server.put(a, "failure", "withdrawn: defect")
            w.server.put(a, "success", "overwrote")
            forge.refuse = lambda commit, state: 403 if state == "failure" else None
            answer = vs.publish(str(w.dev), a, github, machine="desktop")
            self.assertEqual((answer["outcome"], answer["posted"]), ("unconfirmed", False), answer)
            self.assertIn("HTTP 403", answer["reason"])
            self.assertEqual(w.server.verdict(a), "success")
            exit_code, lines = vv.publish_cli(str(w.dev), a, server=github, repo="o/r", machine="desktop")
            self.assertEqual(exit_code, 5, lines)
            self.assertNotIn("may be posted", lines[0])

        def refused_withdrawal(w: World):
            a, forge, github = setting(w)
            w.publish(a)
            forge.refuse = lambda commit, state: 403
            answer = vs.withdraw(str(w.dev), a, "bad", github, machine="desktop")
            self.assertEqual(answer["outcome"], "unread", answer)
            self.assertEqual((answer["failed"], answer["marked"]), ([], []))
            self.assertIn("nothing was written", answer["reason"])
            self.assertIn("HTTP 403", answer["reason"])
            self.assertEqual(w.server.verdict(a), "success")
            self.assertEqual(_marks(w), set())

        def refused_put_back_by_withdraw(w: World):
            a, forge, github = setting(w)
            w.publish(a)
            posts = []

            def refuse(commit, state):
                posts.append(state)
                if len(posts) == 1:
                    # Another poster answers this failure with a success before the readback.
                    w.server.after_post = lambda commit, state: w.server.put(commit, "success", "racer")
                    return None
                return 403

            forge.refuse = refuse
            answer = vs.withdraw(str(w.dev), a, "bad", github, machine="desktop")
            self.assertEqual(answer["outcome"], "unconfirmed", answer)
            self.assertIn("HTTP 403", answer["reason"])

        def refused_on_an_open_head(w: World):
            # The named commit's failure is written; the one over a green open head resting on
            # the same review is refused: that head's success stays the newest.
            a, forge, github = setting(w)
            w.publish(a)
            h = w.change(a, "H", {"g": "v2"})
            w.review(h, start=a)
            w.open_pull(h)
            w.publish(h)
            forge.refuse = lambda commit, state: 403 if w.server.verdict(a) == "failure" else None
            answer = vs.withdraw(str(w.dev), a, "bad", github, machine="desktop")
            self.assertEqual(answer["outcome"], "unconfirmed", answer)
            self.assertEqual(answer["failed"], [a])
            self.assertIn("HTTP 403", answer["reason"])
            self.assertIn("its success stays the newest", answer["reason"])
            self.assertEqual((w.server.verdict(a), w.server.verdict(h)), ("failure", "success"))

        for flow in (refused_success, refused_put_back, refused_withdrawal, refused_put_back_by_withdraw,
                     refused_on_an_open_head):
            with self.subTest(flow=flow.__name__):
                _run_world(flow)

    def test_a_refusal_on_one_head_does_not_end_the_withdrawal(self):
        """INTERFACE §4, `Refused`, and §1 "Withdrawn" (a): a `failure` refused on one open
        head is named and the call goes on. The other heads get theirs, and the readback
        posts again on the named commit where another poster's single `success` stands; the
        answer is `unconfirmed` naming every refused commit, which stays out of `failed`."""

        def course(w: World, refuse):
            # X is withdrawn; H and H2 are green open heads resting on X's review. Another
            # poster answers withdraw's first failure, on X, with one success.
            x = w.change(w.base, "X", {"f": "v1"})
            w.review(x)
            w.open_pull(x)
            w.publish(x)
            heads = []
            for name, body in (("H", "v2"), ("H2", "v3")):
                head = w.change(x, name, {"g": body})
                w.review(head, start=x)
                w.open_pull(head)
                w.publish(head)
                heads.append(head)
            forge = _ForgeOverHttp(w.server)
            forge.refuse = refuse(x, *heads)
            w.server.after_post = lambda commit, state: w.server.put(commit, "success", "another poster")
            return x, heads, vv.GitHubServer("o/r", "tok", urlopen=forge)

        def on_one_commit(x, h, h2):
            # GitHub's 1,000-status limit: only POSTs on H are refused.
            return lambda commit, state: 422 if commit == h else None

        def every_later_post(x, h, h2):
            # A token without the permission after the first post: every later POST refused.
            posts = []

            def refuse(commit, state):
                posts.append(commit)
                return 403 if len(posts) > 1 else None
            return refuse

        def named(text, commits):
            for commit in commits:
                self.assertIn(f"{commit[:12]} refused, nothing written", text)

        def one_commit_answer(w: World):
            x, (h, h2), github = course(w, on_one_commit)
            answer = vs.withdraw(str(w.dev), x, "bad", github, machine="desktop")
            self.assertEqual(answer["outcome"], "unconfirmed", answer)
            self.assertEqual(answer["failed"], [x, h2], answer)
            named(answer["reason"], [h])
            self.assertNotIn(f"{x[:12]} refused", answer["reason"])
            self.assertIn("HTTP 422", answer["reason"])
            self.assertEqual([w.server.verdict(c) for c in (x, h, h2)], ["failure", "success", "failure"])

        def one_commit_cli(w: World):
            x, (h, h2), github = course(w, on_one_commit)
            exit_code, lines = vv.withdraw_cli(str(w.dev), x, "bad", server=github, repo="o/r", machine="desktop")
            self.assertEqual(exit_code, 5, lines)
            self.assertEqual([w.server.verdict(c) for c in (x, h, h2)], ["failure", "success", "failure"])
            self.assertTrue(lines[0].startswith("withdraw=unconfirmed "), lines)
            named("\n".join(lines), [h])

        def every_post_answer(w: World):
            x, (h, h2), github = course(w, every_later_post)
            answer = vs.withdraw(str(w.dev), x, "bad", github, machine="desktop")
            self.assertEqual(answer["outcome"], "unconfirmed", answer)
            self.assertEqual(answer["failed"], [x], answer)
            named(answer["reason"], [x, h, h2])
            self.assertIn("HTTP 403", answer["reason"])
            self.assertEqual([w.server.verdict(c) for c in (x, h, h2)], ["success", "success", "success"])

        def every_post_cli(w: World):
            x, (h, h2), github = course(w, every_later_post)
            exit_code, lines = vv.withdraw_cli(str(w.dev), x, "bad", server=github, repo="o/r", machine="desktop")
            self.assertEqual(exit_code, 5, lines)
            named("\n".join(lines), [x, h, h2])

        for flow in (one_commit_answer, one_commit_cli, every_post_answer, every_post_cli):
            with self.subTest(flow=flow.__name__):
                _run_world(flow)

    def test_refused_post_maps_at_the_port(self):
        def answering(code, body):
            def urlopen(req, timeout=30):
                raise urllib.error.HTTPError(req.full_url, code, "answer", {}, io.BytesIO(body))
            return vv.GitHubServer("o/r", "tok", identity_override="me", urlopen=urlopen)

        refused = getattr(vv, "Refused", None)
        self.assertIsNotNone(refused, "the port has no class for a refused POST")
        for code in (301, 307, 401, 403, 409, 422):
            with self.subTest(code=code):
                with self.assertRaises(refused):
                    answering(code, b'{"message":"no"}').post_status("0" * 40, "success", "d")
        with self.assertRaises(vv.NotFound):
            answering(422, b'{"message":"No commit found for SHA: 00"}').post_status("0" * 40, "failure", "d")
        with self.assertRaises(vv.Unread):
            answering(502, b"").post_status("0" * 40, "success", "d")
        with self.assertRaises(vv.Unread):
            answering(403, b'{"message":"no"}').statuses("0" * 40)


class _Local(http.server.BaseHTTPRequestHandler):
    """A local HTTP server: answers every request with `answer(handler)`, keeps what it got."""

    def _serve(self):
        self.server.seen.append((self.command, self.path, self.headers.get("Authorization")))
        self.server.answer(self)

    do_GET = do_POST = _serve

    def log_message(self, *_args):
        pass


def _local_server(test, answer):
    server = http.server.HTTPServer(("127.0.0.1", 0), _Local)
    server.seen, server.answer = [], answer
    threading.Thread(target=server.serve_forever, daemon=True).start()
    test.addCleanup(server.server_close)
    test.addCleanup(server.shutdown)
    return server, f"http://127.0.0.1:{server.server_address[1]}"


class RedirectTest(unittest.TestCase):
    def test_redirect_stays_on_github(self):
        """F4, the reader's first doubt: no request of the port follows a redirect to a URL
        outside https://api.github.com/, so the token never reaches another host."""
        other, other_url = _local_server(self, lambda h: (h.send_response(200), h.end_headers(),
                                                          h.wfile.write(b"[]")))

        def redirect(h):
            h.send_response(302)
            h.send_header("Location", f"{other_url}/elsewhere")
            h.end_headers()

        first, first_url = _local_server(self, redirect)
        transport = vv.GitHubServer("o/r", "tok")._urlopen  # the port's own opener
        for method, data in (("GET", None), ("POST", b"{}")):
            with self.subTest(method=method):
                request = urllib.request.Request(f"{first_url}/repos/o/r", data=data, method=method,
                                                 headers={"Authorization": "Bearer tok"})
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    transport(request, timeout=10).close()
                self.assertEqual(caught.exception.code, 302)
                caught.exception.close()
        self.assertEqual(len(first.seen), 2)
        self.assertEqual(other.seen, [], "the token travelled to another host")

        # Under api.github.com a GET follows its redirect (a renamed repository); a POST never does.
        handler = vv.ApiHttp._Redirects()
        moved = f"{vv.API_BASE}/repositories/1/commits/x/statuses"
        get = urllib.request.Request(f"{vv.API_BASE}/repos/o/r/commits/x/statuses")
        self.assertEqual(handler.redirect_request(get, None, 301, "Moved", {}, moved).full_url, moved)
        post = urllib.request.Request(f"{vv.API_BASE}/repos/o/r/statuses/x", data=b"{}", method="POST")
        with self.assertRaises(urllib.error.HTTPError) as caught:
            handler.redirect_request(post, io.BytesIO(b""), 307, "Moved", {}, moved)
        caught.exception.close()


class TokenThroughPipeTest(unittest.TestCase):
    def test_the_token_never_passes_through_a_file(self):
        """F6: `gh auth token` and the App's signing step hand their output over a pipe. The
        stand-ins on PATH answer only when their stdout (and openssl's stdin) is a pipe; a
        temporary file there, even an unlinked one, is refused."""
        with tempfile.TemporaryDirectory(prefix="token-pipe-", dir="/tmp") as tmp:
            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()
            (bin_dir / "gh").write_text(
                "#!/bin/sh\n"
                "[ -p /dev/stdout ] || { echo 'stdout is not a pipe' >&2; exit 3; }\n"
                "printf 'gho_standin\\n'\n")
            (bin_dir / "openssl").write_text(
                "#!/bin/sh\n"
                "[ -p /dev/stdin ] && [ -p /dev/stdout ] || { echo 'not a pipe' >&2; exit 3; }\n"
                "cat >/dev/null\nprintf 'signature'\n")
            for name in ("gh", "openssl"):
                (bin_dir / name).chmod(0o755)
            key = Path(tmp) / "key.pem"
            key.write_text("not read by the stand-in\n")
            config = vv.VerdictAppConfig(issuer="1", installation_id="2", private_key_path=str(key),
                                         repositories=frozenset({"o/r"}))
            with mock.patch.dict(os.environ, {"PATH": f"{bin_dir}:{os.environ.get('PATH', '')}"}):
                self.assertEqual(vv.TokenPort.gh_auth_token(), "gho_standin")
                jwt = vv.TokenPort.app_jwt(config, now_fn=lambda: 1_000_000)
            self.assertEqual(jwt.rsplit(".", 1)[1], vv.TokenPort._b64(b"signature"))

    def test_the_piped_run_keeps_its_bound(self):
        started = time.monotonic()
        res = bounded.run_secret([sys.executable, "-c", "import time; time.sleep(30)"], 1)
        self.assertTrue(res.timed_out)
        self.assertEqual(res.returncode, bounded.TIMED_OUT)
        self.assertLess(time.monotonic() - started, 20)


def _reach(repo: str, rev: str) -> set[str]:
    """The commits reachable from `rev`, by a whole walk, which no commit date stops."""
    return set(hgit(repo, "rev-list", rev).split())


class CureTest(unittest.TestCase):
    SCRIPT = str(HERE.parent / "verify-state.py")

    def _state(self, w: World, *args: str):
        return subprocess.run([sys.executable, self.SCRIPT, *args], cwd=w.dev, capture_output=True, text=True)

    @staticmethod
    def _publish(w: World, head: str | None):
        return vv.publish_cli(str(w.dev), head, server=w.server, repo="o/r")

    def _refused(self, w: World, head: str | None) -> str:
        code, lines = self._publish(w, head)
        self.assertEqual(code, 3, lines)
        return lines[0].split("the review that would be accepted: ", 1)[1]

    def _follow(self, w: World, head: str | None, cure: str) -> None:
        """Make the named review through the real `review-start` and `review-end`, ended
        READY, then the same `publish` must publish."""
        for command in re.findall(r"`((?:review-start|git) [^`]*)`", cure):
            argv = command.split()
            if argv[0] == "git":
                hgit(w.dev, *argv[1:])
                continue
            started = self._state(w, *argv)
            self.assertEqual(started.returncode, 0, started.stdout)
            rid = re.search(r"^review ([0-9a-f]{16}) ", started.stdout, re.M).group(1)
            ended = self._state(w, "review-end", rid, "READY", "--reviewer", "native")
            self.assertEqual(ended.returncode, 0, ended.stdout)
        code, lines = self._publish(w, head)
        self.assertEqual(code, 0, lines)

    @staticmethod
    def _here(w: World) -> None:
        # Receipts the real `review-end` writes state this machine's real identifier.
        w.machines[w.dev] = vv.read_machine_id()

    def test_a_continued_needs_fix_is_answered(self):
        """A NEEDS_FIX that a delta or a re-read continues is answered, whatever that review
        ended: after the course F (NEEDS_FIX), D1 (delta, NEEDS_FIX), D2 (delta, READY), a
        later commit's cure is the delta from the nearest covered commit, not a delta that
        continues F and shows B's and C's changes again; the re-read shape alike (the read
        of f98686f, R1; landing-v2.md section 4, the cure bullet)."""

        def settled_by_deltas(w: World):
            self._here(w)
            a = w.change(w.base, "A", {"f": "v1"})
            first = w.review(a, "NEEDS_FIX")
            b = w.change(a, "B", {"f": "v2"})
            second = w.review(b, "NEEDS_FIX", after=first)
            c = w.change(b, "C", {"f": "v3"})
            w.review(c, after=second)
            w.send(c, branch="feat")
            self.assertEqual(self._publish(w, c)[0], 0)
            e = w.change(c, "E", {"g": "later"})
            w.send(e, branch="feat")
            cure = self._refused(w, e)
            self.assertEqual(cure, f"`review-start --delta --from {c} --commit {e}` "
                                   "(the nearest covered commit under it)")
            self._follow(w, e, cure)

        def settled_after_a_reread(w: World):
            self._here(w)
            a = w.change(w.base, "A", {"f": "v1"})
            first = w.review(a, "NEEDS_FIX")
            reread = w.review(a, "NEEDS_FIX", after=first, reread=True)
            b = w.change(a, "B", {"f": "v2"})
            w.review(b, after=reread)
            w.send(b, branch="feat")
            self.assertEqual(self._publish(w, b)[0], 0)
            e = w.change(b, "E", {"g": "later"})
            w.send(e, branch="feat")
            cure = self._refused(w, e)
            self.assertEqual(cure, f"`review-start --delta --from {b} --commit {e}` "
                                   "(the nearest covered commit under it)")
            self._follow(w, e, cure)

        for flow in (settled_by_deltas, settled_after_a_reread):
            with self.subTest(flow.__name__):
                _run_world(flow)

    def test_the_cure_names_the_commit_on_a_changed_checkout(self):
        """`publish` without a commit on a checkout with an uncommitted edit: the cure names
        `--commit <H>`, so the review reads H and not the working tree, and made as named
        the same `publish` publishes (the read of f98686f, R2; INTERFACE "The cure holds")."""

        def flow(w: World):
            self._here(w)
            a = w.change(w.base, "A", {"f": "v1"})
            w.send(a, branch="feat")
            w.work_at(a)
            (w.dev / "f").write_text("edited-not-committed\n")
            cure = self._refused(w, None)
            self.assertEqual(cure, f"`review-start --full --commit {a}`")
            self._follow(w, None, cure)

        _run_world(flow)

    def test_no_review_is_named_for_a_commit_no_branch_heads(self):
        """A refused commit that is no branch's head (under a branch's head, or a fork's
        head) gets no review named, since no review makes it publishable, and the refusal
        says why; when that read fails, nothing is named and the answer is unread (the read
        of f98686f, R3; INTERFACE "The cure holds"; landing-v2.md section 4)."""
        no_review = ("no review would be accepted here (not the head of a branch of R: push the "
                     "branch to R, then `publish` again)")

        def under_a_branch_head(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            b = w.change(a, "B", {"g": "v2"})
            w.send(b, branch="feat")
            code, lines = self._publish(w, a)
            self.assertEqual(code, 3, lines)
            self.assertTrue(lines[0].endswith(no_review), lines[0])
            self.assertNotIn("review-start", lines[0])

        def a_forks_head(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            w.send(a)
            w.server.add_pull(a, fork=True)
            code, lines = self._publish(w, a)
            self.assertEqual(code, 3, lines)
            self.assertTrue(lines[0].endswith(no_review), lines[0])

        def the_read_fails(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            w.send(a, branch="feat")

            def unread(_commit):
                raise HarnessUnread("branches-where-head 502")

            w.server.branch_heads = unread
            code, lines = self._publish(w, a)
            self.assertEqual(code, 2, lines)
            self.assertIn("whether it is the head of a branch of R could not be read", lines[0])
            self.assertNotIn("review-start", lines[0])
            self.assertEqual(w.server.newest(a), {})

        for flow in (under_a_branch_head, a_forks_head, the_read_fails):
            with self.subTest(flow.__name__):
                _run_world(flow)

    def test_a_tracking_ref_on_another_branch_is_told_set_head(self):
        """A clone whose `origin/HEAD` names another branch than GitHub's default (a renamed
        default branch, which a fetch does not move) is told `git remote set-head origin
        --auto` before the review, as one that tracks no main is; made as named, the same
        `publish` publishes (the read of f98686f, doubt 3; landing-v2.md section 4, the cure
        bullet)."""

        def flow(w: World):
            self._here(w)
            m = w.on_main({"m": "main-m"})
            # The default branch was `old` when this clone was made; GitHub's is `main` now.
            hgit(w.dev, "update-ref", "refs/remotes/origin/old", w.base)
            hgit(w.dev, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/old")
            head = w.change(m, "H", {"f": "feature"})
            w.send(head, branch="feat")
            cure = self._refused(w, head)
            self.assertEqual(
                cure,
                "`git fetch origin`, `git remote set-head origin --auto`, then "
                f"`review-start --full --commit {head}` "
                "(this clone's origin/HEAD names branch old, GitHub's default branch is main)")
            self._follow(w, head, cure)

        _run_world(flow)

    def test_several_merge_bases_name_no_review(self):
        """A head with several merge bases against the default branch is refused at step 2,
        before any review is asked about: the refusal carries the server's count and the
        clone's and names no review, and nothing is posted, whichever base the server names.
        Merged with the default branch again, as the refusal says, the head has one base:
        `publish` then names the review it needs, and made, it publishes (INTERFACE section 1,
        no success the gate can never take; landing-v2.md section 5 step 2)."""

        def flow(w: World):
            self._here(w)
            x = w.on_main({"x": "x1"})
            y = w.change(w.base, "Y", {"y": "y1"})
            w.send(y, branch="y")
            _merge_back(w, y)  # main takes Y while the topic takes main's X: a criss-cross
            # The topic's own change on top: merged again, it still has something to review.
            head = w.change(w.clean(y, x, "topic merge"), "T", {"t": "t1"})
            w.send(head, branch="feat")
            bases = hgit(w.remote, "merge-base", "--all", w.server.tip, head).split()
            self.assertEqual(sorted(bases), sorted([x, y]))
            ahead = len(_reach(w.remote, head) - _reach(w.remote, w.server.tip))
            local = {len(_reach(w.dev, head) - _reach(w.dev, base)) for base in bases}
            self.assertEqual(len(local), 1)  # the same from either base
            code, lines = self._publish(w, head)
            self.assertEqual(code, 3, lines)
            self.assertNotIn("review-start", "\n".join(lines))
            numbers = re.findall(r"\b\d+\b", re.sub(r"\b[0-9a-f]{12,}\b", "", lines[0]))
            self.assertEqual(sorted(map(int, numbers)), sorted([*local, ahead]))
            self.assertEqual(w.server.newest(head), {})
            again = w.clean(head, w.track(), "merge main again")
            w.send(again, branch="feat")
            self._follow(w, again, self._refused(w, again))

        for seed in (0, 1):  # the server names either base
            with self.subTest(seed=seed):
                _run_world(flow, seed=seed)

    def test_commit_dates_out_of_order_count_exactly(self):
        """A head with one merge base is counted exactly although commit dates are out of
        order: git's limited walk `B..H` stops by date, and where an imported history's
        commits are dated after the commits made on them it takes ancestors of B for new
        ones (the builder's demonstration of 2026-12-14: 14 against 12). Against a server
        that counts exactly the head was refused as one with several merge bases; reviewed,
        it publishes (landing-v2.md section 5 step 2)."""

        def dated(repo, subject, tree, parents, date):
            env = {**os.environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
            return hgit(repo, "commit-tree", tree, *[a for p in parents for a in ("-p", p)], "-m", subject, env=env)

        def flow(w: World):
            self._here(w)
            r, tip = w.remote, w.server.tip
            # An imported history, R and Y, dated after the commits main makes on it.
            root = dated(r, "R", hedit(r, w.base, {"imp": "r1"}), [], "2026-11-01T00:00:00Z")
            y = dated(r, "Y", hedit(r, root, {"imp": "y1"}), [root], "2026-12-01T00:00:00Z")
            line = dated(r, "M", hedit(r, tip, {"imp": "y1"}), [tip, y], "2026-01-31T00:00:00Z")
            for i in range(1, 9):  # longer than git's limited walk looks past its last new commit (5)
                line = dated(r, f"Z{i}", hedit(r, line, {"z": f"z{i}"}), [line], f"2026-02-01T00:{i:02d}:00Z")
            o = line
            d = dated(r, "D", hedit(r, o, {"d": "d1"}), [o], "2026-04-01T00:00:00Z")
            hgit(r, "update-ref", "refs/heads/" + w.server.branch, d, tip)
            w.track()
            f = dated(w.dev, "F", hedit(w.dev, o, {"f": "f1"}), [o], "2026-06-01T00:00:00Z")
            s1 = dated(w.dev, "S1", hedit(w.dev, y, {"s": "s1"}), [y], "2026-05-01T00:00:00Z")
            merged, conflicts = hmerge(w.dev, f, s1)
            self.assertFalse(conflicts)
            head = dated(w.dev, "H", merged, [f, s1], "2026-07-01T00:00:00Z")
            w.send(head, branch="feat")
            self.assertEqual(hgit(r, "merge-base", "--all", d, head).split(), [o])
            exact = len(_reach(w.dev, head) - _reach(w.dev, o))
            self.assertNotEqual(int(hgit(w.dev, "rev-list", "--count", f"{o}..{head}")), exact)
            compare = w.server.compare

            def counted_exactly(branch, commit):  # whether GitHub's count is: landing-v2.md section 14
                return {**compare(branch, commit), "ahead_by": len(_reach(r, commit) - _reach(r, branch))}

            w.server.compare = counted_exactly
            self._follow(w, head, f"`review-start --full --commit {head}`")

        _run_world(flow)

    def test_refusal_names_the_cure(self):
        """F7: publish's refusal names the review that would be accepted, from what the rule
        found: a delta from the nearest covered commit under the head; else a full review,
        after `git fetch origin` only when the base a full review takes in this clone is not
        the server's (§4, "A refusal names the cure")."""

        def refused(w, head):
            w.send(head, branch="topic")
            answer = vs.publish(str(w.dev), head, w.server, machine="desktop")
            self.assertEqual(answer["outcome"], "refused", answer)
            return answer["reason"]

        def a_chain_below_a_covered_merge(w: World):
            a = w.change(w.base, "A", {"f": "v1"})
            full = w.review(a)
            tip = w.on_main({"m": "main-m"})
            merge = w.clean(a, tip)
            fix = w.change(merge, "fix", {"f": "v2"})
            w.review(fix, after=full)  # the plain delta: it continues the review from before the merge
            reason = refused(w, fix)
            self.assertTrue(reason.endswith(
                f"the review that would be accepted: `review-start --delta --from {merge} --commit {fix}` "
                "(the nearest covered commit under it)"), reason)

        def an_uncovered_head(w: World):
            head = w.change(w.base, "H", {"f": "unread"})
            reason = refused(w, head)
            self.assertTrue(reason.endswith(
                f"the review that would be accepted: `review-start --full --commit {head}`"), reason)

        def a_behind_clone(w: World):
            # History A of the first read: main moves L -> M; the feature is built on M in a
            # clone whose origin/main still names L, and its full review starts from L.
            m = w.on_main({"m": "main-m"}, track=False)
            hgit(w.dev, "fetch", "-q", "--refmap=", "origin", "main:refs/heads/upstream")
            head = w.change(m, "H", {"f": "feature"})
            w.review(head)
            reason = refused(w, head)
            self.assertTrue(reason.endswith(
                f"the review that would be accepted: `git fetch origin`, then `review-start --full --commit {head}` "
                f"(this clone's origin/HEAD gives base {w.base[:12]}, the server's is {m[:12]})"), reason)

        for flow in (a_chain_below_a_covered_merge, an_uncovered_head, a_behind_clone):
            with self.subTest(flow.__name__):
                _run_world(flow)

    def test_the_named_review_makes_the_same_publish_publish(self):
        """D2 and D3 of the delta read: the cure is the cheapest review the rule accepts (an
        open NEEDS_FIX's delta, the integration review of an edited merge, a delta from the
        nearest covered commit, a full review), it names `--commit <H>`, and following it
        through the real `review-start` and `review-end`
        makes the same `publish` publish (§4 "A refusal names the cure", INTERFACE "The cure
        holds")."""
        state, publish, refused, follow, here = (
            self._state, self._publish, self._refused, self._follow, self._here)

        def a_fetched_head_not_checked_out(w: World):
            here(w)
            head = w.change(w.base, "H", {"f": "pr-head"})
            w.send(head, branch="their-branch")
            cure = refused(w, head)
            self.assertEqual(cure, f"`review-start --full --commit {head}`")
            follow(w, head, cure)

        def an_open_needs_fix_after_its_fix(w: World):
            here(w)
            a = w.change(w.base, "A", {"f": "v1"})
            full = w.review(a, "NEEDS_FIX")
            b = w.change(a, "B", {"f": "v2"})
            w.send(b, branch="feat")
            cure = refused(w, b)
            self.assertEqual(
                cure, f"`review-start --delta {full} --commit {b}` (it continues review {full}, which ended NEEDS_FIX)")
            follow(w, b, cure)

        def an_edited_merge_of_main(w: World):
            here(w)
            a = w.change(w.base, "A", {"f": "v1"})
            w.review(a)
            tip = w.on_main({"m": "main-m"})
            clean = w.clean(a, tip)
            merge = hcommit(w.dev, "merge edited", hedit(w.dev, clean, {"g": "hand-edit"}), a, tip)
            w.send(merge, branch="feat")
            cure = refused(w, merge)
            self.assertEqual(
                cure, f"`review-start --integration --commit {merge}` (git's own merge of its parents differs from it)")
            follow(w, merge, cure)

        def a_rebase_takes_a_full_review(w: World):
            here(w)
            a = w.change(w.base, "A", {"f": "v1"})
            w.review(a)
            tip = w.on_main({"m": "main-m"})
            # The same change made again on the moved main: a rebase after its review.
            moved = w.change(tip, "A rebased", {"f": "v1-onto-m"})
            w.send(moved, branch="feat")
            cure = refused(w, moved)
            self.assertEqual(cure, f"`review-start --full --commit {moved}`")
            follow(w, moved, cure)

        for flow in (
            a_fetched_head_not_checked_out,
            an_open_needs_fix_after_its_fix,
            an_edited_merge_of_main,
            a_rebase_takes_a_full_review,
        ):
            with self.subTest(flow.__name__):
                _run_world(flow)


class LinkedWorktreeTest(unittest.TestCase):
    def test_publish_in_a_linked_worktree_takes_its_own_head(self):
        """A linked worktree of the clone, its HEAD another commit than the main checkout's:
        `publish` without a commit, run inside it, judges and posts on the worktree's HEAD
        with a review made through the main checkout; `review-start` there reads the
        worktree's tree on the worktree's HEAD. The receipts live in the common directory."""

        def cli(cwd, *args):
            result = subprocess.run([sys.executable, str(HERE.parent / "verify-state.py"), *args],
                                    cwd=cwd, capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout

        def reviewed(cwd, *args):
            rid = re.search(r"^review ([0-9a-f]{16}) ", cli(cwd, "review-start", *args), re.M).group(1)
            cli(w.dev, "review-end", rid, "READY", "--reviewer", "native")  # ended through the main checkout
            return rid

        def flow(world: World):
            nonlocal w
            w = world
            main_head = hgit(w.dev, "rev-parse", "HEAD")
            first = w.change(w.base, "H1", {"f": "worktree-1"})
            tree_dir = w.root / "linked"
            hgit(w.dev, "worktree", "add", "-q", "--detach", str(tree_dir), first)
            w.send(first, branch="linked")

            # A review made through the main checkout, of the worktree's commit.
            reviewed(w.dev, "--full", "--commit", first)
            code, lines = vv.publish_cli(str(tree_dir), None, server=w.server, repo="o/r", machine=None)
            self.assertEqual(code, 0, lines)
            self.assertEqual(w.server.verdict(first), "success")
            self.assertIsNone(w.server.verdict(main_head))

            # review-start inside the worktree: its tree, its HEAD.
            (tree_dir / "f").write_text("worktree-2\n")
            rid = reviewed(tree_dir, "--full")
            request = json.loads((w.dev / ".git" / "verify-reviews" / f"{rid}.json").read_text())
            self.assertEqual(request["head"], first)
            hgit(tree_dir, "commit", "-q", "-am", "H2")
            second = hgit(tree_dir, "rev-parse", "HEAD")
            self.assertEqual(request["tree"], htree(tree_dir, second))
            self.assertNotEqual(request["tree"], htree(w.dev, main_head))
            w.send(second, branch="linked")
            code, lines = vv.publish_cli(str(tree_dir), None, server=w.server, repo="o/r", machine=None)
            self.assertEqual(code, 0, lines)
            self.assertEqual(w.server.verdict(second), "success")

        w = None
        _run_world(flow)


class DepthLimitTest(unittest.TestCase):
    def test_depth_limit_on_one_path_leaves_another_open(self):
        """The reader's doubt on MERGE_DEPTH: a commit first reached at the end of a long run
        of merges, where its answer depends on the limit, is answered again on a shorter
        path. Real depth: a run of MERGE_DEPTH - 2 reviewed integrations under A.

        F has two read routes, M (older) and M2. Through M, P sits two merges deeper than
        through M2; at that depth A is past the limit, so C falls to its rule-3 refusal.
        Through M2 everything is within the limit and F is covered."""

        def build(w: World):
            seconds = iter(range(10_000))

            def at_next_second():
                # The rule reads ancestors oldest first; the dates put M before M2.
                os.environ["GIT_COMMITTER_DATE"] = f"@{981_173_106 + next(seconds)} +0000"

            def change(parent, subject, *others):
                at_next_second()
                return w.change(parent, subject, {subject: f"token-{subject}"}, *others)

            r = change(w.base, "R")
            covering = w.review(r)
            below = r
            for level in range(vv.MERGE_DEPTH - 2):
                below = change(below, f"T{level}", w.base)
                w.review(below, integration=covering)
            a = below
            q = change(a, "Q")
            w.review(q)
            c = change(q, "C", w.base)  # differs from the clean merge, no integration review
            w.review(c, start=a)
            p = change(c, "P", w.base)
            w.review(p, integration=covering)
            m = change(change(p, "M1", w.base), "M", w.base)
            m2 = change(p, "M2", w.base)
            w.review(m2, integration=covering)
            f = change(m, "F", m2)
            w.review(f, start=m)
            w.review(f, start=m2)
            cov = vs.covers(str(w.dev), f, w.base, machine="desktop")
            self.assertTrue(cov["covered"], cov["reason"])

        _run_world(build)

    def test_a_withdrawal_says_where_ways_went_unjudged(self):
        """`withdraw` takes every review of every way, and a way below MERGE_DEPTH merges is
        not judged: H, read in full, sits on MERGE_DEPTH + 1 reviewed integrations of L into
        R's work. The withdrawal takes H's full review, and its answer says that ways at L
        were not all judged and why, where a later `publish` could still find one."""

        def build(w: World):
            r = w.change(w.base, "R", {"R": "depth-r"})
            covering = w.review(r)
            below = r
            for level in range(vv.MERGE_DEPTH + 1):
                below = w.change(below, f"T{level}", {f"T{level}": f"depth-{level}"}, w.base)
                w.review(below, integration=covering)
            h = below
            full = w.review(h)
            # The rule's own calls: the harness's judgement of a withdrawal searches every
            # set of marks, which does not end on a world this deep.
            w.send(h)
            w.server.add_pull(h)
            published = vs.publish(str(w.dev), h, w.server, machine="desktop")
            self.assertEqual(published["outcome"], "published", published["reason"])
            answer = vs.withdraw(str(w.dev), h, "the read was wrong", w.server, machine="desktop")
            self.assertEqual((answer["outcome"], answer["marked"]), ("withdrawn", [full]), answer["reason"])
            self.assertIn(f"ways at base {w.base[:12]} were not all judged", answer["reason"])
            self.assertIn(f"merge recursion exceeded MERGE_DEPTH ({vv.MERGE_DEPTH})", answer["reason"])

        _run_world(build)


if __name__ == "__main__":
    unittest.main()
