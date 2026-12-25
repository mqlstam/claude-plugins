# The pre-queue check

A PR head reaches main through **one local check, run before the PR is opened**, and,
where main requires the merge queue, **the queue's required check, which is the
proof**. Through the queue, landing runs that same check once more, on the PR merged
with current main. Nothing is dispatched for a PR head.

## 1. Which command

Read this checkout's own `package.json` (never a remote branch's):

- it declares a `precheck` script: on the way to the merge queue run only what the
  change affects, in the form the project's verify-phase rule names (Endoxia:
  `pnpm precheck --light`: the changed test files, the direct tests of the changed
  files, and the types and guards the change selects), because the queue proves the
  rest. That rule also says what a kind of change adds (a migration) or is free of
  (documents). Beside it no whole precheck and no whole package suite. Where no rule
  names a form, or the merge is direct (section 3), run `pnpm precheck` whole;
- otherwise it declares `ship:check`: run `pnpm ship:check`. Add `--add-tests`,
  `--add-package` or `--add-checks` only with `--reason`, for a boundary its
  selection misses; never narrow it;
- otherwise: `${CLAUDE_PLUGIN_ROOT}/skills/ship/generic.md` (the repository's own
  lint, typecheck, formatting, tests, build and assertions).

Run it in this checkout. When the project has a verify-phase rule
(`.claude/rules/verify-phase.md`), it says what its check covers and what is left to
the queue; follow it. Exit `0` passes, `1` fails (it names the step), `2` refuses
(fix the named environment cause, then retry); any other exit or an interrupted run
is not a pass. A check that keeps its verdict in a file (it says so on its first line)
is recovered by issuing the same command again, never by waiting a second time: it
returns the recorded verdict, joins the run that is going, or starts one. Only its
exit `0` or `1` is a verdict; any other exit (`75`, `70`, `2`) keeps none, is never a
pass, and its last line names why; the same command again is the next step. A check that refuses a dirty tree runs after the commit. The PR
body's validation evidence names the command, the commit it ran on and its result, and
quotes each changed file's direct tests with theirs, as the check's report lists them.

## 2. When it runs

- In VERIFY, beside the reviewers, on the tree under review (VERIFY step 2c).
- After a fix (VERIFY step 4) it does not run again: the touched files' tests run,
  with the project's per-file test command, and the merge queue proves the head.
- At landing, once, on the PR merged with current main (section 3).

## 3. Integrating main

`verify-state.py publish` prints `queue=yes|no` from the default branch's active rules.

- **Through the merge queue** (`queue=yes`): landing integrates main once, when the
  head lacks current main, and runs the check of section 1 on that merged tree before
  the PR enters the queue (`/ship` step 1). VERIFY's run saw the PR on its own base;
  this one sees what main gained since, which is where a red group that discards every
  group behind it comes from. A head that fails it is fixed, never queued. Skipped when
  the approval is only the owner's GitHub review, which a new head would spend. Any
  other integration of main runs **no new check** when it is
  - a clean merge (`publish` accepts it without another review), or
  - conflict-only: its only change beyond git's merge is a resolution that keeps both
    sides. It still gets an integration review (`verify-state.py review-start
    --integration`) before `publish` accepts it.

  The queue's required check builds the PR on current main and proves that merge
  result before main moves. A red queue entry is fixed on the branch and queued
  again. A resolution that writes new code to make the two sides work together is
  author work: treat it as a fix (VERIFY step 4, `review-start --delta --from <merge>`).
- **Directly** (`queue=no`): nothing else proves the merge result, so the merged tree
  is checked once after the integration, with the command of section 1, whole.
- **Exit 6** (`verdict=ungoverned`): the review holds, but nothing gates this repository
  and no status was posted. `queue=` still says which path the merge takes; the report
  says the landing was not gated.

## 4. What stays

VERIFY's independent review and runtime verification, `verify-state.py publish`'s
server-backed `verify/verdict` status, and the merge queue's required check.
