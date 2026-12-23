---
name: merge
description: Squash-merge a PR into the default branch, directly or through its required merge queue. Runs when the user types /merge, after /approve merge (one run), or under the owner's standing approval (`release-approval-gate.py --status` names it; docs/STANDING-APPROVAL.md).
release-actions: merge
argument-hint: "[PR number or branch name]"
---

# Merge

`S` is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts`. Each command is one plain call with
literal values, never piped. `<REPO>` is `<owner>/<name>` from `git remote get-url origin`.
This approval covers one merge (never a deploy) and is spent only when the PR merges.

1. **Identify the PR.** Resolve <base> with `gh repo view <REPO> --json defaultBranchRef --jq .defaultBranchRef.name`. Stop on an empty answer. `$S/origin-commit.py <base>` prints `<M>`, the commit origin's <base> is at, fetched by its id: it moves no ref, where a plain git fetch origin moves every `origin/*` ref the clone's worktrees share and fails when another lane fetches at the same moment. Every step below takes `<M>`, never `origin/<base>`. `$ARGUMENTS` is a PR number (`gh pr view <N> -R <REPO> --json number,state,headRefOid,headRefName,baseRefName`) or a branch (`gh pr list -R <REPO> --head <branch> --base <base> --state open --json number,state,headRefOid,headRefName,baseRefName,isCrossRepository`, entry with `isCrossRepository` false). Must be `OPEN` targeting the default branch; else stop and report.
2. **Publish `verify/verdict` on `<SHA>`.** Always, also when the head already shows a green status: a green posted at an older base is not one the gate takes, and `publish` posts nothing when the head's status already names the current base. Fetch `<SHA>` by its id (`$S/origin-commit.py --commit <SHA>`) and run `$S/verify-state.py publish <SHA>` (or, for a merging session recording its own read: `$S/origin-commit.py --commit <SHA>`, `$S/verify-state.py review-start --full --main <M> --commit <SHA>`, read the diff, `$S/verify-state.py review-end <id> READY --reviewer reader:<provider>:<model>:<session>`, `$S/verify-state.py publish <SHA>`). Require the printed repository, base, head and PR to match. Take `queue=` from what it printed, and read its exit as `/ship` does (`${CLAUDE_PLUGIN_ROOT}/skills/ship/SKILL.md`): exit 10 (`queue=gone` or `queue=off`) means STOP and report, for a repository whose merge queue is gone or switched off lands nothing; exit 6 means the review holds and nothing gates this repository, so merge with the printed merge line and say in the report that the landing was not gated.
3. **Settle and merge.** With `queue=yes`, first `$S/queue_hold.py show --repo <REPO>`: exit 0 goes on; exit 3 means another thread holds the queue, so hand it the PR and `<SHA>` as the last line says and end, reporting the hand-over as `/ship` does; exit 2: once more, then report. Then run `$S/wait-mergeable.py <PR> --repo <REPO> --head <SHA> --base <base> --queue` in the background (its completion wakes you; drop `--queue` when `queue=no`). Only on exit 0 (`CLEAN`, `HAS_HOOKS` or queued-route `BEHIND`), run alone in the foreground:
   `gh pr merge <PR> -R <REPO> --squash --match-head-commit <SHA>`
   (never `--delete-branch`, `--auto` or a pipe; `--admin` only when explicitly asked).
   On `DIRTY` or direct `BEHIND` (exit 3), stop for renewed approval if only the old head has GitHub approval.
   Otherwise start in the PR branch's clean checkout at <SHA>. Take `<M>` again from
   `$S/origin-commit.py <base>` before adoption or review.
   Run any command `$S/verify-state.py adopt-squash --repo <REPO> --main <M>` prints, then
   `git merge --no-edit -m "chore: integrate origin/<base> before shipping" <M>`.
   Resolve conflicts and finish the commit. Replace <SHA> with `git rev-parse HEAD`.
   For a resolution or edit, run `$S/verify-state.py review-start --integration --main <M> --commit <SHA>` and the correctness review.
   Validate this commit per /ship's pre-queue-check.md section 3, including direct validation on queue=no.
   If HEAD or contents change, restart VERIFY. Push `git push origin <SHA>:refs/heads/<BRANCH>`,
   repeat step 2 with this new SHA, then settle again. Use the new SHA for every wait and merge.
   Stop on any other nonzero exit or if the PR, head, repo or default branch differs.
4. **Read the verdict.** With `queue=yes`: report the PR queued with the command, then run in the background (its completion wakes you):
   `$S/merge-queue.py await <PR> --repo <REPO> --head <SHA> --base <base> --slice-min 28`
   (`6` → repeat with its `--until`; `4` `head_moved` → only on an open PR, until the ruleset requires `verify/verdict`, run `$S/merge-queue.py dequeue <PR> --repo <REPO>` first, then report; `7` `landed_elsewhere` → start report with it, undo nothing).
   With `queue=no`: `gh pr view <PR> -R <REPO> --json state,mergeCommit,baseRefName,headRefOid`.
   Always report a retargeted merge first with its branch and commit, including any
   simultaneous head move. Never dequeue or undo an already merged PR.
5. **Report** the merged commit (or failure / `landed_elsewhere` first). Deploy nothing, push no tag, remove no worktree.
