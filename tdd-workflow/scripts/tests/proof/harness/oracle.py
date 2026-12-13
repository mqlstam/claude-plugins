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
            if earlier.tree == r.base or r.reread:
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


def answered_posts(events, actor):
    """The statuses the actor posted and was told were recorded. A POST whose answer was
    lost (cut off after it was recorded) is not among them: its poster cannot know."""
    result = []
    for event, following in zip(events, [*events[1:], None]):
        if event.action == "post" and event.actor == actor and not (
                following and following.action == "unread" and following.actor == actor
                and following.state == "post_status"):
            result.append(event)
    return result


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
        if event.commit != head or event.action == "unread":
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
        if e.action == "unread" and (e.state == "post_status" or posted):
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
        # A call that was cut off is judged by its rerun (section 1, Cut off).
        if newest != "failure" or outcome != "withdrawn":
            return (f"publish raced a withdrawal and left {newest!r} "
                    f"({outcome}), expected failure and withdrawn")
