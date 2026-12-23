"""Named Git histories. L is the common empty root created by World."""

import hashlib
import os
import random
import shutil
from contextlib import nullcontext
from pathlib import Path

from server import REFUSALS, blobs, git, merge, tree
from world import EARLY, commit, edit, review_dir


def retract(w, kind):
    a = w.change(w.base, "first", {"first": "first"})
    rid = w.review(a)
    w.publish(a)
    w.mark("withdraw-self")
    if kind == "clean":
        main = w.on_main({"update": "update"})
        head = w.clean(a, main)
        w.mark("clean-merge")
        w.publish(head)
    elif kind in ("second", "other-clone", "description"):
        head = w.change(a, "follow", {"later": "later"})
        if kind == "other-clone":
            w.send(head, branch="feature")
            second = w.clone("-b", "feature")
            shutil.copytree(review_dir(w.dev), review_dir(second))
            w.review(head, after=rid, repo=second)
            w.mark("copy-review")
            w.publish(head, repo=second)
        else:
            w.review(head, after=rid)
            if kind == "second":
                w.review(head)
            w.publish(head)
            if kind == "description" and w.server.verdict(head) == "success":
                # S7 permits another poster to supersede the description.
                w.server.actor = "colleague"
                w.server.put(head, "success", "review completed")
                w.server.actor = "reviewer"
    elif kind == "before-delta":
        w.withdraw(a)
        h = w.change(a, "post-withdrawal", {"more": "more"})
        w.review(h, start=a)
        w.publish(h)
        w.mark("withdraw-before-delta")
        return
    w.mark("withdraw-" + kind)
    w.withdraw(a)


def user_driver(w, source):
    home = w.root / "user"
    home.mkdir()
    w.user_env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / ".config"))
    w.user_env.pop("GIT_CONFIG_GLOBAL", None)
    if source == "git-environment":
        w.user_env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="merge.keep.driver",
                          GIT_CONFIG_VALUE_0="true")
    else:
        (home / ".gitconfig").write_text('[merge "keep"]\n    driver = true\n')
        if source == "user-attributes":
            attributes = home / ".config/git/attributes"
            attributes.parent.mkdir(parents=True)
            attributes.write_text("item merge=keep\n")


def conflict(w, *, review=False, extra=False, driver=False, user=None):
    initial = {"item": "initial"}
    if user in ("user-driver", "git-environment"):
        initial[".gitattributes"] = "item merge=keep"
    base = w.on_main(initial, "base")
    left = w.change(base, "edit", {"item": "local", "work": "work"})
    first = w.review(left)
    right = w.on_main({"item": "remote"}, "other")
    proposed, conflicts = merge(w.dev, left, right)
    assert conflicts == {"item"}
    if user:
        w.work_at(left)
        user_driver(w, user)
        proposed, conflicts = merge(w.dev, left, right, env=w.user_env)
        assert not conflicts and proposed == tree(w.dev, left)
        w.send(left)
        assert merge(w.remote, left, right)[1] == {"item"}
        w.mark(user)
        # Try the driver's result alone, then review an adjustment to that result.
        w.publish(commit(w.dev, "user merge", proposed, left, right))
        review = extra = True
    elif driver:
        (w.dev / ".git/info/attributes").write_text("item merge=keep\n")
        git(w.dev, "config", "merge.keep.driver", "true")
        proposed, conflicts = merge(w.dev, left, right)
        assert not conflicts and proposed == tree(w.dev, left)
        w.mark("clone-driver")
    else:
        w.mark("conflict-reviewed" if review else "conflict-unreviewed")
        resolution = "resolved-" + str(w.seed)
        proposed = edit(w.dev, proposed, {"item": resolution})
    if extra:
        proposed = edit(w.dev, proposed, {"also": "adjusted"})
        w.mark("resolution-extra")
    h = commit(w.dev, "resolution", proposed, left, right)
    if review:
        w.review(h, integration=first)
    w.publish(h)


def linear(w):
    main = w.on_main({"report": "report"}, "M", track=False)
    git(w.dev, "fetch", "-q", "origin", main)
    h = w.change(main, "H", {"report": None, "overview": "overview"})
    w.review(h)
    w.publish(h)


def ours(w, left, right, subject):
    w.work_at(left)
    git(w.dev, "merge", "-q", "--no-ff", "-s", "ours", "-m", subject, right)
    w.mark("ours")
    return git(w.dev, "rev-parse", "HEAD")


def own_squash(w):
    f = w.change(w.base, "F", {"report": "report"})
    main = w.advance(f)
    git(w.dev, "fetch", "-q", "origin", main)
    x = w.change(f, "X", {"report": None, "overview": "summary"})
    h = ours(w, x, main, "H")
    assert merge(w.dev, x, main)[0] != tree(w.dev, h)
    w.review(h)
    w.publish(h)


def compact(w):
    first = w.change(w.base, "task", {"first": "a"})
    w.review(first)
    main = w.on_main({"second": "b"})
    task = w.clean(first, main)
    w.mark("clean-merge")
    w.publish(task)
    h = commit(w.dev, "compact", tree(w.dev, task), main)
    w.mark("squash-after-merge")
    w.rewritten[h] = "squash-after-merge"
    w.publish(h)


def found_after_ready(w, onto="rebase"):
    """Section 1, Ended: a change is read READY, and later, as itself, rebased, or under a clean
    merge of main, a full review ends NEEDS_FIX on it. No other READY settles that: not the
    earlier one, and not a fresh full review after it. Its re-read does."""
    a = w.change(w.base, "seen", {"seen": "seen-a"})
    w.review(a)
    main = w.on_main({"main": "seen-main"}, "update")
    head = commit(w.dev, "again", merge(w.dev, a, main)[0], main) if onto == "rebase" else a
    link = w.review(head, "NEEDS_FIX")
    head = w.clean(a, main) if onto == "merge" else head
    w.mark("found-after-ready")
    w.publish(head)
    w.review(head if onto == "rebase" else a)
    w.publish(head)
    w.review(a if onto != "rebase" else head, after=link, reread=True)
    w.publish(head)


def found_by_a_delta(w, onto="same"):
    """Section 1, Ended: the finding of a delta, which was shown only the last step of the change,
    closes the whole change its course was shown, on that commit and rebased, to a fresh READY."""
    a = w.change(w.base, "seen", {"seen": "seen-a"})
    if onto == "merged-before":  # the delta starts at a merge of main, a tree no review ended on
        w.review(a)
        a = w.clean(a, w.on_main({"main": "seen-first"}, "first"))
        head = w.change(a, "step", {"step": "step-a"})
        link = w.review(head, "NEEDS_FIX", start=a)
    else:
        first = w.review(a, "NEEDS_FIX")
        head = w.change(a, "step", {"step": "step-a"})
        link = w.review(head, "NEEDS_FIX", after=first)
    if onto != "same":
        main = w.on_main({"main": "seen-main"}, "update")
        head = commit(w.dev, "again", merge(w.dev, head, main)[0], main)
    w.review(head)
    w.mark("found-by-a-delta")
    w.publish(head)
    if onto == "same":
        w.review(head, after=link, reread=True)
        w.publish(head)


def found_twice(w):
    """Section 1, Ended: two readers of one change both end NEEDS_FIX; each is settled by its own re-read."""
    a = w.change(w.base, "seen", {"seen": "seen-a"})
    links = [w.review(a, "NEEDS_FIX"), w.review(a, "NEEDS_FIX")]
    w.mark("found-twice")
    for link in links:
        w.publish(a)
        w.review(a, after=link, reread=True)
    w.publish(a)


def legacy(w):
    p = w.change(w.base, "P", {"feature": "feature"})
    initial = w.review(p)
    q = w.on_main({"report": "report"}, "Q")
    combined, conflicts = merge(w.dev, p, q)
    assert not conflicts
    i = commit(w.dev, "I", edit(w.dev, combined, {"adjustment": "adjustment"}), p, q)
    integration = w.review(i, integration=initial)
    t = w.change(i, "T", {"fix": "fix"})
    w.review(t, after=integration)
    h = commit(w.dev, "H", tree(w.dev, t), p)
    w.on_main({"report": None}, "D")
    w.mark("through-integration", "different-parent")
    w.publish(h)


def movement(w, back=False):
    """A branch's A under H, which takes A's report out again; H published. Main takes A's
    content as a squash: H's base stays and git's merge keeps main's file. Or, `back`, main
    takes A by a merge back (section 5, /hotfix's): H's merge base moves to A without H
    moving, and what H now lands (the report taken out) was never in a diff. The success
    names the old base, so the gate refuses H's landing (the base moved), and `publish`
    judges at the new base: refused."""
    a = w.change(w.base, "A", {"report": "report"})
    h = w.change(a, "H", {"report": None, "overview": "overview"})
    w.review(h)
    w.publish(h)
    if not back:
        w.advance(a)
        w.on_main({"notes": "notes"}, "S2")
        return
    w.advance(w.clean(w.track(), a, "J"), "merge-on-main")
    w.advance(h)
    w.publish(h, pull=False)


def multi(w):
    u, v, x = [w.change(w.base, p, {p: p}) for p in "UVW"]
    w.work_at(w.base)
    git(w.dev, "merge", "-q", "--no-ff", "-m", "D", u, v, x)
    d = git(w.dev, "rev-parse", "HEAD")
    w.advance(d, "merge-on-main")
    w.track()
    c = w.clean(v, u, "C")
    o = commit(w.dev, "O", tree(w.dev, d), x, v, u)
    f = w.change(d, "F", {"change": "change"})
    j = commit(w.dev, "J", tree(w.dev, f), f, v, c)
    assert len(git(w.dev, "merge-base", "--all", c, d).split()) == 2
    assert len(git(w.dev, "merge-base", "--all", o, d).split()) == 3
    w.mark("criss-cross", "octopus")
    for h in (c, o, j):
        w.review(h)
        w.publish(h)


def partial(w):
    b = w.on_main({"item": "base"}, "B")
    h = w.change(b, "H", {"item": "head"})
    w.review(h)
    w.send(h, branch="feature")
    git(w.remote, "config", "uploadpack.allowFilter", "true")
    for spec in ("blob:none", "tree:0"):
        reader = w.clone("--no-checkout", "--filter=" + spec, "-b", "feature")
        absent = git(reader, "rev-list", "--objects", "--all", "--missing=print")
        assert any(line.startswith("?") for line in absent.splitlines())
        # The review was performed before filtering. Keep the receipt, never fake a read.
        shutil.copytree(review_dir(w.dev), review_dir(reader))
        w.mark("partial", spec)
        w.publish(h, repo=reader)


def shallow(w):
    u = w.on_main({"west": "west"}, "U")
    v = w.change(w.base, "V", {"report": "report"})
    x = w.change(v, "W", {"report": None, "overview": "overview"})
    h = w.clean(u, x, "H")
    w.send(h, branch="feature")
    reader = w.clone("--depth=2", "--single-branch", "-b", "feature")
    git(reader, "fetch", "-q", "--depth=1", "origin", f"{w.server.branch}:{w.tracking}")
    assert git(reader, "merge-base", h, w.tracking) == u
    assert git(reader, "rev-parse", "--is-shallow-repository") == "true"
    w.mark("shallow-clone")
    w.review(h, repo=reader)
    d = w.clean(u, v, "D")
    w.advance(d, "merge-on-main")
    assert len(git(w.remote, "merge-base", "--all", d, h).split()) == 2
    w.mark("criss-cross")
    w.publish(h, repo=reader)


def shallow_integration(w, *, deepen=True, adjustment=True):
    m = w.on_main({"report": "report"}, "M")
    w1 = w.change(m, "W1", {"work": "work"})
    w2 = w.change(w1, "W2", {"patch": "patch"})
    v = w.change(w.base, "V", {"side": "side"})
    p = w.clean(w2, v, "P")
    w.send(p, branch="feature")
    d = w.on_main({"report": None, "later": "later"}, "D")
    reader = w.clone("-b", "feature")
    assert git(reader, "merge-base", p, d) == m
    initial = w.review(p, repo=reader)
    git(reader, "fetch", "-q", "--depth=3", "origin")
    assert git(reader, "merge-base", p, d) == w.base
    assert git(reader, "cat-file", "-t", w1) == "commit"
    w.mark("shallow-file")
    local, conflicts = merge(reader, p, d)
    assert not conflicts and "report" in blobs(reader, local)
    actual = edit(reader, local, {"adjustment": "adjustment"}) if adjustment else local
    h = commit(reader, "H", actual, p, d)
    if adjustment:
        w.review(h, integration=initial, repo=reader)
    if deepen:
        git(reader, "fetch", "-q", "--unshallow", "origin")
        assert git(reader, "merge-base", p, d) == m
        assert "report" not in blobs(reader, merge(reader, p, d)[0])
    w.publish(h, repo=reader)


def withdraw(w):
    a = w.change(w.base, "A", {"change": "change"})
    first = w.review(a)
    w.send(a)
    h = commit(w.dev, "H", tree(w.dev, a), w.base)
    edit_tree = edit(w.dev, a, {"edit": "edit"})
    k = commit(w.dev, "K", edit_tree, w.base)
    w.review(k, after=first)
    w.mark("withdraw-identical", "withdraw-delta", "delta-apart", "different-parent")
    for head in (h, k):
        w.publish(head)
    w.withdraw(a)


def copy_clone(w, *, other_machine=False):
    a = w.change(w.base, "first", {"first": "first"})
    rid = w.review(a)
    w.work_at(a)
    w.publish(a)
    if other_machine:
        # Keep the original disk unchanged while the copy occupies the very same path.
        original = w.root / "original"
        w.dev.rename(original)
        copy = shutil.copytree(original, w.dev, symlinks=True)
        old_machine = w.machines[copy]
        w.machines[copy] = "laptop"
        kind = "copy-machine"
    else:
        copy = w.register(shutil.copytree(w.dev, w.root / "duplicate", symlinks=True))
        kind = "copy-clone"
    w.mark(kind)
    h = w.change(a, "continued", {"later": "later"}, repo=copy)
    w.review(h, after=rid, repo=copy)
    w.publish(h, repo=copy)
    # Independent work in this copy can still earn its own READY.
    fresh = w.change(w.base, "fresh", {"own": "own"}, repo=copy)
    w.review(fresh, repo=copy)
    w.publish(fresh, repo=copy)
    if other_machine:
        copy.rename(w.root / "laptop-disk")
        original.rename(w.dev)
        w.machines[w.dev] = old_machine
    w.withdraw(a)


def old_receipt(w):
    head = w.change(w.base, "before upgrade", {"before": "old"})
    w.review(head, old_format=True)
    w.mark("receipt-1.22.1")
    w.publish(head)


def withdrawal(w, kind):
    a = w.change(w.base, "reviewed", {"topic": "topic"})
    rid = w.review(a)
    w.mark(kind)
    if kind == "withdraw-absent":
        assert not w.server.history.get(a)
        w.withdraw(a)
        # A refused attempt must leave the local review usable.
        w.publish(a)
        return
    w.publish(a)
    if kind == "withdraw-no-reviews":
        w.send(a, branch="feature")
        other = w.clone("-b", "feature")
        # The second PR still relies on the review in the original clone.
        h = w.change(a, "next", {"continued": "continued"})
        w.review(h, after=rid)
        w.publish(h)
        w.withdraw(a, repo=other)
        return
    if kind in ("withdraw-race", "withdraw-contested"):
        def intervene(commit_id, state):
            if state != "failure":
                w.server.after_post = intervene
                return
            assert commit_id == a
            with w.server.as_actor("colleague"):
                w.server.put(a, "success", "published concurrently")
            w.events.append(f"colleague superseded failure on {a[:10]}")
            if kind == "withdraw-contested":
                w.server.after_post = intervene

        w.server.after_post = intervene
        w.withdraw(a)
        return
    if kind in ("withdraw-clean-merge", "withdraw-delta-from-merge"):
        head = w.clean(a, w.on_main({"main": "main"}))
        w.mark("clean-merge")
    else:
        assert kind == "withdraw-empty"
        head = commit(w.dev, "unchanged", tree(w.dev, a), a)
        w.mark("empty-commit")
    w.publish(head)
    if kind == "withdraw-delta-from-merge":
        fix = w.change(head, "fix", {"extra": "fix"})
        w.review(fix, start=head)
        w.mark("delta-from-commit", "fix")
        w.publish(fix)
        w.withdraw(fix)
        return
    w.withdraw(head)


def publish_withdraw_race(w):
    a = w.change(w.base, "reviewed", {"topic": "topic"})
    w.review(a)
    w.send(a, branch="feature")
    other = w.clone("-b", "feature")

    def intervene():
        # Another clone can withdraw A without touching the publisher's evidence.
        if any(e.action == "read" and e.actor == w.server.actor and e.commit == a
               for e in w.server.status_events):
            w.events.append(f"publisher read statuses on {a[:10]} before withdrawal")
            w.mark("publish-withdraw-race")
        with w.server.as_actor("reader"):
            w.withdraw(a, repo=other)

    w.server.before_post = intervene
    w.publish(a)


def publish_over_failure(w):
    a = w.change(w.base, "reviewed", {"topic": "topic"})
    w.review(a)
    w.send(a)
    with w.server.as_actor("reader"):
        w.server.put(a, "failure", "withdrawn")
    with w.server.as_actor("colleague"):
        w.server.put(a, "success", "published concurrently")
    w.events.append(f"colleague posted success over failure on {a[:10]}")
    w.mark("publish-over-failure")
    w.publish(a)


ADDITIONS = {
    "copy-clone": copy_clone,
    "copy-machine": lambda w: copy_clone(w, other_machine=True),
    "receipt-1.22.1": old_receipt,
    "withdraw-no-reviews": lambda w: withdrawal(w, "withdraw-no-reviews"),
    "withdraw-clean-merge": lambda w: withdrawal(w, "withdraw-clean-merge"),
    "withdraw-empty": lambda w: withdrawal(w, "withdraw-empty"),
    "withdraw-absent": lambda w: withdrawal(w, "withdraw-absent"),
    "withdraw-race": lambda w: withdrawal(w, "withdraw-race"),
    "user-driver": lambda w: conflict(w, user="user-driver"),
    "user-attributes": lambda w: conflict(w, user="user-attributes"),
    "git-environment": lambda w: conflict(w, user="git-environment"),
}


THIRD_PASS = {
    "publish-withdraw-race": publish_withdraw_race,
    "publish-over-failure": publish_over_failure,
    "withdraw-contested": lambda w: withdrawal(w, "withdraw-contested"),
    "withdraw-delta-from-merge": lambda w: withdrawal(w, "withdraw-delta-from-merge"),
}


def covered_head(w, shape=None):
    """A head publish has something to do for: a READY review of this clone covers it."""
    drawn = w.rand.choice(["full", "chain", "clean-merge", "integration"])
    shape = shape or drawn
    w.mark("covered-" + shape)
    if shape == "integration":
        base = w.on_main({"item": "initial"}, "base")
        left = w.change(base, "edit", {"item": "local", "work": "work"})
        first = w.review(left)
        right = w.on_main({"item": "remote"}, "other")
        proposed, conflicts = merge(w.dev, left, right)
        assert conflicts == {"item"}
        h = commit(w.dev, "resolution", edit(w.dev, proposed, {"item": "resolved"}),
                   left, right)
        w.review(h, integration=first)
    else:
        a = w.change(w.base, "work", {"work": "work"})
        if shape == "chain":
            first = w.review(a, "NEEDS_FIX")
            h = w.change(a, "fix", {"fix": "fix"})
            w.review(h, after=first)
        else:
            w.review(a)
            h = a
            if shape == "clean-merge":
                h = w.clean(a, w.on_main({"main": "main"}))
    if w.rand.choice([True, False]):
        w.on_main({"later": "later"}, "later", track=False)
        w.mark("main-after-review")
    return h


def cut_publish(w, shape=None, move=False):
    """Cut off, then run again: publish of a covered head, maybe with a withdrawal
    from another clone landing just before or just after publish's POST. A fixed case names
    the shape and the move the seeds draw."""
    h = covered_head(w, shape)
    w.open_pull(h)
    drawn = w.rand.choice([None, "before_post", "after_post"])
    move = drawn if move is False else move
    if move:
        other = w.clone()

        def withdraw_elsewhere(*_):
            with w.server.as_actor("reader"):
                w.withdraw(h, repo=other)
            w.mark("withdrawal-" + move.replace("_", "-"))

        setattr(w.server, move, withdraw_elsewhere)
    w.attempt("publish", lambda: w.publish(h, pull=False))


def dependants(w):
    """A published head and published heads that rest on its review."""
    a = w.change(w.base, "reviewed", {"topic": "topic"})
    rid = w.review(a)
    w.publish(a)
    kinds = ["clean-merge", "delta", "identical", "delta-from-commit"]
    chosen = [k for k in kinds if w.rand.choice([True, False])] or [w.rand.choice(kinds)]
    for kind in chosen:
        if kind == "clean-merge":
            h = w.clean(a, w.on_main({"update": "update"}, "update"))
        elif kind == "delta":
            h = w.change(a, "follow", {"later": "later"})
            w.review(h, after=rid)
        elif kind == "identical":
            h = commit(w.dev, "same tree", tree(w.dev, a), w.base)
        else:
            h = w.change(a, "fix", {"extra": "fix"})
            w.review(h, start=a)
        w.mark("dependant-" + kind)
        w.publish(h)
    return a


# `contest` draws what the success it lands names, and when, unless told.
DRAW = "draw"


def contest(w, target, names=DRAW, window=DRAW):
    """Another poster's success lands once on the target while a `withdraw` runs: just
    after the first failure posted there (`window` "failure"), just before the caller's
    first failure there ("post", after it read what it judges the target from), just
    after the caller's next read of the open heads' list ("list": inside the window where
    the call judges the target from the list, and where it reads the target's statuses
    after, a success that came, for the call, before it; the read of dd87f70, F1; on a
    target the call keeps, judged from the list, a success after the call), or just after
    the caller's first read of the target that shows a `failure` the newest ("readback":
    its readback of the failure it gave the target, its last read there, so a success
    after the call; the read of 01973fa, F2). Its URL names no
    base (None), the target's merge base with the default branch now ("now") or the
    world's starting base ("start"). Names and the failure or list window are drawn by the
    world's name apart from its history's draws, unless told (the read of bfca75d, R1)."""
    if names == DRAW:
        names = random.Random(f"contest/{w.label}").choice([None, "now", "start"])
    if window == DRAW:
        window = random.Random(f"contest-window/{w.label}").choice(["failure", "list"])
    base = w.base
    if names == "now":
        bases = git(w.remote, "merge-base", "--all", w.server.tip, target).split()
        base = bases[0] if len(bases) == 1 else None
    url = (f"https://github.com/{w.server.name}/compare/{base}...{target}"
           if names and base else None)

    def land():
        with w.server.as_actor("colleague"):
            w.server.put(target, "success", "published concurrently", url)
        w.events.append(f"colleague's success on {target[:10]} after the {window}"
                        + (f" naming {base[:10]} ({names})" if url else ""))
        w.mark("contest-during-withdrawal", "contest-after-" + window)
        if url:
            w.mark("contest-names-" + names)

    def intervene(commit_id, state):
        if commit_id != target or state != "failure":
            w.server.after_post = intervene
            return
        land()

    if window == "failure":
        w.server.after_post = intervene
        return
    caller = w.server.actor
    if window == "readback":
        statuses = w.server.statuses

        def reading(commit_id):
            read = statuses(commit_id)
            if (w.server.actor == caller and commit_id == target
                    and w.server.verdict(target) == "failure"):
                w.server.statuses = statuses
                land()
            return read

        w.server.statuses = reading
        return
    if window == "post":
        post = w.server.post_status

        def posting(commit_id, state, *args, **kwargs):
            if w.server.actor == caller and commit_id == target and state == "failure":
                w.server.post_status = post
                land()
            return post(commit_id, state, *args, **kwargs)

        w.server.post_status = posting
        return
    read = w.server.open_heads

    def listed():
        # A list read that fails lands nothing: the success comes after the next one.
        heads = read()
        if w.server.actor == caller:
            w.server.open_heads = read
            land()
        return heads

    w.server.open_heads = listed


def cut_withdraw(w):
    """Cut off, then run again: withdraw of a published head with dependants, maybe
    with one other poster's success landing on its first failure."""
    a = dependants(w)
    if w.rand.choice([True, False]):
        contest(w, a)
    w.attempt("withdraw", lambda: w.withdraw(a))


def completion(w):
    """A withdrawal is completed by the next one: a cut-off withdrawal, then a withdrawal
    of an unrelated commit in the same clone."""
    a = dependants(w)
    z = w.change(w.base, "independent", {"own": "own"})
    w.review(z)
    w.publish(z)
    w.attempt("withdraw", lambda: w.withdraw(a), after=lambda: w.withdraw(z))


def beneath(w):
    """Published where: a covered commit under a branch's head gets no success."""
    a = w.change(w.base, "reviewed", {"topic": "topic"})
    rid = w.review(a)
    number = w.open_pull(a)
    if w.rand.choice([True, False]):
        w.publish(a, pull=False)
    b = w.change(a, "later", {"later": "later"})
    if w.rand.choice([True, False]):
        w.review(b, after=rid)
    w.send(b)
    w.server.push(number, b)
    w.events.append(f"pr-{number} moved to {b[:10]}")
    w.mark("under-branch-head")
    w.publish(a, pull=False)
    w.publish(b, pull=False)


FOURTH_PASS = {
    "under-branch-head": beneath,
    "cut-publish": cut_publish,
    "cut-withdraw": cut_withdraw,
    "withdraw-completed": completion,
}


def lane_publish(w):
    """Section 2, Clones: a review made through the main checkout is published through a
    linked worktree, on the worktree's own HEAD; work continued in the worktree is
    reviewed and published through it."""
    a = w.change(w.base, "lane work", {"lane": "lane-work"})
    first = w.review(a)
    lane = w.worktree(w.dev, a)
    w.mark("worktree")
    w.publish(w.head(lane), repo=lane)
    h = w.checkout(lane, w.change(a, "lane continued", {"more": "lane-more"}, repo=lane))
    w.review(h, after=first, repo=lane)
    if w.rand.choice([True, False]):
        main = w.on_main({"elsewhere": "lane-elsewhere"}, "elsewhere")
        h = w.checkout(lane, w.clean(h, main, repo=lane))
        w.mark("lane-clean-merge")
    w.publish(w.head(lane), repo=lane)
    # The main checkout sees the same receipts and the same status.
    w.publish(h, pull=False)


def lane_withdraw(w):
    """Section 2, Clones: a review made through a linked worktree is withdrawn through the
    main checkout, which marks it and fails every head that rested on it; a head with a
    review of its own stays green. And the other way: made and built on through the main
    checkout, withdrawn through the worktree."""
    a = w.change(w.base, "lane work", {"topic": "lane-topic"})
    lane = w.worktree(w.dev, a)
    w.mark("worktree")
    rid = w.review(a, repo=lane)
    w.publish(w.head(lane), repo=lane)
    b = w.checkout(lane, w.change(a, "lane follow", {"later": "lane-later"}, repo=lane))
    w.review(b, after=rid, repo=lane)
    w.publish(b, repo=lane)
    m = w.clean(a, w.on_main({"update": "lane-update"}, "update"))
    w.publish(m)
    same = commit(w.dev, "same tree", tree(w.dev, a), w.base)
    w.publish(same)
    z = w.change(w.base, "independent", {"own": "lane-own"}, repo=lane)
    w.review(z, repo=lane)
    w.publish(z, repo=lane)
    y = w.change(w.base, "in the checkout", {"checkout": "lane-checkout"})
    yid = w.review(y)
    w.publish(y)
    f = w.change(y, "checkout follow", {"follow": "lane-follow"})
    w.review(f, after=yid)
    w.publish(f)
    w.withdraw(a)
    w.withdraw(y, repo=lane)


def lane_copies(w):
    """Copies of a clone that has a linked worktree. The clone's directory copied elsewhere
    is another place, though it carries the worktree's bookkeeping. The worktree's own
    directory copied elsewhere still names the clone's common git directory in its `.git`
    file, so git and the rule reach the clone through it: the same place. The clone and its
    worktree read on another machine are another place."""
    a = w.change(w.base, "lane work", {"first": "lane-first"})
    lane = w.worktree(w.dev, a)
    w.mark("worktree")
    rid = w.review(a, repo=lane)
    w.publish(a, repo=lane)
    # The clone's directory copied elsewhere.
    duplicate = w.register(shutil.copytree(w.dev, w.root / "duplicate", symlinks=True))
    w.mark("copy-clone")
    h = w.change(a, "continued in the copy", {"later": "lane-later"}, repo=duplicate)
    w.review(h, after=rid, repo=duplicate)
    w.publish(h, repo=duplicate)
    own = w.change(w.base, "fresh in the copy", {"own": "lane-own"}, repo=duplicate)
    w.review(own, repo=duplicate)
    w.publish(own, repo=duplicate)
    # The worktree's directory copied elsewhere.
    moved = w.enter(Path(shutil.copytree(lane, w.root / "lane-copy", symlinks=True)),
                    w.dev, "worktree-copy")
    w.mark("worktree-copy")
    g = w.change(a, "continued in the copied lane", {"copied": "lane-copied"}, repo=moved)
    w.review(g, after=rid, repo=moved)
    w.publish(g, repo=moved)
    # The clone, with its worktree, read on another machine at the same paths.
    original = w.root / "original"
    w.dev.rename(original)
    shutil.copytree(original, w.dev, symlinks=True)
    w.machines[w.dev] = "laptop"
    w.mark("copy-machine")
    k = w.change(a, "continued on the laptop", {"laptop": "lane-laptop"}, repo=lane)
    w.review(k, after=rid, repo=lane)
    w.publish(k, repo=lane)
    fresh = w.change(w.base, "fresh on the laptop", {"away": "lane-away"}, repo=lane)
    w.review(fresh, repo=lane)
    w.publish(fresh)
    w.dev.rename(w.root / "laptop-disk")
    original.rename(w.dev)
    w.machines[w.dev] = "desktop"
    w.withdraw(a, repo=lane)


def symlink_place(w):
    """Section 2, Clones: a symbolic link to a clone's directory, or to its linked
    worktree, is that clone. Made through one path, published and withdrawn through the
    other."""
    link = w.link(w.dev)
    w.mark("symlink")
    a = w.change(w.base, "through the link", {"linked": "link-a"}, repo=link)
    w.review(a, repo=link)
    w.publish(a)
    m = w.clean(a, w.on_main({"update": "link-update"}, "update"))
    w.publish(m, repo=link)
    b = w.change(w.base, "through the directory", {"direct": "link-b"})
    second = w.review(b)
    w.publish(b, repo=link)
    c = w.change(b, "follow", {"follow": "link-c"})
    w.review(c, after=second, repo=link)
    w.publish(c)
    lane = w.worktree(w.dev, w.base)
    lane_link = w.link(lane)
    d = w.checkout(lane, w.change(w.base, "lane behind a link", {"lane": "link-d"}, repo=lane))
    w.review(d, repo=lane_link)
    w.publish(d, repo=lane)
    w.withdraw(a)
    w.withdraw(b, repo=link)
    w.withdraw(d, repo=lane_link)


def bare_place(w):
    """Section 2, Clones: a bare repository passed as `clone` is that clone. A bare clone
    with a linked worktree, and an ordinary clone's git directory: made through one shape,
    published and withdrawn through the other."""
    bare = w.clone_bare()
    lane = w.worktree(bare)
    w.mark("bare-clone", "worktree")
    a = w.change(w.base, "in the bare clone", {"bare": "bare-a"}, repo=bare)
    w.review(a, repo=bare)
    w.publish(a, repo=lane)
    b = w.checkout(lane, w.change(w.base, "in its worktree", {"lane": "bare-b"}, repo=lane))
    w.review(b, repo=lane)
    w.publish(b, repo=bare)
    main = w.on_main({"update": "bare-update"}, "update")
    w.track(bare)
    m = w.clean(a, main, repo=bare)
    w.publish(m, repo=lane)
    w.withdraw(a, repo=lane)
    w.withdraw(b, repo=bare)
    view = w.bare_view(w.dev)
    w.mark("git-dir")
    c = w.change(w.base, "in the checkout", {"checkout": "bare-c"})
    third = w.review(c)
    w.publish(c, repo=view)
    d = w.change(c, "through the git directory", {"view": "bare-d"}, repo=view)
    w.review(d, after=third, repo=view)
    w.publish(d)
    w.withdraw(c, repo=view)


FIFTH_PASS = {
    "lane-publish": lane_publish,
    "lane-withdraw": lane_withdraw,
    "lane-copies": lane_copies,
    "symlink-place": symlink_place,
    "bare-place": bare_place,
}


def course(w):
    """Section 1, Ended, drawn by seed: a course of reviews in which a NEEDS_FIX is continued
    by a delta (what changed since) or by a re-read (the same diff again) at any link, a
    re-read may itself end NEEDS_FIX and be continued again, and a link may start apart (a
    delta from the commit, naming no review), which leaves the NEEDS_FIX before it open."""
    h = w.change(w.base, "course", {"course": "course-0"})
    ids = [w.review(h, w.rand.choice(["READY", "NEEDS_FIX"]))]
    for i in range(1, w.rand.randint(2, 5)):
        last = w.reviews[ids[-1]]
        steps = ["delta", "delta", "apart"]
        if last.verdict == "NEEDS_FIX":
            steps += ["reread", "reread"]
        step = w.rand.choice(steps)
        verdict = w.rand.choice(["READY", "READY", "NEEDS_FIX"])
        if step == "reread":
            w.mark("reread-first" if i == 1 else "reread-later")
            if last.reread:
                w.mark("reread-of-reread")
            ids.append(w.review(h, verdict, after=last.id, reread=True))
            continue
        previous = h
        path = w.rand.choice(["course", f"course{i}"])
        h = w.change(h, f"course-{i}", {path: f"course-{i}"})
        if step == "delta":
            ids.append(w.review(h, verdict, after=last.id))
        else:
            ids.append(w.review(h, verdict, start=previous))
            w.mark("course-apart")
    w.publish(h)
    if w.rand.choice([True, False]):
        w.withdraw(h)


def reread_later(w):
    """Section 1, Ended: a re-read settles a NEEDS_FIX wherever it stands (full NEEDS_FIX,
    delta NEEDS_FIX, re-read READY), and a re-read may end NEEDS_FIX and be re-read (full
    NEEDS_FIX, re-read NEEDS_FIX, re-read READY). Both heads publish, the receipts name
    each NEEDS_FIX a re-read settled, and a withdrawal marks it with the re-read."""
    a = w.change(w.base, "first course", {"first": "later-a"})
    one = w.review(a, "NEEDS_FIX")
    h = w.change(a, "fixed", {"fixed": "later-h"})
    two = w.review(h, "NEEDS_FIX", after=one)
    w.review(h, "READY", after=two, reread=True)
    w.mark("reread-later")
    w.publish(h)
    b = w.change(w.base, "second course", {"second": "later-b"})
    four = w.review(b, "NEEDS_FIX")
    five = w.review(b, "NEEDS_FIX", after=four, reread=True)
    w.review(b, "READY", after=five, reread=True)
    w.mark("reread-of-reread")
    w.publish(b)
    w.withdraw(h)


def reread_astray(w):
    """Section 1, Ended: a review that names a NEEDS_FIX and ends READY, shown neither the
    same diff again nor what changed since, settles nothing: (i) a re-read asked after the
    author changed the work, shown the new head against itself; (ii) shown only the later
    of the two commits the NEEDS_FIX review saw."""
    a = w.change(w.base, "astray", {"astray": "astray-a"})
    first = w.review(a, "NEEDS_FIX")
    h = w.change(a, "changed after", {"astray": "astray-h"})
    w.review(h, "READY", after=first, start=h)
    w.mark("astray-shown-nothing")
    w.publish(h)
    one = w.change(w.base, "astray one", {"one": "astray-one"})
    two = w.change(one, "astray two", {"two": "astray-two"})
    second = w.review(two, "NEEDS_FIX")
    w.review(two, "READY", after=second, start=one)
    w.mark("astray-shown-part")
    w.publish(two)


def course_left_open(w):
    """Section 1, Ended: a re-read settles the one review it continues. Full NEEDS_FIX, then
    a delta from that commit naming no review (NEEDS_FIX), then a re-read of it (READY): the
    first NEEDS_FIX was continued by no review, so the course is not READY."""
    a = w.change(w.base, "opened", {"opened": "open-a"})
    w.review(a, "NEEDS_FIX")
    b = w.change(a, "later", {"later": "open-b"})
    second = w.review(b, "NEEDS_FIX", start=a)
    w.review(b, "READY", after=second, reread=True)
    w.mark("course-left-open")
    w.publish(b)


def short_lists(w, listed=None):
    """S10 broken: `open_heads` reads a pull request's verdict from its last listed commit,
    here the head's parent, while the head is green. The parent has no verdict, or (with
    `listed`) a success of its own or a failure another poster gave it. A withdrawal that
    marks the review the head rests on must read the head's own statuses."""
    w.server.short_lists = True
    w.mark("short-lists")
    a = w.change(w.base, "listed", {"listed": "short-a"})
    rid = w.review(a)
    if listed:
        w.publish(a)
        w.mark("listed-" + listed)
    h = w.change(a, "head", {"head": "short-h"})
    w.review(h, after=rid)
    w.publish(h)
    if listed == "failure":
        with w.server.as_actor("reader"):
            w.server.put(a, "failure", "withdrawn: elsewhere")
    k = w.clean(a, w.on_main({"main": "short-main"}, "update"))
    w.mark("clean-merge")
    w.publish(k)
    w.withdraw(k)


def between(w, outer, across, label=True):
    """Section 1, Withdrawn (c), Final and One call at a time in a clone: a second session of
    the same person runs one whole command between two requests of another's, before each
    request in turn (the runner rebuilds the world once per request). `outer` names the
    command that waits. In one clone the second session works in a linked worktree of it
    and the head it publishes rests on the review the withdrawal marks: there the second
    command answers `busy` and runs again once the first has ended, so the world is the
    uncut one (the two one after the other), and once both have ended that head has no
    success. Across clones each clone holds its own review of one commit, which one
    withdraws and the other publishes, and the two interleave. Without `label`, the lock's
    label is removed just before the second command runs (`World.remove_label`): in one
    clone it answers `busy` all the same."""
    w.server.identities["session"] = w.server.actor
    answers = {}

    def session(command):
        def run():
            if not label:
                w.remove_label(w.dev)
            with w.server.as_actor("session"):
                answers[command] = calls[command]()
        return run

    a = w.change(w.base, "shared", {"shared": "between-a"})
    w.review(a)
    if across:
        w.send(a, branch="second")
        other = w.clone("-b", "second")
        w.review(a, repo=other)
        w.mark("between-clones")
        calls = {"publish": lambda: w.publish(a, repo=other),
                 "withdraw": lambda: w.withdraw(a)}
    else:
        w.publish(a)
        main = w.on_main({"update": "between-main"}, "update")
        lane = w.worktree(w.dev, a)
        h = w.checkout(lane, w.clean(a, main, repo=lane))
        w.mark("worktree", "clean-merge", "between-lanes")
        calls = {"publish": lambda: w.publish(h, repo=lane),
                 "withdraw": lambda: w.withdraw(a)}
    inner = "withdraw" if outer == "publish" else "publish"

    def waiting():
        answers[outer] = calls[outer]()
        return answers[outer]

    w.between(f"{inner} inside {outer}", waiting, session(inner))
    if not across:
        w.marked_success(lane, h, answers["publish"], "both")


SIXTH_PASS = {
    "course": course,
    "reread-later": reread_later,
    "reread-astray": reread_astray,
    "course-left-open": course_left_open,
    "short-lists": short_lists,
    "withdraw-inside-publish": lambda w: between(w, "publish", False),
    "publish-inside-withdraw": lambda w: between(w, "withdraw", False),
    "withdraw-inside-publish-across": lambda w: between(w, "publish", True),
    "publish-inside-withdraw-across": lambda w: between(w, "withdraw", True),
    "withdraw-inside-publish-unlabelled": lambda w: between(w, "publish", False, label=False),
}


def republish_marked(w):
    """Section 1, Withdrawn (c), at `publish`'s step 3: a branch head without a pull request
    is green on a review that a withdrawal of another head then marks in this clone (no
    open head, so that withdrawal leaves it green). Published again, it must not keep its
    success: the call puts a failure back over it."""
    a = w.change(w.base, "topic", {"topic": "again-a"})
    first = w.review(a)
    w.send(a, branch="topic")
    w.publish(a, pull=False)
    b = w.change(a, "follow", {"follow": "again-b"})
    w.review(b, after=first)
    w.publish(b)
    w.withdraw(b)
    w.mark("branch-head-without-pull")
    w.publish(a, pull=False)


def republish_between(w):
    """Section 1, One call at a time in a clone: the same withdrawal, run in a linked
    worktree by a second session of the same person between two requests of the
    republication, before each in turn, answers `busy` there and runs once the
    republication has ended: the world is the uncut one, the two one after the other (the
    withdrawal leaves a head with no pull request green: (b))."""
    w.server.identities["session"] = w.server.actor
    a = w.change(w.base, "topic", {"topic": "between-again-a"})
    first = w.review(a)
    w.send(a, branch="topic")
    w.publish(a, pull=False)
    b = w.change(a, "follow", {"follow": "between-again-b"})
    w.review(b, after=first)
    w.publish(b)
    lane = w.worktree(w.dev, b)
    w.mark("worktree", "branch-head-without-pull")
    answers = {}

    def outer():
        answers["publish"] = w.publish(a, pull=False)
        return answers["publish"]

    def inner():
        with w.server.as_actor("session"):
            w.withdraw(b, repo=lane)

    w.between("withdraw inside republish", outer, inner)


def readback_other(w):
    """Section 4, `unconfirmed`: another identity's success lands between publish's POST
    and its readback, so the readback shows that one as the newest."""
    h = w.change(w.base, "work", {"work": "other-success"})
    w.review(h)

    def other(commit_id, state):
        with w.server.as_actor("colleague"):
            w.server.put(commit_id, "success", "published by a colleague")
        w.mark("readback-other-success")

    w.server.after_post = other
    w.publish(h)


def withdraw_unfetched(w):
    """Section 1, Withdrawn (a): said in a clone that does not hold the commit, R holds it,
    so it gets its failure; the clone holds no review of it and marks nothing."""
    other = w.clone()
    a = w.change(w.base, "elsewhere", {"topic": "unfetched-a"})
    w.review(a)
    w.publish(a)
    w.mark("withdraw-clone-lacks-commit")
    w.withdraw(a, repo=other)


def withdraw_unjudged(w):
    """Section 1, Withdrawn (a): said in a shallow clone that holds the commit but not its
    merge base, which therefore cannot judge it: the failure is posted, nothing is marked."""
    a = w.change(w.base, "reviewed", {"topic": "unjudged-a"})
    w.review(a)
    w.publish(a)
    w.send(a, branch="feature")
    reader = w.clone("--depth=1", "--single-branch", "-b", "feature")
    git(reader, "fetch", "-q", "--depth=1", "origin", f"{w.server.branch}:{w.tracking}")
    w.mark("withdraw-base-not-judged")
    w.withdraw(a, repo=reader)


def refusing(w, commit, occurrence):
    """Refuse the current caller's POST number `occurrence` on the commit, counted from
    now, in a scope drawn apart from the history."""
    scope = REFUSALS[w.label_rand.random() < 0.5]
    w.server.refuse(commit, occurrence, scope)
    w.mark("planned-" + scope.replace(" ", "-"))


def withdraw_repost_refused(w, dependant):
    """Section 4, Refused, and Withdrawn (a)'s second exception: another poster's success
    follows `withdraw`'s failure once, on the named commit or on a dependent head, and the
    server refuses the failure the call posts again at its readback. That success stays the
    newest; the answer is `unconfirmed`, and the call goes on with its other commits."""
    a = w.change(w.base, "reviewed", {"topic": "repost-a"})
    rid = w.review(a)
    w.publish(a)
    h = w.change(a, "follow", {"later": "repost-h"})
    w.review(h, after=rid)
    w.publish(h)
    target = h if dependant else a
    # On the first failure: the server refuses the re-post that answers it.
    contest(w, target, window="failure")
    # The withdrawal's own failure on the target is its first POST there, the re-post the second.
    refusing(w, target, 2)
    w.mark("repost-refused-" + ("dependant" if dependant else "named"))
    w.withdraw(a)


def put_back_refused(w):
    """Section 4, Refused: `publish` finds a success over a failure and the server refuses
    the failure it puts back. That success stays the newest; the answer is `unconfirmed`."""
    a = w.change(w.base, "reviewed", {"topic": "put-back-a"})
    w.review(a)
    w.send(a)
    with w.server.as_actor("reader"):
        w.server.put(a, "failure", "withdrawn")
    with w.server.as_actor("colleague"):
        w.server.put(a, "success", "published concurrently")
    refusing(w, a, 1)
    w.mark("publish-over-failure", "put-back-refused")
    w.publish(a)


def twice_reviewed(w):
    """Section 1, Withdrawn (b): two READY reviews of the same commit, each covering it alone.
    Its success needs neither, yet a withdrawal marks both (round after round), and a head
    resting on either does not stay green."""
    a = w.change(w.base, "reviewed", {"topic": "twice-a"})
    first = w.review(a)
    w.review(a)
    w.publish(a)
    h = w.change(a, "follow", {"later": "twice-h"})
    w.review(h, after=first)
    w.publish(h)
    w.mark("reviewed-twice")
    w.withdraw(a)


def branch_moves(w):
    """Section 5: the pull request's branch moves (its author pushes) between two requests
    of `publish`, before each in turn. Published where is judged at the rule's last
    `branch_heads` before its POST, which comes after its `compare`."""
    a = w.change(w.base, "pushed over", {"topic": "moved-a"})
    rid = w.review(a)
    number = w.open_pull(a)
    later = w.change(a, "pushed", {"later": "moved-later"})
    if w.rand.choice([True, False]):
        w.review(later, after=rid)
    w.send(later)
    w.mark("branch-moves-during-publish")

    def push():
        w.server.push(number, later)
        w.events.append(f"pr-{number} moved to {later[:10]}")

    w.between("push inside publish", lambda: w.publish(a, pull=False), push)
    w.publish(later, pull=False)


def reread_labels(w):
    """Section 1, Ended: a re-read only by its trees, never by its request's word. A delta
    from where the NEEDS_FIX ended whose request says `reread` is a delta; a review shown
    the NEEDS_FIX's diff again whose request says nothing (or `reread: false`) is a re-read;
    one that says `reread` and was shown the work against itself settles nothing."""
    a = w.change(w.base, "labelled", {"one": "label-a"})
    first = w.review(a, "NEEDS_FIX")
    b = w.change(a, "fixed", {"one": "label-b"})
    w.review(b, after=first, label=True)
    w.mark("reread-label-on-delta")
    w.publish(b)
    c = w.change(w.base, "answered", {"two": "label-c"})
    second = w.review(c, "NEEDS_FIX")
    w.review(c, after=second, reread=True, label=False)
    w.mark("reread-without-label")
    w.publish(c)
    d = w.change(w.base, "astray", {"three": "label-d"})
    third = w.review(d, "NEEDS_FIX")
    e = w.change(d, "changed", {"three": "label-e"})
    w.review(e, after=third, start=e, label=True)
    w.mark("reread-label-astray")
    w.publish(e)


def withdraw_continued(w):
    """Section 1, Withdrawn (b): the withdrawn head's course is a delta that continues a
    READY review of the commit under it, and that commit is an open head green on that
    review alone. The course is what the head's success needs, the READY review it continues
    among it, so the commit under it loses its success."""
    a = w.change(w.base, "under", {"under": "continued-a"})
    first = w.review(a)
    w.publish(a)
    b = w.change(a, "over", {"over": "continued-b"})
    w.review(b, after=first)
    w.publish(b)
    w.mark("withdraw-continued")
    w.withdraw(b)


def several_bases(w):
    """S3 and section 5: after a merge on the default branch, a head with two merge bases
    with its tip. Each base hides a change that lands (the head takes out again a file of
    each side), so a judgement from the base the server names, its count not compared with
    `ahead_by`, rests on a review that was not shown all that lands. The rule refuses it,
    and the refusal is the named kind `several-bases`."""
    m = w.change(w.base, "M", {"mside": "several-m"})
    s = w.change(w.base, "W", {"wside": "several-w"})
    d = w.clean(w.track(), w.clean(m, s, "D"), "back")
    w.advance(d, "merge-on-main")
    w.track()
    h = w.change(w.clean(s, m, "J"), "H", {"mside": None, "wside": None, "own": "several-h"})
    bases = sorted(git(w.dev, "merge-base", "--all", d, h).split())
    assert len(bases) == 2
    # S3: the server names one of them by seed; here the one the review is made from.
    w.server.seed = bases.index(git(w.dev, "merge-base", h, w.tracking))
    w.mark("criss-cross")
    w.review(h)
    w.publish(h)
    return h


def other_context_newest(w):
    """S7, section 4: a verdict is read in its own context. A withdrawn head whose newest
    status is now another system's `success` is published again: its newest
    `verify/verdict` is the failure, so the call posts nothing and answers withdrawn."""
    a = w.change(w.base, "other", {"other": "context-a"})
    w.review(a)
    w.publish(a)
    w.withdraw(a)
    w.server.contexts = None
    w.server.other_context(a, "ci/build", "success")
    w.mark("other-context-newest")
    w.publish(a)


def reread_link_withdrawn(w, then_publish=False):
    """Section 1, Ended (the delta read's D1): a NEEDS_FIX review of a commit settled by a
    re-read, the commit published; a delta that continues the same review to the commit
    over it, published; that head withdrawn. A re-read has no place without its link, so
    the commit under it loses its success. The withdrawal is of the cut-off class, killed
    between its mark writes too, and run again it marks what one call marks. With
    `then_publish`, after the cut the commit under it is published instead: where the kill
    left the link marked and the re-read not, the re-read covers nothing alone (kills
    `reread-outlives-its-link`, now that a withdrawal takes the two together)."""
    a = w.change(w.base, "linked", {"linked": "link-a"})
    link = w.review(a, "NEEDS_FIX")
    w.review(a, after=link, reread=True)
    w.publish(a)
    b = w.change(a, "over", {"over": "link-b"})
    w.review(b, after=link)
    w.publish(b)
    w.mark("withdraw-reread-link")
    w.attempt("withdraw", lambda: w.withdraw(b),
              after=(lambda: w.publish(a)) if then_publish else None)


def withdraw_opened_later(w):
    """Section 1, Withdrawn (b): a branch head green on a review that the withdrawal of the
    commit under it marks while the head has no pull request; its pull request opens
    after. Once a withdrawal of another commit in that clone answers, no open head keeps a
    success that needs a withdrawn review, whichever withdrawal marked it."""
    a = w.change(w.base, "under", {"under": "opened-a"})
    first = w.review(a)
    w.publish(a)
    h = w.change(a, "over", {"over": "opened-h"})
    w.review(h, after=first)
    w.send(h, branch="over")
    w.publish(h, pull=False)
    w.withdraw(a)
    w.server.add_pull(h)
    other = w.change(w.base, "other", {"other": "opened-o"})
    w.review(other)
    w.publish(other)
    w.mark("withdraw-opened-later")
    w.withdraw(other)


SEVENTH_PASS = {
    "republish-marked": republish_marked,
    "withdraw-inside-republish": republish_between,
    "readback-other-success": readback_other,
    "withdraw-unfetched": withdraw_unfetched,
    "withdraw-unjudged": withdraw_unjudged,
    "repost-refused-named": lambda w: withdraw_repost_refused(w, False),
    "repost-refused-dependant": lambda w: withdraw_repost_refused(w, True),
    "put-back-refused": put_back_refused,
    "reviewed-twice": twice_reviewed,
    "withdraw-continued": withdraw_continued,
    "several-bases": several_bases,
    "other-context-newest": other_context_newest,
    "reread-link-withdrawn": reread_link_withdrawn,
    "withdraw-opened-later": withdraw_opened_later,
    "branch-moves": branch_moves,
    "reread-labels": reread_labels,
    "short-lists-green": lambda w: short_lists(w, "success"),
    "short-lists-red": lambda w: short_lists(w, "failure"),
    "cut-publish-full": lambda w: cut_publish(w, "full", "before_post"),
    "cut-publish-chain": lambda w: cut_publish(w, "chain", "after_post"),
    "cut-publish-integration": lambda w: cut_publish(w, "integration", None),
}


def published_again(w, covered):
    """Section 5 and the design's section 4, a base that moves under a head: H, on a
    branch's A, published at the base L; main takes A by a merge back, so H's merge base
    moves to A without H moving. The success names L: the gate refuses H's landing (the
    base moved), and it never counts as already published at A. `publish` judges at A:
    with a full review made at A (`covered`) it posts again, naming A, and H then lands;
    without one it refuses, naming that review."""
    a = w.change(w.base, "A", {"hotfix": "again-hotfix"})
    h = w.change(a, "H", {"work": "again-work"})
    w.review(h)
    w.publish(h)
    w.advance(w.clean(w.track(), a, "J"), "merge-on-main")
    if not w.server.governed:
        # A seed may draw rules that do not govern R: no success was posted, so no landing
        # waits on one; `publish` again answers `ungoverned`.
        w.publish(h, pull=False)
        return
    w.advance(h)
    assert w.gate_refusals.get(h) == "base moved", w.gate_refusals
    if covered:
        w.track()
        w.review(h)
    w.mark("published-again-" + ("covered" if covered else "uncovered"))
    w.publish(h, pull=False)
    w.advance(h)


def gate_several_bases(w):
    """Section 1, Gate: H, a merge of two branches M and W with a change of its own, is
    published at L. Main takes a merge back of another merge of M and W, so H and the tip
    have two merge bases (criss-cross). The gate refuses H's landing for its own reason,
    several merge bases, never as a moved base."""
    m = w.change(w.base, "M", {"mside": "gate-m"})
    s = w.change(w.base, "W", {"wside": "gate-w"})
    h = w.change(w.clean(s, m, "J"), "H", {"own": "gate-h"})
    w.review(h)
    w.publish(h)
    w.advance(w.clean(w.track(), w.clean(m, s, "D"), "back"), "merge-on-main")
    assert len(git(w.remote, "merge-base", "--all", w.server.tip, h).split()) == 2
    w.mark("criss-cross")
    if not w.server.governed:
        # A seed may draw rules that do not govern R: no success was posted, so no landing
        # waits on one; `publish` again answers `ungoverned`.
        w.publish(h, pull=False)
        return
    w.advance(h)
    assert w.gate_refusals.get(h) == "several merge bases", w.gate_refusals


def governance(w, kind):
    """Section 1, Governed: the default branch's rules are of the given kind
    (server.GOVERNANCE). With no queue, or a queue whose ruleset lets an actor bypass
    `always` or `exempt`, `publish` posts no success and answers `ungoverned`; with a bypass list the server does
    not return to the token it posts and answers `bypass=unread`. `withdraw` works the
    same in all of them."""
    w.server.governance = kind
    w.mark("rules-" + kind)
    a = w.change(w.base, "ruled", {"ruled": "ruled-" + kind})
    w.review(a)
    w.publish(a)
    b = w.change(a, "next", {"next": "next-" + kind})
    w.review(b)
    w.publish(b)
    w.withdraw(a)


def cure_settled(w, reread):
    """The cure after a settled course (the read of f98686f, R1): every NEEDS_FIX of the
    course on C is continued and the course ended READY; C is published, and a later
    commit E over it is refused. The newest NEEDS_FIX on E's line is continued, so the
    cure names no delta continuing one. The course is F NEEDS_FIX, a delta NEEDS_FIX, a
    delta READY; with `reread`, F NEEDS_FIX, its re-read NEEDS_FIX, a delta READY."""
    a = w.change(w.base, "A", {"settled": "settled-a"})
    first = w.review(a, "NEEDS_FIX")
    if reread:
        link = w.review(a, "NEEDS_FIX", after=first, reread=True)
        c = w.change(a, "C", {"settled": "settled-c"})
    else:
        b = w.change(a, "B", {"settled": "settled-b"})
        link = w.review(b, "NEEDS_FIX", after=first)
        c = w.change(b, "C", {"settled": "settled-c"})
    w.review(c, after=link)
    w.publish(c)
    e = w.change(c, "E", {"later": "settled-e"})
    w.mark("cure-after-a-settled-course")
    w.publish(e)


def cure_dirty_checkout(w):
    """The cure always names `--commit <H>` (the read of f98686f, R2): the checkout holds
    the refused commit with a changed and an untracked file, where `review-start` without
    `--commit` would read the working tree instead of the commit."""
    a = w.change(w.base, "A", {"dirty": "dirty-a"})
    w.work_at(a)
    (w.dev / "dirty").write_text("changed, not committed\n")
    (w.dev / "untracked").write_text("never added\n")
    w.mark("cure-dirty-checkout")
    w.publish(a)


def cure_not_branch_head(w):
    """A refusal no review cures names none (the read of f98686f, R3): an uncovered commit
    under a branch's head, and an uncovered fork's head. `publish` asks whether the commit
    is a branch's head before it names a review."""
    a = w.change(w.base, "A", {"under": "under-a"})
    b = w.change(a, "B", {"over": "under-b"})
    w.send(b, branch="feat")
    w.publish(a, pull=False)
    f = w.change(w.base, "F", {"fork": "fork-f"})
    w.publish(f, fork=True)
    w.mark("cure-not-branch-head")


def withdraw_order(w):
    """Section 1, Withdrawn (b), counted as if no review were marked (the read of f98686f,
    R4): A by a full review F1; B by a delta D continuing F1 and by a full review of its
    own; both published. `withdraw A` takes F1; `withdraw B` after it takes all B's success
    needs, D included, as it does alone. A new full review of A's tree, and B's tree
    committed again on A, published: with D left unmarked that commit would be covered."""
    a = w.change(w.base, "A", {"order": "order-a"})
    first = w.review(a)
    b = w.change(a, "B", {"order": "order-b"})
    w.review(b, after=first)
    w.review(b)
    w.publish(a)
    w.publish(b)
    w.withdraw(a)
    w.withdraw(b)
    w.review(a)
    again = commit(w.dev, "B again", tree(w.dev, b), a)
    w.send(again, branch="again")
    w.mark("withdraw-in-order")
    w.publish(again, pull=False)


def date_skew(w):
    """Section 5, S2, and section 1, What is refused: main takes a commit L dated after its
    descendants, then a run of commits dated before it. H merges a change on the tip with a
    change on L, so it reaches L both through its one merge base and apart from it. Its
    evidence is complete and `publish` posts; the server's `ahead_by` is the exact count, 3.
    A rule that counts with git's date-limited walk counts L and all under it as H's own,
    and its count no longer matches."""
    late = w.skew()
    h = w.skewed_head(late)
    assert "date-miscounted" in w.shapes, w.shapes
    w.review(h)
    w.publish(h)


def shallow_side(w, whole):
    """Section 1, What is refused, and the count (S2): H merges a change on the tip with a
    change on L, a commit main took EARLY commits before the tip, and is read in a shallow
    clone whose tracking ref was fetched one deep. `whole`: the clone was cloned whole
    first, so it holds every object and only its shallow file cuts the tip off; the rule's
    walks read objects, not the shallow file, its count is exact, and `publish` posts.
    Else the clone was cloned three deep and lacks the commits from the tip back to L,
    which a whole walk needs: refusing is honest (shallow)."""
    late = w.on_main({"late": "side-late"}, "late", track=False)
    for i in range(EARLY):
        w.on_main({"early": f"side-early-{i}"}, f"early-{i}", track=False)
    tip = w.track()
    topic = w.change(tip, "T", {"side-topic": "side-topic"})
    side = w.change(late, "S", {"side-side": "side-side"})
    h = w.clean(topic, side, "H")
    w.send(h, branch="feature")
    reader = w.clone(*(() if whole else ("--depth=3",)), "--single-branch", "-b", "feature")
    git(reader, "fetch", "-q", "--depth=1", "origin", f"{w.server.branch}:{w.tracking}")
    assert git(reader, "rev-parse", "--is-shallow-repository") == "true"
    assert (w.count_here(reader, tip, h) is not None) == whole
    w.mark("shallow-clone")
    w.review(h, repo=reader)
    w.publish(h, repo=reader)


EIGHTH_PASS = {
    "published-again-covered": lambda w: published_again(w, True),
    "published-again-uncovered": lambda w: published_again(w, False),
    "gate-several-bases": gate_several_bases,
    "no-queue": lambda w: governance(w, "no-queue"),
    "always-bypass": lambda w: governance(w, "always"),
    "exempt-bypass": lambda w: governance(w, "exempt"),
    "hidden-bypass": lambda w: governance(w, "hidden"),
    "cure-settled-course": lambda w: cure_settled(w, False),
    "cure-settled-reread": lambda w: cure_settled(w, True),
    "cure-dirty-checkout": cure_dirty_checkout,
    "cure-not-branch-head": cure_not_branch_head,
    "withdraw-order": withdraw_order,
    "date-skew": date_skew,
}


def moved_withdraw(w, published, second, hotfix=False, *, nourl=False, cut=False,
                   names=DRAW, window=DRAW):
    """Section 1, Withdrawn (b), at every base a success is judged at (the read of 6292351,
    F1): A on L, H on A, a full review r of H at L, H on R. With `published`, H's success
    names L; with `second`, H2, H's tree committed again on L, is published on r and names
    L; with `hotfix`, G, H's tree committed again on A (the builder's world at 7bae021), is
    published on r and names L too. Main then takes A by a merge back, which moves the
    merge base of H and G to A, and H is withdrawn. At A, a course from L's tree counts for
    nothing; at L, named by H's success, r is taken: H2 is failed and lands on nothing
    withdrawn, and G, judged at the base its success names (Afterwards), is failed.
    Without H's success nothing is taken at L, and H2 and G keep r. With `nourl` (the read
    of 2ad6d9e, F6), another poster's success without a URL is G's newest: passed over, G
    is judged at L still. With `cut` (F5), that success lands once over the first failure
    the withdrawal posts on G (or, `window` "post", just before that failure; or "list",
    just after its read of the open heads), and the withdrawal is cut off and run again; its URL names what `names` says (`contest`): A, G's merge base
    now, where r counts for nothing, so a call that reads it before judging G keeps it
    (the race of Cut off, then run again), or L, where G rests on r and every run fails
    G."""
    a = w.change(w.base, "A", {"hotfix": "moved-hotfix"})
    h = w.change(a, "H", {"work": "moved-work"})
    w.review(h)
    if published:
        w.publish(h)
    else:
        # On R, so that `withdraw` judges it (the read of 2ad6d9e, F1).
        w.send(h)
    h2 = None
    if second:
        h2 = commit(w.dev, "H2", tree(w.dev, h), w.base)
        w.publish(h2)
        w.mark("moved-withdraw-second")
    if hotfix:
        g = commit(w.dev, "G", tree(w.dev, h), a)
        w.publish(g)
        w.mark("moved-withdraw-on-hotfix")
        if nourl:
            with w.server.as_actor("colleague"):
                w.server.put(g, "success", "looks good to me")
            w.mark("moved-withdraw-no-url")
    w.advance(w.clean(w.track(), a, "J"), "merge-on-main")
    w.mark("moved-withdraw" + ("" if published else "-unpublished"))
    if cut:
        contest(w, g, names, window)
        w.attempt("withdraw", lambda: w.withdraw(h))
    else:
        w.withdraw(h)
    if h2:
        w.advance(h2)


def delta_moved(w, publish_g):
    """Section 1, Withdrawn (b), at the base R names now (the read of 2ad6d9e, F2): A on
    L reviewed in full (ra); H on A, its delta from A's tree reviewed after ra (rh); H on
    R, not published. Main takes A by a merge back, so H's merge base is A, where the
    course [rh] starts at A's tree: `withdraw H` takes rh, though it was made before the
    merge back. With `publish_g`, G, H's tree committed again on A, is then published:
    `withdrawn`, never a success on rh."""
    a = w.change(w.base, "A", {"hotfix": "delta-moved-a"})
    ra = w.review(a)
    h = w.change(a, "H", {"work": "delta-moved-h"})
    w.review(h, after=ra)
    w.send(h)
    w.advance(w.clean(w.track(), a, "J"), "merge-on-main")
    w.track()
    w.mark("delta-moved")
    w.withdraw(h)
    if publish_g:
        w.publish(commit(w.dev, "G", tree(w.dev, h), a))


def older_success(w, off_history):
    """Section 1, Withdrawn (b), at each base a success names (the read of 2ad6d9e, F4): the
    moved world with H and H2 published on r at L, then another poster's success on H, its
    newest, which names no base (no URL) or, with `off_history`, a base off H's history
    (X, a sibling of A on L, sent to R). The older success still names L: the withdrawal
    takes r there, and H2 is failed and lands on nothing withdrawn."""
    a = w.change(w.base, "A", {"hotfix": "older-a"})
    h = w.change(a, "H", {"work": "older-h"})
    w.review(h)
    w.publish(h)
    h2 = commit(w.dev, "H2", tree(w.dev, h), w.base)
    w.publish(h2)
    url = None
    if off_history:
        x = w.change(w.base, "X", {"side": "older-x"})
        w.send(x)
        url = f"https://github.com/{w.server.name}/compare/{x}...{h}"
    with w.server.as_actor("colleague"):
        w.server.put(h, "success", "looks good to me", url)
    w.mark("older-success" + ("-off-history" if off_history else ""))
    w.advance(w.clean(w.track(), a, "J"), "merge-on-main")
    w.withdraw(h)
    w.advance(h2)


def landed_duplicate(w):
    """Section 1, Withdrawn (b), Afterwards, from the statuses before the call (the read of
    2ad6d9e, F7): H on L reviewed (r) and published; H2, H's tree committed again on L,
    published on r; H lands, and is withdrawn. H2's success names L, where it needs r: it
    is failed, though once its own failure is its newest it lands on nothing over main."""
    h = w.change(w.base, "H", {"work": "duplicate-h"})
    w.review(h)
    w.publish(h)
    h2 = commit(w.dev, "H2", tree(w.dev, h), w.base)
    w.publish(h2)
    w.advance(h)
    w.mark("landed-duplicate")
    w.withdraw(h)


def several_withdraw(w):
    """Section 1, Withdrawn (b) (the read of 2ad6d9e, F9): the head of `several_bases`, which
    this clone can tell has two merge bases with the tip, is withdrawn: nothing is judged at
    the base R names now, and its success names none it holds."""
    h = several_bases(w)
    w.send(h)
    w.mark("several-bases-withdraw")
    w.withdraw(h)


def old_base_named(w):
    """Section 1, Withdrawn (b), the accepted width (the read of 2ad6d9e, F8; the design's
    section 14): A on L reviewed (rA), published and landed (S); K, A's tree committed again
    on L, published on rA; H on S reviewed (rH), published. Another poster's success on H
    names L, which is under H: H is judged at S and at L, where its course runs through
    rA, so the withdrawal marks rA as well as rH and fails K."""
    a = w.change(w.base, "A", {"topic": "old-base-a"})
    w.review(a)
    w.publish(a)
    landed = w.advance(a)
    w.track()
    k = commit(w.dev, "K", tree(w.dev, a), w.base)
    w.publish(k)
    h = w.change(landed, "H", {"later": "old-base-h"})
    w.review(h)
    w.publish(h)
    with w.server.as_actor("colleague"):
        w.server.put(h, "success", "looks good to me",
                     f"https://github.com/{w.server.name}/compare/{w.base}...{h}")
    w.mark("old-base-named")
    w.withdraw(h)


def governance_lost(w, kind):
    """Section 1, Governed, when the rules change under a success (the read of 6292351,
    F5): A is published while R is governed; then the queue is taken off (`no-queue`) or
    an actor may bypass it (`always`, `exempt`), and A is published again: `ungoverned`,
    never `published` from the success that stands."""
    if not w.server.governed:
        w.server.governance = "governed"
    a = w.change(w.base, "kept", {"kept": "kept-" + kind})
    w.review(a)
    w.publish(a)
    w.server.governance = kind
    w.mark("rules-lost-" + kind)
    w.publish(a, pull=False)


def foreign_base(w, absent):
    """Section 1, Withdrawn (b), Afterwards, when a success names a base that is not under
    its head (the ruling on efc8ff3's open point): A on L, reviewed (r) and published; H on
    A, its delta reviewed after r, published. Another poster then puts a success on H, its
    newest, whose URL names X: a commit of this clone off H's history (a sibling of A on L,
    sent to R), or, with `absent`, an id no clone holds. A base not under the head is named
    by no success, so H is judged at the base R names now, where it rests on r: A's
    withdrawal fails it."""
    a = w.change(w.base, "A", {"topic": "foreign-a"})
    rid = w.review(a)
    w.publish(a)
    h = w.change(a, "H", {"later": "foreign-h"})
    w.review(h, after=rid)
    w.publish(h)
    if absent:
        x = hashlib.sha1(b"foreign-base: no clone holds this").hexdigest()
    else:
        x = w.change(w.base, "X", {"side": "foreign-x"})
        w.send(x)
    # The compare URL of section 5 step 5, as any poster may write it.
    with w.server.as_actor("colleague"):
        w.server.put(h, "success", "review completed",
                     f"https://github.com/{w.server.name}/compare/{x}...{h}")
    w.mark("foreign-base-" + ("absent" if absent else "off-history"))
    w.withdraw(a)


def stray_delta(w, stray_first):
    """Section 1, Withdrawn (b), where a course can start (the read of bfca75d, S1): P1 on
    L reviewed in full (r1); main moves; M, a clean merge of main into P1; H on M. H is
    reviewed as a delta from M's tree (dH2, the cure) and as a delta continuing r1 from
    P1's tree (dH, a stray course across the merge), in either order, published (M by a
    clean merge of main on r1, then dH2) and withdrawn. P1 is below the base H is judged
    at (its merge base with it is L): no course starts there, so dH is not taken."""
    p1 = w.change(w.base, "P1", {"work": "stray-p1"})
    r1 = w.review(p1)
    tip = w.on_main({"other": "stray-main"})
    m = w.clean(p1, tip, "merge main")
    h = w.change(m, "H", {"more": "stray-h"})
    if stray_first:
        w.review(h, after=r1)
        w.review(h, start=m)
    else:
        w.review(h, start=m)
        w.review(h, after=r1)
    w.mark("stray-delta")
    w.publish(h)
    w.withdraw(h)


def delta_across_merge(w):
    """Section 1, What is refused (the read of bfca75d, S1): P1 on L reviewed in full (r1);
    main moves; M, a clean merge of main into P1; H on M, reviewed only as a delta
    continuing r1 from P1's tree, across the merge. `covers` starts no chain there: the
    refusal is the named kind `delta-across-merge` (its cure is a delta from M), and the
    withdrawal takes nothing at the base R names."""
    p1 = w.change(w.base, "P1", {"work": "across-p1"})
    r1 = w.review(p1)
    tip = w.on_main({"other": "across-main"})
    m = w.clean(p1, tip, "merge main")
    h = w.change(m, "H", {"more": "across-h"})
    w.review(h, after=r1)
    w.mark("delta-across-merge")
    w.publish(h)
    w.withdraw(h)


def two_contests(w):
    """Section 1, Withdrawn (a), the readback posts again whatever a success names (the
    read of dd87f70, S1): the moved world (G, H's tree on A, published on r naming L; a
    merge back of A). Two colleagues answer `withdraw H`'s failures on G, the first with a
    success naming L, the second with one naming A, G's merge base now: the call posts
    again over both."""
    a = w.change(w.base, "A", {"hotfix": "two-contests-a"})
    h = w.change(a, "H", {"work": "two-contests-h"})
    w.review(h)
    w.publish(h)
    g = commit(w.dev, "G", tree(w.dev, h), a)
    w.publish(g)
    w.advance(w.clean(w.track(), a, "J"), "merge-on-main")
    bases = [w.base, a]

    def intervene(commit_id, state):
        if commit_id != g or state != "failure":
            w.server.after_post = intervene
            return
        base = bases.pop(0)
        with w.server.as_actor("colleague"):
            w.server.put(g, "success", "published concurrently",
                         f"https://github.com/{w.server.name}/compare/{base}...{g}")
        w.events.append(f"colleague's success on {g[:10]} naming {base[:10]}")
        if bases:
            w.server.after_post = intervene

    w.server.after_post = intervene
    w.mark("two-contests")
    w.withdraw(h)


def kept_then_publish(w):
    """Section 1, Withdrawn (a) and Final (the read of dd87f70, F3): A on L; H on A, a full
    review r; G on H, a delta after r; both published (naming L); a merge back of A; G
    reviewed again as a delta from A's tree, where it is covered. A colleague's success
    naming A lands just after `withdraw H`'s failure on G: the call posts again over it.
    Then `publish G` in the same clone finds the failure, a withdrawal, and puts it back."""
    a = w.change(w.base, "A", {"hotfix": "kept-publish-a"})
    h = w.change(a, "H", {"feature": "kept-publish-h"})
    r = w.review(h)
    w.publish(h)
    g = w.change(h, "G", {"more": "kept-publish-g"})
    w.review(g, after=r)
    w.publish(g)
    w.advance(w.clean(w.track(), a, "merge back"), "merge-on-main")
    w.track()
    w.review(g, start=a)
    contest(w, g, "now", "failure")
    w.mark("kept-then-publish")
    w.withdraw(h)
    w.publish(g, pull=False)


def second_withdraw(w):
    """Section 1, Withdrawn (a) and (b), two withdrawals in one clone and a third poster
    (the read of dd87f70, F4): A on L; H1 on A, a full review r1, published (naming L); G on
    H1, a delta after r1, published (naming L); a merge back of A; G reviewed again as a
    delta from A's tree (dGA); H2, G's tree committed again on A, published on dGA (naming
    A). `withdraw H1` takes r1 and fails G. Just after that failure a second session of the
    same person runs `withdraw H2` in a linked worktree of the clone, which answers `busy`
    there (One call at a time in a clone), and a colleague then posts a success on G naming
    A, where G rests on dGA only: `withdraw H1` posts again over it, whatever it names. The
    session runs `withdraw H2` again once `withdraw H1` has ended (it takes dGA)."""
    w.server.identities["session"] = w.server.actor
    a = w.change(w.base, "A", {"hotfix": "second-withdraw-a"})
    h1 = w.change(a, "H1", {"feature": "second-withdraw-h1"})
    r1 = w.review(h1)
    w.publish(h1)
    g = w.change(h1, "G", {"more": "second-withdraw-g"})
    w.review(g, after=r1)
    w.publish(g)
    w.advance(w.clean(w.track(), a, "merge back"), "merge-on-main")
    w.track()
    w.review(g, start=a)
    h2 = commit(w.dev, "H2", tree(w.dev, g), a)
    w.publish(h2)
    lane = w.worktree(w.dev, h2)
    url = f"https://github.com/{w.server.name}/compare/{a}...{g}"

    def intervene(commit_id, state):
        if commit_id != g or state != "failure":
            w.server.after_post = intervene
            return
        with w.server.as_actor("session"):
            w.withdraw(h2, repo=lane)
        with w.server.as_actor("colleague"):
            w.server.put(g, "success", "published concurrently", url)
        w.events.append(f"a second session withdrew {h2[:10]}, then a colleague's success "
                        f"on {g[:10]} naming A")

    w.server.after_post = intervene
    w.mark("second-withdraw", "worktree")
    w.withdraw(h1)
    with w.server.as_actor("session"):
        w.withdraw(h2, repo=lane)


def two_deltas(w):
    """Section 1, Withdrawn (b), every course that ends on the commit's tree (the read of
    dd87f70, F2): A on L reviewed in full (r0); H on A; two READY deltas of A..H, both
    continuing r0 (the same change read twice: VERIFY's read run again). H is published,
    then withdrawn: both courses [r0, dA] and [r0, dX] are taken."""
    a = w.change(w.base, "A", {"work": "two-deltas-a"})
    r0 = w.review(a)
    h = w.change(a, "H", {"more": "two-deltas-h"})
    w.review(h, after=r0)
    w.review(h, after=r0)
    w.mark("two-deltas")
    w.publish(h)
    w.withdraw(h)


def two_deltas_stacked(w):
    """`two_deltas` in a stack (the read of dd87f70, F2): A, reviewed in full (r0), is
    published too. `withdraw H` takes r0 and both deltas and fails A; A is reviewed in full
    again (r0b); H2, H's tree committed again on A, is published: the twin delta of the
    withdrawn read is withdrawn too, so nothing covers A..H2 and it is refused."""
    a = w.change(w.base, "A", {"work": "two-stacked-a"})
    r0 = w.review(a)
    w.publish(a)
    h = w.change(a, "H", {"more": "two-stacked-h"})
    w.review(h, after=r0)
    w.review(h, after=r0)
    w.publish(h)
    w.withdraw(h)
    w.review(a)
    h2 = commit(w.dev, "H2", tree(w.dev, h), a)
    w.mark("two-deltas-stacked")
    w.publish(h2)


def twins_under_merge(w):
    """Section 1, Withdrawn (b), a commit under it taken in turn (the builder's probe at
    8803365): W on L reviewed in full (r0); W2 on W, two READY deltas of W..W2 both
    continuing r0; M, a clean merge of main into W2, published and withdrawn. The loop
    takes r0 and one delta, which leaves W2 uncovered at its own merge base, so W2's every
    course is taken in turn, the twin too. W is reviewed in full again, and M's tree
    committed again as a merge of the same parents is refused: the twin read of W..W2 is
    withdrawn."""
    work = w.change(w.base, "W", {"work": "twins-merge-w"})
    r0 = w.review(work)
    w2 = w.change(work, "W2", {"more": "twins-merge-w2"})
    w.review(w2, after=r0)
    w.review(w2, after=r0)
    later = w.on_main({"later": "twins-merge-l2"})
    m = w.clean(w2, later, "merge main")
    w.mark("twins-under-merge")
    w.publish(m)
    w.withdraw(m)
    w.review(work)
    w.publish(commit(w.dev, "M2", tree(w.dev, m), w2, later))


def twin_integrations(w):
    """Section 1, Withdrawn (b), every integration review of the commit (the builder's probe
    at 8803365): W on L reviewed in full (rw); main moves; M, W merged with main and a
    resolution of its own, reviewed twice as an integration review over rw. M is published
    and withdrawn: rw and both integration reviews are taken. W is reviewed in full again,
    and M's tree committed again as a merge of the same parents is refused."""
    work = w.change(w.base, "W", {"work": "twin-int-w"})
    rw = w.review(work)
    later = w.on_main({"later": "twin-int-l2"})
    clean = w.clean(work, later, "clean merge")
    m = commit(w.dev, "M", edit(w.dev, clean, {"resolution": "twin-int-x"}), work, later)
    w.review(m, integration=rw)
    w.review(m, integration=rw)
    w.mark("twin-integrations")
    w.publish(m)
    w.withdraw(m)
    w.review(work)
    w.publish(commit(w.dev, "M2", tree(w.dev, m), work, later))


def twins_under_course_from_above(w):
    """Section 1, Withdrawn (b), a commit under it taken in turn (the builder's probe at
    8803365): K on L reviewed in full (rk); A on K, two READY deltas of K..A both
    continuing rk; H on A reviewed as a delta from A's tree. H is published and withdrawn:
    the loop takes the delta of H, rk and one delta of A, which leaves A uncovered, so A's
    twin is taken too. K is reviewed in full again and H's tree committed again on A is
    refused."""
    k = w.change(w.base, "K", {"work": "twins-above-k"})
    rk = w.review(k)
    a = w.change(k, "A", {"more": "twins-above-a"})
    w.review(a, after=rk)
    w.review(a, after=rk)
    h = w.change(a, "H", {"top": "twins-above-h"})
    w.review(h, start=a)
    w.mark("twins-under-course-from-above")
    w.publish(h)
    w.withdraw(h)
    w.review(k)
    w.publish(commit(w.dev, "H2", tree(w.dev, h), a))


def reviewed_twice_under(w):
    """Section 1, Withdrawn (b), every review of every way (the builder's probe at 8803365;
    withdraw-takes-decision.md, section 2): A on L reviewed in full twice; H on A reviewed
    as a delta from A's tree. H is published and withdrawn: each review of A with the delta
    is a way, so all three are taken, whichever receipt id is the lower. A is refused
    afterwards, and so is H's tree committed again on A."""
    a = w.change(w.base, "A", {"work": "twice-under-a"})
    w.review(a)
    w.review(a)
    h = w.change(a, "H", {"more": "twice-under-h"})
    w.review(h, start=a)
    w.mark("reviewed-twice-under")
    w.publish(h)
    w.withdraw(h)
    w.publish(a)
    w.publish(commit(w.dev, "H2", tree(w.dev, h), a))


def under_kept_cover(w):
    """Section 1, Withdrawn (b), every review of every way, through a commit under it shown
    four ways (kills `withdraw-undermarks`): Y on L reviewed in full twice (p, p2); X on Y
    read as a delta continuing p (d) and as a delta from Y's tree (d2); H on X read as a
    delta from X's tree. H is published and withdrawn: chains join by their trees, so p or
    p2 with d or d2 are four ways, and all five reviews are taken. X is refused afterwards
    (withdraw-takes-decision.md, section 5)."""
    y = w.change(w.base, "Y", {"work": "kept-cover-y"})
    p = w.review(y)
    w.review(y)
    x = w.change(y, "X", {"more": "kept-cover-x"})
    w.review(x, after=p)
    w.review(x, start=y)
    h = w.change(x, "H", {"top": "kept-cover-h"})
    w.review(h, start=x)
    w.mark("under-kept-cover")
    w.publish(h)
    w.withdraw(h)
    w.publish(x)


def under_marked_earlier(w):
    """Section 1, Withdrawn (b), counted as if no review were marked (kills
    `withdraw-counts-other-marks`, whose review left out is on no course ending on the
    commit's tree): Y on L reviewed in full (p); X and Z on Y, each read as a delta
    continuing p; H on X read as a delta from X's tree. Z is withdrawn first, which takes p.
    Then H is published and withdrawn: its set is H's delta, X's delta and p, as it would
    be with nothing marked."""
    y = w.change(w.base, "Y", {"work": "marked-earlier-y"})
    p = w.review(y)
    x = w.change(y, "X", {"more": "marked-earlier-x"})
    w.review(x, after=p)
    z = w.change(y, "Z", {"side": "marked-earlier-z"})
    w.review(z, after=p)
    h = w.change(x, "H", {"top": "marked-earlier-h"})
    w.review(h, start=x)
    w.mark("under-marked-earlier")
    w.publish(z)
    w.withdraw(z)
    w.publish(h)
    w.withdraw(h)


def kept_race(w, cut):
    """Section 1, Cut off, then run again, a post after the call's last read of a head it
    keeps (the read of 01973fa, F2): A on L (a hotfix); H on A, reviewed in full at L (r),
    published (naming L), and read as a delta from A's tree; G on H, reviewed in full at L
    (its own) and as a delta continuing r, published (naming L, on its own review). Main
    takes A by a merge back, so H's and G's merge base is A. `withdraw H` takes r and H's
    delta; G, judged from the list at L where its own review covers it, is kept. Just after
    the call's list read, a colleague's success on G names A, where G rests on H's delta:
    after the call, it stands. With `cut`, a run after a cut that reads it fails G."""
    a = w.change(w.base, "A", {"hotfix": "kept-race-a"})
    h = w.change(a, "H", {"work": "kept-race-h"})
    r = w.review(h)
    w.publish(h)
    w.review(h, start=a)
    g = w.change(h, "G", {"more": "kept-race-g"})
    w.review(g)
    w.review(g, after=r)
    w.publish(g)
    w.advance(w.clean(w.track(), a, "J"), "merge-on-main")
    w.track()
    contest(w, g, "now", "list")
    w.mark("kept-race")
    if cut:
        w.attempt("withdraw", lambda: w.withdraw(h))
    else:
        w.withdraw(h)


def after_readback(w, cut):
    """Section 1, Cut off, then run again, a post after the call's readback of a head it
    failed (the read of 01973fa, F2): A on L; H on A reviewed in full at L (r) and
    published; H2, H's tree on L, and G, H's tree on A, both published on r (naming L).
    Main takes A by a merge back. `withdraw H` fails H2 and G. Just after its readback
    shows its failure on H2, a colleague's success on H2 names H2's merge base now (L):
    after the call, it stands, and the call's `withdrawn` speaks of the failure it read
    back. With `cut`, a run after a cut that reads it fails H2 again. Where no run reads
    H2 back (a cut before that readback, and a rerun that finds the failure the newest on
    the list), no success lands: H2 keeps the failure *Afterwards* gives for it."""
    a = w.change(w.base, "A", {"hotfix": "after-readback-a"})
    h = w.change(a, "H", {"work": "after-readback-h"})
    w.review(h)
    w.publish(h)
    h2 = commit(w.dev, "H2", tree(w.dev, h), w.base)
    w.publish(h2)
    g = commit(w.dev, "G", tree(w.dev, h), a)
    w.publish(g)
    w.advance(w.clean(w.track(), a, "J"), "merge-on-main")
    contest(w, h2, "now", "readback")
    w.mark("after-readback")
    if cut:
        w.attempt("withdraw", lambda: w.withdraw(h))
    else:
        w.withdraw(h)


def publish_across_merge(w, stray):
    """Section 1, What is refused, the shape `delta-across-merge` and no wider (the read of
    dd87f70, S2): P1 on L reviewed in full (r1); main moves; M, a clean merge of main into
    P1; H on M reviewed as a delta from M's tree (the cure) and, with `stray`, also as a
    delta continuing r1 across the merge. The evidence through the cure is complete, so H
    is published, the stray course or not."""
    p1 = w.change(w.base, "P1", {"work": "publish-across-p1"})
    r1 = w.review(p1)
    tip = w.on_main({"other": "publish-across-main"})
    m = w.clean(p1, tip, "merge main")
    h = w.change(m, "H", {"more": "publish-across-h"})
    w.review(h, start=m)
    if stray:
        w.review(h, after=r1)
    w.mark("publish-across-merge" + ("-stray" if stray else ""))
    w.publish(h)


def revert_in_course(w):
    """Section 1, Withdrawn (b), a course taken whole (the read of bfca75d, S2): A on L
    reviewed in full (r0); A2 on A changes the work and adds a file, a delta d1 after r0;
    H on A2 takes that file out again, a delta d2 after d1. H's course [r0, d1, d2] is
    taken whole, d2 too, though what H shows over L no longer holds its change."""
    a = w.change(w.base, "A", {"work": "revert-a"})
    r0 = w.review(a)
    a2 = w.change(a, "A2", {"work": "revert-a2", "tmp": "revert-tmp"})
    d1 = w.review(a2, after=r0)
    h = w.change(a2, "H", {"tmp": None})
    w.review(h, after=d1)
    w.mark("revert-in-course")
    w.publish(h)
    w.withdraw(h)


def two_named_bases(w):
    """Section 1, Withdrawn (b), Afterwards, at the newest success that names a base (the
    read of bfca75d, S5): G on A on L, reviewed in full at L (rG) and published (naming
    L); a merge back of A moves G's merge base to A; G reviewed again as a delta from A's
    tree (dG) and published again (naming A). H, G's tree committed again on A, published
    on dG, is withdrawn: G, judged at A where it rests on dG, is failed, not kept on rG."""
    a = w.change(w.base, "A", {"hotfix": "two-a"})
    g = w.change(a, "G", {"work": "two-g"})
    w.review(g)
    w.publish(g)
    w.advance(w.clean(w.track(), a, "J"), "merge-on-main")
    w.track()
    w.review(g, start=a)
    w.publish(g, pull=False)
    h = commit(w.dev, "H", tree(w.dev, g), a)
    w.publish(h)
    w.mark("two-named-bases")
    w.withdraw(h)


# withdraw-takes-decision.md: a withdrawal takes every review of every way the commit is
# covered at each base it is judged at, read with no review marked (section 1, Withdrawn
# (b)); with the read of 01973fa's R1 and S1. Fixed here; TENTH_DRAWN draws the four new
# shapes (twins under a later delta, a delta from an unreviewed commit, a squash of a
# chain joined by trees, a reviewed exact revert) with their choices.
def squash_from(w, twin=False, stacked=False, again=False):
    """Section 1, Withdrawn (b), chains join by their trees (the read of 01973fa, S1): A on
    L reviewed in full (r0); H on A read as a delta from A's tree (d1, a `review-start
    --delta --from A`, continuing no review); S, H's tree committed on L (the branch
    squashed), covered at L by r0 and d1 joined by their trees. S is published and
    withdrawn: r0 and d1 are taken. With `twin`, A..H is read twice from A's tree and both
    reads are taken. With `stacked`, A is published first and reviewed in full again after
    the withdrawal; with `again` or `stacked`, S2, H's tree on L again, is refused."""
    a = w.change(w.base, "A", {"work": "squash-from-a"})
    w.review(a)
    if stacked:
        w.publish(a)
    h = w.change(a, "H", {"more": "squash-from-h"})
    w.review(h, start=a)
    if twin:
        w.review(h, start=a)
    s = commit(w.dev, "S", tree(w.dev, h), w.base)
    w.mark("squash-of-chain", *(["squash-of-twins"] if twin else []),
           *(["squash-stacked"] if stacked else []))
    w.publish(s)
    w.withdraw(s)
    if stacked:
        w.review(a)
    if again or stacked:
        w.mark("squash-again")
        w.publish(commit(w.dev, "S2", tree(w.dev, h), w.base))


def twins_pointer(w, which=0, again=False):
    """Section 1, Withdrawn (b), twins under a later delta (the read of 01973fa, R1): K on L
    reviewed in full (rk); A on K read twice as a READY delta continuing rk (dA1, dA2); H on
    A read as a delta continuing one of them (`which`). H is published and withdrawn: a
    link follows any review that ends on the tree it starts from, so rk, both reads of A
    and H's delta are taken, whichever twin H's delta names. With `again`, K is reviewed in
    full again and A2, A's tree on K, is refused: its read of K..A was withdrawn."""
    k = w.change(w.base, "K", {"work": "twins-pointer-k"})
    rk = w.review(k)
    a = w.change(k, "A", {"more": "twins-pointer-a"})
    reads = [w.review(a, after=rk), w.review(a, after=rk)]
    w.twinned |= set(reads)
    h = w.change(a, "H", {"top": "twins-pointer-h"})
    w.review(h, after=reads[which])
    if which:
        w.mark("later-delta-on-second-twin")
    w.publish(h)
    w.withdraw(h)
    if again:
        w.mark("twin-read-again")
        w.review(k)
        w.publish(commit(w.dev, "A2", tree(w.dev, a), k))


def never_covered_under_merge(w):
    """Section 1, Withdrawn (b), a chain from a commit that is not covered is no way
    (withdraw-takes-decision.md, the never-covered doubt): W on U on L, W read as a delta
    from U's tree (U is never reviewed); M, a clean merge of main into W, reviewed in full
    at its new base. M is published and withdrawn: the full review is taken, the delta is
    not."""
    u = w.change(w.base, "U", {"work": "never-covered-u"})
    work = w.change(u, "W", {"more": "never-covered-w"})
    w.review(work, start=u)
    later = w.on_main({"later": "never-covered-later"})
    m = w.clean(work, later, "merge main")
    w.review(m)
    w.mark("delta-from-unreviewed", "delta-from-unreviewed-under-merge")
    w.publish(m)
    w.withdraw(m)


def dangling_own(w, again=False):
    """Section 1, Withdrawn (b), a delta from a commit that is not covered stays
    (withdraw-takes-decision.md, section 6, point 1): H on U on L, read as a delta from U's
    tree (U is never reviewed) and in full. H is published and withdrawn: the full review is
    taken, the delta is not. With `again`, U is reviewed in full and H2, H's tree on U, is
    published on that review and the old delta: no withdrawn verdict rested on it."""
    u = w.change(w.base, "U", {"work": "dangling-u"})
    h = w.change(u, "H", {"more": "dangling-h"})
    w.review(h, start=u)
    w.review(h)
    w.mark("delta-from-unreviewed")
    w.publish(h)
    w.withdraw(h)
    if again:
        w.mark("unreviewed-reviewed-later")
        w.review(u)
        w.publish(commit(w.dev, "H2", tree(w.dev, h), u))


def loop_in_course(w, start=False):
    """Section 1, Withdrawn (b), a chain may pass a tree twice (withdraw-takes-decision.md,
    corner 1): A on L reviewed in full (r0); Q on A, a delta continuing r0 (x); A2 on Q
    with A's own tree again, a delta continuing x (y, the reviewed exact revert); H on A2,
    a delta continuing y, or with `start` from A2's tree. H is published and withdrawn:
    every link of the loop is taken, r0, x, y and H's delta."""
    a = w.change(w.base, "A", {"work": "loop-a"})
    r0 = w.review(a)
    q = w.change(a, "Q", {"tmp": "loop-q"})
    x = w.review(q, after=r0)
    a2 = commit(w.dev, "A2", tree(w.dev, a), q)
    y = w.review(a2, after=x)
    h = w.change(a2, "H", {"more": "loop-h"})
    if start:
        w.review(h, start=a2)
    else:
        w.review(h, after=y)
    w.mark("reviewed-revert", *(["reviewed-revert-then-from"] if start else []))
    w.publish(h)
    w.withdraw(h)


def twice_under(w, shift=0, after=None, again=False):
    """Section 1, Withdrawn (b), what is taken depends on no order of receipt ids
    (withdraw-takes-decision.md, section 2): `shift` unrelated reviews first move every later
    id; A on L reviewed in full twice; H on A read as a delta from A's tree, or continuing
    the review `after` names. H is published and withdrawn: both reviews of A and the delta
    are taken, and A is refused. With `again`, FIX on H read as a delta from A's tree is
    refused too."""
    for number in range(shift):
        w.review(w.change(w.base, f"side{number}", {f"side{number}": f"twice-side-{number}"}))
    a = w.change(w.base, "A", {"work": "twice-a"})
    twice = [w.review(a), w.review(a)]
    h = w.change(a, "H", {"more": "twice-h"})
    if after is None:
        w.review(h, start=a)
    else:
        w.review(h, after=twice[after])
    w.mark("reviewed-twice-under")
    w.publish(h)
    w.withdraw(h)
    w.publish(a)
    if again:
        fix = w.change(h, "FIX", {"fix": "twice-fix"})
        w.review(fix, start=a)
        w.publish(fix)


def twice_under_merge(w):
    """Section 1, Withdrawn (b), rule 2 (withdraw-takes-decision.md): A on L reviewed in
    full twice; M, a clean merge of main into A, published and withdrawn: each review of A
    is a way M is covered by its first parent, so both are taken, and A is refused."""
    a = w.change(w.base, "A", {"work": "twice-merge-a"})
    w.review(a)
    w.review(a)
    m = w.clean(a, w.on_main({"later": "twice-merge-later"}), "merge main")
    w.publish(m)
    w.withdraw(m)
    w.publish(a)


def stands_apart(w):
    """Section 1, Withdrawn (b), it takes nothing else (withdraw-takes-decision.md, section
    5): A on L reviewed in full and published; H on A reviewed in full only. `withdraw H`
    takes H's review alone: no way of H uses A's, and A stays green."""
    a = w.change(w.base, "A", {"work": "apart-a"})
    w.review(a)
    w.publish(a)
    h = w.change(a, "H", {"more": "apart-h"})
    w.review(h)
    w.mark("stands-apart")
    w.publish(h)
    w.withdraw(h)


def full_and_from_merge(w):
    """Section 1, Withdrawn (b), the ways of rule 1 from a commit under it where rule 1 from
    the base holds too (withdraw-takes-decision.md, `ways-first-rule-only`): W on L reviewed
    in full (rw); M, a clean merge of main into W, covered at main by rule 2; H on M read in
    full at main (rH) and as a delta from M's tree (dH). H is published and withdrawn: rH,
    and dH with rw (M's way), are taken, and M is refused afterwards."""
    work = w.change(w.base, "W", {"work": "full-merge-w"})
    w.review(work)
    m = w.clean(work, w.on_main({"later": "full-merge-later"}), "merge main")
    h = w.change(m, "H", {"more": "full-merge-h"})
    w.review(h)
    w.review(h, start=m)
    w.mark("full-and-from-merge")
    w.publish(h)
    w.withdraw(h)
    w.publish(m)


# The read of 6292351: a withdrawal after a merge back moved the head's base, and the
# rules changing under a success; and the ruling on efc8ff3's open point, a success naming
# a base not under its open head. Fixed cases here; the generator builds every variant.
NINTH_PASS = {
    "moved-withdraw": lambda w: moved_withdraw(w, True, True),
    "moved-withdraw-unpublished": lambda w: moved_withdraw(w, False, True),
    "open-head-moved": lambda w: moved_withdraw(w, True, False, True),
    "probe-governance-lost": lambda w: governance_lost(w, "no-queue"),
    "governance-lost-always": lambda w: governance_lost(w, "always"),
    "open-head-foreign-base": lambda w: foreign_base(w, False),
    "open-head-foreign-base-absent": lambda w: foreign_base(w, True),
    "delta-moved": lambda w: delta_moved(w, False),
    "delta-moved-then-g": lambda w: delta_moved(w, True),
    "older-success": lambda w: older_success(w, False),
    "older-success-off-history": lambda w: older_success(w, True),
    "open-head-moved-no-url": lambda w: moved_withdraw(w, True, False, True, nourl=True),
    # Exercise selection before the first failure too. After it, final
    # precedence correctly makes the choice of base immaterial.
    "cut-moved-contest": lambda w: moved_withdraw(w, True, False, True, cut=True, nourl=True,
                                                  names=None, window="failure"),
}
# The read of 2ad6d9e: fixed cases that pin a judgment the range need not draw.
FIX2_PASS = {
    "landed-duplicate": landed_duplicate,
    "several-bases-withdraw": several_withdraw,
    "old-base-named": old_base_named,
}
# The read of bfca75d: where a course can start, a course taken whole, and an open head
# with two successes that name two bases (drawn too).
# The read of dd87f70: fixed cases (not drawn).
FIX4_PASS = {
    "rd4-two-contests": two_contests,
    "rd4-kept-then-publish": kept_then_publish,
    "rd4-second-withdraw-stale": second_withdraw,
    "rd4-after-list-A": lambda w: moved_withdraw(w, True, False, True, cut=True,
                                                 names="now", window="list"),
    "rd4-after-list-L": lambda w: moved_withdraw(w, True, False, True, cut=True,
                                                 names="start", window="list"),
    "rd4-in-window-A": lambda w: moved_withdraw(w, True, False, True, cut=True,
                                                names="now", window="post"),
    "rd4-in-window-L": lambda w: moved_withdraw(w, True, False, True, cut=True,
                                                names="start", window="post"),
    "rd4-two-deltas": two_deltas,
    "rd4-two-deltas-stacked": two_deltas_stacked,
    "rd4-stray-publish-only": lambda w: publish_across_merge(w, True),
    "rd4-nostray-publish-only": lambda w: publish_across_merge(w, False),
    "rd4-twins-under-merge": twins_under_merge,
    "rd4-twin-integrations": twin_integrations,
    "rd4-twins-under-course-from-above": twins_under_course_from_above,
    "rd4-reviewed-twice-under": reviewed_twice_under,
    "rd4-under-kept-cover": under_kept_cover,
    "rd4-under-marked-earlier": under_marked_earlier,
}
# The read of 01973fa: a post after the call's last read of a head (F2), not drawn.
FIX5_PASS = {
    "rd5-kept-race-uncut": lambda w: kept_race(w, False),
    "rd5-kept-race": lambda w: kept_race(w, True),
    "rd5-after-readback-uncut": lambda w: after_readback(w, False),
    "rd5-after-readback": lambda w: after_readback(w, True),
}
# withdraw-takes-decision.md and the read of 01973fa (R1, S1): every review of every way.
FIX6_PASS = {
    "rd5-squash-from": squash_from,
    "rd5-squash-from-twin": lambda w: squash_from(w, twin=True),
    "rd5-squash-from-twin-stacked": lambda w: squash_from(w, twin=True, stacked=True),
    "rd5-squash-again": lambda w: squash_from(w, again=True),
    "rd5-twins-pointer-0": lambda w: twins_pointer(w, 0),
    "rd5-twins-pointer-1": lambda w: twins_pointer(w, 1),
    "rd5-twins-pointer-0-again": lambda w: twins_pointer(w, 0, True),
    "rd5-twins-pointer-1-again": lambda w: twins_pointer(w, 1, True),
    "dz-never-covered-under-merge": never_covered_under_merge,
    "dz-dangling-own": dangling_own,
    "dz-dangling-own-again": lambda w: dangling_own(w, True),
    "dz-loop-in-course": loop_in_course,
    "dz-loop-in-course-from": lambda w: loop_in_course(w, True),
    **{f"dz-twice-under-shift{shift}": lambda w, shift=shift: twice_under(w, shift)
       for shift in range(4)},
    **{f"dz-twice-under-shift{shift}-after{after}":
       lambda w, shift=shift, after=after: twice_under(w, shift, after)
       for shift in range(2) for after in range(2)},
    "dz-twice-under-fix": lambda w: twice_under(w, again=True),
    "dz-twice-under-merge": twice_under_merge,
    "dz-stands-apart": stands_apart,
    "dz-full-and-from-merge": full_and_from_merge,
    "reread-link-cut-then-publish": lambda w: reread_link_withdrawn(w, then_publish=True),
}
FIX3_PASS = {
    "rd3-contest-names-A": lambda w: moved_withdraw(w, True, False, True, cut=True,
                                                    names="now", window="failure"),
    "rd3-contest-names-L": lambda w: moved_withdraw(w, True, False, True, cut=True,
                                                    names="start", window="failure"),
    "rd3-stray-delta": lambda w: stray_delta(w, False),
    "rd3-stray-delta-first": lambda w: stray_delta(w, True),
    "rd3-delta-across-merge": delta_across_merge,
    "rd3-revert-in-course": revert_in_course,
    "rd3-two-named-bases": two_named_bases,
}
# stopped-withdrawal-decision.md, sections 2 and 5: a withdrawal whose clone or server leaves
# a question unanswered stops and holds every review of the clone until a whole call of the
# same commit completes it, and a hold is never silent. Each world cuts a clone (its history
# shallow at a main commit, an object taken out, a commit not fetched) or the server, and
# restores it. ISOLATED is run.isolate's one date; dated worlds date each commit after it.
ISOLATED = 981_173_106


def clock(w, dated):
    """`at()`: what is made inside it dated one second after the last `at()`, in order; or,
    not `dated`, at run.isolate's one date (git's walks then read past a clone's edge)."""
    seconds = iter(range(1, 1000))

    def at():
        return w.dated(f"@{ISOLATED + next(seconds)} +0000") if dated else nullcontext()

    return at


def shallow_world(w, *, dated=True, twin=False, sibling=False, under=False):
    """The builder's shallow world (`ShallowCloneTest`) and the decision's G: W on S1 read
    in full; main moves to S2; A is the clean merge of S2 into W; H on A is read as a delta
    from A's tree and in full (`twin`: twice in full), and published; G, H's tree committed
    again on A, published and open. `sibling`: X on S2, apart from H, read in full and
    published; `under`: A published too. Then the clone is cut at S1. Returns the commits
    by name and the clock."""
    at = clock(w, dated)
    c = {}
    with at():
        c["S1"] = w.on_main({"first": "mo-first"}, "S1")
    with at():
        c["W"] = w.change(c["S1"], "W", {"work": "mo-w"})
    w.review(c["W"])
    with at():
        c["S2"] = w.on_main({"second": "mo-second"}, "S2")
    with at():
        c["A"] = w.clean(c["W"], c["S2"], "A")
    if under:
        w.publish(c["A"])
    with at():
        c["H"] = w.change(c["A"], "H", {"more": "mo-h"})
    w.review(c["H"], start=c["A"])
    w.review(c["H"])
    if twin:
        w.review(c["H"])
    w.publish(c["H"])
    with at():
        c["G"] = commit(w.dev, "G", tree(w.dev, c["H"]), c["A"])
    w.publish(c["G"])
    if sibling:
        with at():
            c["X"] = w.change(c["S2"], "X", {"apart": "mo-x"})
        w.review(c["X"])
        w.publish(c["X"])
    for name in ("H", "G", "X", "A"):
        if name in c:
            git(w.dev, "update-ref", f"refs/heads/mo-{name.lower()}", c[name])
    w.mark("dated-in-order" if dated else "one-date")
    w.cut_history(w.dev, c["S1"])
    return c, at


def shallow_then_whole(w, dated):
    """The decision's `mo-shallow-then-whole` (dated) and `mo-nothing-judged` (one date):
    `withdraw H` in the cut clone stops, twice, each leaving the one hold; the history comes
    back; a whole withdrawal of another commit (X) leaves H's hold; H2 (H's tree on A again)
    and W2 (W's tree on S1 again) are published while it stands, then `withdraw H` completes
    it and both are published again."""
    c, at = shallow_world(w, dated=dated, sibling=True)
    w.withdraw(c["H"])
    w.withdraw(c["H"])
    w.restore_history(w.dev)
    w.withdraw(c["X"])
    with at():
        h2 = commit(w.dev, "H2", tree(w.dev, c["H"]), c["A"])
    with at():
        w2 = commit(w.dev, "W2", tree(w.dev, c["W"]), c["S1"])
    w.publish(h2)
    w.publish(w2)
    w.withdraw(c["H"])
    w.publish(h2, pull=False)
    w.publish(w2, pull=False)


def sibling_released(w):
    """The decision's `mo-sibling-released`: X, a green head apart from H whose cover is a
    review the hold lists, gets `pending` from the stopped `withdraw H`; once the history is
    back and `withdraw H` completes, one `publish X` makes it green again."""
    c, _ = shallow_world(w, sibling=True)
    w.withdraw(c["H"])
    w.restore_history(w.dev)
    w.withdraw(c["H"])
    w.publish(c["X"], pull=False)


def sibling_taken(w):
    """The decision's `mo-sibling-taken`: A, the merge under H, green before the cut, cannot
    be walked by the stopped `withdraw H`: `pending`; once it completes, A needs a withdrawn
    review and `publish A` answers `withdrawn`."""
    c, _ = shallow_world(w, under=True)
    w.withdraw(c["H"])
    w.restore_history(w.dev)
    w.withdraw(c["H"])
    w.publish(c["A"], pull=False)


def cut_held(w, whole, publish_between):
    """The decision's `mo-cut`: the kill class on a `withdraw` that writes a hold (H read
    twice in full, so that the stopped call marks two) or, `whole`, on the call that
    completes it once the history is back: killed before each of its writes (after the
    hold, between two marks, after the last mark before the hold is removed). Run again, it
    ends as the uncut call; `publish_between`: H2 is published after the kill and before
    the rerun."""
    c, at = shallow_world(w, twin=True)
    if whole:
        w.withdraw(c["H"])
        w.restore_history(w.dev)
    with at():
        h2 = commit(w.dev, "H2", tree(w.dev, c["H"]), c["A"])

    def again():
        w.publish(h2)
        return w.withdraw(c["H"])

    w.attempt("withdraw", lambda: w.withdraw(c["H"]), after=again if publish_between else None)


def not_fetched(w):
    """The decision's `mo-not-fetched`: X, A's tree committed on L in another clone and
    pushed, is withdrawn from the clone that read A and has not fetched X: a hold. A2 (A's
    tree on L again) is held; `git fetch origin X`, the cure's fetch, and `withdraw X`
    completes it, taking A's review. From a clone that holds no review the same call
    answers `withdrawn` and writes no hold."""
    a = w.change(w.base, "A", {"topic": "mo-nf-a"})
    w.review(a)
    w.publish(a)
    other = w.clone()
    x = commit(other, "X", tree(other, a), w.base)
    w.send(x, other)
    w.server.add_pull(x)
    w.mark("withdraw-commit-not-fetched")
    w.withdraw(x)
    a2 = commit(w.dev, "A2", tree(w.dev, a), w.base)
    w.publish(a2)
    git(w.dev, "fetch", "-q", "origin", x)
    w.withdraw(x)
    w.publish(a2, pull=False)
    w.withdraw(x, repo=w.clone())


def doc_commit(w, parent, subject, rows, *, repo=None):
    """A commit over `parent` whose file `doc` holds `rows`, one a line."""
    repo = repo or w.dev
    files = blobs(repo, parent)
    files["doc"] = git(repo, "hash-object", "-w", "--stdin",
                       data="".join(row + "\n" for row in rows))
    oid = git(repo, "mktree", data="".join(f"100644 blob {o}\t{n}\n"
                                           for n, o in sorted(files.items())))
    return commit(repo, subject, oid, parent)


def missing_blob(w):
    """The decision's `mo-missing-blob`: W and main each change one end of the file `doc`
    S1 holds, so that the clean merge A is git's merge of their contents over S1's; H on A is
    read as a delta from A's tree and in full, and published. S1's `doc` is taken out of the
    clone: the way through A, which `publish` does not need, cannot be judged, and
    `withdraw H` stops. Put back, `withdraw H` completes it and H2 is withdrawn."""
    rows = ["one", "two", "three", "four", "five", "six"]
    pr = doc_commit(w, w.server.tip, "pr-S1", rows, repo=w.remote)
    w.advance(pr, subject="S1", repo=w.remote)
    s1 = w.track()
    work = doc_commit(w, s1, "W", ["ONE", *rows[1:]])
    w.review(work)
    pr = doc_commit(w, s1, "pr-S2", [*rows[:-1], "SIX"], repo=w.remote)
    w.advance(pr, subject="S2", repo=w.remote)
    s2 = w.track()
    a = w.clean(work, s2, "A")
    assert git(w.dev, "cat-file", "-p", f"{a}:doc").split() == ["ONE", *rows[1:-1], "SIX"]
    h = w.change(a, "H", {"more": "mo-mb-h"})
    w.review(h, start=a)
    w.review(h)
    w.publish(h)
    removed = w.remove_object(w.dev, blobs(w.dev, s1)["doc"])
    w.withdraw(h)
    h2 = commit(w.dev, "H2", tree(w.dev, h), a)
    w.publish(h2)
    w.put_back(w.dev, removed)
    w.withdraw(h)
    w.publish(h2, pull=False)


def race_held(w):
    """The decision's `mo-race`: a second session of the same person runs a stopped
    `withdraw` (of X, which this clone has not fetched) between two requests of `publish
    A2`, A2 covered by a review the hold lists. Under One call at a time in a clone it
    answers `busy` there and runs once `publish A2` has ended: the world is the uncut one,
    and A2 keeps the success that publish posted before the hold (the hold holds up open
    heads as the stopped call reads them)."""
    a = w.change(w.base, "A", {"topic": "mo-race-a"})
    w.review(a)
    w.publish(a)
    a2 = commit(w.dev, "A2", tree(w.dev, a), w.base)
    other = w.clone()
    x = commit(other, "X", tree(other, a), w.base)
    w.send(x, other)
    w.server.add_pull(x)
    w.server.identities["session"] = w.server.actor

    def session():
        with w.server.as_actor("session"):
            return w.withdraw(x)

    w.between("withdraw inside publish", lambda: w.publish(a2), session)


def server_cut(w):
    """The orchestrator's `mo-server-cut`: `withdraw A`'s read of A's statuses fails after
    its first post, so a hold stands and the answer is `unread`; `publish A2` (A's tree on L
    again) before the rerun answers `held`; the rerun completes it, and `publish A2` then
    answers `withdrawn`. G, A's tree on L published and open, is held up meanwhile."""
    a = w.change(w.base, "A", {"topic": "mo-sc-a"})
    w.review(a)
    w.publish(a)
    g = commit(w.dev, "G", tree(w.dev, a), w.base)
    w.publish(g)
    w.server.arm("statuses", 1, after_post=True)
    w.withdraw(a)
    if w.server.cut:
        raise RuntimeError("withdraw read no statuses after its first post")
    w.mark("withdraw-server-cut-after-post")
    a2 = commit(w.dev, "A2", tree(w.dev, a), w.base)
    w.publish(a2)
    answer = w.withdraw(a)
    for head in answer.get("republish") or ():
        w.publish(head, pull=False)
    w.publish(a2, pull=False)


HOLD_PASS = {
    "mo-shallow-then-whole-dated": lambda w: shallow_then_whole(w, True),
    "mo-shallow-then-whole-one-date": lambda w: shallow_then_whole(w, False),
    "mo-server-cut": server_cut,
    "mo-sibling-released": sibling_released,
    "mo-sibling-taken": sibling_taken,
    "mo-not-fetched": not_fetched,
    "mo-missing-blob": missing_blob,
    "mo-cut-stopped": lambda w: cut_held(w, False, False),
    "mo-cut-stopped-publish": lambda w: cut_held(w, False, True),
    "mo-cut-whole": lambda w: cut_held(w, True, False),
    "mo-cut-whole-publish": lambda w: cut_held(w, True, True),
    "mo-race": race_held,
}


# withdraw-takes-decision.md, section 5: the four shapes the generator draws from the tenth
# block, each with its choices drawn (the fixed cases above pin every combination named).
TENTH_DRAWN = (
    lambda w: twins_pointer(w, w.rand.randrange(2), w.rand.random() < 0.5),
    lambda w: (dangling_own(w, w.rand.random() < 0.5) if w.rand.random() < 0.5
               else never_covered_under_merge(w)),
    lambda w: squash_from(w, w.rand.random() < 0.5, w.rand.random() < 0.5,
                          w.rand.random() < 0.5),
    lambda w: loop_in_course(w, w.rand.random() < 0.5),
)
# The rules changing under a success: these draw the repository's rules of their own; the
# ninth family's other histories are about what a success names, in a governed repository.
RULES_LOST = tuple(lambda w, kind=kind: governance_lost(w, kind)
                   for kind in ("no-queue", "always", "exempt"))
NINTH_DRAWN = (
    lambda w: moved_withdraw(w, True, True), lambda w: moved_withdraw(w, True, False),
    lambda w: moved_withdraw(w, False, True), lambda w: moved_withdraw(w, False, False),
    lambda w: moved_withdraw(w, True, False, True), lambda w: moved_withdraw(w, False, False, True),
    *RULES_LOST,
    lambda w: foreign_base(w, False), lambda w: foreign_base(w, True),
    lambda w: delta_moved(w, False), lambda w: delta_moved(w, True),
    lambda w: older_success(w, False), lambda w: older_success(w, True),
    lambda w: moved_withdraw(w, True, False, True, nourl=True),
    lambda w: moved_withdraw(w, True, False, True, cut=True),
    two_named_bases,
    # The race of Cut off, then run again, in both windows, with the success naming G's
    # merge base now after the merge back (the read of dd87f70, F1).
    lambda w: moved_withdraw(w, True, False, True, cut=True, names="now", window="failure"),
    lambda w: moved_withdraw(w, True, False, True, cut=True, names="now", window="list"),
)


def alternative_world(w, *, published):
    """G has two ways. H shares its tree, but only G can use the integration through A.
    Removing the conflict ancestor hides that second way from the clone alone."""
    s1 = w.on_main({"item": "initial"}, "S1")
    work = w.change(s1, "W", {"item": "local", "work": "work"})
    first = w.review(work)
    s2 = w.on_main({"item": "remote"}, "S2")
    proposed, conflicts = merge(w.dev, work, s2)
    assert conflicts == {"item"}
    a = commit(w.dev, "A", edit(w.dev, proposed, {"item": "resolved"}), work, s2)
    w.review(a, integration=first)
    g = w.change(a, "G", {"more": "g"})
    w.review(g, start=a)
    twin = commit(w.dev, "H", tree(w.dev, g), s2)
    w.review(twin)
    w.publish(twin)
    # Exercise the publisher itself. An open PR would be corrected by withdraw first.
    w.send(g, branch="topic")
    requests = []
    if published:
        start = len(w.server.requests)
        w.publish(g, pull=False)
        requests = [name for _, name in w.server.requests[start:]]
    removed = w.remove_object(w.dev, blobs(w.dev, s1)["item"])
    return work, g, twin, removed, requests


def unanswered_alternative(w, when):
    """Section 1, Cannot tell is `pending` (a world of the GPT rounds, kept under the
    invariant): G, a branch head with no pull request, is covered two ways, by H's full
    review (H has G's tree on S2) and by A's integration review continued by a delta to G,
    and the clone loses S1's `item` blob, the conflict ancestor A's merge needs. `withdraw
    H` marks H's review. Run before `publish G` (`before`, `held`), the clone cannot walk G
    whole while a mark stands: G green on S2 gets `pending` with the fetch, or the hold's
    where a stopped `withdraw W` holds G's reviews (`held`). The other moments ran the
    withdrawals inside `publish G` in the same clone: they answer `busy` there (One call at
    a time in a clone) and run again once it has ended, while another poster's status
    still lands inside the call (`failure`, `overlap`, `reuse`) or the server leaves a read
    unanswered (`cut`). Once the blob is back, one `publish` of G judges it whole again."""
    work, g, twin, removed, requests = alternative_world(
        w, published=when in ("before", "held", "retry")
    )

    def withdrawals():
        # The commands of this clone: H withdrawn, and with `held` a stopped `withdraw W`.
        with w.server.as_actor("other"):
            w.withdraw(twin)
            if when in ("held", "race-held"):
                # A separate stopped withdrawal lists both ways, including the hidden one.
                w.server.arm("statuses", 1, after_post=True)
                w.withdraw(work)

    def intervene():
        with w.server.as_actor("other"):
            w.withdraw(twin)
            if when == "overlap":
                def fail_before_pending():
                    with w.server.as_actor("withdrawer"):
                        w.server.put(g, "failure", "concurrent withdrawal")
                w.server.before_post = fail_before_pending
            if when == "failure":
                w.server.put(g, "failure", "concurrent withdrawal")
            if when == "reuse":
                w.server.put(g, "pending", "evidence missing, fetch and publish again")

    if when in ("before", "held"):
        withdrawals()
        if not (w.stands(w.dev) and w.blind(w.dev, g)):
            raise RuntimeError(f"alternative-{when}: G is not blind with a mark standing")
    elif when == "retry":
        w.server.hold(requests.index("statuses") + 1, intervene)
    else:
        w.server.after_post = lambda *_: intervene()
        if when == "cut":
            w.server.arm("statuses", 2, after_post=True)
    w.publish(g, pull=False)
    w.server.before_post = w.server.after_post = None
    if when not in ("before", "held"):
        withdrawals()
    w.put_back(w.dev, removed)
    if when not in ("held", "race-held"):
        w.publish(g, pull=False)


def moved_inside(w, hook, direction):
    """Section 1, Cannot tell is `pending`, where git answers differently within one call
    (the read of 0378cc0, F4 and F10). G resolves the conflict of merging S2 into W and is
    covered by W's full review continued by G's integration review, a way git's merge of W
    and S2 judges; X, a change of its own on S2, is reviewed and published. `withdraw X`
    marks X's review and judges G with that mark standing, while S1's `item`, the blob that
    merge needs, comes back into the clone (`back`) or goes out of it (`out`) before one of
    the call's git merges (`hook` merge-tree) or of its requests (`request`)
    (`World.move_inside`). Whichever walk of G git answers whole decides: a way with no
    review marked or held shows G, whatever an earlier walk of the call met; where none is
    answered whole, G cannot be told and is held up. G needs no review X's withdrawal
    takes, so it is never failed."""
    s1 = w.on_main({"item": "initial"}, "S1")
    work = w.change(s1, "W", {"item": "local", "work": "work"})
    first = w.review(work)
    s2 = w.on_main({"item": "remote"}, "S2")
    proposed, conflicts = merge(w.dev, work, s2)
    assert conflicts == {"item"}
    g = commit(w.dev, "G", edit(w.dev, proposed, {"item": "resolved"}), work, s2)
    w.review(g, integration=first)
    w.publish(g)
    x = w.change(s2, "X", {"x": "x"})
    w.review(x)
    w.publish(x)
    removed = w.remove_object(w.dev, blobs(w.dev, s1)["item"])
    w.move_inside(w.dev, removed, hook, direction)
    w.withdraw(x)


def hold_released(w):
    """Section 1, Held (iii) (the read of 0378cc0, F3): Y, a change on S2 of another clone,
    read and published there, is fetched into the cut clone, which holds no review of it.
    The stopped `withdraw H` cannot tell Y and gives it its hold's `pending`. Once the
    history is back, the whole `withdraw H` cannot judge Y (none of its reviews covers it,
    none is withdrawn), and replaces that `pending` with one that says the withdrawal is
    complete and lists Y in `released`; one `publish Y` where it was published makes it
    green again."""
    c, _ = shallow_world(w)
    reader = w.clone()
    y = w.change(c["S2"], "Y", {"apart": "mo-y"}, repo=reader)
    w.review(y, repo=reader)
    w.publish(y, repo=reader)
    git(w.dev, "fetch", "-q", "origin", "refs/world/" + y)
    w.withdraw(c["H"])
    if w.server.newest(y).get("state") != "pending":
        raise RuntimeError("hold-released: the stopped withdraw H gave Y no pending")
    w.restore_history(w.dev)
    w.withdraw(c["H"])
    w.publish(y, repo=reader, pull=False)


def hold_held_on(w):
    """Section 1, Held (iii) (the read of 0378cc0, F12): X, a green head apart from H
    covered by its own review, gets `pending` from the stopped `withdraw H`'s hold; a
    stopped `withdraw W` writes a second hold, which lists X's review too. Once the
    history is back, the whole `withdraw H` ends its hold while W's stands and holds X
    up: X gets W's hold's `pending`, never one that names H's finished withdrawal, and is
    not released. The whole `withdraw W` then lists X to publish again."""
    c, _ = shallow_world(w, sibling=True)
    w.withdraw(c["H"])
    w.withdraw(c["W"])
    w.restore_history(w.dev)
    w.withdraw(c["H"])
    w.withdraw(c["W"])
    w.publish(c["X"], pull=False)


def hold_ends_untold(w, missing):
    """Section 1, Held (iii) and Cannot tell (INTERFACE e72, e73; the builder's
    `test_recovery_after_missing_head_or_shallow_parent`): G, on Q and O, read and published;
    a `withdraw U` the server stops at its first read of statuses writes U's hold and gives
    G its `pending`. Then G (`head`) or Q (`parent`) is taken out of the clone, and the
    whole `withdraw U` ends its hold: it cannot tell G (U's hold stood as it read the
    clone), so G gets the fetch's `pending` and is listed in `pending`, never released. Put
    back, `withdraw U` again lists G to publish again, and one `publish G` makes it green."""
    q = w.change(w.base, "Q", {"q": "q"})
    o = w.change(q, "O", {"o": "o"})
    g = w.change(o, "G", {"g": "g"})
    w.review(g)
    w.publish(g)
    u = w.change(w.base, "U", {"u": "u"})
    w.send(u)
    w.server.arm("statuses", 1)
    w.withdraw(u)
    if w.server.newest(g).get("state") != "pending":
        raise RuntimeError("hold-ends-untold: the stopped withdraw U gave G no pending")
    removed = w.remove_object(w.dev, g if missing == "head" else q)
    w.withdraw(u)
    w.put_back(w.dev, removed)
    w.withdraw(u)
    w.publish(g, pull=False)


def held_asks(w):
    """Section 1, An answer keeps its stop (the read of 0378cc0, F9): G, the resolution of a
    conflict merge of S2 into W, has H's tree; H, on S2, is read in full and published. A
    stopped `withdraw H` (the server cut after its first post, as in `mo-server-cut`) holds
    H's review. W is then read in full and G as an integration of W's review, so no hold
    lists them. With S1's `item`, the blob git's merge of W and S2 needs, taken out of the
    clone, the walk with the hold sees G by neither way and meets an object the clone
    lacks; the walk with the hold lifted covers G by H's review: `publish G` answers `held`
    and names that question. Put back, the rerun of `withdraw H` completes, and G is
    published on its integration."""
    s1 = w.on_main({"item": "initial"}, "S1")
    work = w.change(s1, "W", {"item": "local", "work": "work"})
    s2 = w.on_main({"item": "remote"}, "S2")
    proposed, conflicts = merge(w.dev, work, s2)
    assert conflicts == {"item"}
    g = commit(w.dev, "G", edit(w.dev, proposed, {"item": "resolved"}), work, s2)
    twin = commit(w.dev, "H", tree(w.dev, g), s2)
    w.review(twin)
    w.publish(twin)
    w.server.arm("statuses", 1, after_post=True)
    w.withdraw(twin)
    if not w.stands(w.dev):
        raise RuntimeError("held-asks: the stopped withdraw H left no hold")
    first = w.review(work)
    w.review(g, integration=first)
    w.send(g, branch="topic")
    removed = w.remove_object(w.dev, blobs(w.dev, s1)["item"])
    w.publish(g, pull=False)
    w.put_back(w.dev, removed)
    answer = w.withdraw(twin)
    for head in answer.get("republish") or ():
        w.publish(head, pull=False)
    w.publish(g, pull=False)


FIX7_PASS = {"hold-released": hold_released, "hold-held-on": hold_held_on,
             "held-asks": held_asks,
             **{f"hold-ends-untold-{missing}": (
                 lambda w, missing=missing: hold_ends_untold(w, missing))
                for missing in ("head", "parent")}}


def conflict_resolved(w):
    """G, the resolution of a conflict merge of B into W, covered here only by rule 3: W's
    full review and G's integration review of it. Returns S (whose `item` git's merge of
    W and B needs), W, B and G."""
    s = w.on_main({"item": "old"}, "S")
    work = w.change(s, "W", {"item": "ours"})
    review = w.review(work)
    base = w.on_main({"item": "theirs"}, "B")
    proposed, conflicts = merge(w.dev, work, base)
    assert conflicts == {"item"}
    g = commit(w.dev, "G", edit(w.dev, proposed, {"item": "resolved"}), work, base)
    w.review(g, integration=review)
    return s, work, base, g


def stopped_by_server(w, subject, parent, changes):
    """An unrelated commit, sent, whose `withdraw` the server stops after its first post:
    its hold stands in the clone."""
    c = w.change(parent, subject, changes)
    w.send(c)
    w.server.arm("statuses", 1, after_post=True)
    w.withdraw(c)
    if not w.holds(w.dev).get(c):
        raise RuntimeError(f"the stopped withdraw {subject} left no hold")
    return c


def green_after_own_hold(w):
    """Section 1, Cannot tell is `pending`, as the call leaves the clone (the read of
    65a2f3b, F3; the reader's `green_after_own_hold.py`): G is covered only by rule 3; a
    stopped `withdraw U` leaves the clone's one hold; another poster puts a `success` the
    gate can take on G; one blob git's merge needs is taken out. The whole `withdraw U`
    marks nothing and ends its hold: nothing stands as it leaves the clone, so G keeps
    its `success`, and the answer names the merge it could not walk."""
    s, _work, base, g = conflict_resolved(w)
    w.send(g, branch="topic")
    w.server.add_pull(g)
    u = stopped_by_server(w, "U", base, {"other": "unrelated"})
    one = git(w.remote, "merge-base", w.server.tip, g).strip()
    w.server.put(g, "success", "published elsewhere",
                 f"https://github.com/{w.server.full_name()}/compare/{one}...{g}")
    removed = w.remove_object(w.dev, blobs(w.dev, s)["item"])
    w.withdraw(u)
    w.put_back(w.dev, removed)
    w.publish(g, pull=False)


def cross_clone_release(w):
    """Section 1, Held (iii) and (iv) (the read of 65a2f3b, F1; the reader's
    `cross_clone_release.py`): dev's stopped `withdraw U` puts its hold's `pending` on G.
    A second clone, which holds a review of its own and never held a hold of U, runs
    `withdraw U` whole: it releases nothing, since the hold that put G's `pending` is not
    its own, whatever the description says. `publish G` in dev answers `held`; dev's whole
    `withdraw U` releases G, and dev publishes it again."""
    g = w.change(w.base, "G", {"g": "gee"})
    w.review(g)
    w.publish(g)
    other = w.clone()
    k = w.change(w.base, "K", {"k": "kay"}, repo=other)
    w.review(k, repo=other)
    u = stopped_by_server(w, "U", w.base, {"u": "you"})
    for oid in (u, g):
        git(other, "fetch", "-q", "origin", oid)
    w.withdraw(u, repo=other)
    w.publish(g, pull=False)
    w.withdraw(u)
    w.publish(g, pull=False)


def released_other_hold_blind(w):
    """Section 1, Held (iii)'s order (the read of 65a2f3b, F4, as e77 has it; the reader's
    `released_other_hold_blind.py`): G, covered only by rule 3, published; stopped
    `withdraw U` and `withdraw X` leave two holds, X's listing every review here; one blob
    git's merge needs is taken out. The whole `withdraw U` cannot tell G while X's hold
    stands: G gets X's `pending`, listed in `pending`, never the fetch's, so X's whole call
    judges it next. Put back, the whole `withdraw X`, then `publish G`."""
    s, _work, base, g = conflict_resolved(w)
    w.publish(g)
    u = stopped_by_server(w, "U", base, {"other": "unrelated"})
    x = stopped_by_server(w, "X", base, {"third": "elsewhere"})
    removed = w.remove_object(w.dev, blobs(w.dev, s)["item"])
    w.withdraw(u)
    w.put_back(w.dev, removed)
    w.withdraw(x)
    w.publish(g, pull=False)


def both_clones_hold(w):
    """Section 1, Held (iii) and (iv) (the read of 77dceb4, finding 1; the reader's probe D,
    `both_clones_hold.py`): dev's stopped `withdraw U` puts its hold's `pending` on G. A
    second clone, holding a review of its own, stops on `withdraw U` too and holds U
    itself. Its whole `withdraw U` finds its own hold of U as it read the clone, yet G's
    `pending` names dev's hold's id, not its own: it leaves G alone. `publish G` in dev
    answers `held`; dev's whole `withdraw U` releases G, and dev publishes it again."""
    g = w.change(w.base, "G", {"g": "gee"})
    w.review(g)
    w.publish(g)
    other = w.clone()
    k = w.change(w.base, "K", {"k": "kay"}, repo=other)
    w.review(k, repo=other)
    u = stopped_by_server(w, "U", w.base, {"u": "you"})
    for oid in (u, g):
        git(other, "fetch", "-q", "origin", oid)
    w.server.arm("statuses", 1, after_post=True)
    w.withdraw(u, repo=other)
    if not w.holds(other).get(u):
        raise RuntimeError("both-clones-hold: the second clone's stopped withdraw U left no hold")
    w.withdraw(u, repo=other)
    w.publish(g, pull=False)
    w.withdraw(u)
    w.publish(g, pull=False)


FIX8_PASS = {"green-after-own-hold": green_after_own_hold,
             "both-clones-hold": both_clones_hold,
             "cross-clone-release": cross_clone_release,
             "released-other-hold-blind": released_other_hold_blind}


def copy_clone_hold(w, *, other_machine=False):
    """Section 1, Held (iii), and section 4's hold URL (the read of 3677fe0, finding 1; the
    reader's probe F, `copied_clone_hold.py`): dev's stopped `withdraw U` puts its hold's
    `pending` on G, which dev's review covers. The clone is copied with its hold file, the
    hold's `id` included (*Made*: an ordinary move of the world), to another path, or to
    the same path on another machine. The copy is not the hold's origin (INTERFACE e83): its
    `withdraw U` stops, `incomplete` with the cure naming dev's place, ends no hold and
    leaves G alone. Back in dev, `publish G` answers `held`, and dev's own whole
    `withdraw U` judges G."""
    g = w.change(w.base, "G", {"g": "gee"})
    w.review(g)
    w.publish(g)
    u = stopped_by_server(w, "U", w.base, {"u": "you"})
    held = w.hold_ids(w.holds(w.dev))
    if other_machine:
        # The original disk stays unchanged while the copy occupies the very same path.
        original = w.root / "original"
        w.dev.rename(original)
        copy = shutil.copytree(original, w.dev, symlinks=True)
        old_machine = w.machines[copy]
        w.machines[copy] = "laptop"
        w.mark("copy-machine")
    else:
        copy = w.register(shutil.copytree(w.dev, w.root / "duplicate", symlinks=True))
        w.mark("copy-clone")
    if w.hold_ids(w.holds(copy)) != held:
        raise RuntimeError("copy-clone-hold: the copy does not carry dev's hold and its id")
    w.withdraw(u, repo=copy)
    if other_machine:
        copy.rename(w.root / "laptop-disk")
        original.rename(w.dev)
        w.machines[w.dev] = old_machine
    w.publish(g, pull=False)
    w.withdraw(u)
    w.publish(g, pull=False)


FIX10_PASS = {"copy-clone-hold": copy_clone_hold,
              "copy-machine-hold": lambda w: copy_clone_hold(w, other_machine=True)}


def second_label_hold(w):
    """Section 1, Held (iii), at the hold's origin (the routes read of a7ca8af, W4): dev
    reviews H and publishes it, then H2 as a delta on H's review. dev's `withdraw H` is
    stopped by the server: its hold, written on `desktop`, puts its `pending` on H2. The
    same directory is then used under a second machine label: its `withdraw H` believes
    none of the reviews and is not at the hold's origin, so it stops, `incomplete` with
    the cure naming the origin, and the hold stands. Back on `desktop`, `publish H2`
    answers `held`, never `published`; dev's whole `withdraw H` marks, fails H2 and ends
    the hold."""
    h = w.change(w.base, "H", {"h": "aitch"})
    first = w.review(h)
    w.publish(h)
    h2 = w.change(h, "H2", {"later": "later"})
    w.review(h2, after=first)
    w.publish(h2)
    w.server.arm("statuses", 1, after_post=True)
    w.withdraw(h)
    if not w.holds(w.dev).get(h):
        raise RuntimeError("second-label-hold: the stopped withdraw H left no hold")
    label = w.machines[w.dev]
    w.machines[w.dev] = "laptop"
    w.mark("copy-machine")
    w.withdraw(h)
    w.machines[w.dev] = label
    w.publish(h2, pull=False)
    w.withdraw(h)
    w.publish(h2, pull=False)


def moved_clone_hold(w):
    """Section 1, Held (iii), at the hold's origin (the routes read of a7ca8af, row 4): dev's
    stopped `withdraw U` puts its hold's `pending` on G. The clone is moved while the hold
    stands: from its new path the reviews are not this clone's and the hold's origin is
    not its place, so `withdraw U` there stops, `incomplete` with the cure naming the old
    path, and ends no hold. Moved back, `publish G` answers `held`, and dev's whole
    `withdraw U` judges G."""
    g = w.change(w.base, "G", {"g": "gee"})
    w.review(g)
    w.publish(g)
    u = stopped_by_server(w, "U", w.base, {"u": "you"})
    moved = w.root / "moved"
    w.dev.rename(moved)
    w.register(moved, machine=w.machines[w.dev])
    w.withdraw(u, repo=moved)
    moved.rename(w.dev)
    w.publish(g, pull=False)
    w.withdraw(u)
    w.publish(g, pull=False)


FIX11_PASS = {"second-label-hold": second_label_hold, "moved-clone-hold": moved_clone_hold}


OBJECTS_PASS = {f"objects-{where}-{direction}": (
    lambda w, hook=hook, direction=direction: moved_inside(w, hook, direction))
    for where, hook in (("git", "merge-tree"), ("request", "request"))
    for direction in ("back", "out")}


CASES = {
    **{"alternative-" + when: (lambda w, when=when: unanswered_alternative(w, when))
       for when in ("before", "held", "retry", "race", "race-held", "cut", "failure", "overlap", "reuse")},
    "found-after-ready": found_after_ready,
    "found-after-ready-same": lambda w: found_after_ready(w, "same"),
    "found-after-ready-merge": lambda w: found_after_ready(w, "merge"),
    "found-by-a-delta": found_by_a_delta,
    "found-by-a-delta-rebased": lambda w: found_by_a_delta(w, "rebase"),
    "found-by-a-delta-merged-before": lambda w: found_by_a_delta(w, "merged-before"), "found-twice": found_twice,
    "A": linear, "B": own_squash, "intbase": shallow_integration, "legacy": legacy,
    "move": movement, "movedirect": lambda w: movement(w, True), "multi": multi,
    "partial": partial, "shallow": shallow, "shallowint": shallow_integration,
    "withdraw": withdraw, "read-A": linear, "read-B": own_squash, "read-C": compact,
    "copy-review": lambda w: retract(w, "other-clone"),
    "clone-driver": lambda w: conflict(w, driver=True),
    **ADDITIONS, **THIRD_PASS, **FOURTH_PASS, **FIFTH_PASS, **SIXTH_PASS, **SEVENTH_PASS,
    **EIGHTH_PASS, **NINTH_PASS, **FIX2_PASS, **FIX3_PASS, **FIX4_PASS, **FIX5_PASS,
    **FIX6_PASS, **HOLD_PASS, **OBJECTS_PASS, **FIX7_PASS, **FIX8_PASS, **FIX10_PASS,
    **FIX11_PASS,
    "shallow-side": lambda w: shallow_side(w, False),
    "shallow-side-whole": lambda w: shallow_side(w, True),
}

# The fixed cases whose behaviour the system decides, one for each way it can: the file
# system (real paths, symbolic links, worktree and bare layouts, a checkout's files, a
# file written at a kill), the machine's identity, and each kind of answer the runner's own
# git gives from what a clone holds (a shallow boundary and its dates, a partial clone, an
# object taken out) or from the user's configuration. Where TDD_WORKFLOW_SYSTEM_ONLY=1
# (the macOS unit job, tests/logic_only.py) the unit run judges these alone; Linux judges
# every case, and the range and the mutations run there too. A second case of a kind
# already here proves the same on every system: it runs on Linux. The lock's flock on a
# directory is held on every system by test_verify_lock.py. Each with why the system
# decides it.
SYSTEM = {
    "alternative-before": "a clone's loose object taken out: what its git walks and merges "
                          "without it",
    "partial": "a partial clone: which objects the clone's git holds and fetches lazily",
    "shallow": "a shallow clone: the boundary the clone's own git keeps",
    "shallowint": "a shallow clone's own merge for an integration review",
    "shallow-side": "a shallow clone deepened by date: the boundary by commit dates",
    # stopped-withdrawal-decision.md: whether a withdrawal stops is what the clone's own
    # git answers from the objects it holds, and its walks read past an edge by date.
    "mo-shallow-then-whole-one-date": "a clone made shallow and whole again, with one commit "
                                      "date: git's walk reads past the edge",
    "copy-review": "a receipt copied into another clone: the place by the clone's real path",
    "copy-machine": "the same paths read on another machine: the machine's identity",
    "lane-withdraw": "the main checkout and a linked worktree: one place by its common git dir",
    "lane-copies": "a worktree's bookkeeping copied with its clone: paths the copy still names",
    "symlink-place": "symbolic links to a clone and to its worktree: real paths resolved",
    "bare-place": "a bare clone, its worktree and a git directory passed as the clone",
    "user-driver": "a merge driver in the user's global git configuration, beside the "
                   "runner's own",
    "cure-dirty-checkout": "a changed and an untracked file in the checkout: the file system "
                           "as git status reads it",
    "mo-cut-stopped": "a process killed at a file write: the file system's link and unlink",
}
assert set(SYSTEM) <= set(CASES), sorted(set(SYSTEM) - set(CASES))
