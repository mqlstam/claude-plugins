---
name: deploy
description: Release current main to staging sooner than staging's own rhythm, or by hand - by joining a deploy run that already builds it, or by dispatching the deploy workflow with target=staging. It pushes no tag. Merging never deploys; production is reached only by promoting what staging verified (/promote). Runs when the user types /deploy, after /approve deploy (one run), or under the owner's standing approval (`release-approval-gate.py --status` names it; docs/STANDING-APPROVAL.md).
release-actions: dispatch-staging
argument-hint: ""
allowed-tools: Bash(git *), Bash(gh *), Bash(date *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/release-run.py *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/origin-commit.py *)
---

# Deploy

Builds the current tip of `main` and releases it to STAGING, now. **Nobody needs
this after a merge:** staging follows main by itself (Endoxia: once an hour, when
main moved, `staging-rhythm.yml` dispatches the same staging deploy), and a
builder's work ends at its merge. `/deploy` is for when staging must have main
sooner, or when the rhythm left a head undeployed (a red or cancelled run, which
it never retries).

**The deploy starts on a dispatch, never on a tag.** The Deploy workflow runs only
when it is dispatched (`gh workflow run deploy.yml`), never on a push to `main`
and never on a pushed tag. **Never create or push a `deploy-*` tag:** the staging
release writes that tag itself once staging has verified the release, so a pushed
one starts nothing and falsely marks a commit as a release staging verified
(Endoxia #3342; the migration checks take the newest such tag as their base). The
release gate refuses the push.

A dispatch with `target=staging` stops at staging (`https://staging.endoxia.ai`);
production is a separate, manual promote of what staging verified (`/promote`, or
`gh workflow run promote.yml -f sha=<sha>`), with no rebuild. Since slice 806 a
staging deploy builds, scans, integrates and boots, and runs no unit lane: fast
local checks precede each merge and short main CI judges the merged range. The
whole suite gates the exact production SHA at promote; a verified green verdict
for that SHA may be reused.

**A commit picked for production** is dispatched with one more field, `-f
for_production=true`. The run still releases to staging only. Once staging runs the
commit, the release probe answers on it in the same run, and the commit gets a record
(Endoxia: the status `endoxia/staging`) that a later `/promote` takes, whatever staging
serves by then, as long as staging still keeps the release (Endoxia: its newest five). So the next release can be dispatched while the one before it is still on
its way. It starts no production release: `/promote` keeps its own approval and its own
checks. Use it only when the commit is meant for production; an ordinary /deploy leaves
it off, because the probe runs a real chat turn on staging.

**The commit of a run is not always its head.** A dispatch on `main` can name an older
commit of main, `-f sha=<commit>` (Endoxia #6707). That run sits on main's tip, and its
title, `Deploy of <commit>`, says what it releases. So for a `workflow_dispatch` on `main`
with such a title the commit is the one in the title; for every other run it is `headSha`.

**A deploy joins the train.** One run rolls staging at a time and the others wait their
turn, each with the commit it was dispatched on; a newer run does not replace a waiting
one (Endoxia #5130: `queue: max` on the `deploy-staging` group). So `/deploy` first asks
whether a run in flight already builds a commit that contains `main`'s tip (the rhythm's
own run included); if one does, it waits on that run and dispatches nothing. Otherwise it
dispatches. A run goes by the workflow file of its own commit: one dispatched from a
commit older than #5130 still cancels what waits.

**This skill starts (or joins) the run and stays with it until it concludes**
(owner, 2026-10-20). The turn does not end, and nothing like "I'll report back"
is said, before the run's `conclusion` is read and reported: run 39493655874
was refused by GitHub for billing 7 s after its dispatch, 2 s after the thread
that started it had settled, and nobody noticed (the third billing refusal in
8 days). The wait is `release-run.py await`, in foreground slices that each fit
one Bash call; it reads the API's `conclusion`, never a watch's exit code.

## Context (pre-computed)

- main @ origin: !`git ls-remote origin refs/heads/main`
- Deploy workflow state: !`gh api repos/:owner/:repo/actions/workflows/deploy.yml --jq .state`
- Last deploy: !`gh run list --workflow=deploy.yml --limit 1 --json displayTitle,headSha,conclusion,createdAt`

## Steps

Each step is ONE plain command with the values written out literally: no
variables, no `$(...)`, no loops, no pipe on a release command. In a worktree
session Claude Code refuses commands it cannot read, and the release gate refuses
a piped release (a pipe reports its last command's status, so a failed release
read as success and used up the approval on 2026-10-07).

1. **The workflow must be enabled.** If the state above is not `active`:
   `gh workflow enable deploy.yml`.

2. **The commit.** `<SHA>` is the full 40-character SHA from "main @ origin", or the
   commit picked for production when main has passed it.
   Make it local for step 3, by its id: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/origin-commit.py --commit <SHA>`
   (a plain git fetch origin main would move the `origin/main` every worktree of the clone shares).

Before joining or dispatching, read the newest health status for this exact SHA:
   `gh api repos/:owner/:repo/commits/<SHA>/statuses --jq '[.[] | select(.context == "endoxia/main-health")][0] // null'`.
   The statuses API is newest first. `failure` or `error` means STOP: this commit
   cannot deploy to staging; name the failing status and its target URL. `pending`
   or no matching status means warn that health is unconfirmed, then continue.
   An API error is not a green status: report health as unknown and warn.

3. **A run that already builds it.**
   `gh run list --workflow deploy.yml --limit 20 --json databaseId,status,headSha,headBranch,displayTitle,createdAt,event --jq '.[] | select(.status != "completed") | {databaseId, status, event, headBranch, createdAt, commit: (if .event == "workflow_dispatch" and .headBranch == "main" and (.displayTitle | startswith("Deploy of ")) then .displayTitle[10:] else .headSha end)}'`
   gh reports a finished run as `completed`; every other status (`queued`,
   `requested`, `waiting`, `pending`, `in_progress`) is in flight. One run
   rolls and any number can wait; 20 covers the runs of a busy day.

   Only a run whose `headBranch` is `main` is a candidate: a deploy of main goes
   to staging (alone, or first and then on to production), while a run on another
   branch is a hotfix that leaves staging untouched. The list does not carry a
   dispatch's `target`, so step 8 checks that a joined run released staging. For
   each candidate, oldest first, with `<RUN_SHA>` its `commit` (one that is no full SHA is a
   run its first job refuses: next candidate):
   `git merge-base --is-ancestor <SHA> <RUN_SHA>`
   - exit `0` → that run contains `<SHA>`: `<id>` is its `databaseId`. Dispatch
     nothing; go to step 6.
   - exit `1` → it does not; next candidate.
   - exit `128` → `<RUN_SHA>` is not local: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/origin-commit.py --commit <RUN_SHA>`,
     then ask once more.

   No candidate contains it → step 4.

   For a commit picked for production, join nothing: a run without `for_production`
   writes no record, and the list does not show a run's inputs. Go to step 4.

4. **Dispatch, to staging only, with nothing after it.**
   `gh workflow run deploy.yml --ref main -f target=staging`

   `--ref main` builds main's tip as GitHub resolves it then; when main moved
   since step 2 the run carries the newer head, which contains `<SHA>`.

   **Beside the target there are three inputs:** `accept_off`, and for a commit picked for
   production `for_production` and, when main has passed it, `sha`. `accept_off`: where the repository's
   staging release refuses a capability its manifest declares off unless the
   dispatch names it (Endoxia: `docker/environments/staging.capabilities.json`,
   `.claude/rules/ships-turned-on.md`), a dispatch that names nothing is refused
   in its first job. Read the list at `<SHA>`, first:
   `gh api -X GET repos/:owner/:repo/contents/docker/environments/staging.capabilities.json -f ref=<SHA> -H 'Accept: application/vnd.github.raw' --jq '[.capabilities | to_entries[] | select(.value.expected == "off") | .key] | join(",")'`
   An empty answer or a 404 (no such manifest) adds nothing. A non-empty answer
   `<OFFS>` is used only when every name in it is a capability name as the
   release reads one: a lowercase letter, then lowercase letters, digits or `_`,
   the names joined by single commas with no space (the release gate holds
   `accept_off` to exactly that). A name outside it (a capital, a space, a dash,
   a quote, an empty name) → STOP: report that name and the manifest, and build
   no command; the manifest is wrong, and the gate would refuse the dispatch.
   Otherwise the list is added exactly as read:
   `gh workflow run deploy.yml --ref main -f target=staging -f accept_off=<OFFS>`,
   and the message of step 6 names them: this deploy leaves those capabilities off
   on staging, as its manifest declares.

   For a commit picked for production, and only then, add the field directly after the
   target:
   `gh workflow run deploy.yml --ref main -f target=staging -f for_production=true -f accept_off=<OFFS>`
   (without the last field when `<OFFS>` is empty). The run takes main's head at that
   moment: read it back with `gh run view <id> --json headSha`. When main has passed the
   pick, name it, all 40 characters, directly after the target:
   `gh workflow run deploy.yml --ref main -f target=staging -f sha=<SHA> -f for_production=true -f accept_off=<OFFS>`
   The run's first job refuses, with the reason, a commit main never stood on, one that
   lacks what staging or production serves, and one whose workflow files main has changed
   since. Report that reason and stop: it takes another pick. From another ref than `main` it ends red after staging rolled, without a record.

   Write the command exactly in that shape: `deploy.yml` by its bare name,
   `--ref main`, `-f` for each field, no `--repo`. The approval of this skill
   covers that command and no variant of it.

   Never any other input on your own: `accept_recreate`, `accept_drain`,
   `accept_disk_reading`, `waive_cve`, `carry` and `allow_replacing` are the
   owner's word for one release. A run that refuses for the lack of one prints the
   dispatch it needs; report that line and stop. And never another `target`:
   `both` and `production` are `/release`, `/promote` and `/hotfix`.

   **Remember whether this dispatch printed the run's URL.** Only then is the
   run "this session's own" for a later `gh run rerun <id> --failed` (step 8).

5. **The run id.** The dispatch prints the created run's URL,
   `https://github.com/<owner>/<repo>/actions/runs/<id>`; `<id>` is its last path
   segment. Only when the output carries no run URL:
   `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/release-run.py find deploy.yml <SHA>`
   prints `run_id=<id> url=<url>`. GitHub registers the run within seconds
   (3-22 s measured on 45 runs); the script stops at 60 s with
   `release_run_find_deadline` and the `gh run list` to read instead. It names the
   NEWEST run on that commit, which is an earlier one when this commit was deployed
   before and the new run is not registered yet: confirm with
   `gh run view <id> --json createdAt,event` that it is a `workflow_dispatch`
   created after the dispatch.

6. **Say what is running.** In one or two lines: the deploy of `<sha8>` runs as
   run `<id>` (`<url>`), or, when joined, rides on run `<id>`, which builds
   `<run8>` and contains it; it is being watched to its end in this turn;
   production is untouched until `/promote`.

   **Inside T3 Code** (the `mcp__t3-code__*` tools are present), the thread must
   not hand back as finished while a release run it started is open: every
   message until the verdict states the run id and that it is being watched,
   and the turn continues with step 7.

7. **The verdict, in this turn.** Run in the foreground, with the Bash tool's
   `timeout` at 600000 (its maximum):
   `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/release-run.py await <id> --deadline-min 746 --slice-min 9`
   Exit 6 (`release_run_still_running`) means the slice ended and the run goes
   on: say in one line "run `<id>` is `<status>`, still watching" and run the
   same command again. No `sleep`, no run watch, and no end of the turn between
   slices. When another deploy run is `in_progress` ahead of `<id>`
   (step 3 listed one, or `<id>` is not `in_progress` itself), `<id>` starts
   only when that run ends, and the run ahead is a dispatch whose target may be
   `both`: use `--deadline-min 2644`. So may the target of a run you joined: the same.

   The deadline counts from the run's own start (GitHub's `run_started_at`), so
   every slice measures against the same bound. The 746 minutes: the longest
   chain of job `timeout-minutes` from the dispatch to the run's end is 731
   (deploy.yml: `changes` 23, `cve-baseline` 21, the largest image build 51, `release-manifest` 11,
   `cve-waivers` 11; then release.yml for staging, 601: `verify-images` 16, `deploy`
   523, `verify` 16, `owed-restarts` 46; then `mark-staging` 13), plus 15 minutes for
   runners to pick the jobs up (a placeholder: GitHub does not bound queueing). A
   green deploy takes about an hour; the bound is what every job may use before
   GitHub stops it. A run ahead holds this one for its whole chain, at most 1,898
   with `target=both` and a standby box: 1,898 + 746 = 2,644. With more than one run
   ahead even that can pass; the NOT CONCLUDED line below covers it. Derived from
   Endoxia #5130, #5503, #5773, #5616, #5833, #5940 and #6707. With `for_production` use 799, and 2697 behind
   another run: after staging the probe (58) and the record (8) take the place of
   `mark-staging` as the longest path;
   re-derive when a timeout or concurrency group in either workflow changes. A
   slice is 9 minutes because the Bash tool stops a foreground command at 10.
   At the run's bound the script exits 5 with `release_run_await_deadline NOT CONCLUDED`.
   Then the FIRST line of the message is: "NOT CONCLUDED: run `<id>` is `<status>`
   past its <n>-minute bound, the `--deadline-min` it was given
   (`<url>`); it has no verdict and is not done."
   Never report it as succeeded, failed or finished, and never say "I'll report
   back". The run stays visible: `pnpm release:status` lists it under "Open release
   runs" until it concludes, so the next status check shows it; inside T3 Code the
   thread's last message names the run id as open. This is the only way the turn
   ends without a verdict.

8. **The verdict.** Confirm with a second read,
   `gh run view <id> --json status,conclusion,headSha,displayTitle`, and report, with
   `<sha8>` the commit of the run (the title's when it names one):
   - `conclusion` `success` → "STAGING: https://staging.endoxia.ai serves `<sha8>`
     (run `<id>`); production unchanged, promote with /promote." For a JOINED run,
     first make sure it released staging:
     `gh run view <id> --json jobs --jq '[.jobs[] | select(.conclusion == "success") | .name]'`
     names its staging release job (Endoxia: the names that start with `Release
     to staging`). A run without one was a production-only dispatch and says
     nothing about staging: step 4. With `for_production`, add: "`<sha8>` is recorded as
     proven on staging and can be promoted."
   - `cancelled` → someone cancelled it, or a run dispatched from a commit older than
     #5130 (a hotfix cut from an older production) took its place in line. Step 3
     again: a run in flight that contains `<SHA>` is the one to follow (steps 6-7 with
     its id; no dispatch). None, and this /deploy dispatched
     nothing yet → step 4. None after its own dispatch → report it cancelled.
   - anything else → "DEPLOY `<conclusion>`: staging still serves the previous
     release; production is untouched." Then the REASON, which the await printed
     under its `conclusion=` line (`release-run.py reason <id>` prints it again):
     - `reason=billing …` → report that line as it stands: GitHub refused to start
       the jobs, nothing was built, and it is the owner's action (Settings →
       Billing & plans). No rerun and no new dispatch until the owner says billing
       is fixed; then the rerun rule below.
     - `reason=job-failure …` → name the failed job, its step and the first
       annotation. For more, `gh run view <id> --log-failed > /tmp/deploy-<id>.log 2>&1`
       and read the failing step from that file. A staging run whose failed job
       says `EC2 Spot interruption` is rerun by RunsOn: `await` reports that
       attempt red and does not wait for the rerun, so you read the run again
       after its next attempt (the same `await` with the same run id), and
       never dispatch a second one. A transient error (registry
       pull, token, runner) is retried by the rerun rule below. A code
       failure needs a fix and a new /deploy.

     With `for_production`, a red probe or record job means staging does serve
     `<sha8>`, but it has no record: say both. A red probe is a finding about that
     commit: it is not promoted, and it is neither dispatched nor rerun to turn it
     green. It is fixed on main and a new commit is picked. A probe that never judged
     the commit (the runner lost, the browser not downloaded) is no such finding: the
     rerun rule below.

   **The rerun rule.** `gh run rerun <id> --failed` is covered by this run's
   approval, once, in exactly one case: `<id>` is the run this session's own
   dispatch started AND that dispatch's output printed its URL (step 5's first
   sentence). Then run it, and go back to step 7 with the same `<id>`.
   In every other case the gate refuses it, so do not run it: a JOINED run, a
   run whose id came from `release-run.py find`, a second rerun of the same run.
   - A joined run, when this /deploy dispatched nothing yet: step 4 (its own
     dispatch) is the retry, under this same approval.
   - Otherwise STOP and say so: "run `<id>` failed on `<reason>`; re-running it
     needs your word again: type `/deploy`, or send `/approve deploy` as a
     message of its own." A new `/deploy` then joins or dispatches as above.

**Report the `conclusion`, never an exit code.** "It is live" may only follow
`status == completed` and `conclusion == success`, confirmed by the second read.
A run watch with `--exit-status` once exited 0 for run 35550388776 whose conclusion
was `failure`; the await reads the API for exactly that reason. The report names
the environment (staging), the SHA it serves and the run, or the failure's reason.
