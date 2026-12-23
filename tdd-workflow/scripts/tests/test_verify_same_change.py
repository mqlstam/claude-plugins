"""A verdict that survives a rebase, a squash or a new base (rule 4), and who ends a review (owner, 2026-12-23).

Real git and the real commands: `review-start` in the author's conversation, `review-end` in the reader's."""
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "verify-state.py"
sys.path.insert(0, str(HERE.parent))
import verify_verdict as vv  # noqa: E402

READER = "attested:claudeAgent:claude-opus-5-6"
THREAD = "thread:delegated-task:command%3Amcp%3A38b0%3Adelegate-task%3A"


class SameChange(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "clone"
        self.repo.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "CLAUDE", "T3CODE"))}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="a", GIT_AUTHOR_EMAIL="a@invalid",
                        GIT_COMMITTER_NAME="a", GIT_COMMITTER_EMAIL="a@invalid")
        self.git("init", "-q", "-b", "main")
        self.main0 = self.save({"a.txt": "1\n2\n3\n4\n5\n6\n7\n8\n", "gone.txt": "old\n", "rule.md": "a rule\n", "lock.json": "{}\n", "other.txt": "x\n"})
        self.git("switch", "-qc", "lane")
        self.head = self.save({"a.txt": "1\n2\n3\n4\n5\n6\n7\nEIGHT\n", "gone.txt": None, "app/(new)/n e w.txt": "new\n"})

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, env=self.env, check=True, capture_output=True, text=True).stdout.strip()

    def save(self, files, message="work"):
        for name, text in files.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.unlink() if text is None else path.write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def run_it(self, *args, thread):
        res = subprocess.run([sys.executable, "-B", str(SCRIPT), *args], cwd=self.repo, capture_output=True, text=True,
                             env={**self.env, **({"T3CODE_THREAD_ID": thread} if thread else {})})
        return res.returncode, res.stdout + res.stderr

    def start(self, *kind, main=None):
        code, said = self.run_it("review-start", *(kind or ("--full",)), "--main", main or self.main0, "--reader", READER, thread="author")
        self.assertEqual(code, 0, said)
        return re.search(r"^review ([0-9a-f]{16})", said, re.M)[1]

    def read(self, *kind, main=None, verdict="READY", listing=None):
        rid, extra = self.start(*kind, main=main), ("--read-list", "none")
        if listing:
            (self.repo.parent / "read.txt").write_text(listing)
            extra = ("--read-list", str(self.repo.parent / "read.txt"))
        code, said = self.run_it("review-end", rid, verdict, *extra, thread=THREAD + "verify-r1")
        self.assertEqual(code, 0, said)
        self.assertIn(f"ended {verdict} by {READER}:verify-r1", said)
        return rid

    def on_main(self, files):
        self.git("switch", "-q", "main")
        tip = self.save(files, "main moves on")
        self.git("switch", "-q", "lane")
        return tip

    def covered(self, commit, base):
        out = vv.covers(str(self.repo), commit, base)
        self.assertEqual(out["unanswered"], [])
        return out["how"] if out["covered"] else None

    def rebased(self, tip):
        self.git("rebase", "-q", tip)
        return self.git("rev-parse", "HEAD")

    def test_the_same_change_on_another_base_keeps_the_verdict(self):
        first = self.read()
        tip = self.on_main({"other.txt": "main's own\n"})
        head = self.rebased(tip)
        self.assertNotEqual(head, self.head)
        out = vv.covers(str(self.repo), head, tip)
        self.assertEqual((out["how"], out["receipts"]), ("same change reviewed", [first]))
        self.git("reset", "-q", "--soft", tip)
        self.git("commit", "-qm", "squashed")
        self.assertEqual(self.covered(self.git("rev-parse", "HEAD"), tip), "same change reviewed")
        # What is added after the rebase takes a review of its own, and no more than that.
        fixed = self.save({"a.txt": "1\n2\n3\n4\n5\n6\nseven\nEIGHT\n"})
        self.assertIsNone(self.covered(fixed, tip))
        self.read("--delta", "--from", "HEAD~1", main=tip)
        self.assertEqual(self.covered(fixed, tip), "reviewed")

    def test_a_reviewed_file_main_changed_ends_it(self):
        self.read()
        tip = self.on_main({"a.txt": "ONE\n2\n3\n4\n5\n6\n7\n8\n"})
        merged = self.git("merge-tree", "--write-tree", self.head, tip)
        merge = self.git("commit-tree", merged, "-p", self.head, "-p", tip, "-m", "merge main")
        self.assertEqual(self.covered(merge, tip), "clean merge of main")  # as before: the queue judges the merged result
        self.assertIsNone(self.covered(self.rebased(tip), tip))

    def test_a_file_more_or_less_or_another_mode_ends_it(self):
        self.read()
        tip = self.on_main({"other.txt": "main's own\n"})
        head = self.rebased(tip)
        for change in ({"rule.md": "another rule\n"}, {"gone.txt": "old\n"}, {"app/(new)/n e w.txt": "newer\n"}):
            self.assertIsNone(self.covered(self.save(change), tip), change)
            self.git("reset", "-q", "--hard", head)
        (self.repo / "a.txt").chmod(0o755)
        self.assertIsNone(self.covered(self.save({}), tip))

    def test_a_reviewed_file_main_renamed_or_generated_again_ends_it(self):
        self.save({"lock.json": '{"mine": 1}\n'})
        self.read()
        for files in ({"lock.json": '{"main": 1}\n'}, {"a.txt": None, "b.txt": "1\n2\n3\n4\n5\n6\n7\n8\n"}):
            self.git("switch", "-q", "main")
            self.git("reset", "-q", "--hard", self.main0)
            tip = self.on_main(files)
            mine = {p: self.git("show", f"lane:{p}") + "\n" for p in ("a.txt", "lock.json", "app/(new)/n e w.txt")}
            self.git("switch", "-qC", "again", tip)
            self.assertIsNone(self.covered(self.save({**mine, "gone.txt": None}), tip), files)
            self.git("switch", "-q", "lane")

    def test_a_file_the_reader_recorded_must_be_as_it_was(self):
        self.read(listing="rule.md\n\n")
        same = self.on_main({"other.txt": "main's own\n"})
        head = self.rebased(same)
        self.assertEqual(self.covered(head, same), "same change reviewed")
        tip = self.on_main({"rule.md": "main's new rule\n"})
        head = self.rebased(tip)
        self.assertIsNone(self.covered(head, tip))
        self.read(main=tip)
        self.assertEqual(self.covered(head, tip), "reviewed")

    def test_a_review_that_asked_for_a_fix_carries_nothing(self):
        self.read(verdict="NEEDS_FIX")
        tip = self.on_main({"other.txt": "main's own\n"})
        self.assertIsNone(self.covered(self.rebased(tip), tip))

    def test_a_later_needs_fix_closes_the_change_until_its_reread(self):
        def merged(tip):
            tree = self.git("merge-tree", "--write-tree", self.head, tip)
            return self.git("commit-tree", tree, "-p", self.head, "-p", tip, "-m", "merge main")

        def squashed(tip):
            self.rebased(tip)
            self.git("reset", "-q", "--soft", tip)
            self.git("commit", "-qm", "squashed")
            return self.git("rev-parse", "HEAD")

        ways = {"the same commit": lambda tip: self.head, "a rebase": self.rebased, "a squash": squashed, "a clean merge": merged}
        for n, (name, moved) in enumerate(ways.items()):
            with self.subTest(name):
                if n:
                    self.setUp()
                self.read()
                tip = self.main0 if name == "the same commit" else self.on_main({"other.txt": "main's own\n"})
                head = moved(tip)
                self.assertIsNotNone(self.covered(head, tip))
                # A merge is read at the commit under it, every other head as itself.
                at, main = (self.head, self.main0) if name == "a clean merge" else (head, tip)
                finding = self.read("--full", "--commit", at, main=main, verdict="NEEDS_FIX")
                self.assertIsNone(self.covered(head, tip))
                code, said = self.run_it("review-start", "--full", "--commit", at, "--main", main, thread="author")
                self.assertEqual(code, 1, "a fresh review would not settle it")
                self.assertIn(f"`review-start --delta {finding} --commit {at}`", said)
                self.read("--delta", finding, "--commit", at, main=main)
                self.assertIsNotNone(self.covered(head, tip))

    def refused(self, *kind, main=None):
        """What `review-start` says when it refuses a review that would not count."""
        code, said = self.run_it("review-start", *kind, "--main", main or self.main0, thread="author")
        self.assertEqual(code, 1, said)
        return said

    def test_a_deltas_needs_fix_closes_the_whole_change_until_its_reread(self):
        def course():
            self.read(verdict="NEEDS_FIX")
            head = self.save({"a.txt": "1\n2\n3\n4\n5\n6\nseven\nEIGHT\n"})
            return head, self.read("--delta", verdict="NEEDS_FIX")

        head, finding = course()
        self.assertIn(f"`review-start --delta {finding}", self.refused("--full"))
        tip = self.on_main({"other.txt": "main's own\n"})
        rebased = self.rebased(tip)  # the delta showed only the last step, its course the whole change
        self.assertIn(f"`review-start --delta {finding}", self.refused("--full", main=tip))
        self.assertIsNone(self.covered(rebased, tip))
        self.read("--delta", finding, main=tip)
        self.assertEqual(self.covered(rebased, tip), "same change reviewed")
        self.assertEqual(self.covered(head, self.main0), "reviewed")

    def test_a_deltas_finding_counts_after_a_merge_of_main_before_it(self):
        self.read()
        tip = self.on_main({"other.txt": "main's own\n"})
        self.git("merge", "-q", "--no-edit", tip)  # covered, though no review ended on its tree
        self.save({"a.txt": "1\n2\n3\n4\n5\n6\nseven\nEIGHT\n"})
        finding = self.read("--delta", "--from", "HEAD~1", main=tip, verdict="NEEDS_FIX")
        merged = self.git("rev-parse", "HEAD")
        tip = self.on_main({"rule.md": "main's new rule\n"})
        for move in ("merge", "rebase", "squash"):
            with self.subTest(move):
                self.git("reset", "-q", "--hard", merged)
                self.git("merge", "-q", "--no-edit", tip) if move == "merge" else self.rebased(tip)
                if move == "squash":
                    self.git("reset", "-q", "--soft", tip)
                    self.git("commit", "-qm", "squashed")
                self.assertIn(f"`review-start --delta {finding}", self.refused("--full", main=tip))

    def test_a_commit_on_top_does_not_pass_a_finding_over(self):
        self.read()
        seen = self.save({"a.txt": "1\n2\n3\n4\n5\n6\nseven\nEIGHT\n"})
        late = self.start("--full")
        self.read("--delta", "--from", "HEAD~1")
        self.assertEqual(self.covered(seen, self.main0), "reviewed")
        self.run_it("review-end", late, "NEEDS_FIX", "--read-list", "none", thread="reader")
        top = self.save({"other.txt": "unrelated\n"})
        self.assertIn(f"`review-start --delta {late}", self.refused("--delta", "--from", seen))
        self.read("--delta", late)  # the reader of the finding reads on: this answers it
        self.assertEqual(self.covered(top, self.main0), "reviewed")

    def test_two_findings_on_one_change_are_settled_one_by_one(self):
        first, second = self.start(), self.start()
        for rid in (first, second):
            self.run_it("review-end", rid, "NEEDS_FIX", "--read-list", "none", thread="reader")
        self.read("--delta", first)
        self.assertIsNone(self.covered(self.head, self.main0))
        self.assertIn(f"`review-start --delta {second}", self.refused("--full"))
        self.read("--delta", second)
        self.assertEqual(self.covered(self.head, self.main0), "reviewed")

    def test_a_reread_is_accepted_where_main_changed_a_file_the_reader_listed(self):
        finding = self.read(listing="rule.md\n", verdict="NEEDS_FIX")
        tip = self.on_main({"rule.md": "main's new rule\n"})
        head = self.rebased(tip)
        self.assertIn(f"`review-start --delta {finding}", self.refused("--full", main=tip))
        self.read("--delta", finding, main=tip)
        self.assertIsNone(self.covered(head, tip))  # the finding is settled; what main changed is still to be read
        self.read("--full", main=tip)
        self.assertEqual(self.covered(head, tip), "reviewed")

    def test_a_reread_on_another_base_shows_the_findings_own_trees(self):
        self.read()
        finding = self.read("--full", "--commit", self.head, verdict="NEEDS_FIX")
        tip = self.on_main({"other.txt": "main's own\n"})
        head = self.rebased(tip)
        self.assertIsNone(self.covered(head, tip))
        rid = self.start("--delta", finding, "--commit", head, main=tip)
        said = self.run_it("review-end", rid, "READY", "--read-list", "none", thread="reader")[1]
        self.assertIn("ended READY", said)
        reviews = vv._load_receipts(self.repo / ".git", machine=vv.read_machine_id())
        self.assertEqual((reviews[rid].base, reviews[rid].tree), (reviews[finding].base, reviews[finding].tree))
        self.assertEqual(self.covered(head, tip), "same change reviewed")

    def test_the_fix_of_a_finding_is_covered_and_the_commit_before_it_is_not(self):
        self.read()
        finding = self.read(verdict="NEEDS_FIX")
        fixed = self.save({"a.txt": "1\n2\n3\n4\n5\n6\nseven\nEIGHT\n"})
        self.read("--delta", finding)
        self.assertEqual(self.covered(fixed, self.main0), "reviewed")
        self.assertIsNone(self.covered(self.head, self.main0))

    def test_an_integration_review_counts_only_after_the_last_needs_fix_on_the_merge(self):
        def review(rid, verdict, ended):
            return vv._Receipt(rid, "integration", "merged", "tree", None, "m", (), verdict, "native", ended)

        early, late, broken = "2026-12-23T01:00:00+00:00", "2026-12-23T02:00:00+00:00", "yesterday"
        for ready, rejected, counts in ((late, early, True), (early, late, False), (late, late, False), (late, broken, False)):
            receipts = {"r": review("r", "READY", ready), "f": review("f", "NEEDS_FIX", rejected)}
            self.assertEqual(vv._integration_reviews(receipts, "merged", "tree"), ["r"] if counts else [], (ready, rejected))

    def test_the_reader_says_what_else_was_read(self):
        rid = self.start()
        code, said = self.run_it("review-end", rid, "READY", thread="reader")
        self.assertEqual(code, 1)
        self.assertIn("`--read-list <file>`", said)
        self.assertIn("`--read-list none`", said)
        self.run_it("review-end", rid, "READY", "--read-list", "none", thread="reader")
        self.assertIn('"read": []', (self.repo / ".git" / "verify-reviews" / f"{rid}.receipt.json").read_text())

    def test_the_reader_is_named_and_the_author_is_refused(self):
        rid = self.start()
        for extra in ((), ("--reviewer", READER + ":verify-r1")):
            code, said = self.run_it("review-end", rid, "READY", *extra, thread="author")
            self.assertEqual(code, 1)
            self.assertIn("this conversation started the review, so it is its author", said)
        code, said = self.run_it("review-end", rid, "READY", thread=None)
        self.assertIn("`--reviewer attested:<provider>:<model>:<clientRequestId>`", said)
        (self.repo.parent / "read.txt").write_text("no/such.file\n")
        code, said = self.run_it("review-end", rid, "READY", "--read-list", str(self.repo.parent / "read.txt"), thread="reader")
        self.assertEqual(code, 1)
        self.assertIn("no file of the tree under review: no/such.file", said)
        code, said = self.run_it("review-end", rid, "READY", "--reviewer", "native", "--read-list", "none", thread="author")
        self.assertIn("ended READY by native", said)


if __name__ == "__main__":
    unittest.main()
