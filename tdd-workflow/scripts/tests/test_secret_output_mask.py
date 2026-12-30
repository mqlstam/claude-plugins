"""The PostToolUse hook that masks secrets in a tool's output. Every value here is made up when the test runs."""
import base64
import json
import os
import random
import string
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
RUN = os.path.join(HERE, "..", "run-cached.py")


def made_up(length: int, seed: str = "") -> str:
    r = random.Random(f"{length}{seed}")
    return "a7B" + "".join(r.choice(string.ascii_letters + string.digits) for _ in range(length - 3))


class SecretOutputMask(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        self.repo = os.path.join(self.home.name, "repo")
        os.makedirs(os.path.join(self.repo, ".git"))
        os.makedirs(os.path.join(self.home.name, ".config", "acme"))
        self.held, self.operator = made_up(40, "held"), made_up(30, "held")
        self.write(os.path.join(self.repo, ".env"), f"PORT=3000\nMODEL=some-long-model-name-1\nACME_API_KEY={self.held}\n")
        self.write(os.path.join(self.home.name, ".config", "acme", "operator.env"), f"ACME_ACCOUNT='{self.operator}'\n")

    @staticmethod
    def write(path, text):
        with open(path, "w") as f:
            f.write(text)

    def hook(self, response, tool="Bash", cwd=None):
        p = subprocess.run([sys.executable, RUN, "secret-output-mask.py"], capture_output=True, text=True, timeout=20,
                           env={"HOME": self.home.name, "PATH": os.environ["PATH"]}, input=json.dumps({
                               "hook_event_name": "PostToolUse", "tool_name": tool, "cwd": cwd or self.repo,
                               "tool_response": response}))
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else None

    def stdout(self, text):
        out = self.hook({"stdout": text, "stderr": "", "interrupted": False, "isImage": False})
        return out["updatedToolOutput"]["stdout"] if out else text

    def test_a_held_value_is_masked_under_any_name_and_in_base64(self):
        for text in (f"the value is {self.held}.", f"x={self.held}", f'{{"k":"{self.held}"}}', f"acct {self.operator}",
                     base64.b64encode(f"ab:{self.held}:cd".encode()).decode()):
            with self.subTest(text=text[:12]):
                shown = self.stdout(text)
                self.assertNotIn(self.held, shown)
                self.assertIn("[masked: ACME_", shown)

    def test_a_value_with_a_comment_and_one_in_a_folders_env_file_are_held(self):
        a, b, c = made_up(40, "a"), "/" + made_up(40, "b"), made_up(40, "c")
        os.makedirs(os.path.join(self.repo, "packages", "core"))
        self.write(os.path.join(self.repo, ".env"), f"D_API_KEY=/etc/acme/client.key\nA_API_KEY={a} # a note\nB_API_KEY=\"{b}\" # a note\n")
        self.write(os.path.join(self.repo, "packages", "core", ".env.old"), f"C_API_KEY={c}\n")
        self.assertEqual(self.stdout(f"{a} {b} {c}"), "[masked: A_API_KEY] [masked: B_API_KEY] [masked: C_API_KEY]")
        self.assertEqual(self.stdout("reads /etc/acme/client.key"), "reads /etc/acme/client.key")

    def test_a_value_the_repository_publishes_stays_readable(self):
        self.write(os.path.join(self.repo, ".env"), "DEV_PASSWORD=local-development-1\n")
        self.write(os.path.join(self.repo, ".env.example"), "DEV_PASSWORD=local-development-1\n")
        self.assertIsNone(self.hook({"stdout": "sign in with local-development-1", "stderr": ""}))

    def test_a_cut_private_key_leaves_the_lines_below_it(self):
        key = made_up(64)
        self.assertEqual(self.stdout(f"-----BEGIN PRIVATE KEY-----\n{key}\nan ordinary line, still here"),
                         "[masked: a provider key]\nan ordinary line, still here")

    def test_hostile_text_takes_no_longer_than_its_length(self):
        for piece in ("-eyJ", "eyJ", "://a", "A_KEY=", "-sk-", "-----BEGIN PRIVATE KEY-----\n"):
            with self.subTest(piece=piece):  # the hook's own limit is 10 s; a quadratic read took 7 s at a tenth of this
                self.stdout(piece * (1_000_000 // len(piece)))

    def test_a_worktree_masks_the_main_checkouts_values(self):
        tree = os.path.join(self.home.name, "tree")
        os.makedirs(tree)
        self.write(os.path.join(tree, ".git"), f"gitdir: {self.repo}/.git/worktrees/tree\n")
        out = self.hook({"stdout": self.held, "stderr": ""}, cwd=tree)
        self.assertEqual(out["updatedToolOutput"]["stdout"], "[masked: ACME_API_KEY]")

    def test_a_printed_environment_with_values_this_machine_does_not_hold(self):
        """`docker inspect`, a rendered compose file, `env` and /proc/<pid>/environ, as they print."""
        a, b, c = made_up(36), made_up(44), made_up(28)
        prints = {
            "inspect": f"PORT=3000\nSOME_API_KEY={a}\nOTHER_SECRET={b}\nLOG=info\n",
            "compose": f"services:\n  w:\n    environment:\n      PORT: \"3000\"\n      SOME_API_KEY: {a}\n      OTHER_SECRET: \"{b}\"\n",
            "environ": f"PORT=3000\0SOME_API_KEY={a}\0OTHER_SECRET={b}\0LOG=info\0",
            "json": json.dumps({"Env": [f"SOME_API_KEY={a}", f"OTHER_SECRET={b}", "PORT=3000"]}),
            "address": f"DATABASE=postgres://app:{c}@db:5432/x PORT 3000",
        }
        for kind, text in prints.items():
            with self.subTest(kind=kind):
                shown = self.stdout(text)
                for value in (a, b, c):
                    self.assertNotIn(value, shown)
                self.assertIn("3000", shown)

    def test_a_providers_own_form_is_masked_without_a_name(self):
        for key in ("sk-proj-" + made_up(60), "sk_test_" + made_up(40), "ghp_" + made_up(36), "github_pat_" + made_up(50),
                    f"eyJ{made_up(20)}.eyJ{made_up(40)}.{made_up(43)}",
                    "-----BEGIN PRIVATE KEY-----\n" + made_up(64) + "\n-----END PRIVATE KEY-----"):
            with self.subTest(form=key[:8]):
                self.assertEqual(self.stdout(f"got {key} back"), "got [masked: a provider key] back")

    def test_ordinary_output_passes_untouched(self):
        for text in ("SOME_API_KEY=", "SOME_API_KEY=${SOME_API_KEY:?}", "SOME_TOKEN: str = os.environ['SOME_TOKEN']",
                     "MAX_TOKENS=200000", "commit 3f0e5a9c1b2d4e6f8a7b9c0d1e2f3a4b5c6d7e8f", "CACHE_KEY=linux-node-22-3f0e5a9c1b2d4e6f",
                     "SOME_KEY=your-key-goes-here-1", "SIGNING_KEY_ID=0d1e2f3a-4b5c-6d7e-8f90-a1b2c3d4e5f6",
                     "MODEL=some-long-model-name-1", "sk-learn-something-with-a-long-hyphenated-name", "PORT=3000",
                     "TOKEN_FILE=/run/secrets/some/long/path1",
                     "const API_KEY = process.env.AZURE_V2_KEY", "SECRET_KEY: process.env.S3_KEY_2", "LOCK_KEY = 4915727389012345678n",
                     "REDIS_KEY=user:1234:sessions:abc", f"const TEST_PASSWORD = '{made_up(24)}';", "sha256:3f0e5a9c1b2d4e6f8a7b9c0d1e2f3a4b"):
            with self.subTest(text=text):
                self.assertIsNone(self.hook({"stdout": text, "stderr": ""}))

    def test_the_replacement_keeps_the_tools_shape(self):
        read = {"type": "text", "file": {"filePath": "/x/.env", "content": f"A={self.held}\n", "numLines": 1}}
        out = self.hook(read, "Read")["updatedToolOutput"]
        self.assertEqual(out, {"type": "text", "file": {"filePath": "/x/.env", "content": "A=[masked: ACME_API_KEY]\n", "numLines": 1}})
        self.assertEqual(self.hook([{"type": "text", "text": self.held}], "mcp__x__y")["updatedToolOutput"],
                         [{"type": "text", "text": "[masked: ACME_API_KEY]"}])

    def test_nothing_about_a_value_is_written(self):
        before = {os.path.join(d, f) for d, _, fs in os.walk(self.home.name) for f in fs}
        out = self.hook({"stdout": self.held, "stderr": ""})
        self.assertNotIn(self.held, json.dumps(out))
        self.assertEqual(before, {os.path.join(d, f) for d, _, fs in os.walk(self.home.name) for f in fs})


if __name__ == "__main__":
    unittest.main()
