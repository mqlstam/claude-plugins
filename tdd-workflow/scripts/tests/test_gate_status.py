"""`release-approval-gate.py --status` as an agent calls it: bare, in any session."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
GATE = os.path.join(os.path.dirname(HERE), "release-approval-gate.py")
SESSION = "11111111-2222-3333-4444-555555555555"


class StatusTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.config_dir = os.path.join(root, "claude")
        os.makedirs(os.path.join(self.config_dir, "projects", "-repo"))
        self.standing = os.path.join(root, "release-approval.json")
        with open(self.standing, "w") as fh:
            json.dump({"standing": ["ship", "merge"]}, fh)
        os.chmod(self.standing, 0o600)

    def tearDown(self):
        self.tmp.cleanup()

    def write_transcript(self):
        path = os.path.join(self.config_dir, "projects", "-repo", f"{SESSION}.jsonl")
        with open(path, "w") as fh:
            fh.write("")
        return path

    def status(self, *args, session_env=SESSION):
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"}
        env.update(CLAUDE_CONFIG_DIR=self.config_dir, CLAUDE_TDD_RELEASE_APPROVAL_CONFIG=self.standing,
                   HOME=self.tmp.name)
        if session_env is not None:
            env["CLAUDE_CODE_SESSION_ID"] = session_env
        out = subprocess.run([sys.executable, GATE, "--status", "--cwd", HERE, *args],
                             capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout

    def test_bare_status_finds_the_session_from_the_environment(self):
        # Before 1.22.2 a bare call printed only "No transcript found for this session."
        self.write_transcript()
        text = self.status()
        self.assertIn("Standing approval ON", text)
        self.assertIn("merge, ship", text)
        self.assertIn("Open approvals this session", text)
        self.assertNotIn("unreadable", text)

    def test_without_a_transcript_the_standing_approval_is_still_printed(self):
        text = self.status(session_env=None)
        self.assertIn("Standing approval ON", text)
        self.assertIn("Per-session approvals unreadable", text)
        self.assertNotIn("Open approvals this session", text)

    def test_a_session_whose_transcript_is_missing_names_it(self):
        text = self.status()
        self.assertIn("Standing approval ON", text)
        self.assertIn(f"no transcript found for session {SESSION}", text)

    def test_an_explicit_session_wins_over_the_environment(self):
        self.write_transcript()
        text = self.status("--session", SESSION, session_env="someone-else")
        self.assertIn("Open approvals this session", text)


if __name__ == "__main__":
    unittest.main()
