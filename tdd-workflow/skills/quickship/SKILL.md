---
name: quickship
description: Only for work on main in the repository's primary checkout - in a worktree or on a feature branch, land with /ship instead. Validate, commit, merge origin/main and push directly to main without a review PR (where main requires GitHub's merge queue, through a PR the queue lands). It ends when the commit is on main or its PR is queued: it deploys nothing. Runs when the user types /quickship, after /approve quickship, or under the owner's standing approval (`release-approval-gate.py --status` names it; docs/STANDING-APPROVAL.md).
release-actions: push-main | merge
argument-hint: "[commit message]"
allowed-tools: Bash(git *), Bash(gh *), Bash(npm *), Bash(pnpm *), Bash(node *), Bash(jq *), Bash(date *), Bash(curl *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/verify-state.py *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/release-run.py *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/merge-queue.py *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/wait-mergeable.py *)
---

# Quick Ship

## Context (pre-computed)

- Branch: !`git branch --show-current`
- Status: !`git status --short`
- Worktree: !`git rev-parse --show-toplevel`
- Worktrees: !`git worktree list --porcelain`

`<REPO>` is the `<owner>/<name>` in `git remote get-url origin`, the repository every
push here goes to. Every `gh` call and script below names it (`-R <REPO>`,
`repos/<REPO>/…`, `--repo <REPO>`), so none reads gh's default repository.

**The approval.** This run's approval (the typed `/quickship`, or
`/approve quickship`) is spent by the landing taking effect, never by invoking
this skill, by a push that was rejected or by a PR the merge queue removed: retry
in this session without asking again. It covers ONE landing, a push to `main` OR
one merge of its own PR through the merge queue. A staging deploy (`/deploy`) and
production (`/promote`, `/release`, `/hotfix`) need their own approval.

1. **Only main, in the primary checkout.** Otherwise STOP and use /ship from the
   feature branch. Never switch branches in a shared tree. If nothing changed, STOP.
   **Which landing path:** `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/merge-queue.py mode --repo <REPO>`.
   `1` `merge_queue=none` → push to main (step 7). `0` `merge_queue=required` →
   GitHub refuses every push to main (`GH013 … Changes must be made through the
   merge queue`), so step 7 lands through a PR instead. `2` → GitHub could not be
   read: report it and STOP, never guess.
2. **VERIFY before changing HEAD.** `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/verify-state.py check` must exit 0: the READY
   verdict in `.claude/.verify-state.json` covers exactly the current contents.
   Otherwise complete VERIFY first, or review the changed paths it names.
   Check before committing and merging main, so integration does not re-arm VERIFY.
3. **Commit.** Stage relevant changes and create a conventional commit, using
   $ARGUMENTS when supplied. Keep unrelated changes out.
   `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/verify-state.py check --commit HEAD` must
   then exit 0: the commit holds exactly the reviewed contents. An index staged
   before the review can commit other contents than the files on disk, which the
   working-tree check in step 2 cannot see. On a refusal, review the paths it names.
4. **Integrate.** `git fetch origin main`, then
   `git merge --no-edit -m "chore: integrate origin/main before shipping" origin/main`.
   Resolve conflicts and finish the merge with that same conventional subject.
   Right after the merge commit, run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/verify-state.py integrate`. Exit 0: the
   merge is exactly git's clean merge of the reviewed work and main, and the verdict
   covers it without another review. Exit 1 names the paths a conflict resolution, a hand edit or a hook changed: start an integration review of exactly this merge, `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/verify-state.py review-start --integration` (it needs the checkout to equal the merge commit), give its output and the contracts those paths touch to a correctness review as VERIFY step 2a does, and once the reviewer has ended it READY run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/verify-state.py record`.
   The same holds for every later integration retry.
   Keep commit hooks enabled. Never rewrite history or force-push.
5. **Validate the merged tree**, as the pre-queue check says
   (`${CLAUDE_PLUGIN_ROOT}/skills/ship/pre-queue-check.md` section 3, with step 1's
   mode). **Through the merge queue**, a clean or conflict-only integration runs no
   new check: VERIFY's check stands and the queue proves the merge result, so go
   on to step 6. **Directly**, nothing else proves the merged tree: read this checkout's own
   `package.json` after merging. With `precheck`, run `pnpm precheck`; otherwise, with
   `ship:check`, run `pnpm ship:check`; add tests, packages or checks
   only with a reason, never narrow its floor. Exit `0` passes; `1` fails; `2`
   refuses the environment. Resolve the named cause; no other exit is a pass.
   Without either script follow `${CLAUDE_PLUGIN_ROOT}/skills/ship/generic.md`.
   Background calls that can exceed about 8 minutes; its completion wakes you, so carry the workflow on from it in that turn.
6. **Report main health.** Read the newest `endoxia/main-health` status on origin's
   main tip; print red, pending or missing status and whether this change fixes a
   red. A red main does not block this push. Through a merge queue a landing can no
   longer turn main red by a semantic conflict: the queue proves the merge result
   before main moves.
7. **Push.** Before every push, `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/verify-state.py check --commit HEAD` must exit 0, so
   nothing a hook or a later commit added goes out unreviewed.
   - **Direct** (`merge_queue=none`): `git push origin main`,
     alone and unredirected: the release gate reads the commit it pushed from its
     `<old>..<new>  main -> main` line. A non-fast-forward rejection means main
     moved: fetch, merge, `integrate` and validate again, then retry. Confirm the
     pushed commit `<P>` (`git rev-parse HEAD`, the `<new>` of that line).
   - **Through the merge queue** (`merge_queue=required`): `<C>` is
     `git rev-parse HEAD`, `<S>` its first 12 characters. Push it to a branch of
     its own, `git push origin HEAD:refs/heads/quickship/<S>` (not a release: the
     approval is spent by the merge), then open the PR
     `gh pr create -R <REPO> --base main --head quickship/<S> --title "<the commit's conventional subject>" --body "Landed by /quickship through the merge queue."`
     and take `<PR>` from the URL it prints. Then land it exactly as /ship's "Land
     through the merge queue" (a) to (c) says (`${CLAUDE_PLUGIN_ROOT}/skills/ship/SKILL.md`),
     with `<SHA>` = `<C>`: `wait-mergeable.py <PR> --head <C> --queue --repo <REPO>`, then
     `gh pr merge <PR> -R <REPO> --squash --match-head-commit <C>`, then
     `merge-queue.py await <PR> --head <C> --slice-min 9 --repo <REPO>` as a background command,
     every exit read as /ship's (c) reads it (`head_moved` dequeues first, `2` is
     read again once).
     `merged=<M>` → `<P>` is `<M>`, the squash commit the queue put on main; delete
     the branch (`gh api -X DELETE repos/<REPO>/git/refs/heads/quickship/<S>`,
     a 422 means it is already gone). `removed` → name the failing merge-group run (or that its runs were still
     `running` or `unread`);
     a fix is a new commit, checked and pushed to the same branch after
     `merge-queue.py dequeue <PR> --repo <REPO>`, landed under this same unspent approval. Local
     main keeps the commits the queue squashed; the next integration merges
     origin/main in without changing a file for them. Never reset or rewrite it.
8. **Report, and end.** The landed commit `<P>`, or that the PR is queued. Deploy
   nothing, push no tag and watch no release run: staging follows main within the
   hour, and the repository's own workflow does it (it rolls main when main
   moved, and before every promote, watched by one session). **Never create or
   push a `deploy-*` tag:** the staging release writes it itself once staging
   verified the release, so a pushed one starts nothing and falsely marks `<P>`
   as verified. `/deploy` gets main onto staging sooner (a dispatch).
