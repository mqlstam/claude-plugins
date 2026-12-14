"""agent-github-token.py: the agent pushes branches and opens PRs as the GitHub App.

JWT and installation token per GitHub's docs (read 2026-10-22):
generating-a-json-web-token-jwt-for-a-github-app (RS256, iat 60 s in the past, exp at
most 10 minutes ahead, iss the client or app ID) and
generating-an-installation-access-token-for-a-github-app
(POST /app/installations/{id}/access_tokens, Bearer JWT, one hour)."""
import base64
import contextlib
import importlib.util
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "agent-github-token.py"
SPEC = importlib.util.spec_from_file_location("agent_github_token", SCRIPT)
tok = importlib.util.module_from_spec(SPEC)
sys.path.insert(0, str(HERE.parent))
SPEC.loader.exec_module(tok)

NOW = 1_790_000_000
TOKEN = "ghs_" + "t" * 36


def b64(segment):
    return json.loads(base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4)))


class FakeResponse(io.BytesIO):
    status = 201

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys = tempfile.TemporaryDirectory()
        cls.key = Path(cls.keys.name) / "app.pem"
        cls.pub = Path(cls.keys.name) / "app.pub"
        subprocess.run(["openssl", "genrsa", "-traditional", "-out", str(cls.key), "2048"], check=True,
                       capture_output=True)
        subprocess.run(["openssl", "rsa", "-in", str(cls.key), "-pubout", "-out", str(cls.pub)], check=True,
                       capture_output=True)

    @classmethod
    def tearDownClass(cls):
        cls.keys.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config = tok.agent_app.AppConfig("Iv23abc", "456", str(self.key), "endoxia-agent[bot]", "mqlstam",
                                              frozenset({"EndoxiaBV/Endoxia"}))
        self.cache = Path(self.tmp.name) / "cache" / "token.json"
        self.requests = []
        self.clock = [NOW]

    def tearDown(self):
        self.tmp.cleanup()

    def urlopen(self, request, timeout=None):
        self.requests.append((request, timeout))
        expires = tok.iso(self.clock[0] + 3600)
        return FakeResponse(json.dumps({"token": TOKEN, "expires_at": expires}).encode())

    def minted(self):
        return tok.installation_token(self.config, cache=self.cache, now=lambda: self.clock[0],
                                      urlopen=self.urlopen)


class JwtTest(Base):
    def test_the_jwt_has_githubs_claims_and_verifies_with_the_public_key(self):
        jwt = tok.app_jwt(self.config, now=NOW)
        header, payload, signature = jwt.split(".")
        self.assertEqual(b64(header), {"alg": "RS256", "typ": "JWT"})
        claims = b64(payload)
        self.assertEqual(claims["iss"], "Iv23abc")
        self.assertEqual(claims["iat"], NOW - 60)
        self.assertLessEqual(claims["exp"] - NOW, 600)
        self.assertGreater(claims["exp"], NOW)
        sig = Path(self.tmp.name) / "sig"
        sig.write_bytes(base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4)))
        verified = subprocess.run(["openssl", "dgst", "-sha256", "-verify", str(self.pub), "-signature", str(sig)],
                                  input=f"{header}.{payload}".encode(), capture_output=True)
        self.assertEqual(verified.returncode, 0, verified.stderr)

    def test_an_unreadable_key_is_refused_without_printing_it(self):
        config = self.config._replace(private_key_path=str(Path(self.tmp.name) / "missing.pem"))
        with self.assertRaisesRegex(tok.TokenError, "private key"):
            tok.app_jwt(config, now=NOW)


class InstallationTokenTest(Base):
    def test_the_exchange_posts_the_jwt_to_the_installation(self):
        self.assertEqual(self.minted(), TOKEN)
        request, timeout = self.requests[0]
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.full_url, "https://api.github.com/app/installations/456/access_tokens")
        self.assertTrue(request.get_header("Authorization").startswith("Bearer "))
        self.assertEqual(request.get_header("Accept"), "application/vnd.github+json")
        self.assertEqual(request.get_header("X-github-api-version"), "2022-11-28")
        self.assertEqual(json.loads(request.data), {"repositories": ["Endoxia"]})
        self.assertIsNotNone(timeout)

    def test_the_token_is_cached_private_and_reused_until_shortly_before_expiry(self):
        self.minted()
        self.assertEqual(os.stat(self.cache).st_mode & 0o777, 0o600)
        self.clock[0] += 3600 - tok.REFRESH_MARGIN_S - 1
        self.minted()
        self.assertEqual(len(self.requests), 1, "reused while it has more than the margin left")
        self.clock[0] += 2
        self.minted()
        self.assertEqual(len(self.requests), 2, "renewed inside the margin")

    def test_two_writers_never_share_a_partial_file(self):
        # Review finding: every process wrote `<cache>.partial`; a second os.replace of
        # the same name raised FileNotFoundError. Mutation: a fixed partial name fails.
        partials = []
        real = tok.os.replace
        tok.os.replace = lambda src, dst: (partials.append(src), real(src, dst))[1]
        try:
            self.minted()
            self.cache.unlink()
            self.minted()
        finally:
            tok.os.replace = real
        self.assertEqual(len(set(partials)), 2)

    def test_a_cache_of_another_installation_is_not_reused(self):
        self.minted()
        self.config = self.config._replace(installation_id="999")
        self.minted()
        self.assertEqual(len(self.requests), 2)


class CredentialHelperTest(Base):
    def credential(self, text):
        out = io.StringIO()
        tok.credential("get", io.StringIO(text), out, self.config, token=lambda: TOKEN)
        return out.getvalue()

    def test_github_https_gets_the_installation_token(self):
        out = self.credential("protocol=https\nhost=github.com\n\n")
        self.assertEqual(out, f"username=x-access-token\npassword={TOKEN}\n")

    def test_other_hosts_get_nothing(self):
        self.assertEqual(self.credential("protocol=https\nhost=gitlab.com\n\n"), "")

    def test_store_and_erase_do_nothing(self):
        out = io.StringIO()
        tok.credential("store", io.StringIO("protocol=https\nhost=github.com\n"), out, self.config,
                       token=lambda: TOKEN)
        self.assertEqual(out.getvalue(), "")


class RunTest(Base):
    """`run` executes one allowed command as the App: a branch push, a PR create or edit."""

    def planned(self, *argv, config="self"):
        return tok.plan(list(argv), self.config if config == "self" else config, token=lambda: TOKEN,
                        helper="/p/agent-github-token.py")

    def test_gh_gets_the_token_in_its_environment_only(self):
        argv, env = self.planned("gh", "pr", "edit", "12", "--body-file", "b.md")
        self.assertEqual(argv, ["gh", "pr", "edit", "12", "--body-file", "b.md"])
        self.assertEqual(env, {"GH_TOKEN": TOKEN})

    def test_a_pr_the_app_opens_asks_the_owner_for_review(self):
        argv, _env = self.planned("gh", "pr", "create", "--title", "t", "--body-file", "b.md")
        self.assertEqual(argv, ["gh", "pr", "create", "--title", "t", "--body-file", "b.md", "--reviewer", "mqlstam"])
        argv, _env = self.planned("gh", "pr", "create", "--title", "t", "--reviewer", "someone")
        self.assertEqual(argv.count("--reviewer"), 1)

    def test_git_push_uses_the_credential_helper_over_https(self):
        argv, env = self.planned("git", "push", "-u", "origin", "t3/feature")
        self.assertEqual(argv, ["git", "push", "--no-follow-tags", "-u", "origin", "t3/feature"])
        pairs = [(env[f"GIT_CONFIG_KEY_{i}"], env[f"GIT_CONFIG_VALUE_{i}"]) for i in range(int(env["GIT_CONFIG_COUNT"]))]
        helpers = [v for k, v in pairs if k == "credential.https://github.com.helper"]
        # An empty value first resets the user's own helpers (git-config(1), credential.helper).
        self.assertEqual(helpers, ["", "!python3 /p/agent-github-token.py credential"])
        self.assertIn(("url.https://github.com/.pushInsteadOf", "git@github.com:"), pairs)
        self.assertNotIn(TOKEN, json.dumps(env), "git asks the helper; the token is not in the environment")

    def test_releases_and_attachments_are_not_run_as_the_app(self):
        for argv in (("git", "push", "origin", "main"), ("git", "push", "origin", "HEAD:main"),
                     ("git", "push", "origin", "deploy-20261022"), ("git", "push", "--tags", "origin"),
                     ("git", "push", "origin", "refs/tags/x"), ("git", "push", "--mirror", "origin"),
                     ("git", "push", "--delete", "origin", "t3/x"), ("git", "push", "origin", ":t3/x"),
                     ("git", "push", "origin", "+t3/x"), ("git", "push", "--force", "origin", "t3/x"),
                     ("git", "push"), ("git", "push", "origin", "@"), ("git", "push", "origin", "t3/x:@"),
                     ("gh", "pr", "merge", "12"), ("gh", "api", "repos/o/r/pulls/1/merge"),
                     ("gh", "workflow", "run", "promote.yml"), ("gh", "pr", "create", "--attach", "./a.mp4"),
                     ("gh", "pr", "edit", "12", "--attach", "./a.mp4"), ("git", "-C", "/x", "push", "origin", "b"),
                     ("sh", "-c", "git push")):
            with self.assertRaises(tok.TokenError, msg=argv):
                self.planned(*argv)

    def test_without_an_app_the_command_runs_as_the_user(self):
        argv, env = self.planned("gh", "pr", "create", "--title", "t", config=None)
        self.assertEqual((argv, env), (["gh", "pr", "create", "--title", "t"], {}))
        with self.assertRaises(tok.TokenError):
            self.planned("gh", "pr", "merge", "12", config=None)

    def test_the_cli_never_prints_the_token(self):
        bindir = Path(self.tmp.name) / "bin"
        bindir.mkdir()
        fake = bindir / "gh"
        fake.write_text(f"#!{sys.executable}\nimport os, sys\nprint('gh ran with a token' if os.environ.get('GH_TOKEN') "
                        "else 'gh ran as the user')\n")
        fake.chmod(0o755)
        env = {**os.environ, "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}",
               tok.agent_app.CONFIG_ENV: str(Path(self.tmp.name) / "absent.json")}
        out = subprocess.run([sys.executable, str(SCRIPT), "run", "gh", "pr", "view", "12"], env=env,
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), "gh ran as the user")
        status = subprocess.run([sys.executable, str(SCRIPT), "status"], env=env, capture_output=True, text=True)
        self.assertIn("no agent App", status.stdout)


class Fixes1223Test(Base):
    """1.22.3: the wrapper's child and its openssl are bounded; its push carries no tag."""

    def fake_on_path(self, name, body):
        bindir = Path(self.tmp.name) / "bin"
        bindir.mkdir(exist_ok=True)
        fake = bindir / name
        fake.write_text(f"#!{sys.executable}\n{body}\n")
        fake.chmod(0o755)
        return {"PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}"}

    def test_a_hung_child_is_stopped_at_the_bound(self):
        env = self.fake_on_path("gh", "import time\ntime.sleep(20)")
        env[tok.agent_app.CONFIG_ENV] = str(Path(self.tmp.name) / "absent.json")
        start = time.monotonic()
        with unittest.mock.patch.dict(os.environ, env), \
                unittest.mock.patch.object(tok, "RUN_TIMEOUT_S", 1, create=True), \
                unittest.mock.patch("sys.stdout", io.StringIO()), \
                unittest.mock.patch("sys.stderr", io.StringIO()) as err:
            code = tok.main(["run", "gh", "pr", "view", "12"])
        self.assertLess(time.monotonic() - start, 10)
        self.assertEqual(code, 124)
        self.assertIn("did not finish within 1 s", err.getvalue())

    def cli(self, env, *argv, **kwargs):
        env = {**os.environ, **env, tok.agent_app.CONFIG_ENV: str(Path(self.tmp.name) / "absent.json")}
        return subprocess.Popen([sys.executable, str(SCRIPT), "run", *argv], env=env, **kwargs)

    def test_the_child_has_the_callers_stdin_stdout_and_exit(self):
        # `gh pr edit 12 --body-file -` reads the body from stdin; output passes as bytes.
        env = self.fake_on_path("gh", "import sys\nbody = sys.stdin.buffer.read()\n"
                                      "sys.stdout.buffer.write(b'got ' + body + b'\\xff')\n"
                                      "print('err', file=sys.stderr)\nsys.exit(3)")
        child = self.cli(env, "gh", "pr", "edit", "12", "--body-file", "-", stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        out, err = child.communicate(b"the body", timeout=30)
        self.assertEqual((child.returncode, out, err), (3, b"got the body\xff", b"err\n"))

    def pid_after(self, path, deadline=10):
        end = time.monotonic() + deadline
        while time.monotonic() < end:
            if path.exists() and path.read_text().strip():
                return int(path.read_text())
            time.sleep(0.05)
        self.fail("the child never started")

    @staticmethod
    def alive(pid):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        # A zombie still answers kill(0), and so does a task while its parent reaps it: it
        # then shows X ("Dead" in proc(5)) until its pid is freed. Read the state where the
        # system shows it.
        try:
            state = Path(f"/proc/{pid}/stat").read_text().split(") ", 1)[1]
        except OSError:  # it ended while being read, or there is no /proc
            return not sys.platform.startswith("linux")  # gone on Linux; no /proc elsewhere
        return state[:1] not in ("Z", "X")

    def gone(self, *pids):
        # One reading per pass decides, so no later reading can contradict the one that
        # ended the wait.
        end = time.monotonic() + 5
        while True:
            if not any(self.alive(p) for p in pids):
                return True
            if time.monotonic() >= end:
                return False
            time.sleep(0.05)

    def test_the_reading_that_ends_the_wait_decides_it(self):
        # The fault CI on bfca75d met: a reading says the child is dead, ending the wait, and
        # a later one says alive (a task being reaped shows X while kill(0) still finds it).
        readings = iter([False])
        with unittest.mock.patch.object(self, "alive", lambda pid: next(readings, True)):
            self.assertTrue(self.gone(os.getpid()), "a later reading overruled the one that ended the wait")

    @unittest.skipUnless(sys.platform.startswith("linux"), "the state is read from /proc")
    def test_a_zombie_is_gone_at_the_first_reading(self):
        # Green on bfca75d's helpers too (they already counted Z as dead): this holds the
        # zombie branch on a real zombie; the test above holds the fix.
        pid = os.fork()
        if pid == 0:
            os._exit(0)
        try:
            # A child that exits at once is a zombie within milliseconds; 10 s only bounds a
            # fork that went wrong.
            end = time.monotonic() + 10
            while not Path(f"/proc/{pid}/stat").read_text().split(") ", 1)[1].startswith("Z"):
                self.assertLess(time.monotonic(), end, "the child never became a zombie")
                time.sleep(0.01)
            self.assertFalse(self.alive(pid))
            start = time.monotonic()
            self.assertTrue(self.gone(pid))
            # One reading answers at once; 1 s is far above that and far below gone()'s 5 s wait.
            self.assertLess(time.monotonic() - start, 1)
        finally:
            os.waitpid(pid, 0)

    def hook_like(self, pids):
        """A fake gh that starts a grandchild (a hook, git's ssh) and waits on it."""
        return self.fake_on_path("gh", "import os, subprocess, sys, time\n"
                                       "g = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
                                       f"open({str(pids)!r}, 'w').write(f'{{os.getpid()}} {{g.pid}}')\n"
                                       "time.sleep(30)")

    def pids_after(self, path):
        end = time.monotonic() + 10
        while time.monotonic() < end:
            if path.exists() and len(path.read_text().split()) == 2:
                return [int(p) for p in path.read_text().split()]
            time.sleep(0.05)
        self.fail("the child never started")

    def test_a_cancelled_command_group_takes_the_whole_tree(self):
        # The Bash tool cancels a command by killing its process group: the wrapper's
        # child and what that child started are in it.
        pids = Path(self.tmp.name) / "pids"
        wrapper = self.cli(self.hook_like(pids), "gh", "pr", "view", "12", start_new_session=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        tree = self.pids_after(pids)
        os.killpg(wrapper.pid, signal.SIGKILL)
        wrapper.wait(timeout=10)
        self.assertTrue(self.gone(*tree), "a process the command started outlived its group's cancellation")

    def test_the_bound_ends_the_childs_whole_tree(self):
        pids = Path(self.tmp.name) / "pids"
        env = self.hook_like(pids)
        script = (f"import sys\nsys.path.insert(0, {str(SCRIPT.parent)!r})\nimport bounded\n"
                  "sys.exit(bounded.run_attached(['gh'], 2))\n")
        wrapper = subprocess.Popen([sys.executable, "-c", script], env={**os.environ, **env},
                                   stderr=subprocess.DEVNULL)
        tree = self.pids_after(pids)
        self.assertEqual(wrapper.wait(timeout=20), 124)
        self.assertTrue(self.gone(*tree), "a process the command started outlived the bound")

    @unittest.skipUnless(os.path.isdir("/proc/self"), "the tree is read from /proc where there is one")
    def test_the_bound_ends_the_tree_without_ps(self):
        # A minimal Linux has no `ps`: a grandchild (git's ssh) holding the caller's pipe
        # must still end at the bound, or the caller waits on it.
        pids = Path(self.tmp.name) / "pids"
        env = self.hook_like(pids)
        env["PATH"] = env["PATH"].split(os.pathsep)[0]  # the fake gh's directory only: no ps
        script = (f"import sys\nsys.path.insert(0, {str(SCRIPT.parent)!r})\nimport bounded\n"
                  "sys.exit(bounded.run_attached(['gh'], 1))\n")
        start = time.monotonic()
        wrapper = subprocess.Popen([sys.executable, "-c", script], env={**os.environ, **env},
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        wrapper.communicate(timeout=40)  # returns at EOF: when the last holder of the pipe is gone
        self.assertEqual(wrapper.returncode, 124)
        self.assertLess(time.monotonic() - start, 10, "a grandchild held the caller's pipe past the bound")

    def test_a_prompt_killed_at_the_bound_leaves_the_terminal_as_it_was(self):
        import fcntl
        import pty
        import termios
        env = self.fake_on_path("gh", "import os, termios, time\nfd = os.open('/dev/tty', os.O_RDWR)\n"
                                      "a = termios.tcgetattr(fd)\na[3] &= ~termios.ECHO\n"
                                      "termios.tcsetattr(fd, termios.TCSANOW, a)\ntime.sleep(30)")
        leader, follower = pty.openpty()

        def take_terminal():
            os.setsid()
            fcntl.ioctl(follower, termios.TIOCSCTTY, 0)

        script = (f"import sys\nsys.path.insert(0, {str(SCRIPT.parent)!r})\nimport bounded\n"
                  "sys.exit(bounded.run_attached(['gh'], 2))\n")
        wrapper = subprocess.Popen([sys.executable, "-c", script], env={**os.environ, **env}, stdin=follower,
                                   stdout=follower, stderr=follower, preexec_fn=take_terminal)
        # A terminal is read, as a real one is: on macOS an exiting session leader waits
        # while what it wrote sits unread in the pty.
        drain = threading.Thread(target=self.read_until_closed, args=(leader,), daemon=True)
        drain.start()
        try:
            self.assertEqual(wrapper.wait(timeout=20), 124)
            # Asked of the leader end: once the session leader has gone, macOS answers
            # ENOTTY on the follower.
            self.assertTrue(termios.tcgetattr(leader)[3] & termios.ECHO, "echo was left off")
        finally:
            os.close(follower)
            os.close(leader)
            drain.join(timeout=5)

    @staticmethod
    def read_until_closed(fd):
        with contextlib.suppress(OSError):
            while os.read(fd, 4096):
                pass

    def test_a_background_job_at_the_bound_is_not_stopped_by_its_terminal(self):
        import fcntl
        import pty
        import termios
        env = self.fake_on_path("gh", "import time\ntime.sleep(30)")
        inner = (f"import sys\nsys.path.insert(0, {str(SCRIPT.parent)!r})\nimport bounded\n"
                 "sys.exit(bounded.run_attached(['gh'], 1))\n")
        # The session leader keeps the terminal's foreground; the wrapper runs as a
        # background job (`… &` in a shell).
        leader_script = ("import os, subprocess, sys\n"
                         f"job = subprocess.Popen([sys.executable, '-c', {inner!r}], preexec_fn=lambda: os.setpgid(0, 0))\n"
                         "try:\n    print(job.wait(timeout=15), flush=True)\n"
                         "except subprocess.TimeoutExpired:\n    job.kill()\n    print('stopped', flush=True)\n")
        leader, follower = pty.openpty()

        def take_terminal():
            os.setsid()
            fcntl.ioctl(follower, termios.TIOCSCTTY, 0)

        result = Path(self.tmp.name) / "result"
        with open(result, "w") as out:
            shell = subprocess.Popen([sys.executable, "-c", leader_script], env={**os.environ, **env},
                                     stdin=follower, stdout=out, stderr=subprocess.DEVNULL,
                                     preexec_fn=take_terminal)
            try:
                shell.wait(timeout=30)
            finally:
                os.close(follower)
                os.close(leader)
        self.assertEqual(result.read_text().strip(), "124")

    @unittest.skipUnless(sys.platform.startswith("linux"), "PR_SET_PDEATHSIG is Linux's")
    def test_on_linux_a_wrapper_killed_alone_takes_its_child(self):
        pids = Path(self.tmp.name) / "pids"
        for sig in (signal.SIGTERM, signal.SIGKILL):
            pids.unlink(missing_ok=True)
            wrapper = self.cli(self.hook_like(pids), "gh", "pr", "view", "12", stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
            child, _grandchild = self.pids_after(pids)
            wrapper.send_signal(sig)
            wrapper.wait(timeout=10)
            self.assertTrue(self.gone(child), f"the child outlived a {sig.name} of the wrapper alone")

    @unittest.skipUnless(sys.platform.startswith("linux"), "PR_SET_PDEATHSIG is Linux's")
    def test_a_child_whose_parent_died_before_the_death_signal_never_runs(self):
        root = Path(self.tmp.name)
        pidfile, ran = root / "child.pid", root / "ran"
        script = (f"import os, sys, time\nsys.path.insert(0, {str(SCRIPT.parent)!r})\n"
                  "import bounded\nreal = bounded._tie_to\n"
                  "def slow(*args):\n"
                  f"    open({str(pidfile)!r}, 'w').write(str(os.getpid()))\n    time.sleep(1)\n"
                  "    real(*args)\n"
                  "bounded._tie_to = slow\n"
                  f"bounded.run_attached(['touch', {str(ran)!r}], 60)\n")
        wrapper = subprocess.Popen([sys.executable, "-c", script])
        pid = self.pid_after(pidfile)
        wrapper.kill()
        wrapper.wait(timeout=10)
        self.gone(pid)
        self.assertFalse(ran.exists(), "the command ran after its wrapper was killed")

    def test_ctrl_c_at_a_terminal_reaches_the_child_and_the_callers_handling(self):
        # A terminal sends Ctrl-C to its foreground process group.
        root = Path(self.tmp.name)
        pidfile = root / "child.pid"
        script = (f"import sys\nsys.path.insert(0, {str(SCRIPT.parent)!r})\nimport bounded\n"
                  "try:\n"
                  f"    bounded.run_attached([sys.executable, '-c', \"import os, time; open({str(pidfile)!r}, 'w')"
                  ".write(str(os.getpid())); time.sleep(30)\"], 60)\n"
                  "except KeyboardInterrupt:\n    print('caught', flush=True)\n"
                  "finally:\n    print('finally', flush=True)\n")
        caller = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE, text=True,
                                  start_new_session=True)
        pid = self.pid_after(pidfile)
        os.killpg(caller.pid, signal.SIGINT)
        out, _ = caller.communicate(timeout=20)
        self.assertEqual((caller.returncode, out), (0, "caught\nfinally\n"))
        self.assertTrue(self.gone(pid), "the child outlived the Ctrl-C")

    def test_the_child_keeps_the_callers_terminal(self):
        # git's SSH passphrase prompt opens /dev/tty: the child must still have it.
        import pty
        import termios
        import fcntl
        root = Path(self.tmp.name)
        marker = root / "tty"
        env = self.fake_on_path("gh", "try:\n    open('/dev/tty', 'w').close()\n    r = 'tty'\n"
                                      "except OSError as e:\n    r = f'no tty: {e}'\n"
                                      f"open({str(marker)!r}, 'w').write(r)")
        env[tok.agent_app.CONFIG_ENV] = str(root / "absent.json")
        leader, follower = pty.openpty()

        def take_terminal():
            os.setsid()
            fcntl.ioctl(follower, termios.TIOCSCTTY, 0)

        wrapper = subprocess.Popen([sys.executable, str(SCRIPT), "run", "gh", "pr", "view", "12"],
                                   env={**os.environ, **env}, stdin=follower, stdout=follower, stderr=follower,
                                   preexec_fn=take_terminal)
        try:
            self.assertEqual(wrapper.wait(timeout=20), 0)
        finally:
            os.close(follower)
            os.close(leader)
        self.assertEqual(marker.read_text(), "tty")

    def test_the_freeze_reads_the_tree_until_nothing_new_is_born(self):
        # A tree that gains a generation on each of three reads: every one is signalled.
        import bounded
        reads = iter([[100], [100, 101], [100, 101, 102], [100, 101, 102]])
        sent = []
        child = unittest.mock.Mock(pid=100)
        with unittest.mock.patch.object(bounded, "_tree", lambda root: next(reads)), \
                unittest.mock.patch.object(bounded.os, "kill", lambda pid, sig: sent.append((pid, sig))):
            bounded._signal_tree(child, signal.SIGKILL)
        self.assertEqual(sorted(p for p, sig in sent if sig == signal.SIGKILL), [100, 101, 102])

    def test_a_hung_openssl_is_stopped_at_its_bound(self):
        env = self.fake_on_path("openssl", "import time\ntime.sleep(20)")
        start = time.monotonic()
        with unittest.mock.patch.dict(os.environ, env), \
                unittest.mock.patch.object(tok, "OPENSSL_TIMEOUT_S", 1, create=True):
            with self.assertRaises(tok.TokenError):
                tok.app_jwt(self.config, NOW)
        self.assertLess(time.monotonic() - start, 10)

    def test_the_signature_never_passes_through_a_file(self):
        """The App's signature is what a token is minted from: openssl hands it over a pipe.
        The stand-in answers only when its stdin and stdout are pipes; a temporary file there,
        even an unlinked one, is refused."""
        env = self.fake_on_path("openssl", "\n".join((
            "import os, stat, sys",
            "if not all(stat.S_ISFIFO(os.fstat(fd).st_mode) for fd in (0, 1)):",
            "    sys.exit('not a pipe')",
            "sys.stdin.buffer.read()",
            "sys.stdout.buffer.write(b'signature')")))
        with unittest.mock.patch.dict(os.environ, env):
            jwt = tok.app_jwt(self.config, NOW)
        self.assertEqual(jwt.rsplit(".", 1)[1], tok._b64(b"signature"))

    def test_a_branch_push_carries_no_tag_under_push_follow_tags(self):
        root = Path(self.tmp.name)
        remote, work = root / "remote.git", root / "work"
        git = lambda *a, cwd=work: subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True)  # noqa: E731
        subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
        subprocess.run(["git", "init", "-q", "-b", "t3/feature", str(work)], check=True)
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "c")
        git("-c", "user.name=t", "-c", "user.email=t@t", "tag", "-a", "deploy-20261213", "-m", "t")
        git("config", "push.followTags", "true")
        git("remote", "add", "origin", str(remote))
        env = {**os.environ, tok.agent_app.CONFIG_ENV: str(root / "absent.json")}
        out = subprocess.run([sys.executable, str(SCRIPT), "run", "git", "push", "-q", "origin", "t3/feature"],
                             cwd=work, env=env, capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        refs = subprocess.run(["git", "for-each-ref", "--format=%(refname)"], cwd=remote, check=True,
                              capture_output=True, text=True).stdout.split()
        self.assertEqual(refs, ["refs/heads/t3/feature"])


if __name__ == "__main__":
    unittest.main()
