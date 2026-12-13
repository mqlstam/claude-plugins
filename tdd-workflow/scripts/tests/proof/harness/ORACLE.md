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
