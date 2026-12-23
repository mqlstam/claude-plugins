# What a successful review status means in this test

On the bare server, run Git's merge of the default tip and H with no user
configuration. A conflict lands nothing. Otherwise compare the tip and result
by path and blob id. Absence is a value. An empty diff needs no evidence.
Check each publication immediately and each standing success after every
generated squash the gate lets land, and after every merge commit on the default
branch (/hotfix's merge back). Nothing is an expected red.

A landed change needs **both** its old and new value shown at that path.
Use the generator's ordered review labels across clones, never a status
description, the rule's chosen receipts, ancestry of H, or text matching.

* Each changed path in a diff supplies an old-to-new transition. A conflict
  marker blob shows both input tokens. Either can be the starting value for
  the committed resolution. An unrelated edit is an ordinary transition.
  A local merge driver can hide a conflict by showing no change at all.
* READY transitions compose to closure at a shared path and blob regardless of review order.
  Different paths can have different witnesses. An unchanged path imported
  from main supplies no evidence.
* NEEDS_FIX is pending. A review carries those findings only if it names
  that review and either starts at its end tree (a delta) or shows the same
  two trees again (a re-read, decided by the trees alone, never by a label in
  the request). Any other diff carries nothing on, whatever it names. A
  NEEDS_FIX may stand anywhere in a course, a re-read may itself be NEEDS_FIX,
  and each settles only the review it names: one no review continued stays
  pending. A READY continuation settles the final changes, including
  unchanged paths, without approving a superseded intermediate.
* A copied receipt is the same review in both clones. Remove withdrawn IDs
  globally and recompute. A later reviewer still saw their own diff. An
  independent READY review of another diff can still supply the missing evidence.
* An open finding closes its change: no success on a commit with the contents a full or
  delta review of the publishing place ended NEEDS_FIX on, or whose change over its base is,
  blob for blob, the one that review was shown or the one its reviewed commit makes over where
  it left the history of that base, unless
  a READY re-read of that review settled it. No other READY of that change does, made
  before it or after it. (Until 1.31.0 an independent READY did; a commit whose later
  review found a fault then published on the earlier one.) Reviews made in other clones
  do not close it: that clone cannot know them. `Ways.at` judges it, red as `finding`; a
  refusal for it is the kind `open-finding`. What a withdrawal takes is asked of the
  evidence alone (`findings` off).

Immediately after every withdrawal, if the server holds the named commit
and the call could read and write, its newest verify/verdict must be failure.
This applies from every clone, even one that holds no reviews.

Two exceptions require `unconfirmed`. First: on the same commit, the call
must have posted three failures, each superseded by another poster's success
before the next attempt or final readback. The last readback must show
success. Check this from the server's ordered record of posts and reads.
Second: the server refused a failure the call posted after its first POST
(over a success on an open head, or posted again at its readback), so that
success is still the newest; the refused commit is excused, the named one
still owes failure when its own post was recorded. One competing success
still requires newest failure and `withdrawn`. When the server refuses the
call's first POST, on the named commit, nothing was written: the answer is
`unread` and no marker may be written. The open-head check below applies when
the answer is `withdrawn`.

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

**What is refused, and nothing else.** When a refused in-repository head has a
nonempty clean landing with complete evidence under ordinary moves (reviews not
withdrawn and not marked in the publishing clone), the oracle names the refusal's
kinds from the world it built, never from the rule's reason: `copy-review`,
`copy-clone` or `copy-machine` when the evidence needs reviews made at another place
(a git-cloned clone holding copied receipts, a directory copy of a clone, the same
path on another machine label); `receipt-1.22.1` when it needs a receipt written
without a place; `partial`, `shallow` or `object-gone` when the publishing clone is
partial, shallow, or a clone with an object taken out, and lacks an object the judgement
needs (a commit from the merge base R names to the head, a
parent of one, or a tree or blob of any of them, read without fetching); `rebase`,
`soft-reset` or `squash-after-merge` when the generator rebased or squashed the head
after its review. The list is closed
(`oracle.KINDS`). A refusal with none of these kinds is red: a reviewed change made
here that cannot land. Each kind found is counted once per world. Missing server
objects, forks and intentionally mislabelled requests are not judged.
The test checks the generated futures, not every possible future.

## Added for 1.23.0

The server answers `branch_heads` from R's own refs. An open pull request of R
has a branch of R as its head; a fork's pull request has only `refs/pull/<n>/head`,
and `pulls` does not list it (S6). A landed pull request keeps no branch.

**Published where.** Every `success` a `publish` posts must land on a commit that
the call's last `branch_heads` before that POST named the head of some branch of R,
and that read must come after the call's `compare`. A fork's head and a commit under a
moved branch head fail this. Branches move between two requests of a call (an author's
push), so the server notes each `branch_heads` answer and each `compare` as events.

**Final, as amended.** A `publish` that enters with a `failure` hidden under a newer
`success` posts no `success`. It answers `withdrawn` with `failure` newest, or
`unconfirmed` when its one failure post or the read after it failed, or that
read still showed a `success`. An `unread` answer is allowed only before any post.
A publish that raced a withdrawal owes `failure` newest and `withdrawn`, with the
same exception. A publish that was cut off is judged on its rerun, not by the race
rule.

**Withdrawals complete each other.** Marks written by a call that ended `unread`
or `unconfirmed` are pending for that clone and machine. Standing successes may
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

**Withdrawn (c).** After every `publish`, and after both commands of a world in which
one ran between two requests of the other, a head whose newest status is `success`
must not need a review marked in the clone the call went through (its evidence is
complete with the marks restored and incomplete without them), unless the publish
answered `unconfirmed` or was cut off (judged on its rerun).

**Re-reads keep the rejected review.** Where a review named in `covers`' or a
published answer's `receipts` is a re-read of a NEEDS_FIX review (by its trees), that
review is named too; where a `withdraw` marks such a re-read, it marks that review
too when it was made at the same place.

**Answers say what was written.** `marked` holds every receipt this commit's
withdrawal marks, the markers an earlier run of it wrote included, and nothing absent
from disk. `failed` holds every commit given `failure` whose post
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
rebuilds the world once per request with that request failing, and twice more for
a POST: recorded but with its answer lost, and refused. After the cut, the same
command runs again. Every commit's newest verdict, every clone's marks and the answer
class (for `withdraw`, with its `marked`) must match the uncut world, except after a
refusal: the server refuses that caller again on the rerun, so only each call's report
is judged. A `withdraw` that marked k receipts is also killed between its mark writes,
once per prefix: the call is cut at the request after its marks (all written), the
markers after the first j taken off again (j = 1 .. k-1, the order of its `marked`),
then it runs again.

**Refused.** A POST the server refuses records nothing and is no `post` event. It
does not make `posted` true. The success of `publish` or the first failure of
`withdraw` refused: the answer is `unread`. A failure put back over a success
refused: `unconfirmed`, which the Final rule and the second exception of
Withdrawn (a) then excuse. A refused commit is not in `failed`. The
withdrawn-commit rule (a) does not apply when the call's first POST was refused,
as it does not after an `Unread`; after a later refusal it applies to the named
commit. A refusal ends nothing else in the call. Its scope is drawn per refused POST
of the cut-off class: every later POST of that caller in the call (a token without
the permission), or only its POSTs on that commit (the 1,000-status limit), where a
re-post on the named commit at its readback is recorded and the named commit must
end with `failure`.

**Between two requests.** A world of this class names two commands of two sessions
of one person (one token: statuses name the token's owner). Uncut, the waiting
command runs and its requests are counted, then the other runs. The runner rebuilds
the world once per request with the other command run whole just before it, in a
thread of its own so that a rule that serialises the two shows as an error, not a
hang. Nothing is compared with the uncut world; every call is judged as it ends,
with Final, Published where, (a), (b) and (c).

**S10 broken.** With short lists, `open_heads` answers each open pull request's
`commit` as the head's first parent when that is a commit of the pull request, and
`verdict` as that commit's. The open-head check after a withdrawal reads every head's
own newest status, as before. Another caller's post rides the server's one-shot post
hooks: it lands inside the cut call if it got that far, else inside the rerun.
In the completion world, a withdrawal of an unrelated commit replaces the rerun;
the completion rule above judges it instead of the comparison.

**Mutations.** Each earlier form is a list of exact text replacements
(`mutations.py`) applied to a copy of `verify_verdict.py` under `/tmp` and loaded
in the rule's place; the rule has no switch. A replacement whose old text is not
found exactly once makes that mutation red by its name. A mutation is caught only
by a world it turns red while the rule as it is keeps that world green; each has
pinned worlds that must stay so, each naming the property its red must come from. A
pinned world is a fixed case, a seed, or, where the oracle cannot judge the world, a unit
test (`unit:<id>`; see Depth, under the stopped withdrawal).
`run.py --regressions --mutation all` holds them, in the proof workflow's mutations job
beside the seed shards: red when a replacement does not apply exactly once, a mutation
has no pinned world, a mutation is green on one of them or red there only for another
property, or the rule is red on one. A unit test compares section 6's names with the
harness's. The unit run judges the fixed cases, on Linux and macOS.

## Added for the seventh pass (the suite read's F1-F13, the delta read's D1 and D2)

**Every red names its property** (`oracle.PROPERTIES`): claim, ended, withdrawn-a,
withdrawn-b, withdrawn-c, final, cure, published-where, cut-off, what-is-refused,
report, renamed, writes, escaped, and since the eighth pass names-a-base, governed and
gate-never-takes.
Nothing is reported apart: a red is a red (the eighth pass).

**Answers by their meaning.** `unread` holds only when a request of the call failed or
the server refused a POST of it; `unconfirmed` only when a POST of the call is not
confirmed (refused or failed after its first post, or no read after its last post
showed that post). A `failure` `publish` posts, and its `withdrawn`, hold only where a
failure stood already (among the statuses before the call, or another poster's before
this one: *Final*) or where the commit's cover here is shown to need a review withdrawn
in that clone (covered with no review marked and not with what withdrawals took), and
never on a commit the clone cannot walk whole while a mark or a hold stands (*Cannot tell
is `pending`*, below). A publisher cannot justify its own failure. `held` holds where a
standing hold lists a review the cover needs, or may need where the clone cannot walk
the commit whole. Withdrawn (c) excuses a success left standing with `unconfirmed` or
`unread` only when that meaning holds.

**What a withdrawal withdraws** ((b)), from the world: every review of every way the
commit is covered, with each re-read of a NEEDS_FIX among them (since the decision on
what a withdrawal takes; see "One set of ways" below). (b) judges open heads only; an
earlier success a withdrawal took the evidence from is not red at a later publication.
Since the eighth pass (b) is judged both ways; see there.

**Final, at the first read.** A `publish` whose first read shows a `failure` as the
newest `verify/verdict` posts nothing.

**The server, closer to GitHub.** Before a request that names a commit R holds, another
system may post a status of another context (`ci/build`, `ci/lint`), drawn per world;
the default branch's name is drawn per world (`main`, `trunk`, `develop`, `master`,
`release`), for every named world (an unnamed one, as the plugin's other tests build
them, is `main` with no other context); `statuses` of a commit R lacks raises `Unread`; around a refused POST
another caller's post lands as around a recorded one.

**The description, whole.** `<how>; review <root id>; <reader> @ <machine>:<git_dir>`,
at most 140 characters; the reader named is one of the receipts' readers without its
last part; the whole is used when it fits with that reader; else the place gives way
first (`...` and a tail of at least 24 characters, or the whole path when shorter) and
the reader's name only once the place is at its shortest.

**Nothing written into the clone.** Around every call the harness lists every file
under the clone's common git directory with its size, time and mode. Only `withdraw`'s
marker files may appear (those of a `withdraw` that ran inside the call included). A
loose object git computes again is freshened (a new time, same size and mode): that
writes nothing.

**The cure holds.** A refusal of `publish` that names a review names one of the
refused commit (`--commit` it, or it is the checkout's HEAD); one that names none is
one no review cures (R lacks the commit, it is no branch's head, several merge bases,
the clone lacks an object the judgement needs). Each refusal that names a review is
rebuilt once: the steps it names run in that clone, the review is made there as named
(`--full`, `--delta <id>`, a re-read when nothing changed since that link, `--delta
--from <c>`, `--integration`, whose diff is Git's own merge computed in R as
review-start's sandbox computes it, never the clone's configured merge) and ended READY, the server's own refusals and other
callers are switched off, and the same `publish` must publish. Since the eighth pass the
cure is also judged as named; see there. A review records its commit's tree: a refusal
that names one where that clone lacks the tree, and the steps it names do not bring it
(a `--filter=tree:0` clone), is red, never an error of the world (seed 31 on the
builder's work of 12-16).

## Added for the eighth pass (the base a success names; the read of f98686f)

**Names a base.** Every `success` `publish` posts carries a `target_url` naming the merge
base B the server's compare answered in that call; the oracle reads it only through the
rule's own parser, `verdict_base(url, repo, head)`, with the repository's full name
drawn per named world (`o/r`, `EndoxiaBV/claude-plugins`, `acme/widgets`,
`Org-9/repo.name`). A `success` posted that names no base or another base is red, and so
is a `published` answer whose `base` is not B, or whose newest `success` names another.
"Already published" holds only for a `success` naming B: a head published again after
its base moved is posted again or refused, never answered from the older `success`.

**The gate.** The world's squash landing of a head whose newest `verify/verdict` is a
`success` goes through what the merge queue's check would read: `git merge-base --all`
of the tip and the head on R. One base, the one the `success` names: it lands. Several:
it is refused as "several merge bases". One other base, or a `success` naming none:
"base moved", "names no base". A refused landing does not happen; it is counted as a
shape (`gate-<reason>`), never red. The claim after a move is asserted only while the
head and the tip have exactly one merge base and the head's `success` names it; a head
the gate would refuse is not claimed for (`claim-held-by-the-gate`).

**The merge back.** The generator draws no direct push to the default branch: where the
rule governs, none can land. A merge commit on it (the merge back of /hotfix, first
parent the old tip) is drawn as before and judged as any move; the history that showed
a direct move (`movedirect`) is rebuilt on the merge back and keeps its point.

**Governed.** Each world's server answers `rules(branch)` and `ruleset(id)` as GitHub
does, drawn per seed from 491 (seven in eleven governed; one in eleven each: no merge
queue, a queue whose ruleset lets an actor bypass `always`, one that lets an actor bypass
`exempt`, a queue whose bypass list the token may not read); seeds below 491 and the
fixed cases are governed unless a case sets the kind. In every world a ruleset that
holds no merge_queue rule lets a deploy key bypass `always`: only the rulesets that hold
the queue decide, since a direct push must pass them too. In a world that is not governed `publish` posts no `success` and answers
`ungoverned`; a governed world never answers `ungoverned`; a `published` answer says
`bypass: unread` exactly when the bypass list was hidden, `read` otherwise. A
`withdraw` that runs inside an ungoverned `publish` (between two of its requests) and
posts a failure leaves `ungoverned` that publish's final answer: it posted nothing, so
nothing of the withdrawal is its to say.

**(b) both ways.** What one `withdraw` call may mark is computed as if no review were
marked: the set `needed`, from the world (a review marked earlier, here or by an
interrupted call, counts as present). The marks a call writes, and those it answers,
are within `needed`; a `withdrawn` answer marks exactly `needed`. Each commit it fails
other than the named one, when the oracle can judge it (one merge base, no conflict, not
rewritten, nothing lacking), is covered with the earlier withdrawals gone and not
covered with `needed` gone too. An open green head covered without `needed`, and not
named, failed or kept, is red ("left out of kept"). The oracle's withdrawn set after a
`withdrawn` answer is `needed`, never only the reviews made in that call's place.

`needed` is the commit's set as INTERFACE section 1 (b) words it (`World.takes`: every
review of every way, "One set of ways" below). Coverage the oracle tests a failed or kept
head with is the same ways with the marks (`World.covering`).

**No success the gate can never take.** A head with several merge bases never lands
through the gate, so where the clone can tell (its count from the base the server names
differs from `ahead_by`) `publish` must refuse it (or fail a request first), post no
success and name no review, and its refusal says that the head has several merge bases
and that merging the default branch (by its name) into it again is what lands it.
Counted as the shape `several-bases-told`.

**The cure, as named.** A refusal that names a review names it with `--commit <H>`, H the
refused commit; it names none for a commit that is no branch's head (a commit under a
branch head, a fork's head). A `--delta <id>` continuing a NEEDS_FIX is named only when
it is the re-read of an open finding on H's change (followed, it may leave another review to
make: the harness follows each cure in turn until `publish` publishes), or when
the newest NEEDS_FIX on H's line (reviews of this place, not withdrawn, not integration
reviews, whose tree is on the line from the merge base to H) is one no review of the
place continues, and `<id>` is that one.

**Counted exactly** (INTERFACE section 5, S2). The server's `ahead_by` is the number of
commits reachable from the head and not from the base, as the difference of two whole
walks; git's limited walk `B..H` stops by commit date and, where a commit is dated
after its descendants, takes ancestors of B for the head's own. The oracle lists and
counts the same way wherever it compares with the rule (what a clone lacks, a line's
trees, whether the clone can tell several merge bases). The case `date-skew`, and a
quarter of the worlds from 491 (drawn by `skew/<seed>`), put on the default branch a
commit L dated a year after the world's date and then eight commits dated a month
before it (more than git's slop of five), and publish a head that merges a change on
the tip with a change on L: one merge base, complete evidence, and a limited walk that
counts L and everything under it (`date-miscounted`). The drawn worlds run their family
on that history before the skewed head is published.

A clone's own count and what it lacks are read as the rule's sandbox reads them: from
the clone's objects alone, in an empty repository that borrows its object store, so a
shallow file ends no walk and a missing parent fails one. A shallow or partial clone
lacks what the judgement needs when it lacks any commit the head or a merge base reaches
(two whole walks need every one), or a tree or blob of a commit from the merge base to
the head or of a parent of one. A clone that is neither, with an object taken out and
not yet put back (the eleventh block's cut, `mo-missing-blob`), lacks it the same way: a
refusal there that names no review is one no review cures, a withdrawal cannot judge a
head that needs it, and the refusal is of the kind `object-gone`, whether or not a hold
stands (INTERFACE section 1, What is refused, since the design's edit of 12-16; seed
846: `publish` from a worktree of the cut clone refused naming none, the oracle having
asked only partial and shallow clones). The cases `shallow-side` and `shallow-side-whole` read
the skewed shape (dates equal) in a clone whose tracking ref was fetched one deep: cloned
three deep it lacks the run from the tip back to L and its refusal is honest; cloned
whole it holds every object, and `publish` posts.

## Added for the read of 6292351 (F1, F5)

**(b) at every base its success is judged at.** A commit's success is judged at the base
R names now (unless this clone can tell that the commit has several merge bases, where
`publish` judges nothing either) and at each base a `success` on it names (any poster's,
read by the rule's own `verdict_base`; a named base that is not under the commit names
nothing). `needed` is the union over those bases (`World.judged_at`). At each base B,
every review of every way the commit is covered there (`World.covering`, "One set of
ways" below): a full review made at L showed L..H, not what H shows over A after a merge
back moved its base to A, and is on no way at A, while a delta from A's tree is, made
before the merge back or after it. The bases come from the server's statuses on the
commit, never from the rule's marks. (`off_base`, the reviews made before a merge back,
by time, is left only where it was before: the refusal's shape, *What is refused*.)

**Afterwards, at the base a success names.** An open head other than the named commit
is judged at the base named by the newest `success` on it that names one under it (a
`success` that names none, or a base not under the head, is passed over), else at the
base R names now as it lands: `World.judged_open`, read from the statuses as they stood
before the call (`World.before_call`, taken before `ask`), so the call's own `failure`
or another poster's `success` landing during it moves no base. One judgment,
`World.covering` (whether the ways at that base hold with the marks), serves what a
failed head must need, what an open head left out of `kept` keeps and what `kept` holds,
by this place's reviews, as the rule can judge them; and the claim after a withdrawal
(no open head keeps a success that needs a withdrawn review), by every place's: that
claim is the world's. `kept` is owed only when the open heads are asked for: when the clone
holds a mark after the call (the design's section 8); in a clone with none it is empty.

`open_heads` gives each entry the URL of the verdict it lists (`target_url`), as the real
port's GraphQL rollup does, so a green head is judged at its named base with no further
read; a quarter of the named worlds (drawn by `urls/<label>`) list no URL, and the rule
reads the head's statuses (shape `open-heads-without-urls`).

**A base not under the head names none.** One definition serves the withdrawn commit and
the open heads alike: a `success` names a base when the rule's parser accepts its URL and
that base is under the commit. An open head whose newest `success` names a base that is
not under it is judged at the base R names now, as one that names none. The history
`foreign_base`: A on L, reviewed (r) and published; H on A, its delta reviewed after r,
published; another poster's `success` on H, its newest, names X, a commit of the clone
off H's history (a sibling of A on L, sent to R) or an id no clone holds; `withdraw A`
fails H, which rests on r at L. Fixed cases `open-head-foreign-base` and
`open-head-foreign-base-absent`; the generator builds both.

**Moved, then withdrawn.** The history `moved-withdraw`: A on L, H on A, a full review r
of H at L; H published (or not); H2, H's tree committed again on L, published on r (or
not); G, H's tree committed again on A, published on r (or not); main takes A by a merge
back, which moves the merge base of H and G to A; `withdraw H`; H2 is then landed. With
H's success naming L, the withdrawal takes r, so H2 is failed, and G, whose success names
L, is failed too; without it nothing is taken at L, and H2 and G keep r. Fixed cases
`moved-withdraw` (H and H2 published), `moved-withdraw-unpublished` and `open-head-moved`
(the builder's world at 7bae021: H and G published); the generator builds six variants.

**The rules change under a success.** The history `governance_lost`: A published while R
is governed, then the queue taken off (`no-queue`) or an actor allowed to bypass it
(`always`, `exempt`), and A published again: *Governed* asks `ungoverned` and no success.
Fixed cases `probe-governance-lost` (no-queue) and `governance-lost-always`; the
generator builds each kind.

## Added for the read of 2ad6d9e (F1-F9)

**What each case pins.** `delta-moved` and `delta-moved-then-g` (F2): A on L reviewed in
full, H on A as a delta from A's tree, H on R unpublished; a merge back of A; `withdraw H`
takes the delta, and G (H's tree on A) published afterwards answers `withdrawn`.
`older-success` and `older-success-off-history` (F4): the moved world with H and H2
published at L, then another poster's newer `success` on H without a URL, or naming a
base off H's history; the older one still names L, so H2 is failed.
`open-head-moved-no-url` (F6): G's newest `success` names none and is passed over; G is
judged at L. `cut-moved-contest` (F5, the cut-off class) starts with the URL-less success
too, so the first decision depends on the earlier named base before any final
failure can supersede that question. A second such `success` lands once over
the first `failure` the withdrawal posts on G, and the withdrawal is cut and run again;
the rerun judges G at L as the uncut call does. `landed-duplicate` (F7): H lands and is
withdrawn; H2, its tree on L, is judged at L from its statuses before the call.
`several-bases-withdraw` (F9): nothing is judged at the base R names now.
`old-base-named` (F8, accepted in the design's section 14): another poster's `success`
naming an older ancestor widens the withdrawal to the review of landed work and fails K.
The moved worlds without H's success now send H to R (F1), so `withdraw` judges it;
there `kept` is empty, as the clone holds no mark (F3). The last three fixed cases are
not drawn.

## Added for the read of bfca75d (S1-S5, R1)

**Where a course can start (S1).** `rd3-stray-delta` and `rd3-stray-delta-first`: P1 on
L reviewed in full; main moves; M, a clean merge of main into P1; H on M reviewed as a
delta from M's tree and as a delta continuing P1's review across the merge, in either
order; published and withdrawn. P1 is below the base (its merge base with it is L), so
no way starts from the stray delta there and it is not taken. `rd3-delta-across-merge`: the
stray delta is H's only review after P1's; `publish` refuses it, the named kind
`delta-across-merge` (KINDS; `World.across_merge`: a link of a course ending on the
head's tree starts at the tree of a commit between the base and the head that is below
the base), whose cure is a delta from the merge. Since the read of dd87f70 (S2) the kind
excuses a refusal only where the evidence lacks something without those links and the
ones after them in their courses.

**A course taken whole (S2).** `rd3-revert-in-course`: a full review of A, a delta to
A2 that adds a file, a delta to H that takes it out again; H's withdrawal takes all
three.

**Two successes naming two bases (S5).** `rd3-two-named-bases`: G published at L on its
full review, then, after a merge back moved its base to A, reviewed as a delta from A's
tree and published again; H, G's tree on A, published on that delta, is withdrawn. G is
judged at A, the base its newest success names, and failed.

**A success that lands over the readback's failure (R1).** `contest` draws what the
success it lands names: no base, the target's merge base now, or the world's starting
base (by the world's name, apart from its history's draws). `rd3-contest-names-A` and
`rd3-contest-names-L`: the world of `cut-moved-contest` with the colleague's success
naming A, G's merge base now, where r counts for nothing, or L, where G rests on r.
`cut-moved-contest` keeps a success that names no base. (For one round the readback
judged such a success; the read of dd87f70 took that back: see below.)

**The ninth family's repositories (S4).** Its histories about what a success names draw
a governed repository (`governed` or `hidden`), where `publish` posts a success; the
rules changing under a success draw their own rules. Seeds 741-780 are two worlds of
each of twenty variants, each world reaching its history's path.

## Added for the read of dd87f70 (F1-F4, S1-S3)

**The readback posts again whatever a success names (F3, F4).** On every commit the call
gave a `failure`, a `withdraw` that ends `withdrawn` or `unconfirmed` has its last read
there show `failure` or leaves `failure` the newest, but for the two exceptions of (a);
red `withdrawn-a` where it read another poster's `success` and left it standing. Every
commit given a `failure` is in `failed`. `rd4-two-contests` (two colleagues answer two
failures, naming L and A), `rd4-kept-then-publish` (the success lands where G is covered
by a delta at A; then `publish G` puts the failure back) and `rd4-second-withdraw-stale`
(a second session's `withdraw` in a linked worktree inside the first call, then a
colleague's success over G).

**A withdraw inside a withdraw.** `World.calls`: the markers and failures of a `withdraw`
made inside another (another session's, between two of its requests) are its own; the
outer call is judged by what it wrote, and `kept` at what was taken before it and by it.

**The race (F1; INTERFACE, Cut off, then run again).** The server records each read of
the open heads' list. `World.read_at`: where the call read what it judges a head from,
its first read of the head's statuses before it posted there, else its first list read.
A `success` another caller put on a head before that read came, for the call, before it:
`as_read` gives every commit's statuses as the call read them, and the open heads are
judged from those (`nothing_more`, `kept`, Afterwards). `World.raced`: on an open head of
a `withdraw` (not the named commit), each `success` another caller posted after that
read and before the call's readback of that head ended (its last read there that showed
`failure`), with whether *Afterwards* lets it stand (judged from the statuses as read,
with it the newest: the head cannot be judged, or does not rest there on what is
withdrawn). `standing` gives each such head's end: the call's `failure`, or that
`success` the newest where it stands. `differences` excuses a head whose two ends are
those two, and nothing else. `contest` lands its success just after the call's failure on
the target ("failure"), just before it ("post"), or just after the caller's next list
read ("list": inside the window where the call judges the target from the list, before
it where the call reads the target's statuses after). Reached, by run: after the failure
757, 759, 779, `cut-moved-contest`, `rd3-contest-names-A`/`-L`; before the failure 777,
`rd4-after-list-A`, `rd4-in-window-A`/`-L`; before the read 760, 780,
`rd4-after-list-L` (the success names the merge base now, where this clone's reviews do
not cover G, and the call leaves it).

**Every chain on the commit's tree (F2).** `rd4-two-deltas`: two READY deltas of A..H
continuing r0 (VERIFY's read run again); H's withdrawal takes both chains.
`rd4-two-deltas-stacked`: the same in a stack, then H's tree committed again on A
reviewed in full again is refused, its twin delta withdrawn too. Drawn from 491 (TWINS,
`World.twins`): a quarter of the READY deltas that continue a review are read twice.

**A withdraw killed between its mark writes.** A `withdraw` killed between two of its
mark writes owes the next one only the marks it left: the markers taken off again leave
what is pending (seed 568, a set of two twin full reviews, killed after the first: the
head over the second stays covered, and the next `withdrawn` call keeps it).

**The refusal shape across a merge, and no wider (S2).** `rd4-stray-publish-only` and
`rd4-nostray-publish-only`: H on M with the cure's delta from M, with and without the
stray course; both published.

## Added for the read of 01973fa (F2)

**A post after the call's last read of a head (INTERFACE, Cut off, then run again).**
`World.last_at`: where the call last read a head: on a head it posted on, its readback
(its last read of the head's statuses after its first post there, or the call's end
where a cut stopped it before that); on any other, the later of its last read of the
head's statuses and of the list. A post at or after it came, for the call, after it: the
call left the head as it last read it (`as_last_read`). Afterwards, `kept`, `left out of
kept` and the `pointers` of a head not judged take each open head as the call last read
it (a head it read nothing of as it stands now, judged from the statuses before the
call; a head a `withdraw` made inside this one failed is that call's). The `report`
check for `withdrawn` reads the call's last read of every commit it failed: `failure`
the newest there, whatever lands after. `raced` records another caller's `success`
after that read with what *Afterwards* gives for it (judged from the statuses as the
call read them with it the newest); `standing` gives such a head's end as `("late",
that)` where the `success` is the newest, and `differences` accepts exactly that: one
end that `success` standing, the other what *Afterwards* gives for it. `contest` gains
window "readback" (just after the caller's first read of the target that shows a
`failure` the newest). Fixed cases `rd5-kept-race`, `rd5-kept-race-uncut` (on a head the
call keeps, a colleague's success naming A, where G rests on the withdrawn delta, lands
just after the list read) and `rd5-after-readback`, `rd5-after-readback-uncut` (just
after the readback of H2's failure, a colleague's success naming L).

## Added for the decision on what a withdrawal takes (withdraw-takes-decision.md)

**One set of ways (INTERFACE §1 (b)).** `oracle.Ways`, built once over one place's
reviews in the order made, answers for any marks (a bit mask of the reviews left live)
whether a commit is covered at a base and the reviews of every way it is, written from
the design's §4 and INTERFACE §1 (b), not from the rule. A read chain is a run of full
and delta reviews joined by their trees, the first from the start tree, the last READY on
the target: after a NEEDS_FIX link only a review that continued it follows; a re-read (the
same trees, continuing a NEEDS_FIX) stands in that link's place with it as its lineage, and
a lineage holding a marked review joins nothing; a chain may pass a tree twice; equal
trees give the empty chain. The reviews of every chain between two trees are the
lineages of the links reachable forward from the start and backward from a READY end.
A way at a base: rule 1 from the base's tree, or from the tree of a commit between the
base and the commit whose merge base with the base has the base's tree, with every way
that commit is covered there; rule 2, a merge whose second parent is under the base and
whose tree is git's clean merge, with every way its first parent is covered at its merge
base with the base; rule 3, the same with a READY integration review from the merge's
tree (conflict markers and all) to the commit's; rule 4, every chain between two other
trees whose files differ blob for blob as the base's and the commit's do. Rules 2 and 3 count at most 128 two-parent
commits in the difference from the base, including the merge itself. `oracle.Facts` asks git each fact of the remote's
commits once. `World.covering` is the one judgment: with no marks, what a withdrawal takes
(`World.takes`, the union over the judged bases, including only re-reads in the lineage of an actual way);
with marks, whether an open head or a failed one is covered without what was withdrawn.
It replaces `counted_courses`, `course_list`, `course_level`, `used_at`, `in_turn`,
`chosen`, `missing_at` and `rests_on`: nothing is chosen, so `takes` is one set.

**The set.** A `withdrawn` answer marks exactly that set, and nothing outside it is ever
marked (`nothing_more`).

**Depends (the decision's property 2).** `World.depends`, by brute force over the place's
reviews and the oracle's covered-or-not alone: a review the cover at a judged base
depends on is one with which, in some state of the others (each marked or not), the
commit is covered and without which it is not. `World.depended` reds a `withdrawn`
answer that leaves one unmarked (`withdrawn-b`). It runs in the world as made (uncut, no
cure, readers and ids as made) where the place holds at most 12 reviews (`DEPENDS`, 4096
states); shapes `depends-judged`, `depends-too-many-reviews`. It needs no model of ways:
the set's check and this one agree but in the decision's two corners (a reviewed exact
revert, a re-read beside a delta continuing the same NEEDS_FIX), where the set is wider.

**Order (property 3).** Every world without a mutation is also built with every receipt
id's hex digits complemented (`World.reorder`, `COMPLEMENT`), which reverses the order of
all of them. Its answers, with each receipt id read as the order it was made in
(`run.by_review`), equal the world's: the outcomes of `covers`, `publish` and `withdraw`,
`marked` review for review; which receipts `covers` and `publish` say they used is left
out, as it names one way of several (property `order`). The replay is judged as a world
of its own and its reds join the world's ("with other receipt ids"). On the rule at
`01973fa` it is red where the twin kept depends on the ids (`rd5-twins-pointer-0`,
`dz-twice-under-shift0-after1`), with no world pinned for it.

**One traversal (property 4).** After every `publish`, where the head has one merge base
with the tip, `covers` is asked there; where it answers covered, the oracle's ways with
the clone's marks hold there too and every receipt it names is a review of them
(`one-traversal`). Only that direction: a way the rule does not find is *What is
refused*'s to judge, in the shapes the rule may refuse.

**The fixed cases.** `FIX6_PASS`: the read of 01973fa's S1 (`rd5-squash-from`, `-twin`,
`-twin-stacked`, `rd5-squash-again`: a squash covered by a chain joined by trees) and R1
(`rd5-twins-pointer-0`/`-1`, `-again`: twins of A, H's delta continuing either); the
decision's appendix (`dz-never-covered-under-merge`, `dz-dangling-own`, `-again`: a delta
from an unreviewed commit stays, and covers H's tree on U once U is reviewed;
`dz-loop-in-course`, `-from`: the reviewed revert's links are taken; `dz-twice-under-*`:
A reviewed twice, with 0 to 3 reviews first shifting the ids and H's delta from A's tree
or continuing either review; `dz-twice-under-fix`; `dz-twice-under-merge`);
`dz-stands-apart` (A reviewed in full and published, H on A reviewed in full only:
`withdraw H` takes H's review and A stays green); `dz-full-and-from-merge` (H read in full
at main and as a delta from M, a clean merge covered by rule 2: rule 1 from the base
holds, and the way from M is taken too). `rd4-reviewed-twice-under` and
`rd4-under-kept-cover` now expect every review of A, of Y and X taken, and A and X refused.
`reread-link-cut-then-publish`: `reread-link-withdrawn` with the commit under it published
after each cut instead of the withdrawal run again; killed between its marker writes, the
call leaves the link marked and the re-read not, and the re-read covers nothing alone
(the pinned world of `reread-outlives-its-link`, now that a withdrawal takes the two
together).

**The mutations at ce4f598.** 64: `withdraw-takes-every-review-under` is gone; the
builder's anchors bring `withdraw-keeps-one-of-two` (pinned on `rd4-twins-under-merge` and
`dz-twice-under-merge`), `ways-by-pointer` (`rd5-squash-again`), `ways-first-chain-only`
(`rd4-twins-under-course-from-above`, `rd4-two-deltas`), `ways-first-rule-only`
(`dz-full-and-from-merge`) and `ways-through-uncovered` (`dz-dangling-own`,
`dz-never-covered-under-merge`), and move the anchors of `withdraw-until-uncovered`
(now also `rd4-two-deltas-stacked`), `withdraw-one-integration-review`,
`withdraw-own-receipts`, `withdraw-undermarks`, `withdraw-counts-other-marks`,
`withdraw-overmarks`, `withdraw-needs-receipt`, `integration-in-chain` and
`rule3-no-base`. Rule 1a's every chain takes both reviews of A in
`rd4-reviewed-twice-under`, and rule 1b through A takes both twins in
`rd5-twins-pointer-1-again`, so neither world tells the decision's first two new forms
apart (the builder's corrections).

**Ways the rule did not judge.** At `ce4f598`, where `withdraw` could not judge every way
at a base (past `MERGE_DEPTH`, or a walk, a second-parent check or a merge that failed),
it took what it judged and its reason said so; a world that reaches it has the shape
`withdraw-ways-unjudged`. The stopped withdrawal below replaces it.

**Drawn (the tenth block, from 781).** Eight worlds of each of four shapes
(`TENTH_DRAWN`), each drawing its choices: twins under a later delta (which twin H's delta
continues, whether K is reviewed again and A2 published), a delta from an unreviewed
commit (under a merge, or H's own, with or without U reviewed later), a squash of a chain
joined by trees (twin reads, stacked, published again), a reviewed exact revert (H's
delta continuing the revert's or from A2's tree). From 781 a twinned delta returns its
second read half the time (`World.twin_pointer`, its own stream), so a later delta of the
history continues it (shapes `twin-pointer-second`, `later-delta-on-twin`). Seeds before
781 draw as before.

**macOS.** The unit run judges every fixed case on Linux; on macOS only `cases.SYSTEM`,
the cases whose behaviour the system decides, each with its reason.

## Added for the stopped withdrawal (stopped-withdrawal-decision.md)

**The contract.** INTERFACE *Held*, section 2's hold file, section 4's `held`,
`incomplete`, `holds`, `pending` and `republish`, the server's `pending`, and 13 more
rows of section 6. The oracle holds each from the world, never from the rule's notes.

**When a call may stop.** A clone may leave a question unanswered only where it lacks the
named commit or an object R reaches from it (`World.unanswerable`): a clone that holds
every one answers every question the traversal asks, whatever the dates. `incomplete`
anywhere else, with every request answered, is red (`what-is-refused`). A call in a clone
that holds the commit's objects is whole, and its marks are the oracle's set as before. A
call that answered `withdrawn` while the clone lacked something is judged as a whole one:
its marks must be the set the oracle computes from R's whole history.

**The hold (`held`).** Written only by a call that stopped (`incomplete`, or `unread`
where the server did not answer), only of the named commit, only in a clone that holds a
review, listing exactly the receipt files there, with `{commit, reason, at, reviews,
unanswered}`; never written again; removed only by a whole `withdraw` of the same commit
(`withdrawn`). A clone that holds reviews and not the commit stops: `withdrawn` there is
red. A call whose first request that failed was a read of the commit's statuses or of
`compare` after its first post, before a successful named history read, owes a hold in a clone with a
review, regardless of marks written. Later history failures belong to readback.
Concurrent calls at the same path have separate entries in the stack. A hold a call made inside this one wrote or removed is that call's.

**While a hold stands (`held`).** `publish` never ends with a success the newest on a
commit covered here with the marks and not with the held reviews as well, at the base
that success names, unless the answer is excused as for Withdrawn (c). The held reviews
are those of the clone's hold files and of every hold the clone owes: a call that stopped
there (`incomplete`, or `unread` on a server stop after its first post, in a clone that
holds a review) owes one listing the receipts there, written or not, until a whole call
of that commit ends; so a rule that writes no hold is red for the false success itself,
not only for the missing file. The owed hold carries the oracle's set for that commit's
whole call too: a success that needs a review of that set, left before the call is run
again, is red as Withdrawn (c) in the window (`withdrawn-c`), naming the review and the
commit, since the hold lists every review of the clone and the false success is one on
a review the whole call takes (`mo-server-cut` at ce4f598: A2 on A's review, which the
rerun marks). That red falls inside `held`: the set lies within the hold's list. `held` is an
answer only where that holds, and `withdrawn` comes first where a failure stands or the
cover needs a marked review (`report`). After `incomplete` or `unread` with a hold, each
open head the call read and the clone holds, green as the call read it, is judged at its
base by the oracle's ways over R's whole history: not covered here, kept; not covered
with the marks, `failure`; not covered with the holds too, `pending`; else kept. Where the
clone lacks an object R reaches from that head, `pending` is allowed too (the call cannot
judge it); a head still covered with the marks by a way through what the call could not
walk is held up, never failed. A whole call while another commit's hold stands gives
`pending`, never a success kept and never `failure`, to a head that needs a held review
only, and `kept` needs the holds too; it judges a head whose newest is `pending` as a
green one: `failure` where it needs a withdrawn review, left `pending` where a standing
hold holds it up, and listed in `republish` where the clone covers it with the marks and
the holds still standing, exactly those. Section 4's `pending` lists every head the call
gave it. Three excuses, the existing contract applied to `pending` (the design's
ruling of 12-16): a head whose `pending` post failed or was refused is the next call's,
and a refused or contested `pending` excuses `unconfirmed` as a `failure` does; a
completing call cut after its last mark and the hold's removal may answer `unread`; a
new hold stands with `unconfirmed` as with `incomplete` or `unread`. The Gate takes only a
newest success: a head whose newest is a hold's `pending` never lands (`World.gate`).

**Never silent (`never-silent`).** Every answer of `covers`, `publish` and `withdraw` has
`holds`: the clone's hold files when the call ends, oldest first by `at`, each with its
commit, reason, reviews and the cure, the exact sentence of section 4 with the full
commit id. Every `pending` a call posts is a hold's (a `pending` where no hold stood
before or after the call is `held`'s red), described exactly as section 4 says, with the
first 12 hex digits of a standing hold's commit; or, on a commit the clone cannot walk
whole while a mark or a hold stands, the fetch's, `Review evidence missing after
withdrawal. Fetch the history and publish again.` (*Cannot tell is `pending`*: that
description anywhere else is `cannot-tell`'s red).

**The kill class.** Where the uncut call wrote or removed a hold, the call is rebuilt and
its process killed before each of its writes of a marker or a hold, in turn (a Python
audit hook on the link, rename, open and remove under `verify-reviews`; from the kill on
every write there is killed too, as nothing runs on in a killed process). At the kill, a
stopped call that has written a mark has its hold standing, and a call completing a hold
that has removed it has written every mark of its set. Then the call runs again (or the
case's `after`), and the world is compared with the uncut one. The deletion form of a kill
between two marks (`marks`) puts back the hold a whole call removed after its marks.

**Run again after a hold.** Before the comparison, each head the rerun lists in
`republish` is published once (Held (iii), the cure's last step); holds are part of what
is compared. One more end of a race is accepted, beside Cut off's two: where another
caller's success lands on an open head just after the call's read of the open heads,
naming a base where this clone's reviews show nothing (`rd4-after-list-A`), the uncut call
leaves its `failure` over it, and a call cut after its first post leaves its hold's
`pending` over it, which the rerun, judging the head at the base that success names, where
it needs no withdrawn review and no hold holds it up, leaves; each refuses the head's
landing. A head whose newest is `pending` needs a withdrawn review only where it is
covered here with nothing marked and not with the marks. No other difference is accepted.

**Depth.** Two properties for every world within the per-difference bound:
`one-mark`, after `withdraw X` ends `withdrawn` in a world as made with no hold standing,
each review r it marked alone (every marker of the clone moved aside, r's put back, then
all restored and checked byte for byte; a failed restore is an error of the world),
`covers(X)` at each base the call was judged at is not covered or names only reviews it
marked; and `publish-named-taken`, a `withdraw X` that ends `withdrawn` right after a
`publish X` that published, in the same clone, marks every review that `publish` named.
Section 6's `depth-by-route` and `depth-flag-kept` are pinned on unit tests, not on the
harness's worlds (`unit:test_proof_witnesses...`, run in a process of their own with the
mutant in the rule's place; `run.py`, `unit_problems`): the real Git graph deep enough to cross the bound (the builder's
`dp-two-routes` and `dp-shallow-first`, 130 merges) is beyond its search of every set of
marks. Those tests run the builder's worlds through `publish F` and `withdraw F` and hold
the two properties above on what the rule answers, and nothing else, so that a mutant red
there is red for that property; the words of each property in the failed assertion
(`mutations.UNIT_WORDS`) name it.

**Cut and restore.** `World.cut_history` makes a clone shallow at a main commit (every
branch that does not reach it set to it, reflogs expired, `gc --prune=now`), and
`restore_history` fetches it whole; `remove_object` takes one object out (the clone's
packs unpacked first) and `put_back` writes it back byte for byte; a commit not fetched
comes in by a fetch of `<commit>` by its id, as the cure's `origin-commit.py --commit <commit>` fetches it.

**The fixed cases.** `HOLD_PASS` (what the clone's git answers decides whether a call
stops; `SYSTEM` keeps one of each kind: macOS, one case per reason, below):
`mo-shallow-then-whole-dated` and `-one-date` (the decision's
`mo-shallow-then-whole` and `mo-nothing-judged`: the builder's shallow world with G, H's
tree on A, published; `withdraw H` stops twice, the history comes back, a whole
withdrawal of X leaves H's hold, H2 and W2 are published while it stands, `withdraw H`
completes it, both are published again); `mo-server-cut` (A's statuses read fails after
the first post; A2 published before the rerun); `mo-sibling-released` (X, green on a held
review, is published once after completion); `mo-sibling-taken` (A, the merge under H,
cannot be walked; after completion `publish A`); `mo-not-fetched` (X, A's tree on L made
in another clone, withdrawn from the clone that read A; fetched by id; and from a clone
with no review); `mo-missing-blob` (S1's `doc`, which only git's content merge for A
reads, taken out and put back); `mo-cut-stopped`, `mo-cut-whole` and their `-publish`
forms (the kill class on the stopped call, H read twice in full, and on the call that
completes it, with H2 published after each kill); `mo-race` (a second session's stopped
`withdraw` between two requests of `publish A2`).

**Drawn (the eleventh block, from 813).** Two worlds of each history of the ninth and
tenth blocks; the first `withdraw` outside the cut-off class runs with one object of its
clone taken out (the named commit, a commit of its line, or a tree or blob the line
brought, drawn by its own stream), then each other open head the clone holds is
published, the object is put back, the same call runs again and each head it lists in
`republish` is published (`World.withdraw_cut`). Shapes `object-cut-*`, `hold-written`,
`withdraw-incomplete`, `hold-removed` and `republished` say what a run reached.

**Scope.** Mode 1 only: one-token files. Within-file clean merges (but
`mo-missing-blob`'s one file, which git merges and the oracle reads as tokens all the
same), rename detection, submodules and multi-slot conflict regions are not modelled. Mode 2 is
left out because a marker region need not identify a single slot. The runner
prints; nothing in the tree records a run.

## Added for the invariant (INTERFACE section 1, the orchestrator, 2026-12-17)

Seven GPT rounds (`1493b770` to `d509ae0e`) each found a new combination, most of them a
second command in the same clone between two requests of the first. The invariant cuts
that surface, and the oracle judges the five things that follow from it, from the text.
What those rounds added to the oracle for the cut surface is gone: the header graph of
`commit_metadata` and its budget (`header_gaps`; the server's `commit_metadata` with it),
the probe that merged in a disposable store to tell a surviving alternative from a lost
one (`unresolved`, `hidden_original`), the recovery check that asked for "a way lost
during this call" (`publish_pending`), and the failure event's snapshot of what was taken.

**One call at a time in a clone (`lock`).** `World.ask` keeps, per clone (the real path
of its common git directory), the `publish` or `withdraw` that holds its lock. A call
made there while one holds it must answer `busy`, and `busy` holds only then: with no
request to the server, no status posted and no file of the git directory changed, and a
`reason` that names the holder's pid and command. A call that ran while another held the
lock, answering anything but `busy`, is red. The lock file is the one file besides marks
and holds a call may write in the git directory (`writes`); the oracle reads nothing from
it. A world that would make a review in a clone while a command holds its lock is built
wrongly and stops with an error (review-end takes the lock too). The between class
(`World.between`): where the second command answers `busy`, it runs again once the first
has ended, as its caller would, and the world is compared with the uncut one (the two
run one after the other); across clones, or with a push, the two orders end in different
worlds and nothing is compared (`run.judge`). `withdraw-inside-republish`,
`rd4-second-withdraw-stale`, `mo-race` and the same-clone `between` cases are such
worlds, and the lock's mutations (section 6: `no-lock`, `lock-per-worktree`,
`lock-posix-record`, `busy-posts`) are red on them. Nothing changes a clone's marks or holds
while a call holds its lock, so a call that reads them once is no fault: the rows
`publish-reads-marks-once`, `publish-rereads-no-hold` and `since-judged-unconfirmed` are
gone.

**One observation per head.** `publish` is judged by its newest as it first read it
(`first`) and last read it (`observed`), at the base its own `compare` gave. `withdraw`
judges each open head as the call read it, at the base its newest `success` naming one
under it names, else at the base the call's own `compare` of it gave, as it lands on the
tip that compare answered against (`World.compared`, finding 4 of the ruling on
`d509ae0e`); where the call read the open heads' list, a head it did not show is the
next call's (finding 5: `check`, `nothing_more`, `blind_heads`).

**A `success` the gate cannot take claims nothing.** A `success` naming a base under the
head that is no longer its one merge base (`World.passed`) owes no correction: no check
that asks for one (`held`, `withdrawn-b`, `withdrawn-c`, `kept`) judges it (finding 6).

**Cannot tell is `pending` (`cannot-tell`).** From the world, never from the rule's answer
(`World.walk`, `Ways.at` with the clone's questions): a way is *shown* when it covers the
commit with no review of it marked or held and the clone answers every question of it;
the clone walks the commit *whole* when it answers every question the traversal asks with
every review read as unmarked and with the marks and holds. A question is answered where
both whole walks of the count answer there, the clone holds the tree of each commit a way
is judged at, and git merges each merge of rules 2 and 3 from the clone's objects alone,
in a store of its own that borrows them. An object no question asks for (an irrelevant
intermediate tree) unshows nothing and leaves the walk whole. A clone (partial, shallow,
or with an object taken out) is blind on a commit it holds when no way is shown and it
cannot walk the rest, while a mark or a hold stands there; with a shown way `published`
is right, and a claim is false only on a commit walked whole. `publish` blind posts no
`success` and never answers `published` or `ungoverned`; where its newest as it first read
it was a `success` the gate can take (`World.takeable`), it answers `pending`, or `held`
where a hold stands, and a `pending` is the newest as it last read it, unless a failure
stood (*Final*) or its `unconfirmed` or `unread` holds; where none was, it does not answer
`pending`; nor does it anywhere it is not blind. `withdraw` leaves each open head it
judged, green with a takeable `success`, that the clone holds and cannot walk whole while
a mark or a hold stands when it ends, `pending` as it last read it, and lists it in
`pending` (`blind_heads`); a failure among its statuses as the call read them is final
instead, and a head whose request failed or was refused is the next call's. Such heads
are not *Held* (ii)'s to judge, and `republish` lists a pending head the clone cannot walk
whole only where a way it walks whole shows it (`World.covers_here`).
The fixed cases are `alternative-*` (the GPT rounds' world: a conflict ancestor's blob
taken out, the full review of G's tree withdrawn): `before` and `held` are blind with a
mark standing; the other moments run the withdrawals inside `publish G` in the same
clone, which answer `busy` and run after it.

**An answer keeps its stop (`keeps-stop`).** Every answer of `covers`, `publish` and
`withdraw`, `busy` included, has an `unanswered` list. It names a question at least where
a read of the call went unanswered (a POST whose answer was lost is `unconfirmed`'s),
where `withdraw` wrote a hold, where the outcome is `incomplete`, `unread` or `pending`,
and where `withdraw` gave a blind head `pending`, whatever stronger outcome stands beside
it (finding 8).

## Added for the read of 0378cc0 (F3, F8-F10, F12; the directory lock, F2)

**Whole is the walk with the marks (F8).** `World.walk` answers six things: a way shown
(it covers the commit with no review marked or held, walked whole); whether that walk,
with the marks and the holds, is whole; whether the walk with the marks, the holds lifted,
is whole (the walk that tells `held` from `false`) and whether it finds a way; whether one
way covers it as if nothing were marked (that way walked whole; the rest of that walk need
not be); and whether that unmarked walk is whole too. The clone tells the commit when a
way is shown, or the walk with the marks finds a way (held), or that walk is whole and
either a way covers it as if unmarked (false) or the unmarked walk is whole (nothing here
covers it); otherwise it cannot tell (`Walk.told`). A first form walked "whole" with the
holds masked as well, and so read a clone that tells `held` as blind (`alternative-held`).
0378cc0 asked the unmarked walk to be whole as well, which made a clone that can tell a
false claim (one way covers it as if unmarked, and some other way it cannot walk) blind.
Marks and holds are those that stand as the call leaves the clone, its own marks
written and a hold it ends gone (INTERFACE e75, the read of 65a2f3b, F3, which withdrew
e73's "as read" from *Cannot tell*); only a head carrying the call's own hold's `pending`
is told with that hold counted (`World.held_as_read`, Held (iii)).

**An answer keeps its stop, widened (F9).** Wherever no way the clone walks shows a commit
the call judged, and its walk with the marks and holds meets an object the clone lacks, or
the clone cannot tell the commit (`Walk.asks`), the answer names a question, whatever its
outcome, `refused` and `held` included: for `publish`, the commit at the base its
`compare` gave; for `withdraw`, each open head it compared (`blind_heads`). A `held` whose
walk with the holds lifted is whole still names what the walk with them did not get
answered. Such a `held` stands where the cover may need a held review (What is refused,
`World.may_need_held`): no way the clone walks shows the commit, its walk with the holds
meets an object the clone lacks, and the walk with them lifted finds a way; the complete
graph's cover need not need it. `held-asks` is the world: G, a resolved conflict merge,
has a twin H whose full review a stopped `withdraw H` holds, and an integration way read
after the hold, which needs a blob taken out. The cure's own walk is not the oracle's: the
refusal that names the question its cure met is held by the unit witness
`test_proof_witnesses.CureQuestionWitnessTest` (the builder's world).

**Objects that change inside a call (F4, F10).** Section 1: git may answer one question
of a call and not another (the lock holds the plugin's commands, not git's).
`World.move_inside` arms a change for the next command: an object the case took out comes
back (`back`), or one it holds goes (`out`), before the call's n-th git process of one
verb, at `bounded.run`, the rule's port to git (the world wraps it for that call alone),
or before its n-th request to the server. The world picks the object and the n-th process
or request; it never reads the rule's code or its state. Uncut, the call runs with no
change and counts them (`trace`); each rebuild makes the change before one of them, and
the rebuild that turns red is built once more and judged with the objects as they were
before the change (`objects_before`): an answer is right when it is right in either state,
since the rule may have asked every question before the change or after it (`run.judge`).
Both judgements, where both are red, are its reds. The world's own change of the object's
file is no write of the call (`writes`). The fixed cases `objects-{git,request}-{back,out}`
put F4's world under it: G, the resolution of a conflict merge of S2 into W, covered by
W's full review and G's integration review; X withdrawn; S1's `item`, the blob git's merge
of W and S2 needs, moved. With the blob back before the second merge, the walk with the
marks shows G after the live walk could not: G is shown, never failed (the mutation of
F4's old branch is red there). The request hook cannot reach that moment: `_judge_claim`
makes no request between its walks.

**Held (iii), released (F3, F12).** A whole `withdraw` judges each open head whose newest,
as it read it, is its own hold's `pending` (`released_heads`): where the clone cannot
tell it, the fetch's `pending`, listed in `pending`; covered here, it is
`republish`'s; covered as if unmarked and not with the marks, `failure`; held up by a
standing hold of another commit, that hold's `pending`, not released; else not this
clone's to judge, the `pending` `withdrawal of <c12> complete: publish <h12> again where it
was published` (`oracle.released_pending`), listed in `released`, which lists exactly
those. Every `withdraw` answer has a `released` list, empty while its hold stands (a whole call that ends `unread` or `unconfirmed` after removing it may have released some).
`hold-released` (Y, another clone's head fetched into the cut clone, released after
the history comes back) and `hold-held-on` (X held on by a second hold, W's, when H's
withdrawal completes) are the worlds.

**The lock is the directory's (F2).** A call that finds the lock held while the world
has removed its label (`World.remove_label`, `withdraw-inside-publish-unlabelled`) still
answers `busy`; its `reason` then names the holder as unknown, so the oracle asks for the
holder's pid and command only where the label stood. The oracle reads nothing from the
label.

**macOS, one case per reason (the orchestrator, 2026-12-17).** The macOS unit job sets
`TDD_WORKFLOW_SYSTEM_ONLY=1` (one step, on macOS alone; `SystemOnlyTest` holds, where
the tests run, that Linux has no such variable and macOS under GitHub Actions has it) and
judges only `cases.SYSTEM` there; Linux, and a developer's Mac, judge every case. `SYSTEM` keeps one case for each way the
system decides: the file system (real paths, symbolic links, worktree and bare layouts, a
checkout's files, a file written at a kill), the machine's identity, and each kind of
answer the runner's own git gives from what a clone holds (a shallow boundary, a shallow
clone's merge, deepening by date, the date edge, a partial clone, an object taken out) or
from the user's configuration. A second case of a kind proves the same on every system
and runs on Linux: `withdraw-unjudged`, `copy-clone`, `lane-publish`, `clone-driver`,
`user-attributes`, `git-environment`, `mo-shallow-then-whole-dated`, `mo-sibling-*`,
`mo-not-fetched`, `mo-missing-blob`, `mo-cut-whole` and `mo-race` left it. The lock's
`flock` on a directory is held on macOS by `test_verify_lock.py`.

## Added for the read of 65a2f3b (F1, F3, F4; INTERFACE e75)

**Cannot tell, as the call leaves the clone (F3).** `blind_heads` judges a green head
against the marks and holds that stand after the call: a whole `withdraw` that marks
nothing and ends the clone's only hold leaves nothing standing, so a head it cannot walk
keeps its `success` (`green-after-own-hold`, the reader's world). An answer still names
what its walk did not get answered (*An answer keeps its stop*), whether or not anything
stands.

**This call's own hold (F1).** Held (iii) is judged only where the hold of the named commit
stood in this clone as the call read it (`before`) and the call judged the commit whole; a
description that names the commit and says its withdrawal is incomplete may have been put
by another clone's hold of the same commit, and shows nothing. A `released` post on a head
outside that judgement is red in any call (`cross-clone-release`: a second clone's whole
`withdraw U` while dev's hold of U stands; the mutation `released-by-text`). The hold's
removal is the whole call's last write, made only when it answers `withdrawn`; a call
whose post failed after its marks keeps the hold, answers `unread` or `unconfirmed`, and
lists in `released` the heads it did release (each one the judgement releases), while a
`withdrawn` call lists exactly those. The cut worlds hold it: `mo-cut-whole`, cut after
the marks, keeps the hold until the rerun.

**Another hold standing (F4, as e77 has it).** A head carrying the call's own hold's
`pending` that another standing hold holds up, or that the clone cannot tell while such a
hold stands, gets that hold's `pending`, whose cure brings it to that hold's whole call;
only where no other hold stands does a head the clone cannot walk (its own hold counted)
get the fetch's (`released-other-hold-blind`: X's hold stands when the whole `withdraw U`
cannot walk G, and G gets X's `pending`).

## Added for the read of 77dceb4 (finding 1 and 4; INTERFACE e79)

**A hold's `pending` names its hold (finding 1).** Each hold file carries an `id`, and every
`pending` a hold posts carries the `target_url` that names the hold's commit and, since
e81, its place (below; `oracle.hold_url`). A `pending` the call posts with a hold's description is that hold's
only with that URL, of a hold standing in the clone before or after the call
(`World.pendings`, `World.is_hold_status`). Held (iii)'s own heads are those whose newest,
as the call read it, names the id of this commit's hold as the call read it
(`blind_heads`, `released_heads`): a hold of the same commit in this clone is not enough,
since a second clone that holds the commit too posts the same description
(`both-clones-hold`, the reader's probe D; the mutation `released-by-commit`). A hold that
names no id posts no `pending` of its own.

**The oldest hold (finding 4).** A head carrying the call's own hold's `pending` that the
clone cannot tell while other holds stand gets the oldest standing hold's `pending` (by
its `at`, then its commit, as the rule orders them); one another hold holds up gets the
`pending` of a hold that holds it up (since the read of 3677fe0, below).

## Added for the read of 3677fe0 (finding 1 and 5; INTERFACE e81)

**A hold's URL names its place (finding 1).** A copy of a clone carries its hold file, `id`
included, so the id alone does not say which clone's hold put a `pending`. The URL names
the hold's place: the first 16 hex digits of the SHA-256 of the hold's `id`, the machine
label and the real path of the clone's common git directory, joined by newlines
(`oracle.hold_place`). Since e83 the machine and the path are the hold's `origin`, read
from its file (below). Every check of a
hold's `pending` (`pendings`, `blind_heads`, `released_heads`) compares with that URL, so
a copy at another path or on another machine never owns the original's `pending`
(`copy-clone-hold` and `copy-machine-hold`, the reader's probe F; the mutation
`hold-url-by-file-id`). The oracle reads the repository's name as `server.name`, which
the fake server does not count as a request.

**The hold that holds a head up (finding 5).** A head another standing hold holds up must
carry the `pending` of a hold that holds it up: one that lists a review of a way covering
the head with the marks (`covering`), or one whose file cannot be read, which holds every
review. The `pending` of a standing hold that holds the head up on no way is red.

## Added for the routes read of a7ca8af (INTERFACE e83)

**A hold has an origin.** A stopped call writes into its hold `origin`, `{machine, git_dir}`:
the call's machine label and the real path of its common git directory, the pair
`World.place` gives a receipt (`judge_holds` reds a hold written with any other). The
hold's place, and so the URL of every `pending` it posts wherever it is posted, comes from
the file: its `id` and its origin, as bytes, the path through `os.fsencode`
(`oracle.hold_place`, `World.hold_urls`). A hold without a valid `id` or a full origin has
no URL.

**Only a call at the origin ends a hold or owns its `pending`s.** A `withdraw` of the
commit where its hold stands with another origin (`World.at_origin`: a copy, a move,
another machine label on one directory), or names no valid `id` or no full origin, stops. It never answers `withdrawn`, ends no hold
(`judge_holds`: not whole), owns none of its `pending`s (`blind_heads` and
`released_heads` match no own URL, so any released post is red), and names among its
questions the cure `run withdraw <commit> in <git_dir> on machine <machine>` with the
hold's origin, `unknown` for each part its file does not hold (e84). Its `incomplete` needs no other unanswered question (`second-label-hold`,
the reader's W4; `moved-clone-hold`; the copy cases; the mutation `hold-ended-off-origin`).
