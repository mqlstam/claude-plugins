"""Git histories and HTTP replies from the complete review of the landing rule."""

import http.client
import io
import unittest

from logic_only import logic_only
from test_verify_publish import _run_world, vv
from server import blobs, git, merge, tree
from world import commit, edit


def asks_fetch(answer, head):
    """The answer names a question about the head whose cure is the fetch (*An answer keeps
    its stop*)."""
    return any(head[:12] in q["question"] and q["cure"].startswith("fetch") for q in answer["unanswered"])


# Why the matrices below judge alike on every system: each varies what the rule judges over
# histories git has already answered, and git's answers to a lost object and a shallow edge
# are held where every system runs them, in `test_recovery_after_missing_head_or_shallow_parent`.
MATRIX = "a matrix of the rule's judgement over histories git has answered"


def conflict(w, *, integration=True, hold=False, opened=True, resolved=False):
    ancestor = w.on_main({"item": "old"}, "S")
    work = w.change(ancestor, "W", {"item": "ours"})
    review = w.review(work)
    base = w.on_main({"item": "theirs"}, "B")
    proposed, conflicts = merge(w.dev, work, base)
    assert conflicts == {"item"}
    g = commit(w.dev, "G", edit(w.dev, proposed, {"item": "resolved"}), work, base)
    if integration:
        w.review(g, integration=review)
    if hold:
        unrelated = w.change(base, "U", {"other": "unrelated"})
        w.send(unrelated)
        w.server.arm("statuses", 1, after_post=True)
        w.withdraw(unrelated)
    twin = commit(w.dev, "H", tree(w.dev, g), base)
    w.review(twin)
    w.publish(twin)
    w.send(g, branch="topic")
    if opened:
        w.server.add_pull(g)
    return g, twin, blobs(w.dev, g if resolved else ancestor)["item"]


@logic_only(MATRIX)
class Recovery(unittest.TestCase):
    def world(self, build):
        w = _run_world(build)
        self.assertFalse(w.problems, w.problems)

    def test_whole_withdrawal_cannot_leave_unresolved_success(self):
        for integration in (False, True):
            def run(w):
                g, twin, blob = conflict(w, integration=integration)
                w.publish(g, pull=False)
                removed = w.remove_object(w.dev, blob)
                result = w.withdraw(twin)
                self.assertEqual(w.server.verdict(g), "pending")
                self.assertIn(g, result["pending"])
                self.assertFalse(w.holds(w.dev))
                w.put_back(w.dev, removed)
                again = w.withdraw(twin)
                if integration:
                    self.assertIn(g, again["republish"])
                    self.assertEqual(w.publish(g, pull=False)["outcome"], "published")
                else:
                    self.assertIn(g, again["failed"])
            with self.subTest(integration=integration):
                self.world(run)

    def test_hidden_hold(self):
        for phase in ("before", "retry", "post"):
            def run(w):
                g, twin, blob = conflict(w, hold=True, opened=False)
                if phase != "post":
                    start = len(w.server.requests)
                    w.publish(g, pull=False)
                    requests = [name for _, name in w.server.requests[start:]]
                w.remove_object(w.dev, blob)

                def take(*_):
                    with w.server.as_actor("other"):
                        w.withdraw(twin)

                if phase == "retry":
                    w.server.hold(requests.index("statuses") + 1, take)
                elif phase == "post":
                    w.server.after_post = take
                if phase != "before":
                    w.publish(g, pull=False)  # the withdrawal inside it, in the same clone, answers busy
                    w.server.after_post = None
                take()
                self.assertEqual(w.publish(g, pull=False)["outcome"], "held")
                self.assertEqual(w.server.verdict(g), "pending")
            with self.subTest(phase=phase):
                self.world(run)

    def test_prior_failure_even_when_alternative_unanswered(self):
        def run(w):
            g, twin, blob = conflict(w, opened=False)
            w.publish(g, pull=False)
            url = w.server.newest(g)["target_url"]
            w.remove_object(w.dev, blob)
            w.withdraw(twin)
            w.server.put(g, "failure", "withdrawn")
            w.server.put(g, "success", "interrupted", url)
            self.assertEqual(w.publish(g, pull=False)["outcome"], "withdrawn")
            self.assertEqual(w.server.verdict(g), "failure")
        self.world(run)

    def test_unrelated_missing_blob_keeps_proven_way(self):
        def run(w):
            g, twin, blob = conflict(w, resolved=True)
            w.remove_object(w.dev, blob)
            def take(*_):
                with w.server.as_actor("second"):
                    w.withdraw(twin)
            w.server.after_post = take
            self.assertEqual(w.publish(g, pull=False)["outcome"], "published")
        self.world(run)

    def test_retry_after_hold_removed_without_marks(self):
        def run(w):
            g = w.change(w.base, "G", {"g": "g"})
            w.review(g)
            w.publish(g)
            unrelated = w.change(w.base, "U", {"u": "u"})
            w.send(unrelated)
            w.server.arm("compare", 1)
            w.withdraw(unrelated)
            self.assertEqual(w.server.verdict(g), "pending")
            w.server.arm("open_heads", 1)
            self.assertEqual(w.withdraw(unrelated)["outcome"], "unread")
            self.assertIn(g, w.withdraw(unrelated)["republish"])
            self.assertEqual(w.publish(g, pull=False)["outcome"], "published")
        self.world(run)

    def test_failure_on_one_open_head_does_not_cancel_others(self):
        for cut in ("statuses", "post_status"):
            def run(w):
                g = w.change(w.base, "G", {"item": "g"})
                w.review(g)
                w.publish(g)
                other = commit(w.dev, "K", tree(w.dev, g), w.base)
                w.publish(other)
                if cut == "statuses":
                    w.server.put(other, "success", "older client")
                u = w.change(w.base, "U", {"other": "other"})
                w.send(u)
                w.remove_object(w.dev, u)
                w.server.arm(cut, 1, "unrecorded" if cut == "post_status" else "unanswered", after_post=True)
                answer = w.withdraw(u)
                self.assertEqual(answer["outcome"], "unread")
                self.assertEqual(w.server.verdict(g if cut == "statuses" else other), "pending")
            with self.subTest(cut=cut):
                self.world(run)

    def test_tracking_branch_missing_ancestor(self):
        def run(w):
            h = w.change(w.base, "topic", {"topic": "unreviewed"})
            p = w.on_main({"p": "p"}, "P")
            w.on_main({"t": "t"}, "T")
            w.track()
            w.remove_object(w.dev, p)
            w.send(h)
            w.server.add_pull(h)
            answer = vv.publish(str(w.dev), h, w.server, machine=w.place(w.dev)[0])
            self.assertEqual((answer["outcome"], answer["posted"]), ("refused", False))
        self.world(run)

    def test_repeated_unanswered_merge_is_one_question(self):
        def run(w):
            g, _, blob = conflict(w)
            w.remove_object(w.dev, blob)
            for i in range(7):
                g = commit(w.dev, str(i), tree(w.dev, g), g)
            w.send(g)
            with vv._Sandbox(vv.GitPort.common_git_dir(str(w.dev))) as sandbox:
                # The incomplete result must survive memoization on every same-tree route.
                memo = {}
                receipts = vv._load_receipts(sandbox.common_dir, machine=w.place(w.dev)[0])
                base = w.server.tip
                result = vv._covers_at(sandbox, receipts, g, base, memo, set(), {}, every=True)
                self.assertTrue(result.unanswered)
                self.assertEqual(memo[g, base].unanswered, result.unanswered)
        self.world(run)

    def test_http_response_cut_short(self):
        class Socket:
            def makefile(self, *args):
                return io.BytesIO(b"HTTP/1.1 200 OK\r\nContent-Length: 150\r\n\r\npartial")
        def truncated(*args, **kwargs):
            response = http.client.HTTPResponse(Socket())
            response.begin()
            return response
        with self.assertRaises(vv.Unread):
            vv.GitHubServer("example/repo", "fixture", urlopen=truncated).default_branch()

        def run(w):
            g = w.change(w.base, "G", {"item": "g"})
            w.review(g)
            w.publish(g)
            twin = commit(w.dev, "H", tree(w.dev, g), w.base)
            w.send(twin)
            original = w.server.statuses

            def first(oid):
                w.server.statuses = original
                return vv.GitHubServer("example/repo", "fixture", urlopen=truncated).statuses(oid)

            w.server.statuses = first
            result = vv.withdraw(str(w.dev), twin, "broken response", w.server, machine=w.place(w.dev)[0])
            self.assertEqual(result["outcome"], "unread")
            self.assertIn(twin, w.holds(w.dev))
            self.assertEqual(w.server.verdict(g), "pending")
        self.world(run)

    def test_withdrawal_restores_independent_failure_under_pending(self):
        def run(w):
            g, twin, blob = conflict(w)
            w.publish(g, pull=False)
            w.remove_object(w.dev, blob)

            def race(*_):
                def fail():
                    with w.server.as_actor("other"):
                        w.server.put(g, "failure", "independent")
                w.server.before_post = fail
            w.server.after_post = race
            result = w.withdraw(twin)
            self.assertEqual(result["outcome"], "withdrawn")
            self.assertIn(g, result["failed"])
            self.assertEqual(w.server.verdict(g), "failure")
        self.world(run)

    def test_two_withdrawals_same_clone(self):
        def run(w):
            g = w.change(w.base, "G", {"g": "g"})
            h = w.change(w.base, "H", {"h": "h"})
            for head in (g, h):
                w.review(head)
                w.publish(head)
            inner_answers = []

            def inner(*_):
                with w.server.as_actor("other"):
                    inner_answers.append(w.withdraw(g)["outcome"])
            w.server.after_post = inner
            self.assertEqual(w.withdraw(h)["outcome"], "withdrawn")
            # One call at a time in a clone: the second answers busy, then runs whole.
            self.assertEqual(inner_answers, ["busy"])
            self.assertEqual(w.withdraw(g)["outcome"], "withdrawn")
            for head in (g, h):
                self.assertEqual(w.server.verdict(head), "failure")
        self.world(run)

    def test_rejected_uncontinued_reread(self):
        def run(w):
            g = w.change(w.base, "G", {"item": "bad"})
            h = w.change(g, "H", {"item": "fixed"})
            a = w.review(g, "NEEDS_FIX")
            b = w.review(g, "NEEDS_FIX", after=a, reread=True)
            c = w.review(h, after=a)
            w.publish(h)
            self.assertEqual(w.takes(w.dev, h, [w.base]), {a, c})
            self.assertNotIn(b, w.withdraw(h)["marked"])
        self.world(run)

    def test_only_first_history_failure_owes_a_hold(self):
        for occurrence in (1, 2):
            def run(w):
                g = w.change(w.base, "G", {"item": "g"})
                w.review(g)
                w.publish(g)
                other = w.change(w.base, "U", {"u": "u"})
                w.send(other)
                w.server.arm("statuses", occurrence)
                self.assertEqual(w.withdraw(other)["outcome"], "unread")
                self.assertEqual(other in w.owed[w.dev], occurrence == 1)
            with self.subTest(occurrence=occurrence):
                self.world(run)

    def test_mark_cannot_excuse_missing_hold(self):
        from world import review_dir
        import json

        def run(w):
            g = w.change(w.base, "G", {"item": "g"})
            rid = w.review(g)
            w.publish(g)

            class MarksInstead:
                @staticmethod
                def withdraw(*args, **kwargs):
                    result = vv.withdraw(*args, **kwargs)
                    folder = review_dir(w.dev)
                    (folder / (g + ".hold.json")).unlink()
                    (folder / (rid + ".withdrawn.json")).write_text(json.dumps({"id": rid, "commit": g}))
                    result.update(marked=[rid], holds=[])
                    return result

            w.rule = MarksInstead
            w.server.arm("statuses", 1)
            w.withdraw(g)
            self.assertIn(g, w.owed[w.dev])

        self.assertIn("held", {p.prop for p in _run_world(run).problems})

    def test_unanswered_server_question_cannot_claim_whole(self):
        from world import review_dir

        def run(w):
            w.review(w.change(w.base, "G", {"item": "g"}))
            other = w.change(w.base, "U", {"u": "u"})
            w.send(other)

            class ClaimsWhole:
                @staticmethod
                def withdraw(*args, **kwargs):
                    result = vv.withdraw(*args, **kwargs)
                    (review_dir(w.dev) / (other + ".hold.json")).unlink()
                    result.update(outcome="withdrawn", holds=[])
                    return result

            w.rule = ClaimsWhole
            w.server.arm("statuses", 1)
            w.withdraw(other)
        self.assertIn("held", {p.prop for p in _run_world(run).problems})

    def test_marked_review_does_not_hold_a_surviving_alternative(self):
        for retry in (False, True):
            def run(w):
                s = w.on_main({"item": "old"}, "S")
                work = w.change(s, "W", {"item": "ours"})
                b = w.on_main({"item": "theirs"}, "B")
                proposal, _ = merge(w.dev, work, b)
                g = commit(w.dev, "G", edit(w.dev, proposal, {"item": "resolved"}), work, b)
                twin = commit(w.dev, "H", tree(w.dev, g), b)
                w.review(twin)
                w.send(twin)
                w.send(g, branch="topic")
                if not retry:
                    w.server.add_pull(g)
                w.publish(g, pull=False)
                u = w.change(b, "U", {"u": "u"})
                w.send(u)
                w.server.arm("statuses", 1)
                w.withdraw(u)
                if retry:
                    w.review(twin)
                w.review(g, integration=w.review(work))
                start = len(w.server.requests)
                w.publish(g, pull=False)
                names = [name for _, name in w.server.requests[start:]]
                cut = w.remove_object(w.dev, blobs(w.dev, s)["item"])
                if retry:
                    def take():
                        with w.server.as_actor("other"):
                            w.withdraw(twin)
                    w.server.hold(names.index("statuses") + 1, take)
                    w.publish(g, pull=False)  # the withdrawal inside it, in the same clone, answers busy
                    take()
                    # Cannot tell while U's hold stands: the hold's pending.
                    self.assertEqual(w.publish(g, pull=False)["outcome"], "held")
                else:
                    w.withdraw(twin)
                self.assertEqual(w.server.verdict(g), "pending")
                w.put_back(w.dev, cut)
                self.assertTrue(w.holds(w.dev))
                self.assertEqual(w.publish(g, pull=False)["outcome"], "published")
            with self.subTest(retry=retry):
                self.world(run)

    def test_object_draw_really_cuts_each_kind(self):
        for kind in ("tree", "blob"):
            def run(w):
                g = w.change(w.base, "G", {"item": "g"})
                w.review(g)
                w.publish(g)

                class Draw:
                    def choice(self, choices):
                        if "object" in choices:
                            return "object"
                        return next(c for c in choices if git(w.dev, "cat-file", "-t", c) == kind)

                w.object_cut = Draw()
                w.withdraw_cut(g, w.dev)
                self.assertIn("object-cut-" + kind, w.shapes)
            with self.subTest(kind=kind):
                self.world(run)

    def test_oracle_rejects_pending_when_merge_inputs_are_present(self):
        def run(w):
            g, twin, blob = conflict(w, resolved=True, opened=False)
            w.remove_object(w.dev, blob)
            def take(*_):
                with w.server.as_actor("second"):
                    w.withdraw(twin)
            w.server.after_post = take

            class NeedlessPending:
                withdraw = staticmethod(vv.withdraw)
                covers = staticmethod(vv.covers)

                @staticmethod
                def publish(*args, **kwargs):
                    result = vv.publish(*args, **kwargs)
                    self.assertEqual(result["outcome"], "published")
                    w.server.post_status(g, "pending", vv.RECOVERY_DESCRIPTION)
                    w.server.statuses(g)
                    result.update(outcome="pending")
                    return result

            w.rule = NeedlessPending
            w.publish(g, pull=False)

        self.assertTrue(any(p.prop == "cannot-tell" and "answered pending" in p.why
                            for p in _run_world(run).problems))

    def test_oracle_counts_the_difference_including_the_merge(self):
        from oracle import Review, Ways

        class Line:
            # Mi merges Bi into M(i-1), so Mi minus Bi contains i merge commits.
            def tree(self, c):
                return str(c)

            def blobs(self, c):
                return {}

            def parents(self, c):
                return [("M", c[1]-1), ("B", c[1])] if c[0] == "M" and c[1] else []

            def is_ancestor(self, base, c):
                return base[1] <= c[1]

            def between(self, base, c):
                return [("M", n) for n in range(c[1]+1)]

            def merge_base(self, left, right):
                return ("B", min(left[1], right[1]))

            def merged(self, left, right):
                return self.tree(("M", right[1])), True

        facts = Line()
        review = Review("r", "READY", facts.tree(("B", 0)), facts.tree(("M", 0)), {}, {})
        ways = Ways([review], {"r": "full"}, facts)
        for n in (64, 65, 128, 129):
            self.assertEqual(ways.at(("M", n), ("B", n), ways.all),
                             (True, 1) if n <= 128 else (False, 0))

    def test_hidden_original_way_and_unrelated_hold(self):
        for mode in ("open", "held", "unrelated", "final", "final-pending", "intermediate"):
            def run(w):
                s = w.on_main({"item": "old"}, "S")

                def hold():
                    u = w.change(s, "U", {"u": "u"})
                    w.send(u)
                    w.server.arm("statuses", 1, after_post=True)
                    w.withdraw(u)

                if mode == "unrelated":
                    w.review(w.change(s, "Q", {"q": "q"}))
                    hold()
                o = w.change(s, "O", {"item": "transient"})
                work = w.change(o, "W", {"item": "ours"})
                first = w.review(work)
                w.send(work)
                base = w.on_main({"item": "theirs"}, "B")
                proposed, conflicts = merge(w.dev, work, base)
                self.assertEqual(conflicts, {"item"})
                g = commit(w.dev, "G", edit(w.dev, proposed, {"item": "resolved"}), work, base)
                w.review(g, integration=first)
                w.send(g, branch="topic")
                if mode in ("unrelated", "intermediate", "final-pending"):
                    twin = commit(w.dev, "H", tree(w.dev, g), base)
                    w.review(twin)
                    w.publish(twin)
                if mode == "intermediate":
                    w.remove_object(w.dev, tree(w.dev, o))
                    def take(*_):
                        with w.server.as_actor("other"):
                            w.withdraw(twin)
                    w.server.after_post = take
                    self.assertEqual(w.publish(g, pull=False)["outcome"], "published")
                    self.assertEqual(w.publish(g, pull=False)["outcome"], "published")
                    return
                w.publish(g, pull=mode == "open")
                url = w.server.newest(g)["target_url"]
                if mode == "held":
                    hold()
                w.remove_object(w.dev, blobs(w.dev, s)["item"])
                if mode == "held":
                    self.assertEqual(w.publish(g, pull=False)["outcome"], "held")
                elif mode == "unrelated":
                    w.withdraw(twin)
                    # G's way needs the cut blob; U's hold stands: cannot tell, the hold's pending.
                    answer = w.publish(g, pull=False)
                    self.assertEqual((answer["outcome"], answer["posted"]), ("held", True))
                    return
                elif mode.startswith("final"):
                    w.withdraw(work if mode == "final" else twin)
                    w.server.put(g, "failure", "independent")
                    w.server.put(g, "success" if mode == "final" else "pending", "cut", url)
                    self.assertEqual(w.publish(g, pull=False)["outcome"], "withdrawn")
                    self.assertEqual(w.server.verdict(g), "failure")
                    return
                else:
                    w.withdraw(work)
                self.assertEqual(w.server.verdict(g), "pending")
            with self.subTest(mode=mode):
                self.world(run)

    def test_list_failure_still_confirms_named_withdrawal(self):
        def run(w):
            g = w.change(w.base, "G", {"item": "g"})
            w.review(g)
            w.publish(g)
            url = w.server.newest(g)["target_url"]
            def race(*_):
                with w.server.as_actor("other"):
                    w.server.put(g, "success", "race", url)
            w.server.after_post = race
            w.server.arm("open_heads", 1)
            self.assertEqual(w.withdraw(g)["outcome"], "unread")
            self.assertEqual(w.server.verdict(g), "failure")
        self.world(run)

    def test_final_wins_without_local_reviews(self):
        def run(w):
            g = w.change(w.base, "G", {"item": "g"})
            w.send(g, branch="topic")
            w.withdraw(g)
            self.assertEqual(w.publish(g, pull=False)["outcome"], "withdrawn")
            w.server.put(g, "success", "race")
            self.assertEqual(w.publish(g, pull=False)["outcome"], "withdrawn")
            self.assertEqual(w.server.verdict(g), "failure")
        self.world(run)

    def test_independent_failure_on_covered_sibling(self):
        def run(w):
            g = w.change(w.base, "G", {"g": "g"})
            other = w.change(w.base, "H", {"h": "h"})
            for h in (g, other):
                w.review(h)
                w.publish(h)
            w.server.put(g, "failure", "independent")
            w.server.put(g, "pending", "interrupted")
            self.assertIn(g, w.withdraw(other)["failed"])
            self.assertEqual(w.server.verdict(g), "failure")
        self.world(run)

    def test_replacement_read_after_delta(self):
        def run(w):
            u = w.change(w.base, "U", {"item": "first"})
            w.review(u)
            h = w.change(u, "H", {"item": "second"})
            w.review(h, start=u)
            w.send(u)
            w.withdraw(u)
            w.review(commit(w.dev, "U2", tree(w.dev, u), w.base))
            self.assertEqual(w.publish(h)["outcome"], "published")
        self.world(run)

    def test_direct_route_rechecks_before_authorizing_merge(self):
        for mode in ("marked", "previous", "unrelated"):
            def run(w):
                g = w.change(w.base, "G", {"item": "reviewed"})
                w.review(g)
                twin = (w.change(w.base, "other", {"other": "other"}) if mode == "unrelated"
                        else commit(w.dev, "H", tree(w.dev, g), w.base))
                w.send(twin)
                w.send(g, branch="topic")
                if mode == "previous":
                    w.publish(g, pull=False)
                else:
                    w.server.add_pull(g)
                w.server.governance = "no-queue"

                def withdraw():
                    with w.server.as_actor("other"):
                        w.withdraw(twin)
                w.server.hold(7, withdraw)
                w.publish(g, pull=False)  # the withdrawal inside it, in the same clone, answers busy
                withdraw()
                result = w.publish(g, pull=False)
                self.assertEqual(result["outcome"], "ungoverned" if mode == "unrelated" else "withdrawn")
                if mode == "previous":
                    self.assertEqual(w.server.verdict(g), "failure")
            with self.subTest(mode=mode):
                self.world(run)

    def test_missing_tree_cannot_hide_affected_original_way(self):
        for side in ("base", "head", "first"):
            for held in (False, True):
                def run(w):
                    s = w.on_main({"item": "old"}, "S")
                    work = w.change(s, "W", {"item": "ours"})
                    f = w.review(work)
                    w.send(work)
                    b = w.on_main({"item": "theirs"}, "B")
                    proposal, _ = merge(w.dev, work, b)
                    g = commit(w.dev, "G", edit(w.dev, proposal, {"item": "resolved"}), work, b)
                    w.review(g, integration=f)
                    w.send(g, branch="topic")
                    w.publish(g, pull=not held)
                    if held:
                        u = w.change(b, "U", {"u": "u"})
                        w.send(u)
                        w.server.arm("statuses", 1)
                        w.withdraw(u)
                    cut = w.remove_object(w.dev, tree(w.dev, {"base": b, "head": g, "first": work}[side]))
                    if held:
                        self.assertEqual(w.publish(g, pull=False)["outcome"], "held")
                    else:
                        w.withdraw(work)
                    self.assertEqual(w.server.verdict(g), "pending")
                    w.put_back(w.dev, cut)
                    if held:
                        self.assertEqual(w.publish(g, pull=False)["outcome"], "held")
                    else:
                        self.assertIn(g, w.withdraw(work)["failed"])
                with self.subTest(side=side, held=held):
                    self.world(run)

    def test_only_matching_parent_pair_can_implicate_integration_hold(self):
        def run(w):
            s = w.on_main({"item": "old"}, "S")
            x = w.change(s, "X", {"item": "other"})
            work = w.change(s, "W", {"item": "ours"})
            b = w.on_main({"item": "theirs"}, "B")
            for topic in (x, work):
                first = w.review(topic)
                proposal, _ = merge(w.dev, topic, b)
                g = commit(w.dev, "G", edit(w.dev, proposal, {"item": "resolved"}), topic, b)
                w.review(g, integration=first)
                if topic == x:
                    u = w.change(b, "U", {"u": "u"})
                    w.send(u)
                    w.server.arm("statuses", 1)
                    w.withdraw(u)
            w.send(g, branch="topic")
            w.publish(g, pull=False)
            cut = w.remove_object(w.dev, blobs(w.dev, s)["item"])
            # G's way needs the cut blob and U's hold stands: cannot tell, the hold's pending.
            answer = w.publish(g, pull=False)
            self.assertEqual((answer["outcome"], answer["posted"]), ("held", True))
            w.put_back(w.dev, cut)
            self.assertEqual(w.publish(g, pull=False)["outcome"], "published")
        self.world(run)

    def test_irrelevant_intermediate_tree_cannot_hide_conclusive_loss(self):
        for opened in (True, False):
            def run(w):
                o = w.change(w.base, "O", {"item": "transient"})
                g = w.change(o, "G", {"item": "reviewed"})
                twin = commit(w.dev, "H", tree(w.dev, g), w.base)
                w.review(twin)
                w.send(twin)
                w.send(g, branch="topic")
                w.publish(g, pull=opened)
                w.remove_object(w.dev, tree(w.dev, o))
                w.withdraw(twin)
                if not opened:
                    self.assertEqual(w.publish(g, pull=False)["outcome"], "withdrawn")
                self.assertEqual(w.server.verdict(g), "failure")
            with self.subTest(opened=opened):
                self.world(run)

    def test_final_under_success_before_comparison_or_branch_refusal(self):
        for mode in ("missing", "no-branch"):
            def run(w):
                o = w.change(w.base, "O", {"item": "one"})
                g = w.change(o, "G", {"item": "two"})
                w.review(g)
                w.send(g, branch="topic")
                w.publish(g, pull=False)
                url = w.server.newest(g)["target_url"]
                w.server.put(g, "failure", "final")
                w.server.put(g, "success", "interrupted", url)
                if mode == "missing":
                    w.remove_object(w.dev, o)
                else:
                    git(w.remote, "update-ref", "refs/heads/topic", w.base)
                result = w.publish(g, pull=False)
                self.assertEqual(result["outcome"], "withdrawn")
                self.assertEqual(w.server.verdict(g), "failure")
            with self.subTest(mode=mode):
                self.world(run)

    def test_final_on_sibling_before_unanswered_compare(self):
        for state in ("success", "pending"):
            def run(w):
                h = w.change(w.base, "H", {"h": "h"})
                w.review(h)
                w.publish(h)
                g = w.change(w.base, "G", {"g": "g"})
                w.open_pull(g)
                w.server.put(g, "failure", "final")
                w.server.put(g, state, "interrupted")
                w.server.arm("compare", 2)
                self.assertIn(g, w.withdraw(h)["failed"])
                self.assertEqual(w.server.verdict(g), "failure")
            with self.subTest(state=state):
                self.world(run)

    def test_named_head_is_judged_at_last_read(self):
        def run(w):
            g = w.change(w.base, "G", {"g": "g"})
            w.review(g)
            twin = commit(w.dev, "H", tree(w.dev, g), w.base)
            w.publish(g)
            w.publish(twin)
            url = w.server.newest(g)["target_url"]
            def after_named():
                with w.server.as_actor("other"):
                    w.server.put(g, "success", "later", url)
            w.server.hold(9, after_named)
            result = w.withdraw(g)
            self.assertEqual(result["outcome"], "withdrawn")
            self.assertEqual(w.server.verdict(g), "success")
        self.world(run)

    def test_two_pointers_one_unread(self):
        def run(w):
            h = w.change(w.base, "H", {"h": "h"})
            w.review(h)
            w.publish(h)
            others = []
            for name in ("J", "K"):
                g = w.change(w.base, name, {name: name})
                w.open_pull(g)
                others.append(g)
                w.server.put(g, "success", name + " elsewhere", vv.target_url(w.server.full_name(), w.base, g))
            w.server.arm("statuses", 2)
            result = w.withdraw(h)
            self.assertEqual(result["outcome"], "unread")
            self.assertNotIn(others[0], result["pointers"])
            self.assertEqual(result["pointers"][others[1]], "K elsewhere")
        self.world(run)


@logic_only(MATRIX)
class Observation(unittest.TestCase):
    def world(self, run, seed=0):
        w = _run_world(run, seed=seed)
        self.assertFalse(w.problems, w.problems)

    def test_direct_concurrent_loss(self):
        for mode in ("no-queue", "always", "queue"):
            def run(w):
                g, twin, blob = conflict(w, integration=False, opened=False)
                w.publish(g, pull=False)
                cut = w.remove_object(w.dev, blob)
                if mode != "queue":
                    w.server.governance = mode

                def take():
                    with w.server.as_actor("other"):
                        w.withdraw(twin)
                w.server.hold(7, take)
                w.publish(g, pull=False)  # the withdrawal inside it, in the same clone, answers busy
                take()
                answer = w.publish(g, pull=False)
                self.assertEqual((answer["outcome"], answer["posted"]), ("pending", True))
                self.assertEqual(w.server.verdict(g), "pending")
                w.put_back(w.dev, cut)
                self.assertEqual(w.publish(g, pull=False)["outcome"], "withdrawn")
            with self.subTest(mode=mode):
                self.world(run)

    def test_lost_endpoint_chain_with_commit_missing(self):
        for related in (True, False):
            def run(w):
                o = w.change(w.base, "O", {"item": "old"})
                g = w.change(o, "G", {"item": "new"})
                twin = commit(w.dev, "H", tree(w.dev, g), w.base)
                w.review(twin)
                target = twin if related else w.change(w.base, "other", {"else": "else"})
                if not related:
                    w.review(target)
                w.send(target)
                w.publish(g)
                cut = w.remove_object(w.dev, o)
                w.withdraw(target)
                # Unrelated too: G's way runs through O, and a mark stands (*Cannot tell*).
                self.assertEqual(w.server.verdict(g), "pending")
                w.put_back(w.dev, cut)
                result = w.withdraw(target)
                if not related:
                    self.assertIn(g, result["republish"])
                    self.assertEqual(w.publish(g, pull=False)["outcome"], "published")
                self.assertEqual(w.server.verdict(g), "failure" if related else "success")
            with self.subTest(related=related):
                self.world(run)

    def integration(self, w, *, hold_first=False, substitute=False):
        s = w.on_main({"item": "old"}, "S")
        work = w.change(s, "W", {"item": "ours"})
        first = w.review(work)
        b = w.on_main({"item": "theirs"}, "B")
        if hold_first:
            self.stop(w, b)
        if substitute:
            first = w.review(work)
        proposal, _ = merge(w.dev, work, b)
        g = commit(w.dev, "G", edit(w.dev, proposal, {"item": "resolved"}), work, b)
        w.review(g, integration=first)
        w.send(g, branch="topic")
        return s, work, b, g

    def stop(self, w, b):
        u = w.change(b, "U", {"u": "u"})
        w.send(u)
        w.server.arm("statuses", 1)
        w.withdraw(u)
        return u

    def test_equivalent_first_parent_substitution(self):
        for reorder in (False, True):
            def run(w):
                w.reorder = reorder
                s, _, _, g = self.integration(w, hold_first=True, substitute=True)
                self.assertEqual(w.publish(g, pull=False)["outcome"], "published")
                cut = w.remove_object(w.dev, blobs(w.dev, s)["item"])
                # The substitute's way is not walked whole while the hold stands: its pending.
                answer = w.publish(g, pull=False)
                self.assertEqual((answer["outcome"], answer["posted"]), ("held", True))
                self.assertEqual(w.server.verdict(g), "pending")
                w.put_back(w.dev, cut)
                self.assertEqual(w.publish(g, pull=False)["outcome"], "published")
            with self.subTest(reorder=reorder):
                self.world(run, seed=17)

    def test_commit_cut_under_integration_hold(self):
        for side in (0, 1):
            def run(w):
                s, work, b, g = self.integration(w)
                w.publish(g, pull=False)
                self.stop(w, b)
                w.remove_object(w.dev, (s, work)[side])
                self.assertEqual(w.publish(g, pull=False)["outcome"], "held")
                self.assertEqual(w.server.verdict(g), "pending")
            with self.subTest(side=side):
                self.world(run)

    def test_unavailable_endpoint_on_hold_removal(self):
        for side in (1, 3):
            def run(w):
                s, work, b, g = self.integration(w)
                w.publish(g)
                u = self.stop(w, b)
                cut = w.remove_object(w.dev, tree(w.dev, (s, work, b, g)[side]))
                result = w.withdraw(u)
                self.assertNotIn(g, result["republish"])
                # U's hold is gone and this clone cannot tell G: the fetch's pending.
                self.assertEqual((g in result["pending"], g in result["released"]), (True, False), result)
                self.assertEqual(w.server.newest(g)["description"], vv.RECOVERY_DESCRIPTION)
                self.assertTrue(asks_fetch(result, g), result)
                w.put_back(w.dev, cut)
                self.assertIn(g, w.withdraw(u)["republish"])
            with self.subTest(side=side):
                self.world(run)

    def test_status_changes_before_judgement(self):
        for state in ("success", "pending"):
            for urls in (False, True):
                for at in (6, 7, 8):
                    def run(w):
                        s, work, b, g = self.integration(w)
                        if state == "pending":
                            z = commit(w.dev, "Z", tree(w.dev, g), b)
                            w.review(z)
                        else:
                            z = w.change(b, "Z", {"z": "z"})
                        w.send(z)
                        w.publish(g)
                        url = w.server.newest(g)["target_url"]
                        if state == "success":
                            self.stop(w, b)
                        w.server.lists_urls = urls

                        def intervene():
                            with w.server.as_actor("other"):
                                w.server.put(g, state, "other", url if state == "success" else None)
                        w.server.hold(at, intervene)
                        result = w.withdraw(z)
                        observed = at == 6 or (at == 7 and (state == "success" or not urls))
                        if state == "pending":
                            self.assertIn(g, result["republish" if observed else "kept"])
                        elif observed:
                            self.assertIn(g, result["pending"])
                    with self.subTest(state=state, urls=urls, at=at):
                        self.world(run)

    def test_pointer_final(self):
        for urls in (True, False):
            def run(w):
                h = w.change(w.base, "H", {"h": "h"})
                w.review(h)
                w.publish(h)
                g = w.change(w.base, "G", {"g": "g"})
                w.open_pull(g)
                w.server.put(g, "failure", "final")
                w.server.put(g, "success", "other", vv.target_url(w.server.full_name(), w.base, g))
                w.server.lists_urls = urls
                self.assertIn(g, w.withdraw(h)["failed"])
                self.assertEqual(w.server.verdict(g), "failure")
            with self.subTest(urls=urls):
                self.world(run)

    def test_missing_machine_final(self):
        from unittest.mock import patch
        for state in ("success", "pending", "failure"):
            def run(w):
                g = w.change(w.base, "G", {"g": "g"})
                w.open_pull(g)
                w.server.put(g, "failure", "final")
                if state != "failure":
                    w.server.put(g, state, "interrupted")
                with patch.object(vv, "read_machine_id", return_value=None):
                    result = vv.publish(str(w.dev), g, w.server, machine=None)
                self.assertEqual(result["outcome"], "withdrawn")
                self.assertEqual(w.server.verdict(g), "failure")
            with self.subTest(state=state):
                self.world(run)

    def test_observed_final_invalidates_direct_answer(self):
        from unittest.mock import patch
        for mode in ("no-queue", "always"):
            def run(w):
                g = w.change(w.base, "G", {"g": "g"})
                w.review(g)
                w.server.governance = mode
                stale = w.publish(g)
                self.assertEqual(stale["outcome"], "ungoverned")

                def fail():
                    with w.server.as_actor("other"):
                        w.server.put(g, "failure", "final")
                # Before its one read of the statuses (request 6): the failure is what it sees.
                w.server.hold(6, fail)
                original = w.rule.publish

                def stale_answer(*args, **kwargs):
                    self.assertEqual(original(*args, **kwargs)["outcome"], "withdrawn")
                    return stale
                with patch.object(w.rule, "publish", stale_answer):
                    w.publish(g, pull=False)
            with self.subTest(mode=mode):
                self.assertTrue(any(p.prop == "final" for p in _run_world(run).problems))

    def test_last_observation_of_contest(self):
        for late in ("failure", "success", None):
            def run(w):
                g = w.change(w.base, "G", {"g": "g"})
                w.review(g)
                twin = commit(w.dev, "H", tree(w.dev, g), w.base)
                w.publish(g)
                w.publish(twin)
                url = w.server.newest(g)["target_url"]

                def intervene(state="success"):
                    with w.server.as_actor("other"):
                        w.server.put(g, state, "other", url)
                def contest(c, state):
                    w.server.after_post = contest
                    if c == g and state == "failure":
                        intervene()
                w.server.after_post = contest
                if late:
                    w.server.hold(13, lambda: intervene(late))
                self.assertEqual(w.withdraw(g)["outcome"], "unconfirmed")
            with self.subTest(late=late):
                self.world(run)

    def test_named_base_after_merge_back(self):
        for loss in (True, False):
            def run(w):
                s, work, b, g = self.integration(w)
                twin = commit(w.dev, "H", tree(w.dev, g), b)
                w.review(twin)
                w.send(twin)
                w.publish(g)
                url = w.server.newest(g)["target_url"]
                back = commit(w.dev, "M", edit(w.dev, tree(w.dev, b), {"item": "back"}), b, work)
                w.send(back, branch=w.server.branch)
                if loss:
                    w.remove_object(w.dev, blobs(w.dev, s)["item"])
                    self.assertIn(g, w.withdraw(twin)["pending"])
                else:
                    w.withdraw(g)
                    w.server.put(g, "success", "interrupted", url)
                    self.assertEqual(w.publish(g, pull=False)["outcome"], "withdrawn")
            with self.subTest(loss=loss):
                self.world(run)

    def test_governed_retry_after_last_read(self):
        for state in ("pending", "failure"):
            def run(w):
                g = w.change(w.base, "G", {"g": "g"})
                w.review(g)
                w.publish(g)

                def after_read():
                    with w.server.as_actor("other"):
                        w.server.put(g, state, "late")
                w.server.hold(7, after_read)
                self.assertEqual(w.publish(g, pull=False)["outcome"], "published")
                self.assertEqual(w.server.verdict(g), state)
                self.assertEqual(w.publish(g, pull=False)["outcome"],
                                 "withdrawn" if state == "failure" else "published")
            with self.subTest(state=state):
                self.world(run)


class EvidenceBoundary(unittest.TestCase):
    world = Observation.world
    integration = Observation.integration
    stop = Observation.stop

    @logic_only(MATRIX)
    def test_descendant_and_clean_first_parent(self):
        for kind in ("clean", "same", "delta", "long", "integration-cut"):
            for action in ("withdraw", "hold", "unrelated"):
                def run(w):
                    if kind == "clean":
                        s = w.base
                        work = w.change(s, "W", {"x": "x"})
                        w.review(work)
                        b = w.on_main({"y": "y"}, "B")
                        t = w.clean(work, b)
                    else:
                        s, work, b, g = self.integration(w)
                        t = commit(w.dev, "same", tree(w.dev, g), g)
                        if kind in ("delta", "long", "integration-cut"):
                            for n in range(1 if kind == "delta" else 4):
                                last = t
                                t = w.change(last, f"T{n}", {f"a{n}": f"new-{n}"})
                                w.review(t, start=last)
                    x = commit(w.dev, "X", tree(w.dev, work), s)
                    if action == "unrelated":
                        x = w.change(b, "X", {"z": "z"})
                        w.review(x)
                    w.send(x)
                    w.send(t, branch="topic")
                    self.assertEqual(w.publish(t, pull=action != "hold")["outcome"], "published")
                    if action == "hold":
                        self.stop(w, b)
                    cut = w.remove_object(w.dev, g if kind == "integration-cut" else work)
                    if action == "hold":
                        self.assertEqual(w.publish(t, pull=False)["outcome"], "held")
                    else:
                        w.withdraw(x)
                    # Unrelated too: no way walked whole while X's mark stands (*Cannot tell*).
                    self.assertEqual(w.server.verdict(t), "pending")
                    w.put_back(w.dev, cut)
                    if action == "hold":
                        self.assertEqual(w.publish(t, pull=False)["outcome"], "held")
                    else:
                        result = w.withdraw(x)
                        if action == "unrelated":
                            self.assertIn(t, result["republish"])
                            self.assertEqual(w.publish(t, pull=False)["outcome"], "published")
                        self.assertEqual(w.server.verdict(t), "success" if action == "unrelated" else "failure")
                with self.subTest(kind=kind, action=action):
                    self.world(run, seed=17)

    @logic_only(MATRIX)
    def test_first_parent_chain_necessity(self):
        for missing in ("blob", "commit"):
            for substitute in (False, True):
                def run(w):
                    s = w.on_main({"item": "old"}, "S")
                    f = w.change(s, "F", {"x": "x"})
                    r = w.review(f)
                    w.send(f)
                    q = w.change(f, "Q", {"q": "q"})
                    work = w.change(q, "W", {"item": "ours"})
                    delta = w.review(work, after=r)
                    if substitute:
                        w.review(work)
                    b = w.on_main({"item": "theirs"}, "B")
                    proposal, _ = merge(w.dev, work, b)
                    g = commit(w.dev, "G", edit(w.dev, proposal, {"item": "resolved"}), work, b)
                    w.review(g, integration=delta)
                    w.publish(g)
                    cut = w.remove_object(w.dev, q if missing == "commit" else blobs(w.dev, s)["item"])
                    w.withdraw(f)
                    # The substitute's way is not walked whole either while F's mark stands.
                    self.assertEqual(w.server.verdict(g), "pending")
                    w.put_back(w.dev, cut)
                    result = w.withdraw(f)
                    if substitute:
                        self.assertIn(g, result["republish"])
                        self.assertEqual(w.publish(g, pull=False)["outcome"], "published")
                    self.assertEqual(w.server.verdict(g), "success" if substitute else "failure")
                with self.subTest(missing=missing, substitute=substitute):
                    self.world(run)

    @logic_only(MATRIX)
    def test_history_precedes_scan_filters(self):
        for short in (True, False):
            for state in ("pending", "success"):
                def run(w):
                    h = w.change(w.base, "H", {"h": "h"})
                    w.send(h)
                    w.review(w.change(w.base, "U", {"u": "u"}))
                    g = w.change(w.change(w.base, "O", {"o": "o"}), "G", {"g": "g"})
                    w.open_pull(g)
                    w.server.put(g, "failure", "final")
                    w.server.put(g, state, "other", vv.target_url(w.server.name, w.base, g))
                    w.server.short_lists = short
                    if state == "pending":
                        w.server.arm("statuses", 1)
                    result = w.withdraw(h)
                    self.assertEqual(g in result["failed"], short)
                    self.assertEqual(w.server.verdict(g), "failure" if short else state)
                with self.subTest(short=short, state=state):
                    self.world(run)

    @logic_only(MATRIX)
    def test_redundant_hold_after_loss(self):
        for route in ("open", "retry", "readback"):
            for reorder in (False, True):
                def run(w):
                    w.reorder = reorder
                    s, _, b, g = self.integration(w, hold_first=True, substitute=True)
                    twin = commit(w.dev, "H", tree(w.dev, g), b)
                    w.review(twin)
                    w.send(twin)
                    if route != "readback":
                        w.publish(g, pull=route == "open")
                    cut = w.remove_object(w.dev, blobs(w.dev, s)["item"])

                    def take(*_):
                        with w.server.as_actor("other"):
                            w.withdraw(twin)
                    if route == "open":
                        w.withdraw(twin)
                    else:
                        if route == "retry":
                            w.server.hold(7, take)
                        else:
                            w.server.after_post = take
                        w.publish(g, pull=False)  # the withdrawal inside it, in the same clone, answers busy
                        w.server.after_post = None
                        take()
                        self.assertEqual(w.publish(g, pull=False)["outcome"], "held")
                    # Cannot tell while the first hold stands: that hold's pending.
                    hold = next(iter(w.holds(w.dev)))
                    self.assertEqual(w.server.newest(g)["description"], vv._pending_description(hold))
                    w.put_back(w.dev, cut)
                    self.assertEqual(w.publish(g, pull=False)["outcome"], "published")
                with self.subTest(route=route, reorder=reorder):
                    self.world(run, seed=17)

    @logic_only(MATRIX)
    def test_only_success_names_base(self):
        from unittest.mock import patch
        for urls in (False, True):
            for mode in ("pending", "plain", "success", "both", "wrong-base"):
                def run(w):
                    o = w.change(w.base, "O", {"o": "o"})
                    g = w.change(o, "G", {"g": "g"})
                    w.open_pull(g)
                    w.server.put(g, "success", "other", vv.target_url(w.server.name, w.base, g))
                    w.advance(w.clean(w.track(), o, "J"), "merge-on-main")
                    w.track()
                    h = commit(w.dev, "H", tree(w.dev, g), o)
                    w.review(h)
                    w.send(h)
                    w.server.lists_urls = urls

                    def race():
                        with w.server.as_actor("other"):
                            url = vv.target_url(w.server.name, o, g)
                            if mode in ("success", "both"):
                                w.server.put(g, "success", "other", url)
                            if mode != "success":
                                w.server.put(g, "pending", "other", url if mode in ("pending", "wrong-base") else None)
                    w.server.hold(7, race)
                    if mode == "wrong-base":
                        def use_pending(sandbox, statuses, repo, head):
                            yield statuses[0], o, None
                        with patch.object(vv, "_successes_naming", use_pending):
                            self.assertIn(g, w.withdraw(h)["failed"])
                    else:
                        result = w.withdraw(h)
                        self.assertEqual(g in result["failed"], mode in ("success", "both"))
                with self.subTest(urls=urls, mode=mode):
                    if mode == "wrong-base":
                        self.assertTrue(any(p.prop == "withdrawn-b" for p in _run_world(run).problems))
                    else:
                        self.world(run)

    def test_recovery_after_missing_head_or_shallow_parent(self):
        from world import git_dir
        for missing in ("head", "shallow", "parent"):
            def run(w):
                q = w.change(w.base, "Q", {"q": "q"})
                o = w.change(q, "O", {"o": "o"})
                g = w.change(o, "G", {"g": "g"})
                w.review(g)
                w.publish(g)
                u = self.stop(w, w.base)
                cut = w.remove_object(w.dev, g if missing == "head" else q)
                shallow = git_dir(w.dev) / "shallow"
                if missing == "shallow":
                    shallow.write_text(o + "\n")
                result = w.withdraw(u)
                self.assertNotIn(g, result["republish"])
                # U's hold is gone and this clone cannot tell G: the fetch's pending.
                self.assertEqual((g in result["pending"], g in result["released"]), (True, False), result)
                self.assertEqual(w.server.newest(g)["description"], vv.RECOVERY_DESCRIPTION)
                self.assertTrue(asks_fetch(result, g), result)
                if missing == "shallow":
                    shallow.unlink()
                w.put_back(w.dev, cut)
                self.assertIn(g, w.withdraw(u)["republish"])
            with self.subTest(missing=missing):
                self.world(run)

@logic_only(MATRIX)
class MissingCommit(unittest.TestCase):
    world = Observation.world
    integration = Observation.integration
    stop = Observation.stop

    def twin_merge(self, w, *, unrelated=False):
        o = w.change(w.base, "O", {"z": "z"})
        work = w.change(o, "W", {"x": "x"})
        x = commit(w.dev, "X", tree(w.dev, work), w.base)
        w.send(x)
        if unrelated:
            w.review(w.change(w.base, "other", {"other": "other"}))
            self.stop(w, w.base)
        w.review(x)
        b = w.on_main({"y": "y"}, "B")
        g = w.clean(work, b)
        w.send(g, branch="topic")
        return work, x, b, g

    def test_equal_tree_different_request_head(self):
        for route in ("open", "held", "unrelated"):
            def run(w):
                work, x, b, g = self.twin_merge(w, unrelated=route == "unrelated")
                w.publish(g, pull=route == "open")
                if route == "held":
                    self.stop(w, b)
                cut = w.remove_object(w.dev, work)
                if route == "open":
                    self.assertIn(g, w.withdraw(x)["pending"])
                else:
                    # Unrelated too: G's way needs W and a hold stands (*Cannot tell*).
                    self.assertEqual(w.publish(g, pull=False)["outcome"], "held")
                self.assertEqual(w.server.verdict(g), "pending")
                w.put_back(w.dev, cut)
                if route == "open":
                    self.assertIn(g, w.withdraw(x)["failed"])
                else:
                    self.assertEqual(w.publish(g, pull=False)["outcome"],
                                     "published" if route == "unrelated" else "held")
            with self.subTest(route=route):
                self.world(run)

    def test_impossible_fork(self):
        for held in ("wrong", "right"):
            def run(w):
                q = w.on_main({"a": "a"}, "Q")
                s = w.on_main({"z": "z"}, "S")
                work = w.change(s, "W", {"x": "x"})
                x = commit(w.dev, "X", tree(w.dev, work), w.base)
                w.review(work if held == "right" else x)
                b = w.on_main({"y": "y"}, "B")
                self.stop(w, b)
                w.review(x if held == "right" else work)
                g = w.clean(work, b)
                w.send(g, branch="topic")
                if held == "wrong":
                    w.publish(g, pull=False)
                else:
                    w.server.put(g, "success", "other", vv.target_url(w.server.name, b, g))
                cut = w.remove_object(w.dev, q)
                # Wrong too: the merge base is not walked without Q, and a hold stands.
                answer = w.publish(g, pull=False)
                self.assertEqual(answer["outcome"], "held")
                self.assertEqual(w.server.verdict(g), "pending")
                w.put_back(w.dev, cut)
                self.assertEqual(w.publish(g, pull=False)["outcome"],
                                 "held" if held == "right" else "published")
            with self.subTest(held=held):
                self.world(run)

    def test_direct_base_missing(self):
        for at in ("parent", "older"):
            def run(w):
                s = w.on_main({"s": "s"}, "S")
                b = w.on_main({"b": "b"}, "B")
                g = w.change(b, "G", {"g": "g"})
                w.review(g)
                w.send(g, branch="topic")
                w.publish(g, pull=False)
                self.stop(w, b)
                w.remove_object(w.dev, b if at == "parent" else s)
                self.assertEqual(w.publish(g, pull=False)["outcome"], "held")
                self.assertEqual(w.server.verdict(g), "pending")
            with self.subTest(at=at):
                self.world(run)

    def test_marked_input_disables_integration_hold(self):
        for opened in (True, False):
            def run(w):
                s, work, b, g = self.integration(w)
                x = commit(w.dev, "X", tree(w.dev, work), s)
                w.send(x)
                w.publish(g, pull=False)
                u = self.stop(w, b)
                if opened:
                    w.server.add_pull(g)
                cut = w.remove_object(w.dev, work)
                w.withdraw(x)
                # Not walked whole, so not false yet; U's hold stands: its pending.
                if opened:
                    self.assertEqual(w.server.newest(g)["description"], vv._pending_description(u))
                else:
                    self.assertEqual(w.publish(g, pull=False)["outcome"], "held")
                w.put_back(w.dev, cut)
                self.assertEqual(w.publish(g, pull=False)["outcome"], "withdrawn")
            with self.subTest(opened=opened):
                self.world(run)

    def test_final_visible_by_held_readback(self):
        for short in (True, False):
            for at in (0, 7, 8, 9):
                def run(w):
                    g = w.change(w.change(w.base, "O", {"o": "o"}), "G", {"g": "g"})
                    w.review(g)
                    w.publish(g)
                    w.server.short_lists = short
                    u = w.change(w.base, "U", {"u": "u"})
                    w.send(u)
                    w.server.arm("statuses", 1)

                    def final():
                        with w.server.as_actor("other"):
                            w.server.put(g, "failure", "final")
                    if at:
                        w.server.hold(at, final)
                    w.withdraw(u)
                    self.assertEqual(w.server.verdict(g), "failure" if at else "pending")
                with self.subTest(short=short, at=at):
                    self.world(run)

    def test_contested_sibling(self):
        for attempts in (2, 3):
            def run(w):
                g = w.change(w.base, "G", {"g": "g"})
                w.review(g)
                w.publish(g)
                url = w.server.newest(g)["target_url"]
                u = w.change(w.base, "U", {"u": "u"})
                w.send(u)
                w.server.arm("statuses", 1)

                def compete():
                    with w.server.as_actor("other"):
                        w.server.put(g, "success", "other", url)
                for at in (9, 11, 13)[:attempts]:
                    w.server.hold(at, compete)
                self.assertEqual(w.withdraw(u)["outcome"], "unconfirmed" if attempts == 3 else "unread")
            with self.subTest(attempts=attempts):
                self.world(run)

    def test_named_history_boundary(self):
        for at in (0, 2, 5, 6):
            def run(w):
                o = w.change(w.base, "O", {"o": "o"})
                g = w.change(o, "G", {"g": "g"})
                r = w.review(g)
                w.send(g)
                w.advance(w.clean(w.track(), o, "J"), "merge-on-main")

                def success():
                    with w.server.as_actor("other"):
                        w.server.put(g, "success", "other", vv.target_url(w.server.name, w.base, g))
                if at:
                    w.server.hold(at, success)
                self.assertEqual(w.withdraw(g)["marked"], [r] if at in (2, 5) else [])
            with self.subTest(at=at):
                self.world(run)


@logic_only(MATRIX)
class ObservationCut(unittest.TestCase):
    world = MissingCommit.world
    twin_merge = MissingCommit.twin_merge
    stop = MissingCommit.stop

    def test_direct_survivor(self):
        def run(w):
            work, x, b, g = self.twin_merge(w)
            self.stop(w, b)
            w.review(g)
            w.publish(g, pull=False)
            cut = w.remove_object(w.dev, work)
            # G's base is not verified without W, and the hold stands: cannot tell.
            answer = w.publish(g, pull=False)
            self.assertEqual(answer["outcome"], "held", answer)
            self.assertEqual(w.server.verdict(g), "pending")
            w.put_back(w.dev, cut)
            self.assertEqual(w.publish(g, pull=False)["outcome"], "published")
        self.world(run)

    def contest(self, w, head, base):
        def fight(oid, state):
            if oid == head:
                with w.server.as_actor("other"):
                    w.server.put(head, "success", "other", vv.target_url(w.server.name, base, head))
            w.server.after_post = fight
        w.server.after_post = fight

    def test_contest_and_error(self):
        def run(w):
            work, x, b, g = self.twin_merge(w)
            w.publish(g)
            w.remove_object(w.dev, work)
            self.contest(w, x, w.base)
            result = w.withdraw(x)
            self.assertEqual(result["outcome"], "unconfirmed", result)
            self.assertIn(x[:12], result["reason"])
        self.world(run)

    def test_buried_failure(self):
        for urls in (True, False):
            def run(w):
                work, x, b, g = self.twin_merge(w)
                w.publish(g)
                url = w.server.newest(g)["target_url"]
                w.server.lists_urls = urls
                w.server.put(g, "failure", "final")
                w.server.put(g, "success", "cover", url)
                u = w.change(b, "U", {"u": "u"})
                w.send(u)
                w.remove_object(w.dev, u)
                w.remove_object(w.dev, work)
                w.withdraw(u)
                # G cannot be told while U's hold stands: its pending shows the failure under
                # it, which is final (*Final*), whatever the listing gave.
                self.assertEqual(w.server.verdict(g), "failure")
            with self.subTest(urls=urls):
                self.world(run)

    def test_compare_cut(self):
        for at in (0, 3, 4, 5, 6):
            def run(w):
                work = w.change(w.base, "W", {"x": "x"})
                rid = w.review(work)
                b = w.on_main({"y": "y"}, "B")
                g = w.clean(work, b)
                w.send(g)
                j = w.clean(b, work, "J")
                if at:
                    w.server.hold(at, lambda: w.advance(j, "merge-on-main"))
                self.assertEqual(w.withdraw(g)["marked"], [] if at == 3 else [rid])
            with self.subTest(at=at):
                self.world(run)

    def test_off_list(self):
        def run(w):
            a = w.change(w.base, "A", {"a": "a"})
            h = w.change(a, "H", {"h": "h"})
            w.review(h)
            w.send(h, branch="outside")
            w.publish(h, pull=False)
            work, x, b, g = self.twin_merge(w)
            w.publish(g)
            o = git(w.dev, "rev-parse", work + "^")
            for oid in (work, o, a):
                w.remove_object(w.dev, oid)
            self.assertEqual(w.withdraw(x)["outcome"], "withdrawn")
            self.assertEqual(w.server.verdict(h), "success")
        self.world(run)

    def test_shared_retry(self):
        def run(w):
            work, x, b, g = self.twin_merge(w)
            w.publish(g)
            gg = commit(w.dev, "GG", tree(w.dev, g), work, b)
            w.publish(gg)
            u = w.change(b, "U", {"u": "u"})
            w.send(u)
            w.remove_object(w.dev, u)
            w.remove_object(w.dev, work)
            w.withdraw(u)
            self.assertEqual([w.server.verdict(h) for h in (g, gg)], ["pending", "pending"])
        self.world(run)

    def test_contest_other_head(self):
        def run(w):
            work, x, b, g = self.twin_merge(w)
            w.publish(g)
            k = w.change(b, "K", {"k": "k"})
            w.review(k)
            w.publish(k)
            u = w.change(b, "U", {"u": "u"})
            w.send(u)
            w.remove_object(w.dev, u)
            w.remove_object(w.dev, work)
            self.contest(w, k, b)
            result = w.withdraw(u)
            self.assertEqual(result["outcome"], "unconfirmed", result)
        self.world(run)



class ObjectBackWithinCall(unittest.TestCase):
    """An object git did not have for one evaluation of a call and has for the next, as a
    fetch in another worktree of the clone would do: the lock holds the plugin's commands,
    not git's (*Cannot tell is `pending`*)."""

    def test_covered_with_the_marks_and_nothing_held_is_shown(self):
        from unittest.mock import patch
        for command in ("withdraw", "publish"):
            def run(w):
                s, _, b, g = Observation.integration(None, w)
                w.publish(g)
                x = w.change(b, "X", {"x": "x"})
                w.review(x)
                w.publish(x)
                cut = w.remove_object(w.dev, blobs(w.dev, s)["item"])
                if command == "publish":
                    w.withdraw(x)  # X's mark stands; G cannot be told without the blob
                    self.assertEqual(w.server.verdict(g), "pending")
                original, first = vv._evaluate_covers, []

                def evaluate(sandbox, receipts, commit, base, **asked):
                    cov = original(sandbox, receipts, commit, base, **asked)
                    if commit == g and not first:
                        first.append(cov.covered)
                        w.put_back(w.dev, cut)  # back before the next evaluation of G
                    return cov
                with patch.object(vv, "_evaluate_covers", evaluate):
                    if command == "withdraw":
                        self.assertIn(g, w.withdraw(x)["kept"])
                    else:
                        self.assertEqual(w.publish(g, pull=False)["outcome"], "published")
                self.assertEqual(first, [False])
                self.assertEqual(w.server.verdict(g), "success")
            with self.subTest(command=command):
                w = _run_world(run)
                # The instrument's own put-back is the one write the World sees in the call.
                rest = [p for p in w.problems if p.prop != "writes"]
                self.assertFalse(rest, rest)


class RefusalKeepsItsStop(unittest.TestCase):
    world = Recovery.world

    def test_a_question_met_naming_the_cure_is_in_unanswered(self):
        """A refusal whose cure meets what git does not answer (the merge of an unreviewed
        integration, one blob of its side gone) names it in `unanswered`, with the fetch."""
        def run(w):
            s = w.on_main({"item": "old"}, "S")
            work = w.change(s, "W", {"item": "ours"})
            b = w.on_main({"item": "theirs"}, "B")
            proposal, _ = merge(w.dev, work, b)
            h = commit(w.dev, "H", edit(w.dev, proposal, {"item": "resolved"}), work, b)
            w.send(h, branch="topic")
            w.remove_object(w.dev, blobs(w.dev, work)["item"])
            answer = w.publish(h, pull=False)
            self.assertEqual(answer["outcome"], "refused", answer)
            self.assertTrue(answer["unanswered"], answer)
            self.assertTrue(all(q["cure"].startswith("fetch") and q["question"] in answer["reason"]
                                for q in answer["unanswered"]), answer)
        self.world(run)
