"""Stratify by history shape, then vary edits, timing and review choices by seed."""

import random

from cases import (ADDITIONS, EIGHTH_PASS, FIFTH_PASS, FOURTH_PASS, NINTH_DRAWN, RULES_LOST,
                   SEVENTH_PASS, TENTH_DRAWN,
                   SIXTH_PASS,
                   THIRD_PASS, compact,
                   conflict, legacy, linear, movement, multi, ours, own_squash, partial,
                   retract, shallow, shallow_integration, withdraw)
from server import GOVERNANCE, blobs, git, merge, tree
from world import commit


def mismatched(w):
    a = w.change(w.base, "draft", {"draft": "draft"})
    first = w.review(a, w.rand.choice(["READY", "NEEDS_FIX"]))
    b = w.change(a, "unread", {"gap": "gap"})
    h = w.change(b, "finish", {"last": "last"})
    # The reviewer ran the delta from B but the request names A's review.
    w.review(h, after=first, start=b)
    w.publish(h, honest=False)


def adjacent(w):
    a = w.change(w.base, "draft", {"draft": "draft"})
    w.review(a, "NEEDS_FIX")
    h = w.change(a, "finish", {"last": "last"})
    w.review(h, start=a)
    w.mark("adjacent-independent")
    w.publish(h)


def train(w, *, reread=False, apart=False, squash=False):
    a = w.change(w.base, "work", {"work": "work"})
    rid = w.review(a, "NEEDS_FIX")
    if reread:
        rid = w.review(a, after=rid, reread=True)
        w.publish(a)
    h = a
    # A short chain can include two unsettled reviews and a later repair.
    length = w.rand.randint(1, 4)
    for i in range(length):
        path = w.rand.choice(["work", f"fix{i}"])
        h = w.change(h, f"revision-{i}", {path: f"revision-{i}"})
        verdict = "READY" if i == length - 1 else w.rand.choice(["READY", "NEEDS_FIX"])
        rid = w.review(h, verdict, after=rid)
        w.mark("fix")
        if w.rand.choice([False, True]):
            w.on_main({f"other{i}": f"other-{i}"}, f"parallel-{i}", track=False)
            w.mark("main-during-reviews")
    if apart or squash:
        h = commit(w.dev, "single", tree(w.dev, h), w.base)
        w.mark("delta-apart", "different-parent")
        if squash:
            w.mark("squash-before-merge")
            right = w.on_main({"main": "main"}, "update")
            w.publish(h)
            h = w.clean(h, right)
            w.mark("clean-merge")
    w.publish(h)


def rewrite(w, soft):
    a = w.change(w.base, "draft", {"work": "task"})
    w.review(a)
    new = w.on_main({"report": "main"}, "next")
    w.work_at(a)
    if soft:
        git(w.dev, "reset", "--soft", new)
        git(w.dev, "commit", "-qm", "recommit")
        w.mark("soft-reset", "different-parent")
    else:
        git(w.dev, "rebase", "-q", new)
        w.mark("rebase")
    h = git(w.dev, "rev-parse", "HEAD")
    # A soft reset and a new commit is the reviewed work squashed onto the new main.
    w.rewritten[h] = "soft-reset" if soft else "rebase"
    w.publish(h)


def adoption(w):
    a = w.change(w.base, "feature", {"retained": "kept", "report": "adopted"})
    review = w.review(a)
    s = w.advance(a)
    w.track()
    h = ours(w, a, s, "adopt")
    assert tree(w.dev, h) == tree(w.dev, a)
    later = w.change(h, "later", {"report": None, "new": "later"})
    w.mark("adoption")
    if w.rand.choice([True, False]):
        w.review(later, after=review)
    else:
        w.review(later)
    w.publish(later)


def whole_side(w):
    left = w.change(w.base, "task", {"task": "task"})
    first = w.review(left)
    main = w.on_main({"main": "main"})
    h = commit(w.dev, "take main", tree(w.dev, main), left, main)
    w.mark("take-main")
    if w.rand.choice([True, False]):
        w.review(h, integration=first)
    w.publish(h)


def non_main(w):
    left = w.change(w.base, "one", {"one": "one"})
    first = w.review(left)
    side = w.change(w.base, "other branch", {"other": "other"})
    h = w.clean(left, side)
    w.mark("merge-other-branch")
    if w.rand.choice([True, False]):
        w.review(h, after=first)
    w.publish(h)


def race(w):
    h = w.change(w.base, "feature", {"feature": "feature"})
    w.review(h)

    def advance():
        w.on_main({"other": "other"}, "concurrent", track=False)
        w.mark("main-after-compare")
        w.server.before_post = lambda: w.mark("main-between-compare-and-post")

    w.server.after_compare = advance
    w.publish(h)
    w.on_main({"more": "more"}, "future", track=False)


def location(w, kind):
    h = w.change(w.base, "local", {"item": "local"})
    w.review(h)
    w.mark(kind)
    w.publish(h, missing=kind == "absent", fork=kind == "fork")


def empty(w):
    h = w.change(w.base, "work", {"work": "work"})
    w.review(h)
    w.publish(h)
    w.mark("empty-commit")
    w.publish(commit(w.dev, "empty", tree(w.dev, h), h))


def conflict_later_clears(w):
    base = w.on_main({"article": "old"}, "initial text")
    head = w.change(base, "draft", {"article": "draft"})
    w.review(head)
    other = w.on_main({"article": "concurrent"}, "other draft", track=False)
    w.send(head)
    assert merge(w.remote, other, head)[1] == {"article"}
    w.mark("conflict-at-publication")
    w.publish(head)
    rollback = commit(w.remote, "restore old", tree(w.remote, base), other)
    w.advance(rollback, subject="revert", repo=w.remote)
    assert not merge(w.remote, w.server.tip, head)[1]
    w.mark("conflict-cleared")


def after_clean(w):
    a = w.change(w.base, "topic", {"topic": "topic"})
    w.review(a)
    main = w.on_main({"other": "main"})
    integrated = w.clean(a, main)
    w.mark("clean-merge")
    w.publish(integrated)
    next_head = w.change(integrated, "follow", {"topic": "fixed", "extra": "extra"})
    w.review(next_head, start=integrated)
    w.mark("delta-from-commit")
    w.publish(next_head)


def journal(w):
    """Interleave real edits, review endings, squashes and withdrawal."""
    head = w.base
    last = None
    reviewed = {}
    files = set()
    # Enough actions for several reviews with moves between them, on tiny repos.
    for i in range(w.rand.randint(5, 10)):
        action = w.rand.choice(["edit", "edit", "review", "publish", "move", "withdraw"])
        if head == w.base or action == "edit":
            path = w.rand.choice(["alpha", "beta", "gamma"])
            remove = path in files and w.rand.randrange(3) == 0
            token = None if remove else f"edit-{i}"
            head = w.change(head, f"tick-{i}", {path: token})
            files = set(blobs(w.dev, head))
        elif action == "move":
            w.on_main({f"parallel{i}": f"concurrent-{i}"}, f"main-{i}",
                      track=w.rand.choice([True, False]))
        elif action == "withdraw" and reviewed:
            target = w.rand.choice(list(reviewed))
            w.send(target)
            del reviewed[target]
            w.withdraw(target)
            last = None
        elif action == "publish":
            w.publish(head)
        else:
            if last and w.reviews[last].tree == tree(w.dev, head):
                last = None
            verdict = w.rand.choice(["NEEDS_FIX", "READY"])
            last = w.review(head, verdict, after=last)
            reviewed[head] = last
    w.publish(head)
    w.mark("interleaved")


# Every full cycle reaches each family. Seeds choose the details independently.
FAMILIES = [
    mismatched, adjacent, lambda w: conflict(w, driver=True),
    lambda w: conflict(w, driver=True, review=True, extra=True),
    lambda w: retract(w, "description"), linear, legacy, withdraw,
    lambda w: train(w, reread=True), lambda w: train(w, apart=True),
    lambda w: train(w, squash=True), lambda w: rewrite(w, True), lambda w: rewrite(w, False),
    compact, adoption, whole_side, non_main, race, empty,
    lambda w: location(w, "fork"), lambda w: location(w, "absent"),
    lambda w: retract(w, "clean"), lambda w: retract(w, "second"),
    lambda w: retract(w, "other-clone"), lambda w: retract(w, "before-delta"),
    conflict, lambda w: conflict(w, review=True), lambda w: conflict(w, review=True, extra=True),
    own_squash, shallow, multi, partial, shallow_integration,
    lambda w: shallow_integration(w, deepen=False, adjustment=False),
    movement, lambda w: movement(w, back=True), journal, conflict_later_clears, after_clean,
]


# The range the suite claims (section 7): `run.py` without --seeds runs it, and the proof
# workflow's shards are planned from it. 0-490 as the generator has always built them;
# 491-573 every clone in several shapes; 574-672 the re-read courses, a command between two
# requests and S10 broken, then every family once more; from 673 two worlds of each
# seventh-pass history (the suite read at 12926df: unreached branches, a branch that moves
# during a call, the request's label both ways); from 715 two worlds of each eighth-pass
# history (a base that moves under a head, the gate, the default branch's rules, the
# read of f98686f, dates out of order); from 741 two worlds of each ninth-pass variant
# (the read of 6292351: a withdrawal after a merge back moved the head's base, with and
# without a success before the move, a second head on its tree on the old base, and one
# on the commit the merge back brought; the rules changing under a success, to each
# ungoverned kind; another poster's success naming a base not under its open head, a
# commit off its history or an id no clone holds; the read of 2ad6d9e: a delta from the
# moved base, an older success under a newer one that names none, an open head whose
# newest success names none, cut off with that success landing over its failure; the
# read of bfca75d: a head on two successes naming two bases; the read of dd87f70: the
# race of a cut-off withdrawal with another caller's success naming the head's merge base
# now, after its failure and after its list read); from 781 eight worlds of each tenth-pass
# shape (withdraw-takes-decision.md: twin deltas on a commit a later delta continues, a
# delta from an unreviewed commit, a squash of a chain joined by trees, a reviewed exact
# revert, each drawing its choices), where a twinned delta's later delta also continues
# the second read half the time (`World.twin_pointer`). Every world from 0 also
# draws, apart from its history, its default branch's name, the repository's name, other
# contexts' statuses and wrong labels; from 491 also the default branch's rules (RULES),
# a skewed clock (SKEWED) and deltas and full reviews read twice (TWINS). From 741 the
# rules are governed or hidden, where `publish` posts what a success names, except in the
# histories where the rules change.
SEVENTH = 673
EIGHTH = SEVENTH + 2 * len(SEVENTH_PASS)
NINTH = EIGHTH + 2 * len(EIGHTH_PASS)
TENTH = NINTH + 2 * len(NINTH_DRAWN)
# Eight worlds of each tenth-pass shape: each draws two or three choices, and eight gave
# every choice of every shape at least one world (named in SUITE-NOTES).
TENTH_WORLDS = 8
ELEVENTH = TENTH + TENTH_WORLDS * len(TENTH_DRAWN)
# stopped-withdrawal-decision.md, section 5: the eleventh block cuts the clone before a
# `withdraw` (one object it holds taken out: the commit, a commit of its line, or a tree or
# blob of the line), publishes the open heads while it stands, restores it and runs the
# same call again (`World.object_cut`). Its families are the ninth's and the tenth's, each a
# history that withdraws, twice in turn.
ELEVENTH_DRAWN = (*NINTH_DRAWN, *TENTH_DRAWN)
RANGE = range(0, ELEVENTH + 2 * len(ELEVENTH_DRAWN))

# Section 2: how often a world draws each kind of rules. Most are governed. Seeds before
# 491 keep the governed repository the earlier runs built: the page and the mutations pin
# worlds among them by number.
RULES = 491
WEIGHTS = {"governed": 7, "hidden": 1, "no-queue": 1, "always": 1, "exempt": 1}

# Section 5, S2: the share of worlds from 491 whose clock is skewed. A quarter puts some in
# every shard while most worlds keep the plain history their families were written on.
SKEWED = 0.25

# Section 1, Withdrawn (b), the read of dd87f70 (F2): the share of READY deltas continuing a
# review that a world from 491 reads twice (`World.twins`), and, from its own stream, the
# share of READY full reviews it makes twice (`World.full_twins`: a commit under a withdrawn
# one covered two ways, the builder's probe at 8803365). A quarter, as SKEWED: some in
# every shard while most reviews keep the history their families were written on.
TWINS = 0.25


def generate(w):
    w.mark("work")
    # The first run pins the first 300 worlds, including all their random draws.
    if w.seed < 300:
        family = FAMILIES[w.seed % len(FAMILIES)]
    elif w.seed < 377:
        # The second run pins seven cycles of the original eleven additions.
        additions = list(ADDITIONS.values())
        family = additions[(w.seed - 300) % len(additions)]
    elif w.seed < 405:
        # The third run pins seven worlds of each of its four histories.
        latest = list(THIRD_PASS.values())
        family = latest[(w.seed - 377) % len(latest)]
    elif w.seed < 491:
        # Give each fourth-pass history seven worlds before mixing all families.
        fourth = list(FOURTH_PASS.values())
        offset = w.seed - 405
        if offset < 7 * len(fourth):
            family = fourth[offset % len(fourth)]
        else:
            cycle = FAMILIES + list(ADDITIONS.values()) + list(THIRD_PASS.values()) + fourth
            family = cycle[(offset - 7 * len(fourth)) % len(cycle)]
    elif w.seed < 574:
        # From 491 every clone also has a linked worktree, and maybe a symbolic link and its
        # git directory as a bare repository, and calls on a clone go through any of them:
        # one place in many shapes is the ordinary case. Four worlds of each fifth-pass
        # history first, then every family in turn.
        w.open_doors()
        fifth = list(FIFTH_PASS.values())
        offset = w.seed - 491
        if offset < 4 * len(fifth):
            family = fifth[offset % len(fifth)]
        else:
            cycle = (FAMILIES + list(ADDITIONS.values()) + list(THIRD_PASS.values())
                     + list(FOURTH_PASS.values()) + fifth)
            family = cycle[(offset - 4 * len(fifth)) % len(cycle)]
    elif w.seed < SEVENTH:
        # From 574 also: in half the worlds `open_heads` reads a pull request's verdict from
        # another of its commits (S10 broken), drawn apart from the world's own draws.
        # Three worlds of each sixth-pass history, then every family in turn.
        w.open_doors()
        w.server.short_lists = random.Random(f"lists/{w.seed}").random() < 0.5
        if w.server.short_lists:
            w.mark("short-lists")
        sixth = list(SIXTH_PASS.values())
        offset = w.seed - 574
        if offset < 3 * len(sixth):
            family = sixth[offset % len(sixth)]
        else:
            cycle = (FAMILIES + list(ADDITIONS.values()) + list(THIRD_PASS.values())
                     + list(FOURTH_PASS.values()) + list(FIFTH_PASS.values()) + sixth)
            family = cycle[(offset - 3 * len(sixth)) % len(cycle)]
    elif w.seed < EIGHTH:
        w.open_doors()
        seventh = list(SEVENTH_PASS.values())
        family = seventh[(w.seed - SEVENTH) % len(seventh)]
    elif w.seed < NINTH:
        w.open_doors()
        eighth = list(EIGHTH_PASS.values())
        family = eighth[(w.seed - EIGHTH) % len(eighth)]
    elif w.seed < TENTH:
        w.open_doors()
        family = NINTH_DRAWN[(w.seed - NINTH) % len(NINTH_DRAWN)]
    elif w.seed < ELEVENTH:
        w.open_doors()
        family = TENTH_DRAWN[(w.seed - TENTH) % len(TENTH_DRAWN)]
        w.twin_pointer = random.Random(f"twin-pointer/{w.seed}")
    else:
        w.open_doors()
        family = ELEVENTH_DRAWN[(w.seed - ELEVENTH) % len(ELEVENTH_DRAWN)]
        w.twin_pointer = random.Random(f"twin-pointer/{w.seed}")
        w.object_cut = random.Random(f"object-cut/{w.seed}")
    if w.seed >= RULES:
        kinds = GOVERNANCE
        if w.seed >= NINTH and family not in RULES_LOST:
            # What a success names is judged where `publish` posts one: a governed
            # repository (the read of bfca75d, S4); the rules changing draw their own.
            kinds = [k for k in GOVERNANCE if k in ("governed", "hidden")]
        kind = random.Random(f"rules/{w.seed}").choices(
            kinds, [WEIGHTS[k] for k in kinds])[0]
        w.server.governance = kind
        if kind != "governed":
            w.mark("rules-" + kind)
    # From 491 a world also reads some of its deltas and full reviews twice (TWINS).
    if w.seed >= RULES:
        w.twins = (random.Random(f"twins/{w.seed}"), TWINS)
        w.full_twins = (random.Random(f"full-twins/{w.seed}"), TWINS)
    # From 491 a world may also draw a skewed clock (SKEWED): main takes a commit dated after
    # its descendants before the work, and after it a head that reaches that commit apart
    # from its merge base is published.
    late = None
    if w.seed >= RULES and random.Random(f"skew/{w.seed}").random() < SKEWED:
        late = w.skew()
        w.base = w.track()
    if w.rand.choice([True, False]):
        w.base = w.on_main({"initial": f"initial-{w.seed}"}, "starting-point")
        w.mark("main-before-work")
    family(w)
    if late:
        skewed = w.skewed_head(late)
        w.review(skewed)
        w.publish(skewed)
    if w.rand.choice([True, False]):
        w.on_main({"future": f"future-{w.seed}"}, "future", track=False)
