"""One call at a time in a clone (INTERFACE.md section 1): the lock `publish`, `withdraw`,
`review-start` and `review-end` hold for their whole run, what a second command of the clone
answers while it is held, and the interleavings of the d509ae0e read (findings 1, 2, 3
and 7) that it cuts."""
from __future__ import annotations

import fcntl
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import test_verify_recovery as recovery
from logic_only import logic_only
from test_verify_publish import SCRIPTS, _FakeHTTPResponse, _run_world, vs, vv
from world import commit, tree

# A process of the test's own that takes the lock as a command would and keeps it until it
# is killed: argv is the scripts directory, the common git directory and the command.
HOLDER = (
    "import sys\n"
    "from pathlib import Path\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "import verify_verdict\n"
    "lock = verify_verdict.clone_lock(Path(sys.argv[2]), sys.argv[3])\n"
    "print(lock.__enter__() or 'held', flush=True)\n"
    "sys.stdin.read()\n"
)


def _reviewed(w):
    x = w.change(w.base, "X", {"x": "x"})
    w.review(x)
    w.send(x)
    w.server.add_pull(x)
    return x


class LockTest(unittest.TestCase):
    def _hold(self, w, command):
        """The lock of w.dev's clone, held by a process this test starts, until it is killed."""
        holder = subprocess.Popen(
            [sys.executable, "-c", HOLDER, str(SCRIPTS), str(vv.GitPort.common_git_dir(str(w.dev))), command],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(holder.stdin.close)
        self.addCleanup(holder.stdout.close)
        self.addCleanup(lambda: holder.poll() is not None or (holder.kill(), holder.wait()))
        self.assertEqual(holder.stdout.readline().strip(), "held")
        return holder

    def test_a_killed_holder_leaves_the_lock_to_the_next_call(self):
        """The kernel drops the lock with its process: a holder killed with SIGKILL leaves its
        file behind, and the next `publish` takes the lock and publishes."""

        def run(w):
            x = _reviewed(w)
            holder = self._hold(w, f"withdraw {x}")
            busy = vs.publish(str(w.dev), x, w.server, machine="desktop")
            self.assertEqual(busy["outcome"], "busy", busy)
            self.assertIn(f"pid {holder.pid}, `withdraw {x}`, since ", busy["reason"])
            holder.send_signal(signal.SIGKILL)
            self.assertEqual(holder.wait(timeout=30), -signal.SIGKILL)
            self.assertTrue((vv.GitPort.common_git_dir(str(w.dev)) / "verify-verdict.lock").exists())
            self.assertEqual(vs.publish(str(w.dev), x, w.server, machine="desktop")["outcome"], "published")

        _run_world(run)

    def test_a_label_removed_while_held_lets_no_second_holder_in(self):
        """The lock is the common git directory, not a file in it: `verify-verdict.lock`
        removed while held (by hand, a cleanup script, a restore of the git directory) leaves
        the next call `busy`, the holder unknown, having asked the server nothing; once the
        holder has ended, the call runs."""

        def run(w):
            x = _reviewed(w)
            holder = self._hold(w, f"withdraw {x}")
            (vv.GitPort.common_git_dir(str(w.dev)) / "verify-verdict.lock").unlink()
            asked = len(w.server.requests)
            busy = vs.publish(str(w.dev), x, w.server, machine="desktop")
            self.assertEqual(busy["outcome"], "busy", busy)
            self.assertIn("holder unknown", busy["reason"])
            self.assertEqual(len(w.server.requests), asked)
            holder.stdin.close()
            self.assertEqual(holder.wait(timeout=30), 0)
            self.assertEqual(vs.publish(str(w.dev), x, w.server, machine="desktop")["outcome"], "published")

        _run_world(run)

    def _foreign_lock(self, w):
        """The lock of w.dev's clone, taken by a tool other than the plugin, which writes no
        label; it holds until the test ends."""
        fd = os.open(vv.GitPort.common_git_dir(str(w.dev)), os.O_RDONLY)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_a_lock_another_tool_takes_after_a_call_names_no_ended_call(self):
        """A call empties its label before it lets the lock go: once `publish` has ended, a
        lock another tool takes on the common git directory makes the next call `busy`, the
        holder unknown, never the call that ended (the read of 65a2f3b, F5)."""

        def run(w):
            x = _reviewed(w)
            self.assertEqual(vs.publish(str(w.dev), x, w.server, machine="desktop")["outcome"], "published")
            self.assertEqual((vv.GitPort.common_git_dir(str(w.dev)) / "verify-verdict.lock").read_text(), "")
            self._foreign_lock(w)
            asked = len(w.server.requests)
            busy = vs.withdraw(str(w.dev), x, "bad review", w.server, machine="desktop")
            self.assertEqual(busy["outcome"], "busy", busy)
            self.assertIn("holder unknown", busy["reason"])
            self.assertEqual(len(w.server.requests), asked)

        _run_world(run)

    def test_a_killed_holders_label_names_no_holder(self):
        """A holder killed with SIGKILL empties nothing: its label still names it. While
        another tool holds the lock, `busy` reads that the named process has ended and names
        the holder as unknown (the read of 65a2f3b, F5)."""

        def run(w):
            x = _reviewed(w)
            holder = self._hold(w, f"withdraw {x}")
            holder.send_signal(signal.SIGKILL)
            self.assertEqual(holder.wait(timeout=30), -signal.SIGKILL)
            label = vv.GitPort.common_git_dir(str(w.dev)) / "verify-verdict.lock"
            self.assertEqual(json.loads(label.read_text())["pid"], holder.pid)
            self._foreign_lock(w)
            busy = vs.publish(str(w.dev), x, w.server, machine="desktop")
            self.assertEqual(busy["outcome"], "busy", busy)
            self.assertIn("holder unknown", busy["reason"])
            self.assertNotIn(f"pid {holder.pid}", busy["reason"])

        _run_world(run)

    def test_a_second_call_answers_busy_at_once_naming_the_holder(self):
        """A `withdraw` started from another thread of the same process while `publish` waits
        inside a request answers `busy` without waiting (a call that waited would never end
        while the other holds the lock), naming the holder's pid, command and start time and
        the next step, having read, posted and written nothing."""

        def run(w):
            x = _reviewed(w)
            common = vv.GitPort.common_git_dir(str(w.dev))
            seen = {}

            def second():
                before = (len(w.server.requests), w.snapshot(w.dev))
                seen["answer"] = vs.withdraw(str(w.dev), x, "bad review", w.server, machine="desktop")
                seen["untouched"] = before == (len(w.server.requests), w.snapshot(w.dev))

            def during():
                thread = threading.Thread(target=second, daemon=True)
                thread.start()
                thread.join(60)
                seen["ended"] = not thread.is_alive()

            w.server.hold(2, during)
            self.assertEqual(vs.publish(str(w.dev), x, w.server, machine="desktop")["outcome"], "published")
            self.assertTrue(seen["ended"])
            answer = seen["answer"]
            self.assertEqual((answer["outcome"], answer["marked"], answer["failed"]), ("busy", [], []), answer)
            self.assertRegex(answer["reason"], rf"pid {os.getpid()}, `publish {x}`, since \d{{4}}-\d\d-\d\dT")
            self.assertIn("run the same command again when that one has ended", answer["reason"])
            self.assertTrue(seen["untouched"])
            self.assertTrue(common.joinpath("verify-verdict.lock").exists())
            # Run again once `publish` has ended, it withdraws.
            self.assertEqual(vs.withdraw(str(w.dev), x, "bad review", w.server, machine="desktop")["outcome"],
                             "withdrawn")

        _run_world(run)

    def test_every_command_that_writes_answers_busy(self):
        """The command lines: `publish` and `withdraw` exit 9, `review-start` and `review-end`
        too, each naming the holder and the clone's standing hold, and none writes a review."""

        def run(w):
            x = _reviewed(w)
            u = w.change(w.base, "U", {"u": "u"})
            w.send(u)
            w.server.arm("statuses", 1)
            w.withdraw(u)  # stops: its hold stands
            self.assertIn(u, w.holds(w.dev))
            holder = self._hold(w, f"publish {x}")
            named = f"pid {holder.pid}, `publish {x}`, since "
            code, lines = vv.publish_cli(str(w.dev), x, server=w.server, machine="desktop")
            self.assertEqual(code, 9)
            self.assertTrue(any(named in line for line in lines), lines)
            code, lines = vv.withdraw_cli(str(w.dev), x, "bad review", server=w.server, machine="desktop")
            self.assertEqual(code, 9)
            self.assertTrue(any(named in line for line in lines), lines)
            reviews = vv.GitPort.common_git_dir(str(w.dev)) / "verify-reviews"
            before = sorted(p.name for p in reviews.iterdir())
            for args in (["review-start", "--full"], ["review-end", "0123456789abcdef", "READY", "--reviewer", "native", "--read-list", "none"]):
                with self.subTest(command=args[0]):
                    done = subprocess.run([sys.executable, str(SCRIPTS / "verify-state.py"), *args], cwd=w.dev,
                                          capture_output=True, text=True, timeout=60)
                    self.assertEqual(done.returncode, 9, done.stdout + done.stderr)
                    self.assertIn(f"busy: another command holds this clone's lock: {named}", done.stdout)
                    self.assertIn(f"hold: the withdrawal of {u} is not complete", done.stdout)
            self.assertEqual(sorted(p.name for p in reviews.iterdir()), before)

        _run_world(run)


class GitWritesUnderTheLockTest(unittest.TestCase):
    """The lock on the common git directory is the plugin's alone: git takes none (its locks
    are `.lock` files made by exclusive create), so git's own writes in the clone run to
    their end while a call holds it, and the next call takes it at once when they have."""

    def test_commit_fetch_gc_and_worktree_add_run_while_the_lock_is_held(self):
        with tempfile.TemporaryDirectory(prefix="lock-git-", dir="/tmp") as root:
            env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                   "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                   "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}

            def git(cwd, *args):
                # A git that waited on the lock would never end: the bound turns that into a failure.
                subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True, timeout=60)

            clone, remote = Path(root, "clone"), Path(root, "remote.git")
            git(root, "init", "-q", "-b", "main", str(clone))
            Path(clone, "a").write_text("a\n")
            git(clone, "add", "a")
            git(clone, "commit", "-q", "-m", "first")
            git(root, "clone", "-q", "--bare", str(clone), str(remote))
            git(clone, "remote", "add", "origin", str(remote))
            common = vv.GitPort.common_git_dir(str(clone))
            with vv.clone_lock(common, "publish HEAD") as busy:
                self.assertIsNone(busy)
                Path(clone, "b").write_text("b\n")
                git(clone, "add", "b")
                git(clone, "commit", "-q", "-m", "second")
                git(clone, "fetch", "-q", "origin")
                git(clone, "gc", "-q")
                git(clone, "worktree", "add", "-q", str(Path(root, "linked")), "-b", "linked")
            self.assertTrue(Path(root, "linked", "b").is_file())
            with vv.clone_lock(common, "withdraw HEAD") as busy:
                self.assertIsNone(busy)


class ReviewStartAsksOriginBeforeTheLockTest(unittest.TestCase):
    """`review-start` asks origin for main before it takes the clone's lock: while an origin
    that does not answer keeps it waiting, the lanes sharing the clone still get the lock."""

    def test_the_lock_is_free_while_origin_keeps_review_start_waiting(self):
        with tempfile.TemporaryDirectory(prefix="lock-origin-", dir="/tmp") as root:
            env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                   "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                   "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}

            def git(cwd, *args):
                subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True, timeout=60)

            clone, remote = Path(root, "clone"), Path(root, "remote.git")
            git(root, "init", "-q", "-b", "main", str(clone))
            Path(clone, "a").write_text("a\n")
            git(clone, "add", "a")
            git(clone, "commit", "-q", "-m", "first")
            git(root, "clone", "-q", "--bare", str(clone), str(remote))
            git(clone, "remote", "add", "origin", str(remote))
            git(clone, "switch", "-q", "-c", "lane")
            Path(clone, "b").write_text("b\n")
            git(clone, "add", "b")
            git(clone, "commit", "-q", "-m", "second")
            asked, answer = Path(root, "asked"), Path(root, "answer")
            slow = Path(root, "slow-upload-pack")
            # Origin answers only once the test says so; 50 s ends it below ls-remote's own 60.
            slow.write_text(f"#!/bin/sh\n: > {asked}\ni=0\n"
                            f"while [ ! -e {answer} ] && [ $i -lt 500 ]; do sleep 0.1; i=$((i+1)); done\n"
                            'exec git-upload-pack "$@"\n')
            slow.chmod(0o755)
            git(clone, "config", "remote.origin.uploadpack", str(slow))
            started = subprocess.Popen(
                [sys.executable, str(SCRIPTS / "verify-state.py"), "review-start", "--full"],
                cwd=clone, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            try:
                deadline = time.monotonic() + 40
                while not asked.exists() and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertTrue(asked.exists(), "review-start never asked origin")
                with vv.clone_lock(vv.GitPort.common_git_dir(str(clone)), "publish HEAD") as busy:
                    self.assertIsNone(busy)
                self.assertIsNone(started.poll())
            finally:
                answer.touch()
                out, _ = started.communicate(timeout=120)
            self.assertEqual(started.returncode, 0, out)
            self.assertIn("(full)", out)


class CommandLineBeforeTheLockTest(unittest.TestCase):
    """The command lines ask GitHub nothing, a token included, before the lock is theirs
    (INTERFACE.md section 2): with a verdict App configured, one that finds the clone's lock
    taken answers `busy` having minted no token."""

    def test_a_busy_command_line_sends_no_request(self):
        with tempfile.TemporaryDirectory(prefix="lock-cli-", dir="/tmp") as root:
            key = Path(root, "verdict.pem")
            subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048",
                            "-out", str(key)], check=True, capture_output=True, timeout=60)
            key.chmod(0o600)
            config = Path(root, "verdict-app.json")
            config.write_text(json.dumps({"clientId": "Iv23verdict", "installationId": 999,
                                          "privateKeyPath": str(key), "repositories": ["o/r"]}))
            config.chmod(0o600)
            env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                   "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                   "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
            clone = Path(root, "clone")
            for args in (["init", "-q", "-b", "main", str(clone)],
                         ["-C", str(clone), "commit", "-q", "--allow-empty", "-m", "first"],
                         ["-C", str(clone), "remote", "add", "origin", "https://github.com/o/r.git"]):
                subprocess.run(["git", *args], env=env, check=True, capture_output=True, timeout=60)
            sent = []

            def urlopen(req, timeout=30):
                sent.append(req.full_url)
                if req.full_url.endswith("/access_tokens"):
                    return _FakeHTTPResponse({"token": "ghs_test_only", "expires_at": "2099-01-01T00:00:00Z"})
                if req.full_url.endswith("/app"):
                    return _FakeHTTPResponse({"slug": "endoxia-verdict"})
                raise AssertionError(f"a request beyond the token: {req.full_url}")

            with vv.clone_lock(vv.GitPort.common_git_dir(str(clone)), "publish HEAD") as busy:
                self.assertIsNone(busy)
                publish = vv.publish_cli(str(clone), "HEAD", machine="desktop", verdict_app_path=str(config),
                                         urlopen=urlopen)
                withdraw = vv.withdraw_cli(str(clone), "HEAD", "bad review", machine="desktop",
                                           verdict_app_path=str(config), urlopen=urlopen)
            self.assertEqual((publish[0], withdraw[0]), (9, 9), (publish, withdraw))
            self.assertEqual(sent, [])


class CutInterleavingTest(unittest.TestCase):
    """Findings 1, 2, 3 and 7 of the d509ae0e read: a second command of the same clone ran
    between two requests of the first. Started before a request of the first, it now answers
    `busy` (World judges it: nothing read, posted or written, the holder named); run again
    once the first has ended, the two end as one after the other, which World judges too.
    Here it is started before the first request, the sample every system runs;
    `CutAtEveryRequestTest` starts it before each of the others."""

    def requests(self, setting, first):
        """The requests of the first command the second is started before."""
        return [1]

    def interleave(self, setting, first, second, end):
        for index in self.requests(setting, first):
            def run(w):
                state = setting(w)
                answers = []
                w.server.hold(index, lambda: answers.append(w.whole(lambda: second(w, state))))
                first(w, state)
                self.assertEqual([a["outcome"] for a in answers], ["busy"])
                second(w, state)
                end(w, state)

            with self.subTest(request=index):
                w = _run_world(run)
                self.assertFalse(w.problems, w.problems)
                self.assertEqual(w.busy_answers, 1)

    twin_merge = recovery.MissingCommit.twin_merge
    stop = recovery.Observation.stop

    def test_finding_1_a_first_hold_during_publish(self):
        """Publish G on a branch, remove W and publish G again while `withdraw U` stops and
        holds the clone's reviews: the hold comes after, and the next `publish G` is held."""

        def setting(w):
            work, x, b, g = self.twin_merge(w)
            w.publish(g, pull=False)
            w.remove_object(w.dev, work)
            u = w.change(b, "U", {"u": "u"})
            w.send(u)
            return g, u

        def stop_u(w, state):
            w.server.arm("statuses", 1)
            return w.withdraw(state[1])

        def end(w, state):
            self.assertTrue(w.holds(w.dev))
            self.assertEqual(w.publish(state[0], pull=False)["outcome"], "held")
            self.assertEqual(w.server.verdict(state[0]), "pending")

        self.interleave(setting, lambda w, s: w.publish(s[0], pull=False), stop_u, end)

    def test_finding_2_a_hold_released_or_a_mark_made_during_publish(self):
        """With U's hold standing, `publish G` (held: the hold's `pending`) runs while `withdraw
        U` runs whole (the hold is released) or `withdraw X` marks G's only review: after both,
        G is green again where the hold went; where its review was withdrawn, `publish`
        answers `withdrawn` and the `pending` stands, there being no `success` to correct."""
        for other in ("complete U", "withdraw X"):
            def setting(w):
                work, x, b, g = self.twin_merge(w)
                w.publish(g, pull=False)
                u = self.stop(w, b)
                return g, u, x

            def second(w, state):
                return w.withdraw(state[1] if other == "complete U" else state[2])

            def end(w, state):
                answer = w.publish(state[0], pull=False)
                if other == "complete U":
                    self.assertEqual((answer["outcome"], w.server.verdict(state[0])), ("published", "success"))
                else:
                    self.assertEqual((answer["outcome"], w.server.verdict(state[0])), ("withdrawn", "pending"))

            with self.subTest(other=other):
                self.interleave(setting, lambda w, s: w.publish(s[0], pull=False), second, end)

    def test_finding_3_a_hold_released_during_another_withdrawal(self):
        """G open under U's hold, a success with no URL above its own: `withdraw V` runs while
        `withdraw U` completes. After both, the hold is gone and G, which V's withdrawal put
        on the hold's `pending`, is listed to publish again, and one `publish` makes it green."""

        def setting(w):
            work, x, b, g = self.twin_merge(w)
            w.publish(g, pull=False)
            u = self.stop(w, b)
            w.server.add_pull(g)
            w.server.put(g, "success", "no pointer")
            v = w.change(b, "V", {"v": "v"})
            w.send(v)
            return g, u, v

        def end(w, state):
            self.assertFalse(w.holds(w.dev))
            self.assertEqual(w.publish(state[0], pull=False)["outcome"], "published")

        def second(w, state):
            answer = w.withdraw(state[1])
            if answer["outcome"] != "busy":
                self.assertEqual((answer["outcome"], answer["republish"]), ("withdrawn", [state[0]]), answer)
            return answer

        self.interleave(setting, lambda w, s: w.withdraw(s[2]), second, end)

    def test_finding_7_a_review_withdrawn_during_publish(self):
        """U's hold lists X's review; H, G's tree on B, is reviewed after it and G published on
        it; then W is lost. `publish G` again runs while `withdraw H` is started: that answers
        busy and, run after, leaves G's cover to the held way through W, which the clone
        cannot walk: the next `publish G` is the hold's, naming U. (An object lost inside a
        call is no command and no lock's: the suite's `alternative` cases hold it.)"""

        def setting(w):
            work, x, b, g = self.twin_merge(w)
            u = self.stop(w, b)
            h = commit(w.dev, "H", tree(w.dev, g), b)
            w.review(h)
            w.publish(h, pull=False)
            w.publish(g, pull=False)
            w.remove_object(w.dev, work)
            return g, u, h

        def second(w, state):
            return w.withdraw(state[2])

        def end(w, state):
            answer = w.publish(state[0], pull=False)
            self.assertEqual(answer["outcome"], "held", answer)
            self.assertIn(state[1][:12], w.server.newest(state[0])["description"])

        self.interleave(setting, lambda w, s: w.publish(s[0], pull=False), second, end)


@logic_only("once the lock has answered busy, which request it cut before changes only what the rule then judges")
class CutAtEveryRequestTest(CutInterleavingTest):
    """The same four findings, the second command started before each request of the first
    after its first."""

    def requests(self, setting, first):
        counted = {}

        def count(w):
            state = setting(w)
            asked = len(w.server.requests)
            first(w, state)
            counted["requests"] = len(w.server.requests) - asked

        _run_world(count)
        self.assertGreater(counted["requests"], 2)
        return range(2, counted["requests"] + 1)


if __name__ == "__main__":
    unittest.main()
