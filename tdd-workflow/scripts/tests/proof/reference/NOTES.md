# Reference Implementation Notes

Places where the design text (`landing-v2.md` §§4, 5, 8 and `proof/INTERFACE.md`) either leaves a behaviour open or contains two sentences in tension. For each item: the place in the text, the readings considered, and the choice made in `reference.py` (guided by §4's list of three beliefs).

---

## 1. Shallow file in `publish` step 2: unconditional refusal vs. bare-repo computation

- **Place:** `landing-v2.md` §4 lines 173-175 ("Not believed: ... a `shallow` file"), §4 line 197 (table row for `shallowint`: "a `shallow` file over a history whose objects are all there ... `publish`'s repository answers: git's merge from the true base, the same tree a whole clone gives"), and §4 lines 206-208 ("The clone itself is asked three things that locate and decide nothing: its common git directory, the commit `HEAD` names when no commit is given, and `remote.origin.url`") **vs.** §5 lines 488-490 ("A clone with a `shallow` file is refused here by name, for the message; a history with a missing object fails the count by itself").
- **Readings:**
  - *Reading A:* In `publish` step 2, check `<common_dir>/shallow` upfront and unconditionally refuse whenever it exists, even if all objects are present in `.git/objects`.
  - *Reading B:* Do not let `<common_dir>/shallow` decide anything. Run ancestry, `rev-list --count B..H`, and `merge-tree` in the isolated bare repository from objects alone; check `<common_dir>/shallow` only when a bare-repo git call fails (missing objects) so the refusal message names "shallow clone".
- **Choice:** **Reading B.** Reading A contradicts §4's stated list of beliefs (which explicitly forbids believing a `shallow` file and limits clone queries to three locating calls that decide nothing), contradicts §4 line 197's table row (`shallowint` computes the true merge), and would cause `publish(..., mutation="merge-in-clone")` to refuse in step 2 before ever reaching `merge-tree` on a `shallowint` clone. Under Reading B, every shallow clone missing any needed object is still refused (with "shallow clone" in the reason), while `shallowint` computes the true merge from objects.

---

## 2. Multiple own covering reviews on the commit passed to `withdraw`

- **Place:** `landing-v2.md` §8 lines 594-596 ("The receipts that commit's own coverage is made of: **the** read chain that ends on its tree (rule 1), or **the** integration receipt for it (rule 3)") **vs.** §8 line 612 ("A withdrawal is final for **that commit** and for that review").
- **Readings:**
  - *Reading A:* Mark only a single covering witness (the first read chain or integration receipt `covers` finds). If `commit` itself has two independent full reviews `R1` and `R2` of `base -> tree(commit)`, only `R1` is marked, so `commit` remains covered by `R2` and stays green (`kept`) even though `withdraw(commit)` was called.
  - *Reading B:* Loop while `commit` still has an own covering witness (a Rule 1 non-empty read chain or a Rule 3 integration receipt), marking each witness's own receipts (never marking an ancestor's receipts or a Rule 2 first parent's receipts).
- **Choice:** **Reading B.** `withdraw` names a commit, not a review id, and line 612 says withdrawal is final for that commit. Reading B guarantees that all reviews directly covering `commit` are marked, while leaving other heads' independent reviews untouched (so another head that has its own full review still stays green in `kept`).

---

## 3. Empty read chain when `X = B` (`tree(H) == tree(B)`)

- **Place:** `landing-v2.md` §4 line 243 ("The empty chain goes from a tree to itself"), lines 249-251 ("where X is B itself or an ancestor of H that is covered"), line 288 ("X = B: no changes"); §5 lines 506-507 (status description carries root review id and reviewer kind); §8 lines 594-598 (what `withdraw` marks).
- **Readings:**
  - *Reading A:* Allow the empty chain with `X = B` when `tree(H) == tree(B)` (e.g., `H == B`, an empty commit on `B`, or changes reverted back to `B`'s tree). `covers` returns `covered=True, how="reviewed", receipts=[]`; `publish` posts `"reviewed (no changes from base)"`; `withdraw` returns `outcome="refused"` because there is no receipt to mark.
  - *Reading B:* Allow the empty chain only when `X` is a covered ancestor (`X != B`), requiring at least one receipt when `X = B`.
- **Choice:** **Reading A.** It matches the literal text of §4 lines 243, 249-251, and 288, and is sound because a commit whose tree equals its merge base lands zero changes on the default branch.

---

## 4. Empty read chain from a covered ancestor `X` (`tree(H) == tree(X)`, `X != B`)

- **Place:** `landing-v2.md` §4 lines 243, 249-251; §8 lines 594-598.
- **Readings:**
  - *Reading A:* When `H` has the same tree and base as a covered strict ancestor `X` (e.g., an empty commit on top of a Rule 2 clean merge `X`), report `how="reviewed"` (since Rule 1 matched) and mark `X`'s receipts on `withdraw(H)`.
  - *Reading B:* Inherit `X`'s `how` and `receipts` in `covers`, and treat `H` as having no own receipts (`own_receipts=[]`) so `withdraw(H)` refuses and names `X` (mirroring §8's refusal of Rule 2 commits).
- **Choice:** **Reading B.** An empty commit on top of a clean merge was not reviewed separately, and refusing `withdraw(H)` while naming `X` keeps `withdraw` from reaching back past `H` to mark an ancestor's receipts.

---

## 5. Base in recursive `covers(R, Y)` calls (Rules 1, 2, 3)

- **Place:** `landing-v2.md` §4 lines 224-226 ("a commit X in H's ancestry is 'on main' when it is B or an ancestor of B, and `base(X)` is the tree of the merge base of X and B, which must be unique") and lines 249-259 (Rule 1 says "where X is B itself", while Rules 2 & 3 recurse on `covers(R, first parent)`).
- **Readings:**
  - *Reading A:* Use top-level `B` literally as `X = B` inside recursive calls (which would fail on any commit `p1` branched from an older main `M0 != B`, because `p1`'s review starts from `tree(M0)`, not `tree(B)`).
  - *Reading B:* In a recursive call on an ancestor `Y` of `H`, the effective base commit is `B_Y = unique_merge_base(Y, B)` (whose tree is `base(Y)`, and which equals `merge_base(D, Y)` whenever `B` is the unique merge base of `D` and `H`).
- **Choice:** **Reading B.** It is the only reading under which Rules 2 and 3 can ever accept a merge of newer main onto a commit reviewed against older main.

---

## 6. `base(X) == base(H)`: tree equality vs. commit equality

- **Place:** `landing-v2.md` §4 lines 225-226 ("`base(X)` is the **tree** of the merge base of X and B, which must be unique") and line 258 ("Only tree equality and ancestry decide") **vs.** line 286 ("X's tree is `base(X)`'s tree plus changes...").
- **Readings:**
  - *Reading A:* Compare the tree object IDs of the unique merge bases (`tree(merge_base(X, B)) == tree(merge_base(H, B))`). If main moved `M0 -> M1 -> B` where `B` reverted `M1` so `tree(M0) == tree(B)`, `base(X) == base(H)` holds.
  - *Reading B:* Compare the merge-base commit object IDs (`merge_base(X, B) == merge_base(H, B)`).
- **Choice:** **Reading A.** Follows line 225's explicit definition and line 258 ("Only tree equality and ancestry decide"), and remains sound because landing `H` on `B` applies `tree(B) -> tree(H)` = `tree(M0) -> tree(H)`.

---

## 7. `predecessor` checks on non-`NEEDS_FIX` links and on the first link of a read chain

- **Place:** `landing-v2.md` §4 lines 235-243 ("A link that ended NEEDS_FIX is followed by the delta that continued it ... **The pointer selects, the trees decide**: 'continued' is followed only to find which delta answers a NEEDS_FIX") and lines 278-280 ("A 1.22.1 delta that follows an integration review starts from that merge's tree, so it holds only for a head that has the merge under it").
- **Readings:**
  - *Reading A:* Enforce `nxt.kind == "delta" and nxt.predecessor == prev.id` **only** when `prev.verdict == "NEEDS_FIX"`. After a `READY` link, any `full` or `delta` starting at `prev.tree` may follow. For the first link from `tree(X)`, any `full` or `delta` starting at `tree(X)` may start the chain (including a 1.22.1 delta whose `predecessor` is an integration review, a v2 delta with `predecessor=None`, or a 1.22.1 `reread` receipt).
  - *Reading B:* Require every `delta` in a chain (except v2 commit-based deltas with `predecessor=None`) to have its `predecessor` be the immediately preceding link in the chain.
- **Choice:** **Reading A.** Directly matches §4 lines 240-243 ("'continued' is followed only to find which delta answers a NEEDS_FIX") and §4 lines 278-280 (allowing a 1.22.1 delta with `predecessor=<integration_id>` to start a chain from the covered merge's tree).

---

## 8. Withdrawn `predecessor` when another non-withdrawn review covers the same tree

- **Place:** `landing-v2.md` §4 lines 164-169 (belief 2), lines 240-243; §8 line 598 ("`covers` no longer reads a marked receipt") and line 613 ("no delta may rest on the withdrawn chain").
- **Readings:**
  - *Reading A:* `covers` simply omits receipts that have a `.withdrawn.json` marker. If `R1` (`T0 -> T1`, READY) is withdrawn, `R_alt` (`T0 -> T1`, READY) is not withdrawn, and `D` (`delta`, `predecessor=R1`, `T1 -> T2`, READY) is not withdrawn, `[R_alt, D]` is still a valid read chain `T0 -> T1 -> T2`. (When no `R_alt` exists, `T1` is unreachable from `T0` and `D` is refused.)
  - *Reading B:* Also disqualify any delta `D` whose `predecessor` points to a withdrawn receipt, even if another non-withdrawn review covers `T0 -> T1`.
- **Choice:** **Reading A.** Matches §8 line 598, belief 2 (a READY delta attests the diff `T1 -> T2`), and §4 line 241 ("'continued' is followed only to find which delta answers a NEEDS_FIX").

---

## 9. Numeric value of `MERGE_DEPTH`

- **Place:** `landing-v2.md` §4 line 259 ("The recursion is bounded (the branch's `MERGE_DEPTH`)").
- **Readings:** The numeric value of `MERGE_DEPTH` is not stated in the sections provided or in `verify-state-1.22.py`.
- **Choice:** `MERGE_DEPTH = 64`, applied to recursive merge-parent steps (Rules 2 and 3), with cycle protection and non-memoization of depth-cutoff refusals. 64 is well above real branch merge counts and well below Python's recursion limit.

---

## 10. Rule precedence when a commit satisfies multiple rules

- **Place:** `landing-v2.md` §4 lines 247-259; §8 lines 594-598.
- **Readings:**
  - *Reading A:* Evaluate Rule 1 (`X = B`, then strict ancestors `X`), then Rule 2, then Rule 3.
  - *Reading B:* Evaluate Rules 2 and 3 before Rule 1 on 2-parent merge commits.
- **Choice:** **Reading A.** If a clean merge commit `M` also received its own explicit full review, Rule 1 reports `how="reviewed"` and lets `withdraw(M)` mark that explicit review directly (whereas Reading B would report `how="clean merge of main"` and refuse `withdraw(M)`). If that explicit review is later withdrawn, `covers(M)` naturally falls back to Rule 2 if `M`'s first parent is still covered.

---

## 11. `publish` outcomes for 404, non-`failure` statuses, and `success` from another identity

- **Place:** `landing-v2.md` §5 lines 484-486, 501-504, 533-540; `INTERFACE.md` §4 lines 116-127.
- **Readings:**
  - *404 from `compare`:* Mapped to `outcome="refused"` (not `"unread"`), because 404 is a valid server response meaning `H` is not in R (§5 line 485: "A 404 means H (or D) is not in R: refuse") rather than a failed/unreadable request.
  - *Existing status in Step 4:* `failure` (from any creator) returns `outcome="withdrawn", posted=False`. `success` from `server.identity()` returns `outcome="published", posted=False`. `success` from a different creator, or `pending`/`error`, proceeds to Step 5 and posts `success` as `server.identity()` (§5 line 502 specifies skipping POST only for "`success` from the identity in use").
- **Choice:** As stated above; strictly follows §5 lines 485 and 501-504.

---

## 12. `publish` status description on multi-link chains

- **Place:** `landing-v2.md` §5 lines 505-507 ("The description (140 characters) carries how (`reviewed`, `clean merge of main`, `reviewed integration`), the root review's id and the reviewer's kind (`native`, `attested:codex`, …)").
- **Readings:** When a chain has multiple receipts with different reviewers (e.g. `NEEDS_FIX` by `native`, followed by `READY` by `attested:codex:...`), the text does not specify whether "the reviewer's kind" comes from the root receipt (`receipts[0]`) or the ending `READY` receipt (`receipts[-1]`).
- **Choice:** Use `receipts[0]` as the root review id and `receipts[-1]`'s reviewer kind (the reviewer who ended the review `READY`), formatted as `f"{how}; review {root_id}; {kind}"[:140]`. For single-receipt reviews both are identical.

---

## 13. `withdraw` when `commit` is uncovered in this clone, and post-write readback

- **Place:** `landing-v2.md` §8 lines 594-609, 621-627; `INTERFACE.md` §4 lines 119-123.
- **Readings:**
  - *Uncovered commit:* If `commit` is not covered by any receipts in this clone, `withdraw` returns `outcome="refused"` without posting `failure` (consistent with §8 lines 594-598, where even a Rule 2 commit stops without posting because it has no receipt to mark, and §8 lines 604-609, where `failure` is posted only on green open heads whose coverage depended on marked receipts).
  - *Post-write readback:* §8 line 622 mentions "`withdraw`'s own readback" in the Residue race note, but §8 lines 594-610 specify no readback step and `INTERFACE.md` §4 defines no `"unconfirmed"` outcome for `withdraw` (only `"withdrawn" | "refused" | "unread"`).
- **Choice:** Refuse when `commit` has no local coverage; do not add an unspecified readback `statuses()` call after posting `failure`.

---

## 14. Mutation boundary details (`integration-in-chain` and direct `covers` with `tracking-ref-base`)

- **Place:** `INTERFACE.md` §2 lines 44-48, §4 line 84, §6 lines 154, 156.
- **Details:**
  - *`integration-in-chain`:* `INTERFACE.md` §2 lists `merge` and `parents` on an integration request (not 1.22.1's `coveringReview`). In `mutation="integration-in-chain"`, an integration receipt `I` may follow a `READY` link `prev` whenever `I.base == prev.tree`, `I.coveringReview == prev.id`, `I.predecessor == prev.id`, or `tree(I.parents[0]) == prev.tree`. This handles receipts created either by `verify-state-1.22.py` or directly from `INTERFACE.md` §2's schema.
  - *`tracking-ref-base` in direct `covers()`:* `covers(clone, commit, base, mutation=...)` has no `server` parameter to query `default_branch()`. In `publish` and `withdraw`, `tracking-ref-base` reads `refs/remotes/origin/<server.default_branch()>`; in direct `covers()`, it resolves `refs/remotes/origin/HEAD` (falling back to `refs/remotes/origin/main`).

---

# Second pass

Places where the revised text (`landing-v2.md` §§4, 5, 8 and `proof/INTERFACE.md` after pass-1 updates) still admits two readings or shows a small gap between the design prose and the harness interface.

---

## 15. Status description pointer: `<host name>` in §5 vs. `<machine>` in `INTERFACE.md`

- **Place:** `landing-v2.md` §5 lines 574-575 ("where it was published from (`@ <host name>:<common git directory>`, the path cut from the left when it does not fit)") **vs.** `INTERFACE.md` §4 lines 159-160 ("The description `publish` posts ends with ` @ <machine>:<git_dir>`: where it was published from").
- **Readings:**
  - *Reading A:* Format the suffix as ` @ <machine>:<git_dir>` using the resolved `machine` label (the `machine` keyword argument when passed, or the machine identifier from `/etc/machine-id` / `IOPlatformUUID` when `machine=None`), cutting `<git_dir>` from the left with `...` only when the full description exceeds 140 characters.
  - *Reading B:* Format the suffix with `socket.gethostname()` even when a `machine` label is passed.
- **Choice:** **Reading A.** `INTERFACE.md` §4 pins the contract as ` @ <machine>:<git_dir>`, and in the property suite one host stands for several machines distinguished only by the `machine` label. Note also that §4 lines 198-201 explains why host names are not unique identifiers across machines, whereas §5 line 574 switches back to `<host name>` for human readability.

---

## 16. `withdraw` when no receipts are marked in this clone: skip `open_heads()` vs. still scan open heads

- **Place:** `landing-v2.md` §8 lines 677-684 ("Two cases mark nothing, and `withdraw` says so instead of refusing: a commit with no receipt of its own ... has its `failure`, which is the whole remedy when the merge itself is what is wrong, and `withdraw` names the commit it rests on ...; a commit whose receipts are in another clone has its `failure`, and the review stays unmarked until it is withdrawn where it is. Where that is, the commit's own status says as a pointer (§5 step 5), and `withdraw` prints it") and lines 688-705 ("What it reaches"); `INTERFACE.md` §1 lines 30-36 and §4 lines 141-161.
- **Readings:**
  - *Reading A:* When `marked` is empty, no open head's coverage can change from covered to uncovered, so do not call `open_heads()` (`kept=[]`, `not_judged=[]`, `pointers={}`). Read back `statuses(commit)` to confirm `failure` and include either the commit it rests on (Rule 2 / empty commit) or `commit`'s prior `success` status description (when its review is elsewhere) in `reason`.
  - *Reading B:* Call `open_heads()` even when `marked` is empty, populating `kept`, `not_judged`, and `pointers` for every other green open PR head on the server.
- **Choice:** **Reading A.** Matches §8's wording ("which is the whole remedy", "the commit's own status says as a pointer, and `withdraw` prints it") and `INTERFACE.md` §1 ("Said in another clone, no review is withdrawn and (b) claims nothing; the answer says so"), and avoids turning a successful local `failure` post into `unread` if an unrelated open PR's `compare()` fails.

---

## 17. `withdraw` readback when `statuses()` raises `Unread`: `"unread"` vs. `"unconfirmed"`

- **Place:** `INTERFACE.md` §4 lines 155-157 ("`unconfirmed`: a `failure` was posted and the readback showed another newest status on one of them. ... `unread`: a request failed; `failed` and `marked` say what was written before it.") **vs.** `landing-v2.md` §8 lines 685-687 ("After its posts, the newest `verify/verdict` on each commit it failed. One that is not `failure` (a `publish` elsewhere posted in between) is printed and the exit is 5, as for `publish`'s step 6.") and §5 lines 607-608 (in `publish`, a failed readback is `unconfirmed` / exit 5).
- **Readings:**
  - *Reading A:* In `withdraw`, return `outcome="unread"` (with `failed` and `marked` reporting what was already written) when readback `statuses()` raises `Unread`, and return `outcome="unconfirmed"` when readback succeeds and shows a newest status other than `failure`.
  - *Reading B:* In `withdraw`, return `outcome="unconfirmed"` whenever readback raises `Unread`, matching `publish` step 6.
- **Choice:** **Reading A.** Follows the explicit definitions in `INTERFACE.md` §4 lines 155-157, where `withdraw`'s `"unread"` specifically covers any failed request after writes have begun and `"unconfirmed"` specifically describes a readback showing another newest status.

---

## 18. Missing machine identifier (`machine=None`) in `withdraw` and empty-chain `covers`

- **Place:** `landing-v2.md` §4 lines 202-203 ("A machine that gives neither ends no review and has no receipt read: an error that names the missing identifier") and §8 lines 665-669 ("A failure only blocks, so it needs no belief: the reader who knows a verdict is wrong can end it from any clone").
- **Readings:**
  - *Reading A:* When `machine=None` and neither `/etc/machine-id` (Linux) nor `IOPlatformUUID` (macOS) is available, `covers` and `publish` refuse with a reason naming the missing machine identifier (including when `tree(H) == tree(B)`), whereas `withdraw` still posts `failure` on `commit`, reads no receipts (`marked=[]`), reads back `commit`, and names the missing identifier in `reason`.
  - *Reading B:* Return an error/refusal before any action in all three functions, including `withdraw`.
- **Choice:** **Reading A.** Preserves §8's principle that posting `failure` needs no belief, while enforcing §4's rule that no receipt is read and `covers`/`publish` refuse with an error naming the missing identifier.

---

## 19. `withdraw-by-ancestry` and `withdraw-by-description` vs. unconditional first `failure` post

- **Place:** `INTERFACE.md` §6 lines 193-198 (`withdraw-by-ancestry`: "`withdraw` gives `failure` to the open heads that contain the named commit, and to no others"; `withdraw-by-description`: "`withdraw` gives `failure` to the open heads whose status description names the withdrawn review's id, and to no others"; `withdraw-needs-receipt`: "`withdraw` refuses a commit for which this clone holds no covering receipt, and posts nothing").
- **Readings:**
  - *Reading A:* Keep `withdraw-by-ancestry` and `withdraw-by-description` failing only the open green heads matching their respective criteria ("and to no others"), without unconditionally posting `failure` on `commit` first, while still populating `pointers` and running readback on `failed`.
  - *Reading B:* Always post `failure` on `commit` first in `withdraw-by-ancestry` and `withdraw-by-description` too.
- **Choice:** **Reading A.** Follows `INTERFACE.md` §6 verbatim ("and to no others") and keeps the nine earlier mutations unchanged: under Reading B, a single-PR world whose delta head carries only the root review id in its description would get `failure` in step 1 and fail to turn `withdraw-by-description` red.

---

# Third pass

Places where the third-pass changes (`landing-v2.md` §5 steps 4 and 6, §8 "What it marks" and "What it reads back", and `proof/INTERFACE.md` §§1, 4, 6) admit two readings or leave an edge case implicit.

---

## 20. `publish` step 6 restore-`failure` when the restore POST or second readback fails, or another `success` lands before it

- **Place:** `landing-v2.md` §5 lines 589-592 ("When it lies under the `success` this call just posted, the call has overwritten a withdrawal: it posts `failure` again, reads once more, and exits 4") and lines 618-619 ("`unconfirmed` (a POST was sent and its answer or the readback failed: exit 5)"); `INTERFACE.md` §1 ("Final") and §4 ("`withdrawn`: a `failure` stands on the commit. `unconfirmed`: a POST was sent and not confirmed").
- **Readings:**
  - *Reading A:* Check both the restore `post_status("failure")` and the second `statuses()` readback. Return `outcome="withdrawn", posted=True` only when the second readback confirms `failure` is now the newest `verify/verdict`; if the restore POST or the second readback raises `Unread`, or if the second readback shows a newest status other than `failure`, return `outcome="unconfirmed", posted=True`.
  - *Reading B:* Return `outcome="withdrawn", posted=True` unconditionally after posting `failure` and calling `statuses()` once more, ignoring what the second readback returned.
- **Choice:** **Reading A.** It gives "reads once more" operational meaning, honors `INTERFACE.md` §4's definitions of `withdrawn` and `unconfirmed`, and refuses to claim `withdrawn` when the restore POST failed or was immediately overwritten again.

---

## 21. `withdraw` marking loop when a commit under `commit` has an alternate review

- **Place:** `landing-v2.md` §8 lines 684-690 ("Every receipt that commit's coverage rests on, as far as this clone holds them: the whole of what `covers` used for it. ... `withdraw` computes `covers`, marks the receipts the judgement used, and repeats until the commit is not covered; a second review of anything under it does not keep it green") and `INTERFACE.md` §1 ("Withdrawn" part b).
- **Readings:**
  - *Reading A:* Follow the literal loop of §8 lines 688-689: evaluate `covers(commit)`, mark `cov.receipts`, and repeat while `covers(commit)` still holds. For a Rule 2 merge (or empty commit) over a parent `p1` with two full reviews `R1` and `R2`, iteration 1 marks `R1` and iteration 2 marks `R2`, leaving neither `commit` nor `p1` covered. For a commit `H` with a single delta `D1` (or single integration receipt `I1`) on top of a `p1` that has two full reviews `R1` and `R2`, iteration 1 marks `[R1, D1]` (or `[R1, I1]`), after which `H` is no longer covered and the loop stops, leaving `R2` unmarked (so `p1` stays covered by `R2`).
  - *Reading B:* Even after `H` itself is uncovered, also recursively mark every alternate covering review of every ancestor that `H`'s first derivation passed through (so `R2` would also be marked in the delta/integration case).
- **Choice:** **Reading A.** It follows §8 lines 688-689 literally, guarantees `commit` itself is uncovered when the loop finishes, and satisfies `INTERFACE.md` §1 ("no open pull request's head may keep a `success` that needs a withdrawn review to be true": `p1` does not need `R1` because `R2` is an independent review).

---

## 22. `withdraw` when `commit` is covered with an empty read chain (`tree(commit) == tree(base)`)

- **Place:** `landing-v2.md` §4 line 300 ("The empty chain goes from a tree to itself") and §8 lines 684-691, 704-709 ("One case marks nothing, and `withdraw` says so instead of refusing: a commit whose receipts are in another clone...").
- **Readings:**
  - *Reading A:* When `covers(commit)` holds with `receipts == []` (e.g., `H == B`, or `tree(H) == tree(B)` with no changes from base, or a clean merge onto such a commit), the marking loop terminates with `marked = []`, skips `open_heads()`, runs the normal 3-post readback on `commit`, and returns `outcome="withdrawn"` noting there were no receipts to mark.
  - *Reading B:* Refuse the withdrawal before or after posting `failure`.
- **Choice:** **Reading A.** Consistent with §8's "What it posts first" (`failure` is always posted when R holds `commit`) and prevents an infinite loop when `cov.covered` is `True` with `cov.receipts == []`.

---

## 23. Retry count and `Unread` handling in `withdraw`'s readback loop

- **Place:** `landing-v2.md` §8 lines 710-716 ("`withdraw` posts `failure` again and reads again, at most three times in all... Still not `failure`: printed, exit 5. A readback that cannot be read is reported as that (exit 2), with what was written before it"); `INTERFACE.md` §1 lines 33-37 and §4 lines 167-169.
- **Readings:**
  - *Reading A:* Count the initial post as post 1 of 3 (`WITHDRAW_POST_LIMIT = 3`), retrying each unconfirmed commit in `failed` up to 2 more times (3 total `post_status("failure")` calls and 3 readbacks per commit before reporting `unconfirmed`). Any `Unread` on either a readback `statuses()` or a retry `post_status()` returns `outcome="unread"` with `marked` and `failed` reporting what was already written (each commit listed once in `failed`).
  - *Reading B:* Allow 3 additional retry posts after the initial post (4 posts total), or map `Unread` on a retry `post_status()` to `unconfirmed`.
- **Choice:** **Reading A.** Matches `INTERFACE.md` §1 ("another poster's `success` followed each of three failures the call posted") and §4 ("after the call had posted `failure` on it three times"; "`unread`: a request failed; `failed` and `marked` say what was written before it").

---

## 24. Interaction of earlier withdraw mutations with pass-3 all-receipts marking

- **Place:** `INTERFACE.md` §6 lines 206-214 (`withdraw-by-ancestry`, `withdraw-by-description`, `withdraw-needs-receipt`, `withdraw-own-receipts`).
- **Readings:**
  - *Reading A:* Keep `withdraw-by-ancestry` and `withdraw-by-description` marking own receipts only (preserving pass-2 behaviour so a delta/integration head whose status description names only the root review id still turns `withdraw-by-description` red), while giving `withdraw-needs-receipt` the pass-3 all-receipts check (refusing only when this clone holds no covering receipt at all, keeping it distinct from `withdraw-own-receipts`).
  - *Reading B:* Switch `withdraw-by-ancestry` and `withdraw-by-description` to mark all receipts `covers` used too.
- **Choice:** **Reading A.** Preserves the eleven earlier mutations as pinned by `INTERFACE.md` §6 without letting `withdraw-by-description` match the root review id on a delta head and silently turn green.

