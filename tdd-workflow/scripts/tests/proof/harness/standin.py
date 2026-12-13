"""An intentionally unsound tree-binds implementation for harness development."""

import json
from pathlib import Path

from server import NotFound, git, invoke, merge, tree
from world import review_dir


def records(repo):
    directory = review_dir(Path(repo))
    for file in sorted(directory.glob("*.receipt.json")):
        receipt = json.loads(file.read_text())
        rid = receipt["id"]
        if not (directory / (rid + ".withdrawn.json")).exists():
            yield rid, (json.loads((directory / (rid + ".json")).read_text()), receipt)


def covers(clone, commit, base, mutation=None, *, machine=None):
    rows = dict(records(clone))

    def rooted(rid):
        if rid not in rows:
            return []
        r, _ = rows[rid]
        if r["kind"] == "full":
            return [rid]
        chain = rooted(r.get("predecessor") or r.get("coveringReview"))
        return chain + [rid] if chain else []

    def result(how=None, ids=None):
        return dict(covered=bool(how), how=how, receipts=ids or [], reason=how or "no match")

    if invoke(clone, "cat-file", "-e", commit + "^{tree}", codes=(0, 1, 128)).returncode:
        return result()
    target = tree(clone, commit)
    for rid, (r, receipt) in rows.items():
        if receipt["verdict"] != "READY" or r["tree"] != target:
            continue
        if r["kind"] == "integration":
            if r["merge"] == commit:
                return result("reviewed integration", [rid])
        elif rooted(rid):
            return result("reviewed", rooted(rid))
    parents = git(clone, "rev-list", "--parents", "-1", commit).split()[1:]
    if len(parents) == 2 and parents[1] == base:
        expected, conflicts = merge(clone, *parents)
        if not conflicts and expected == target:
            earlier = covers(clone, parents[0], base, machine=machine)
            if earlier["covered"]:
                return result("clean merge of main", earlier["receipts"])
    return result()


def publish(clone, commit, server, mutation=None, *, machine=None):
    try:
        base = server.compare(server.default_branch(), commit)["merge_base"]
    except NotFound:
        return dict(outcome="refused", posted=False, how=None, receipts=[], reason="absent")
    result = covers(clone, commit, base, machine=machine)
    if result.pop("covered"):
        pointer = f" @ {machine}:{(Path(clone) / '.git').resolve()}"
        server.post_status(commit, "success", result["receipts"][-1] + pointer)
        return dict(outcome="published", posted=True, **result)
    return dict(outcome="refused", posted=False, **result)


def withdraw(clone, commit, reason, server, mutation=None, *, machine=None):
    marked, failed = [], []
    answer = dict(marked=marked, failed=failed, kept=[], not_judged=[], pointers={}, reason=reason)
    try:
        server.post_status(commit, "failure", reason)
    except NotFound:
        return dict(outcome="refused", **answer)
    failed.append(commit)
    for rid, (r, _) in records(clone):
        if r["tree"] == tree(clone, commit):
            marked.append(rid)
            path = review_dir(Path(clone)) / (rid + ".withdrawn.json")
            path.write_text(json.dumps(dict(id=rid, reason=reason, at="2001-02-04")))
    for pr in server.pulls(commit):
        if pr["state"] == "open" and pr["head"] not in failed:
            server.post_status(pr["head"], "failure", reason)
            failed.append(pr["head"])
    confirmed = all(next(s["state"] for s in server.statuses(h)
                         if s["context"] == "verify/verdict") == "failure" for h in failed)
    return dict(outcome="withdrawn" if confirmed else "unconfirmed", **answer)
