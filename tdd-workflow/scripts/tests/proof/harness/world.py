"""Build real commits and honest review inputs. Keep the labels outside the rule."""

import hashlib
import itertools
import json
import os
import random
import re
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from oracle import (KINDS, PROPERTIES, Red, Review, answered_posts, contested, described,
                    explain, final, given_failure, landing, posts_of, published_where,
                    put_back_refused, refused_first, refused_report, rejected_left_out, shown,
                    status_key, unconfirmed_holds)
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
EARLY = 8


@dataclass(frozen=True)
class Level:
    """What counts for one commit at a base (`World.course_level`)."""
    base: str
    courses: list
    parts: set
    nexts: list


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


def git_dir(clone):
    """A clone's common git directory: `.git` in a checkout, the clone itself when bare."""
    dot = clone / ".git"
    return dot if dot.is_dir() else clone


def review_dir(clone):
    return git_dir(clone) / "verify-reviews"


# Section 1, The cure holds: how a refusal names the review that would be accepted, the
# steps it may name before it, and what the harness runs for each step.
CURE = re.compile(r"the review that would be accepted: (.*?)`(review-start[^`]*)`")
STEPS = {"git fetch origin": ("fetch", "-q", "origin"),
         "git remote set-head origin --auto": ("remote", "set-head", "origin", "--auto")}


class CureMade(BaseException):
    """A rebuild of the cure class ends once the review a refusal named is made and the
    same call judged again. A BaseException, so that no handler of the rule's takes it."""


class World:
    def __init__(self, root, seed, rule, reader_shift=0, cut=None, label=None, cure=None,
                 verdict=None):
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
        self.inflight = {}
        # The `withdraw` calls running, outermost first: what the calls made inside each
        # (another session's, between two of its requests) marked and failed, so that each
        # is judged by what it wrote itself.
        self.calls = []
        # Section 1, Cut off, then run again, its one exception: by open head, the
        # `success`es another caller put there after a `withdraw` read the list of open
        # heads and before its readback of the head ended (by status key: whether
        # Afterwards lets it stand), and who that `withdraw`'s caller is.
        self.races = {}
        # Who read each review, and the marker files `withdraw` calls wrote (section 4: no
        # other call writes into a clone).
        self.readers = {}
        self.written = set()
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
        """Section 1, Gate: why a squash landing of `head` does not happen now, or None. Only
        a head whose newest verify/verdict is a success is held: the head and the tip must
        have exactly one merge base (several is its own reason, never a moved base), and the
        success must name it."""
        status = self.server.newest(head)
        if status.get("state") != "success":
            return None
        bases = git(self.remote, "merge-base", "--all", self.server.tip, head).split()
        if len(bases) != 1:
            return "several merge bases"
        named = self.named_base(head, status)
        if named is None:
            return "names no base"
        return None if named == bases[0] else "base moved"

    def review(self, head, verdict="READY", *, after=None, start=None,
               integration=None, repo=None, reread=False, old_format=False, label=None,
               own_merge=False):
        """Write a review's request and receipt. `label` writes the request's `reread`
        field as given; by default it says whether the review is a re-read, and a draw of
        the world's own writes it wrongly now and then (section 1, Ended). An integration
        review starts from the merge the clone's own git computes, as 1.22.1's review-start
        did (section 2); with `own_merge` from git's own merge of its parents, as this
        plugin's review-start computes it, apart from the clone's configuration."""
        repo = self.door(repo or self.dev)
        target = tree(repo, head)
        source = repo
        # Section 2 uses 16 hex digits. Vary prefixes as real review IDs do.
        rid = hashlib.sha256(f"{self.seed}/{len(self.reviews)}".encode()).hexdigest()[:16]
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
            base = git(repo, "merge-base", head, self.tracking)
            origin = tree(repo, base)
            if git(repo, "rev-parse", self.tracking) != self.server.tip:
                self.mark("behind-at-review")
        if label:
            request["reread"] = True
        elif label is not None and after and kind == "delta" and self.label_rand.random() < 0.5:
            request["reread"] = False
        request.update(kind=kind, base=origin)
        self.reviews[rid] = Review(rid, verdict, origin, target, blobs(source, origin),
                                   blobs(repo, target), after, markers, reread)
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
        twins, self.twins = self.twins, None
        full, self.full_twins = self.full_twins, None
        try:
            if (twins and kind == "delta" and after and not reread and verdict == "READY"
                    and twins[0].random() < twins[1]):
                self.review(head, verdict, after=after, start=start, repo=repo,
                            old_format=old_format)
                self.mark("twin-delta")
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
        """Call the rule on a clone. A server error it lets escape is red, answered as
        `raised`. Section 4: no call writes into the clone but `withdraw`'s marker files."""
        before = self.snapshot(repo)
        try:
            with self.caller():
                answer = getattr(self.rule, command)(str(repo), *args, **kwargs)
        except (Unread, NotFound, Refused) as exc:
            self.red(f"{command} let the server's {type(exc).__name__} escape instead of "
                     "answering", "escaped")
            answer = dict(outcome="raised", posted=None, covered=None, how=None, receipts=[],
                          marked=[], failed=[], kept=[], not_judged=[], pointers={},
                          reason=repr(exc))
        after = self.snapshot(repo)
        root = git_dir(self.home[repo])
        added = after.keys() - before.keys()
        markers = {path for path in added if os.path.dirname(path) == "verify-reviews"
                   and path.endswith(".withdrawn.json")}
        if command == "withdraw":
            self.written.update(root / path for path in markers)
        # A withdraw that ran inside this call (between two of its requests) wrote these.
        allowed = {path for path in markers if root / path in self.written}
        # A loose object is named by its content: git freshens one it computes again (an
        # alternate's file gets a new time), which writes nothing.
        wrote = sorted((added - allowed) | (before.keys() - after.keys())
                       | {path for path in before.keys() & after.keys()
                          if before[path] != after[path] and not (
                              path.startswith("objects/")
                              and before[path][::2] == after[path][::2])})
        if wrote:
            self.red(f"{command} wrote into {self.home[repo].name}'s git directory: "
                     + ", ".join(wrote[:6]), "writes")
        return answer

    def check(self, when, *, withdrawal=False, before=None, fresh=None):
        """The claim on every head: after a publication or a landing (`fresh` names a
        success posted now), each success that stands has its evidence; with `withdrawal`,
        afterwards no open head keeps a success that needs a withdrawn review, each judged
        as `withdraw` judges it (`judged_open` from the statuses `before` the call,
        `missing_at`), by every place's reviews: the claim is the world's, not the clone's."""
        tip = self.server.tip
        if withdrawal:
            for head in sorted(p["head"] for p in self.server.open()
                               if p["verdict"] == "success"):
                judged = self.judged_open(head, before)
                if judged is None or self.missing_at(None, head, judged, set()):
                    continue
                missing = self.missing_at(None, head, judged, self.withdrawn)
                if missing:
                    self.red(f"{when}, H {head[:10]} on {tip[:10]} lacks READY evidence "
                             + explain(missing), "withdrawn-b")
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
        before = [s["state"] for s in self.server.history.get(head, ())
                  if s["context"] == "verify/verdict"]
        start = len(self.server.status_events)
        actor = self.server.actor
        branch_head = bool(self.server.branches(head))
        tells = not missing and self.tells_several(repo, head)
        answer = self.ask("publish", repo, head, self.server, machine=machine)
        events = self.server.status_events[start:]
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
        outcome = answer["outcome"]
        self.events.append(f"{repo.name} {head[:10]} {outcome}")
        if tells:
            self.never_taken(head, answer, events, actor)
        if outcome == "refused" and not self.curing:
            named = self.cure_named(repo, head, answer, branch_head and not (fork or missing))
            if named:
                self.named += 1
                if self.cure is None:
                    self.cures.append(self.named)
                elif self.cure == self.named:
                    self.make_cure(repo, head, *named)
        problem = final(before, events, actor, head, self.server.verdict(head), answer)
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
            for prop, why in self.meaning(repo, head, answer, events, actor):
                self.red(f"publish {head[:10]} {why}", prop)
        self.marked_success(repo, head, answer, "publish", events, actor)
        if outcome != "raised":
            self.based_and_governed(head, answer, events, actor)
        if outcome == "published":
            if missing:
                self.red("published a head absent from R", "claim")
            elif self.server.verdict(head) != "success":
                self.red("published without a current success", "report")
            else:
                status = self.server.newest(head)
                if any(e.action == "post" and e.status is status for e in mine):
                    why = described(status["description"], answer.get("how"),
                                    answer.get("receipts") or [], self.readers, machine,
                                    git_dir)
                    if why:
                        self.red(f"published status description {why}: "
                                 + repr(status["description"]), "report")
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

    def based_and_governed(self, head, answer, events, actor):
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
        if outcome != "published":
            return
        bypass = "unread" if self.server.governance == "hidden" else "read"
        if answer.get("bypass") != bypass:
            self.red(f"publish {head[:10]} answered bypass={answer.get('bypass')!r} where the "
                     f"bypass list was {bypass}", "governed")
        newest = self.server.newest(head)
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
                   if o != "--commit" and command[i] != "--commit"]
        named = " ".join(command)
        unknown = [step for step in steps if step not in STEPS]
        if unknown:
            self.red(f"the refusal of {head[:10]} names steps the page does not: {unknown}",
                     "cure")
            raise CureMade
        for step in steps:
            git(clone, *STEPS[step])
        if options == ["--full"]:
            self.review(head, repo=repo)
        elif options[:2] == ["--delta", "--from"] and len(options) == 3:
            self.review(head, start=options[2], repo=repo)
        elif options[:1] == ["--delta"] and len(options) == 2 and options[1] in self.reviews:
            link = self.reviews[options[1]]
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
        if again["outcome"] != ("published" if self.server.governed else "ungoverned"):
            self.red(f"the refusal of {head[:10]} named {' then '.join([*steps, named])}; made "
                     f"so and READY, the same publish answered {again['outcome']}: "
                     f"{again.get('reason')}", "cure")
        raise CureMade

    def meaning(self, repo, head, answer, events, actor):
        """Section 4 and section 1, What is refused: `unread`, `withdrawn` and `unconfirmed`
        are judged by what they mean against the world, never taken at their word. Yields
        (property, why): an `unread` or `withdrawn` that does not hold refused what it
        had no reason to; an `unconfirmed` that does not hold misreports the call."""
        outcome = answer["outcome"]
        mine = [e for e in events if e.actor == actor]
        failed = any(e.action in ("unread", "refused") for e in mine)
        if outcome == "unread" and not failed:
            yield "what-is-refused", ("answered unread, yet no request of the call failed and "
                                      "the server refused no POST")
        if outcome == "unconfirmed" and not unconfirmed_holds(events, actor):
            yield "report", ("answered unconfirmed, yet every POST it sent was recorded and "
                             "read back")
        if outcome == "withdrawn" and not (
                any(s["context"] == "verify/verdict" and s["state"] == "failure"
                    for s in self.server.history.get(head, ()))
                or self.needs_withdrawn(repo, head)):
            yield "what-is-refused", ("answered withdrawn, yet no failure stands on it and "
                                      "its coverage needs no review withdrawn in this clone")

    def needs_withdrawn(self, repo, head):
        """Whether what the head lands is shown by this place's reviews only with a review
        withdrawn here among them."""
        place = self.place(repo)
        here = [r for r in self.reviews.values()
                if self.made[r.id] == place and r.id not in self.placeless]
        result = landing(self.remote, self.server.tip, head)
        return bool(result.changes and not result.missing(here, set())
                    and result.missing(here, self.taken_here(repo)))

    def taken(self):
        """What withdrawals took (section 1, Withdrawn (b)), as the oracle counts it: the set
        each withdrawal that ended `withdrawn` takes, and of each that ended before writing
        all its marks, or is still running (a call made inside it), what it marked of its
        set. Never the marks the rule wrote as such."""
        running = [self.markers(repo) & need for repo, need in self.inflight.items()]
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
            # Only where the stray courses are what the evidence lacks without (the read of
            # dd87f70, S2): a head that also holds the cure's delta is not in that shape.
            kinds.add("delta-across-merge")
        if head in self.rewritten:
            kinds.add(self.rewritten[head])
        assert kinds <= KINDS, kinds
        return kinds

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
        """Section 1, What is refused: the reviews of this place's courses that end on the
        head's tree, from a link that starts at the tree of a commit between the base R
        names and the head that a merge of the default branch into the work left below the
        base (its merge base with the base has not the base's tree) to the course's end: a
        delta that continues a review from before that merge, which `covers`' rule 1b
        cannot start from, and what continues it. Its cure is a delta from the merge."""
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
        stray = set()
        for course in self.course_list(repo, mine):
            # From the end back: the earliest link that starts below, and every later one.
            starts = [i for i, r in enumerate(course) if r.base in below]
            if starts:
                stray.update(r.id for r in course[:max(starts) + 1])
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

    def never_taken(self, head, answer, events, actor):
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

    def lacks(self, repo, head):
        """`partial` or `shallow` when this clone is one and lacks an object the judgement
        needs: a commit the head or a merge base reaches (the count is two whole walks, and
        a walk needs every commit under it), or a tree or blob of a commit from the merge
        base R names to the head or of a parent of one. None otherwise."""
        clone = self.home[repo]
        if invoke(clone, "config", "--get", "remote.origin.promisor",
                  codes=(0, 1)).stdout.strip() == "true":
            kind = "partial"
        elif git(clone, "rev-parse", "--is-shallow-repository") == "true":
            kind = "shallow"
        else:
            return None
        bases = git(self.remote, "merge-base", "--all", self.server.tip, head).split()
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

    def marked_success(self, repo, head, answer, command, events=(), actor=None, *,
                       excuse=True):
        """Section 1, Withdrawn (c): in the clone that holds the marks, `publish` never ends
        with `success` the newest on a commit whose verdict needs a withdrawn review. The
        answer excuses a success left standing only when its meaning holds in that call:
        `unconfirmed` for a POST of the call not confirmed, `unconfirmed` or `unread` for a
        request of the call that failed or was refused. With `excuse` False (both commands
        of the between class have ended) nothing excuses it."""
        outcome = answer.get("outcome")
        if outcome == "raised" or self.server.verdict(head) != "success":
            return
        mine = [e for e in events if e.actor == actor]
        if excuse and outcome in ("unconfirmed", "unread") and (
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

    def judged_at(self, repo, head):
        """Section 1, Withdrawn (b): the bases a commit's success is judged at. The base R
        names now, unless this clone can tell that the commit has several merge bases (as
        `publish` judges nothing there); and each base a `success` on it names, whoever
        posted it, read by the rule's own parser, when that base is under the commit. At
        each, what counts is the courses that can start there (`rests_on`)."""
        judged = []
        bases = sorted(git(self.remote, "merge-base", "--all", self.server.tip, head).split())
        if bases and not self.tells_several(repo, head):
            judged.append(bases[self.server.seed % len(bases)])
        for status in self.server.history.get(head, ()):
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
        as they stood before the call) where it holds the head. None when no `success`
        names a base and R does not name one base."""
        history = before if before is not None and head in before else self.server.history
        for status in history.get(head, ()):
            if status["context"] != "verify/verdict" or status["state"] != "success":
                continue
            named = self.under(head, self.named_base(head, status))
            if named:
                return named, shown(self.remote, named, head)
        bases = git(self.remote, "merge-base", "--all", self.server.tip, head).split()
        if len(bases) != 1:
            return None
        return bases[0], landing(self.remote, self.server.tip, head)

    def missing_at(self, repo, head, judged, gone):
        """Section 1, Withdrawn (b): what the head shows at the base it is judged at that
        the reviews in the courses counted there (`rests_on`), less `gone`, do not show;
        empty when it is covered. The one judgment of an open head: for failing it and for
        keeping it by this place's reviews (`repo`), and after the withdrawal by every
        place's (`repo` None)."""
        base, changes = judged
        rests = self.rests_on(repo, head, base)
        return changes.missing([r for r in self.reviews.values() if r.id in rests], gone)

    def takes(self, repo, head):
        """Section 1, Withdrawn (b), from the world: every set the commit's withdrawal may
        take, counted as if no review were marked (what a withdrawal takes does not depend on
        the withdrawals before it). At each base it is judged at (`judged_at`), what its
        coverage there used (`used_at`), the bases apart and joined; every course counted
        there that ends on its own tree, where it has changes; then the commits under it in
        turn (`in_turn`); and with each review a re-read settled, the re-read. More than one
        where the commit's evidence can be shown more than one way: which way `covers` takes
        is the rule's, and any of them is the set."""
        if not exists(self.remote, head):
            return [frozenset()]
        place = self.place(repo)
        pool = [r for r in self.reviews.values()
                if self.made[r.id] == place and r.id not in self.placeless]
        levels, entered, used = {}, set(), []
        for base in self.judged_at(repo, head):
            here = self.course_levels(repo, head, base)
            levels.update(here)
            used.append(self.used_at(repo, head, base, here))
            if shown(self.remote, base, head).changes:
                entered.add((head, base))
        found = set()
        for ways in itertools.product(*used):
            taken = self.in_turn(repo, levels, entered, frozenset().union(*ways))
            for r in pool:
                earlier = self.reviews.get(r.continued)
                if (earlier and earlier.id in taken and earlier.verdict == "NEEDS_FIX"
                        and r.rereads(earlier)):
                    taken.add(r.id)
            found.add(frozenset(taken))
        return sorted(found, key=sorted)

    def used_at(self, repo, head, base, levels):
        """Section 1, Withdrawn (b), at one base: what the commit's coverage there used, one
        way it can be shown after another until it is shown no more, every way it may go (a
        commit under it reviewed twice is covered by either review). A way is a least set of
        unmarked parts of the courses counted there (`course_level`) whose evidence shows
        what the commit shows over the base."""
        counted = set().union(*(course for level in levels.values()
                                for course in level.courses))
        changes = shown(self.remote, base, head)
        reviews = self.in_order(counted)
        parts = sorted({part for level in levels.values() for part in level.parts}, key=sorted)
        ends, seen = set(), set()

        def ways(marks):
            free = [part for part in parts if not part & marks]
            found = []
            for size in range(1, len(free) + 1):
                for chosen in itertools.combinations(free, size):
                    rids = frozenset().union(*chosen)
                    if not any(way <= rids for way in found) and not changes.missing(
                            self.in_order(rids), set()):
                        found.append(rids)
            return [way for way in found if not any(other < way for other in found)]

        def loop(marks):
            if marks in seen:
                return
            seen.add(marks)
            found = (ways(marks) if changes.changes and not changes.missing(reviews, marks)
                     else [])
            if not found:
                ends.add(marks)
            for way in found:
                loop(marks | way)

        loop(frozenset())
        return ends

    def in_turn(self, repo, levels, entered, marks):
        """Section 1, Withdrawn (b): to what the coverage used, every course of the commit's
        own tree at each base where it has changes (`entered`); and every course of each
        commit under one taken that its evidence starts from, where what the withdrawal
        takes leaves that commit uncovered at its own merge base with the base, counted
        with no marks but these, again and again until no more is taken. A commit under it
        that keeps a cover of its own keeps it."""
        marks = set(marks)
        for key in entered:
            marks.update(*levels[key].courses)
        taken, grew = set(entered), True
        while grew:
            grew = False
            for key in sorted(taken):
                for under in levels[key].nexts:
                    if under in taken or under not in levels:
                        continue
                    commit, base = under
                    rests = set().union(*self.counted_courses(repo, commit, base))
                    if not shown(self.remote, base, commit).missing(
                            self.in_order(rests), marks):
                        continue
                    taken.add(under)
                    marks.update(*levels[under].courses)
                    grew = True
        return marks

    def in_order(self, rids):
        """These reviews in the order they were made: the evidence joins a link to the one
        it continues only after that one (`evidence`)."""
        return [r for r in self.reviews.values() if r.id in rids]

    def chosen(self, repo, head, takes, marks, answered=None):
        """Which of the sets a withdrawal may take (`takes`) this call took: the first that
        holds what it marked and, when it answered `withdrawn` (`answered`, the ids it
        named), that its answer names (a re-read outside the commit's own courses is taken
        with the review it settled, named or not: `loose`); else the first that holds what
        it marked; else the one it marked least outside of."""
        whole = [take for take in takes if marks <= take and (
            answered is None or take - self.loose(repo, head, take) <= answered <= take)]
        held = [take for take in takes if marks <= take]
        return (whole or held or [min(takes, key=lambda take: len(marks - take))])[0]

    def loose(self, repo, head, take):
        """Section 1, Ended: a re-read has no place without the NEEDS_FIX it settled, so one
        outside the commit's own courses is withdrawn with that review, marked or not."""
        own = self.courses(repo, {git(self.remote, "rev-parse", head + "^{tree}")})
        return {r.id for r in self.reviews.values() if r.id in take and r.id not in own
                and r.continued in take and self.reviews[r.continued].verdict == "NEEDS_FIX"
                and r.rereads(self.reviews[r.continued])}

    def rests_on(self, repo, commit, base):
        """Section 1, Withdrawn (b): the reviews of this place (of every place, with `repo`
        None) a commit's success may rest on at `base`: every review of the courses counted
        there (`counted_courses`)."""
        return set().union(*self.counted_courses(repo, commit, base))

    def counted_courses(self, repo, commit, base):
        """Section 1, Withdrawn (b): the courses of reviews of this place (of every place,
        with `repo` None) a commit's success may rest on at `base`, each as the set of its
        counted links, of the commit and of each commit under it its evidence starts from
        (`course_levels`)."""
        return [course for level in self.course_levels(repo, commit, base).values()
                for course in level.courses]

    def course_levels(self, repo, commit, base, seen=None):
        """Section 1, Withdrawn (b): for the commit and each commit under it its evidence
        starts from, each at its own merge base with the base (as `covers` judges it), what
        counts there (`course_level`), by (commit, base)."""
        seen = {} if seen is None else seen
        level = seen[(commit, base)] = self.course_level(repo, commit, base)
        for under in level.nexts:
            if under not in seen:
                self.course_levels(repo, *under, seen)
        return seen

    def course_level(self, repo, commit, base):
        """Section 1, Withdrawn (b): what counts for one commit at `base`. Its courses:
        every course that ends READY on its own tree, from its earliest link that starts
        where coverage at that base can start, at the base's own tree or at the tree of a
        commit above the base (one between the base and the commit whose merge base with the
        base has the base's tree, where `covers`' rule 1b starts a chain; a commit a merge
        of the default branch into the work left below the base is not one), never at its
        own tree (that link shows no change). A course from anywhere else showed another
        change: a full review made at L showed L..H, not what H shows over A after a merge
        back moved its base to A, while a delta from A's tree counts at A. An integration
        review of a merge of the default branch counts from the tree of git's merge of its
        parents. Its parts: each part of such a course from a link that
        starts there to its end (a chain `covers` can use on its own). And the commits under
        it its evidence starts from, each with its merge base with the base: each commit
        above the base whose tree a part starts from or that has its tree (rule 1b), and the
        first parent of a merge of the default branch (rules 2 and 3: a clean merge rests on
        the review of the commit it merged onto)."""
        mine = git(self.remote, "rev-parse", commit + "^{tree}")
        origin = git(self.remote, "rev-parse", base + "^{tree}")
        under = [c for c in between(self.remote, base, commit) if c != commit]
        trees = {}
        for c in under:
            forked = git(self.remote, "merge-base", "--all", c, base).split()
            if len(forked) == 1 and git(self.remote, "rev-parse", forked[0] + "^{tree}") == origin:
                trees.setdefault(git(self.remote, "rev-parse", c + "^{tree}"), []).append(
                    (c, forked[0]))
        parents = git(self.remote, "rev-list", "--parents", "-1", commit).split()[1:]
        merged = None
        if len(parents) == 2 and invoke(self.remote, "merge-base", "--is-ancestor",
                                        parents[1], base, codes=(0, 1)).returncode == 0:
            # A merge of the default branch: its integration reviews start at the tree of
            # git's merge of its parents.
            merged = merge(self.remote, *parents)[0]
        courses, parts, starts = [], set(), {mine}
        for course in self.course_list(repo, mine):
            if course[0].verdict != "READY":
                # A course that ended NEEDS_FIX on the tree shows nothing (its re-read, a
                # course of its own, joins it).
                continue
            # From its end back to the earliest link that starts where coverage here can:
            # a delta from A's tree counts at A, the full review of A at L before it does not.
            counted = 0
            for length, r in enumerate(course, 1):
                if self.kinds.get(r.id) == "integration":
                    starts_here = merged is not None and r.base == merged
                else:
                    starts_here = r.base != mine and (r.base == origin or r.base in trees)
                if starts_here:
                    counted = length
                    parts.add(frozenset(link.id for link in course[:length]))
                    starts.add(r.base)
            if counted:
                courses.append(frozenset(r.id for r in course[:counted]))
        nexts = [u for t in sorted(starts) for u in trees.get(t, ())]
        if merged is not None:
            forked = git(self.remote, "merge-base", "--all", parents[0], base).split()
            if len(forked) == 1 and (parents[0], forked[0]) not in nexts:
                nexts.append((parents[0], forked[0]))
        return Level(base, courses, parts, nexts)

    def course_list(self, repo, end):
        """The courses of reviews of this place (of every place, with `repo` None) that end
        on the tree `end`: for each review of that tree, it and the reviews it continues
        link by link (a delta from where the earlier ended, or a re-read of it), from the
        end back."""
        place = self.place(repo) if repo is not None else None
        mine = {r.id: r for r in self.reviews.values()
                if place is None or (self.made[r.id] == place and r.id not in self.placeless)}
        found = []
        for r in mine.values():
            if r.tree != end:
                continue
            course = [r]
            while True:
                link, earlier = course[-1], mine.get(course[-1].continued)
                if not (earlier and earlier not in course
                        and (link.base == earlier.tree or link.rereads(earlier))):
                    break
                course.append(earlier)
            found.append(course)
        return found

    def courses(self, repo, trees):
        """The reviews of this place in a course that ends on one of these trees: each review
        of such a tree and, link by link, the review it continues (links join by their
        trees: a delta from where the earlier ended, or a re-read of it)."""
        place = self.place(repo)
        mine = {r.id: r for r in self.reviews.values()
                if self.made[r.id] == place and r.id not in self.placeless}
        found = set()
        for r in mine.values():
            if r.tree not in trees:
                continue
            link = r
            while link and link.id not in found:
                found.add(link.id)
                earlier = mine.get(link.continued)
                link = earlier if earlier and (link.base == earlier.tree
                                               or link.rereads(earlier)) else None
        return found

    def withdraw(self, head, *, repo=None):
        """`withdraw` from a clone, judged: what it must withdraw is computed from the
        world (`takes`), never named by the history."""
        repo = self.door(repo or self.dev)
        place = self.place(repo)
        held = exists(self.remote, head)
        unread = self.server.unread
        before = self.markers(repo)
        takes = self.takes(repo, head)
        # What earlier withdrawals took, before this call (section 1, Withdrawn (b)).
        prior = self.withdrawn.union(*self.pending.values())
        # And what the calls running around this one had marked of theirs.
        taken = self.taken()
        start = len(self.server.status_events)
        actor = self.server.actor
        # While the call runs, a mark it wrote of any set it may take is taken (`taken`).
        self.inflight[repo] = frozenset().union(*takes)
        before_call = self.before_call()
        listed = len(self.server.listed)
        frame = dict(marked=set(), failed=set())
        self.calls.append(frame)
        try:
            answer = self.ask("withdraw", repo, head, "review retracted", self.server,
                              machine=place[0])
        finally:
            del self.inflight[repo]
            self.calls.pop()
        events = self.server.status_events[start:]
        # Section 1, Cut off, then run again: a success another caller put on a head before
        # the call read what it judges that head from came, for the call, before it; each
        # open head is judged from its statuses as the call read them (`as_read`).
        read_at = self.read_at(actor, start, listed, events)
        seen = self.as_read(before_call, events, actor, read_at)
        self.outcomes.append(("withdraw", repo.name, head, answer["outcome"],
                              *(tuple(answer.get(key) or ())
                                for key in ("marked", "failed", "kept", "not_judged"))))
        # A contest on a dependent head cannot excuse losing the named commit.
        newest = self.server.verdict(head)
        opened = refused_first(events, actor, head)
        interrupted = set()
        if answer["outcome"] == "unconfirmed":
            # Section 1, Withdrawn (a): the two exceptions.
            interrupted = ({h for h in answer["failed"] if contested(events, actor, h)}
                           | put_back_refused(events, actor))
            if not interrupted:
                self.red("unconfirmed without three failures each superseded by another "
                         "poster's success on the same commit, and without a failure put "
                         "back over a success that the server refused", "withdrawn-a")
        if held and unread == self.server.unread and not opened:
            if newest != "failure" and head not in interrupted:
                self.red(f"withdraw {head[:10]} from {repo.name} left newest verify/verdict "
                         f"{newest!r} ({answer['outcome']})", "withdrawn-a")
            elif not interrupted and answer["outcome"] != "withdrawn":
                self.red(f"withdraw {head[:10]} answered {answer['outcome']} instead of "
                         "withdrawn", "withdrawn-a")
        if answer["outcome"] in ("withdrawn", "unconfirmed"):
            # Section 1, Withdrawn (a): the call posts again on every commit it failed, over
            # whatever `success` it reads back there and whatever that `success` names.
            for other in sorted(given_failure(events, actor) - {head} - interrupted):
                reads = [e for e in events if e.action == "read" and e.actor == actor
                         and e.commit == other]
                if reads and reads[-1].state == "success" and (
                        self.server.verdict(other) != "failure"):
                    self.red(f"withdraw {head[:10]} gave failure to {other[:10]} and left "
                             "another poster's success over it standing at its readback",
                             "withdrawn-a")
        present = self.markers(repo)
        # What a `withdraw` made inside this one (another session's) wrote is its own.
        marked = present - before - frame["marked"]
        # Which of the sets the withdrawal may take the call took (`chosen`): judged by it,
        # and counted as withdrawn when the call ends `withdrawn`.
        needed = self.chosen(repo, head, takes, marked | set(answer["marked"]),
                             set(answer["marked"]) if answer["outcome"] == "withdrawn"
                             else None)
        self.raced(repo, head, actor, events, read_at, seen, prior | needed)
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
            for commit_id in answer["failed"]:
                if self.server.verdict(commit_id) != "failure":
                    self.red(f"withdrawal confirmed without failure on {commit_id[:10]}",
                             "report")
        for other in answer["not_judged"]:
            if answer["pointers"].get(other) != self.server.newest(other).get("description"):
                self.red(f"missing or changed status description for {other[:10]}", "report")
        details = " ".join(f"{key}=" + ",".join(v[:10] for v in answer[key])
                           for key in ("marked", "failed", "kept", "not_judged") if answer[key])
        self.events.append(f"{place[0]}/{repo.name} withdraw {head[:8]} "
                           f"{answer['outcome']} {details}")
        self.mark("withdrawal")
        if self.calls:
            # Made inside another `withdraw` (another session's): what it wrote is its own.
            self.calls[-1]["marked"] |= marked | frame["marked"]
            self.calls[-1]["failed"] |= set(answer["failed"]) | frame["failed"]
        if answered:
            self.nothing_more(repo, head, answer, marked, needed, takes, prior, seen)
        own = {rid for rid in marked if self.made.get(rid) == place} & needed
        if answer["outcome"] == "withdrawn":
            self.mark("withdrawn")
            # This call owes every review its commit's evidence here uses (computed from the
            # world, never from the marks the rule wrote), and every mark an earlier call left
            # in this clone on this machine.
            if self.pending.get(place):
                self.mark("withdrawal-completes-earlier")
            self.withdrawn |= needed | self.pending.pop(place, set())
            self.check("after withdrawal", withdrawal=True, before=seen)
            # A head a `withdraw` made inside this one failed afterwards was kept here.
            self.kept(repo, [h for h in answer["kept"] if h not in frame["failed"]],
                      seen, gone=taken | needed)
        elif own and answer["outcome"] in ("unread", "unconfirmed"):
            # Section 1, A withdrawal is completed by the next one: what this call marked of
            # what it takes.
            self.pending.setdefault(place, set()).update(own)
            self.mark("withdrawal-left-marks")
        return answer

    def nothing_more(self, repo, head, answer, marked, needed, takes, prior, before):
        """Section 1, Withdrawn (b), judged both ways: a mark the call writes is a review of
        a set the commit's withdrawal may take (`takes`), all of them of one, and `marked`
        names that set (`needed`, the one `chosen`) when the call ended `withdrawn`; a
        commit it fails is the named one or needs a review withdrawn here (of that set, or of
        an earlier withdrawal's: afterwards no open head keeps a success that needs a
        withdrawn review); an open head that keeps its cover here without them is in `kept`,
        when the open heads are asked for: only when this clone holds a mark (the design's
        section 8: in a clone with none no head can lose its cover). Each open head is
        judged at the base its statuses before the call give (`judged_open`), by this
        place's reviews in the courses counted there (`missing_at`), on a head with no
        conflict and nothing this clone lacks (else the rule cannot judge it and nothing is
        owed)."""
        over = (marked | set(answer["marked"])) - needed
        if over:
            self.red(f"withdraw {head[:10]} marked {', '.join(sorted(over))}, which its "
                     "withdrawal does not take" + (" with the rest it marked" if len(takes) > 1
                                                   else ""), "withdrawn-b")
        if answer["outcome"] != "withdrawn":
            return
        loose = self.loose(repo, head, needed)
        if not needed - loose <= set(answer["marked"]) <= needed:
            self.red(f"withdraw {head[:10]} answered marked={sorted(answer['marked'])}, where "
                     f"its withdrawal takes {sorted(needed)}"
                     + (f" (or one of {[sorted(t) for t in takes if t != needed]})"
                        if len(takes) > 1 else ""), "withdrawn-b")
        def judgeable(h):
            return self.judgeable(repo, h, before)

        for other in answer["failed"]:
            if other == head or not judgeable(other):
                continue
            if not self.missing_at(repo, other, self.judged_open(other, before), prior | needed):
                self.red(f"withdraw {head[:10]} failed {other[:10]}, which needs no review "
                         "withdrawn here", "withdrawn-b")
        if not self.markers(repo):
            # No mark in this clone: the open pull requests are not asked for, and `kept`
            # is empty.
            return
        for pull in self.server.open():
            other = pull["head"]
            if (other == head or other in answer["failed"] or pull["verdict"] != "success"
                    or other in answer["kept"] or not judgeable(other)):
                continue
            if not self.missing_at(repo, other, self.judged_open(other, before), prior | needed):
                self.red(f"withdraw {head[:10]} left {other[:10]} out of kept, which keeps "
                         "its cover here without what the withdrawal takes", "withdrawn-b")

    def raced(self, repo, head, actor, events, read_at, seen, gone):
        """Section 1, Cut off, then run again, its one exception: on an open head (not the
        named commit), each `success` another caller posted after the call read what it
        judges that head from (`read_at`) and before its readback of the head ended (its
        last read there that showed its `failure`), with whether *Afterwards* lets it
        stand: judged from the statuses as the call read them (`as_read`) with it the
        newest, the head cannot be judged or does not rest there on what is withdrawn
        (covered with those reviews, not without)."""
        poster = self.server.identities.get(actor, actor)
        for i, e in enumerate(events):
            at = read_at(e.commit)
            if (at is None or i < at or e.action != "post" or e.actor == actor
                    or e.state != "success" or e.commit == head):
                continue
            settled = [j for j, r in enumerate(events) if r.action == "read"
                       and r.actor == actor and r.commit == e.commit and r.state == "failure"]
            if settled and settled[-1] < i:
                continue
            judged = {c: list(statuses) for c, statuses in seen.items()}
            judged.setdefault(e.commit, []).insert(0, e.status)
            stands = not self.judgeable(repo, e.commit, judged)
            if not stands:
                at = self.judged_open(e.commit, judged)
                stands = (bool(self.missing_at(repo, e.commit, at, set()))
                          or not self.missing_at(repo, e.commit, at, gone))
            race = self.races.setdefault(e.commit, dict(poster=poster, keys={}))
            race["keys"][status_key(e.status)] = stands

    def read_at(self, actor, start, listed, events):
        """Section 1, Cut off, then run again: where in this call's status events the call
        read what it judges a head from: its first read of the head's statuses before it
        posted there, else its first read of the open heads' list (None when it read
        neither)."""
        lists = [at - start for who, at in self.server.listed[listed:]
                 if who == actor and at >= start]
        found, posted = {}, set()
        for i, e in enumerate(events):
            if e.actor != actor:
                continue
            if e.action in ("post", "refused") or (e.action, e.state) == ("unread",
                                                                          "post_status"):
                posted.add(e.commit)
            elif e.action == "read" and e.commit not in found and e.commit not in posted:
                found[e.commit] = i
        first = lists[0] if lists else None
        return lambda commit: found.get(commit, first)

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
                and head not in self.rewritten and not self.lacks(repo, head))

    def kept(self, repo, heads, before, gone):
        """Section 4, `kept`: green heads still covered, by this place's reviews that are
        not withdrawn by this call or before it (`gone`), at the base each is judged at
        (`judged_open`, `missing_at`)."""
        for head in heads:
            judged = self.judged_open(head, before)
            if judged is None or judged[1].conflict:
                continue
            if (self.server.verdict(head) != "success"
                    or self.missing_at(repo, head, judged, gone)):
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
        else:
            answer = run()
            self.trace = cuts([method for who, method in self.server.requests[asked:]
                               if who == actor], self.seed)
            if command == "withdraw" and "open_heads" in self.trace_methods():
                self.trace += [("marks", k, "prefix")
                               for k in range(1, len(answer.get("marked") or ()))]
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

    def between(self, label, run, inner):
        """Section 1, Withdrawn (c): one whole command of another caller (`inner`) runs
        between two requests of the command `run` makes. Uncut, `inner` runs after `run`
        and the requests `run` made are counted; each rebuild runs `inner` just before one
        of them (self.cut is ("between", n, "whole")). The two orders end in different
        worlds, so nothing is compared with the uncut one; each call is judged as it ends,
        and the heads both touched once both have ended."""
        self.subject = label
        actor = self.server.actor
        asked = len(self.server.requests)
        if self.cut:
            self.server.hold(self.cut[1], lambda: self.whole(inner))
            answer = run()
            if self.server.holds:
                raise RuntimeError(f"request {self.cut[1]} of {label} was never made")
            self.mark("between-" + label.replace(" ", "-"))
        else:
            answer = run()
            made = sum(1 for who, _ in self.server.requests[asked:] if who == actor)
            self.trace = [("between", n, "whole") for n in range(1, made + 1)]
            inner()
        self.compare = False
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
        """The newest verify/verdict on every commit, the marks in every clone, and on each
        open head a race landed on (`races`) how it ended: the `failure` of the call it
        raced, or that `success` the newest where *Afterwards* lets it stand."""
        verdicts = {c: self.server.verdict(c) for c in self.server.history}
        marks = {repo.name: sorted(self.markers(repo)) for repo in self.clones
                 if review_dir(repo).is_dir()}
        ends = {}
        for commit_id, race in self.races.items():
            newest = self.server.newest(commit_id)
            if newest.get("state") == "failure" and newest.get("creator") == race["poster"]:
                ends[commit_id] = "failure"
            elif newest.get("state") == "success" and race["keys"].get(status_key(newest)):
                ends[commit_id] = "success"
        return verdicts, marks, ends
