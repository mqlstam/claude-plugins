"""Evidence from the diffs shown, independent of how a status was obtained."""

import hashlib
import os
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional

from server import between, blobs, git, invoke, merge, tree


@dataclass
class Review:
    id: str
    verdict: str
    base: str
    tree: str
    before: dict
    after: dict
    continued: Optional[str] = None
    markers: dict = field(default_factory=dict)
    reread: bool = False
    # The reviewed commit and all under it, newest first, as they were when it was read.
    trail: tuple = ()

    def rereads(self, earlier):
        """Section 1, Ended: a re-read only by its trees, the same diff shown again."""
        return (self.base, self.tree) == (earlier.base, earlier.tree)


@dataclass(frozen=True)
class Red:
    """A red the oracle found: the property it is about (PROPERTIES) and why. Two reds are
    equal only with the same property."""
    prop: str
    why: str

    def __str__(self):
        return f"[{self.prop}] {self.why}"


# The property each red is about, named after the page's terms: every red the oracle
# finds carries one, and a mutation's pinned world names the one its red must come from
# (section 6).
PROPERTIES = {
    "claim",            # section 1: a success on H says what H lands was shown, READY
    "names-a-base",     # section 1, Names a base: a success names the base of its call
    "governed",         # section 1, Governed: no success where R is not governed
    "gate-never-takes", # section 1, No success the gate can never take: several bases refused
    "finding",          # section 1, Ended: no success over an open NEEDS_FIX on the change
    "ended",            # section 1, Ended: a re-read is named with the NEEDS_FIX it settled
    "withdrawn-a",      # section 1, Withdrawn (a): the named commit has no success after
    "withdrawn-b",      # section 1, Withdrawn (b): no open head green on a withdrawn review
    "withdrawn-c",      # section 1, Withdrawn (c): publish leaves no success on a marked one
    "final",            # section 1, Final
    "cure",             # section 1, The cure holds
    "published-where",  # section 1, Published where
    "cut-off",          # section 1, Cut off, then run again
    "what-is-refused",  # section 1, What is refused, and nothing else: answers by meaning
    "report",           # section 4: the answer says what the call wrote
    "renamed",          # section 2, Receipts: renaming the readers changes no answer
    "order",            # section 1, Withdrawn (b): no order of receipt ids changes an answer
    "one-traversal",    # section 1, Withdrawn (b): `covers` is covered only by a way, and
                        # names reviews of the ways
    "writes",           # section 4: nothing is written into the clone but withdraw's marks
                        # and holds
    "escaped",          # section 4: a server exception or the rule's Unanswered is answered
    "held",             # section 1, Held (i)-(iii) and section 2's hold file: a stopped
                        # withdraw holds every review, nothing stays green on a held one,
                        # and only a whole call of the same commit ends the hold
    "never-silent",     # section 1, Held (iv): every answer names the clone's standing
                        # holds, and a hold's `pending` names its withdrawal and the cure
    "lock",             # section 1, One call at a time in a clone: a command run while
                        # another holds the clone's lock answers `busy` having read, posted
                        # and written nothing, and only then
    "cannot-tell",      # section 1, Cannot tell is `pending`: a green head the call judges
                        # and cannot walk whole, with a mark or a hold standing, gets
                        # `pending` with the fetch, never `failure` or `success`
    "keeps-stop",       # section 1, An answer keeps its stop: every answer lists what the
                        # call could not answer, beside any stronger outcome
    "one-mark",         # stopped-withdrawal-decision.md section 5: after `withdraw X`,
                        # `covers(X)` with one review it took marked names only reviews it took
    "publish-named-taken",  # the same section: `withdraw X` right after `publish X` marks
                            # every review `publish` named
}


# Section 1, What is refused: the shapes in which complete evidence may be refused, a
# closed list. A refusal of complete evidence in no shape the world built is red.
KINDS = {
    "copy-review",     # made elsewhere: its receipt copied into this clone
    "copy-clone",      # made elsewhere: this clone is a copy of the clone it was made in
    "copy-machine",    # made elsewhere: the same path read on another machine
    "partial",         # a partial clone lacking an object the judgement needs
    "shallow",         # a shallow clone lacking an object the judgement needs
    "object-gone",     # a clone neither, lacking an object taken out of it
    "rebase",              # the head rebased after its review
    "soft-reset",          # the head squashed after its review: reset onto main, recommitted
    "squash-after-merge",  # the head squashed after its review: a clean merge made one commit
    "receipt-1.22.1",  # a receipt of 1.22.1, without a place
    "several-bases",   # several merge bases whose count the clone and the server disagree on
    "delta-across-merge",  # a delta continuing a review from before a merge of main into the work
    "held",            # a cover that needs a review a standing hold lists (section 1, Held)
    "open-finding",    # a NEEDS_FIX of this place on the change, which no READY re-read settled
}


def hold_cure(commit):
    """Section 4: a hold's `cure`, exactly, with the hold's full commit id."""
    return (f"fetch the history (`origin-commit.py --commit {commit}`, which moves no ref, or "
            f"git fetch --unshallow origin in a shallow clone), "
            f"then run withdraw {commit} again and publish again each head it lists")


def hold_place(hold_id, machine, git_dir):
    """Section 4 (INTERFACE e83): a hold's place, the first 16 hex digits of the SHA-256 of
    the hold's `id`, its origin's machine label and its origin's `git_dir`, one per line, as
    bytes: the id and the label in UTF-8, the path as the file system's bytes."""
    data = b"\n".join((hold_id.encode("utf-8"), machine.encode("utf-8"), os.fsencode(git_dir)))
    return hashlib.sha256(data).hexdigest()[:16]


def hold_url(full_name, commit, place):
    """Section 4 (INTERFACE e81): the `target_url` of the `pending` a hold posts, which names
    the hold's commit and its place (`hold_place`): the one thing that says which clone's
    hold put it, since a copy of a clone carries its hold file with the same `id`."""
    return f"https://github.com/{full_name}/commit/{commit}#verify-hold-{place}"


def hold_pending(commit):
    """Section 4: the description of the `pending` a hold posts, exactly (103 characters)."""
    short = commit[:12]
    return (f"withdrawal of {short} incomplete: fetch the history, run withdraw {short} again, "
            "then publish")


def released_pending(commit, head):
    """Section 1, Held (iii): the description of the `pending` a whole `withdraw` of `commit`
    puts over its own hold's `pending` on `head`, which is not the clone's to judge,
    exactly."""
    return (f"withdrawal of {commit[:12]} complete: publish {head[:12]} again where it was "
            "published")


def evidence(reviews, withdrawn):
    """For each endpoint keep the starting blobs it accounts for, path by path: per path,
    {(start, end): the reviews that evidence rests on}, the union over every way it is
    shown."""
    reviews = list(reviews)
    known = {r.id: r for r in reviews}
    pending = {}
    ready = defaultdict(dict)
    for r in reviews:
        if r.id in withdrawn:
            continue
        earlier = known.get(r.continued)
        if (earlier and earlier.verdict == "NEEDS_FIX" and r.rereads(earlier)
                and r.continued not in pending):
            # Section 1, Ended: a re-read has no place without the review it settled, when
            # that review is withdrawn or itself has none.
            continue
        starts = defaultdict(dict)

        def start(path, old, ids):
            starts[path].setdefault(old, set()).update(ids)

        for path in r.before.keys() | r.after.keys():
            old, new = r.before.get(path), r.after.get(path)
            if old != new:
                sources = r.markers.get(path, (old,))
                for source in sources:
                    start(path, source, {r.id})

        if r.continued in pending:
            earlier, origins = pending[r.continued]
            # A delta from where it ended, or a re-read by its trees; any other diff joins
            # nothing, whatever the request claims.
            if earlier.tree == r.base or r.rereads(earlier):
                for path, values in origins.items():
                    previous = earlier.after.get(path)
                    if previous == r.after.get(path) or previous in starts[path]:
                        for old, ids in values.items():
                            start(path, old, ids | {r.id})
        if r.verdict == "READY":
            for path, values in starts.items():
                for old, ids in values.items():
                    ready[path].setdefault((old, r.after.get(path)), set()).update(ids)
        else:
            pending[r.id] = r, starts
    # Only READY transitions (including explicitly completed NEEDS_FIX courses)
    # participate. Replacements can arrive after the delta they now support.
    for edges in ready.values():
        changed = True
        while changed:
            changed = False
            for (a, b), left in list(edges.items()):
                for (start, end), right in list(edges.items()):
                    if b == start:
                        ids = edges.setdefault((a, end), set())
                        size = len(ids)
                        ids.update(left | right)
                        changed |= len(ids) != size
    return ready


@dataclass
class Landing:
    conflict: bool
    changes: dict

    def missing(self, reviews, withdrawn):
        seen = evidence(reviews, withdrawn)
        return {p: pair for p, pair in self.changes.items() if pair not in seen[p]}

    def used(self, reviews, withdrawn):
        """Every review some evidence for these changes rests on (none when one lacks it)."""
        seen = evidence(reviews, withdrawn)
        if any(pair not in seen[p] for p, pair in self.changes.items()):
            return set()
        return set().union(*(seen[p][pair] for p, pair in self.changes.items()))


def shown(repo, base, head):
    """What a head shows over a base: every path whose blob differs, as (start, end)."""
    before, after = blobs(repo, tree(repo, base)), blobs(repo, tree(repo, head))
    return Landing(False, {p: (before.get(p), after.get(p))
                           for p in sorted(before.keys() | after.keys())
                           if before.get(p) != after.get(p)})


def landing(repo, tip, head):
    result, conflicts = merge(repo, tip, head)
    if conflicts:
        return Landing(True, {})
    before = blobs(repo, tree(repo, tip))
    after = blobs(repo, result)
    return Landing(False, {
        p: (before.get(p), after.get(p)) for p in sorted(before.keys() | after.keys())
        if before.get(p) != after.get(p)
    })


# §4 allows 128 two-parent commits in the difference, including the merge itself.
MERGE_DEPTH = 128


class Facts:
    """What git says of the remote's commits, each asked once: a commit's tree, parents and
    ancestry, the commits between a base and a commit, a unique merge base, and git's own
    merge of two parents (conflict markers included). Commits never change, so neither do
    the answers."""

    def __init__(self, repo):
        self.repo = repo
        self.cache = {}

    def ask(self, key, compute):
        if key not in self.cache:
            self.cache[key] = compute()
        return self.cache[key]

    def tree(self, commit):
        return self.ask(("tree", commit), lambda: tree(self.repo, commit))

    def blobs(self, commit):
        return self.ask(("blobs", commit), lambda: blobs(self.repo, commit))

    def parents(self, commit):
        return self.ask(("parents", commit), lambda: git(
            self.repo, "rev-list", "--parents", "-1", commit).split()[1:])

    def is_ancestor(self, older, commit):
        return self.ask(("ancestor", older, commit), lambda: invoke(
            self.repo, "merge-base", "--is-ancestor", older, commit,
            codes=(0, 1)).returncode == 0)

    def between(self, base, commit):
        return self.ask(("between", base, commit), lambda: between(self.repo, base, commit))

    def merge_base(self, a, b):
        """Their merge base when there is exactly one, else None."""
        def compute():
            bases = git(self.repo, "merge-base", "--all", a, b).split()
            return bases[0] if len(bases) == 1 else None
        return self.ask(("merge-base", a, b), compute)

    def left(self, trail, base):
        """The one newest commit of `trail` in the history of `base`, else None."""
        under = self.ask(("under", base), lambda: set(git(self.repo, "rev-list", base).split()))
        shared = [c for c in trail if c in under]
        whole = shared and set(git(self.repo, "rev-list", shared[0]).split()) >= set(shared)
        return shared[0] if whole else None

    def merged(self, left, right):
        """The tree of git's own merge of two parents, and whether it was clean."""
        def compute():
            oid, conflicts = merge(self.repo, left, right)
            return oid, not conflicts
        return self.ask(("merged", left, right), compute)


class Ways:
    """Section 1, Withdrawn (b), and the design's section 4, written from the page: every
    way a commit is covered at a base by one place's reviews, for any set of marks.

    A read chain from tree a to tree b is a sequence of full or delta reviews, each starting
    from the tree the one before it ended on, the first from a, the last ending READY on b;
    after a link that ended NEEDS_FIX only a review that continued it follows (the pointer
    selects, the trees decide), and a re-read (the same diff again, continuing a NEEDS_FIX)
    stands in that link's own place, with it as its lineage: a lineage that holds a marked
    review joins no chain. A chain may pass a tree more than once; between two equal trees
    it is the empty one, with no review. A way at a base: by rule 1, one chain to the
    commit's tree from the base's tree, or from the tree of a commit between the base and
    the commit whose merge base with the base has the base's tree, with one way that commit
    is covered there; by rule 2, a merge of two parents, the second under the base, whose
    tree is git's own clean merge of them, with one way its first parent is covered at its
    merge base with the base; by rule 3, as 2 where the tree is not that merge, with one
    READY integration review from that merge's tree to the commit's; by rule 4, one chain
    between two other trees that differ exactly as the base's tree and the commit's do: the
    same files, each with the same contents before and after. The reviews of a way
    are the lineages of its chains' links and its integration reviews.

    Built once for a pool of reviews (in the order made) and asked with a set of marks as
    a bit mask of the pool (`live`, the reviews not marked)."""

    def __init__(self, reviews, kinds, facts):
        self.reviews = list(reviews)
        self.facts = facts
        self.bit = {r.id: 1 << i for i, r in enumerate(self.reviews)}
        known = {r.id: r for r in self.reviews}
        count = len(self.reviews)
        self.all = (1 << count) - 1
        # Each review's lineage (itself and, re-read by re-read, the link it stands in for,
        # over every review of the place, marked or not), and that link.
        self.lineage, self.root = [], []
        for r in self.reviews:
            mask, link = self.bit[r.id], r
            while True:
                earlier = known.get(link.continued)
                if not (earlier and earlier.verdict == "NEEDS_FIX" and link.rereads(earlier)
                        and not mask & self.bit[earlier.id]):
                    break
                mask |= self.bit[earlier.id]
                link = earlier
            self.lineage.append(mask)
            self.root.append(link)
        chainable = [kinds.get(r.id) in ("full", "delta") for r in self.reviews]
        self.starting, self.ending = {}, {}
        self.chainable = 0
        for i, r in enumerate(self.reviews):
            if not chainable[i]:
                continue
            self.chainable |= 1 << i
            self.starting[r.base] = self.starting.get(r.base, 0) | 1 << i
            if r.verdict == "READY":
                self.ending[r.tree] = self.ending.get(r.tree, 0) | 1 << i
        self.next, self.prev = [0] * count, [0] * count
        for i, p in enumerate(self.reviews):
            for j, q in enumerate(self.reviews):
                if not (chainable[i] and chainable[j]) or q.base != p.tree:
                    continue
                if self.lineage[j] & 1 << i:
                    continue  # a re-read of p stands in p's place, it does not follow it
                if p.verdict == "NEEDS_FIX" and self.root[j].continued != p.id:
                    continue  # after a NEEDS_FIX only a review that continued it
                self.next[i] |= 1 << j
                self.prev[j] |= 1 << i
        self.integrations = [(1 << i, r.base, r.tree) for i, r in enumerate(self.reviews)
                             if kinds.get(r.id) == "integration" and r.verdict == "READY"]

    def mask(self, marks):
        """The reviews not marked, as a bit mask."""
        return self.all & ~sum(self.bit.get(rid, 0) for rid in set(marks))

    def ids(self, mask):
        return {r.id for i, r in enumerate(self.reviews) if mask & 1 << i}

    @staticmethod
    def closure(mask, edges, within):
        reached, frontier = mask & within, mask & within
        while frontier:
            low = frontier & -frontier
            frontier ^= low
            new = edges[low.bit_length() - 1] & within & ~reached
            reached |= new
            frontier |= new
        return reached

    def open_findings(self, live):
        """Section 1, Ended: the unmarked full and delta reviews that ended NEEDS_FIX and that no
        READY re-read, itself with an unmarked lineage, settled."""
        settled, usable = 0, self.usable(live)
        for i, r in enumerate(self.reviews):
            if r.verdict == "READY" and usable & 1 << i:
                settled |= self.lineage[i]
        return [r for i, r in enumerate(self.reviews)
                if r.verdict == "NEEDS_FIX" and self.chainable & live & ~settled & 1 << i]

    def finding_on(self, base, commit, live):
        """The newest open finding on what `commit` changes over `base`, or None: one shown exactly
        the contents of `commit`, else one shown exactly that change, or whose reviewed commit
        makes it over where that commit left the history of `base`."""
        facts = self.facts
        before, after = facts.blobs(base), facts.blobs(commit)
        open_ = self.open_findings(live) if before != after else []
        exact = [r for r in open_ if r.after == after]
        if exact:
            return exact[-1]
        change = self.differences(before, after)
        for r in reversed(open_):
            left = facts.left(r.trail, base)
            if change in [self.differences(r.before, r.after)] + (
                    [self.differences(facts.blobs(left), r.after)] if left else []):
                return r
        return None

    def chains(self, start, target, usable):
        """Every review of every read chain from tree `start` to tree `target` (0 for the
        empty chain between equal trees), or None when there is none."""
        if start == target:
            return 0
        forward = self.closure(self.starting.get(start, 0), self.next, usable)
        ends = forward & self.ending.get(target, 0)
        if not ends:
            return None
        both = self.closure(ends, self.prev, forward)
        mask = 0
        while both:
            low = both & -both
            both ^= low
            mask |= self.lineage[low.bit_length() - 1]
        return mask

    def usable(self, live):
        """The reviews that can be links with the reviews of `live` unmarked: full and delta
        reviews whose lineage holds no marked review."""
        return sum(1 << i for i in range(len(self.reviews))
                   if self.chainable & 1 << i and not self.lineage[i] & ~live)

    def links(self, start, target, marks=()):
        """The reviews of every read chain from tree `start` to tree `target` with `marks`
        marked, or None when there is none."""
        mask = self.chains(start, target, self.usable(self.mask(marks)))
        return None if mask is None else self.ids(mask)

    def at(self, commit, base, live, *, can_merge=None, can_visit=None, findings=True):
        """(covered, the reviews of every way) of `commit` at `base` with the reviews of
        `live` unmarked. An open finding on the change of a commit closes it; with `findings`
        off, only the evidence is asked for."""
        usable = self.usable(live)
        memo, links = {}, {}
        open_ = self.open_findings(live) if findings else []
        closed = {r.tree for r in open_}

        def chains(start, target):
            if (start, target) not in links:
                # No READY review that ends on the tree of an open finding.
                passes = usable & ~sum(
                    1 << i for i, r in enumerate(self.reviews) if r.verdict == "READY"
                    and r.tree in closed)
                links[start, target] = self.chains(start, target, passes)
            return links[start, target]

        facts = self.facts

        def ways(commit, base):
            key = (commit, base)
            if key in memo:
                return memo[key]
            memo[key] = (False, 0)
            if can_visit and not can_visit(commit, base):
                return memo[key]
            if not facts.is_ancestor(base, commit):
                return memo[key]
            mine, origin = facts.tree(commit), facts.tree(base)
            change = self.differences(facts.blobs(base), facts.blobs(commit))
            if open_ and self.finding_on(base, commit, live):
                return memo[key]
            covered, mask = False, 0
            # Rule 1, from the base's tree.
            direct = chains(origin, mine)
            if direct is not None:
                covered, mask = True, mask | direct
            # Rule 1, from a commit between the base and the commit that is covered at its
            # merge base with the base, where that has the base's tree.
            for under in facts.between(base, commit):
                if under == commit:
                    continue
                chain = chains(facts.tree(under), mine)
                if chain is None:
                    continue
                forked = facts.merge_base(under, base)
                if forked is None or facts.tree(forked) != origin:
                    continue
                held, below = ways(under, forked)
                if held:
                    covered, mask = True, mask | below | chain
            # Rules 2 and 3: a merge of the default branch.
            parents = facts.parents(commit)
            if (len(parents) == 2 and facts.is_ancestor(parents[1], base)
                    and sum(len(facts.parents(c)) == 2 for c in facts.between(base, commit)) <= MERGE_DEPTH):
                forked = facts.merge_base(parents[0], base)
                held, below = ways(parents[0], forked) if forked else (False, 0)
                if held and (can_merge is None or can_merge(*parents)):
                    merged, clean = facts.merged(*parents)
                    if clean and merged == mine:
                        covered, mask = True, mask | below
                    else:
                        read = sum(bit for bit, start, end in self.integrations
                                   if bit & live and start == merged and end == mine)
                        if read:
                            covered, mask = True, mask | below | read
            # Rule 4: the same change, blob for blob, read on another base.
            for start, end in self.pairs(change):
                read = chains(start, end)
                if read:
                    covered, mask = True, mask | read
            memo[key] = (covered, mask)
            return memo[key]

        return ways(commit, base)

    @staticmethod
    def differences(before, after):
        return {p: (before.get(p), after.get(p)) for p in before.keys() | after.keys()
                if before.get(p) != after.get(p)}

    def pairs(self, change):
        """Every tree a review starts from with every tree one ends READY on, whose files differ
        as `change` says and nowhere else."""
        if not change:
            return []
        starts = {r.base: r.before for i, r in enumerate(self.reviews) if self.chainable & 1 << i}
        ends = {r.tree: r.after for i, r in enumerate(self.reviews)
                if self.chainable & 1 << i and r.verdict == "READY"}
        return [(start, end) for start, before in starts.items() for end, after in ends.items()
                if self.differences(before, after) == change]


def explain(missing):
    def value(blob):
        return blob[:10] if blob else "absent"

    return ", ".join(f"{p} ({value(a)} -> {value(b)})" for p, (a, b) in missing.items())


def rejected_left_out(reviews, named, *, within=None, place=None, made=None):
    """Section 1, Ended: where a re-read among `named` settled a NEEDS_FIX, that review is
    among `within` (default `named`) too. With `place`, only a NEEDS_FIX made there."""
    within = set(named if within is None else within)
    found = []
    for rid in named:
        r = reviews.get(rid)
        earlier = r and reviews.get(r.continued)
        if (earlier and earlier.verdict == "NEEDS_FIX" and r.rereads(earlier)
                and earlier.id not in within and (place is None or made[earlier.id] == place)):
            found.append(f"the re-read {rid} without the NEEDS_FIX review {earlier.id} it "
                         "settled")
    return found


def refused_report(command, head, events, actor, answer):
    """Section 4, Refused: the server answered the POST and recorded nothing. Not `posted`
    on its account; the success of `publish` or the first failure of `withdraw` refused is
    `unread`, never `unconfirmed`; a failure put back over a success refused leaves that
    success newest and is `unconfirmed`. A refused commit was not given failure."""
    mine = [e for e in events if e.actor == actor]
    refused = [e for e in mine if e.action == "refused"]
    if not refused:
        return []
    found = []
    first = refused[0]
    outcome = answer["outcome"]
    sent = any(e.action == "post" or (e.action == "unread" and e.state == "post_status")
               for e in mine)
    if answer.get("posted") and not sent:
        found.append(f"{command} {head[:10]} answered posted=True when its only POSTs were "
                     "refused")
    opening = (first.state == "success" if command == "publish"
               else posts_of(events, actor)[0] is first)
    expected = "unread" if opening else "unconfirmed"
    if outcome != expected:
        what = ("its success" if command == "publish" else "its first failure") if opening else (
            f"a failure put back over a success on {first.commit[:10]}")
        found.append(f"{command} {head[:10]} answered {outcome} when the server refused "
                     f"{what}: expected {expected}")
    listed = set(answer.get("failed") or ())
    for e in refused:
        if e.commit in listed and not any(p.action == "post" and p.commit == e.commit
                                          and p.state == "failure" for p in mine):
            found.append(f"{command} {head[:10]} listed {e.commit[:10]} in failed, but the "
                         "server refused that failure")
    return found


def posts_of(events, actor):
    """The POSTs the actor sent, in order: recorded (`post`), refused, or cut off before it
    was recorded (`unread` with nothing recorded). A lost answer is its own `post`."""
    mine = [e for e in events if e.actor == actor]
    return [e for before, e in zip([None, *mine], mine)
            if e.action in ("post", "refused") or (
                e.action == "unread" and e.state == "post_status" and not (
                    before and before.action == "post" and before.commit == e.commit))]


def refused_first(events, actor, head):
    """Section 1, Withdrawn (a): the server refused the call's first POST, on the named
    commit. Nothing was written and nothing is marked; the answer is `unread`."""
    sent = posts_of(events, actor)
    return bool(sent) and sent[0].action == "refused" and sent[0].commit == head


def put_back_refused(events, actor):
    """Section 1, Withdrawn (a), the second exception: the commits on which the server
    refused a `failure` the call posted after its first POST (over a `success` on an open
    head, or posting again at its readback), or a `pending` a hold posts (Held: a
    refusal ends nothing else, and the head is the next call's). That `success` is still
    the newest, and the answer is `unconfirmed`."""
    return {e.commit for e in posts_of(events, actor)[1:]
            if e.action == "refused" and e.state in ("failure", "pending")}


def answered_posts(events, actor):
    """The statuses the actor posted and was told were recorded. A POST whose answer was
    lost (cut off after it was recorded) is not among them: its poster cannot know. The
    lost answer is the actor's own next event; another caller's post may land between."""
    mine = [event for event in events if event.actor == actor]
    return [event for event, following in zip(mine, [*mine[1:], None])
            if event.action == "post" and not (
                following and following.action == "unread"
                and following.state == "post_status" and following.commit == event.commit)]


def reader_of(name):
    """Section 4: a reader's name in a description, without its last part."""
    return name if name == "native" else name.rsplit(":", 1)[0]


def described(description, how, receipts, readers, machine, git_dir):
    """Section 4: `<how>; review <root id>; <reader> @ <machine>:<git_dir>`, at most 140
    characters. When the whole is longer the place gives way first (`...<tail>`, the tail
    no shorter than 24 characters or the whole path), the reader's name second
    (`<start>...`), and the place is never lost. None when it is so, else why not.
    `readers` names the reader of each review; the reader named is one of the receipts'
    (the page does not say which), and whether it had to give way is judged with that one."""
    marker = f" @ {machine}:"
    at = description.rfind(marker)
    if len(description) > 140:
        return "longer than 140 characters"
    if at < 0:
        return f"lacks {marker!r}"
    place = description[at + len(marker):]
    if not (place == git_dir or (place.startswith("...") and git_dir.endswith(place[3:])
                                 and len(place) > 3
                                 and len(place[3:]) >= min(24, len(git_dir)))):
        return "lost the place: the git directory is neither whole nor a tail of 24"
    if not receipts:
        # The page gives no form for a judgement that names no review: the place alone.
        return None
    lead = f"{how}; review {receipts[0]}; "
    if not description.startswith(lead):
        return f"does not begin with {lead!r}"
    reader = description[len(lead):at]
    names = {reader_of(readers[rid]) for rid in receipts if rid in readers}
    if reader in names:
        whole = lead + reader + marker + git_dir
        if len(whole) <= 140 and description != whole:
            return "gave way though the whole fits"
        return None
    cut = [n for n in names if reader.endswith("...") and n.startswith(reader[:-3])]
    if not cut:
        return f"names {reader!r}, no reader of its receipts"
    if all(len(lead + n + marker + git_dir) <= 140 for n in cut):
        return "cut the reader's name though the whole fits"
    if len(place) > 27:
        return "cut the reader's name while the place could still give way"
    return None


def published_where(events, actor):
    """Section 1, Published where, as section 5 judges it while branches move: every
    success the call posted was on a commit that its last `branch_heads` before that POST
    named the head of a branch of R, and that read came after the call's `compare`."""
    found = []
    mine = [e for e in events if e.actor == actor]
    for i, e in enumerate(mine):
        if e.action != "post" or e.state != "success":
            continue
        asked = [j for j in range(i) if mine[j].action == "heads" and mine[j].commit == e.commit]
        if not asked or not mine[asked[-1]].heads:
            found.append(f"publish posted success on {e.commit[:10]}, which its last "
                         "branch_heads before the POST did not name the head of a branch of R"
                         + ("" if asked else " (it asked none)"))
        elif not any(x.action == "compare" and x.commit == e.commit for x in mine[:asked[-1]]):
            found.append(f"publish asked branch_heads of {e.commit[:10]} before its compare")
    return found


def status_key(status):
    """A status as another world's copy of it is known: who posted it, what it says and
    the URL it names."""
    return status.get("creator"), status.get("description"), status.get("target_url")


def given_failure(events, actor):
    """The commits the call gave a `failure` that the server recorded."""
    return {e.commit for e in answered_posts(events, actor) if e.state == "failure"}


def contested(events, actor, head):
    """Section 1(a). Each failure must have its own reply on the same commit; a `pending`
    a hold posts is read back as a failure is (section 4)."""
    failures = 0
    unanswered = False
    read_back = False
    for event in events:
        if event.commit != head or event.action not in ("read", "post"):
            continue
        if event.action == "read":
            if event.actor == actor:
                read_back = event.state == "success"
            continue
        read_back = False
        if event.actor == actor and event.state in ("failure", "pending"):
            if unanswered:
                return False
            failures += 1
            unanswered = True
        elif event.actor != actor and event.state == "success":
            unanswered = False
    # Section 4 permits unconfirmed only after three interrupted attempts.
    return failures == 3 and not unanswered and read_back


def excused(mine):
    """Section 1, Final: `unconfirmed` is allowed when the one post of failure or the read
    after it failed, or that read still showed a success."""
    posted = False
    for e in mine:
        if e.action == "refused" or (e.action == "unread" and (e.state == "post_status"
                                                                 or posted)):
            return True
        if e.action == "post" and e.state == "failure":
            posted = True
        elif e.action == "read" and posted:
            return e.state == "success"
    return False


def unconfirmed_holds(events, actor):
    """Section 4, `unconfirmed`: a POST of the call was sent and not confirmed. Not
    confirmed: a POST was refused or its answer lost, a request after the first POST
    failed, or no read of the call after its last recorded POST showed that status as the
    newest."""
    mine = [e for e in events if e.actor == actor]
    sent = posts_of(events, actor)
    if not sent:
        return False
    first = next(i for i, e in enumerate(mine) if e is sent[0])
    if any(e.action in ("refused", "unread") for e in mine[first:]):
        return True
    last = max(i for i, e in enumerate(mine) if e.action == "post")
    reads = [e for e in mine[last:] if e.action == "read" and e.commit == mine[last].commit]
    return not reads or reads[-1].status is not mine[last].status


def final(before, events, actor, head, newest, answer):
    """Check publish against the history on entry and the actual writes during it."""
    outcome = answer["outcome"]
    mine = [e for e in events if e.actor == actor and e.commit == head]
    cut = any(e.action == "unread" and e.actor == actor for e in events)
    first = next((e for e in mine if e.action == "read"), None)
    if first and first.state == "failure" and posts_of(mine, actor):
        # Final: a first read that shows the failure newest posts nothing at all.
        return ("publish posted on a commit whose first read showed a failure as the "
                "newest verify/verdict")
    if "failure" in before:
        if outcome in ("published", "ungoverned"):
            return "merge authorized despite prior final failure"
        if before[0] in ("success", "pending"):
            # A success hides a failure: post no success, put the failure back.
            if any(e.action == "post" and e.state == "success" for e in mine):
                return "publish over a failure hidden under a success posted success"
            if outcome == "withdrawn":
                if newest != "failure":
                    return ("publish over a failure hidden under a success answered "
                            f"withdrawn and left {newest!r} the newest")
            elif outcome == "unconfirmed":
                if not excused(mine):
                    return ("publish over a failure hidden under a success answered "
                            "unconfirmed, but its failure was posted and read back")
            elif not (outcome == "unread" and cut
                      and not any(e.action == "post" for e in mine)):
                return ("publish over a failure hidden under a success must put the failure "
                        f"back and answer withdrawn (got {outcome}, newest {newest!r})")
        elif newest == "success":
            return "publish left success over a previous failure"
    elif not cut and any(e.action == "post" and e.commit == head and e.state == "failure"
                         and e.actor != actor for e in events):
        # A call that was cut off is judged by its rerun (section 1, Cut off). Final's one
        # exception holds here too: the failure it put back, or the read after it, failed
        # or was refused (section 4, Refused), or that read still showed a success.
        # Section 4, Refused: the success refused, the answer is `unread`, the failure stands.
        refused = outcome == "unread" and any(e.action == "refused" and e.state == "success"
                                              for e in mine)
        if (newest != "failure" or outcome != "withdrawn") and not (
                outcome == "unconfirmed" and excused(mine)) and not (
                refused and newest == "failure"):
            return (f"publish raced a withdrawal and left {newest!r} "
                    f"({outcome}), expected failure and withdrawn")
