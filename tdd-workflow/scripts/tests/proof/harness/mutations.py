"""The earlier forms of the rule (INTERFACE.md section 6), applied to the rule from outside.

Each mutation is a named list of exact text replacements. They are applied in order to a
copy of `verify_verdict.py` in a temporary directory under /tmp, and that copy is loaded in
the rule's place. A replacement whose old text is not found exactly once makes the
mutation red by its name: it does not apply. The rule itself has no switch for any of them.
"""

import importlib.util
import re
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[3]
RULE = SCRIPTS / "verify_verdict.py"


class DoesNotApply(Exception):
    """A replacement's old text is not in the rule exactly once."""


# 1.22.1's integration requests name the review they followed as `coveringReview`; the
# rule no longer reads it, so the two forms that did read it carry it again.
COVERING_REVIEW = [
    ("    reviewer: str\n    ended: str\n",
     "    reviewer: str\n    ended: str\n    covering_review: str | None = None\n"),
    ('        ended=ended if isinstance(ended, str) else "",\n',
     '        ended=ended if isinstance(ended, str) else "",\n'
     '        covering_review=request.get("coveringReview")\n'
     '        if isinstance(request.get("coveringReview"), str)\n'
     '        else None,\n'),
]

TREE_BINDS = '''def _predecessor_chain_to_full(receipts, start_id):
    """1.22.1: follow predecessors (an integration's covered review) down to a full review."""
    chain, seen, cur_id = [], set(), start_id
    while cur_id:
        if cur_id in seen or cur_id not in receipts:
            return None
        seen.add(cur_id)
        cur = receipts[cur_id]
        chain.append(cur_id)
        if cur.kind == "full":
            return chain[::-1]
        cur_id = (cur.covering_review or cur.predecessor) if cur.kind == "integration" else cur.predecessor
    return None


def _covers_tree_binds(sandbox, receipts, commit, base, depth, in_progress):
    """1.22.1's rule: the tree binds; no base is compared."""
    if commit in in_progress:
        return _not_covered("cycle in commit ancestry")
    tree = sandbox.tree_of(commit)
    if tree is None:
        return _not_covered(f"commit {commit} not found in object store")
    in_progress.add(commit)
    try:
        for rid, r in receipts.items():
            if r.verdict == "READY" and r.kind in ("full", "delta") and r.tree == tree:
                chain = _predecessor_chain_to_full(receipts, rid)
                if chain is not None:
                    return _Coverage(covered=True, rule=1, how="reviewed", receipts=chain,
                                     reason=f"tree matches READY receipt {rid}")
        parents = sandbox.parents_of(commit)
        if parents is not None and len(parents) == 2 and depth > 0:
            p1, p2 = parents
            ok_main, on_main = sandbox.is_ancestor(p2, base)
            if ok_main and on_main:
                cov_p1 = _covers_tree_binds(sandbox, receipts, p1, base, depth - 1, in_progress)
                if cov_p1.covered:
                    ok_m, clean, merged = sandbox.merge_two_parents(p1, p2)
                    if ok_m and clean and merged == tree:
                        return _Coverage(covered=True, rule=2, how="clean merge of main",
                                         receipts=list(cov_p1.receipts),
                                         reason="clean merge of main onto a covered commit")
                    for rid, r in receipts.items():
                        if (r.kind == "integration" and r.verdict == "READY"
                                and r.merge == commit and r.tree == tree):
                            return _Coverage(covered=True, rule=3, how="reviewed integration",
                                             receipts=_dedup_preserve(cov_p1.receipts + [rid]),
                                             reason=f"integration receipt {rid} names the merge")
        for rid, r in receipts.items():
            if (r.kind == "integration" and r.verdict == "READY"
                    and r.merge == commit and r.tree == tree):
                return _Coverage(covered=True, rule=3, how="reviewed integration",
                                 receipts=[rid], reason=f"integration receipt {rid} names the commit")
        return _not_covered("no READY receipt covers this tree")
    finally:
        in_progress.discard(commit)


def _evaluate_covers('''

FIRST_READ_RESTORE = """        return _restore_overwritten_withdrawal(
            head,
            _overwritten_failure_description(statuses),
            server,
            how=cov.how,
            receipts=cov_receipts,
            branch=branch,
            open_head_prs=open_head_prs,
            posted_before=False,
        )
"""

WITHDRAWN_UNPOSTED = """        return _PublishResult(
            outcome="withdrawn",
            posted=False,
            how=cov.how,
            receipts=cov_receipts,
            head=head,
            branch=branch,
            open_head_prs=open_head_prs,
            reason="verify/verdict has a failure (withdrawn); final for this commit",
        )
"""

FIRST_READ = """    newest = _newest_verdict_status(statuses)
    if _has_verdict_failure(statuses):
        if newest is not None and newest.get("state") == "failure":
            return _PublishResult(
                outcome="withdrawn",
                posted=False,
                how=cov.how,
                receipts=cov_receipts,
                head=head,
                branch=branch,
                open_head_prs=open_head_prs,
                reason="verify/verdict has a failure (withdrawn); final for this commit",
            )
""" + FIRST_READ_RESTORE

# The open-heads step judges each green open head by coverage (since 8803365 again its
# own, the readback judging nothing).
JUDGED_BY_COVERAGE = """                    cov_unmarked = _evaluate_covers(sandbox, receipts_unmarked, head_oid, base)
                    cov_current = _evaluate_covers(sandbox, receipts_current, head_oid, base)
                    if cov_unmarked.covered and not cov_current.covered:
                        to_fail.append(head_oid)
                    elif cov_current.covered:
                        kept.append(head_oid)
                    else:
                        not_judged_here(head_oid, read)
"""

NEEDS_FIX_LINK = ('        return nxt.kind == "delta" and nxt.predecessor == prev.id '
                  'and nxt.base == prev.tree\n')

# The re-read lineage's walk (b5748a3): a review continuing a NEEDS_FIX with that review's
# own two trees stands in its place, and the chain names both.
REREAD_LINEAGE = """    lineage = [r.id]
    cur = r
    while cur.kind == "delta" and cur.predecessor in receipts and cur.predecessor not in lineage:
        link = receipts[cur.predecessor]
        if not (
            link.kind in ("full", "delta")
            and link.verdict == "NEEDS_FIX"
            and link.base == cur.base
            and link.tree == cur.tree
        ):
            break
        lineage.insert(0, link.id)
        cur = link
    return lineage
"""

MUTATIONS = {
    "tree-binds": [
        ('    reviewer: str\n'
         '    ended: str\n',
         '    reviewer: str\n'
         '    ended: str\n'
         '    covering_review: str | None = None\n'),
        ('        ended=ended if isinstance(ended, str) else "",\n',
         '        ended=ended if isinstance(ended, str) else "",\n'
         '        covering_review=request.get("coveringReview")\n'
         '        if isinstance(request.get("coveringReview"), str)\n'
         '        else None,\n'),
        ('def _evaluate_covers(\n',
         'def _predecessor_chain_to_full(receipts, start_id):\n'
         '    """1.22.1: follow predecessors (an integration\'s covered review) down to a full '
         'review."""\n'
         '    chain, seen, cur_id = [], set(), start_id\n'
         '    while cur_id:\n'
         '        if cur_id in seen or cur_id not in receipts:\n'
         '            return None\n'
         '        seen.add(cur_id)\n'
         '        cur = receipts[cur_id]\n'
         '        chain.append(cur_id)\n'
         '        if cur.kind == "full":\n'
         '            return chain[::-1]\n'
         '        cur_id = (cur.covering_review or cur.predecessor) if cur.kind == "integration" '
         'else cur.predecessor\n'
         '    return None\n'
         '\n'
         '\n'
         'def _covers_tree_binds(sandbox, receipts, commit, base, depth, in_progress):\n'
         '    """1.22.1\'s rule: the tree binds; no base is compared."""\n'
         '    if commit in in_progress:\n'
         '        return _not_covered("cycle in commit ancestry")\n'
         '    in_progress.add(commit)\n'
         '    try:\n'
         '        tree = sandbox.tree_of(commit)\n'
         '        for rid, r in receipts.items():\n'
         '            if r.verdict == "READY" and r.kind in ("full", "delta") and r.tree == '
         'tree:\n'
         '                chain = _predecessor_chain_to_full(receipts, rid)\n'
         '                if chain is not None:\n'
         '                    return _Coverage(covered=True, rule=1, how="reviewed", '
         'receipts=chain,\n'
         '                                     reason=f"tree matches READY receipt {rid}")\n'
         '        parents = sandbox.parents_of(commit)\n'
         '        if len(parents) == 2 and depth > 0:\n'
         '            p1, p2 = parents\n'
         '            if sandbox.is_ancestor(p2, base):\n'
         '                cov_p1 = _covers_tree_binds(sandbox, receipts, p1, base, depth - 1, '
         'in_progress)\n'
         '                if cov_p1.covered:\n'
         '                    clean, merged = sandbox.merge_two_parents(p1, p2)\n'
         '                    if clean and merged == tree:\n'
         '                        return _Coverage(covered=True, rule=2, how="clean merge of '
         'main",\n'
         '                                         receipts=list(cov_p1.receipts),\n'
         '                                         reason="clean merge of main onto a covered '
         'commit")\n'
         '                    for rid, r in receipts.items():\n'
         '                        if (r.kind == "integration" and r.verdict == "READY"\n'
         '                                and r.merge == commit and r.tree == tree):\n'
         '                            return _Coverage(covered=True, rule=3, how="reviewed '
         'integration",\n'
         '                                             receipts=_dedup_preserve(cov_p1.receipts + '
         '[rid]),\n'
         '                                             reason=f"integration receipt {rid} names '
         'the merge")\n'
         '        for rid, r in receipts.items():\n'
         '            if (r.kind == "integration" and r.verdict == "READY"\n'
         '                    and r.merge == commit and r.tree == tree):\n'
         '                return _Coverage(covered=True, rule=3, how="reviewed integration",\n'
         '                                 receipts=[rid], reason=f"integration receipt {rid} '
         'names the commit")\n'
         '        return _not_covered("no READY receipt covers this tree")\n'
         '    except Unanswered as exc:\n'
         '        return _not_covered(str(exc))\n'
         '    finally:\n'
         '        in_progress.discard(commit)\n'
         '\n'
         '\n'
         'def _evaluate_covers(\n'),
        ('    return _covers_at(sandbox, receipts, commit, base, {}, set(), {})\n',
         '    return _covers_tree_binds(sandbox, receipts, commit, base, MERGE_DEPTH, set())\n'),
    ],
    "tracking-ref-base": [
        ('    base = cmp.get("merge_base") if isinstance(cmp, dict) else None\n',
         '    tracking = GitPort.resolve_commit(str(sandbox.common_dir), f"refs/remotes/origin/{branch}")\n'
         '    base = sandbox.unique_merge_base(tracking, commit) if tracking else None\n'
         '    if base is None:\n'
         '        return _BaseResolution(status="refused", reason="no unique merge base with the tracking ref")\n'
         '    return _BaseResolution(status="ok", base=base)\n'),
    ],
    "merge-in-clone": [
        ('        res = self.git("merge-tree", "--write-tree", "--name-only", "--no-messages", '
         'p1, p2)\n',
         '        written = Path(self._tmp.name) / "clone-objects"\n'
         '        written.mkdir(exist_ok=True)\n'
         '        env = {k: v for k, v in os.environ.items() if k not in (\n'
         '            "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",\n'
         '            "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES")}\n'
         '        env["GIT_OBJECT_DIRECTORY"] = str(written)\n'
         '        env["GIT_ALTERNATE_OBJECT_DIRECTORIES"] = str(self.common_dir / "objects")\n'
         '        res = bounded.run(\n'
         '            ["git", "merge-tree", "--write-tree", "--name-only", "--no-messages", p1, '
         'p2],\n'
         '            GIT_TIMEOUT_S,\n'
         '            cwd=self.common_dir.parent,\n'
         '            env=env,\n'
         '        )\n'),
    ],
    "integration-in-chain": COVERING_REVIEW + [
        ('def _can_follow(prev: _Receipt, nxt: _Receipt) -> bool:\n'
         '    """Whether receipt `nxt` may immediately follow `prev` in a read chain (§4)."""\n'
         '    if nxt.kind == "integration":\n'
         '        return False\n',
         'def _can_follow(prev: _Receipt, nxt: _Receipt, sandbox=None) -> bool:\n'
         '    """Whether receipt `nxt` may immediately follow `prev` in a read chain (§4)."""\n'
         '    if nxt.kind == "integration":\n'
         '        if prev.verdict == "NEEDS_FIX" and nxt.predecessor != prev.id:\n'
         '            return False\n'
         '        return (\n'
         '            nxt.base == prev.tree\n'
         '            or prev.id in (nxt.covering_review, nxt.predecessor)\n'
         '            or (len(nxt.parents) == 2 and sandbox.tree_of(nxt.parents[0]) == prev.tree)\n'
         '        )\n'),
        ('    receipts: dict[str, _Receipt], start_tree: str, target_tree: str, *, every: bool = '
         'False\n'
         ') -> list[str] | None:\n',
         '    receipts: dict[str, _Receipt], start_tree: str, target_tree: str, sandbox=None, *, '
         'every: bool = False\n'
         ') -> list[str] | None:\n'),
        ('        if r.kind in ("full", "delta") and r.base == start_tree:\n',
         '        if (r.kind in ("full", "delta") and r.base == start_tree) or (\n'
         '            r.kind == "integration"\n'
         '            and (r.base == start_tree or (\n'
         '                len(r.parents) == 2 and sandbox.tree_of(r.parents[0]) == start_tree))\n'
         '        ):\n'),
        ("            if any(_can_follow(prev, receipts[link]) for link in lineages[rid]):\n",
         "            if any(_can_follow(prev, receipts[link], sandbox) for link in lineages[rid]):\n"),
        ('            chain_cache[ckey] = _find_read_chain(receipts, start_t, target_t, '
         'every=every)\n',
         '            chain_cache[ckey] = _find_read_chain(receipts, start_t, target_t, sandbox, '
         'every=every)\n'),
    ],
    # Rule 3's match is one helper since e160075, used by `covers` and by `withdraw`: it is
    # handed the merge and its parents, and compares those instead of the tree.
    "rule3-no-base": [
        ("def _integration_reviews(receipts: dict[str, _Receipt], merged_tree: str, "
         "commit_tree: str) -> list[str]:\n",
         "def _integration_reviews(receipts, merged_tree, commit_tree, merge, parents):\n"),
        ("        and r.base == merged_tree\n",
         "        and r.merge == merge\n        and list(r.parents) == list(parents)\n"),
        ("                            for rid in _integration_reviews(receipts, merged_tree, "
         "commit_tree):\n",
         "                            for rid in _integration_reviews(receipts, merged_tree, "
         "commit_tree, commit, [p1, p2]):\n"),
    ],
    "withdraw-by-ancestry": [
        ('                if receipts_current is None:\n'
         '                    return "cannot", cannot_judge, read\n'
         '                if _evaluate_covers(sandbox, receipts_current, head_oid, '
         'base).covered:\n'
         '                    return "kept", None, read\n'
         '                with_marks = _evaluate_covers(sandbox, '
         '_without_holds(receipts_current), head_oid, base)\n'
         '                holding = _holding(receipts_current, with_marks.receipts) if '
         'with_marks.covered else []\n'
         '                if holding:\n'
         '                    return "pending", holding[0], read\n'
         '                if with_marks.covered or with_marks.unanswered:\n'
         '                    # Covered with the marks, or perhaps by a way through what git did '
         'not\n'
         '                    # answer: it needs no withdrawn review git showed, so it is held up '
         'while a\n'
         '                    # hold stands and never failed (*Held* (ii)).\n'
         '                    return "cannot", cannot_judge, read\n'
         '                cov_free = _evaluate_covers(sandbox, _as_if_unmarked(receipts_current), '
         'head_oid, base)\n'
         '                if cov_free.covered:\n'
         '                    return "failure", None, read\n'
         '                if cov_free.unanswered:\n'
         '                    return "cannot", cannot_judge, read\n'
         '                return "not_judged", None, read\n',
         '                try:\n'
         '                    contains = sandbox.is_ancestor(commit, head_oid)\n'
         '                except Unanswered:\n'
         '                    return "not_judged", None, read\n'
         '                return ("failure" if contains else "kept"), None, read\n'),
    ],
    "withdraw-by-description": [
        ('                if receipts_current is None:\n'
         '                    return "cannot", cannot_judge, read\n'
         '                if _evaluate_covers(sandbox, receipts_current, head_oid, '
         'base).covered:\n'
         '                    return "kept", None, read\n'
         '                with_marks = _evaluate_covers(sandbox, '
         '_without_holds(receipts_current), head_oid, base)\n'
         '                holding = _holding(receipts_current, with_marks.receipts) if '
         'with_marks.covered else []\n'
         '                if holding:\n'
         '                    return "pending", holding[0], read\n'
         '                if with_marks.covered or with_marks.unanswered:\n'
         '                    # Covered with the marks, or perhaps by a way through what git did '
         'not\n'
         '                    # answer: it needs no withdrawn review git showed, so it is held up '
         'while a\n'
         '                    # hold stands and never failed (*Held* (ii)).\n'
         '                    return "cannot", cannot_judge, read\n'
         '                cov_free = _evaluate_covers(sandbox, _as_if_unmarked(receipts_current), '
         'head_oid, base)\n'
         '                if cov_free.covered:\n'
         '                    return "failure", None, read\n'
         '                if cov_free.unanswered:\n'
         '                    return "cannot", cannot_judge, read\n'
         '                return "not_judged", None, read\n',
         '                try:\n'
         '                    named = _newest_verdict_status(server.statuses(head_oid)) or {}\n'
         '                except Exception as exc:\n'
         '                    if _is_error(exc, "Unread"):\n'
         '                        return "unread", f"statuses({head_oid[:12]}) failed: {exc}", '
         'read\n'
         '                    raise\n'
         '                if any(rid in (named.get("description") or "") for rid in '
         'marked_written):\n'
         '                    return "failure", None, read\n'
         '                return "kept", None, read\n'),
    ],
    "chain-by-pointer": [
        (NEEDS_FIX_LINK,
         '        return nxt.kind == "delta" and nxt.predecessor == prev.id\n'),
        ("    return nxt.base == prev.tree\n",
         '    return nxt.base == prev.tree or (nxt.kind == "delta" and nxt.predecessor == prev.id)\n'),
    ],
    "adjacent-without-continuing": [
        (NEEDS_FIX_LINK,
         "        return nxt.base == prev.tree and (\n"
         '            (nxt.kind == "delta" and nxt.predecessor == prev.id) or nxt.verdict == "READY"\n'
         "        )\n"),
    ],
    "receipt-believed-anywhere": [
        ('        origin = receipt.get("origin")\n'
         "        if not isinstance(origin, dict):\n"
         "            if skipped_origins is not None:\n"
         '                skipped_origins.append(f"{rid} (no origin)")\n'
         "            continue\n"
         '        orig_machine = origin.get("machine")\n'
         '        orig_git_dir = origin.get("git_dir")\n'
         "        if (\n"
         "            not isinstance(orig_machine, str)\n"
         "            or not orig_machine\n"
         "            or not isinstance(orig_git_dir, str)\n"
         "            or not orig_git_dir\n"
         "        ):\n"
         "            if skipped_origins is not None:\n"
         '                skipped_origins.append(f"{rid} (invalid origin)")\n'
         "            continue\n"
         "        if orig_machine != machine or orig_git_dir != common_dir_real:\n"
         "            if skipped_origins is not None:\n"
         '                skipped_origins.append(f"{rid} @ {orig_machine}:{orig_git_dir}")\n'
         "            continue\n",
         ""),
    ],
    "withdraw-needs-receipt": [
        ('    # Step 1 (What it posts first): post failure on the named commit before any mark.\n',
         '    if resolved_machine is None:\n'
         '        return reply("refused", msg="missing machine identifier; no receipt read")\n'
         '    with _Sandbox(common_dir) as sandbox:\n'
         '        if not sandbox.is_commit(commit):\n'
         '            return reply("refused", msg=f"commit {commit[:12]} is not in this clone")\n'
         '        try:\n'
         '            needed_branch = server.default_branch()\n'
         '        except Exception as exc:\n'
         '            if _is_error(exc, "Unread"):\n'
         '                return reply("unread", msg=f"default_branch failed: {exc}")\n'
         '            raise\n'
         '        needed_base = _resolve_base_with_server(sandbox, needed_branch, commit, '
         'server)\n'
         '        if needed_base.status == "unread":\n'
         '            return reply("unread", msg=needed_base.reason)\n'
         '        if needed_base.status != "ok" or needed_base.base is None:\n'
         '            return reply("refused", msg=needed_base.reason)\n'
         '        needed = _receipts_to_mark(\n'
         '            sandbox, common_dir, commit, needed_base.base, machine=resolved_machine\n'
         '        )\n'
         '        if needed.kind != "marked":\n'
         '            return reply("refused", msg=needed.detail)\n'
         '\n'
         '    # Step 1 (What it posts first): post failure on the named commit before any mark.\n'),
    ],
    "withdraw-own-receipts": [
        ('    unanswered: tuple[str, ...] = ()  # what git did not answer: the judgement stopped '
         'there\n',
         '    unanswered: tuple[str, ...] = ()  # what git did not answer: the judgement stopped '
         'there\n'
         '    own_receipts: tuple = ()\n'),
        ('                receipts=list(direct_chain),\n',
         '                receipts=list(direct_chain),\n'
         '                own_receipts=tuple(direct_chain),\n'),
        ('                        receipts=_dedup_preserve(cov_anc.receipts + chain),\n',
         '                        receipts=_dedup_preserve(cov_anc.receipts + chain),\n'
         '                        own_receipts=tuple(chain),\n'),
        ('                                    receipts=_dedup_preserve(cov_p1.receipts + [rid]),\n',
         '                                    receipts=_dedup_preserve(cov_p1.receipts + [rid]),\n'
         '                                    own_receipts=(rid,),\n'),
        ('        taken.extend(rid for rid in cov.receipts if rid not in taken)\n',
         '        taken.extend(rid for rid in cov.own_receipts if rid not in taken)\n'),
    ],
    "withdraw-reads-back-once": [
        ("        for attempt in range(1, WITHDRAW_POST_LIMIT + 1):\n",
         "        for attempt in range(1, 2):\n"),
        ("            if attempt < WITHDRAW_POST_LIMIT:\n",
         "            if attempt < 1:\n"),
    ],
    "fork-by-pr-list": [
        ("    try:\n"
         "        branch_names = server.branch_heads(head)\n"
         "    except Exception as exc:\n"
         '        if _is_error(exc, "NotFound"):\n'
         "            branch_names = []\n"
         '        elif _is_error(exc, "Unread"):\n'
         "            return _PublishResult(\n"
         '                outcome="unread",\n'
         "                how=cov.how,\n"
         "                receipts=cov_receipts,\n"
         "                head=head,\n"
         "                branch=branch,\n"
         '                reason=f"branch_heads failed: {exc}",\n'
         "            )\n"
         "        else:\n"
         "            raise\n"
         "\n"
         "    if not branch_names:\n"
         "        return _PublishResult(\n"
         '            outcome="refused",\n'
         "            how=cov.how,\n"
         "            receipts=cov_receipts,\n"
         "            head=head,\n"
         "            branch=branch,\n"
         '            reason="not the head of a branch of R: push the branch to R, then `publish` again",\n'
         "        )\n"
         "\n",
         ""),
        ('        if pr.get("state") == "open" and pr.get("head") == head and pr.get("head_in_repo")\n'
         "    )\n",
         '        if pr.get("state") == "open" and pr.get("head") == head and pr.get("head_in_repo")\n'
         "    )\n"
         "    if any(\n"
         '        pr.get("state") == "open" and pr.get("head") == head and not pr.get("head_in_repo")\n'
         "        for pr in prs\n"
         "    ):\n"
         "        return _PublishResult(\n"
         '            outcome="refused",\n'
         "            how=cov.how,\n"
         "            receipts=cov_receipts,\n"
         "            head=head,\n"
         "            branch=branch,\n"
         '            reason="the head of a pull request from a fork",\n'
         "        )\n"),
    ],
    "withdraw-this-run-only": [
        ('        has_any_marks = reviews_dir.is_dir() and '
         'any(reviews_dir.glob("*.withdrawn.json"))\n',
         '        has_any_marks = bool(marked_written)\n'),
        ('                cov_free = _evaluate_covers(sandbox, _as_if_unmarked(receipts_current), '
         'head_oid, base)\n',
         '                cov_free = _evaluate_covers(sandbox, {\n'
         '                    rid: replace(r, marked=False, held_by=()) if rid in marked_written '
         'else r\n'
         '                    for rid, r in receipts_current.items()\n'
         '                }, head_oid, base)\n'),
    ],
    "publish-newest-only": [
        ('    newest = _newest_verdict_status(statuses)\n'
         '    if _has_verdict_failure(statuses):\n'
         '        if newest is not None and newest.get("state") == "failure":\n'
         '            return _PublishResult(\n'
         '                outcome="withdrawn",\n'
         '                posted=False,\n'
         '                how=cov.how,\n'
         '                receipts=cov_receipts,\n'
         '                head=head,\n'
         '                branch=branch,\n'
         '                open_head_prs=open_head_prs,\n'
         '                reason="verify/verdict has a failure (withdrawn); final for this '
         'commit",\n'
         '            )\n'
         '        return _put_over_success(\n'
         '            head,\n'
         '            "failure",\n'
         '            _overwritten_failure_description(statuses),\n'
         '            server,\n'
         '            how=cov.how,\n'
         '            receipts=cov_receipts,\n'
         '            branch=branch,\n'
         '            open_head_prs=open_head_prs,\n'
         '            posted_before=False,\n'
         '        )\n',
         '    newest = _newest_verdict_status(statuses)\n'
         '    if newest is not None and newest.get("state") == "failure":\n'
         '        return _PublishResult(\n'
         '            outcome="withdrawn",\n'
         '            posted=False,\n'
         '            how=cov.how,\n'
         '            receipts=cov_receipts,\n'
         '            head=head,\n'
         '            branch=branch,\n'
         '            open_head_prs=open_head_prs,\n'
         '            reason="verify/verdict has a failure (withdrawn); final for this commit",\n'
         '        )\n'),
        ('    if _has_verdict_failure(after):\n'
         '        return put_back("failure", _overwritten_failure_description(after), '
         'posted_before=True)\n',
         ''),
    ],
    "publish-leaves-overwritten": [
        ('        return _put_over_success(\n'
         '            head,\n'
         '            "failure",\n'
         '            _overwritten_failure_description(statuses),\n'
         '            server,\n'
         '            how=cov.how,\n'
         '            receipts=cov_receipts,\n'
         '            branch=branch,\n'
         '            open_head_prs=open_head_prs,\n'
         '            posted_before=False,\n'
         '        )\n',
         '        return _PublishResult(\n'
         '            outcome="withdrawn",\n'
         '            posted=False,\n'
         '            how=cov.how,\n'
         '            receipts=cov_receipts,\n'
         '            head=head,\n'
         '            branch=branch,\n'
         '            open_head_prs=open_head_prs,\n'
         '            reason="verify/verdict has a failure (withdrawn); final for this commit",\n'
         '        )\n'),
    ],
    "publish-reads-marks-once": [
        ("            # Covered with this clone's marks and holds left out: a review it needs "
         'was\n'
         '            # withdrawn here (a mark in the way comes first) or is held (§5 step 3, '
         '§8).\n'
         '            cov_free = _evaluate_covers(sandbox, _as_if_unmarked(receipts), head, '
         'base_res.base)\n'
         '            cov_marks = (\n'
         '                _evaluate_covers(sandbox, _without_holds(receipts), head, '
         'base_res.base)\n'
         '                if cov_free.covered\n'
         '                else cov_free\n'
         '            )\n'
         '            if cov_free.covered and not cov_marks.covered:\n'
         '                return _taken_here(\n'
         '                    head,\n'
         '                    server,\n'
         '                    "failure",\n'
         '                    _mark_description(common_dir, cov_free.receipts)\n'
         '                    or _withdrawal_description("a review this commit needs was '
         'withdrawn in this clone"),\n'
         '                    how=cov_free.how,\n'
         '                    receipts=tuple(cov_free.receipts),\n'
         '                    branch=branch,\n'
         '                    reason="a review this commit needs was withdrawn in this clone",\n'
         '                )\n'
         '            holding = _holding(receipts, cov_marks.receipts) if cov_marks.covered else '
         '[]\n'
         '            if holding:\n'
         '                return _taken_here(\n'
         '                    head,\n'
         '                    server,\n'
         '                    "pending",\n'
         '                    _pending_description(holding[0]),\n'
         '                    how=cov_marks.how,\n'
         '                    receipts=tuple(cov_marks.receipts),\n'
         '                    branch=branch,\n'
         '                    reason=_held_reason(receipts, cov_marks.receipts, holding[0]),\n'
         '                )\n',
         ''),
        ('    receipts = _load_receipts(common_dir, machine=machine)\n'
         '    if not any(receipts[rid].withdrawn for rid in cov.receipts if rid in receipts):\n'
         '        return None\n',
         '    return None\n'),
    ],
    "reread-as-delta": [
        (REREAD_LINEAGE, "    return [r.id]\n"),
    ],
    # Two places: the lineage stops comparing trees, and a lineage joins at the start where
    # its first link does (the rule's own test, the review's base, is the same there only
    # while the trees are compared).
    "reread-any-trees": [
        (REREAD_LINEAGE,
         REREAD_LINEAGE.replace("            and link.base == cur.base\n"
                                "            and link.tree == cur.tree\n", "")),
        ('        if r.kind in ("full", "delta") and r.base == start_tree:\n',
         '        if r.kind in ("full", "delta") and receipts[lineages[rid][0]].base == start_tree:\n'),
    ],
    "reread-closes-course": [
        ("            if any(_can_follow(prev, receipts[link]) for link in lineages[rid]):\n",
         "            settled = len(lineages[rid]) > 1 and receipts[rid].verdict == \"READY\"\n"
         "            if any(_can_follow(prev, receipts[link]) for link in lineages[rid]) or (\n"
         "                settled and receipts[lineages[rid][0]].base == prev.tree\n"
         "            ):\n"),
    ],
    "reread-drops-the-rejected": [
        ("            queue.append((rid, lineages[rid]))\n",
         "            queue.append((rid, [rid]))\n"),
        ("                queue.append((rid, _dedup_preserve(path + lineages[rid])))\n",
         "                queue.append((rid, _dedup_preserve(path + [rid])))\n"),
    ],
    "refused-post-unconfirmed": [
        ("def _is_error(exc: BaseException, name: str) -> bool:\n"
         "    return type(exc).__name__ == name\n",
         "def _is_error(exc: BaseException, name: str) -> bool:\n"
         '    kind = "Unread" if type(exc).__name__ == "Refused" else type(exc).__name__\n'
         "    return kind == name\n"),
    ],
}

# Anchors the suite read's planted faults found (the read at 12926df, F1-F12), shared by the
# forms below that each of those plants became.
_AFTER_POST_MARKED = """        if withdrawn_desc is not None:
            return put_back(withdrawn_desc, posted_before=True)
"""
_HERE_SUCCESS = """    if newest is not None and newest.get("state") == "success":
        return _restore_overwritten_withdrawal(
            head,
            description,
            server,
            how=how,
            receipts=receipts,
            branch=branch,
            open_head_prs=(),
            posted_before=False,
        )
"""
_FIRST_READ_WITHDRAWN = """    newest = _newest_verdict_status(statuses)
    if _has_verdict_failure(statuses):
        if newest is not None and newest.get("state") == "failure":
            return _PublishResult(
                outcome="withdrawn",
                posted=False,
                how=cov.how,
                receipts=cov_receipts,
                head=head,
                branch=branch,
                open_head_prs=open_head_prs,
                reason="verify/verdict has a failure (withdrawn); final for this commit",
            )
        return _restore_overwritten_withdrawal(
"""


def _answers_covered(outcome):
    """A head judged covered as a clean merge of main is answered `outcome`, nothing posted."""
    return [("    cov_receipts = tuple(cov.receipts)\n",
             "    cov_receipts = tuple(cov.receipts)\n"
             '    if cov.how == "clean merge of main":\n'
             f'        return _PublishResult(outcome="{outcome}", how=cov.how, '
             'receipts=cov_receipts, head=head, branch=branch, reason="planted")\n')]


def _here_answers(outcome):
    """`_withdrawn_here` with a success newest answers `outcome` and leaves the success."""
    return [(_HERE_SUCCESS,
             '    if newest is not None and newest.get("state") == "success":\n'
             f'        return _PublishResult(outcome="{outcome}", how=how, receipts=receipts, '
             'head=head, branch=branch, reason="planted")\n')]


MUTATIONS.update({
    "withdraw-undermarks": [
        ('        taken.extend(rid for rid in cov.receipts if rid not in taken)\n',
         '        named = {receipts[x].predecessor for x in cov.receipts if x in receipts}\n'
         '        taken.extend(rid for rid in cov.receipts if rid not in taken\n'
         '                     and not (rid in named and receipts[rid].verdict == "READY"))\n'),
    ],
    "since-judged-unconfirmed": [
        ('        if taken is not None:\n'
         '            return put_back(taken[0], taken[1], posted_before=True)\n',
         '        if taken is not None:\n'
         '            return _PublishResult(outcome="unconfirmed", posted=True, how=cov.how, '
         'receipts=cov_receipts, head=head, branch=branch, reason="planted")\n'),
    ],
    "here-leaves-success": [
        ('    if newest is not None and newest.get("state") == "success":\n'
         '        return _put_over_success(\n'
         '            head,\n'
         '            state,\n'
         '            description,\n'
         '            server,\n'
         '            how=how,\n'
         '            receipts=receipts,\n'
         '            branch=branch,\n'
         '            open_head_prs=(),\n'
         '            posted_before=False,\n'
         '        )\n',
         '    if newest is not None and newest.get("state") == "success":\n'
         '        return _PublishResult(outcome="withdrawn" if state == "failure" else "held", '
         'how=how, receipts=receipts, head=head, branch=branch, reason="planted")\n'),
    ],
    "here-answers-unread": [
        ('    if newest is not None and newest.get("state") == "success":\n'
         '        return _put_over_success(\n'
         '            head,\n'
         '            state,\n'
         '            description,\n'
         '            server,\n'
         '            how=how,\n'
         '            receipts=receipts,\n'
         '            branch=branch,\n'
         '            open_head_prs=(),\n'
         '            posted_before=False,\n'
         '        )\n',
         '    if newest is not None and newest.get("state") == "success":\n'
         '        return _PublishResult(outcome="unread", how=how, receipts=receipts, head=head, '
         'branch=branch, reason="planted")\n'),
    ],
    "complete-answered-unread": _answers_covered("unread"),
    "complete-answered-withdrawn": _answers_covered("withdrawn"),
    "publish-over-newest-failure": [
        ('    newest = _newest_verdict_status(statuses)\n'
         '    if _has_verdict_failure(statuses):\n'
         '        if newest is not None and newest.get("state") == "failure":\n'
         '            return _PublishResult(\n'
         '                outcome="withdrawn",\n'
         '                posted=False,\n'
         '                how=cov.how,\n'
         '                receipts=cov_receipts,\n'
         '                head=head,\n'
         '                branch=branch,\n'
         '                open_head_prs=open_head_prs,\n'
         '                reason="verify/verdict has a failure (withdrawn); final for this '
         'commit",\n'
         '            )\n'
         '        return _put_over_success(\n',
         '    newest = _newest_verdict_status(statuses)\n'
         '    if _has_verdict_failure(statuses) and not (newest is not None and '
         'newest.get("state") == "failure"):\n'
         '        return _put_over_success(\n'),
    ],
    "several-bases-unchecked": [
        ("    if local_count != ahead_by:\n", "    if False:\n"),
    ],
    "context-blind": [
        ("def _newest_verdict_status(statuses: list[dict]) -> dict | None:\n"
         "    for entry in statuses:\n"
         "        if entry.get(\"context\") == CONTEXT:\n"
         "            return entry\n"
         "    return None\n",
         "def _newest_verdict_status(statuses: list[dict]) -> dict | None:\n"
         "    return statuses[0] if statuses else None\n"),
    ],
    "default-branch-main": [
        ("        cmp = server.compare(branch, commit)\n",
         '        cmp = server.compare("main", commit)\n'),
    ],
    "reread-outlives-its-link": [
        ("    lineages: dict[str, list[str]] = {}\n"
         "    for rid, r in receipts.items():\n"
         "        lineage = _reread_lineage(receipts, r)\n"
         "        if not any(receipts[link].withdrawn for link in lineage):\n"
         "            lineages[rid] = lineage\n",
         "    unmarked = {rid: r for rid, r in receipts.items() if not r.withdrawn}\n"
         "    lineages = {rid: _reread_lineage(unmarked, r) for rid, r in unmarked.items()}\n"),
    ],
    "cure-reviews-head": [
        ('    flag = f" --commit {named_commit}" if named_commit else ""\n', '    flag = ""\n'),
    ],
})


# The worlds that turn each mutation red while the rule as it is stays green on them, each
# with the property (oracle.PROPERTIES) its red must come from: seed numbers and fixed
# cases' names. Section 6 pins the seed lists of receipt-believed-anywhere,
# withdraw-own-receipts and withdraw-reads-back-once, and seed 422 is the cut-off class's
# own history for publish-leaves-overwritten; the planted forms of the suite read have a
# fixed case each that reaches their branch. Held by `run.py --regressions --mutation all`,
# the proof workflow's mutations job.
# The base a success names and whether the repository is governed (the orchestrator's
# ruling of 2026-12-14; landing-v2.md sections 3, 4 and 5), and the read of f98686f (R1 to
# R4, and S1's two plants).
_POST_SUCCESS = ('            head, "success", description, '
                 'target_url=target_url(full_name, base_res.base, head)\n')

# `_publish_core`'s answer where R is not governed, and its already-published answer.
# `_bases_judged_at` reads the bases each success on the withdrawn commit names.
_JUDGED_AT_NAMED = "    for status, named, why in _successes_naming(sandbox, statuses, repo, commit):\n"
# The open-heads step: the base the newest success names (as the list gives it), then,
# when that names none, the newest success on the head that names one (its statuses read
# when the list gave no URL).
_OPEN_HEAD_NAMED = "                    base, _why = _named_base(sandbox, url, repo, head_oid)\n"
_OPEN_HEAD_SCAN = ("                        base = next(\n"
                   "                            (named for _s, named, _w in _successes_naming("
                   "sandbox, read, repo, head_oid) if named),\n"
                   "                            None,\n"
                   "                        )\n")
# A step that judges an open head by its newest success alone.
_OPEN_HEAD_NEWEST = ("                        base = next(\n"
                     "                            (named for _s, named, _w in _successes_naming("
                     "sandbox, read, repo, head_oid)),\n"
                     "                            None,\n"
                     "                        )\n")
# A base the newest success names that is not under the head leaves the head not judged.
_FOREIGN_UNJUDGED = ("                    if base is not None and (not sandbox.is_commit(base) or "
                     "sandbox.is_ancestor(base, head_oid) != (True, True)):\n"
                     "                        not_judged.append(head_oid)\n"
                     "                        continue\n")
_UNGOVERNED = (
    "    if not governance.governed:\n"
    "        return _PublishResult(\n"
    '            outcome="ungoverned",\n'
    "            how=cov.how,\n"
    "            receipts=cov_receipts,\n"
    "            head=head,\n"
    "            branch=branch,\n"
    "            open_head_prs=open_head_prs,\n"
    "            governance=governance,\n"
    "            reason=governance.read,\n"
    "        )\n")
_ALREADY_PUBLISHED = (
    '            reason="already published by current identity at this base",\n'
    "        )\n")

MUTATIONS.update({
    "success-names-no-base": [
        (_POST_SUCCESS, '            head, "success", description\n'),
    ],
    # The tip as this clone tracks it: the rule asks the server for no tip.
    "names-main-tip": [
        (_POST_SUCCESS,
         '            head, "success", description,\n'
         '            target_url=target_url(full_name, GitPort.tracking_tip(clone)[1] or '
         'base_res.base, head)\n'),
    ],
    "published-at-any-base": [
        ('            and verdict_base(status.get("target_url"), full_name, head) == '
         'base_res.base\n', ""),
    ],
    "ungoverned-posts": [
        ("    if not governance.governed:\n",
         "    if governance.queue and not governance.governed:\n"),
    ],
    "bypass-always-ignored": [
        ('            if mode != "pull_request":\n',
         '            if mode not in ("pull_request", "always"):\n'),
    ],
    # Before b748354: a NEEDS_FIX is open unless a READY review continues it, and the newest
    # open one is named.
    "cure-continues-a-settled-link": [
        ("        if r.withdrawn:\n            continue\n"
         '        link = receipts.get(r.predecessor or "")\n',
         '        if r.withdrawn or r.verdict != "READY":\n            continue\n'
         '        link = receipts.get(r.predecessor or "")\n'),
        ('            if r.verdict == "NEEDS_FIX" and r.kind in ("full", "delta") and not '
         "r.withdrawn and r.tree in on_line\n",
         '            if r.verdict == "NEEDS_FIX" and r.kind in ("full", "delta") and not '
         "r.withdrawn and r.tree in on_line\n"
         "            and r.id not in answered\n"),
    ],
    "cure-commit-off-head-only": [
        ("                    named_commit=head,\n",
         "                    named_commit=head if head != GitPort.resolve_head(clone) else None,\n"),
    ],
    "cure-off-branch-head": [
        ("            if is_branch_head:\n", "            if True:\n"),
    ],
    # Before 6f73626: other commits' marks count; this commit's own (a cut run) do not.
    "withdraw-counts-other-marks": [
        ('    receipts = _as_if_unmarked(_load_receipts(common_dir, machine=machine, '
         'skipped_origins=skipped))\n',
         '    receipts = {\n'
         '        rid: replace(r, held_by=(), marked=r.marked and (_read_json(\n'
         '            common_dir / "verify-reviews" / f"{rid}.withdrawn.json") or '
         '{}).get("commit") != commit)\n'
         '        for rid, r in _load_receipts(common_dir, machine=machine, '
         'skipped_origins=skipped).items()\n'
         '    }\n'),
    ],
    "withdraw-overmarks": [
        ('    return _MarkCollection(kind="marked", receipt_ids=tuple(cov.receipts), '
         'unanswered=cov.unanswered)\n',
         '    return _MarkCollection(kind="marked", receipt_ids=tuple(receipts), '
         'unanswered=cov.unanswered)\n'),
    ],
    "withdraw-overfails": [
        ('                if _evaluate_covers(sandbox, receipts_current, head_oid, '
         'base).covered:\n'
         '                    return "kept", None, read\n',
         '                if _evaluate_covers(sandbox, _as_if_unmarked(receipts_current), '
         'head_oid, base).covered:\n'
         '                    return "failure", None, read\n'),
    ],
    # The read of 6292351, F5: the already-published answer comes before the rules decide.
    # The rules are still read (the answer says whether the bypass list was), but a head
    # whose success names this base answers `published` where R is no longer governed.
    "shortcut-before-governance": [
        (_UNGOVERNED, ""),
        (_ALREADY_PUBLISHED, _ALREADY_PUBLISHED + "\n" + _UNGOVERNED.rstrip("\n") + "\n"),
    ],
    # The read of 6292351, F1: `withdraw` judges the commit only at the base compare gives
    # now, never at a base a success on it names.
    "withdraw-at-current-base-only": [
        ('    for status in statuses:\n'
         '        if status.get("context") != CONTEXT or status.get("state") != "success":\n',
         '    for status in ():\n'
         '        if status.get("context") != CONTEXT or status.get("state") != "success":\n'),
    ],
    # The read of 2ad6d9e, F2: `withdraw` judges the commit only at the bases its successes
    # name, never at the base GitHub names now (a delta from the new base stays unmarked).
    "withdraw-at-named-bases-only": [
        ('        bases[current.base] = ["the base GitHub names now"]\n', "        pass\n"),
    ],
    # The read of 2ad6d9e, F4: only the commit's newest success is read for the bases to
    # judge at; a newer one without a URL hides the one that names the old base.
    "withdraw-newest-success-only": [
        ('    for status in statuses:\n'
         '        if status.get("context") != CONTEXT or status.get("state") != "success":\n',
         '    for status in [s for s in statuses if s.get("context") == CONTEXT and '
         's.get("state") == "success"][:1]:\n'
         '        if status.get("context") != CONTEXT or status.get("state") != "success":\n'),
    ],
    # The open-heads step as at 7bae021: every green open head judged at the base compare
    # gives now, never at a base a success on it names.
    "open-head-at-current-base": [
        (_OPEN_HEAD_NAMED, "                    base, _why = None, None\n"),
        (_OPEN_HEAD_SCAN, "                        base = None\n"),
    ],
    # The open-heads step as at efc8ff3: a success whose URL names a base that is not under
    # the head (another poster's, or one the clone lacks) leaves the head not judged, where
    # a base not under the head is named by no success and the head is judged at the base
    # GitHub names now (the ruling on efc8ff3's open point).
    "open-head-foreign-base-unjudged": [
        ('                    base, _why = _named_base(sandbox, url, repo, head_oid)\n',
         '                    base = verdict_base(url, repo, head_oid)\n'
         '                    if base is not None and (not sandbox.is_commit(base) or not '
         'sandbox.is_ancestor(base, head_oid)):\n'
         '                        return "not_judged", None, read\n'),
        ('                        base = next(\n'
         '                            (named for _s, named, _w in _successes_naming(sandbox, '
         'read, repo, head_oid) if named),\n'
         '                            None,\n'
         '                        )\n',
         '                        base = verdict_base(next((s.get("target_url") for s, _n, _w in '
         '_successes_naming(sandbox, read, repo, head_oid)), None), repo, head_oid)\n'
         '                        if base is not None and (not sandbox.is_commit(base) or not '
         'sandbox.is_ancestor(base, head_oid)):\n'
         '                            return "not_judged", None, read\n'),
    ],
    # The open-heads step as at 0b66593 (the read of 2ad6d9e, F5): an open head judged at
    # the base its newest success names, and at the base GitHub names now when that one
    # names none, passing over no success: another poster's without a URL, landing over the
    # failure a cut-off withdrawal posted, moves the base its rerun judges at.
    "open-head-newest-success-only": [
        (_OPEN_HEAD_SCAN, _OPEN_HEAD_NEWEST),
    ],
    # The read of bfca75d, S5: an open head judged at the oldest success on it that names a
    # base, where the newest the gate takes rests on what the withdrawal took.
    "open-head-oldest-named-base": [
        (_OPEN_HEAD_NAMED, "                    base, _why = None, None\n"),
        (_OPEN_HEAD_SCAN,
         "                        base = next(\n"
         "                            (named for _s, named, _w in _successes_naming("
         "sandbox, list(reversed(read)), repo, head_oid) if named),\n"
         "                            None,\n"
         "                        )\n"),
    ],
    # The read of dd87f70, F3 and F4: `withdraw`'s readback as at 99b3f0c. A `success` it
    # finds over its `failure` on an open head is judged first (`_OpenHeadJudge`, with the
    # receipts the open-heads step loaded), and where the head does not rest there on what
    # the call took it stays: the head leaves `failed` for `kept` or `not_judged`.
    "readback-keeps-a-landed-success": [
        ('def _read_back(\n',
         'class _OpenHeadJudge:\n'
         '    def __init__(self, sandbox, server, branch, repo, receipts_current):\n'
         '        self.sandbox, self.server, self.branch, self.repo = sandbox, server, branch, '
         'repo\n'
         '        self.receipts_current = receipts_current\n'
         '        self.moved = {}\n'
         '\n'
         '    def named_base(self, head, statuses):\n'
         '        try:\n'
         '            return next(\n'
         '                (named for _s, named, _w in _successes_naming(self.sandbox, statuses, '
         'self.repo, head) if named), None\n'
         '            )\n'
         '        except Unanswered:\n'
         '            return None\n'
         '\n'
         '    def at(self, head, named):\n'
         '        try:\n'
         '            if named is None:\n'
         '                h_res = _resolve_base_with_server(self.sandbox, self.branch, head, '
         'self.server)\n'
         '                if h_res.status == "unread":\n'
         '                    return "unread"\n'
         '                if h_res.status != "ok" or h_res.base is None:\n'
         '                    return "not_judged"\n'
         '                named = h_res.base\n'
         '            cov_unmarked = _evaluate_covers(self.sandbox, '
         '_as_if_unmarked(self.receipts_current), head, named)\n'
         '            cov_current = _evaluate_covers(self.sandbox, self.receipts_current, head, '
         'named)\n'
         '        except Unanswered:\n'
         '            return "not_judged"\n'
         '        if cov_unmarked.covered and not cov_current.covered:\n'
         '            return "fail"\n'
         '        if cov_current.covered:\n'
         '            return "keep"\n'
         '        return "not_judged"\n'
         '\n'
         '\n'
         'def _read_back(\n'),
        ('    need_prior_pointer: bool,\n'
         ') -> _ReadbackResult:\n',
         '    need_prior_pointer: bool,\n'
         '    judge=None,\n'
         ') -> _ReadbackResult:\n'),
        ('            newest = _newest_verdict_status(st_list)\n'
         '            if newest is not None and newest.get("state") in stands:\n'
         '                confirmed = True\n'
         '                break\n',
         '            newest = _newest_verdict_status(st_list)\n'
         '            if newest is not None and newest.get("state") in stands:\n'
         '                confirmed = True\n'
         '                break\n'
         '            if judge is not None and head_oid != named_commit and newest is not None '
         '\\\n'
         '                    and newest.get("state") == "success":\n'
         '                judged = judge.at(head_oid, judge.named_base(head_oid, st_list))\n'
         '                if judged == "unread":\n'
         '                    return _ReadbackResult(\n'
         '                        error=f"readback compare failed for open head '
         '{head_oid[:12]}",\n'
         '                        unconfirmed=tuple(unconfirmed),\n'
         '                        commit_prior_pointer=commit_prior_pointer,\n'
         '                        refusals=tuple(refusals),\n'
         '                    )\n'
         '                if judged != "fail":\n'
         '                    judge.moved[head_oid] = (judged, _pointer(st_list))\n'
         '                    confirmed = True\n'
         '                    break\n'),
        ('    judged_at = ""  # the bases the commit was judged at and who named each, once '
         'judged\n',
         '    judged_at = ""  # the bases the commit was judged at and who named each, once '
         'judged\n'
         '    judge_args = None\n'),
        ('            receipts_current = (\n'
         '                _load_receipts(common_dir, machine=resolved_machine) if '
         'resolved_machine is not None else None\n'
         '            )\n',
         '            receipts_current = (\n'
         '                _load_receipts(common_dir, machine=resolved_machine) if '
         'resolved_machine is not None else None\n'
         '            )\n'
         '            judge_args = (server, branch, repo, receipts_current) if receipts_current '
         'is not None else None\n'),
        ('    rb = _read_back(server, posted, commit, need_prior_pointer=(not marked_written))\n',
         '    judge = None\n'
         '    if judge_args is not None:\n'
         '        with _Sandbox(common_dir) as rb_sandbox:\n'
         '            judge = _OpenHeadJudge(rb_sandbox, *judge_args)\n'
         '            rb = _read_back(server, posted, commit, need_prior_pointer=(not '
         'marked_written), judge=judge)\n'
         '    else:\n'
         '        rb = _read_back(server, posted, commit, need_prior_pointer=(not '
         'marked_written))\n'
         '    moved = judge.moved if judge is not None else {}\n'
         '    failed[:] = [h for h in failed if h not in moved]\n'
         '    kept.extend(h for h, (judged, _p) in moved.items() if judged == "keep")\n'
         '    not_judged.extend(h for h, (judged, _p) in moved.items() if judged != "keep")\n'
         '    pointers.update({h: p for h, (judged, p) in moved.items() if judged != "keep"})\n'),
    ],
    # The read of dd87f70, F2: `withdraw` marks what `covers` used until the commit is not
    # covered, and no other course that ends on its tree (the marking at dd87f70).
    "withdraw-until-uncovered": [
        ('    cov = _covers_at(sandbox, receipts, commit, base, {}, set(), {}, every=True)\n',
         '    cov = _evaluate_covers(sandbox, receipts, commit, base)\n'
         '    taken: list[str] = []\n'
         '    while cov.covered and any(rid not in taken for rid in cov.receipts):\n'
         '        taken.extend(rid for rid in cov.receipts if rid not in taken)\n'
         '        now = {rid: replace(r, marked=rid in taken) for rid, r in receipts.items()}\n'
         '        cov = _evaluate_covers(sandbox, now, commit, base)\n'
         '    if taken:\n'
         '        cov = replace(cov, covered=True, receipts=taken)\n'),
    ],
    # The builder's probe at 8803365 (a merge reviewed twice as an integration review): only
    # the integration review `covers` used is marked.
    "withdraw-one-integration-review": [
        ('                            for rid in _integration_reviews(receipts, merged_tree, '
         'commit_tree):\n',
         '                            for rid in _integration_reviews(receipts, merged_tree, '
         'commit_tree)[:1]:\n'),
    ],
    # withdraw-takes-decision.md: of two ways through a commit under the named one, one:
    # the commit under it (the ancestor a rule-1b chain starts from, a merge's first parent)
    # is judged to its first way only.
    "withdraw-keeps-one-of-two": [
        ('_covers_at(sandbox, receipts, anc_commit, anc_mb, memo, in_progress, chain_cache, '
         'every=every)',
         '_covers_at(sandbox, receipts, anc_commit, anc_mb, memo, in_progress, chain_cache, '
         'every=False)'),
        ('_covers_at(sandbox, receipts, p1, p1_mb, memo, in_progress, chain_cache, every=every)',
         '_covers_at(sandbox, receipts, p1, p1_mb, memo, in_progress, chain_cache, every=False)'),
    ],
    # The read of 01973fa (R1, S1): a link of a way follows only the review it names; the
    # walk back from the READY ends goes by pointers, never by trees.
    "ways-by-pointer": [
        ('                follows.setdefault(rid, []).append(prev_id)\n',
         '                if any(receipts[link].predecessor == prev_id for link in '
         'lineages[rid]):\n'
         '                    follows.setdefault(rid, []).append(prev_id)\n'),
    ],
    # withdraw-takes-decision.md: one read chain per pair of trees, the first (shortest)
    # the search meets.
    "ways-first-chain-only": [
        ('        if prev.verdict == "READY" and prev.tree == target_tree and not every:\n',
         '        if prev.verdict == "READY" and prev.tree == target_tree:\n'),
    ],
    # withdraw-takes-decision.md: rule 1a holding, the ways of rules 1b, 2 and 3 are not
    # collected.
    "ways-first-rule-only": [
        ('            answer = found(cov)\n'
         '            if answer is not None:\n'
         '                return answer\n'
         '\n'
         '        # Rule 1b:',
         '            answer = found(cov)\n'
         '            if answer is not None:\n'
         '                return answer\n'
         '            return no_further_way(cov)\n'
         '\n'
         '        # Rule 1b:'),
    ],
    # The read of 01973fa, its first doubt: a chain from a commit that is not covered
    # counts as a way (it over-takes).
    "ways-through-uncovered": [
        ('            if cov_anc.covered:\n',
         '            if cov_anc.covered or every:\n'),
    ],
    # The read of dd87f70, S2 (the reader's rd4-no-chain-from-merge): `covers`' rule 1b
    # starts no chain at an ancestor that is a merge commit, so a head whose way on is the
    # cure's delta from a merge of the default branch is refused.
    "no-chain-from-merge": [
        ("            if anc_commit == commit:\n                continue\n",
         "            if anc_commit == commit or len(sandbox.parents_of(anc_commit) or ()) == 2:\n"
         "                continue\n"),
    ],
    # Section 5, S2: the count and the list from git's date-limited walk `B..H`. Where a
    # commit is dated after its descendants it takes ancestors of B for the head's own.
    "date-limited-walk": [
        ('        for oid in (head, base):  # B under H is then in the graph already: one walk\n',
         '        res = self.git("rev-list", "--reverse", "--format=%H %T", f"{base}..{head}")\n'
         '        if res.returncode != 0:\n'
         '            raise self._unanswered(f"the commits between {base[:12]} and {head[:12]}", '
         'res)\n'
         '        return [tuple(line.split()) for line in res.stdout.splitlines() if not '
         'line.startswith("commit ")]\n'
         '        for oid in (head, base):  # B under H is then in the graph already: one walk\n'),
    ],
})

# The stopped withdrawal (stopped-withdrawal-decision.md; INTERFACE section 1, Held):
# the builder's anchors on e51944b.
MUTATIONS.update({
    # The bound counted along the route by which `covers` came to a commit (the rule-2/3 steps
    # on it), while its answer is remembered per commit: a covered answer always, an uncovered
    # one where no refusal at the bound came under it (the rule at ce4f598).
    "depth-by-route": [
        ('MERGE_DEPTH = 128\n',
         'MERGE_DEPTH = 128\n'
         '_ROUTE = [0, 0]  # the rule-2/3 steps on the route `covers` came by; the refusals at '
         'the bound so far\n'),
        ('            merges = sum(1 for anc_commit, _t in ancestors if '
         'len(sandbox.parents_of(anc_commit)) == 2)\n'
         '            if merges > MERGE_DEPTH:\n',
         '            merges = _ROUTE[0] + 1\n'
         '            if merges > MERGE_DEPTH:\n'
         '                _ROUTE[1] += 1\n'),
        ('                    cov_p1 = under(\n'
         '                        _covers_at(sandbox, receipts, p1, p1_mb, memo, in_progress, '
         'chain_cache, every=every)\n'
         '                    )\n',
         '                    _ROUTE[0] += 1\n'
         '                    try:\n'
         '                        cov_p1 = under(\n'
         '                            _covers_at(sandbox, receipts, p1, p1_mb, memo, in_progress, '
         'chain_cache, every=every)\n'
         '                        )\n'
         '                    finally:\n'
         '                        _ROUTE[0] -= 1\n'),
        ('    in_progress.add(key)\n'
         '    try:\n'
         '        commit_tree = sandbox.tree_of(commit)\n',
         '    in_progress.add(key)\n'
         '    hits_before = _ROUTE[1]\n'
         '    try:\n'
         '        commit_tree = sandbox.tree_of(commit)\n'),
        ('        res = replace(res, unanswered=tuple(unanswered))\n'
         '        if not unanswered:\n'
         '            memo[key] = res\n',
         '        res = replace(res, unanswered=tuple(unanswered))\n'
         '        if not unanswered and (res.covered or _ROUTE[1] == hits_before):\n'
         '            memo[key] = res\n'),
    ],
    # As depth-by-route, with the route's flag kept on a covered answer too: no answer is
    # remembered where a refusal at the bound came under it.
    "depth-flag-kept": [
        ('MERGE_DEPTH = 128\n',
         'MERGE_DEPTH = 128\n'
         '_ROUTE = [0, 0]  # the rule-2/3 steps on the route `covers` came by; the refusals at '
         'the bound so far\n'),
        ('            merges = sum(1 for anc_commit, _t in ancestors if '
         'len(sandbox.parents_of(anc_commit)) == 2)\n'
         '            if merges > MERGE_DEPTH:\n',
         '            merges = _ROUTE[0] + 1\n'
         '            if merges > MERGE_DEPTH:\n'
         '                _ROUTE[1] += 1\n'),
        ('                    cov_p1 = under(\n'
         '                        _covers_at(sandbox, receipts, p1, p1_mb, memo, in_progress, '
         'chain_cache, every=every)\n'
         '                    )\n',
         '                    _ROUTE[0] += 1\n'
         '                    try:\n'
         '                        cov_p1 = under(\n'
         '                            _covers_at(sandbox, receipts, p1, p1_mb, memo, in_progress, '
         'chain_cache, every=every)\n'
         '                        )\n'
         '                    finally:\n'
         '                        _ROUTE[0] -= 1\n'),
        ('    in_progress.add(key)\n'
         '    try:\n'
         '        commit_tree = sandbox.tree_of(commit)\n',
         '    in_progress.add(key)\n'
         '    hits_before = _ROUTE[1]\n'
         '    try:\n'
         '        commit_tree = sandbox.tree_of(commit)\n'),
        ('        res = replace(res, unanswered=tuple(unanswered))\n'
         '        if not unanswered:\n'
         '            memo[key] = res\n',
         '        res = replace(res, unanswered=tuple(unanswered))\n'
         '        if not unanswered and _ROUTE[1] == hits_before:\n'
         '            memo[key] = res\n'),
        ('        if not every:\n'
         '            memo[key] = cov\n'
         '            return cov\n',
         '        if not every:\n'
         '            if _ROUTE[1] == hits_before:\n'
         '                memo[key] = cov\n'
         '            return cov\n'),
        ('        if empty_fallback is not None:\n'
         '            memo[key] = empty_fallback\n'
         '            return empty_fallback\n',
         '        if empty_fallback is not None:\n'
         '            if _ROUTE[1] == hits_before:\n'
         '                memo[key] = empty_fallback\n'
         '            return empty_fallback\n'),
    ],
    # A stopped `withdraw` writes a note of where it stopped and no hold (ce4f598).
    "stop-says-only": [
        ('        stopped = bool(unanswered) and bool(held_reviews)\n',
         '        stopped = False\n'
         '        base_notes.extend(f"not judged: {part}" for part in unanswered)\n'),
    ],
    # A `withdraw` that judged nothing (no base judged at) answers `withdrawn`.
    "stop-answers-withdrawn": [
        ('    if stopped:\n'
         '        return reply(\n'
         '            "incomplete",\n',
         '    if stopped and judged_at:\n'
         '        return reply(\n'
         '            "incomplete",\n'),
    ],
    # A failed ancestry check reads as "not an ancestor", and a commit the clone lacks is under
    # no commit, whether or not the clone's history of it is whole.
    "unanswered-reads-as-no": [
        ('            if not self.is_commit(ancestor):\n'
         '                self._walk_whole(descendant)\n'
         '                self._ancestor_cache[key] = False\n',
         '            if not self.is_commit(ancestor):\n'
         '                self._ancestor_cache[key] = False\n'),
        ('            if res.returncode not in (0, 1):\n'
         '                raise self._unanswered(f"whether {ancestor[:12]} is under '
         '{descendant[:12]}", res)\n'
         '            self._ancestor_cache[key] = res.returncode == 0\n',
         '            self._ancestor_cache[key] = res.returncode == 0\n'),
    ],
    # The hold is written after the marks.
    "hold-after-marks": [
        ('        if stopped:\n'
         '            _write_marker(\n'
         '                hold_path,\n'
         '                {"commit": commit, "reason": reason, "at": _now_utc(), "reviews": '
         'held_reviews, "unanswered": unanswered},\n'
         '            )\n'
         '        # Every receipt this withdrawal marks, its markers written by an earlier run of '
         'it\n'
         '        # included; only a missing marker is written.\n',
         '        # Every receipt this withdrawal marks, its markers written by an earlier run of '
         'it\n'
         '        # included; only a missing marker is written.\n'),
        ('            marked_written.append(rid)\n'
         '        hold_removed = False\n'
         '        if not unanswered and hold_path.exists():\n'
         '            hold_path.unlink(missing_ok=True)\n'
         '            hold_removed = True\n',
         '            marked_written.append(rid)\n'
         '        if stopped:\n'
         '            _write_marker(\n'
         '                hold_path,\n'
         '                {"commit": commit, "reason": reason, "at": _now_utc(), "reviews": '
         'held_reviews, "unanswered": unanswered},\n'
         '            )\n'
         '        hold_removed = False\n'
         '        if not unanswered and hold_path.exists():\n'
         '            hold_path.unlink(missing_ok=True)\n'
         '            hold_removed = True\n'),
    ],
    # A whole call removes the hold before its marks.
    "hold-released-early": [
        ('            marked_written.append(rid)\n'
         '        hold_removed = False\n'
         '        if not unanswered and hold_path.exists():\n'
         '            hold_path.unlink(missing_ok=True)\n'
         '            hold_removed = True\n',
         '            marked_written.append(rid)\n'),
        ('        # Every receipt this withdrawal marks, its markers written by an earlier run of '
         'it\n'
         '        # included; only a missing marker is written.\n',
         '        hold_removed = False\n'
         '        if not unanswered and hold_path.exists():\n'
         '            hold_path.unlink(missing_ok=True)\n'
         '            hold_removed = True\n'
         '        # Every receipt this withdrawal marks, its markers written by an earlier run of '
         'it\n'
         '        # included; only a missing marker is written.\n'),
    ],
    # A stopped rerun, or another commit's whole withdrawal, removes the holds standing when
    # the call began.
    "hold-released-by-any": [
        ('        hold_path = reviews_dir / f"{commit}.hold.json"\n',
         '        hold_path = reviews_dir / f"{commit}.hold.json"\n'
         '        prior_holds = sorted(reviews_dir.glob("*.hold.json")) if reviews_dir.is_dir() '
         'else []\n'),
        ('        if not unanswered and hold_path.exists():\n'
         '            hold_path.unlink(missing_ok=True)\n'
         '            hold_removed = True\n',
         '        for prior in prior_holds:\n'
         '            prior.unlink(missing_ok=True)\n'
         '            hold_removed = True\n'),
    ],
    # The hold lists only the reviews that end on the commit's tree.
    "hold-on-the-judged-part": [
        ('        held_reviews = _receipt_ids(reviews_dir)\n',
         '        held_reviews = sorted(\n'
         '            rid\n'
         '            for rid, r in (\n'
         '                _load_receipts(common_dir, machine=resolved_machine) if '
         'resolved_machine and in_clone else {}\n'
         '            ).items()\n'
         '            if r.tree == sandbox.tree_of(commit)\n'
         '        )\n'),
    ],
    # A stopped call gives no `pending` to the heads a hold may hold up: they are kept.
    "held-heads-kept": [
        ('                elif how in ("pending", "cannot") and hold_commit is not None:\n'
         '                    to_pend.append((head_oid, hold_commit))\n',
         '                elif how in ("pending", "cannot") and hold_commit is not None:\n'
         '                    kept.append(head_oid)\n'),
    ],
    # A stopped call gives `failure` where *Held* gives `pending`.
    "held-heads-failed": [
        ('        *((h, "pending", _pending_description(c), pending) for h, c in to_pend),\n',
         '        *((h, "failure", fail_desc, failed) for h, c in to_pend),\n'),
    ],
    # `publish`'s step 6 reads the marks again and not the holds.
    "publish-rereads-no-hold": [
        ('    receipts = _load_receipts(common_dir, machine=machine)\n'
         '    if not any(receipts[rid].withdrawn for rid in cov.receipts if rid in receipts):\n'
         '        return None\n',
         '    receipts = _without_holds(_load_receipts(common_dir, machine=machine))\n'
         '    if not any(receipts[rid].withdrawn for rid in cov.receipts if rid in receipts):\n'
         '        return None\n'),
    ],
    # A `withdraw` whose server read of its bases fails after its first post writes no hold.
    "unread-writes-no-hold": [
        ('            if server_unread:\n'
         '                unanswered.append(f"the server ({server_unread})")\n',
         '            if server_unread:\n'
         '                pass\n'),
    ],
    # The tree a commit names is read as held whether or not this clone holds it (the WIP of
    # 12-16 08:54, seed 31: a `--filter=tree:0` clone was refused with a full review named).
    "tree-by-its-id": [
        ('                tree = self._graph[oid][0]\n'
         '                if tree in self._missing_trees:\n'
         '                    raise Unanswered(f"the tree {tree[:12]} of {oid[:12]} is not in '
         'this clone")\n',
         '                tree = self._graph[oid][0]\n'),
    ],
    # A refusal on a judgement that stopped names the review the cure finds, as an answered
    # "no" does (INTERFACE section 1, *The cure holds*).
    "stop-names-a-review": [
        ('            if cov.unanswered:\n'
         '                return _PublishResult(outcome="refused", head=head, branch=branch, '
         'reason=lacking_refusal(cov.unanswered))\n',
         ''),
        ('            if cov.unanswered:\n'
         '                return lacking_refusal(cov.unanswered)\n',
         ''),
    ],
    # A whole call fails a head another commit's hold holds up where the first way `covers`
    # finds, as if nothing were marked, needs a marked review (mo-shallow-then-whole-dated).
    "whole-fails-by-first-way": [
        ('                if _evaluate_covers(sandbox, receipts_current, head_oid, '
         'base).covered:\n'
         '                    return "kept", None, read\n',
         '                if _evaluate_covers(sandbox, receipts_current, head_oid, '
         'base).covered:\n'
         '                    return "kept", None, read\n'
         '                _first = _evaluate_covers(sandbox, _as_if_unmarked(receipts_current), '
         'head_oid, base)\n'
         '                if not stopped and _first.covered and any(\n'
         '                        receipts_current[r].marked for r in _first.receipts if r in '
         'receipts_current):\n'
         '                    return "failure", None, read\n'),
    ],
    # A `withdraw` that judged nothing of a commit this clone holds answers `withdrawn`
    # (mo-shallow-then-whole-one-date).
    "judged-nothing-here-withdrawn": [
        ('    if stopped:\n'
         '        return reply(\n'
         '            "incomplete",\n',
         '    if stopped and (marked_written or not in_clone):\n'
         '        return reply(\n'
         '            "incomplete",\n'),
    ],
    # `publish` passes over a hold whose questions were all the server's (mo-server-cut).
    "publish-past-server-hold": [
        ('def _taken_since_judged(',
         'def _past_server_holds(common_dir, receipts):\n'
         '    """The candidate fault: a hold whose questions were all the server\'s holds '
         'nothing."""\n'
         '    server = {h["commit"] for h in _read_holds(common_dir / "verify-reviews")\n'
         '              if h["unanswered"] and all(str(u).startswith("the server") for u in '
         'h["unanswered"])}\n'
         '    return {rid: replace(r, held_by=tuple(c for c in r.held_by if c not in server))\n'
         '            for rid, r in receipts.items()}\n'
         '\n'
         '\n'
         'def _taken_since_judged('),
        ('    receipts = _load_receipts(common_dir, machine=machine)\n'
         '    if not any(receipts[rid].withdrawn for rid in cov.receipts if rid in receipts):\n',
         '    receipts = _past_server_holds(common_dir, _load_receipts(common_dir, '
         'machine=machine))\n'
         '    if not any(receipts[rid].withdrawn for rid in cov.receipts if rid in receipts):\n'),
        ('        receipts = _load_receipts(\n'
         '            common_dir, machine=resolved_machine, skipped_origins=skipped_origins\n'
         '        )\n'
         '        cov = _evaluate_covers(sandbox, receipts, head, base_res.base)\n',
         '        receipts = _load_receipts(\n'
         '            common_dir, machine=resolved_machine, skipped_origins=skipped_origins\n'
         '        )\n'
         '        receipts = _past_server_holds(common_dir, receipts)\n'
         '        cov = _evaluate_covers(sandbox, receipts, head, base_res.base)\n'),
    ],
})

# A pinned world named `unit:<module.Class.test>` is a unit test of the plugin's own, run with
# the mutant in the rule's place (run.py, `unit_problems`); the words of each property in
# the assertion that failed name the property it is red for.
UNIT = "unit:"
UNIT_WORDS = {
    "one-mark": "marked is covered on reviews not taken",
    "publish-named-taken": "what publish named is taken",
}

WITNESSES = {
    "tree-binds": ((0, "claim"),),
    # The stale base is the base the success names: the gate would refuse its landing,
    # so its red is the name, no longer the claim (since the base binding of a0ffcc6).
    "tracking-ref-base": ((5, "names-a-base"),),
    "merge-in-clone": ((2, "claim"),),
    "integration-in-chain": ((6, "claim"),),
    "rule3-no-base": ((3, "claim"),),
    "withdraw-by-ancestry": ((7, "withdrawn-b"),),
    "withdraw-by-description": ((4, "withdrawn-b"),),
    "chain-by-pointer": ((0, "claim"),),
    "adjacent-without-continuing": ((1, "claim"),),
    "receipt-believed-anywhere": tuple((seed, "withdrawn-b") for seed in
                                       (23, 62, 101, 140, 179, 218, 257, 296)),
    "withdraw-needs-receipt": ((303, "withdrawn-a"),),
    "withdraw-own-receipts": tuple((seed, "withdrawn-b") for seed in
                                   (304, 315, 326, 337, 348, 359, 370)),
    "withdraw-reads-back-once": tuple((seed, "withdrawn-a") for seed in
                                      (307, 318, 329, 340, 351, 362, 373)),
    "fork-by-pr-list": ((19, "published-where"),),
    "withdraw-this-run-only": (("withdraw-opened-later", "withdrawn-b"),),
    "publish-newest-only": ((377, "final"), (378, "final")),
    "publish-leaves-overwritten": (("publish-over-failure", "final"), (422, "final")),
    "publish-reads-marks-once": (("withdraw-inside-publish", "withdrawn-c"),),
    "reread-as-delta": (("reread-later", "what-is-refused"),),
    "reread-any-trees": (("reread-astray", "claim"),),
    "reread-closes-course": (("course-left-open", "claim"),),
    "reread-drops-the-rejected": ((8, "ended"),),
    "refused-post-unconfirmed": (("cut-publish", "report"),),
    # Y reviewed twice and X read two ways: the READY link a later link names is on every
    # way through it, so leaving it out leaves X's other ways' reviews alone too.
    "withdraw-undermarks": (("rd4-under-kept-cover", "withdrawn-b"),),
    "since-judged-unconfirmed": (("withdraw-inside-publish", "withdrawn-c"),),
    "here-leaves-success": (("republish-marked", "withdrawn-c"),),
    "here-answers-unread": (("republish-marked", "withdrawn-c"),),
    "complete-answered-unread": (("withdraw-clean-merge", "what-is-refused"),),
    "complete-answered-withdrawn": (("withdraw-clean-merge", "what-is-refused"),),
    "publish-over-newest-failure": (("cut-publish-full", "final"),),
    # The gate never takes a head with several merge bases, so the claim is not asserted
    # there; the success it posts is the green that misleads (the DA, 2026-12-14).
    "several-bases-unchecked": (("several-bases", "gate-never-takes"),),
    "context-blind": (("other-context-newest", "final"),),
    "default-branch-main": (("withdraw", "what-is-refused"),),
    # A withdrawal takes the re-read with its link (withdraw-takes-decision.md, corner 2):
    # only a kill between the two marker writes leaves the link marked and the re-read not.
    "reread-outlives-its-link": (("reread-link-cut-then-publish", "ended"),),
    "cure-reviews-head": (("A", "cure"), ("reread-labels", "cure")),
    "success-names-no-base": (("A", "names-a-base"),),
    "names-main-tip": (("published-again-covered", "names-a-base"),),
    "published-at-any-base": (("published-again-covered", "names-a-base"),),
    "ungoverned-posts": (("no-queue", "governed"),),
    "bypass-always-ignored": (("always-bypass", "governed"),),
    "cure-continues-a-settled-link": (("cure-settled-course", "cure"),
                                      ("cure-settled-reread", "cure")),
    "cure-commit-off-head-only": (("cure-dirty-checkout", "cure"),),
    "cure-off-branch-head": (("cure-not-branch-head", "cure"),),
    "withdraw-counts-other-marks": (("rd4-under-marked-earlier", "withdrawn-b"),),
    "withdraw-overmarks": (("lane-withdraw", "withdrawn-b"),),
    "withdraw-overfails": (("lane-withdraw", "withdrawn-b"),),
    "date-limited-walk": (("date-skew", "what-is-refused"),),
    "shortcut-before-governance": (("probe-governance-lost", "governed"),),
    "withdraw-at-current-base-only": (("moved-withdraw", "withdrawn-b"),),
    "open-head-at-current-base": (("open-head-moved", "withdrawn-b"),),
    "open-head-foreign-base-unjudged": (("open-head-foreign-base", "withdrawn-b"),
                                        ("open-head-foreign-base-absent", "withdrawn-b")),
    "open-head-newest-success-only": (("open-head-moved-no-url", "withdrawn-b"),
                                      ("cut-moved-contest", "withdrawn-b")),
    "open-head-oldest-named-base": (("rd3-two-named-bases", "withdrawn-b"),),
    "no-chain-from-merge": (("rd4-stray-publish-only", "what-is-refused"),),
    "readback-keeps-a-landed-success": (("rd3-contest-names-A", "withdrawn-a"),),
    # withdraw-takes-decision.md, section 5, with the builder's corrections at ce4f598: rule
    # 1a's every chain takes both reviews of A in rd4-reviewed-twice-under, and rule 1b
    # through A both twins in rd5-twins-pointer-1-again, so neither tells these apart.
    "withdraw-until-uncovered": (("rd4-two-deltas", "withdrawn-b"),
                                 ("rd4-two-deltas-stacked", "withdrawn-b")),
    "withdraw-one-integration-review": (("rd4-twin-integrations", "withdrawn-b"),),
    "withdraw-keeps-one-of-two": (("rd4-twins-under-merge", "withdrawn-b"),
                                  ("dz-twice-under-merge", "withdrawn-b")),
    "ways-by-pointer": (("rd5-squash-again", "withdrawn-b"),),
    "ways-first-chain-only": (("rd4-twins-under-course-from-above", "withdrawn-b"),
                              ("rd4-two-deltas", "withdrawn-b")),
    "ways-first-rule-only": (("dz-full-and-from-merge", "withdrawn-b"),),
    "ways-through-uncovered": (("dz-dangling-own", "withdrawn-b"),
                               ("dz-never-covered-under-merge", "withdrawn-b")),
    "withdraw-at-named-bases-only": (("delta-moved", "withdrawn-b"),
                                     ("delta-moved-then-g", "withdrawn-b")),
    "withdraw-newest-success-only": (("older-success", "withdrawn-b"),
                                     ("older-success-off-history", "withdrawn-b")),
    # The stopped withdrawal (stopped-withdrawal-decision.md). The two depth rows are held
    # by unit tests: the oracle's ways have no bound (ORACLE.md, Depth).
    "depth-by-route": (("unit:test_proof_witnesses.DepthWitnessTest.test_two_routes",
                        "one-mark"),),
    "depth-flag-kept": (("unit:test_proof_witnesses.DepthWitnessTest.test_shallow_first",
                         "publish-named-taken"),),
    "stop-says-only": (("mo-shallow-then-whole-dated", "withdrawn-c"),),
    "stop-answers-withdrawn": (("mo-shallow-then-whole-one-date", "held"),),
    "unanswered-reads-as-no": (("mo-shallow-then-whole-one-date", "withdrawn-b"),),
    "hold-after-marks": (("mo-cut-stopped", "held"),),
    "hold-released-early": (("mo-cut-whole", "held"),),
    "hold-released-by-any": (("mo-shallow-then-whole-dated", "held"),),
    "hold-on-the-judged-part": (("mo-shallow-then-whole-dated", "held"),),
    "held-heads-kept": (("mo-sibling-taken", "held"),),
    "held-heads-failed": (("mo-sibling-released", "held"),),
    "publish-rereads-no-hold": (("mo-race", "held"),),
    "unread-writes-no-hold": (("mo-server-cut", "held"),),
    "tree-by-its-id": (("partial", "cure"),),
    # The tree the cure's review needs is not there: the rule's `Unanswered` escapes.
    "stop-names-a-review": (("partial", "escaped"),),
    # The three that only one required case each catches (the grid).
    "whole-fails-by-first-way": (("mo-shallow-then-whole-dated", "withdrawn-b"),),
    "judged-nothing-here-withdrawn": (("mo-shallow-then-whole-one-date", "held"),),
    "publish-past-server-hold": (("mo-server-cut", "held"),),
}

_loaded = {}


def source(name):
    """The rule's text with the mutation applied; DoesNotApply names the replacement."""
    text = RULE.read_text(encoding="utf-8")
    for number, (old, new) in enumerate(MUTATIONS[name], 1):
        found = text.count(old)
        if found != 1:
            first = old.strip().splitlines()[0] if old.strip() else repr(old)
            raise DoesNotApply(f"{name} does not apply: replacement {number} "
                               f"({first!r}) is found {found} times, not once")
        text = text.replace(old, new)
    return text


def load(name=None):
    """The rule's module, or a mutant of it loaded from a temporary copy under /tmp."""
    if name in _loaded:
        return _loaded[name]
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    if name is None:
        import verify_verdict
        module = verify_verdict
    else:
        load(None)  # its `import bounded` resolves to the scripts directory's module
        text = source(name)
        label = "verify_verdict_mutant_" + re.sub(r"\W", "_", name)
        saved = list(sys.path)
        with tempfile.TemporaryDirectory(prefix="rule-mutant-", dir="/tmp") as tmp:
            path = Path(tmp) / "verify_verdict.py"
            path.write_text(text, encoding="utf-8")
            spec = importlib.util.spec_from_file_location(label, path)
            module = importlib.util.module_from_spec(spec)
            # Dataclasses resolve their annotations through the module's entry here.
            sys.modules[label] = module
            try:
                spec.loader.exec_module(module)
            except BaseException:
                del sys.modules[label]
                raise
            finally:
                sys.path[:] = saved
    _loaded[name] = module
    return module
