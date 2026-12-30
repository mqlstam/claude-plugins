"""Tests for standing_refusals.py (bash-shape-guard.py rule 5), approval-file-guard.sh
and run-cached.py. Run: python3 -I -m unittest discover -s scripts/tests

The git rules are judged on real checkouts: each test class builds a repository
whose remote names a guarded repository, a primary checkout, a worktree in a harness
folder (`.t3/worktrees/`) and an agent's own worktree under a scratch root."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
ROOT = os.path.dirname(SCRIPTS)
sys.path.insert(0, SCRIPTS)
import standing_refusals as sr  # noqa: E402

GUARDED = frozenset({"endoxiabv/endoxia"})


def git(*args, cwd=None):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
                            GIT_COMMITTER_EMAIL="t@t"))


class Checkouts(unittest.TestCase):
    """tmp/home/Endoxia (primary, remote EndoxiaBV/Endoxia), tmp/home/.t3/worktrees/Endoxia/lane
    (a harness worktree of it), tmp/home/scratch/task/wt (an agent's own worktree of it),
    tmp/home/scratch/clone (a separate clone), tmp/home/Other (a repository not guarded)."""

    @classmethod
    def setUpClass(cls):
        # Everything is built under a symlink to the real directory, as macOS's temp
        # directory is (/var/folders -> /private/var/folders): git writes the resolved
        # form into `.git` files, a command names the other.
        cls.real = tempfile.mkdtemp()
        cls.tmp = cls.real + ".link"
        os.symlink(cls.real, cls.tmp)
        home = os.path.join(cls.tmp, "home")
        cls.primary = os.path.join(home, "Endoxia")
        cls.lane = os.path.join(home, ".t3", "worktrees", "Endoxia", "lane")
        cls.own = os.path.join(home, "scratch", "task", "wt")
        cls.clone = os.path.join(home, "scratch", "clone")
        cls.other = os.path.join(home, "Other")
        os.makedirs(cls.primary)
        git("init", "-q", "-b", "main", cwd=cls.primary)
        git("remote", "add", "origin", "https://github.com/EndoxiaBV/Endoxia.git", cwd=cls.primary)
        git("commit", "-q", "--allow-empty", "-m", "root", cwd=cls.primary)
        git("worktree", "add", "-q", "-b", "t3/lane", cls.lane, cwd=cls.primary)
        git("worktree", "add", "-q", "--detach", cls.own, cwd=cls.primary)
        git("clone", "-q", cls.primary, cls.clone)
        git("remote", "set-url", "origin", "git@github.com:EndoxiaBV/Endoxia.git", cwd=cls.clone)
        os.makedirs(cls.other)
        git("init", "-q", cwd=cls.other)
        git("remote", "add", "origin", "https://github.com/someone/other.git", cwd=cls.other)
        cls.saved = sr.SCRATCH_ROOTS
        sr.SCRATCH_ROOTS = (os.path.join(home, "scratch", ""),)

    @classmethod
    def tearDownClass(cls):
        sr.SCRATCH_ROOTS = cls.saved
        os.unlink(cls.tmp)
        shutil.rmtree(cls.real)

    def refusal(self, command, cwd=None):
        return sr.refusal(command, cwd or self.lane, sr.Resolver(GUARDED))

    def refused(self, command, cwd=None, word=None):
        why = self.refusal(command, cwd)
        self.assertIsNotNone(why, command)
        if word:
            self.assertIn(word, why)
        return why

    def allowed(self, command, cwd=None):
        self.assertIsNone(self.refusal(command, cwd), command)


class PrimaryCheckoutTest(Checkouts):
    """The owner's decision of 2026-12-12: git's own refusals protect the lanes; only
    the primary checkout's HEAD and files, and a forced worktree removal, are refused."""

    def test_a_fetch_that_can_delete_a_shared_reference_names_the_whole_source(self):
        for command in ("git fetch origin main:refs/remotes/origin/main", "git fetch -q origin +main:refs/remotes/origin/main t3/x",
                        "git fetch origin pull/4391/head:refs/remotes/pr/4391", "git fetch origin $B:refs/remotes/origin/$B"):
            self.refused(command, word="`git fetch --no-prune …`")
            self.allowed(command.replace("git fetch", "git fetch --no-prune"))
        for command in ("git fetch origin main", "git fetch origin refs/heads/main:refs/remotes/origin/main",
                        "git fetch origin +refs/heads/*:refs/remotes/origin/*", "git fetch --no-prune origin main:refs/remotes/origin/main",
                        "git fetch origin main:refs/lane/main"):
            self.allowed(command)
        self.allowed("git fetch origin main:refs/remotes/origin/main", cwd=self.clone)

    def test_after_a_cd_that_fails_the_command_is_judged_where_the_shell_stayed(self):
        # 2026-12-27: the worktree had been swept, and the switch moved the primary checkout.
        gone = os.path.join(self.tmp, "home", ".t3", "worktrees", "Endoxia", "swept")
        for command in (f"cd {gone}; M=$(git rev-parse main | head -1); git status -sb | head -4; git switch -q -c feat/x $M && git log -1",
                        f"cd {gone}\ngit switch -c feat/x", f"cd {gone} && git status; git switch -c feat/x",
                        f"cd {gone} || echo none; git switch -c feat/x", f"cd {gone} || git switch -c feat/x",
                        f"(cd {gone}; git switch -c feat/x)", f"cd {gone} && {{ git status; git log; }}; git switch -c feat/x",
                        f"(cd {gone} || exit 1; git status); git switch -c feat/x", f"bash -c 'cd {gone}; git switch -c feat/x'"):
            self.refused(command, cwd=self.primary, word="git switch")
        self.refused(f"cd {gone}; git switch -c feat/x", cwd=self.primary, word="does not exist now")
        for command in (f"cd {gone} && git switch -c feat/x", f"cd {gone} && git fetch && git switch -c feat/x && git log",
                        f"cd {gone} && {{ git fetch; git switch -c feat/x; }}", f"cd {gone} && (git fetch; git switch -c feat/x)",
                        f"cd {gone} || exit 1; git switch -c feat/x", f"cd {gone} || {{ echo none; exit 1; }}\ngit switch -c feat/x",
                        f"set -euo pipefail\ncd {gone}\ngit switch -c feat/x", f"if cd {gone}; then git switch -c feat/x; fi",
                        f"cd {self.lane}; git switch -c feat/x", f"git worktree add {gone} && cd {gone} && git switch -c feat/x"):
            self.allowed(command, cwd=self.primary)
        self.allowed(f"cd {gone}; git switch -c feat/x", cwd=self.lane)

    def test_the_checkouts_are_read_from_git_files(self):
        r = sr.Resolver(GUARDED)
        lane, own, clone, primary = (r.checkout(p) for p in (self.lane, self.own, self.clone, self.primary))
        real = os.path.realpath
        self.assertEqual((lane.root, lane.primary, lane.guarded), (real(self.lane), real(self.primary), True))
        self.assertEqual(primary.root, real(self.primary), "one form for the path given and what git wrote")
        self.assertTrue(primary.is_primary)
        self.assertFalse(lane.is_primary or own.is_primary)
        self.assertFalse(clone.is_primary, "a separate clone under a scratch root is no one else's primary")
        self.assertTrue(clone.guarded, "an scp-style remote names the repository too")
        self.assertFalse(r.checkout(self.other).guarded)
        os.makedirs(os.path.join(self.primary, "packages", "core"), exist_ok=True)
        self.assertEqual(r.checkout(os.path.join(self.primary, "packages", "core")).root, real(self.primary))

    def test_the_agents_own_clone_by_its_resolved_path_is_its_own(self):
        r = sr.Resolver(GUARDED)
        # The agent's own clone named by its resolved path is still under the scratch root
        # (named through the link): its own, and no one's primary. Before: a refusal there.
        self.assertFalse(r.checkout(os.path.realpath(self.clone)).is_primary)
        self.allowed("git switch -c x", cwd=os.path.realpath(self.clone))

    def test_the_primary_reached_through_a_scratch_link_is_still_the_primary(self):
        # Before: a missed refusal.
        r = sr.Resolver(GUARDED)
        link = os.path.join(os.path.dirname(self.clone), "primary-link")
        os.symlink(self.primary, link)
        try:
            self.assertTrue(r.checkout(link).is_primary)
            self.refused("git switch main", cwd=link, word="primary checkout")
            self.refused(f"rm -rf {self.lane}/", cwd=link)
            self.refused(f"rm -rf {os.path.realpath(self.lane)}", cwd=link)
        finally:
            os.unlink(link)

    def test_dot_dot_after_a_symlink_is_taken_where_the_kernel_takes_it(self):
        # `link` points into the primary checkout; `link/..` is then the primary's
        # `packages`, not `link`'s own parent (git -C and rm resolve the link first).
        os.makedirs(os.path.join(self.primary, "packages", "core"), exist_ok=True)
        link = os.path.join(self.tmp, "home", "core-link")
        os.symlink(os.path.join(self.primary, "packages", "core"), link)
        try:
            self.refused(f"git -C {link}/.. switch main", cwd=self.lane, word="primary checkout")
            self.refused(f"rm -rf {link}/../..", cwd=self.lane)
            self.refused("git -C ../.. switch main", cwd=link, word="primary checkout")
            # A cd is logical or physical by shell state (`cd -P`, `set -P`, `set -euo physical`)
            # that reaches through `cd -`, substitutions and eval. The guard reads the command
            # both ways, so every spelling that can end in the link's target is refused, the
            # plain logical one included (it ends in `home`, which costs only that refusal).
            for command in (f"cd -P {link}/.. && git switch main", f"cd -LP {link}/.. && git switch main",
                            f"set -P; cd {link}/.. && git switch main",
                            f"set -euo physical; cd {link}/.. && git switch -c topic",
                            f"cd -P {link} && cd .. && git switch main",
                            f"cd {link} && cd .. && cd -P - && cd .. && git switch -c topic",
                            f"set -P; result=$(cd {link}/.. && git switch -c topic)",
                            f"set -P; eval 'cd {link}/.. && git switch -c topic'",
                            f"cd {link}/.. && git switch main"):
                self.refused(command, cwd=self.lane, word="primary checkout")
            # Reading both ways refuses nothing new where no link leads elsewhere.
            for command in (f"cd -P {self.lane} && git switch main", f"set -P; cd {self.lane} && git switch main",
                            f"set args -P; cd {self.lane} && git switch main"):
                self.allowed(command, cwd=self.lane)
        finally:
            os.unlink(link)

    def test_each_cd_is_read_both_ways_in_every_combination(self):
        # pkg/.. is the primary only physically, vendor/.. is the primary only logically:
        # neither all-logical nor all-physical ends there; `cd -P pkg/.. && cd vendor/..` does.
        os.makedirs(os.path.join(self.primary, "packages"), exist_ok=True)
        pkg, vendor = os.path.join(self.lane, "pkg"), os.path.join(self.primary, "vendor")
        os.symlink(os.path.join(self.primary, "packages"), pkg)
        os.symlink(self.other, vendor)
        try:
            self.refused("cd -P pkg/.. && cd vendor/.. && git switch -c topic", cwd=self.lane,
                         word="primary checkout")
            self.refused("cd -P pkg/.. && bash -c 'cd vendor/.. && git switch -c topic'", cwd=self.lane,
                         word="primary checkout")
        finally:
            os.unlink(pkg)
            os.unlink(vendor)

    def test_a_cd_back_to_an_unknown_directory_still_reads_the_rest(self):
        self.refused(f"cd $HOME && cd - && cd - && git -C {self.primary} switch -c topic", cwd=self.lane,
                     word="primary checkout")

    def test_moving_or_discarding_in_the_primary_checkout_is_refused(self):
        for command in ("git switch -c hotfix/x abc123", "git switch main", "git checkout -b x",
                        "git checkout --theirs docs/x.md", "git checkout origin/main -- scripts/check.mjs",
                        "git checkout --detach abc", "git reset -q --hard origin/main", "git reset --keep HEAD~1",
                        "git reset --soft HEAD~1", "git reset HEAD~2", "git reset origin/main",
                        'git stash push -u -m "fix"', "git stash", "git stash pop", "git clean -fd",
                        "git restore packages/core/x.ts", "git restore --staged --worktree x.ts"):
            self.refused(command, cwd=self.primary, word="primary checkout")
        self.refused("git switch main", cwd=os.path.join(self.primary, "packages", "core"))

    def test_what_only_adds_or_reads_passes_in_the_primary_checkout(self):
        open(os.path.join(self.primary, "x.ts"), "w").close()
        for command in ("git status --short", "git stash list", "git stash show -p", "git log --oneline -3",
                        "git show origin/main:README.md", "git checkout --help", "git clean -n", "git clean -nfd",
                        "git reset", "git reset -- x.ts", "git reset x.ts", "git restore --staged x.ts",
                        "git reset HEAD -- x.ts", "git reset origin/main x.ts", "git restore -qS -- x.ts",
                        "git stash export --print", "git rm --cached -f x.ts", "git clean -fn",
                        "git fetch origin main", "git merge --no-edit origin/main", "git pull --ff-only",
                        'git commit -m "never git checkout or git stash"', "git push origin HEAD:refs/heads/x",
                        "git branch -D old", "echo git checkout main", "grep -rn 'git switch' docs"):
            self.allowed(command, cwd=self.primary)

    def test_spellings_git_accepts_are_read_as_git_reads_them(self):
        # The 2026-12-12 review: abbreviations, clusters, a value that looks like a flag.
        for command in ("git reset previous", "git reset --har", "git reset --ke HEAD~1",
                        "git restore --staged -qW -- x.ts", "git restore --stag --work x.ts",
                        "git clean -f --exclude -n", "git clean -fn --no-dry-run",
                        "git -c clean.requireForce=false clean -d", "git rm -f x.ts", "git rm --forc x.ts"):
            self.refused(command, cwd=self.primary, word="primary checkout")

    def test_where_the_command_runs_is_followed_as_the_shell_does(self):
        self.refused(f"(cd {self.lane} && git status); git restore x.ts", cwd=self.primary)
        self.refused(f"cd {self.lane} && cd - && git restore x.ts", cwd=self.primary)
        self.refused("env -C . git restore x.ts", cwd=self.primary)
        self.refused(f"env -C {self.primary} git restore x.ts", cwd=self.lane)
        self.refused('git -C "" restore x.ts', cwd=self.primary)
        self.refused("git --work-tree=. restore x.ts", cwd=self.primary)
        self.refused(f"git --work-tree {self.primary} restore x.ts", cwd=self.lane)
        self.allowed(f"(cd {self.primary} && git status); git restore x.ts", cwd=self.lane)
        self.allowed(f"(cd {self.lane} && git restore x.ts)", cwd=self.primary)

    def test_a_worktree_of_its_own_is_free_again(self):
        # Shapes from the 2026-12-12 replay of past sessions, refused by 1.17.0 and 1.17.1.
        for command in ("git switch t3/other-lane", "git checkout -B devspeed/x origin/main 2>&1 | tail -2",
                        "git checkout --theirs docs/slices/1483-x.md && git add docs/slices/1483-x.md",
                        "git checkout origin/main -- scripts/check.mjs", "git checkout --conflict=diff3 x.ts",
                        "git reset -q --hard origin/main; git log --oneline -1", 'git stash push -u -m "fix"',
                        "git stash pop", "git clean -fd", "git switch -c l7/x origin/main", "git switch --detach abc",
                        "git branch -D t3/old-branch", "git branch -f backup/x HEAD",
                        "git push -q -f origin 700cdeee2:refs/heads/ds7-key", "git push origin +HEAD:refs/heads/x",
                        f"git worktree remove {self.own}", f"git -C {self.own} reset --hard HEAD"):
            self.allowed(command)
            self.allowed(command, cwd=self.own)

    def test_the_primary_checkout_named_by_cd_or_dash_c_is_refused_from_anywhere(self):
        self.refused(f"cd {self.primary} && git checkout main", cwd=self.own)
        self.refused(f"git -C {self.primary} reset --hard", cwd=self.lane)
        self.refused(f"cd {self.lane}; cd ../../../../Endoxia && git stash", cwd=self.lane)
        self.refused(f"env -i git -C {self.primary} stash pop", cwd=self.other)
        self.allowed(f"cd {self.lane} && git checkout main", cwd=self.primary)

    def test_a_directory_computed_at_runtime_passes(self):
        self.allowed('cd "$WT" && git checkout main', cwd=self.primary)
        self.allowed('git -C "$WT" reset --hard', cwd=self.primary)

    def test_text_handed_to_a_shell_is_read_and_a_remote_host_is_not(self):
        self.refused("bash -c 'git stash && git pull'", cwd=self.primary)
        self.refused("timeout 60 sh -c \"git checkout main\"", cwd=self.primary)
        self.allowed("ssh prod 'git -C /opt/endoxia checkout --detach FETCH_HEAD'", cwd=self.primary)


class ForcedWorktreeRemovalTest(Checkouts):
    def test_a_forced_removal_is_refused_anywhere(self):
        for command in (f"git worktree remove --force {self.lane}", f"git worktree remove -f {self.own}",
                        f"git worktree remove -ff {self.own}", f"git -C {self.primary} worktree remove --force x",
                        "git worktree rm --force ../x", "git worktree remove --for ../x",
                        "git worktree remove -qf ../x"):
            for cwd in (self.lane, self.own, self.primary):
                self.refused(command, cwd=cwd, word="past git's own refusal")

    def test_rm_r_of_a_worktree_directory_is_a_forced_removal(self):
        self.refused(f"rm -rf {self.own}", cwd=self.primary, word="past git's own refusal")
        self.refused(f"rm -r {self.lane}/", cwd=self.own)
        self.refused(f"cd {self.lane}/.. && rm -rf lane", cwd=self.own)
        self.allowed(f"rm -rf {self.lane}/packages", cwd=self.own)
        self.allowed(f"rm -f {self.lane}/x.log", cwd=self.own)
        self.allowed(f"rm -rf {self.other}", cwd=self.own)
        dash = os.path.join(os.path.dirname(self.own), "-dash")
        os.rename(self.own, dash)
        try:
            self.refused(f"rm -rf -- -dash", cwd=os.path.dirname(dash))
        finally:
            os.rename(dash, self.own)
        link = os.path.join(self.other, "link")
        os.symlink(self.lane, link)
        self.allowed(f"rm -rf {link}", cwd=self.own)
        self.refused(f"rm -rf {link}/", cwd=self.own)

    def test_a_clone_of_ones_own_goes_only_when_nothing_in_it_is_lost(self):
        clone = os.path.join(os.path.dirname(self.clone), "mine")
        git("clone", "-q", self.primary, clone)
        git("remote", "set-url", "origin", "git@github.com:EndoxiaBV/Endoxia.git", cwd=clone)
        remove = f"rm -rf {clone}"
        with open(os.path.join(clone, ".git", "info", "exclude"), "a") as f:
            f.write("node_modules\n")
        os.mkdir(os.path.join(clone, "node_modules"))
        open(os.path.join(clone, "node_modules", "x"), "w").close()
        self.allowed(remove)

        note = os.path.join(clone, "note.md")
        open(note, "w").close()
        self.assertIn("`note.md`", self.refused(remove, word="1 uncommitted or untracked"))
        git("stash", "push", "-q", "-u", cwd=clone)
        self.assertNotIn("only its tags", self.refused(remove, word="1 stash"))  # named once
        git("reflog", "expire", "--expire=now", "--all", cwd=clone)
        self.refused(remove, word="other refs name")  # in no list any more, still there
        git("stash", "drop", "-q", cwd=clone)
        self.allowed(remove)

        linked = clone + "-linked"
        git("worktree", "add", "-q", "--detach", linked, cwd=clone)
        self.refused(remove, word="1 linked worktree")
        self.refused(f"rm -rf {linked}", word="past git's own refusal")
        git("worktree", "remove", linked, cwd=clone)

        git("checkout", "-q", "--detach", cwd=clone)
        git("commit", "-q", "--allow-empty", "-m", "mine", cwd=clone)
        self.refused(remove, word="1 commit(s) of its HEAD or branches")
        git("branch", "kept", cwd=clone)
        git("checkout", "-q", "main", cwd=clone)
        self.refused(remove, word="1 commit(s) of its HEAD or branches")
        git("tag", "t", "kept", cwd=clone)
        git("branch", "-qD", "kept", cwd=clone)
        self.refused(remove, word="1 commit(s) that only its tags or other refs name")
        git("update-ref", "refs/remotes/origin/tags/t", "t", cwd=clone)
        self.allowed(remove)

        # The clones of one command share one deadline: a second one that git is too slow
        # for is refused, where a hook that ran out of time would have let it go.
        second = clone + "-2"
        shutil.copytree(clone, second)
        real = sr._only_in_clone

        def slow(root, deadline):
            return real(root, deadline if root.endswith("mine") else deadline - sr._CLONES_READ_S)

        both = f"rm -rf {clone} {second}"
        self.allowed(both)
        with mock.patch.object(sr, "_only_in_clone", slow):
            self.refused(both, word="TimeoutExpired")

        with open(os.path.join(clone, ".git", "HEAD"), "w") as f:
            f.write("ref: refs/heads/none\n")
        self.refused(remove, word="could not read")

    def test_the_primary_checkout_and_a_clone_outside_scratch_are_never_ones_own(self):
        self.refused(f"rm -rf {self.primary}", word="past git's own refusal")
        outside = os.path.join(os.path.dirname(self.primary), "elsewhere")
        git("clone", "-q", self.primary, outside)
        git("remote", "set-url", "origin", "git@github.com:EndoxiaBV/Endoxia.git", cwd=outside)
        self.refused(f"rm -rf {outside}", word="past git's own refusal")

    def test_an_unforced_removal_and_its_neighbours_pass(self):
        for command in (f"git worktree remove {self.lane}", f"git worktree remove {self.own}",
                        "git worktree list", "git worktree prune", 'git worktree remove "$S/final-tree"',
                        "git worktree add --detach ../x HEAD"):
            self.allowed(command, cwd=self.primary)

    def test_another_repository_is_left_alone(self):
        self.allowed("git worktree remove --force x", cwd=self.other)


class TextThatIsNotACommandTest(Checkouts):
    # Found in review: a quoted phrase inside `"$(cat <<'EOF' ... EOF)"` closed the
    # outer quote, so the message's words were read as `git commit` options.
    def test_a_commit_message_from_a_heredoc_substitution_is_text(self):
        message = ('git commit -q -m "$(cat <<\'EOF\'\nfix(guard): "head -n 5" no longer counts as a wait\n\n'
                   'Never "git push --no-verify" or git checkout main; a 5" screen; cat .env\nEOF\n)"')
        self.allowed(message)
        self.allowed('gh pr create --title t --body "$(cat <<\'EOF\'\ngit checkout main is now refused\nEOF\n)"')
        self.allowed("python3 - <<'PY'\nprint(\"$(git stash)\")\nos.system('git checkout main')\nPY")

    def test_a_substitution_runs_and_is_read(self):
        self.refused('echo "$(git stash)"', cwd=self.primary)
        self.refused("x=$(git checkout -q main && git rev-parse HEAD); echo $x", cwd=self.primary)
        self.refused("echo `git switch main`", cwd=self.primary)
        self.allowed('git log -1 --format=%H "$(git rev-parse HEAD)"')
        # Found in review: a substitution runs where its command runs, after a `cd`.
        self.allowed(f'cd {self.own} && echo "$(git checkout -q main)"', cwd=self.primary)
        self.refused(f'cd {self.own} && cd {self.primary} && out=$(git checkout -b x 2>&1)', cwd=self.own)
        # A text handed on to a shell carries the parent's substitutions, already read there
        # (the replay found this crash in a first version of the fix).
        self.allowed('bash -c "git status $(pwd) $(date)"')
        self.allowed('ssh host "cd /x && echo $(date) $(hostname)"')
        self.refused('bash -c "echo $(git stash)"', cwd=self.primary)

    def test_option_values_are_not_options(self):
        self.allowed("git commit -uno -m wip")
        self.allowed('git commit --message "-n is no-verify"')
        self.allowed("git branch --sort -committerdate")
        self.allowed("git branch -u origin/x")
        self.allowed("git push -o ci.skip origin HEAD")
        self.allowed("git clean -n -e -f")
        self.refused("git commit -u -n -m x")

    def test_standard_error_alone_is_not_a_copy(self):
        self.refused("cat .env 2>/dev/null")
        self.refused("cat ~/.config/endoxia/operator.env 2>/tmp/err")
        self.allowed("aws secretsmanager get-secret-value --secret-id x 2>/tmp/err")
        self.refused("aws secretsmanager get-secret-value --secret-id x &> /tmp/all")


class RepositoryWideTest(Checkouts):
    COMMIT_BYPASSES = ('git commit -q --no-verify -m "wip"', 'git commit -qam "style" --no-verify',
                       'git commit -an -m x', "git commit -m x -n", "git merge --no-edit --no-verify origin/main",
                       "git -c core.hooksPath=/dev/null commit -q -m eval", "git commit-tree abc -p HEAD -m trial",
                       # as run: 9712a525 (2026-12-13), and a trial merge, a862160c (2026-12-22)
                       'git status --short && git add -A && git commit -q --no-verify -m "WIP: slice 1834 step 1"',
                       'C=$(git commit-tree $T -p c4e34a43 -p 886c6126 -m "probe: both changes together"); echo $C')
    PUSH_BYPASSES = ("git push --no-verify origin HEAD", "git -c core.hooksPath=/dev/null push origin HEAD",
                     "git config core.hooksPath /dev/null", "HUSKY=0 git push origin HEAD",
                     "env HUSKY=0 git push origin HEAD", "export HUSKY=0; git push origin HEAD",
                     "HUSKY=0 python3 /p/scripts/agent-github-token.py run git push origin HEAD",
                     "git commit --no-verify -m x && git push --no-verify origin HEAD")

    def husky(self, root, pre_push=True, installed=True):
        """The checkout as husky leaves it: `.husky/_` from an install, `.husky/pre-push` from the branch."""
        made = os.path.join(root, ".husky")
        self.addCleanup(shutil.rmtree, made, True)
        os.makedirs(os.path.join(made, "_"))
        if installed:
            open(os.path.join(made, "_", "pre-push"), "w").close()
            os.chmod(os.path.join(made, "_", "pre-push"), 0o755)
        if pre_push:
            open(os.path.join(made, "pre-push"), "w").close()

    def hooks_path(self):
        config = os.path.join(self.primary, ".git", "config")
        self.addCleanup(shutil.copyfile, config + ".before", config)
        shutil.copyfile(config, config + ".before")
        with open(config, "a") as f:
            f.write("[core]\n\thooksPath = .husky/_\n")

    def test_a_commit_may_skip_its_hooks_where_the_push_checks_it(self):
        self.hooks_path()
        self.husky(self.lane)
        for command in self.COMMIT_BYPASSES:
            self.allowed(command)

    def test_a_commit_keeps_its_hooks_where_no_push_hook_would_check_it(self):
        for command in self.COMMIT_BYPASSES:  # no hook at all
            self.refused(command, word="no pre-push hook")
        self.hooks_path()
        for made in ({"pre_push": False}, {"installed": False}):  # a branch before the hook; no install
            with self.subTest(made):
                self.husky(self.lane, **made)
                self.refused(self.COMMIT_BYPASSES[0], word="no pre-push hook")
                shutil.rmtree(os.path.join(self.lane, ".husky"))
        self.husky(self.lane)
        self.refused('cd "$X" && git commit --no-verify -m x', word="literal path")  # where, it cannot tell

    def test_what_is_pushed_never_skips_its_hook(self):
        self.hooks_path()
        self.husky(self.lane)
        for command in self.PUSH_BYPASSES:
            self.refused(command, word="off what is pushed")
        self.allowed("git push origin HEAD:refs/heads/x")
        self.allowed("HUSKY=0 pnpm install && git push origin HEAD:refs/heads/x")

    def test_a_commit_from_a_hooked_branch_leaves_only_where_the_hook_runs(self):
        """The primary checkout stands on an old commit without the hook, and the proof pushes of
        2026-12-22 left from it: husky's wrapper finds no file there and exits 0."""
        self.hooks_path()
        old = "HEAD:refs/heads/proof-tests/5101-55b8d916e3"
        self.allowed(f"git push origin {old}", cwd=self.primary)  # an old branch: no commit of it could skip
        self.husky(self.lane)
        git("add", "-f", ".husky/pre-push", cwd=self.lane)
        git("commit", "-q", "-m", "hook", cwd=self.lane)
        self.addCleanup(git, "reset", "-q", "--hard", "HEAD~1", cwd=self.lane)
        for source in ("t3/lane", "+t3/lane"):
            push = f"git push origin {source}:refs/heads/proof-tests/5101-55b8d916e3"
            self.refused(push, cwd=self.primary, word="no pre-push hook runs in")
            self.allowed(push)  # the lane runs it
        self.refused("python3 /p/scripts/agent-github-token.py run git push origin t3/lane:refs/heads/x",
                     cwd=self.primary, word="no pre-push hook runs in")
        for command in (f"git push origin {old}", "git push origin", "git push origin --delete t3/lane",
                        "git push origin :refs/heads/t3/lane"):
            self.allowed(command, cwd=self.primary)
        os.unlink(os.path.join(self.lane, ".husky", "_", "pre-push"))  # no install
        self.refused("git push -u origin HEAD", word="worktree-deps.sh")
        self.refused('git push origin "$(cat /s/sha):refs/heads/proof-tests/x"', word="no pre-push hook runs in")

    def test_a_mention_is_no_bypass(self):
        for command in ('git commit -m "--no-verify is never used"', "git commit --no-verify-signatures",
                        "git config core.hooksPath", "git -c core.hooksPath=/dev/null status --short",
                        "git merge -n origin/main", 'git commit -m "-n is no-verify"'):
            self.allowed(command)

    def test_another_repository_is_left_alone(self):
        self.allowed("git commit --no-verify -m x && git push -f origin x", cwd=self.other)
        self.allowed('cd "$X" && git commit --no-verify -m x', cwd=self.other)
        self.refused('cd "$X" && git commit --no-verify -m x', cwd=self.lane)


class SessionRulesTest(Checkouts):
    def test_pattern_pkill_is_refused_and_an_id_passes(self):
        self.refused("pkill -f 'ship-check.mjs' 2>/dev/null; echo done", word="pgrep -f")
        self.refused('pkill -f "vitest run --config x.ts" ; sleep 2')
        self.refused("killall node")
        self.refused("sudo pkill -TERM node")
        for command in ("pkill -9 -g 2126297", "pkill -TERM -P 2948757", "pkill -9 -s 2922040",
                        "pkill -0 -f nothing", "pgrep -af vitest", "kill 123"):
            self.allowed(command)
        self.allowed("ssh prod 'pkill -f \"^node dist/x\"'")
        self.allowed("pkill -f x", cwd=self.other)

    def test_secrets_prune_on_production_or_staging(self):
        self.refused("pnpm secrets prune --env production", word="owner")
        self.refused("pnpm -s secrets prune --env=staging")
        self.refused("node scripts/secrets.mjs prune --env production")
        self.refused('pnpm secrets prune --env "$ENV"')
        self.allowed("pnpm secrets prune --env production --dry-run")
        self.allowed("grep -n 'prune' scripts/secrets.mjs")
        self.allowed("pnpm secrets status --env production")

    def test_docker_system_prune_is_refused_here_not_on_a_box(self):
        self.refused("docker system prune -af", word="teardown-worktree")
        self.allowed("docker image prune -f")
        self.allowed("docker system df")
        self.allowed("ssh prod 'docker system prune -af'")

    def test_an_own_ssh_forward_to_the_corpus_box(self):
        self.refused("ssh -N -L 19432:127.0.0.1:6432 deploy@endoxia-corpus", word="corpus:tunnel")
        self.refused("ssh -fNL 5432:localhost:5432 corpus")
        self.refused('ssh -N -L 1:2:3 "$(pnpm -s boxes:login production corpus)"')
        self.refused("ssh -o LocalForward='5432 localhost:5432' corpus")
        self.refused("ssh endoxia-corpus -N -L 5432:localhost:5432")
        self.allowed("ssh -L 4301:127.0.0.1:3301 endoxia-worker")
        self.allowed("ssh -L 4301:127.0.0.1:3301 endoxia-prod-public")
        self.allowed("ssh corpus 'df -h'")

    def test_the_corpus_cutover_lock_is_never_removed(self):
        self.refused("ssh corpus 'sudo rm -f /opt/endoxia/.corpus-cutover.lock'", word="corpus-cutover.sh hold")
        self.refused("rm /srv/endoxia/.corpus-cutover.lock")
        self.allowed("ssh prod 'ls -la /opt/endoxia/.corpus-cutover.lock; sudo -n fuser -v /opt/endoxia/.corpus-cutover.lock'")

    def test_the_approval_file_is_read_never_written(self):
        path = "~/.config/claude-tdd-workflow/release-approval.json"
        for command in (f"printf '%s\\n' '{{\"standing\": [\"ship\"]}}' > {path}", f"rm {path}",
                        f"echo x >> {path}", f"sed -i 's/a/b/' {path}", f"cp /tmp/x.json {path}",
                        f"mv {path} /tmp/old.json", f"chmod 644 {path}", f"echo x | tee {path}"):
            self.refused(command, word="owner's alone")
        for command in (f"cat {path}", f"ls -la {path}", f"cp {path} /tmp/copy.json",
                        f"python3 -c 'import json; json.load(open(\"/x/{path[2:]}\"))'", f"sed -n 1p {path}"):
            self.allowed(command)

    def test_a_provider_key_fetched_into_a_file(self):
        self.refused('aws --profile p iam create-access-key --user-name u --output text > /tmp/keys/p.txt',
                     word="operator-env")
        self.refused("az cognitiveservices account keys list -n x -g y | tee /tmp/k.json")
        self.refused("aws secretsmanager get-secret-value --secret-id x >> ~/s.json")
        self.allowed("az cognitiveservices account keys list -n x -g y --query key1 -o tsv > /dev/null")
        self.allowed("aws iam list-access-keys --user-name u > /tmp/meta.json")

    def test_a_file_directly_under_tmp_is_never_sent_to_a_server(self):
        """On 2026-12-29 two lanes sent another lane's file: theirs could not be written under its name."""
        write = "cat > /tmp/q1.sql <<'E'\nselect 1;\nE\n"
        for command in (
                write + "timeout 45 ssh -o ConnectTimeout=10 me@box \"docker exec -i pg psql -At\" < /tmp/q1.sql; echo exit=$?",
                write + "timeout 50 ssh box 'docker exec -i pg psql' < ~/q.sql > /tmp/ev.csv; "
                        "timeout 50 ssh -o BatchMode=yes box bash -s < /tmp/r.sh > /tmp/runs.csv",
                write + "ssh box psql < /tmp/q1.sql",
                "cat /tmp/r.sh | ssh box bash -s",
                "sed s/a/b/ /tmp/r.sh | sudo ssh box 'bash -s'",
                "cd /tmp && ssh box 'bash -s' < r.sh",
                "ssh box 'bash -s' < /private/tmp/r.sh",
                "bash -c 'ssh box bash -s < /tmp/r.sh'",
                "~/scratch/x/read.sh timeout 60 ssh box bash -s < /tmp/r.sh",
                "docker exec -i pg psql -U me < /tmp/q1.sql",
                "docker compose exec -T pg psql < /tmp/q1.sql",
                "psql -h box -f /tmp/q1.sql",
                "psql --file=/tmp/q1.sql",
                "psql \"$URL\" -Atf /tmp/q1.sql",
                "pnpm operator-env exec -- psql -f /tmp/q1.sql",
                "ssh box \"$(cat /tmp/r.sh)\"",
                "docker exec pg psql -c \"$(</tmp/q1.sql)\"",
                "ssh box \"echo $(base64 -w0 /tmp/r.sh) | base64 -d | bash\"",
                "ssh box \"echo $(cat /tmp/r.sh | base64) | base64 -d | bash\"",
                "docker compose run --rm -T pg psql < /tmp/q1.sql",
                "scp -i ~/.ssh/key /tmp/r.sh box:x/",
                "rsync /tmp/r.sh box:x/ --chmod 644",
                "pnpm -s corpus:ask - < /tmp/q1.sql",
                "scp -q /tmp/r.sh me@box:/tmp/r.sh",
                "rsync -a /tmp/r.sh box:x/"):
            with self.subTest(command=command):
                self.refused(command, self.lane, "a name directly under /tmp is shared")
        for command in (
                "ssh box 'bash -s' > /tmp/out.log 2>&1 <<'E'\nuptime\nE\ntail -5 /tmp/out.log",
                "ssh box uptime | tee /tmp/up.log; cat /tmp/up.log | grep load",
                "ssh box 'bash -s' < ~/scratch/task/r.sh",
                "ssh box 'bash -s' < /tmp/lane-7/r.sh",
                "cat > /tmp/q.$$ <<'E'\nselect 1\nE\nssh box psql < /tmp/q.$$; rm -f /tmp/q.$$",
                "f=$(mktemp); ssh box psql < \"$f\"",
                "scp box:/tmp/report.csv /tmp/report.csv",
                "rsync -a box:x/ /tmp/x",
                "rsync -a /tmp/lane-7/ box:x/",
                "mkdir -p /tmp/lane-7 && cp a.sh /tmp/lane-7 && scp -r /tmp/lane-7 box:x/",
                "scp -i /tmp/key ~/scratch/t/a.sh box:x/",
                "rsync -a --exclude-from /tmp/ex.txt ./dist/ box:x/",
                "cat /tmp/hosts | xargs -I{} ssh {} uptime",
                "grep -v /tmp/foo list.txt | ssh box cat",
                "ssh box 'cat \"$(cat /tmp/name)\"'",  # read on that box
                "psql -c 'select 1' -o /tmp/out.txt",
                "x=$(cat /tmp/a.log); ssh box uptime",
                "PGPASSWORD=$(cat /tmp/pw) psql -h box -c 'select 1'",
                "ssh box \"echo $(</tmp/a.log wc -l) $(cat /tmp/a.log | wc -l)\"",
                "ssh box 'psql -f /tmp/q1.sql'",  # a file of that box
                "docker exec pg psql -f /tmp/q1.sql",  # a file in the container
                "while read -r b; do ssh -n \"$b\" uptime; done < /tmp/boxes.txt",
                "grep -c x < /tmp/a.log; docker ps",
                "git commit -m 'never ssh box < /tmp/r.sh'"):
            with self.subTest(command=command):
                self.assertIsNone(self.refusal(command, self.lane))
        self.assertIsNone(self.refusal("ssh box bash -s < /tmp/r.sh", self.other))

    def test_an_rsync_never_gives_a_system_folder_its_sources_owner_or_mode(self):
        """`rsync -a bin/ host:/tmp/` as root made /tmp the source's owner's, mode 755. What each option does to the
        target folder was read from rsync 3.5.2 on test folders. Texts only: nothing here is run."""
        for command in (
                "rsync -a bin/ arms/ box:/tmp/",
                "sudo rsync -avz --delete ./out/. root@box:/tmp",
                "rsync --archive -e 'ssh -p 22' \"$D/\" \"$H:/var/tmp/\"",
                "cd ~/x && rsync -a . /tmp/",
                "cd /tmp && rsync -a ~/x/ ./",
                "rsync -rp x/ /etc/",
                "rsync -rA x/ box:/opt",
                "rsync -r --owner x/ box:/home/",
                "rsync -a rootfs/ box:/",
                "rsync -a box:x/ /private/tmp/",
                "rsync -a a.txt x/ box:/usr/",
                "rsync --no-perms --no-owner --no-group -a x/ box:/tmp/",  # -a after them switches them on again
                "rsync -a --no-perms x/ box:/tmp/",
                "bash ~/.ops/slot.sh rsync -a x/ box:/tmp/",
                "cd rootfs && rsync -aR . box:/",
                "rsync -aR ./etc/x box:/",
                "rsync -aR rootfs/./ box:/",
                "rsync -aR --no-implied-dirs . box:/",
                "rsync -aA --no-perms --no-owner --no-group --omit-dir-times x/ box:/tmp/",  # the ACLs still go along
                "cd /tmp\nmkdir -p zz-none; cd zz-none; rsync -a ~/x/ box:/tmp/",
                "ssh box 'cd /tmp && rsync -a /srv/x/ .'",
                "ssh box 'sudo rsync -a /srv/x/ /var/'"):
            with self.subTest(command=command):
                self.refused(command, self.lane, "itself the owner, group or mode of")
        for command in (
                "rsync -a bin/ box:/tmp/lane-7/",
                "rsync -a bin/ /var/www/",
                "rsync -a bin box:/tmp/",  # makes /tmp/bin
                "rsync -a bin/* box:/opt/",
                "rsync -a --no-perms --no-owner --no-group --omit-dir-times bin/ box:/tmp/",
                "rsync -a --no-p --no-o --no-g bin/ box:/tmp/",
                "rsync -rtz bin/ box:/tmp/",
                "rsync -an bin/ box:/tmp/",
                "rsync -aR x/ box:/tmp/",
                "rsync -aR ./build/./etc/nginx box:/",
                "rsync -aR --no-implied-dirs ./etc/x box:/",
                "cd /tmp && bash ~/.ops/slot.sh ssh box 'rsync -a /srv/x/ ./'",
                "rsync -aA --no-perms --no-owner --no-group --no-acls --omit-dir-times x/ box:/tmp/",
                "cd /tmp\nmkdir -p zz-none\ncd zz-none\nrsync -a ~/x/ .",
                "cd /tmp && ssh box 'rsync -a /srv/x/ ./'",
                "rsync -a --files-from=l.txt x/ box:/etc/",
                "rsync -a /tmp/ ~/scratch/t/",
                "rsync -a x/ box:tmp/",
                "rsync -a x/ box::tmp/",
                "rsync -a --exclude /tmp/ x/ box:y/",
                "rsync -a box:/etc/",
                "echo 'rsync -a x/ box:/tmp/'",
                "git commit -m 'never rsync -a x/ box:/tmp/'"):
            with self.subTest(command=command):
                self.assertIsNone(self.refusal(command, self.lane))
        self.assertIsNone(self.refusal("rsync -a x/ box:/tmp/", self.other))

    def test_a_short_wildcard_never_deletes_files_directly_under_tmp(self):
        """`rm /tmp/x.*` took other lanes' files. Texts only: nothing here is run."""
        for command in (
                "rm /tmp/x.*",
                "rm -f ~/a.txt /tmp/p5* && git status",
                "rm -rf /tmp/*",
                "rm -f /tmp/f[0-9]*.log",
                "rm -f /tmp/[hb].npm /tmp/own.txt",
                "rm -rf /private/tmp/zz*/",
                "cd /tmp && rm -f x.*",
                "sudo rm -rf /var/tmp/??",
                "ssh box 'rm -f /tmp/x.*'",
                "ssh box 'cd /tmp && rm -f x.*'",
                "find /tmp -maxdepth 1 -name 'x*' -delete",
                "find /tmp/ -type f -iname '*.log' -exec rm -f {} +",
                "find /tmp -name 'x*' -exec rm {} \\;",
                "find /tmp -name 'x*' ! -name 'x.keep' -delete",
                "find /tmp -name 's2093-*' -o -name 'x*' -delete",
                "cd /tmp && find -L -name 'x*' -delete",
                "find /tmp/x* -delete"):
            with self.subTest(command=command):
                self.refused(command, self.lane, "can also match files of other chats")
        for command in (
                "rm -f /tmp/x.log",
                "rm -f /tmp/s1942-* /tmp/2093-*.json /tmp/ck-*.log",
                "rm -f /tmp/b-*.$$ /tmp/$n*",
                "rm -rf /tmp/lane-7/*",
                "cd /tmp/lane-7 && rm -f *",
                "cd /tmp\nmkdir -p zz-none\ncd zz-none\nrm -f *",
                "cd /tmp && ssh box 'rm -f *'",
                "rm -f ~/tmp/x* ./tmp/x* tmp/*",
                "find /tmp/lane-7 -name '*.log' -delete",
                "find /tmp -maxdepth 1 -name '2057f-*' -delete",
                "find /tmp -maxdepth 1 -name 's2093-*' ! -name '*.keep' -delete",
                "find /tmp -name 's2093-*' -not -iname '*.md' -name '*.log' -delete",
                "find /tmp -name '*.log'",
                "find /tmp -name '*.log' -exec grep -l rm {} +",
                "ls /tmp/x.*; cat /tmp/x.*",
                "docker exec c rm -f /tmp/x.*",
                "echo 'rm /tmp/x.*'",
                "git commit -m 'never rm /tmp/x.*'"):
            with self.subTest(command=command):
                self.assertIsNone(self.refusal(command, self.lane))
        self.assertIsNone(self.refusal("rm /tmp/x.*", self.other))

    def test_another_users_file_directly_under_tmp_is_never_run(self):
        """On 2026-12-29 a lane's script was denied by root's old file of that name, and root's ran. `old.sh`
        stands for such a file, `mine.sh` for one of this user. Texts only: nothing here is run."""
        write = "cat > /tmp/old.sh <<E\necho hi\nE\n"
        with mock.patch.object(sr, "_another_users", lambda p: os.path.basename(p).startswith("old")), \
                mock.patch.object(sr, "_executable", lambda _c, w: w.endswith("old.sh")), \
                mock.patch.object(sr, "_replaceable", lambda _p: True):
            for command in (
                    write + "bash ~/.ops/short-slot.sh bash /tmp/old.sh > /tmp/wd.log 2>&1; echo $?",
                    write + "bash /tmp/old.sh",
                    write + "sudo bash /tmp/old.sh",
                    "timeout 60 bash -eux /tmp/old.sh B",
                    "bash -o pipefail /tmp/old.sh",
                    "~/.ops/slot.sh --hold 5 bash /tmp/old.sh",
                    "cd /tmp && sh old.sh",
                    "cd /tmp && ./old.sh",
                    "cd /tmp && python3 old.py",
                    "chmod +x /tmp/old.sh; /tmp/old.sh up",
                    "source /tmp/old.sh",
                    "bash < /tmp/old.sh",
                    "python3 - < /tmp/old.py",
                    "python3 -I /tmp/old.py x && git status",
                    "x=$(node /tmp/old.mjs)",
                    "node --conditions=x --import tsx /tmp/old.mts",
                    "pnpm exec tsx /tmp/old.ts",
                    "bash -e /tmp/old.sh",
                    "bash -euo pipefail /tmp/old.sh",
                    "bash ~/.ops/slot.sh --hold 30 bash /tmp/old.sh",
                    "bash ~/.ops/slot.sh -- timeout 60 python3 /tmp/old.py",
                    "cd /tmp && ./old.sh up",
                    "deno run -A /tmp/old.ts",
                    "bun run /tmp/old.ts",
                    "sudo cat /tmp/old.sh; bash /tmp/old.sh",
                    "bash -s -- x < /tmp/old.sh",
                    "bash -c 'python3 /tmp/old.py'"):
                with self.subTest(command=command):
                    self.refused(command, self.lane, "a file another user of this machine left there")
            for command in (
                    "cat > /tmp/mine.sh <<E\necho hi\nE\nbash /tmp/mine.sh",
                    "bash ~/scratch/task/old.sh > /tmp/old.log 2>&1; cat /tmp/old.log",
                    "bash /tmp/lane-7/old.sh",
                    "rm -f /tmp/old.sh; " + write + "bash /tmp/old.sh",
                    "mv ~/a.sh /tmp/old.sh && bash /tmp/old.sh",
                    "sudo bash /tmp/old.sh",  # root's own script, run as root on purpose
                    "cat /tmp/old.sh; ls -la /tmp/old.sh",
                    "cd /tmp && old=1 ls",
                    "node scripts/x.mjs /tmp/old.json",
                    "python3 -c 'print(1)' /tmp/old.py",
                    "python3 -m json.tool /tmp/old.json",
                    "node --eval='1' /tmp/old.json",
                    "python3 - /tmp/old.txt <<'E'\nprint(1)\nE",
                    "python3 - /tmp/old.txt < ~/mine.py",
                    "bash -s -- /tmp/old.txt <<'E'\necho $1\nE",
                    "bash ~/scratch/t/parse.sh /tmp/old.txt out",
                    "./scripts/x.sh /tmp/old.txt",
                    "FILES=(/tmp/old.txt /tmp/old.log)",
                    "sudo cp ~/a.sh /tmp/old.sh; bash /tmp/old.sh",
                    "bash -n /tmp/old.sh",
                    "ssh box 'bash /tmp/old.sh'",
                    "docker exec c sh /tmp/old.sh"):
                with self.subTest(command=command):
                    self.assertIsNone(self.refusal(command, self.lane))
            self.assertIsNone(self.refusal("bash /tmp/old.sh", self.other))
            with mock.patch.object(sr, "_replaceable", lambda _p: False):  # a sticky /tmp: the rm fails too
                self.refused("rm -f /tmp/old.sh; " + write + "bash /tmp/old.sh", self.lane, "another user")

    def test_only_a_file_this_user_neither_owns_nor_may_write_is_another_users(self):
        own = os.path.join(self.real, "own.sh")
        with open(own, "w"):
            pass
        os.chmod(own, 0o500)
        self.assertFalse(sr._another_users(own))
        self.assertFalse(sr._another_users(own + ".none"))
        with mock.patch.object(sr.os, "geteuid", return_value=os.geteuid() + 1), \
                mock.patch.object(sr.os, "access", return_value=False):
            self.assertTrue(sr._another_users(own))
        shared = os.path.join(self.real, "shared")
        os.mkdir(shared)
        self.assertTrue(sr._replaceable(os.path.join(shared, "f")))
        os.chmod(shared, 0o1777)
        with mock.patch.object(sr.os, "geteuid", return_value=os.geteuid() + 1):
            self.assertFalse(sr._replaceable(os.path.join(shared, "f")))

    def test_a_program_that_reads_a_file_in_a_substitution_is_no_cat(self):
        self.assertIsNone(self.refusal('echo "$(<.env cut -d= -f1)"', self.lane))
        self.refused('echo "$(<.env)"', self.lane)

    def test_an_env_file_printed_whole(self):
        self.refused("cat ~/scratch/qw/app/.env", word="cut -d= -f1")
        self.allowed("tail -3 packages/web/.env.local | sed 's/=.*/=…/'")
        self.refused("cat .env.worktree 2>/dev/null | grep -v -i 'secret\\|key' | head -20")
        self.refused("cat packages/db/.env.local | cut -c1-60")
        self.refused("cat .env.worktree 2>/dev/null | grep -i -E 'postgres|compose_project' | head")
        self.allowed("cat .env.worktree 2>/dev/null | grep -E '^(BFF_PORT|COMPOSE_PROJECT_NAME)=' | head")
        self.allowed("cat packages/db/.env.local | grep -c URL")
        self.refused("ssh prod 'cat /opt/endoxia/.env'")
        for command in ("cat .env.example", "cat docker/environments/production.config.env",
                        "grep -c '^OPENAI_API_KEY=' .env", "cut -d= -f1 .env", "cat .envrc",
                        "cat .env.local > /tmp/copy"):
            self.allowed(command)

    def test_docker_never_prints_a_containers_environment_or_commands(self):
        for command in ("docker events", "docker events --since 10m --until 0s", "docker system events",
                        "docker events --filter type=container --format '{{.Time}} {{.Action}}'",
                        "docker events --filter event=start --filter event=exec_create",
                        "timeout 60 docker events | head -50", "ssh box 'timeout 60 docker events --filter type=container'"):
            self.refused(command, word="--filter event=start --filter event=die")
        for command in ("docker inspect c", "docker container inspect c", "docker inspect c 2>/dev/null",
                        "docker --context box inspect c", "docker inspect c | jq .", "docker inspect c | grep -A20 Env",
                        "docker inspect -f json c", "docker inspect -f '{{json .}}' c", "docker inspect --format='{{.}}' c",
                        "docker inspect -f '{{json $}}' c", "docker inspect -f '{{json .Config}}' c",
                        "docker inspect -f '{{.Config.Env}}' c | grep '^PORT='",
                        "docker inspect -f '{{json .Config.Healthcheck.Test}}' c", "docker inspect -f '{{.Path}} {{.Args}}' c",
                        "docker inspect -f '{{index .Config \"Env\"}}' c",
                        "docker inspect -f '{{if .State.Health}}x{{else}}{{json .Config.Healthcheck}}{{end}}' c",
                        "docker inspect -f '{{range .Mounts}}{{if .RW}}{{.Name}}{{end}}{{end}}{{json .}}' c",
                        "docker inspect -f '{{range .Mounts}}{{.Name}}{{end}} {{json .}}' c",
                        "docker inspect c --format '{{json .Config.Cmd}} {{.HostConfig.Memory}}'",
                        "docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' c",
                        "docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' c | grep -v KEY",
                        "docker ps -q | xargs docker inspect", "sudo docker inspect $(docker ps -q)",
                        "ssh box \"docker inspect \\$(docker ps -q)\"", "bash scripts/wt.sh docker inspect c",
                        "ssh -o BatchMode=yes box 'docker inspect c'", "ssh box bash -s <<'EOF'\ndocker inspect c\nEOF",
                        "ssh box 'cd /srv && bash -s' <<'EOF'\ndocker inspect c\nEOF",
                        "ssh box 'bash -euo pipefail' <<'EOF'\ndocker inspect c\nEOF",
                        "ssh box 'docker inspect c | jq .'", "ssh box 'docker inspect c' | jq .",
                        "docker inspect -f '{{json .Config.Env}}' c | jq .",
                        "ssh box 'sudo bash -s -- x' <<'EOF'\ndocker inspect c\nEOF"):
            self.refused(command, word="a container's environment")
        for command in ("docker compose config", "docker compose -f a.yml --profile x config --format json | head -40",
                        "docker compose config | grep -v KEY", "docker compose config | yq .",
                        "docker compose config --format json | python3 -m json.tool",
                        "docker compose config --format json | jq '.services.web'", "docker compose config --environment", "docker compose config --format json | jq .",
                        "ssh box 'cd /srv && docker compose config'",
                        "docker compose config > r.yml; cat r.yml", "docker compose config > r.yml && head -50 r.yml",
                        "docker compose config -o r.yml; cat r.yml", "docker compose config > r.yml; cat < r.yml",
                        "docker compose config | sort > r.yml; cat ./r.yml", "docker compose config --format json > r.json; jq . r.json"):
            self.refused(command, word="an env file" if "--environment" in command else "--no-interpolate")
        for command, word in (("env > e.txt; cat e.txt", "then shows it"),
                              ("docker inspect a > i.json; cat i.json", "then shows it"),
                              ("{ docker inspect a; date; } > i.json; cat i.json", "then shows it"),
                              ("(env; date) > e.txt; cat e.txt", "then shows it"),
                              ("docker inspect a >& i.json; cat i.json", "then shows it"),
                              ("docker inspect a | tee i.json >/dev/null; cat i.json", "then shows it"),
                              ("docker inspect a > i.json; python3 -m json.tool i.json", "then shows it")):
            self.refused(command, word=word)

    def test_docker_reads_of_named_fields_pass(self):
        for command in ("docker events --filter type=container --filter event=start --filter event=die --format "
                        "'{{.Time}} {{.Action}} {{.Actor.Attributes.name}}'",
                        "docker events --filter type=volume --filter volume=v", "docker events --help",
                        "docker inspect c >/dev/null 2>&1 && echo there", "docker inspect c | grep -q healthy",
                        "docker image inspect i", "docker network inspect n | jq .", "docker volume inspect v",
                        "docker inspect --type image i", "docker inspect ghcr.io/o/i:tag", "docker inspect sha256:0a1b",
                        "docker inspect -f '{{.Image}} {{.Config.Image}} {{.Config.Hostname}}' c",
                        "docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' c",
                        "docker inspect -f '{{with .State.Health}} {{.Status}}{{end}}' c",
                        "docker inspect -f '{{json .State.Health.Log}}' c",
                        "docker inspect -f '{{json .HostConfig.LogConfig.Config}}' c",
                        "docker inspect -f '{{if .Config.Healthcheck}}{{.Config.Healthcheck.Interval}}{{end}}' c",
                        "docker inspect sandbox:s1 --format '{{json .Config.Cmd}} {{.Config.User}}'",
                        "docker inspect c --format '{{json .Config.Env}}' | tr ',' '\\n' | grep -c ^PORT=",
                        "docker inspect c --format '{{.Config.Env}}' | grep -oE 'THREADS=[0-9]+'",
                        "docker compose config --format json > ~/scratch/x/model.json 2>/dev/null",
                        "docker inspect -f '{{index .Config.Labels \"com.docker.compose.project\"}}' c",
                        "docker inspect -f '{{json .Config.StopTimeout}} {{json (index .Config \"StopTimeout\")}}' c",
                        "docker inspect -f '{{range .Mounts}}{{json .}}{{\"\\n\"}}{{end}}' c",
                        "docker inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{$v.IPAddress}}{{end}}' c",
                        "docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' \"$C\" | sed -n 's/^WORKERS=//p'",
                        "docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' c | cut -d= -f1",
                        "ssh box \"docker inspect --format '{{.State.Status}} {{.RestartCount}}' c\"",
                        "docker compose config --format json > r.json; jq '.services.web.image' r.json",
                        "docker compose config > r.yml 2> r.err; cat r.err", "docker compose config > r.yml; wc -l r.yml",
                        "docker compose config --no-interpolate > r.yml; cat r.yml",
                        "docker inspect a > i.json; docker ps > i.json; cat i.json",
                        "env | sort > e.txt; date > e.txt; cat e.txt", "env | cut -d= -f1 > n.txt; cat n.txt",
                        "docker compose config --no-interpolate", "docker compose -f a.yml config -q",
                        "docker compose config --services", "docker compose config | grep -A2 image", "docker compose config --format json | jq .services.a.image",
                        "docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' c | sort | grep '^PORT='",
                        "docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' c | awk -F= '$1==\"PORT\"{print $2}'",
                        "docker inspect -f '{{json .Config.Env}}' c | jq -r '.[]' | grep '^PORT='",
                        "docker inspect -f '{{range .Config.Env}}{{if eq (index (split . \"=\") 0) \"PORT\"}}{{.}}{{end}}{{end}}' c",
                        "docker compose config --environment | sed -n 's/^VOLUME=//p'",
                        "docker inspect c | jq . > ~/scratch/x/c.json", "docker inspect c | sha256sum",
                        "ssh box 'docker inspect c | jq .' > ~/scratch/x/c.json",
                        "ssh box 'git commit -m \"docs: \\`docker inspect c\\` prints the env\"'",
                        "ssh box python3 - <<'EOF'\ndocker inspect c\nEOF",
                        "ssh box \"docker inspect \\$(docker ps -q) -f '{{.State.Status}}'\"",
                        "bash scripts/wt.sh docker compose config --format json > ~/scratch/x/model.json",
                        "ssh box 'docker compose config --format json' | jq .services.a.image",
                        "docker compose up -d", "docker ps", "git commit -m 'docker inspect c prints the environment'"):
            self.allowed(command)

    def with_helper(self):
        """The lane's checkout as it is once it has `pnpm settings:read`."""
        for path, text in (("scripts/settings-read.mjs", ""),
                           ("docker/environments/staging.config.env", "PORT=3000\nSERVE_MODE=on\n")):
            full = os.path.join(self.lane, path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as f:
                f.write(text)
            self.addCleanup(os.unlink, full)

    # A hand-made filter that also matched a secret's name (2026-12-25), here with made-up names.
    LEAK = ("docker exec app-1 sh -c 'node -e \"const e=process.env; console.log(Object.keys(e).filter(k=>/OTEL|SERVICE/"
            ".test(k)).map(k=>k+(/(KEY|HEADERS)/.test(k)?\\\"=<set>\\\":\\\"=\\\"+e[k])).join(\\\"\\\\n\\\"))\"'")

    def test_an_environment_read_through_a_filter_is_refused_with_the_helper_filled_in(self):
        self.with_helper()
        for command, instead in (
                (self.LEAK, "--container app-1"),
                ("docker exec app-1 env | grep -E 'OTEL|SERVICE'", "--container app-1 --match 'OTEL|SERVICE'"),
                ("ssh deploy@box 'sudo docker exec app-1 printenv' | grep -i otel",
                 "--ssh deploy@box --sudo --container app-1 --match otel"),
                ("docker exec app-1 printenv SERVICE_SECRET", "--container app-1 SERVICE_SECRET"),
                ("docker exec -i app-1 sh -c 'echo $SERVICE_SECRET'", "--container app-1 SERVICE_SECRET"),
                ("docker exec -i app-1 python3 - <<'E'\nimport os\nprint(dict(os.environ))\nE", "--container app-1"),
                ("docker exec app-1 cat /proc/1/environ | tr '\\0' '\\n'", "--container app-1"),
                ("docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' app-1 | grep OTEL",
                 "--container app-1 --match OTEL"),
                ("tr '\\0' '\\n' < /proc/4242/environ | grep '^GITHUB_TOKEN='", "--pid 4242 GITHUB_TOKEN"),
                ("env | grep -E '^(T3|WT)_[A-Z]*='", "--self --match '^(T3|WT)_[A-Z]*$'"),
                ("sudo cat /proc/4242/environ | tr '\\0' '\\n' | grep OTEL", "--sudo --pid 4242 --match OTEL"),
                ("tr '\\0' '\\n' < /proc/4242/environ", "--pid 4242"),
                ("ssh -i ~/.ssh/k box \"grep -E 'OTEL|SERVICE' /srv/app/.env\"", "--file /srv/app/.env --match"),
                ("grep '^SERVICE_SECRET=' .env", "--file .env SERVICE_SECRET"),
                ("echo \"$(grep SERVICE .env)\"", "--file .env --match SERVICE"),
                ("docker exec app-1 python3 -c 'import os; print({k:v for k,v in os.environ.items() if \"OTEL\" in k})'",
                 "--container app-1"),
                ("cat .env*", "--file <path>"), ("grep -A3 '^PORT=' .env", "--file .env"),
                ("xargs -0 -n1 < /proc/12/environ", "--pid 12"), ("export | grep OTEL", "--self --match OTEL"),
                ("docker compose run --rm bff env", "--container <container>"),
                ("ssh box 'cd /srv/app && grep OTEL .env'", "--ssh box --file /srv/app/.env --match OTEL"),
                ("cd packages/web && grep OTEL .env.local", "/lane/packages/web/.env.local --match OTEL"),
                ("DOCKER_HOST=ssh://box docker exec app-1 env", "--ssh box --container app-1"),
                ("docker --context prod exec app-1 env", '--ssh "<box>" --container app-1'),
                ("ssh box 'sudo bash -s' <<'E'\ndocker exec app-1 env\nE", "--ssh box --sudo --container app-1"),
                ("(env | sort)", "--self"), ("{ env; echo x; } | sort", "--self"), ("if true; then env; fi", "--self"),
                ("show() { grep \"^$1=\" .env; }; show TOKEN", "--file .env`"), ("sudo env", "read --self`"),
                ("cat /proc/self/environ", "read --self`"),
                ("diff <(sort .env.example) <(sort .env)", "--file .env"),
                ("comm -13 <(sort .env.example) <(docker exec app-1 env | grep OTEL)", "--container app-1"),
                ("env | sort", "--self"), ("env", "--self"), ("printenv", "--self")):
            self.assertIn("pnpm settings:read ", self.refused(command, word=instead))

    def test_names_counts_known_settings_and_loading_pass(self):
        self.with_helper()
        for command in ("docker exec app-1 env | cut -d= -f1 | sort", "docker exec app-1 printenv PORT SERVE_MODE",
                        "docker exec app-1 sh -c 'env | sed \"s/=.*//\"'", "docker exec app-1 env | grep -c '^SERVICE_'",
                        "docker exec app-1 node -e 'console.log(Object.keys(process.env).sort())'",
                        "docker exec app-1 node -e 'fetch(process.env.APP_URL).then(r=>console.log(r.status))'",
                        "docker exec app-1 sh -c 'psql -U $POSTGRES_USER -c \"select 1\"'",
                        "docker exec app-1 sh -c 'test -n \"$SERVICE_SECRET\" && echo set'",
                        "docker exec db pkill -f idle", "docker exec app-1 cat /app/package.json",
                        "ssh box \"grep -E '^(PORT|SERVE_MODE)=' /srv/app/.env\"", "printenv HOME PATH",
                        "set -a; source .env; set +a; pnpm dev", ". ./.env && node x.mjs", "env PORT=1 node x.mjs",
                        "docker run --env-file .env img", "export $(grep -v '^#' .env | xargs)",
                        "TOKEN=$(grep '^TOKEN=' .env | cut -d= -f2-) node x.mjs",
                        "grep '^TOKEN=' .env | cut -d= -f2- | docker login -u x --password-stdin",
                        "sed -i 's/^PORT=.*/PORT=1/' .env", "cp .env .env.bak", "env | cut -d= -f1", "env > /dev/null",
                        "for p in 1 2; do tr '\\0' '\\n' < /proc/$p/environ | grep '^T3CODE_THREAD_ID='; done",
                        "docker image inspect i --format '{{json .Config.Env}}'", "RUN=(env -i A=1); \"${RUN[@]}\" ls",
                        "docker buildx imagetools inspect i@sha256:0a --format '{{json .Image.Config.Env}}'",
                        "sed -n 's/^\\(DOC[A-Z_]*\\|AZURE[A-Z_]*\\)=.*/\\1/p' .env",
                        "case $1 in env | */env) shift ;; esac", "docker exec app-1 sh -c 'echo $(basename /a/b)'",
                        "ssh box 'grep \"KEY=\" .env | while IFS== read k v; do echo $k; done' | sort",
                        "OPENAI_API_KEY=$(aws secretsmanager get-secret-value --secret-id x) pnpm test 2>&1 | tee run.log",
                        "while IFS='=' read -r k _; do grep -rn \"$k\" apps | head -1; done < .env",
                        "while IFS='=' read -r k v; do echo \"$k\" | tr A-Z a-z; done < .env", "sed -n 's/=.*//p' .env",
                        "while IFS='=' read -r k v; do echo \"$v\" | gh secret set \"$k\"; done < <(grep -v '^#' .env)",
                        "get() { grep \"^$1=\" .env; }; echo \"TOKEN=$(get TOKEN)\" > .env.local",
                        "source <(grep -v '^#' .env)", "mapfile -t A < <(env)", "(env | sort) > ~/x.log",
                        "while IFS='=' read -r k v; do export \"$k=$v\"; done < <(grep -v '^#' .env)",
                        "get() { grep \"^$1=\" .env | cut -d= -f2-; }; T=$(get TOKEN) node x.mjs",
                        "{ grep '^X=' .env; echo Y=1; } > .env.local", "for k in A B; do grep \"^$k=\" .env; done > ~/x",
                        "printf '%s' \"$(grep '^TOKEN=' .env)\" | docker login -u x --password-stdin",
                        "grep -oE '^[^=]+' .env", "sed -E 's/^([^=]+)=.*/\\1/' .env", "grep -m 1 '^PORT=' .env",
                        "docker exec app-1 node -e 'spawnSync(\"x\",{env:{...process.env,A:1}})'",
                        "command -v env", "env --version", "docker compose run --rm bff pnpm test",
                        "awk -F= '{print $1}' .env", "grep -o '^[A-Z_]*=' .env", "grep -rn process.env src",
                        "git commit -m 'env and printenv print the environment'"):
            self.allowed(command)

    def test_a_script_the_agent_wrote_is_read_where_it_is_run(self):
        self.with_helper()
        folder = tempfile.mkdtemp(dir=self.real)
        path = os.path.join(folder, "look.sh")
        body = "set -eu\ndocker ps\n" + self.LEAK + "\n"
        with open(path, "w", encoding="utf-8") as f:
            f.write(body)
        for command in (f"ssh deploy@box 'bash -s' < {path}", f"bash {path}", f"cat {path} | ssh deploy@box bash",
                        f"chmod +x {path} && {path}", f"source {path}", f"cat > n.sh <<'EOF'\n{body}EOF\nbash ./n.sh",
                        f"cat > new.sh <<'EOF'\n{body}EOF\nssh deploy@box 'bash -s' < new.sh"):
            why = self.refused(command, word="line 3 of ")
            self.assertIn("--container app-1", why)
            self.assertNotIn("OTEL", why)  # never the script's own text
        self.assertIn("--ssh deploy@box", self.refusal(f"ssh deploy@box 'bash -s' < {path}"))
        self.allowed(f"bash {path} > {folder}/out.log")
        os.chmod(path, 0)  # one that cannot be read leaves the other rules at work
        self.refused(f"bash {path}; pkill node", word="pkill")
        os.chmod(path, 0o600)
        self.allowed(f"cat > look.sh <<'EOF'\n{body}EOF")
        own = os.path.join(self.lane, "scripts", "look.sh")  # the repository's own scripts are reviewed there
        shutil.copy(path, own)
        self.addCleanup(os.unlink, own)
        self.allowed("bash scripts/look.sh")

    def test_a_checkout_from_before_the_helper_keeps_reads_by_full_name(self):
        self.allowed("docker exec app-1 printenv SERVICE_SECRET")
        self.allowed("grep '^SERVICE_SECRET=' .env")
        self.refused("docker exec app-1 env | grep SERVICE", word="merging main")

    def test_a_script_that_passes_its_words_on(self):
        own = tempfile.mkdtemp()  # outside every checkout: a repository's own scripts are reviewed there
        self.addCleanup(shutil.rmtree, own)
        for name, body in (("dc.sh", 'docker compose "$@"\n'), ("dc2.sh", 'docker compose "${@}"\n'), ("run.sh", 'source .env\nexec "$@"\n')):
            with open(os.path.join(own, name), "w") as f:
                f.write(body)
        self.refused(f"bash {own}/dc.sh config")
        self.refused(f"bash {own}/dc2.sh config")
        self.allowed(f"bash {own}/dc.sh ps")
        self.allowed(f"bash {own}/run.sh env FOO=1 node a.js")
        self.allowed(f"bash {own}/run.sh env A=1 pnpm test > out.log 2>&1; tail -5 out.log")

    def test_a_whole_environment_is_not_printed_by_a_program_ps_or_systemd(self):
        for command in ("node -e 'console.log(process.env)'", "node -p process.env", "node -p 'JSON.stringify(process.env)'",
                        "node -e 'for (const [k,v] of Object.entries(process.env)) console.log(k,v)'",
                        "python3 -c 'import os; print(os.environ)'",
                        "python3 - <<'E'\nimport os\nfor k, v in os.environ.items():\n    print(k, v)\nE",
                        "node -e 'const e=process.env; console.log(e)'", "python3 -c 'from os import environ; print(environ)'",
                        "node -e 'Object.entries(process.env).forEach(([k,v])=>console.log(k,v))'",
                        "python3 -c 'import os,pprint; pprint.pprint(dict(os.environ))'", "ps -p 12 e", "ps -wwE -p 12", "systemctl show app",
                        "ps eww -p 12", "ps auxeww | grep node", "systemctl show app -p Environment",
                        "systemctl --user show-environment", "systemctl show app | cat",
                        "node -e 'console.log(`all ${JSON.stringify(process.env)}`)'", "node -p 'const e = process.env; e'",
                        "node -e 'for (const k in process.env) console.log(k, process.env[k])'",
                        "python3 -c 'import os; [print(k,v) for k,v in os.environ.items()]'",
                        "python3 -c 'import os\nfor k in sorted(os.environ): print(k, os.environ[k])'",
                        "node -e 'const e=process.env; console.log(Object.keys(e).map(k=>k+e[k]).join())'"):
            self.refused(command)
        for command in ("node -e 'console.log(process.env.PORT)'", "node -p 'Object.keys(process.env).join()'",
                        "node -e 'require(\"child_process\").spawnSync(\"ls\", {env: {...process.env, A: 1}})'",
                        "python3 -c 'import os, subprocess; print(subprocess.run([\"ls\"], env=dict(os.environ, A=\"1\")).returncode)'",
                        "python3 - <<'E'\nimport os, subprocess\nenv = {k: v for k, v in os.environ.items() if k != 'A'}\n"
                        "print(subprocess.run(['ls'], env=env))\nE",
                        "python3 -c 'import os; os.environ.update(A=\"1\"); print(1)'",
                        "python3 -c 'import os, subprocess; print(1); e=dict(os.environ); subprocess.run([\"ls\"], env=e)'",
                        "node -e 'console.log(1); const c={...process.env,A:1}; run(c)'",
                        "ps -u miquel -o pid,etime", "ps axo etime", "systemctl show app | grep ActiveState",
                        "ps -eo pid,etime,args", "ps -ef", "ps aux", "ps axo pid,command", "systemctl show app -p ActiveState",
                        # The environment copied, named in a text, or a name used again: none of these prints it.
                        "node -e 'console.log(\"process.env is used here\")'",
                        "node -e 'const env = process.env; console.log(`loaded env ${env.PORT}`)'",
                        "node -e 'console.log(`see http://localhost:3000`); const e = {...process.env, A: 1}; run(e)'",
                        "node -e 'console.log(s.replace(/\\(/g, 1)); const e = {...process.env, A: 1}; run(e)'",
                        "node -e 'console.log(\"PORT\" in process.env)'", "node -p 'const e = process.env; e.PORT'",
                        "node -e 'console.log(Object.entries(process.env).filter(([k]) => k).map(([k]) => k))'",
                        "node -e 'console.log(execFileSync(\"ls\", {env: {...process.env, A: 1}}).toString())'",
                        "node -e 'for (const [k,v] of Object.entries(process.env)) o[k]=v; for (const [k,v] of r) console.log(k,v)'",
                        "python3 -c 'import os\nprint(\"start (\")\nenv = {**os.environ}\nprint(\"env ready\")'",
                        "python3 -c 'import os\ne = os.environ\ntry: x()\nexcept Exception as e: print(e)'",
                        "python3 -c 'import os; print([k for k, v in os.environ.items() if v])'"):
            self.allowed(command)

    def test_a_long_program_takes_no_longer_than_its_length(self):
        start = time.monotonic()
        for code, python in (("os.environ\n# wait for" + " " * 150_000 + "x", True), ("os.environ;" + "for x in y " * 15_000, True),
                             ("process.env;" + "console.log(" * 16_000, False), ("const e=process.env\n" + "f(e," * 40_000, False),
                             ("for(const [k,v] of Object.entries(process.env)) " * 3_500, False), ("process.env" + "'" * 180_000, False),
                             ("process.env;'" + '\\"' * 90_000, False), ("process.env;" + "`${" * 60_000, False),
                             ("process.env;" + "=/[" * 60_000, False)):
            self.assertFalse(sr.env_reads.program_prints.shows_whole(code, python))
        self.assertLess(time.monotonic() - start, 10)

    def test_a_crash_of_the_environment_rule_stops_no_command_and_no_other_rule(self):
        with mock.patch.object(sr.env_reads, "refusal", side_effect=RuntimeError):
            self.allowed("docker exec app-1 env")
            self.refused("docker exec app-1 env; pkill node")

    def test_a_text_for_another_shell_is_read_as_that_shell_gets_it(self):
        # In single quotes "\\`" stays escaped there; in double quotes it is a substitution there.
        self.allowed("bash -lc 'gh pr comment 1 --body \"never \\`cat .env\\` here\"'")
        self.refused("ssh box 'echo \"a \\` b\"; cat .env'")
        self.refused('ssh box "echo \\$(cat .env)"')
        # The outer redirection holds for what the inner command prints, and for nothing else.
        key = "az cognitiveservices account keys list -n x -g y"
        self.refused(f"ssh box '{key}' > ~/k.json", word="operator-env")
        self.refused(f"timeout 60 bash -c 'cd x; {key}' > ~/k.json")
        for command in (f"ssh box 'KEY=$({key} -o tsv); curl -H \"api-key: $KEY\" https://x' > ~/out.json",
                        f"timeout 600 bash -c 'export K=$({key} | head -1); node probe.mjs' > probe.log 2>&1",
                        f"ssh box '{key} | jq length' > log", f"ssh box '{key} >/dev/null && echo ok' > log"):
            self.allowed(command)
        self.allowed("ssh box 'cat .env' | grep -c URL")

    def test_session_rules_need_a_guarded_session(self):
        self.allowed("docker inspect c", cwd=self.other)
        self.allowed("docker system prune -af", cwd=self.other)
        self.allowed("cat .env", cwd=self.other)
        self.allowed("cat .env", cwd=os.path.join(self.tmp, "nowhere"))


class HookTest(Checkouts):
    """The hooks as Claude Code runs them: hooks.json's command lines, with the plugin's
    own release-approval-gate.json naming the guarded repository."""

    def hook(self, matcher, payload):
        with open(os.path.join(ROOT, "hooks", "hooks.json")) as f:
            entries = json.load(f)["hooks"]["PreToolUse"]
        outputs = []
        for entry in entries:
            if matcher not in entry["matcher"].split("|"):
                continue
            for h in entry["hooks"]:
                p = subprocess.run(h["command"], shell=True, input=json.dumps(payload).encode(), capture_output=True,
                                   env=dict(os.environ, CLAUDE_PLUGIN_ROOT=ROOT), cwd=payload.get("cwd"))
                self.assertEqual(p.returncode, 0, p.stderr)
                if p.stdout.strip():
                    outputs.append(json.loads(p.stdout)["hookSpecificOutput"]["permissionDecisionReason"])
        return outputs

    def bash(self, command, cwd):
        return self.hook("Bash", {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd,
                                  "hook_event_name": "PreToolUse", "session_id": "test"})

    def test_a_refusal_reaches_claude_code_and_a_plain_command_passes(self):
        reasons = self.bash(f"git worktree remove --force {self.own}", self.lane)
        self.assertEqual(len(reasons), 1, reasons)
        self.assertTrue(reasons[0].startswith("Refused before running: `git worktree remove --force"), reasons[0])
        self.assertTrue(reasons[0].endswith("Nothing ran."))
        self.assertEqual(self.bash("git status --short", self.lane), [])
        self.assertEqual(self.bash("git switch -c t3/x origin/main", self.lane), [])
        self.assertEqual(self.bash("git checkout --theirs x.ts", self.lane), [])

    def test_the_volume_wiping_docker_rule_still_holds(self):
        # Moved from block-destructive-docker.sh into bash-shape-guard.py: same pattern, same text.
        for command in ("docker compose -p wt-x down -v", "docker compose down --volumes",
                        "docker volume rm wt-x_pg", "docker volume prune -f", "echo 'docker volume rm x'"):
            reasons = self.bash(command, self.other)
            self.assertEqual(len(reasons), 1, command)
            self.assertIn("Volume-wiping docker command blocked", reasons[0])
            self.assertIn(command, reasons[0])
        self.assertEqual(self.bash("docker compose down", self.other), [])
        self.assertEqual(self.bash("docker volume ls", self.other), [])

    def test_the_file_tools_cannot_write_the_approval_file(self):
        path = os.path.expanduser("~/.config/claude-tdd-workflow/release-approval.json")
        for tool, key in (("Write", "file_path"), ("Edit", "file_path"), ("MultiEdit", "file_path"),
                          ("NotebookEdit", "notebook_path")):
            reasons = self.hook(tool, {"tool_name": tool, "tool_input": {key: path, "content": "{}"}})
            self.assertEqual(len(reasons), 1, tool)
            self.assertIn("owner's alone", reasons[0])
        mention = {"file_path": "/tmp/notes.md",
                   "content": '{"file_path": "/x/.config/claude-tdd-workflow/release-approval.json"}'}
        self.assertEqual(self.hook("Write", {"tool_name": "Write", "tool_input": mention}), [])
        self.assertEqual(self.hook("Edit", {"tool_name": "Edit", "tool_input": {
            "file_path": "/x/claude-tdd-workflow/release-approval.json.bak", "old_string": "a", "new_string": "b"}}), [])

    def test_hooks_json_names_only_scripts_that_exist(self):
        with open(os.path.join(ROOT, "hooks", "hooks.json")) as f:
            text = f.read()
        self.assertNotIn("block-destructive-docker", text)
        for name in ("run-cached.py", "bash-shape-guard.py", "release-approval-gate.py", "approval-file-guard.sh"):
            self.assertIn(name, text)
            self.assertTrue(os.path.isfile(os.path.join(SCRIPTS, name)), name)


class RunCachedTest(unittest.TestCase):
    def test_a_script_run_cached_answers_as_run_plain_and_keeps_its_bytecode(self):
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": "sleep 300; ls"}}).encode()
        plain = subprocess.run([sys.executable, os.path.join(SCRIPTS, "bash-shape-guard.py")], input=payload,
                               capture_output=True)
        cached = subprocess.run([sys.executable, os.path.join(SCRIPTS, "run-cached.py"), "bash-shape-guard.py"],
                                input=payload, capture_output=True)
        self.assertEqual((plain.returncode, plain.stdout), (cached.returncode, cached.stdout))
        self.assertIn(b"deny", cached.stdout)
        status = subprocess.run([sys.executable, os.path.join(SCRIPTS, "run-cached.py"), "release-approval-gate.py",
                                 "--status", "--transcript", "/nonexistent"], capture_output=True, text=True)
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertTrue(any(n.startswith("release-approval-gate.") for n in os.listdir(
            os.path.join(SCRIPTS, "__pycache__"))), "the gate's bytecode is cached")


if __name__ == "__main__":
    unittest.main()
