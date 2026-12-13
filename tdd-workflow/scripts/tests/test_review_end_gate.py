"""The release gate, run as the PreToolUse hook runs it, decides who may end a VERIFY review."""
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
GATE = os.path.join(os.path.dirname(HERE), "release-approval-gate.py")
VS = "python3 /opt/plugin/scripts/verify-state.py"


def hook(command, **payload):
    env = {**os.environ, "CLAUDE_TDD_RELEASE_APPROVAL_CONFIG": os.path.join(HERE, "no-such-standing-approval.json")}
    body = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": HERE, **payload}
    out = subprocess.run([sys.executable, GATE], input=json.dumps(body), capture_output=True, text=True,
                         env=env).stdout
    return json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"] if out.strip() else None


class ReviewEndGateTest(unittest.TestCase):
    def test_the_correctness_reviewer_ends_under_its_own_id(self):
        self.assertIsNone(hook(f"{VS} review-end 0123456789abcdef READY --reviewer native",
                               agent_id="a1b2", agent_type="claude-tdd-workflow:correctness-reviewer"))

    def test_the_reviewer_cannot_claim_an_attested_run(self):
        reason = hook(f"{VS} review-end 0123456789abcdef READY --reviewer attested:gemini:gemini-4-neon:x",
                      agent_id="a1b2", agent_type="correctness-reviewer")
        self.assertIn("--reviewer native", reason)

    def test_another_subagent_cannot_end_a_review(self):
        reason = hook(f"{VS} review-end 0123456789abcdef READY --reviewer native",
                      agent_id="b9", agent_type="claude-tdd-workflow:service-builder")
        self.assertIn("only the correctness-reviewer", reason)

    def test_the_main_session_cannot_end_a_review_natively(self):
        reason = hook(f"{VS} review-end 0123456789abcdef READY --reviewer native")
        self.assertIn("the main conversation does not end a VERIFY review", reason)

    def test_a_hash_in_the_plugin_path_is_no_comment(self):
        # Codex round-3 finding: shlex's comment mode cut `/opt/plugin#1/...` short.
        reason = hook("python3 /opt/plugin#1/scripts/verify-state.py review-end 0123456789abcdef READY "
                      "--reviewer native")
        self.assertIn("the main conversation does not end a VERIFY review", reason)

    def test_a_comment_naming_the_call_is_no_call(self):
        # Codex round-4 finding: with comments read as words a comment was judged a call.
        self.assertIsNone(hook("git status --short # verify-state.py review-end is next\ngit diff --stat"))

    def test_a_delegated_reviewer_ends_in_the_attested_form(self):
        for reviewer in (
            "attested:claude:opus-4.6:verify-r1",
            "attested:gemini:gemini-4-neon:verify-r2",
            "attested:acme:future-9:verify-r3",
        ):
            self.assertIsNone(hook(f"{VS} review-end 0123456789abcdef READY --reviewer {reviewer}"), reviewer)

    def test_a_merging_session_ends_in_the_reader_form_only_from_main_session(self):
        self.assertIsNone(hook(f"{VS} review-end 0123456789abcdef READY --reviewer reader:claude:opus-4.6:session-1"))
        reason = hook(f"{VS} review-end 0123456789abcdef READY --reviewer reader:claude:opus-4.6:session-1",
                      agent_id="a1b2", agent_type="correctness-reviewer")
        self.assertIn("--reviewer native", reason)

    def test_any_delegated_reader_ends_under_its_real_name(self):
        for reader in ("attested:antigravity:gemini-4-neon:verify-r1", "attested:cursor:grok-4.7:verify-r1",
                       "attested:zephyr-labs:quill/9-max@2:verify-r1"):
            self.assertIsNone(hook(f"{VS} review-end 0123456789abcdef READY --reviewer {reader}"), reader)

    def test_the_refusal_names_the_identity_by_its_parts_not_by_two_providers(self):
        reason = hook(f"{VS} review-end 0123456789abcdef READY --reviewer native")
        self.assertIn("attested:<provider>:<model>:<clientRequestId>", reason)
        self.assertNotIn("codex|claude", reason)

    def test_review_end_is_one_plain_command(self):
        reason = hook(f"{VS} review-end 0123456789abcdef READY --reviewer attested:acme:m1:x && echo done")
        self.assertIn("one plain command", reason)

    def test_a_search_for_the_word_is_not_ending_a_review(self):
        # Codex VERIFY finding 7: the plain-command rule refused a read-only search.
        self.assertIsNone(hook("rg 'review-end' scripts/verify-state.py | head"))
        # Codex re-read finding 3: the quoted call itself is still only a search term.
        self.assertIsNone(hook("rg 'verify-state.py review-end' scripts | head"))

    def test_other_verify_state_calls_pass(self):
        self.assertIsNone(hook(f"{VS} publish"))
        self.assertIsNone(hook(f"{VS} withdraw " + "a" * 40 + ' --reason "wrong"'))
        self.assertIsNone(hook(f"{VS} review-start --full"))


if __name__ == "__main__":
    unittest.main()
