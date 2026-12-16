---
name: ship
description: Land the pull request the owner reviewed - check it is exactly the reviewed work, integrate main if GitHub needs it, squash-merge that PR head (through GitHub's merge queue where main requires one). It ends when the PR is merged or queued: it deploys nothing and watches no release. Runs when the user types /ship, after /approve ship, when the owner approved the agent App's PR on GitHub, or under the owner's standing approval (`release-approval-gate.py --status` names it; docs/STANDING-APPROVAL.md). Opening the PR for review (phase 1) needs no approval and runs at the end of VERIFY.
release-actions: merge
argument-hint: "[PR title]"
allowed-tools: Bash(git *), Bash(gh *), Bash(npm run *), Bash(pnpm *), Bash(node *), Bash(jq *), Bash(date *), Bash(curl *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/verify-state.py *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/merge-queue.py *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/wait-mergeable.py *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/release-run.py *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/agent-github-token.py *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/agent_app.py *)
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
Exit 7 (`verdict=held`): a `withdraw` in this clone stopped before it could judge its
commit whole, and this commit's cover needs a review it holds. Every answer's first line
names the hold and its cure: do exactly that (fetch the history, run that `withdraw` again,
then `publish` each head it lists), then `publish` this commit again.

**Push** always as the commit you checked, never as a branch name:
`$S/agent-github-token.py run git push origin <SHA>:refs/heads/<branch>`. A push to a PR
that is in the queue takes it out of the queue: push there only when it must not land as
it is.

**Open for review** (no approval; VERIFY does this at READY). Commit the reviewed work
with hooks on, push, and open the PR with
`$S/agent-github-token.py run gh pr create -R <repo> --base <default branch> --head <branch> --title "<conventional title>" --body-file .claude/gate-out/pr-body.md`
(`$S/agent-github-token.py run gh pr edit <PR> -R <repo> --body-file .claude/gate-out/pr-body.md` for an open one). The body: a summary; `## Validation`
with the check that ran, on which commit, its result, who read the review (the reviewer
identity `review-end` printed; when it ran on the builder's own family, that and why, as
VERIFY step 2a says), what the runtime check drove and
read, and each `- NOT RUN: <flow> (<reason>)`; `## After release` with one
`- [ ] staging:|production:|both: <step>` per thing owed there, or the heading alone.
Then `publish`, and link the PR to the thread (`link_pull_request`). A PR GitHub shows as conflicting
(`gh pr view <PR> -R <repo> --json mergeable`) is resolved as under Yours before you
report. Without an approval in force, watch the PR (`watch_pull_request`) and end the turn on the report. Woken
by a review: `$S/agent_app.py review <PR> -R <repo>`; approved → land, after reading any comment
that asks for a change; changes asked → fix, VERIFY the fix, push, `publish`.

**Land.** The approval is the typed `/ship`, `/approve ship`, the owner's approving
GitHub review of exactly the head, or the standing approval naming `ship`. It covers one
merge and is spent only when that merge takes effect. No merge line: the PR does not go
into the default branch, or its head is another commit; report that and stop.
1. Once per landing, when `publish` printed `queue=yes` and the approval is not only a
   GitHub review: `git fetch origin`, merge the default branch in when `HEAD` lacks it
   (`git merge --no-edit -m "chore: integrate origin/main before shipping" origin/main`,
   running any command `$S/verify-state.py adopt-squash --repo <repo>` prints first),
   run the pre-queue check on the result (`${CLAUDE_SKILL_DIR}/pre-queue-check.md`),
   push, `publish`. A head that fails the check is fixed, never queued.
2. `$S/wait-mergeable.py <PR> --repo <repo> --head <SHA> --base <base> --queue` in the background
   (its completion wakes you; drop `--queue` when `publish` printed `queue=no`); on `CLEAN`, `HAS_HOOKS` or
   `BEHIND` run the merge line exactly as `publish` printed it, alone, in the foreground:
   `gh pr merge <PR> -R <repo> --squash --match-head-commit <SHA>`. Never
   `--delete-branch`, `--auto` or a pipe; `--admin` only when the user asked to force.
3. With `queue=yes`: report the PR queued, with this command in the report, then run it
   in the background (its completion wakes you): `$S/merge-queue.py await <PR> --repo <repo> --head <SHA> --base <base> --slice-min 28`;
   exit 6 → the same command with the `--until` it printed. A restart ends it without
   waking you; the command from the report reads the verdict later. With `queue=no` the
   verdict is `gh pr view <PR> -R <repo> --json state,mergeCommit,baseRefName`.

Yours:
- A conflict (`DIRTY`, or the merge of the default branch stops): resolve it keeping
  both sides and finish the merge commit. `$S/verify-state.py review-start --integration`,
  a correctness reviewer reads it (VERIFY step 2a), you run the runtime criteria the
  resolved paths touch again, push, `publish`.
- A failed check, or `removed` from the queue (read the run it names with
  `$S/release-run.py reason <run-id> --repo <repo>`), that is this PR's: fix it on the branch, VERIFY
  the fix, push, `publish`, land again under the same approval. Not this PR's: run the
  merge line once more for the same head; removed again, report it and stop.
- `head_moved`: someone pushed. Until the ruleset requires `verify/verdict`, run
  `$S/merge-queue.py dequeue <PR> --repo <repo>` first (its auto-merge may still be on),
  then report it; that head lands only with its own verdict.
- `landed_elsewhere`, or a `baseRefName` that is not `<base>`: the PR was retargeted and
  merged into that branch. Start the report with it; undo nothing yourself.
- A verdict that turns out wrong:
  `$S/verify-state.py withdraw <commit> --reason "<why>"`, in a clone that holds the
  commit (`git fetch origin <commit>` first), and
  `$S/merge-queue.py dequeue <PR> --repo <repo>` when it is queued. `publish` then exits
  4 for that commit for good: the fix is a new commit and a full review. `withdraw` exit 7
  (`withdraw=incomplete`): it could not judge the commit whole here, so it holds every
  review of this clone until it is run again whole: do what its cure says, then `publish`
  each head it lists under `publish again`.
- When the only approval is a GitHub review, a new head needs the owner again.
- After `merged`: one short report. A landing under the standing approval that is large,
  that the owner did not approve in words, or that is high-risk tells the owner once
  through the project's owner-notification command: what landed, what a user notices,
  how to undo it. A merge that failed is not a landing: start with what failed.
- Deploy nothing, push no tag, settle no thread, stop no stack, remove no worktree.
