"""verify-state.py review snapshots (submodules, symlinks, masked entries) and print-only adopt-squash."""
import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "verify-state.py"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from reviewing import end, reviewed, start  # noqa: E402


def load_verify_state():
    spec = importlib.util.spec_from_file_location("verify_state_mod", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


vs = load_verify_state()


def run(cwd, *args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], cwd=cwd, capture_output=True, text=True
    )


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class SnapshotAndCoversTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "user.email", "t@example.org")
        git(self.root, "config", "user.name", "t")
        git(self.root, "config", "commit.gpgsign", "false")
        (self.root / ".gitignore").write_text("ignored/\n")
        (self.root / "app.py").write_text("print('v1')\n")
        (self.root / "old.py").write_text("x = 1\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "init")
        self.base = git(self.root, "rev-parse", "HEAD")
        git(self.root, "update-ref", "refs/remotes/origin/main", self.base)
        git(self.root, "checkout", "-q", "-b", "feature")
        (self.root / "app.py").write_text("print('v2')\n")
        (self.root / "new.py").write_text("y = 2\n")
        (self.root / "old.py").unlink()

    def tearDown(self):
        self.tmp.cleanup()

    def test_retired_subcommands_are_gone(self):
        for cmd in (("record",), ("check",), ("check", "--commit", "HEAD"),
                    ("integrate",), ("review-marker",), ("review-covers", "1", "--repo", "o/r")):
            res = run(self.root, *cmd)
            self.assertEqual(res.returncode, 2, cmd)

    def test_committing_the_reviewed_work_is_covered_and_edits_are_not(self):
        reviewed(lambda *a: run(self.root, *a))
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "ship it")
        head = git(self.root, "rev-parse", "HEAD")
        self.assertTrue(vs.covers(str(self.root), head, self.base)["covered"])

        # An unreviewed edit committed on top is not covered.
        (self.root / "app.py").write_text("print('unreviewed')\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "extra")
        head2 = git(self.root, "rev-parse", "HEAD")
        self.assertFalse(vs.covers(str(self.root), head2, self.base)["covered"])

    def test_a_mode_change_is_not_covered(self):
        reviewed(lambda *a: run(self.root, *a))
        os.chmod(self.root / "app.py", 0o755)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "mode changed")
        head = git(self.root, "rev-parse", "HEAD")
        self.assertFalse(vs.covers(str(self.root), head, self.base)["covered"])

    def test_ignored_files_do_not_change_snapshot(self):
        (self.root / "ignored").mkdir()
        (self.root / "ignored" / "build.log").write_text("noise\n")
        reviewed(lambda *a: run(self.root, *a))
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "ship it")
        head = git(self.root, "rev-parse", "HEAD")
        self.assertTrue(vs.covers(str(self.root), head, self.base)["covered"])

    def test_a_stale_index_cannot_commit_unreviewed_contents(self):
        (self.root / "app.py").write_text("raise SystemExit('defect')\n")
        git(self.root, "add", "app.py")
        (self.root / "app.py").write_text("print('v2')\n")
        reviewed(lambda *a: run(self.root, *a))
        git(self.root, "add", "new.py", "old.py")
        git(self.root, "commit", "-q", "-m", "ship it")
        head = git(self.root, "rev-parse", "HEAD")
        self.assertFalse(vs.covers(str(self.root), head, self.base)["covered"])

    def test_assume_unchanged_and_skip_worktree_are_refused(self):
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")
        git(self.root, "update-index", "--assume-unchanged", "app.py")
        (self.root / "app.py").write_text("print('hidden')\n")
        result = run(self.root, "review-start", "--full")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("assume-unchanged or skip-worktree", result.stdout)
        self.assertIn("app.py", result.stdout)

        git(self.root, "update-index", "--no-assume-unchanged", "app.py")
        git(self.root, "update-index", "--skip-worktree", "app.py")
        result = run(self.root, "review-start", "--full")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("app.py", result.stdout)


class SubmoduleTest(unittest.TestCase):
    """A submodule is bound to the commit it has checked out."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.lib = base / "lib"
        self.root = base / "app"
        for repo in (self.lib, self.root):
            repo.mkdir()
            git(repo, "init", "-q", "-b", "main")
            git(repo, "config", "user.email", "t@example.org")
            git(repo, "config", "user.name", "t")
            git(repo, "config", "commit.gpgsign", "false")
        (self.lib / "lib.py").write_text("v = 1\n")
        git(self.lib, "add", "-A")
        git(self.lib, "commit", "-q", "-m", "lib")
        git(self.root, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(self.lib), "sub")
        git(self.root, "commit", "-q", "-m", "with submodule")
        self.base = git(self.root, "rev-parse", "HEAD")
        git(self.root, "update-ref", "refs/remotes/origin/main", self.base)
        self.sub = self.root / "sub"
        for key, value in (("user.email", "t@example.org"), ("user.name", "t"), ("commit.gpgsign", "false")):
            git(self.sub, "config", key, value)

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_dirty_submodule_is_refused(self):
        (self.sub / "scratch.py").write_text("x = 1\n")
        result = run(self.root, "review-start", "--full")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("submodule sub has uncommitted changes", result.stdout)

    def test_committing_the_reviewed_gitlink_is_covered_and_a_moved_one_is_not(self):
        (self.sub / "lib.py").write_text("v = 2\n")
        git(self.sub, "commit", "-q", "-am", "moved")
        reviewed(lambda *a: run(self.root, *a))
        git(self.root, "add", "sub")
        git(self.root, "commit", "-q", "-m", "bump")
        head = git(self.root, "rev-parse", "HEAD")
        self.assertTrue(vs.covers(str(self.root), head, self.base)["covered"])

        (self.sub / "lib.py").write_text("v = 3\n")
        git(self.sub, "commit", "-q", "-am", "moved again")
        git(self.root, "add", "sub")
        git(self.root, "commit", "-q", "-m", "unreviewed bump")
        head2 = git(self.root, "rev-parse", "HEAD")
        self.assertFalse(vs.covers(str(self.root), head2, self.base)["covered"])


class Sha256SymlinkTest(unittest.TestCase):
    def test_a_committed_symlink_is_covered_in_a_sha256_repository(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            git(root, "init", "-q", "--object-format=sha256", "-b", "main")
            git(root, "config", "user.email", "t@example.org")
            git(root, "config", "user.name", "t")
            git(root, "config", "commit.gpgsign", "false")
            (root / "target.txt").write_text("t\n")
            git(root, "add", "-A")
            git(root, "commit", "-q", "-m", "base")
            base = git(root, "rev-parse", "HEAD")
            git(root, "update-ref", "refs/remotes/origin/main", base)
            os.symlink("target.txt", root / "link")
            reviewed(lambda *a: run(root, *a))
            git(root, "add", "-A")
            git(root, "commit", "-q", "-m", "link")
            head = git(root, "rev-parse", "HEAD")
            self.assertTrue(vs.covers(str(root), head, base)["covered"])


class AdoptSquashTest(unittest.TestCase):
    """adopt-squash prints the `git merge -s ours` command without mutating HEAD (landing-v2 §6, §12)."""

    @classmethod
    def setUpClass(cls):
        cls.template_dir = tempfile.TemporaryDirectory()
        root = Path(cls.template_dir.name) / "repo"
        root.mkdir()
        g = lambda *a: git(root, *a)
        g("init", "-q", "-b", "main")
        for key, value in (("user.email", "t@example.org"), ("user.name", "t"), ("commit.gpgsign", "false")):
            g("config", key, value)
        (root / ".gitignore").write_text(".claude/\n")
        (root / "shared.py").write_text("a = 0\nb = 0\nc = 0\nd = 0\ne = 0\n")
        g("add", "-A")
        g("commit", "-q", "-m", "chore: base")
        g("checkout", "-q", "-b", "feature")
        (root / "shared.py").write_text("a = 'pr'\nb = 0\nc = 0\nd = 0\ne = 0\n")
        (root / "feature.py").write_text("f = 1\n")
        g("add", "-A")
        g("commit", "-q", "-m", "feat: first PR")
        cls.head = g("rev-parse", "HEAD")
        cls.squash = g("commit-tree", cls.head + "^{tree}", "-p", "main", "-m", "feat: first PR (#7)")
        g("update-ref", "refs/heads/main", cls.squash)
        (root / "shared.py").write_text("a = 'later'\nb = 0\nc = 0\nd = 0\ne = 0\n")
        g("commit", "-q", "-am", "feat: second PR")
        g("checkout", "-q", "main")
        (root / "shared.py").write_text("a = 'pr'\nb = 0\nc = 0\nd = 0\ne = 'main'\n")
        (root / "main_only.py").write_text("m = 1\n")
        g("add", "-A")
        g("commit", "-q", "-m", "feat: main moves on")
        g("checkout", "-q", "feature")
        g("update-ref", "refs/remotes/origin/main", "main")
        cls.template = root

    @classmethod
    def tearDownClass(cls):
        cls.template_dir.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.root = base / "repo"
        shutil.copytree(self.template, self.root, symlinks=True)
        self.bin = base / "bin"
        self.bin.mkdir()
        self.prs, self.log = base / "prs.json", base / "gh-argv.jsonl"
        gh = self.bin / "gh"
        gh.write_text(
            f"#!{sys.executable}\nimport json, sys\n"
            f"open({str(self.log)!r}, 'a').write(json.dumps(sys.argv[1:]) + '\\n')\n"
            f"text = open({str(self.prs)!r}).read()\n"
            "if text == 'FAIL':\n    print('HTTP 502', file=sys.stderr); sys.exit(1)\n"
            "print(text)\n"
        )
        gh.chmod(0o755)
        self.answer([self.pr(7, self.head, self.squash)])

    def tearDown(self):
        self.tmp.cleanup()

    def pr(self, number, head, squash, merged="2026-10-20T13:37:55Z"):
        return {"number": number, "headRefOid": head, "mergeCommit": {"oid": squash}, "mergedAt": merged}

    def answer(self, prs):
        self.prs.write_text(prs if isinstance(prs, str) else json.dumps(prs))

    def adopt(self, repo=("--repo", "o/r")):
        env = {**os.environ, "PATH": f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}"}
        return subprocess.run(
            [sys.executable, str(SCRIPT), "adopt-squash", *repo],
            cwd=self.root,
            capture_output=True,
            text=True,
            env=env,
        )

    def test_the_merged_prs_are_read_only_in_the_repository_given(self):
        for repo in ((), ("--repo", ""), ("--repo", "o")):
            self.assertEqual(self.adopt(repo).returncode, 2, repo)
        self.assertFalse(self.log.exists())

    def test_adopt_squash_prints_the_merge_command_and_does_not_move_head(self):
        before = git(self.root, "rev-parse", "HEAD")
        tree = git(self.root, "rev-parse", "HEAD^{tree}")
        result = self.adopt()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(git(self.root, "rev-parse", "HEAD"), before, "script never runs git merge")
        self.assertIn("adopt #7", result.stdout)
        cmd_lines = [line.strip() for line in result.stdout.splitlines() if line.strip().startswith("git merge ")]
        self.assertEqual(len(cmd_lines), 1, result.stdout)
        # Running the printed command adopts #7 cleanly and lets main merge without conflict.
        subprocess.run(shlex.split(cmd_lines[0]), cwd=self.root, check=True, capture_output=True)
        self.assertEqual(git(self.root, "rev-parse", "HEAD^{tree}"), tree)
        self.assertEqual((git(self.root, "rev-parse", "HEAD^1"), git(self.root, "rev-parse", "HEAD^2")),
                         (before, self.squash))
        merged = subprocess.run(
            ["git", "merge", "--no-edit", "-m", "chore: integrate origin/main before shipping", "origin/main"],
            cwd=self.root, capture_output=True, text=True,
        )
        self.assertEqual(merged.returncode, 0, merged.stdout + merged.stderr)
        self.assertEqual((self.root / "shared.py").read_text(), "a = 'later'\nb = 0\nc = 0\nd = 0\ne = 'main'\n")
        self.assertTrue((self.root / "main_only.py").is_file())

    def test_newest_merge_first_skips_redundant_older_squash(self):
        git(self.root, "checkout", "-q", "feature")
        (self.root / "feature.py").write_text("f = 2\n")
        git(self.root, "commit", "-q", "-am", "feat: third PR")
        head2 = git(self.root, "rev-parse", "HEAD")
        squash2 = git(self.root, "commit-tree", head2 + "^{tree}", "-p", self.squash, "-m", "feat: second (#8)")
        main_tip = git(self.root, "commit-tree", git(self.root, "rev-parse", "main^{tree}"), "-p", squash2, "-m", "main")
        git(self.root, "update-ref", "refs/remotes/origin/main", main_tip)
        self.answer([self.pr(7, self.head, self.squash, "2026-10-20T13:37:55Z"),
                     self.pr(8, head2, squash2, "2026-10-21T07:25:25Z")])
        result = self.adopt()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("adopt #8", result.stdout)
        self.assertNotIn("adopt #7", result.stdout)

    def test_staged_changes_are_refused(self):
        (self.root / "feature.py").write_text("f = 'staged'\n")
        git(self.root, "add", "feature.py")
        result = self.adopt()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("refused: changes are staged", result.stdout)

    def test_unreadable_pr_list_adopts_nothing(self):
        self.answer("FAIL")
        result = self.adopt()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("adopt nothing: `gh pr list` failed: HTTP 502", result.stdout)


if __name__ == "__main__":
    unittest.main()
