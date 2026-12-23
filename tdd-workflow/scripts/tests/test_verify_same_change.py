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
        rid, extra = self.start(*kind, main=main), ()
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
        code, said = self.run_it("review-end", rid, "READY", "--reviewer", "native", thread="author")
        self.assertIn("ended READY by native", said)


if __name__ == "__main__":
    unittest.main()
