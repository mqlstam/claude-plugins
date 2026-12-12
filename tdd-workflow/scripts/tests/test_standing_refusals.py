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
import unittest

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
        cls.tmp = tempfile.mkdtemp()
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
        shutil.rmtree(cls.tmp)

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


class SharedTreeTest(Checkouts):
    def test_the_checkouts_are_read_from_git_files(self):
        r = sr.Resolver(GUARDED)
        lane, own, clone, primary = (r.checkout(p) for p in (self.lane, self.own, self.clone, self.primary))
        self.assertEqual((lane.root, lane.primary, lane.guarded), (self.lane, self.primary, True))
        self.assertTrue(lane.shared_tree and primary.shared_tree)
        self.assertFalse(own.shared_tree)
        self.assertTrue(own.shared_refs, "a scratch worktree of the primary shares its branches")
        self.assertFalse(clone.shared_tree or clone.shared_refs)
        self.assertTrue(clone.guarded, "an scp-style remote names the repository too")
        self.assertFalse(r.checkout(self.other).guarded)
        os.makedirs(os.path.join(self.lane, "packages", "core"), exist_ok=True)
        self.assertEqual(r.checkout(os.path.join(self.lane, "packages", "core")).root, self.lane)

    def test_shared_tree_commands_are_refused_in_the_session_checkout(self):
        # Shapes from the 2026-12-12 replay of past sessions.
        self.refused("git switch t3/other-lane", word="git switch")
        self.refused("git checkout -B devspeed/x origin/main 2>&1 | tail -2", word="git checkout")
        self.refused("git checkout --theirs docs/slices/1483-x.md && git add docs/slices/1483-x.md")
        self.refused("git checkout origin/main -- scripts/check.mjs")
        self.refused("git reset -q --hard origin/main; git log --oneline -1", word="reset --hard")
        self.refused('git stash push -u -m "fix" -- packages/core', word="git stash")
        self.refused("git stash")
        self.refused("git clean -fd", word="git clean")
        self.refused("git switch -c hotfix/x abc123", cwd=self.primary)

    def test_a_shared_checkout_named_by_cd_or_dash_c_is_refused_from_anywhere(self):
        self.refused(f"cd {self.primary} && git checkout main", cwd=self.own)
        self.refused(f"git -C {self.lane} checkout --detach abc", cwd=self.own)
        self.refused(f"cd {self.own}; cd ../../../.t3/worktrees/Endoxia/lane && git reset --hard", cwd=self.own)
        self.refused(f"env -i git -C {self.primary} stash pop", cwd=self.other)

    def test_reads_and_harmless_forms_pass(self):
        for command in ("git status --short", "git stash list", "git stash show -p", "git stash create",
                        "git log --oneline -3", "git show origin/main:README.md", "git checkout --help",
                        "git clean -n", "git clean -nfd", "git reset --soft HEAD~1", "git branch --show-current",
                        "git branch -vv", "git diff HEAD", 'git commit -m "never git checkout or git stash"',
                        "echo git checkout main", "grep -rn 'git switch' docs"):
            self.allowed(command)

    def test_an_agents_own_checkout_is_its_own(self):
        self.allowed(f"git -C {self.own} checkout --detach abc && git -C {self.own} reset --hard HEAD")
        self.allowed(f"cd {self.clone} && git checkout -b corpus/x origin/main && git stash")
        self.allowed("git checkout -b feature", cwd=self.other)

    def test_a_directory_computed_at_runtime_passes(self):
        self.allowed('cd "$WT" && git checkout main')
        self.allowed('git -C "$WT" reset --hard')

    def test_text_handed_to_a_shell_is_read_and_a_remote_host_is_not(self):
        self.refused("bash -c 'git stash && git pull'")
        self.refused("timeout 60 sh -c \"git checkout main\"")
        self.allowed("ssh prod 'git -C /opt/endoxia checkout --detach FETCH_HEAD'")


class LaneNamesItsBranchTest(Checkouts):
    """LANE_MAY_NAME_ITS_BRANCH: a session creates a new branch in its own worktree."""

    def test_a_new_branch_in_the_sessions_own_worktree_passes(self):
        # Shapes from the 2026-12-12 replay of past sessions.
        for command in ("git switch -c l7/em4-parse-replicas origin/main",
                        "git switch -c t3/typecheck-unowned-inputs c727cc0f41f53629dc66ec44bfd46353b973a78c",
                        "git switch -c t3/1281-s5-plans-lines", "git switch -q -c t3/m365-a2-calls",
                        "git switch --create=corpus/x origin/main", "git switch -c x --no-track origin/main",
                        "git checkout -b devspeed/x origin/main 2>&1 | tail -2", "git checkout -b t3/1434-c2-guards",
                        "git checkout -q -b x origin/main", "git fetch -q origin main && git switch -c x origin/main",
                        f"git -C {self.lane} switch -c corpus/pull-sample-key-probes"):
            self.allowed(command)
        self.allowed("git switch -c x", cwd=os.path.join(self.lane, "packages"))
        # Found in review: the name attached to its option.
        self.allowed("git switch -cnew")
        self.allowed("git checkout -bnew HEAD")

    def test_what_the_text_does_not_show_stays_refused(self):
        # Found in review: each passed while git received more than the guard read.
        for command in ("git switch -c fix#42 --discard-changes",
                        'git switch -c new "$(printf %s --discard-changes)"', "git switch -c new $START",
                        "git switch -cnew {HEAD,--discard-changes}", "git switch -c x origin/ma*",
                        "printf '%s' --force | xargs git switch -c new",
                        f"env GIT_DIR={self.primary}/.git GIT_WORK_TREE={self.primary} git switch -c new",
                        f"GIT_WORK_TREE={self.primary} git switch -c new",
                        f"cd {self.primary} && (cd {self.lane} && git status) && git switch -c new"):
            self.refused(command)
        self.refused(f"cd {self.lane} && git switch -c new", cwd=self.primary)
        self.allowed(f"cd {self.lane}; git fetch -q origin && git switch -c new origin/main")

    def test_moving_discarding_or_detaching_stays_refused_there(self):
        for command in ("git switch t3/other-lane", "git switch -C t3/x origin/main",
                        "git checkout -B t3/x origin/main", "git switch -c x --discard-changes origin/main",
                        "git switch -f -c x origin/main", "git checkout -f -b x origin/main",
                        "git switch -m -c x origin/main", "git switch --orphan x", "git switch --detach origin/main",
                        "git checkout -b x origin/main -- README.md", "git checkout -b x a b",
                        "git switch -c", "git checkout -- README.md", "git checkout --theirs README.md"):
            self.refused(command)

    def test_the_primary_checkout_and_another_sessions_worktree_stay_refused(self):
        why = self.refused("git switch -c hotfix/x abc123", cwd=self.primary)
        self.assertNotIn("git switch -c <new-branch>", why, "the primary checkout gets no lane hint")
        self.refused("git checkout -b x", cwd=self.primary)
        self.refused(f"git -C {self.lane} switch -c x origin/main", cwd=self.own)
        self.refused(f"cd {self.lane} && git switch -c x", cwd=self.primary)

    def test_a_refusal_in_a_lane_names_the_form_that_passes(self):
        self.assertIn("git switch -c <new-branch>", self.refused("git switch main"))

    def test_the_switch_restores_the_refusal(self):
        saved = sr.LANE_MAY_NAME_ITS_BRANCH
        sr.LANE_MAY_NAME_ITS_BRANCH = False
        try:
            why = self.refused("git switch -c x origin/main")
            self.assertNotIn("git switch -c <new-branch>", why)
        finally:
            sr.LANE_MAY_NAME_ITS_BRANCH = saved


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
        self.refused('echo "$(git stash)"')
        self.refused("x=$(git checkout -q main && git rev-parse HEAD); echo $x")
        self.refused("echo `git switch main`")
        self.allowed('git log -1 --format=%H "$(git rev-parse HEAD)"')
        # Found in review: a substitution runs where its command runs, after a `cd`.
        self.allowed(f'cd {self.own} && echo "$(git checkout -q main)"', cwd=self.primary)
        self.refused(f'cd {self.own} && cd {self.lane} && out=$(git checkout -b x 2>&1)', cwd=self.own)
        # A text handed on to a shell carries the parent's substitutions, already read there
        # (the replay found this crash in a first version of the fix).
        self.allowed('bash -c "git status $(pwd) $(date)"')
        self.allowed('ssh host "cd /x && echo $(date) $(hostname)"')
        self.refused('bash -c "echo $(git stash)"')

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


class BranchAndWorktreeTest(Checkouts):
    def test_branch_deletion_is_refused_where_the_branches_are_shared(self):
        self.refused("git branch -D t3/old-branch", word="branch")
        self.refused(f"git -C {self.primary} branch -d corpus/x", cwd=self.other)
        self.refused(f"git -C {self.own} branch -D t3/m365-local", cwd=self.own)
        self.refused("git branch -f backup/x HEAD")
        self.refused("git branch --delete x")
        self.allowed(f"git -C {self.clone} branch -D corpus/x")
        self.allowed("git branch -m new-name")

    def test_worktree_remove_of_a_session_checkout_is_refused(self):
        self.refused(f"git worktree remove --force {self.lane}", cwd=self.primary, word="worktree remove")
        self.refused(f"git -C {self.lane} worktree remove {self.primary}", cwd=self.primary)
        self.allowed(f"git worktree remove --force {self.own}")
        self.allowed('git worktree remove "$S/final-tree"')
        self.allowed("git worktree list")


class RepositoryWideTest(Checkouts):
    def test_every_hook_bypass_is_refused_scratch_included(self):
        for command in ('git commit -q --no-verify -m "wip"', 'git commit -qam "style" --no-verify',
                        'git commit -an -m x', "git commit -m x -n", "git merge --no-edit --no-verify origin/main",
                        "git push --no-verify origin HEAD", "git -c core.hooksPath=/dev/null commit -q -m eval",
                        "git config core.hooksPath /dev/null", "git commit-tree abc -p HEAD -m trial"):
            self.refused(command, word="hooks")
            self.refused(command.replace("git ", f"git -C {self.own} ", 1), cwd=self.own)
        for command in ('git commit -m "--no-verify is never used"', "git commit --no-verify-signatures",
                        "git config core.hooksPath", "git -c core.hooksPath=/dev/null status --short",
                        "git merge -n origin/main", 'git commit -m "-n is no-verify"'):
            self.allowed(command)

    def test_force_push_is_refused_and_a_lease_passes(self):
        self.refused("git push -q -f origin 700cdeee2:refs/heads/ds7-key", word="--force-with-lease")
        self.refused("git push --force origin abc:refs/heads/x")
        self.refused("git push origin +HEAD:refs/heads/x")
        self.refused(f"cd {self.clone} && git push --force origin x")
        self.refused("python3 /p/agent-github-token.py run git push -f origin x")
        self.allowed("git push --force-with-lease=t3/x:abc origin t3/x")
        self.allowed("git push -u origin HEAD")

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

    def test_an_env_file_printed_whole(self):
        self.refused("cat ~/scratch/qw/app/.env", word="grep -E")
        self.refused("tail -3 packages/web/.env.local | sed 's/=.*/=…/'")
        self.refused("cat .env.worktree 2>/dev/null | grep -v -i 'secret\\|key' | head -20")
        self.refused("cat packages/db/.env.local | cut -c1-60")
        self.allowed("cat .env.worktree 2>/dev/null | grep -i -E 'postgres|compose_project' | head")
        self.allowed("cat packages/db/.env.local | grep -c URL")
        self.refused("ssh prod 'cat /opt/endoxia/.env'")
        for command in ("cat .env.example", "cat docker/environments/production.config.env",
                        "grep -c '^OPENAI_API_KEY=' .env", "cut -d= -f1 .env", "cat .envrc",
                        "cat .env.local > /tmp/copy"):
            self.allowed(command)

    def test_session_rules_need_a_guarded_session(self):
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
        reasons = self.bash("git switch main", self.lane)
        self.assertEqual(len(reasons), 1, reasons)
        self.assertTrue(reasons[0].startswith("Refused before running: `git switch`"), reasons[0])
        self.assertTrue(reasons[0].endswith("Nothing ran."))
        self.assertEqual(self.bash("git status --short", self.lane), [])
        self.assertEqual(self.bash("git switch -c t3/x origin/main", self.lane), [])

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
