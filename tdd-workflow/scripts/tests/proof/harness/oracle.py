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
}


def evidence(reviews, withdrawn):
    """For each endpoint keep the starting blobs it accounts for, path by path."""
    pending = {}
    ready = defaultdict(set)
    for r in reviews:
        if r.id in withdrawn:
            continue
        starts = defaultdict(set)
        for path in r.before.keys() | r.after.keys():
            old, new = r.before.get(path), r.after.get(path)
            if old != new:
                sources = r.markers.get(path, (old,))
                starts[path].update(sources)
                # A clean import of another file does not erase this path's history.
                starts[path].update(a for a, b in ready[path] if b in sources)

        if r.continued in pending:
            earlier, origins = pending[r.continued]
            # A delta from where it ended, or a re-read by its trees; any other diff joins
            # nothing, whatever the request claims.
            if earlier.tree == r.base or r.rereads(earlier):
                for path, values in origins.items():
                    previous = earlier.after.get(path)
                    if previous == r.after.get(path) or previous in starts[path]:
                        starts[path].update(values)
        if r.verdict == "READY":
            for path, values in starts.items():
                ready[path].update((old, r.after.get(path)) for old in values)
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


def pointed(description, machine, git_dir):
    """Section 4: at most 140 characters, holding ` @ <machine>:` and after it the git
    directory whole, or `...` and a tail of it of at least 24 characters."""
    marker = f" @ {machine}:"
    at = description.rfind(marker)
    if len(description) > 140 or at < 0:
        return False
    place = description[at + len(marker):]
    tail = place[3:]
    return place == git_dir or (place.startswith("...") and git_dir.endswith(tail)
                                and len(tail) >= min(24, len(git_dir)))


def published_where(events, actor):
    """Section 1, Published where: every success the call posted landed on a commit that
    was then the head of a branch of R."""
    return [f"publish posted success on {e.commit[:10]}, which was not the head of a "
            "branch of R" for e in events
            if e.action == "post" and e.actor == actor and e.state == "success" and not e.heads]


def contested(events, actor, head):
    """Section 1(a). Each failure must have its own reply on the same commit."""
    failures = 0
    unanswered = False
    read_back = False
    for event in events:
        if event.commit != head or event.action in ("unread", "refused"):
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


def final(before, events, actor, head, newest, answer):
    """Check publish against the history on entry and the actual writes during it."""
    outcome = answer["outcome"]
    mine = [e for e in events if e.actor == actor and e.commit == head]
    cut = any(e.action == "unread" and e.actor == actor for e in events)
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
    elif not cut and any(e.action == "post" and e.commit == head and e.state == "failure"
                         and e.actor != actor for e in events):
        # A call that was cut off is judged by its rerun (section 1, Cut off). Final's one
        # exception holds here too: the failure it put back, or the read after it, failed
        # or was refused (section 4, Refused), or that read still showed a success.
        if (newest != "failure" or outcome != "withdrawn") and not (
                outcome == "unconfirmed" and excused(mine)):
            return (f"publish raced a withdrawal and left {newest!r} "
                    f"({outcome}), expected failure and withdrawn")
