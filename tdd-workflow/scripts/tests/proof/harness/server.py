"""A local repository and the server observations from INTERFACE section 4."""

import os
import subprocess
from collections import defaultdict, namedtuple
from contextlib import contextmanager


# `action` is "read", "post", or "unread" (a request that failed; `state` then names the
# method). `heads` is, for a post, the branches of R whose head the commit was then.
StatusEvent = namedtuple("StatusEvent", "action commit actor state heads",
                         defaults=((),))


class Unread(Exception):
    pass


class NotFound(Exception):
    pass


def invoke(repo, *args, data=None, codes=(0,), env=None):
    # Local plumbing on tiny histories should finish even on a busy machine.
    proc = subprocess.run(["git", *args], cwd=repo, input=data, text=True,
                          capture_output=True, timeout=30, env=env)
    if proc.returncode not in codes:
        raise RuntimeError(f"git {args} in {repo} exited {proc.returncode}: "
                           f"{proc.stderr} {proc.stdout}")
    return proc


def git(repo, *args, **kwargs):
    return invoke(repo, *args, **kwargs).stdout.strip()


def tree(repo, rev):
    return git(repo, "rev-parse", rev + "^{tree}")


def blobs(repo, rev):
    # All generated names are flat and all generated files regular.
    result = {}
    for entry in git(repo, "ls-tree", "-r", rev).splitlines():
        info, path = entry.split("\t")
        result[path] = info.split()[2]
    return result


def merge(repo, a, b, *, env=None):
    p = invoke(repo, "merge-tree", "--write-tree", "--name-only", "--no-messages",
               a, b, codes=(0, 1), env=env)
    oid, *paths = p.stdout.splitlines()
    conflicts = set(filter(None, paths))
    if bool(p.returncode) != bool(conflicts):
        raise RuntimeError(f"unexpected merge output {p.stdout!r}")
    return oid, conflicts


def exists(repo, commit, *, env=None):
    return not invoke(repo, "cat-file", "-e", commit + "^{commit}",
                      codes=(0, 1, 128), env=env).returncode


class Server:
    def __init__(self, path, seed):
        self.repo = path
        self.seed = seed
        self.prs = []
        self.history = defaultdict(list)
        self.status_events = []
        self.after_compare = None
        self.before_post = None
        self.after_post = None
        # Every request the rule makes, as (actor, method), in order.
        self.requests = []
        # The cut-off class: [actor, method, occurrences still to pass, mode] of the request
        # that fails, counted from when it was armed. A POST fails "unrecorded" or "lost"
        # (recorded, and its answer lost); any other request fails unanswered.
        self.cut = None
        self.unread = 0
        self.actor = "reviewer"
        # A caller's HOME and GIT_* cannot affect the server's own Git.
        self.env = os.environ.copy()

    def request(self, name, commit=None):
        """Count a request and fail it when it is the cut.

        Returns True when the request is a POST to record whose answer is then lost."""
        self.requests.append((self.actor, name))
        if self.cut and self.cut[:2] == [self.actor, name]:
            self.cut[2] -= 1
            if not self.cut[2]:
                mode, self.cut = self.cut[3], None
                self.unread += 1
                if mode == "lost":
                    return True
                self.status_events.append(StatusEvent("unread", commit, self.actor, name))
                raise Unread(name)
        return False

    def arm(self, method, occurrence, mode="unanswered"):
        """Make the given occurrence (1 for the first) of a method fail for this actor."""
        assert (mode in ("unrecorded", "lost")) == (method == "post_status"), (method, mode)
        self.cut = [self.actor, method, occurrence, mode]

    def branches(self, commit):
        """The branches of R whose head is the commit, from R's own refs."""
        if not exists(self.repo, commit, env=self.env):
            return []
        return sorted(git(self.repo, "for-each-ref", "--points-at", commit,
                          "--format=%(refname:short)", "refs/heads/", env=self.env).split())

    @property
    def tip(self):
        return git(self.repo, "rev-parse", "main", env=self.env)

    def add_pull(self, head, *, fork=False, state="open", base="main"):
        number = len(self.prs) + 1
        self.prs.append(dict(number=number, state=state, head=head,
                             head_in_repo=not fork, base=base))
        # R keeps every pull request's head under refs/pull. An open pull request of R
        # itself has a branch of R as its head; a fork's has none (S6), and a landed
        # pull request's branch is gone.
        git(self.repo, "update-ref", f"refs/pull/{number}/head", head, env=self.env)
        if state == "open" and not fork:
            git(self.repo, "update-ref", f"refs/heads/pr-{number}", head, env=self.env)
        return number

    def push(self, number, head):
        """The author moves an open pull request's branch to a later commit."""
        pr = self.prs[number - 1]
        assert pr["state"] == "open" and pr["head_in_repo"]
        git(self.repo, "update-ref", f"refs/heads/pr-{number}", head, pr["head"], env=self.env)
        git(self.repo, "update-ref", f"refs/pull/{number}/head", head, env=self.env)
        pr["head"] = head

    def default_branch(self):
        self.request("default_branch")
        return "main"

    def compare(self, branch, head):
        self.request("compare", head)
        if not exists(self.repo, head, env=self.env):
            raise NotFound(head)
        bases = sorted(git(self.repo, "merge-base", "--all", branch, head, env=self.env).split())
        ahead = int(git(self.repo, "rev-list", "--count", branch + ".." + head, env=self.env))
        if self.after_compare:
            callback, self.after_compare = self.after_compare, None
            callback()
        return dict(merge_base=bases[self.seed % len(bases)], ahead_by=ahead)

    def pulls(self, commit):
        self.request("pulls", commit)
        if not exists(self.repo, commit, env=self.env):
            return []
        # S6: a fork's pull request is not listed, not even for its own head.
        return [pr.copy() for pr in self.prs if pr["head_in_repo"] and not invoke(
            self.repo, "merge-base", "--is-ancestor", commit, pr["head"],
            codes=(0, 1), env=self.env).returncode]

    def branch_heads(self, commit):
        self.request("branch_heads", commit)
        return self.branches(commit)

    def statuses(self, commit):
        self.request("statuses", commit)
        self.status_events.append(StatusEvent("read", commit, self.actor, self.verdict(commit)))
        return [s.copy() for s in self.history[commit]]

    def newest(self, head):
        return next((s for s in self.history.get(head, ())
                     if s["context"] == "verify/verdict"), {})

    def verdict(self, head):
        return self.newest(head).get("state")

    def post_status(self, commit, state, description):
        lost = self.request("post_status", commit)
        if not exists(self.repo, commit, env=self.env):
            raise NotFound(commit)
        if self.before_post:
            callback, self.before_post = self.before_post, None
            callback()
        self.put(commit, state, description)
        if self.after_post:
            callback, self.after_post = self.after_post, None
            callback(commit, state)
        if lost:
            self.status_events.append(StatusEvent("unread", commit, self.actor, "post_status"))
            raise Unread("post_status")

    def put(self, commit, state, description):
        """Record a status as the current actor. The harness's own posts come here."""
        self.history[commit].insert(0, dict(context="verify/verdict", state=state,
                                            description=description, creator=self.actor))
        self.status_events.append(StatusEvent("post", commit, self.actor, state,
                                              tuple(self.branches(commit))))

    def open_heads(self):
        self.request("open_heads")
        return self.open()

    def open(self):
        """The open pull requests' heads and their verdicts, read by the harness."""
        return [dict(number=p["number"], head=p["head"], verdict=self.verdict(p["head"]))
                for p in self.prs if p["state"] == "open"]

    def identity(self):
        self.request("identity")
        return self.actor

    @contextmanager
    def as_actor(self, name):
        previous, self.actor = self.actor, name
        try:
            yield
        finally:
            self.actor = previous
