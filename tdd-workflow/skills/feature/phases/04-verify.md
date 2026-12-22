# Phase 4: VERIFY

## Goal

Two independent checks of the finished change, run in parallel with the project's
local validation:

- **Correctness review**, always: a fresh context reads the diff against the slice,
  read-only, on another model family than the one that built it (step 2a).
- **Runtime verification**, when the diff changes something a user or caller can
  observe: the change is used on the worktree's own stack, and the verifier reports
  what it did and what it read. Nothing is recorded for the pull request (owner,
  2026-11-25); a new or changed UI follows the project's rule for it (Endoxia:
  `.claude/rules/browser-monitoring.md`, one short video to the owner by Slack).

Agents run in the parent's checkout (no `isolation: "worktree"`; nested worktree
isolation is known broken, Claude Code issues #47548 #27881 #50850 #39886 #41010).

## Why this shape

Measured over 2026-09-01 .. 10-20 (196 specialist reports classified, 811 runs timed):

- **Defects came from an independent reader and from running the app.** The reviewer
  found a concrete behavioural defect in 31% of its runs (42% in October): races,
  isolation leaks, unmet requirements, deploys that would not work. All 7 defects the
  e2e specialist found came from driving the app in a browser, not from the spec it
  wrote.
- **The checklist lanes rarely did.** the Temporal checker came back clean 27 of 35
  times, and its domain already has static checks. the dead-code finder found nothing
  real in 10 of 10. In 21 of 70 reviews the most serious finding was style that lint
  already owns, and each such finding still cost a fix-and-rerun round.
- **Rounds, not waiting, made VERIFY slow.** Median 70 minutes in about 2 rounds. A
  parallel round lasts as long as its slowest agent, and every non-defect finding buys
  another round.

So VERIFY keeps the two parts that find defects and drops the per-concern specialists.
What those specialists knew (replay across a deploy, live equals reload, an old
implementation left behind, a test that is green for the wrong reason) lives on as
method in the two briefs. A new concern belongs in a brief as method, or in a
deterministic check. It does not get its own agent.

## Step 1 - prepare

**The review context.** Collect:

- the slice doc path and its acceptance criteria;
- the base, `git merge-base HEAD <M>`, where `<M>` is what `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/origin-commit.py` prints: the commit origin's default branch is at, fetched by its id, which moves no ref (a plain git fetch origin moves every `origin/*` ref the clone's worktrees share, and fails when another lane fetches at the same moment); `review-start --full --main <M>` takes the same main (uncommitted work is part of the change);
- what you ran: the tests, the failure modes they prove, what you verified yourself;
- decisions you took on purpose and why.

Pass facts, not your reasoning. The review's value is that it does not share your
view of the code.

**Whether runtime verification is in scope.** It is when the change alters anything
observable through a page, an API route, a job, a message, a mail, or what a model
answers a user. A change with no observable effect (an internal refactor that moves no
request path, persisted format or rendered surface; docs; tooling; a test helper) is
out of scope, and the summary says so with its reason.

Why this is spelled out: before 2026-10-22 READY allowed runtime verification
"skipped" on the author's own call, and the author ruled it out without a verifier
ever running:
a provider cut "cannot be provoked locally" (after the same session had provoked it 4
of 4 times), a chat change covered "by tests with a stubbed fetch", a removed feature
recorded only as suite results. Hence:

- **Hard to provoke, or covered by tests, is not out of scope.** The change is
  observable; the verifier tries, and what it cannot do is NOT RUN with its reason.
- **A removal is observable:** the verifier uses the surface without the removed thing.
- **Name the user flows** from the slice before the verifier starts: each path a user
  goes through to see the change, as the slice words it. Each one is run, or is
  NOT RUN with its reason.

When it is in scope, **start the stack first, in the background**, with the profile
that serves the touched paths: `/spinup` (`--full` for the heavy sidecars), or the
command in the project's runtime rule. **Make every changed service run the current
working tree** with the project's rebuild or reload procedure: starting a stack reuses
an image built before the change. Do it again after every fix, and record how
freshness was established. An answering URL, or a HEAD that matches while changes are
uncommitted, does not establish it. Never override the stack cap or stop another
session's stack; at the cap, runtime verification is NOT RUN and the rest of VERIFY
carries on, and the summary names each flow NOT RUN with that reason.

## Step 2 - launch in one message

**a. Correctness review.**

- **First start the review:** `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/verify-state.py review-start --full`.
  It fixes the contents under review as a git tree (untracked files included) and
  prints its id, the tree, the base and the `review-end` command with the script's
  absolute path. Put that whole output in the brief. It and `review-end` answer `busy`
  (exit 9) while another command of this clone holds its lock: run the same command again
  when that one has ended. The reviewer reads the tree and
  ends the review itself; the VERIFY verdict is made only from its receipt (on
  endoxia-worker-1, 2026-11-12..12-12, 185 of 238 verdicts recorded after a refusal
  had no reviewer run in between).
- **The review runs on a model family other than the one that built the change.** A
  model reviewing its own family's output over-credits it (arxiv 2504.03846). This
  section is the one statement of the reviewer rule; the agent's brief and the release
  gate point here.
  - **The family is the model's maker, not its provider.** Inside T3 Code (the `t3-code`
    MCP tools are available), call `orchestrator_capabilities`: every enabled provider
    and model it lists on the day is a possible reader. One provider may serve several
    makers' models (a provider of its own models may also list Claude models), so tell
    a model's family from the model itself, its id and label; a provider's `driverKind`
    decides it only when every model the provider lists is one maker's. A model whose
    maker neither tells (an automatic router, a "default") is no reader. The builder's
    family is that of the model that wrote the change.
  - **Which one.** The candidates are the enabled models of another family. When the
    instructions this session has loaded (the project's and the user's CLAUDE.md, the
    memory index) or the user's own words in this conversation name the models in use,
    or an order among them, choose only from those, in that order, and with the
    reasoning setting they name; the plugin holds no such list. Otherwise any
    candidate, at the highest reasoning or thinking setting the catalog lists for it.
    The setting goes in `target.options` under the option id the catalog gives:

  ```json
  {
    "target": {
      "providerInstanceId": "<the candidate's provider instance>",
      "model": "<the candidate's model id>",
      "options": { "<its reasoning option id>": "<the chosen value>" }
    },
    "mode": "async",
    "role": "review",
    "isolation": "shared"
  }
  ```

  `isolation: "shared"` because the reviewer must see uncommitted work. Add a
  `clientRequestId` unique to this attempt (T3 keys a task by it: a second reader in the
  same round gets a new one) and a title such as
  `VERIFY review <slice> r1`. The task text is the body of
  `${CLAUDE_PLUGIN_ROOT}/agents/correctness-reviewer.md` without its frontmatter,
  followed by the review request, the review context, and its identity for
  `review-end`: `attested:<providerInstanceId>:<model>:<clientRequestId>`, the
  provider and model that really read. Ask every reader the same thing: a correctness
  question about the change, defects with a concrete failure scenario on a path a real
  caller reaches; never ask it to break, attack or exploit the change. Keep the
  returned `taskId`.
  - **A reader that cannot run** (the task fails to start, or ends at once for a
    reason of its account or provider: a usage limit, a quota, a disabled provider)
    is followed by the next candidate, under a new `clientRequestId`, never by the builder's own family while a
    candidate of another family can run.
- **Only when no candidate of another family can run**, or outside T3 Code: the
  `correctness-reviewer` agent with `model: "opus"`, the review request and the review
  context (it ends the review as `native`), and the summary and the PR body say that
  the review ran on the builder's own family, and why.

**b. Runtime verification**, when in scope: the `runtime-verifier` agent with
`model: "opus"`. Give it the slice, the base, the stack URL, the profile, the
services that profile leaves out, and how each changed service was made to run the
current code. It drives the harness's built-in browser when there is one (in T3 Code
the `preview_*` tools, a private profile, its own tab) and the project's browser
tooling otherwise, and reports per criterion what it did and what it read; it keeps
no screenshot or recording. Give it the list of flows, and the outcome moments the spec
named (01-spec step 4): for each flow that should produce one, it reads the event
arriving where the project's analytics are delivered on the stack (its capture sink or
outbox), with the person and the firm it is about, and reports a moment that did not
arrive as a failed criterion. Launch it as soon as the stack answers and runs
that code. Do not hold the review back for the stack.

**c. Local validation**, in the background, on the current tree: the pre-queue check,
`${CLAUDE_PLUGIN_ROOT}/skills/ship/pre-queue-check.md`. Read this checkout's
`package.json`: with a `precheck` script, run `pnpm precheck`; otherwise, with
`ship:check`, run `pnpm ship:check` (add `--add-tests`, `--add-package` or
`--add-checks` only with `--reason`, for a boundary the automatic selection misses;
never narrow it); otherwise follow `${CLAUDE_PLUGIN_ROOT}/skills/ship/generic.md`,
including its assertion-only sweep. Nothing is dispatched for the head: where main
requires the merge queue, its required check is the proof. The reviewers do not
write to the tree, so this run is valid unless a fix lands later.

Do not edit the tree while these run. Long commands use `run_in_background: true`.
Completions arrive as notifications, so never sleep-poll: each completion wakes you
(a check that keeps its verdict in a file is read again by issuing its command again,
`pre-queue-check.md` section 1),
so carry on to step 3 in that turn. A wait on something with no local task (a review in
another thread you did not start with `delegate_task`, a CI run) is wrapped in a local
background command that exits on its terminal state; VERIFY never ends its turn on an
external wait with nothing local to wake it.

## Step 3 - judge the findings

You are the author. Read every finding against the code; a finding counts only with
a concrete failure scenario. The review's **Coverage** says what it read; a gap
there is yours to weigh and buys no round.

- **Real:** fix it. It gets a regression test, at the boundary that owns the
  behaviour, only where the defect can come back and nothing else would catch it.
- **Not real:** reject it with a one-line reason (the scenario cannot occur because
  ...). Keep the reason for the summary and for the next round. When the review
  ended NEEDS_FIX and you change nothing, `review-start --delta` starts a re-reading
  of the same paths: give the reviewer your reason for each rejected finding, and its
  verdict decides.
- **Style, naming, structure or speculation:** do not act on it. Hold or block only
  for a failing run at this head or a fault a user would hit.

## Step 4 - re-check only what changed

The review is sized to the change (owner, 2026-11-25): one full round by the other
model family on a production-code change.

- **After each fix:** one targeted check of the changed paths.
  `verify-state.py review-start --delta` extends the newest ended review of this
  checkout (READY or NEEDS_FIX), and prints its paths and the diff base; for a fix
  after a covered integration merge, `verify-state.py review-start --delta --from <merge-commit>`
  starts from that merge's tree. Pass that
  output to a new `delegate_task` call (new `clientRequestId`) or a new agent, with the
  original brief, the slice, the previous findings and your response to each.
- **A second full round** only when round 1 found a real defect in production code.
  Never a third.
- **After a docs, test, comment or wording change:** no full round, but the same
  delta read of those lines. No path shows that a change reaches nothing a user gets:
  in Endoxia, `.md` files are prompts and rules. What counts is what the change can
  reach, not its length: one line in authorization, persistence order, concurrency or
  workflow history is production code, and so is one line of a prompt.
- **Across a merge of main the verdict carries** when the reviewed diff is unchanged:
  `git diff $(git merge-base HEAD <M>) HEAD | git patch-id --stable` (`<M>` from `origin-commit.py`) gives the
  same id before and after.
- **Re-run the runtime criteria** whose implementation or prerequisites a fix
  changed, on a stack running the fixed code. A criterion's result is the newest
  round's that ran it.
- **After a fix, run the touched files' tests,** with the project's per-file test
  command. The pre-queue check does not run again: the merge queue proves the head.

## Step 5 - verdict

- **READY**: the review has no open blocker or major finding. For an observable
  change, runtime verification is READY for every user flow, or names each flow it
  could not run NOT RUN with its reason; for a change with nothing to
  observe, the reason it is out of scope is stated. Local validation exited `0` on the
  final tree.
- **NEEDS_FIX**: a real blocker or major finding is open, or validation failed (exit
  `1` names the step). Minor findings are listed in the summary with what you did
  about each.
- **BLOCKED**: validation refused (exit `2`) for a reason you cannot fix here, or no
  review could run at all. A reader that cannot run is followed by the next one
  (step 2a); that is not BLOCKED by itself.

An interrupted command or any other nonzero exit is not a pass. NOT RUN is never a
pass: it always appears in the summary to the user.

## After the verdict

Do not stop the stack yourself. Another session may share this worktree and be using
it; the project's sweep soft-stops it once no live session needs
it, which a stop from inside one session cannot know.

- **READY** -> commit the reviewed work, push, open (or update) the PR, run
  `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/verify-state.py publish`, and link the PR to
  the thread, without asking, as `${CLAUDE_PLUGIN_ROOT}/skills/ship/SKILL.md` ("Open
  for review") says. `publish` judges the commit from the reviewer's READY receipt in
  `<git-common-dir>/verify-reviews/` against the merge base GitHub computes for the
  default branch, posts the `verify/verdict` commit status, reads it back, and prints
  `repo=`, `queue=`, `base=` and the merge line. A clean merge of main keeps coverage
  without another review; a conflict resolution, hand edit or hook change needs an
  integration review (`review-start --integration`, then `publish`). Nothing merges
  during Open for review, so it needs no approval. **Then land it under the approval in
  force:** while the owner's standing approval names `ship`, or he typed `/ship` or
  `/approve ship`, run `/ship` in this same turn; nothing waits for him. Only without
  either does the turn end on the report, with the PR watched, and he approves on GitHub
  or types `/ship`. Changes he asks for are fixed here, VERIFY runs again for them
  (step 4), and pushing + `publish` updates the PR. The report says what was fixed, what
  you rejected and why, and anything NOT RUN.

  **A new or changed UI** (something a person sees or presses is new or different):
  follow the project's rule for a new or changed UI (Endoxia:
  `.claude/rules/browser-monitoring.md`, one short video to the owner by Slack).
  A change with no visible difference sends nothing.
- **NEEDS_FIX** -> fix in this chat, then step 4.
- **BLOCKED** -> surface it to the user. Do not ship.
