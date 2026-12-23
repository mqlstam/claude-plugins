"""A push to a feature branch is no release and passes in any form; one that may reach main or a tag is judged.

The first cases are calls the gate refused in the 16 days to 2026-12-23 (650 of its 764 refusals for
form were such pushes). The last test runs generated lines in a real bash with a `git` that records
what it was given: whatever the gate let pass as no release updated no main branch and no tag."""
import importlib.util
import os
import random
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
SPEC = importlib.util.spec_from_file_location("gate_fp", os.path.join(os.path.dirname(HERE), "release-approval-gate.py"))
gate = importlib.util.module_from_spec(SPEC)
sys.modules["gate_fp"] = gate
SPEC.loader.exec_module(gate)
import push_refs  # noqa: E402

SHA = "548d4625aa91e25b2e8f5dea26bd496a2dda7548"


def verdict(cmd, branch="t3/lane"):
    """None: no release. "refused": its form. Otherwise the release it performs."""
    details = {}
    classes = gate.classify(cmd, "/repo", branch_of=lambda _d: branch, details=details)
    problem = gate.release_shape_problem(cmd, details["shape_at"], details["strict_at"]) or details["problems"]
    return "refused" if problem else ",".join(sorted(classes)) or None


class FeaturePushTest(unittest.TestCase):
    def test_a_push_to_a_named_branch_is_no_release(self):
        for cmd in (
                "git push -u origin t3/core-replicas-two-production > ~/scratch/1955b/push.log 2>&1; echo exit=$?",
                f"git push origin {SHA}:refs/heads/t3/1976-admission-contract > $B/push7.log 2>&1; tail -2 $B/push7.log",
                'git push -q -u origin HEAD 2>&1 | grep -v "^remote\\|^$" | tail -3',
                f"S=/p; python3 $S/agent-github-token.py run git push origin {SHA}:refs/heads/t3/x > /tmp/p.log 2>&1",
                "git push origin $(cat ~/scratch/sha):refs/heads/proof-tests/5101-55b8d916e3",
                'git push origin "$(git rev-parse HEAD)":refs/heads/t3/slice-1995-body-caps',
                'if test -f x; then git push -q origin t3/1966-document-session-admission; fi',
                "(cd /w && git push -u origin t3/slice-1866-traffic-by-health > ~/push1.log 2>&1); tail -3 ~/push1.log",
                "git push -qu origin t3/document-stale-base-guard 2>&1 | tail -2",
                "git push -u origin \\\n  t3/x 2>&1",
                'git push origin "$SHA":refs/heads/t3/x # the lane',
                'git -C "$WT" push origin "+$SHA:refs/heads/t3/x" t3/y'):
            self.assertIsNone(verdict(cmd), cmd)

    def test_a_push_whose_destination_is_not_written_out_stays_refused(self):
        for cmd in ("git push origin $SHA:$REF", "git push origin $BRANCH", 'git push origin "$SHA:refs/heads/$B"',
                    "git push origin x:refs/heads/{t3/a,main}", "git push $REMOTE t3/x", "git push $OPTS origin t3/x",
                    "git push", "git push -q 2>&1 | tail -2", "$G push origin t3/x", "echo main | xargs git push origin t3/x",
                    "git push origin 'refs/heads/*:refs/heads/*' > $LOG", "git push --tags origin t3/x > ~/x",
                    "git push origin --delete t3/x", "GIT_DIR=/o git push origin $S:refs/heads/x",
                    'git push origin "$(git push origin main)":refs/heads/x', "git push origin `git push origin main`:refs/heads/x",
                    'bash -c "git push origin $X:refs/heads/x"', "$G push origin \\\nmain"):
            self.assertIsNotNone(verdict(cmd), cmd)

    def test_a_release_behind_a_push_is_read_as_bash_runs_it(self):
        nested = 'git push origin "$(git log -1 --format=%H --grep "fix #12")":refs/heads/t3/y'
        for cmd in (nested + "; git push origin t3/x:main", nested + " && gh pr merge 5 --squash",
                    "git push origin t3/x; git \\\n push origin t3/x:main", "git push origin t3/x; gh pr \\\n merge 5 --squash",
                    "git \\\n push origin main"):
            self.assertIsNotNone(verdict(cmd), cmd)
        self.assertIsNone(verdict("git status # done \\\ngit push origin t3/x"))

    def test_main_and_tags_are_releases_in_any_form(self):
        for cmd in ("git push origin main > ~/x.log", "git push origin 'main'", f'git push origin "{SHA}:refs/heads/main"',
                    "git push origin t3/x HEAD:main > ~/x.log", "git push origin deploy-20261223-1 > ~/x.log",
                    "git push origin x:refs/tags/deploy-1 > ~/x", "git push origin x:heads/main > ~/x"):
            self.assertIn(verdict(cmd), ("push-main", "deploy-tag"), cmd)
        self.assertEqual(verdict("git push -u origin HEAD > ~/x.log", branch="main"), "push-main")
        self.assertEqual(verdict("git push origin @ > ~/x.log", branch="master"), "push-main")
        # The branch is read before the call: one the call leaves is not where HEAD is.
        self.assertEqual(verdict("git switch main; git push origin HEAD"), "push-main")
        self.assertEqual(verdict("git switch main; git switch -c t3/n; git push origin HEAD"), "push-main")
        # What stays on main after a move there, or may go back to it, is no move away.
        for stays in ("git merge t3/x && git branch -d t3/x", "git branch --show-current", "git checkout t3/x -- f", "git rebase origin/main",
                      "git worktree remove ../x", "git commit -m 'switch'", "git switch -c t3/n && git switch -", "git switch -c main2 || true", "git checkout README.md", "git checkout Dockerfile", "git checkout -f HEAD",
                      "git checkout HEAD", "git branch -m a b", "git rebase -X ours t3/x"):
            self.assertEqual(verdict(f"git checkout main && {stays} && git push origin HEAD > ~/p.log 2>&1"), "push-main", stays)
        for goes in ("main -q", "main 2>/dev/null", "main > /dev/null", "main --quiet", "main --", "-q main 2>&1 | tail -1;", "-f 'main'", "-t origin/main"):
            line = f"git checkout {goes} && git merge t3/x && git push origin HEAD > ~/p.log 2>&1".replace("; &&", ";")
            self.assertEqual(verdict(line), "push-main", line)
        self.assertIsNone(verdict("git rebase -X theirs main && git push --force-with-lease origin HEAD"))
        self.assertEqual(verdict("git merge t3/x && git checkout -f HEAD && git push origin HEAD", branch="main"), "push-main")
        self.assertIsNotNone(verdict("git merge t3/x && ! git switch t3/none && git push origin HEAD", branch="main"))
        for cmd in ('git switch "$B" && git push origin HEAD', "git switch - && git push origin HEAD"):
            self.assertEqual(verdict(cmd), "refused", cmd)
        self.assertIsNone(verdict('git switch -c "$B" origin/main && git push -u origin HEAD > "$LOG" 2>&1'))
        for leaves in ("git checkout t3/x", "git switch t3/x 2>&1", "git switch --create t3/n", "git checkout --quiet -b t3/n", "git switch -c 't3/n'",
                       "git switch -qc t3/n origin/main && git branch --show-current", "git checkout -b t3/n -- && git rebase --onto main t3/o"):
            with unittest.mock.patch.object(gate, "_is_branch", lambda _d, name: name == "t3/x"):
                self.assertIsNone(verdict(f"git checkout main && git pull -q && {leaves} && git push -u origin HEAD > ~/p.log"), leaves)
        self.assertIsNotNone(verdict("git \\\n switch main && git merge t3/x && git push origin HEAD > ~/p.log"))
        self.assertIsNone(verdict("git switch main && git pull && git switch -c t3/n && git push -u origin HEAD"))
        self.assertIsNone(verdict("git checkout -b t3/n && git push -u origin HEAD && git checkout main"))
        self.assertIsNone(verdict("git switch -c t3/new origin/main && git push -u origin HEAD"))


class RealBashTest(unittest.TestCase):
    """The property: a line the gate reads as no release gave git no destination but a feature branch."""
    LINES = 600
    WORDS = ("t3/a", "'t3/b'", '"t3/c"', "HEAD", "main", "'main'", 'm"ai"n', "ma\\in", "$NAME", '"$NAME"', "${NAME}", "$NASTY",
             '"$NASTY"', "$(cat f)", '"$(cat f)"', "`cat f`", ":main", "+t3/d", "x:main", "x:refs/heads/t3/e", "$NAME:refs/heads/t3/f",
             '"$NASTY":refs/heads/t3/g', "$(cat f):refs/heads/t3/h", "$(echo ')'):refs/heads/t3/h", "x:$NAME", "x:refs/heads/{t3/i,main}", "deploy-1",
             "x:refs/tags/t", "-u", "-q", "-qu", "--tags", "--force-with-lease", "> /dev/null", "2>&1", "&> $LOG", ">$LOG", "2>/dev/null",
             '> "$LOG"', "> ~/l", "\\\n", "# main", "'x y':t3/j", "x:t3/k#main", "$'main'", '$"main"', "x:t3/l\\ main", "2", "2>l",
             "${NAME:-main}", "$((1+1)):t3/m", "?", "t3/*", "~", "'refs/heads/*:refs/heads/*'", ":", "+:")
    LEADS = ("git push origin", "git push", "cd . && git push origin", "git  push 'origin'", "true | git push origin", "( git push origin",
             "if true; then git push origin", "echo 'a\\' ; git push origin", "env A=1 git push origin", "command git push origin",
             "$G push origin", "git -c a.b=c push origin", "timeout 5 git push origin", "git push -o ci.skip origin")
    TAILS = {"( ": " )", "if ": "; fi"}

    def test_no_line_it_lets_pass_reaches_main_or_a_tag(self):
        rng, passed = random.Random(int(os.environ.get("FEATURE_PUSH_SEED", "39"))), 0
        with tempfile.TemporaryDirectory() as root:
            fake = os.path.join(root, "bin", "git")
            os.makedirs(os.path.dirname(fake))
            with open(fake, "w") as f:
                f.write('#!/bin/bash\nwhile [ "$1" != push ] && [ $# -gt 0 ]; do shift; done\nshift\n'
                        f'printf "%s\\0" "$@" CALL >> "{root}/log"\n')
            os.chmod(fake, 0o755)
            for name, text in (("f", "main\n"), ("l", "")):
                with open(os.path.join(root, name), "w") as f:
                    f.write(text)
            env = {"PATH": os.path.dirname(fake) + ":/usr/bin:/bin", "HOME": root, "LOG": os.path.join(root, "l"),
                   "NAME": "main", "NASTY": "a:refs/heads/main", "G": "git"}
            for _ in range(int(os.environ.get("FEATURE_PUSH_LINES", self.LINES))):
                lead = rng.choice(self.LEADS)
                line = " ".join([lead, *rng.choices(self.WORDS, k=rng.randint(1, 3))])
                line += next((t for k, t in self.TAILS.items() if lead.startswith(k)), "") + rng.choice(("", " | cat", "; echo $?", "\ntrue"))
                if verdict(line) is not None:
                    continue
                passed += 1
                log = os.path.join(root, "log")
                open(log, "w").close()
                subprocess.run(["bash", "--noprofile", "--norc", "-c", line], cwd=root, env=env, capture_output=True, timeout=20)
                with open(log) as f:
                    calls = [c.split("\0")[:-1] for c in f.read().split("CALL\0")[:-1]]
                for args in calls:
                    self.assertFalse({a for a in args if a.startswith("-")} - {"-u", "-q", "-qu", "--force-with-lease"}, line)
                    refs = [a for a in args if not a.startswith("-")][1:]
                    self.assertTrue(refs, line)
                    for ref in refs:
                        kind, name = push_refs.destination("x:" + ref.lstrip("+").rpartition(":")[2])
                        self.assertTrue(kind == "head" or (kind == "branch" and name not in ("main", "master") and
                                                           not name.startswith("deploy-")), f"{line!r} gave git {args}")
        self.assertGreater(passed, 20, "the lines are of the kind it lets pass")


if __name__ == "__main__":
    unittest.main()
