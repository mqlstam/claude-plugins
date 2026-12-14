---
name: merge
description: Squash-merge a PR into main, directly or through GitHub's merge queue where main requires one. Runs when the user types /merge, after /approve merge (one run), or under the owner's standing approval (`release-approval-gate.py --status` names it; docs/STANDING-APPROVAL.md).
release-actions: merge
argument-hint: "[PR number or branch name]"
---

# Merge

`S` is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts`. Each command is one plain call with
literal values, never piped. `<REPO>` is `<owner>/<name>` from `git remote get-url origin`.
This approval covers one merge (never a deploy) and is spent only when the PR merges.

1. **Identify the PR.** `$ARGUMENTS` is a PR number (`gh pr view <N> -R <REPO> --json number,state,headRefOid,headRefName,baseRefName`) or a branch (`gh pr list -R <REPO> --head <branch> --base main --state open --json number,state,headRefOid,headRefName,baseRefName,isCrossRepository`, entry with `isCrossRepository` false). Must be `OPEN` targeting the default branch; else stop and report.
2. **Publish `verify/verdict` on `<SHA>`.** Always, also when the head already shows a green status: a green posted at an older base is not one the gate takes, and `publish` posts nothing when the head's status already names the current base. Fetch `<SHA>` and run `$S/verify-state.py publish <SHA>` (or, for a merging session recording its own read: `git fetch origin`, `git fetch origin pull/<PR>/head`, `$S/verify-state.py review-start --full --commit <SHA>`, read the diff, `$S/verify-state.py review-end <id> READY --reviewer reader:<provider>:<model>:<session>`, `$S/verify-state.py publish <SHA>`). Take `<repo>`, `<base>` and `queue=` from what it printed, and read its exit as `/ship` does (`${CLAUDE_PLUGIN_ROOT}/skills/ship/SKILL.md`): exit 6 means the review holds and nothing gates this repository, so merge with the printed merge line and say in the report that the landing was not gated.
3. **Settle and merge.** Run `$S/wait-mergeable.py <PR> --repo <REPO> --head <SHA> --base <base> --queue` in the background (its completion wakes you; drop `--queue` when `queue=no`). On `CLEAN`, `HAS_HOOKS` or `BEHIND`, run alone in the foreground:
   `gh pr merge <PR> -R <REPO> --squash --match-head-commit <SHA>`
   (never `--delete-branch`, `--auto` or a pipe; `--admin` only when explicitly asked).
   On `DIRTY`: in the PR branch's clean checkout, `git fetch origin`, run any command `$S/verify-state.py adopt-squash --repo <REPO>` prints, `git merge --no-edit -m "chore: integrate origin/main before shipping" origin/main`, resolve conflicts, `$S/verify-state.py review-start --integration` + reviewer, push `<SHA>:refs/heads/<BRANCH>`, `$S/verify-state.py publish`, then settle again (with a GitHub-review-only approval, stop for the owner).
4. **Read the verdict.** With `queue=yes`: report the PR queued with the command, then run in the background (its completion wakes you):
   `$S/merge-queue.py await <PR> --repo <REPO> --head <SHA> --base <base> --slice-min 28`
   (`6` → repeat with its `--until`; `4` `head_moved` → until the ruleset requires `verify/verdict`, run `$S/merge-queue.py dequeue <PR> --repo <REPO>` first, then report; `7` `landed_elsewhere` → start report with it, undo nothing).
   With `queue=no`: `gh pr view <PR> -R <REPO> --json state,mergeCommit,baseRefName`.
5. **Report** the merged commit (or failure / `landed_elsewhere` first). Deploy nothing, push no tag, remove no worktree.
