"""Landing v2 (1.23.0): VERIFY opens the PR and publishes `verify/verdict` (no approval:
nothing merges); /ship lands exactly that PR head with --match-head-commit and reads
back the base branch."""
import json
import os
import unittest

from test_release_approval_gate import Transcript, bash_decision, gate, scope, skill_decision
from test_release_skills import ROOT, commands, read, skill

PLUGIN = "/p/claude-tdd-workflow/1.23.0"
SHIP = os.path.join(ROOT, "skills", "ship", "SKILL.md")
VERIFY = os.path.join(ROOT, "skills", "feature", "phases", "04-verify.md")
SESSION = scope(session=("/work/endoxia",))


def concrete(cmd):
    """A documented command with its placeholders filled in as a session would."""
    for placeholder, value in (
        ("$S/", f"python3 {PLUGIN}/scripts/"),
        ("${CLAUDE_PLUGIN_ROOT}", PLUGIN),
        ("<branch>", "t3/feature-x"),
        ("<BRANCH>", "t3/feature-x"),
        ("<PR>", "1408"),
        ("<repo>", "EndoxiaBV/Endoxia"),
        ("<REPO>", "EndoxiaBV/Endoxia"),
        ("<default branch>", "main"),
        ("<base>", "main"),
        ("<SHA>", "a" * 40),
        ('"<conventional title>"', "feat: x"),
        ("...", ""),
    ):
        cmd = cmd.replace(placeholder, value)
    return cmd.strip()


def words(text):
    return " ".join(text.split())


class OpenForReviewNeedsNoApprovalTest(unittest.TestCase):
    def open_commands(self):
        text = read(SHIP)
        section = text[text.index("**Push**"):text.index("**Land.**")]
        cmds = [concrete(c) for c in commands(section)]
        self.assertTrue(
            any(c.startswith(f"python3 {PLUGIN}/scripts/agent-github-token.py run gh pr create") for c in cmds),
            cmds,
        )
        return cmds

    def test_every_command_of_phase_one_is_no_release(self):
        for cmd in self.open_commands():
            self.assertEqual(gate.classify(cmd, "/work/endoxia", branch_of=lambda _d: "t3/feature-x",
                                           scope=SESSION), set(), cmd)
            self.assertIsNone(bash_decision(Transcript().prose("go"), cmd, branch="t3/feature-x", scope=SESSION,
                                            cwd="/work/endoxia"), cmd)

    def test_the_branch_push_and_the_pr_text_need_no_approval_bare_or_as_the_app(self):
        for cmd in ("git push -u origin t3/feature-x", "gh pr create --title x --body-file b.md",
                    "gh pr edit 1408 --body-file b.md --attach ./a.mp4", "gh pr view t3/feature-x --json number,state,url",
                    f"python3 {PLUGIN}/scripts/agent-github-token.py run git push -u origin t3/feature-x",
                    f"python3 {PLUGIN}/scripts/agent-github-token.py run gh pr create --title x --body-file b.md",
                    f"python3 {PLUGIN}/scripts/agent-github-token.py run gh pr edit 1408 --body-file b.md",
                    f"python3 {PLUGIN}/scripts/verify-state.py publish",
                    f"python3 {PLUGIN}/scripts/verify-state.py withdraw {'a' * 40} --reason wrong"):
            self.assertIsNone(bash_decision(Transcript().prose("go"), cmd, branch="t3/feature-x", scope=SESSION,
                                            cwd="/work/endoxia"), cmd)

    def test_phase_one_spends_no_open_approval(self):
        t = Transcript().typed("approve", "ship")
        for cmd in self.open_commands():
            t.bash(cmd, branch="t3/feature-x", cwd="/work/endoxia")
        self.assertIsNone(bash_decision(t, "gh pr merge 1408 --squash --match-head-commit " + "a" * 40,
                                        branch="t3/feature-x", scope=SESSION, cwd="/work/endoxia"))

    def test_a_release_run_through_the_app_wrapper_is_refused_even_when_approved(self):
        for cmd, approve in ((f"python3 {PLUGIN}/scripts/agent-github-token.py run gh pr merge 1408 --squash", "ship"),
                             (f"python3 {PLUGIN}/scripts/agent-github-token.py run git push origin main", "quickship"),
                             (f"python3 {PLUGIN}/scripts/agent-github-token.py run git push origin deploy-1", "deploy")):
            reason = bash_decision(Transcript().typed("approve", approve), cmd, branch="t3/feature-x", scope=SESSION,
                                   cwd="/work/endoxia")
            self.assertIn("run through agent-github-token.py", reason or "", cmd)

    def test_the_ship_skill_itself_still_needs_an_approval(self):
        self.assertIsNotNone(skill_decision(Transcript().prose("go"), "claude-tdd-workflow:ship"))


class LandsExactlyTheReviewedHeadTest(unittest.TestCase):
    def test_open_for_review_file_is_deleted_and_ship_uses_publish(self):
        self.assertFalse(os.path.exists(os.path.join(ROOT, "skills", "ship", "open-for-review.md")))
        text = skill("ship")
        self.assertIn("$S/verify-state.py publish", text)
        self.assertIn("gh pr merge <PR> -R <repo> --squash --match-head-commit <SHA>", text)
        self.assertIn("`--base <base>`" if "`--base <base>`" in text else "--base <base>", text)
        self.assertIn("landed_elsewhere", text)
        self.assertNotIn("review-covers", text)
        self.assertNotIn("review-marker", text)
        self.assertNotIn(".verify-state.json", text)

    def test_after_a_github_approval_a_new_head_needs_the_owner_again(self):
        land = words(skill("ship"))
        self.assertIn("When the only approval is a GitHub review, a new head needs the owner again.", land)

    def test_the_approval_names_all_forms_and_is_spent_by_the_merge(self):
        text = words(skill("ship"))
        for phrase in ("`/approve ship`", "approving GitHub review", "spent only when that merge takes effect"):
            self.assertIn(phrase, text)

    def test_a_wake_reads_the_review_with_repo(self):
        text = skill("ship")
        self.assertIn("$S/agent_app.py review <PR> -R <repo>", text)
        self.assertIn("watch_pull_request", text)
        self.assertIn("link_pull_request", text)

    def test_verify_publishes_at_ready_instead_of_record(self):
        text = words(read(VERIFY))
        self.assertNotIn("Suggest `/ship`", text)
        self.assertNotIn("verify-state.py record", text)
        self.assertNotIn("open-for-review.md", text)
        after = text[text.index("## After the verdict"):]
        self.assertIn("verify-state.py publish", after)
        self.assertIn("without asking", after)
        self.assertIn("needs no approval", after)
        refactor = words(read(os.path.join(ROOT, "skills", "refactor", "phases", "05-verify.md")))
        self.assertNotIn("open-for-review.md", refactor)
        self.assertIn("verify/verdict", refactor)

    def test_version(self):
        manifest = json.loads(read(os.path.join(ROOT, ".claude-plugin", "plugin.json")))
        self.assertEqual(manifest["version"], "1.27.2")


class AppSetupDocTest(unittest.TestCase):
    def test_the_setup_names_each_permission_and_why(self):
        text = words(read(os.path.join(ROOT, "docs", "APP-SETUP.md")))
        for phrase in ("Contents", "Pull requests", "Metadata", "Workflows", "Only on this account",
                       "Only select repositories", "chmod 600", "x-access-token", "github-app.json",
                       "generating-a-json-web-token-jwt-for-a-github-app", "botLogin", "ownerLogin"):
            self.assertIn(phrase, text)
        self.assertRegex(text, r"(?i)installation access token .*trigger")


if __name__ == "__main__":
    unittest.main()
