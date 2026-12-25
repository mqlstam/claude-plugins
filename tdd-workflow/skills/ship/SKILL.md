---
name: ship
description: Land the pull request the owner reviewed - check it is exactly the reviewed work, integrate main if GitHub needs it, squash-merge that PR head (through GitHub's merge queue where main requires one). It ends when the PR is merged, queued or handed to the thread that holds the queue: it deploys nothing and watches no release. Runs when the user types /ship, after /approve ship, when the owner approved the agent App's PR on GitHub, or under the owner's standing approval (`release-approval-gate.py --status` names it; docs/STANDING-APPROVAL.md). Opening the PR for review (phase 1) needs no approval and runs at the end of VERIFY.
release-actions: merge
argument-hint: "[PR title]"
allowed-tools: Bash(git *), Bash(gh *), Bash(npm run *), Bash(pnpm *), Bash(node *), Bash(jq *), Bash(date *), Bash(curl *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/verify-state.py *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/merge-queue.py *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/queue_hold.py *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/wait-mergeable.py *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/release-run.py *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/origin-commit.py *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/agent-github-token.py *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/agent_app.py *)
---

# Ship

`S` is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts`. Each command is one plain call with
literal values, never piped. Stay on your feature branch.

GitHub lands a head only when it carries the VERIFY verdict as a status.
`$S/verify-state.py publish` posts that status on `HEAD`'s commit, from the reviewer's
receipt, and prints `repo=`, `queue=`, `base=` and, for the open PR into the default
branch whose head is that commit, the merge line. It refuses a commit no review covers, says
why, and names the review to make as a command, with any steps before it (a delta continuing
an open NEEDS_FIX, an integration review, a delta from the nearest covered commit, or a full
review): make it exactly as printed, then `publish` again. When no review would be accepted,
it says why instead. Every commit you push for this PR
is followed by `publish`. `<repo>`, `<base>` and `<SHA>` below are the ones it printed.
Exit 5: run `publish` once more, then report. Exit 2 whose reason says `GitHub refused
POST` is GitHub refusing the status: report it with that reason. Any other exit 2 is a
read that failed before anything was written: run `publish` once more, then report.
Exit 6 (`verdict=ungoverned`): the review holds, but nothing gates this repository (its
default branch has no merge queue, or someone may bypass it by pushing directly), so no
status was posted. Land with the merge line it printed and say in the report that the
landing was not gated, with the line `publish` printed about it.
Exit 10 (`queue=gone`, `queue=off`): this repository lands only through its merge queue, and
GitHub names none now, has it switched off, or did not say. A merge would land directly. STOP: merge nothing, by no other route, and report the line it printed.
Exit 7 (`verdict=held`): a `withdraw` in this clone stopped before it could judge its
commit whole, and this commit's cover needs a review it holds. Every answer's first line
names the hold and its cure: do exactly that (fetch the history, run that `withdraw` again,
then `publish` each head it lists), then `publish` this commit again.
Exit 8 (`verdict=pending`): a review of this clone is withdrawn or held and this clone
cannot walk the commit whole, so its green was put on `pending`. Do the fetch its
`unanswered:` line names and run `publish` on the same commit again; it stays out of the
queue until that publishes.
Exit 9 (`verdict=busy`): another command of this clone, which it names, holds the clone's
lock, and nothing was read or written. Run the same command again when that one has ended.
`withdraw`, `review-start` and `review-end` answer `busy` the same way, with exit 9.
Whatever the exit, each `unanswered:` line names a question the call could not answer and
its cure: do the cure.

**Push** the commit you checked. After each commit or merge replace <SHA> with
`git rev-parse HEAD` before validation. Restart VERIFY if HEAD or contents change.
Use that exact SHA for push, `publish <SHA>`, waits and merge. Resolve the default branch
with `gh repo view <repo> --json defaultBranchRef --jq .defaultBranchRef.name`.
Check it matches the PR base, published base and the branch `origin-commit.py` names whenever used.
Stop on disagreement or an absent answer. Push with
`$S/agent-github-token.py run git push origin <SHA>:refs/heads/<branch>`. A push to a PR
that is in the queue takes it out of the queue: push there only when it must not land as
it is.

**Open for review** (no approval; VERIFY does this at READY). Commit the reviewed work
with hooks on, push, and open the PR with
`$S/agent-github-token.py run gh pr create -R <repo> --base <default branch> --head <branch> --title "<conventional title>" --body-file .claude/gate-out/pr-body.md`
(`$S/agent-github-token.py run gh pr edit <PR> -R <repo> --body-file .claude/gate-out/pr-body.md` for an open one). The body: a summary; `## Validation`
with the check that ran, on which commit, its result, each changed file's direct tests and theirs, who read the review (the reviewer
identity `review-end` printed, and the model that read), what the runtime check drove and
read, and each `- NOT RUN: <flow> (<reason>)`. A step owed after a release stands where the
project's rules keep such steps; a project without such a rule gets it as a plain line in the
body and in your report.
Then `publish`, and link the PR to the thread (`link_pull_request`). A PR GitHub shows as conflicting
(`gh pr view <PR> -R <repo> --json mergeable`) is resolved as under Yours before you
report. Without an approval in force, watch the PR (`watch_pull_request`) and end the turn on the report. Woken
by a review: `$S/agent_app.py review <PR> -R <repo>`; approved → land, after reading any comment
that asks for a change; changes asked → fix, VERIFY the fix, push, `publish`.

**Land.** The approval is the typed `/ship`, `/approve ship`, the owner's approving
GitHub review of exactly the head, or the standing approval naming `ship`. It covers one
merge and is spent only when that merge takes effect. On entry or an approval wake,
read the PR state, head and base again. Stop on a changed target, changed SHA or
closed PR. If already queued, resume step 3 with the
approved SHA. Otherwise run `publish <SHA>` again for that exact approved head and
require a fresh matching merge line before settling. No merge line: the PR does not go
into the default branch, or its head is another commit; report that and stop.
With `queue=yes`, first ask whether this thread may queue:
`$S/queue_hold.py show --repo <repo>`. Exit 0: go on. Exit 3: it may not, and the last line
says why. Where another thread holds the queue, send that holder the PR number and `<SHA>`
as the line says and end the turn: that hand-over is the end of this landing, so report `handed over` with the holder's thread. The
holder integrates, checks and queues it. A merge refused later because the queue was held
since ends the same way. Exit 2: run it once more, then report and queue nothing.
1. Once per landing, when `publish` printed `queue=yes` and the approval is not only a
   GitHub review: `$S/origin-commit.py <base>` prints `<M>`, the commit origin's <base> is
   at, fetched by its id. It moves no ref: every worktree of a clone shares `origin/*`, and a
   plain git fetch origin that moves them fails when another lane fetches at the same moment.
   Merge `<M>` in when `HEAD` lacks it
   (`git merge --no-edit -m "chore: integrate origin/<base> before shipping" <M>`,
   running any command `$S/verify-state.py adopt-squash --repo <repo> --main <M>` prints first),
   run the pre-queue check on the result (`${CLAUDE_SKILL_DIR}/pre-queue-check.md`),
   push, `publish`. A head that fails the check is fixed, never queued.
2. `$S/wait-mergeable.py <PR> --repo <repo> --head <SHA> --base <base> --queue` in the background
   (its completion wakes you; drop `--queue` when `publish` printed `queue=no`); only on exit 0 (`CLEAN`, `HAS_HOOKS` or
   `BEHIND` with `queue=yes`) run the merge line exactly as `publish` printed it, alone, in the foreground:
   `gh pr merge <PR> -R <repo> --squash --match-head-commit <SHA>`. Never
   `--delete-branch`, `--auto` or a pipe; `--admin` only when the user asked to force.
   On direct `BEHIND` (exit 3) or `DIRTY`, stop for fresh approval if only the old
   head has GitHub approval. Otherwise integrate as in step 1 even on the direct route,
   resolve conflicts as below, run section 3's validation for this route, push and
   publish the new SHA, then repeat step 2. Stop and report other nonzero exits.
3. With `queue=yes`: report the PR queued, with this command in the report, then run it
   in the background (its completion wakes you): `$S/merge-queue.py await <PR> --repo <repo> --head <SHA> --base <base> --slice-min 28`;
   exit 6 → the same command with the `--until` it printed. A restart ends it without
   waking you; the command from the report reads the verdict later. With `queue=no` the
   verdict is `gh pr view <PR> -R <repo> --json state,mergeCommit,baseRefName,headRefOid`.

Yours:
- A conflict (`DIRTY`, or the merge of the default branch stops): resolve it keeping
  both sides and finish the merge commit. `$S/verify-state.py review-start --integration`,
  a correctness reviewer reads it (VERIFY step 2a), you run the runtime criteria the
  resolved paths touch again, then resume validation before pushing the new SHA.
- A failed check, or `removed` from the queue (read the run it names with
  `$S/release-run.py reason <run-id> --repo <repo>`), that is this PR's: fix it on the branch, VERIFY
  the fix, push, `publish`, land again under the same approval. Removal voids the old merge
  line. For an unrelated failure retry once from Land for the same approved SHA and
  target. Recheck approval and review, publish again and settle again before acting
  on a fresh line. Stop on `base_moved` or a second removal and report it.
- If merged into another branch, report `landed_elsewhere` first, including its base,
  commit and any simultaneous head change. Never dequeue or undo a completed merge.
- `head_moved`: someone pushed. Only for an open PR, until the ruleset requires `verify/verdict`, run
  `$S/merge-queue.py dequeue <PR> --repo <repo>` first (its auto-merge may still be on),
  then report it; that head lands only with its own verdict.
- An answer that ignores receipts `(no origin)`: those reviews were ended by a plugin
  before 1.23.0. A clone adopts them once, at the upgrade and before its first `withdraw`
  (`$S/verify-state.py adopt-old-receipts`); one it refuses takes a full review.
- A verdict that turns out wrong:
  `$S/verify-state.py withdraw <commit> --reason "<why>"`, in a clone that holds the
  commit (`$S/origin-commit.py --commit <commit>` first), and
  `$S/merge-queue.py dequeue <PR> --repo <repo>` when it is queued. `publish` then exits
  4 for that commit for good: the fix is a new commit and a full review. `withdraw` exit 7
  (`withdraw=incomplete`): it could not judge the commit whole here, so it holds every
  review of this clone until it is run again whole: do what its cure says, then `publish`
  each head it lists under `publish again`. A head under `pending=` without a hold is one
  this clone could not walk whole: do the cure its `unanswered:` line names, then `publish`
  it. A head under `released` is not this clone's to judge: its owner publishes it again
  where it was published. On unread or unconfirmed, do what its `unanswered:` lines name
  and run the same `withdraw` again before claiming it done.
- When the only approval is a GitHub review, a new head needs the owner again.
- After `merged`: one short report. A landing under the standing approval that is large,
  that the owner did not approve in words, or that is high-risk tells the owner once
  through the project's owner-notification command: what landed, what a user notices,
  how to undo it. A merge that failed is not a landing: start with what failed.
- Deploy nothing, push no tag, settle no thread, stop no stack, remove no worktree.
