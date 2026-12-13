"""A local repository and the server observations from INTERFACE section 4."""

import os
import subprocess
from collections import defaultdict, namedtuple
from contextlib import contextmanager


StatusEvent = namedtuple("StatusEvent", "action commit actor state")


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
        self.fail_next = None
        self.unread = 0
        self.actor = "reviewer"
        # A caller's HOME and GIT_* cannot affect the server's own Git.
        self.env = os.environ.copy()

    def request(self, name):
        if self.fail_next == name:
            self.fail_next = None
            self.unread += 1
            raise Unread(name)

    @property
    def tip(self):
        return git(self.repo, "rev-parse", "main", env=self.env)

    def add_pull(self, head, *, fork=False, state="open", base="main"):
        self.prs.append(dict(number=len(self.prs) + 1, state=state, head=head,
                             head_in_repo=not fork, base=base))

    def default_branch(self):
        self.request("default_branch")
        return "main"

    def compare(self, branch, head):
        self.request("compare")
        if not exists(self.repo, head, env=self.env):
            raise NotFound(head)
        bases = sorted(git(self.repo, "merge-base", "--all", branch, head, env=self.env).split())
        ahead = int(git(self.repo, "rev-list", "--count", branch + ".." + head, env=self.env))
        if self.after_compare:
            callback, self.after_compare = self.after_compare, None
            callback()
        return dict(merge_base=bases[self.seed % len(bases)], ahead_by=ahead)

    def pulls(self, commit):
        self.request("pulls")
        if not exists(self.repo, commit, env=self.env):
            return []
        return [pr.copy() for pr in self.prs if not invoke(
            self.repo, "merge-base", "--is-ancestor", commit, pr["head"],
            codes=(0, 1), env=self.env).returncode]

    def statuses(self, commit):
        self.request("statuses")
        self.status_events.append(StatusEvent("read", commit, self.actor, self.verdict(commit)))
        return [s.copy() for s in self.history[commit]]

    def newest(self, head):
        return next((s for s in self.history.get(head, ())
                     if s["context"] == "verify/verdict"), {})

    def verdict(self, head):
        return self.newest(head).get("state")

    def post_status(self, commit, state, description):
        self.request("post_status")
        if not exists(self.repo, commit, env=self.env):
            raise NotFound(commit)
        if self.before_post:
            callback, self.before_post = self.before_post, None
            callback()
        self.history[commit].insert(0, dict(context="verify/verdict", state=state,
                                            description=description, creator=self.actor))
        self.status_events.append(StatusEvent("post", commit, self.actor, state))
        if self.after_post:
            callback, self.after_post = self.after_post, None
            callback(commit, state)

    def open_heads(self):
        self.request("open_heads")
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
