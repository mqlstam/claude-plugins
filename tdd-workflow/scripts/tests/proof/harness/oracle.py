"""Evidence from the diffs shown, independent of how a status was obtained."""

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional

from server import blobs, merge, tree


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
    "writes",           # section 4: nothing is written into the clone but withdraw's marks
    "escaped",          # section 4: a server exception is answered, never let through
}


# Section 1, What is refused: the shapes in which complete evidence may be refused, a
# closed list. A refusal of complete evidence in no shape the world built is red.
KINDS = {
    "copy-review",     # made elsewhere: its receipt copied into this clone
    "copy-clone",      # made elsewhere: this clone is a copy of the clone it was made in
    "copy-machine",    # made elsewhere: the same path read on another machine
    "partial",         # a partial clone lacking an object the judgement needs
    "shallow",         # a shallow clone lacking an object the judgement needs
    "rebase",              # the head rebased after its review
    "soft-reset",          # the head squashed after its review: reset onto main, recommitted
    "squash-after-merge",  # the head squashed after its review: a clean merge made one commit
    "receipt-1.22.1",  # a receipt of 1.22.1, without a place
    "several-bases",   # several merge bases whose count the clone and the server disagree on
    "delta-across-merge",  # a delta continuing a review from before a merge of main into the work
}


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
                # A clean import of another file does not erase this path's history.
                for (a, b), ids in list(ready[path].items()):
                    if b in sources:
                        start(path, a, ids | {r.id})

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
    head, or posting again at its readback). That `success` is still the newest, and the
    answer is `unconfirmed`."""
    return {e.commit for e in posts_of(events, actor)[1:]
            if e.action == "refused" and e.state == "failure"}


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


def landed_after_failure(events, actor, head):
    """Section 1, Withdrawn (a): on each open head other than the named commit, the
    `success`es another poster put there after a `failure` the call posted on it, oldest
    first. The readback judges such a `success` as one that landed just before the call."""
    failed, landed = set(), {}
    for event in events:
        if event.action != "post" or event.commit == head:
            continue
        if event.actor == actor and event.state == "failure":
            failed.add(event.commit)
        elif event.actor != actor and event.state == "success" and event.commit in failed:
            landed.setdefault(event.commit, []).append(event)
    return landed


def contested(events, actor, head):
    """Section 1(a). Each failure must have its own reply on the same commit."""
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
        if event.actor == actor and event.state == "failure":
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
        if before[0] == "success":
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
    elif (outcome == "ungoverned" and newest == "failure"
          and not any(e.action == "post" for e in mine)):
        # Section 1, Governed: where R is not governed `publish` posts nothing, so a
        # withdrawal landing during the call leaves its failure standing, and the answer
        # says why nothing was posted.
        return None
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
