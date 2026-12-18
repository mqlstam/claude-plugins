#!/usr/bin/env python3
"""Record and check the VERIFY verdict against the exact contents that were reviewed.

VERIFY used to record only `git rev-parse HEAD`. A verdict reached on uncommitted
work then still matched after anyone changed that work without committing, so
/ship could commit code no reviewer had read. The verdict is now bound to the
working tree's CONTENTS: every tracked and every untracked, non-ignored file,
by mode and git object id, and every submodule by the commit it has checked
out. Committing reviewed work leaves the contents, and so the verdict,
unchanged; editing, adding or deleting any file does not.

    verify-state.py review-start --full    # VERIFY, before launching the reviewer
    verify-state.py review-start --delta [<id>]   # a re-read of what changed since a review
    verify-state.py review-start --integration    # a conflict merge of main
    verify-state.py review-end <id> READY|NEEDS_FIX --reviewer <identity>   # the reviewer
    verify-state.py record                 # VERIFY reached READY: from the receipt
    verify-state.py check                  # before staging: the working tree
    verify-state.py check --commit <rev>   # after committing, and before pushing
    verify-state.py adopt-squash --repo <owner/name>       # right before merging main in
    verify-state.py integrate              # right after merging main in
    verify-state.py review-marker          # the marker the PR body carries
    verify-state.py review-covers <PR> --repo <owner/name> # /ship: the PR head is the reviewed work

The two that read GitHub take the repository the branch was pushed to; gh reads an
absent one as its own default repository, which need not be origin's.

A verdict is the end of a review, never the author's claim. Until 1.22.0 `record` wrote
READY for whatever the tree held; on endoxia-worker-1, 2026-11-12..12-12, 185 of 238
refusals that ended in a `record` had no reviewer run in between, because the refusal
said "review ... then record" and the shortest reading skipped the review. Now:

- `review-start` snapshots the contents as a git tree (untracked files included, the
  user's index untouched), kept by `refs/verify-reviews/<id>`, and stores the request in
  the common git dir: outside every checkout, shared by all. It prints the tree, the base
  tree and the paths to read. The reviewer reads that tree, never the working tree, so an
  edit during the review cannot change what was read.
- `review-end` is the reviewer's last step and writes the receipt once. `--reviewer`
  names the run: `native` for a correctness-reviewer subagent (the release gate's
  hook allows it only from that agent type; a subagent cannot know its own id), or
  `attested:<provider>:<model>:<clientRequestId>` for a reviewer delegated through T3,
  which no hook can check and the verdict records as attested. Its shape is checked,
  never a list of providers or models: any model T3 offers can read (the rule for which
  is skills/feature/phases/04-verify.md, step 2a). Receipts in the earlier form
  `attested:<provider>:<clientRequestId>` stay valid.
- A delta review names its predecessor receipt, READY or NEEDS_FIX, and reads only what
  changed since; its chain must reach a full or integration review. An integration
  review reads exactly the merge commit (a clean checkout is required) and the paths
  that differ from git's clean merge.
- `record` stays VERIFY's last step, after the reviewer, the runtime check and local
  validation, and chooses nothing: it writes READY only from a READY receipt whose
  tree is exactly the current contents.

The PR body carries a marker naming the verdict that reviewed it (the verdict's
`treeDigest`), and /ship lands a PR only when its head is covered by a verdict AND
that verdict is the one the marker names. A clean integration of main keeps the
verdict, so it keeps the marker valid; a fix that was reviewed again records a new
verdict, so the PR's marker is written again before landing; a commit nobody
reviewed is refused as before. Nothing is recorded for the PR: a recording is made
only for new or changed UI and goes to the owner outside it (owner, 2026-11-25).

The working-tree check alone is not enough: an index staged before the review
can commit other contents than the files on disk. So the release skills check
the working tree before they stage and the commit before they push.

Merging main in is not a review event (a clean integration does not re-arm
VERIFY), but it changes the contents. `integrate` accepts the merge commit's
tree only when it equals what git's own clean merge of the two parents
produces (`git merge-tree --write-tree`) and the first parent is covered; a
conflict resolved by hand, or anything a hook changed, is named for a targeted
review instead. Accepted trees are kept with the verdict, so a release resumed
later, or /merge run from another checkout of the same repository, still finds
the commit covered.

A branch that keeps going after one of its PRs was squash-merged shares no
history with that squash commit, so merging main in replays the PR's own changes
against the branch's later edits of the same lines. Endoxia PR #1422 met 82
conflicted paths that way (its branch's #1397 was on main as a squash); 80 of
them were the branch against itself. `adopt-squash` records such a squash commit
as merged first (`git merge -s ours`), but only when the PR's head is in this
branch's history and the squash commit has exactly that head's tree, so the
adoption changes no file. The merge of main then starts from the squash commit:
replayed on #1422, it leaves the 2 paths both sides really changed, and the other
80 merge to exactly what was resolved by hand. `integrate` accepts the result as
before, because the adoption keeps the covered tree.

Each check exits 0 when a READY verdict covers exactly those contents, and 1
otherwise, naming every path that differs.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

STATE_PATH = ".claude/.verify-state.json"
# FORMAT 6 names the review that reached the verdict. A FORMAT 5 verdict, written by the
# author's own `record` before 1.22.0, still covers what it covered (check, a clean
# integrate, the PR marker), but no review extends it.
FORMAT = 6
LEGACY_FORMAT = 5
MAIN_REF = "refs/remotes/origin/main"
GITLINK = "160000"

# The longest the `gh` call of adopt-squash may take. `gh` reads measured 2026-10-20
# from this machine took 0.4-0.9 s (release-run.py); 30 s is over 30x the slowest. At
# the bound nothing is adopted and the merge of main goes on as before.
GH_CALL_TIMEOUT_S = 30

# How many of the branch's merged PRs adopt-squash reads. `gh pr list` returns the
# newest first. The most merged PRs on one head branch of EndoxiaBV/Endoxia is 34
# (`worktree-melodic-tinkering-orbit`, of 1,272 merged PRs read 2026-10-21); 100 is
# about three times that. A full page is named in the output.
MERGED_PR_LIMIT = 100


class Refusal(Exception):
    """The contents cannot be bound to a verdict as they stand."""


def git(root, *args, stdin=None, check=True, env=None):
    result = subprocess.run(["git", *args], cwd=root, input=stdin, capture_output=True,
                            env=None if env is None else {**os.environ, **env})
    if check and result.returncode != 0:
        raise subprocess.CalledProcessError(result.returncode, result.args, result.stdout, result.stderr)
    return result.stdout


def toplevel():
    return Path(git(Path.cwd(), "rev-parse", "--show-toplevel").decode().strip())


# --- the working tree's contents ------------------------------------------------

def changed_paths(root):
    """Paths whose working-tree content may differ from the index, untracked included."""
    tokens = git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all").split(b"\0")
    paths = set()
    index = 0
    while index < len(tokens):
        token = tokens[index]
        index += 1
        if not token:
            continue
        status, path = token[:2], token[3:].decode()
        paths.add(path.rstrip("/"))
        if status[:1] in (b"R", b"C"):
            # With -z a rename or copy is followed by its source path.
            paths.add(tokens[index].decode())
            index += 1
    return paths


def refuse_masked_entries(root):
    """assume-unchanged and skip-worktree hide a file on disk from `git status`."""
    masked = []
    for record in git(root, "ls-files", "-v", "-z").split(b"\0"):
        if not record:
            continue
        tag, path = record[:1].decode(), record[2:].decode()
        if (tag.islower() or tag == "S") and (root / path).exists():
            masked.append(path)
    if masked:
        raise Refusal(
            "these files carry assume-unchanged or skip-worktree, so their contents on disk "
            "cannot be read reliably; clear the flag (git update-index --no-assume-unchanged / "
            "--no-skip-worktree): " + ", ".join(sorted(masked))
        )


def submodule_entry(root, path, recorded_oid):
    """A submodule is bound to the commit it has checked out, and only when clean."""
    full = root / path
    if not (full / ".git").exists():
        # Not initialized: nothing of it is on disk, so the gitlink is its content.
        return GITLINK, recorded_oid
    if git(full, "status", "--porcelain", "--untracked-files=all").strip():
        raise Refusal(f"submodule {path} has uncommitted changes; commit them inside it first")
    return GITLINK, git(full, "rev-parse", "HEAD").decode().strip()


def working_entry(root, path, index_modes, index_oids, write=False):
    """The (mode, object id) a commit of this path would record now, or None when gone.
    With `write`, the blob is stored too, so a review tree can be built from it."""
    full = root / path
    store = ["-w"] if write else []
    if index_modes.get(path) == GITLINK or (full.is_dir() and (full / ".git").exists()):
        return submodule_entry(root, path, index_oids.get(path, ""))
    if full.is_symlink():
        # The link's target text, hashed by git in the repository's object format.
        return "120000", git(root, "hash-object", *store, "--stdin",
                             stdin=os.readlink(full).encode()).decode().strip()
    if not full.is_file():
        return None
    mode = "100755" if os.access(full, os.X_OK) else "100644"
    # hash-object applies the repository's clean filters, as a commit would.
    return mode, git(root, "hash-object", *store, "--", path).decode().strip()


def index_contents(root):
    contents, modes = {}, {}
    for record in git(root, "ls-files", "--stage", "-z").split(b"\0"):
        if not record:
            continue
        meta, path = record.decode().split("\t", 1)
        mode, blob, _stage = meta.split(" ")
        contents[path] = f"{mode} {blob}"
        modes[path] = mode
    return contents, modes


def tree_contents(root, write=False):
    """{path: "mode id"} for every file a commit of the working tree would contain."""
    refuse_masked_entries(root)
    contents, modes = index_contents(root)
    oids = {path: entry.split(" ")[1] for path, entry in contents.items()}
    for path, mode in modes.items():
        if mode == GITLINK:
            contents[path] = " ".join(submodule_entry(root, path, oids[path]))
    for path in changed_paths(root):
        entry = working_entry(root, path, modes, oids, write)
        if entry is None:
            contents.pop(path, None)
        else:
            contents[path] = " ".join(entry)
    contents.pop(STATE_PATH, None)
    return contents


def commit_contents(root, rev):
    """{path: "mode id"} of a commit's tree, recursively."""
    contents = {}
    for record in git(root, "ls-tree", "-r", "-z", "--full-tree", rev).split(b"\0"):
        if not record:
            continue
        meta, path = record.decode().split("\t", 1)
        mode, _kind, oid = meta.split(" ")
        contents[path] = f"{mode} {oid}"
    contents.pop(STATE_PATH, None)
    return contents


def tree_of(root, rev):
    return git(root, "rev-parse", f"{rev}^{{tree}}").decode().strip()


def digest(contents):
    lines = "".join(f"{entry} {path}\n" for path, entry in sorted(contents.items()))
    return hashlib.sha256(lines.encode()).hexdigest()


def differences(current, recorded):
    added = sorted(set(current) - set(recorded))
    removed = sorted(set(recorded) - set(current))
    changed = sorted(p for p in set(current) & set(recorded) if current[p] != recorded[p])
    return [("added", p) for p in added] + [("deleted", p) for p in removed] + [("modified", p) for p in changed]


# --- the verdict ------------------------------------------------------------------

def read_state(path):
    """The READY state at this path, or a reason it cannot be used."""
    if not path.is_file():
        return None, f"no VERIFY verdict: {STATE_PATH} is missing; complete VERIFY first"
    try:
        state = json.loads(path.read_text())
    except (OSError, ValueError) as error:
        return None, f"the VERIFY verdict at {path} is unreadable ({error}); run VERIFY again"
    if state.get("verdict") != "READY":
        return None, f"the recorded VERIFY verdict is {state.get('verdict')!r}, not READY"
    if state.get("format") not in (LEGACY_FORMAT, FORMAT):
        return None, "the recorded VERIFY verdict predates the current format; run VERIFY again"
    return state, None


def write_state(root, state):
    target = root / STATE_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    # Write then rename, so an interrupted write never leaves a truncated verdict.
    partial = target.with_name(target.name + ".partial")
    partial.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n")
    os.replace(partial, target)


def covers_commit(root, state, rev):
    """True when the verdict covers the tree of this commit."""
    if tree_of(root, rev) in {entry["tree"] for entry in state.get("accepted", [])}:
        return True
    return commit_contents(root, rev) == state["contents"]


def worktree_states(root):
    """The verdict files of every checkout of this repository, this one first."""
    paths = [root / STATE_PATH]
    for line in git(root, "worktree", "list", "--porcelain").decode().splitlines():
        if line.startswith("worktree "):
            candidate = Path(line[len("worktree "):]) / STATE_PATH
            if candidate not in paths:
                paths.append(candidate)
    return paths


# --- reviews: an immutable request, the reviewer's receipt -------------------------

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def reviews_dir(root):
    """Requests and receipts live in the repository's common git dir: outside every
    checkout (a worktree sweep never meets them) and shared by all of them."""
    common = Path(git(root, "rev-parse", "--git-common-dir").decode().strip())
    return (common if common.is_absolute() else root / common) / "verify-reviews"


def write_json(path, data, exclusive=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if exclusive:
        # A receipt is written once: a second end of the same review is refused.
        with open(path, "x") as handle:
            handle.write(json.dumps(data, indent=1, sort_keys=True) + "\n")
        return
    partial = path.with_name(path.name + ".partial")
    partial.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    os.replace(partial, path)


def read_json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def snapshot_tree(root, contents):
    """A git tree holding exactly these contents, kept from gc by refs/verify-reviews/.
    Built in a temporary index, so the user's index is untouched."""
    index = reviews_dir(root) / f"index-{os.getpid()}"
    index.parent.mkdir(parents=True, exist_ok=True)
    env = {"GIT_INDEX_FILE": str(index)}
    try:
        git(root, "read-tree", "--empty", env=env)
        lines = "".join(f"{entry.split(' ')[0]} {entry.split(' ')[1]}\t{path}\n"
                        for path, entry in sorted(contents.items()))
        git(root, "update-index", "--index-info", stdin=lines.encode(), env=env)
        return git(root, "write-tree", env=env).decode().strip()
    finally:
        index.unlink(missing_ok=True)


def request_of(root, review_id):
    if not re.fullmatch(r"[0-9a-f]{16}", review_id or ""):
        return None
    return read_json(reviews_dir(root) / f"{review_id}.json")


def receipt_of(root, review_id):
    if not re.fullmatch(r"[0-9a-f]{16}", review_id or ""):
        return None
    return read_json(reviews_dir(root) / f"{review_id}.receipt.json")


def chain_problem(root, review_id):
    """None when this review's chain of predecessors reaches a full review, every link
    ended; otherwise why not. An integration review read only the resolution, so it
    continues the chain of the verdict it was made on, and a FORMAT 5 verdict ends
    it: no reviewer receipt made that one."""
    seen = set()
    while review_id:
        if review_id in seen:
            return f"review {review_id} is part of a cycle"
        seen.add(review_id)
        request, receipt = request_of(root, review_id), receipt_of(root, review_id)
        if request is None or receipt is None:
            return f"review {review_id} has no request or no receipt"
        if request["kind"] == "full":
            return None
        if request["kind"] == "integration":
            review_id = request.get("coveringReview")
            if not review_id:
                return "it rests on a verdict from before 1.22.0, which no review receipt made"
            continue
        review_id = request.get("predecessor")
    return "the chain has no full review at its root"


def newest_receipt(root, checkout):
    """The newest ended review started from this checkout, or None."""
    found = []
    directory = reviews_dir(root)
    if not directory.is_dir():
        return None
    for path in directory.glob("*.receipt.json"):
        receipt = read_json(path)
        request = receipt and request_of(root, receipt.get("id"))
        if request and request.get("checkout") == str(checkout):
            found.append((receipt.get("ended", ""), receipt["id"]))
    return max(found)[1] if found else None


def tree_paths(root, base, tree):
    if not base:
        return sorted(commit_contents(root, tree))
    # Plumbing with submodules never ignored: a user's diff.ignoreSubmodules must not
    # hide a changed gitlink from the reviewer's list.
    out = git(root, "diff-tree", "-r", "--name-only", "--no-renames", "--ignore-submodules=none", "-z",
              base, tree).split(b"\0")
    return sorted(p.decode() for p in out if p)


class Scope(NamedTuple):
    """One reading of HEAD as a merge of main into covered work. Every later step uses
    these ids, never HEAD again: a commit another session makes meanwhile is not what
    was judged."""
    problem: str | None
    paths: list  # [(label, path)]; empty when the merge is exactly git's clean merge
    head: str | None = None
    tree: str | None = None
    merged: str | None = None  # git's own merge result, conflict markers included
    ours: str | None = None
    theirs: str | None = None


def integration_scope(root, state):
    head = git(root, "rev-parse", "HEAD").decode().strip()
    parents = git(root, "rev-list", "--parents", "-n", "1", head).decode().split()[1:]
    if len(parents) != 2:
        return Scope("HEAD is not a merge of two parents; integrate runs right after merging main in", [])
    ours, theirs = parents
    if not covers_commit(root, state, ours):
        return Scope(f"the merge's first parent {ours[:12]} is not covered by the verdict; "
                     "review it with `review-start --delta` first", [])
    # Only main's own history is exempt from review; anything else merged in is new
    # code. "Of main" means an ancestor of the fetched tip, not the tip itself: the
    # remote-tracking ref is shared by every worktree, and another session's fetch
    # may have moved it on since this merge was made.
    of_main = subprocess.run(
        ["git", "merge-base", "--is-ancestor", theirs, MAIN_REF], cwd=root, capture_output=True
    ).returncode == 0
    if not of_main:
        return Scope(f"the merged-in parent {theirs[:12]} is not part of {MAIN_REF}; only an integration "
                     "of the fetched main is accepted. Review what it brings in with `review-start --delta`", [])
    # Exit 1 means conflicts; with --name-only --no-messages the output is the
    # merged tree id followed by one conflicted path per line.
    merge = subprocess.run(
        ["git", "merge-tree", "--write-tree", "--name-only", "--no-messages", ours, theirs],
        cwd=root, capture_output=True,
    )
    if merge.returncode not in (0, 1):
        raise subprocess.CalledProcessError(merge.returncode, merge.args, merge.stdout, merge.stderr)
    lines = merge.stdout.decode().splitlines()
    expected = lines[0].strip()
    conflicted = [line for line in lines[1:] if line] if merge.returncode == 1 else []
    actual = tree_of(root, head)
    scope = dict(head=head, tree=actual, merged=expected, ours=ours, theirs=theirs)
    if actual == expected and not conflicted:
        return Scope(None, [], **scope)
    # Every difference from git's own merge result is part of what needs review: a
    # resolution may also change files that did not conflict, and so may a hook.
    # Plumbing with submodules never ignored: a user's diff.ignoreSubmodules must not
    # hide a changed gitlink.
    edited = {path for path in git(root, "diff-tree", "-r", "--no-renames", "--ignore-submodules=none",
                                   "--name-only", "-z", expected, actual).decode().split("\0") if path}
    other = "edited in the resolution" if conflicted else "differs from git's clean merge"
    paths = [("conflicted" if path in conflicted else other, path) for path in sorted(set(conflicted) | edited)]
    # The tree ids differ, so something differs even if no path was listed.
    return Scope(None, paths or [(other, "(the merge commit's tree)")], **scope)


def head_is_clean(root):
    return tree_contents(root) == commit_contents(root, "HEAD")


def review_start(root, kind, after=None):
    review_id = os.urandom(8).hex()
    head = git(root, "rev-parse", "HEAD").decode().strip()
    request = {"id": review_id, "kind": kind, "checkout": str(root), "head": head, "started": now(),
               "startedBy": os.environ.get("CLAUDE_SESSION_ID") or None, "predecessor": None}
    if kind == "integration":
        state, reason = read_state(root / STATE_PATH)
        if state is None:
            print(reason)
            return 1
        if not head_is_clean(root):
            print("refused: an integration review reads the merge commit, so the checkout must equal "
                  "HEAD; commit or remove what differs (`verify-state.py check --commit HEAD`)")
            return 1
        scope = integration_scope(root, state)
        if scope.problem:
            print(f"refused: {scope.problem}")
            return 1
        if not scope.paths:
            print("refused: HEAD is git's clean merge; run `verify-state.py integrate`, no review needed")
            return 1
        # The base is git's own merge result, conflict markers included, so the diff the
        # reviewer reads is the resolution and nothing main brought in cleanly.
        request.update(tree=scope.tree, base=scope.merged, paths=[p for _label, p in scope.paths],
                       merge=scope.head, parents=[scope.ours, scope.theirs], covering=state["treeDigest"],
                       coveringReview=(state.get("review") or {}).get("id"))
    else:
        contents = tree_contents(root, write=True)
        tree = snapshot_tree(root, contents)
        if kind == "full":
            base = git(root, "merge-base", "HEAD", MAIN_REF, check=False).decode().strip() or None
            base_tree = tree_of(root, base) if base else None
        else:
            after = after or newest_receipt(root, root)
            if after is None:
                print("refused: a delta review re-reads changes since an earlier review, and this "
                      "checkout has none that ended; start with `review-start --full`")
                return 1
            problem = chain_problem(root, after)
            if problem:
                print(f"refused: review {after} cannot be extended: {problem}; start with `review-start --full`")
                return 1
            base_tree = request_of(root, after)["tree"]
            request["predecessor"] = after
        paths = tree_paths(root, base_tree, tree)
        if kind == "delta" and tree == base_tree:
            # Nothing changed: only a NEEDS_FIX whose findings the author rejects with
            # reasons is worth a second reading, of the same paths. A reviewer still
            # decides it; after a READY there is nothing to read.
            if receipt_of(root, after)["verdict"] != "NEEDS_FIX":
                print(f"refused: nothing changed since review {after}, which ended READY; run `record`")
                return 1
            # The same reading as before: its paths and its base, so a deleted file
            # still shows in the diff the reviewer runs.
            paths, base_tree = request_of(root, after)["paths"], request_of(root, after)["base"]
            request["reread"] = True
        # The digest lets `record` find the matching receipt without listing every
        # reviewed tree; the match is then confirmed against the tree itself.
        request.update(tree=tree, base=base_tree, paths=paths, digest=digest(contents))
    git(root, "update-ref", f"refs/verify-reviews/{review_id}", request["tree"])
    write_json(reviews_dir(root) / f"{review_id}.json", request)
    script = Path(__file__).resolve()
    print(f"review {review_id} ({kind}): tree {request['tree']}"
          + (f", base {request['base']}" if request["base"] else "")
          + (f", after review {request['predecessor']}" if request["predecessor"] else ""))
    if request.get("reread"):
        print(f"Nothing changed since review {request['predecessor']}: this re-reads its findings against "
              "the author's response to each, which the brief carries.")
    print("The reviewer reads this tree, never the working tree:")
    if request["base"]:
        print(f"  git diff --ignore-submodules=none {request['base']} {request['tree']}")
    print(f"  git show {request['tree']}:<path>    git grep <pattern> {request['tree']}")
    print(f"and ends with: python3 {script} review-end {review_id} READY|NEEDS_FIX --reviewer <identity>")
    paths = request["paths"]
    print(f"Paths to read ({len(paths)}):")
    for path in paths[:200]:
        print(f"  {path}")
    if len(paths) > 200:
        listing = (f"git diff-tree -r --name-only --no-renames --ignore-submodules=none "
                   f"{request['base']} {request['tree']}" if request["base"]
                   else f"git ls-tree -r --name-only {request['tree']}")
        print(f"  ... and {len(paths) - 200} more: {listing}")
    return 0


# `attested:` then the provider instance, then the model and request id; each part a
# non-empty word T3 gives (letters, digits, `._-`, and `/@+` too), a model id may hold a
# `:` of its own.
REVIEWER_PATTERN = r"native|attested:[A-Za-z0-9][\w.-]*(?::[\w.@/+-]+)+"


def review_end(root, review_id, verdict, reviewer):
    request = request_of(root, review_id)
    if request is None:
        print(f"refused: no review {review_id} was started (`review-start` prints the id)")
        return 1
    if verdict not in ("READY", "NEEDS_FIX"):
        print("refused: the verdict is READY or NEEDS_FIX")
        return 1
    if not re.fullmatch(REVIEWER_PATTERN, reviewer or ""):
        print("refused: --reviewer names the run that read the change: `native` for a "
              "correctness-reviewer subagent, `attested:<provider>:<model>:<clientRequestId>` for "
              "a reviewer delegated through T3, naming the provider and model that read")
        return 1
    receipt = {"id": review_id, "verdict": verdict, "reviewer": reviewer, "ended": now(),
               "tree": request["tree"]}
    try:
        write_json(reviews_dir(root) / f"{review_id}.receipt.json", receipt, exclusive=True)
    except FileExistsError:
        print(f"refused: review {review_id} already ended; a later reading is a new review")
        return 1
    print(f"review {review_id} ended {verdict} by {reviewer}")
    return 0


def matching_receipt(root, contents):
    """The newest READY receipt whose reviewed tree is exactly these contents and
    whose chain reaches a full review, or None."""
    directory = reviews_dir(root)
    if not directory.is_dir():
        return None
    wanted = digest(contents)
    candidates = []
    for path in directory.glob("*.receipt.json"):
        receipt = read_json(path)
        if not receipt or receipt.get("verdict") != "READY":
            continue
        request = request_of(root, receipt.get("id"))
        if not request or request.get("kind") == "integration" or request["tree"] != receipt.get("tree"):
            continue
        if request.get("digest") == wanted:
            candidates.append((receipt.get("ended", ""), receipt["id"], receipt, request))
    for _ended, review_id, receipt, request in sorted(candidates, reverse=True):
        if chain_problem(root, review_id) is None and commit_contents(root, request["tree"]) == contents:
            return receipt, request
    return None


def record_integration(root, state):
    """HEAD is a conflict merge: accept it when an integration review of exactly this
    merge ended READY."""
    head = git(root, "rev-parse", "HEAD").decode().strip()
    directory = reviews_dir(root)
    for path in sorted(directory.glob("*.receipt.json")) if directory.is_dir() else []:
        receipt = read_json(path)
        request = receipt and request_of(root, receipt.get("id"))
        if not request or request.get("kind") != "integration" or receipt.get("verdict") != "READY":
            continue
        if request.get("merge") != head or request.get("covering") != state["treeDigest"]:
            continue
        if not head_is_clean(root):
            # A correction after the merge review: a delta review of the corrected
            # contents may cover them instead.
            return None
        state.setdefault("accepted", []).append(
            {"tree": request["tree"], "from": request["parents"][0], "main": request["parents"][1],
             "review": {"id": receipt["id"], "reviewer": receipt["reviewer"]}})
        write_state(root, state)
        print(f"accepted the reviewed integration {head[:12]} (review {receipt['id']}, {receipt['reviewer']})")
        return 0
    return None


def record(root):
    """VERIFY's last step: the verdict, from the reviewer's receipt for exactly these contents."""
    state, _reason = read_state(root / STATE_PATH)
    if state is not None and not covers_commit(root, state, "HEAD"):
        done = record_integration(root, state)
        if done is not None:
            return done
    contents = tree_contents(root)
    found = matching_receipt(root, contents)
    if found is None:
        print("refused: no reviewer's READY receipt covers these contents. `record` writes the verdict "
              "a review reached; it reaches none itself. Start a review: `verify-state.py review-start "
              "--delta` (after an earlier review: the changed paths) or `--full`, give its id and "
              "paths to the reviewer, and run `record` once it has ended READY.")
        return 1
    receipt, request = found
    state = {
        "format": FORMAT,
        "verdict": "READY",
        "timestamp": now(),
        "headSha": git(root, "rev-parse", "HEAD").decode().strip(),
        "treeDigest": digest(contents),
        "contents": contents,
        "accepted": [],
        "review": {"id": receipt["id"], "kind": request["kind"], "reviewer": receipt["reviewer"],
                   "predecessor": request.get("predecessor")},
    }
    write_state(root, state)
    print(f"VERIFY READY recorded for {len(contents)} files, digest {state['treeDigest'][:12]}, "
          f"from review {receipt['id']} ({request['kind']}, {receipt['reviewer']})")
    return 0


def check_working_tree(root):
    state, reason = read_state(root / STATE_PATH)
    if state is None:
        print(reason)
        return 1
    current = tree_contents(root)
    if current == state["contents"]:
        print(f"VERIFY READY covers the working tree ({len(current)} files)")
        return 0
    clean = not changed_paths(root) - {STATE_PATH}
    if clean and covers_commit(root, state, "HEAD"):
        print("VERIFY READY covers the working tree: a clean checkout of an accepted integration")
        return 0
    print("the working tree differs from what VERIFY reviewed; a reviewer reads these paths (`verify-state.py review-start --delta`, then the reviewer, then `record`):")
    for label, path in differences(current, state["contents"]):
        print(f"  {label}: {path}")
    return 1


def check_commit(root, rev):
    if git(root, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}", check=False).strip() == b"":
        print(f"commit {rev} is not available in this repository; fetch it first")
        return 1
    reasons = []
    for path in worktree_states(root):
        state, reason = read_state(path)
        if state is None:
            if path == root / STATE_PATH:
                reasons.append(reason)
            continue
        if covers_commit(root, state, rev):
            where = "" if path == root / STATE_PATH else f" (verdict from {path.parent.parent})"
            print(f"VERIFY READY covers commit {rev}{where}")
            return 0
    own, _ = read_state(root / STATE_PATH)
    if own is None:
        print(reasons[0] if reasons else "no VERIFY verdict in any checkout covers this commit")
        return 1
    print(f"commit {rev} differs from what VERIFY reviewed; a reviewer reads these paths (`verify-state.py review-start --delta`, then the reviewer, then `record`):")
    for label, path in differences(commit_contents(root, rev), own["contents"]):
        print(f"  {label}: {path}")
    return 1


def integrate(root):
    """Accept HEAD, a merge of main into covered work, when it is exactly git's clean merge."""
    state, reason = read_state(root / STATE_PATH)
    if state is None:
        print(reason)
        return 1
    if covers_commit(root, state, "HEAD"):
        # `git merge` answered "Already up to date", or the merge itself was reviewed.
        print("nothing to integrate: the verdict already covers HEAD")
        return 0
    scope = integration_scope(root, state)
    if scope.problem:
        print(scope.problem)
        return 1
    if scope.paths:
        print("the merge differs from git's clean merge of its parents (a conflict resolution, a hand")
        print("edit or a hook). Start a review of exactly this merge: `verify-state.py review-start")
        print("--integration`, give its id and paths to the reviewer, and run `record` once it ended READY:")
        for label, path in scope.paths:
            print(f"  {label}: {path}")
        return 1
    ours, theirs = scope.ours, scope.theirs
    state.setdefault("accepted", []).append({"tree": scope.tree, "from": ours, "main": theirs})
    write_state(root, state)
    print(f"accepted the clean integration of {theirs[:12]} into covered {ours[:12]}")
    return 0


# --- adopting this branch's own squash-merged PRs ---------------------------------

def is_ancestor(root, ancestor, rev):
    return subprocess.run(["git", "merge-base", "--is-ancestor", ancestor, rev],
                          cwd=root, capture_output=True).returncode == 0


def is_commit(root, oid):
    return subprocess.run(["git", "cat-file", "-e", f"{oid}^{{commit}}"], cwd=root,
                          capture_output=True).returncode == 0


def merged_prs(root, branch, repo):
    """This branch's merged PRs, latest merge first, as (number, head, squash), and
    a note; or None and the reason they could not be read."""
    command = ["gh", "pr", "list", "-R", repo, "--head", branch, "--state", "merged",
               "--limit", str(MERGED_PR_LIMIT), "--json", "number,headRefOid,mergeCommit,mergedAt"]
    try:
        out = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=GH_CALL_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as error:
        return None, f"`gh pr list` did not answer ({error.__class__.__name__})"
    if out.returncode != 0:
        return None, f"`gh pr list` failed: {(out.stderr.strip().splitlines() or ['no output'])[-1]}"
    try:
        rows = json.loads(out.stdout)
    except ValueError:
        return None, "`gh pr list` printed no JSON"
    prs = sorted(
        ((str(row.get("mergedAt") or ""), int(row["number"]), str(row["headRefOid"]),
          str((row.get("mergeCommit") or {}).get("oid") or ""))
         for row in rows if row.get("number") and row.get("headRefOid")),
        reverse=True,
    )
    note = (f"read the newest {MERGED_PR_LIMIT} merged PRs of {branch}; an older one is not considered"
            if len(rows) >= MERGED_PR_LIMIT else None)
    return [(number, head, squash) for _merged, number, head, squash in prs if squash], note


def adopt_squash(root, repo):
    """Record this branch's own squash-merged PRs as merged, so merging main in starts
    from them instead of replaying their changes against this branch's later work."""
    branch = git(root, "branch", "--show-current").decode().strip()
    if not branch:
        print("refused: HEAD is detached; adopt-squash runs on the branch being shipped")
        return 1
    if not is_commit(root, MAIN_REF):
        print(f"refused: {MAIN_REF} is missing; `git fetch origin main` first")
        return 1
    if is_ancestor(root, "HEAD", MAIN_REF):
        print(f"adopted nothing: {branch} is already part of the fetched main")
        return 0
    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=root).returncode != 0:
        print("refused: changes are staged; commit them first, so that the adoption changes no file")
        return 1
    prs, note = merged_prs(root, branch, repo)
    if prs is None:
        print(f"adopted nothing: {note}. Merging main in may then report this branch's merged "
              "changes as conflicts")
        return 0
    if note:
        print(note)
    adopted = reported = 0
    for number, head, squash in prs:
        if not is_commit(root, squash):
            print(f"#{number} not adopted: its squash commit {squash[:12]} is not in this clone; "
                  "`git fetch origin main` first")
            reported += 1
            continue
        if is_ancestor(root, squash, "HEAD"):
            continue  # already part of this branch
        if not is_ancestor(root, squash, MAIN_REF):
            print(f"#{number} not adopted: its merge commit {squash[:12]} is not part of {MAIN_REF}")
            reported += 1
            continue
        if not is_commit(root, head) or not is_ancestor(root, head, "HEAD"):
            print(f"#{number} not adopted: its head {head[:12]} is not in this branch's history")
            reported += 1
            continue
        if tree_of(root, head) != tree_of(root, squash):
            print(f"#{number} not adopted: main's squash commit {squash[:12]} does not have the tree of "
                  f"the PR's head {head[:12]} (main moved after the head's last integration), so "
                  "recording it as merged could drop main's changes. Merging main in replays the PR's "
                  "changes; conflicts in the files it changed are this branch against itself")
            reported += 1
            continue
        before, tree = git(root, "rev-parse", "HEAD").decode().strip(), tree_of(root, "HEAD")
        merge = subprocess.run(["git", "merge", "--no-ff", "-s", "ours", "--no-edit",
                                "-m", f"chore: adopt squash-merged #{number}", squash],
                               cwd=root, capture_output=True)
        if merge.returncode != 0:
            detail = (merge.stderr or merge.stdout).decode(errors="replace").strip()
            print(f"refused: `git merge -s ours {squash[:12]}` failed: {detail}")
            return 1
        parents = git(root, "rev-list", "--parents", "-n", "1", "HEAD").decode().split()[1:]
        if parents != [before, squash] or tree_of(root, "HEAD") != tree:
            print(f"refused: the adoption commit of #{number} is not a merge of {before[:12]} and "
                  f"{squash[:12]} with an unchanged tree (a hook?); read `git show --stat HEAD`")
            return 1
        print(f"adopted #{number}: main's squash commit {squash[:12]} has exactly the tree of this "
              f"branch's {head[:12]}, so it is recorded as merged and no file changes")
        adopted += 1
    if not adopted and not reported:
        print(f"adopted nothing: no merged PR of {branch} is missing from it"
              if prs else f"adopted nothing: no PR with {branch} as its head was merged")
    return 0


# --- the marker that ties a PR to its review --------------------------------------

MARKER = "<!-- verify-verdict: {} -->"
MARKER_PATTERN = r"<!-- verify-verdict: ([0-9a-f]{64}) -->"


def covering_verdict(root, rev):
    """The READY verdict of any checkout of this repository that covers `rev`, or None."""
    for path in worktree_states(root):
        state, _reason = read_state(path)
        if state is not None and covers_commit(root, state, rev):
            return state
    return None


def review_marker(root):
    state = covering_verdict(root, "HEAD")
    if state is None:
        print("HEAD is not covered by a READY verdict; commit exactly the reviewed work "
              "(`verify-state.py check --commit HEAD` names what differs)")
        return 1
    print(MARKER.format(state["treeDigest"]))
    return 0


def is_repo(text):
    """owner/name, never empty: gh reads an absent repository as its default one."""
    return re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", text) is not None


def review_covers(root, pr, repo):
    """The PR's head is the reviewed work, and its marker names that verdict."""
    try:
        out = subprocess.run(["gh", "pr", "view", pr, "-R", repo, "--json", "state,headRefOid,body,url"], cwd=root,
                             capture_output=True, text=True, timeout=GH_CALL_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"`gh pr view {pr}` did not answer ({error.__class__.__name__})")
        return 1
    if out.returncode != 0:
        print(f"`gh pr view {pr}` failed: {(out.stderr.strip().splitlines() or ['no output'])[-1]}")
        return 1
    try:
        data = json.loads(out.stdout)
        head, state, body = str(data["headRefOid"]), str(data["state"]), str(data.get("body") or "")
    except (ValueError, KeyError, TypeError):
        print(f"`gh pr view {pr}` printed no PR")
        return 1
    if state != "OPEN":
        print(f"PR {pr} is {state}, not OPEN")
        return 1
    if not is_commit(root, head):
        print(f"PR {pr}'s head {head[:12]} is not in this clone; `git fetch origin` its branch first")
        return 1
    shown = re.findall(MARKER_PATTERN, body)
    covering = covering_verdict(root, head)
    if covering is None:
        own, _ = read_state(root / STATE_PATH)
        print(f"PR {pr}'s head {head[:12]} changed after the review: no READY verdict covers it. "
              "VERIFY the change and open it for review again")
        if own is not None:
            for label, path in differences(commit_contents(root, head), own["contents"]):
                print(f"  {label}: {path}")
        return 1
    if not shown:
        print(f"PR {pr} carries no verify-verdict marker, so it cannot be tied to the review; "
              "open it for review again")
        return 1
    if shown[-1] != covering["treeDigest"]:
        print(f"PR {pr}'s marker names an earlier VERIFY ({shown[-1][:12]}); its head {head[:12]} "
              f"was reviewed again as {covering['treeDigest'][:12]}: open it for review again, "
              "which writes the marker of that verdict")
        return 1
    print(f"PR {pr}: head {head[:12]} is the reviewed work, and the PR's marker names that verdict")
    return 0


def main(argv):
    args = argv[1:]
    try:
        root = toplevel()
        if args == ["record"]:
            return record(root)
        if len(args) == 2 and args[0] == "review-start" and args[1] in ("--full", "--delta", "--integration"):
            return review_start(root, args[1][2:])
        if len(args) == 3 and args[:2] == ["review-start", "--delta"]:
            return review_start(root, "delta", after=args[2])
        if len(args) == 5 and args[0] == "review-end" and args[3] == "--reviewer":
            return review_end(root, args[1], args[2], args[4])
        if args == ["check"]:
            return check_working_tree(root)
        if len(args) == 3 and args[:2] == ["check", "--commit"]:
            return check_commit(root, args[2])
        if args == ["integrate"]:
            return integrate(root)
        if len(args) == 3 and args[:2] == ["adopt-squash", "--repo"] and is_repo(args[2]):
            return adopt_squash(root, args[2])
        if args == ["review-marker"]:
            return review_marker(root)
        if len(args) == 4 and args[0] == "review-covers" and args[2] == "--repo" and is_repo(args[3]):
            return review_covers(root, args[1], args[3])
    except Refusal as refusal:
        print(f"refused: {refusal}")
        return 1
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or b"").decode(errors="replace").strip()
        print(f"refused: `{' '.join(error.cmd)}` failed: {detail}")
        return 1
    print("usage: verify-state.py review-start --full|--delta [<review id>]|--integration | "
          "review-end <id> READY|NEEDS_FIX --reviewer <identity> | record | check [--commit <rev>] | "
          "adopt-squash --repo <owner/name> | integrate | review-marker | review-covers <PR> --repo <owner/name>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
