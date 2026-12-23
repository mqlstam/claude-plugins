"""Review lifecycle binding: review-start (--full, --delta, --from, --commit, --integration),
review-end (origin recording, reader restrictions, once-only), and covers."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reviewing import end, reviewed, start  # noqa: E402

SCRIPT = Path(__file__).resolve().parents[1] / "verify-state.py"


def load_verify_state():
    spec = importlib.util.spec_from_file_location("verify_state_binding", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


vs = load_verify_state()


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
        self.base = git(self.root, "rev-parse", "HEAD")
        git(self.root, "push", "-q", "origin", "main")
        git(self.root, "fetch", "-q", "origin")
        git(self.root, "checkout", "-q", "-b", "feature")
        (self.root / "app.py").write_text("a = 2\n")

    def tearDown(self):
        self.tmp.cleanup()

    def run_(self, *args):
        # Without the ids of the conversation the tests run in: it would be author and reader at once.
        env = {k: v for k, v in os.environ.items() if k not in ("T3CODE_THREAD_ID", "CLAUDE_CODE_SESSION_ID")}
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.root, capture_output=True, text=True, env=env)

    def code(self, *args):
        return self.run_(*args).returncode

    def refused(self, *args, says=()):
        result = self.run_(*args)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        for needle in says:
            self.assertIn(needle, result.stdout)
        return result.stdout

    def commit(self, msg="work"):
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", msg)
        return git(self.root, "rev-parse", "HEAD")

    def test_review_end_records_real_machine_id_and_common_git_dir(self):
        rid = reviewed(self.run_, reviewer="attested:gemini:gemini-4-neon:verify-r1")
        common = Path(os.path.realpath(git(self.root, "rev-parse", "--path-format=absolute", "--git-common-dir")))
        receipt = json.loads((common / "verify-reviews" / f"{rid}.receipt.json").read_text())
        self.assertEqual(receipt["reviewer"], "attested:gemini:gemini-4-neon:verify-r1")
        self.assertEqual(receipt["origin"]["git_dir"], str(common))
        self.assertEqual(receipt["origin"]["machine"], vs.read_machine_id())
        self.assertTrue(receipt["origin"]["machine"])

    def test_a_receipt_is_written_once(self):
        review_id, _ = start(self.run_)
        end(self.run_, review_id, "NEEDS_FIX")
        self.refused("review-end", review_id, "READY", "--reviewer", "native", "--read-list", "none", says=("already ended",))

    def test_review_end_accepts_reader_on_full_and_delta_but_refuses_on_integration(self):
        rid, _ = start(self.run_)
        self.assertEqual(
            self.code("review-end", rid, "READY", "--reviewer", "reader:claude:opus-4.6:session-42", "--read-list", "none"), 0
        )
        head = self.commit("feat: read by merging session")
        cov = vs.covers(str(self.root), head, self.base)
        self.assertTrue(cov["covered"])

        # Now create a conflict merge and verify `reader:` is refused on integration review (§4.2).
        self.conflict_merge()
        int_id, _ = start(self.run_, "--integration")
        self.refused("review-end", int_id, "READY", "--reviewer", "reader:claude:opus-4.6:session-42", "--read-list", "none",
                     says=("integration review cannot be ended as `reader`",))
        self.assertEqual(self.code("review-end", int_id, "READY", "--reviewer", "native", "--read-list", "none"), 0)

    def test_review_start_full_commit_snapshots_a_commit_without_touching_working_tree(self):
        head = self.commit("feat: committed work")
        (self.root / "app.py").write_text("a = 'dirty working tree'\n")
        rid, out = start(self.run_, "--full", "--commit", head)
        self.assertIn(f"tree {git(self.root, 'rev-parse', f'{head}^{{tree}}')}", out)
        end(self.run_, rid, "READY", "reader:acme:future-9:coord-1")
        self.assertTrue(vs.covers(str(self.root), head, self.base)["covered"])

    def test_edit_during_review_cannot_change_what_was_read(self):
        review_id, out = start(self.run_)
        tree = out.split("tree ")[1].split(",")[0].split()[0]
        (self.root / "app.py").write_text("a = 'B'\n")
        self.assertEqual(git(self.root, "show", f"{tree}:app.py"), "a = 2")
        (self.root / "app.py").write_text("a = 2\n")
        end(self.run_, review_id)
        head = self.commit("feat: restored")
        self.assertTrue(vs.covers(str(self.root), head, self.base)["covered"])

    def test_needs_fix_then_fix_and_delta_ready_covers(self):
        review_id, _ = start(self.run_)
        end(self.run_, review_id, "NEEDS_FIX")
        (self.root / "app.py").write_text("a = 'fixed'\n")
        delta, out = start(self.run_, "--delta")
        self.assertIn(f"after review {review_id}", out)
        end(self.run_, delta)
        head = self.commit("fix: addressed findings")
        cov = vs.covers(str(self.root), head, self.base)
        self.assertTrue(cov["covered"])
        self.assertEqual(cov["receipts"], [review_id, delta])

    def test_a_rejected_finding_gets_a_reread_of_the_same_paths(self):
        (self.root / "shared.py").unlink()
        review_id, first = start(self.run_)
        end(self.run_, review_id, "NEEDS_FIX")
        reread, out = start(self.run_, "--delta")
        self.assertIn("re-reads its findings", out)
        self.assertIn("shared.py", out.split("Paths to read")[1])
        end(self.run_, reread)
        head = self.commit("feat: reread")
        self.assertTrue(vs.covers(str(self.root), head, self.base)["covered"])

    def test_reread_settles_a_second_needs_fix_through_review_start(self):
        # F1, as 04-verify's "you reject the finding" course runs it: full NEEDS_FIX, a fix
        # read as a delta that ends NEEDS_FIX, the finding rejected and nothing changed.
        full, _ = start(self.run_)
        end(self.run_, full, "NEEDS_FIX")
        (self.root / "app.py").write_text("a = 'fixed'\n")
        delta, _ = start(self.run_, "--delta")
        end(self.run_, delta, "NEEDS_FIX")
        first, out = start(self.run_, "--delta")
        self.assertIn(f"after review {delta}", out)
        self.assertIn("re-reads its findings", out)
        end(self.run_, first, "NEEDS_FIX")
        second, out = start(self.run_, "--delta")
        self.assertIn(f"after review {first}", out)
        self.assertIn("re-reads its findings", out)
        end(self.run_, second, "READY")
        head = self.commit("fix: findings answered")
        cov = vs.covers(str(self.root), head, self.base)
        self.assertTrue(cov["covered"], cov["reason"])
        self.assertEqual(cov["receipts"], [full, delta, first, second])

    def test_the_full_readers_course_is_covered_with_all_three_receipts(self):
        """The full read's exp1, by the plain commands: full NEEDS_FIX, the fix committed and
        read as a delta that ends NEEDS_FIX, then `review-start --delta` with nothing changed,
        a re-read, READY. Each plain `--delta` continues the review that ended last, also
        when the two ended within one second; the head is covered with all three named."""
        full, _ = start(self.run_)
        end(self.run_, full, "NEEDS_FIX")
        (self.root / "app.py").write_text("a = 'fixed'\n")
        self.commit("fix")
        delta, out = start(self.run_, "--delta")
        self.assertIn(f"after review {full}", out)
        self.assertNotIn("re-reads its findings", out)
        end(self.run_, delta, "NEEDS_FIX")
        reread, out = start(self.run_, "--delta")
        self.assertIn(f"after review {delta}", out)
        self.assertIn("re-reads its findings", out)
        end(self.run_, reread, "READY")
        head = git(self.root, "rev-parse", "HEAD")
        cov = vs.covers(str(self.root), head, self.base)
        self.assertTrue(cov["covered"], cov["reason"])
        self.assertEqual(cov["receipts"], [full, delta, reread])

    def test_a_hidden_gitlink_is_no_reread_and_shows_in_overflow(self):
        review_id, _ = start(self.run_)
        end(self.run_, review_id, "NEEDS_FIX")
        git(self.root, "config", "diff.ignoreSubmodules", "all")
        git(self.root, "update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},vendor/lib")
        _, out = start(self.run_, "--delta")
        self.assertNotIn("re-reads its findings", out)
        self.assertIn("vendor/lib", out.split("Paths to read")[1])

    def test_a_delta_with_nothing_changed_after_ready_is_refused(self):
        review_id, _ = start(self.run_)
        end(self.run_, review_id)
        self.refused("review-start", "--delta", says=("nothing changed", "publish"))

    def test_a_delta_from_another_place_or_122_receipt_is_refused(self):
        review_id, _ = start(self.run_)
        end(self.run_, review_id)
        common = Path(os.path.realpath(git(self.root, "rev-parse", "--path-format=absolute", "--git-common-dir")))
        rec_path = common / "verify-reviews" / f"{review_id}.receipt.json"
        rec = json.loads(rec_path.read_text())
        rec["origin"] = {"machine": "other-machine", "git_dir": "/other/.git"}
        rec_path.write_text(json.dumps(rec))
        (self.root / "app.py").write_text("a = 3\n")
        self.refused("review-start", "--delta", review_id, says=("made in other-machine:/other/.git", "full review"))

        del rec["origin"]
        rec_path.write_text(json.dumps(rec))
        self.refused("review-start", "--delta", review_id, says=("predates 1.23.0", "full review"))

    def test_a_review_ended_before_123_covers_again_once_its_clone_adopts_it(self):
        # 2026-12-18: 1.23.0 believed no receipt without an origin, and every review in
        # Endoxia's clones was ended by 1.22.x, so every open PR would have needed a full
        # review again. The clone where they were made adopts them; elsewhere they stay out.
        common = Path(os.path.realpath(git(self.root, "rev-parse", "--path-format=absolute", "--git-common-dir")))
        old_id, _ = start(self.run_)
        end(self.run_, old_id)
        head = self.commit("feat: reviewed under 1.22.x")
        foreign_id, _ = start(self.run_, "--full", "--commit", self.base)
        end(self.run_, foreign_id)
        old_path = common / "verify-reviews" / f"{old_id}.receipt.json"
        foreign_path = common / "verify-reviews" / f"{foreign_id}.receipt.json"
        old = json.loads(old_path.read_text())
        del old["origin"]
        old_path.write_text(json.dumps(old))
        foreign = json.loads(foreign_path.read_text())
        foreign["origin"] = {"machine": "other-machine", "git_dir": "/other/.git"}
        foreign_path.write_text(json.dumps(foreign))
        self.assertFalse(vs.covers(str(self.root), head, self.base)["covered"])

        result = self.run_("adopt-old-receipts")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("adopted 1 receipt(s)", result.stdout)
        adopted = json.loads(old_path.read_text())
        self.assertEqual(adopted["origin"], {"machine": vs.read_machine_id(), "git_dir": str(common)})
        self.assertEqual({k: v for k, v in adopted.items() if k not in ("origin", "adopted")}, old)
        self.assertEqual(json.loads(foreign_path.read_text()), foreign)
        self.assertTrue(vs.covers(str(self.root), head, self.base)["covered"])
        (self.root / "app.py").write_text("a = 3\n")
        start(self.run_, "--delta", old_id)
        # Once per clone: a receipt without an origin ended later takes a full review.
        late_id, _ = start(self.run_)
        end(self.run_, late_id)
        late_path = common / "verify-reviews" / f"{late_id}.receipt.json"
        late = json.loads(late_path.read_text())
        del late["origin"]
        late_path.write_text(json.dumps(late))
        self.refused("adopt-old-receipts", says=("adopted its old receipts at", "full review"))
        self.assertNotIn("origin", json.loads(late_path.read_text()))

    def test_old_receipts_are_not_adopted_after_a_withdrawal(self):
        # READ-1 F1: a withdrawal marks only receipts the rule believes, so one without an
        # origin stays unmarked; adopting it afterwards would bring the withdrawn review back.
        common = Path(os.path.realpath(git(self.root, "rev-parse", "--path-format=absolute", "--git-common-dir")))
        old_id, _ = start(self.run_)
        end(self.run_, old_id)
        old_path = common / "verify-reviews" / f"{old_id}.receipt.json"
        old = json.loads(old_path.read_text())
        del old["origin"]
        old_path.write_text(json.dumps(old))
        for marker in ("0123456789abcdef.withdrawn.json", f"{'a' * 40}.hold.json"):
            path = common / "verify-reviews" / marker
            path.write_text("{}\n")
            self.refused("adopt-old-receipts", says=("withdrawal has run", "full review"))
            self.assertEqual(json.loads(old_path.read_text()), old)
            self.assertFalse((common / "verify-reviews" / "old-receipts-adopted.json").exists())
            path.unlink()

    def test_any_reader_t3_offers_is_recorded_under_its_real_provider_and_model(self):
        # 2026-12-13: Codex's quota ran out and a Gemini read could only be recorded as
        # `attested:codex:gemini-...`. The identity's shape is checked, never a list.
        common = Path(os.path.realpath(git(self.root, "rev-parse", "--path-format=absolute", "--git-common-dir")))
        for reader in ("attested:antigravity:gemini-4-neon:verify-r1", "attested:cursor:grok-4.7:verify-r1",
                       "attested:zephyr-labs:quill/9-max@2:verify-r1",
                       "reader:zephyr-labs:quill/9-max@2:session-1"):
            with self.subTest(reader=reader):
                (self.root / "app.py").write_text(f"reader = {reader!r}\n")  # contents of its own
                review_id, _ = start(self.run_)
                self.assertEqual(self.code("review-end", review_id, "READY", "--reviewer", reader, "--read-list", "none"), 0)
                receipt = json.loads((common / "verify-reviews" / f"{review_id}.receipt.json").read_text())
                self.assertEqual(receipt["reviewer"], reader)

    def test_the_earlier_identities_stay_valid(self):
        # The forms written before 1.22.5, tonight's workaround included, are not refused.
        for reader in ("native", "attested:codex:verify-r1", "attested:claude:verify-r1",
                       "attested:codex:gemini-4-neon.verify-r1"):
            with self.subTest(reader=reader):
                review_id, _ = start(self.run_)
                self.assertEqual(self.code("review-end", review_id, "READY", "--reviewer", reader, "--read-list", "none"), 0)

    def test_an_identity_without_its_parts_is_refused(self):
        for reader in ("attested:", "attested:codex", "attested::verify-r1", "attested:codex:a b", "nativex",
                       "attested:codex:gpt-6.3-astra::", "attested:codex:gpt-6.3-astra::verify-r1",
                       "attested:openrouter:deepseek/r1:free:", "reader:", "reader:codex"):
            with self.subTest(reader=reader):
                review_id, _ = start(self.run_)
                self.refused("review-end", review_id, "READY", "--reviewer", reader, "--read-list", "none",
                             says=("attested:<provider>:<model>:<clientRequestId>",))

    # --- integration of main ---------------------------------------------------------

    def main_moves(self, content):
        git(self.root, "checkout", "-q", "main")
        (self.root / "shared.py").write_text(content)
        git(self.root, "commit", "-q", "-am", "main moves")
        git(self.root, "push", "-q", "origin", "main")
        git(self.root, "fetch", "-q", "origin")
        git(self.root, "checkout", "-q", "feature")
        return git(self.root, "rev-parse", "origin/main")

    def conflict_merge(self):
        (self.root / "shared.py").write_text("s = 'feature'\n")
        reviewed(self.run_)
        self.commit("feature edits shared")
        main_tip = self.main_moves("s = 'main'\n")
        subprocess.run(["git", "merge", "--no-edit", "origin/main"], cwd=self.root, capture_output=True)
        (self.root / "shared.py").write_text("s = 'resolved'\n")
        git(self.root, "add", "shared.py")
        git(self.root, "commit", "-q", "--no-edit")
        return git(self.root, "rev-parse", "HEAD"), main_tip

    def test_direct_landing_binds_the_committed_tree_and_fetched_tip(self):
        (self.root / "app.py").write_text("staged only\n")
        git(self.root, "add", "app.py")
        (self.root / "app.py").write_text("reviewed instead\n")
        reviewed(self.run_)
        git(self.root, "commit", "-qm", "staged")
        bad = git(self.root, "rev-parse", "HEAD")
        self.assertNotEqual(self.code("check-direct", bad, self.base), 0)
        good = self.commit("reviewed")
        self.assertEqual(self.code("check-direct", good, self.base), 0)
        self.assertNotEqual(self.code("check-direct", good, bad), 0)
        self.assertNotEqual(self.code("check-direct", "HEAD", self.base), 0)
        other = self.commit_extra_change()
        self.assertNotEqual(self.code("check-direct", other, self.base), 0)
        self.assertNotEqual(self.code("check-direct", good, self.base), 0)
        # HEAD moved after the check. The literal refspec still sends only the reviewed ID.
        git(self.root, "push", "origin", good + ":refs/heads/main")
        self.assertEqual(git(self.root, "ls-remote", "origin", "refs/heads/main").split()[0], good)

    def test_conflict_push_uses_the_new_commit_and_trunk(self):
        (self.root / "shared.py").write_text("s = 'feature'\n")
        reviewed(self.run_)
        old = self.commit("feature edits shared")
        git(self.root, "push", "origin", old + ":refs/heads/topic")
        tip = self.main_moves("s = 'trunk'\n")
        git(self.root, "push", "origin", tip + ":refs/heads/trunk")
        git(self.root, "remote", "set-head", "origin", "trunk")
        self.assertNotEqual(subprocess.run(["git", "merge", "--no-edit", "refs/remotes/origin/trunk"],
                                          cwd=self.root, capture_output=True).returncode, 0)
        (self.root / "shared.py").write_text("s = 'resolved'\n")
        new = self.commit("resolve trunk")
        rid, _ = start(self.run_, "--integration", "--commit", new)
        end(self.run_, rid)
        self.assertTrue(vs.covers(str(self.root), new, tip)["covered"])
        for sent in (old, new):
            git(self.root, "push", "origin", sent + ":refs/heads/topic")
            self.assertEqual(git(self.root, "ls-remote", "origin", "refs/heads/topic").split()[0], sent)
        self.assertNotEqual(old, new)

    def commit_extra_change(self):
        (self.root / "extra").write_text("unreviewed\n")
        return self.commit("unreviewed")

    def test_literal_markers_in_conflicted_file_require_whole_file(self):
        example = "<<<<<<< example\nleft\n=======\nright\n>>>>>>> sample\nplain\nmore\n"
        (self.root / "shared.py").write_text(example + "feature\n")
        reviewed(self.run_)
        self.commit("example and feature")
        self.main_moves(example + "main\n")
        subprocess.run(["git", "merge", "--no-edit", "origin/main"], cwd=self.root, capture_output=True)
        (self.root / "shared.py").write_text(example.replace("example", "edited") + "resolved\n")
        self.commit("resolve and edit example")
        _, report = start(self.run_, "--integration")
        self.assertIn("Integration class: beyond-hunks", report)

    def test_new_literal_markers_and_raw_non_ascii_path(self):
        path = self.root / "é"
        path.write_text("feature\n")
        reviewed(self.run_)
        self.commit("add path")
        git(self.root, "checkout", "-q", "main")
        path.write_text("main\n")
        tip = self.commit("same path")
        git(self.root, "push", "-q", "origin", "main")
        git(self.root, "fetch", "-q", "origin")
        git(self.root, "checkout", "-q", "feature")
        subprocess.run(["git", "merge", "--no-edit", tip], cwd=self.root, capture_output=True)
        path.write_text("<<<<<<< example\nleft\n=======\nright\n>>>>>>> label\nresolved\n")
        self.commit("insert example")
        rid, report = start(self.run_, "--integration")
        self.assertEqual(vs.request_of(self.root, rid)["paths"], ["é"])
        self.assertIn("Integration class: beyond-hunks", report)

    def test_integration_review_and_delta_from_covered_merge_commit(self):
        merge_head, main_tip = self.conflict_merge()
        self.assertFalse(vs.covers(str(self.root), merge_head, main_tip)["covered"])
        int_id, out = start(self.run_, "--integration")
        request = vs.request_of(self.root, int_id)
        # Both endpoints, including the conflict-marker blobs, outlive the sandbox.
        diff = git(self.root, "diff", "--ignore-submodules=none", request["base"], request["tree"])
        self.assertIn("+s = 'resolved'", diff)
        self.assertIn("-<<<<<<<", diff)
        self.assertIn("Integration class: hunks-only", out)
        self.assertEqual(out.split("Paths to read")[1].split(), ["(1):", "shared.py"])
        end(self.run_, int_id)
        cov = vs.covers(str(self.root), merge_head, main_tip)
        self.assertTrue(cov["covered"])
        self.assertEqual(cov["how"], "reviewed integration")

        # Fix after integration: delta starting from the covered merge commit (§4).
        (self.root / "shared.py").write_text("s = 'fixed after integration'\n")
        delta_id, out = start(self.run_, "--delta", "--from", merge_head)
        self.assertIn(f"from commit {merge_head[:12]}", out)
        self.assertIn("shared.py", out.split("Paths to read")[1])
        end(self.run_, delta_id)
        fix_head = self.commit("fix: after integration")
        cov2 = vs.covers(str(self.root), fix_head, main_tip)
        self.assertTrue(cov2["covered"])
        self.assertEqual(cov2["how"], "reviewed")
        self.assertIn(int_id, cov2["receipts"])
        self.assertIn(delta_id, cov2["receipts"])

    def test_clean_merge_needs_no_integration_review_and_is_covered_by_rule_2(self):
        reviewed(self.run_)
        self.commit("feature")
        main_tip = self.main_moves("s = 'main'\n")
        git(self.root, "merge", "-q", "--no-edit", "origin/main")
        merge_head = git(self.root, "rev-parse", "HEAD")
        self.refused("review-start", "--integration", says=("clean merge", "publish"))
        cov = vs.covers(str(self.root), merge_head, main_tip)
        self.assertTrue(cov["covered"])
        self.assertEqual(cov["how"], "clean merge of main")

    def test_review_start_refuses_what_publish_would_refuse(self):
        """F7 (the full read's exp2): after a clean merge of main, a plain `--delta` continues
        the receipt from before the merge; a commit of it is never covered, so review-start
        refuses before a reviewer reads, writes nothing, and names the delta from the merge.
        That delta is accepted and its commit covered (§4, review-start asks the rule)."""
        reviews = Path(git(self.root, "rev-parse", "--path-format=absolute", "--git-common-dir")) / "verify-reviews"
        reviewed(self.run_)
        self.commit("feature")
        main_tip = self.main_moves("s = 'main'\n")
        git(self.root, "merge", "-q", "--no-edit", "origin/main")
        merge_head = git(self.root, "rev-parse", "HEAD")
        self.assertTrue(vs.covers(str(self.root), merge_head, main_tip)["covered"])
        (self.root / "app.py").write_text("a = 3\n")

        def state():
            return sorted(reviews.iterdir()), git(self.root, "for-each-ref", "refs/verify-reviews/")

        before = state()
        out = self.refused("review-start", "--delta", says=(f"`review-start --delta --from {merge_head}`",))
        self.assertNotIn("git fetch origin", out)
        self.assertEqual(state(), before)

        delta_id = reviewed(self.run_, "--delta", "--from", merge_head)
        fix_head = self.commit("fix after the merge")
        cov = vs.covers(str(self.root), fix_head, main_tip)
        self.assertTrue(cov["covered"], cov["reason"])
        self.assertIn(delta_id, cov["receipts"])

        # The base-null doubt: with no main named, origin out of reach and none tracked the rule
        # cannot be asked about any review (it takes the base from that main), so each kind is
        # refused, naming how to name one by id, which moves no ref (the delta read's D6).
        git(self.root, "update-ref", "-d", "refs/remotes/origin/HEAD")
        git(self.root, "update-ref", "-d", "refs/remotes/origin/main")
        git(self.root, "remote", "set-url", "origin", str(Path(self.tmp.name) / "gone.git"))
        (self.root / "app.py").write_text("a = 4\n")
        before = state()
        for kind in (("--full",), ("--delta", "--from", fix_head)):
            out = self.refused("review-start", *kind, says=(
                "could not be read", "tracks no main", "`origin-commit.py`",
                "`review-start ... --main <that id>`"))
            self.assertNotIn("review-start --full", out)
            self.assertNotIn("git fetch", out)
        self.assertEqual(state(), before)
        # Named by id, the same review starts, with no ref under refs/remotes/.
        reviewed(self.run_, "--full", "--main", main_tip)

    def test_a_review_at_main_named_by_id_starts_where_a_fresh_origin_main_would(self):
        """`review-start --full --main <id>` with the id origin-commit.py prints starts at the
        base a just-fetched `origin/main` gives, while this clone's `origin/main` is behind and
        stays where it was; so does a review that names no main, asking origin itself; and a
        READY of a review started the old way, from the tracked main, still covers its commit:
        receipts carry trees, never the ref a review read."""
        self.commit("feature")
        tip = self.main_moves("s = 'main'\n")
        git(self.root, "merge", "-q", "--no-edit", "-m", "chore: integrate origin/main before shipping", tip)
        head = git(self.root, "rev-parse", "HEAD")
        old_style = reviewed(self.run_)  # origin/main is fresh here: the review before this version
        self.assertTrue(vs.covers(str(self.root), head, tip)["covered"])
        # Another lane's view: this clone's origin/main is behind origin.
        git(self.root, "update-ref", "refs/remotes/origin/main", self.base)
        before = git(self.root, "for-each-ref", "refs/remotes/")
        printed = subprocess.run([sys.executable, str(SCRIPT.parent / "origin-commit.py"), "main"],
                                 cwd=self.root, capture_output=True, text=True)
        self.assertEqual((printed.returncode, printed.stdout.strip()), (0, tip), printed.stderr)
        (self.root / "app.py").write_text("a = 5\n")
        by_id = start(self.run_, "--full", "--main", tip)[1]
        self.assertIn(f"base {git(self.root, 'rev-parse', tip + '^{tree}')}", by_id.splitlines()[0])
        unnamed = start(self.run_, "--full")[1]
        self.assertIn(f"base {git(self.root, 'rev-parse', tip + '^{tree}')}", unnamed.splitlines()[0])
        # Out of reach of origin, the tracked main is what is left, and the note says so.
        git(self.root, "remote", "set-url", "origin", str(Path(self.tmp.name) / "gone.git"))
        offline = self.run_("review-start", "--full")
        self.assertEqual(offline.returncode, 0, offline.stdout + offline.stderr)
        self.assertIn(f"base {git(self.root, 'rev-parse', self.base + '^{tree}')}", offline.stdout.splitlines()[0])
        self.assertIn("could not be read", offline.stderr)
        # The tracked ref is `origin/HEAD` where git's fetch keeps it (followRemoteHEAD), else
        # `origin/main`; either way it reads `self.base`, as the line above shows.
        self.assertRegex(offline.stderr, r"refs/remotes/origin/(HEAD|main), as the last fetch of any worktree")
        self.assertEqual(git(self.root, "for-each-ref", "refs/remotes/"), before)
        self.assertIn(old_style, vs.covers(str(self.root), head, tip)["receipts"])

    def test_a_lane_that_merged_main_by_id_reviews_and_checks_with_the_plain_texts(self):
        """The texts that name no main (`review-start --integration` after a conflict, a delta
        `--from` the covered merge as `publish` cures it, `review-start --full`), followed in a
        clone whose `origin/main` another lane left behind: each starts at origin's main now, the
        base `publish` judges at, and moves no ref. `check-direct` takes a main only where origin
        has it now: a commit named as its own main is refused."""
        (self.root / "shared.py").write_text("s = 'feature'\n")
        reviewed(self.run_)
        self.commit("feature edits shared")
        tip = self.main_moves("s = 'main'\n")
        git(self.root, "update-ref", "refs/remotes/origin/main", self.base)
        before = git(self.root, "for-each-ref", "refs/remotes/")
        subprocess.run(["git", "merge", "--no-edit", tip], cwd=self.root, capture_output=True)
        (self.root / "shared.py").write_text("s = 'resolved'\n")
        merge_head = self.commit("chore: integrate origin/main before shipping")
        int_id, _ = start(self.run_, "--integration")
        end(self.run_, int_id)
        self.assertTrue(vs.covers(str(self.root), merge_head, tip)["covered"])

        (self.root / "shared.py").write_text("s = 'fixed after integration'\n")
        delta_id, _ = start(self.run_, "--delta", "--from", merge_head)
        end(self.run_, delta_id)
        fix = self.commit("fix after integration")
        self.assertTrue(vs.covers(str(self.root), fix, tip)["covered"])

        self.assertNotEqual(self.code("check-direct", fix, fix), 0)
        self.assertEqual(self.code("check-direct", fix, tip), 0)

        (self.root / "app.py").write_text("a = 9\n")
        out = start(self.run_, "--full")[1]
        self.assertIn(f"base {git(self.root, 'rev-parse', tip + '^{tree}')}", out.splitlines()[0])
        self.assertEqual(git(self.root, "for-each-ref", "refs/remotes/"), before)

    def test_review_start_names_the_commit_it_was_given(self):
        """D2 of the delta read: `review-start --commit <C>` refused names a review of C, not of
        the checkout's HEAD, and that review starts (INTERFACE "The cure holds")."""
        reviewed(self.run_)
        self.commit("feature")
        main_tip = self.main_moves("s = 'main'\n")
        git(self.root, "merge", "-q", "--no-edit", "origin/main")
        merge_head = git(self.root, "rev-parse", "HEAD")
        (self.root / "app.py").write_text("a = 3\n")
        fix = self.commit("fix after the merge")
        git(self.root, "checkout", "-q", "--detach", self.base)
        self.refused("review-start", "--delta", "--commit", fix,
                     says=(f"`review-start --delta --from {merge_head} --commit {fix}`",))
        reviewed(self.run_, "--delta", "--from", merge_head, "--commit", fix)
        self.assertTrue(vs.covers(str(self.root), fix, main_tip)["covered"])

    def test_an_integration_review_needs_a_clean_checkout(self):
        self.conflict_merge()
        (self.root / "shared.py").write_text("s = 'unstaged correction'\n")
        self.refused("review-start", "--integration", says=("must equal HEAD",))

    def test_review_state_stays_out_of_the_checkout(self):
        review_id, _ = start(self.run_)
        common = Path(git(self.root, "rev-parse", "--path-format=absolute", "--git-common-dir"))
        self.assertTrue((common / "verify-reviews" / f"{review_id}.json").is_file())
        self.assertEqual(git(self.root, "status", "--porcelain", "--ignored", "--", ".claude"), "")


if __name__ == "__main__":
    unittest.main()
