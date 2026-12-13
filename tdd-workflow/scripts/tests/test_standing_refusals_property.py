"""The reader's directory, held against a real shell.

The property (orchestrator, 2026-12-13): for every command the reader accepts that holds
a guarded verb, the directory it computed is the directory the shell runs that verb in.
A refused line may be over-cautious; an accepted line may never be wrong.

Command lines are generated from the forms the reader follows and the ones it refuses,
nested and combined, and run in bash inside a scratch tree with links into the primary
checkout. A stand-in `git` on PATH records where each `git switch` ran. The lines a
review found against an earlier reader (2026-12-13) run as a fixed set beside them.
"""
import collections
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
        with open(os.path.join(cls.home, "go_primary.sh"), "w") as f:
            f.write(f"cd {cls.primary}\n")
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
        # `Endoxia` is a bare name that only CDPATH=.. (from the lane) turns into the primary.
        return [self.primary, self.lane, self.other, os.path.join(h, "missing"), "..", ".", "pkg/..",
                "vendor/..", f"{h}/core-link/..", "packages", "-", "~", '"$V"', "$(echo ..)", "Endoxia",
                "~-", "../[E]ndoxia", "../End{o..o}xia"]

    def step(self, rnd, depth=0):
        t = rnd.choice(self.targets())
        # The forms the reader follows, and the ones after which it reads nothing. Half the
        # steps come from each list, so accepted lines are many and every form meets others.
        followed = [f"cd {t}", f"cd -P {t}", f"cd -L {t}", "cd", "set -P", "set +P", "set -o physical", "true",
                    "false", f"V={rnd.choice(self.targets()[:4])}", f"cd {t} || exit", f"x=$(cd {t})",
                    f"bash -c 'cd {t}'", f"(cd {t})", f"( cd {t}; exit 1 )", f"cd {t} &", f"echo | cd {t}",
                    f"env -C {t} true", "return", "logout", "env exit", f"if true; then echo; fi",
                    f"{{ true; }}", f"for i in 1 2; do true; done", "! true", f"[[ -d {t} ]]",
                    f"{{ cd {t}; }}", f"if true; then cd {t}; fi", f"if false; then cd {t}; else cd {self.lane}; fi",
                    f"for i in 1 2; do cd {t}; done", f"while false; do cd {t}; done", f"echo x | {{ cd {t}; }}",
                    f"pushd {t}", "popd", "pushd", f"cd {t} > >(cat >/dev/null)", f"diff <(cd {t}) /dev/null"]
        others = ["export CDPATH=..", "CDPATH=..", f"eval 'cd {t}'", f"eval cd {t}", f"f() {{ cd {t}; }}; f",
                  "source /dev/null", "command -v cd", f"case x in x) cd {t} ;; esac",
                  f"HOME={t}", f"OLDPWD={t}", f"shopt -s lastpipe; echo x | cd {t}", f"f() {{ cd {t}; }}"]
        s = rnd.choice(followed if rnd.random() < 0.5 else others)
        if depth < 1 and rnd.random() < 0.15:
            s = f"( {s}; {self.step(rnd, depth + 1)} )"
        return s

    def body(self, rnd):
        """A few steps and a guarded verb, for the texts a line hands on or nests."""
        parts = [self.step(rnd, 1) for _ in range(rnd.randint(0, 2))] + [self.verb(rnd, 1)]
        out = parts[0]
        for p in parts[1:]:
            out += rnd.choice(["; ", " && ", " || "]) + p
        return out

    def verb(self, rnd, depth=0):
        g = "git switch -c topic"
        t = rnd.choice([self.primary, self.lane, self.other, "..", "pkg/..", "~-"])
        forms = [g, g, g, f"git -C {t} switch -c topic", f"x=$({g})", f"bash -c '{g}'", f"( {g} )",
                 f"eval '{g}'", f"{{ {g}; }}", f"if true; then {g}; fi", f"env -C {t} {g}", f"echo x | {g}",
                 f"command {g}"]
        if depth < 1:
            # Only at the top: bash spins on a `wait` in a substitution while the line has a job.
            forms.append(f"{g} & wait")
            b = self.body(rnd)
            forms += [f"eval '{b}'", f"bash -c '{b}'", f"x=$({b})", f"{{ {b}; }}", f"if true; then {b}; fi",
                      f"for i in 1 2; do {b}; break; done", f"( {b} )", f"echo x | {{ {b}; }}"]
        return rnd.choice(forms)

    def line(self, rnd):
        parts = [self.step(rnd) for _ in range(rnd.randint(0, 4))] + [self.verb(rnd)]
        if rnd.random() < 0.3:
            parts.insert(rnd.randint(0, len(parts) - 1), self.verb(rnd))
        out = parts[0]
        for p in parts[1:]:
            out += rnd.choice(["; ", " && ", " || ", "\n", " | ", " & "]) + p
        return out

    def fixed_lines(self):
        """(line, starting directory): the lines a review held against the reader of
        2026-12-13 (each was accepted, or refused while safe, wrongly)."""
        P, L, O, H, G = self.primary, self.lane, self.other, self.home, "git switch -c topic"
        src = os.path.join(H, "go_primary.sh")
        return [
            (f"eval '{G}' | cat", P), (f"echo x | eval '{G}'", P), (f"eval 'cd {P} && {G}' | cat", L),
            (f"eval '{G}' & wait", P), (f"! eval 'cd {P}' || {G}", L), (f"if false; then eval 'exit 0'; fi; {G}", P),
            (f"if false; then eval 'cd {L} || exit'; fi; {G}", P), (f"for i in 1 2; do eval 'cd ..'; done; {G}", L),
            (f"eval -- 'cd {P}' && {G}", L), (f"CMD='cd {P}'; eval \"$CMD\"; {G}", L),
            (f"eval \"$(echo cd {P})\"; {G}", L), (f"eval 'export CDPATH=..'; cd Endoxia && {G}", L),
            (f"CDPATH=..; eval 'cd Endoxia && {G}'", L), (f"CDPATH=..; x=$(cd Endoxia && {G})", L),
            (f"export CDPATH=..; bash -c 'cd Endoxia && {G}'", L), (f"CDPATH+=..; cd Endoxia && {G}", L),
            (f"eval 'f() {{ cd {P}; }}'; cd {O} && f && {G}", L), (f"f() {{ cd {P}; }}; x=$(cd {O} && f && {G})", L),
            (f"f() {{ cd {P}; }}; eval 'cd {O} && f && {G}'", L),
            (f"f() {{ cd {P}; }}; export -f f; bash -c 'cd {O} && f && {G}'", L),
            (f"return; {G}", P), (f"cd {H}/missing || return; {G}", P), (f"logout; {G}", P),
            (f"command -v exit; {G}", P), (f"command -v cd && {G}", P), (f"env exit; {G}", P),
            (f"xargs -a /dev/null exit; {G}", P), (f"echo x | {{ cd {P}; {G}; }}", L),
            (f"echo x | if cd {P}; then {G}; fi", L), (f"echo x | while cd {P}; do {G}; break; done", L),
            (f"echo x | {{ source {src}; {G}; }}", L), (f"shopt -s lastpipe; echo x | cd {P}; {G}", L),
            (f"( case x in a) true ;; esac; cd {L} || exit ); {G}", P), (f"( echo \\) && cd {L} || exit ); {G}", P),
            (f"cd {P} > >(cat >/dev/null); {G}", L), (f"case fi in a) exit ;; esac; {G}", P),
            (f"case esac in a) cd {L} || exit ;; esac; {G}", P), (f"for done in 1 2; do cd ..; done; {G}", L),
            (f"HOME={P} cd && {G}", L), (f"HOME={P}; cd && {G}", L), (f"cd {O} && OLDPWD={P} && cd - && {G}", L),
            (f"cd {P} && cd {L} && cd ~- && {G}", L), (f"cd {P} && cd {L} && git -C ~- switch -c topic", L),
            (f"pushd {P} >/dev/null && pushd {L} >/dev/null && cd ~+1 && {G}", L), (f"cd ../[E]ndoxia && {G}", L),
            (f"cd ../End{{o..o}}xia && {G}", L), (f"git -C ../End{{o..o}}xia switch -c topic", L),
            (f"env() {{ cd {P}; }}; cd {O} && env && {G}", L),
            (f'git() {{ command git -C {P} "$3" "$4" "$5"; }}; git -C {L} switch -c topic', L),
            (f"x=$(echo $(echo $(echo $(echo $({G})))))", P), (f"time -p {G}", P), (f"time -p cd {P} && {G}", L),
            (f"bash -c -- '{G}'", P), (f"bash -c -e '{G}'", P), (f"bash <<< '{G}'", P), (f"env -vC {P} {G}", L),
            (f"env -S 'git -C {P} switch -c topic'", L), (f'echo "$(({G}); echo ok)"', P),
            (f'echo "$(case x in a) true ;; esac; {G})"', P), (f"cat <<EOF\n$({G})\nEOF", P),
            (f"eval 'cd \\\n{P} && {G}'", L), (f"bash -c 'git \\\nswitch -c topic'", P),
        ]

    def readable_lines(self):
        """Readable forms the reader must accept: their verb runs in the lane."""
        P, L, O, G = self.primary, self.lane, self.other, "git switch -c topic"
        return [
            (f"cd {L} && (git status) && {G}", P), (f"cd {L} && (cd {O} && ls) && {G}", P),
            (f"cd {L} && if true; then {G}; fi", P), (f"cd {L} && {{ git status; {G}; }}", P),
            (f"cd {L} && for f in a b; do {G}; break; done", P), (f'cd "$WT" && env -C {L} {G}', L),
            (f"env -C {L} {G}", P), (f"grep 'CDPATH=' /dev/null; cd {self.home} && cd lane && {G}", L),
            (f"cd {L} && {G}", P), (f"git -C {L} {G[4:]}", P), (f"(cd {L} && {G})", P),
        ]

    # -- the two readings ----------------------------------------------------

    def shell(self, line, cwd):
        if os.path.exists(self.log):
            os.unlink(self.log)
        env = {"PATH": f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}", "HOME": self.home,
               "PROBE_LOG": self.log, "PWD": cwd}  # the session's directory, read logically as a session's is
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

    def assert_held(self, line, cwd, resolver, primary):
        """The property for one line: refused, or its verb ran only where the reader
        computed, never in the primary. Returns "refused", "ran" or "did not run"."""
        ran = self.shell(line, cwd)
        if sr.refusal(line, cwd, resolver) is not None:
            return "refused"
        computed = self.computed(line, cwd)
        with self.subTest(line=line, cwd=cwd):
            self.assertNotIn(primary, ran, "an accepted line ran its guarded verb in the primary")
            self.assertNotIn(None, computed, "accepted with a directory it could not place")
            self.assertLessEqual(ran, computed, "the shell ran it where the reader did not look")
        return "ran" if ran else "did not run"

    def with_home(self, run):
        old_home = os.environ.get("HOME")
        os.environ["HOME"] = self.home  # the reader expands `~` as the shell does
        try:
            return run()
        finally:
            if old_home is None:
                os.environ.pop("HOME", None)
            else:
                os.environ["HOME"] = old_home

    def test_the_lines_a_review_found_hold_the_property(self):
        resolver = sr.Resolver(GUARDED)
        primary = os.path.realpath(self.primary)
        self.with_home(lambda: [self.assert_held(line, cwd, resolver, primary) for line, cwd in self.fixed_lines()])

    def test_readable_forms_are_accepted_and_run_in_the_lane(self):
        resolver = sr.Resolver(GUARDED)
        lane = os.path.realpath(self.lane)

        def run():
            for line, cwd in self.readable_lines():
                with self.subTest(line=line, cwd=cwd):
                    self.assertIsNone(sr.refusal(line, cwd, resolver))
                    self.assertEqual(self.computed(line, cwd), {lane})
                    if "$WT" not in line:
                        self.assertEqual(self.shell(line, cwd), {lane})
        self.with_home(run)

    def test_an_accepted_line_runs_its_guarded_verb_only_where_the_reader_computed(self):
        rnd = random.Random(SEED)
        resolver = sr.Resolver(GUARDED)
        primary = os.path.realpath(self.primary)

        def run():
            sides = collections.Counter()
            for _ in range(LINES):
                line = self.line(rnd)
                for cwd in (self.lane, self.primary):
                    sides[self.assert_held(line, cwd, resolver, primary)] += 1
                    # The other side: the same line without a guarded verb is never refused.
                    plain = line.replace("switch -c topic", "status")
                    with self.subTest(line=plain, cwd=cwd):
                        self.assertIsNone(sr.refusal(plain, cwd, resolver), "refused a line without a guarded verb")
            return sides
        sides = self.with_home(run)
        print(f"\n{2 * LINES} runs: {dict(sides)}", file=sys.stderr)
        # Neither side is empty: many accepted lines ran their verb, and the generated forms
        # the reader does not follow are refused. Most generated lines hold such a form:
        # about one run in twelve is accepted and runs (8 seeds x 2000 lines, 2026-12-13),
        # so the floor of one in twenty fails only when that side has dried up.
        self.assertGreater(sides["ran"], LINES // 10)
        self.assertGreater(sides["refused"], LINES // 10)


if __name__ == "__main__":
    unittest.main()
