"""A VERIFY verdict exists only as the end of a review of exactly those contents.

Each case is a sequence the worker's transcripts showed (2026-11-12..12-12): a refusal
of `check` or `integrate`, then a `record` with no reviewer in between. 185 of 238 such
records had none. These run through the CLI in real git repositories."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reviewing import end, reviewed_record, start  # noqa: E402

SCRIPT = Path(__file__).resolve().parents[1] / "verify-state.py"


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class Binding(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "repo"
        origin = Path(self.tmp.name) / "origin.git"
        git(self.tmp.name, "init", "-q", "--bare", "-b", "main", str(origin))
        git(self.tmp.name, "init", "-q", "-b", "main", str(self.root))
        for key, value in (("user.email", "t@example.org"), ("user.name", "t"), ("commit.gpgsign", "false")):
            git(self.root, "config", key, value)
        git(self.root, "remote", "add", "origin", str(origin))
        (self.root / ".gitignore").write_text(".claude/\n")
        (self.root / "app.py").write_text("a = 1\n")
        (self.root / "shared.py").write_text("s = 'base'\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")
        git(self.root, "push", "-q", "origin", "main")
        git(self.root, "fetch", "-q", "origin")
        git(self.root, "checkout", "-q", "-b", "feature")
        (self.root / "app.py").write_text("a = 2\n")

    def tearDown(self):
        self.tmp.cleanup()

    def run_(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.root, capture_output=True, text=True)

    def code(self, *args):
        return self.run_(*args).returncode

    def refused(self, *args, says=()):
        result = self.run_(*args)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        for needle in says:
            self.assertIn(needle, result.stdout)
        return result.stdout

    def state(self):
        return json.loads((self.root / ".claude" / ".verify-state.json").read_text())

    # --- the shortcut is gone -------------------------------------------------------

    def test_missing_then_record_is_refused(self):
        # Worker: 96 records after "no VERIFY verdict" with no reviewer between.
        self.refused("check", says=("missing",))
        self.refused("record", says=("no reviewer's READY receipt", "review-start"))
        self.assertFalse((self.root / ".claude" / ".verify-state.json").exists())

    def test_mismatch_then_record_is_refused_and_a_delta_review_covers(self):
        # Worker: 49 records after "differs from what VERIFY reviewed", most within 1-3 s.
        self.assertEqual(reviewed_record(self.run_).returncode, 0)
        (self.root / "app.py").write_text("a = 3\n")
        self.refused("check", says=("modified: app.py", "review-start --delta"))
        self.refused("record", says=("no reviewer's READY receipt",))
        review_id, out = start(self.run_, "--delta")
        self.assertIn("app.py", out.split("Paths to read")[1])
        self.assertNotIn("shared.py", out.split("Paths to read")[1])
        end(self.run_, review_id)
        self.assertEqual(self.code("record"), 0)
        self.assertEqual(self.code("check"), 0)
        self.assertEqual(self.state()["review"]["kind"], "delta")

    def test_a_ready_receipt_for_other_contents_does_not_cover(self):
        review_id, _ = start(self.run_)
        (self.root / "app.py").write_text("a = 'edited after the review started'\n")
        end(self.run_, review_id)
        self.refused("record", says=("no reviewer's READY receipt",))

    def test_an_edit_during_the_review_cannot_change_what_was_read(self):
        # The reviewer reads the request's tree; an edit restored before the end is
        # neither in it nor able to make the receipt cover something else.
        review_id, out = start(self.run_)
        tree = out.split("tree ")[1].split(",")[0].split()[0]
        (self.root / "app.py").write_text("a = 'B'\n")
        self.assertEqual(git(self.root, "show", f"{tree}:app.py"), "a = 2")
        (self.root / "app.py").write_text("a = 2\n")
        end(self.run_, review_id)
        self.assertEqual(self.code("record"), 0)

    def test_needs_fix_then_a_fix_and_a_delta_ready_covers(self):
        review_id, _ = start(self.run_)
        end(self.run_, review_id, "NEEDS_FIX")
        self.refused("record")
        (self.root / "app.py").write_text("a = 'fixed'\n")
        delta, out = start(self.run_, "--delta")
        self.assertIn(f"after review {review_id}", out)
        end(self.run_, delta)
        self.assertEqual(self.code("record"), 0)

    def test_a_delta_with_nothing_changed_is_refused(self):
        # Otherwise a NEEDS_FIX could be turned READY without a change to read.
        review_id, _ = start(self.run_)
        end(self.run_, review_id, "NEEDS_FIX")
        self.refused("review-start", "--delta", says=("nothing changed",))

    def test_a_delta_needs_an_ended_review_to_extend(self):
        self.refused("review-start", "--delta", says=("review-start --full",))
        review_id, _ = start(self.run_)
        (self.root / "app.py").write_text("a = 4\n")
        self.refused("review-start", "--delta", review_id, says=("no request or no receipt",))

    def test_a_legacy_verdict_still_checks_but_is_never_extended(self):
        contents = json.loads(subprocess.run(
            [sys.executable, "-c", "import importlib.util,json,sys;"
             f"s=importlib.util.spec_from_file_location('v',{str(SCRIPT)!r});m=importlib.util.module_from_spec(s);"
             "s.loader.exec_module(m);from pathlib import Path;print(json.dumps(m.tree_contents(Path('.'))))"],
            cwd=self.root, capture_output=True, text=True, check=True).stdout)
        import hashlib
        lines = "".join(f"{entry} {path}\n" for path, entry in sorted(contents.items()))
        (self.root / ".claude").mkdir()
        (self.root / ".claude" / ".verify-state.json").write_text(json.dumps({
            "format": 5, "verdict": "READY", "headSha": git(self.root, "rev-parse", "HEAD"),
            "treeDigest": hashlib.sha256(lines.encode()).hexdigest(), "contents": contents, "accepted": []}))
        self.assertEqual(self.code("check"), 0)
        (self.root / "app.py").write_text("a = 5\n")
        self.refused("review-start", "--delta", says=("review-start --full",))

    def test_a_receipt_is_written_once(self):
        review_id, _ = start(self.run_)
        end(self.run_, review_id, "NEEDS_FIX")
        self.refused("review-end", review_id, "READY", "--reviewer", "native", says=("already ended",))

    def test_review_end_names_its_reviewer(self):
        review_id, _ = start(self.run_)
        self.refused("review-end", review_id, "READY", "--reviewer", "me", says=("--reviewer names the run",))
        self.assertEqual(self.code("review-end", review_id, "READY", "--reviewer", "attested:codex:verify-r1"), 0)
        self.assertEqual(self.code("record"), 0)
        self.assertEqual(self.state()["review"]["reviewer"], "attested:codex:verify-r1")

    def test_review_state_stays_out_of_the_checkout(self):
        review_id, _ = start(self.run_)
        common = Path(git(self.root, "rev-parse", "--path-format=absolute", "--git-common-dir"))
        self.assertTrue((common / "verify-reviews" / f"{review_id}.json").is_file())
        self.assertEqual(git(self.root, "status", "--porcelain", "--ignored", "--", ".claude"), "")

    # --- integration of main ---------------------------------------------------------

    def main_moves(self, content):
        git(self.root, "checkout", "-q", "main")
        (self.root / "shared.py").write_text(content)
        git(self.root, "commit", "-q", "-am", "main moves")
        git(self.root, "push", "-q", "origin", "main")
        git(self.root, "fetch", "-q", "origin")
        git(self.root, "checkout", "-q", "feature")

    def test_a_clean_integration_needs_no_review(self):
        self.assertEqual(reviewed_record(self.run_).returncode, 0)
        git(self.root, "commit", "-q", "-am", "feature")
        self.main_moves("s = 'main'\n")
        git(self.root, "merge", "-q", "--no-edit", "origin/main")
        self.assertEqual(self.code("integrate"), 0)
        self.assertEqual(self.code("check", "--commit", "HEAD"), 0)

    def conflict_merge(self):
        (self.root / "shared.py").write_text("s = 'feature'\n")
        self.assertEqual(reviewed_record(self.run_).returncode, 0)
        git(self.root, "commit", "-q", "-am", "feature")
        self.main_moves("s = 'main'\n")
        subprocess.run(["git", "merge", "--no-edit", "origin/main"], cwd=self.root, capture_output=True)
        (self.root / "shared.py").write_text("s = 'resolved'\n")
        git(self.root, "add", "shared.py")
        git(self.root, "commit", "-q", "--no-edit")

    def test_a_conflict_then_record_is_refused_and_an_integration_review_covers(self):
        # Worker: 28 records after "the merge had conflicts" with no reviewer between.
        self.conflict_merge()
        digest = self.state()["treeDigest"]
        self.refused("integrate", says=("conflicted: shared.py", "review-start\n--integration"))
        self.refused("record", says=("no reviewer's READY receipt",))
        review_id, out = start(self.run_, "--integration")
        self.assertEqual(out.split("Paths to read")[1].split(), ["(1):", "shared.py"])
        end(self.run_, review_id)
        self.assertEqual(self.code("record"), 0)
        self.assertEqual(self.code("check", "--commit", "HEAD"), 0)
        self.assertEqual(self.state()["treeDigest"], digest)
        self.assertEqual(self.state()["accepted"][-1]["review"]["id"], review_id)

    def test_an_integration_review_needs_a_clean_checkout(self):
        self.conflict_merge()
        (self.root / "shared.py").write_text("s = 'unstaged correction'\n")
        self.refused("review-start", "--integration", says=("must equal HEAD",))

    def test_an_integration_receipt_does_not_cover_a_moved_head(self):
        self.conflict_merge()
        review_id, _ = start(self.run_, "--integration")
        end(self.run_, review_id)
        (self.root / "app.py").write_text("a = 'after the merge review'\n")
        git(self.root, "commit", "-q", "-am", "later")
        self.refused("record")


if __name__ == "__main__":
    unittest.main()
