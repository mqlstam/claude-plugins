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


def typed_approve(args):
    """A typed `/approve <args>`, in the shape Claude Code writes it into the transcript."""
    content = (f"<command-message>approve</command-message>\n<command-name>/approve</command-name>"
               f"\n<command-args>{args}</command-args>")
    return {"type": "user", "parentUuid": "u0", "uuid": "u1", "message": {"role": "user", "content": content}}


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

    def write_transcript(self, *entries):
        path = os.path.join(self.config_dir, "projects", "-repo", f"{SESSION}.jsonl")
        with open(path, "w") as fh:
            for entry in entries:
                fh.write(json.dumps(entry) + "\n")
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

    def test_bare_status_reads_the_sessions_approvals_from_the_environment(self):
        # Before 1.22.2 a bare call printed only "No transcript found for this session."
        self.write_transcript(typed_approve("ship"))
        text = self.status()
        self.assertIn("Standing approval ON", text)
        self.assertIn("merge, ship", text)
        self.assertIn("Last /approve named: ship", text)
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
        self.write_transcript(typed_approve("merge"))
        text = self.status("--session", SESSION, session_env="someone-else")
        self.assertIn("Last /approve named: merge", text)

    def test_an_unreadable_transcript_is_never_an_empty_session(self):
        missing = os.path.join(self.tmp.name, "nowhere.jsonl")
        text = self.status("--transcript", missing)
        self.assertIn(f"the transcript {missing} cannot be read", text)
        self.assertNotIn("Open approvals this session", text)

    def status_in_process(self, path, open_transcript):
        """gate.status() with the transcript at `path` opened by `open_transcript`."""
        import builtins
        import importlib.util
        from unittest import mock
        spec = importlib.util.spec_from_file_location("gate_under_test", GATE)
        gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gate)
        real_open = builtins.open

        def patched_open(file, *args, **kwargs):
            if file == path:
                return open_transcript(real_open(file, *args, **kwargs))
            return real_open(file, *args, **kwargs)

        with mock.patch.dict(os.environ, {"CLAUDE_TDD_RELEASE_APPROVAL_CONFIG": self.standing}), \
                mock.patch("builtins.open", patched_open):
            return gate.status(path, HERE)

    def test_a_readable_transcript_whose_open_fails_is_unreadable(self):
        # A file that exists and is readable can still fail to open (out of file
        # descriptors): the failure is judged from the read itself, never from a check
        # made before it.
        import errno
        path = self.write_transcript(typed_approve("ship"))

        def fail(fh):
            fh.close()
            raise OSError(errno.EMFILE, "Too many open files")

        text = self.status_in_process(path, fail)
        self.assertIn(f"the transcript {path} cannot be read", text)
        self.assertIn("Standing approval", text)
        self.assertNotIn("Open approvals this session", text)

    def test_a_transcript_whose_read_fails_partway_is_unreadable(self):
        # An I/O error after the first entry: what was read is not the session's ledger,
        # and the standing approval is still printed.
        import errno
        path = self.write_transcript(typed_approve("ship"), typed_approve("merge"))

        class FailsAfterOneLine:
            def __init__(self, fh):
                self.fh = fh

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                self.fh.close()

            def __iter__(self):
                yield next(iter(self.fh))
                raise OSError(errno.EIO, "Input/output error")

        text = self.status_in_process(path, FailsAfterOneLine)
        self.assertIn(f"the transcript {path} could not be read to its end", text)
        self.assertIn("Standing approval", text)
        self.assertNotIn("Open approvals this session", text)

    def test_no_standing_file_says_it_is_off(self):
        os.unlink(self.standing)
        text = self.status(session_env=None)
        self.assertIn("Standing approval OFF", text)
        self.assertIn("Per-session approvals unreadable", text)


if __name__ == "__main__":
    unittest.main()
