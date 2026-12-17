"""A local repository and the server observations from INTERFACE section 4."""

import copy
import os
import subprocess
from collections import defaultdict, namedtuple
from contextlib import contextmanager


# `action` is "read", "post", "unread" (a request that failed; `state` then names the
# method), "refused" (a POST the server answered and did not record; `state` is the state
# it asked for), "compare" (`state` the branch, `base` the merge base it answered) or
# "heads" (a `branch_heads` answered: `heads` the branches it named); a compare also has
# `ahead` (its `ahead_by`) and `tip` (the branch's tip it answered against). `heads` is, for a
# post, the branches of R whose head the commit was then. `status` is, for a post, the
# verify/verdict status it recorded, and for a read the newest verify/verdict status the
# read showed (the same object while it stands).
StatusEvent = namedtuple("StatusEvent", "action commit actor state heads status base ahead tip",
                         defaults=((), None, None, None, None))

# Section 2: statuses of other contexts that other posters put on the same commits.
CONTEXTS = ("ci/build", "ci/lint")


# Section 4, Refused: the two scopes of a refusal, the cut-off class's modes for them.
REFUSALS = ("refused per caller", "refused per commit")


# Section 2: the default branch's rules, drawn per world. `governed`: a merge queue, and
# the queue's ruleset lets an admin role bypass only through a pull request (Endoxia's
# main); `hidden`: the same, its bypass list not returned to the token; `no-queue`: rules
# without a merge queue; `always`: a queue whose ruleset lets an actor bypass always.
# The kinds of rules a world's default branch has (INTERFACE.md section 1, Governed): a
# merge queue whose ruleset lets an actor bypass only through a pull request (its bypass
# list returned, or `hidden` from the token), none, or one whose ruleset lets an actor
# bypass `always` or `exempt`, either of which pushes directly.
GOVERNANCE = ("governed", "hidden", "no-queue", "always", "exempt")
QUEUE, OTHER = 7, 9


def ruleset_data(kind):
    """The rules active on the default branch and the rulesets that hold them, for one
    kind of GOVERNANCE: ([rule], {ruleset id: what `GET rulesets/<id>` answers})."""
    checks = dict(type="required_status_checks", ruleset_id=QUEUE, parameters=dict(
        required_status_checks=[dict(context="verify/verdict")]))
    deletion = dict(type="deletion", ruleset_id=OTHER, parameters={})
    admin = dict(actor_id=5, actor_type="RepositoryRole", bypass_mode="pull_request")
    bypass = [admin]
    if kind in ("always", "exempt"):
        bypass = [admin, dict(actor_id=12, actor_type="Integration", bypass_mode=kind)]
    # GitHub returns `bypass_actors` only to a token that may administer the repository.
    queue_set = dict(id=QUEUE, name="main", target="branch", enforcement="active")
    if kind != "hidden":
        queue_set["bypass_actors"] = bypass
    # A ruleset that holds no merge_queue rule lets a deploy key bypass always: a direct
    # push must pass the queue's ruleset too, so this one does not ungovern the branch.
    other_set = dict(id=OTHER, name="keep", target="branch", enforcement="active",
                     bypass_actors=[dict(actor_id=3, actor_type="DeployKey",
                                         bypass_mode="always")])
    if kind == "no-queue":
        return [checks, deletion], {QUEUE: queue_set, OTHER: other_set}
    queue = dict(type="merge_queue", ruleset_id=QUEUE, parameters=dict(
        merge_method="SQUASH", grouping_strategy="ALLGREEN"))
    return [checks, queue, deletion], {QUEUE: queue_set, OTHER: other_set}


class Unread(Exception):
    pass


class NotFound(Exception):
    pass


class Refused(Exception):
    """Section 4: the server answered a POST and recorded nothing (a token without the
    permission, the status limit, a redirect not followed for a POST)."""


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


def between(repo, base, head, *, env=None):
    """The commits reachable from `head` and not from `base`, newest first, from two whole
    walks. Git's `base..head` stops its walk by commit date: where a commit is dated after
    its descendants it counts ancestors of `base` as new (INTERFACE.md section 5, S2)."""
    gone = set(git(repo, "rev-list", base, env=env).split())
    return [c for c in git(repo, "rev-list", head, env=env).split() if c not in gone]


def exists(repo, commit, *, env=None):
    return not invoke(repo, "cat-file", "-e", commit + "^{commit}",
                      codes=(0, 1, 128), env=env).returncode


class Server:
    def __init__(self, path, seed, branch="main", contexts=None, name="o/r"):
        self.repo = path
        self.seed = seed
        # Section 2: the default branch's name, drawn per world; the repository's name as
        # GitHub gives it (`full_name`).
        self.branch = branch
        self.name = name
        # Section 2: the default branch's rules (GOVERNANCE), governed unless drawn.
        self.governance = "governed"
        # Section 2: before a request, another poster may put a status of another context on
        # the commit it names, drawn from a generator of its own (None: never).
        self.contexts = contexts
        self.prs = []
        self.history = defaultdict(list)
        self.status_events = []
        self.after_compare = None
        self.before_post = None
        self.after_post = None
        # Every request the rule makes, as (actor, method), in order.
        self.requests = []
        # Each read of the open heads' list: who read it, and how many status events had
        # been recorded when it was read (section 1, Cut off, then run again).
        self.listed = []
        # The cut-off class: [actor, method, occurrences still to pass, mode] of the request
        # that fails, counted from when it was armed. A POST fails "unrecorded", "lost"
        # (recorded, and its answer lost) or refused, per caller or per commit; any other
        # request fails unanswered.
        self.cut = None
        self.unread = 0
        # A refused POST leaves its caller refused from then on (section 4: the same command
        # run again is refused again), in one of two scopes: (caller, None) every later POST
        # of that caller (a token without the permission), (caller, commit) only its POSTs on
        # that commit (the 1,000-status limit). `refused` counts the refusals.
        self.refusing = set()
        self.refused = 0
        # Between two requests: [actor, requests still to pass, callback], each callback run
        # just before that actor's request numbered by the count (one whole command, or an
        # author's push).
        self.holds = []
        # POSTs to refuse: [actor, commit, POSTs of that actor on it still to pass, scope].
        self.refuse_on = []
        self.posts = defaultdict(int)
        # S10 broken: open_heads reads a pull request's verdict from another commit of it.
        self.short_lists = False
        # Section 4, open_heads: each entry carries its verdict's URL, as the real port's
        # GraphQL rollup does (the zero-read path); False gives entries without it, as a port
        # that does not list it, and the rule reads the head's statuses (the one-read path).
        self.lists_urls = True
        # Who each caller posts as; two sessions of one person share a token.
        self.identities = {}
        self.actor = "reviewer"
        # A caller's HOME and GIT_* cannot affect the server's own Git.
        self.env = os.environ.copy()

    def request(self, name, commit=None):
        """Count a request and fail it when it is the cut.

        Returns True when the request is a POST to record whose answer is then lost, and
        "refused" when it is a POST to refuse."""
        due = []
        for hold in list(self.holds):
            if hold[0] == self.actor:
                hold[1] -= 1
                if not hold[1]:
                    self.holds.remove(hold)
                    due.append(hold[2])
        for callback in due:
            callback()
        if self.contexts and commit and self.contexts.random() < 0.5 and exists(
                self.repo, commit, env=self.env):
            # Another poster's status of another context lands between two requests.
            self.other_context(commit, self.contexts.choice(CONTEXTS),
                               self.contexts.choice(("success", "failure", "pending")))
        self.requests.append((self.actor, name))
        if name == "post_status":
            self.posts[self.actor, commit] += 1
            for entry in list(self.refuse_on):
                if entry[:2] == [self.actor, commit] and entry[2] == self.posts[self.actor, commit]:
                    self.refuse_on.remove(entry)
                    self.refusing.add((self.actor, commit if entry[3] == REFUSALS[1] else None))
                    return "refused"
        if self.cut and self.cut[4] and self.cut[0] == self.actor and name == "post_status":
            # Armed after the actor's next POST: its requests count from then on.
            self.cut[4] = False
        elif self.cut and not self.cut[4] and self.cut[:2] == [self.actor, name]:
            self.cut[2] -= 1
            if not self.cut[2]:
                mode, self.cut = self.cut[3], None
                if mode in REFUSALS:
                    self.refusing.add((self.actor, commit if mode == REFUSALS[1] else None))
                    return "refused"
                self.unread += 1
                if mode == "lost":
                    return True
                self.status_events.append(StatusEvent("unread", commit, self.actor, name))
                raise Unread(name)
        return False

    def arm(self, method, occurrence, mode="unanswered", *, after_post=False):
        """Make the given occurrence (1 for the first) of a method fail for this actor,
        counted from now, or with `after_post` from its next POST on."""
        assert (mode in ("unrecorded", "lost", *REFUSALS)) == (method == "post_status"), (
            method, mode)
        self.cut = [self.actor, method, occurrence, mode, after_post]

    def hold(self, index, callback):
        """Run callback, one whole command, just before this actor's request number index
        (1 for the first), counted from now."""
        self.holds.append([self.actor, index, callback])

    def refuse(self, commit, occurrence, scope):
        """Refuse this actor's POST number `occurrence` (1 for the first) on the commit,
        counted from now, and from then on in the scope (section 4)."""
        self.refuse_on.append([self.actor, commit, self.posts[self.actor, commit] + occurrence,
                               scope])

    def branches(self, commit):
        """The branches of R whose head is the commit, from R's own refs."""
        if not exists(self.repo, commit, env=self.env):
            return []
        return sorted(git(self.repo, "for-each-ref", "--points-at", commit,
                          "--format=%(refname:short)", "refs/heads/", env=self.env).split())

    @property
    def tip(self):
        return git(self.repo, "rev-parse", "refs/heads/" + self.branch, env=self.env)

    def add_pull(self, head, *, fork=False, state="open", base=None):
        """Open a pull request of `head` into `base` (the default branch unless named)."""
        number = len(self.prs) + 1
        self.prs.append(dict(number=number, state=state, head=head,
                             head_in_repo=not fork, base=base or self.branch))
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
        return self.branch

    def full_name(self):
        self.request("full_name")
        return self.name

    def rules(self, branch):
        """Section 4: the rules active on the branch, from every ruleset; none on a branch
        no ruleset targets."""
        self.request("rules")
        rules, _ = ruleset_data(self.governance)
        return [dict(rule) for rule in rules] if branch == self.branch else []

    def ruleset(self, ruleset_id):
        """Section 4: one ruleset; `bypass_actors` absent when the token may not see it."""
        self.request("ruleset")
        _, sets = ruleset_data(self.governance)
        if ruleset_id not in sets:
            # A ruleset R does not have: GitHub's 404, a read that failed (section 4).
            self.unread += 1
            self.status_events.append(StatusEvent("unread", None, self.actor, "ruleset"))
            raise Unread(f"ruleset {ruleset_id}")
        return copy.deepcopy(sets[ruleset_id])

    @property
    def governed(self):
        """Section 1, Governed: a merge queue, and no `always` bypass of it."""
        return self.governance in ("governed", "hidden")

    def compare(self, branch, head):
        self.request("compare", head)
        if not exists(self.repo, head, env=self.env) or invoke(
                self.repo, "rev-parse", "--verify", "--quiet", "refs/heads/" + branch,
                codes=(0, 1), env=self.env).returncode:
            raise NotFound(head)
        bases = sorted(git(self.repo, "merge-base", "--all", branch, head, env=self.env).split())
        # GitHub's ahead_by is exact: the commits of the head that the branch lacks.
        ahead = len(between(self.repo, branch, head, env=self.env))
        named = bases[self.seed % len(bases)]
        # `tip`: the branch's tip it answered against (section 1, One observation per head:
        # a head is judged at the compare the call made, against that tip).
        tip = git(self.repo, "rev-parse", "refs/heads/" + branch, env=self.env)
        self.status_events.append(StatusEvent("compare", head, self.actor, branch, base=named,
                                              ahead=ahead, tip=tip))
        if self.after_compare:
            callback, self.after_compare = self.after_compare, None
            callback()
        return dict(merge_base=named, ahead_by=ahead)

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
        heads = self.branches(commit)
        self.status_events.append(StatusEvent("heads", commit, self.actor, None, tuple(heads)))
        return heads

    def statuses(self, commit):
        self.request("statuses", commit)
        if not exists(self.repo, commit, env=self.env):
            # Section 4: a list that cannot be read, a 404 on statuses included, is Unread.
            self.unread += 1
            self.status_events.append(StatusEvent("unread", commit, self.actor, "statuses"))
            raise Unread("statuses")
        newest = self.newest(commit) or None
        self.status_events.append(StatusEvent("read", commit, self.actor, self.verdict(commit),
                                              status=newest))
        return [s.copy() for s in self.history[commit]]

    def newest(self, head):
        return next((s for s in self.history.get(head, ())
                     if s["context"] == "verify/verdict"), {})

    def verdict(self, head):
        return self.newest(head).get("state")

    def post_status(self, commit, state, description, target_url=None):
        lost = self.request("post_status", commit)
        if not exists(self.repo, commit, env=self.env):
            raise NotFound(commit)
        if lost == "refused" or {(self.actor, None), (self.actor, commit)} & self.refusing:
            self.refused += 1
            # Another caller's post lands around a refused POST as around a recorded one.
            if self.before_post:
                callback, self.before_post = self.before_post, None
                callback()
            self.status_events.append(StatusEvent("refused", commit, self.actor, state))
            if self.after_post:
                callback, self.after_post = self.after_post, None
                callback(commit, "refused")
            raise Refused("verify/verdict not recorded: the server refused the status")
        if self.before_post:
            callback, self.before_post = self.before_post, None
            callback()
        self.put(commit, state, description, target_url)
        if self.after_post:
            callback, self.after_post = self.after_post, None
            callback(commit, state)
        if lost:
            self.status_events.append(StatusEvent("unread", commit, self.actor, "post_status"))
            raise Unread("post_status")

    def other_context(self, commit, context, state):
        """S7: another system's status of a context of its own, now the commit's newest."""
        self.history[commit].insert(0, dict(context=context, state=state,
                                            description="another system's check",
                                            target_url=f"https://ci.invalid/{context}",
                                            creator="ci-bot"))

    def put(self, commit, state, description, target_url=None):
        """Record a status as the current actor. The harness's own posts come here."""
        # A status names who posted it as GitHub knows them: the token's owner.
        status = dict(context="verify/verdict", state=state, description=description,
                      target_url=target_url,
                      creator=self.identities.get(self.actor, self.actor))
        self.history[commit].insert(0, status)
        self.status_events.append(StatusEvent("post", commit, self.actor, state,
                                              tuple(self.branches(commit)), status))

    def open_heads(self):
        """Section 4: each open pull request's head, and the commit its verdict is read
        from. S10 holds when that is the head; with short lists (a pull request of more
        commits than the query lists) it is the last commit listed, here the head's first
        parent when the pull request has another commit of its own."""
        self.request("open_heads")
        heads = []
        for pr in self.open():
            listed = pr["head"]
            if self.short_lists:
                parent = git(self.repo, "rev-list", "--first-parent", "--max-count=1",
                             "--skip=1", pr["head"], "^refs/heads/" + self.branch,
                             env=self.env)
                listed = parent or listed
            entry = dict(number=pr["number"], head=pr["head"], commit=listed,
                         verdict=self.verdict(listed))
            if self.lists_urls:
                entry["target_url"] = self.newest(listed).get("target_url")
            heads.append(entry)
        # A rollup observes only the state on the commit it actually lists.
        self.listed.append((self.actor, len(self.status_events),
                            frozenset(row["head"] for row in heads if row["head"] == row["commit"])))
        return heads

    def open(self):
        """The open pull requests' heads and their verdicts, read by the harness."""
        return [dict(number=p["number"], head=p["head"], verdict=self.verdict(p["head"]))
                for p in self.prs if p["state"] == "open"]

    def identity(self):
        self.request("identity")
        return self.identities.get(self.actor, self.actor)

    @contextmanager
    def as_actor(self, name):
        previous, self.actor = self.actor, name
        try:
            yield
        finally:
            self.actor = previous
