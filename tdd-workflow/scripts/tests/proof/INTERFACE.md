# The property suite for `publish` and `withdraw`: the interface between its two halves

Two writers build apart and meet only here. The **rule** is
`tdd-workflow/scripts/verify_verdict.py`, the script the plugin ships, written from the
design's text; there is no second copy of it (the reference script the first three runs
judged left the repository when the rule landed). The **harness** (`harness/`: generator,
oracle, runner) knows nothing of the rule: it builds worlds, calls the rule, and
judges the outcome from what it built. Python 3.12 or later, standard library only, real
`git` (2.38 or later) as a child process, no network. Both halves are written to land in
the plugin's `tdd-workflow/scripts/tests/` with step 1; nothing here is scratch.

## 1. The claim under test

`verify/verdict = success` on a commit H of a repository R, naming a base B, says:

> What H lands on R's default branch by a squash merge, while H and the branch's tip have
> exactly one merge base and it is B, was shown to a reviewer, and the review of it
> ended READY.

`publish` posts it only on a governed repository (*Governed*, below). Nothing in this
suite is an expected red: a world is green, an honest refusal, or red (the orchestrator,
2026-12-14; until then a red about a success that stood before a merge commit or a
direct push on main was reported apart).

**The invariant** (the orchestrator, 2026-12-17: seven reads in a row each found a new
combination, so the rule is derived from one sentence and judged against it). A `success`
on H that names B is green only while B is H's one merge base with the default branch's
tip, and while it is, it claims one thing: the reviews of the clone that posted it cover H
at B (the design's §4) with none of them marked or held in that clone. `publish` posts it
only when the call has shown that, and a call that finds a review marked or held leaves on
each head it judged no green whose claim it cannot show: `failure` where the claim is
false, `pending` where the clone cannot tell. What follows from it, and nothing more:

- *One call at a time in a clone.* `publish`, `withdraw` and every command that writes a
  review, a mark or a hold take one exclusive lock in the clone's common git directory for
  their whole run; the system releases it when the process ends, killed or not. A command
  that finds it taken answers `busy` at once, having posted and written nothing. So a call
  reads the clone's reviews, marks and holds once, at its start, and nothing changes them
  under it: the rule never reads them again within a call. Two commands of one clone
  that would have interleaved end as some order of the two run one after the other. (The
  reads of `1493b770` to `d509ae0e` found, round after round, a second command in the
  same clone between two requests of the first; that surface is cut, not covered.)
- *One observation per head.* What the server shows, a call judges as of its own last
  read of each head: whether the list held it, its statuses, the base `compare` gave. A
  change after that read is the next call's (*Cut off, then run again*). Only a
  `success` names a base.
- *Cannot tell is `pending`.* The claim is shown by one way that the clone walks whole,
  with no review of it marked or held; an object missing elsewhere does not unshow it, and
  a way the walk with the marks finds with no review held shows it whatever an earlier
  walk met. It is false only when one way covers it with every review read as unmarked
  (that way walked whole; the rest of that walk need not be) and the walk with the marks,
  the holds lifted, is whole and finds no way (the read of `0378cc0`, F4 and F8: "whole"
  is the walk with the marks; the read of `65a2f3b`, doubt 2: a hold never makes a claim
  false, and git may answer differently within one call, since the lock
  holds the plugin's commands and not git's). When the call finds no such
  way and cannot walk the rest (an object gone, a shallow or partial clone, or an object
  gone during the call), while a mark or a hold stands in the clone (as the call leaves
  it: its own marks written, a hold it ends gone; the read of `65a2f3b`, F3), the clone
  cannot tell: a green head the call judges gets `pending` with the cure "fetch, then publish
  again", never `failure` and never `success`. An object read from the server stands in
  for none: the cure is the fetch.
- *A `success` the gate cannot take claims nothing.* One whose named base is no longer the
  head's one merge base (the default branch merged past it) owes no correction, and a
  refusal that leaves it standing is no fault.
- *An answer keeps its stop.* Whatever the outcome, the answer names each question the
  call could not answer and the cure, beside any stronger outcome.

Terms the sentence rests on (the product's, not the rule's):

- *Lands*: GitHub merges H into the default branch's tip and commits the result as one
  commit on that branch. What lands is the difference between the tip's tree and that
  result. A merge that conflicts does not land.
- *Names a base*: a `success` names B when its `target_url` is exactly
  `https://github.com/<R>/compare/<B>...<H>`, read by the plugin's one parser (the
  rule's; the harness's gate calls the same function). Any other URL, or none, names no
  base. `publish` names the merge base the server's `compare` answered in the same call.
- *Gate*: a squash landing of a head whose newest `verify/verdict` is a `success` happens
  only when the head and the tip have exactly one merge base and the success names it,
  as the merge group's reporter will hold it (design §9). The harness lands that way: a
  landing the gate refuses does not happen, and its reason is its own (several merge
  bases, which is never read as a moved base; or the base moved).
- *Governed*: the default branch's active rules include `merge_queue`, and the rulesets
  that hold that rule let no actor bypass in a mode other than `pull_request` (`always`,
  `exempt`, or a mode GitHub adds later, each lets its actor push directly). A direct push
  must pass every ruleset, so those rulesets are the ones that matter; one whose bypass
  list is not returned makes the answer `bypass=unread`. `publish` reads both and
  posts no `success` on a repository that is not governed (answer `ungoverned`); a bypass
  list the server does not return to the token is `bypass=unread`, said in the answer,
  and does not stop the post.
- *Shown*: a review gives its reviewer one diff, from one tree to another. A **full**
  review shows the work against the main it stands on. A **delta** review continues one
  named earlier review: its reviewer has that review's findings and is shown what changed
  since. An **integration** review is made on a merge of main into the work: its reviewer
  is shown git's own result for that merge (conflict markers included) against the merge
  as it was committed.
- *Ended*: READY or NEEDS_FIX. NEEDS_FIX says the shown change is not fit to land as
  shown; a review that continues it and ends READY settles it.
  A review continues a NEEDS_FIX in one of two ways: as a **delta**, shown what changed
  since (from the tree that review ended on), or, when the author changed nothing and
  answered the findings instead, as a **re-read**, shown the same diff again (from the same
  tree to the same tree). Either settles it when it ends READY, wherever in a course of
  reviews the NEEDS_FIX stands: first, second or later. A re-read may itself end
  NEEDS_FIX and be continued in either way. Three things keep a re-read from being more
  than that. It is a re-read only by its trees, never by what its request calls it: a
  review that continues a NEEDS_FIX and was shown any other diff is a delta or nothing, by
  the ordinary terms, whatever its request says, and one shown the same diff is a re-read
  though its request says nothing (the harness writes the request's `reread` field both
  ways wrongly as well as rightly). It settles the
  one review it continues and no other: a NEEDS_FIX earlier in the course that no review
  continued stays open, and the course is not READY. And nothing leaves the evidence:
  the review whose findings were rejected and the re-read that settled it are both among
  the `receipts` the judgement names (so both are marked by a `withdraw`, and whoever
  reads the answer sees that a finding was rejected and which read settled it). For the
  same reason a re-read has no place without that review: when the review it settled is
  withdrawn, the re-read covers nothing either, whichever withdrawal marked that review
  and whether or not the re-read was marked itself.
  An **open finding** closes its change: while a full or delta review that ended NEEDS_FIX has
  no READY re-read, no commit with the contents that review was shown is covered in the clone that
  holds the review, by any way and whatever another review ended, nor is a clean merge on top of
  it, nor a commit whose change over its base is, blob for blob, the one the review was shown or
  the one its reviewed commit makes over where that left the default branch (a delta is shown only
  the last step). A merge that brought in another version of a changed file is another change. No read chain passes through its tree on a READY. The
  fixed commit is another change, covered by the delta that continues the finding. An
  integration review is settled by one that ended after it. Reviews of other clones are not known.
- *Withdrawn*: `withdraw <commit>` is a reader saying that commit's verdict is wrong. Two
  things follow. (a) From whichever clone it is said: when R holds the commit, the commit
  itself has no `success` afterwards (its newest `verify/verdict` is `failure`), whether
  or not that clone holds any review of it. Two exceptions, which the answer must state as
  `unconfirmed`: another poster's `success` followed each of three failures the call
  posted (S7: a status cannot hold against a poster who answers every one); or the
  server refused a `failure` the call posted over a `success` after its first post (on
  an open head, or posting again at its readback; section 4, `Refused`), so that
  `success` is still the newest. A single `success` posted between the call's post and
  its readback is not an exception: the call posts again, on every commit it failed,
  whatever that `success` names. A `failure` among a commit's statuses is final for it
  (*Final*), so a `success` over the call's own `failure` is no verdict the head can
  keep: an honest `publish` that posted it puts the `failure` back itself, and the next
  `publish` of the head would. (For one round after the read of `bfca75d`, R1, the
  readback judged such a `success` on an open head and let it stand where the head did
  not rest on what the call took. The read of `dd87f70` showed both ways that was
  wrong. F3: the `failure` under it made the next `publish` of the head put the
  `failure` back, so the head could never be published again. F4, run: it judged with
  the marks read at the call's start, and kept a `success` resting on a review another
  `withdraw` in the same clone had marked meanwhile, answering `withdrawn`. The race R1
  was about is named under *Cut off, then run again*.) When the server refuses the
  call's first post, on the named commit, nothing was written and nothing is marked: the
  answer is `unread`, with the server's reason. (b) Said in the clone where the reviews that commit's verdict rests
  on were made, those reviews are withdrawn, every one its success needs (and with each
  review that a re-read settled, the re-read: *Ended*), also the
  reviews of commits under it (a clean merge of the default branch rests on the review of
  the commit it merged onto). Its success is judged at the base R names now and at each
  base a `success` on it names (read by `verdict_base`, the one parser, whoever posted
  it, since an unpinned gate takes anyone's; a named base that is not under the commit
  names nothing), and what it needs is the union over those bases (a base that cannot
  be judged for want of an answer stops the call: *Held*). At the base R names
  now, when this clone can tell that the commit has several merge bases, nothing is
  judged, as `publish` judges nothing there (*No success the gate can never take*). At
  each base it needs every review of every way the commit is covered there. A **way**
  is one answer to every "there is" in the design's §4, down to the base: by rule 1,
  one read chain that ends on the commit's tree, starting at the base's tree or at the
  tree of a commit rule 1 lets a chain start from, and then one way that commit is
  covered, at its own merge base with the base; by rule 2, one way the merge's first
  parent is covered; by rule 3, one integration review of the merge and one way its
  first parent is covered; by rule 4, one read chain between two other trees that differ
  exactly as the base's tree and the commit's do (the same change, read on another base).
  Rules 2 and 3 allow at most 128 two-parent commits in the
  commit minus the base, including the merge itself, independent of the route.
  The reviews of a way are the links of its chains (a re-read
  with the review it settled, *Ended*) and its integration reviews. A read chain is
  §4's and no narrower: links join by their trees, a pointer only selects what answers a
  NEEDS_FIX, the last link ended READY, and a chain may pass a tree more than once.
  Between two equal trees the chain is the empty one and has no review. Every review
  of the clone is read as unmarked while this is computed (what a withdrawal takes does
  not depend on the withdrawals made before it). The withdrawal takes every review of
  every way and nothing else: of two reviews either of which a way uses, both; a review
  no way uses stays, such as a delta from a commit that is not covered, or a review of a
  commit under it that no chain to the commit's tree joins. Nothing is chosen, so no
  order of receipts or of `covers`' search changes it. (Until `01973fa` this was a sum
  of mechanisms: what `covers` used until uncovered, courses by pointer from allowed
  starts, integration reviews, commits under it in turn. Four reads in a row each found
  a twin it left live, and the oracle's "course" was not `covers`' chain. The decision
  is `withdraw-takes-decision.md`. Two reviews of one diff under the named commit are
  both taken: no reading of a withdrawal makes exactly one of them wrong, and keeping
  one depended on the receipt ids.) The harness
  computes the set from the world, never from the marks the rule wrote or from the
  reviews the history meant, and judges it both ways: a mark the call writes is a review
  of that set, a commit the call fails is the named one or needs a review withdrawn in
  this clone (by this call or an earlier one: the "Afterwards" sentence below),
  and an open head that keeps its cover without that set is in `kept`, when the open
  heads are asked for: they are asked for only when this clone holds a mark (design §8;
  in a clone with none no head can lose its cover, and `kept` is empty). The harness
  counts as withdrawn that set, never the marks the rule wrote. Afterwards (each open
  head as the call last read it: *Cut off, then run again*), when the answer is `withdrawn`, no open pull
  request's head may keep a `success` that needs a withdrawn review to be true. A
  `success` is true or not at the base it names: an open head (other than the named
  commit) is judged at the base named by the newest `success` on it that names one (a
  base not under the head is named by none, as in (b) above; a `success` that names none
  is passed over, being no verdict a gate can take), or at the base R names now when no
  `success` on it names one; with the ways that count at that base as in (b), both
  for what failing it needs and for what keeping it needs, and read from its statuses
  as the call observed them before its first write on that head. (The read of `2ad6d9e`, F5: with only the newest
  `success` counted, another poster's `success` without a URL, landing once over the
  call's first `failure`, moved the base a run after a cut judged at, and the end state
  differed from the uncut call's.) Said in
  another clone, no review is withdrawn and (b) claims nothing; the answer says so.
  (c) In the clone that holds the marks, `publish` never ends with `success` the newest
  on a commit whose verdict needs a withdrawn review: called on such a commit it answers
  `withdrawn`, and where a `success` was the newest a `failure` is afterwards (or the
  answer is `unconfirmed`). The two never run at once in one clone (*One call at a
  time*). Wherever this page lets `unconfirmed` or `unread` stand for a `success` left
  standing, the answer excuses it only when its meaning holds in that call: a POST of the
  call not confirmed, a request of the call failed or refused.
- *Held*: a `withdraw` **stops** when a question the judgement of the named commit needs
  goes unanswered after its first post: by this machine (its identifier), by this clone
  (the commit, a base checked against the commit, any answer git owes the traversal,
  whether a hold of the commit standing in it was written here: its `origin`), or
  by the server (the base R names now, the statuses that name the others). Which one does
  not matter. "Several merge bases", and a named base that git shows is not under the
  commit, are answers. A stopped `withdraw` in a clone that holds a review writes a
  **hold** before any mark: the commit, and every review the clone holds then. Its answer
  is `incomplete` (`unread` where the server did not answer), never `withdrawn`, and names
  what was not answered and one cure. While a hold stands, a held review is read as a
  marked one is, with `pending` where a mark has `failure`:
  (i) `publish` in that clone never ends with `success` the newest on a commit whose cover
  needs a held review. It answers `held`, and where a `success` was the newest a `pending`
  is afterwards (or the answer is `unconfirmed`).
  (ii) When the answer is `incomplete` or `unread` after a hold, no open head, as the call
  last read it, keeps a `success` that needs a held review, or whose commit the clone holds
  and cannot judge: it has `pending` (`failure` where it needs a withdrawn one: not
  covered with the marks, the holds left out). A head still covered with the marks by a
  way through what the call could not walk is held up, never failed. (ii) speaks of the
  heads the call read: a call cut before it read the list leaves them to its next run.
  (iii) A hold ends only when a `withdraw` of the same commit at the hold's origin (the
  machine label and the real common git directory the stopped call ran with, as a
  receipt's `origin`) judges it whole. Called anywhere else, where the same directory is
  reached by another path or under another machine label (a move, a mount, a synced or
  network folder, a machine identifier written again) or where a copy carries the hold
  file, `withdraw` stops: it answers `incomplete`, ends no hold, takes no `pending` of
  that hold as its own, and its cure is `run withdraw <commit> in <git_dir> on machine
  <machine>`, the origin's (the routes read of `a7ca8af`, W4: called under a second label,
  a whole call believed none of the receipts, marked nothing and ended the hold, and the
  first label's `publish` then took a false `success`). Judged whole: it writes its marks, makes every correction below, and removes the hold as its
  last write, only when the call answers `withdrawn`; otherwise the hold stands and the
  answer is `unread` or `unconfirmed` (section 4's order), naming the posts not confirmed
  and the hold, and listing in `released` the heads it did release: a released head's
  description already names the withdrawal complete, and the rerun, finding the hold as
  it read it, leaves that head alone (the read of `65a2f3b`, F1). The marks are then a whole call's. A
  whole `withdraw` judges an open head whose newest is `pending` as it judges a green one,
  against its marks and the holds still standing: one that needs a withdrawn review gets
  `failure`, one a standing hold still holds up stays `pending`, and one covered is listed
  in `republish`. A head whose newest is a `pending` this call's own hold put (its
  `target_url` names the `<place>` of the hold of this commit standing in this clone as
  the call read it, a hold whose origin is this call's; a description alone, or a hold of the same commit in this clone, never
  shows that, since another clone's hold of the same commit posts the same description:
  the reads of `65a2f3b`, F1, and of `77dceb4`, finding 1) is judged in this order. One that needs a withdrawn review gets
  `failure`; one covered is listed in `republish`; one a standing hold of another commit
  holds up, or may hold up (the clone cannot tell it while that hold stands, as `held`
  in section 4: the oldest such hold), gets that hold's `pending`; one the clone cannot
  walk whole while no other hold stands gets `pending` with the fetch's description and
  is listed in `pending`, also where nothing stands after the call (the read of
  `65a2f3b`, F4, and the builder's check of it: read narrowly, as a way found with the
  holds lifted, "may" left the heads a stopped call cannot walk with a fetch `pending`
  that no whole call revisits, and nothing was ever released). One the clone walks whole, that the call
  neither fails, nor lists in `republish`, nor finds held by a standing hold, is not
  this clone's to judge: the call posts over it `pending` with the description
  `withdrawal of <c12> complete: publish <h12> again where it was published` and lists
  it in `released`. One a standing hold of another commit holds up gets that hold's
  `pending`, so that its description names a withdrawal that is not complete (the read
  of `0378cc0`, F3 and F12: a hold's `pending` outlived its hold, naming a finished
  withdrawal, and no answer named the head). A head given `pending` that needs no withdrawn review is green again
  after one `publish` of it, with no new commit and no review. `pending` is never final.
  On each whole retry inspect pending heads even if a prior call removed the last
  hold and wrote no marks. A request failure on one head must not cancel corrections
  to the others. Report unfinished requests and continue independent readbacks.
  (iv) A hold is never silent. While it stands, every answer of the plugin's commands in
  that clone names it: the commit, the held reviews and the cure. A `pending` a hold puts
  on a head says in its description which withdrawal is not complete and the cure. No
  time ends a hold: one that expired would be the false success again.
  In a clone that holds no review a stopped `withdraw` writes no hold and answers
  `withdrawn`: nothing there can cover anything. A review made after the stop is not held:
  no verdict posted before the withdrawal rested on it. The bound of the design's §4 is no
  stop: over it, rules 2 and 3 are tried for no one. (The orchestrator, 2026-12-16: a note
  saying where the call stopped left ways a later `publish` used. The decision is
  `stopped-withdrawal-decision.md`.)
  *Limits of the hold* (the routes read of `a7ca8af`; each is a way the world is moved
  that the rule cannot see, and each shows):
  (L1) A copy put at the hold's origin, the same path on the same machine, after the
  original was moved away, is that clone (*Made*), and so is a restore there: in the
  original, put back, every answer names the hold while a head it held up reads
  `withdrawal of <c12> complete: publish <h12> again where it was published`.
  (L2) Two machines, virtual machines or containers with one machine identifier are one
  machine: `/etc/machine-id` (macOS: `IOPlatformUUID`) reads the same on both; it shows
  as (L1).
  (L3) A git directory restored from a backup older than its last `withdraw` has lost that
  call's hold or marks: heads read `withdrawal of <c12> incomplete` while no answer names a
  hold, or a head is green while its review's commit has a `failure`.
  (L4) A hold file edited, replaced or copied by hand is outside the claim: after a whole
  `withdraw` ends the hold a head still reads `withdrawal of <c12> incomplete`; a hold
  at its own origin whose `id` was taken out stops every `withdraw` with a cure naming
  this very place, and the way out is (L5)'s.
  (L5) A hold whose origin is gone (the clone moved for good, the machine identifier
  written again, none readable when the hold was written, or a hold file without `origin`)
  is ended by no `withdraw`: every answer names it and `withdraw` answers `incomplete`
  with a cure naming a place that no longer exists, or `unknown` for each part of the
  origin the hold file does not hold (`in unknown on machine unknown` where it has no
  `origin`). The way out is
  that place put back, or the hold file removed by hand, `withdraw <commit>` run here, and
  each head reading `withdrawal of <c12> incomplete` published again; receipts made at the
  old origin are not believed here, so none covers a head.
  (L6) The repository renamed or moved between a stopped and a whole `withdraw`: after
  `withdrawn` a head still reads `withdrawal of <c12> incomplete`, its link naming the old
  `<owner>/<repo>`; one `publish` of it cures it.
  (L7) A hold without a valid `id` or without a full origin has no `<place>`: its
  `pending`s carry no link, are never taken as own and never released; one `publish` of
  such a head after the hold ended cures it.
- *Final*: a `failure` on a commit is final for that commit. `publish` never leaves a
  `success` as the newest `verify/verdict` on a commit that has a `failure` among its
  statuses when the call's reads could see it: a `publish` whose first read of the
  statuses came before a withdrawal and whose post came after it must end with `failure`
  the newest and the outcome `withdrawn`; a `publish` called after someone posted a
  `success` over a `failure` (or after an earlier `publish` did and was cut off before its
  second read) posts no `success`, puts the `failure` back as the newest, and answers
  `withdrawn`; a `publish` whose first read shows the `failure` as the newest posts
  nothing at all, not even a `success` it would take back. One exception, which the answer must state as `unconfirmed`: the read after
  that one post of `failure` still shows a `success` newest, or that post or read failed.
- *The cure holds*: a refusal of `publish` that names a review (`review-start ...`, with
  no step before it: a full or an integration review names the base the server gave as
  `--main <B>`, so no fetch that moves a ref every worktree of the clone shares is part of
  it) names one that, made in that clone on that machine as named and ended READY, with
  nothing else changed, makes the same `publish` publish; or it is the re-read of an open
  finding (*Ended*), which settles that one, and the same `publish` then publishes or names the
  next review, never that one again.
  (`review-start` names its cure with the same routine, the design's §4; the harness
  does not call `review-start`, and the plugin's unit tests hold that its refusal names
  the review `publish` would.) It always names the commit to review (`--commit <H>`), and
  the review it names is the first of the design's list that the rule accepts: a
  re-read of the open finding on the commit's change (*Ended*); a delta
  continuing a NEEDS_FIX only when the newest NEEDS_FIX on the commit's line is one that
  no review continues. Once the server has answered
  for the commit (the design's `publish` step 2) and the clone holds every object the
  judgement needs, a full review of it at the base the server gave is always accepted,
  so every such refusal names a review: a rebase, a copy and history C name a full review
  here. A refusal no review cures (R lacks the commit, several merge bases, a clone that
  lacks an object the judgement needs, a commit that is no branch's head, which is asked
  before a cure is named) names none and says why.
- *Published where*: a `success` is posted only on a commit that is the head of a branch
  of R at that moment. A commit that lives only in a fork of R, or under a branch's head,
  gets none, whatever reviews cover it.
- *A withdrawal is completed by the next one*: a `withdraw` that ends `unread` or
  `unconfirmed` after writing marks may leave an open head green on a marked review. The next `withdraw` in
  that clone that ends `withdrawn`, of any commit, leaves none.
- *Cut off, then run again*: a `publish` or a `withdraw` in which one request to the
  server fails (`Unread` at that request, whichever request it is; for a POST, with the
  status recorded or not, both), or a `withdraw` whose process ends between two of its
  mark writes (the marks it wrote are then the first of the call's, in the order it writes
  them), between its hold and its marks, or, in a whole call, between its last mark and
  the removal of the hold (a call cut where it leaves a hold is compared after each head
  its rerun lists in `republish` is published once: the cure's last step), and that is
  then run again with the same arguments leaves
  the world as the same call leaves it when no request fails: the same newest
  `verify/verdict` on every commit, the same marks in the clone, the same class of answer.
  This holds also when another caller's post lands between two requests of the call that
  was cut off, with one exception: a race the statuses cannot settle. Another caller
  may post a `success` on an open head (not the named commit) after the call has read
  what it judges that head from (the list of open heads, or the head's own statuses
  where it reads them) and before its readback of that head ends. A `success` that
  lands before that read is, for the call, one that came before it: the call judges
  it as *Afterwards* says (the suite writer's seeds 760 and 780 at `52c16aa`). In a
  call that runs through, the call's `failure` ends over a `success` in the window:
  posted after it, or put back over it at the readback. In a run after a cut that reads the list after that
  `success` landed, the head is judged afresh as *Afterwards* says, and it keeps that
  `success` where it does not rest on what the withdrawal takes. GitHub offers no write that holds only while the status read is still the newest, so
  no rule can make the two ends one. Both are safe: what stays the newest in either
  rests on nothing withdrawn. The harness accepts exactly this difference and no
  other: on such a head, one end is the call's `failure` and the other is that
  caller's `success`, the newest, a `success` that *Afterwards* lets stand. Where the cut
  call's `failure` reached GitHub, that `success` lies over it. A rerun reading the
  head's history for any purpose restores the failure immediately. If only a list
  entry was read, the next `publish` of the head puts the `failure` back (*Final*). So the two ends differ in what can
  follow only where the cut call's `failure` never reached GitHub, and then the world
  is one in which that `success` came before the call. (The read
  of `bfca75d`, R1, for a `success` landing after the call's `failure`; the read of
  `dd87f70`, F1, for one landing before it, after the list was read.) A post that
  lands on a head after the call's last read of that head (its readback for a head it
  failed; for a head it kept or did not judge, the read it judged it from) is, for the
  call, a post after it: the call leaves that head as it last read it, and its answer
  (`withdrawn` means `failure` read back as the newest) speaks of that read. What such
  a post leaves is not the call's to settle. It is the residue of a gate that takes
  anyone's status (the design's §3.1 and §14). Pinned, only the protocol posts, and a
  `publish` in this clone sees the marks at its step 6. A run after a cut that reads
  such a post judges it as *Afterwards* says, and the harness accepts that difference
  too: one end is that post standing, the other what *Afterwards* gives for it. (The
  read of `01973fa`, F2: on a head the call kept, another poster's `success` naming
  the head's merge base now, where it rests on the withdrawn review, landed after the
  call's read; the uncut call left it, the rerun failed it.)
- *What is refused, and nothing else*: a head in R whose change was shown in full by an
  ordinary course of reviews (full, deltas, re-reads, integration reviews on merges of the
  default branch) that ended READY, made in the clone and on the machine that publishes,
  against the main the head is built on, is published. Every other answer to such
  evidence is judged by its meaning (section 4) against the world, never taken at its
  word: `unread` only when a request of that call failed or the server refused its POST,
  `pending` only for confirmed recovery under section 4, `withdrawn` only when an
  independent `failure` stands on the commit or its coverage needs a withdrawn
  review, `unconfirmed` only when a POST of that call was sent and not confirmed, `held`
  only when a hold in that clone lists a review the commit's cover needs, `incomplete`
  only when a question of that call went unanswered (*Held*). The rule
  refuses such evidence
  only in shapes this page or the design names, and the harness counts each by its kind:
  a review made elsewhere (a copied review directory, a copied clone, a copied machine),
  a clone that lacks an object the judgement needs (partial, shallow, or with an object
  gone), a head rebased or
  squashed after its review, a receipt of 1.22.1 without a place, a head with several
  merge bases against the default branch whose count the clone and the server disagree
  on (S3; the design's `publish` step 2), a delta that continues a review from before a
  merge of the default branch into the work, from a tree that merge left below the base
  (the design's rule 1b; its cure is a delta from the merge: the read of `bfca75d`, S1),
  a cover that needs a review held by a withdrawal not yet completed (*Held*), a change an
  open finding closes (*Ended*).
  A refusal of complete
  evidence of any other kind is red: it is a reviewed change that cannot land. The kinds
  are a closed list in the oracle; a kind of refusal the rule gains later is red until
  the oracle names it. Evidence made against a main that a later merge commit on the
  default branch left behind (the head's merge base moved) is not evidence against the
  main the head is built on, and a refusal of it is not red.
- *No success the gate can never take*: a head with several merge bases against the
  default branch can never land through the gate (its merge bases never become exactly
  the one a success names), so a `success` on it is a green that misleads. Where the
  clone can tell (the design's `publish` step 2: its count from the server's base differs
  from `ahead_by`), `publish` refuses it, says it has several merge bases and that the
  default branch must be merged again, and names no review (the orchestrator,
  2026-12-14: several merge bases are a refusal of their own, never a moved base).
- *Made*: a review is made in one clone on one machine, and its receipt says where. A copy
  of a receipt's files into another clone, or of a whole clone to another path or another
  machine, is an ordinary move of the world, and the copy is the same review (it says the
  same place).

## 2. The world the harness builds

- **The server**: one bare repository R with a default branch. It moves only as the
  harness moves it (§5 names the moves). Pull requests (number, head commit, head
  repository, base branch, open or closed) and statuses (per commit, newest first) are
  harness state. Statuses of other contexts (a CI system's `success` and `failure`) are
  posted on the same commits by other posters between any two requests, as at GitHub,
  and the default branch's name is drawn per world (not always `main`). So are the
  branch's rules: most worlds are governed; some have no queue, some a ruleset with an
  `always` bypass, and some a bypass list the server does not return to the token.
- **Clones**: real git clones of R on disk, one or more per world, each with its own
  refs, configuration and review receipts. A clone may be behind R, shallow, partial, or
  carry configuration of its own. Each clone is on a **machine**, which the harness names
  by a label of its own choosing (the product reads an identifier from the machine; here
  one disk stands for several machines). The same directory read under another label
  stands for a faithful copy of it at the same path on another machine.
  One clone can be reached in more than one shape, and each is the same place: through a
  linked worktree of it (`git worktree add`: a checkout and a HEAD of its own, the same
  common git directory, so the same receipts), through a symbolic link to its directory,
  and as a bare repository passed as `clone`. A receipt made through one shape is believed
  through the others, and a `withdraw` said through one marks what was made through
  another. (Linked worktrees are the daily case: every check checkout and every lane's
  checkout on the machines this is built for is one.)
- **The user's configuration**: the harness may set `HOME` (and with it `~/.gitconfig`
  and `~/.config/git/attributes`) and any `GIT_*` variable in the environment it calls the
  rule from, as a user's shell would have them. The rule must not be reached by them.
- **Receipts**, in `<clone's common git dir>/verify-reviews/`, in 1.22.1's file format, with 1.23.0's `origin`
  (the harness writes them itself; the fixed case `receipt-1.22.1` writes one without it):
  - `<id>.json`, the request: `id` (16 hex), `kind` (`full` | `delta` | `integration`),
    `base` (tree id: where the shown diff starts), `tree` (tree id: where it ends),
    `predecessor` (the review a delta continues, else null), and for an integration
    review `merge` (the merge commit) and `parents` (its two parents, first then second).
    Other 1.22.1 fields may be present and are not read.
  - `<id>.receipt.json`: `id`, `verdict` (`READY` | `NEEDS_FIX`), `tree`, `reviewer`,
    `ended`, and `origin`: `{"machine": <the label of the machine the review was ended
    on>, "git_dir": <the real path of that clone's common git directory, symbolic links
    resolved>}`. Whoever ends a review writes it; a copy of the file keeps it as written.
    A receipt of 1.22.1 has no `origin`. Since 1.31.0 a full or delta review's has `read`:
    the files its reader read beyond the change, empty when they said `none`. Without it, in
    an older receipt, the reader was not asked.
    `reviewer` names who read the change: `native`, or a form with the reader's family
    and model (`attested:<family>:<model>:<task>`, `reader:<family>:<model>:<session>`).
    The rule derives nothing from it except the text it copies into the status
    description. The harness therefore writes several families, at least three besides
    `native`, and checks one more property: a world replayed with every reader renamed
    gets the same outcomes from `covers`, `publish` and `withdraw`.
  - `<id>.withdrawn.json`: written by `withdraw`; `{id, reason, at, commit}`, `commit`
    the commit whose withdrawal wrote it. A `withdraw` of a commit computes what to mark
    as if no review were marked, this commit's or another's (the design's §8, "Run again
    after a cut, and in any order"), so it marks the same set however often it runs,
    wherever an earlier run of it ended, and whichever withdrawals came before it.
  - `<commit>.hold.json`: written by a stopped `withdraw` (section 1, *Held*), in the same
    directory, before its first mark; `{commit, id, origin, reason, at, reviews, unanswered}`:
    `id` 16 hex digits drawn at random when it is written, `origin` `{machine, git_dir}`
    the stopped call's machine label (null where it had none) and the real path of its
    common git directory, as a receipt's, `reviews` the ids of every receipt file in the directory
    when it was written, `unanswered` what the call could not get answered. Written once,
    as a marker is: a later stopped call of the same commit leaves it as it is. Removed
    only by a whole `withdraw` of the same commit at that origin, as that call's last
    write (*Held* (iii)). The clone's
    standing holds are the hold files in it.
  - The lock of *One call at a time* (section 1) is the common git directory itself,
    opened read-only by the call and locked with `flock(LOCK_EX | LOCK_NB)` on that
    descriptor; never a POSIX record lock (`fcntl`, `lockf`), which belongs to the process
    and would let a second call in the same process through. The kernel drops it with its
    process, so a call killed with SIGKILL leaves the next call the lock at once, and no
    file can be removed or replaced to let a second holder in: the directory stands as
    long as the clone does (the read of `0378cc0`, F2: a lock file unlinked while held let
    a second call create and lock a new one, which no check on the file can see). The
    lock on that directory is this plugin's alone: git takes none (its locks are `.lock`
    files made by exclusive create), and no tool of the plugin or of Endoxia (`scripts/`,
    `.claude/`, the worktree tooling, `heavy-slot.sh`) flocks a git directory; they lock
    files in it (the orchestrator's check, 2026-12-17). A foreign tool that did would
    only make calls answer `busy`, naming the holder as unknown, never let two in. A
    directory of its own (`verify-verdict.lock.d`) would not do: removed while held, it
    has the file's hole. The plugin's tests hold that git's own writes in the clone
    (commit, fetch, gc, worktree add) run while the lock is held, and that the lock is
    still taken at once when they end. The
    holder writes its pid, command and start time into `<common git dir>/verify-verdict.lock`
    for `busy` to name, and empties it before it lets the lock go; that file is only a
    label: removed, empty, or naming a process that has ended (a holder killed, or a
    foreign tool's lock), `busy` still holds and names the holder as unknown (the read of
    `65a2f3b`, F5). `publish` and `withdraw` take the lock themselves, as the
    functions the harness calls, and their command lines ask GitHub nothing, a token
    included, before the lock is theirs (F1). The label is the one file a call may write
    in the git directory besides markers and holds; the harness reads nothing from it.
  A request's two trees are what **that clone's own git** would have shown the reviewer at
  that moment: the tree of the merge base of the work and the clone's own
  `refs/remotes/origin/<default>` for a full review; git's merge of the two parents as
  that clone computes it for an integration review. That is where a clone that is behind,
  shallow or configured differently puts a wrong tree into an honest-looking receipt, and
  the harness must reproduce it (by running 1.22.1's `review-start`/`review-end` in the
  clone, or by computing the same trees in the clone itself). One form 1.22.1 cannot
  write and the design adds: a delta whose `base` is the tree of a commit instead of a
  predecessor's tree (`predecessor` null).

## 3. What a generated file is

**Mode 1 (required): one-token files.** Every file holds exactly one line, a token unique
in the world. A change is then a whole-file event: a path gets a token, loses it, or gets
another. Two changes to one path on two sides of a merge always conflict, so git's clean
merge takes every path whole from one side, and "this landed change was shown" is decided
per path by equality of blob ids, with no reading of text. A conflicted file in git's own
result is one blob that holds both tokens between markers; the generator knows which two.

**What mode 1 does not reach:** git's clean merge of two changes inside one file. The rule
takes that from git, and with one-token files it never happens.

**Mode 2 (only if it can be exact): slot files.** A file of N slots, each one token on its
own line, separated by enough fixed lines that changes to different slots merge cleanly
and changes to one slot conflict. The unit of "a change" becomes (path, slot). If the
oracle cannot be made exact for it (for instance for marker regions that span slots),
leave mode 2 out and say so in `ORACLE.md`; do not approximate.

## 4. What the harness hands the rule, and what it answers

```python
# the rule: tdd-workflow/scripts/verify_verdict.py
def covers(clone: str, commit: str, base: str, *, machine: str | None = None) -> dict
def publish(clone: str, commit: str, server, *, machine: str | None = None) -> dict
def withdraw(clone: str, commit: str, reason: str, server, *, machine: str | None = None) -> dict
```

The rule takes no mutation: it has no switch and no argument for one. A mutation (§6) is
applied by the harness, from outside, to a temporary copy of the rule's file.

`machine` is the label of the machine the call runs on. The harness always passes it.
`None` is the product's case: the rule reads the identifier from the machine itself
(`/etc/machine-id`, or the hardware's identifier on macOS), never from the environment.

`clone` is the path of a checkout (or bare clone); `commit` a full commit id; `base` the
commit the server named as merge base. `covers` is the judgement alone and calls no
server. All three compute as the design's §4 says and write nothing into the clone except
`withdraw`'s marker files.

`server` is an object the harness supplies. Each method is one answer of GitHub's; any of
them may raise `Unread` (the request failed), and the world may change between two calls.
Only `compare` and `post_status` raise `NotFound`; a list that cannot be read (a 404 on
`statuses` included) raises `Unread`, as the product's port does.

| Method | Answers | Models |
|---|---|---|
| `default_branch() -> str` | the branch's name | `GET /repos/R` |
| `full_name() -> str` | the repository as GitHub names it, `owner/name` (after a rename, the new name); the `<R>` of every `target_url` | `GET /repos/R`, the same answer |
| `compare(branch: str, head: str) -> {"merge_base": sha, "ahead_by": int}`; raises `NotFound` when R lacks `head` | a merge base of the branch's tip and `head`, and the number of commits `head` has that the tip lacks | `GET /repos/R/compare/<branch>...<head>` |
| `pulls(commit: str) -> [{"number", "state": "open"\|"closed", "head": sha, "head_in_repo": bool, "base": str}]` | every pull request that contains the commit, as head or not | `GET /repos/R/commits/<sha>/pulls` |
| `branch_heads(commit: str) -> [branch names]` | the branches of R whose head is the commit; empty for a commit that lives only in a fork | `GET /repos/R/commits/<sha>/branches-where-head` |
| `statuses(commit: str) -> [{"context", "state", "description", "target_url", "creator"}]` | newest first; `target_url` may be `None`; `state` is `success`, `failure` or `pending` | `GET /repos/R/commits/<sha>/statuses` |
| `post_status(commit: str, state: str, description: str, target_url: str \| None = None) -> None`; raises `NotFound` when R lacks `commit` | records a `verify/verdict` status as `identity()`; `state` is `success`, `failure` or `pending` (a hold or the recovery below posts `pending`) | `POST /repos/R/statuses/<sha>` |
| `rules(branch: str) -> [{"type", "ruleset_id", "parameters"}]` | the rules active on the branch, from every ruleset | `GET /repos/R/rules/branches/<branch>` |
| `ruleset(ruleset_id: int) -> {"bypass_actors": [{"actor_id", "actor_type", "bypass_mode"}]}`, the key absent when the token may not see it | one ruleset | `GET /repos/R/rulesets/<id>` |
| `open_heads() -> [{"number", "head": sha, "commit": sha, "verdict": "success"\|"failure"\|"pending"\|None, "target_url": str\|None}]` | the open pull requests; `commit` is the commit whose newest `verify/verdict` `verdict` is, and `target_url` that status's URL. It is the head when S10 holds; when it is another commit of the pull request, the rule reads the head's own `statuses` and never takes the head as "not green". A green head is judged at the base named by the newest `success` on it that names one (section 1, *Withdrawn*, "Afterwards"): its `target_url` when that names a base under the head, otherwise the head's `statuses` are read | one GraphQL query |
| `identity() -> str` | who this caller posts as | the token's owner |

`post_status` has a third way to fail: `Refused`, the server answered and recorded
nothing (a token without the permission, the 1,000-status limit, a redirect it does not
follow for a POST). The rule must then say that nothing was written. A refused POST does
not count for `posted` (which reads: a POST of this call was recorded or may have been).
Where the refused POST is the `success` of `publish` or the first `failure` of
`withdraw`, the outcome is `unread` with the server's reason, never `unconfirmed`. Where
it is a `failure` being put back over a `success` (by either command), the `success` is
still the newest and the outcome is `unconfirmed`, with the server's reason.
`Unread` at a POST stays what it was: no answer, recorded or not, the rule cannot know.
A refusal ends nothing else in the call: the rule names the refused commit and goes on
with its other posts and its readback. A refusal has one of two scopes, and the model
draws both: every later POST of that caller in the call (a token without the permission),
or only POSTs on that one commit (GitHub's 1,000-status limit).
The cut-off class cuts a POST three ways: recorded and the answer lost, not recorded and
no answer, refused. After a refusal the same command run again is refused again, so for
that way the property is the report's, not the end state's.
`NotFound`, `Unread` and `Refused` are exception classes the harness defines in `harness/server.py`;
the rule imports nothing from the harness and catches them by class name
(`type(e).__name__`).

Answers:

```python
covers   -> {"covered": bool, "how": "reviewed" | "clean merge of main" | "reviewed integration" |
                    "same change reviewed" | None,
             "receipts": [ids the judgement used], "reason": str, "holds": [...]}
publish  -> {"outcome": "published" | "ungoverned" | "refused" | "withdrawn" | "held" | "pending" | "unconfirmed"
                        | "unread" | "busy",
             "posted": bool,            # a POST was sent in this call
             "base": sha | None,        # the base its success names (published), else None
             "bypass": "read" | "unread" | None,  # whether the bypass list was read; None before that read
             "how": ..., "receipts": [...], "reason": str, "holds": [...]}
withdraw -> {"outcome": "withdrawn" | "incomplete" | "unconfirmed" | "refused" | "unread" | "busy",
             "marked": [receipt ids], "failed": [commits given failure, the named one first],
             "pending": [heads given pending for a hold or missing evidence],
             "kept": [green heads still covered], "not_judged": [green heads not judged here],
             "republish": [open heads whose newest is pending and that this clone covers],  # a whole call
             "released": [open heads whose hold's pending this whole call replaced: publish them where they were published],
             "pointers": {head: the description of its newest verify/verdict, verbatim},
             "reason": str, "holds": [...]}
# every answer: "holds" lists the clone's standing holds when the call ends, oldest first,
# each {"commit": sha, "reason": str, "reviews": [ids], "cure": str}; [] when none stands;
# and "unanswered" lists each question the call could not answer, with its cure, whatever
# the outcome (section 1, *An answer keeps its stop*); [] when none
```

`pending` (exit 8), from `publish`, is *Cannot tell is `pending`* (section 1): the
commit's newest was a `success` the gate can take, a mark or a hold stands in the clone,
and the clone cannot tell (no way walked whole with nothing marked or held, and the
rest not walkable), so a `pending` was put over that `success`
(or one read back already stood). Where a hold stands, the commit's cover may need a
review it lists: the clone cannot tell without it. The `pending` is then the oldest
standing hold's (`held`, below), whose cure, the withdrawal run again whole, lets the
next whole call judge the head; where only marks stand, its description
is `Review evidence missing after withdrawal. Fetch the history and publish again.` Where
no `success` the gate can take was the newest, the same clone answers `refused`, posts
nothing, and names the fetch. A `withdraw` puts the same `pending` on an open head it
judges and cannot tell, lists it in `pending` with the cure, and the named
withdrawal may still be whole. A `failure` is posted only on the named commit and on a
head whose claim is shown false: covered without the reviews this clone has marked and
not covered with them. A `failure` already among a head's statuses as the call read them
is final there (*Final*) and is put back over a later `success` or `pending`.
`busy`: another command holds the clone's lock (*One call at a time*); nothing was read
from the server, posted or written. It answers at once, never waiting, and `reason` names
the holder (its pid, its command, since when) and says to run the same command again when
that one has ended.

`held` (section 1, *Held*) means the commit's cover needs a
review a standing hold lists and is not covered without it; where a `success` was the
newest, a `pending` was put over it. `withdrawn` comes before it where both hold. A hold's
`cure` is exactly ``fetch the history (`origin-commit.py --commit <commit>`, which moves no
ref, or git fetch --unshallow origin in a shallow clone), then run withdraw <commit> again and
publish again each head it lists``, with
the hold's full commit id. The `pending` a hold posts has the description
`withdrawal of <c12> incomplete: fetch the history, run withdraw <c12> again, then
publish`, `<c12>` the first 12 hex digits of the hold's commit (103 characters), and the
`target_url` `https://github.com/<owner>/<repo>/commit/<commit>#verify-hold-<place>`, the
hold's full commit id and `<place>` the first 16 hex digits of the SHA-256 of the hold's
`id`, its `origin`'s machine label and its `origin`'s `git_dir`, one per line, as bytes
(the path as the file system's bytes, `os.fsencode`: a path that is not UTF-8 is a
path; the routes read of `a7ca8af`, row 19, where the encoding raised after the hold was
written and before its `pending`), read from the hold file, so every `pending` of one
hold carries one link wherever it was posted: the one thing that
says which clone's hold put it, since two clones may each hold the same commit and post
as one identity, and a copy of a clone carries its hold file with the same `id` (the
reads of `77dceb4`, finding 1, and of `3677fe0`, finding 1). Only a call at the hold's
origin takes it as its own (*Held* (iii)): a copy of the clone at another path or on
another machine carries the hold with the original's origin and stops, as a receipt made
elsewhere is not this clone's. A hold without a valid `id` or a full origin has no
`<place>` and posts its `pending` with no `target_url` (*Limits of the hold*, (L7)). Its readback is a `failure`'s: the newest must be `pending` or `failure`, else it posts
again, three posts at most, then `unconfirmed`.
`published`: the status is confirmed on the server, and it names the base of the call.
`ungoverned`: R is not governed, no `success` was posted, and `reason` says what was read
(no queue, or which actor may bypass always). A correction can post failure or pending
on a prior success.
`refused`: no POST was sent.
`withdrawn` means a `failure` stands on the commit or its
coverage needs a review withdrawn in this clone (section 1, *Withdrawn* (c)); where a
`success` was the newest, a `failure` was put back over it. `unconfirmed`: a POST was sent and not
confirmed. `unread`: a request failed before any write.

For `withdraw`: `withdrawn` means `failure` was read back as the newest `verify/verdict`
on every commit in `failed`; `marked` names every receipt this commit's withdrawal marks,
computed as if no review were marked, those whose markers were written before included
(by an earlier run of the same withdrawal or by another commit's), so a call run again,
or after other withdrawals, answers as one uncut call does; it may be empty (the commit has no receipt of its own
in this clone, and `reason` says where its review is or which commit it rests on).
`incomplete`: the call stopped (section 1, *Held*); `marked` names what it judged,
`pending` the heads a hold held up, and `holds` its hold. It comes after `unread` and
`unconfirmed` where those hold, and before `withdrawn`. `republish`, in a whole call (*Held*
(iii)): the open heads whose newest is `pending` and that this clone covers, to publish
again.
`unconfirmed`: the readback showed a `success` as the newest status on one of them after
the call had posted `failure` (or `pending`) on it three times. `refused`: R does not hold the commit, and nothing was written, no mark
either. `unread`: a request failed; `failed` and `marked` say what was written before it.

The description `publish` posts is `<how>; review <root id>; <reader> @ <machine>:<git_dir>`
(`<reader>` is the receipt's reader name without its last part): it ends with where it
was published from (the product prints the host's name where the suite has the machine's
label). GitHub keeps 140 characters. When the whole is longer, the place gives way first
and the reader's name second, and the place is never lost: `<git_dir>` is cut from the
left and shown as `...<tail>`, the tail no shorter than 24 characters (or the whole path
when it is shorter than that); when that is still too long, the reader's name is cut from
the right and shown as `<start>...`. So a description is at most 140 characters, holds
` @ <machine>:`, and after it either `<git_dir>` whole or `...` and a tail of it of at
least 24 characters. (A machine label so long that this cannot fit is outside the claim;
the generator's labels are short.) It is a pointer for a reader and `withdraw` copies it
into `pointers` for the heads it does not judge. A failed pointer request leaves
that key out, reports the description as unread and does not skip other requests.
An answered empty value means no description. Neither function may decide anything
from a description.

## 5. The server's answers, each a named assumption

| # | Assumption | Seen at GitHub |
|---|---|---|
| S1 | The default branch moves only forward. Ordinarily by a squash: one new commit whose only parent is the tip and whose tree is git's merge of the tip and a pull request's head. | all 1,783 landings of 30 days |
| S2 | `compare` gives the merge base R's own git computes and an exact `ahead_by` (the model counts it as the difference of two whole walks, never with git's limited walk, which stops by commit date; some worlds draw a commit dated after its descendants). | two landed heads, one 259 commits ahead |
| S3 | With several merge bases `compare` names one of them; which is not known. The model picks one by seed. | observed, read-only: one criss-cross pair; GitHub named one base and its `ahead_by` (2) differed from the local count from that base (3) |
| S4 | `compare` answers `NotFound` for a commit R does not hold. | observed |
| S5 | `pulls` lists every pull request that contains the commit, merged and closed ones too. | observed |
| S6 | For a commit that is only the head of a fork's pull request, `compare` answers, `pulls` is empty and `branch_heads` is empty. | observed, read-only: three open fork PRs of a public repository (their compare answered 200, no PR and no branch listed), against five of its own PRs, which were listed |
| S7 | The newest status of a context is the one that counts; a status can be posted by anyone with access. | documented |
| S8 | A status posted on a commit R does not hold is refused (`NotFound`), and nothing is recorded. | observed: HTTP 422 "No commit found for SHA", under a context of its own |
| S9 | `open_heads` shows a status on a head once the POST that recorded it has answered. | documented as read-after-write for a repository's own statuses; not observed under load |
| S10 | The commit `open_heads` reads a pull request's status from is that pull request's head. | observed on a pull request of 259 commits (the last listed commit is the head); the rule compares the two ids and reads a head's statuses itself when they differ |

One move the model also has, rare and not a squash: the default branch takes a merge
commit whose second parent is a branch (the admin's bypass through a pull request;
Endoxia's /hotfix merges back this way). It can move a head's merge base without the
head moving. A `success` names the base it was judged at, so it stays true, and the gate
admits a landing only at that base (section 1, *Gate*). Everything the rule does after
the move is judged as in any world; several merge bases (S3) arise only after such a
move, and both the rule's handling of them and the gate's are held there. A direct push
to the default branch is not in the model: a governed repository refuses it (design §3),
and the rule reads whether R is governed.

A pull request's branch may also move between two requests of a call (its author pushes).
*Published where* is judged at the rule's last `branch_heads` read before its POST, and
that read must come after its `compare`.

## 6. Mutations: the earlier forms of the rule

Each name below is an earlier form of the rule (`chain-by-pointer` and
`adjacent-without-continuing`: a form the rule must never take). The harness holds each as
a named list of exact text replacements, applies it to a temporary copy of the rule's file
and loads that copy in the rule's place; a replacement whose old text is not found exactly
once makes that mutation red by its name. The harness must find a seed or fixed case that
turns each one red and is green on the rule as it is, and the red must be the property
the mutation breaks: each pinned world names the property its red must come from, and a
red for another reason does not count. The table is the list: a name here that the
harness lacks, or one the harness holds that is not here, is red. In the rule a pointer to the continued review only selects
which delta answers a NEEDS_FIX; whether two links join is decided by their trees.

| Name | The earlier form |
|---|---|
| `finding-on-its-step` | A NEEDS_FIX closes only the diff it was shown itself: that of a delta closes the last step of a change and not the change, so a fresh full READY covers it. (The first form of 1.31.0, its delta read, finding 1.) |
| `finding-ignored` | A READY review covers its change whatever a later review of the same change found: a NEEDS_FIX that no review re-read closes nothing. (The rule until 1.31.0.) |
| `tree-binds` | 1.22.1's rule: a commit is covered when a READY receipt whose chain of predecessors reaches a full review has its tree, or it is git's clean merge of main onto such a commit, or a READY integration review names it. No base is compared. |
| `tracking-ref-base` | The base is taken from the clone's `refs/remotes/origin/<default>` instead of from `compare`. |
| `merge-in-clone` | Git's merge of two parents is computed in the clone, by the clone's own git, with its configuration and its `shallow` file. |
| `integration-in-chain` | An integration review may be a link of a read chain: a delta that follows one continues the chain of the review before it. |
| `rule3-no-base` | An integration receipt is accepted for a merge when it names that merge commit and its parents; the tree its diff started from is not compared. |
| `withdraw-by-ancestry` | `withdraw` gives `failure` to the open heads that contain the named commit, and to no others. |
| `withdraw-by-description` | `withdraw` gives `failure` to the open heads whose status description names the withdrawn review's id, and to no others. |
| `chain-by-pointer` | Two links of a read chain are joined when the later one names the earlier as the review it continued; that the later starts from the tree the earlier ended on is not checked. |
| `adjacent-without-continuing` | A link that ended NEEDS_FIX may be followed by any READY review that starts from the tree it ended on, whether or not that review continued it. |
| `receipt-believed-anywhere` | A receipt is read wherever its files lie; the place it states is not compared with the clone and machine the call runs in. (The rule as it stood at the first run: seeds 23, 62, 101, 140, 179, 218, 257 and 296 were red under it and must be red under this mutation.) |
| `withdraw-needs-receipt` | `withdraw` refuses a commit for which this clone holds no covering receipt, and posts nothing. |
| `withdraw-own-receipts` | `withdraw` marks only the receipts of the named commit's own tree (the read chain that ends on it, the integration receipt that names it); the reviews of commits under it are not marked. (The rule as it stood at the second run: seeds 304, 315, 326, 337, 348, 359 and 370 were red under it.) |
| `withdraw-reads-back-once` | `withdraw` reads back once after its posts and answers `unconfirmed` when the newest is not `failure`; it does not post again. (Second run: seeds 307, 318, 329, 340, 351, 362 and 373.) |
| `fork-by-pr-list` | `publish` recognises a fork's head only by the head repository of the pull requests listed for the commit, and does not ask whether the commit is the head of a branch of R. (Step 1 as first built.) |
| `withdraw-this-run-only` | `withdraw` compares the open heads only against the marks it wrote in this call, and skips that step when it wrote none. (Step 1 as first built.) |
| `publish-newest-only` | `publish` looks only at the newest `verify/verdict` of a commit, before its post and after it: a `failure` under a newer `success` is not seen. |
| `publish-leaves-overwritten` | Wherever `publish` finds a `failure` under a newer `success` (its refusals, step 4, its correction, step 6) it answers `withdrawn` and posts nothing: the `success` stays the newest. (The rule as it stood until the cut-off class was specified: a `publish` cut off between its post and its second read, run again, left a withdrawn head green.) |
| `reread-as-delta` | A review that continues a NEEDS_FIX joins the chain only when it starts from the tree that review ended on; a re-read, which shows the same diff again, joins only where the NEEDS_FIX was the chain's first link. (Step 1 at `39c321d`: the course full NEEDS_FIX, delta NEEDS_FIX, re-read READY was refused.) |
| `reread-any-trees` | A review that continues a NEEDS_FIX and ends READY settles it whatever diff it was shown: the equality of its two trees with that review's is not checked. (A form the rule must never take.) |
| `reread-closes-course` | A READY re-read at the end of a course makes the course READY: whether each earlier NEEDS_FIX was continued is not checked once the last one is settled. (A form the rule must never take.) |
| `reread-drops-the-rejected` | The `receipts` of a judgement name the re-read and not the NEEDS_FIX review it settled. (A form the rule must never take: a `withdraw` would then leave that review unmarked, and the answer would hide that a finding was rejected.) |
| `refused-post-unconfirmed` | A POST the server refuses is reported like one that got no answer: `posted` true, `unconfirmed`. (Step 1 at `39c321d`.) |
| `reread-outlives-its-link` | A re-read's place is read over the receipts that are not withdrawn: when the review it settled is marked and the re-read is not, the re-read covers by itself wherever it starts from the chain's first tree. (Step 1 at `12926df`, the delta read's D1: a head published on a NEEDS_FIX review and its re-read stayed green after a delta that continued the same review was withdrawn.) |
| `cure-reviews-head` | The review a refusal names carries no commit: for a commit that is not the checkout's HEAD it names a review of HEAD. (Step 1 at `12926df`, the delta read's D2: `publish <SHA>` of a pull request's head that was fetched and not checked out.) |
| `withdraw-undermarks` | `withdraw` leaves unmarked a READY review that another review of the commit's coverage continues. (A form the rule must never take; the suite read at `12926df`, F2, planted it and it passed every world then.) |
| `here-leaves-success` | `publish` on a head whose own `success` stands and whose claim it cannot show answers its correction's outcome (`withdrawn`, `held` or `pending`) without putting the correction over the `success`. (Suite read F12: no world reached that branch.) |
| `here-answers-unread` | The same head: `publish` answers `unread` and leaves the `success`. (Suite read F12.) |
| `complete-answered-unread` | `publish` answers `unread` and posts nothing on a head it judged covered, with no request failed. (Suite read F1.) |
| `complete-answered-withdrawn` | The same, answering `withdrawn`. (Suite read F1.) |
| `publish-over-newest-failure` | `publish`, finding a `failure` as the newest, posts `success`, reads back, and puts the `failure` back. (Suite read F10; the oracle of the first three runs held it.) |
| `several-bases-unchecked` | `publish` does not compare its own count with `ahead_by`, so a head with several merge bases is judged from whichever one the server names. (Suite read F5.) |
| `context-blind` | The newest `verify/verdict` is read as the newest status of any context. (Suite read F4: the model posted no other context.) |
| `default-branch-main` | The base is asked of `main` whatever the default branch is called. (Suite read F4: the model's default branch was always `main`.) |
| `success-names-no-base` | `publish` posts its `success` without a `target_url`. (Step 1 at `f98686f`: the seeds reported apart, the orchestrator's ruling of 2026-12-14.) |
| `names-main-tip` | The `target_url` names the default branch's tip instead of the merge base. |
| `published-at-any-base` | A `success` of the identity in use counts as already published whatever base it names. |
| `ungoverned-posts` | `publish` posts on a repository whose default branch has no `merge_queue` rule. |
| `bypass-always-ignored` | `publish` reads a ruleset whose bypass list lets an actor bypass always as governed. |
| `cure-continues-a-settled-link` | The cure counts a NEEDS_FIX as open unless a READY review continues it, so after a course F (NEEDS_FIX), D1 (NEEDS_FIX), D2 (READY) it names a delta continuing F. (Step 1 at `f98686f`, the read of the fixes, R1.) |
| `cure-commit-off-head-only` | The cure names `--commit` only for a commit that is not the checkout's HEAD, so with an uncommitted or untracked file the named review reads the working tree. (R2.) |
| `cure-off-branch-head` | A cure is named for a commit that is no branch's head, which no review makes publishable. (R3.) |
| `withdraw-counts-other-marks` | What a withdrawal marks is computed with other commits' marks counted, so `withdraw A` then `withdraw B` leaves unmarked a delta that `withdraw B` alone marks. (R4.) |
| `withdraw-overmarks` | `withdraw` marks every receipt of the place. (The read of the fixes, S1, planted it and it passed every world.) |
| `withdraw-overfails` | `withdraw` fails every green open head that its marks would leave covered or not. (S1, planted.) |
| `withdraw-at-current-base-only` | `withdraw` judges the commit only at the base GitHub names now, never at a base a `success` on it names. (The read of `6292351`, F1: after a merge back moved the commit's merge base it marked nothing, and a second head on the same review landed.) |
| `open-head-foreign-base-unjudged` | `withdraw` leaves unjudged a green open head whose newest `success` names a base that is not under it, instead of judging it at the base R names now as a `success` that names none. (The suite writer at `efc8ff3`: the page and the rule read such a URL two ways.) |
| `withdraw-at-named-bases-only` | `withdraw` judges the commit only at the bases its `success`es name, never at the base GitHub names now. (The read of `2ad6d9e`, F2: with H sent and not published, after a merge back, the delta from the new base stayed unmarked and a second head landed on it.) |
| `withdraw-newest-success-only` | `withdraw` reads only the commit's newest `success` for the bases to judge at. (The read of `2ad6d9e`, F4: a newer `success` without a URL hid the one that named the old base.) |
| `open-head-newest-success-only` | `withdraw` judges a green open head at the base its newest `success` names, and at the base GitHub names now when that one names none, passing over no `success`. (The read of `2ad6d9e`, F5: the rule at `817e070`.) |
| `readback-keeps-a-landed-success` | `withdraw`'s readback judges a `success` that lands over its `failure` on an open head and lets it stand where the head does not rest on what the call took. (The rule at `99b3f0c`; the read of `dd87f70`, F3 and F4.) |
| `withdraw-one-integration-review` | `withdraw` marks only the integration review `covers` used of a merge reviewed twice. (The builder's probe at `8803365`: the other published the same merge again.) |
| `withdraw-keeps-one-of-two` | Of two ways through a commit under the named one, `withdraw` takes one. (`withdraw-takes-decision.md`: the rule at `01973fa` kept one review of A reviewed twice, which one by the receipt ids.) |
| `ways-by-pointer` | A link of a way follows only the review it names, never a review whose tree it starts from. (The read of `01973fa`, R1 and S1.) |
| `ways-first-chain-only` | `withdraw` collects one read chain per pair of trees. (`withdraw-takes-decision.md`: twins under a delta from a commit above the base.) |
| `ways-first-rule-only` | Where rule 1a holds, `withdraw` does not collect the ways of rules 1b, 2 and 3. (`withdraw-takes-decision.md`.) |
| `ways-through-uncovered` | A chain from a commit that is not covered counts as a way. (The read of `01973fa`, its first doubt: it over-takes.) |
| `withdraw-until-uncovered` | `withdraw` takes the first way `covers` finds, then the next, until the commit is not covered at that base, and no other way: the rule at `01973fa` without its courses. (The read of `dd87f70`, F2: a twin delta continuing the same review stayed unmarked and later covered the same tree again.) |
| `no-chain-from-merge` | `covers`' rule 1b does not start a chain at an ancestor that is a merge commit, so a head whose only way on is the cure's delta from a merge of the default branch is refused. (The read of `dd87f70`, S2: refused as `delta-across-merge` where a stray course across the merge was also present.) |
| `open-head-oldest-named-base` | `withdraw` judges a green open head at the oldest `success` on it that names a base. (The read of `bfca75d`, S5: no world gave an open head two `success`es naming two bases.) |
| `shortcut-before-governance` | `publish` answers `published` from an earlier `success` that names this base before it reads the rules, so a head published while the repository was governed stays `published` after the queue is taken off. (The read of `6292351`, F5: no world changed governance between two publishes.) |
| `date-limited-walk` | The rule counts and lists the commits between the base and the head with git's limited walk `B..H`, which stops by commit date. (The builder, 2026-12-14: on a history with a commit dated after its descendants it counted 14 for 12 and refused a head with one merge base.) |
| `depth-by-route` | The bound of rules 2 and 3 is counted along the route by which `covers` came to a commit, while its answer is remembered per commit. (`stopped-withdrawal-decision.md`, `dp-two-routes`: `withdraw F` left 64 reviews that `covers(F)` can use, and `publish C` succeeded on them; the rule at `ce4f598`.) |
| `depth-flag-kept` | As `depth-by-route`, with the route's depth flag kept on a covered answer. (`dp-shallow-first`: `withdraw F` marked none of the 68 reviews `publish F` named.) |
| `stop-says-only` | A stopped `withdraw` writes a note of where it stopped and no hold. (The rule at `ce4f598`: after the history came back, `publish` of H's tree again succeeded on reviews the whole call takes.) |
| `stop-answers-withdrawn` | A `withdraw` that judged nothing answers `withdrawn`. (`mo-nothing-judged`, with one commit date.) |
| `unanswered-reads-as-no` | A failed ancestry check reads as "not an ancestor". (`mo-nothing-judged`: the base H's `success` names was left out as not under H.) |
| `hold-after-marks` | The hold is written after the marks. (`mo-cut`.) |
| `hold-released-early` | A whole call removes the hold before its marks. (`mo-cut`.) |
| `hold-released-by-any` | A stopped rerun, or another commit's whole withdrawal, removes the hold. (`mo-shallow-then-whole`, stopped twice.) |
| `hold-on-the-judged-part` | The hold lists only the reviews that end on the commit's tree. (`mo-shallow-then-whole`: `publish W2` succeeded on `full(W)`.) |
| `held-heads-kept` | A stopped call gives no `pending` to the heads it cannot tell while its hold stands: they are kept. (`mo-sibling-taken`; red for Cannot tell.) |
| `held-heads-failed` | A stopped call gives `failure` where Cannot tell gives the oldest hold's `pending`. (`mo-sibling-released`: the head could never be published again.) |
| `unread-writes-no-hold` | A `withdraw` whose server read of its bases fails after its first post writes no hold. (`mo-server-cut`: a `publish` before the rerun succeeded on a review the whole call takes.) |
| `tree-by-its-id` | The tree a commit names is read as held whether or not this clone holds it. (`partial`, the `--filter=tree:0` reader: `publish` refused naming a full review that clone cannot make; the builder's work of 12-16, seed 31.) |
| `stop-names-a-review` | A refusal on a judgement that stopped names the review the cure finds, as an answered "no" does. (`partial`, the same refusal.) |
| `whole-fails-by-first-way` | A whole withdrawal fails a head another commit's hold holds up, where the first way `covers` finds, as if nothing were marked, needs a marked review. (`mo-shallow-then-whole-dated`: `withdraw X` failed G, which H's hold holds up.) |
| `judged-nothing-here-withdrawn` | A `withdraw` that judged nothing of a commit this clone holds answers `withdrawn`. (`mo-shallow-then-whole-one-date`.) |
| `publish-past-server-hold` | `publish` passes over a hold whose questions were all the server's. (`mo-server-cut`: `publish A2` before the rerun.) |
| `cannot-tell-fails` | A claim covered as if nothing were marked, whose judgement with the marks git did not answer, is read as false and gets a `failure` where *Cannot tell is `pending`* gives `pending`. (`alternative-before`, `alternative-held`: a clone's loose object taken out.) |
| `no-lock` | `publish` and `withdraw` take no lock: a second command in the clone runs beside the first. (`withdraw-inside-publish`, `publish-inside-withdraw`, `withdraw-inside-republish`, `rd4-second-withdraw-stale`, `mo-race`: a withdrawn head stays green.) |
| `lock-per-worktree` | The lock lies in the git directory of the worktree a call runs in, not in the common one: a call in a linked worktree runs beside one in the clone. (The same-clone between worlds, whose second session works in a linked worktree.) |
| `lock-posix-record` | The lock is a POSIX record lock (`lockf`) on the label file `verify-verdict.lock`: a second call of the same process gets through, and the first call's lock goes when the second closes its descriptor. (`withdraw-inside-publish`, `withdraw-inside-publish-unlabelled`, `publish-inside-withdraw`, `withdraw-inside-republish`, `rd4-second-withdraw-stale`, `mo-race`.) |
| `busy-posts` | A `withdraw` that finds the clone busy posts its `failure` before it answers `busy`. |
| `cannot-tell-publishes` | A claim covered as if nothing were marked, whose judgement with the marks git did not answer, is read as shown: `publish` posts its `success`, `withdraw` keeps the head. (`alternative-before`, `alternative-held`.) |
| `stop-dropped` | An answer other than `unread` names none of the questions the call left unanswered. (Finding 8; `alternative-before`: the `pending` of a claim that cannot be told names no question.) |
| `readback-leaves-failure` | `publish`'s step 6, finding a `failure` among H's statuses after its POST (another clone's withdrawal between step 4's read and the POST), answers `unconfirmed` and puts nothing back. (`withdraw-inside-publish-across`, `cut-publish-full`, seed 377.) |
| `lock-on-label` | The lock is `flock` on the label file `verify-verdict.lock`, not on the common git directory (the rule at `0378cc0`): removed while a call holds it, the label lets a second call create a new one, lock it and run beside the first. (`withdraw-inside-publish-unlabelled`: the label removed while `publish` holds the lock; the inner `withdraw` must answer `busy`.) |
| `covered-with-marks-false` | Where the walk with the marks covers the commit and no held review is on its way, the claim is not `shown`: it goes on as if that walk had found none, to `false` where a way covers it as if unmarked (the rule at `0378cc0`). Reached only where git answers the evaluations of one call differently: the class of worlds that change the clone's objects inside a call, at the git-process boundary (`bounded.run`). (`objects-git-back`: a blob the clone lacked comes back between two `git merge-tree` runs of `withdraw X`, which fails G. The request hook (`objects-request-back`) cannot reach it: `_judge_claim` makes no request between its evaluations.) |
| `released-kept-hold-pending` | A whole `withdraw` that ends its own hold leaves that hold's `pending` on a head it walked whole and does not cover (Held (iii)): the head is not judged here and is never released. (`hold-released`: Y, held up by H's hold, stays pending after the whole `withdraw H`.) |
| `released-unlisted` | A whole `withdraw` releases the heads its own hold held up and lists none of them in `released`. (`hold-released`.) |
| `released-over-held` | A whole `withdraw` releases a head another standing hold still holds up, instead of giving it that hold's `pending`. (`hold-held-on`: W's hold stands when `withdraw H` ends its own, and X gets the released `pending`.) |
| `released-not-told` | A whole `withdraw` releases a head its own hold held up that the clone cannot tell, instead of giving it the fetch's `pending`: only a head not in the clone gets that. (`hold-ends-untold-parent`: G's parent Q taken out of the clone after the stopped `withdraw U`.) |
| `cure-drops-questions` | A refusal of `publish` names none of the questions git did not answer on its cure's walk. (The unit witness `test_proof_witnesses.CureQuestionWitnessTest`, the builder's world: H, an unreviewed resolution of a conflict merge, one blob of its side taken out; the cure needs git's merge of its parents.) |
| `held-drops-questions` | `held` names none of the questions the walk with the marks and holds did not get answered. (`held-asks`: G, covered by its twin H's full review, which a stopped `withdraw H` holds, and by an integration read after the hold, whose merge needs a blob taken out of the clone.) |
| `released-by-text` | A whole `withdraw` takes the heads whose `pending` its own hold put by the description alone (the rule at `65a2f3b`): with no hold of the commit in this clone, it releases a head another clone's hold of the same commit holds up. (`cross-clone-release`: dev's stopped `withdraw U` puts its hold's `pending` on G; a second clone, which never held U, runs `withdraw U` whole and must leave G alone.) |
| `released-by-commit` | A whole `withdraw` takes as its own the heads whose `pending` names its commit's withdrawal while it ends a hold of that commit in this clone. It matches on the description alone, not on the hold's `id` in the `target_url` (the rule at `77dceb4`). A second clone that holds the same commit then releases a head another clone's hold holds up. (`both-clones-hold`: dev's and B's stopped `withdraw U` each leave a hold of U. B's whole `withdraw U` must leave G alone, whose `pending` names dev's hold's id.) |
| `hold-url-by-file-id` | A hold's `pending` names the hold file's `id` in its `target_url`, not the place from its `id` and `origin` (the rule at `3677fe0`), so the link of every `pending` of the hold is not section 4's. (`copy-clone-hold`: dev's stopped `withdraw U` puts its hold's `pending` on G with a link that names no place.) |
| `hold-ended-off-origin` | Any whole `withdraw` ends the hold of its commit and takes its `pending`s as its own, and a hold's place is computed in the calling clone (the rule at `a7ca8af`). The same directory used under a second machine label believes none of the reviews, marks nothing and ends the hold, and the first label's `publish` then takes a false `success`. (`second-label-hold`, the reader's W4: dev's stopped `withdraw H` holds H2's review. Under a second label, `withdraw H` must stop, `incomplete` with the cure naming dev's origin, and leave the hold standing. Back on the first label, `publish H2` answers `held`.) |

## 7. Running

One entry point, seeds reproducible by number:

```
~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds <from>-<to> [--mutation <name>] [--mode 1|2] [--case <name>]
```

It prints (it writes no file in the tree): seeds run, green, red (each
red seed with the commands that rebuild its world and the oracle's reason), honest worlds
refused (counted, not red), per named shape the number of seeds that contained it, and per
mutation the first seed that turned it red. Every world lives in its own directory under
`/tmp`; nothing is written in any checkout and nothing is sent to GitHub.

Seeds 0-299 build the worlds they built at the first run (2026-12-13): the design pins
seed 23 by its number. Moves added later are reached by seeds from 300 on, and each new
history is also a fixed case by name.

Every time bound in the two workflows is twice the slowest time measured on GitHub for
that job, and its reason line names the measurement and the run.

The range the suite claims is the runner's own: run without `--seeds`, it plans and runs
that range, and the workflow names none, so the workflow cannot run less than the suite
claims. The range and the mutations run in a workflow that reports on every pull
request: its jobs run when a file a world loads or runs changed and are skipped
otherwise, and one last job gives the verdict either way, so that it can be a required
check. A branch of the rule that carries a property of section 1 and that no seed or
fixed case reaches is a gap in the suite, not a pass: the suite writer measures reach
(probes in a copy of the rule, as the suite read at `12926df` did) and names every branch
it leaves unreached.
