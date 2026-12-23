"""Tests for owner_question.py, through bash-shape-guard.py as Claude Code starts it: a child
process, the event on stdin. The checkouts are folders with the one file the rule reads."""
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), "bash-shape-guard.py")
QUESTION = '{"kind":"question","header":"Zo doen?","lines":["Een regel."],"answer":"ja of nee"}'
INFO = '{"kind":"info","header":"Klaar","lines":["Een regel."]}'


class OwnerQuestion(unittest.TestCase):
    def setUp(self):
        self.home = os.path.realpath(tempfile.mkdtemp(prefix="owner-question-"))
        self.addCleanup(shutil.rmtree, self.home, ignore_errors=True)
        self.old = self.checkout("old", "import './lib/slack-bot.mjs';")
        self.new = self.checkout("releases/abc", "import { runGh } from './lib/owner-questions.mjs';")
        cache = os.path.join(self.home, ".cache", "endoxia")
        os.makedirs(cache)
        self.link = os.path.join(cache, "sweep-checkout")
        os.symlink(self.new, self.link)
        os.symlink(self.home, os.path.join(self.home, "linked"))
        self.write("q.json", QUESTION)
        self.write("info.json", INFO)
        self.write("own.json", INFO)
        self.write("old/own.json", QUESTION)

    def write(self, name, text):
        path = os.path.join(self.home, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def checkout(self, name, source):
        self.write(f"{name}/scripts/owner-dm.mjs", source)
        self.write(f"{name}/package.json", "{}")
        return os.path.join(self.home, name)

    def run_hook(self, command, cwd=None, thread="t-1"):
        env = {"PATH": os.environ["PATH"], "HOME": self.home}
        if thread:
            env["T3CODE_THREAD_ID"] = thread
        event = {"tool_name": "Bash", "cwd": cwd or self.old, "tool_input": {"command": command}}
        r = subprocess.run([sys.executable, SCRIPT], input=json.dumps(event), text=True, capture_output=True, env=env)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecisionReason"] if r.stdout else None

    def test_a_question_from_a_command_without_the_list_is_refused_with_the_one_to_run(self):
        heredoc = f"cat > ~/dm/q1.json <<'EOF'\n{QUESTION}\nEOF\n"
        for command, cwd, file in (
            ("pnpm owner:dm --file ~/q.json", None, "q.json"),
            ("export PATH=~/bin:$PATH; pnpm -s owner:dm --file ../q.json --dry-run && pnpm -s owner:dm --file ../q.json",
             None, "q.json"),
            (f"pnpm -C {self.old} owner:dm --file ~/q.json > /tmp/x.log 2>&1", "/", "q.json"),
            (heredoc + "timeout 60 node scripts/owner-dm.mjs --file ~/dm/q1.json; echo rc=$?", None, "dm/q1.json"),
            (f"W={self.old}; S=~/dm\ncat > q1.json <<EOF\n{QUESTION}\nEOF\ncd $W && node scripts/owner-dm.mjs --file $S/q1.json",
             os.path.join(self.home, "dm"), "dm/q1.json"),
            ('N="$(date)"; echo "$(jq -r .kind ~/q.json)"; pnpm owner:dm --file ~/q.json', None, "q.json"),
            (f"D={self.home}/dm\ncat > \"$D\"/n.json <<'EOF'\n{QUESTION}\nEOF\npnpm owner:dm --file \"$D\"/n.json", None, "dm/n.json"),
            ("F=~/q.json; jq . $F && pnpm owner:dm --file $F", None, "q.json"),
            # pnpm runs the script in the checkout, whatever folder the shell is in.
            (f"pnpm -C {self.old} owner:dm --file own.json", self.home, "old/own.json"),
        ):
            with self.subTest(command=command):
                reason = self.run_hook(command, cwd)
                self.assertIsNotNone(reason)
                run = shlex.split(re.search(r"^  (node .*)$", reason, re.M).group(1))
                # The real path: through the link the script would do nothing.
                self.assertEqual(run, ["node", os.path.join(self.new, "scripts/owner-dm.mjs"),
                                       "--file", os.path.join(self.home, file)])

    def test_what_loses_no_question_or_is_not_read_with_certainty_passes(self):
        for command in (
            f"cd {self.new} && pnpm owner:dm --file ~/q.json",  # a command that keeps the list
            "pnpm owner:dm --file ~/info.json",
            "pnpm owner:dm --file ~/q.json --dry-run",
            "pnpm owner:dm --file ~/missing.json",
            f"cat > ~/q.json <<'EOF'\n{INFO}\nEOF\npnpm owner:dm --file ~/q.json",  # what it is by then
            "sed -i s/question/info/ ~/q.json; pnpm owner:dm --file ~/q.json",
            "python3 gen.py && pnpm owner:dm --file ~/q.json",
            "X=$(python3 gen.py); pnpm owner:dm --file ~/q.json",
            'OUT="$(python3 gen.py)" && pnpm owner:dm --file ~/q.json',
            "OUT=`python3 gen.py`; pnpm owner:dm --file ~/q.json",
            'echo "made $(cat ~/info.json | tee ~/q.json)"; pnpm owner:dm --file ~/q.json',
            f"D=\"${{X:-$HOME}}\"\ncat > \"$D/q.json\" <<'EOF'\n{INFO}\nEOF\npnpm owner:dm --file ~/q.json",
            f"cat > \"$HOME\"/q.json <<'EOF'\n{INFO}\nEOF\npnpm owner:dm --file \"$HOME\"/q.json",
            f"cat > ~/q.jso? <<'EOF'\n{INFO}\nEOF\npnpm owner:dm --file ~/q.json",
            f"cat > ~/linked/q.json <<'EOF'\n{INFO}\nEOF\npnpm owner:dm --file ~/q.json",
            "node scripts/owner-dm.mjs --file ../own.json",
            "cat > ~/note.md <<'END-X'\npnpm owner:dm --file ~/q.json\nEND-X",
            "ssh box <<\\EOF\npnpm owner:dm --file ~/q.json\nEOF",
            "for f in q; do pnpm owner:dm --file ~/$f.json; done",
            "cd $(git rev-parse --show-toplevel) && pnpm owner:dm --file ~/q.json",
            "ssh box 'pnpm owner:dm --file ~/q.json'",
            "echo 'pnpm owner:dm --file ~/q.json'",
        ):
            with self.subTest(command=command):
                self.assertIsNone(self.run_hook(command))
        self.assertIsNone(self.run_hook("pnpm owner:dm --file ~/q.json", thread=None))
        # No current checkout on this machine: the question goes as it did.
        os.unlink(self.link)
        self.assertIsNone(self.run_hook("pnpm owner:dm --file ~/q.json"))
        os.symlink(self.old, self.link)
        self.assertIsNone(self.run_hook("pnpm owner:dm --file ~/q.json"))


if __name__ == "__main__":
    unittest.main()
