#!/usr/bin/env python3
"""Start and end VERIFY reviews, and publish or withdraw the verify/verdict status.

    verify-state.py review-start --full [--commit <rev>]
    verify-state.py review-start --delta [<review id> | --from <rev>] [--commit <rev>]
    verify-state.py review-start --integration [--commit <rev>]
    verify-state.py review-end <id> READY|NEEDS_FIX [--reviewer <identity>] --read-list <file>|none
    verify-state.py publish [<commit>]
    verify-state.py withdraw <commit> --reason <text>
    verify-state.py check-direct <commit> <fetched-main>
    verify-state.py adopt-squash --repo <owner/name>
    verify-state.py adopt-old-receipts

Landing v2 (plugin 1.23.0):
- Coverage has one source: the review receipts in `<git-common-dir>/verify-reviews/`
  (each recording the machine identifier and common git directory where it was ended)
  and the commit graph judged against the merge base GitHub computes for the default
  branch. `.claude/.verify-state.json`, `record`, `check`, `integrate`, `review-marker`
  and `review-covers` are gone.
- `review-end` writes the receipt once. Without `--reviewer` it names the run itself: the provider and
  model `review-start --reader` was given, and the task it runs in. The session that started a
  review never ends it, except as `reader:`. `--read-list` names a file with one path per line: what
  the reader read beyond the change and rests the verdict on (rule 4 compares it), or says `none`; a
  full or delta review does not end without it. `--reviewer` names the run: `native` for a
  correctness-reviewer subagent (the release gate's hook allows it only from that agent
  type; a subagent cannot know its own id), `attested:<provider>:<model>:<clientRequestId>`
  for a reviewer delegated through T3, or `reader:<provider>:<model>:<session>` for a
  session reading another author's branch (never on an integration review). Its shape is
  checked, never a list of providers or models: any model T3 offers can read (the rule for
  which is `skills/feature/phases/04-verify.md`, step 2a). Receipts in the earlier form
  `attested:<provider>:<clientRequestId>` stay valid.
- `publish` computes coverage in an isolated empty bare repository borrowing only the
  clone's objects (no clone config, attributes, replace refs, shallow file or promisor
  remote), posts the `verify/verdict` commit status over HTTPS naming the base it was
  judged at, reads it back, and prints the merge line for any open PR into the default
  branch whose head is that commit. It posts no `success` where the default branch is
  not governed (no merge queue, or a ruleset an actor may bypass by a direct push): exit
  6, the review holds and the merge line is printed. Where the repository is declared to land
  only through a queue (`queued_repos.py`) and GitHub names none, or where the rules ask for a
  queue that is switched off: exit 10, no merge line, and nothing lands. Exit 8 (`pending`): a review in this
  clone is marked or held and the clone cannot walk the commit whole, so its green is put on
  `pending`; fetch the history and publish it again.
- `withdraw` posts `failure` on the named commit from any clone, marks every receipt its
  coverage rests on in this clone, fails open green PR heads that lose coverage, and reads
  every failure back (at most three posts per commit). Fetch the commit first: where a
  question its judgement needs goes unanswered here (a commit or history the clone lacks),
  it stops (`incomplete`, exit 7) and holds every review of the clone, `publish` answers
  `held` (exit 7) and held heads get `pending`, until the same `withdraw` runs whole where
  the hold was written (the same machine and clone path; called elsewhere it stops, and its
  cure names that place) and lists the held heads one `publish` makes green again; every
  command names the hold and its cure until then.
- `publish`, `withdraw`, `review-start` and `review-end` hold the clone's lock for their
  whole run (`review-start` from after it asked origin for main, so a slow origin keeps no
  other command waiting); one that finds it taken answers `busy` (exit 9), naming the holder:
  run the same command again when that one has ended. Every answer lists what it could
  not answer, with the cure, beside its outcome.
- `check-direct` verifies the validated commit and fetched main before a direct push.
  It writes no status. Use the same literal commit ID as the push source.
- `adopt-squash` prints the `git merge -s ours` command for the agent to run; it runs no
  merge itself.
- `adopt-old-receipts` gives each receipt ended before 1.23.0, which names no origin, this
  clone's place, once per clone, in the clone where those reviews were made and before its
  first `withdraw` (plugin 1.24.0, the move from 1.22.x). Without it no review ended before
  the upgrade covers anything; after it, a receipt without an origin takes a full review.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bounded  # noqa: E402
import origin_tip  # noqa: E402
import verify_verdict  # noqa: E402
from verify_verdict import (  # noqa: E402
    GitPort,
    REVIEWER_PATTERN,
    _Sandbox,
    covers,
    publish,
    publish_cli,
    read_machine_id,
    withdraw,
    withdraw_cli,
)

GITLINK = "160000"
REVIEW_ID_RE = re.compile(r"^[0-9a-f]{16}$")
# Reviewer identities follow REVIEWER_PATTERN from verify_verdict.py (one pattern in one place, §4).

# Local git calls in review-start / adopt-squash: milliseconds on a local repo; 30 s bounds a stuck disk.
LOCAL_GIT_TIMEOUT_S = 30

# `gh pr list` bound for adopt-squash: same 30 s as 1.22.4 against 0.4-0.9 s measured reads.
GH_CALL_TIMEOUT_S = 30

# Newest merged PRs adopt-squash inspects (3x the 34 max measured on one branch of Endoxia).
MERGED_PR_LIMIT = 100

__all__ = ["covers", "publish", "withdraw", "main"]


class Refusal(Exception):
    """The contents or arguments cannot be used as they stand."""


def main_now(root: Path, main: str | None) -> tuple[str | None, str | None]:
    """(the commit taken as main, None) or (None, the refusal). `--main` named one: that commit,
    in this clone. Else origin's default branch as origin has it now, fetched by its id
    (`origin_tip`), so no lane reads a main another worktree's fetch left behind or moved; when
    origin cannot be asked, (None, None): the main this clone tracks, said on stderr."""
    if main is not None:
        oid = GitPort.resolve_commit(str(root), main)
        if not oid:
            return None, (
                f"--main {main!r} is not a commit in this clone; `origin-commit.py` prints "
                "origin's default branch fetched by its id, `origin-commit.py --commit <id>` fetches one by id"
            )
        return oid, None
    tip, branch, why, _git_failed = origin_tip.current(cwd=str(root))
    if tip is not None:
        print(f"note: main is origin's {branch} at {tip}, fetched by its id; no ref moved", file=sys.stderr)
        return tip, None
    tracked, _tip, _branch = GitPort.tracking_tip(str(root))
    print(
        f"note: origin's default branch could not be read ({why}), so main is "
        + (f"{tracked}, as the last fetch of any worktree of this clone left it" if tracked else "none")
        + "; `--main <id>` names one",
        file=sys.stderr,
    )
    return None, None


def git(root, *args, stdin=None, check=True, env=None):
    merged_env = None if env is None else {**os.environ, **env}
    result = bounded.run(
        ["git", *args],
        LOCAL_GIT_TIMEOUT_S,
        cwd=root,
        input=stdin,
        env=merged_env,
        text=False,
    )
    if check and result.returncode != 0:
        raise subprocess.CalledProcessError(
            result.returncode, result.args, result.stdout, result.stderr
        )
    return result.stdout


def toplevel() -> Path:
    return Path(git(Path.cwd(), "rev-parse", "--show-toplevel").decode().strip())


# --- the working tree's contents --------------------------------------------------


def changed_paths(root: Path) -> set[str]:
    """Paths whose working-tree content may differ from the index, untracked included."""
    tokens = git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all").split(b"\0")
    paths: set[str] = set()
    index = 0
    while index < len(tokens):
        token = tokens[index]
        index += 1
        if not token:
            continue
        status, path = token[:2], token[3:].decode()
        paths.add(path.rstrip("/"))
        if status[:1] in (b"R", b"C"):
            paths.add(tokens[index].decode())
            index += 1
    return paths


def refuse_masked_entries(root: Path) -> None:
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


def submodule_entry(root: Path, path: str, recorded_oid: str) -> tuple[str, str]:
    """A submodule is bound to the commit it has checked out, and only when clean."""
    full = root / path
    if not (full / ".git").exists():
        return GITLINK, recorded_oid
    if git(full, "status", "--porcelain", "--untracked-files=all").strip():
        raise Refusal(f"submodule {path} has uncommitted changes; commit them inside it first")
    return GITLINK, git(full, "rev-parse", "HEAD").decode().strip()


def working_entry(root: Path, path: str, index_modes: dict, index_oids: dict, write: bool = False):
    """The (mode, object id) a commit of this path would record now, or None when gone."""
    full = root / path
    store = ["-w"] if write else []
    if index_modes.get(path) == GITLINK or (full.is_dir() and (full / ".git").exists()):
        return submodule_entry(root, path, index_oids.get(path, ""))
    if full.is_symlink():
        return "120000", git(
            root, "hash-object", *store, "--stdin", stdin=os.readlink(full).encode()
        ).decode().strip()
    if not full.is_file():
        return None
    mode = "100755" if os.access(full, os.X_OK) else "100644"
    return mode, git(root, "hash-object", *store, "--", path).decode().strip()


def index_contents(root: Path) -> tuple[dict[str, str], dict[str, str]]:
    contents: dict[str, str] = {}
    modes: dict[str, str] = {}
    for record in git(root, "ls-files", "--stage", "-z").split(b"\0"):
        if not record:
            continue
        meta, path = record.decode().split("\t", 1)
        mode, blob, _stage = meta.split(" ")
        contents[path] = f"{mode} {blob}"
        modes[path] = mode
    return contents, modes


def tree_contents(root: Path, write: bool = False) -> dict[str, str]:
    """{path: 'mode id'} for every file a commit of the working tree would contain."""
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
    return contents


def commit_contents(root: Path, rev: str) -> dict[str, str]:
    """{path: 'mode id'} of a commit's tree, recursively."""
    contents: dict[str, str] = {}
    for record in git(root, "ls-tree", "-r", "-z", "--full-tree", rev).split(b"\0"):
        if not record:
            continue
        meta, path = record.decode().split("\t", 1)
        mode, _kind, oid = meta.split(" ")
        contents[path] = f"{mode} {oid}"
    return contents


def tree_of(root: Path, rev: str) -> str:
    return git(root, "rev-parse", f"{rev}^{{tree}}").decode().strip()


def digest(contents: dict[str, str]) -> str:
    lines = "".join(f"{entry} {path}\n" for path, entry in sorted(contents.items()))
    return hashlib.sha256(lines.encode()).hexdigest()


def head_is_clean(root: Path) -> bool:
    return tree_contents(root) == commit_contents(root, "HEAD")


# --- reviews: immutable request, reviewer receipt ---------------------------------


def now() -> str:
    # Microseconds: `newest_receipt` takes the review that ended last, and a re-read or a
    # delta often ends within the same second as the review before it.
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def common_git_dir(root: Path) -> Path:
    common = GitPort.common_git_dir(str(root))
    if common is None:
        raise Refusal("cannot locate common git directory")
    return common


def reviews_dir(root: Path) -> Path:
    return common_git_dir(root) / "verify-reviews"


def write_json(path: Path, data: dict, exclusive: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if exclusive:
        with open(path, "x", encoding="utf-8") as handle:
            handle.write(json.dumps(data, indent=1, sort_keys=True) + "\n")
        return
    partial = path.with_name(path.name + ".partial")
    partial.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(partial, path)


def read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def snapshot_tree(root: Path, contents: dict[str, str]) -> str:
    """A git tree holding exactly these contents, kept from gc by refs/verify-reviews/."""
    index = reviews_dir(root) / f"index-{os.getpid()}"
    index.parent.mkdir(parents=True, exist_ok=True)
    env = {"GIT_INDEX_FILE": str(index)}
    try:
        git(root, "read-tree", "--empty", env=env)
        lines = "".join(
            f"{entry.split(' ')[0]} {entry.split(' ')[1]}\t{path}\n"
            for path, entry in sorted(contents.items())
        )
        git(root, "update-index", "--index-info", stdin=lines.encode(), env=env)
        return git(root, "write-tree", env=env).decode().strip()
    finally:
        index.unlink(missing_ok=True)


def request_of(root: Path, review_id: str | None) -> dict | None:
    if not review_id or not REVIEW_ID_RE.fullmatch(review_id):
        return None
    return read_json(reviews_dir(root) / f"{review_id}.json")


def receipt_of(root: Path, review_id: str | None) -> dict | None:
    if not review_id or not REVIEW_ID_RE.fullmatch(review_id):
        return None
    return read_json(reviews_dir(root) / f"{review_id}.receipt.json")


def _origin_mismatch_reason(receipt: dict, current_machine: str | None, current_git_dir: str) -> str | None:
    origin = receipt.get("origin")
    if not isinstance(origin, dict):
        return (
            "this review predates 1.23.0 (no origin recorded) and was not adopted at the upgrade "
            "(`verify-state.py adopt-old-receipts`); here it takes a full review"
        )
    orig_machine = origin.get("machine")
    orig_git_dir = origin.get("git_dir")
    if not isinstance(orig_machine, str) or not orig_machine or not isinstance(orig_git_dir, str) or not orig_git_dir:
        return "this review has an invalid origin; here it takes a full review"
    if current_machine is None:
        return "missing machine identifier (/etc/machine-id or IOPlatformUUID); cannot verify review origin"
    if orig_machine != current_machine or orig_git_dir != current_git_dir:
        return f"this review was made in {orig_machine}:{orig_git_dir}; here it takes a full review"
    return None


def newest_receipt(root: Path, checkout: Path, current_machine: str | None, current_git_dir: str) -> str | None:
    """The newest non-withdrawn ended review started from this checkout in this clone, or None."""
    found = []
    directory = reviews_dir(root)
    if not directory.is_dir():
        return None
    checkout_real = os.path.realpath(str(checkout))
    for path in directory.glob("*.receipt.json"):
        receipt = read_json(path)
        if not receipt:
            continue
        rid = receipt.get("id")
        if not isinstance(rid, str) or (directory / f"{rid}.withdrawn.json").exists():
            continue
        if _origin_mismatch_reason(receipt, current_machine, current_git_dir) is not None:
            continue
        request = request_of(root, rid)
        if not request:
            continue
        req_checkout = request.get("checkout")
        if req_checkout and (req_checkout == str(checkout) or os.path.realpath(req_checkout) == checkout_real):
            found.append((receipt.get("ended", ""), rid))
    return max(found)[1] if found else None


def tree_paths_in_sandbox(sandbox: _Sandbox, base: str | None, tree: str) -> list[str]:
    if not base:
        return sorted(sandbox.ls_tree_entries(tree))
    return sandbox.diff_paths(base, tree)


def _classify_integration(
    sandbox: _Sandbox, expected_tree: str, actual_tree: str, conflicted: list[str], parents: tuple[str, str]
) -> dict:
    """Record integration conflict class and counts on the request (landing-v2.md §4.2)."""
    exp_entries = sandbox.ls_tree_entries(expected_tree)
    act_entries = sandbox.ls_tree_entries(actual_tree)
    conflicted_set = set(conflicted)
    inputs = [sandbox.ls_tree_entries(sandbox.tree_of(c)) for c in parents] if conflicted else []
    edited_paths = set(sandbox.diff_paths(expected_tree, actual_tree))
    changed_clean_paths = sorted(edited_paths - conflicted_set)

    regions = 0
    region_lines = 0
    outside_region_changed = []
    no_markers = []
    mode_changed = []

    for path in sorted(conflicted_set):
        exp = exp_entries.get(path)
        act = act_entries.get(path)
        if exp is None or act is None:
            no_markers.append(path)
            continue
        if exp[0] != act[0]:
            mode_changed.append(path)
        if GITLINK in (exp[0], act[0]):  # a submodule's commit has no text to hold markers
            no_markers.append(path)
            continue
        exp_text = sandbox.blob_text(exp[1])
        act_text = sandbox.blob_text(act[1])
        if "\x00" in exp_text or "\x00" in act_text:
            no_markers.append(path)
            continue
        # Literal examples in a parent make a marker-based hunk count ambiguous.
        marker_prefixes = ("<<<<<<<", "=======", ">>>>>>>", "|||||||")
        if any(line.startswith(marker_prefixes) for line in act_text.splitlines()) or any(
               line.startswith(marker_prefixes)
               for entries in inputs if path in entries and entries[path][0] != GITLINK
               for line in sandbox.blob_text(entries[path][1]).splitlines()):
            no_markers.append(path)
            continue
        exp_lines = exp_text.splitlines()
        # Parse standard <<<<<<< / ======= / >>>>>>> conflict regions.
        in_region = False
        seen_sep = False
        path_regions = 0
        clean_segments: list[list[str]] = [[]]
        for line in exp_lines:
            if not in_region and line.startswith("<<<<<<<"):
                in_region = True
                seen_sep = False
                path_regions += 1
            elif in_region and not seen_sep and line.startswith("======="):
                seen_sep = True
            elif in_region and seen_sep and line.startswith(">>>>>>>"):
                in_region = False
                seen_sep = False
                clean_segments.append([])
            elif in_region:
                region_lines += 1
            else:
                clean_segments[-1].append(line)
        if path_regions == 0 or in_region:
            no_markers.append(path)
            continue
        regions += path_regions
        # Check whether every clean line outside markers appears in order in act_text.
        act_lines = act_text.splitlines()
        pos = 0
        ok_order = True
        if (act_lines[:len(clean_segments[0])] != clean_segments[0]
                or (clean_segments[-1] and act_lines[-len(clean_segments[-1]):] != clean_segments[-1])):
            ok_order = False
        for seg in clean_segments:
            for cline in seg:
                try:
                    pos = act_lines.index(cline, pos) + 1
                except ValueError:
                    ok_order = False
                    break
            if not ok_order:
                break
        if not ok_order:
            outside_region_changed.append(path)

    if not conflicted:
        cls_name = "edited-clean-merge"
    elif not changed_clean_paths and not outside_region_changed and not no_markers and not mode_changed:
        cls_name = "hunks-only"
    else:
        cls_name = "beyond-hunks"

    return {
        "class": cls_name,
        "conflictedFiles": len(conflicted),
        "conflictedRegions": regions,
        "regionLines": region_lines,
        "cleanPathsChanged": len(changed_clean_paths),
        "outsideRegionFiles": len(outside_region_changed),
        "noMarkerFiles": len(no_markers),
        "modeChangedFiles": len(mode_changed),
    }


def _same_change(root, sandbox, machine_id: str | None, finding: str, head: str, tree: str, main: str | None) -> bool:
    """Whether the open finding `finding` stands on `tree`, over where `head` left main."""
    tip = verify_verdict.main_of(str(root), main)[0]
    bases = sandbox.merge_bases(head, tip) if tip else []
    if len(bases) != 1:
        return False
    receipts = verify_verdict._load_receipts(sandbox.common_dir, machine=machine_id or "")
    return finding in {r.id for r in verify_verdict._findings_on(sandbox, receipts, bases[0], tree)}


def _question_review(
    root: Path,
    common: Path,
    kind: str,
    request: dict,
    head: str,
    machine_id: str | None,
    after: str | None,
    from_commit: str | None,
    target_commit: str | None,
    main: str | None = None,
) -> str | None:
    """Fill `request` with the trees the reviewer reads and ask the rule whether a READY end
    of it would cover the commit (§4): the refusal, or None. `main` is the commit `main_now`
    took (`--main`, else origin's default branch now), else None, when origin could not be
    asked: then the main this clone tracks. A question git does not answer raises
    `verify_verdict.Unanswered`."""
    with _Sandbox(common) as sandbox:
        if kind == "integration":
            if target_commit is None and not head_is_clean(root):
                return (
                    "an integration review reads the merge commit, so the checkout must equal "
                    "HEAD; commit or remove what differs"
                )
            parents = sandbox.parents_of(head)
            if len(parents) != 2:
                return "commit is not a merge of two parents; integration review reads a merge of main"
            ours, theirs = parents
            main_tip, ref_name = verify_verdict.main_of(str(root), main)
            if main_tip is not None and not sandbox.is_ancestor(theirs, main_tip):
                return (
                    f"the merged-in parent {theirs[:12]} is not part of {ref_name}; only an "
                    "integration of origin's default branch is accepted: merge the commit "
                    "`origin-commit.py` prints"
                )
            clean, expected, conflicted = sandbox.merge_two_parents_with_conflicts(ours, theirs)
            actual = sandbox.tree_of(head)
            if clean and actual == expected:
                return "commit is git's clean merge; no integration review needed, run `publish`"
            edited = set(sandbox.diff_paths(expected, actual))
            paths = sorted(set(conflicted) | edited) or ["(the merge commit's tree)"]
            stats = _classify_integration(sandbox, expected, actual, conflicted, (ours, theirs))
            # Only the synthetic objects are local to the sandbox. Retain them before
            # teardown so a later reviewer can read the conflict-marker side of the diff.
            packed = bounded.run(
                ["git", "pack-objects", "--stdout", "--local", "--revs"],
                LOCAL_GIT_TIMEOUT_S, cwd=sandbox._bare_dir, env=sandbox._env,
                input=(expected + "\n").encode(), text=False,
            )
            if packed.returncode:
                raise Refusal("could not retain the integration comparison tree")
            git(root, "unpack-objects", "-q", stdin=packed.stdout)
            git(root, "cat-file", "-e", expected + "^{tree}")
            request.update(
                tree=actual,
                base=expected,
                paths=paths,
                merge=head,
                parents=[ours, theirs],
                integration=stats,
            )
        else:
            if target_commit is not None:
                tree = sandbox.tree_of(head)
                contents = commit_contents(root, head)
            else:
                contents = tree_contents(root, write=True)
                tree = snapshot_tree(root, contents)

            if kind == "full":
                main_tip, ref_name = verify_verdict.main_of(str(root), main)
                if main_tip is None:
                    base_tree = None
                else:
                    bases = sandbox.merge_bases(head, main_tip)
                    if not bases:
                        return f"{head[:12]} and {ref_name} have no merge base"
                    base_tree = sandbox.tree_of(bases[0])
                    if sandbox.has_shallow_file():
                        print(
                            "note: this clone has a shallow file; `publish` refuses if any needed object is missing",
                            file=sys.stderr,
                        )
            else:  # delta
                # Determine whether this delta starts from a commit (--from or non-review rev) or a review id.
                commit_base: str | None = from_commit
                review_after: str | None = after
                if commit_base is None and review_after is not None:
                    # Positional arg: if it's not a known 16-hex review id and resolves as a commit, treat as commit base.
                    if request_of(root, review_after) is None:
                        resolved = GitPort.resolve_commit(str(root), review_after)
                        if resolved is not None:
                            commit_base = resolved
                            review_after = None

                if commit_base is not None:
                    base_oid = GitPort.resolve_commit(str(root), commit_base)
                    if not base_oid:
                        return f"base commit {commit_base!r} is not a valid commit"
                    base_tree = sandbox.tree_of(base_oid)
                    request["baseCommit"] = base_oid
                    if tree == base_tree:
                        return f"nothing changed since commit {base_oid[:12]}; if that commit is covered, run `publish`"
                else:
                    common_real = os.path.realpath(str(common))
                    review_after = review_after or newest_receipt(root, root, machine_id, common_real)
                    if review_after is None:
                        return (
                            "a delta review re-reads changes since an earlier review, and this "
                            "checkout has none that ended here; start with `review-start --full` or "
                            "`review-start --delta --from <commit>`"
                        )
                    prev_req = request_of(root, review_after)
                    prev_rec = receipt_of(root, review_after)
                    if prev_req is None or prev_rec is None:
                        return f"review {review_after} has no request or no receipt; start with `review-start --full`"
                    if (reviews_dir(root) / f"{review_after}.withdrawn.json").exists():
                        return f"review {review_after} was withdrawn; start with `review-start --full`"
                    origin_err = _origin_mismatch_reason(prev_rec, machine_id, common_real)
                    if origin_err is not None:
                        return origin_err
                    if prev_req.get("kind") == "integration" and prev_rec.get("verdict") != "READY":
                        return (
                            f"integration review {review_after} ended {prev_rec.get('verdict')}; "
                            "fix the merge commit and run `review-start --integration`"
                        )
                    base_tree = prev_req["tree"]
                    request["predecessor"] = review_after
                    if prev_rec.get("verdict") == "NEEDS_FIX" and tree != base_tree and _same_change(
                        root, sandbox, machine_id, review_after, head, tree, main
                    ):
                        # The same change on another base: its findings stand, on the trees it was shown.
                        request["ofTree"] = tree
                        tree = base_tree
                    if tree == base_tree:
                        if prev_rec.get("verdict") != "NEEDS_FIX":
                            return (
                                f"nothing changed since review {review_after}, which ended READY; "
                                "commit and run `publish`"
                            )
                        # Unchanged re-read of a NEEDS_FIX review: keep its base and paths.
                        paths = list(prev_req.get("paths") or [])
                        base_tree = prev_req.get("base")
                        request["reread"] = True
                        request.update(tree=tree, base=base_tree, paths=paths, digest=digest(contents))

            if "paths" not in request:
                paths = tree_paths_in_sandbox(sandbox, base_tree, tree)
                request.update(tree=tree, base=base_tree, paths=paths, digest=digest(contents))

        return verify_verdict.refusal_before_review(str(root), sandbox, machine_id, request, head, main)


def caller_id() -> str | None:
    """The conversation this command runs in: T3's thread, else Claude Code's session. A subagent
    shares both with the conversation that launched it."""
    return os.environ.get("T3CODE_THREAD_ID") or os.environ.get("CLAUDE_CODE_SESSION_ID") or None


def reviewer_here(request: dict, caller: str | None) -> tuple[str | None, str | None]:
    """(the identity of the reader that calls `review-end` without naming itself, why there is none).
    The provider and model come from `review-start --reader`; the last part is the task that really
    runs, so a reader started again under another request id is named as itself."""
    author, reader = request.get("startedBy"), request.get("reader")
    if caller is not None and caller == author:
        return None, (
            "this conversation started the review, so it is its author; the reader ends it (a "
            "correctness-reviewer subagent with `--reviewer native`)"
        )
    if not reader or not author or caller is None:
        return None, (
            "who read is not known here: name the run that read, "
            "`--reviewer attested:<provider>:<model>:<clientRequestId>`"
        )
    task = re.sub(r"[^\w.@/+-]", "-", unquote(caller).rsplit(":", 1)[-1])
    return f"{reader}:{task}", None


def read_paths(root: Path, tree: str, listing: str) -> list[str]:
    """The files named in `--read-list`, each one in the tree that was read; `none` says there are none."""
    if listing == "none":
        return []
    try:
        text = Path(listing).expanduser().read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise Refusal(f"--read-list {listing} could not be read ({exc.__class__.__name__})") from exc
    named = sorted({line.strip() for line in text.splitlines() if line.strip()})
    files = set(git(root, "ls-tree", "-r", "-z", "--name-only", "--full-tree", tree).decode(errors="replace").split("\0"))
    unknown = [path for path in named if path not in files]
    if unknown:
        raise Refusal(
            f"--read-list names what is no file of the tree under review: {', '.join(unknown[:5])}; "
            "one path per line, from the repository's root"
        )
    return named


def review_start(
    root: Path,
    kind: str,
    *,
    reader: str | None = None,
    after: str | None = None,
    from_commit: str | None = None,
    target_commit: str | None = None,
    main_oid: str | None = None,
) -> int:
    """`main_oid` is the main `main_now` read before the clone's lock was taken."""
    common = common_git_dir(root)
    machine_id = read_machine_id()
    review_id = os.urandom(8).hex()

    if target_commit is not None:
        head = GitPort.resolve_commit(str(root), target_commit)
        if not head:
            print(f"refused: commit {target_commit!r} is not a valid commit in this repository")
            return 1
    else:
        head = GitPort.resolve_head(str(root))
        if not head:
            print("refused: HEAD is not a valid commit")
            return 1

    request: dict = {
        "id": review_id,
        "kind": kind,
        "checkout": str(root),
        "head": head,
        "started": now(),
        "startedBy": caller_id(),
        "predecessor": None,
    }
    if reader is not None:
        if not re.fullmatch(r"attested:[A-Za-z0-9][\w.-]*(?::[\w.@/+-]+)+", reader):
            print("refused: --reader is the reader's provider and model, `attested:<provider>:<model>`")
            return 1
        request["reader"] = reader
    if target_commit is not None:
        request["commitSnapshot"] = head

    try:
        refused = _question_review(
            root, common, kind, request, head, machine_id, after, from_commit, target_commit, main_oid
        )
    except verify_verdict.Unanswered as exc:
        refused = verify_verdict.lacking_refusal([str(exc)])
    if refused is not None:
        print(f"refused: {refused}")
        return 1

    if kind == "integration":
        git(root, "update-ref", f"refs/verify-review-bases/{review_id}", request["base"])
    git(root, "update-ref", f"refs/verify-reviews/{review_id}", request["tree"])
    write_json(reviews_dir(root) / f"{review_id}.json", request)
    script = Path(__file__).resolve()
    print(
        f"review {review_id} ({kind}): tree {request['tree']}"
        + (f", base {request['base']}" if request.get("base") else "")
        + (f", after review {request['predecessor']}" if request.get("predecessor") else "")
        + (f", from commit {request['baseCommit'][:12]}" if request.get("baseCommit") else "")
    )
    if request.get("reread"):
        print(
            f"Nothing changed since review {request['predecessor']}: this re-reads its findings against "
            "the author's response to each, which the brief carries."
        )
    if request.get("integration"):
        st = request["integration"]
        print(
            f"Integration class: {st['class']} "
            f"(conflicted files={st['conflictedFiles']}, regions={st['conflictedRegions']}, "
            f"region lines={st['regionLines']}, clean paths changed={st['cleanPathsChanged']})"
        )
    print("The reviewer reads this tree, never the working tree:")
    if request.get("base"):
        print(f"  git diff --ignore-submodules=none {request['base']} {request['tree']}")
    print(f"  git show {request['tree']}:<path>    git grep <pattern> {request['tree']}")
    print(f"and ends with: python3 {script} review-end {review_id} READY|NEEDS_FIX"
          + ("" if reader else " --reviewer <identity>")
          + ("" if kind == "integration" else " --read-list <file>|none"))
    paths = request["paths"]
    print(f"Paths to read ({len(paths)}):")
    for path in paths[:200]:
        print(f"  {path}")
    if len(paths) > 200:
        listing = (
            f"git diff-tree -r --name-only --no-renames --ignore-submodules=none "
            f"{request['base']} {request['tree']}"
            if request.get("base")
            else f"git ls-tree -r --name-only {request['tree']}"
        )
        print(f"  ... and {len(paths) - 200} more: {listing}")
    return 0


def review_end(
    root: Path, review_id: str, verdict: str, reviewer: str | None = None, read_list: str | None = None
) -> int:
    request = request_of(root, review_id)
    if request is None:
        print(f"refused: no review {review_id} was started (`review-start` prints the id)")
        return 1
    if verdict not in ("READY", "NEEDS_FIX"):
        print("refused: the verdict is READY or NEEDS_FIX")
        return 1
    caller = caller_id()
    if reviewer is None:
        reviewer, why = reviewer_here(request, caller)
        if reviewer is None:
            print(f"refused: {why}")
            return 1
    if not REVIEWER_PATTERN.fullmatch(reviewer):
        print(
            "refused: --reviewer names the run that read the change: `native` for a "
            "correctness-reviewer subagent, `attested:<provider>:<model>:<clientRequestId>` for "
            "a reviewer delegated through T3, or `reader:<provider>:<model>:<session>` for a "
            "session reading another author's branch, naming the provider and model that read"
        )
        return 1
    if reviewer.startswith("attested:") and caller is not None and caller == request.get("startedBy"):
        print(
            "refused: this conversation started the review, so it is its author; the delegated reader "
            "ends it in its own thread"
        )
        return 1
    if read_list is None and request.get("kind") != "integration":
        print(
            "refused: say what else the verdict rests on: `--read-list <file>` (one path per line, each file "
            "read beyond the change) or `--read-list none`"
        )
        return 1
    if request.get("kind") == "integration" and reviewer.startswith("reader:"):
        print(
            "refused: an integration review cannot be ended as `reader`; the session that resolved "
            "the conflict is its author, so it needs `native` or `attested:<provider>:<model>:<clientRequestId>`"
        )
        return 1
    machine_id = read_machine_id()
    if machine_id is None:
        print(
            "refused: missing machine identifier (/etc/machine-id on Linux or IOPlatformUUID on macOS); "
            "cannot record receipt origin"
        )
        return 1
    common_real = os.path.realpath(str(common_git_dir(root)))
    receipt = {
        "id": review_id,
        "verdict": verdict,
        "reviewer": reviewer,
        "ended": now(),
        "tree": request["tree"],
        "origin": {
            "machine": machine_id,
            "git_dir": common_real,
        },
    }
    if read_list is not None:  # absent in an older receipt: its reader was not asked
        receipt["read"] = read_paths(root, request["tree"], read_list)
    try:
        write_json(reviews_dir(root) / f"{review_id}.receipt.json", receipt, exclusive=True)
    except FileExistsError:
        print(f"refused: review {review_id} already ended; a later reading is a new review")
        return 1
    print(f"review {review_id} ended {verdict} by {reviewer}")
    return 0


# --- adopt-old-receipts (the move from 1.22.x, plugin 1.24.0) ---------------------

# The record of a clone's one adoption, beside its receipts (no glob of the rule reads it).
OLD_RECEIPTS_ADOPTED = "old-receipts-adopted.json"


def adopt_old_receipts(root: Path) -> int:
    """Give every receipt of this clone that names no `origin` this clone's place: the
    machine's identifier and the real common git directory, as `review-end` writes them
    since 1.23.0, beside the time of the adoption. A receipt ended before 1.23.0 names no
    place, and the rule believes none without one, so without this every review ended
    before the upgrade would take a full review again.

    The command asserts that those reviews were made here, which nothing in an old receipt
    shows: it is run in the clone where they were made, as 1.22.x believed them there. Where
    a clone was moved or copied before it runs, the place it is run takes them, as 1.22.x
    took them anywhere.

    It runs once per clone, before the clone's first `withdraw`: a withdrawal marks only
    the receipts the rule believes, so a receipt without an origin is never marked, and
    adopting it after a withdrawal would bring back a review that withdrawal took away. So
    it refuses where a mark or a hold stands, and after its one run (`OLD_RECEIPTS_ADOPTED`
    records it) it adopts nothing more: a receipt without an origin ended since takes a full
    review. A `withdraw` that marked nothing leaves no trace here, so the upgrade runs this
    before the new plugin can run in the clone."""
    directory = reviews_dir(root)
    stamp = directory / OLD_RECEIPTS_ADOPTED
    done = read_json(stamp)
    if stamp.exists():
        print(
            f"refused: this clone adopted its old receipts at {(done or {}).get('at', 'an unreadable time')}; "
            "a receipt without an origin ended since takes a full review"
        )
        return 1
    if directory.is_dir() and (any(directory.glob("*.withdrawn.json")) or any(directory.glob("*.hold.json"))):
        print(
            "refused: a withdrawal has run in this clone, and it could not mark receipts without an "
            "origin; adopting them now could bring back a withdrawn review, so they take a full review"
        )
        return 1
    machine_id = read_machine_id()
    if machine_id is None:
        print(
            "refused: missing machine identifier (/etc/machine-id on Linux or IOPlatformUUID on macOS); "
            "cannot record receipt origin"
        )
        return 1
    common_real = os.path.realpath(str(common_git_dir(root)))
    adopted = 0
    at = now()
    for path in sorted(directory.glob("*.receipt.json")) if directory.is_dir() else []:
        receipt = read_json(path)
        if receipt is None or "origin" in receipt:
            continue
        receipt["origin"] = {"machine": machine_id, "git_dir": common_real}
        receipt["adopted"] = at
        write_json(path, receipt)
        adopted += 1
    write_json(stamp, {"at": at, "machine": machine_id, "git_dir": common_real, "adopted": adopted}, exclusive=True)
    print(f"adopted {adopted} receipt(s) without an origin as made at {machine_id}:{common_real}")
    return 0


# --- adopt-squash (prints the command; never runs git merge itself, §6 & §12) -----


def is_repo(text: str) -> bool:
    return re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", text) is not None


def is_ancestor(root: Path, ancestor: str, rev: str) -> bool:
    return (
        bounded.run(
            ["git", "merge-base", "--is-ancestor", ancestor, rev],
            LOCAL_GIT_TIMEOUT_S,
            cwd=root,
        ).returncode
        == 0
    )


def is_commit(root: Path, oid: str) -> bool:
    return (
        bounded.run(
            ["git", "cat-file", "-e", f"{oid}^{{commit}}"],
            LOCAL_GIT_TIMEOUT_S,
            cwd=root,
        ).returncode
        == 0
    )


def merged_prs(root: Path, branch: str, repo: str):
    command = [
        "gh", "pr", "list", "-R", repo, "--head", branch, "--state", "merged",
        "--limit", str(MERGED_PR_LIMIT), "--json", "number,headRefOid,mergeCommit,mergedAt",
    ]
    out = bounded.run(command, GH_CALL_TIMEOUT_S, cwd=root)
    if out.timed_out:
        return None, "`gh pr list` did not answer (TimeoutExpired)"
    if out.returncode != 0:
        return None, f"`gh pr list` failed: {(out.stderr.strip().splitlines() or ['no output'])[-1]}"
    try:
        rows = json.loads(out.stdout)
    except ValueError:
        return None, "`gh pr list` printed no JSON"
    prs = sorted(
        (
            (
                str(row.get("mergedAt") or ""),
                int(row["number"]),
                str(row["headRefOid"]),
                str((row.get("mergeCommit") or {}).get("oid") or ""),
            )
            for row in rows
            if row.get("number") and row.get("headRefOid")
        ),
        reverse=True,
    )
    note = (
        f"read the newest {MERGED_PR_LIMIT} merged PRs of {branch}; an older one is not considered"
        if len(rows) >= MERGED_PR_LIMIT
        else None
    )
    return [(number, head, squash) for _merged, number, head, squash in prs if squash], note


def check_direct(root: Path, commit: str, base: str) -> int:
    """Bind the unqueued push to the clean validated commit and the main it integrated: `base`
    is the id `origin-commit.py` printed, and must be where origin's default branch is now
    (asked of origin, never read from a ref another worktree's fetch moves)."""
    if not all(verify_verdict._is_full_oid(oid) for oid in (commit, base)):
        raise Refusal("supply the full validated commit and fetched main IDs")
    if git(root, "rev-parse", "--verify", "HEAD").decode().strip() != commit:
        raise Refusal("HEAD moved, integrate and validate again")
    tip, branch, why, _git_failed = origin_tip.current(cwd=str(root))
    if tip is None:
        raise Refusal(f"origin's default branch could not be read: {why}")
    if tip != base:
        raise Refusal(
            f"origin's {branch} is at {tip[:12]}, not {base[:12]}; merge the commit "
            "`origin-commit.py` prints and validate again"
        )
    if not head_is_clean(root) or not is_ancestor(root, base, commit):
        raise Refusal("the validated checkout must equal the commit and include fetched main")
    result = covers(str(root), commit, base)
    if not result["covered"]:
        raise Refusal(result["reason"])
    print(f"covered commit={commit} base={base}")
    return 0


def adopt_squash(root: Path, repo: str, main: str | None = None) -> int:
    """Print the `git merge -s ours` command for this branch's qualifying squash-merged PRs,
    judged against `main` (`--main`, the id `origin-commit.py` printed), else origin's default
    branch as `main_now` reads it."""
    branch = git(root, "branch", "--show-current").decode().strip()
    if not branch:
        print("refused: HEAD is detached; adopt-squash runs on the branch being shipped")
        return 1
    main_tip, refused = main_now(root, main)
    if refused is not None:
        print(f"refused: {refused}")
        return 1
    if main_tip is not None:
        main_ref = f"main {main_tip[:12]}"
    else:
        main_ref, main_tip, _ = GitPort.tracking_tip(str(root))
    if not main_ref or not main_tip:
        print(f"refused: no main could be read; {verify_verdict.NO_MAIN_CURE}")
        return 1
    if is_ancestor(root, "HEAD", main_tip):
        print(f"adopt nothing: {branch} is already part of the fetched default branch")
        return 0
    if bounded.run(["git", "diff", "--cached", "--quiet"], LOCAL_GIT_TIMEOUT_S, cwd=root).returncode != 0:
        print("refused: changes are staged; commit them first, so that the adoption changes no file")
        return 1
    prs, note = merged_prs(root, branch, repo)
    if prs is None:
        print(
            f"adopt nothing: {note}. Merging main in may then report this branch's merged "
            "changes as conflicts"
        )
        return 0
    if note:
        print(note)
    planned_squashes: list[str] = []
    reported = 0
    for number, head, squash in prs:
        if not is_commit(root, squash):
            print(
                f"#{number} not adoptable: its squash commit {squash[:12]} is not in this clone; "
                f"`origin-commit.py --commit {squash}` fetches it"
            )
            reported += 1
            continue
        if is_ancestor(root, squash, "HEAD") or any(is_ancestor(root, squash, s) for s in planned_squashes):
            continue
        if not is_ancestor(root, squash, main_tip):
            print(f"#{number} not adoptable: its merge commit {squash[:12]} is not part of {main_ref}")
            reported += 1
            continue
        if not is_commit(root, head) or not is_ancestor(root, head, "HEAD"):
            print(f"#{number} not adoptable: its head {head[:12]} is not in this branch's history")
            reported += 1
            continue
        if tree_of(root, head) != tree_of(root, squash):
            print(
                f"#{number} not adoptable: main's squash commit {squash[:12]} does not have the tree of "
                f"the PR's head {head[:12]} (main moved after the head's last integration), so "
                "recording it as merged could drop main's changes"
            )
            reported += 1
            continue
        planned_squashes.append(squash)
        print(
            f"adopt #{number}: main's squash commit {squash[:12]} has the exact tree of this "
            f"branch's {head[:12]}; run:"
        )
        print(
            f'  git merge --no-ff -s ours --no-edit -m "chore: adopt squash-merged #{number}" {squash}'
        )
    if not planned_squashes and not reported:
        print(
            f"adopt nothing: no merged PR of {branch} is missing from it"
            if prs
            else f"adopt nothing: no PR with {branch} as its head was merged"
        )
    return 0


# --- CLI parsing ------------------------------------------------------------------


def print_holds(root: Path) -> None:
    """Each standing hold of this clone, at the head of the command's answer (landing-v2.md
    §8, "Never silent"); `publish` and `withdraw` name them in their own answers."""
    for line in verify_verdict.hold_lines(verify_verdict.standing_holds(common_git_dir(root))):
        print(line)


def _one_at_a_time(root: Path, command: str, run) -> int:
    """A command that writes a review runs under `verify_verdict.clone_lock`; taken, it
    answers `busy` (exit 9), as `publish` and `withdraw` do. Either answer names the standing
    holds first: reading them needs no lock."""
    with verify_verdict.clone_lock(common_git_dir(root), command) as busy:
        print_holds(root)
        if busy is not None:
            print(f"busy: {busy}")
            return 9
        return run()


def _usage() -> int:
    print(
        "usage: verify-state.py "
        "review-start --full [--main <commit>] [--commit <rev>] [--reader <provider and model>] | "
        "review-start --delta [<review id> | --from <rev>] [--main <commit>] [--commit <rev>] | "
        "review-start --integration [--main <commit>] [--commit <rev>] | "
        "review-end <id> READY|NEEDS_FIX [--reviewer <identity>] --read-list <file>|none | "
        "publish [<commit>] | "
        "withdraw <commit> --reason <text> | "
        "check-direct <commit> <fetched-main> | adopt-squash --repo <owner/name> [--main <commit>] | "
        "adopt-old-receipts\n"
        "--main is the commit `origin-commit.py` prints (origin's default branch, fetched by id); "
        "withdraw judges the commit in this clone: fetch it first (`origin-commit.py --commit <commit>`), "
        "or the withdrawal stops and holds every review here until it is run again",
        file=sys.stderr,
    )
    return 2


def _parse_review_start(args: list[str]) -> dict | None:
    if not args or args[0] not in ("--full", "--delta", "--integration"):
        return None
    kind = args[0][2:]
    rest = args[1:]
    after: str | None = None
    from_commit: str | None = None
    target_commit: str | None = None
    main: str | None = None
    reader: str | None = None
    i = 0
    while i < len(rest):
        tok = rest[i]
        if tok == "--reader":
            if i + 1 >= len(rest) or reader is not None:
                return None
            reader = rest[i + 1]
            i += 2
            continue
        if tok == "--main":
            if i + 1 >= len(rest) or main is not None:
                return None
            main = rest[i + 1]
            i += 2
        elif tok == "--commit":
            if i + 1 >= len(rest) or target_commit is not None:
                return None
            target_commit = rest[i + 1]
            i += 2
        elif tok == "--from" and kind == "delta":
            if i + 1 >= len(rest) or from_commit is not None or after is not None:
                return None
            from_commit = rest[i + 1]
            i += 2
        elif not tok.startswith("-") and kind == "delta" and after is None and from_commit is None:
            after = tok
            i += 1
        else:
            return None
    return {"kind": kind, "after": after, "from_commit": from_commit, "target_commit": target_commit, "main": main,
            "reader": reader}


def _parse_review_end(args: list[str]) -> dict | None:
    """`<id> <verdict>`, then `--reviewer` and `--read-list`, each at most once."""
    if len(args) < 2 or len(args) % 2 or args[0].startswith("-"):
        return None
    options = dict(zip(args[2::2], args[3::2]))
    if len(options) * 2 != len(args) - 2 or not options.keys() <= {"--reviewer", "--read-list"}:
        return None
    return {"review_id": args[0], "verdict": args[1], "reviewer": options.get("--reviewer"),
            "read_list": options.get("--read-list")}


def main(argv: list[str]) -> int:
    args = argv[1:]
    try:
        if args[:1] == ["publish"] and len(args) in (1, 2):
            commit = args[1] if len(args) == 2 else None
            code, lines = publish_cli(os.getcwd(), commit)
            for line in lines:
                print(line)
            return code
        if args[:1] == ["withdraw"] and len(args) == 4 and args[2] == "--reason":
            code, lines = withdraw_cli(os.getcwd(), args[1], args[3])
            for line in lines:
                print(line)
            return code
        if args[:1] == ["review-start"]:
            parsed = _parse_review_start(args[1:])
            if parsed is None:
                return _usage()
            root = toplevel()
            # Before the lock: asking origin can take its whole bound, and needs no lock.
            main_oid, refused = main_now(root, parsed.pop("main"))
            if refused is not None:
                print_holds(root)
                print(f"refused: {refused}")
                return 1
            return _one_at_a_time(
                root, " ".join(args), lambda: review_start(root, **parsed, main_oid=main_oid)
            )
        if args[:1] == ["review-end"]:
            ended = _parse_review_end(args[1:])
            if ended is None:
                return _usage()
            root = toplevel()
            return _one_at_a_time(root, " ".join(args), lambda: review_end(root, **ended))
        if len(args) == 3 and args[0] == "check-direct":
            root = toplevel()
            print_holds(root)
            return check_direct(root, args[1], args[2])
        if len(args) in (3, 5) and args[:2] == ["adopt-squash", "--repo"] and is_repo(args[2]) and (
            len(args) == 3 or args[3] == "--main"
        ):
            root = toplevel()
            print_holds(root)
            return adopt_squash(root, args[2], args[4] if len(args) == 5 else None)
        if args == ["adopt-old-receipts"]:
            root = toplevel()
            return _one_at_a_time(root, "adopt-old-receipts", lambda: adopt_old_receipts(root))
    except Refusal as refusal:
        print(f"refused: {refusal}")
        return 1
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or b"").decode(errors="replace").strip()
        print(f"refused: `{' '.join(error.cmd)}` failed: {detail}")
        return 1
    return _usage()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
