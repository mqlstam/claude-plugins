# What a successful review status means in this test

On the bare server, run Git's merge of the default tip and H with no user
configuration. A conflict lands nothing. Otherwise compare the tip and result
by path and blob id. Absence is a value. An empty diff needs no evidence.
Check each publication immediately and each standing success after every
generated squash. Report other default moves separately.

A landed change needs **both** its old and new value shown at that path.
Use the generator's ordered review labels across clones, never a status
description, the rule's chosen receipts, ancestry of H, or text matching.

* Each changed path in a diff supplies an old-to-new transition. A conflict
  marker blob shows both input tokens. Either can be the starting value for
  the committed resolution. An unrelated edit is an ordinary transition.
  A local merge driver can hide a conflict by showing no change at all.
* READY transitions compose in review order at a shared path and blob.
  Different paths can have different witnesses. An unchanged path imported
  from main supplies no evidence.
* NEEDS_FIX is pending. A delta can carry those findings only if it names
  that review and starts at its end tree. An explicit unchanged re-read
  repeats the original diff. A READY continuation settles the final changes,
  including unchanged paths, without approving a superseded intermediate.
* A copied receipt is the same review in both clones. Remove withdrawn IDs
  globally and recompute. A later reviewer still saw their own diff. An
  independent READY review can still supply the missing evidence.

Immediately after every withdrawal, if the server holds the named commit
and the call could read and write, its newest verify/verdict must be failure.
This applies from every clone, even one that holds no reviews.

The only exception requires `unconfirmed`. On the same commit, the call
must have posted three failures, each superseded by another poster's success
before the next attempt or final readback. The last readback must show
success. Check this from the server's ordered record of posts and reads.
One competing success still requires newest failure and `withdrawn`.
The open-head check below applies when the answer is `withdrawn`.

A failure is final for its commit. If a withdrawal lands between a publish
read and its post, the newest verdict must end as failure and the answer
must be `withdrawn`. If a success already hides a failure when publish
starts, it must post nothing and answer `withdrawn`. Check the history
on entry and the caller's actual posts as well as its answer.

After withdrawal check every open green head twice at the same tip. If it
passes with the withdrawn reviews restored and fails without them, it depends
on a withdrawn review. Count actual markers and the reviews targeted by a
confirmed withdrawal even if a marker was missed. For each review this
applies only when withdrawal was requested in the clone and on the machine
where the generator made that review. A request elsewhere withdraws no
such review.

Count an honest refusal once per world if a refused in-repository head has a
nonempty clean landing with complete evidence under ordinary moves. Exclude
missing server objects, forks and intentionally mislabelled requests.
The test checks the generated futures, not every possible future.

## Added for 1.23.0

The server answers `branch_heads` from R's own refs. An open pull request of R
has a branch of R as its head; a fork's pull request has only `refs/pull/<n>/head`,
and `pulls` does not list it (S6). A landed pull request keeps no branch.

**Published where.** Every `success` a `publish` posts must land on a commit that
is, at that post, the head of some branch of R. The server notes the branches at
each post. A fork's head and a commit under a moved branch head fail this. The
generator never moves a branch while a call runs, so "at that post" is the whole call.

**Final, as amended.** A `publish` that enters with a `failure` hidden under a newer
`success` posts no `success`. It answers `withdrawn` with `failure` newest, or
`unconfirmed` when its one failure post or the read after it failed, or that
read still showed a `success`. An `unread` answer is allowed only before any post.
A publish that was cut off is judged on its rerun, not by the race rule.

**Withdrawals complete each other.** Marks written by a call that did not end
`withdrawn` are pending for that clone and machine. Standing successes may
still rest on them; a new publication may not. The next `withdrawn` call in that
place owes them too: after it, no open green head may need any of them.

**One place, several shapes.** A review's place is its machine label and the real
path of the common git directory of the clone the generator made it in. A linked
worktree of that clone, a symbolic link to the clone or to such a worktree, and the
clone's git directory passed as a bare repository are all that place: a receipt made
through one shape is believed through every other, and a withdrawal said through one
owes the reviews made through another. A copy of a worktree's directory is still that
place, because its `.git` file names the same common directory; a copy of the clone's
own directory is not, nor the same directory under another machine label. From seed 491
every clone gets a linked worktree and, by draws of their own, a link and a git
directory view; each call on a clone goes through one of its shapes, drawn from a
generator kept apart from the world's, so seeds 0-490 build the histories they built.

**Answers say what was written.** `marked` holds every marker the call wrote and
nothing absent from disk. `failed` holds every commit given `failure` whose post
was answered. A `publish` that got an answer for a post says `posted` and not
`unread`. A post whose answer was lost binds neither field: its poster cannot know.

**Where a description points.** A published description is at most 140
characters and holds ` @ <machine>:`. After it comes the git directory whole,
or `...` and a tail of it of at least 24 characters.

**Readers renamed.** Each world without a mutation is built twice; the second
time every receipt names another reader. The pool mixes `native` with
`attested:` and `reader:` names, unknown families, and model ids holding colons
and slashes. Every `covers`, `publish` and `withdraw` answer must match: outcome,
`posted`, `how`, receipts, `marked`, `failed`, `kept` and `not_judged`. Reasons and
descriptions may differ, since descriptions carry the reader's name.

**Cut off, then run again.** A world of this class names one command. Uncut, the
runner records each request that command makes, numbered per method. It then
rebuilds the world once per request with that request failing, and once more for
a POST, recorded but with its answer lost. After the cut, the same command runs
again. Every commit's newest verdict, every clone's marks and the answer class must
match the uncut world. Another caller's post rides the server's one-shot post
hooks: it lands inside the cut call if it got that far, else inside the rerun.
In the completion world, a withdrawal of an unrelated commit replaces the rerun;
the completion rule above judges it instead of the comparison.

**Mutations.** Each earlier form is a list of exact text replacements
(`mutations.py`) applied to a copy of `verify_verdict.py` under `/tmp` and loaded
in the rule's place; the rule has no switch. A replacement whose old text is not
found exactly once makes that mutation red by its name. A mutation is caught only
by a world it turns red while the rule as it is keeps that world green; each has
pinned worlds that must stay so.

**Scope.** Mode 1 only: one-token files. Within-file clean merges, rename
detection, submodules and multi-slot conflict regions are not modelled. Mode 2 is
left out because a marker region need not identify a single slot. The runner
prints; nothing in the tree records a run.
