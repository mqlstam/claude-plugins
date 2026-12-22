"""origin-commit.py, and two lanes landing at the same moment on one shared clone.

The failure: every worktree of a clone shares its refs, and the landing texts told each lane
to `git fetch origin` and merge `refs/remotes/origin/<base>`. A fetch moves every `origin/*`
ref by compare-and-swap, so a lane whose fetch runs while another lane's moves the same ref
fails ("incorrect old value provided", "cannot lock ref"), and what a lane merged was whatever
the last fetch of any lane left. With `origin-commit.py` each lane asks origin for the commit,
fetches it by id with no destination, and merges that id: no shared ref moves.
"""
from __future__ import annotations

import os
import shlex
import signal
import subprocess
import sys
import tempfile
import textwrap
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "origin-commit.py"
SKILLS = HERE.parent.parent / "skills"

# Other lanes' branches at origin, which they push to and every lane's fetch moves.
OTHER_BRANCHES = 25
# Landings of the two lanes in the proof: at the rate the race was seen on the worker (about a
# third of the rounds failed one lane), 12 rounds fail the old text with near certainty, and
# the control below stops at its first failure anyway.
ROUNDS = 12
# The control rounds today's text may take before the busy clone shows the race at least once.
CONTROL_ROUNDS = 200
# A git call in a lane: local, or one fetch from a local bare repository.
GIT_TIMEOUT_S = 60


def git(cwd, *args, check=True):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, LC_ALL="C")
    res = subprocess.run(["git", "-c", "user.email=t@example.org", "-c", "user.name=t", "-c", "commit.gpgsign=false",
                          *args], cwd=cwd, capture_output=True, text=True, env=env, timeout=GIT_TIMEOUT_S)
    if check and res.returncode != 0:
        raise AssertionError(f"git {' '.join(args)}: {res.stderr}")
    return res


def origin_commit(cwd, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd, capture_output=True, text=True, env=env,
                          timeout=GIT_TIMEOUT_S * 2)


def refs(cwd):
    return git(cwd, "for-each-ref", "--format=%(refname) %(objectname)").stdout


class World:
    """A bare origin whose default branch is `trunk`, a clone, and worktrees of it (lanes)."""

    def __init__(self, root: Path):
        self.root = root
        self.origin = root / "origin.git"
        git(root, "init", "-q", "--bare", "-b", "trunk", str(self.origin))
        self.seed = root / "seed"
        git(root, "clone", "-q", str(self.origin), str(self.seed))
        git(self.seed, "checkout", "-q", "-b", "trunk")
        (self.seed / "base.txt").write_text("base\n")
        git(self.seed, "add", "base.txt")
        git(self.seed, "commit", "-q", "-m", "chore: base")
        git(self.seed, "push", "-q", "origin", "trunk")
        for i in range(OTHER_BRANCHES):
            git(self.seed, "push", "-q", "origin", f"HEAD:refs/heads/lane-{i}")
        self.clone = root / "clone"
        git(root, "clone", "-q", str(self.origin), str(self.clone))

    def lane(self, name: str, file: str) -> Path:
        path = self.root / name
        git(self.clone, "worktree", "add", "-q", "-b", name, str(path), "origin/trunk")
        (path / file).write_text(f"{name}\n")
        git(path, "add", file)
        git(path, "commit", "-q", "-m", f"feat: {name}")
        return path

    def trunk_moves(self, n: int):
        (self.seed / "trunk.txt").write_text(f"{n}\n")
        git(self.seed, "add", "trunk.txt")
        git(self.seed, "commit", "-q", "-m", f"feat: trunk {n}")
        git(self.seed, "push", "-q", "origin", "trunk")
        return git(self.seed, "rev-parse", "HEAD").stdout.strip()


class BusyMachine:
    """What the other lanes on the machine do while two lanes land: push to their branches at
    origin, and fetch into the shared clone (one more worktree), each in a loop of its own
    process group, ended with it."""

    def __init__(self, world: World):
        busy = world.lane("busy", "busy.txt")
        others = world.root / "others"
        git(world.root, "clone", "-q", str(world.origin), str(others))
        pusher = textwrap.dedent(f"""\
            cd {shlex.quote(str(others))}
            while :; do
              for i in $(seq 0 {OTHER_BRANCHES - 1}); do
                git commit -q --allow-empty -m "chore: other lane"
                git push -q -f origin HEAD:refs/heads/lane-$i 2>/dev/null
              done
            done""")
        fetcher = f"cd {shlex.quote(str(busy))}\nwhile :; do git fetch -q origin 2>/dev/null; done"
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.org",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.org")
        self.procs = [subprocess.Popen(["bash", "-c", script], start_new_session=True, env=env,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                      for script in (pusher, fetcher)]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        for proc in self.procs:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()


def land_as_today(lane: Path) -> str | None:
    """Ship step 1 as 1.24.2 wrote it, followed literally: None, or why it failed."""
    fetched = git(lane, "fetch", "origin", check=False)
    if fetched.returncode != 0:
        return fetched.stderr.strip().splitlines()[-1]
    merged = git(lane, "merge", "--no-edit", "-m", "chore: integrate origin/trunk before shipping",
                 "refs/remotes/origin/trunk", check=False)
    return None if merged.returncode == 0 else merged.stderr.strip()


def land_by_id(lane: Path) -> tuple[str | None, str | None]:
    """Ship step 1 as this version writes it: (the id merged, None), or (None, why it failed)."""
    printed = origin_commit(lane, "trunk")
    if printed.returncode != 0:
        return None, printed.stderr.strip()
    tip = printed.stdout.strip()
    merged = git(lane, "merge", "--no-edit", "-m", "chore: integrate origin/trunk before shipping", tip, check=False)
    return (tip, None) if merged.returncode == 0 else (None, merged.stderr.strip())


class OriginCommitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.world = World(Path(self.tmp.name))

    def test_prints_the_branch_origin_holds_now_fetched_by_id_moving_no_ref(self):
        w = self.world
        lane = w.lane("a", "a.txt")
        tip = w.trunk_moves(1)  # origin moved; this clone fetched nothing since
        before = refs(w.clone)
        for args in ((), ("trunk",)):  # the default branch, then named
            with self.subTest(args=args):
                res = origin_commit(lane, *args)
                self.assertEqual((res.returncode, res.stdout.strip()), (0, tip), res.stderr)
        self.assertEqual(git(lane, "cat-file", "-t", tip).stdout.strip(), "commit")
        self.assertEqual(refs(w.clone), before)  # origin/trunk still names the base
        gitdir = Path(git(lane, "rev-parse", "--absolute-git-dir").stdout.strip())
        self.assertFalse((gitdir / "FETCH_HEAD").exists())
        self.assertFalse((w.clone / ".git" / "FETCH_HEAD").exists())

    def test_a_commit_by_id_and_what_origin_lacks(self):
        w = self.world
        lane = w.lane("a", "a.txt")
        tip = w.trunk_moves(1)
        before = refs(w.clone)
        res = origin_commit(lane, "--commit", tip)
        self.assertEqual((res.returncode, res.stdout.strip()), (0, tip), res.stderr)
        self.assertEqual(refs(w.clone), before)
        absent = origin_commit(lane, "no-such-branch")
        self.assertEqual(absent.returncode, 1)
        self.assertIn("origin holds no branch no-such-branch", absent.stderr)
        self.assertEqual(origin_commit(lane, "--commit", "trunk").returncode, 2)  # a full id only

    def test_two_lanes_landing_at_once_on_a_busy_clone(self):
        """Red with 1.24.2's text followed literally, green with this version's: two lanes run
        ship step 1 at the same moment, round after round, while other lanes push and fetch."""
        w = self.world
        lanes = [w.lane("a", "a.txt"), w.lane("b", "b.txt")]
        with BusyMachine(w), ThreadPoolExecutor(max_workers=2) as pool:
            # Today's text: some round fails a lane on a ref another lane's fetch moved.
            failures = []
            for _ in range(CONTROL_ROUNDS):
                failures = [f for f in pool.map(land_as_today, lanes) if f]
                if failures:
                    break
            self.assertTrue(failures, f"no lane failed in {CONTROL_ROUNDS} rounds of today's text")
            # git words the lost compare-and-swap by version: `incorrect old value provided` or
            # `cannot lock ref` (2.4x on the worker), `unable to update local ref` (the runners').
            self.assertRegex(failures[0],
                             r"incorrect old value provided|cannot lock ref|unable to update local ref")
            # This version's: no lane fails, and each merged the commit origin's trunk was at.
            for n in range(ROUNDS):
                tip = w.trunk_moves(n + 2)
                for merged, why in pool.map(land_by_id, lanes):
                    self.assertIsNone(why, f"round {n}")
                    self.assertEqual(merged, tip, f"round {n}")
        for lane in lanes:
            self.assertEqual(git(lane, "rev-parse", "HEAD^2").stdout.strip(), tip)

    def test_the_landing_texts_fetch_by_id(self):
        """Each landing text names origin-commit.py and no fetch that moves a shared ref."""
        texts = [SKILLS / "ship" / "SKILL.md", SKILLS / "ship" / "generic.md", SKILLS / "merge" / "SKILL.md",
                 SKILLS / "quickship" / "SKILL.md", SKILLS / "deploy" / "SKILL.md",
                 SKILLS / "feature" / "phases" / "04-verify.md"]
        for path in texts:
            text = path.read_text()
            with self.subTest(path=path.name):
                self.assertIn("origin-commit.py", text)
                for line in text.splitlines():
                    for command in line.split("`")[1::2]:
                        self.assertFalse(command.startswith("git fetch"), f"{path}: {command}")
                        self.assertNotIn("refs/remotes/origin/", command, f"{path}: {command}")


if __name__ == "__main__":
    unittest.main()
