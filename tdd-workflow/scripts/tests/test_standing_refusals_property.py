"""The reader's directory, held against a real shell.

The property (orchestrator, 2026-12-13): for every command the reader accepts that holds
a guarded verb, the directory it computed is the directory the shell runs that verb in.
A refused line may be over-cautious; an accepted line may never be wrong.

Command lines are generated from the forms the reader follows and the ones it refuses,
nested and combined, and run in bash inside a scratch tree with links into the primary
checkout. A stand-in `git` on PATH records where each `git switch` ran.
"""
import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import standing_refusals as sr  # noqa: E402

GUARDED = frozenset({"endoxiabv/endoxia"})
# Lines per starting directory: enough that every form meets every other in a few
# seconds; PROPERTY_LINES raises it for a longer search.
LINES = int(os.environ.get("PROPERTY_LINES", "400"))
SEED = int(os.environ.get("PROPERTY_SEED", "20261213"))
BASH = shutil.which("bash")
REAL_GIT = shutil.which("git")


def git(*args, cwd):
    subprocess.run([REAL_GIT, *args], cwd=cwd, check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})


FAKE_GIT = """#!{python}
import os, sys
d, a = os.getcwd(), sys.argv[1:]
while a and a[0].startswith("-"):
    if a[0] == "-C":
        d, a = os.path.join(d, a[1]), a[2:]
    else:
        a = a[1:]
if a[:1] == ["switch"]:
    with open(os.environ["PROBE_LOG"], "a") as f:
        f.write(os.path.realpath(d) + "\\n")
"""


@unittest.skipUnless(BASH and REAL_GIT, "needs bash and git")
class ReaderAgainstTheShellTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.real = tempfile.mkdtemp()
        cls.top = cls.real + ".link"  # the tree is reached through a link, as macOS's /var/folders is
        os.symlink(cls.real, cls.top)
        t = cls.top
        cls.home, cls.primary = os.path.join(t, "home"), os.path.join(t, "home", "Endoxia")
        cls.lane, cls.other = os.path.join(t, "home", "lane"), os.path.join(t, "home", "other")
        os.makedirs(os.path.join(cls.primary, "packages", "core"))
        os.makedirs(cls.other)
        git("init", "-q", "-b", "main", cwd=cls.primary)
        git("remote", "add", "origin", "https://github.com/EndoxiaBV/Endoxia.git", cwd=cls.primary)
        git("commit", "-q", "--allow-empty", "-m", "root", cwd=cls.primary)
        git("worktree", "add", "-q", "-b", "lane", cls.lane, cwd=cls.primary)
        # Links whose `..` is the primary only physically, or only logically.
        os.symlink(os.path.join(cls.primary, "packages"), os.path.join(cls.lane, "pkg"))
        os.symlink(cls.other, os.path.join(cls.primary, "vendor"))
        os.symlink(os.path.join(cls.primary, "packages", "core"), os.path.join(cls.home, "core-link"))
        cls.bin = os.path.join(t, "bin")
        os.makedirs(cls.bin)
        with open(os.path.join(cls.bin, "git"), "w") as f:
            f.write(FAKE_GIT.format(python=sys.executable))
        os.chmod(os.path.join(cls.bin, "git"), 0o755)
        cls.log = os.path.join(t, "probe.log")
        # The tree sits under the system's temporary root, a scratch root; here it is the
        # owner's home, as the other test module does.
        cls.saved = sr.SCRATCH_ROOTS
        sr.SCRATCH_ROOTS = (os.path.join(t, "home", "scratch", ""),)

    @classmethod
    def tearDownClass(cls):
        sr.SCRATCH_ROOTS = cls.saved
        os.unlink(cls.top)
        shutil.rmtree(cls.real)

    # -- the generator -------------------------------------------------------

    def targets(self):
        h = self.home
        return [self.primary, self.lane, self.other, os.path.join(h, "missing"), "..", ".", "pkg/..",
                "vendor/..", f"{h}/core-link/..", "packages", "-", "~", '"$V"', "$(echo ..)"]

    def step(self, rnd, depth=0):
        t = rnd.choice(self.targets())
        forms = [f"cd {t}", f"cd -P {t}", f"cd -L {t}", "cd", f"pushd {t}", "popd", "pushd", "set -P", "set +P",
                 "set -o physical", "true", "false", f"V={rnd.choice(self.targets()[:4])}", "export CDPATH=..",
                 f"cd {t} || exit", f"x=$(cd {t})", f"bash -c 'cd {t}'", f"(cd {t})", f"( cd {t}; exit 1 )",
                 f"eval 'cd {t}'", f"eval cd {t}", f"{{ cd {t}; }}", f"if true; then cd {t}; fi",
                 f"if false; then cd {t}; else cd {self.lane}; fi", f"for i in 1 2; do cd {t}; done",
                 f"while false; do cd {t}; done", f"f() {{ cd {t}; }}; f", "source /dev/null", f"cd {t} &",
                 f"echo | cd {t}", f"env -C {t} true"]
        s = rnd.choice(forms)
        if depth < 1 and rnd.random() < 0.15:
            s = f"( {s}; {self.step(rnd, depth + 1)} )"
        return s

    def verb(self, rnd):
        g = "git switch -c topic"
        t = rnd.choice([self.primary, self.lane, self.other, "..", "pkg/.."])
        return rnd.choice([g, g, g, f"git -C {t} switch -c topic", f"x=$({g})", f"bash -c '{g}'", f"( {g} )",
                           f"eval '{g}'", f"{{ {g}; }}", f"if true; then {g}; fi", f"env -C {t} {g}"])

    def line(self, rnd):
        parts = [self.step(rnd) for _ in range(rnd.randint(0, 4))] + [self.verb(rnd)]
        if rnd.random() < 0.3:
            parts.insert(rnd.randint(0, len(parts) - 1), self.verb(rnd))
        out = parts[0]
        for p in parts[1:]:
            out += rnd.choice(["; ", " && ", " || ", "\n"]) + p
        return out

    # -- the two readings ----------------------------------------------------

    def shell(self, line, cwd):
        if os.path.exists(self.log):
            os.unlink(self.log)
        env = {"PATH": f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}", "HOME": self.home,
               "PROBE_LOG": self.log}
        try:
            subprocess.run([BASH, "--noprofile", "--norc", "-c", line], cwd=cwd, env=env, timeout=10,
                           stdin=subprocess.DEVNULL, capture_output=True)
        except subprocess.TimeoutExpired:
            self.fail(f"the shell did not finish: {line!r}")
        if not os.path.exists(self.log):
            return set()
        with open(self.log) as f:
            return {line_.strip() for line_ in f if line_.strip()}

    def computed(self, line, cwd):
        """Where the reader says each `git switch` runs; None for one it cannot place."""
        dirs = set()
        for cmd in sr.commands(line, cwd):
            if os.path.basename(cmd.words[0]) != "git" or cmd.remote:
                continue
            sub, _args, _cfg, here = sr._git(cmd)
            if sub == "switch":
                dirs.add(None if here is None else os.path.realpath(here))
        return dirs

    def test_an_accepted_line_runs_its_guarded_verb_only_where_the_reader_computed(self):
        rnd = random.Random(SEED)
        resolver = sr.Resolver(GUARDED)
        primary = os.path.realpath(self.primary)
        accepted_and_ran = 0
        old_home = os.environ.get("HOME")
        os.environ["HOME"] = self.home  # the reader expands `~` as the shell does
        try:
            for _ in range(LINES):
                line = self.line(rnd)
                for cwd in (self.lane, self.primary):
                    ran = self.shell(line, cwd)
                    if sr.refusal(line, cwd, resolver) is not None:
                        continue
                    computed = self.computed(line, cwd)
                    with self.subTest(line=line, cwd=cwd):
                        self.assertNotIn(primary, ran, "an accepted line ran its guarded verb in the primary")
                        self.assertNotIn(None, computed, "accepted with a directory it could not place")
                        self.assertLessEqual(ran, computed, "the shell ran it where the reader did not look")
                    accepted_and_ran += bool(ran)
        finally:
            if old_home is None:
                os.environ.pop("HOME", None)
            else:
                os.environ["HOME"] = old_home
        # Not vacuous: many accepted lines ran their verb somewhere.
        self.assertGreater(accepted_and_ran, LINES // 4)


if __name__ == "__main__":
    unittest.main()
