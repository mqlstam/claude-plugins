"""Build real commits and honest review inputs. Keep the labels outside the rule."""

import hashlib
import json
import os
import random
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from oracle import (KINDS, Review, answered_posts, contested, explain, final, landing,
                    pointed, published_where, put_back_refused, refused_first, refused_report,
                    rejected_left_out)
from server import (REFUSALS, NotFound, Refused, Server, Unread, blobs, exists, git, invoke,
                    merge, tree)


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


class World:
    def __init__(self, root, seed, rule, reader_shift=0, cut=None):
        self.root, self.seed = root, seed
        self.rand = random.Random(seed)
        # The rule's module, or a mutant of it (mutations.load): the rule takes no switch.
        self.rule = rule
        self.reader_shift = reader_shift
        # The cut-off class: the request of the class's command that fails, as
        # (method, occurrence, mode), or None for the uncut world.
        self.cut = cut
        # Set by attempt(): which command, every cut its requests allow (uncut world),
        # whether the world after it is compared with the uncut one, and its standing.
        self.subject = self.trace = self.final = None
        self.compare = False
        # The answers of covers, publish and withdraw, for the renamed replay.
        self.outcomes = []
        self.shapes = set()
        self.reviews = {}
        self.made = {}
        self.machines = {}
        self.user_env = None
        # Reviews withdrawn by a call that ended `withdrawn`, and by every call before it
        # in the same place (a withdrawal is completed by the next one).
        self.withdrawn = set()
        # Reviews marked by calls that did not end `withdrawn`, per place, not yet owed.
        self.pending = {}
        self.published = {}
        self.problems = []
        self.refusals = set()
        self.events = []
        self.exceptional = False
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
        git(root, "init", "-q", "--bare", "-b", "main", str(self.remote))
        self.base = commit(self.remote, "L", git(self.remote, "mktree", data=""))
        git(self.remote, "update-ref", "refs/heads/main", self.base)
        self.server = Server(self.remote, seed)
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

    def track(self, repo=None):
        git(repo or self.dev, "fetch", "-q", "origin", "main:refs/remotes/origin/main")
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
        """Move main on R, leaving clones' origin/main untouched."""
        self.send(head, repo)
        old = self.server.tip
        if kind == "squash":
            merged, conflicts = merge(self.remote, old, head)
            assert not conflicts
            tip = commit(self.remote, subject, merged, old)
            assert tip != head
            self.server.add_pull(head, state="closed")
            self.mark("main-squash")
        else:
            git(self.remote, "merge-base", "--is-ancestor", old, head)
            tip = head
            self.exceptional = True
            self.mark(kind)
        git(self.remote, "update-ref", "refs/heads/main", tip, old)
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

    def review(self, head, verdict="READY", *, after=None, start=None,
               integration=None, repo=None, reread=False, old_format=False):
        repo = self.door(repo or self.dev)
        target = tree(repo, head)
        # Section 2 uses 16 hex digits. Vary prefixes as real review IDs do.
        rid = hashlib.sha256(f"{self.seed}/{len(self.reviews)}".encode()).hexdigest()[:16]
        request = dict(id=rid, head=head, tree=target, predecessor=after)
        markers = {}
        if integration:
            kind = "integration"
            parents = git(repo, "rev-list", "--parents", "-1", head).split()[1:]
            left, right = parents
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
                request["reread"] = True
                self.mark("unchanged-rereview")
            else:
                origin = tree(repo, start) if start else self.reviews[after].tree
            if after and self.reviews[after].tree != origin and not reread:
                self.mark("mistaken-predecessor")
        else:
            kind = "full"
            tracking = "refs/remotes/origin/main"
            base = git(repo, "merge-base", head, tracking)
            origin = tree(repo, base)
            if git(repo, "rev-parse", tracking) != self.server.tip:
                self.mark("behind-at-review")
        request.update(kind=kind, base=origin)
        self.reviews[rid] = Review(rid, verdict, origin, target, blobs(repo, origin),
                                   blobs(repo, target), after, markers, reread)
        ended = datetime(2001, 2, 3, tzinfo=timezone.utc) + timedelta(seconds=len(self.reviews))
        reviewer = READERS[(self.seed + len(self.reviews) + self.reader_shift) % len(READERS)]
        if reviewer != "native":
            reviewer = f"{reviewer}{len(self.reviews)}"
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
        return rid

    def red(self, why):
        self.problems.append((self.exceptional, why))

    def ask(self, command, *args, **kwargs):
        """Call the rule. A server error it lets escape is red, answered as `raised`."""
        try:
            with self.caller():
                return getattr(self.rule, command)(*args, **kwargs)
        except (Unread, NotFound, Refused) as exc:
            self.red(f"{command} let the server's {type(exc).__name__} escape instead of "
                     "answering")
            return dict(outcome="raised", posted=None, covered=None, how=None, receipts=[],
                        marked=[], failed=[], kept=[], not_judged=[], pointers={},
                        reason=repr(exc))

    def check(self, when, *, withdrawal=False, fresh=None):
        tip = self.server.tip
        if withdrawal:
            heads = {p["head"] for p in self.server.open() if p["verdict"] == "success"}
        else:
            # An S7 replacement is another poster's verdict, even if both are green.
            heads = {h for h, status in self.published.items() if self.server.newest(h) is status}
        for head in sorted(heads):
            result = landing(self.remote, tip, head)
            gone = self.withdrawn
            if head == fresh:
                # A success posted now may not rest on a review whose mark is on disk,
                # even when the withdrawal that wrote it is not completed yet.
                gone = gone.union(*self.pending.values())
            missing = result.missing(self.reviews.values(), gone)
            if not missing:
                continue
            if withdrawal and result.missing(self.reviews.values(), set()):
                continue
            self.red(f"{when}, H {head[:10]} on {tip[:10]} lacks READY evidence "
                     + explain(missing))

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
        answer = self.ask("publish", str(repo), head, self.server, machine=machine)
        events = self.server.status_events[start:]
        self.outcomes.append(("publish", repo.name, head, answer["outcome"],
                              answer.get("posted"), answer.get("how"),
                              tuple(answer.get("receipts") or ())))
        if not missing:
            bases = git(self.remote, "merge-base", "--all", self.server.tip, head).split()
            if len(bases) == 1:
                cov = self.ask("covers", str(repo), head, bases[0], machine=machine)
                self.outcomes.append(("covers", repo.name, head, cov["covered"],
                                      cov.get("how"), tuple(cov.get("receipts") or ())))
                if cov["covered"]:
                    for why in rejected_left_out(self.reviews, cov.get("receipts") or ()):
                        self.red(f"covers {head[:10]}: {why}")
        outcome = answer["outcome"]
        self.events.append(f"{repo.name} {head[:10]} {outcome}")
        problem = final(before, events, actor, head, self.server.verdict(head), answer)
        if problem:
            self.red(f"{head[:10]} {problem}")
        for where in published_where(events, actor):
            self.red(where)
        own = answered_posts(events, actor)
        if own and (outcome == "unread" or not answer["posted"]):
            # Section 4: `posted` says a POST was sent; `unread` failed before any write.
            self.red(f"publish {head[:10]} answered {outcome} with posted={answer['posted']} "
                     f"after {len(own)} status(es) it posted were recorded and answered")
        if outcome != "raised":
            for why in refused_report("publish", head, events, actor, answer):
                self.red(why)
        self.marked_success(repo, head, answer, "publish")
        if outcome == "published":
            if missing:
                self.red("published a head absent from R")
            elif self.server.verdict(head) != "success":
                self.red("published without a current success")
            else:
                description = self.server.newest(head)["description"]
                if not pointed(description, machine, git_dir):
                    self.red("published status lacks the publishing machine and Git directory: "
                             + repr(description))
                self.mark("published")
                self.published[head] = self.server.newest(head)
                self.check("at publication", fresh=head)
                for why in rejected_left_out(self.reviews, answer.get("receipts") or ()):
                    self.red(f"publish {head[:10]}: {why}")
        elif (outcome == "refused" and honest and branch_head
              and not (fork or missing or self.exceptional)):
            kinds = self.refusal_kinds(repo, head)
            if kinds == set():
                self.red(f"publish {head[:10]} refused complete evidence, made in this clone on "
                         "this machine, in no shape section 1 names (What is refused): "
                         + answer["reason"])
            elif kinds:
                self.refusals.update(kinds)
        return answer

    def refusal_kinds(self, repo, head):
        """Section 1, What is refused: None when the evidence for what lands is not complete
        (the refusal is the rule's to make), else the kinds of the closed list (KINDS) that
        the world built here; an empty set is a refusal of a kind no one named."""
        result = landing(self.remote, self.server.tip, head)
        gone = self.withdrawn | self.markers(repo)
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
        if head in self.rewritten:
            kinds.add(self.rewritten[head])
        assert kinds <= KINDS, kinds
        return kinds

    def lacks(self, repo, head):
        """`partial` or `shallow` when this clone is one and lacks an object the judgement
        needs: a commit from the merge base R names to the head, a parent of one, or a tree
        or blob of any of them. None otherwise."""
        clone = self.home[repo]
        if invoke(clone, "config", "--get", "remote.origin.promisor",
                  codes=(0, 1)).stdout.strip() == "true":
            kind = "partial"
        elif git(clone, "rev-parse", "--is-shallow-repository") == "true":
            kind = "shallow"
        else:
            return None
        bases = git(self.remote, "merge-base", "--all", self.server.tip, head).split()
        needed = set(git(self.remote, "rev-list", "--parents", head,
                         *("^" + base for base in bases)).split()) | {head, *bases}
        known = git(clone, "cat-file", "--batch-check", data="\n".join(sorted(needed)) + "\n")
        if any(line.endswith(" missing") for line in known.splitlines()):
            return kind
        objects = git(clone, "rev-list", "--objects", "--missing=print", "--no-walk",
                      *sorted(needed))
        return kind if any(line.startswith("?") for line in objects.splitlines()) else None

    def marked_success(self, repo, head, answer, command):
        """Section 1, Withdrawn (c): in the clone that holds the marks, `publish` never ends
        with `success` the newest on a commit whose verdict needs a withdrawn review; the
        answer may be `unconfirmed`."""
        if (answer.get("outcome") in ("unconfirmed", "unread", "raised")
                or self.server.verdict(head) != "success"):
            # A call cut off is judged on its rerun (section 1, Cut off).
            return
        result = landing(self.remote, self.server.tip, head)
        marks = self.markers(repo)
        if (marks and result.missing(self.reviews.values(), self.withdrawn | marks)
                and not result.missing(self.reviews.values(), self.withdrawn)):
            self.red(f"after {command}, {head[:10]} keeps success the newest in "
                     f"{self.home[repo].name} on a review marked there "
                     f"({answer.get('outcome')})")

    def markers(self, repo):
        return {json.loads(marker.read_text())["id"]
                for marker in review_dir(self.home[repo]).glob("*.withdrawn.json")}

    def withdraw(self, head, *targets, repo=None):
        repo = self.door(repo or self.dev)
        place = self.place(repo)
        held = exists(self.remote, head)
        unread = self.server.unread
        before = self.markers(repo)
        start = len(self.server.status_events)
        actor = self.server.actor
        answer = self.ask("withdraw", str(repo), head, "review retracted", self.server,
                          machine=place[0])
        events = self.server.status_events[start:]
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
                         "back over a success that the server refused")
        if held and unread == self.server.unread and not opened:
            if newest != "failure" and head not in interrupted:
                self.red(f"withdraw {head[:10]} from {repo.name} left newest verify/verdict "
                         f"{newest!r} ({answer['outcome']})")
            elif not interrupted and answer["outcome"] != "withdrawn":
                self.red(f"withdraw {head[:10]} answered {answer['outcome']} instead of withdrawn")
        present = self.markers(repo)
        marked = present - before
        if opened and (marked or answer["marked"]):
            self.red(f"withdraw {head[:10]} had its first post refused, yet marked "
                     + ",".join(sorted(marked | set(answer["marked"]))))
        if not held and (answer["outcome"] != "refused" or marked or answer["marked"]
                         or answer["failed"] or newest is not None):
            self.red("withdrawal of an absent commit must refuse without writing")
        # Section 4: `marked` and `failed` say what the call wrote, also when it was cut.
        answered = answer["outcome"] != "raised"
        if answered and not marked <= set(answer["marked"]) <= present:
            self.red(f"withdraw {head[:10]} answered marked={sorted(answer['marked'])} "
                     f"({answer['outcome']}) but wrote {sorted(marked)}")
        given = {e.commit for e in answered_posts(events, actor) if e.state == "failure"}
        if answered and not given <= set(answer["failed"]):
            self.red(f"withdraw {head[:10]} ({answer['outcome']}) gave failure to "
                     + ",".join(c[:10] for c in sorted(given - set(answer["failed"])))
                     + " without listing it in failed")
        if answered:
            for why in refused_report("withdraw", head, events, actor, answer):
                self.red(why)
            # Section 1, Ended: a re-read and the NEEDS_FIX it settled are marked together.
            for why in rejected_left_out(self.reviews, marked, within=present, place=place,
                                         made=self.made):
                self.red(f"withdraw {head[:10]} marked {why}")
        if answer["outcome"] == "withdrawn":
            if not answer["failed"] or answer["failed"][0] != head:
                self.red("confirmed withdrawal did not list the named commit first")
            for commit_id in answer["failed"]:
                if self.server.verdict(commit_id) != "failure":
                    self.red(f"withdrawal confirmed without failure on {commit_id[:10]}")
        for other in answer["not_judged"]:
            if answer["pointers"].get(other) != self.server.newest(other).get("description"):
                self.red(f"missing or changed status description for {other[:10]}")
        details = " ".join(f"{key}=" + ",".join(v[:10] for v in answer[key])
                           for key in ("marked", "failed", "kept", "not_judged") if answer[key])
        self.events.append(f"{place[0]}/{repo.name} withdraw {head[:8]} "
                           f"{answer['outcome']} {details}")
        # Section 1(b) uses the generator's labels, never an origin read from disk.
        self.mark("withdrawal")
        if answer["outcome"] == "withdrawn":
            self.mark("withdrawn")
            marked.update(targets)
        own = {rid for rid in marked if self.made.get(rid) == place}
        if answer["outcome"] == "withdrawn":
            # This call owes its own reviews and every mark an earlier call left in
            # this clone on this machine.
            if self.pending.get(place):
                self.mark("withdrawal-completes-earlier")
            self.withdrawn |= own | self.pending.pop(place, set())
            self.check("after withdrawal", withdrawal=True)
        elif own and answer["outcome"] in ("unread", "unconfirmed"):
            # Section 1, A withdrawal is completed by the next one.
            self.pending.setdefault(place, set()).update(own)
            self.mark("withdrawal-left-marks")
        return answer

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
            if after:
                after()
        self.compare = after is None
        self.final = answer["outcome"], self.standing()
        return answer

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
            if self.server.held:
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
        """The newest verify/verdict on every commit and the marks in every clone."""
        verdicts = {c: self.server.verdict(c) for c in self.server.history}
        marks = {repo.name: sorted(self.markers(repo)) for repo in self.clones
                 if review_dir(repo).is_dir()}
        return verdicts, marks
