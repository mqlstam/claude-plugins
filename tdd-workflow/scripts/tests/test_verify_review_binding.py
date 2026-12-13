"""A VERIFY verdict exists only as the end of a review of exactly those contents.

Each case is a sequence the worker's transcripts showed (2026-11-12..12-12): a refusal
of `check` or `integrate`, then a `record` with no reviewer in between. 185 of 238 such
records had none. These run through the CLI in real git repositories."""
import hashlib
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

    def test_a_rejected_finding_gets_a_reread_of_the_same_paths(self):
        # VERIFY step 3 rejects a false finding with a reason and changes nothing; a
        # reviewer reads the same paths again with that reason and decides.
        review_id, first = start(self.run_)
        end(self.run_, review_id, "NEEDS_FIX")
        reread, out = start(self.run_, "--delta")
        self.assertIn("re-reads its findings", out)
        self.assertEqual(out.split("Paths to read")[1].split()[1:], first.split("Paths to read")[1].split()[1:])
        end(self.run_, reread)
        self.assertEqual(self.code("record"), 0)

    def test_a_hidden_gitlink_is_no_reread(self):
        # Codex re-read finding 1: with diff.ignoreSubmodules=all an added gitlink made a
        # delta look unchanged, so a re-read of the old paths covered it.
        review_id, _ = start(self.run_)
        end(self.run_, review_id, "NEEDS_FIX")
        git(self.root, "config", "diff.ignoreSubmodules", "all")
        git(self.root, "update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},vendor/lib")
        _, out = start(self.run_, "--delta")
        self.assertNotIn("re-reads its findings", out)
        self.assertIn("vendor/lib", out.split("Paths to read")[1])

    def test_the_overflow_listing_shows_a_hidden_gitlink(self):
        # Codex round-3 finding: past 200 paths the printed listing command hid gitlinks.
        review_id, _ = start(self.run_)
        end(self.run_, review_id)
        for i in range(201):
            (self.root / f"f{i:03}.py").write_text(f"x = {i}\n")
        git(self.root, "config", "diff.ignoreSubmodules", "all")
        git(self.root, "update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},vendor/lib")
        _, out = start(self.run_, "--delta")
        listing = out.split("more: ")[1].strip().split()
        self.assertIn("vendor/lib", git(self.root, *listing[1:]))

    def test_a_reread_keeps_the_base_a_deletion_shows_against(self):
        # Codex re-read finding 2: the re-read lost its base, so a deleted file vanished.
        (self.root / "shared.py").unlink()
        review_id, first = start(self.run_)
        end(self.run_, review_id, "NEEDS_FIX")
        _, out = start(self.run_, "--delta")
        self.assertIn("re-reads its findings", out)
        base = first.split("base ")[1].split()[0].rstrip(",")
        self.assertIn(f"base {base}", out)
        self.assertIn("shared.py", out.split("Paths to read")[1])

    def test_a_delta_with_nothing_changed_after_ready_is_refused(self):
        review_id, _ = start(self.run_)
        end(self.run_, review_id)
        self.refused("review-start", "--delta", says=("nothing changed", "run `record`"))

    def test_a_legacy_verdict_cannot_root_a_chain_through_an_integration(self):
        # Codex VERIFY finding 1: legacy verdict, conflict merge, integration READY, then
        # a small delta READY made a FORMAT 6 verdict no reviewer had read the feature for.
        self.legacy_verdict()
        git(self.root, "commit", "-q", "-am", "feature")
        self.main_moves("s = 'main'\n")
        (self.root / "shared.py").write_text("s = 'feature'\n")
        git(self.root, "commit", "-q", "-am", "feature edits shared")
        self.legacy_verdict()
        subprocess.run(["git", "merge", "--no-edit", "origin/main"], cwd=self.root, capture_output=True)
        (self.root / "shared.py").write_text("s = 'resolved'\n")
        git(self.root, "add", "shared.py")
        git(self.root, "commit", "-q", "--no-edit")
        merge_review, _ = start(self.run_, "--integration")
        end(self.run_, merge_review)
        self.assertEqual(self.code("record"), 0)  # grandfathered, as a clean integrate is
        (self.root / "app.py").write_text("a = 'small change'\n")
        self.refused("review-start", "--delta", merge_review, says=("before 1.22.0",))

    def test_a_correction_after_an_integration_review_is_covered_by_its_delta(self):
        # Codex VERIFY finding 4: the integration receipt blocked the delta's.
        self.conflict_merge()
        merge_review, _ = start(self.run_, "--integration")
        end(self.run_, merge_review)
        (self.root / "shared.py").write_text("s = 'corrected after the merge review'\n")
        delta, _ = start(self.run_, "--delta", merge_review)
        end(self.run_, delta)
        self.assertEqual(self.code("record"), 0, self.run_("record").stdout)
        self.assertEqual(self.code("check"), 0)

    def test_a_hidden_submodule_change_is_not_a_clean_integration(self):
        # Codex VERIFY finding 2: with diff.ignoreSubmodules=all a changed gitlink in an
        # otherwise clean merge passed `integrate`.
        self.assertEqual(reviewed_record(self.run_).returncode, 0)
        git(self.root, "commit", "-q", "-am", "feature")
        self.main_moves("s = 'main'\n")
        git(self.root, "merge", "-q", "--no-edit", "--no-commit", "origin/main")
        git(self.root, "update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},vendor/lib")
        git(self.root, "commit", "-q", "--no-edit")
        git(self.root, "config", "diff.ignoreSubmodules", "all")
        self.refused("integrate", says=("vendor/lib",))

    def test_a_delta_needs_an_ended_review_to_extend(self):
        self.refused("review-start", "--delta", says=("review-start --full",))
        review_id, _ = start(self.run_)
        (self.root / "app.py").write_text("a = 4\n")
        self.refused("review-start", "--delta", review_id, says=("no request or no receipt",))

    def legacy_verdict(self):
        """A FORMAT 5 verdict for the current contents, as `record` wrote before 1.22.0."""
        contents = json.loads(subprocess.run(
            [sys.executable, "-c", "import importlib.util,json,sys;"
             f"s=importlib.util.spec_from_file_location('v',{str(SCRIPT)!r});m=importlib.util.module_from_spec(s);"
             "s.loader.exec_module(m);from pathlib import Path;print(json.dumps(m.tree_contents(Path('.'))))"],
            cwd=self.root, capture_output=True, text=True, check=True).stdout)
        lines = "".join(f"{entry} {path}\n" for path, entry in sorted(contents.items()))
        (self.root / ".claude").mkdir(exist_ok=True)
        (self.root / ".claude" / ".verify-state.json").write_text(json.dumps({
            "format": 5, "verdict": "READY", "headSha": git(self.root, "rev-parse", "HEAD"),
            "treeDigest": hashlib.sha256(lines.encode()).hexdigest(), "contents": contents, "accepted": []}))

    def test_a_legacy_verdict_still_checks_but_is_never_extended(self):
        self.legacy_verdict()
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

    def test_any_reader_t3_offers_is_recorded_under_its_real_provider_and_model(self):
        # 2026-12-13: Codex's quota ran out and a Gemini read could only be recorded as
        # `attested:codex:gemini-...`. The identity's shape is checked, never a list.
        for reader in ("attested:antigravity:gemini-4-neon:verify-r1", "attested:cursor:grok-4.7:verify-r1",
                       "attested:zephyr-labs:quill/9-max@2:verify-r1"):  # a provider no one has heard of
            with self.subTest(reader=reader):
                (self.root / "app.py").write_text(f"reader = {reader!r}\n")  # contents of its own
                review_id, _ = start(self.run_)
                self.assertEqual(self.code("review-end", review_id, "READY", "--reviewer", reader), 0)
                self.assertEqual(self.code("record"), 0)
                self.assertEqual(self.state()["review"]["reviewer"], reader)

    def test_the_earlier_identities_stay_valid(self):
        # The forms written before 1.22.5, tonight's workaround included, are not refused.
        for reader in ("native", "attested:codex:verify-r1", "attested:claude:verify-r1",
                       "attested:codex:gemini-4-neon.verify-r1"):
            with self.subTest(reader=reader):
                review_id, _ = start(self.run_)
                self.assertEqual(self.code("review-end", review_id, "READY", "--reviewer", reader), 0)

    def test_an_identity_without_its_parts_is_refused(self):
        for reader in ("attested:", "attested:codex", "attested::verify-r1", "attested:codex:a b", "nativex",
                       "attested:codex:gpt-6.3-astra::", "attested:codex:gpt-6.3-astra::verify-r1",
                       "attested:openrouter:deepseek/r1:free:"):
            with self.subTest(reader=reader):
                review_id, _ = start(self.run_)
                self.refused("review-end", review_id, "READY", "--reviewer", reader,
                             says=("attested:<provider>:<model>:<clientRequestId>",))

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
