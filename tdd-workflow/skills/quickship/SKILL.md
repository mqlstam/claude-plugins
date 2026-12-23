---
name: quickship
description: Only for work on main in the repository's primary checkout - in a worktree or on a feature branch, land with /ship instead. Validate, commit, merge origin/main and push directly to main without a review PR (where main requires GitHub's merge queue, through a PR the queue lands). It ends when the commit is on main or its PR is queued: it deploys nothing. Runs when the user types /quickship, after /approve quickship, or under the owner's standing approval (`release-approval-gate.py --status` names it; docs/STANDING-APPROVAL.md).
release-actions: push-main | merge
argument-hint: "[commit message]"
allowed-tools: Bash(git *), Bash(gh *), Bash(npm *), Bash(pnpm *), Bash(node *), Bash(jq *), Bash(date *), Bash(curl *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/verify-state.py *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/release-run.py *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/merge-queue.py *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/queue_hold.py *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/wait-mergeable.py *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/origin-commit.py *)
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
   Require `branch=main` and `origin-commit.py` (no branch named) saying origin's main, otherwise stop and use /ship.
   `1` `merge_queue=none` → push to main (step 7). `0` `merge_queue=required` →
   GitHub refuses every push to main (`GH013 … Changes must be made through the
   merge queue`), so step 7 lands through a PR instead. `2` → GitHub could not be
   read, or the queue this repository needs is gone or switched off (`merge_queue=gone`,
   `merge_queue=off`): report it and
   STOP, never guess and never push to main instead.
2. **VERIFY before changing HEAD.** Complete VERIFY first so a reviewer's READY receipt
   covers the current contents (`review-start --full` or `--delta`, then the reviewer's
   `review-end`).
3. **Commit.** Stage relevant changes and create a conventional commit, using
   $ARGUMENTS when supplied. Keep unrelated changes out.
4. **Integrate.** `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/origin-commit.py main` prints <B>, the
   commit origin's main is at, fetched by its id. It moves no ref: this checkout is every
   session's without a worktree, and a plain git fetch origin main moves the `origin/main` every
   worktree of the clone shares, failing when another lane fetches at the same moment and
   leaving whatever the last fetch brought. No step here reads `origin/main`; each takes <B>.
   Then `git merge --no-edit -m "chore: integrate origin/main before shipping" <B>`.
   Resolve conflicts and finish the merge with that same conventional subject.
   A clean merge keeps the verdict; a conflict resolution, hand edit or hook change needs
   an integration review (`python3 ${CLAUDE_PLUGIN_ROOT}/scripts/verify-state.py review-start --integration --main <B>`
   and a correctness reviewer). Keep commit hooks enabled. Never rewrite history or force-push.
5. Record <C> from `git rev-parse HEAD`; <B> is the id step 4 printed.
   On the direct route require `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/verify-state.py check-direct <C> <B>`
   to pass. For uncovered contents obtain a full review of the actual committed
   `review-start --full --main <B> --commit <C>` tree, then repeat the check. Honor any holds.
   **Validate the merged tree**, as the pre-queue check says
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
6. **Report main health.** Read the newest `endoxia/main-health` status on <B>, origin's
   main tip as step 4 read it; print red, pending or missing status and whether this change fixes a
   red. A red main does not block this push. Through a merge queue a landing can no
   longer turn main red by a semantic conflict: the queue proves the merge result
   before main moves.
7. **Push.**
   Require the same clean HEAD <C>, and `origin-commit.py main` printing the same <B>, or restart
   integration and validation.
   - **Direct** (`merge_queue=none`) requires the same `check-direct <C> <B>` again.
     Only on exit 0 run `git push origin <C>:refs/heads/main` alone and unredirected.
     Confirm the pushed <P> from the push result against <C>, never from `origin/main`: the
     push moves that shared ref only on the side, and leaves it where it was when another
     lane holds it (git reports `cannot lock ref` and still exits 0). A non-fast-forward
     rejection restarts step 4, including both checks and validation.
   - **Through the merge queue** (`merge_queue=required`), <S> is <C>'s prefix,
     its first 12 characters. Push it to a branch of
     its own, `git push origin <C>:refs/heads/quickship/<S>` (not a release: the
     approval is spent by the merge), open the PR
     `gh pr create -R <REPO> --base main --head quickship/<S> --title "<the commit's conventional subject>" --body "Landed by /quickship through the merge queue."`,
     and run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/verify-state.py publish <C>` (must exit 0;
     exit 6 means the review holds without a gate. Report that and follow /ship
     using the printed route and merge line. Read other exits as /ship does).
     Take `<PR>` and `<base>` from `publish`'s output. Require the same repo, PR,
     main base and <C>. On queue=no follow /ship’s direct PR route instead of the queue steps below. On queue=yes run
     `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/queue_hold.py show --repo <REPO>` first, and where another thread
     holds the queue (exit 3) end on the hand-over `/ship` describes. Then land it as `/ship` says
     (`${CLAUDE_PLUGIN_ROOT}/skills/ship/SKILL.md`), with `<SHA>` = `<C>`:
     `wait-mergeable.py <PR> --head <C> --base <base> --queue --repo <REPO>`, then
     `gh pr merge <PR> -R <REPO> --squash --match-head-commit <C>`, then
     `merge-queue.py await <PR> --head <C> --base <base> --slice-min 28 --repo <REPO>`
     in the background (its completion wakes you), every exit read as `/ship` reads it
     (`head_moved` dequeues first until the ruleset requires `verify/verdict`; `landed_elsewhere`
     reports first; `2` is read again once).
     `merged=<M>` → `<P>` is `<M>`, the squash commit the queue put on main.
     `removed` → name the failing merge-group run (or that its runs were still
     `running` or `unread`);
     a fix replaces <C> with the new reviewed and validated HEAD, pushed by that ID and published to the same branch after
     `merge-queue.py dequeue <PR> --repo <REPO>`, landed under this same unspent approval. Local
     main keeps the commits the queue squashed; the next integration merges
     origin's main (step 4's <B>) in without changing a file for them. Never reset or rewrite it.
8. **Report, and end.** The landed commit `<P>`, that the PR is queued, or the thread it was handed to. Deploy
   nothing, push no tag and watch no release run: staging follows main within the
   hour, and the repository's own workflow does it (it rolls main when main
   moved, and before every promote, watched by one session). **Never create or
   push a `deploy-*` tag:** the staging release writes it itself once staging
   verified the release, so a pushed one starts nothing and falsely marks `<P>`
   as verified. `/deploy` gets main onto staging sooner (a dispatch).
