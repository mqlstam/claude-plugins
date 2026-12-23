"""Build real commits and honest review inputs. Keep the labels outside the rule."""

import hashlib
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import threading
from collections import defaultdict, namedtuple
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from oracle import (KINDS, PROPERTIES, Facts, Red, Review, Ways, answered_posts, contested,
                    described, explain, final, given_failure, hold_cure, hold_pending, hold_place,
                    hold_url, landing,
                    posts_of, published_where, put_back_refused, refused_first, refused_report,
                    rejected_left_out, released_pending, shown, status_key,
                    unconfirmed_holds)
from server import (REFUSALS, NotFound, Refused, Server, Unread, between, blobs, exists, git,
                    invoke, merge, tree)


def commit(repo, subject, oid, *parents):
    args = [arg for parent in parents for arg in ("-p", parent)]
    return git(repo, "commit-tree", oid, *args, "-m", subject)


def edit(repo, base, changes):
    files = blobs(repo, base)
    for path, token in changes.items():
        if token is None:
            del files[path]
        else:
            assert token and "\n" not in token
            files[path] = git(repo, "hash-object", "-w", "--stdin", data=token + "\n")
    return git(repo, "mktree", data="".join(
        f"100644 blob {oid}\t{name}\n" for name, oid in sorted(files.items())))


# Who read a change (section 2): `native`, or `attested:` / `reader:`, a provider and one
# or more further parts, where a model id may itself hold `/ @ + . -` and colons. The rule
# copies the name into a description and derives nothing else from it, so the pool mixes
# known and unknown families and the renamed replay gives every review another entry.
READERS = (
    "native",
    "attested:codex:gpt-5.4:t",
    "attested:claude:opus-4.6:t",
    "attested:gemini:gemini-4-neon:t",
    "attested:acme:future-9:t",
    "reader:claude:opus-4.6:s",
    "reader:gemini:gemini-4-neon:s",
    "attested:bedrock:eu.anthropic/claude-opus@2026+fast:v1:t",
    "reader:openrouter:meta-llama/llama-5:70b-instruct:s",
)


# Section 2: the default branch's name, drawn per world (not always `main`), and the
# repository's name as GitHub gives it, the `<R>` of every success's `target_url`.
BRANCHES = ("main", "trunk", "develop", "master", "release")
NAMES = ("o/r", "EndoxiaBV/claude-plugins", "acme/widgets", "Org-9/repo.name")

# A skewed world's late commit is dated a year after run.isolate's date. After it come
# EARLY commits dated before it: git's date-limited walk goes on for five commits (its
# slop) past the last one it must show, and eight outnumber that with room to spare.
LATE = "2002-02-03T04:05:06Z"
# Section 1, One call at a time in a clone: the commands that take the clone's lock, and
# section 2's lock file, relative to the clone's common git directory.
LOCKING = ("publish", "withdraw")
LOCK = "verify-verdict.lock"
# Section 4, *Cannot tell is `pending`*: the description of the `pending` put on a head the
# clone cannot walk whole where no hold's `pending` is due.
RECOVERY = "Review evidence missing after withdrawal. Fetch the history and publish again."
EARLY = 8


def cuts(methods, seed):
    """Every way one of these requests can fail, as (method, occurrence, mode): each
    request numbered by its method ([compare, statuses, statuses] -> #1, #1, #2), and a
    POST three ways: unrecorded, recorded with its answer lost, and refused. A refusal's
    scope (section 4: every later POST of the caller, or only those on that commit) is
    drawn per POST from a generator of its own, so the fixed cases meet both."""
    seen = {}
    result = []
    for method in methods:
        seen[method] = seen.get(method, 0) + 1
        scope = REFUSALS[random.Random(f"refusals/{seed}/{seen[method]}").random() < 0.5]
        modes = (("unrecorded", "lost", scope) if method == "post_status"
                 else ("unanswered",))
        result.extend((method, seen[method], mode) for mode in modes)
    return result


def git_verb(argv):
    """The verb of a git command line: its first word after git's own options."""
    rest = list(argv[1:])
    while rest and rest[0].startswith("-"):
        if rest.pop(0) in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") and rest:
            rest.pop(0)
    return rest[0] if rest else None


def git_dir(clone):
    """A clone's common git directory: `.git` in a checkout, the clone itself when bare."""
    dot = clone / ".git"
    return dot if dot.is_dir() else clone


def review_dir(clone):
    return git_dir(clone) / "verify-reviews"


def newest_verdict(statuses):
    """The newest `verify/verdict` among a commit's statuses, newest first ({} for none)."""
    return next((s for s in statuses if s["context"] == "verify/verdict"), {})


# Section 1, The cure holds: how a refusal names the review that would be accepted, the
# steps it may name before it, and what the harness runs for each step.
CURE = re.compile(r"the review that would be accepted: (.*?)`(review-start[^`]*)`")
# A cure names no step before its review: since 1.25.0 a full or integration review names the
# base as `--main <id>`, where 1.24 named `git fetch origin` (and `git remote set-head`), which
# move refs every worktree of the clone shares.
STEPS = {}



def has_tree(clone, commit):
    """Whether the clone holds `commit` and its tree, which a review records."""
    return not invoke(clone, "rev-parse", "--verify", "-q", commit + "^{tree}",
                      codes=(0, 1, 128)).returncode

# withdraw-takes-decision.md, property 2: the brute force judges every state of a place's
# reviews, 2 to the count of them; 12 keeps a withdrawal under a second or so where the
# decision ran it on about 14.
DEPENDS = 12

# Each hex digit to its complement (15 - d): every receipt id in the reverse order.
COMPLEMENT = str.maketrans("0123456789abcdef", "fedcba9876543210")


class CureMade(BaseException):
    """A rebuild of the cure class ends once the review a refusal named is made and the
    same call judged again. A BaseException, so that no handler of the rule's takes it."""


class Killed(BaseException):
    """Section 1, Cut off, then run again: the process of a `withdraw` killed just before one
    of its writes. A BaseException, so that no handler of the rule's takes it."""


# A withdrawal's writes, as the process makes them: a marker or a hold file put in place
# under its final name (by link, rename or an open that creates it) or a hold removed, in
# a clone's `verify-reviews`. The kill class arms `KILL` with the world's root and the
# number of the write to kill before; from then on every write there is killed too, as
# nothing runs on in a killed process.
FINAL = (".withdrawn.json", ".hold.json")
KILL = {}
WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND


def _written(event, args):
    """The path a write of the audit event `event` puts in place or removes, or None."""
    if event in ("os.link", "os.rename"):
        target = args[1]
    elif event == "os.remove":
        target = args[0]
    elif event == "open" and (isinstance(args[2], int) and args[2] & WRITE_FLAGS
                              or any(c in (args[1] or "") for c in "wax+")):
        target = args[0]
    else:
        return None
    try:
        return os.fsdecode(os.fspath(target))
    except TypeError:  # a file descriptor
        return None


def _audit(event, args):
    if "roots" not in KILL:
        return
    path = _written(event, args)
    if (path is None or not path.startswith(KILL["roots"])
            or os.path.basename(os.path.dirname(path)) != "verify-reviews"):
        return
    seen = KILL["seen"]
    if seen["tripped"]:
        raise Killed(path)
    if not path.endswith(FINAL):
        return
    seen["count"] += 1
    if seen["count"] == KILL["at"]:
        seen["tripped"] = True
        raise Killed(path)


@contextmanager
def killed_at(root, number):
    """Count a call's writes of markers and holds under `root` (`count`), and with `number`
    kill its process (raise Killed) just before the write so numbered (1 for the first):
    `tripped`. A call made inside it counts its own."""
    if not KILL.get("installed"):
        sys.addaudithook(_audit)
        KILL["installed"] = True
    previous = {key: KILL[key] for key in ("roots", "at", "seen") if key in KILL}
    seen = dict(count=0, tripped=False)
    KILL.update(roots=(str(root), os.path.realpath(root)), at=number, seen=seen)
    try:
        yield seen
    finally:
        for key in ("roots", "at", "seen"):
            KILL.pop(key, None)
        KILL.update(previous)


class Walk(namedtuple("Walk", "shown live_whole whole marks_way free_way free_whole")):
    """How a clone walks a commit at a base (`World.walk`). It tells the claim when a way
    shows it (no review of it marked or held), or the walk with the marks (the holds lifted,
    as `held` is judged) finds a way (held), or that walk is whole and either a way covers
    it as if nothing were marked (false) or the unmarked walk is whole too (nothing here
    covers it). Otherwise it cannot tell (section 1, Cannot tell is `pending`)."""

    @property
    def told(self):
        return self.shown or self.marks_way or (self.whole and (self.free_way
                                                                or self.free_whole))

    @property
    def asks(self):
        """Section 1, An answer keeps its stop (the read of 0378cc0, F9): no way shows it,
        and the walk with the marks and holds met an object the clone lacks, or the clone
        cannot tell it: an answer on this commit names a question, whatever its outcome."""
        return not self.shown and (not self.live_whole or not self.told)


class World:
    def __init__(self, root, seed, rule, reader_shift=0, cut=None, label=None, cure=None,
                 verdict=None, reorder=False, objects_before=False):
        self.root, self.seed = root, seed
        self.rand = random.Random(seed)
        # The world's name (a seed or a fixed case's): what the draws made apart from the
        # history's own are keyed by, so a fixed case draws its own too.
        self.label = seed if label is None else label
        # The rule's module, or a mutant of it (mutations.load): the rule takes no switch.
        self.rule = rule
        # Section 1, Names a base: the one parser of a success's base, `verdict_base` of the
        # verify_verdict this world loads: the rule itself (verify_verdict.py or a mutant of
        # it), or the module verify-state.py imports, which its tests pass (it has no parser
        # of its own).
        self.verdict = verdict or rule
        self.reader_shift = reader_shift
        # Section 1, Withdrawn (b), "no order of receipts changes it": the replay with every
        # receipt id's hex digits complemented, which reverses the order of all of them.
        self.reorder = reorder
        # The cut-off class: the request of the class's command that fails, as
        # (method, occurrence, mode), or None for the uncut world.
        self.cut = cut
        # Set by attempt(): which command, every cut its requests allow (uncut world),
        # whether the world after it is compared with the uncut one, and its standing.
        self.subject = self.trace = self.final = None
        self.compare = False
        # The cure class (section 1, The cure holds): the refusals of `publish` that name a
        # review, numbered in order; the uncut world lists them, a rebuild makes the review
        # numbered `cure` names and asks the same call again.
        self.cure = cure
        self.cures = []
        self.named = 0
        self.curing = False
        # The answers of covers, publish and withdraw, for the renamed replay.
        self.outcomes = []
        self.shapes = set()
        self.reviews = {}
        # Each review's kind: full, delta or integration.
        self.kinds = {}
        self.made = {}
        self.machines = {}
        self.user_env = None
        # Reviews withdrawn by a call that ended `withdrawn`, and by every call before it
        # in the same place (a withdrawal is completed by the next one).
        self.withdrawn = set()
        # Reviews marked by calls that did not end `withdrawn`, per place, not yet owed.
        self.pending = {}
        self.published = {}
        # Each red (oracle.Red): the property it is about and why.
        self.problems = []
        self.refusals = set()
        self.events = []
        # Section 1, Gate: the landings the gate refused, by head, with the reason.
        self.gate_refusals = {}
        # Each merge back on R: (how many reviews existed before it, old tip, new tip).
        self.backs = []
        # The set each `withdraw` call still running takes, by the clone it runs in.
        self.inflight = []
        # Section 1, One call at a time in a clone: the command holding each clone's lock,
        # by the real path of its common git directory, and how many calls answered `busy`.
        self.running = {}
        self.busy_answers = 0
        # The clones whose lock label the world removed while a command held the lock
        # (`remove_label`): a `busy` there names the holder as unknown.
        self.unlabelled = set()
        # Section 1, One observation per head: while a `withdraw` is judged, each head's last
        # `compare` of that call, as (base, the tip it answered against).
        self.compared = {}
        # The `withdraw` calls running, outermost first: what the calls made inside each
        # (another session's, between two of its requests) marked and failed, so that each
        # is judged by what it wrote itself.
        self.calls = []
        # Section 1, Cut off, then run again, its exceptions: by open head, the `success`es
        # another caller put there after a `withdraw` read what it judges the head from,
        # by status key: before its last read of the head ended, whether Afterwards lets it
        # stand (`keys`); after it, what Afterwards gives for it (`late`); and who that
        # `withdraw`'s caller is.
        self.races = {}
        # Who read each review, and the marker files `withdraw` calls wrote (section 4: no
        # other call writes into a clone).
        self.readers = {}
        self.written = set()
        # The hold files `withdraw` calls removed (section 2: only a whole call of the same
        # commit does), and the last `publish` or `withdraw`, for the decision's property
        # "what `publish` named is taken".
        self.removed = set()
        # The objects `remove_object` took out of a clone and `put_back` has not restored:
        # only then can a clone that is neither partial nor shallow lack one (`lacks`).
        self.taken_out = set()
        # The class that changes a clone's objects inside a call (`move_inside`): the change
        # armed for the next command, and, in the rebuild that judges the answer with the
        # objects as they were before the change (`objects_before`), the change undone when
        # the call has ended.
        self.moving = None
        self.objects_before = objects_before
        self.last_command = None
        # The kill class: the write the next `withdraw` is killed before (attempt), and how
        # many writes of markers and holds the last `withdraw` made.
        self.kill_next = None
        self.call_writes = 0
        # The eleventh block's draw (generator.ELEVENTH): the first `withdraw` outside the
        # cut-off class runs with one object of its clone taken out (`withdraw_cut`).
        self.object_cut = None
        # Section 1, Held: the holds a clone owes, by clone and commit: the receipts there
        # when a call of that commit stopped, whether or not the rule wrote the file, and
        # the set the whole call of it takes, until a whole call of it ends. `publish` is
        # judged against these as well as the files.
        self.owed = defaultdict(dict)
        # Section 1, Ended: the harness writes a request's `reread` field wrongly as well as
        # rightly, drawn apart from the history.
        self.label_rand = random.Random(f"labels/{self.label}")
        # Section 1, Withdrawn (b): with `twins` (the generator's draw, a share of TWINS)
        # a READY delta that continues a review is read a second time, the same change
        # continuing the same review (VERIFY's read run again; the read of dd87f70, F2).
        # With `full_twins` a READY full review is made a second time, so a commit under a
        # withdrawn one can be covered two ways (the builder's probe at 8803365).
        self.twins = None
        self.full_twins = None
        # From the tenth block (withdraw-takes-decision.md, section 5: twin deltas on a
        # commit that a later delta continues): with `twin_pointer`, a draw of its own, the
        # read a twinned delta returns, the one a later delta of the history continues, is
        # the second of the two half the time. `twinned`: every read of a twinned delta.
        self.twin_pointer = None
        self.twinned = set()
        # Clones hold receipts. Every path the rule can be called through reaches one
        # clone (section 2, Clones): the clone itself, a linked worktree of it, a symbolic
        # link to either, or its git directory read as a bare repository. `doors` lists a
        # clone's paths, `home` gives each path its clone and `door_kind` says which shape
        # it is. With doors open (`open_doors`) every clone gets more shapes and a call on
        # a clone goes through any of them, drawn from a generator of their own.
        self.clones = []
        self.home = {}
        self.doors = {}
        self.door_kind = {}
        self.door_rand = None
        self.lanes = 0
        # Clones made by `git clone` (a registered clone outside it is a directory copy),
        # receipts written in 1.22.1's format, and heads the generator rebased or squashed
        # after their review: what the oracle names a refusal's kind from (section 1, What
        # is refused).
        self.cloned = set()
        self.placeless = set()
        self.rewritten = {}
        self.tokens = set()

        self.remote = root / "server.git"
        # Section 1, Withdrawn (b): what git says of the remote's commits, asked once, and
        # each place's ways (`ways_of`), built again when a review is added.
        self.facts = Facts(self.remote)
        self.built = {}
        # A named world (the runner names each by its seed or case) draws its default
        # branch's name, its own name and another system's statuses; an unnamed one, as the
        # plugin's own tests build, is plain: `main`, `o/r`, and no other context.
        named = label is not None
        branch = random.Random(f"branch/{label}").choice(BRANCHES) if named else "main"
        git(root, "init", "-q", "--bare", "-b", branch, str(self.remote))
        self.base = commit(self.remote, "L", git(self.remote, "mktree", data=""))
        git(self.remote, "update-ref", "refs/heads/" + branch, self.base)
        self.server = Server(self.remote, seed, branch,
                             random.Random(f"contexts/{label}") if named else None,
                             random.Random(f"name/{label}").choice(NAMES) if named else "o/r")
        if branch != "main":
            self.mark("default-branch-" + branch)
        # A named world draws whether open_heads lists each verdict's URL: a quarter of them
        # take the rule's one-read path (the head's statuses) instead of the zero-read one.
        if named and random.Random(f"urls/{label}").random() < 0.25:
            self.server.lists_urls = False
            self.mark("open-heads-without-urls")
        self.dev = self.clone()

    def mark(self, *names):
        self.shapes.update(names)

    def cut_history(self, repo, at):
        """stopped-withdrawal-decision.md section 5, a cut: the clone made shallow at `at`, a
        commit of main, as `git clone --depth` leaves it: `at` read as having no parent and
        every object that only the commits under it reach gone. A branch of the clone that
        does not reach `at` is set to it first, and the reflogs are expired, so that nothing
        keeps them. `restore_history` is its restore."""
        clone = self.home[repo]
        for line in git(clone, "for-each-ref", "--format=%(refname) %(objectname) %(objecttype)",
                        "refs/heads", "refs/remotes").splitlines():
            ref, oid, kind = line.split()
            if kind == "commit" and invoke(clone, "merge-base", "--is-ancestor", at, oid,
                                           codes=(0, 1)).returncode:
                git(clone, "update-ref", ref, at)
        (git_dir(clone) / "shallow").write_text(at + "\n")
        git(clone, "reflog", "expire", "--expire=now", "--all")
        git(clone, "gc", "-q", "--prune=now")
        assert git(clone, "rev-parse", "--is-shallow-repository") == "true"
        assert not exists(clone, self.base), "the clone still holds the first commit"
        self.mark("history-cut")

    def restore_history(self, repo):
        """The cut's restore: the history fetched whole again (`git fetch --unshallow`)."""
        git(self.home[repo], "fetch", "-q", "--unshallow", "origin")
        self.mark("history-restored")

    def remove_object(self, repo, oid):
        """stopped-withdrawal-decision.md section 5, a cut: one object taken out of the
        clone, its packs unpacked first so that it is a file of its own. Returns what
        `put_back` puts back."""
        clone = self.home[repo]
        objects = git_dir(clone) / "objects"
        for pack in sorted((objects / "pack").glob("*.pack")):
            data = pack.read_bytes()
            for sibling in pack.parent.glob(pack.stem + ".*"):
                sibling.unlink()
            subprocess.run(["git", "unpack-objects", "-q"], cwd=clone, input=data, check=True,
                           capture_output=True, timeout=30)
        path = objects / oid[:2] / oid[2:]
        data = path.read_bytes()
        path.unlink()
        self.taken_out.add(oid)
        assert invoke(clone, "cat-file", "-e", oid, codes=(0, 1, 128)).returncode, oid
        self.mark("object-removed")
        return path, oid, data

    def put_back(self, repo, removed):
        """The restore of `remove_object`: the object's file as it was, byte for byte."""
        path, oid, data = removed
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(data)
        if path.read_bytes() != data or invoke(self.home[repo], "cat-file", "-e", oid,
                                                codes=(0, 1, 128)).returncode:
            raise RuntimeError(f"the object {oid} was not put back")
        self.taken_out.discard(oid)
        self.mark("object-restored")

    def move_inside(self, repo, removed, hook, direction):
        """Section 1, Cannot tell is `pending`: "git may answer differently within one call"
        (the lock holds the plugin's commands, not git's). The class that changes the
        clone's objects inside the next command: `removed` is what `remove_object` returned,
        and `direction` says whether the object comes `back` inside the call (taken out now)
        or goes `out` (put back now, so that inside the call only its one loose file goes).
        `hook` is where: `request`, before the call's n-th request to the server (`server`
        is the rule's port to GitHub), or a git verb, before the call's n-th git process of
        that verb, at `bounded.run`, the rule's port to git. The world picks the object and
        the n-th request or process; it never reads the rule's code or its state. Uncut, the
        call runs with no change and its requests or processes of the verb are counted
        (`trace`); each rebuild makes the change before one of them (self.cut is
        ("objects", n, "<hook> <direction>")), and is judged twice: with the objects as the
        call left them and, in a rebuild of its own, as they were before the change. An
        answer right in either is right (run.judge): the rule may have asked every
        question it asked before the change, or after it."""
        if direction == "out":
            self.put_back(repo, removed)
        elif self.in_clone(repo, removed[1]):
            raise RuntimeError(f"the object {removed[1]} is in the clone: take it out first")
        self.moving = dict(repo=repo, removed=removed, hook=hook, direction=direction)

    @contextmanager
    def moved(self, exempt):
        """The change `move_inside` armed, made inside the call this wraps (`ask`); the
        path of the object's file goes into `exempt`, the world's own write."""
        move, self.moving = self.moving, None
        if move is None:
            yield
            return
        repo, (path, oid, data), hook = move["repo"], move["removed"], move["hook"]
        exempt.add(os.path.relpath(path, git_dir(self.home[repo])))
        back = move["direction"] == "back"
        cut = self.cut if self.cut and self.cut[0] == "objects" else None
        made = []

        def change(undo=False):
            if back != undo:
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(data)
                self.taken_out.discard(oid)
            else:
                path.unlink()
                self.taken_out.add(oid)
            if not undo:
                made.append(hook)
                self.mark(f"objects-{move['direction']}-at-{'request' if hook == 'request' else 'git'}")

        actor, asked = self.server.actor, len(self.server.requests)
        port = self.rule.bounded
        run, counted = port.run, [0]

        def git_process(argv, *args, **kwargs):
            if argv[:1] == ["git"] and git_verb(argv) == hook:
                counted[0] += 1
                if cut and counted[0] == cut[1]:
                    change()
            return run(argv, *args, **kwargs)

        if hook == "request":
            if cut:
                self.server.hold(cut[1], change)
        else:
            port.run = git_process
        try:
            yield
        finally:
            port.run = run
        if hook == "request":
            counted[0] = sum(1 for who, _ in self.server.requests[asked:] if who == actor)
        if cut:
            if not made:
                self.server.holds = [h for h in self.server.holds if h[2] is not change]
                raise RuntimeError(f"the call made no {hook} #{cut[1]}: the change never came")
            if self.objects_before:
                change(undo=True)
        else:
            self.trace = [("objects", n, f"{hook} {move['direction']}")
                          for n in range(1, counted[0] + 1)]
        self.subject = "objects"

    def remove_label(self, repo):
        """Section 2: the lock's label (`verify-verdict.lock` in the clone's common git
        directory), removed by hand or by a tool that tidies up, while a command may hold
        the lock. The lock is the directory's, so a call made then still answers `busy`;
        with the label gone it names the holder as unknown."""
        key = self.place(repo)[1]
        label = os.path.join(key, LOCK)
        if os.path.exists(label):
            os.unlink(label)
            self.mark("label-removed")
        if self.running.get(key):
            self.unlabelled.add(key)

    def clone(self, *options):
        dest = self.root / f"reader{len(self.clones)}"
        git(self.root, "clone", "-q", "--no-local", "--no-tags", *options,
            str(self.remote), str(dest))
        self.cloned.add(dest)
        return self.register(dest)

    def register(self, repo, machine="desktop"):
        self.clones.append(repo)
        self.machines[repo] = machine
        self.home[repo] = repo
        self.doors[repo] = [repo]
        self.door_kind[repo] = "clone"
        if self.door_rand:
            self.furnish(repo)
        return repo

    def clone_bare(self):
        """A bare clone of R (`git clone --bare`), tracking R's main like any clone."""
        dest = self.root / f"reader{len(self.clones)}.git"
        git(self.root, "clone", "-q", "--bare", "--no-local", "--no-tags",
            str(self.remote), str(dest))
        self.cloned.add(dest)
        self.register(dest)
        self.track(dest)
        return dest

    def enter(self, path, repo, kind):
        """Another shape of the clone `repo` reaches: calls through `path` are calls on it."""
        clone = self.home[repo]
        self.home[path] = clone
        self.doors[clone].append(path)
        self.door_kind[path] = kind
        return path

    def worktree(self, repo, head="HEAD"):
        """A linked worktree of the clone (`git worktree add`): a checkout and a HEAD of
        its own, on a branch of its own, sharing the clone's common git directory. A
        partial clone's worktree is not checked out (no blob may be fetched)."""
        clone = self.home[repo]
        self.lanes += 1
        path = self.root / f"lane{self.lanes}"
        partial = invoke(clone, "config", "--get", "remote.origin.promisor",
                         codes=(0, 1)).stdout.strip() == "true"
        git(clone, "worktree", "add", "-q", *(["--no-checkout"] if partial else []),
            "-b", f"lane{self.lanes}", str(path), head)
        return self.enter(path, clone, "worktree")

    def link(self, repo):
        """A symbolic link to a clone's directory or to one of its worktrees."""
        path = self.root / f"link{len(self.door_kind)}"
        path.symlink_to(repo, target_is_directory=True)
        return self.enter(path, repo, "link")

    def bare_view(self, repo):
        """The clone's git directory passed as `clone`: a bare repository of the clone."""
        clone = self.home[repo]
        assert git_dir(clone) != clone, "a bare clone is already its own git directory"
        return self.enter(git_dir(clone), clone, "git-dir")

    def checkout(self, entry, head):
        """Move a worktree's HEAD (its own branch) to head, with its files."""
        git(entry, "update-ref", "HEAD", head)
        if (entry / ".git").exists() and invoke(
                entry, "config", "--get", "remote.origin.promisor",
                codes=(0, 1)).stdout.strip() != "true":
            git(entry, "read-tree", "--reset", "-u", head)
        return head

    def head(self, entry):
        """The commit a path's own HEAD names."""
        return git(entry, "rev-parse", "HEAD")

    def open_doors(self):
        """From here on every clone has a linked worktree, and maybe a symbolic link and
        its git directory as a bare repository, and a call on a clone goes through any of
        its shapes (section 2: they are one place)."""
        self.door_rand = random.Random(f"doors/{self.seed}")
        for clone in list(self.clones):
            self.furnish(clone)

    def furnish(self, clone):
        lane = self.worktree(clone)
        if self.door_rand.random() < 0.5:
            self.link(self.door_rand.choice([clone, lane]))
        if self.door_rand.random() < 0.5 and git_dir(clone) != clone:
            self.bare_view(clone)

    def door(self, repo):
        """The path a call on `repo` goes through. A path a history names is kept; a call
        on a clone goes through any of its shapes once doors are open."""
        if self.door_rand is None or self.home[repo] != repo:
            entry = repo
        else:
            entry = self.door_rand.choice(self.doors[repo])
        if self.door_kind[entry] != "clone":
            self.mark("through-" + self.door_kind[entry])
        return entry

    def place(self, repo):
        """The place of a receipt made or read through this path (section 2): the machine
        of the clone it reaches and the real path of that clone's common git directory."""
        clone = self.home[repo]
        return self.machines[clone], str(git_dir(clone).resolve())

    @contextmanager
    def caller(self):
        if self.user_env is None:
            yield
            return
        saved = os.environ.copy()
        try:
            os.environ.clear()
            os.environ.update(self.user_env)
            yield
        finally:
            os.environ.clear()
            os.environ.update(saved)

    def send(self, head, repo=None, branch=None):
        ref = "refs/heads/" + branch if branch else "refs/world/" + head
        if exists(self.remote, head):
            git(self.remote, "update-ref", ref, head)
        else:
            git(repo or self.dev, "push", "-q", str(self.remote), head + ":" + ref)

    @property
    def tracking(self):
        """A clone's tracking ref of R's default branch."""
        return "refs/remotes/origin/" + self.server.branch

    def track(self, repo=None):
        git(repo or self.dev, "fetch", "-q", "origin",
            f"{self.server.branch}:{self.tracking}")
        return self.server.tip

    def change(self, parent, subject, changes, *others, repo=None):
        repo = repo or self.dev
        for token in changes.values():
            if token is not None:
                assert token not in self.tokens, token
                self.tokens.add(token)
        return commit(repo, subject, edit(repo, parent, changes), parent, *others)

    def clean(self, left, right, subject="merge", repo=None):
        repo = repo or self.dev
        merged, conflicts = merge(repo, left, right)
        assert not conflicts, conflicts
        return commit(repo, subject, merged, left, right)

    def work_at(self, head, repo=None):
        repo = repo or self.dev
        git(repo, "update-ref", "refs/heads/work", head)
        git(repo, "symbolic-ref", "HEAD", "refs/heads/work")
        git(repo, "read-tree", "--reset", "-u", head)

    def advance(self, head, kind="squash", *, subject="S", repo=None):
        """Move main on R, leaving clones' origin/main untouched: a squash of `head` (a
        pull request's landing, through the gate when its newest verdict is a success), or
        `merge-on-main`, the merge commit `head` whose first parent is the tip (section 5:
        the admin's merge back of a branch). Returns the new tip, or None when the gate
        refused the landing (it did not happen)."""
        self.send(head, repo)
        old = self.server.tip
        if kind == "squash":
            refused = self.gate(head)
            if refused:
                self.gate_refusals[head] = refused
                self.mark("gate-" + refused.replace(" ", "-"))
                self.events.append(f"gate refused {head[:8]}: {refused}")
                return None
            merged, conflicts = merge(self.remote, old, head)
            assert not conflicts
            tip = commit(self.remote, subject, merged, old)
            assert tip != head
            self.server.add_pull(head, state="closed")
            self.mark("main-squash")
        else:
            assert kind == "merge-on-main", kind
            parents = git(self.remote, "rev-list", "--parents", "-1", head).split()[1:]
            assert len(parents) > 1 and parents[0] == old, (head, parents, old)
            tip = head
            self.mark(kind)
            self.backs.append((len(self.reviews), old, tip))
        git(self.remote, "update-ref", "refs/heads/" + self.server.branch, tip, old)
        self.events.append(f"{kind} {tip[:8]}")
        if self.published:
            self.mark("main-after-publication")
            self.check("after " + kind)
        return tip

    def on_main(self, changes, subject="S", *, track=True):
        tip = self.server.tip
        pr = self.change(tip, "pr-" + subject, changes, repo=self.remote)
        # This PR already lives on R. Give it a ref just like a pushed PR.
        self.advance(pr, subject=subject, repo=self.remote)
        return self.track() if track else self.server.tip

    @staticmethod
    @contextmanager
    def dated(when):
        """Commits made inside are dated `when`, apart from the one date `run.isolate` gives
        every other commit."""
        keys = ("GIT_AUTHOR_DATE", "GIT_COMMITTER_DATE")
        old = {key: os.environ.get(key) for key in keys}
        os.environ.update({key: when for key in keys})
        try:
            yield
        finally:
            for key, value in old.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

    def skew(self):
        """Section 5, S2, and the design's count: main takes a commit L dated a year after the
        world's date, then EARLY commits dated a month before it, so L is dated after its
        descendants as a commit with a wrong clock is. Returns L; the clone tracks the tip."""
        with self.dated(LATE):
            late = self.on_main({"late": f"late-{self.seed}"}, "late", track=False)
        for i in range(EARLY):
            with self.dated(f"2001-01-03T04:05:{i:02d}Z"):
                self.on_main({"early": f"early-{i}-{self.seed}"}, f"early-{i}", track=False)
        self.mark("date-skew")
        return late

    def skewed_head(self, late):
        """A head that reaches L both through its one merge base, the tip, and apart from it:
        a change on the tip merged with a change on L. Git's `rev-list tip..head` stops its
        walk by date before it reaches L from the tip and counts L and everything under it
        as the head's own; the exact count is 3."""
        tip = self.track()
        topic = self.change(tip, "skew-topic", {"skew-topic": f"skew-topic-{self.seed}"})
        side = self.change(late, "skew-side", {"skew-side": f"skew-side-{self.seed}"})
        head = self.clean(topic, side, "skew-merge")
        self.send(head)
        limited = int(git(self.remote, "rev-list", "--count", f"{tip}..{head}"))
        if limited != len(between(self.remote, tip, head)):
            self.mark("date-miscounted")
        return head

    def named_base(self, head, status):
        """Section 1, Names a base: the base a status names, by the rule's own parser."""
        return self.verdict.verdict_base(status.get("target_url"), self.server.name, head)

    def gate(self, head):
        """Section 1, Gate: why a squash landing of `head` does not happen now, or None. A
        head whose newest verify/verdict is a hold's `pending` never lands (the gate takes
        only a newest success); one whose newest is a success is held: the head and the tip
        must have exactly one merge base (several is its own reason, never a moved base),
        and the success must name it. The rest is main moving by other means."""
        status = self.server.newest(head)
        if status.get("state") == "pending":
            # Section 1, Gate: the required check passes only on a success.
            return "pending"
        if status.get("state") != "success":
            return None
        bases = git(self.remote, "merge-base", "--all", self.server.tip, head).split()
        if len(bases) != 1:
            return "several merge bases"
        named = self.named_base(head, status)
        if named is None:
            return "names no base"
        return None if named == bases[0] else "base moved"

    def trail(self, repo, head):
        """`head` and every commit under it, from this clone's objects and the server's: the
        reviewed commit may never have been pushed, and a clone may be shallow."""
        env = dict(os.environ, GIT_ALTERNATE_OBJECT_DIRECTORIES=str(git_dir(self.home[repo]) / "objects"))
        listed = invoke(self.remote, "rev-list", "--topo-order", head, codes=(0, 128), env=env)
        return tuple(listed.stdout.split())

    def review(self, head, verdict="READY", *, after=None, start=None,
               integration=None, repo=None, reread=False, old_format=False, label=None,
               own_merge=False, main=None):
        """Write a review's request and receipt. `label` writes the request's `reread`
        field as given; by default it says whether the review is a re-read, and a draw of
        the world's own writes it wrongly now and then (section 1, Ended). An integration
        review starts from the merge the clone's own git computes, as 1.22.1's review-start
        did (section 2); with `own_merge` from git's own merge of its parents, as this
        plugin's review-start computes it, apart from the clone's configuration. A full review
        starts at `main` when given (`--main`), else at the main the clone tracks."""
        repo = self.door(repo or self.dev)
        if self.running.get(self.place(repo)[1]):
            # Section 1, One call at a time in a clone: review-end takes the clone's lock, so
            # a review is never made there while a command runs; a world that would is built
            # wrongly (make the review before or after that command).
            raise RuntimeError(f"a review made in {self.home[repo].name} while "
                               f"{self.running[self.place(repo)[1]]} holds its lock")
        target = tree(repo, head)
        source = repo
        # Section 2 uses 16 hex digits. Vary prefixes as real review IDs do.
        rid = hashlib.sha256(f"{self.seed}/{len(self.reviews)}".encode()).hexdigest()[:16]
        if self.reorder:
            rid = rid.translate(COMPLEMENT)
        request = dict(id=rid, head=head, tree=target, predecessor=after)
        markers = {}
        if integration:
            kind = "integration"
            parents = git(repo, "rev-list", "--parents", "-1", head).split()[1:]
            left, right = parents
            if own_merge:
                source = self.remote
                origin, conflicts = merge(source, left, right)
            else:
                origin, conflicts = merge(repo, left, right, env=self.user_env)
            if conflicts:
                a, b = blobs(repo, left), blobs(repo, right)
                markers = {p: (a[p], b[p]) for p in conflicts}
            request.update(merge=head, parents=parents, coveringReview=integration)
        elif after or start:
            kind = "delta"
            if reread:
                previous = self.reviews[after]
                assert previous.tree == target and previous.verdict == "NEEDS_FIX"
                origin = previous.base
                self.mark("unchanged-rereview")
            else:
                origin = tree(repo, start) if start else self.reviews[after].tree
            if after and self.reviews[after].tree != origin and not reread:
                self.mark("mistaken-predecessor")
            if label is None and after:
                label = reread
                if self.label_rand.random() < 0.25:
                    label = not label
                    self.mark("reread-label-wrong")
        else:
            kind = "full"
            base = git(repo, "merge-base", head, main or self.tracking)
            origin = tree(repo, base)
            if main is None and git(repo, "rev-parse", self.tracking) != self.server.tip:
                self.mark("behind-at-review")
        if label:
            request["reread"] = True
        elif label is not None and after and kind == "delta" and self.label_rand.random() < 0.5:
            request["reread"] = False
        request.update(kind=kind, base=origin)
        self.reviews[rid] = Review(rid, verdict, origin, target, blobs(source, origin),
                                   blobs(repo, target), after, markers, reread,
                                   trail=self.trail(repo, git(repo, "rev-parse", head)))
        self.kinds[rid] = kind
        ended = datetime(2001, 2, 3, tzinfo=timezone.utc) + timedelta(seconds=len(self.reviews))
        reviewer = READERS[(self.seed + len(self.reviews) + self.reader_shift) % len(READERS)]
        if reviewer != "native":
            reviewer = f"{reviewer}{len(self.reviews)}"
        self.readers[rid] = reviewer
        receipt = dict(id=rid, tree=target, verdict=verdict, reviewer=reviewer,
                       ended=ended.isoformat())
        self.made[rid] = self.place(repo)
        machine, git_dir = self.made[rid]
        if old_format:
            self.placeless.add(rid)
        else:
            receipt["origin"] = dict(machine=machine, git_dir=git_dir)
        directory = review_dir(self.home[repo])
        directory.mkdir(exist_ok=True)
        for suffix, obj in ((".json", request), (".receipt.json", receipt)):
            (directory / (rid + suffix)).write_text(json.dumps(obj) + "\n")
        git(repo, "update-ref", "refs/verify-reviews/" + rid, target)
        self.mark(kind, verdict)
        if self.home[repo] != self.dev:
            self.mark("second-clone-review")
        if after is not None and after in self.twinned:
            self.mark("later-delta-on-twin")
        twins, self.twins = self.twins, None
        full, self.full_twins = self.full_twins, None
        try:
            if (twins and kind == "delta" and after and not reread and verdict == "READY"
                    and twins[0].random() < twins[1]):
                twin = self.review(head, verdict, after=after, start=start, repo=repo,
                                   old_format=old_format)
                self.mark("twin-delta")
                self.twinned |= {rid, twin}
                if self.twin_pointer and self.twin_pointer.random() < 0.5:
                    self.mark("twin-pointer-second")
                    rid = twin
            elif (full and kind == "full" and verdict == "READY"
                    and full[0].random() < full[1]):
                self.review(head, verdict, repo=repo, old_format=old_format)
                self.mark("twin-full")
        finally:
            self.twins = twins
            self.full_twins = full
        return rid

    def red(self, why, prop):
        """A red about the property `prop` (oracle.PROPERTIES)."""
        assert prop in PROPERTIES, prop
        self.problems.append(Red(prop, why))

    def snapshot(self, repo):
        """Every file under the clone's common git directory, with its size, time and mode."""
        root = git_dir(self.home[repo])
        found = {}
        for directory, _, names in os.walk(root):
            for name in names:
                path = os.path.join(directory, name)
                st = os.lstat(path)
                found[os.path.relpath(path, root)] = (st.st_size, st.st_mtime_ns, st.st_mode)
        return found

    def ask(self, command, repo, *args, **kwargs):
        """Call the rule on a clone. A server error, or the rule's `Unanswered`, it lets
        escape is red, answered as `raised`. Section 4: no call writes into the clone but
        `withdraw`'s marker files and holds, and the lock file. Section 1, One call at a
        time in a clone: `publish` and `withdraw` hold the clone's lock while they run, so a
        second one in the same clone (another session's, between two requests of the first)
        answers `busy` having read, posted and written nothing; and only then."""
        before = self.snapshot(repo)
        locking = command in LOCKING
        key = self.place(repo)[1]
        holder = self.running.get(key)
        asked, posted = len(self.server.requests), len(self.server.status_events)
        if locking and not holder:
            self.running[key] = command
        exempt = set()
        try:
            with self.caller(), self.moved(exempt):
                answer = getattr(self.rule, command)(str(repo), *args, **kwargs)
        except Exception as exc:
            # The server's errors, and the rule's own `Unanswered` (a question git did not
            # answer, which section 1 makes a stop or a refusal): never an answer.
            if isinstance(exc, (Unread, NotFound, Refused)):
                what = f"the server's {type(exc).__name__}"
            elif type(exc).__name__ == "Unanswered":
                what = f"Unanswered ({exc})"
            else:
                raise
            self.red(f"{command} let {what} escape instead of answering", "escaped")
            answer = dict(outcome="raised", posted=None, covered=None, how=None, receipts=[],
                          marked=[], failed=[], kept=[], not_judged=[], pointers={},
                          reason=repr(exc))
        finally:
            if locking and not holder:
                del self.running[key]
                self.unlabelled.discard(key)
        after = self.snapshot(repo)
        self.keeps_stop(command, repo, answer, self.server.status_events[posted:], before, after)
        if locking and answer.get("outcome") == "busy":
            self.busy_answers += 1
            self.mark(f"busy-{command}")
            if not holder:
                self.red(f"{command} in {self.home[repo].name} answered busy, yet no other "
                         "command held its lock", "lock")
            elif self.server.requests[asked:] or self.server.status_events[posted:] or (
                    after != before):
                self.red(f"{command} in {self.home[repo].name} answered busy after "
                         f"{len(self.server.requests) - asked} request(s) to the server, "
                         f"{len(self.server.status_events) - posted} status event(s) and "
                         "changing its git directory", "lock")
            elif key not in self.unlabelled and not (
                    str(os.getpid()) in (answer.get("reason") or "")
                    and holder in (answer.get("reason") or "")):
                self.red(f"{command} answered busy without naming the holder ({holder}, pid "
                         f"{os.getpid()}): {answer.get('reason')!r}", "lock")
            # Section 1, Held (iv): every answer in the clone names its standing holds.
            why = self.names_holds(repo, answer)
            if why:
                self.red(f"{command} in {self.home[repo].name} {why}", "never-silent")
            return answer
        if locking and holder and answer.get("outcome") != "raised":
            self.red(f"{command} in {self.home[repo].name} ran while {holder} held the "
                     f"clone's lock, and answered {answer.get('outcome')}", "lock")
        root = git_dir(self.home[repo])
        added = after.keys() - before.keys()
        gone = before.keys() - after.keys()

        def own(path):
            return os.path.dirname(path) == "verify-reviews" and path.endswith(FINAL)

        # Section 2: the lock file, the one other file a call may write in the git dir; and
        # the object the world moved inside the call (`move_inside`).
        added, gone = added - {LOCK} - exempt, gone - {LOCK} - exempt

        if command == "withdraw":
            # Its markers and holds, judged by what withdraw() checks of them.
            self.written.update(root / path for path in added if own(path))
            self.removed.update(root / path for path in gone
                                if own(path) and path.endswith(".hold.json"))
        # A withdraw that ran inside this call (between two of its requests) wrote these.
        allowed = {path for path in added if own(path) and root / path in self.written}
        # A loose object is named by its content: git freshens one it computes again (an
        # alternate's file gets a new time), which writes nothing.
        wrote = sorted((added - allowed) | {path for path in gone if root / path not in self.removed}
                       | {path for path in before.keys() & after.keys() - exempt
                          if path != LOCK and before[path] != after[path] and not (
                              path.startswith("objects/")
                              and before[path][::2] == after[path][::2])})
        if wrote:
            self.red(f"{command} wrote into {self.home[repo].name}'s git directory: "
                     + ", ".join(wrote[:6]), "writes")
        if command in ("covers", "publish", "withdraw") and answer.get("outcome") != "raised":
            why = self.names_holds(repo, answer)
            if why:
                self.red(f"{command} in {self.home[repo].name} {why}", "never-silent")
        return answer

    def keeps_stop(self, command, repo, answer, events, before, after):
        """Section 1, An answer keeps its stop, and section 4: every answer lists in
        `unanswered` each question the call could not answer, with its cure, whatever the
        outcome ([] when none). It names one at least where a read of the call went
        unanswered (a POST whose answer was lost is `unconfirmed`'s), where `withdraw` wrote
        a hold (it stopped), and where the outcome is `incomplete`, `unread` or `pending`."""
        outcome = answer.get("outcome")
        if outcome == "raised":
            return
        listed = answer.get("unanswered")
        what = f"{command} in {self.home[repo].name}" + (f" ({outcome})" if outcome else "")
        if not isinstance(listed, list):
            self.red(f"{what} answered without an `unanswered` list: {listed!r}", "keeps-stop")
            return
        actor = self.server.actor
        reads = sorted({e.state for e in events if e.actor == actor and e.action == "unread"
                        and e.state != "post_status"})
        holds = sorted(path for path in after.keys() - before.keys()
                       if os.path.dirname(path) == "verify-reviews"
                       and path.endswith(".hold.json"))
        why = (f"its read(s) {', '.join(reads)} went unanswered" if reads
               else f"it wrote the hold {holds[0]}" if holds
               else f"it answered {outcome}" if outcome in ("incomplete", "unread", "pending")
               else None)
        if why and not listed:
            self.red(f"{what} named no question unanswered, yet {why}", "keeps-stop")

    def check(self, when, *, withdrawal=False, before=None, last=None, inner=(), fresh=None,
              shown_only=False):
        """The claim on every head: after a publication or a landing (`fresh` names a
        success posted now), each success that stands has its evidence; with `withdrawal`,
        afterwards no open head keeps a success that needs a withdrawn review, each as the
        call last read it (`last`, `left`) and judged as `withdraw` judges it
        (`judged_open`, `covering`), by any place's reviews: the claim is the world's,
        not the clone's. A head the call read nothing of is judged from the statuses
        `before` the call, unless the call read the list (`shown_only`): then a head it did
        not show is the next call's (One observation per head). A head a `withdraw` made
        inside this one failed (`inner`) is that call's, judged when it answered; a `success`
        naming a base the default branch merged past claims nothing."""
        tip = self.server.tip
        if withdrawal:
            last = last or {}
            for head in sorted(p["head"] for p in self.server.open()):
                newest = newest_verdict(self.left(head, last))
                if (head in inner or newest.get("state") != "success"
                        or (shown_only and head not in last) or self.passed(head, newest)):
                    continue
                judged = self.judged_open(head, last if head in last else before)
                if judged is None:
                    continue
                held, used = self.covering(None, head, judged[0])
                if held and not self.covering(None, head, judged[0], self.withdrawn)[0]:
                    self.red(f"{when}, H {head[:10]} keeps a success at {judged[0][:10]} "
                             "that needs a withdrawn review: "
                             + ", ".join(sorted(used & self.withdrawn)), "withdrawn-b")
            return
        # An S7 replacement is another poster's verdict, even if both are green.
        heads = {h for h, status in self.published.items() if self.server.newest(h) is status}
        for head in sorted(heads):
            if self.gate(head):
                # Section 1: the claim holds while the head and the tip have exactly one
                # merge base and the success names it; otherwise the gate lands nothing.
                self.mark("claim-held-by-the-gate")
                continue
            result = landing(self.remote, tip, head)
            gone = self.withdrawn
            if head == fresh:
                # A success posted now may not rest on a review a withdrawal took, even
                # when that withdrawal is not completed yet.
                gone = gone.union(*self.pending.values())
            missing = result.missing(self.reviews.values(), gone)
            if not missing:
                continue
            if head != fresh and not result.missing(self.reviews.values(), set()):
                # An earlier success that a withdrawal took the evidence from is (b)'s,
                # judged when that withdrawal answered: it holds for open heads only.
                continue
            self.red(f"{when}, H {head[:10]} on {tip[:10]} lacks READY evidence "
                     + explain(missing), "claim")

    def open_pull(self, head, repo=None, *, fork=False):
        """Push the head to R and open a pull request for it; return its number."""
        self.send(head, repo)
        return self.server.add_pull(head, fork=fork)

    def publish(self, head, *, repo=None, fork=False, missing=False, honest=True, pull=True):
        """Publish from a clone. `pull=False` publishes a commit R already holds without
        opening a pull request for it (its pull request exists, or it is under one).
        `honest=False` names a request the generator mislabelled on purpose."""
        repo = self.door(repo or self.dev)
        if not missing:
            self.send(head, repo)
            if pull:
                self.server.add_pull(head, fork=fork)
        machine, git_dir = self.place(repo)
        initial = self.server.newest(head)
        before = [s["state"] for s in self.server.history.get(head, ())
                  if s["context"] == "verify/verdict"]
        start = len(self.server.status_events)
        actor = self.server.actor
        branch_head = bool(self.server.branches(head))
        tells = not missing and self.tells_several(repo, head)
        holds_before = self.hold_urls(self.holds(repo))
        answer = self.ask("publish", repo, head, self.server, machine=machine)
        if answer["outcome"] == "busy":
            # Judged in `ask`: it read, posted and wrote nothing, so nothing more holds of it.
            self.outcomes.append(("publish", repo.name, head, "busy", False, None, ()))
            self.events.append(f"{repo.name} {head[:10]} busy")
            return answer
        events = self.server.status_events[start:]
        # No independent write after the last observation can change what
        # this invocation was permitted to report. Keep failed requests and
        # every own write, including a write whose readback was interrupted.
        last = max((i for i, e in enumerate(events) if e.actor == actor and e.commit == head
                    and e.action in ("read", "post")), default=-1)
        events = [e for i, e in enumerate(events) if i <= last or e.actor == actor or e.commit != head]
        observed = next((e.status or {} for e in reversed(events) if e.commit == head
                         and e.actor == actor and e.action in ("read", "post")), initial)
        self.last_command = ("publish", self.home[repo], head, answer)
        # Section 1, One observation per head: the newest as the call first read it, and the
        # base its own `compare` gave (None where it made none).
        first = next((e.status or {} for e in events if e.commit == head and e.actor == actor
                      and e.action == "read"), initial)
        compared = [e.base for e in events if e.actor == actor and e.action == "compare"
                    and e.commit == head]
        base = compared[-1] if compared else None
        blind = not missing and self.stands(repo) and self.blind(repo, head, base)
        # Section 1, An answer keeps its stop (the read of 0378cc0, F9): where the clone's own
        # walk of the commit, at the base the call's `compare` gave, shows no way and meets
        # an object the clone lacks, or cannot tell it, the answer names a question,
        # whatever its outcome, `refused` and `held` included.
        if (base and not missing and answer["outcome"] != "raised"
                and not answer.get("unanswered")
                and self.asks(repo, head, base)):
            self.red(f"publish {head[:10]} ({answer['outcome']}) named no question unanswered, "
                     f"yet no way {self.home[repo].name} walks shows it at {base[:10]} and "
                     f"its walk with the marks and holds is not whole, or cannot tell it",
                     "keeps-stop")
        self.pendings(repo, "publish", head, events, actor,
                      {**holds_before, **self.hold_urls(self.holds(repo))},
                      blind={head} if blind else set())
        self.cannot_tell(repo, head, answer, events, actor, before, first, observed, blind, base)
        if answer["outcome"] == "refused" and posts_of(events, actor):
            # Section 4: `refused`: no POST was sent.
            self.red(f"publish {head[:10]} answered refused after sending a POST", "report")
        mine = [e for e in events if e.actor == actor]
        self.outcomes.append(("publish", repo.name, head, answer["outcome"],
                              answer.get("posted"), answer.get("how"),
                              tuple(answer.get("receipts") or ())))
        if not missing:
            bases = git(self.remote, "merge-base", "--all", self.server.tip, head).split()
            if len(bases) == 1:
                cov = self.ask("covers", repo, head, bases[0], machine=machine)
                self.outcomes.append(("covers", repo.name, head, cov["covered"],
                                      cov.get("how"), tuple(cov.get("receipts") or ())))
                if cov["covered"]:
                    for why in rejected_left_out(self.reviews, cov.get("receipts") or ()):
                        self.red(f"covers {head[:10]}: {why}", "ended")
                    # withdraw-takes-decision.md, property 4: what `covers` finds is a way,
                    # so what it withdraws is what it covered by.
                    held, ways = self.covering(repo, head, bases[0], self.markers(repo))
                    named = set(cov.get("receipts") or ()) - ways
                    if not held or named:
                        self.red(f"covers {head[:10]} at {bases[0][:10]} covered by "
                                 + (", ".join(sorted(named)) + ", on no way there"
                                    if held else "no way there"), "one-traversal")
        outcome = answer["outcome"]
        self.events.append(f"{repo.name} {head[:10]} {outcome}")
        if tells:
            self.never_taken(head, answer, events, actor, before)
        if outcome == "refused" and not self.curing:
            named = self.cure_named(repo, head, answer, branch_head and not (fork or missing))
            if named:
                self.named += 1
                if self.cure is None:
                    self.cures.append(self.named)
                elif self.cure == self.named:
                    self.make_cure(repo, head, *named)
        problem = final(before, events, actor, head, observed.get("state"), answer)
        if problem:
            self.red(f"{head[:10]} {problem}", "final")
        for where in published_where(events, actor):
            self.red(where, "published-where")
        if outcome != "raised":
            # Section 4: `posted` reads "a POST of this call was recorded or may have been";
            # `unread` failed before any write.
            sent = [e for e in posts_of(events, actor) if e.action != "refused"]
            own = answered_posts(events, actor)
            if bool(answer["posted"]) != bool(sent) or (own and outcome == "unread"):
                self.red(f"publish {head[:10]} answered {outcome} with posted="
                         f"{answer['posted']} after {len(sent)} POST(s) it sent, "
                         f"{len(own)} recorded and answered", "report")
            for why in refused_report("publish", head, events, actor, answer):
                self.red(why, "report")
            for prop, why in self.meaning(repo, head, answer, events, actor, before, blind):
                self.red(f"publish {head[:10]} {why}", prop)
        self.marked_success(repo, head, answer, "publish", events, actor, observed=observed)
        self.held_success(repo, head, answer, events, actor, observed)
        if outcome == "held":
            self.refusals.add("held")
        if outcome != "raised":
            self.based_and_governed(repo, head, answer, events, actor, observed)
        if outcome == "published":
            if missing:
                self.red("published a head absent from R", "claim")
            elif observed.get("state") != "success":
                self.red("published without a current success", "report")
            else:
                status = observed
                if any(e.action == "post" and e.status is status for e in mine):
                    why = described(status["description"], answer.get("how"),
                                    answer.get("receipts") or [], self.readers, machine,
                                    git_dir)
                    if why:
                        self.red(f"published status description {why}: "
                                 + repr(status["description"]), "report")
                finding = self.finding(repo, head)
                if finding:
                    self.red(f"publish {head[:10]} published a change that review {finding.id} of "
                             "this clone ended NEEDS_FIX on, and no READY re-read settled", "finding")
                self.mark("published")
                self.published[head] = status
                self.check("at publication", fresh=head)
                for why in rejected_left_out(self.reviews, answer.get("receipts") or ()):
                    self.red(f"publish {head[:10]}: {why}", "ended")
        elif (outcome == "refused" and honest and branch_head and self.server.branches(head)
              and not (fork or missing)):
            # A branch that moved while the call ran is not judged here (section 5).
            kinds = self.refusal_kinds(repo, head)
            if kinds == set():
                self.red(f"publish {head[:10]} refused complete evidence, made in this clone on "
                         "this machine, in no shape section 1 names (What is refused): "
                         + answer["reason"], "what-is-refused")
            elif kinds:
                self.refusals.update(kinds)
        return answer

    def necessary(self, repo, head, base, removed, *, prior=()):
        """Independent counterfactual on the complete graph. Recompute
        reachability without the disputed set, including every substitute."""
        if not base or not removed:
            return False
        ways = self.ways_of(self.place(repo))
        return (ways.at(head, base, ways.mask(prior), findings=False)[0]
                and not ways.at(head, base, ways.mask(set(prior) | set(removed)),
                                findings=False)[0])

    def finding(self, repo, head, base=None, marks=None):
        """Section 1, Ended: the open NEEDS_FIX of this place on what `head` changes over its
        base, or None."""
        base = base or self.one_base(head)
        if base is None:
            return None
        ways = self.ways_of(self.place(repo))
        return ways.finding_on(base, head, ways.mask(self.markers(repo) | self.held(repo)))

    def based_and_governed(self, repo, head, answer, events, actor, observed):
        """Section 1, Names a base and Governed, for one call of `publish`: every success it
        posts names the merge base its `compare` answered; `published` names it too, in the
        answer and in the newest success; no success where R is not governed, and
        `ungoverned` only there; a published answer says whether the bypass list was read."""
        mine = [e for e in events if e.actor == actor]
        compared = [e.base for e in mine if e.action == "compare" and e.commit == head]
        base = compared[-1] if compared else None
        outcome = answer["outcome"]

        def short(oid):
            return oid[:10] if oid else "none"

        successes = [e for e in mine if e.action == "post" and e.state == "success"]
        for e in successes:
            named = self.named_base(e.commit, e.status)
            if named != base:
                self.red(f"publish {head[:10]} posted a success naming base {short(named)} "
                         f"where its compare answered {short(base)}", "names-a-base")
        if not self.server.governed:
            if successes or outcome == "published":
                self.red(f"publish {head[:10]} answered {outcome} after {len(successes)} "
                         f"success POST(s) where R is not governed "
                         f"({self.server.governance})", "governed")
        elif outcome == "ungoverned":
            self.red(f"publish {head[:10]} answered ungoverned where R is governed "
                     f"({self.server.governance})", "governed")
        if outcome == "ungoverned" and base and self.covering(repo, head, base)[0] and not (
                self.covering(repo, head, base, self.taken_here(repo) | self.held(repo))[0]):
            # Section 1, Withdrawn (c) and Held (i): such a commit answers `withdrawn` or
            # `held`, never a merge instruction.
            self.red(f"publish {head[:10]} answered ungoverned on a commit whose cover here "
                     "needs a review withdrawn or held there", "governed")
        if outcome != "published":
            return
        bypass = "unread" if self.server.governance == "hidden" else "read"
        if answer.get("bypass") != bypass:
            self.red(f"publish {head[:10]} answered bypass={answer.get('bypass')!r} where the "
                     f"bypass list was {bypass}", "governed")
        newest = observed
        if newest.get("state") == "success":
            named = self.named_base(head, newest)
            if answer.get("base") != base or named != base:
                self.red(f"publish {head[:10]} answered published with base "
                         f"{short(answer.get('base'))}, its newest success naming "
                         f"{short(named)}, where its compare answered {short(base)}",
                         "names-a-base")

    def cure_named(self, repo, head, answer, branch_head):
        """Section 1, The cure holds, on a refusal of `publish`: the steps and the review
        it names, always of the refused commit (`--commit <H>`), and a delta continuing a
        NEEDS_FIX only when the newest NEEDS_FIX on the commit's line is that one and no
        review continues it. A refusal that names none is one no review cures: R lacks the
        commit, it is no branch's head (asked before a cure is named), it has several merge
        bases with the tip, or the clone lacks an object the judgement needs."""
        reason = answer.get("reason") or ""
        found = CURE.search(reason)
        if not found:
            curable = (branch_head and self.server.branches(head)
                       and len(git(self.remote, "merge-base", "--all", self.server.tip,
                                   head).split()) == 1
                       and not self.lacks(repo, head))
            if curable:
                self.red(f"publish {head[:10]} refused naming no review, yet a full review at "
                         f"the base the server gives is accepted here: {reason}", "cure")
            return None
        command = found.group(2).split()
        if not (branch_head or self.server.branches(head)):
            self.red(f"publish {head[:10]} refused naming `{found.group(2)}` for a commit that "
                     "is no branch's head, which no review makes publishable", "cure")
            return None
        named = command[command.index("--commit") + 1] if "--commit" in command[:-1] else None
        if named != head:
            self.red(f"publish {head[:10]} refused naming `{found.group(2)}`, "
                     + (f"a review of {named[:10]}, not of the refused commit" if named
                        else "which names no `--commit`"), "cure")
            return None
        why = self.continues(repo, head, command)
        if why:
            self.red(f"publish {head[:10]} refused naming `{found.group(2)}`: {why}", "cure")
            return None
        if command[1] in ("--full", "--integration"):
            main = command[command.index("--main") + 1] if "--main" in command[:-1] else None
            bases = git(self.remote, "merge-base", "--all", self.server.tip, head).split()
            if main not in bases:
                self.red(f"publish {head[:10]} refused naming `{found.group(2)}`, "
                         + (f"at main {main[:10]}, not the base the server gives" if main
                            else "which names no `--main`"), "cure")
                return None
        return re.findall(r"`([^`]+)`", found.group(1)), command

    def continues(self, repo, head, command):
        """Why a cure that names a delta continuing review <id> names the wrong one, or
        None: the design's list names it only for the newest NEEDS_FIX on the commit's line
        (a full or delta review of this place, not marked here, of the tree of a commit above
        the base), when no review of this place continues it (a delta from its tree naming
        it, or a re-read of it, whatever that review ended)."""
        options = [o for o in command[1:] if o != "--commit" and o != head]
        if len(options) != 2 or options[0] != "--delta" or options[1].startswith("--"):
            return None
        rid = options[1]
        if rid == getattr(self.finding(repo, head), "id", None):
            return None  # the re-read of the open finding on its change
        place = self.place(repo)
        marks = self.markers(repo)
        here = [r for r in self.reviews.values()
                if self.made[r.id] == place and r.id not in self.placeless]
        bases = sorted(git(self.remote, "merge-base", "--all", self.server.tip, head).split())
        line = {git(self.remote, "rev-parse", c + "^{tree}")
                for c in between(self.remote, bases[self.server.seed % len(bases)], head)}
        open_ = [r for r in here if r.verdict == "NEEDS_FIX" and r.id not in marks
                 and self.kinds[r.id] != "integration" and r.tree in line]
        if not open_:
            return f"no NEEDS_FIX of this place stands on its line, yet it continues {rid}"
        newest = open_[-1]
        if any(r.continued == newest.id and (r.base == newest.tree or r.rereads(newest))
               for r in here):
            return (f"the newest NEEDS_FIX on its line, {newest.id}, is continued by a review "
                    f"already, yet it continues {rid}")
        if rid != newest.id:
            return f"it continues {rid}, not the newest NEEDS_FIX on its line, {newest.id}"
        return None

    def make_cure(self, repo, head, steps, command):
        """The rebuild's end: the steps the refusal named, then its review made in that
        clone as named and ended READY, then the same `publish` again, which must publish.
        Nothing else changes: the server's own refusals and other callers are off."""
        clone = self.home[repo]
        options = [o for i, o in enumerate(command[1:])
                   if o not in ("--commit", "--main") and command[i] not in ("--commit", "--main")]
        main = command[command.index("--main") + 1] if "--main" in command[:-1] else None
        named = " ".join(command)
        settles = False
        unknown = [step for step in steps if step not in STEPS]
        if unknown:
            self.red(f"the refusal of {head[:10]} names steps the page does not: {unknown}",
                     "cure")
            raise CureMade
        for step in steps:
            git(clone, *STEPS[step])
        if not has_tree(clone, head):
            # Section 1, The cure holds: a review records the tree of its commit; a refusal
            # where the clone lacks it, and the steps named do not bring it, names none.
            self.red(f"the refusal of {head[:10]} names `{named}`"
                     + (f" after {' then '.join(steps)}" if steps else "")
                     + ", a review of a commit whose tree that clone does not hold", "cure")
            raise CureMade
        if options == ["--full"]:
            self.review(head, repo=repo, main=main)
        elif options[:2] == ["--delta", "--from"] and len(options) == 3:
            self.review(head, start=options[2], repo=repo)
        elif options[:1] == ["--delta"] and len(options) == 2 and options[1] in self.reviews:
            link = self.reviews[options[1]]
            finding = self.finding(repo, head)
            settles = bool(finding and finding.id == link.id)
            if settles and link.tree != tree(clone, head):
                # The same change on another base: review-start shows the finding's own trees.
                shown = json.loads((review_dir(self.home[repo]) / f"{link.id}.json").read_text())
                self.review(shown["head"], after=link.id, reread=True, repo=repo)
            else:
                self.review(head, after=link.id, reread=link.tree == tree(clone, head), repo=repo)
        elif options == ["--integration"] and len(
                git(clone, "rev-list", "--parents", "-1", head).split()) == 3:
            self.review(head, integration=next(reversed(self.reviews), "none"), repo=repo,
                        own_merge=True)
        else:
            self.red(f"the refusal of {head[:10]} names `{named}`, no review review-start makes",
                     "cure")
            raise CureMade
        self.mark("cure-" + options[0].lstrip("-"))
        server = self.server
        server.refusing, server.refuse_on, server.holds, server.cut = set(), [], [], None
        server.before_post = server.after_post = server.after_compare = None
        self.curing = True
        again = self.publish(head, repo=repo, pull=False)
        if settles and again["outcome"] == "refused":
            # Section 1, The cure holds: a re-read settles one finding; what is still open is named.
            following = self.cure_named(repo, head, again, True)
            if following:
                self.make_cure(repo, head, *following)
        if again["outcome"] != ("published" if self.server.governed else "ungoverned"):
            self.red(f"the refusal of {head[:10]} named {' then '.join([*steps, named])}; made "
                     f"so and READY, the same publish answered {again['outcome']}: "
                     f"{again.get('reason')}", "cure")
        raise CureMade

    def meaning(self, repo, head, answer, events, actor, before, blind):
        """Section 4 and section 1, What is refused: `unread`, `withdrawn`, `held` and
        `unconfirmed` are judged by what they mean against the world, never taken at their
        word. Yields (property, why): an `unread`, `withdrawn` or `held` that does not hold
        refused what it had no reason to; an `unconfirmed` that does not hold misreports the
        call. `blind`: the clone cannot walk the commit whole while a mark or a hold stands
        there (*Cannot tell is `pending`*), so no cover of it is shown either way."""
        outcome = answer["outcome"]
        mine = [e for e in events if e.actor == actor]
        if outcome == "unread" and not any(e.action in ("unread", "refused") for e in mine):
            yield "what-is-refused", ("answered unread, yet no request of the call failed and "
                                      "the server refused no POST")
        if outcome == "unconfirmed" and not unconfirmed_holds(events, actor):
            yield "report", ("answered unconfirmed, yet every POST it sent was recorded and "
                             "read back")
        # Section 4: a `failure` is posted only where a failure stands already (*Final*: as
        # the call read the statuses, or another poster's before this one) or where the
        # commit's cover is shown to need a withdrawn review; never where the clone cannot
        # tell (*Cannot tell is `pending`*).
        failed = "failure" in before
        taken = self.taken()
        for e in events:
            if e.action != "post" or e.commit != head or e.state != "failure":
                continue
            if e.actor != actor:
                failed = True
            elif not failed and blind:
                yield "cannot-tell", ("posted failure on a commit the clone cannot walk whole "
                                      "while a mark or a hold stands, and no failure stood")
            elif not failed and not self.needs_withdrawn(repo, head, taken):
                yield "final", ("posted failure without a failure standing or a withdrawn "
                                "review its cover needs")
        if outcome not in ("held", "withdrawn"):
            return
        withdrawn = failed or (not blind and self.needs_withdrawn(repo, head, taken))
        if outcome == "withdrawn" and not withdrawn:
            yield "what-is-refused", ("answered withdrawn without a failure standing or a "
                                      "withdrawn review its cover is shown to need")
        if outcome == "held":
            # Section 1, What is refused: `held` only when a hold in that clone lists a
            # review the commit's cover needs (or may need, where the clone cannot walk it:
            # section 4, `pending`); `withdrawn` comes before it where both hold.
            if withdrawn:
                yield "report", "answered held where withdrawn holds, which comes before it"
            elif not (self.needs_held(repo, head) or (blind and self.holds(repo))
                      or self.may_need_held(repo, head)):
                yield "what-is-refused", ("answered held, yet no standing hold in this clone "
                                          "lists a review its cover needs")

    def owed_held(self, repo):
        """Every review a hold this clone owes lists (`owed`)."""
        return set().union(*(receipts for receipts, _ in self.owed[self.home[repo]].values()))

    def one_base(self, head):
        """The one merge base of the head with R's default branch, or None where there are
        several."""
        bases = git(self.remote, "merge-base", "--all", self.server.tip, head).split()
        return bases[0] if len(bases) == 1 else None

    def takeable(self, head, status, base=None):
        """Section 1, Gate: whether `status` is a `success` the gate can take: it names the
        head's one merge base with the tip (`base`, where the call's own `compare` gave it:
        One observation per head)."""
        if (status or {}).get("state") != "success":
            return False
        base = base or self.one_base(head)
        return base is not None and self.named_base(head, status) == base

    def passed(self, head, status):
        """Section 1, A `success` the gate cannot take claims nothing: a `success` naming a
        base under the head that is no longer its one merge base (the default branch merged
        past it) owes no correction, and nothing that leaves it standing is a fault."""
        named = self.under(head, self.named_base(head, status or {}))
        return named is not None and named != self.one_base(head)

    def stands(self, repo):
        """Section 1, The invariant: whether a mark or a hold stands in the clone."""
        return bool(self.markers(repo) or self.holds(repo))

    def blind(self, repo, head, base=None, held=None):
        """Section 1, Cannot tell is `pending`: the clone holds the commit, no way it walks
        whole shows it with no review of it marked or held there (`held`: what the holds
        list, as they stand now where none is given), and it
        cannot walk the rest (`walk`), at `base` (each merge base R names, where none is
        given)."""
        if not self.in_clone(repo, head) or self.cut_kind(repo) is None:
            return False
        bases = [base] if base else git(self.remote, "merge-base", "--all", self.server.tip,
                                        head).split()
        held = self.held(repo) if held is None else held
        return any(not self.walk(repo, head, b, self.markers(repo), held).told for b in bases)

    def asks(self, repo, head, base=None, held=None):
        """Section 1, An answer keeps its stop (F9): whether an answer on `head` at `base`
        (each merge base R names, where none is given) names a question, from this clone's
        own walk (`Walk.asks`), with the holds as the call read them (`held`)."""
        if not self.in_clone(repo, head) or self.cut_kind(repo) is None:
            return False
        bases = [base] if base else git(self.remote, "merge-base", "--all", self.server.tip,
                                        head).split()
        held = self.held(repo) if held is None else held
        return any(self.walk(repo, head, b, self.markers(repo), held).asks for b in bases)

    def walk(self, repo, head, base, marks, held=()):
        """Section 1, Cannot tell is `pending`, from the world (`Ways.at`), never from the
        rule's answer: how this clone walks `head` at `base` (`Walk`). `shown`: one way
        covers it with no review of `marks` or `held` (the clone's marks and what its holds
        list) and the clone walks that way whole; `live_whole`: that walk, with the marks
        and the holds, is whole. `whole`: the walk with `marks` marked and
        the holds lifted, which tells `held` from `false`, is whole, every question it asks
        answered from the clone's objects alone ("whole" is the walk with the marks: the
        read of 0378cc0, F8); `marks_way`: that walk finds a way. `free_way`: one way covers
        it with every review read as unmarked, walked whole (the rest of that walk need not
        be); `free_whole`: that walk is whole too. A question is answered where both whole walks of the count answer
        (`count_here`), the clone holds the tree of each commit a way is judged at, and git
        merges each merge of rules 2 and 3 from the clone's objects alone, in a store of its
        own that borrows them (a result it writes is never one the clone holds). An object
        missing where no question asks for it unshows nothing and leaves the walk whole."""
        if self.count_here(repo, base, head) is None:
            return Walk(False, False, False, False, False, False)
        clone = self.home[repo]
        ways = self.ways_of(self.place(repo))
        known = {}

        def holds(oid):
            if oid not in known:
                known[oid] = not invoke(clone, "cat-file", "-e", oid,
                                        codes=range(256)).returncode
            return known[oid]

        with tempfile.TemporaryDirectory(dir=self.root) as scratch:
            git(scratch, "init", "-q", "--bare")
            env = {**os.environ,
                   "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(git_dir(clone) / "objects")}
            merged = {}

            def merges(left, right):
                if (left, right) not in merged:
                    result = invoke(scratch, "merge-tree", "--write-tree", left, right,
                                    codes=range(256), env=env)
                    merged[left, right] = (result.returncode in (0, 1)
                                           and bool(result.stdout.strip()))
                return merged[left, right]

            def visit(commit, origin):
                return holds(self.facts.tree(commit)) and holds(self.facts.tree(origin))

            def whole(live):
                # The whole traversal goes on as the world's graph has it; what the clone
                # could not answer on the way is kept.
                asked = []

                def asks(answer):
                    def question(*args):
                        asked.append(answer(*args))
                        return True
                    return question

                ways.at(head, base, live, can_merge=asks(merges), can_visit=asks(visit))
                return all(asked)

            return Walk(
                shown=ways.at(head, base, ways.mask(set(marks) | set(held)),
                              can_merge=merges, can_visit=visit)[0],
                live_whole=whole(ways.mask(set(marks) | set(held))),
                whole=whole(ways.mask(marks)),
                marks_way=ways.at(head, base, ways.mask(marks), can_merge=merges,
                                  can_visit=visit, findings=False)[0],
                free_way=ways.at(head, base, ways.mask(()), can_merge=merges,
                                 can_visit=visit, findings=False)[0],
                free_whole=whole(ways.mask(())))

    def covers_here(self, repo, head, base, gone):
        """Whether this clone shows `head` covered at `base` with `gone` marked: by its ways
        where it walks the commit whole, else by a way it walks whole (`walk`)."""
        if self.cut_kind(repo) is None:
            return self.covering(repo, head, base, gone)[0]
        walk = self.walk(repo, head, base, gone)
        return self.covering(repo, head, base, gone)[0] if walk.whole else walk.shown

    def cannot_tell(self, repo, head, answer, events, actor, before, first, observed, blind,
                    base):
        """Section 1, Cannot tell is `pending`, and section 4's `pending`, for one `publish`:
        where the clone cannot tell while a mark or a hold stands (`blind`: no way it walks
        whole shows the commit, and it cannot walk the rest),
        no `success` is posted and none is published; where the newest as the call first read
        it (`first`) was a `success` the gate can take, the call answers `pending` (or `held`,
        the hold's, where a hold stands), and a `pending` is the newest as it last read it
        (`observed`), unless a failure stood (*Final* puts it back) or the answer's
        `unconfirmed` or `unread` holds; where none was, it refuses. `pending` in any other
        world says what does not hold."""
        outcome = answer["outcome"]
        if outcome == "raised":
            return
        name = self.home[repo].name

        def red(why):
            self.red(f"publish {head[:10]} {why}", "cannot-tell")

        if not blind:
            if outcome == "pending":
                red(f"answered pending, yet {name} can walk it whole or no mark or hold "
                    "stands there")
            return
        self.mark("cannot-tell-publish")
        mine = [e for e in events if e.actor == actor]
        if outcome in ("published", "ungoverned") or any(
                e.action == "post" and e.state == "success" for e in mine):
            red(f"answered {outcome} in {name}, which cannot walk it whole while a mark or a "
                "hold stands there")
            return
        if not self.takeable(head, first, base):
            if outcome == "pending":
                red("answered pending where no success the gate can take was the newest: "
                    "that is a refusal")
            return
        if "failure" in before or any(e.action == "post" and e.actor != actor
                                      and e.commit == head and e.state == "failure"
                                      for e in events):
            return
        if outcome in ("pending", "held"):
            if observed.get("state") != "pending":
                red(f"answered {outcome} and left {observed.get('state')!r} the newest as it "
                    "last read it")
        elif not ((outcome == "unread" and any(e.action in ("unread", "refused") for e in mine))
                  or (outcome == "unconfirmed" and unconfirmed_holds(events, actor))):
            red(f"answered {outcome} over a success the gate can take, in {name}, which cannot "
                "walk it whole while a mark or a hold stands there: pending")

    def needs_held(self, repo, head, base=None, held=None):
        """Section 1, Held: whether the commit's cover here, at `base` (the merge base R
        names, when one), needs a review a standing hold in this clone lists (or `held`):
        covered with the clone's marks, and not with the held reviews as well."""
        held = self.held(repo) if held is None else held
        base = base or self.one_base(head)
        if base is None:
            return False
        if not held:
            return False
        marks = self.markers(repo)
        return self.necessary(repo, head, base, held, prior=marks)

    def may_need_held(self, repo, head):
        """Section 1, What is refused: a cover that may need a held review, where the clone
        cannot walk it (the read of 0378cc0, F9): no way the clone walks shows the commit at
        the merge base R names, its walk with the marks and the holds meets an object the
        clone lacks, and its walk with the holds lifted finds a way."""
        base = self.one_base(head)
        held = self.held(repo)
        if base is None or not held or not self.in_clone(repo, head):
            return False
        walk = self.walk(repo, head, base, self.markers(repo), held)
        return not walk.shown and not walk.live_whole and walk.marks_way

    def held_success(self, repo, head, answer, events, actor, observed):
        """Section 1, Held (i): `publish` in a clone where a hold stands never ends with
        `success` the newest on a commit whose cover needs a held review, at the base that
        success names; where one was the newest a `pending` is afterwards. The answer
        excuses it as Withdrawn (c)'s does: `unconfirmed` for a POST not confirmed,
        `unconfirmed` or `unread` for a request of the call that failed or was refused."""
        outcome = answer.get("outcome")
        status = observed
        # The holds that stand and those a stopped call owes though the rule wrote none.
        held = self.held(repo) | self.owed_held(repo)
        if (outcome == "raised" or status.get("state") != "success" or not held
                or self.passed(head, status)):
            return
        mine = [e for e in events if e.actor == actor]
        if outcome in ("unconfirmed", "unread") and (
                any(e.action in ("unread", "refused") for e in mine)
                or (outcome == "unconfirmed" and unconfirmed_holds(events, actor))):
            return
        base = self.under(head, self.named_base(head, status))
        if self.needs_held(repo, head, base, held):
            which = ("a hold there lists" if self.needs_held(repo, head, base)
                     else "the hold a stopped withdrawal there owes lists, no hold file standing")
            self.red(f"after publish, {head[:10]} keeps success the newest in "
                     f"{self.home[repo].name} on a review {which} ({outcome})", "held")
        # Withdrawn (c) in the window: the success needs a review the whole call of a
        # stopped withdrawal takes, before that call is run again (the false success the
        # hold is there to refuse, whatever the hold lists besides).
        for commit, (_, takes) in self.owed[self.home[repo]].items():
            if self.needs_held(repo, head, base, takes):
                rests = sorted(self.covering(repo, head, base or self.one_base(head),
                                             self.markers(repo))[1] & takes)
                self.red(f"after publish, {head[:10]} keeps success the newest in "
                         f"{self.home[repo].name} on {', '.join(r[:10] for r in rests)}, "
                         f"which the whole withdraw of {commit[:10]} takes, before that "
                         f"withdrawal is run again ({outcome})", "withdrawn-c")

    def needs_withdrawn(self, repo, head, taken):
        """Ask the independent ways on R's whole graph, even if the clone lacks a blob."""
        base = self.one_base(head)
        return bool(base and taken and self.covering(repo, head, base)[0]
                    and not self.covering(repo, head, base, taken)[0])

    def taken(self):
        """What withdrawals took (section 1, Withdrawn (b)), as the oracle counts it: the set
        each withdrawal that ended `withdrawn` takes, and of each that ended before writing
        all its marks, or is still running (a call made inside it), what it marked of its
        set. Never the marks the rule wrote as such."""
        running = [self.markers(repo) & need for repo, need in self.inflight]
        return self.withdrawn.union(*self.pending.values(), *running)

    def taken_here(self, repo):
        """What withdrawals in this clone on this machine took."""
        place = self.place(repo)
        return {rid for rid in self.taken() if self.made.get(rid) == place}

    def refusal_kinds(self, repo, head):
        """Section 1, What is refused: None when the evidence for what lands is not complete
        (the refusal is the rule's to make), else the kinds of the closed list (KINDS) that
        the world built here; an empty set is a refusal of a kind no one named."""
        result = landing(self.remote, self.server.tip, head)
        gone = self.taken() | self.off_base(head)
        everything = [r for r in self.reviews.values() if r.id not in gone]
        if not result.changes or result.missing(everything, set()):
            return None
        place = self.place(repo)
        here = [r for r in everything if self.made[r.id] == place]
        kinds = set()
        if result.missing([r for r in here if r.id not in self.placeless], set()):
            if not result.missing(here, set()):
                kinds.add("receipt-1.22.1")
            elif not result.missing([r for r in everything if self.made[r.id][0] == place[0]],
                                    set()):
                kinds.add("copy-review" if self.home[repo] in self.cloned else "copy-clone")
            else:
                kinds.add("copy-machine")
        lacking = self.lacks(repo, head)
        if lacking:
            kinds.add(lacking)
        if self.several_bases(repo, head):
            kinds.add("several-bases")
        stray = self.across_merge(repo, head)
        if stray and result.missing([r for r in everything if r.id not in stray], set()):
            # Only where the stray chains are what the evidence lacks without (the read of
            # dd87f70, S2): a head that also holds the cure's delta is not in that shape.
            kinds.add("delta-across-merge")
        if head in self.rewritten:
            kinds.add(self.rewritten[head])
        if self.needs_held(repo, head):
            kinds.add("held")
        if self.closed_by_finding(repo, head):
            kinds.add("open-finding")
        assert kinds <= KINDS, kinds
        return kinds

    def closed_by_finding(self, repo, head):
        """Covered by its evidence here, and not with the open findings of this place."""
        base = self.one_base(head)
        marks = self.markers(repo) | self.held(repo)
        return (base is not None and self.covering(repo, head, base, marks, findings=False)[0]
                and not self.covering(repo, head, base, marks)[0])

    def off_base(self, head):
        """Section 1, What is refused: the reviews made against a main the head is no longer
        built on. A merge back that brings a commit of the head's own history into main
        moves the head's merge base without the head moving; a review made before it was
        made against the old base, and the claim that such evidence is published does not
        reach it (the design's section 4: `publish` judges at the new base). A head that
        contains the merge back moved itself, and its reviews keep their main."""
        off = set()
        order = list(self.reviews)
        for count, old, new in self.backs:
            if invoke(self.remote, "merge-base", "--is-ancestor", new, head,
                      codes=(0, 1)).returncode == 0:
                continue
            before = sorted(git(self.remote, "merge-base", "--all", old, head).split())
            after = sorted(git(self.remote, "merge-base", "--all", new, head).split())
            if before != after:
                off.update(order[:count])
        return off

    def across_merge(self, repo, head):
        """Section 1, What is refused: every review of every read chain of this place to
        the head's tree from the tree of a commit between the base R names and the head
        that a merge of the default branch into the work left below the base (its merge
        base with the base has not the base's tree): a delta that continues a review from
        before that merge, which `covers`' rule 1b cannot start from, and what continues
        it. Its cure is a delta from the merge."""
        bases = git(self.remote, "merge-base", "--all", self.server.tip, head).split()
        if len(bases) != 1:
            return set()
        origin = git(self.remote, "rev-parse", bases[0] + "^{tree}")
        below = set()
        for c in between(self.remote, bases[0], head):
            forked = git(self.remote, "merge-base", "--all", c, bases[0]).split()
            if c != head and not (len(forked) == 1 and git(
                    self.remote, "rev-parse", forked[0] + "^{tree}") == origin):
                below.add(git(self.remote, "rev-parse", c + "^{tree}"))
        mine = git(self.remote, "rev-parse", head + "^{tree}")
        ways = self.ways_of(self.place(repo))
        stray = set()
        for start in below:
            # Every read chain from below to the head's tree, every review of the place read
            # as unmarked.
            stray |= ways.links(start, mine) or set()
        return stray

    def tells_several(self, repo, head):
        """Section 1, No success the gate can never take: the head has several merge bases
        with the tip, and this clone can tell (its count from the base the server names
        differs from the server's `ahead_by`; a count it cannot make is another refusal)."""
        bases = sorted(git(self.remote, "merge-base", "--all", self.server.tip, head).split())
        if len(bases) < 2:
            return False
        named = bases[self.server.seed % len(bases)]
        local = self.count_here(repo, named, head)
        return local is not None and local != len(between(self.remote, self.server.tip, head))

    def count_here(self, repo, base, head):
        """The clone's exact count of the head's commits its base lacks, as its objects alone
        give it: two whole walks in an empty repository that borrows the clone's object
        store, as the rule's sandbox walks (a shallow file ends no walk there; a missing
        parent fails it). None when a walk fails."""
        lens = self.root / "lens.git"
        if not lens.exists():
            git(self.root, "init", "-q", "--bare", str(lens))
        env = {**os.environ,
               "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(git_dir(self.home[repo]) / "objects")}
        walks = [invoke(lens, "rev-list", rev, codes=range(256), env=env) for rev in (base, head)]
        if any(walk.returncode for walk in walks):
            return None
        gone = set(walks[0].stdout.split())
        return len([c for c in walks[1].stdout.split() if c not in gone])

    def never_taken(self, head, answer, events, actor, before):
        """Section 1, No success the gate can never take: `publish` refuses a head with
        several merge bases that the clone can tell (or a request of it fails first), posts
        no success, and names no review: no review makes it land, merging the default
        branch again does, and the refusal says both."""
        self.mark("several-bases-told")
        outcome = answer["outcome"]
        if any(e.action == "post" and e.state == "success" and e.actor == actor
               for e in events):
            self.red(f"publish {head[:10]} posted a success on a head with several merge "
                     "bases, which the gate never takes", "gate-never-takes")
        independent = "failure" in before or any(
            e.action == "post" and e.actor != actor and e.commit == head and e.state == "failure"
            for e in events)
        if independent and outcome in ("withdrawn", "unconfirmed") and not CURE.search(answer.get("reason") or ""):
            return
        if outcome not in ("refused", "unread", "raised"):
            self.red(f"publish {head[:10]} answered {outcome} on a head with several merge "
                     "bases the clone can tell, instead of refusing it", "gate-never-takes")
        reason = answer.get("reason") or ""
        if outcome == "refused" and CURE.search(reason):
            self.red(f"publish {head[:10]} refused a head with several merge bases naming a "
                     f"review, which makes nothing land: {reason}", "gate-never-takes")
        branch = re.escape(self.server.branch)
        if outcome == "refused" and not (
                re.search(r"\bseveral merge bases\b", reason)
                and re.search(rf"\bmerge {branch} into it again\b", reason)):
            self.red(f"publish {head[:10]} refused a head with several merge bases without "
                     f"saying so and that merging {self.server.branch} into it again is what "
                     f"lands it: {reason}", "gate-never-takes")

    def several_bases(self, repo, head):
        """S3: the head has several merge bases against the default branch, and the count
        from the base the server names differs between the clone and the server."""
        bases = sorted(git(self.remote, "merge-base", "--all", self.server.tip, head).split())
        if len(bases) < 2:
            return False
        named = bases[self.server.seed % len(bases)]
        local = self.count_here(repo, named, head)
        return local is None or local != len(between(self.remote, self.server.tip, head))

    def lacks(self, repo, head, base=None):
        """Whether this clone lacks an object the judgement needs: a commit the head or a
        merge base reaches (the count is two whole walks, and a walk needs every commit
        under it), or a tree or blob of a commit from the merge base R names to the head or
        of a parent of one. `partial` or `shallow` when the clone is one, `object-gone` when
        it is neither and an object was taken out of it (the eleventh block's cut,
        `mo-missing-blob`); None when it lacks none."""
        clone = self.home[repo]
        kind = self.cut_kind(repo)
        if kind is None:
            return None
        bases = [base] if base else git(self.remote, "merge-base", "--all", self.server.tip, head).split()
        gone = set().union(*(git(self.remote, "rev-list", base).split() for base in bases))
        needed = {head, *bases}
        for line in git(self.remote, "rev-list", "--parents", head).splitlines():
            if line.split()[0] not in gone:
                needed.update(line.split())
        walked = set(git(self.remote, "rev-list", head, *bases).split())
        known = git(clone, "cat-file", "--batch-check",
                    data="\n".join(sorted(needed | walked)) + "\n")
        if any(line.endswith(" missing") for line in known.splitlines()):
            return kind
        objects = git(clone, "rev-list", "--objects", "--missing=print", "--no-walk",
                      *sorted(needed))
        return kind if any(line.startswith("?") for line in objects.splitlines()) else None

    def cut_kind(self, repo):
        """How this clone can lack an object: `partial`, `shallow`, `object-gone` (neither,
        while an object `remove_object` took out is not put back), or None: it holds every
        object R reaches from what it holds."""
        clone = self.home[repo]
        if invoke(clone, "config", "--get", "remote.origin.promisor",
                  codes=(0, 1)).stdout.strip() == "true":
            return "partial"
        if git(clone, "rev-parse", "--is-shallow-repository") == "true":
            return "shallow"
        return "object-gone" if self.taken_out else None

    def marked_success(self, repo, head, answer, command, events=(), actor=None, *,
                       observed=None):
        """Section 1, Withdrawn (c): in the clone that holds the marks, `publish` never ends
        with `success` the newest on a commit whose verdict needs a withdrawn review. The
        answer excuses a success left standing only when its meaning holds in that call:
        `unconfirmed` for a POST of the call not confirmed, `unconfirmed` or `unread` for a
        request of the call that failed or was refused; a `success` that claims nothing
        (`passed`) owes nothing."""
        outcome = answer.get("outcome")
        status = observed if observed is not None else self.server.newest(head)
        if (outcome == "raised" or status.get("state") != "success"
                or self.passed(head, status)):
            return
        mine = [e for e in events if e.actor == actor]
        if outcome in ("unconfirmed", "unread") and (
                any(e.action in ("unread", "refused") for e in mine)
                or (outcome == "unconfirmed" and unconfirmed_holds(events, actor))):
            return
        result = landing(self.remote, self.server.tip, head)
        here = self.taken_here(repo)
        # The red is this clause's when the head is green without what withdrawals in this
        # clone took and not with it.
        gone = self.taken()
        if (here and result.missing(self.reviews.values(), gone)
                and not result.missing(self.reviews.values(), gone - here)):
            self.red(f"after {command}, {head[:10]} keeps success the newest in "
                     f"{self.home[repo].name} on a review withdrawn there ({outcome})",
                     "withdrawn-c")

    def markers(self, repo):
        return {json.loads(marker.read_text())["id"]
                for marker in review_dir(self.home[repo]).glob("*.withdrawn.json")}

    def holds(self, repo):
        """Section 2: the clone's standing holds, its hold files, by commit: what each says
        (None where the file is not a JSON object)."""
        found = {}
        for path in sorted(review_dir(self.home[repo]).glob("*.hold.json")):
            try:
                data = json.loads(path.read_text())
            except ValueError:
                data = None
            found[path.name[:-len(".hold.json")]] = data if isinstance(data, dict) else None
        return found

    @staticmethod
    def hold_fields(holds):
        """Section 2 (INTERFACE e83): each hold's `id` (16 hex digits) and `origin`
        (machine label, real common git directory), by commit, from its file as bytes or as
        read; None for either where the file names none (an origin without a label is no
        full origin)."""
        found = {}
        for commit, data in holds.items():
            if isinstance(data, (bytes, str)):
                try:
                    data = json.loads(data)
                except ValueError:
                    data = None
            data = data if isinstance(data, dict) else {}
            hold_id, origin = data.get("id"), data.get("origin")
            origin = origin if isinstance(origin, dict) else {}
            machine, path = origin.get("machine"), origin.get("git_dir")
            found[commit] = (
                hold_id if isinstance(hold_id, str) and re.fullmatch(r"[0-9a-f]{16}", hold_id)
                else None,
                (machine, path) if isinstance(machine, str) and machine
                and isinstance(path, str) and path else None)
        return found

    @classmethod
    def hold_ids(cls, holds):
        """Each hold's `id`, by commit; None where the file names none."""
        return {commit: hold_id for commit, (hold_id, _) in cls.hold_fields(holds).items()}

    def hold_urls(self, holds):
        """Section 4 (INTERFACE e83): the `target_url` of each hold's `pending`, by commit:
        the hold's place from its file, its `id` and its `origin`, so every `pending` of one
        hold carries one URL wherever it was posted. None where the hold has no valid id or
        no full origin (*Limits of the hold*, L7)."""
        return {commit: hold_url(self.server.name, commit, hold_place(hold_id, *origin))
                if hold_id and origin else None
                for commit, (hold_id, origin) in self.hold_fields(holds).items()}

    def at_origin(self, repo, holds, commit):
        """Section 1, Held (iii) (INTERFACE e83, e84 L4): whether the hold of `commit` among
        `holds` was written at this call's place, its machine label and the real path of its
        common git directory (`place`), as a receipt's `origin`, and names its `id`; a hold
        without a valid id or a full origin is at none: every `withdraw` stops on it."""
        hold_id, origin = self.hold_fields(holds).get(commit, (None, None))
        return hold_id is not None and origin is not None and origin == self.place(repo)

    @staticmethod
    def is_hold_status(status, commit, url):
        """Section 4: whether `status` is the `pending` the hold of `commit` posts, its
        `target_url` `url` (`hold_urls`; a hold that names no id posts no `pending` of its
        own)."""
        return (url is not None and status.get("state") == "pending"
                and status.get("description") == hold_pending(commit)
                and status.get("target_url") == url)

    def held_as_read(self, repo, before):
        """Section 1, Cannot tell, "stands as the call read the clone" (INTERFACE e73): every
        review a hold lists that stood when the call read the clone (`before`: each hold's
        bytes then, by commit; a hold the call itself ends counts, since it judges before
        it removes it) or stands now."""
        found = set(self.held(repo))
        for data in before.values():
            try:
                parsed = json.loads(data)
            except ValueError:
                continue
            if isinstance(parsed, dict):
                found.update(r for r in parsed.get("reviews") or () if isinstance(r, str))
        return found

    def held(self, repo):
        """Section 1, Held: every review a standing hold in the clone lists."""
        return {rid for data in self.holds(repo).values() if data
                for rid in data.get("reviews") or () if isinstance(rid, str)}

    def hold_bytes(self, repo):
        return {path.name[:-len(".hold.json")]: path.read_bytes()
                for path in review_dir(self.home[repo]).glob("*.hold.json")}

    def receipt_ids(self, repo):
        """Section 2: the ids of the receipt files in the clone's review directory."""
        return {path.name[:-len(".receipt.json")]
                for path in review_dir(self.home[repo]).glob("*.receipt.json")}

    def in_clone(self, repo, commit_id):
        return exists(self.home[repo], commit_id)

    def unanswerable(self, repo, head):
        """Section 1, Held: whether this clone may leave a question of the judgement of
        `head` unanswered: it lacks the commit or an object R reaches from it. A clone that
        holds every one answers every question the traversal asks (the decision's section
        3: an answer git gives is true, whatever the dates)."""
        oids = sorted({line.split()[0] for line in
                       git(self.remote, "rev-list", "--objects", head).splitlines() if line})
        known = git(self.home[repo], "cat-file", "--batch-check",
                    data="\n".join(oids) + "\n")
        return any(line.endswith(" missing") for line in known.splitlines())

    def names_holds(self, repo, answer):
        """Section 1, Held (iv), and section 4: an answer's `holds` are the clone's standing
        holds when the call ends, oldest first, each with its commit, reason, reviews and
        the cure; [] when none stands. Why not, or None."""
        named = answer.get("holds")
        standing = self.holds(repo)
        if not isinstance(named, list):
            return f"answered without a `holds` list, {len(standing)} hold(s) standing"
        want, at = [], {}
        for commit_id, data in standing.items():
            data = data or {}
            at[commit_id] = str(data.get("at"))
            want.append((commit_id, data.get("reason"), sorted(data.get("reviews") or ()),
                         hold_cure(commit_id)))
        got = []
        for entry in named:
            if not isinstance(entry, dict):
                return f"named {entry!r} among its holds"
            got.append((entry.get("commit"), entry.get("reason"),
                        sorted(map(str, entry.get("reviews") or ())), entry.get("cure")))
        if sorted(map(repr, got)) != sorted(map(repr, want)):
            return (f"named the holds {[(g[0] or '')[:10] for g in got]} where "
                    f"{[w[0][:10] for w in want]} stand, or not each with its reason, reviews "
                    "and the cure")
        times = [at[g[0]] for g in got]
        if times != sorted(times):
            return "named its holds out of the order they were written in"
        return None

    def pendings(self, repo, command, head, events, actor, commits, *, blind=()):
        """Section 1, Held (iv), and Cannot tell is `pending`: a `pending` the call posted is
        a hold's (`commits`: the clone's holds before or after the call, each with its `id`),
        described as that hold's withdrawal not complete and the cure, its `target_url`
        naming that hold's id (INTERFACE e79); or, on a commit the clone cannot walk whole
        while a mark or a hold stands (`blind`), the fetch's (`RECOVERY`)."""
        for e in events:
            if e.actor != actor or e.action != "post" or e.state != "pending":
                continue
            if command == "withdraw" and e.status["description"] == released_pending(
                    head, e.commit):
                continue  # Held (iii): judged by `released_heads`
            if e.status["description"] == RECOVERY:
                if e.commit not in blind:
                    self.red(f"{command} {head[:10]} posted the fetch's pending on "
                             f"{e.commit[:10]}, which {self.home[repo].name} can walk whole "
                             "or where no mark or hold stands", "cannot-tell")
                continue
            if not commits:
                self.red(f"{command} {head[:10]} posted pending on {e.commit[:10]} with no "
                         f"hold standing in {self.home[repo].name}", "held")
            elif not any(self.is_hold_status(e.status, c, url)
                         for c, url in commits.items()):
                self.red(f"{command} {head[:10]} posted pending on {e.commit[:10]} described "
                         f"{e.status['description']!r} at {e.status.get('target_url')!r}, not "
                         "a standing hold's withdrawal, the cure and that hold's id",
                         "never-silent")

    def judged_at(self, repo, head, history=None, compared=None):
        """Section 1, Withdrawn (b): the bases a commit's success is judged at. The base R
        names now, unless this clone can tell that the commit has several merge bases (as
        `publish` judges nothing there); and each base a `success` on it names, whoever
        posted it, read by the rule's own parser, when that base is under the commit. At
        each, what counts is every way it is covered there (`covering`)."""
        judged = []
        if compared is not None:
            count = self.count_here(repo, compared.base, head)
            if count is None or count == compared.ahead:
                judged.append(compared.base)
        else:
            bases = sorted(git(self.remote, "merge-base", "--all", self.server.tip, head).split())
            if bases and not self.tells_several(repo, head):
                judged.append(bases[self.server.seed % len(bases)])
        if history is None:
            history = self.server.history.get(head, ())
        for status in history:
            if status["context"] != "verify/verdict" or status["state"] != "success":
                continue
            named = self.under(head, self.named_base(head, status))
            if named and named not in judged:
                judged.append(named)
        return judged

    def under(self, head, base):
        """The base when it is a commit under the head (a base that is not names none)."""
        if base and invoke(self.remote, "merge-base", "--is-ancestor", base, head,
                           codes=(0, 1, 128)).returncode == 0:
            return base
        return None

    def before_call(self):
        """Every commit's statuses as they stand now: an open head is judged from these as
        they stood before the call (Withdrawn (b), Afterwards)."""
        return {commit: list(statuses) for commit, statuses in self.server.history.items()}

    def judged_open(self, head, before=None):
        """Section 1, Withdrawn (b), Afterwards: the base an open head other than the named
        commit is judged at, and what it shows there. A `success` is true or not at the base
        it names: the base named by the newest `success` on it that names one under it (a
        `success` that names none, or a base not under the head, is passed over); else the
        base R names now, as the head lands (`landing`). Read from `before` (the statuses
        as they stood before the call) where it holds the head; where the call judging it
        made a `compare` of it, the base that gave (`compared`). None when no `success`
        names a base and R does not name one base."""
        history = before if before is not None and head in before else self.server.history
        for status in history.get(head, ()):
            if status["context"] != "verify/verdict" or status["state"] != "success":
                continue
            named = self.under(head, self.named_base(head, status))
            if named:
                return named, shown(self.remote, named, head)
        if head in self.compared:
            # Section 1, One observation per head: the base the call's own `compare` gave,
            # as the head lands on the tip it answered against.
            base, tip = self.compared[head]
            return base, landing(self.remote, tip, head)
        bases = git(self.remote, "merge-base", "--all", self.server.tip, head).split()
        if len(bases) != 1:
            return None
        return bases[0], landing(self.remote, self.server.tip, head)

    def ways_of(self, place):
        """The oracle's ways over one place's reviews (`Ways`): those made in that clone on
        that machine that state their place; with `place` None, every review of the world,
        wherever it was made."""
        key = (place, len(self.reviews))
        if key not in self.built:
            self.built[key] = Ways([r for r in self.reviews.values()
                                    if place is None or (self.made[r.id] == place
                                                         and r.id not in self.placeless)],
                                   self.kinds, self.facts)
        return self.built[key]

    def covering(self, repo, commit, base, marks=(), findings=True):
        """Section 1, Withdrawn (b): whether the commit is covered at `base` with `marks`
        marked, and the reviews of every way, by this place's reviews (`repo`), as `covers`
        reads them; or, with `repo` None, by every review of the world wherever it was made
        (the claim after a withdrawal is the world's: a success that a chain through a
        withdrawn review alone made true is red, whichever clones its links were read in).
        The one judgment of a commit: for what a withdrawal takes (no marks), and for an
        open head, which a withdrawal fails where it is covered without what was withdrawn
        and not with it."""
        ways = self.ways_of(None if repo is None else self.place(repo))
        held, mask = ways.at(commit, base, ways.mask(marks), findings=findings)
        return held, ways.ids(mask) if held else set()

    def takes(self, repo, head, bases):
        """Section 1, Withdrawn (b), from the world: the one set the commit's withdrawal
        takes, every review of every way it is covered at each base it is judged at
        (`bases`, `judged_at`), every review of the place read as unmarked, and with each
        review a re-read settled, the re-read (*Ended*). Never the marks the rule wrote."""
        taken = set()
        for base in bases:
            taken |= self.covering(repo, head, base, findings=False)[1]
        return frozenset(taken)

    def withdraw_cut(self, head, repo):
        """stopped-withdrawal-decision.md section 5, the generator's draw: the clone cut
        before a `withdraw` (one object it holds taken out: the named commit, as one not
        fetched; a commit of its line; or a tree or blob the line brought), the call, a
        `publish` of each other open head the clone holds while the cut stands (none may
        post a success on a held review), the object put back byte for byte, the same call
        again (its marks the oracle's set) and a `publish` of each head it lists to publish
        again. Returns the second call's answer."""
        rand, self.object_cut = self.object_cut, None
        clone = self.home[repo]
        oid, kind = None, rand.choice(("commit", "line", "object"))
        if exists(clone, head):
            bases = git(self.remote, "merge-base", "--all", self.server.tip, head).split()
            line = between(self.remote, bases[0], head)[1:] if len(bases) == 1 else []
            known = set(git(clone, "rev-list", "--objects", "--no-object-names",
                            head, *(["--not", bases[0]] if len(bases) == 1 else [])).split())
            objects = sorted(known - set(between(self.remote, bases[0], head))) if (
                len(bases) == 1) else []
            oid = (head if kind == "commit" else rand.choice(line) if kind == "line" and line
                   else rand.choice(objects) if kind == "object" and objects else None)
        if oid is None:
            return self.withdraw(head, repo=repo)
        if kind == "object":
            self.mark("object-cut-" + git(clone, "cat-file", "-t", oid))
        removed = self.remove_object(repo, oid)
        self.mark("object-cut-" + kind)
        self.withdraw(head, repo=repo)
        for pull in self.server.open():
            if pull["head"] != head and exists(clone, pull["head"]):
                self.publish(pull["head"], repo=repo, pull=False)
        self.put_back(repo, removed)
        answer = self.withdraw(head, repo=repo)
        for other in answer.get("republish") or ():
            self.mark("republished")
            self.publish(other, repo=repo, pull=False)
        return answer

    def withdraw(self, head, *, repo=None):
        """`withdraw` from a clone, judged: what it must withdraw is computed from the
        world (`takes`), never named by the history."""
        if self.object_cut and self.subject is None:
            return self.withdraw_cut(head, repo or self.dev)
        repo = self.door(repo or self.dev)
        place = self.place(repo)
        held = exists(self.remote, head)
        unread = self.server.unread
        before = self.markers(repo)
        bases = self.judged_at(repo, head) if held else []
        takes = self.takes(repo, head, bases)
        # What earlier withdrawals took, before this call (section 1, Withdrawn (b)).
        prior = self.withdrawn.union(*self.pending.values())
        # And what the calls running around this one had marked of theirs.
        taken = self.taken()
        start = len(self.server.status_events)
        actor = self.server.actor
        # While the call runs, a mark it wrote of any set it may take is taken (`taken`).
        self.inflight.append((repo, takes))
        before_call = self.before_call()
        listed = len(self.server.listed)
        frame = dict(marked=set(), failed=set(), holds=set())
        self.calls.append(frame)
        holds_before = self.hold_bytes(repo)
        receipts = self.receipt_ids(repo)
        publish_before, self.last_command = self.last_command, None
        kill, self.kill_next = self.kill_next, None
        try:
            with killed_at(self.root, kill) as writes:
                answer = self.ask("withdraw", repo, head, "review retracted", self.server,
                                  machine=place[0])
        except Killed:
            self.killed(repo, head, before, receipts, takes)
            raise
        finally:
            self.inflight.pop()
            self.calls.pop()
        if answer["outcome"] == "busy":
            # Judged in `ask`: it read, posted and wrote nothing, so nothing more holds of it.
            self.last_command = publish_before
            self.outcomes.append(("withdraw", repo.name, head, "busy", (), (), (), ()))
            self.events.append(f"{place[0]}/{repo.name} withdraw {head[:8]} busy")
            return answer
        self.call_writes = writes["count"]
        self.last_command = ("withdraw", self.home[repo], head, answer)
        events = self.server.status_events[start:]
        # Section 1, Cut off, then run again: a success another caller put on a head before
        # the call read what it judges that head from came, for the call, before it; each
        # open head is judged from its statuses as the call read them (`as_read`). A post
        # after the call's last read of a head came, for the call, after it: the call left
        # that head as it last read it (`as_last_read`), and its answer speaks of that read.
        # The named failure is posted *before* the base history. Use the
        # first actual history read following a successful compare, excluding
        # a readback after an earlier failed request.
        compared = None
        for i, event in enumerate(events):
            if event.actor != actor:
                continue
            if event.action == "unread" or event.action == "refused":
                break
            if event.commit != head:
                continue
            if event.action == "compare":
                compared = event
            if event.action == "read" and compared:
                history = list(before_call.get(head, ()))
                history.extend(e.status for e in events[:i] if e.action == "post" and e.commit == head)
                bases = self.judged_at(repo, head, history, compared)
                takes = self.takes(repo, head, bases)
                break
        read_at = self.read_at(actor, start, listed, events)
        last_at = self.last_at(actor, start, listed, events)
        seen = self.as_read(before_call, events, actor, read_at)
        last = self.as_last_read(before_call, events, last_at)
        # Section 1, One observation per head: each head judged at the call's own `compare`
        # of it, and, where the call read the open heads' list, only the heads it showed.
        compared_before = self.compared
        self.compared = {e.commit: (e.base, e.tip) for e in events
                         if e.actor == actor and e.action == "compare"}
        read_list = any(who == actor for who, _, _ in self.server.listed[listed:])
        # A failure another poster put on a head before the call's last read of it, not
        # over a failure of the call's own: final there (*Final*).
        independent, own_failure = set(), set()
        for i, event in enumerate(events):
            if event.action != "post" or event.state != "failure":
                continue
            if event.actor == actor:
                own_failure.add(event.commit)
            elif event.commit not in own_failure and i < (last_at(event.commit) or 0):
                independent.add(event.commit)
        stops, blind = self.blind_heads(repo, head, answer, events, actor, seen, last,
                                        holds_before,
                                        independent)
        self.pendings(repo, "withdraw", head, events, actor,
                      {**self.hold_urls(holds_before), **self.hold_urls(self.holds(repo))},
                      blind=blind)
        self.outcomes.append(("withdraw", repo.name, head, answer["outcome"],
                              *(tuple(answer.get(key) or ())
                                for key in ("marked", "failed", "kept", "not_judged"))))
        # A contest on a dependent head cannot excuse losing the named commit.
        newest = newest_verdict(self.left(head, last)).get("state")
        opened = refused_first(events, actor, head)
        # Infer each exception from the actual recorded attempts, independent
        # of the caller's lists. A contest never excuses a different head.
        attempted = {e.commit for e in events if e.actor == actor and e.action == "post"}
        interrupted = ({h for h in attempted
                        if last_at(h) is not None and contested(events[:last_at(h) + 1], actor, h)}
                       | put_back_refused(events, actor))
        if interrupted and answer["outcome"] not in ("unconfirmed", "unread"):
            self.red(f"withdraw {head[:10]} answered {answer['outcome']} after an exhausted "
                     "contest or a refused correction: unconfirmed", "report")
        if answer["outcome"] == "unconfirmed":
            if not interrupted:
                self.red("unconfirmed without three failures each superseded by another "
                         "poster's success on the same commit, and without a failure put "
                         "back over a success that the server refused", "withdrawn-a")
        if held and unread == self.server.unread and not opened:
            if newest != "failure" and head not in interrupted:
                self.red(f"withdraw {head[:10]} from {repo.name} left newest verify/verdict "
                         f"{newest!r} ({answer['outcome']})", "withdrawn-a")
            elif not interrupted and answer["outcome"] not in ("withdrawn", "incomplete"):
                # `incomplete` is judged by its meaning (section 1, Held: `judge_holds`).
                self.red(f"withdraw {head[:10]} answered {answer['outcome']} instead of "
                         "withdrawn", "withdrawn-a")
        if answer["outcome"] in ("withdrawn", "unconfirmed"):
            # Section 1, Withdrawn (a): the call posts again on every commit it failed, over
            # whatever `success` it reads back there and whatever that `success` names.
            for other in sorted(given_failure(events, actor) - {head} - interrupted):
                reads = [e for e in events if e.action == "read" and e.actor == actor
                         and e.commit == other]
                if reads and reads[-1].state == "success":
                    self.red(f"withdraw {head[:10]} gave failure to {other[:10]} and left "
                             "another poster's success over it standing at its readback",
                             "withdrawn-a")
        present = self.markers(repo)
        # What a `withdraw` made inside this one (another session's) wrote is its own.
        marked = present - before - frame["marked"]
        # The one set the withdrawal takes: judged against what the call wrote, and counted
        # as withdrawn when it ends `withdrawn`.
        needed = takes
        self.raced(repo, head, actor, events, read_at, last_at, seen, prior | needed)
        if opened and (marked or answer["marked"]):
            self.red(f"withdraw {head[:10]} had its first post refused, yet marked "
                     + ",".join(sorted(marked | set(answer["marked"]))), "withdrawn-a")
        if not held and (answer["outcome"] != "refused" or marked or answer["marked"]
                         or answer["failed"] or newest is not None):
            self.red("withdrawal of an absent commit must refuse without writing", "withdrawn-a")
        # Section 4: `marked` and `failed` say what the call wrote, also when it was cut.
        answered = answer["outcome"] != "raised"
        if answered and not marked <= set(answer["marked"]) <= present:
            self.red(f"withdraw {head[:10]} answered marked={sorted(answer['marked'])} "
                     f"({answer['outcome']}) but wrote {sorted(marked)}", "report")
        given = given_failure(events, actor)
        if answered and not given <= set(answer["failed"]):
            self.red(f"withdraw {head[:10]} ({answer['outcome']}) gave failure to "
                     + ",".join(c[:10] for c in sorted(given - set(answer["failed"])))
                     + " without listing it in failed", "report")
        if answered:
            for why in refused_report("withdraw", head, events, actor, answer):
                self.red(why, "report")
            # Section 1, Ended: a re-read and the NEEDS_FIX it settled are marked together.
            for why in rejected_left_out(self.reviews, marked, within=present, place=place,
                                         made=self.made):
                self.red(f"withdraw {head[:10]} marked {why}", "ended")
        if answer["outcome"] == "withdrawn":
            if not answer["failed"] or answer["failed"][0] != head:
                self.red("confirmed withdrawal did not list the named commit first", "report")
            # Section 4: `withdrawn` means `failure` read back as the newest, on every
            # commit it failed; a post after that read is not the call's to settle.
            for commit_id in answer["failed"]:
                reads = [e for e in events if e.action == "read" and e.actor == actor
                         and e.commit == commit_id]
                if not reads or reads[-1].state != "failure":
                    self.red(f"withdrawal confirmed without failure read back on "
                             f"{commit_id[:10]}", "report")
        for other in answer["not_judged"]:
            if (other not in answer["pointers"] and any(
                    e.actor == actor and e.commit == other and e.action == "unread"
                    and e.state == "statuses" for e in events)):
                continue
            if answer["pointers"].get(other) != newest_verdict(
                    self.left(other, last)).get("description"):
                self.red(f"missing or changed status description for {other[:10]}", "report")
        details = " ".join(f"{key}=" + ",".join(v[:10] for v in answer[key])
                           for key in ("marked", "failed", "kept", "not_judged") if answer[key])
        self.events.append(f"{place[0]}/{repo.name} withdraw {head[:8]} "
                           f"{answer['outcome']} {details}")
        self.mark("withdrawal")
        if "were not all judged" in (answer.get("reason") or ""):
            # The rule could not judge every way at a base (past MERGE_DEPTH, or a walk, a
            # second-parent check or a merge that failed) and took what it judged: a
            # shape, so a run says whether any world reaches it.
            self.mark("withdraw-ways-unjudged")
        if self.calls:
            # Made inside another `withdraw` (another session's): what it wrote is its own.
            self.calls[-1]["marked"] |= marked | frame["marked"]
            self.calls[-1]["failed"] |= set(answer["failed"]) | frame["failed"]
            holds_after = self.hold_bytes(repo)
            self.calls[-1]["holds"] |= frame["holds"] | {
                c for c in holds_before.keys() | holds_after.keys()
                if holds_before.get(c) != holds_after.get(c)}
        if answered:
            # A history read for a pointer carries the same evidence as
            # any other read. A list alone cannot reveal an older failure.
            for other, history in seen.items():
                if other == head or not any(st["context"] == "verify/verdict"
                                            and st["state"] == "failure" for st in history):
                    continue
                actual_read = any(e.actor == actor and e.commit == other and e.action == "read"
                                  and i == read_at(other) for i, e in enumerate(events))
                interrupted_here = other in interrupted or any(
                    e.actor == actor and e.commit == other and e.action in ("refused", "unread")
                    for e in events)
                if (actual_read and not interrupted_here
                        and newest_verdict(self.left(other, last)).get("state") != "failure"):
                    self.red(f"withdraw observed a final failure on {other[:10]} and left it hidden", "final")
            self.nothing_more(repo, head, answer, marked, needed, prior, seen, last, independent,
                              {e.commit for e in answered_posts(events, actor)
                               if e.state == "pending"} - stops, read_list)
            self.depended(repo, head, answer, bases)
            if held:
                self.judge_holds(repo, head, answer, events, actor, holds_before, receipts,
                                 marked, needed, seen, last, frame["holds"], independent,
                                 interrupted, stops)
            self.one_mark(repo, head, answer, bases)
            self.publish_named(repo, head, answer, publish_before)
        own = {rid for rid in marked if self.made.get(rid) == place} & needed
        if answer["outcome"] == "withdrawn":
            self.mark("withdrawn")
            # This call owes every review its commit's evidence here uses (computed from the
            # world, never from the marks the rule wrote), and every mark an earlier call left
            # in this clone on this machine.
            if self.pending.get(place):
                self.mark("withdrawal-completes-earlier")
            self.withdrawn |= needed | self.pending.pop(place, set())
            self.check("after withdrawal", withdrawal=True, before=seen, last=last,
                       inner=frame["failed"], shown_only=read_list)
            # A head a `withdraw` made inside this one failed afterwards was kept here.
            self.kept(repo, [h for h in answer["kept"] if h not in frame["failed"]],
                      seen, last, gone=taken | needed | self.held(repo))
        elif own and answer["outcome"] in ("unread", "unconfirmed", "incomplete"):
            # Section 1, A withdrawal is completed by the next one: what this call marked of
            # what it takes.
            self.pending.setdefault(place, set()).update(own)
            self.mark("withdrawal-left-marks")
        self.compared = compared_before
        return answer

    def blind_heads(self, repo, head, answer, events, actor, seen, last, before,
                    independent):
        """Section 1, Cannot tell is `pending`, for one `withdraw`: each open head the call
        judged (its list showed it or it read the head's statuses: `last`), other than the
        named commit, green with a `success` the gate can take as the call read it (`seen`),
        that the clone holds and cannot walk whole at the base it is judged at, while a mark
        or a hold stands there as the call leaves the clone (its own marks written, a hold
        it ends gone: the read of 65a2f3b, F3), is left `pending` as the call last read it,
        never `failure` and never `success`, and listed in the answer's `pending`; a
        `failure` among its statuses as the call read them, or another poster's before its
        last read of it (`independent`), is final there instead (*Final*).
        A head whose request of the call failed or was refused is the next call's. Returns
        those heads, and every head the call judged green that the clone cannot walk whole
        while a mark or a hold stands, the gate able to take its `success` or not, and every
        head it read with its own hold's `pending` (its `target_url` names the id of this
        commit's hold standing in this clone as the call read it: `before`, each hold's
        bytes then; the reads of 65a2f3b, F1, and 77dceb4, finding 1) that the clone cannot
        walk whole with that hold counted, or no longer holds
        (Held (iii), judged in `released_heads`): the heads the fetch's `pending` may go
        on."""
        if answer["outcome"] == "raised":
            return set(), set()
        held, leaves = self.held(repo), self.stands(repo)
        own = (self.hold_urls(before).get(head) if self.at_origin(repo, before, head)
               else None)
        as_read = self.held_as_read(repo, before) if own else set()
        found, blind, asking = set(), set(), set()
        for pull in self.server.open():
            other = pull["head"]
            status = newest_verdict(seen.get(other, []))
            if other == head or other not in last or other in self.rewritten:
                continue
            if own and self.is_hold_status(status, head, own):
                judged = self.judged_open(other, seen)
                if not self.in_clone(repo, other) or (
                        judged and not judged[1].conflict
                        and self.blind(repo, other, judged[0], as_read)):
                    blind.add(other)
                continue
            if status.get("state") != "success" or not self.in_clone(repo, other):
                continue
            judged = self.judged_open(other, seen)
            if judged is None or judged[1].conflict:
                continue
            if other in self.compared and self.asks(repo, other, judged[0], held):
                asking.add(other)
            if not leaves or not self.blind(repo, other, judged[0], held):
                continue
            blind.add(other)
            if (not self.takeable(other, status, self.compared.get(other, (None,))[0])
                    or any(e.commit == other and e.actor == actor
                           and e.action in ("unread", "refused") for e in events)):
                continue
            found.add(other)
            self.mark("cannot-tell-withdraw")
            if other in independent or any(s["context"] == "verify/verdict"
                                           and s["state"] == "failure"
                                           for s in seen.get(other, [])):
                continue
            now = newest_verdict(self.left(other, last)).get("state")
            if now != "pending" and not contested(events, actor, other):
                self.red(f"withdraw {head[:10]} ({answer['outcome']}) left {now!r} the newest "
                         f"on {other[:10]}, which {self.home[repo].name} cannot walk whole "
                         "while a mark or a hold stands there: pending", "cannot-tell")
            if other not in (answer.get("pending") or ()):
                self.red(f"withdraw {head[:10]} ({answer['outcome']}) did not list "
                         f"{other[:10]} in pending, which it cannot walk whole", "cannot-tell")
        # Section 1, An answer keeps its stop (the read of 0378cc0, F9): each head the call
        # judged (its own `compare` of it) that no way the clone walks shows, where its walk
        # with the marks and holds meets an object the clone lacks or it cannot tell the
        # head (`Walk.asks`), names a question in the answer, whatever its outcome and
        # whatever the head got.
        asked = found | asking | {other for other in blind if other in self.compared}
        if asked and not answer.get("unanswered"):
            self.red(f"withdraw {head[:10]} ({answer['outcome']}) judged "
                     f"{[c[:10] for c in sorted(asked)]}, which {self.home[repo].name} cannot "
                     "walk whole, and named no question unanswered", "keeps-stop")
        return found, blind

    def judge_holds(self, repo, head, answer, events, actor, before, receipts, marked,
                    needed, seen, last, inner, independent, interrupted, stops):
        """Section 1, Held, and section 2's hold file, for one `withdraw` call that R holds
        the commit of. A hold is written by a stopped call in a clone that holds a review,
        of the named commit, once, listing every receipt file there; it stands until a whole
        call of the same commit removes it (`before` and after: each hold's bytes, by
        commit; `inner`: holds a call made inside this one wrote or removed). `incomplete`
        only when a question went unanswered; `withdrawn` never from a clone that holds
        reviews and not the commit; a stop by the server after the first post leaves a hold.
        Then (ii) on the open heads, and the answer's `pending` and `republish`."""
        outcome = answer["outcome"]
        after = self.hold_bytes(repo)
        name = self.home[repo].name

        def red(why):
            self.red(f"withdraw {head[:10]} ({outcome}) in {name} {why}", "held")

        stopped = self.stopped_by_server(events, actor, head)
        # Held (iii) (INTERFACE e83, e84): a hold of the commit written at another origin
        # (a copy, a move, another machine label on one directory), or naming no id or no
        # full origin, is a question this clone cannot answer. The call stops there: it ends no hold and owns none of its
        # `pending`s (the routes read of a7ca8af, W4).
        foreign = head in before and head not in inner and not self.at_origin(repo, before,
                                                                               head)
        whole = (not stopped and not foreign and outcome != "incomplete"
                 and needed <= self.markers(repo))
        for commit_id, data in before.items():
            if commit_id in inner:
                continue
            if commit_id in after:
                if after[commit_id] != data:
                    red(f"wrote the hold of {commit_id[:10]} again: it is written once")
            elif not (commit_id == head and whole and outcome == "withdrawn"):
                # A call that judged the commit whole, wrote every mark of its set and had
                # every post of its corrections confirmed removes its hold, as its last write
                # (the read of 65a2f3b, F1); a request that failed after the marks leaves it.
                red(f"removed the hold of {commit_id[:10]}: only a whole withdraw of that "
                    "commit does, as its last write, every post of it confirmed")
            else:
                self.mark("hold-removed")
        for commit_id in sorted(set(after) - set(before) - inner):
            self.mark("hold-written")
            if commit_id != head:
                red(f"wrote a hold of {commit_id[:10]}, not of the commit it names")
            elif outcome not in ("incomplete", "unread", "unconfirmed"):
                # `unread` and `unconfirmed` come before `incomplete` (section 4).
                red("wrote a hold and did not stop")
            elif not receipts:
                red("wrote a hold in a clone that holds no review")
            else:
                try:
                    data = json.loads(after[commit_id])
                except ValueError:
                    data = None
                fields = {"commit", "id", "origin", "reason", "at", "reviews", "unanswered"}
                machine, path = self.place(repo)
                if not isinstance(data, dict) or not fields <= data.keys():
                    red(f"wrote a hold without the fields {sorted(fields)}")
                elif data["origin"] != {"machine": machine, "git_dir": path}:
                    red(f"wrote a hold of origin {data['origin']!r}, where the call ran on "
                        f"{machine!r} in {path!r}")
                elif data["commit"] != head or set(data["reviews"] or ()) != receipts:
                    red(f"wrote a hold of {str(data['commit'])[:10]} listing "
                        f"{sorted(data['reviews'] or ())}, where the receipts there are "
                        f"{sorted(receipts)}")
        stands = head in after
        failed = any(e.action == "unread" and e.actor == actor for e in events)
        if foreign:
            self.mark("hold-foreign")
            try:
                origin = json.loads(before[head]).get("origin")
            except (ValueError, AttributeError):
                origin = None
            origin = origin if isinstance(origin, dict) else {}
            machine, path = origin.get("machine"), origin.get("git_dir")
            # e84 (L5): `unknown` for each part of the origin the hold file does not hold.
            cure = (f"run withdraw {head} in {path if isinstance(path, str) and path else 'unknown'}"
                    f" on machine {machine if isinstance(machine, str) and machine else 'unknown'}")
            if outcome == "withdrawn":
                red(f"where its hold was written at another origin ({machine!r}, {path!r}) or "
                    "names no id: that call stops, incomplete")
            elif outcome in ("incomplete", "unread", "unconfirmed") and not any(
                    isinstance(q, dict) and q.get("cure") == cure
                    for q in answer.get("unanswered") or ()):
                red(f"where its hold was written at another origin or names no id, and named "
                    f"no question with the cure {cure!r}")
        if outcome == "incomplete":
            self.mark("withdraw-incomplete")
            if not failed and not foreign and not self.unanswerable(repo, head):
                self.red(f"withdraw {head[:10]} answered incomplete, yet {name} holds every "
                         "object R reaches from it and every request was answered",
                         "what-is-refused")
            if not receipts:
                red("in a clone that holds no review: nothing there covers anything, so the "
                    "answer is withdrawn")
            elif not stands:
                red("and no hold of it stands")
        elif outcome == "withdrawn":
            if receipts and not self.in_clone(repo, head):
                red("from a clone that holds reviews and not the commit: that call stops")
            if stands:
                red("and left its hold standing")
        if stopped and receipts and not stands:
            red("after the server left a read of its bases unanswered past its first post, "
                "and no hold of it stands")
        # The hold this call owes, written or not, once, as the file is; a whole call ends
        # the one it owed.
        if receipts and (stands or outcome == "incomplete" or stopped):
            self.owed[self.home[repo]].setdefault(head, (set(receipts), frozenset(needed)))
        elif whole:
            self.owed[self.home[repo]].pop(head, None)
        if after and (stands or stopped or outcome in ("incomplete", "unread", "unconfirmed")):
            self.held_heads(repo, head, outcome, events, actor, seen, last, independent,
                            interrupted | stops)
        # A head released (Held (iii)) is listed in `released`, not in `pending`.
        given = {e.commit for e in answered_posts(events, actor) if e.state == "pending"
                 and e.status["description"] != released_pending(head, e.commit)}
        listed = answer.get("pending")
        if not isinstance(listed, list) or not given <= set(listed):
            self.red(f"withdraw {head[:10]} ({outcome}) gave pending to "
                     f"{[c[:10] for c in sorted(given)]} and answered pending={listed!r}",
                     "report")
        if not isinstance(answer.get("republish"), list):
            self.red(f"withdraw {head[:10]} ({outcome}) answered without a `republish` list",
                     "report")
        elif outcome == "withdrawn":
            # Held (iii): a whole call lists every open head whose newest is `pending` and
            # that the clone covers with its marks and the holds still standing.
            marks, held = self.markers(repo), self.held(repo)
            due = set()
            for pull in self.server.open():
                other = pull["head"]
                if (newest_verdict(self.left(other, last)).get("state") != "pending"
                        or not self.in_clone(repo, other)):
                    continue
                judged = self.judged_open(other, seen)
                # Covered as this clone shows it: by a way it walks whole where it cannot
                # walk the commit whole (Cannot tell).
                if (judged and not judged[1].conflict
                        and self.covers_here(repo, other, judged[0], marks | held)):
                    due.add(other)
            if set(answer["republish"]) != due:
                self.red(f"withdraw {head[:10]} answered republish="
                         f"{[c[:10] for c in answer['republish']]}, where the open heads "
                         f"pending and covered here are {[c[:10] for c in sorted(due)]}",
                         "report")
        if not isinstance(answer.get("released"), list):
            self.red(f"withdraw {head[:10]} ({outcome}) answered without a `released` list",
                     "report")
        else:
            self.released_heads(repo, head, answer, events, actor, seen, last, before,
                                whole and head in before)

    def released_heads(self, repo, head, answer, events, actor, seen, last, before, judges):
        """Section 1, Held (iii) (the reads of 0378cc0, F3 and F12, and 65a2f3b, F1 and F4;
        INTERFACE e77). A call that judges its own hold (`judges`: this commit's hold stood
        in this clone as the call read it, `before`, and the call judged the commit whole;
        a description alone, which another clone's hold of the same commit may have put,
        never shows it) judges each open head whose newest, as it read it, is that hold's
        `pending` (its `target_url` names that hold's id: INTERFACE e79; the read of 77dceb4,
        finding 1) as a green one, against its marks and the other holds standing after it,
        by this clone's walk (`covers_here`), in this order: covered (listed in
        `republish`, judged there); held up by a standing hold of another commit, that
        hold's `pending`, or one the clone cannot tell while such a hold stands, the oldest
        standing hold's (finding 4); one it
        cannot walk whole while no other hold stands (its own hold counted: `held_as_read`),
        or does not hold, the fetch's `pending`, listed in `pending`; not covered with the
        marks while covered as if nothing were marked, `failure`; else not this clone's to
        judge: the `pending` that says the withdrawal is complete (`released_pending`),
        listed in `released`. A head whose request of the call failed or was refused, or
        contested, is passed over. A call that answers `withdrawn` leaves each head so and
        lists exactly those it released; one whose post failed after its marks (its hold
        standing, `unread` or `unconfirmed`) lists those it did release, each one this
        judgement releases. No other head is released, by any call."""
        complete = answer["outcome"] == "withdrawn"
        marks = self.markers(repo)
        standing = {c: d for c, d in self.holds(repo).items() if c != head}
        held = {rid for d in standing.values() if d
                for rid in d.get("reviews") or () if isinstance(rid, str)}
        as_read = self.held_as_read(repo, before)
        own = (self.hold_urls(before).get(head) if self.at_origin(repo, before, head)
               else None)
        urls = self.hold_urls(standing)
        oldest = min(standing, default=None,
                     key=lambda c: ((standing[c] or {}).get("at") or "", c))
        due = set()

        def red(why):
            if complete:
                self.red(f"withdraw {head[:10]} (withdrawn) {why}", "held")

        for pull in self.server.open() if judges else ():
            other = pull["head"]
            if (other == head or other not in last or other in self.rewritten
                    or not self.is_hold_status(newest_verdict(seen.get(other, [])), head, own)
                    or contested(events, actor, other)
                    or any(e.commit == other and e.actor == actor
                           and e.action in ("unread", "refused") for e in events)):
                continue
            now = newest_verdict(self.left(other, last))

            def recovery():
                # Cannot tell: the fetch's `pending`, listed in `pending`, never released.
                if (now.get("state"), now.get("description")) != ("pending", RECOVERY):
                    red(f"left {now.get('description')!r} the newest on {other[:10]}, pending "
                        f"for its hold, which {self.home[repo].name} cannot tell with no other "
                        "hold standing: the fetch's pending")
                if complete and other not in (answer.get("pending") or ()):
                    red(f"did not list {other[:10]} in pending, which "
                        f"{self.home[repo].name} cannot tell")

            if not self.in_clone(repo, other):
                self.mark("held-head-absent")
                recovery()
                continue
            judged = self.judged_open(other, seen)
            if judged is None or judged[1].conflict:
                continue
            base = judged[0]
            if self.covers_here(repo, other, base, marks | held):
                continue
            if standing and self.covers_here(repo, other, base, marks):
                self.mark("held-by-another-hold")
                # The holds that hold it up: each lists a review of a way that covers it
                # with the marks (one whose file cannot be read holds every review).
                on_ways = self.covering(repo, other, base, marks)[1]
                holding = [c for c, d in standing.items()
                           if not d or on_ways & set(d.get("reviews") or ())]
                if not any(self.is_hold_status(now, c, urls[c]) for c in holding):
                    red(f"left {now.get('description')!r} at {now.get('target_url')!r} the "
                        f"newest on {other[:10]}, which the hold of "
                        f"{', '.join(c[:10] for c in holding)} holds up: that hold's pending "
                        "(the read of 3677fe0, finding 5)")
                continue
            if standing and self.blind(repo, other, base, held):
                self.mark("held-by-another-hold")
                if not self.is_hold_status(now, oldest, urls[oldest]):
                    red(f"left {now.get('description')!r} at {now.get('target_url')!r} the "
                        f"newest on {other[:10]}, which {self.home[repo].name} cannot tell "
                        f"while other holds stand: the oldest one's pending, {oldest[:10]}'s")
                continue
            if self.blind(repo, other, base, as_read):
                self.mark("held-head-blind")
                recovery()
                continue
            if self.covers_here(repo, other, base, ()):
                if now.get("state") != "failure":
                    red(f"left {now.get('state')!r} the newest on {other[:10]}, pending for "
                        "its hold and needing a withdrawn review: failure")
                continue
            due.add(other)
            self.mark("released")
            if (now.get("state"), now.get("description")) != (
                    "pending", released_pending(head, other)):
                red(f"left {now.get('description')!r} the newest on {other[:10]}, whose "
                    "pending its hold put this clone cannot judge: "
                    + repr(released_pending(head, other)))
        for e in events:
            if (e.actor == actor and e.action == "post" and e.commit not in due
                    and e.status["description"] == released_pending(head, e.commit)):
                self.red(f"withdraw {head[:10]} ({answer['outcome']}) posted "
                         f"{e.status['description']!r} on {e.commit[:10]}, which it does not "
                         "release: only a head its own hold put its pending on, judged here "
                         "and not this clone's", "held")
        listed = set(answer["released"])
        posted = {e.commit for e in answered_posts(events, actor)
                  if e.status["description"] == released_pending(head, e.commit)}
        if listed != due if complete else not (posted <= listed <= due):
            self.red(f"withdraw {head[:10]} ({answer['outcome']}) answered released="
                     f"{[c[:10] for c in answer['released']]}, where the heads its own hold's "
                     f"pending stood on and this clone cannot judge are "
                     f"{[c[:10] for c in sorted(due)]}"
                     + ("" if complete else f" and it released {[c[:10] for c in sorted(posted)]}"),
                     "report")

    def stopped_by_server(self, events, actor, head):
        """Section 1, Held: the call's first request that failed was a read of what names
        its bases, after its first post: the base R names now (the default branch, its
        `compare`) or the statuses that name the others (the commit's, read by R's name)."""
        posted = False
        for e in events:
            if e.actor != actor:
                continue
            if e.action == "read" and e.commit == head:
                return False  # The named history was answered. Later reads confirm writes.
            if e.action == "post":
                posted = True
            elif e.action == "unread":
                return posted and (e.state in ("default_branch", "full_name") or (
                    e.state in ("compare", "statuses") and e.commit == head))
        return False

    def held_heads(self, repo, head, outcome, events, actor, seen, last, independent, skip):
        """Section 1, Held (ii): after `incomplete` or `unread` with a hold standing, no open
        head the clone holds, green as the call read it, keeps a `success` that needs a held
        review: `failure` where it needs a marked one, `pending` where it needs a held one,
        and success kept where neither (judged at the base it is judged at: `judged_open`).
        A head whose objects the clone lacks may also be given `pending`: it cannot be
        judged. A head the call read nothing of (cut before it listed the open heads), or
        whose post of this call failed or was refused (the answer's `unread` holds there), is
        the next call's. Only observed events on this head affect the judgement. `skip`: the
        heads of an exhausted contest and those Cannot tell judges (`blind_heads`); a
        `success` naming a base the default branch merged past claims nothing."""
        marks, held = self.markers(repo), self.held(repo)
        for pull in self.server.open():
            other = pull["head"]
            if (other == head or other in skip or other in self.rewritten or other not in last
                    or newest_verdict(seen.get(other, [])).get("state") != "success"
                    or self.passed(other, newest_verdict(seen.get(other, [])))
                    or not self.in_clone(repo, other)
                    or any(e.commit == other and e.actor == actor and (
                        e.action == "refused" or (e.action, e.state) == ("unread",
                                                                         "post_status"))
                           for e in events)):
                continue
            judged = self.judged_open(other, seen)
            if judged is None or judged[1].conflict:
                continue
            base = judged[0]
            read_history = any(e.actor == actor and e.commit == other and e.action == "read"
                               for e in events)
            if read_history and (other in independent or any(
                    s["context"] == "verify/verdict" and s["state"] == "failure"
                    for s in seen.get(other, []))):
                expected = "failure"
            elif not self.covering(repo, other, base)[0]:
                expected = "success"
            elif not self.covering(repo, other, base, marks)[0]:
                expected = "failure"
            elif not self.covering(repo, other, base, marks | held)[0]:
                expected = "pending"
            else:
                expected = "success"
            now = newest_verdict(self.left(other, last)).get("state")
            if now != expected and not (now == "pending" and other not in independent
                                        and self.unanswerable(repo, other)):
                self.red(f"withdraw {head[:10]} ({outcome}) left {now!r} the newest on "
                         f"{other[:10]}, where a hold gives it {expected!r}", "held")

    def killed(self, repo, head, before, receipts, takes):
        """Section 1, Cut off, then run again, at a kill of the call's process before one of
        its writes (the kill class, `attempt`): a stopped call writes its hold before any
        mark, and a whole call removes a hold only after its last mark, so at every point the
        hold or the marks are in the way of every review the call could take."""
        mode = self.cut[2] if self.cut and self.cut[0] == "kill" else None
        marks, holds = self.markers(repo), self.holds(repo)
        # What the killed call marked of its set is taken, as a call cut off after its marks
        # (section 1, A withdrawal is completed by the next one).
        place = self.place(repo)
        own = {rid for rid in marks - before if self.made.get(rid) == place} & takes
        if own:
            self.pending.setdefault(place, set()).update(own)
        if mode == "stopped" and marks - before and head not in holds:
            self.red(f"withdraw {head[:10]} killed with {sorted(marks - before)} marked and no "
                     "hold of it standing: the reviews it would hold are free", "held")
        if mode == "completing" and head not in holds and not takes <= marks:
            self.red(f"withdraw {head[:10]} killed with its hold removed and "
                     f"{sorted(takes - marks)} of its set not marked", "held")

    def one_mark(self, repo, head, answer, bases):
        """stopped-withdrawal-decision.md section 5, one mark at a time: after `withdraw X`,
        for each review r it took, `covers(X)` with only r marked, at each base the call was
        judged at, is not covered or names only reviews it took. Every marker of the clone is
        moved aside and r's put back, then all of them, byte for byte; only where no hold
        stands, in the world as made (as `depended`). A restore that fails is an error of
        the world."""
        if (answer["outcome"] != "withdrawn" or self.cut or self.cure is not None
                or self.reader_shift or self.reorder or self.holds(repo)):
            return
        took = set(answer["marked"])
        directory = review_dir(self.home[repo])
        files = {path: path.read_bytes() for path in directory.glob("*.withdrawn.json")}
        aside = self.root / "markers-aside"
        aside.mkdir(exist_ok=True)
        moved = {}
        try:
            for path in files:
                moved[path] = aside / path.name
                os.rename(path, moved[path])
            for rid in sorted(took):
                path = directory / f"{rid}.withdrawn.json"
                if path not in moved:
                    continue
                os.rename(moved[path], path)
                try:
                    for base in bases:
                        cov = self.ask("covers", repo, head, base, machine=self.place(repo)[0])
                        named = set(cov.get("receipts") or ())
                        self.mark("one-mark-judged")
                        if cov["covered"] and not named <= took:
                            self.red(f"after withdraw {head[:10]}, covers at {base[:10]} with "
                                     f"only {rid} marked is covered by "
                                     f"{', '.join(sorted(named - took))}, which it did not "
                                     "take", "one-mark")
                finally:
                    os.rename(path, moved[path])
        finally:
            for path, target in moved.items():
                if target.exists():
                    os.rename(target, path)
            for path, data in files.items():
                if not path.exists() or path.read_bytes() != data:
                    raise RuntimeError(f"the marker {path.name} was not restored byte for byte")

    def publish_named(self, repo, head, answer, previous):
        """stopped-withdrawal-decision.md section 5, what `publish` named is taken: a
        `withdraw X` right after a `publish X` in the same clone marks at least the reviews
        that `publish` named, when it published and the withdrawal ended whole."""
        if (answer["outcome"] != "withdrawn" or not previous
                or previous[:3] != ("publish", self.home[repo], head)
                or previous[3].get("outcome") != "published"):
            return
        self.mark("withdraw-after-publish")
        left = set(previous[3].get("receipts") or ()) - set(answer["marked"])
        if left:
            self.red(f"withdraw {head[:10]} right after its publish left "
                     f"{', '.join(sorted(left))} unmarked, which that publish named",
                     "publish-named-taken")

    def nothing_more(self, repo, head, answer, marked, needed, prior, before, last, independent,
                     pending=(), shown_only=False):
        """Section 1, Withdrawn (b), judged both ways: a mark the call writes is a review of
        the one set the commit's withdrawal takes (`needed`, `takes`), and `marked` names
        exactly that set when the call ended `withdrawn`; a commit it fails is the named one or needs a review withdrawn here (of that set, or of
        an earlier withdrawal's: afterwards no open head keeps a success that needs a
        withdrawn review); an open head that keeps its cover here without them is in `kept`,
        when the open heads are asked for: only when this clone holds a mark (the design's
        section 8: in a clone with none no head can lose its cover). Each open head is
        green or not as the call last read it (`left`), and judged at the base its
        statuses before the call give (`judged_open`), by this place's ways there
        (`covering`), on a head with no conflict and nothing this clone lacks (else the rule
        cannot judge it and nothing is owed)."""
        over = (marked | set(answer["marked"])) - needed
        if over:
            self.red(f"withdraw {head[:10]} marked {', '.join(sorted(over))}, which its "
                     "withdrawal does not take", "withdrawn-b")
        if answer["outcome"] != "withdrawn":
            return
        if set(answer["marked"]) != needed:
            self.red(f"withdraw {head[:10]} answered marked={sorted(answer['marked'])}, where "
                     f"its withdrawal takes {sorted(needed)}", "withdrawn-b")
        def judgeable(h):
            return self.judgeable(repo, h, before)

        for other in answer["failed"]:
            if other == head or other in independent or not judgeable(other):
                continue
            if any(s["context"] == "verify/verdict" and s["state"] == "failure"
                   for s in before.get(other, [])):
                continue
            if not self.necessary(repo, other, self.judged_open(other, before)[0], prior | needed):
                self.red(f"withdraw {head[:10]} failed {other[:10]}, which needs no review "
                         "withdrawn here", "withdrawn-b")
        held = self.held(repo)
        for pull in self.server.open():
            # Held (iii): a whole call judges an open head whose newest is a hold's `pending`
            # as a green one: `failure` where it needs a withdrawn review (it stays
            # `pending` where a standing hold holds it up, and `republish` lists it where it
            # is covered: `judge_holds`).
            other = pull["head"]
            if (other == head or other in answer["failed"] or (shown_only and other not in last)
                    or newest_verdict(before.get(other, [])).get("state") != "pending"
                    or newest_verdict(self.left(other, last)).get("state") != "pending"
                    or not judgeable(other)):
                continue
            base = self.judged_open(other, before)[0]
            # Needs a withdrawn review: covered here with nothing marked, and not with the
            # marks. A head not covered here at all needs none (a success another caller
            # put on it may name a base where this clone's reviews show nothing).
            if (self.covering(repo, other, base)[0]
                    and not self.covering(repo, other, base, prior | needed)[0]):
                self.red(f"withdraw {head[:10]} left pending on {other[:10]}, which needs a "
                         "withdrawn review: failure", "held")
        for other in sorted(pending):
            # The design's section 8, What it reaches: `pending` for a head covered with the
            # marks and not with the holds, `failure` where the marks take its cover.
            if other == head or not judgeable(other):
                continue
            base = self.judged_open(other, before)[0]
            if (self.covering(repo, other, base)[0]
                    and not self.covering(repo, other, base, prior | needed)[0]):
                self.red(f"withdraw {head[:10]} gave pending to {other[:10]}, which needs a "
                         "withdrawn review: failure", "held")
            elif self.covering(repo, other, base, prior | needed | held)[0]:
                self.red(f"withdraw {head[:10]} gave pending to {other[:10]}, which keeps its "
                         "cover here with every hold", "held")
        if not self.markers(repo) and not held:
            # No mark and no hold in this clone: the open pull requests are not asked for,
            # and `kept` is empty.
            return
        for pull in self.server.open():
            other = pull["head"]
            newest = newest_verdict(self.left(other, last))
            if (other == head or other in answer["failed"] or other in answer["kept"]
                    or (shown_only and other not in last) or newest.get("state") != "success"
                    or self.passed(other, newest) or not judgeable(other)):
                continue
            base = self.judged_open(other, before)[0]
            if not self.covering(repo, other, base, prior | needed)[0]:
                continue
            if held and not self.covering(repo, other, base, prior | needed | held)[0]:
                self.red(f"withdraw {head[:10]} left {other[:10]} green, which needs a review "
                         "a hold lists: pending", "held")
            else:
                self.red(f"withdraw {head[:10]} left {other[:10]} out of kept, which keeps "
                         "its cover here without what the withdrawal takes", "withdrawn-b")

    def depends(self, repo, commit, base):
        """withdraw-takes-decision.md, statement 2, by brute force over the oracle's own
        covered-or-not and nothing of its ways: every review of the place that the cover of
        `commit` at `base` depends on, one with which, in some state of the place's other
        reviews (each marked or not), the commit is covered there and without which it is
        not. None where the place holds more than DEPENDS reviews."""
        ways = self.ways_of(self.place(repo))
        count = len(ways.reviews)
        if count > DEPENDS:
            return None
        covered = [ways.at(commit, base, live, findings=False)[0] for live in range(1 << count)]
        return {r.id for i, r in enumerate(ways.reviews)
                if any(covered[live] and not covered[live & ~(1 << i)]
                       for live in range(1 << count) if live & 1 << i)}

    def depended(self, repo, head, answer, bases):
        """Section 1, Withdrawn (b), checked without the oracle's ways (the decision's
        property 2): a `withdrawn` answer marks every review the cover of the commit at a
        base it is judged at depends on (`depends`). In the uncut world with no cure and the
        readers and receipt ids as made, whose answers its replays must match anyway."""
        if (answer["outcome"] != "withdrawn" or self.cut or self.cure is not None
                or self.reader_shift or self.reorder):
            return
        for base in bases:
            found = self.depends(repo, head, base)
            if found is None:
                self.mark("depends-too-many-reviews")
                continue
            self.mark("depends-judged")
            left = found - set(answer["marked"])
            if left:
                self.red(f"withdraw {head[:10]} left {', '.join(sorted(left))} unmarked, on "
                         f"which its cover at {base[:10]} depends", "withdrawn-b")

    def raced(self, repo, head, actor, events, read_at, last_at, seen, gone):
        """Section 1, Cut off, then run again, its exceptions: on an open head (not the
        named commit), each `success` another caller posted after the call read what it
        judges that head from (`read_at`), with whether *Afterwards* lets it stand: judged
        from the statuses as the call read them (`as_read`) with it the newest, the head
        cannot be judged or does not rest there on what is withdrawn (covered with those
        reviews, not without). Posted before the call's last read of the head ended
        (`last_at`: its readback, for a head it failed), it raced the call (`keys`); after
        that read, it came, for the call, after it, and stands where it lands, while a run
        that reads it gives the head what *Afterwards* says (`late`)."""
        poster = self.server.identities.get(actor, actor)
        heads = {pull["head"] for pull in self.server.open()}
        for i, e in enumerate(events):
            at = read_at(e.commit)
            if (at is None or i < at or e.action != "post" or e.actor == actor
                    or e.state != "success" or e.commit == head or e.commit not in heads):
                continue
            judged = {c: list(statuses) for c, statuses in seen.items()}
            judged.setdefault(e.commit, []).insert(0, e.status)
            stands = not self.judgeable(repo, e.commit, judged)
            if not stands:
                at = self.judged_open(e.commit, judged)
                stands = (not self.covering(repo, e.commit, at[0])[0]
                          or self.covering(repo, e.commit, at[0], gone)[0])
            race = self.races.setdefault(e.commit, dict(poster=poster, keys={}, late={}))
            if i >= last_at(e.commit):
                race["late"][status_key(e.status)] = "success" if stands else "failure"
            else:
                race["keys"][status_key(e.status)] = stands

    def read_at(self, actor, start, listed, events):
        """Section 1, Cut off, then run again: where in this call's status events the call
        read what it judges a head from: its last read of the head's statuses before it
        posted there, else its first read of the open heads' list (None when it read
        neither)."""
        lists = [(at - start, heads) for who, at, heads in self.server.listed[listed:]
                 if who == actor and at >= start]
        found, posted = {}, set()
        for i, e in enumerate(events):
            if e.actor != actor:
                continue
            if e.action in ("post", "refused") or (e.action, e.state) == ("unread",
                                                                          "post_status"):
                posted.add(e.commit)
            elif e.action == "read" and e.commit not in posted:
                found[e.commit] = i
        for at, heads in lists:
            for head in heads:
                found.setdefault(head, at)
        return found.get

    def last_at(self, actor, start, listed, events):
        """Section 1, Cut off, then run again: where in this call's status events its last
        read of a head was, a post at or after which came, for the call, after it. On a head
        it posted on, its readback: its last read of the head's statuses after its first
        post there, or the call's end where it read none after it (a call cut before its
        readback ended). On any other, the later of its last read of the head's statuses
        and its last read of the open heads' list (None when it read neither)."""
        lists = [(at - start, heads) for who, at, heads in self.server.listed[listed:]
                 if who == actor and at >= start]
        found, posted = {}, {}
        for i, e in enumerate(events):
            if e.actor != actor:
                continue
            if e.action in ("post", "refused") or (e.action, e.state) == ("unread",
                                                                          "post_status"):
                posted.setdefault(e.commit, i)
            elif e.action == "read":
                found[e.commit] = i
        listed_last = {head: at for at, heads in lists for head in heads}

        def last(commit):
            if commit in posted:
                back = found.get(commit)
                return back if back is not None and back > posted[commit] else len(events)
            return max((at for at in (found.get(commit), listed_last.get(commit)) if at is not None),
                       default=None)

        return last

    def as_last_read(self, before, events, last_at):
        """Every commit the call read, with its statuses as the call last read them
        (`last_at`): as they stood before the call, with every status posted on it before
        that read, the call's own among them."""
        last = {}
        for commit in set(before) | {e.commit for e in events if e.commit}:
            at = last_at(commit)
            if at is None:
                continue
            statuses = list(before.get(commit, ()))
            for i, e in enumerate(events[:at]):
                if e.action == "post" and e.commit == commit:
                    statuses.insert(0, e.status)
            last[commit] = statuses
        return last

    def left(self, head, last):
        """A head's statuses as a `withdraw` left it: as the call last read them (`last`), or
        as they stand now where it read none."""
        return last[head] if head in last else self.server.history.get(head, [])

    def as_read(self, before, events, actor, read_at):
        """Every commit's statuses as the call read them: as they stood before it, with each
        status another caller posted on that commit before the call read what it judges the
        commit from (`read_at`), which came, for the call, before it."""
        seen = {commit: list(statuses) for commit, statuses in before.items()}
        for i, e in enumerate(events):
            at = read_at(e.commit)
            if e.action == "post" and e.actor != actor and at is not None and i < at:
                seen.setdefault(e.commit, []).insert(0, e.status)
        return seen

    def judgeable(self, repo, head, before):
        """Whether `withdraw` can judge an open head (`judged_open` from `before`): one base
        to judge it at, no conflict there, and nothing this clone lacks."""
        judged = self.judged_open(head, before)
        return (judged is not None and not judged[1].conflict
                and head not in self.rewritten and not self.lacks(repo, head, judged[0]))

    def kept(self, repo, heads, before, last, gone):
        """Section 4, `kept`: heads green as the call last read them (`left`) and still
        covered, by this place's reviews that are not withdrawn by this call or before it
        (`gone`), at the base each is judged at (`judged_open`, `covering`)."""
        for head in heads:
            judged = self.judged_open(head, before)
            if judged is None or judged[1].conflict:
                continue
            if (newest_verdict(self.left(head, last)).get("state") != "success"
                    or not self.covering(repo, head, judged[0], gone)[0]):
                self.red(f"withdraw kept {head[:10]}, which is not green and covered here",
                         "withdrawn-b")

    def attempt(self, command, run, after=None):
        """The command of the cut-off class (`command` names it: publish or withdraw).

        Uncut, `run` runs once and the requests it makes are recorded. Cut, the request
        named by self.cut fails, and then `run` runs again, or `after` when given. The
        world's standing afterwards is kept for the comparison with the uncut world.
        Another caller's move hangs on the server's one-shot before_post/after_post: it
        lands in the cut call when that call got so far, else in the rerun."""
        self.subject = command
        actor = self.server.actor
        asked = len(self.server.requests)
        if self.cut:
            if self.cut[0] == "marks":
                # Killed between two of its mark writes: the call cut where its marks are
                # all written (its next request), then the marks after the first k taken
                # off again, as a kill before the k+1st write leaves them.
                self.server.arm("open_heads", 1)
                markers = self.marker_files()
                holds = self.hold_files()
                cut = run()
                written = {path.name[:-len(".withdrawn.json")]: path
                           for path in self.marker_files() - markers}
                for rid in cut["marked"][self.cut[1]:]:
                    if rid in written:  # a marker an earlier withdrawal wrote stays
                        written[rid].unlink()
                        self.written.discard(written[rid])
                        # The killed call marked only what it left (section 1, A
                        # withdrawal is completed by the next one): never owed later.
                        for own in self.pending.values():
                            own.discard(rid)
                # A kill between two mark writes comes before a whole call removes its hold
                # (section 1, Held (iii)): the hold it removed is put back as it was.
                for path, data in holds.items():
                    if not path.exists():
                        path.write_bytes(data)
                        self.removed.discard(path)
            elif self.cut[0] == "kill":
                # Section 1, Cut off, then run again: the call's process killed just before
                # its write numbered k of a marker or a hold (`killed_at`).
                self.kill_next = self.cut[1]
                partials = self.partial_files()
                try:
                    run()
                    reached = False
                except Killed:
                    reached = True
                self.kill_next = None
                if not reached:
                    raise RuntimeError(f"the kill before write #{self.cut[1]} was never "
                                       "reached")
                # A killed process leaves its half-written file under its own process id,
                # which no later call uses; here every call shares one, so the file is
                # renamed to one no call writes.
                for path in self.partial_files() - partials:
                    path.rename(path.with_name(path.name + ".killed"))
            else:
                self.server.arm(*self.cut)
                run()
            if self.server.cut:
                raise RuntimeError(f"the cut at {self.cut} was never reached")
            self.mark(f"cut-{command}")
            answer = (after or run)()
            # A refusal holds for the rerun, not for the world after it.
            self.server.refusing = {(who, on) for who, on in self.server.refusing
                                    if who != actor}
            if command == "withdraw" and after is None and answer.get("republish"):
                # Section 1, Held (iii): a head a hold gave `pending` that needs no
                # withdrawn review is green again after one `publish` of it; the rerun is
                # compared with the uncut call once each head it lists is published.
                clone = self.last_command[1]
                for other in answer["republish"]:
                    self.mark("republished")
                    self.publish(other, repo=clone, pull=False)
        else:
            holds = self.hold_files()
            answer = run()
            self.trace = cuts([method for who, method in self.server.requests[asked:]
                               if who == actor], self.seed)
            if command == "withdraw" and "open_heads" in self.trace_methods():
                self.trace += [("marks", k, "prefix")
                               for k in range(1, len(answer.get("marked") or ()))]
            if command == "withdraw":
                # The kill class, where the call wrote or removed a hold: killed before
                # each of its writes of a marker or a hold.
                now = self.hold_files()
                if now.keys() != holds.keys() and self.call_writes:
                    mode = "stopped" if now.keys() - holds.keys() else "completing"
                    self.trace += [("kill", k, mode) for k in range(1, self.call_writes + 1)]
            if after:
                after()
        self.compare = after is None
        # Section 4: a withdraw run again names in `marked` every receipt this commit's
        # withdrawal marks, as one uncut call does.
        said = (answer["outcome"], tuple(sorted(answer.get("marked") or ()))) if (
            command == "withdraw") else answer["outcome"]
        self.final = said, self.standing()

    def trace_methods(self):
        return {method for method, _, _ in self.trace or ()}

    def marker_files(self):
        return {path for clone in self.clones
                for path in review_dir(clone).glob("*.withdrawn.json")}

    def partial_files(self):
        return {path for clone in self.clones
                for path in review_dir(clone).glob("*.partial")}

    def hold_files(self):
        return {path: path.read_bytes() for clone in self.clones
                for path in review_dir(clone).glob("*.hold.json")}

    def between(self, label, run, inner):
        """One whole command of another caller (`inner`) runs between two requests of the
        command `run` makes. Uncut, `inner` runs after `run` and the requests `run` made are
        counted; each rebuild runs `inner` just before one of them (self.cut is ("between",
        n, "whole")). Section 1, One call at a time in a clone: where both are commands of
        one clone, `inner` answers `busy` there and is run again once `run` has ended, as
        its caller would, so the world ends as the uncut one (the two run one after the
        other) and is compared with it. Otherwise (another clone, or not a command: a push)
        the two orders end in different worlds, nothing is compared, each call is judged
        as it ends, and the heads both touched once both have ended."""
        self.subject = label
        actor = self.server.actor
        asked = len(self.server.requests)
        self.compare = True
        if self.cut:
            busy = self.busy_answers
            self.server.hold(self.cut[1], lambda: self.whole(inner))
            answer = run()
            if self.server.holds:
                raise RuntimeError(f"request {self.cut[1]} of {label} was never made")
            self.mark("between-" + label.replace(" ", "-"))
            if self.busy_answers > busy:
                inner()
            else:
                self.compare = False
        else:
            answer = run()
            made = sum(1 for who, _ in self.server.requests[asked:] if who == actor)
            self.trace = [("between", n, "whole") for n in range(1, made + 1)]
            inner()
        self.final = answer["outcome"], self.standing()
        return answer

    def whole(self, inner):
        """Run `inner` to its end while the caller waits inside a request. In a thread of its
        own, so that a rule that serialises the two commands (a lock the waiting caller
        holds) shows as that, not as a hang."""
        done = []

        def body():
            try:
                done.append(("ok", inner()))
            except BaseException as exc:  # handed to the waiting caller
                done.append(("raised", exc))

        thread = threading.Thread(target=body, daemon=True)
        thread.start()
        thread.join(60)
        if not done:
            raise RuntimeError("the inner command did not end while the other caller waited "
                               "between two requests: the rule serialises them")
        if done[0][0] == "raised":
            raise done[0][1]
        return done[0][1]

    def standing(self):
        """The newest verify/verdict on every commit, the marks and the holds in every
        clone, and on each
        open head a race landed on (`races`) how it ended: the `failure` of the call it
        raced, a hold's `pending` of that call over it (`held`), that `success` the newest
        where *Afterwards* lets it stand, or, where it
        landed after the call's last read of the head and is the newest, `("late", what
        *Afterwards* gives for it)`."""
        verdicts = {c: self.server.verdict(c) for c in self.server.history}
        marks = {repo.name: sorted(self.markers(repo)) for repo in self.clones
                 if review_dir(repo).is_dir()}
        holds = {repo.name: sorted(path.name for path in review_dir(repo).glob("*.hold.json"))
                 for repo in self.clones if review_dir(repo).is_dir()}
        ends = {}
        for commit_id, race in self.races.items():
            newest = self.server.newest(commit_id)
            if newest.get("state") == "failure" and newest.get("creator") == race["poster"]:
                ends[commit_id] = "failure"
            elif newest.get("state") == "pending" and newest.get("creator") == race["poster"]:
                # A hold's pending over that success, which the rerun, judging the head at
                # the base that success names, leaves (Held (iii)).
                ends[commit_id] = "held"
            elif newest.get("state") == "success" and race["keys"].get(status_key(newest)):
                ends[commit_id] = "success"
            elif newest.get("state") == "success" and status_key(newest) in race["late"]:
                ends[commit_id] = ("late", race["late"][status_key(newest)])
        return verdicts, marks, ends, holds
