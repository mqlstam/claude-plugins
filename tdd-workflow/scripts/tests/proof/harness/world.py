"""Build real commits and honest review inputs. Keep the labels outside the rule."""

import hashlib
import json
import os
import random
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from oracle import Review, contested, explain, final, landing
from server import Server, blobs, exists, git, merge, tree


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


READERS = (
    "native",
    "attested:codex:gpt-5.4:t",
    "attested:claude:opus-4.6:t",
    "attested:gemini:gemini-4-neon:t",
    "attested:acme:future-9:t",
    "reader:claude:opus-4.6:s",
    "reader:gemini:gemini-4-neon:s",
)


def review_dir(repo):
    return repo / ".git" / "verify-reviews"


class World:
    def __init__(self, root, seed, rule, mutation, reader_shift=0):
        self.root, self.seed = root, seed
        self.rand = random.Random(seed)
        self.rule, self.mutation = rule, mutation
        self.reader_shift = reader_shift
        self.outcomes = []
        self.shapes = set()
        self.reviews = {}
        self.made = {}
        self.machines = {}
        self.user_env = None
        self.withdrawn = set()
        self.published = {}
        self.problems = []
        self.refusals = set()
        self.events = []
        self.exceptional = False
        self.clones = []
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
        return self.register(dest)

    def register(self, repo, machine="desktop"):
        self.clones.append(repo)
        self.machines[repo] = machine
        return repo

    def place(self, repo):
        # All generated clones are ordinary checkouts, including the directory copies.
        return self.machines[repo], str((repo / ".git").resolve())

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
        repo = repo or self.dev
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
        pool = [r for r in READERS if not (integration and r.startswith("reader:"))]
        reviewer = pool[(self.seed + len(self.reviews) + self.reader_shift) % len(pool)]
        if reviewer != "native":
            reviewer = f"{reviewer}{len(self.reviews)}"
        receipt = dict(id=rid, tree=target, verdict=verdict, reviewer=reviewer,
                       ended=ended.isoformat())
        self.made[rid] = self.place(repo)
        machine, git_dir = self.made[rid]
        if not old_format:
            receipt["origin"] = dict(machine=machine, git_dir=git_dir)
        directory = review_dir(repo)
        directory.mkdir(exist_ok=True)
        for suffix, obj in ((".json", request), (".receipt.json", receipt)):
            (directory / (rid + suffix)).write_text(json.dumps(obj) + "\n")
        git(repo, "update-ref", "refs/verify-reviews/" + rid, target)
        self.mark(kind, verdict)
        if repo != self.dev:
            self.mark("second-clone-review")
        return rid

    def red(self, why):
        self.problems.append((self.exceptional, why))

    def check(self, when, *, withdrawal=False):
        tip = self.server.tip
        if withdrawal:
            heads = {p["head"] for p in self.server.open_heads() if p["verdict"] == "success"}
        else:
            # An S7 replacement is another poster's verdict, even if both are green.
            heads = {h for h, status in self.published.items() if self.server.newest(h) is status}
        for head in sorted(heads):
            result = landing(self.remote, tip, head)
            missing = result.missing(self.reviews.values(), self.withdrawn)
            if not missing:
                continue
            if withdrawal and result.missing(self.reviews.values(), set()):
                continue
            self.red(f"{when}, H {head[:10]} on {tip[:10]} lacks READY evidence "
                     + explain(missing))

    def publish(self, head, *, repo=None, fork=False, missing=False, honest=True,
                refusal_kind=None):
        repo = repo or self.dev
        if not missing:
            self.send(head, repo)
            self.server.add_pull(head, fork=fork)
        machine, git_dir = self.place(repo)
        before = [s["state"] for s in self.server.history.get(head, ())
                  if s["context"] == "verify/verdict"]
        start = len(self.server.status_events)
        actor = self.server.actor
        with self.caller():
            answer = self.rule.publish(str(repo), head, self.server, mutation=self.mutation,
                                       machine=machine)
        self.outcomes.append((
            "publish",
            repo.name,
            head,
            answer["outcome"],
            answer.get("posted"),
            answer.get("how"),
            tuple(answer.get("receipts_used") or ()),
        ))
        if not missing:
            bases = git(self.remote, "merge-base", "--all", self.server.tip, head).split()
            if len(bases) == 1:
                with self.caller():
                    cov = self.rule.covers(str(repo), head, bases[0], mutation=self.mutation,
                                           machine=machine)
                self.outcomes.append((
                    "covers",
                    repo.name,
                    head,
                    cov["covered"],
                    cov.get("how"),
                    tuple(cov.get("receipts") or ()),
                ))
        outcome = answer["outcome"]
        self.events.append(f"{repo.name} {head[:10]} {outcome}")
        problem = final(before, self.server.status_events[start:], actor, head,
                        self.server.verdict(head), answer)
        if problem:
            self.red(f"{head[:10]} {problem}")
        if outcome == "published":
            if missing:
                self.red("published a head absent from R")
            elif self.server.verdict(head) != "success":
                self.red("published without a current success")
            else:
                description = self.server.newest(head)["description"]
                if not description.endswith(f" @ {machine}:{git_dir}"):
                    self.red("published status lacks the publishing machine and Git directory")
                self.mark("published")
                self.published[head] = self.server.newest(head)
                self.check("at publication")
        elif outcome == "refused" and honest and not (fork or missing or self.exceptional):
            result = landing(self.remote, self.server.tip, head)
            if result.changes and not result.missing(self.reviews.values(), self.withdrawn):
                self.refusals.add(refusal_kind or answer["reason"])
        return answer

    def markers(self, repo):
        return {json.loads(marker.read_text())["id"]
                for marker in review_dir(repo).glob("*.withdrawn.json")}

    def withdraw(self, head, *targets, repo=None):
        repo = repo or self.dev
        place = self.place(repo)
        held = exists(self.remote, head)
        unread = self.server.unread
        before = self.markers(repo)
        start = len(self.server.status_events)
        actor = self.server.actor
        with self.caller():
            answer = self.rule.withdraw(str(repo), head, "review retracted", self.server,
                                        mutation=self.mutation, machine=place[0])
        self.outcomes.append((
            "withdraw",
            repo.name,
            head,
            answer["outcome"],
            tuple(answer.get("marked") or ()),
            tuple(answer.get("failed") or ()),
            tuple(answer.get("kept") or ()),
            tuple(answer.get("not_judged") or ()),
            tuple(answer.get("unconfirmed") or ()),
        ))
        # A contest on a dependent head cannot excuse losing the named commit.
        newest = self.server.verdict(head)
        interrupted = set()
        if answer["outcome"] == "unconfirmed":
            events = self.server.status_events[start:]
            interrupted = {h for h in answer["failed"] if contested(events, actor, h)}
            if not interrupted:
                self.red("unconfirmed without three failures each superseded by another "
                         "poster's success on the same commit")
        if held and unread == self.server.unread:
            if newest != "failure" and head not in interrupted:
                self.red(f"withdraw {head[:10]} from {repo.name} left newest verify/verdict "
                         f"{newest!r} ({answer['outcome']})")
            elif not interrupted and answer["outcome"] != "withdrawn":
                self.red(f"withdraw {head[:10]} answered {answer['outcome']} instead of withdrawn")
        marked = self.markers(repo) - before
        if not held and (answer["outcome"] != "refused" or marked or answer["marked"]
                         or answer["failed"] or newest is not None):
            self.red("withdrawal of an absent commit must refuse without writing")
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
        if answer["outcome"] == "withdrawn":
            self.mark("withdrawn")
            marked.update(targets)
        self.withdrawn.update(rid for rid in marked if self.made[rid] == place)
        self.mark("withdrawal")
        if answer["outcome"] == "withdrawn":
            self.check("after withdrawal", withdrawal=True)
        return answer
