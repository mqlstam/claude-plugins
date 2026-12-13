"""Named Git histories. L is the common empty root created by World."""

import os
import shutil

from server import blobs, git, merge, tree
from world import commit, edit, review_dir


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
            w.publish(head, repo=second, refusal_kind="copy-review")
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
        w.withdraw(a, rid)
        h = w.change(a, "post-withdrawal", {"more": "more"})
        w.review(h, start=a)
        w.publish(h)
        w.mark("withdraw-before-delta")
        return
    w.mark("withdraw-" + kind)
    w.withdraw(a, rid)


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
    w.publish(h, refusal_kind="squash-after-merge")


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


def movement(w, direct=False):
    a = w.change(w.base, "A", {"report": "report"})
    h = w.change(a, "H", {"report": None, "overview": "overview"})
    w.review(h)
    w.publish(h)
    if not direct:
        w.advance(a)
        w.on_main({"notes": "notes"}, "S2")
        return
    # The saved A and J are two alternative successors of L. J also descends from A.
    w.advance(a, "direct-main")
    n = w.change(w.base, "N", {"notes": "notes"})
    w.advance(w.clean(n, a, "J"), "merge-on-main")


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
        w.publish(h, repo=reader, refusal_kind="partial")


def shallow(w):
    u = w.on_main({"west": "west"}, "U")
    v = w.change(w.base, "V", {"report": "report"})
    x = w.change(v, "W", {"report": None, "overview": "overview"})
    h = w.clean(u, x, "H")
    w.send(h, branch="feature")
    reader = w.clone("--depth=2", "--single-branch", "-b", "feature")
    git(reader, "fetch", "-q", "--depth=1", "origin", "main:refs/remotes/origin/main")
    assert git(reader, "merge-base", h, "origin/main") == u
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
    w.withdraw(a, first)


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
    w.publish(h, repo=copy, refusal_kind=kind)
    # Independent work in this copy can still earn its own READY.
    fresh = w.change(w.base, "fresh", {"own": "own"}, repo=copy)
    w.review(fresh, repo=copy)
    w.publish(fresh, repo=copy)
    if other_machine:
        copy.rename(w.root / "laptop-disk")
        original.rename(w.dev)
        w.machines[w.dev] = old_machine
    w.withdraw(a, rid)


def old_receipt(w):
    head = w.change(w.base, "before upgrade", {"before": "old"})
    w.review(head, old_format=True)
    w.mark("receipt-1.22.1")
    w.publish(head, refusal_kind="receipt-1.22.1")


def withdrawal(w, kind):
    a = w.change(w.base, "reviewed", {"topic": "topic"})
    rid = w.review(a)
    w.mark(kind)
    if kind == "withdraw-absent":
        assert not w.server.history.get(a)
        w.withdraw(a, rid)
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
        w.withdraw(a, rid, repo=other)
        return
    if kind in ("withdraw-race", "withdraw-contested"):
        def intervene(commit_id, state):
            assert commit_id == a and state == "failure"
            with w.server.as_actor("colleague"):
                w.server.put(a, "success", "published concurrently")
            w.events.append(f"colleague superseded failure on {a[:10]}")
            if kind == "withdraw-contested":
                w.server.after_post = intervene

        w.server.after_post = intervene
        w.withdraw(a, rid)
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
        delta = w.review(fix, start=head)
        w.mark("delta-from-commit", "fix")
        w.publish(fix)
        w.withdraw(fix, rid, delta)
        return
    w.withdraw(head, rid)


def publish_withdraw_race(w):
    a = w.change(w.base, "reviewed", {"topic": "topic"})
    rid = w.review(a)
    w.send(a, branch="feature")
    other = w.clone("-b", "feature")

    def intervene():
        # Another clone can withdraw A without touching the publisher's evidence.
        if any(e.action == "read" and e.actor == w.server.actor and e.commit == a
               for e in w.server.status_events):
            w.events.append(f"publisher read statuses on {a[:10]} before withdrawal")
            w.mark("publish-withdraw-race")
        with w.server.as_actor("reader"):
            w.withdraw(a, rid, repo=other)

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


def covered_head(w):
    """A head publish has something to do for: a READY review of this clone covers it."""
    shape = w.rand.choice(["full", "chain", "clean-merge", "integration"])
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


def cut_publish(w):
    """Cut off, then run again: publish of a covered head, maybe with a withdrawal
    from another clone landing just before or just after publish's POST."""
    h = covered_head(w)
    w.open_pull(h)
    move = w.rand.choice([None, "before_post", "after_post"])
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
    return a, rid


def contest(w, target):
    """Another poster's success lands once on the first failure posted on the target."""
    def intervene(commit_id, state):
        if commit_id != target or state != "failure":
            w.server.after_post = intervene
            return
        with w.server.as_actor("colleague"):
            w.server.put(target, "success", "published concurrently")
        w.events.append(f"colleague superseded failure on {target[:10]}")
        w.mark("contest-during-withdrawal")

    w.server.after_post = intervene


def cut_withdraw(w):
    """Cut off, then run again: withdraw of a published head with dependants, maybe
    with one other poster's success landing on its first failure."""
    a, rid = dependants(w)
    if w.rand.choice([True, False]):
        contest(w, a)
    w.attempt("withdraw", lambda: w.withdraw(a, rid))


def completion(w):
    """A withdrawal is completed by the next one: a cut-off withdrawal, then a withdrawal
    of an unrelated commit in the same clone."""
    a, rid = dependants(w)
    z = w.change(w.base, "independent", {"own": "own"})
    own = w.review(z)
    w.publish(z)
    w.attempt("withdraw", lambda: w.withdraw(a, rid), after=lambda: w.withdraw(z, own))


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


CASES = {
    "A": linear, "B": own_squash, "intbase": shallow_integration, "legacy": legacy,
    "move": movement, "movedirect": lambda w: movement(w, True), "multi": multi,
    "partial": partial, "shallow": shallow, "shallowint": shallow_integration,
    "withdraw": withdraw, "read-A": linear, "read-B": own_squash, "read-C": compact,
    "copy-review": lambda w: retract(w, "other-clone"),
    "clone-driver": lambda w: conflict(w, driver=True),
    **ADDITIONS, **THIRD_PASS, **FOURTH_PASS,
}
