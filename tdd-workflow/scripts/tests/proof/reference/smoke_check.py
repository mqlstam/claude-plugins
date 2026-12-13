#!/usr/bin/env python3
"""Small smoke checks for reference.py using fresh /tmp git repositories and a stand-in server."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reference  # noqa: E402


class NotFound(Exception):
    pass


class Unread(Exception):
    pass


def git(cwd: Path, *args: str, check: bool = True) -> str:
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")
    }
    res = subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True)
    if check and res.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed in {cwd}: {res.stderr.strip()}")
    return res.stdout.strip()


class FakeServer:
    def __init__(self, bare_repo: Path, branch: str = "main", identity: str = "bot") -> None:
        self.bare_repo = bare_repo
        self.branch = branch
        self._identity = identity
        self.prs: list[dict] = []
        self.status_map: dict[str, list[dict]] = {}
        self.fail_next: dict[str, Exception] = {}
        self.on_post = None
        self.before_post = None
        self.post_log: list[tuple[str, str, str]] = []

    def _maybe_fail(self, name: str) -> None:
        exc = self.fail_next.pop(name, None)
        if exc is not None:
            raise exc

    def default_branch(self) -> str:
        self._maybe_fail("default_branch")
        return self.branch

    def compare(self, branch: str, head: str) -> dict:
        self._maybe_fail("compare")
        chk = subprocess.run(
            ["git", "cat-file", "-e", f"{head}^{{commit}}"],
            cwd=self.bare_repo,
            capture_output=True,
        )
        if chk.returncode != 0:
            raise NotFound(head)
        tip = git(self.bare_repo, "rev-parse", f"refs/heads/{branch}")
        bases = git(self.bare_repo, "merge-base", "--all", tip, head).splitlines()
        ahead = int(git(self.bare_repo, "rev-list", "--count", f"{tip}..{head}"))
        return {"merge_base": bases[0], "ahead_by": ahead}

    def pulls(self, commit: str) -> list[dict]:
        self._maybe_fail("pulls")
        out = []
        for pr in self.prs:
            head = pr["head"]
            rc = subprocess.run(
                ["git", "merge-base", "--is-ancestor", commit, head],
                cwd=self.bare_repo,
                capture_output=True,
            ).returncode
            if rc == 0:
                out.append(dict(pr))
        return out

    def statuses(self, commit: str) -> list[dict]:
        self._maybe_fail("statuses")
        return list(self.status_map.get(commit, []))

    def post_status(self, commit: str, state: str, description: str) -> None:
        self._maybe_fail("post_status")
        if self.before_post is not None:
            cb = self.before_post
            self.before_post = None
            cb(commit, state, description)
        chk = subprocess.run(
            ["git", "cat-file", "-e", f"{commit}^{{commit}}"],
            cwd=self.bare_repo,
            capture_output=True,
        )
        if chk.returncode != 0:
            raise NotFound(commit)
        self.post_log.append((commit, state, description))
        self.status_map.setdefault(commit, []).insert(
            0,
            {
                "context": "verify/verdict",
                "state": state,
                "description": description,
                "creator": self._identity,
            },
        )
        if self.on_post is not None:
            cb = self.on_post
            self.on_post = None
            cb(commit, state, description)

    def open_heads(self) -> list[dict]:
        self._maybe_fail("open_heads")
        out = []
        for pr in self.prs:
            if pr["state"] != "open":
                continue
            verdict = None
            for st in self.status_map.get(pr["head"], []):
                if st["context"] == "verify/verdict":
                    verdict = st["state"]
                    break
            out.append({"number": pr["number"], "head": pr["head"], "verdict": verdict})
        return out

    def identity(self) -> str:
        self._maybe_fail("identity")
        return self._identity


def write_receipt(
    clone: Path,
    rid: str,
    *,
    kind: str,
    base: str | None,
    tree: str,
    verdict: str = "READY",
    predecessor: str | None = None,
    merge: str | None = None,
    parents: list[str] | None = None,
    covering_review: str | None = None,
    reviewer: str = "native",
    machine: str | None = "m1",
    include_origin: bool = True,
    origin_git_dir: str | None = None,
) -> None:
    common = Path(git(clone, "rev-parse", "--git-common-dir"))
    if not common.is_absolute():
        common = clone / common
    common_real = os.path.realpath(str(common))
    rdir = Path(common_real) / "verify-reviews"
    rdir.mkdir(parents=True, exist_ok=True)
    req = {
        "id": rid,
        "kind": kind,
        "base": base,
        "tree": tree,
        "predecessor": predecessor,
    }
    if merge is not None:
        req["merge"] = merge
    if parents is not None:
        req["parents"] = parents
    if covering_review is not None:
        req["coveringReview"] = covering_review
    (rdir / f"{rid}.json").write_text(json.dumps(req), encoding="utf-8")
    rec: dict = {
        "id": rid,
        "verdict": verdict,
        "tree": tree,
        "reviewer": reviewer,
        "ended": "2026-12-13T00:00:00+00:00",
    }
    if include_origin:
        rec["origin"] = {
            "machine": machine,
            "git_dir": origin_git_dir if origin_git_dir is not None else common_real,
        }
    (rdir / f"{rid}.receipt.json").write_text(json.dumps(rec), encoding="utf-8")


def tree_of(repo: Path, rev: str) -> str:
    return git(repo, "rev-parse", f"{rev}^{{tree}}")


def commit_file(repo: Path, filename: str, content: str, msg: str) -> str:
    (repo / filename).write_text(content, encoding="utf-8")
    git(repo, "add", filename)
    git(repo, "commit", "-m", msg)
    return git(repo, "rev-parse", "HEAD")


def init_world(td: Path) -> tuple[Path, Path, FakeServer, str]:
    srv_repo = td / "server.git"
    git(td, "init", "--bare", "-q", "-b", "main", str(srv_repo))
    clone = td / "clone"
    git(td, "clone", "-q", str(srv_repo), str(clone))
    git(clone, "config", "user.email", "test@example.com")
    git(clone, "config", "user.name", "Test")
    m0 = commit_file(clone, "base.txt", "base\n", "m0")
    git(clone, "push", "-q", "origin", "main")
    return srv_repo, clone, FakeServer(srv_repo), m0


def snapshot_files(root: Path) -> set[tuple[str, int]]:
    out = set()
    for p in root.rglob("*"):
        if p.is_file():
            out.add((str(p.relative_to(root)), p.stat().st_size))
    return out


def test_rules_and_mutations() -> None:
    # 1. Basic Rule 1, NEEDS_FIX -> delta, chain-by-pointer, adjacent-without-continuing, empty chain.
    with tempfile.TemporaryDirectory(prefix="smoke-ref-") as raw:
        td = Path(raw)
        _, clone, srv, m0 = init_world(td)
        git(clone, "checkout", "-q", "-b", "feat")
        c1 = commit_file(clone, "a.txt", "v1\n", "c1")
        c2 = commit_file(clone, "a.txt", "v2\n", "c2")
        c3 = commit_file(clone, "a.txt", "v3\n", "c3")
        git(clone, "push", "-q", "origin", "feat")

        # Empty chain: m0 against m0
        res_empty = reference.covers(str(clone), m0, m0, machine="m1")
        assert res_empty["covered"] is True and res_empty["receipts"] == [], res_empty

        # NEEDS_FIX r1: m0 -> c1
        write_receipt(clone, "0000000000000001", kind="full", base=tree_of(clone, m0), tree=tree_of(clone, c1), verdict="NEEDS_FIX")
        assert not reference.covers(str(clone), c1, m0, machine="m1")["covered"]

        # Unrelated READY r2: c1 -> c2 (predecessor=None)
        write_receipt(clone, "0000000000000002", kind="delta", base=tree_of(clone, c1), tree=tree_of(clone, c2), verdict="READY", predecessor=None)
        assert not reference.covers(str(clone), c2, m0, machine="m1")["covered"], "NEEDS_FIX must not be settled by non-continuing READY"
        assert reference.covers(str(clone), c2, m0, mutation="adjacent-without-continuing", machine="m1")["covered"], "adjacent-without-continuing must accept"

        # Pointer-joined READY r3: predecessor=r1, base=c2 (skips c1->c2!), tree=c3
        write_receipt(clone, "0000000000000003", kind="delta", base=tree_of(clone, c2), tree=tree_of(clone, c3), verdict="READY", predecessor="0000000000000001")
        assert not reference.covers(str(clone), c3, m0, machine="m1")["covered"], "pointer must not stand in for tree equality"
        assert reference.covers(str(clone), c3, m0, mutation="chain-by-pointer", machine="m1")["covered"], "chain-by-pointer must accept"

        # Proper continuing delta r4: predecessor=r1, base=c1, tree=c2
        write_receipt(clone, "0000000000000004", kind="delta", base=tree_of(clone, c1), tree=tree_of(clone, c2), verdict="READY", predecessor="0000000000000001", reviewer="attested:codex:t1")
        cov2 = reference.covers(str(clone), c2, m0, machine="m1")
        assert cov2["covered"] and cov2["how"] == "reviewed" and cov2["receipts"] == ["0000000000000001", "0000000000000004"], cov2

        # Publish happy path + description pointer + idempotent retry + fork refusal + unread/unconfirmed
        before_files = snapshot_files(clone)
        srv.prs.append({"number": 1, "state": "open", "head": c2, "head_in_repo": True, "base": "main"})
        p1 = reference.publish(str(clone), c2, srv, machine="m1")
        assert p1["outcome"] == "published" and p1["posted"] is True, p1
        assert snapshot_files(clone) == before_files, "publish must write nothing into clone"
        expected_suffix = f" @ m1:{os.path.realpath(str(clone / '.git'))}"
        posted_desc = srv.statuses(c2)[0]["description"]
        assert posted_desc.endswith(expected_suffix) and len(posted_desc) <= 140, posted_desc
        p2 = reference.publish(str(clone), c2, srv, machine="m1")
        assert p2["outcome"] == "published" and p2["posted"] is False, p2

        # Fork PR refusal (closed fork PR ignored; open fork PR refused)
        srv.prs.append({"number": 2, "state": "closed", "head": c2, "head_in_repo": False, "base": "main"})
        assert reference.publish(str(clone), c2, srv, machine="m1")["outcome"] == "published"
        srv.prs.append({"number": 3, "state": "open", "head": c2, "head_in_repo": False, "base": "main"})
        assert reference.publish(str(clone), c2, srv, machine="m1")["outcome"] == "refused"
        srv.prs.pop()

        # Unread before POST -> unread; Unread on POST -> unconfirmed (posted=True)
        srv.status_map.clear()
        srv.fail_next["pulls"] = Unread("timeout")
        pu = reference.publish(str(clone), c2, srv, machine="m1")
        assert pu["outcome"] == "unread" and pu["posted"] is False, pu

        srv.fail_next["post_status"] = Unread("502")
        puc = reference.publish(str(clone), c2, srv, machine="m1")
        assert puc["outcome"] == "unconfirmed" and puc["posted"] is True, puc

        # Withdrawal race between POST and readback -> withdrawn (posted=True)
        def inject_failure(h, _s, _d):
            srv.status_map[h].insert(0, {"context": "verify/verdict", "state": "failure", "description": "withdrawn", "creator": "other"})
        srv.on_post = inject_failure
        prace = reference.publish(str(clone), c2, srv, machine="m1")
        assert prace["outcome"] == "withdrawn" and prace["posted"] is True, prace
        # Subsequent publish sees failure -> withdrawn (posted=False)
        pfail = reference.publish(str(clone), c2, srv, machine="m1")
        assert pfail["outcome"] == "withdrawn" and pfail["posted"] is False, pfail

    # 2. merge -s ours (tree-binds) + Rule 2 clean merge + fix after merge + Rule 3 + rule3-no-base + integration-in-chain
    with tempfile.TemporaryDirectory(prefix="smoke-ref-") as raw:
        td = Path(raw)
        _, clone, srv, m0 = init_world(td)
        git(clone, "checkout", "-q", "-b", "feat")
        c1 = commit_file(clone, "feat.txt", "f1\n", "c1")
        write_receipt(clone, "0000000000000010", kind="full", base=tree_of(clone, m0), tree=tree_of(clone, c1))

        git(clone, "checkout", "-q", "main")
        m1 = commit_file(clone, "main.txt", "m1\n", "m1")
        git(clone, "push", "-q", "origin", "main")

        # merge -s ours: drops main.txt
        git(clone, "checkout", "-q", "-b", "ours-branch", c1)
        git(clone, "merge", "-q", "-s", "ours", "--no-edit", m1)
        h_ours = git(clone, "rev-parse", "HEAD")
        git(clone, "push", "-q", "origin", "ours-branch")
        assert not reference.covers(str(clone), h_ours, m1, machine="m1")["covered"]
        assert reference.covers(str(clone), h_ours, m1, mutation="tree-binds", machine="m1")["covered"]
        assert reference.publish(str(clone), h_ours, srv, machine="m1")["outcome"] == "refused"
        assert reference.publish(str(clone), h_ours, srv, mutation="tree-binds", machine="m1")["outcome"] == "published"

        # Clean merge of main (Rule 2) + v2 delta fix on top (Rule 1 from covered ancestor)
        git(clone, "checkout", "-q", "feat")
        git(clone, "merge", "-q", "--no-edit", m1)
        m_clean = git(clone, "rev-parse", "HEAD")
        cov_m = reference.covers(str(clone), m_clean, m1, machine="m1")
        assert cov_m["covered"] and cov_m["how"] == "clean merge of main" and cov_m["receipts"] == ["0000000000000010"], cov_m

        c_fix = commit_file(clone, "feat.txt", "f2\n", "fix after merge")
        write_receipt(clone, "0000000000000011", kind="delta", base=tree_of(clone, m_clean), tree=tree_of(clone, c_fix), predecessor=None)
        cov_fix = reference.covers(str(clone), c_fix, m1, machine="m1")
        assert cov_fix["covered"] and cov_fix["how"] == "reviewed" and cov_fix["receipts"] == ["0000000000000010", "0000000000000011"], cov_fix

        # Conflict merge (Rule 3) + rule3-no-base + integration-in-chain
        git(clone, "checkout", "-q", "main")
        m2 = commit_file(clone, "feat.txt", "from-main\n", "m2 conflict")
        git(clone, "push", "-q", "origin", "main")

        git(clone, "checkout", "-q", "feat")
        subprocess.run(["git", "merge", "--no-edit", m2], cwd=clone, capture_output=True)
        (clone / "feat.txt").write_text("resolved\n", encoding="utf-8")
        git(clone, "add", "feat.txt")
        git(clone, "commit", "--no-edit")
        m_conf = git(clone, "rev-parse", "HEAD")
        git(clone, "push", "-q", "origin", "feat")

        # Integration receipt with WRONG base (e.g. tree_of(c_fix))
        write_receipt(
            clone,
            "0000000000000012",
            kind="integration",
            base=tree_of(clone, c_fix),
            tree=tree_of(clone, m_conf),
            merge=m_conf,
            parents=[c_fix, m2],
            covering_review="0000000000000011",
        )
        assert not reference.covers(str(clone), m_conf, m2, machine="m1")["covered"], "wrong integration base must be refused"
        assert reference.covers(str(clone), m_conf, m2, mutation="rule3-no-base", machine="m1")["covered"], "rule3-no-base must accept"

        # Now commit a single-parent commit on m0 with a delta after that integration (no merge in ancestry!)
        git(clone, "checkout", "-q", "-b", "no-merge", m0)
        (clone / "feat.txt").write_text("after-int\n", encoding="utf-8")
        git(clone, "add", "feat.txt")
        git(clone, "commit", "-m", "after-int")
        h_nomerge = git(clone, "rev-parse", "HEAD")
        write_receipt(
            clone,
            "0000000000000013",
            kind="delta",
            base=tree_of(clone, m_conf),
            tree=tree_of(clone, h_nomerge),
            predecessor="0000000000000012",
        )
        # Need r_root from m0 to c_fix's tree to reach integration via parents[0]
        write_receipt(clone, "0000000000000014", kind="full", base=tree_of(clone, m0), tree=tree_of(clone, c_fix))
        assert not reference.covers(str(clone), h_nomerge, m0, machine="m1")["covered"], "integration must never be a link of a read chain"
        assert reference.covers(str(clone), h_nomerge, m0, mutation="integration-in-chain", machine="m1")["covered"], "integration-in-chain must accept"

        # Real git merge-tree conflict tree for Rule 3
        mt = subprocess.run(
            ["git", "merge-tree", "--write-tree", "--name-only", "--no-messages", c_fix, m2],
            cwd=clone,
            capture_output=True,
            text=True,
        )
        assert mt.returncode == 1
        conflict_tree = mt.stdout.splitlines()[0].strip()
        write_receipt(
            clone,
            "0000000000000015",
            kind="integration",
            base=conflict_tree,
            tree=tree_of(clone, m_conf),
            merge=m_conf,
            parents=[c_fix, m2],
        )
        cov_conf = reference.covers(str(clone), m_conf, m2, machine="m1")
        assert cov_conf["covered"] and cov_conf["how"] == "reviewed integration" and "0000000000000015" in cov_conf["receipts"], cov_conf

    # 3. tracking-ref-base (History A: stale clone behind main)
    with tempfile.TemporaryDirectory(prefix="smoke-ref-") as raw:
        td = Path(raw)
        srv_repo, clone1, srv, m0 = init_world(td)
        # Second clone stays at m0 (stale tracking ref)
        clone_stale = td / "stale"
        git(td, "clone", "-q", str(srv_repo), str(clone_stale))
        git(clone_stale, "config", "user.email", "test@example.com")
        git(clone_stale, "config", "user.name", "Test")

        # Main moves m0 -> m1 adding secret.txt
        m1 = commit_file(clone1, "secret.txt", "keep-me\n", "m1")
        git(clone1, "push", "-q", "origin", "main")
        # Feature at m1 deletes secret.txt
        git(clone1, "checkout", "-q", "-b", "feat", m1)
        git(clone1, "rm", "-q", "secret.txt")
        git(clone1, "commit", "-m", "drop secret")
        h_drop = git(clone1, "rev-parse", "HEAD")
        git(clone1, "push", "-q", "origin", "feat")

        # Stale clone fetches feat ONLY (origin/main still at m0!)
        git(clone_stale, "fetch", "-q", "origin", "feat")
        # Review made against stale origin/main (m0 -> h_drop: secret.txt absent in both!)
        write_receipt(clone_stale, "0000000000000020", kind="full", base=tree_of(clone_stale, m0), tree=tree_of(clone_stale, h_drop))
        assert reference.publish(str(clone_stale), h_drop, srv, machine="m1")["outcome"] == "refused"
        assert reference.publish(str(clone_stale), h_drop, srv, mutation="tracking-ref-base", machine="m1")["outcome"] == "published"

    # 4. merge-in-clone (.gitattributes merge=union in clone ignored by bare repo; clone stays untouched)
    with tempfile.TemporaryDirectory(prefix="smoke-ref-") as raw:
        td = Path(raw)
        _, clone, srv, _ = init_world(td)
        (clone / ".gitattributes").write_text("f.txt merge=union\n", encoding="utf-8")
        (clone / "f.txt").write_text("base\n", encoding="utf-8")
        git(clone, "add", ".gitattributes", "f.txt")
        git(clone, "commit", "-m", "add attrs")
        m1 = git(clone, "rev-parse", "HEAD")
        git(clone, "push", "-q", "origin", "main")

        git(clone, "checkout", "-q", "-b", "feat", m1)
        c1 = commit_file(clone, "f.txt", "feat-line\n", "c1")
        write_receipt(clone, "0000000000000030", kind="full", base=tree_of(clone, m1), tree=tree_of(clone, c1))

        git(clone, "checkout", "-q", "main")
        m2 = commit_file(clone, "f.txt", "main-line\n", "m2")
        git(clone, "push", "-q", "origin", "main")

        git(clone, "checkout", "-q", "feat")
        git(clone, "merge", "-q", "--no-edit", m2)  # clean in clone via merge=union!
        h_union = git(clone, "rev-parse", "HEAD")
        git(clone, "push", "-q", "origin", "feat")

        before = snapshot_files(clone)
        assert not reference.covers(str(clone), h_union, m2, machine="m1")["covered"]
        assert reference.covers(str(clone), h_union, m2, mutation="merge-in-clone", machine="m1")["covered"]
        assert snapshot_files(clone) == before, "merge-in-clone must not write into clone"

    # 5. withdraw + withdraw-by-ancestry + withdraw-by-description + withdraw-needs-receipt + Rule 2 withdraw
    with tempfile.TemporaryDirectory(prefix="smoke-ref-") as raw:
        td = Path(raw)
        _, clone, srv, m0 = init_world(td)
        git(clone, "checkout", "-q", "-b", "b1", m0)
        c1 = commit_file(clone, "x.txt", "x1\n", "c1")
        write_receipt(clone, "0000000000000040", kind="full", base=tree_of(clone, m0), tree=tree_of(clone, c1))
        git(clone, "push", "-q", "origin", "b1")

        # Same tree committed again on a separate branch (not a descendant of c1!)
        git(clone, "checkout", "-q", "-b", "b2", m0)
        c1_dup = commit_file(clone, "x.txt", "x1\n", "c1 duplicate tree")
        assert c1_dup != c1 and tree_of(clone, c1_dup) == tree_of(clone, c1)
        git(clone, "push", "-q", "origin", "b2")

        # Clean merge of main onto c1 (Rule 2)
        git(clone, "checkout", "-q", "main")
        m1 = commit_file(clone, "y.txt", "y1\n", "m1")
        git(clone, "push", "-q", "origin", "main")
        git(clone, "checkout", "-q", "-b", "b3", c1)
        git(clone, "merge", "-q", "--no-edit", m1)
        m_clean = git(clone, "rev-parse", "HEAD")
        git(clone, "push", "-q", "origin", "b3")

        # Another merge of main onto c1 that ALSO has its own full review -> stays green!
        git(clone, "checkout", "-q", "-b", "b4", c1)
        git(clone, "merge", "-q", "--no-edit", m1)
        m_other = commit_file(clone, "z.txt", "z1\n", "extra")
        write_receipt(clone, "0000000000000041", kind="full", base=tree_of(clone, m1), tree=tree_of(clone, m_other))
        git(clone, "push", "-q", "origin", "b4")

        # Fix after clean merge (delta 0042) — its published description carries root 0040, NOT 0042!
        git(clone, "checkout", "-q", "-b", "b5", m_clean)
        c_delta = commit_file(clone, "w.txt", "w1\n", "delta after merge")
        write_receipt(clone, "0000000000000042", kind="delta", base=tree_of(clone, m_clean), tree=tree_of(clone, c_delta))
        git(clone, "push", "-q", "origin", "b5")

        for idx, h in enumerate([c1, c1_dup, m_clean, m_other, c_delta], start=1):
            srv.prs.append({"number": idx, "state": "open", "head": h, "head_in_repo": True, "base": "main"})
            pub = reference.publish(str(clone), h, srv, machine="m1")
            assert pub["outcome"] == "published", (idx, pub)

        # Rule 2 withdraw under withdraw-own-receipts posts failure on m_clean, marks nothing, names first parent c1!
        w_r2_own = reference.withdraw(str(clone), m_clean, "bad merge", srv, mutation="withdraw-own-receipts", machine="m1")
        assert w_r2_own["outcome"] == "withdrawn" and w_r2_own["marked"] == [] and w_r2_own["failed"] == [m_clean], w_r2_own
        assert c1 in w_r2_own["reason"] and srv.statuses(m_clean)[0]["state"] == "failure", w_r2_own
        assert srv.statuses(c1)[0]["state"] == "success", "withdraw-own-receipts must leave c1 green"
        # Restore m_clean green
        srv.status_map[m_clean].pop(0)

        # Rule 2 withdraw under real rule marks 0040 under m_clean and fails m_clean, c1, c1_dup, c_delta; keeps m_other!
        w_r2 = reference.withdraw(str(clone), m_clean, "bad merge", srv, machine="m1")
        assert w_r2["outcome"] == "withdrawn" and w_r2["marked"] == ["0000000000000040"], w_r2
        assert w_r2["failed"][0] == m_clean and set(w_r2["failed"]) == {m_clean, c1, c1_dup, c_delta}, w_r2
        assert w_r2["kept"] == [m_other], w_r2
        # Reset for remaining section 5 tests
        (clone / ".git" / "verify-reviews" / "0000000000000040.withdrawn.json").unlink()
        srv.status_map.clear()
        for h in [c1, c1_dup, m_clean, m_other, c_delta]:
            assert reference.publish(str(clone), h, srv, machine="m1")["outcome"] == "published"

        # withdraw-by-description on c_delta misses c_delta because description carries root 0040, not 0042!
        w_desc = reference.withdraw(str(clone), c_delta, "bad delta", srv, mutation="withdraw-by-description", machine="m1")
        assert w_desc["outcome"] == "withdrawn" and w_desc["marked"] == ["0000000000000042"]
        assert c_delta not in w_desc["failed"] and c_delta in w_desc["kept"], w_desc
        (clone / ".git" / "verify-reviews" / "0000000000000042.withdrawn.json").unlink()

        # withdraw-by-ancestry on c1 misses c1_dup (same tree, not descendant of c1)
        w_anc = reference.withdraw(str(clone), c1, "bad c1", srv, mutation="withdraw-by-ancestry", machine="m1")
        assert w_anc["outcome"] == "withdrawn"
        assert c1_dup not in w_anc["failed"] and c1 in w_anc["failed"], w_anc

        # Reset server statuses and markers for real withdraw test
        (clone / ".git" / "verify-reviews" / "0000000000000040.withdrawn.json").unlink()
        srv.status_map.clear()
        for h in [c1, c1_dup, m_clean, m_other, c_delta]:
            assert reference.publish(str(clone), h, srv, machine="m1")["outcome"] == "published"

        # Real withdraw on c1: fails c1 first, then c1_dup, m_clean, c_delta; keeps m_other!
        w_real = reference.withdraw(str(clone), c1, "bug in x.txt", srv, machine="m1")
        assert w_real["outcome"] == "withdrawn", w_real
        assert w_real["marked"] == ["0000000000000040"], w_real
        assert w_real["failed"][0] == c1 and set(w_real["failed"]) == {c1, c1_dup, m_clean, c_delta}, w_real
        assert w_real["kept"] == [m_other], w_real
        assert w_real["not_judged"] == [] and w_real["pointers"] == {}, w_real
        # Marker exists and covers/publish refuse now
        assert (clone / ".git" / "verify-reviews" / "0000000000000040.withdrawn.json").is_file()
        assert not reference.covers(str(clone), c1, m0, machine="m1")["covered"]
        assert reference.publish(str(clone), c1, srv, machine="m1")["outcome"] == "refused"

    # 6. Replace ref ignored, shallow missing objects refused, bare clone & worktree & symlink supported
    with tempfile.TemporaryDirectory(prefix="smoke-ref-") as raw:
        td = Path(raw)
        srv_repo, clone, srv, m0 = init_world(td)
        git(clone, "checkout", "-q", "-b", "feat")
        c1 = commit_file(clone, "a.txt", "good\n", "c1")
        c2 = commit_file(clone, "a.txt", "evil\n", "c2")
        git(clone, "push", "-q", "origin", "feat")
        write_receipt(clone, "0000000000000050", kind="full", base=tree_of(clone, m0), tree=tree_of(clone, c1))

        # Replace c2 with c1 in clone: clone sees c1's tree, bare repo must still see c2's real tree!
        git(clone, "replace", c2, c1)
        assert not reference.covers(str(clone), c2, m0, machine="m1")["covered"], "replace ref must not fool covers"
        assert reference.publish(str(clone), c2, srv, machine="m1")["outcome"] == "refused"
        git(clone, "replace", "-d", c2)

        # Bare clone works as `clone`
        bare_clone = td / "bare-clone.git"
        git(td, "clone", "-q", "--bare", str(srv_repo), str(bare_clone))
        write_receipt(bare_clone, "0000000000000051", kind="full", base=tree_of(clone, m0), tree=tree_of(clone, c1))
        assert reference.covers(str(bare_clone), c1, m0, machine="m1")["covered"]

        # Linked worktree AND symlink to clone resolve to same common git dir realpath
        wt = td / "wt"
        git(clone, "worktree", "add", "-q", "-b", "wt-br", str(wt), c1)
        assert reference.covers(str(wt), c1, m0, machine="m1")["covered"]
        clone_link = td / "clone-symlink"
        clone_link.symlink_to(clone)
        assert reference.covers(str(clone_link), c1, m0, machine="m1")["covered"]

        # Shallow clone with missing objects refused (naming shallow)
        shallow_clone = td / "shallow"
        git(td, "clone", "-q", "--depth=1", "-b", "feat", f"file://{srv_repo}", str(shallow_clone))
        write_receipt(shallow_clone, "0000000000000052", kind="full", base=tree_of(clone, m0), tree=tree_of(clone, c2))
        pub_sh = reference.publish(str(shallow_clone), c2, srv, machine="m1")
        assert pub_sh["outcome"] == "refused" and "shallow" in pub_sh["reason"].lower(), pub_sh

    # 7. Criss-cross (multiple merge bases) refused by publish count check
    with tempfile.TemporaryDirectory(prefix="smoke-ref-") as raw:
        td = Path(raw)
        _, clone, srv, m0 = init_world(td)
        git(clone, "checkout", "-q", "-b", "b1", m0)
        a1 = commit_file(clone, "a.txt", "a1\n", "a1")
        git(clone, "checkout", "-q", "main")
        b1 = commit_file(clone, "b.txt", "b1\n", "b1")
        # Criss-cross: main merges a1, b1 merges b1
        git(clone, "merge", "-q", "--no-edit", a1)
        git(clone, "push", "-q", "origin", "main")
        git(clone, "checkout", "-q", "b1")
        git(clone, "merge", "-q", "--no-edit", b1)
        h_cc = git(clone, "rev-parse", "HEAD")
        git(clone, "push", "-q", "origin", "b1")
        write_receipt(clone, "0000000000000060", kind="full", base=tree_of(clone, a1), tree=tree_of(clone, h_cc))
        pub_cc = reference.publish(str(clone), h_cc, srv, machine="m1")
        assert pub_cc["outcome"] == "refused" and "mismatch" in pub_cc["reason"].lower(), pub_cc

    # 8. Rule 3 withdraw marks ONLY integration receipt, + not_judged head with verbatim pointer, + duplicate own reviews
    with tempfile.TemporaryDirectory(prefix="smoke-ref-") as raw:
        td = Path(raw)
        srv_repo, clone, srv, m0 = init_world(td)
        git(clone, "checkout", "-q", "-b", "feat", m0)
        c1 = commit_file(clone, "f.txt", "feat\n", "c1")
        write_receipt(clone, "0000000000000070", kind="full", base=tree_of(clone, m0), tree=tree_of(clone, c1))
        git(clone, "push", "-q", "origin", "feat")

        git(clone, "checkout", "-q", "main")
        m1 = commit_file(clone, "f.txt", "main\n", "m1")
        git(clone, "push", "-q", "origin", "main")

        git(clone, "checkout", "-q", "-b", "feat-merged", c1)
        subprocess.run(["git", "merge", "--no-edit", m1], cwd=clone, capture_output=True)
        (clone / "f.txt").write_text("both\n", encoding="utf-8")
        git(clone, "add", "f.txt")
        git(clone, "commit", "--no-edit")
        m_int = git(clone, "rev-parse", "HEAD")
        git(clone, "push", "-q", "origin", "feat-merged")

        mt = subprocess.run(
            ["git", "merge-tree", "--write-tree", "--name-only", "--no-messages", c1, m1],
            cwd=clone,
            capture_output=True,
            text=True,
        )
        assert mt.returncode == 1
        conflict_tree = mt.stdout.splitlines()[0].strip()
        write_receipt(clone, "0000000000000071", kind="integration", base=conflict_tree, tree=tree_of(clone, m_int), merge=m_int, parents=[c1, m1])

        # Legacy 1.22.1 delta after integration review
        c_after = commit_file(clone, "g.txt", "after\n", "fix after int")
        git(clone, "push", "-q", "origin", "feat-merged")
        write_receipt(clone, "0000000000000072", kind="delta", base=tree_of(clone, m_int), tree=tree_of(clone, c_after), predecessor="0000000000000071")

        # Another green PR created & published from a second clone (NOT fetched into `clone`)
        clone2 = td / "clone2"
        git(td, "clone", "-q", str(srv_repo), str(clone2))
        git(clone2, "config", "user.email", "test@example.com")
        git(clone2, "config", "user.name", "Test")
        git(clone2, "checkout", "-q", "-b", "other-pr")
        other_head = commit_file(clone2, "other.txt", "other\n", "other")
        git(clone2, "push", "-q", "origin", "other-pr")
        write_receipt(clone2, "0000000000000079", kind="full", base=tree_of(clone2, m1), tree=tree_of(clone2, other_head), machine="m2")

        srv.prs = [
            {"number": 1, "state": "open", "head": c1, "head_in_repo": True, "base": "main"},
            {"number": 2, "state": "open", "head": m_int, "head_in_repo": True, "base": "main"},
            {"number": 3, "state": "open", "head": c_after, "head_in_repo": True, "base": "main"},
            {"number": 4, "state": "open", "head": other_head, "head_in_repo": True, "base": "main"},
        ]
        for h in [c1, m_int, c_after]:
            assert reference.publish(str(clone), h, srv, machine="m1")["outcome"] == "published"
        assert reference.publish(str(clone2), other_head, srv, machine="m2")["outcome"] == "published"
        other_desc = srv.statuses(other_head)[0]["description"]
        assert f"@ m2:{os.path.realpath(str(clone2 / '.git'))}" in other_desc, other_desc

        # Withdraw m_int under withdraw-own-receipts: marks ONLY 0071 (not 0070!), fails [m_int, c_after], keeps c1!
        w_int_own = reference.withdraw(
            str(clone), m_int, "bad conflict resolution", srv, mutation="withdraw-own-receipts", machine="m1"
        )
        assert w_int_own["outcome"] == "withdrawn", w_int_own
        assert w_int_own["marked"] == ["0000000000000071"], w_int_own
        assert w_int_own["failed"] == [m_int, c_after], w_int_own
        assert w_int_own["kept"] == [c1], w_int_own
        assert w_int_own["not_judged"] == [other_head], w_int_own
        assert w_int_own["pointers"] == {other_head: other_desc}, w_int_own

        # Restore statuses and 0071 marker, then test real withdraw on m_int:
        # marks BOTH 0070 and 0071; fails m_int first plus c1 and c_after; kept == []; other_head not_judged!
        (clone / ".git" / "verify-reviews" / "0000000000000071.withdrawn.json").unlink()
        srv.status_map.clear()
        for h in [c1, m_int, c_after]:
            assert reference.publish(str(clone), h, srv, machine="m1")["outcome"] == "published"
        assert reference.publish(str(clone2), other_head, srv, machine="m2")["outcome"] == "published"
        other_desc = srv.statuses(other_head)[0]["description"]

        w_int = reference.withdraw(str(clone), m_int, "bad conflict resolution", srv, machine="m1")
        assert w_int["outcome"] == "withdrawn", w_int
        assert set(w_int["marked"]) == {"0000000000000070", "0000000000000071"}, w_int
        assert w_int["failed"][0] == m_int and set(w_int["failed"]) == {m_int, c1, c_after}, w_int
        assert w_int["kept"] == [], w_int
        assert w_int["not_judged"] == [other_head], w_int
        assert w_int["pointers"] == {other_head: other_desc}, w_int

        # Duplicate own reviews on c1: restore 0070, add 0073, withdraw c1 marks BOTH so c1 itself fails!
        (clone / ".git" / "verify-reviews" / "0000000000000070.withdrawn.json").unlink()
        srv.status_map.pop(c1, None)
        assert reference.publish(str(clone), c1, srv, machine="m1")["outcome"] == "published"
        write_receipt(clone, "0000000000000073", kind="full", base=tree_of(clone, m0), tree=tree_of(clone, c1))
        w_dup = reference.withdraw(str(clone), c1, "c1 itself bad", srv, machine="m1")
        assert w_dup["outcome"] == "withdrawn", w_dup
        assert set(w_dup["marked"]) == {"0000000000000070", "0000000000000073"}, w_dup
        assert w_dup["failed"] == [c1], w_dup

    # 9. shallowint (shallow file with all objects present) — built with ordinary commit + merge
    with tempfile.TemporaryDirectory(prefix="smoke-ref-") as raw:
        td = Path(raw)
        srv_repo, clone, srv, m0 = init_world(td)
        m1 = commit_file(clone, "drop.txt", "temp\n", "m1 add drop.txt")
        git(clone, "push", "-q", "origin", "main")
        # Side branch from m0 so f2 has a second parent descending to m0
        git(clone, "checkout", "-q", "-b", "side", m0)
        b0 = commit_file(clone, "side.txt", "side\n", "b0")
        git(clone, "checkout", "-q", "-b", "feat", m1)
        f1 = commit_file(clone, "f.txt", "f1\n", "f1")
        git(clone, "merge", "-q", "--no-edit", b0)
        f2 = git(clone, "rev-parse", "HEAD")
        write_receipt(clone, "0000000000000080", kind="full", base=tree_of(clone, m1), tree=tree_of(clone, f2))

        git(clone, "checkout", "-q", "main")
        git(clone, "rm", "-q", "drop.txt")
        git(clone, "commit", "-m", "m2 delete drop.txt")
        m2 = git(clone, "rev-parse", "HEAD")
        git(clone, "push", "-q", "origin", "main")

        # Write a shallow file cutting f1 (all objects remain in .git/objects)
        shallow_file = clone / ".git" / "shallow"
        shallow_file.write_text(f"{f1}\n", encoding="utf-8")
        # Merge m2 into f2 inside the shallow-cut clone: clone thinks merge-base is m0, so drop.txt stays!
        git(clone, "checkout", "-q", "feat")
        git(clone, "merge", "-q", "--no-edit", m2)
        h_shallow = git(clone, "rev-parse", "HEAD")
        assert (clone / "drop.txt").exists(), "shallow clone merge should wrongly keep drop.txt"
        git(srv_repo, "config", "receive.shallowUpdate", "true")
        git(clone, "push", "-q", "origin", "feat")

        # Real rule computes merge from true base m1 (where drop.txt is deleted) -> refuses h_shallow!
        assert not reference.covers(str(clone), h_shallow, m2, machine="m1")["covered"]
        assert reference.publish(str(clone), h_shallow, srv, machine="m1")["outcome"] == "refused"
        # merge-in-clone uses clone's shallow file -> wrongly accepts h_shallow!
        assert reference.covers(str(clone), h_shallow, m2, mutation="merge-in-clone", machine="m1")["covered"]
        assert reference.publish(str(clone), h_shallow, srv, mutation="merge-in-clone", machine="m1")["outcome"] == "published"

    # 10. Blobless clone: 3-way merge of a file edited on both sides refuses without fetching
    with tempfile.TemporaryDirectory(prefix="smoke-ref-") as raw:
        td = Path(raw)
        srv_repo, clone, srv, m0 = init_world(td)
        m1 = commit_file(clone, "s.txt", "1\n2\n3\n4\n5\n6\n7\n8\n9\n", "m1")
        git(clone, "push", "-q", "origin", "main")
        git(clone, "checkout", "-q", "-b", "feat", m1)
        f1 = commit_file(clone, "s.txt", "A\n2\n3\n4\n5\n6\n7\n8\n9\n", "f1")
        git(clone, "checkout", "-q", "main")
        m2 = commit_file(clone, "s.txt", "1\n2\n3\n4\n5\n6\n7\n8\nZ\n", "m2")
        git(clone, "push", "-q", "origin", "main")
        git(clone, "checkout", "-q", "feat")
        git(clone, "merge", "-q", "--no-edit", m2)
        h_3way = git(clone, "rev-parse", "HEAD")
        git(clone, "push", "-q", "origin", "feat")

        git(srv_repo, "config", "uploadpack.allowFilter", "true")
        blobless = td / "blobless"
        git(td, "clone", "-q", "--filter=blob:none", "--no-checkout", f"file://{srv_repo}", str(blobless))
        git(blobless, "fetch", "-q", "--filter=blob:none", "origin", "feat")
        write_receipt(blobless, "0000000000000090", kind="full", base=tree_of(clone, m1), tree=tree_of(clone, f1))
        before = snapshot_files(blobless)
        assert not reference.covers(str(blobless), h_3way, m2, machine="m1")["covered"], "blobless clone must refuse 3-way merge"
        assert snapshot_files(blobless) == before, "blobless clone must fetch nothing"

    # 11. Second pass: receipt origin checks, receipt-believed-anywhere, machine=None, env isolation
    with tempfile.TemporaryDirectory(prefix="smoke-ref-") as raw:
        td = Path(raw)
        srv_repo, clone_a, srv, m0 = init_world(td)
        git(clone_a, "checkout", "-q", "-b", "feat")
        c1 = commit_file(clone_a, "a.txt", "v1\n", "c1")
        git(clone_a, "push", "-q", "origin", "feat")

        # 11a. 1.22.1 receipt without origin -> refused normally, accepted under receipt-believed-anywhere
        write_receipt(clone_a, "0000000000000100", kind="full", base=tree_of(clone_a, m0), tree=tree_of(clone_a, c1), include_origin=False)
        assert not reference.covers(str(clone_a), c1, m0, machine="m1")["covered"]
        assert reference.covers(str(clone_a), c1, m0, mutation="receipt-believed-anywhere", machine="m1")["covered"]
        assert reference.publish(str(clone_a), c1, srv, machine="m1")["outcome"] == "refused"
        assert reference.publish(str(clone_a), c1, srv, mutation="receipt-believed-anywhere", machine="m1")["outcome"] == "published"
        srv.status_map.clear()
        (clone_a / ".git" / "verify-reviews" / "0000000000000100.json").unlink()
        (clone_a / ".git" / "verify-reviews" / "0000000000000100.receipt.json").unlink()

        # 11b. Receipt with origin (m1, clone_a) -> believed in clone_a on m1, refused on m2, refused when copied to clone_b
        write_receipt(clone_a, "0000000000000101", kind="full", base=tree_of(clone_a, m0), tree=tree_of(clone_a, c1), machine="m1")
        assert reference.covers(str(clone_a), c1, m0, machine="m1")["covered"]
        cov_wrong_m = reference.covers(str(clone_a), c1, m0, machine="m2")
        assert not cov_wrong_m["covered"] and "m1:" in cov_wrong_m["reason"], cov_wrong_m
        assert reference.covers(str(clone_a), c1, m0, mutation="receipt-believed-anywhere", machine="m2")["covered"]

        clone_b = td / "clone_b"
        git(td, "clone", "-q", str(srv_repo), str(clone_b))
        git(clone_b, "fetch", "-q", "origin", "feat")
        # Copy receipt files verbatim from clone_a into clone_b (keeping clone_a's origin!)
        (clone_b / ".git" / "verify-reviews").mkdir(parents=True, exist_ok=True)
        for fname in ("0000000000000101.json", "0000000000000101.receipt.json"):
            (clone_b / ".git" / "verify-reviews" / fname).write_text(
                (clone_a / ".git" / "verify-reviews" / fname).read_text(encoding="utf-8"),
                encoding="utf-8",
            )
        cov_copied = reference.covers(str(clone_b), c1, m0, machine="m1")
        assert not cov_copied["covered"] and os.path.realpath(str(clone_a / ".git")) in cov_copied["reason"], cov_copied
        assert reference.covers(str(clone_b), c1, m0, mutation="receipt-believed-anywhere", machine="m1")["covered"]
        assert reference.publish(str(clone_b), c1, srv, machine="m1")["outcome"] == "refused"

        # 11c. machine=None reads identifier from machine itself (not env)
        real_mid = reference._read_machine_id()
        assert real_mid is not None and len(real_mid) > 0
        write_receipt(clone_a, "0000000000000102", kind="full", base=tree_of(clone_a, m0), tree=tree_of(clone_a, c1), machine=real_mid)
        old_env = dict(os.environ)
        try:
            os.environ["HOME"] = str(td / "fake-home")
            os.environ["GIT_CEILING_DIRECTORIES"] = str(td)
            os.environ["GIT_CONFIG_COUNT"] = "1"
            os.environ["GIT_CONFIG_KEY_0"] = "core.bare"
            os.environ["GIT_CONFIG_VALUE_0"] = "true"
            assert reference.covers(str(clone_a), c1, m0)["covered"]
            pub_auto = reference.publish(str(clone_a), c1, srv)
            assert pub_auto["outcome"] == "published", pub_auto
            assert f" @ {real_mid}:" in srv.statuses(c1)[0]["description"]
        finally:
            os.environ.clear()
            os.environ.update(old_env)

    # 12. Second pass: withdraw from clone without receipts, withdraw NotFound, unconfirmed, unread, long path truncation
    with tempfile.TemporaryDirectory(prefix="smoke-ref-") as raw:
        td = Path(raw)
        srv_repo, clone_a, srv, m0 = init_world(td)
        git(clone_a, "checkout", "-q", "-b", "feat")
        c1 = commit_file(clone_a, "a.txt", "v1\n", "c1")
        git(clone_a, "push", "-q", "origin", "feat")
        write_receipt(clone_a, "0000000000000200", kind="full", base=tree_of(clone_a, m0), tree=tree_of(clone_a, c1), machine="m1")
        srv.prs.append({"number": 1, "state": "open", "head": c1, "head_in_repo": True, "base": "main"})
        assert reference.publish(str(clone_a), c1, srv, machine="m1")["outcome"] == "published"
        c1_pub_desc = srv.statuses(c1)[0]["description"]

        # 12a. Unpushed commit (R lacks it) -> withdraw returns refused with NO marker written!
        c_unpushed = commit_file(clone_a, "local.txt", "local\n", "unpushed")
        write_receipt(clone_a, "0000000000000201", kind="full", base=tree_of(clone_a, m0), tree=tree_of(clone_a, c_unpushed), machine="m1")
        w_404 = reference.withdraw(str(clone_a), c_unpushed, "never pushed", srv, machine="m1")
        assert w_404["outcome"] == "refused" and w_404["marked"] == [] and w_404["failed"] == [], w_404
        assert not (clone_a / ".git" / "verify-reviews" / "0000000000000201.withdrawn.json").exists()

        # 12b. Withdraw from clone_b that holds NO receipts (and does not even have c1 fetched!)
        clone_b = td / "clone_b"
        git(td, "clone", "-q", str(srv_repo), str(clone_b))
        # Under withdraw-needs-receipt: refuses and posts nothing!
        w_need = reference.withdraw(str(clone_b), c1, "bad", srv, mutation="withdraw-needs-receipt", machine="m2")
        assert w_need["outcome"] == "refused" and w_need["failed"] == [] and srv.statuses(c1)[0]["state"] == "success", w_need

        # Under real rule: posts failure on c1, marks nothing, reason includes c1's publish pointer!
        w_remote = reference.withdraw(str(clone_b), c1, "bad remote", srv, machine="m2")
        assert w_remote["outcome"] == "withdrawn" and w_remote["marked"] == [] and w_remote["failed"] == [c1], w_remote
        assert w_remote["pointers"] == {} and c1_pub_desc in w_remote["reason"], w_remote
        assert srv.statuses(c1)[0]["state"] == "failure"

        # 12c. Single readback race during withdraw:
        # withdraw-reads-back-once -> outcome='unconfirmed' leaving success newest;
        # real rule -> retries post_status(failure), confirms failure, returns outcome='withdrawn'!
        srv.status_map.clear()
        assert reference.publish(str(clone_a), c1, srv, machine="m1")["outcome"] == "published"
        def race_success_once(h, _s, _d):
            srv.status_map[h].insert(0, {"context": "verify/verdict", "state": "success", "description": "raced", "creator": "other"})
        srv.on_post = race_success_once
        w_once = reference.withdraw(str(clone_b), c1, "bad race", srv, mutation="withdraw-reads-back-once", machine="m2")
        assert w_once["outcome"] == "unconfirmed" and w_once["failed"] == [c1], w_once
        assert srv.statuses(c1)[0]["state"] == "success"

        srv.status_map.clear()
        assert reference.publish(str(clone_a), c1, srv, machine="m1")["outcome"] == "published"
        srv.on_post = race_success_once
        w_retry = reference.withdraw(str(clone_b), c1, "bad race", srv, machine="m2")
        assert w_retry["outcome"] == "withdrawn" and w_retry["failed"] == [c1], w_retry
        assert srv.statuses(c1)[0]["state"] == "failure"

        # 12d. Unread after first post + mark -> outcome='unread' with failed=[c1] and marked=[0200]
        srv.status_map.clear()
        assert reference.publish(str(clone_a), c1, srv, machine="m1")["outcome"] == "published"
        srv.fail_next["open_heads"] = Unread("503")
        w_unr = reference.withdraw(str(clone_a), c1, "bad unread", srv, machine="m1")
        assert w_unr["outcome"] == "unread" and w_unr["failed"] == [c1] and w_unr["marked"] == ["0000000000000200"], w_unr

        # 12e. Long path left-truncation in publish status description (<= 140 chars)
        deep = td / ("a" * 35) / ("b" * 35) / ("c" * 35) / "deep-clone"
        deep.parent.mkdir(parents=True, exist_ok=True)
        git(td, "clone", "-q", str(srv_repo), str(deep))
        git(deep, "fetch", "-q", "origin", "feat")
        write_receipt(deep, "0000000000000202", kind="full", base=tree_of(deep, m0), tree=tree_of(deep, c1), machine="m-long")
        srv.status_map.clear()
        p_long = reference.publish(str(deep), c1, srv, machine="m-long")
        assert p_long["outcome"] == "published", p_long
        desc_long = srv.statuses(c1)[0]["description"]
        assert len(desc_long) == 140 and " @ m-long:..." in desc_long and desc_long.endswith("deep-clone/.git"), desc_long

    # 13. Third pass: all 14 mutations, withdraw multi-review ancestor + empty commit, 3-post retry bound, publish finality
    assert len(reference.MUTATIONS) == 14, reference.MUTATIONS
    with tempfile.TemporaryDirectory(prefix="smoke-ref-") as raw:
        td = Path(raw)
        srv_repo, clone, srv, m0 = init_world(td)
        git(clone, "checkout", "-q", "-b", "feat", m0)
        c1 = commit_file(clone, "a.txt", "a1\n", "c1")
        git(clone, "push", "-q", "origin", "feat")
        write_receipt(clone, "0000000000000301", kind="full", base=tree_of(clone, m0), tree=tree_of(clone, c1), machine="m1")
        write_receipt(clone, "0000000000000302", kind="full", base=tree_of(clone, m0), tree=tree_of(clone, c1), machine="m1")

        # Clean merge onto c1 (which has TWO full reviews 0301 and 0302) + empty commit on top of m_clean
        git(clone, "checkout", "-q", "main")
        m1 = commit_file(clone, "b.txt", "b1\n", "m1")
        git(clone, "push", "-q", "origin", "main")
        git(clone, "checkout", "-q", "-b", "merged", c1)
        git(clone, "merge", "-q", "--no-edit", m1)
        m_clean = git(clone, "rev-parse", "HEAD")
        git(clone, "commit", "--allow-empty", "-m", "empty on merge")
        c_empty = git(clone, "rev-parse", "HEAD")
        git(clone, "push", "-q", "origin", "merged")

        srv.prs = [
            {"number": 1, "state": "open", "head": c1, "head_in_repo": True, "base": "main"},
            {"number": 2, "state": "open", "head": m_clean, "head_in_repo": True, "base": "main"},
            {"number": 3, "state": "open", "head": c_empty, "head_in_repo": True, "base": "main"},
        ]
        for h in [c1, m_clean, c_empty]:
            assert reference.publish(str(clone), h, srv, machine="m1")["outcome"] == "published"

        # 13a. Withdraw c_empty marks BOTH 0301 and 0302 under m_clean/c1, failing c_empty, m_clean, and c1!
        w_emp = reference.withdraw(str(clone), c_empty, "bad empty head", srv, machine="m1")
        assert w_emp["outcome"] == "withdrawn", w_emp
        assert set(w_emp["marked"]) == {"0000000000000301", "0000000000000302"}, w_emp
        assert w_emp["failed"][0] == c_empty and set(w_emp["failed"]) == {c_empty, m_clean, c1}, w_emp
        assert not reference.covers(str(clone), c_empty, m1, machine="m1")["covered"]
        assert not reference.covers(str(clone), m_clean, m1, machine="m1")["covered"]
        assert not reference.covers(str(clone), c1, m0, machine="m1")["covered"]

        # Restore receipts for remaining tests
        for rid in ("0000000000000301", "0000000000000302"):
            (clone / ".git" / "verify-reviews" / f"{rid}.withdrawn.json").unlink()

        # 13b. Withdraw readback retries: 2 competing successes -> 3 posts total -> withdrawn;
        #      3 competing successes -> 3 posts total (not 4!) -> unconfirmed; Unread on retry -> unread.
        clone_other = td / "clone_other"
        git(td, "clone", "-q", str(srv_repo), str(clone_other))

        def make_n_racer(n: int):
            remaining = [n]
            def cb(h, state, _d):
                if state == "failure" and remaining[0] > 0:
                    remaining[0] -= 1
                    srv.status_map[h].insert(
                        0, {"context": "verify/verdict", "state": "success", "description": "racer", "creator": "other"}
                    )
                    if remaining[0] > 0:
                        srv.on_post = cb
            return cb

        # 2 competing successes -> succeeds on 3rd failure post
        srv.status_map.clear()
        srv.post_log.clear()
        assert reference.publish(str(clone), c1, srv, machine="m1")["outcome"] == "published"
        srv.post_log.clear()
        srv.on_post = make_n_racer(2)
        w_2r = reference.withdraw(str(clone_other), c1, "two races", srv, machine="m2")
        assert w_2r["outcome"] == "withdrawn" and w_2r["failed"] == [c1], w_2r
        assert len([p for p in srv.post_log if p[0] == c1 and p[1] == "failure"]) == 3, srv.post_log
        assert srv.statuses(c1)[0]["state"] == "failure"

        # 3 competing successes -> exhausts 3 posts, returns unconfirmed (never posts 4th!)
        srv.status_map.clear()
        assert reference.publish(str(clone), c1, srv, machine="m1")["outcome"] == "published"
        srv.post_log.clear()
        srv.on_post = make_n_racer(3)
        w_3r = reference.withdraw(str(clone_other), c1, "three races", srv, machine="m2")
        assert w_3r["outcome"] == "unconfirmed" and w_3r["failed"] == [c1], w_3r
        assert len([p for p in srv.post_log if p[0] == c1 and p[1] == "failure"]) == 3, srv.post_log
        assert srv.statuses(c1)[0]["state"] == "success"

        # Unread during retry post_status -> returns unread with failed=[c1]
        srv.status_map.clear()
        assert reference.publish(str(clone), c1, srv, machine="m1")["outcome"] == "published"
        def race_then_fail_post(h, _s, _d):
            srv.status_map[h].insert(0, {"context": "verify/verdict", "state": "success", "description": "racer", "creator": "other"})
            srv.fail_next["post_status"] = Unread("503 on retry")
        srv.on_post = race_then_fail_post
        w_runr = reference.withdraw(str(clone_other), c1, "retry unread", srv, machine="m2")
        assert w_runr["outcome"] == "unread" and w_runr["failed"] == [c1], w_runr

        # 13c. publish Step 4 finality (failure under newer success) vs publish-newest-only
        srv.status_map.clear()
        srv.status_map[c1] = [
            {"context": "verify/verdict", "state": "success", "description": "forged", "creator": "other"},
            {"context": "verify/verdict", "state": "failure", "description": "withdrawn: bug", "creator": "bot"},
        ]
        srv.post_log.clear()
        p_buried = reference.publish(str(clone), c1, srv, machine="m1")
        assert p_buried["outcome"] == "withdrawn" and p_buried["posted"] is False and srv.post_log == [], p_buried

        # Also when newest success is by current identity ("bot") over an older failure!
        srv.status_map[c1][0]["creator"] = "bot"
        p_buried_me = reference.publish(str(clone), c1, srv, machine="m1")
        assert p_buried_me["outcome"] == "withdrawn" and p_buried_me["posted"] is False and srv.post_log == [], p_buried_me

        # Under publish-newest-only: sees only newest success, answers published!
        p_mut_me = reference.publish(str(clone), c1, srv, mutation="publish-newest-only", machine="m1")
        assert p_mut_me["outcome"] == "published" and p_mut_me["posted"] is False, p_mut_me
        srv.status_map[c1][0]["creator"] = "other"
        p_mut_other = reference.publish(str(clone), c1, srv, mutation="publish-newest-only", machine="m1")
        assert p_mut_other["outcome"] == "published" and p_mut_other["posted"] is True, p_mut_other

        # 13d. publish Step 6 race: withdrawal lands AFTER Step 4 read and BEFORE Step 5 post_status("success")!
        # Real rule: sees failure under its own success, posts failure again, reads once more, ends with failure newest + outcome='withdrawn'!
        srv.status_map.clear()
        srv.post_log.clear()
        def inject_withdrawal_before_post(h, state, _d):
            if state == "success":
                srv.status_map.setdefault(h, []).insert(
                    0, {"context": "verify/verdict", "state": "failure", "description": "withdrawn: race", "creator": "other"}
                )
        srv.before_post = inject_withdrawal_before_post
        p_restore = reference.publish(str(clone), c1, srv, machine="m1")
        assert p_restore["outcome"] == "withdrawn" and p_restore["posted"] is True, p_restore
        assert srv.statuses(c1)[0]["state"] == "failure", srv.statuses(c1)
        assert srv.statuses(c1)[0]["description"] == "withdrawn: race", srv.statuses(c1)
        assert [(s[1]) for s in srv.post_log] == ["success", "failure"], srv.post_log

        # Same race under publish-newest-only: does NOT restore failure, returns published leaving success newest!
        srv.status_map.clear()
        srv.post_log.clear()
        srv.before_post = inject_withdrawal_before_post
        p_mut_race = reference.publish(str(clone), c1, srv, mutation="publish-newest-only", machine="m1")
        assert p_mut_race["outcome"] == "published" and p_mut_race["posted"] is True, p_mut_race
        assert srv.statuses(c1)[0]["state"] == "success", srv.statuses(c1)

        # Step 6 restore fails on second readback (another success overwrites restored failure) -> unconfirmed!
        srv.status_map.clear()
        def inject_double_race(h, state, _d):
            if state == "success":
                srv.status_map.setdefault(h, []).insert(
                    0, {"context": "verify/verdict", "state": "failure", "description": "withdrawn: race", "creator": "other"}
                )
                def overwrite_restore(h2, st2, _d2):
                    if st2 == "failure":
                        srv.status_map[h2].insert(
                            0, {"context": "verify/verdict", "state": "success", "description": "again", "creator": "other"}
                        )
                    else:
                        srv.on_post = overwrite_restore
                srv.on_post = overwrite_restore
        srv.before_post = inject_double_race
        p_unconf = reference.publish(str(clone), c1, srv, machine="m1")
        assert p_unconf["outcome"] == "unconfirmed" and p_unconf["posted"] is True, p_unconf

        # Step 6 restore raises Unread on restore post -> unconfirmed!
        srv.status_map.clear()
        def inject_race_then_unread(h, state, _d):
            if state == "success":
                srv.status_map.setdefault(h, []).insert(
                    0, {"context": "verify/verdict", "state": "failure", "description": "withdrawn: race", "creator": "other"}
                )
                srv.fail_next["post_status"] = Unread("502 on restore")
        srv.before_post = inject_race_then_unread
        p_unconf_err = reference.publish(str(clone), c1, srv, machine="m1")
        assert p_unconf_err["outcome"] == "unconfirmed" and p_unconf_err["posted"] is True, p_unconf_err

    print("ALL SMOKE CHECKS PASSED")


if __name__ == "__main__":
    test_rules_and_mutations()
