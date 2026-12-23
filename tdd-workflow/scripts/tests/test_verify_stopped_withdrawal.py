"""The stopped withdrawal made fail-safe (stopped-withdrawal-decision.md; landing-v2.md §4,
the bound, and §8, "When it stops: a hold"; INTERFACE section 1, *Held*): the bound of rules
2 and 3 is a property of the commit and its base, and a `withdraw` that a question of its
judgement goes unanswered in holds every review of its clone until the same withdrawal runs
whole. Real git in scratch worlds under /tmp and the property suite's server model, never
GitHub."""
from __future__ import annotations

import errno
import hashlib
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from logic_only import logic_only  # noqa: E402
from test_verify_publish import _run_world, vs, vv  # noqa: E402
from world import World, commit as hcommit, edit as hedit  # noqa: E402
from server import blobs as hblobs, git as hgit, merge as hmerge, tree as htree  # noqa: E402

SCRIPT = HERE.parent / "verify-state.py"
REASON = "the read was wrong"


def _dated(w: World):
    """Each call dates the next commits one second after the last, as commits are dated."""
    seconds = iter(range(1, 100_000))

    def at_next_second():
        os.environ["GIT_COMMITTER_DATE"] = f"@{981_173_106 + next(seconds)} +0000"

    return at_next_second


def _publish(w: World, head: str, repo: Path | None = None) -> dict:
    """The rule's own `publish`: the harness's judgement of a call searches every set of
    marks, which does not end on a world this deep, and knows no hold."""
    w.send(head, repo)
    w.server.add_pull(head)
    return vs.publish(str(repo or w.dev), head, w.server, machine="desktop")


def _withdraw(w: World, head: str, repo: Path | None = None) -> dict:
    return vs.withdraw(str(repo or w.dev), head, REASON, w.server, machine="desktop")


def _covers(w: World, head: str, base: str | None = None) -> dict:
    return vs.covers(str(w.dev), head, base or w.base, machine="desktop")


def _reviews(w: World, repo: Path | None = None) -> Path:
    return vv.GitPort.common_git_dir(str(repo or w.dev)) / "verify-reviews"


def _marks(w: World) -> set[str]:
    return {p.name[: -len(".withdrawn.json")] for p in _reviews(w).glob("*.withdrawn.json")}


def _hold(w: World, commit: str, repo: Path | None = None) -> dict | None:
    path = _reviews(w, repo) / f"{commit}.hold.json"
    return json.loads(path.read_text()) if path.exists() else None


def _hold_url(w: World, hold: dict) -> str:
    """The `target_url` every `pending` of a hold carries, wherever it was posted: its commit
    and its place, the first 16 hex digits of the SHA-256 of the hold file's id, its origin's
    machine label and its origin's git directory, one per line, as bytes (INTERFACE.md
    section 4)."""
    origin = hold["origin"]
    lines = (hold["id"].encode("utf-8"), origin["machine"].encode("utf-8"), os.fsencode(origin["git_dir"]))
    place = hashlib.sha256(b"\n".join(lines)).hexdigest()[:16]
    return f"https://github.com/{w.server.full_name()}/commit/{hold['commit']}#verify-hold-{place}"


def _origin(repo: Path, machine: str = "desktop") -> dict:
    """A clone's origin as a receipt names it: the machine label and the real path of its
    common git directory."""
    return {"machine": machine, "git_dir": os.path.realpath(str(vv.GitPort.common_git_dir(str(repo))))}


def _base_now(w: World, head: str) -> str | None:
    bases = hgit(w.remote, "merge-base", "--all", w.server.tip, head).split()
    return bases[0] if len(bases) == 1 else None


def one_mark_at_a_time(test: unittest.TestCase, w: World, repo: Path, head: str, taken) -> None:
    """After `withdraw X`, for each review r it took, `covers(X)` with only r marked is not
    covered or names only reviews it took: the single-mark form of "depends" (the decision
    of 12-14, statement 2; stopped-withdrawal-decision.md section 5)."""
    base = _base_now(w, head)
    common_dir = vv.GitPort.common_git_dir(str(repo))
    reviews = common_dir / "verify-reviews"
    if base is None or not taken or not reviews.is_dir():
        return
    machine = w.place(repo)[0]
    saved = {p: p.read_bytes() for p in [*reviews.glob("*.withdrawn.json"), *reviews.glob("*.hold.json")]}
    for path in saved:
        path.unlink()
    try:
        with vv._Sandbox(common_dir) as sandbox:
            for rid in taken:
                mark = reviews / f"{rid}.withdrawn.json"
                mark.write_text(json.dumps({"id": rid, "reason": "one mark", "at": "-", "commit": head}))
                try:
                    cov = vv._evaluate_covers(sandbox, vv._load_receipts(common_dir, machine=machine), head, base)
                finally:
                    mark.unlink()
                test.assertTrue(
                    not cov.covered or set(cov.receipts) <= set(taken),
                    f"{head[:12]} with only {rid} marked is covered on reviews not taken: "
                    f"{sorted(set(cov.receipts) - set(taken))} ({cov.reason})",
                )
    finally:
        for path, data in saved.items():
            path.write_bytes(data)


def publish_named_is_taken(test: unittest.TestCase, w: World, repo: Path, head: str, marked) -> None:
    """A `withdraw X` after a `publish X` that published in that clone marks at least the
    reviews `publish` named (stopped-withdrawal-decision.md section 5)."""
    for entry in w.outcomes:
        if entry[:4] == ("publish", repo.name, head, "published"):
            test.assertLessEqual(set(entry[6]), set(marked), f"publish of {head[:12]} named {entry[6]}")


def checked_withdraw(test: unittest.TestCase):
    """`World.withdraw` with the two properties held after each whole withdrawal: the oracle
    cannot see the bound, so a success the route counter gave is true to it."""
    original = World.withdraw

    def withdraw(w: World, head, *, repo=None):
        answer = original(w, head, repo=repo)
        if answer["outcome"] == "withdrawn":
            door = w.door(repo or w.dev)
            publish_named_is_taken(test, w, door, head, answer["marked"])
            one_mark_at_a_time(test, w, door, head, answer["marked"])
        return answer

    return withdraw


@logic_only("the bound counts the merges of a history git has answered: a count, the same on every system")
class DepthIsTheQuestionsTest(unittest.TestCase):
    """Rules 2 and 3 are tried for a commit only when at most MERGE_DEPTH of the commits
    between its base and it have two parents: a property of the commit and its base, never
    of the route by which `covers` came to them, so a commit at a base has one answer and it
    is always remembered (landing-v2.md §4). Each world has more reviews than the oracle's
    search takes, so the rule's own calls run, and the two properties hold its answers."""

    def _two_routes(self, w: World, levels: int):
        """`dp-two-routes`: R read in full; A on `levels` reviewed merges above R; Q on A read
        in full; C merges main into Q, with a delta from A's tree and an integration review;
        P merges main into C; F has two parents, M (two merges above P, walked first) and M2
        (one merge above P), with a delta from each."""
        at = _dated(w)

        def change(parent, subject, *others):
            at()
            return w.change(parent, subject, {subject: f"dp-{subject}"}, *others)

        r = change(w.base, "R")
        covering = w.review(r)
        below = r
        for level in range(levels):
            below = change(below, f"T{level}", w.base)
            w.review(below, integration=covering)
        a = below
        q = change(a, "Q")
        w.review(q)
        c = change(q, "C", w.base)
        w.review(c, start=a)
        w.review(c, integration=covering)
        p = change(c, "P", w.base)
        w.review(p, integration=covering)
        m = change(change(p, "M1", w.base), "M", w.base)
        m2 = change(p, "M2", w.base)
        w.review(m2, integration=covering)
        f = change(m, "F", m2)
        w.review(f, start=m)
        w.review(f, start=m2)
        return c, f

    def _published_then_withdrawn(self, w: World, head: str) -> tuple[dict, dict]:
        published = _publish(w, head)
        answer = _withdraw(w, head)
        if published["outcome"] == "published":
            self.assertLessEqual(set(published["receipts"]), set(answer["marked"]), "what publish named is taken")
        one_mark_at_a_time(self, w, w.dev, head, answer["marked"])
        return published, answer

    def test_two_routes_over_the_bound(self):
        """`dp-two-routes`: F has MERGE_DEPTH + 4 merges under it, so `covers(F)` is refused
        with the count; C, under the bound, is covered. Through `ce4f598` the bound counted
        merges along the route: `covers(F)` was covered through M2, and `withdraw F` left 64
        reviews `covers(F)` could use (`depth-by-route`)."""

        def build(w: World):
            c, f = self._two_routes(w, vv.MERGE_DEPTH - 2)
            cov = _covers(w, f)
            self.assertFalse(cov["covered"], cov["receipts"])
            self.assertIn(f"{vv.MERGE_DEPTH + 4} merges between base and commit, more than {vv.MERGE_DEPTH}", cov["reason"])
            self.assertTrue(_covers(w, c)["covered"])
            published, answer = self._published_then_withdrawn(w, f)
            self.assertEqual(published["outcome"], "refused", published["reason"])
            self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])

        _run_world(build)

    def test_two_routes_within_the_bound(self):
        """`dp-two-routes-within`, at the bound: F has exactly MERGE_DEPTH merges under it.
        `publish F` publishes, its recursion MERGE_DEPTH deep; `withdraw F` takes every
        review of every way, all but the delta from M (M is covered by no way); `publish C`
        then answers `withdrawn`."""

        def build(w: World):
            c, f = self._two_routes(w, vv.MERGE_DEPTH - 6)
            published, answer = self._published_then_withdrawn(w, f)
            self.assertEqual(published["outcome"], "published", published["reason"])
            self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
            self.assertEqual(len(answer["marked"]), vv.MERGE_DEPTH + 1, answer["reason"])
            again = _publish(w, c)
            self.assertEqual(again["outcome"], "withdrawn", again["reason"])

        _run_world(build)

    def test_a_short_dead_route_first(self):
        """`dp-shallow-first`: a short dead route first (S, no integration review), a long
        live one second (D1, D), to F whose cover needs exactly the depth the short route
        leaves. Over the bound F is refused with the count, and so is F's tree committed again
        on the same parents. Through `ce4f598`, with the depth flag kept on a covered answer,
        `withdraw F` marked none of the reviews `publish F` named (`depth-flag-kept`)."""

        def build(w: World):
            at = _dated(w)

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
            cov = _covers(w, f)
            self.assertFalse(cov["covered"], cov["receipts"])
            self.assertIn(f"{vv.MERGE_DEPTH + 5} merges between base and commit, more than {vv.MERGE_DEPTH}", cov["reason"])
            self._published_then_withdrawn(w, f)
            again = _publish(w, hcommit(w.dev, "F again", htree(w.dev, f), s, d))
            self.assertNotEqual(again["outcome"], "published", again["reason"])

        _run_world(build)

    def test_over_the_bound_a_full_review_alone_covers(self):
        """`dp-over-the-bound`: H, read in full, is the top of MERGE_DEPTH + 1 reviewed
        merges. `withdraw H` takes the full review, answers whole and says nothing of ways
        left unjudged: over the bound rules 2 and 3 are tried for no one. H is then refused
        with the count, and the commit under it, at the bound, publishes on its reviews
        without a RecursionError (Python's default limit, 1,000 frames)."""

        def build(w: World):
            r = w.change(w.base, "R", {"R": "depth-r"})
            covering = w.review(r)
            below = r
            for level in range(vv.MERGE_DEPTH + 1):
                under = below
                below = w.change(below, f"T{level}", {f"T{level}": f"depth-{level}"}, w.base)
                w.review(below, integration=covering)
            h = below
            full = w.review(h)
            published, answer = self._published_then_withdrawn(w, h)
            self.assertEqual(published["outcome"], "published", published["reason"])
            self.assertEqual((answer["outcome"], answer["marked"]), ("withdrawn", [full]), answer["reason"])
            self.assertNotIn("not all judged", answer["reason"])
            self.assertEqual(answer["holds"], [])
            cov = _covers(w, h)
            self.assertFalse(cov["covered"])
            self.assertIn(f"{vv.MERGE_DEPTH + 1} merges between base and commit, more than {vv.MERGE_DEPTH}", cov["reason"])
            self.assertEqual(sys.getrecursionlimit(), 1000)
            beneath = _publish(w, under)
            self.assertEqual(beneath["outcome"], "published", beneath["reason"])
            self.assertEqual(len(beneath["receipts"]), vv.MERGE_DEPTH + 1)

        _run_world(build)


class _Shallow:
    """The builder's shallow world: W on S1 read in full; main moves to S2; A, the clean
    merge of S2 into W; H on A read as a delta from A's tree and in full, and published; G,
    H's tree committed again on A, published and kept. Then the clone is cut at S1, as
    `git clone --depth` leaves it: L's commit is gone, and git reads S1 as having no parent.
    `dated`: commits dated in order, as commits are; without, one date, with which git's
    ancestry check of the base reads past the clone's edge. `beside`: J, H's tree committed
    on X, the clean merge of S2 into V (V on S1 read in full), read as a delta from X's tree
    and published: covered by `full(H)` and by a way no way to H takes."""

    def __init__(self, test: unittest.TestCase, w: World, *, dated: bool = True, published_a: bool = False,
                 sibling: bool = False, beside: bool = False):
        at = _dated(w) if dated else (lambda: None)
        self.w = w
        at()
        self.first = w.on_main({"first": "sh-first"})
        at()
        self.work = w.change(self.first, "W", {"work": "sh-w"})
        self.rw = w.review(self.work)
        at()
        self.base = w.on_main({"second": "sh-second"})
        at()
        self.a = w.clean(self.work, self.base, "merge main")
        if published_a:
            test.assertEqual(_publish(w, self.a)["outcome"], "published")
        at()
        self.h = w.change(self.a, "H", {"more": "sh-h"})
        self.dh = w.review(self.h, start=self.a)
        self.rh = w.review(self.h)
        test.assertEqual(_publish(w, self.h)["outcome"], "published")
        at()
        self.g = hcommit(w.dev, "G", htree(w.dev, self.h), self.a)
        test.assertEqual(_publish(w, self.g)["outcome"], "published")
        self.j = self.rv = self.dj = None
        if beside:
            at()
            v = w.change(self.first, "V", {"beside": "sh-v"})
            self.rv = w.review(v)
            at()
            x = w.clean(v, self.base, "merge main")
            at()
            self.j = hcommit(w.dev, "J", htree(w.dev, self.h), x)
            self.dj = w.review(self.j, start=x)
            test.assertEqual(_publish(w, self.j)["outcome"], "published")
        self.x = self.rx = None
        if sibling:
            at()
            self.x = w.change(self.base, "X", {"sibling": "sh-x"})
            self.rx = w.review(self.x)
            test.assertEqual(_publish(w, self.x)["outcome"], "published")
        hgit(w.dev, "update-ref", "refs/heads/" + w.server.branch, self.base)
        for name, head in (("work", self.h), ("work-g", self.g), ("work-a", self.a), ("work-x", self.x),
                           ("work-j", self.j)):
            if head:
                hgit(w.dev, "update-ref", f"refs/heads/{name}", head)
        (w.dev / ".git" / "shallow").write_text(self.first + "\n")
        hgit(w.dev, "reflog", "expire", "--expire=now", "--all")
        hgit(w.dev, "gc", "-q", "--prune=now")
        missing = subprocess.run(["git", "-C", str(w.dev), "cat-file", "-e", w.base], capture_output=True)
        test.assertNotEqual(missing.returncode, 0, "L is still in the clone")
        self.reviews = sorted(r for r in (self.rw, self.dh, self.rh, self.rx, self.rv, self.dj) if r)

    def unshallow(self) -> None:
        hgit(self.w.dev, "fetch", "-q", "--unshallow", "origin")


class StoppedWithdrawalTest(unittest.TestCase):
    """A `withdraw` stops when a question its judgement needs goes unanswered. It writes a
    hold on every review of the clone before any mark, answers `incomplete`, and while the
    hold stands a held review is read as a marked one, with `pending` where a mark has
    `failure`; only a whole `withdraw` of the same commit in that clone removes it, after its
    last mark (landing-v2.md §8, "When it stops: a hold"; INTERFACE section 1, *Held*)."""

    def test_shallow_then_whole(self):
        """`mo-shallow-then-whole`. Stopped: `incomplete`, a hold on the three reviews,
        `full(H)` marked, `pending` on G. Stopped again, the hold stands as written; another
        commit's whole withdrawal leaves it. With the history back, H's tree on A again (H2)
        answers `held`, and so does W's tree on S1 again (W2, on `full(W)`, which no way to
        H's tree ends on: `hold-on-the-judged-part`). The same `withdraw H` then marks the
        three and removes the hold, and both answer `withdrawn`. Through `ce4f598` the call
        wrote a note and no hold, and H2 published on two reviews the whole call takes
        (`stop-says-only`)."""

        def build(w: World):
            s = _Shallow(self, w)
            stopped = _withdraw(w, s.h)
            self.assertEqual((stopped["outcome"], stopped["marked"]), ("incomplete", [s.rh]), stopped["reason"])
            self.assertEqual((stopped["failed"], stopped["pending"]), ([s.h], [s.g]))
            hold = _hold(w, s.h)
            self.assertIsNotNone(hold, "a stopped call holds the clone's reviews")
            self.assertEqual((hold["commit"], hold["reason"], hold["reviews"]), (s.h, REASON, s.reviews))
            self.assertTrue(hold["unanswered"] and hold["at"])
            self.assertEqual(
                stopped["holds"],
                [{"commit": s.h, "reason": REASON, "reviews": s.reviews, "cure": vv.hold_cure(s.h)}],
            )
            self.assertIn(vv.hold_cure(s.h), stopped["reason"])

            again = _withdraw(w, s.h)
            self.assertEqual(again["outcome"], "incomplete", again["reason"])
            self.assertEqual(_hold(w, s.h), hold, "a stopped rerun leaves the hold as written")

            s.unshallow()
            other = _withdraw(w, s.base)
            self.assertEqual(other["outcome"], "withdrawn", other["reason"])
            self.assertEqual(_hold(w, s.h), hold, "another commit's whole withdrawal leaves the hold")

            h2 = hcommit(w.dev, "H2", htree(w.dev, s.h), s.a)
            w2 = hcommit(w.dev, "W2", htree(w.dev, s.work), s.first)
            for head in (h2, w2):
                answer = _publish(w, head)
                self.assertEqual(answer["outcome"], "held", answer["reason"])
                self.assertIn(vv.hold_cure(s.h), answer["reason"])
                self.assertNotEqual(w.server.verdict(head), "success")

            whole = _withdraw(w, s.h)
            self.assertEqual(whole["outcome"], "withdrawn", whole["reason"])
            self.assertEqual(set(whole["marked"]), {s.rh, s.rw, s.dh})
            self.assertIsNone(_hold(w, s.h), "a whole call removes its hold after its last mark")
            self.assertEqual(whole["holds"], [])
            self.assertEqual(_marks(w), {s.rh, s.rw, s.dh})
            for head in (h2, w2):
                answer = _publish(w, head)
                self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])

        _run_world(build)

    def test_nothing_judged(self):
        """`mo-nothing-judged`, one commit date: git's ancestry check of the base H's success
        names reads past the clone's edge, so nothing is judged. The answer is `incomplete`,
        never `withdrawn`, and says nothing of the base being "not an ancestor" (it is); G,
        which the clone holds and cannot judge, gets `pending`; H2 answers `held` once the
        history is back. Through `ce4f598` the call answered `withdrawn` with nothing marked
        and H2 published on `full(H)` (`stop-answers-withdrawn`, `unanswered-reads-as-no`)."""

        def build(w: World):
            s = _Shallow(self, w, dated=False)
            stopped = _withdraw(w, s.h)
            self.assertEqual((stopped["outcome"], stopped["marked"]), ("incomplete", []), stopped["reason"])
            self.assertNotIn("not an ancestor", stopped["reason"])
            self.assertEqual(_hold(w, s.h)["reviews"], s.reviews)
            self.assertEqual(stopped["pending"], [s.g])
            self.assertEqual(w.server.newest(s.g)["state"], "pending")
            self.assertEqual(w.server.newest(s.g)["description"], vv._pending_description(s.h))
            s.unshallow()
            h2 = hcommit(w.dev, "H2", htree(w.dev, s.h), s.a)
            answer = _publish(w, h2)
            self.assertEqual(answer["outcome"], "held", answer["reason"])

        _run_world(build)

    def test_a_held_sibling_is_released(self):
        """`mo-sibling-released`: X, an unrelated head green on its own full review, gets
        `pending` from the stopped call, whose description names the withdrawal and the
        cure. While the hold stands, a head on a review made after the stop publishes, and
        its answer and `review-start`'s name the hold. After the completing withdrawal lists
        X, one `publish X` makes it green again, with no new commit and no review
        (`held-heads-failed`: a `failure` there would be final)."""

        def build(w: World):
            s = _Shallow(self, w, sibling=True)
            stopped = _withdraw(w, s.h)
            self.assertEqual(stopped["outcome"], "incomplete", stopped["reason"])
            self.assertIn(s.x, stopped["pending"])
            self.assertNotIn(s.x, stopped["failed"])
            newest = w.server.newest(s.x)
            self.assertEqual((newest["state"], newest["description"]), ("pending", vv._pending_description(s.h)))
            self.assertEqual(len(newest["description"]), 103)

            s.unshallow()
            after = w.change(s.base, "Y", {"after": "sh-y"})
            w.review(after)
            published = _publish(w, after)
            self.assertEqual(published["outcome"], "published", published["reason"])
            self.assertEqual([h["commit"] for h in published["holds"]], [s.h])
            self.assertEqual(published["holds"][0]["reviews"], s.reviews)
            self.assertEqual(published["holds"][0]["cure"], vv.hold_cure(s.h))
            started = subprocess.run(
                [sys.executable, str(SCRIPT), "review-start", "--full", "--commit", after],
                cwd=w.dev, capture_output=True, text=True,
            )
            head_line = started.stdout.splitlines()[0]
            self.assertTrue(head_line.startswith(f"hold: the withdrawal of {s.h} is not complete"), started.stdout)
            self.assertIn(", ".join(s.reviews), head_line)
            self.assertIn(vv.hold_cure(s.h), head_line)

            whole = _withdraw(w, s.h)
            self.assertEqual(whole["outcome"], "withdrawn", whole["reason"])
            self.assertIn(s.x, whole["republish"])
            again = _publish(w, s.x)
            self.assertEqual(again["outcome"], "published", again["reason"])
            self.assertEqual(w.server.verdict(s.x), "success")

        _run_world(build)

    def test_a_head_covered_through_what_was_not_walked_is_held_up(self):
        """*Held* (ii) and (iii): at the stop, J is not covered with `full(H)` marked, but a
        way through X, which the cut clone cannot walk, may cover it: it gets `pending`,
        never `failure`. The completing withdrawal takes no review of that way and lists J,
        and one `publish J` makes it green again."""

        def build(w: World):
            s = _Shallow(self, w, beside=True)
            stopped = _withdraw(w, s.h)
            self.assertEqual((stopped["outcome"], stopped["marked"]), ("incomplete", [s.rh]), stopped["reason"])
            self.assertIn(s.j, stopped["pending"])
            self.assertNotIn(s.j, stopped["failed"])
            self.assertEqual(w.server.verdict(s.j), "pending")
            s.unshallow()
            whole = _withdraw(w, s.h)
            self.assertEqual(whole["outcome"], "withdrawn", whole["reason"])
            self.assertEqual(set(whole["marked"]), {s.rh, s.rw, s.dh})
            self.assertEqual(whole["republish"], [s.j])
            again = _publish(w, s.j)
            self.assertEqual(again["outcome"], "published", again["reason"])
            self.assertEqual(set(again["receipts"]), {s.rv, s.dj})

        _run_world(build)

    def test_a_held_up_head_that_needs_a_withdrawn_review_fails(self):
        """*Held* (iii): the whole withdrawal judges G, whose newest is the stop's `pending`,
        as it judges a green head: G needs reviews it took, so it gets `failure`."""

        def build(w: World):
            s = _Shallow(self, w)
            stopped = _withdraw(w, s.h)
            self.assertEqual(stopped["pending"], [s.g])
            s.unshallow()
            whole = _withdraw(w, s.h)
            self.assertEqual(whole["outcome"], "withdrawn", whole["reason"])
            self.assertEqual((whole["failed"], whole["republish"]), ([s.h, s.g], []))
            self.assertEqual(w.server.verdict(s.g), "failure")

        _run_world(build)

    def test_a_held_merge_under_it_is_taken(self):
        """`mo-sibling-taken`: A, the merge under H, green before the cut, cannot be walked
        in the cut clone: it gets `pending`. After the completing withdrawal A's cover needs
        a withdrawn review, and `publish A` answers `withdrawn` (`held-heads-kept`)."""

        def build(w: World):
            s = _Shallow(self, w, published_a=True)
            stopped = _withdraw(w, s.h)
            self.assertEqual(stopped["outcome"], "incomplete", stopped["reason"])
            self.assertIn(s.a, stopped["pending"])
            self.assertEqual(w.server.verdict(s.a), "pending")
            s.unshallow()
            whole = _withdraw(w, s.h)
            self.assertEqual(whole["outcome"], "withdrawn", whole["reason"])
            self.assertNotIn(s.a, whole["republish"])
            answer = _publish(w, s.a)
            self.assertEqual(answer["outcome"], "withdrawn", answer["reason"])
            self.assertNotEqual(w.server.verdict(s.a), "success")

        _run_world(build)

    def test_a_call_cut_in_its_marks(self):
        """`mo-cut`: the process ends at its first mark write (the disk refuses it), once in
        the stopped call and once in the whole one. The hold is written before any mark and
        removed only after the last, so each time it stands, and H's tree on A again (H2)
        answers `held` (`hold-after-marks`, `hold-released-early`)."""

        def build(w: World):
            s = _Shallow(self, w)
            reviews = _reviews(w)

            def cut_at_marks(rids):
                """A directory where the call writes each marker first: the write fails."""
                traps = [reviews / f"{rid}.withdrawn.json.{os.getpid()}.partial" for rid in rids]
                for trap in traps:
                    trap.mkdir()
                with self.assertRaises(IsADirectoryError):
                    _withdraw(w, s.h)
                for trap in traps:
                    trap.rmdir()

            cut_at_marks([s.rh])
            self.assertIsNotNone(_hold(w, s.h), "the hold is written before the marks")
            self.assertEqual(_marks(w), set())
            s.unshallow()
            h2 = hcommit(w.dev, "H2", htree(w.dev, s.h), s.a)
            self.assertEqual(_publish(w, h2)["outcome"], "held")
            cut_at_marks(s.reviews)
            self.assertIsNotNone(_hold(w, s.h), "a whole call removes the hold only after its last mark")
            self.assertEqual(_publish(w, h2)["outcome"], "held")
            whole = _withdraw(w, s.h)
            self.assertEqual(whole["outcome"], "withdrawn", whole["reason"])
            self.assertIsNone(_hold(w, s.h))
            self.assertEqual(_publish(w, h2)["outcome"], "withdrawn")

        _run_world(build)

    def test_the_server_cut_after_the_first_post(self):
        """`mo-server-cut`: the read of the statuses that name the bases fails after the
        first post. The call holds the clone's reviews and answers `unread`; a `publish` of
        H's tree again before the rerun answers `held`; the rerun marks the full review and
        removes the hold (`unread-writes-no-hold`)."""

        def build(w: World):
            h = w.change(w.base, "H", {"work": "sc-h"})
            full = w.review(h)
            self.assertEqual(_publish(w, h)["outcome"], "published")
            w.server.arm("statuses", 1)
            stopped = _withdraw(w, h)
            self.assertEqual((stopped["outcome"], stopped["marked"]), ("unread", []), stopped["reason"])
            self.assertEqual(_hold(w, h)["reviews"], [full])
            h2 = hcommit(w.dev, "H2", htree(w.dev, h), w.base)
            answer = _publish(w, h2)
            self.assertEqual(answer["outcome"], "held", answer["reason"])
            whole = _withdraw(w, h)
            self.assertEqual((whole["outcome"], whole["marked"]), ("withdrawn", [full]), whole["reason"])
            self.assertIsNone(_hold(w, h))
            self.assertEqual(_publish(w, h2)["outcome"], "withdrawn")

        _run_world(build)

    def test_a_commit_not_fetched(self):
        """`mo-not-fetched`: a `withdraw` of a commit this clone lacks, in a clone that holds
        reviews, holds them; once fetched, the same `withdraw` is whole and removes the hold.
        In a clone that holds no review the same call writes no hold and answers
        `withdrawn`: nothing there can cover anything."""

        def build(w: World):
            mine = w.change(w.base, "M", {"mine": "nf-m"})
            w.review(mine)
            reader = w.clone()
            k = w.change(w.base, "K", {"elsewhere": "nf-k"}, repo=reader)
            w.send(k, reader)
            empty = w.clone()
            self.assertNotEqual(subprocess.run(["git", "-C", str(empty), "cat-file", "-e", k]).returncode, 0)

            stopped = _withdraw(w, k)
            self.assertEqual(stopped["outcome"], "incomplete", stopped["reason"])
            self.assertIsNotNone(_hold(w, k))
            hgit(w.dev, "fetch", "-q", "origin", f"refs/world/{k}:refs/world/{k}")
            whole = _withdraw(w, k)
            self.assertEqual(whole["outcome"], "withdrawn", whole["reason"])
            self.assertIsNone(_hold(w, k))

            elsewhere = _withdraw(w, k, repo=empty)
            self.assertEqual(elsewhere["outcome"], "withdrawn", elsewhere["reason"])
            self.assertEqual(elsewhere["holds"], [])
            self.assertFalse((_reviews(w, empty) / f"{k}.hold.json").exists())

        _run_world(build)

    def test_a_stopped_withdrawal_between_two_requests_of_a_publish(self):
        """`mo-race`: a stopped `withdraw` (of a commit this clone lacks) started between two
        requests of a `publish` of X, just before its `success` is recorded or just after,
        answers `busy` (One call at a time). Run once `publish` has ended, it stops and holds
        X's review, puts X, an open head, on the hold's `pending`, and `publish` X answers
        `held`."""

        for moment in ("before_post", "after_post"):
            with self.subTest(moment=moment):

                def build(w: World):
                    x = w.change(w.base, "X", {"x": f"race-{moment}"})
                    w.review(x)
                    reader = w.clone()
                    k = w.change(w.base, "K", {"k": f"race-k-{moment}"}, repo=reader)
                    w.send(k, reader)
                    answers = {}

                    def stop(*_args):
                        answers["withdraw"] = _withdraw(w, k)

                    setattr(w.server, moment, stop)
                    self.assertEqual(_publish(w, x)["outcome"], "published")
                    self.assertEqual(answers["withdraw"]["outcome"], "busy", answers["withdraw"])
                    self.assertFalse((_reviews(w) / f"{k}.hold.json").exists())
                    stopped = _withdraw(w, k)
                    self.assertEqual(stopped["outcome"], "incomplete", stopped["reason"])
                    self.assertEqual((stopped["pending"], w.server.verdict(x)), ([x], "pending"))
                    again = vs.publish(str(w.dev), x, w.server, machine="desktop")
                    self.assertEqual(again["outcome"], "held", again["reason"])

                _run_world(build)


class AStopNamesNoReviewTest(unittest.TestCase):
    """A refusal on a question this clone does not answer names no review, for none would cure
    it: it says what went unanswered and the fetch (INTERFACE section 1, *The cure holds*).
    Only an answered "no" names the review that would be accepted."""

    def test_a_clone_without_trees(self):
        """H, the clean merge of main into W, in a `--filter=tree:0` clone: the commits are
        there, their trees are not, so `covers(H)` stops at H's tree. `publish` and
        `review-start` refuse naming no review, the missing answer and the fetch; in the
        whole clone, `publish` of H's tree again names the review that would be accepted."""

        def build(w: World):
            work = w.change(w.base, "W", {"work": "tf-w"})
            w.review(work)
            main = w.on_main({"main": "tf-main"})
            h = w.clean(work, main, "merge main")
            w.send(h, branch="feature")
            hgit(w.remote, "config", "uploadpack.allowFilter", "true")
            reader = w.clone("--no-checkout", "--filter=tree:0", "-b", "feature")
            absent = hgit(reader, "rev-list", "--objects", "--all", "--missing=print")
            self.assertTrue(any(line.startswith("?") for line in absent.splitlines()))
            shutil.copytree(_reviews(w), _reviews(w, reader))
            w.server.add_pull(h)
            answer = vs.publish(str(reader), h, w.server, machine="desktop")
            self.assertEqual(answer["outcome"], "refused", answer["reason"])
            self.assertNotIn("review-start", answer["reason"])
            self.assertIn(f"lacks what the judgement needs (at {h[:12]}: the tree ", answer["reason"])
            self.assertIn(f"of {h[:12]} is not in this clone", answer["reason"])
            self.assertIn("a clone made with --filter needs one made without it", answer["reason"])
            started = subprocess.run(
                [sys.executable, str(SCRIPT), "review-start", "--full", "--commit", h],
                cwd=reader, capture_output=True, text=True,
            )
            self.assertNotEqual(started.returncode, 0, started.stdout)
            self.assertIn("lacks what the judgement needs", started.stdout)
            self.assertNotIn("review that would be accepted", started.stdout)
            whole = _publish(w, hcommit(w.dev, "H again", htree(w.dev, h), w.base))
            self.assertEqual(whole["outcome"], "refused", whole["reason"])
            self.assertIn("the review that would be accepted", whole["reason"])

        _run_world(build)


class HoldIsNeverSilentTest(unittest.TestCase):
    """While a hold stands, every command of the plugin run in that clone names it at the
    head of its answer, with its reviews and its cure (landing-v2.md §8, "Never silent")."""

    def test_every_command_names_the_hold(self):
        def build(w: World):
            h = w.change(w.base, "H", {"work": "ns-h"})
            full = w.review(h)
            self.assertEqual(_publish(w, h)["outcome"], "published")
            reader = w.clone()
            k = w.change(w.base, "K", {"k": "ns-k"}, repo=reader)
            w.send(k, reader)
            self.assertEqual(_withdraw(w, k)["outcome"], "incomplete")
            line = vv.hold_lines(vv.standing_holds(vv.GitPort.common_git_dir(str(w.dev))))
            self.assertEqual(
                line,
                [f"hold: the withdrawal of {k} is not complete ({REASON}); held reviews: {full}; "
                 f"cure: {vv.hold_cure(k)}"],
            )
            self.assertEqual(_covers(w, h)["holds"][0]["commit"], k)
            code, lines = vv.publish_cli(str(w.dev), h, server=w.server, repo="o/r", machine="desktop")
            self.assertEqual((code, lines[0]), (7, line[0]))
            self.assertTrue(lines[1].startswith("verdict=held"), lines)
            code, lines = vv.withdraw_cli(str(w.dev), k, REASON, server=w.server, repo="o/r", machine="desktop")
            self.assertEqual((code, lines[0]), (7, line[0]))
            env = {**os.environ}
            # A detached HEAD: adopt-squash refuses before it would ask GitHub for anything.
            hgit(w.dev, "update-ref", "--no-deref", "HEAD", h)
            for command in (["review-end", "0123456789abcdef", "READY", "--reviewer", "native", "--read-list", "none"],
                            ["adopt-squash", "--repo", "o/r"]):
                run = subprocess.run([sys.executable, str(SCRIPT), *command], cwd=w.dev,
                                     capture_output=True, text=True, env=env)
                self.assertEqual(run.stdout.splitlines()[0], line[0], (command, run.stdout, run.stderr))

        _run_world(build)

    def test_publish_puts_the_holds_id_on_its_pending(self):
        """`publish` over a `success` on a commit whose cover needs a held review answers
        `held` and puts the hold's `pending`, its `target_url` naming the hold's commit and
        id: which clone's hold put it (INTERFACE.md section 4; the read of 77dceb4, finding
        1)."""

        def build(w: World):
            g = w.change(w.base, "G", {"g": "publish-hold-id-g"})
            w.review(g)
            self.assertEqual(_publish(w, g)["outcome"], "published")
            u = w.change(w.base, "U", {"u": "publish-hold-id-u"})
            w.send(u)
            w.server.arm("statuses", 1, after_post=True)
            self.assertEqual(_withdraw(w, u)["outcome"], "unread")
            one = hgit(w.remote, "merge-base", w.server.tip, g).strip()
            w.server.put(g, "success", "published elsewhere",
                         f"https://github.com/{w.server.full_name()}/compare/{one}...{g}")
            answer = vs.publish(str(w.dev), g, w.server, machine="desktop")
            self.assertEqual(answer["outcome"], "held", answer["reason"])
            newest = w.server.newest(g)
            self.assertEqual((newest["state"], newest["description"], newest["target_url"]),
                             ("pending", vv._pending_description(u), _hold_url(w, _hold(w, u))))

        w = _run_world(build)
        self.assertEqual([str(red) for red in w.problems], [])

class AFinishedHoldsPendingTest(unittest.TestCase):
    """*Held* (iii): the `pending` a hold put on a head outlives the hold only where this
    clone judges the head again. A whole call gives a head that another standing hold holds
    up that hold's `pending`, and releases one that is not this clone's to judge."""

    def test_a_head_that_is_not_this_clones_is_released(self):
        """Y, read and published from another clone, got H's hold's `pending` while this
        clone was shallow; once whole, `withdraw H` names it in `released`, and its
        description says the withdrawal is complete and where to publish."""

        def build(w: World):
            h = w.change(w.base, "H", {"h": "released-h"})
            w.review(h)
            self.assertEqual(_publish(w, h)["outcome"], "published")
            w.on_main({"s1": "released-s1"}, "S1")
            s2 = w.on_main({"s2": "released-s2"}, "S2")
            reader = w.clone()
            y = w.change(s2, "Y", {"y": "released-y"}, repo=reader)
            w.review(y, repo=reader)
            self.assertEqual(_publish(w, y, reader)["outcome"], "published")
            hgit(w.dev, "fetch", "-q", "origin", f"refs/world/{y}:refs/world/{y}")
            w.cut_history(w.dev, s2)
            self.assertEqual(_withdraw(w, h)["outcome"], "incomplete")
            self.assertEqual(w.server.newest(y)["description"], vv._pending_description(h))
            w.restore_history(w.dev)
            whole = _withdraw(w, h)
            self.assertEqual((whole["outcome"], whole["released"], whole["pending"]), ("withdrawn", [y], []), whole)
            self.assertEqual(w.server.newest(y)["description"], vv._released_description(h, y))
            again = vs.publish(str(reader), y, w.server, machine="desktop")
            self.assertEqual(again["outcome"], "published", again)

        w = _run_world(build)
        self.assertEqual([str(red) for red in w.problems], [])

    def test_a_head_another_hold_holds_up_gets_that_holds_pending(self):
        """G got K1's hold's `pending`, and K2's hold holds G's review too: once K1 is
        fetched and withdrawn whole, G's `pending` is K2's, which names the withdrawal that
        is still not complete."""

        def build(w: World):
            g = w.change(w.base, "G", {"g": "two-holds-g"})
            w.review(g)
            self.assertEqual(_publish(w, g)["outcome"], "published")
            reader = w.clone()
            k1 = w.change(w.base, "K1", {"k": "two-holds-k1"}, repo=reader)
            k2 = w.change(w.base, "K2", {"k": "two-holds-k2"}, repo=reader)
            w.send(k1, reader)
            w.send(k2, reader)
            self.assertEqual(_withdraw(w, k1)["outcome"], "incomplete")
            self.assertEqual(w.server.newest(g)["description"], vv._pending_description(k1))
            self.assertEqual(_withdraw(w, k2)["outcome"], "incomplete")
            hgit(w.dev, "fetch", "-q", "origin", f"refs/world/{k1}:refs/world/{k1}")
            whole = _withdraw(w, k1)
            self.assertEqual((whole["outcome"], whole["pending"], whole["released"]), ("withdrawn", [g], []), whole)
            self.assertEqual(w.server.newest(g)["description"], vv._pending_description(k2))
            self.assertEqual(w.server.newest(g)["target_url"], _hold_url(w, _hold(w, k2)))

        w = _run_world(build)
        self.assertEqual([str(red) for red in w.problems], [])

    def test_another_clones_hold_of_the_same_commit_is_not_this_calls(self):
        """dev's stopped `withdraw U` put its hold's `pending` on G. Clone B, which never
        held U, runs `withdraw U` whole: the description is the same text, but B's call has
        no hold of U as it read B, so G keeps dev's `pending` while dev's hold stands, until
        dev's own whole call judges G (the read of 65a2f3b, F1)."""

        def build(w: World):
            g = w.change(w.base, "G", {"g": "cross-clone-g"})
            w.review(g)
            self.assertEqual(_publish(w, g)["outcome"], "published")
            b = w.clone()
            k = w.change(w.base, "K", {"k": "cross-clone-k"}, repo=b)
            w.review(k, repo=b)
            u = w.change(w.base, "U", {"u": "cross-clone-u"})
            w.send(u)
            w.server.arm("statuses", 1, after_post=True)
            self.assertEqual(_withdraw(w, u)["outcome"], "unread")
            self.assertIsNotNone(_hold(w, u))
            self.assertEqual(w.server.newest(g)["description"], vv._pending_description(u))
            for oid in (u, g):
                hgit(b, "fetch", "-q", "origin", oid)
            in_b = _withdraw(w, u, b)
            self.assertEqual((in_b["outcome"], in_b["released"], in_b["pending"]), ("withdrawn", [], []), in_b)
            self.assertEqual(w.server.newest(g)["description"], vv._pending_description(u))
            self.assertIsNotNone(_hold(w, u))
            whole = _withdraw(w, u)
            self.assertEqual((whole["outcome"], whole["republish"], whole["released"]), ("withdrawn", [g], []), whole)
            self.assertIsNone(_hold(w, u))

        w = _run_world(build)
        self.assertEqual([str(red) for red in w.problems], [])

    def test_a_hold_of_the_same_commit_in_another_clone_is_not_this_calls(self):
        """dev and B each hold U. dev's stopped call put its hold's `pending` on G; B's
        whole call reads its own hold of U, but G's `target_url` names the id of dev's hold:
        the description is the same, and B releases nothing. G keeps dev's `pending` and URL
        while dev's hold stands, until dev's own whole call judges it (the read of 77dceb4,
        finding 1)."""

        def build(w: World):
            g = w.change(w.base, "G", {"g": "both-holds-g"})
            w.review(g)
            self.assertEqual(_publish(w, g)["outcome"], "published")
            b = w.clone()
            k = w.change(w.base, "K", {"k": "both-holds-k"}, repo=b)
            w.review(k, repo=b)
            u = w.change(w.base, "U", {"u": "both-holds-u"})
            w.send(u)
            w.server.arm("statuses", 1, after_post=True)
            self.assertEqual(_withdraw(w, u)["outcome"], "unread")
            dev_hold = _hold(w, u)
            self.assertRegex(dev_hold["id"], r"^[0-9a-f]{16}$")
            on_g = w.server.newest(g)
            self.assertEqual((on_g["description"], on_g["target_url"]),
                             (vv._pending_description(u), _hold_url(w, dev_hold)))
            for oid in (u, g):
                hgit(b, "fetch", "-q", "origin", oid)
            w.server.arm("statuses", 1, after_post=True)
            self.assertEqual(_withdraw(w, u, b)["outcome"], "unread")
            self.assertNotEqual(_hold(w, u, b)["id"], dev_hold["id"])
            in_b = _withdraw(w, u, b)
            self.assertEqual((in_b["outcome"], in_b["released"], in_b["pending"]), ("withdrawn", [], []), in_b)
            self.assertIsNone(_hold(w, u, b))
            self.assertEqual(w.server.newest(g), on_g)
            self.assertEqual(_hold(w, u), dev_hold)
            whole = _withdraw(w, u)
            self.assertEqual((whole["outcome"], whole["republish"], whole["released"]), ("withdrawn", [g], []), whole)
            self.assertIsNone(_hold(w, u))

        w = _run_world(build)
        self.assertEqual([str(red) for red in w.problems], [])

    def test_a_copy_of_the_clone_takes_no_pending_of_the_original_as_its_own(self):
        """dev's stopped `withdraw U` put its hold's `pending` on G. A copy of dev's clone at
        another path carries the hold file, its id and its origin, which is dev's: the copy's
        whole `withdraw U` is not at that origin, so it stops, ends no hold and releases
        nothing, its cure naming dev. G keeps dev's `pending` and URL while dev's hold stands,
        until dev's own whole call judges it (the reads of 3677fe0, finding 1, and of a7ca8af;
        INTERFACE e83)."""

        def build(w: World):
            g = w.change(w.base, "G", {"g": "copied-hold-g"})
            w.review(g)
            self.assertEqual(_publish(w, g)["outcome"], "published")
            u = w.change(w.base, "U", {"u": "copied-hold-u"})
            w.send(u)
            w.server.arm("statuses", 1, after_post=True)
            self.assertEqual(_withdraw(w, u)["outcome"], "unread")
            dev_hold = _hold(w, u)
            self.assertEqual(dev_hold["origin"], _origin(w.dev))
            on_g = w.server.newest(g)
            self.assertEqual(on_g["target_url"], _hold_url(w, dev_hold))
            copy = w.register(shutil.copytree(w.dev, w.root / "duplicate", symlinks=True))
            self.assertEqual(_hold(w, u, copy), dev_hold)
            in_copy = _withdraw(w, u, copy)
            cure = f"run withdraw {u} in {dev_hold['origin']['git_dir']} on machine desktop"
            self.assertEqual((in_copy["outcome"], in_copy["released"], in_copy["republish"]),
                             ("incomplete", [], []), in_copy)
            self.assertIn(cure, [q["cure"] for q in in_copy["unanswered"]])
            self.assertIn(f"cure: {cure};", in_copy["reason"])
            self.assertEqual(_hold(w, u, copy), dev_hold)
            self.assertEqual(w.server.newest(g), on_g)
            self.assertEqual(_hold(w, u), dev_hold)
            whole = _withdraw(w, u)
            self.assertEqual((whole["outcome"], whole["republish"], whole["released"]), ("withdrawn", [g], []), whole)
            self.assertIsNone(_hold(w, u))

        w = _run_world(build)
        self.assertEqual([str(red) for red in w.problems], [])

    def test_a_hold_is_ended_only_under_the_label_that_wrote_it(self):
        """W4 of the routes read of a7ca8af: one directory used under two machine labels.
        dev's `withdraw H` under `desktop` is stopped and H2, a delta on H's review, gets the
        hold's `pending`. Under `laptop` no receipt is believed, so a whole call there would
        mark nothing: it stops, naming the origin, and the hold stands. `publish H2` under
        `desktop` answers `held`, and `desktop`'s whole call marks H's review, fails H2 and
        ends the hold (INTERFACE e83, *Held* (iii))."""

        def build(w: World):
            h = w.change(w.base, "H", {"h": "two-labels-h"})
            first = w.review(h)
            self.assertEqual(_publish(w, h)["outcome"], "published")
            h2 = w.change(h, "H2", {"h2": "two-labels-h2"})
            w.review(h2, after=first)
            self.assertEqual(_publish(w, h2)["outcome"], "published")
            w.server.arm("statuses", 1, after_post=True)
            self.assertEqual(_withdraw(w, h)["outcome"], "unread")
            hold = _hold(w, h)
            self.assertEqual(hold["origin"], _origin(w.dev))
            on_h2 = w.server.newest(h2)
            self.assertEqual((on_h2["description"], on_h2["target_url"]),
                             (vv._pending_description(h), _hold_url(w, hold)))
            laptop = vs.withdraw(str(w.dev), h, REASON, w.server, machine="laptop")
            cure = f"run withdraw {h} in {hold['origin']['git_dir']} on machine desktop"
            self.assertEqual((laptop["outcome"], laptop["marked"], laptop["released"]), ("incomplete", [], []), laptop)
            self.assertIn(f"cure: {cure};", laptop["reason"])
            self.assertEqual([hold["commit"] for hold in laptop["holds"]], [h])
            self.assertEqual(_hold(w, h), hold)
            self.assertEqual(_marks(w), set())
            self.assertEqual(w.server.newest(h2), on_h2)
            held = vs.publish(str(w.dev), h2, w.server, machine="desktop")
            self.assertEqual(held["outcome"], "held", held)
            self.assertEqual(w.server.newest(h2)["target_url"], _hold_url(w, hold))
            whole = _withdraw(w, h)
            self.assertEqual((whole["outcome"], whole["marked"], whole["failed"]), ("withdrawn", [first], [h, h2]), whole)
            self.assertIsNone(_hold(w, h))
            self.assertEqual(w.server.newest(h2)["state"], "failure")

        w = _run_world(build)
        self.assertEqual([str(red) for red in w.problems], [])

    def test_a_clone_moved_while_its_hold_stands_names_the_old_place(self):
        """dev's stopped `withdraw U` put its hold's `pending` on G, and dev is moved. From the
        new path the whole `withdraw U` is not at the hold's origin: it answers `incomplete`
        with the old place in its cure, ends no hold and leaves G alone. Moved back, the
        call ends the hold (INTERFACE e83, *Limits of the hold* (L5))."""

        def build(w: World):
            g = w.change(w.base, "G", {"g": "moved-hold-g"})
            w.review(g)
            self.assertEqual(_publish(w, g)["outcome"], "published")
            u = w.change(w.base, "U", {"u": "moved-hold-u"})
            w.send(u)
            w.server.arm("statuses", 1, after_post=True)
            self.assertEqual(_withdraw(w, u)["outcome"], "unread")
            hold = _hold(w, u)
            on_g = w.server.newest(g)
            moved = w.root / "moved"
            os.rename(w.dev, moved)
            try:
                there = _withdraw(w, u, moved)
                self.assertNotEqual(_origin(moved)["git_dir"], hold["origin"]["git_dir"])
                cure = f"run withdraw {u} in {hold['origin']['git_dir']} on machine desktop"
                self.assertEqual((there["outcome"], there["released"]), ("incomplete", []), there)
                self.assertIn(f"cure: {cure};", there["reason"])
                self.assertEqual(_hold(w, u, moved), hold)
                self.assertEqual(w.server.newest(g), on_g)
            finally:
                os.rename(moved, w.dev)
            whole = _withdraw(w, u)
            self.assertEqual((whole["outcome"], whole["republish"]), ("withdrawn", [g]), whole)
            self.assertIsNone(_hold(w, u))

        w = _run_world(build)
        self.assertEqual([str(red) for red in w.problems], [])

    def test_a_clone_whose_path_is_not_utf8_holds_and_releases(self):
        """The routes read of a7ca8af, row 19: a clone at a path that is not UTF-8. Y, read
        and published from another clone, gets H's hold's `pending` from the stopped `withdraw
        H`, its place hashed over the path's bytes; the receipts and the hold read back
        through JSON unchanged, so the whole call is at the hold's origin, takes that
        `pending` as its own, releases Y and ends the hold."""

        def build(w: World):
            odd_path = w.root / os.fsdecode(b"clone-\xe9")
            try:
                odd_path.mkdir()
            except OSError as exc:
                if exc.errno != errno.EILSEQ:
                    raise
                self.skipTest("this file system refuses a name that is not UTF-8, so the route cannot arise here")
            odd = w.register(shutil.copytree(w.dev, odd_path, symlinks=True, dirs_exist_ok=True))
            h = w.change(w.base, "H", {"h": "odd-path-h"}, repo=odd)
            w.review(h, repo=odd)
            self.assertEqual(_publish(w, h, odd)["outcome"], "published")
            w.on_main({"s1": "odd-path-s1"}, "S1")
            s2 = w.on_main({"s2": "odd-path-s2"}, "S2")
            w.track(odd)
            reader = w.clone()
            y = w.change(s2, "Y", {"y": "odd-path-y"}, repo=reader)
            w.review(y, repo=reader)
            self.assertEqual(_publish(w, y, reader)["outcome"], "published")
            hgit(odd, "fetch", "-q", "origin", f"refs/world/{y}:refs/world/{y}")
            w.cut_history(odd, s2)
            self.assertEqual(_withdraw(w, h, odd)["outcome"], "incomplete")
            hold = _hold(w, h, odd)
            self.assertEqual(hold["origin"], _origin(odd))
            self.assertIn(b"\xe9", os.fsencode(hold["origin"]["git_dir"]))
            on_y = w.server.newest(y)
            self.assertEqual((on_y["description"], on_y["target_url"]),
                             (vv._pending_description(h), _hold_url(w, hold)))
            w.restore_history(odd)
            whole = _withdraw(w, h, odd)
            self.assertEqual((whole["outcome"], whole["released"]), ("withdrawn", [y]), whole)
            self.assertIsNone(_hold(w, h, odd))
            self.assertEqual(w.server.newest(y)["description"], vv._released_description(h, y))

        w = _run_world(build)
        self.assertEqual([str(red) for red in w.problems], [])

    def test_the_hold_ends_only_once_every_correction_is_confirmed(self):
        """The whole `withdraw H` is cut at its release of Y: H's hold stands, the answer
        names it and the post, and Y keeps the hold's `pending`. Run again, the call finds
        its hold as it read the clone and releases Y, removing the hold last (*Held* (iii))."""

        def build(w: World):
            h = w.change(w.base, "H", {"h": "cut-release-h"})
            w.review(h)
            self.assertEqual(_publish(w, h)["outcome"], "published")
            w.on_main({"s1": "cut-release-s1"}, "S1")
            s2 = w.on_main({"s2": "cut-release-s2"}, "S2")
            reader = w.clone()
            y = w.change(s2, "Y", {"y": "cut-release-y"}, repo=reader)
            w.review(y, repo=reader)
            self.assertEqual(_publish(w, y, reader)["outcome"], "published")
            hgit(w.dev, "fetch", "-q", "origin", f"refs/world/{y}:refs/world/{y}")
            w.cut_history(w.dev, s2)
            self.assertEqual(_withdraw(w, h)["outcome"], "incomplete")
            first = _hold(w, h)
            self.assertEqual(w.server.newest(y)["target_url"], _hold_url(w, first))
            w.restore_history(w.dev)
            # The second POST: the first is the named commit's `failure`.
            w.server.arm("post_status", 2, "unrecorded")
            cut = _withdraw(w, h)
            self.assertEqual((cut["outcome"], cut["released"]), ("unread", []), cut)
            self.assertEqual([hold["commit"] for hold in cut["holds"]], [h])
            self.assertIn(f"post_status(pending) failed for {y[:12]}", cut["reason"])
            self.assertTrue(cut["unanswered"], cut)
            # The run after the cut reads the same hold, with the same id.
            self.assertEqual(_hold(w, h), first)
            self.assertEqual(w.server.newest(y)["description"], vv._pending_description(h))
            self.assertEqual(w.server.newest(y)["target_url"], _hold_url(w, first))
            whole = _withdraw(w, h)
            self.assertEqual((whole["outcome"], whole["released"], whole["holds"]), ("withdrawn", [y], []), whole)
            self.assertIsNone(_hold(w, h))
            self.assertEqual(w.server.newest(y)["description"], vv._released_description(h, y))

        w = _run_world(build)
        self.assertEqual([str(red) for red in w.problems], [])


    def test_a_head_it_cannot_tell_while_another_hold_stands_gets_that_holds_pending(self):
        """G, a resolved conflict covered here only by rule 3, carries U's hold's `pending`,
        and X's hold, which lists G's reviews, stands too. With a blob git's merge needs gone,
        the whole `withdraw U` cannot walk G: it cannot tell G while X's hold stands, so X's
        hold may be needed, and G gets X's `pending`, which brings it back to X's whole call.
        The merge question keeps the fetch's cure: `withdraw X` brings no blob back (the read
        of 65a2f3b, F4; INTERFACE e77)."""

        def build(w: World):
            ancestor = w.on_main({"item": "old"}, "S")
            work = w.change(ancestor, "W", {"item": "ours"})
            review = w.review(work)
            base = w.on_main({"item": "theirs"}, "B")
            proposed, conflicts = hmerge(w.dev, work, base)
            self.assertEqual(conflicts, {"item"})
            g = hcommit(w.dev, "G", hedit(w.dev, proposed, {"item": "resolved"}), work, base)
            w.review(g, integration=review)
            self.assertEqual(_publish(w, g)["outcome"], "published")
            u = w.change(base, "U", {"other": "unrelated"})
            w.send(u)
            w.server.arm("statuses", 1, after_post=True)
            self.assertEqual(_withdraw(w, u)["outcome"], "unread")
            x = w.change(base, "X", {"third": "elsewhere"})
            w.send(x)
            w.server.arm("statuses", 1, after_post=True)
            self.assertEqual(_withdraw(w, x)["outcome"], "unread")
            self.assertEqual(w.server.newest(g)["description"], vv._pending_description(u))
            w.remove_object(w.dev, hblobs(w.dev, ancestor)["item"])
            whole = _withdraw(w, u)
            self.assertEqual((whole["outcome"], whole["pending"], whole["released"]), ("withdrawn", [g], []), whole)
            self.assertEqual(w.server.newest(g)["description"], vv._pending_description(x))
            self.assertEqual(w.server.newest(g)["target_url"], _hold_url(w, _hold(w, x)))
            asked = [q for q in whole["unanswered"] if q["question"].startswith(f"at open head {g[:12]}")]
            self.assertTrue(asked, whole["unanswered"])
            self.assertTrue(any("merge" in q["question"] for q in asked), asked)
            self.assertEqual({q["cure"] for q in asked}, {vv._fetch_cure(f"publish {g}")})
            self.assertEqual([hold["commit"] for hold in whole["holds"]], [x])
            self.assertEqual(whole["holds"][0]["cure"], vv.hold_cure(x))
            self.assertIsNone(_hold(w, u))
            self.assertIsNotNone(_hold(w, x))

        w = _run_world(build)
        self.assertEqual([str(red) for red in w.problems], [])


if __name__ == "__main__":
    unittest.main()
