---
name: merge
description: Squash-merge a PR into main, directly or through GitHub's merge queue where main requires one. Runs when the user types /merge, after /approve merge (one run), or under the owner's standing approval (`release-approval-gate.py --status` names it; docs/STANDING-APPROVAL.md).
release-actions: merge
argument-hint: "[PR number or branch name]"
---

# Merge

Every command is one plain call with literal values. Never pipe the merge.
`<REPO>` is the `<owner>/<name>` in `git remote get-url origin`, the repository every
push here goes to. Every `gh` call and script below names it (`-R <REPO>`,
`repos/<REPO>/…`, `--repo <REPO>`), so none reads gh's default repository.
Use this merge approval throughout; do not invoke another release skill. It is
spent by the PR becoming MERGED, never by a failed attempt, and covers the merge
only: no deploy. Where this machine has the agent App
(`${CLAUDE_PLUGIN_ROOT}/docs/APP-SETUP.md`), the owner's approving review on GitHub
of a PR the App opened is this approval too, read by the release gate when the merge
runs: APPROVED on exactly the head `--match-head-commit` names. A push of an update
in step 1 makes a new head, which that review no longer covers: report it and STOP.
Never rewrite history or force-push.
Read main's newest `endoxia/main-health` status with
`gh api repos/<REPO>/commits/main/statuses --jq '[.[] | select(.context == "endoxia/main-health")][0] // null'`.
Print a red and whether this PR fixes it. A red main never blocks a ship or this merge; main CI checks the merged
range and promote gates production. Report missing or pending health too. Through a
merge queue a merge can no longer turn main red by a semantic conflict with another
PR: the queue proves the merge result before main moves.

## Process

1. **Identify the PR.** `$ARGUMENTS` is the PR number or branch, else the current
   branch (`git branch --show-current`). A number:
   `gh pr view <number> -R <REPO> --json number,state,headRefOid,headRefName,baseRefName`.
   A branch: `gh pr list -R <REPO> --head <branch> --base main --state open --json number,state,headRefOid,headRefName,isCrossRepository`,
   its entry with `isCrossRepository` false (`gh pr view <branch>` would read a branch
   named `123` as PR #123). `<PR>`, `<SHA>` (its head) and `<BRANCH>` are written
   literally from here on. State must be `OPEN` and the base `main` (this skill lands
   into main only); otherwise STOP and report it.

   **VERIFY covers the PR head, always.** `git fetch origin <BRANCH>`, then
   `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/verify-state.py check --commit <SHA>` must exit 0. It runs from any
   checkout of this repository: it finds the verdict of the worktree that reviewed
   the work, including integrations it accepted. A missing verdict means VERIFY
   first; changed contents get a review of the paths it names.

   **Prepare the existing PR when needed, under this merge approval.** Inspect
   its validation evidence against `<SHA>`. If integration or validation is needed,
   use the PR branch's own checkout, with a clean tree and HEAD equal to `<SHA>`.
   If this session is elsewhere, STOP and name the required checkout; never switch
   a shared branch. Then `git fetch origin main`, then
   `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/verify-state.py adopt-squash --repo <REPO>` (it records
   the branch's own squash-merged PRs as merged when main's squash commit has the
   PR head's exact tree, so the merge does not replay them against later edits;
   exit 1 names what to fix first), then
   `git merge --no-edit -m "chore: integrate origin/main before shipping" origin/main`.
   Resolve conflicts and finish the merge with that same conventional subject;
   keep commit hooks enabled.
   Right after the merge commit, run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/verify-state.py integrate`. Exit 0: the
   merge is exactly git's clean merge of the reviewed work and main, and the verdict
   covers it without another review. Exit 1 names the paths a conflict resolution, a hand edit or a hook changed: start an integration review of exactly this merge, `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/verify-state.py review-start --integration` (it needs the checkout to equal the merge commit), give its output and the contracts those paths touch to a correctness review as VERIFY step 2a does, and once the reviewer has ended it READY run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/verify-state.py record`.
   Substantive feature changes re-arm VERIFY fully.
   Read this checkout's `package.json` after merging, then let the pre-queue check
   decide (`${CLAUDE_PLUGIN_ROOT}/skills/ship/pre-queue-check.md` section 3, with the
   landing path below). **Through the merge queue**, a clean or conflict-only
   integration runs no new check: the queue proves the merge result. Landing
   directly, run `pnpm precheck` when declared, else `pnpm ship:check` when declared,
   otherwise follow `${CLAUDE_PLUGIN_ROOT}/skills/ship/generic.md`.
   Only exit `0` passes; fix a failure or environment refusal before continuing.
   Use background execution and its completion notification for long commands;
   its completion wakes you, so carry the workflow on from it in that turn.
   Before every push, `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/verify-state.py check --commit HEAD` must exit 0, so
   nothing a hook or a later commit added goes out unreviewed. Push updates with
   `git push origin <BRANCH>`, and set `<SHA>` to the commit you checked and pushed
   (`git rev-parse HEAD`). Read the existing PR again. When the PR's `headRefOid` differs from it, someone else pushed: fetch
   that commit and run `verify-state.py check --commit` on it; adopt it only when
   that exits 0, otherwise STOP and report the unreviewed head. A non-fast-forward rejection requires
   inspecting the new remote head and validating the integrated tree; never force
   the push. Keep this PR; do not create another one.

   **Which landing path.** `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/merge-queue.py mode --repo <REPO>`
   reads main's active rules: `0` `merge_queue=required` → "Through the merge
   queue" below replaces steps 2 to 4; `1` `merge_queue=none` → steps 2 to 4 as
   they stand; `2` → GitHub could not be read: report it and STOP, never guess.

2. **Wait for GitHub to settle its mergeability**, in the background
   (`run_in_background: true`), and act on the completion notification (its
   completion wakes you; carry on from it in that turn):
   `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/wait-mergeable.py <PR> --head <SHA> --repo <REPO>`.
   Right after a push GitHub still reports the previous head's state, and a merge
   in that window is answered "merge conflicts" for a branch without any.
   - `0` `CLEAN` / `HAS_HOOKS` → merge (3).
   - `6` `UNSTABLE` at the 180 s bound → a check that is not required is failing or
     pending. `gh pr checks <PR> -R <REPO>`: a check from a workflow that is disabled in the
     Actions UI (`gh api 'repos/<REPO>/actions/workflows' --jq '.workflows[] | "\(.state)  \(.name)"'`)
     reflects a stale run and is ignored; otherwise name it in the report. Merge (3).
   - `3` `DIRTY` / `BEHIND` → conflicts or main moved: STOP and report.
   - `4` `BLOCKED` → a required check or review is missing: STOP and report.
     `--admin` only when the user explicitly asks to force:
     `gh pr merge <PR> -R <REPO> --squash --admin --match-head-commit <SHA>`. Never silently.
   - `5` `merge_state_wait_deadline` → report the state it names and STOP.
   - `7` → no longer open: go to (4).

3. **Squash-merge:** `gh pr merge <PR> -R <REPO> --squash --match-head-commit <SHA>`.
   No `--delete-branch`: in a worktree gh merges on GitHub, then checks out `main`
   to delete the local branch, fails with `fatal: 'main' is already used by
   worktree at …` and exits 1 after a SUCCESSFUL merge, before it reaches the
   remote branch.

   **Merging does NOT deploy, and this skill ends at the merge.** A deploy starts
   only on a dispatch of the deploy workflow, never on a push to `main` or of a
   tag: never create or push a `deploy-*` tag (the staging release writes it
   itself once staging verified the release, so a pushed one starts nothing and
   falsely marks a commit as verified). This brings work onto `main`; staging
   follows main within the hour, and the repository's own workflow does it (it
   rolls main when main moved, and before every promote). **`/deploy`** is the
   dispatch by hand for when staging must have it sooner (a `/merge` approval
   does not cover a deploy, `/approve merge deploy` covers both). Production is a
   separate **`/promote`**.

4. **The verdict comes from the PR, never from the merge's exit code:**
   `gh pr view <PR> -R <REPO> --json state,mergedAt,mergeCommit --jq '{state, mergedAt, sha: .mergeCommit.oid}'`.
   `MERGED` is the verdict; anything else is a failed merge, and the merge
   command's output is the reason.

5. **Delete the remote branch, after `MERGED` only:**
   `gh api -X DELETE repos/<REPO>/git/refs/heads/<BRANCH>`. Never `main` or
   `master`. A 422 "Reference does not exist" means the repository already deleted
   it ("Automatically delete head branches").

## Through the merge queue

Where main requires GitHub's merge queue, the queue builds the PR on top of main
and the PRs ahead of it and moves main only once the required checks pass on that
result. Main moving is never a reason to integrate; conflicts are. The full
contract, with each exit, is /ship's "Land through the merge queue"
(`${CLAUDE_PLUGIN_ROOT}/skills/ship/SKILL.md`); for /merge:

a. `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/wait-mergeable.py <PR> --head <SHA> --queue --repo <REPO>`,
   in the background. `0` (`CLEAN` / `HAS_HOOKS` / `BEHIND`) → (b). `3` `DIRTY` →
   conflicts: prepare the PR as step 1 says, then wait again. `4` `BLOCKED` at the
   bound → the PR's own required check or a review is missing (`gh pr checks <PR> -R <REPO>`):
   a check still running, wait again; otherwise STOP and report. `5`, `6`, `7` → as
   in step 2.
b. `gh pr merge <PR> -R <REPO> --squash --match-head-commit <SHA>`: on a queue branch gh adds
   the PR to the queue (`will be added to the merge queue for main when ready`, or
   `is already queued to merge`); any other output is a failed enqueue.
c. `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/merge-queue.py await <PR> --head <SHA> --slice-min 9 --repo <REPO>`
   in the foreground (Bash `timeout` 600000). `6` → the same command again with the
   `--until <E>` it printed. `0` `merged=<M>` → the verdict as step 4 reads it, then
   step 5. `3` `removed` → name the failing merge-group run it prints (or that the group's
   runs were still `running` or `unread`: no cause known yet) and STOP: the
   approval is unspent, and a fix lands under it when it is a typed or standing
   approval; a GitHub review of `<SHA>` does not cover the fix's new head. `4` `head_moved` → first
   `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/merge-queue.py dequeue <PR> --repo <REPO>` (its auto-merge
   may still be on and the unreviewed head could enter the queue; a `dequeue` exit
   `2` is run again once, and a second one is reported first: the unreviewed head
   may still land), then STOP and report the unreviewed head. `5` `merge not observed` → report the state and position it names
   (as last read), and STOP. `2` `unread` → GitHub did not answer, so nothing about the PR is known:
   the same command again (with its `--until <E>`, if any); a second `2` → report
   that its state is unknown (queued, merged or removed) and STOP.

Never push to a branch while its PR is queued: first
`python3 ${CLAUDE_PLUGIN_ROOT}/scripts/merge-queue.py dequeue <PR> --repo <REPO>`.

## Local cleanup

**Do NOT print cleanup instructions.** When the session is running inside
a worktree, Claude Code's exit prompt offers to remove the worktree
automatically. The remote branch was deleted in step 5. Local branch /
worktree pruning is the harness's responsibility, not the skill's.

Git itself refuses `git checkout main` / `git branch -d` from a worktree
whose `main` is checked out in a sibling tree (`fatal: 'main' is already
used by worktree at …`; `gh pr merge --delete-branch` prints the same after
a successful remote merge), so attempting it would just produce noise.

## Output

```
Merge Complete!
===============

PR #42: feat: add user notifications
Squash-merged into main as <sha> (admin override: <reason if any>).

HEAD on main: <sha> <subject>
```

End the response there. No "to clean up, run …" footer.
