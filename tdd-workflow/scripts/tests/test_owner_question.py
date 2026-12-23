"""Tests for owner_question.py, through bash-shape-guard.py as Claude Code starts it: a child
process, the event on stdin. The checkouts are folders with the one file the rule reads."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), "bash-shape-guard.py")


class OwnerQuestion(unittest.TestCase):
    def setUp(self):
        self.home = os.path.realpath(tempfile.mkdtemp(prefix="owner-question-"))
        self.addCleanup(shutil.rmtree, self.home, ignore_errors=True)
        self.old = self.checkout("old", "import './lib/slack-bot.mjs';")
        self.new = self.checkout("releases/abc", "import { runGh } from './lib/owner-questions.mjs';")
        os.makedirs(os.path.join(self.home, ".cache", "endoxia"))
        self.link = os.path.join(self.home, ".cache", "endoxia", "sweep-checkout")
        os.symlink(self.new, self.link)

    def checkout(self, name, source):
        root = os.path.join(self.home, name)
        os.makedirs(os.path.join(root, "scripts"))
        for file, text in (("scripts/owner-dm.mjs", source), ("package.json", "{}")):
            with open(os.path.join(root, file), "w", encoding="utf-8") as f:
                f.write(text)
        return root

    def run_hook(self, command, cwd=None, thread="t-1"):
        env = {"PATH": os.environ["PATH"], "HOME": self.home}
        if thread:
            env["T3CODE_THREAD_ID"] = thread
        event = {"tool_name": "Bash", "cwd": cwd or self.old, "tool_input": {"command": command}}
        r = subprocess.run([sys.executable, SCRIPT], input=json.dumps(event), text=True, capture_output=True, env=env)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecisionReason"] if r.stdout else None

    def test_a_command_without_the_list_is_refused_and_names_the_current_one(self):
        for command, cwd in (
            ("pnpm owner:dm --file ~/m.json", None),
            ("pnpm -s owner:dm --file ~/m.json > ~/x.log 2>&1", os.path.join(self.old, "scripts")),
            (f"pnpm -C {self.old} owner:dm --file ~/m.json", "/"),
            (f"cd {self.old} && timeout 60 node scripts/owner-dm.mjs --file ~/m.json; echo rc=$?", "/"),
            ("cd scripts && node ./owner-dm.mjs --file ~/m.json", None),
            ("git checkout -- a.py; pnpm owner:dm --file ~/m.json", None),
            ("cat >~/m.json <<'EOF'\n{}\nEOF\npnpm owner:dm --file ~/m.json", None),
            ("for f in a b; do pnpm owner:dm --file ~/$f.json; done", None),
        ):
            with self.subTest(command=command):
                # The real path: through the link the script can do nothing and exit 0.
                self.assertIn(f"\n  node {self.new}/scripts/owner-dm.mjs --file ", self.run_hook(command, cwd) or "")

    def test_what_starts_no_old_command_or_is_not_known_passes(self):
        command = "pnpm owner:dm --file ~/m.json"
        for other in (
            f"cd {self.new} && {command}",
            f"cd $(git rev-parse --show-toplevel) && {command}",
            f"ssh box '{command}'",
            "grep -rn owner:dm docs; sed -n 1,9p scripts/owner-dm.mjs",
            f"git commit -m \"$(cat <<'EOF'\n{command}\nEOF\n)\"",
            f"git commit -m $'Don\\'t; {command}; it\\'s old'",
            f"git merge -q origin/main && {command}",
            f"git worktree add new origin/main && cd new && {command}",
            f"cd {self.new}; pushd {self.old}; ls; popd; {command}",
            f"cat > ~/note.md <<'END-X'\n{command}\nEND-X",
        ):
            with self.subTest(command=other):
                self.assertIsNone(self.run_hook(other))
        self.assertIsNone(self.run_hook(command, thread=None))
        # No current checkout on this machine: the message goes as it did.
        os.unlink(self.link)
        self.assertIsNone(self.run_hook(command))
        os.symlink(self.old, self.link)
        self.assertIsNone(self.run_hook(command))


if __name__ == "__main__":
    unittest.main()
