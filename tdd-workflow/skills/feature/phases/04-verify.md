# Phase 4: VERIFY

## Goal

Two independent checks of the finished change, run in parallel with the project's
local validation:

- **Correctness review**, always: a fresh context reads the diff against the slice,
  read-only, in a thread that did not write it (step 2a).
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

Where the project's rules record a step owed after the release in the diff, write it now: a
line added after the review is a change nobody read.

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
uncommitted, does not establish it. **A small visible change may be proven on staging instead** (owner, 2026-12-23). Small is
all of these: it changes how something that already exists looks, reads or responds; the
diff holds code of the interface only, and no route, job, prompt or stored data; and
reverting the commit undoes it whole. A change with a migration, or one that touches
billing, sign-in or the removal of data, is never small. When in doubt it is not small.
Such a change starts no stack: each flow, with what it should show, is a step owed on staging,
kept where the project's rules keep steps owed after a release (a project without such a rule:
a line `- [ ] staging: <flow>` under `## After release` in the PR body), the summary says "proven on staging", and
whoever lands it uses each flow on staging and reports it before it goes to production.
Never override the stack cap or stop another
session's stack; at the cap, runtime verification is NOT RUN and the rest of VERIFY
carries on, and the summary names each flow NOT RUN with that reason.

## Step 2 - launch in one message

**a. Correctness review.**

- **First start the review:** `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/verify-state.py review-start --full`,
  with `--reader attested:<providerInstanceId>:<model>` when a delegated thread will read:
  `review-end` then names that reader itself.
  It fixes the contents under review as a git tree (untracked files included) and
  prints its id, the tree, the base and the `review-end` command with the script's
  absolute path. Put that whole output in the brief. For a commit, add `--commit <SHA>`:
  without it, `review-start` fixes the working files, uncommitted ones included. It and `review-end` answer `busy`
  (exit 9) while another command of this clone holds its lock: run the same command again
  when that one has ended. The reviewer reads the tree and
  ends the review itself; the VERIFY verdict is made only from its receipt (on
  endoxia-worker-1, 2026-11-12..12-12, 185 of 238 verdicts recorded after a refusal
  had no reviewer run in between).
- **The reader is a fresh thread that did not write the change**, on the model and at the
  effort the repository's `CLAUDE.md` names, unless the user asked for another in this
  conversation. This section is the one statement of the reviewer rule; the agent's brief
  and the release gate point here. The plugin names no model, so a change of model is one
  line in that file. Where it names none, the user's own instructions decide; where those
  name none either, the reader runs on the session's own model. Name the model and the
  effort in the call, since a default can resolve to another model.
- **Inside T3 Code** (the `t3-code` MCP tools are available), launch it with
  `delegate_task`, also when the model is your own provider's: `review-end` refuses the
  identity below from a native subagent. Take the provider instance, the model id and
  the effort's option id from `orchestrator_capabilities`:

  ```json
  {
    "target": {
      "providerInstanceId": "<the provider instance>",
      "model": "<the model id>",
      "options": { "<its effort option id>": "<the effort>" }
    },
    "mode": "async",
    "role": "review",
    "isolation": "shared"
  }
  ```

  `isolation: "shared"`: a reader gets a checkout of its own only when it has to run
  something in it. Otherwise it reads the review tree with `git show` and `git diff` from
  a checkout that is already there, whatever that has checked out, and changes nothing in
  it. The commit is in that clone (`origin-commit.py --commit <SHA>` fetches it by its id),
  and `review-start`, `review-end` and `publish` run in the same clone, from any worktree
  of it. Add a `clientRequestId` unique to this attempt (T3 keys a task by it: a second
  reader in the same round gets a new one) and a title such as
  `VERIFY review <slice> r1`. The task text is the body of
  `${CLAUDE_PLUGIN_ROOT}/agents/correctness-reviewer.md` without its frontmatter,
  followed by the review request and the review context. The provider and model given to
  `review-start --reader` are the ones that really read: a reader on another one gets its
  identity in the brief, `--reviewer attested:<providerInstanceId>:<model>:<clientRequestId>`.
  The conversation that started a review cannot end it. Ask every reader the same thing: a correctness
  question about the change, defects with a concrete failure scenario on a path a real
  caller reaches; never ask it to break, attack or exploit the change. Keep the
  returned `taskId`.
  - **A reader on another machine** gets a new checkout from every `delegate_task`, also
    with `isolation: "shared"`. Where a finished reader stands there that did not write the
    change, on the model and effort of this review, send it the brief with `t3_thread_send`
    and `freshContext: true`: a fresh read without a new checkout.
  - **A reader that cannot run** (the task fails to start, or ends at once for a
    reason of its account or provider: a usage limit, a quota, a disabled provider)
    is started again once under a new `clientRequestId`, on another provider instance
    that serves the same model when there is one. When that one cannot run either, the
    `correctness-reviewer` agent reads, as outside T3 Code, and the PR body says so.
    When that cannot run on the named model, another model reads only when those
    instructions allow it; otherwise the verdict is BLOCKED, naming the reason.
- **Outside T3 Code**: the `correctness-reviewer` agent, with the same model and effort
  where the call takes them (the model's alias, where it takes only aliases), the review
  request and the review context. It ends the review as `native`, which the release gate
  accepts from this agent only.
- **The summary and the PR body name the model that read.**

**b. Runtime verification**, when in scope: the `runtime-verifier` agent, on
the model and at the effort step 2a names. Give it the slice, the base, the stack URL, the profile, the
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
`package.json`: with a `precheck` script, run the form that file's section 1 names (on
the way to a merge queue only what the change affects; Endoxia: `pnpm precheck --light`),
its result in the PR body; otherwise, with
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
  verdict decides. Nothing else clears a NEEDS_FIX on an unchanged change: not an earlier
  READY, not a fresh full review, not a rebase. `publish` refuses until the re-read ends
  READY, and names it. It knows only the reviews of the clone it runs in.
- **Style, naming, structure or speculation:** do not act on it. Hold or block only
  for a failing run at this head or a fault a user would hit.

## Step 4 - re-check only what changed

The review is sized to the change (owner, 2026-11-25): one full round on a
production-code change.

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
- **When main moved on the verdict carries by two routes** (owner, 2026-12-23). `publish`
  judges both and names the review it needs where neither holds.
  - **A clean merge of main** into the reviewed commit keeps it, also where main changed a
    file that was read: the merge queue judges the merged result.
  - **A rebase, a squash or a new base** keeps it when the commit changes exactly the files
    that were reviewed, each with the same contents and the same mode before and after,
    and every other file the reader named as read (`review-end --read-list`) still has
    the contents the reader saw. It is judged by content, never by commit. A file main
    changed, renamed or removed, a changed mode, a generated file made again, or contents
    that cannot be read here end the verdict.
- **Re-run the runtime criteria** whose implementation or prerequisites a fix
  changed, on a stack running the fixed code. A criterion's result is the newest
  round's that ran it.
- **After a fix, run the touched files' tests,** with the project's per-file test
  command. The pre-queue check does not run again: the merge queue proves the head.

## Step 5 - verdict

- **READY**: the review has no open blocker or major finding. For an observable
  change, runtime verification is READY for every user flow, or names each flow it
  could not run NOT RUN with its reason, or the change is small and each flow is owed on
  staging (step 1); for a change with nothing to
  observe, the reason it is out of scope is stated. Local validation exited `0` on the
  final tree.
- **NEEDS_FIX**: a real blocker or major finding is open, or validation failed (exit
  `1` names the step). Minor findings are listed in the summary with what you did
  about each.
- **BLOCKED**: validation refused (exit `2`) for a reason you cannot fix here, or no
  review could run at all. A reader that cannot run is started again once first (step 2a).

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
