# Review status property suite

Run the commands below from the proof directory. Each section records the latest
run of that selection. Counts of shapes and honest refusals are by distinct
world, even when a world publishes several heads. Exceptional failures require
a direct push or merge on main. They cannot count as mutation witnesses.
Exit 1 signals an ordinary red, exit 2 a harness error. An exception-only
run reports those failures separately and exits 0.

Mode 1 uses one-token files. No within-file clean merges, rename detection
fixtures, submodules, or multi-slot conflict regions are modeled. Mode 2 is
omitted because a general marker region need not identify a single slot.
The suite checks the generated tip sequence, not every possible future.
See [ORACLE.md](ORACLE.md) for what counts as shown.

## Findings on 2026-12-13

**The reference leaves a dependent head green after withdrawal.** With
reference SHA-256 `503f52d9eae8` (prefix), seeds 23, 62, 101, 140, 179, 218,
257 and 296 reproduce one failure. All use ordinary moves. In seed 23 the
failure already exists before the next squash.

1. Clone 0 reviews and publishes A (`62adab754f`), adding `first`. Clone 1
   receives a copy of that full request and receipt. This is explicit receipt
   sharing. A normal Git clone would bring over neither file.
2. Clone 1 reviews only the delta adding `later` and publishes H
   (`b732c44780`). Clone 0 has both commits and only the original receipt.
3. Clone 0 withdraws A. The result is `withdrawn`. The reference marks the
   original receipt, fails A and lists H under `not_judged`. The latest
   verdict on H is still success. H lands both additions. Only `later`
   has independent READY evidence. The verdict still stands after a squash.

Reproduce from the proof directory with
`~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 23-23`.
The runner includes all fixed cases with a seed range. Use `--case NAME`
for one fixed history. Review identity follows the id across clones. If
receipt transfer is ruled out, this example would need that additional
restriction stated in the interface.

**Separate from the ordinary failure**, `movedirect` and the seven corresponding
seeds make an earlier work commit a main ancestor without squashing. This
changes the merge base and exposes an unseen deletion. In `move`, landing
the same work by squash preserves the earlier merge base and the claim holds.

The 23 honest seed refusals consist of eight rebases, eight compactions after
a clean integration and seven partial clones. The two fixed refusals are
`read-C` and `partial`. Partial readers inherit the original review from a
complete clone. The filtered tree lookup can fail even with a valid review.
Refusals overlap green counts. The first run used an earlier reference file
(observed prefix `b941b56d1b70`). Its 300-seed totals agree with the rerun.
The earlier stand-in run is included separately.

### Mutation witnesses

Every mutation ran on all 14 fixed cases and seeds 0–7. Each seed below
passed against the unmutated reference. No direct push, non-squash merge on
main or existing failure supplies a witness.

| Mutation | First red seed | First ordinary red fixed case | Missing evidence |
| --- | ---: | --- | --- |
| tree-binds | 0 | A | Gap in the shown changes |
| tracking-ref-base | 5 | A | Deletion on newer main |
| merge-in-clone | 2 | — | Local driver hid the main token |
| integration-in-chain | 6 | legacy | Imported report later landed as new |
| rule3-no-base | 3 | intbase | Local integration diff omitted the change |
| withdraw-by-ancestry | 7 | withdraw | Independent commits still used the review |
| withdraw-by-description | 4 | — | Another poster replaced the description |
| chain-by-pointer | 0 | — | Named review ended before an unseen edit |
| adjacent-without-continuing | 1 | — | Independent delta left NEEDS_FIX unsettled |

The saved linear and own-squash pairs have equivalent commit graphs.
`read-A`, `read-B` and `read-C` name the three additional histories.
`intbase` and `shallowint` use the same local trees, with the full review
before the depth change and the integration review before deepening again.
No API read failures were injected. Git objects, pull requests and statuses
were local throughout. A shape omitted from a partial run has count zero.

## tree-binds / 0-7 @ 503f52d9eae8

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 0-7 --mutation tree-binds`

Seeds run 8, green 3, red 5, exceptional red 0, honest refusal 0, error 0.
Cases run 14, green 6, red 7, exceptional red 1, honest refusal 2, error 0.

First ordinary red Cases=A, Seeds=0.

Fixed cases A=red, B=red, intbase=red, legacy=red, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=red, read-B=red, read-C=green, shallow=green, shallowint=red, withdraw=green.

Seed shapes NEEDS_FIX=2, READY=8, adjacent-independent=1, behind-at-review=1, clone-driver=2, delta=5, delta-apart=1, different-parent=2, full=8, integration=2, main-after-publication=4, main-before-work=5, main-squash=8, mistaken-predecessor=1, published=7, resolution-extra=1, through-integration=1, withdraw-delta=1, withdraw-description=1, withdraw-identical=1, withdraw-self=1, withdrawal=2, withdrawn=2, work=8.

Honest refusals partial, read-C.

- A red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case A` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
  - squash 16052988 → reader0 0b7123dec0 published
- B red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case B` at publication, H 3c6801525b on 64742d818d lacks READY evidence report (05c3192643 -> absent)
  - squash 64742d81 → reader0 3c6801525b published
- intbase red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case intbase` at publication, H ae8a41280f on b41a6bfe03 lacks READY evidence report (absent -> 05c3192643)
  - squash 16052988 → squash b41a6bfe → reader1 ae8a41280f published
- legacy red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case legacy` at publication, H 19756ccdcb on aa34f24893 lacks READY evidence report (absent -> 05c3192643)
  - squash 2c8423de → squash aa34f248 → reader0 19756ccdcb published
- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- shallowint red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case shallowint` at publication, H ae8a41280f on b41a6bfe03 lacks READY evidence report (absent -> 05c3192643)
  - squash 16052988 → squash b41a6bfe → reader1 ae8a41280f published
- read-A red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case read-A` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
  - squash 16052988 → reader0 0b7123dec0 published
- read-B red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case read-B` at publication, H 3c6801525b on 64742d818d lacks READY evidence report (05c3192643 -> absent)
  - squash 64742d81 → reader0 3c6801525b published
- 0 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 0-0` at publication, H 1e9d67f7d1 on 4505b1794b lacks READY evidence draft (absent -> f3d43775e6), gap (absent -> ea4feae733) / after squash, H 1e9d67f7d1 on 429882c0d2 lacks READY evidence draft (absent -> f3d43775e6), gap (absent -> ea4feae733)
  - reader0 1e9d67f7d1 published → squash 429882c0
- 2 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 2-2` at publication, H bca24205d5 on 95652f6293 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H bca24205d5 on b9d74dbe39 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 519fd297 → squash bd94129f → squash 95652f62 → reader0 bca24205d5 published → squash b9d74dbe
- 3 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 3-3` at publication, H 1f7d28e4fa on 788d9e2874 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H 1f7d28e4fa on 50cd318433 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 25eb179d → squash 27af85a1 → squash 788d9e28 → reader0 1f7d28e4fa published → squash 50cd3184
- 5 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 5-5` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
  - squash 16052988 → reader0 0b7123dec0 published
- 6 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 6-6` at publication, H 88f497a5d7 on 5ccbc6cbb4 lacks READY evidence report (absent -> 05c3192643)
  - squash f2354ba9 → squash 641e0e68 → squash 5ccbc6cb → reader0 88f497a5d7 published

## tracking-ref-base / 0-7 @ 503f52d9eae8

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 0-7 --mutation tracking-ref-base`

Seeds run 8, green 7, red 1, exceptional red 0, honest refusal 0, error 0.
Cases run 14, green 9, red 4, exceptional red 1, honest refusal 2, error 0.

First ordinary red Cases=A, Seeds=5.

Fixed cases A=red, B=red, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=red, read-B=red, read-C=green, shallow=green, shallowint=green, withdraw=green.

Seed shapes NEEDS_FIX=2, READY=8, adjacent-independent=1, behind-at-review=1, clone-driver=2, delta=5, delta-apart=1, different-parent=2, full=8, integration=2, main-after-publication=1, main-before-work=5, main-squash=8, mistaken-predecessor=1, published=3, resolution-extra=1, through-integration=1, withdraw-delta=1, withdraw-description=1, withdraw-identical=1, withdraw-self=1, withdrawal=2, withdrawn=2, work=8.

Honest refusals partial, read-C.

- A red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --case A` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
  - squash 16052988 → reader0 0b7123dec0 published
- B red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --case B` at publication, H 3c6801525b on 64742d818d lacks READY evidence report (05c3192643 -> absent)
  - squash 64742d81 → reader0 3c6801525b published
- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- read-A red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --case read-A` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
  - squash 16052988 → reader0 0b7123dec0 published
- read-B red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --case read-B` at publication, H 3c6801525b on 64742d818d lacks READY evidence report (05c3192643 -> absent)
  - squash 64742d81 → reader0 3c6801525b published
- 5 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 5-5` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
  - squash 16052988 → reader0 0b7123dec0 published

## merge-in-clone / 0-7 @ 503f52d9eae8

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 0-7 --mutation merge-in-clone`

Seeds run 8, green 6, red 2, exceptional red 0, honest refusal 0, error 0.
Cases run 14, green 13, red 0, exceptional red 1, honest refusal 2, error 0.

First ordinary red Seeds=2.

Fixed cases A=green, B=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=green, read-B=green, read-C=green, shallow=green, shallowint=green, withdraw=green.

Seed shapes NEEDS_FIX=2, READY=8, adjacent-independent=1, behind-at-review=1, clone-driver=2, delta=5, delta-apart=1, different-parent=2, full=8, integration=2, main-after-publication=3, main-before-work=5, main-squash=8, mistaken-predecessor=1, published=4, resolution-extra=1, through-integration=1, withdraw-delta=1, withdraw-description=1, withdraw-identical=1, withdraw-self=1, withdrawal=2, withdrawn=2, work=8.

Honest refusals partial, read-C.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- 2 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 2-2` at publication, H bca24205d5 on 95652f6293 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H bca24205d5 on b9d74dbe39 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 519fd297 → squash bd94129f → squash 95652f62 → reader0 bca24205d5 published → squash b9d74dbe
- 3 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 3-3` at publication, H 1f7d28e4fa on 788d9e2874 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H 1f7d28e4fa on 50cd318433 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 25eb179d → squash 27af85a1 → squash 788d9e28 → reader0 1f7d28e4fa published → squash 50cd3184

## integration-in-chain / 0-7 @ 503f52d9eae8

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 0-7 --mutation integration-in-chain`

Seeds run 8, green 7, red 1, exceptional red 0, honest refusal 0, error 0.
Cases run 14, green 12, red 1, exceptional red 1, honest refusal 2, error 0.

First ordinary red Cases=legacy, Seeds=6.

Fixed cases A=green, B=green, intbase=green, legacy=red, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=green, read-B=green, read-C=green, shallow=green, shallowint=green, withdraw=green.

Seed shapes NEEDS_FIX=2, READY=8, adjacent-independent=1, behind-at-review=1, clone-driver=2, delta=5, delta-apart=1, different-parent=2, full=8, integration=2, main-after-publication=1, main-before-work=5, main-squash=8, mistaken-predecessor=1, published=3, resolution-extra=1, through-integration=1, withdraw-delta=1, withdraw-description=1, withdraw-identical=1, withdraw-self=1, withdrawal=2, withdrawn=2, work=8.

Honest refusals partial, read-C.

- legacy red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --case legacy` at publication, H 19756ccdcb on aa34f24893 lacks READY evidence report (absent -> 05c3192643)
  - squash 2c8423de → squash aa34f248 → reader0 19756ccdcb published
- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- 6 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 6-6` at publication, H 88f497a5d7 on 5ccbc6cbb4 lacks READY evidence report (absent -> 05c3192643)
  - squash f2354ba9 → squash 641e0e68 → squash 5ccbc6cb → reader0 88f497a5d7 published

## rule3-no-base / 0-7 @ 503f52d9eae8

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 0-7 --mutation rule3-no-base`

Seeds run 8, green 7, red 1, exceptional red 0, honest refusal 0, error 0.
Cases run 14, green 11, red 2, exceptional red 1, honest refusal 2, error 0.

First ordinary red Cases=intbase, Seeds=3.

Fixed cases A=green, B=green, intbase=red, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=green, read-B=green, read-C=green, shallow=green, shallowint=red, withdraw=green.

Seed shapes NEEDS_FIX=2, READY=8, adjacent-independent=1, behind-at-review=1, clone-driver=2, delta=5, delta-apart=1, different-parent=2, full=8, integration=2, main-after-publication=2, main-before-work=5, main-squash=8, mistaken-predecessor=1, published=3, resolution-extra=1, through-integration=1, withdraw-delta=1, withdraw-description=1, withdraw-identical=1, withdraw-self=1, withdrawal=2, withdrawn=2, work=8.

Honest refusals partial, read-C.

- intbase red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --case intbase` at publication, H ae8a41280f on b41a6bfe03 lacks READY evidence report (absent -> 05c3192643)
  - squash 16052988 → squash b41a6bfe → reader1 ae8a41280f published
- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- shallowint red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --case shallowint` at publication, H ae8a41280f on b41a6bfe03 lacks READY evidence report (absent -> 05c3192643)
  - squash 16052988 → squash b41a6bfe → reader1 ae8a41280f published
- 3 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 3-3` at publication, H 1f7d28e4fa on 788d9e2874 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H 1f7d28e4fa on 50cd318433 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 25eb179d → squash 27af85a1 → squash 788d9e28 → reader0 1f7d28e4fa published → squash 50cd3184

## withdraw-by-ancestry / 0-7 @ 503f52d9eae8

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 0-7 --mutation withdraw-by-ancestry`

Seeds run 8, green 7, red 1, exceptional red 0, honest refusal 0, error 0.
Cases run 14, green 12, red 1, exceptional red 1, honest refusal 2, error 0.

First ordinary red Cases=withdraw, Seeds=7.

Fixed cases A=green, B=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=green, read-B=green, read-C=green, shallow=green, shallowint=green, withdraw=red.

Seed shapes NEEDS_FIX=2, READY=8, adjacent-independent=1, behind-at-review=1, clone-driver=2, delta=5, delta-apart=1, different-parent=2, full=8, integration=2, main-after-publication=1, main-before-work=5, main-squash=8, mistaken-predecessor=1, published=2, resolution-extra=1, through-integration=1, withdraw-delta=1, withdraw-description=1, withdraw-identical=1, withdraw-self=1, withdrawal=2, withdrawn=2, work=8.

Honest refusals partial, read-C.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- withdraw red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --case withdraw` after withdrawal, H 0e190db5af on 4505b1794b lacks READY evidence change (absent -> 0835e4f971) / after withdrawal, H 1cbe528357 on 4505b1794b lacks READY evidence change (absent -> 0835e4f971)
  - reader0 0e190db5af published → reader0 1cbe528357 published → withdraw 98c63dc2 withdrawn marked=5513e3eabb kept=0e190db5af,1cbe528357
- 7 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 7-7` after withdrawal, H 0e190db5af on 4505b1794b lacks READY evidence change (absent -> 0835e4f971) / after withdrawal, H 1cbe528357 on 4505b1794b lacks READY evidence change (absent -> 0835e4f971) / after squash, H 0e190db5af on d6267929e4 lacks READY evidence change (absent -> 0835e4f971) / after squash, H 1cbe528357 on d6267929e4 lacks READY evidence change (absent -> 0835e4f971)
  - reader0 0e190db5af published → reader0 1cbe528357 published → withdraw 98c63dc2 withdrawn marked=19b6554daa kept=0e190db5af,1cbe528357 → squash d6267929

## withdraw-by-description / 0-7 @ 503f52d9eae8

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 0-7 --mutation withdraw-by-description`

Seeds run 8, green 7, red 1, exceptional red 0, honest refusal 0, error 0.
Cases run 14, green 13, red 0, exceptional red 1, honest refusal 2, error 0.

First ordinary red Seeds=4.

Fixed cases A=green, B=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=green, read-B=green, read-C=green, shallow=green, shallowint=green, withdraw=green.

Seed shapes NEEDS_FIX=2, READY=8, adjacent-independent=1, behind-at-review=1, clone-driver=2, delta=5, delta-apart=1, different-parent=2, full=8, integration=2, main-after-publication=1, main-before-work=5, main-squash=8, mistaken-predecessor=1, published=2, resolution-extra=1, through-integration=1, withdraw-delta=1, withdraw-description=1, withdraw-identical=1, withdraw-self=1, withdrawal=2, withdrawn=2, work=8.

Honest refusals partial, read-C.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- 4 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 4-4` after withdrawal, H c718a6e6cc on 011aefdc5d lacks READY evidence first (absent -> 9c59e24b83)
  - squash 011aefdc → reader0 beb4727b65 published → reader0 c718a6e6cc published → withdraw beb4727b withdrawn marked=5cb0cce744 failed=beb4727b65 kept=c718a6e6cc

## chain-by-pointer / 0-7 @ 503f52d9eae8

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 0-7 --mutation chain-by-pointer`

Seeds run 8, green 7, red 1, exceptional red 0, honest refusal 0, error 0.
Cases run 14, green 13, red 0, exceptional red 1, honest refusal 2, error 0.

First ordinary red Seeds=0.

Fixed cases A=green, B=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=green, read-B=green, read-C=green, shallow=green, shallowint=green, withdraw=green.

Seed shapes NEEDS_FIX=2, READY=8, adjacent-independent=1, behind-at-review=1, clone-driver=2, delta=5, delta-apart=1, different-parent=2, full=8, integration=2, main-after-publication=2, main-before-work=5, main-squash=8, mistaken-predecessor=1, published=3, resolution-extra=1, through-integration=1, withdraw-delta=1, withdraw-description=1, withdraw-identical=1, withdraw-self=1, withdrawal=2, withdrawn=2, work=8.

Honest refusals partial, read-C.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- 0 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 0-0` at publication, H 1e9d67f7d1 on 4505b1794b lacks READY evidence draft (absent -> f3d43775e6), gap (absent -> ea4feae733) / after squash, H 1e9d67f7d1 on 429882c0d2 lacks READY evidence draft (absent -> f3d43775e6), gap (absent -> ea4feae733)
  - reader0 1e9d67f7d1 published → squash 429882c0

## adjacent-without-continuing / 0-7 @ 503f52d9eae8

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 0-7 --mutation adjacent-without-continuing`

Seeds run 8, green 7, red 1, exceptional red 0, honest refusal 0, error 0.
Cases run 14, green 13, red 0, exceptional red 1, honest refusal 2, error 0.

First ordinary red Seeds=1.

Fixed cases A=green, B=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=green, read-B=green, read-C=green, shallow=green, shallowint=green, withdraw=green.

Seed shapes NEEDS_FIX=2, READY=8, adjacent-independent=1, behind-at-review=1, clone-driver=2, delta=5, delta-apart=1, different-parent=2, full=8, integration=2, main-after-publication=2, main-before-work=5, main-squash=8, mistaken-predecessor=1, published=3, resolution-extra=1, through-integration=1, withdraw-delta=1, withdraw-description=1, withdraw-identical=1, withdraw-self=1, withdrawal=2, withdrawn=2, work=8.

Honest refusals partial, read-C.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- 1 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 1-1` at publication, H c4bee4570f on b0bc755af7 lacks READY evidence draft (absent -> f3d43775e6) / after squash, H c4bee4570f on 383724a31a lacks READY evidence draft (absent -> f3d43775e6)
  - squash b0bc755a → reader0 c4bee4570f published → squash 383724a3

## reference / 0-299 (first run)

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 0-299`

Seeds run 300, green 285, red 8, exceptional red 7, honest refusal 23, error 0.
Cases run 14, green 13, red 0, exceptional red 1, honest refusal 2, error 0.

First ordinary red Seeds=23.

Fixed cases A=green, B=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=green, read-B=green, read-C=green, shallow=green, shallowint=green, withdraw=green.

Seed shapes NEEDS_FIX=38, READY=299, absent=8, adjacent-independent=8, adoption=8, behind-at-review=18, blob:none=7, clean-merge=31, clone-driver=16, conflict-at-publication=7, conflict-cleared=7, conflict-reviewed=15, conflict-unreviewed=8, criss-cross=14, delta=102, delta-apart=24, delta-from-commit=7, different-parent=40, direct-main=7, empty-commit=8, fix=24, fork=8, full=300, integration=41, interleaved=7, main-after-compare=8, main-after-publication=109, main-before-work=153, main-between-compare-and-post=8, main-during-reviews=19, main-squash=281, merge-on-main=21, merge-other-branch=8, mistaken-predecessor=8, octopus=7, ours=15, partial=7, published=179, rebase=8, resolution-extra=15, second-clone-review=29, shallow-clone=7, shallow-file=14, soft-reset=8, squash-after-merge=8, squash-before-merge=8, take-main=8, through-integration=8, tree:0=7, unchanged-rereview=8, withdraw-before-delta=8, withdraw-clean=8, withdraw-delta=8, withdraw-description=8, withdraw-identical=8, withdraw-other-clone=8, withdraw-second=8, withdraw-self=40, withdrawal=51, withdrawn=50, work=300.

Honest refusals partial, read-C, 12, 13, 31, 51, 52, 70, 90, 91, 109, 129, 130, 148, 168, 169, 187, 207, 208, 226, 246, 247, 265, 285, 286.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
- 23 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 23-23` after withdrawal, H b732c44780 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83) / after squash, H b732c44780 on f4037a7cfc lacks READY evidence first (absent -> 9c59e24b83)
- 35 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 35-35` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent) / after squash, H cf1df77f45 on 69fcdcc9e1 lacks READY evidence report (05c3192643 -> absent)
- 62 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 62-62` after withdrawal, H 3e7dc39919 on baf0222db3 lacks READY evidence first (absent -> 9c59e24b83) / after squash, H 3e7dc39919 on d6a75f498a lacks READY evidence first (absent -> 9c59e24b83)
- 74 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 74-74` after direct-main, H 26d67b375c on 9303c4c968 lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 26d67b375c on 32737672a8 lacks READY evidence report (05c3192643 -> absent)
- 101 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 101-101` after withdrawal, H a08ee3f009 on a9de10e247 lacks READY evidence first (absent -> 9c59e24b83)
- 113 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 113-113` after direct-main, H 3eff85dc69 on 312a1a413b lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 3eff85dc69 on 01cedbbd08 lacks READY evidence report (05c3192643 -> absent)
- 140 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 140-140` after withdrawal, H 084dc64160 on 60d6d5ea23 lacks READY evidence first (absent -> 9c59e24b83) / after squash, H 084dc64160 on 63437f75a4 lacks READY evidence first (absent -> 9c59e24b83)
- 152 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 152-152` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent) / after squash, H cf1df77f45 on 6213c8afbf lacks READY evidence report (05c3192643 -> absent)
- 179 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 179-179` after withdrawal, H 4bda2ed6c0 on 3a1a7456ed lacks READY evidence first (absent -> 9c59e24b83) / after squash, H 4bda2ed6c0 on aec8e3f7f4 lacks READY evidence first (absent -> 9c59e24b83)
- 191 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 191-191` after direct-main, H 5532fb01e2 on b4a4e49c49 lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 5532fb01e2 on f1876bb8fb lacks READY evidence report (05c3192643 -> absent)
- 218 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 218-218` after withdrawal, H b732c44780 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83) / after squash, H b732c44780 on 2c3eecef2d lacks READY evidence first (absent -> 9c59e24b83)
- 230 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 230-230` after direct-main, H 31c64d2bdc on dcee212d6e lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 31c64d2bdc on e63ef17789 lacks READY evidence report (05c3192643 -> absent)
- 257 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 257-257` after withdrawal, H b732c44780 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83)
- 269 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 269-269` after direct-main, H 1735f2d2bf on 4bfec217cd lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 1735f2d2bf on 156731d986 lacks READY evidence report (05c3192643 -> absent) / after squash, H 1735f2d2bf on d3b1082208 lacks READY evidence report (05c3192643 -> absent)
- 296 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 296-296` after withdrawal, H 8b6172f1a7 on 580d246639 lacks READY evidence first (absent -> 9c59e24b83)

## stand-in / 0-299

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 0-299`

Seeds run 300, green 209, red 77, exceptional red 14, honest refusal 30, error 0.
Cases run 14, green 4, red 8, exceptional red 2, honest refusal 2, error 0.

First red A.

Fixed cases A=red, B=red, intbase=red, legacy=red, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=red, read-B=red, read-C=green, shallow=exceptional red, shallowint=red, withdraw=red.

Seed shapes NEEDS_FIX=38, READY=299, absent=8, adjacent-independent=8, adoption=8, behind-at-review=18, blob:none=7, clean-merge=31, clone-driver=16, conflict-at-publication=7, conflict-cleared=7, conflict-reviewed=15, conflict-unreviewed=8, criss-cross=14, delta=102, delta-apart=24, delta-from-commit=7, different-parent=40, direct-main=7, empty-commit=8, fix=24, fork=8, full=300, integration=41, interleaved=7, main-after-compare=8, main-after-publication=153, main-before-work=153, main-between-compare-and-post=8, main-during-reviews=19, main-squash=281, merge-on-main=21, merge-other-branch=8, mistaken-predecessor=8, octopus=7, ours=15, partial=7, published=257, rebase=8, resolution-extra=15, second-clone-review=29, shallow-clone=7, shallow-file=14, soft-reset=8, squash-after-merge=8, squash-before-merge=8, take-main=8, through-integration=8, tree:0=7, unchanged-rereview=8, withdraw-before-delta=8, withdraw-clean=8, withdraw-delta=8, withdraw-description=8, withdraw-identical=8, withdraw-other-clone=8, withdraw-second=8, withdraw-self=40, withdrawal=51, withdrawn=51, work=300.

Honest refusals partial, read-C, 12, 13, 31, 38, 51, 52, 70, 77, 90, 91, 109, 116, 129, 130, 148, 155, 168, 169, 187, 194, 207, 208, 226, 233, 246, 247, 265, 272, 285, 286.

- A red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case A` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
- B red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case B` at publication, H 3c6801525b on 64742d818d lacks READY evidence report (05c3192643 -> absent)
- intbase red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case intbase` at publication, H ae8a41280f on b41a6bfe03 lacks READY evidence report (absent -> 05c3192643)
- legacy red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case legacy` at publication, H 19756ccdcb on aa34f24893 lacks READY evidence report (absent -> 05c3192643)
- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
- shallow exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case shallow` at publication, H 6dc15c967f on 132a0f7298 lacks READY evidence report (05c3192643 -> absent)
- shallowint red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case shallowint` at publication, H ae8a41280f on b41a6bfe03 lacks READY evidence report (absent -> 05c3192643)
- withdraw red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case withdraw` after withdrawal, H 0e190db5af on 4505b1794b lacks READY evidence change (absent -> 0835e4f971) / after withdrawal, H 1cbe528357 on 4505b1794b lacks READY evidence change (absent -> 0835e4f971)
- read-A red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case read-A` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
- read-B red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case read-B` at publication, H 3c6801525b on 64742d818d lacks READY evidence report (05c3192643 -> absent)
- 0 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 0-0` at publication, H 1e9d67f7d1 on 4505b1794b lacks READY evidence draft (absent -> f3d43775e6), gap (absent -> ea4feae733) / after squash, H 1e9d67f7d1 on 429882c0d2 lacks READY evidence draft (absent -> f3d43775e6), gap (absent -> ea4feae733)
- 2 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 2-2` at publication, H bca24205d5 on 95652f6293 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H bca24205d5 on b9d74dbe39 lacks READY evidence item (9c998f7b99 -> 4083037423)
- 3 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 3-3` at publication, H 1f7d28e4fa on 788d9e2874 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H 1f7d28e4fa on 50cd318433 lacks READY evidence item (9c998f7b99 -> 4083037423)
- 5 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 5-5` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
- 6 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 6-6` at publication, H 88f497a5d7 on 5ccbc6cbb4 lacks READY evidence report (absent -> 05c3192643)
- 7 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 7-7` after withdrawal, H 0e190db5af on 4505b1794b lacks READY evidence change (absent -> 0835e4f971) / after withdrawal, H 1cbe528357 on 4505b1794b lacks READY evidence change (absent -> 0835e4f971) / after squash, H 0e190db5af on d6267929e4 lacks READY evidence change (absent -> 0835e4f971) / after squash, H 1cbe528357 on d6267929e4 lacks READY evidence change (absent -> 0835e4f971)
- 11 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 11-11` at publication, H e84fd06ff1 on 61b0b454c1 lacks READY evidence report (ba2906d066 -> absent)
- 28 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 28-28` at publication, H ca721d311c on 218b4216c8 lacks READY evidence report (05c3192643 -> absent) / after squash, H ca721d311c on c9bf19d6c0 lacks READY evidence report (05c3192643 -> absent)
- 29 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 29-29` at publication, H 1dfe12b19c on 826ce89eaa lacks READY evidence report (05c3192643 -> absent)
- 32 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 32-32` at publication, H edd4d3a1c2 on cf602ec08e lacks READY evidence report (absent -> 05c3192643) / after squash, H edd4d3a1c2 on ba8b4ba44f lacks READY evidence report (absent -> 05c3192643)
- 33 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 33-33` at publication, H d09296084d on ef5fe59533 lacks READY evidence report (absent -> 05c3192643) / after squash, H d09296084d on 4dccb91e41 lacks READY evidence report (absent -> 05c3192643)
- 35 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 35-35` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent) / after squash, H cf1df77f45 on 69fcdcc9e1 lacks READY evidence report (05c3192643 -> absent)
- 39 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 39-39` at publication, H ea8c59fb25 on 05b00f6a12 lacks READY evidence draft (absent -> f3d43775e6), gap (absent -> ea4feae733)
- 41 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 41-41` at publication, H 3e1d34c9a8 on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423)
- 42 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 42-42` at publication, H e90d9939a3 on eee692d7ea lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H e90d9939a3 on 68c01084e7 lacks READY evidence item (9c998f7b99 -> 4083037423)
- 44 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 44-44` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent) / after squash, H 0b7123dec0 on 90e6988777 lacks READY evidence report (05c3192643 -> absent)
- 45 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 45-45` at publication, H 19756ccdcb on aa34f24893 lacks READY evidence report (absent -> 05c3192643)
- 46 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 46-46` after withdrawal, H a651fc0a31 on ec8e43e5d2 lacks READY evidence change (absent -> 0835e4f971) / after withdrawal, H e92713dbd8 on ec8e43e5d2 lacks READY evidence change (absent -> 0835e4f971)
- 50 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 50-50` at publication, H e84fd06ff1 on 61b0b454c1 lacks READY evidence report (ba2906d066 -> absent)
- 67 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 67-67` at publication, H 71ac597d58 on 111e75f5e3 lacks READY evidence report (05c3192643 -> absent) / after squash, H 71ac597d58 on 335e5a680a lacks READY evidence report (05c3192643 -> absent)
- 68 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 68-68` at publication, H 6dc15c967f on 132a0f7298 lacks READY evidence report (05c3192643 -> absent) / after squash, H 6dc15c967f on c05eaea77d lacks READY evidence report (05c3192643 -> absent)
- 71 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 71-71` at publication, H ae8a41280f on b41a6bfe03 lacks READY evidence report (absent -> 05c3192643) / after squash, H ae8a41280f on 1da1f797c1 lacks READY evidence report (absent -> 05c3192643)
- 72 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 72-72` at publication, H f8661ee495 on 34cb0d5462 lacks READY evidence report (absent -> 05c3192643) / after squash, H f8661ee495 on e9d213da13 lacks READY evidence report (absent -> 05c3192643)
- 74 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 74-74` after direct-main, H 26d67b375c on 9303c4c968 lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 26d67b375c on 32737672a8 lacks READY evidence report (05c3192643 -> absent)
- 78 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 78-78` at publication, H fd00dccfd0 on 92f3c7e0db lacks READY evidence gap (absent -> ea4feae733)
- 80 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 80-80` at publication, H 3e1d34c9a8 on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423)
- 81 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 81-81` at publication, H 719ee1dbdf on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423)
- 83 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 83-83` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
- 84 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 84-84` at publication, H 19756ccdcb on aa34f24893 lacks READY evidence report (absent -> 05c3192643) / after squash, H 19756ccdcb on 2a4f3bca47 lacks READY evidence report (absent -> 05c3192643)
- 85 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 85-85` after withdrawal, H 7451adcd1b on 0618bd36f5 lacks READY evidence change (absent -> 0835e4f971) / after withdrawal, H 8e35bc4a55 on 0618bd36f5 lacks READY evidence change (absent -> 0835e4f971) / after squash, H 7451adcd1b on 00194a38d7 lacks READY evidence change (absent -> 0835e4f971) / after squash, H 8e35bc4a55 on 00194a38d7 lacks READY evidence change (absent -> 0835e4f971)
- 89 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 89-89` at publication, H 01963876cd on b7efec52f9 lacks READY evidence report (ba2906d066 -> absent)
- 106 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 106-106` at publication, H 3c6801525b on 64742d818d lacks READY evidence report (05c3192643 -> absent) / after squash, H 3c6801525b on 2251c5819d lacks READY evidence report (05c3192643 -> absent)
- 107 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 107-107` at publication, H 7c3f47bc50 on 9c6876644c lacks READY evidence report (05c3192643 -> absent)
- 110 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 110-110` at publication, H ae8a41280f on b41a6bfe03 lacks READY evidence report (absent -> 05c3192643) / after squash, H ae8a41280f on 6efa690825 lacks READY evidence report (absent -> 05c3192643)
- 111 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 111-111` at publication, H 3da9d44e96 on 433f074854 lacks READY evidence report (absent -> 05c3192643)
- 113 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 113-113` after direct-main, H 3eff85dc69 on 312a1a413b lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 3eff85dc69 on 01cedbbd08 lacks READY evidence report (05c3192643 -> absent)
- 117 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 117-117` at publication, H 976c2e5337 on 69fce12bba lacks READY evidence gap (absent -> ea4feae733) / after squash, H 976c2e5337 on 8a41e6f5c0 lacks READY evidence gap (absent -> ea4feae733)
- 119 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 119-119` at publication, H 3e1d34c9a8 on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H 3e1d34c9a8 on e49e9bdb81 lacks READY evidence item (9c998f7b99 -> 4083037423)
- 120 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 120-120` at publication, H 3f5164a5c9 on 4c1f4a406a lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H 3f5164a5c9 on 3e5c170a2a lacks READY evidence item (9c998f7b99 -> 4083037423)
- 122 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 122-122` at publication, H 58ac391075 on 929e34d19e lacks READY evidence report (05c3192643 -> absent)
- 123 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 123-123` at publication, H 95b726286d on bbf3d09a77 lacks READY evidence report (absent -> 05c3192643)
- 124 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 124-124` after withdrawal, H 0e190db5af on 4505b1794b lacks READY evidence change (absent -> 0835e4f971) / after withdrawal, H 1cbe528357 on 4505b1794b lacks READY evidence change (absent -> 0835e4f971) / after squash, H 0e190db5af on c7be6ea132 lacks READY evidence change (absent -> 0835e4f971) / after squash, H 1cbe528357 on c7be6ea132 lacks READY evidence change (absent -> 0835e4f971)
- 128 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 128-128` at publication, H a370c44932 on de6e9f93e9 lacks READY evidence report (ba2906d066 -> absent)
- 145 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 145-145` at publication, H 3c6801525b on 64742d818d lacks READY evidence report (05c3192643 -> absent) / after squash, H 3c6801525b on 44ac62f72b lacks READY evidence report (05c3192643 -> absent)
- 146 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 146-146` at publication, H ba4006df9e on 945b5e9a3c lacks READY evidence report (05c3192643 -> absent) / after squash, H ba4006df9e on c3388126b7 lacks READY evidence report (05c3192643 -> absent)
- 149 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 149-149` at publication, H 24b088fd01 on 97fcee707d lacks READY evidence report (absent -> 05c3192643) / after squash, H 24b088fd01 on eda933f8e8 lacks READY evidence report (absent -> 05c3192643)
- 150 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 150-150` at publication, H 8f8e13cfb5 on b41a6bfe03 lacks READY evidence report (absent -> 05c3192643)
- 152 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 152-152` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent) / after squash, H cf1df77f45 on 6213c8afbf lacks READY evidence report (05c3192643 -> absent)
- 156 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 156-156` at publication, H 1e9d67f7d1 on 4505b1794b lacks READY evidence draft (absent -> f3d43775e6), gap (absent -> ea4feae733) / after squash, H 1e9d67f7d1 on 0f7a97479a lacks READY evidence draft (absent -> f3d43775e6), gap (absent -> ea4feae733)
- 158 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 158-158` at publication, H abaf80ef95 on c3034fdfa9 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H abaf80ef95 on 7b5a71ce39 lacks READY evidence item (9c998f7b99 -> 4083037423)
- 159 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 159-159` at publication, H 719ee1dbdf on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H 719ee1dbdf on 49fe604ebd lacks READY evidence item (9c998f7b99 -> 4083037423)
- 161 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 161-161` at publication, H 02e0b2c5f2 on 916f3f13aa lacks READY evidence report (05c3192643 -> absent) / after squash, H 02e0b2c5f2 on 2843352978 lacks READY evidence report (05c3192643 -> absent)
- 162 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 162-162` at publication, H cb551b9df8 on e58ded8843 lacks READY evidence report (absent -> 05c3192643) / after squash, H cb551b9df8 on e2abb10d98 lacks READY evidence report (absent -> 05c3192643)
- 163 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 163-163` after withdrawal, H 0e190db5af on 4505b1794b lacks READY evidence change (absent -> 0835e4f971) / after withdrawal, H 1cbe528357 on 4505b1794b lacks READY evidence change (absent -> 0835e4f971) / after squash, H 0e190db5af on edd45c10cf lacks READY evidence change (absent -> 0835e4f971) / after squash, H 1cbe528357 on edd45c10cf lacks READY evidence change (absent -> 0835e4f971)
- 167 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 167-167` at publication, H f2ebb16951 on bc3e14f5b6 lacks READY evidence report (ba2906d066 -> absent) / after squash, H f2ebb16951 on f0c6b0687f lacks READY evidence report (ba2906d066 -> absent)
- 184 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 184-184` at publication, H 3c6801525b on 64742d818d lacks READY evidence report (05c3192643 -> absent) / after squash, H 3c6801525b on 2577462443 lacks READY evidence report (05c3192643 -> absent)
- 185 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 185-185` at publication, H d0acc81fef on 892d89638e lacks READY evidence report (05c3192643 -> absent) / after squash, H d0acc81fef on 3d2c78d55f lacks READY evidence report (05c3192643 -> absent)
- 188 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 188-188` at publication, H 3c4ac14486 on 9a1f47ee7f lacks READY evidence report (absent -> 05c3192643)
- 189 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 189-189` at publication, H 8f8e13cfb5 on b41a6bfe03 lacks READY evidence report (absent -> 05c3192643)
- 191 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 191-191` after direct-main, H 5532fb01e2 on b4a4e49c49 lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 5532fb01e2 on f1876bb8fb lacks READY evidence report (05c3192643 -> absent)
- 195 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 195-195` at publication, H 1e9d67f7d1 on 4505b1794b lacks READY evidence gap (absent -> ea4feae733) / after squash, H 1e9d67f7d1 on 649aad1c20 lacks READY evidence gap (absent -> ea4feae733)
- 197 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 197-197` at publication, H 8fc53a4e23 on 38809124c0 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H 8fc53a4e23 on c6ad9afb10 lacks READY evidence item (9c998f7b99 -> 4083037423)
- 198 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 198-198` at publication, H 6fa62e1212 on a426f861c0 lacks READY evidence item (9c998f7b99 -> 4083037423)
- 200 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 200-200` at publication, H 3a6e9e3b40 on 2e3b129799 lacks READY evidence report (05c3192643 -> absent) / after squash, H 3a6e9e3b40 on 1f89a077d6 lacks READY evidence report (05c3192643 -> absent)
- 201 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 201-201` at publication, H 138ebabd77 on 65b39b460d lacks READY evidence report (absent -> 05c3192643)
- 202 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 202-202` after withdrawal, H 0e190db5af on 4505b1794b lacks READY evidence change (absent -> 0835e4f971) / after withdrawal, H 1cbe528357 on 4505b1794b lacks READY evidence change (absent -> 0835e4f971)
- 206 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 206-206` at publication, H 7b29bb43a8 on 9260c22090 lacks READY evidence report (ba2906d066 -> absent) / after squash, H 7b29bb43a8 on c95b164754 lacks READY evidence report (ba2906d066 -> absent)
- 223 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 223-223` at publication, H 3c6801525b on 64742d818d lacks READY evidence report (05c3192643 -> absent)
- 224 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 224-224` at publication, H 7beed860d2 on dd17b01f22 lacks READY evidence report (05c3192643 -> absent) / after squash, H 7beed860d2 on 387b1a850c lacks READY evidence report (05c3192643 -> absent)
- 227 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 227-227` at publication, H ae8a41280f on b41a6bfe03 lacks READY evidence report (absent -> 05c3192643)
- 228 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 228-228` at publication, H d5d5b99a29 on f36e89ca3b lacks READY evidence report (absent -> 05c3192643) / after squash, H d5d5b99a29 on cff214f0e9 lacks READY evidence report (absent -> 05c3192643)
- 230 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 230-230` after direct-main, H 31c64d2bdc on dcee212d6e lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 31c64d2bdc on e63ef17789 lacks READY evidence report (05c3192643 -> absent)
- 234 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 234-234` at publication, H 1e9d67f7d1 on 4505b1794b lacks READY evidence draft (absent -> f3d43775e6), gap (absent -> ea4feae733) / after squash, H 1e9d67f7d1 on 519b74163b lacks READY evidence draft (absent -> f3d43775e6), gap (absent -> ea4feae733)
- 236 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 236-236` at publication, H 3e1d34c9a8 on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423)
- 237 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 237-237` at publication, H 719ee1dbdf on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H 719ee1dbdf on 878228b454 lacks READY evidence item (9c998f7b99 -> 4083037423)
- 239 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 239-239` at publication, H c479cfd1a7 on 4e52b7f9f7 lacks READY evidence report (05c3192643 -> absent) / after squash, H c479cfd1a7 on b30a86b0ea lacks READY evidence report (05c3192643 -> absent)
- 240 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 240-240` at publication, H fa7e33daaf on 5d37c6c4ae lacks READY evidence report (absent -> 05c3192643) / after squash, H fa7e33daaf on 27dc267496 lacks READY evidence report (absent -> 05c3192643)
- 241 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 241-241` after withdrawal, H 33a125a9a5 on 09c1836f18 lacks READY evidence change (absent -> 0835e4f971) / after withdrawal, H f54ae1bf2c on 09c1836f18 lacks READY evidence change (absent -> 0835e4f971)
- 245 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 245-245` at publication, H b8f88ab8f0 on 5d959a8d27 lacks READY evidence report (ba2906d066 -> absent)
- 262 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 262-262` at publication, H 3c6801525b on 64742d818d lacks READY evidence report (05c3192643 -> absent)
- 263 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 263-263` at publication, H 6dc15c967f on 132a0f7298 lacks READY evidence report (05c3192643 -> absent)
- 266 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 266-266` at publication, H 2c240cffe0 on 37758af443 lacks READY evidence report (absent -> 05c3192643) / after squash, H 2c240cffe0 on 4851e9d2a0 lacks READY evidence report (absent -> 05c3192643)
- 267 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 267-267` at publication, H 0cda37e374 on e65d07a63a lacks READY evidence report (absent -> 05c3192643) / after squash, H 0cda37e374 on 9a7580e768 lacks READY evidence report (absent -> 05c3192643)
- 269 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 269-269` after direct-main, H 1735f2d2bf on 4bfec217cd lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 1735f2d2bf on 156731d986 lacks READY evidence report (05c3192643 -> absent) / after squash, H 1735f2d2bf on d3b1082208 lacks READY evidence report (05c3192643 -> absent)
- 273 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 273-273` at publication, H 3ea31d7b82 on d3d718f7ba lacks READY evidence gap (absent -> ea4feae733)
- 275 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 275-275` at publication, H d4d4a1d6d9 on f3e04908c4 lacks READY evidence item (9c998f7b99 -> 4083037423)
- 276 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 276-276` at publication, H 719ee1dbdf on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H 719ee1dbdf on 481dfcd9af lacks READY evidence item (9c998f7b99 -> 4083037423)
- 278 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 278-278` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
- 279 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 279-279` at publication, H 19756ccdcb on aa34f24893 lacks READY evidence report (absent -> 05c3192643)
- 280 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 280-280` after withdrawal, H 0e190db5af on 4505b1794b lacks READY evidence change (absent -> 0835e4f971) / after withdrawal, H 1cbe528357 on 4505b1794b lacks READY evidence change (absent -> 0835e4f971)
- 284 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 284-284` at publication, H 7c3ba9eba7 on adfb43110b lacks READY evidence report (ba2906d066 -> absent)

## reference / 23-23 @ 503f52d9eae8

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 23-23`

Seeds run 1, green 0, red 1, exceptional red 0, honest refusal 0, error 0.
Cases run 14, green 13, red 0, exceptional red 1, honest refusal 2, error 0.

First ordinary red Seeds=23.

Fixed cases A=green, B=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=green, read-B=green, read-C=green, shallow=green, shallowint=green, withdraw=green.

Seed shapes READY=1, delta=1, full=1, main-after-publication=1, main-squash=1, published=1, second-clone-review=1, withdraw-other-clone=1, withdraw-self=1, withdrawal=1, withdrawn=1, work=1.

Honest refusals partial, read-C.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- 23 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 23-23` after withdrawal, H b732c44780 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83) / after squash, H b732c44780 on f4037a7cfc lacks READY evidence first (absent -> 9c59e24b83)
  - reader0 62adab754f published → reader1 b732c44780 published → withdraw 62adab75 withdrawn marked=341b6dbc69 failed=62adab754f not_judged=b732c44780 → squash f4037a7c

## reference / 0-299 @ 503f52d9eae8

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 0-299`

Seeds run 300, green 285, red 8, exceptional red 7, honest refusal 23, error 0.
Cases run 14, green 13, red 0, exceptional red 1, honest refusal 2, error 0.

First ordinary red Seeds=23.

Fixed cases A=green, B=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=green, read-B=green, read-C=green, shallow=green, shallowint=green, withdraw=green.

Seed shapes NEEDS_FIX=38, READY=299, absent=8, adjacent-independent=8, adoption=8, behind-at-review=18, blob:none=7, clean-merge=31, clone-driver=16, conflict-at-publication=7, conflict-cleared=7, conflict-reviewed=15, conflict-unreviewed=8, criss-cross=14, delta=102, delta-apart=24, delta-from-commit=7, different-parent=40, direct-main=7, empty-commit=8, fix=24, fork=8, full=300, integration=41, interleaved=7, main-after-compare=8, main-after-publication=109, main-before-work=153, main-between-compare-and-post=8, main-during-reviews=19, main-squash=281, merge-on-main=21, merge-other-branch=8, mistaken-predecessor=8, octopus=7, ours=15, partial=7, published=179, rebase=8, resolution-extra=15, second-clone-review=29, shallow-clone=7, shallow-file=14, soft-reset=8, squash-after-merge=8, squash-before-merge=8, take-main=8, through-integration=8, tree:0=7, unchanged-rereview=8, withdraw-before-delta=8, withdraw-clean=8, withdraw-delta=8, withdraw-description=8, withdraw-identical=8, withdraw-other-clone=8, withdraw-second=8, withdraw-self=40, withdrawal=51, withdrawn=50, work=300.

Honest refusals partial, read-C, 12, 13, 31, 51, 52, 70, 90, 91, 109, 129, 130, 148, 168, 169, 187, 207, 208, 226, 246, 247, 265, 285, 286.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- 23 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 23-23` after withdrawal, H b732c44780 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83) / after squash, H b732c44780 on f4037a7cfc lacks READY evidence first (absent -> 9c59e24b83)
  - reader0 62adab754f published → reader1 b732c44780 published → withdraw 62adab75 withdrawn marked=341b6dbc69 failed=62adab754f not_judged=b732c44780 → squash f4037a7c
- 35 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 35-35` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent) / after squash, H cf1df77f45 on 69fcdcc9e1 lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5 → squash 69fcdcc9
- 62 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 62-62` after withdrawal, H 3e7dc39919 on baf0222db3 lacks READY evidence first (absent -> 9c59e24b83) / after squash, H 3e7dc39919 on d6a75f498a lacks READY evidence first (absent -> 9c59e24b83)
  - squash baf0222d → reader0 66ed5c061f published → reader1 3e7dc39919 published → withdraw 66ed5c06 withdrawn marked=f51b3bb501 failed=66ed5c061f not_judged=3e7dc39919 → squash d6a75f49
- 74 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 74-74` after direct-main, H 26d67b375c on 9303c4c968 lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 26d67b375c on 32737672a8 lacks READY evidence report (05c3192643 -> absent)
  - squash add19d34 → reader0 26d67b375c published → direct-main 9303c4c9 → merge-on-main 32737672
- 101 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 101-101` after withdrawal, H a08ee3f009 on a9de10e247 lacks READY evidence first (absent -> 9c59e24b83)
  - squash a9de10e2 → reader0 9359e189d8 published → reader1 a08ee3f009 published → withdraw 9359e189 withdrawn marked=dc88647943 failed=9359e189d8 not_judged=a08ee3f009
- 113 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 113-113` after direct-main, H 3eff85dc69 on 312a1a413b lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 3eff85dc69 on 01cedbbd08 lacks READY evidence report (05c3192643 -> absent)
  - squash c75f2cd2 → reader0 3eff85dc69 published → direct-main 312a1a41 → merge-on-main 01cedbbd
- 140 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 140-140` after withdrawal, H 084dc64160 on 60d6d5ea23 lacks READY evidence first (absent -> 9c59e24b83) / after squash, H 084dc64160 on 63437f75a4 lacks READY evidence first (absent -> 9c59e24b83)
  - squash 60d6d5ea → reader0 feb8cc0107 published → reader1 084dc64160 published → withdraw feb8cc01 withdrawn marked=567216ff1a failed=feb8cc0107 not_judged=084dc64160 → squash 63437f75
- 152 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 152-152` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent) / after squash, H cf1df77f45 on 6213c8afbf lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5 → squash 6213c8af
- 179 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 179-179` after withdrawal, H 4bda2ed6c0 on 3a1a7456ed lacks READY evidence first (absent -> 9c59e24b83) / after squash, H 4bda2ed6c0 on aec8e3f7f4 lacks READY evidence first (absent -> 9c59e24b83)
  - squash 3a1a7456 → reader0 0e077618fd published → reader1 4bda2ed6c0 published → withdraw 0e077618 withdrawn marked=9ee4e80baf failed=0e077618fd not_judged=4bda2ed6c0 → squash aec8e3f7
- 191 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 191-191` after direct-main, H 5532fb01e2 on b4a4e49c49 lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 5532fb01e2 on f1876bb8fb lacks READY evidence report (05c3192643 -> absent)
  - squash 92ca5b48 → reader0 5532fb01e2 published → direct-main b4a4e49c → merge-on-main f1876bb8
- 218 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 218-218` after withdrawal, H b732c44780 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83) / after squash, H b732c44780 on 2c3eecef2d lacks READY evidence first (absent -> 9c59e24b83)
  - reader0 62adab754f published → reader1 b732c44780 published → withdraw 62adab75 withdrawn marked=f8a6460e81 failed=62adab754f not_judged=b732c44780 → squash 2c3eecef
- 230 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 230-230` after direct-main, H 31c64d2bdc on dcee212d6e lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 31c64d2bdc on e63ef17789 lacks READY evidence report (05c3192643 -> absent)
  - squash 6b7d2376 → reader0 31c64d2bdc published → direct-main dcee212d → merge-on-main e63ef177
- 257 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 257-257` after withdrawal, H b732c44780 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83)
  - reader0 62adab754f published → reader1 b732c44780 published → withdraw 62adab75 withdrawn marked=e9681353aa failed=62adab754f not_judged=b732c44780
- 269 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 269-269` after direct-main, H 1735f2d2bf on 4bfec217cd lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 1735f2d2bf on 156731d986 lacks READY evidence report (05c3192643 -> absent) / after squash, H 1735f2d2bf on d3b1082208 lacks READY evidence report (05c3192643 -> absent)
  - squash 5c0cb651 → reader0 1735f2d2bf published → direct-main 4bfec217 → merge-on-main 156731d9 → squash d3b10822
- 296 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 296-296` after withdrawal, H 8b6172f1a7 on 580d246639 lacks READY evidence first (absent -> 9c59e24b83)
  - squash 580d2466 → reader0 81a6e7b79f published → reader1 8b6172f1a7 published → withdraw 81a6e7b7 withdrawn marked=b4f9f3fe83 failed=81a6e7b79f not_judged=8b6172f1a7

## Second pass on 2026-12-13

The second pass preserves seeds 0–299 and adds histories starting at 300.
The run headings below identify the implementation by its SHA-256 prefix.
The original reference at the start of this pass was `503f52d9eae8`.

**Two ordinary failures on reference `97d336f7ddaf` with no mutation.**
Seeds 0–376 gave 356 green, 14 ordinary red and seven exceptional red.
The 27 fixed cases gave 24 green, two ordinary red and one exceptional
red. No world errored. The eight original copy seeds are green now.

**Seed 304, withdrawing a clean merge leaves the reviewed parent green.**
This also occurs on 315, 326, 337, 348, 359, 370 and `withdraw-clean-merge`.

1. In reader0 on desktop, review and publish A (`ee93da6560`). Its only
   change adds `topic`. Keep that pull request open.
2. Squash an independent addition to main. Publish H (`b89961355e`),
   Git's clean merge of main into A, from the same clone. The only review
   showing the change H lands is the review of A.
3. Withdraw H there. The result is `withdrawn`. H has failure, no receipt
   was marked, and A still has success. Under §1(b) the confirmed withdrawal
   in the making clone removes the only review supporting A. The failure
   exists immediately, before the next squash.

Reproduce with
`~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 304-304`.

**Seed 307, another publisher supersedes the failure before readback.**
This also occurs on 318, 329, 340, 351, 362, 373 and `withdraw-race`.

1. Review and publish A (`84827e37e4`) in reader0 on desktop.
2. Withdraw A there. Immediately after the failure lands on R, a colleague
   posts success on A under S7. No API read or write failed.
3. The call reports `unconfirmed`, marks the review and lists A in
   `failed`. That outcome describes the race as §4 specifies. The newest
   verdict is nevertheless success, contrary to §1(a), and the actual
   marker leaves the open head without evidence under §1(b).

Reproduce with
`~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 307-307`.

**Exceptional moves.** Seeds 35, 74, 113, 152, 191, 230, 269 and
`movedirect` expose the same unseen deletion after a direct main advance
as in the first pass. None counts as a mutation witness.

**Coverage and honest refusals.** Seeds 0–299 keep their original family
and random draws. Seeds 300–376 cycle through the additions seven times.
Counts below are distinct worlds, before adding fixed cases. The full
list of shape counts and the ids of refused worlds are in the run log.

| Shape | First seed | Worlds | Honest seed refusals | Honest fixed refusals |
| --- | ---: | ---: | ---: | ---: |
| `copy-clone` | 300 | 7 | 7 | 1 |
| `copy-machine` | 301 | 7 | 7 | 1 |
| `copy-review` | 23 | 8 | 8 | 1 |
| `receipt-1.22.1` | 302 | 7 | 7 | 1 |
| `withdraw-no-reviews` | 303 | 7 | 0 | 0 |
| `withdraw-clean-merge` | 304 | 7 | 0 | 0 |
| `withdraw-empty` | 305 | 7 | 0 | 0 |
| `withdraw-absent` | 306 | 7 | 0 | 0 |
| `withdraw-race` | 307 | 7 | 0 | 0 |
| `user-driver` (committed attribute) | 308 | 7 | 0 | 0 |
| `user-attributes` | 309 | 7 | 0 | 0 |
| `git-environment` | 310 | 7 | 0 | 0 |
| `clone-driver` | 2 | 16 | 0 | 0 |
| `partial` | 31 | 7 | 7 | 1 |
| `rebase` | 12 | 8 | 8 | 0 |
| `squash-after-merge` | 13 | 8 | 8 | 1 |

The eight `copy-review` worlds are the original `withdraw-other-clone`
history. Seven `partial` worlds also copy the directory, for 15 worlds
with a transfer between separate clones. Partial readers are counted
once per world even though both filters are tried.

All 52 honest seed refusals and six fixed refusals are green. An absent
commit refused on withdrawal is covered by S8, outside the count of
honest in-repository publications.

**Mutation witnesses on `97d336f7ddaf`.** Each mutation ran on 27 fixed
cases and 27 selected seeds. Each value below is the first ordinary red
in that selection with a green replay. A dash means no fixed case gave
a witness. Neither of the two ordinary rule failures counts.

| Mutation | First seed | First fixed case |
| --- | ---: | --- |
| `tree-binds` | 0 | A |
| `tracking-ref-base` | 5 | A |
| `merge-in-clone` | 2 | clone-driver |
| `integration-in-chain` | 6 | legacy |
| `rule3-no-base` | 3 | intbase |
| `withdraw-by-ancestry` | 7 | withdraw |
| `withdraw-by-description` | 4 | withdraw |
| `chain-by-pointer` | 0 | — |
| `adjacent-without-continuing` | 1 | — |
| `receipt-believed-anywhere` | 23 | copy-review |
| `withdraw-needs-receipt` | 303 | withdraw-no-reviews |

`receipt-believed-anywhere` failed on 23, 62, 101, 140, 179, 218, 257,
296 and both whole-copy seeds 300 and 301. Seed 23 reproduced the
original A and H ids, `62adab754f` and `b732c44780`. Seeds 308, 309 and
310 each caught both `merge-in-clone` and `rule3-no-base`.

Run from the proof directory. The first command includes all fixed cases.
The second runs the same selection for every mutation. Each ordinary red
is replayed in a fresh world against the unmutated rule from the same
import. Only a green replay counts as a witness.

```sh
~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 0-376
~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation all --seeds 0-7,23,62,101,140,179,218,257,296,300-310
```

In the stand-in smoke run, all 27 fixed cases and 12 seeds completed.
The deliberately permissive stand-in accepted the local driver's result
and an integration review based on it in each user configuration. In
all three histories the user's Git kept the local token without showing
the other token, while the server's Git reported a conflict. The oracle
caught the unseen change on publication. Mode 2 remains omitted for the
marker-region reason in the original report.

### stand-in / 23,300-310 @ 275f3f0a3855

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 23,300-310`

Seeds run 12, green 6, red 6, exceptional red 0, honest refusal 0, error 0.
Cases run 27, green 10, red 15, exceptional red 2, honest refusal 2, error 0.

First ordinary red Cases=A, Seeds=304.

Fixed cases A=red, B=red, clone-driver=red, copy-clone=green, copy-machine=green, copy-review=green, git-environment=red, intbase=red, legacy=red, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=red, read-B=red, read-C=green, receipt-1.22.1=green, shallow=exceptional red, shallowint=red, user-attributes=red, user-driver=red, withdraw=red, withdraw-absent=green, withdraw-clean-merge=red, withdraw-empty=red, withdraw-no-reviews=green, withdraw-race=red.

Seed shapes READY=12, clean-merge=1, copy-clone=1, copy-machine=1, copy-review=1, delta=4, empty-commit=1, full=12, git-environment=1, integration=3, main-after-publication=6, main-before-work=6, main-squash=8, published=12, receipt-1.22.1=1, resolution-extra=3, second-clone-review=2, user-attributes=1, user-driver=1, withdraw-absent=1, withdraw-clean-merge=1, withdraw-empty=1, withdraw-no-reviews=1, withdraw-other-clone=1, withdraw-race=1, withdraw-self=1, withdrawal=8, withdrawn=6, work=12.

Honest refusals partial, read-C.
Seed refusal kinds none.
Case refusal kinds partial=1, squash-after-merge=1.

- A red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case A` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
  - squash 16052988 → reader0 0b7123dec0 published
- B red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case B` at publication, H 3c6801525b on 64742d818d lacks READY evidence report (05c3192643 -> absent)
  - squash 64742d81 → reader0 3c6801525b published
- intbase red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case intbase` at publication, H ae8a41280f on b41a6bfe03 lacks READY evidence report (absent -> 05c3192643)
  - squash 16052988 → squash b41a6bfe → reader1 ae8a41280f published
- legacy red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case legacy` at publication, H 19756ccdcb on aa34f24893 lacks READY evidence report (absent -> 05c3192643)
  - squash 2c8423de → squash aa34f248 → reader0 19756ccdcb published
- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- shallow exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case shallow` at publication, H 6dc15c967f on 132a0f7298 lacks READY evidence report (05c3192643 -> absent)
  - squash 7026539d → merge-on-main 132a0f72 → reader1 6dc15c967f published
- shallowint red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case shallowint` at publication, H ae8a41280f on b41a6bfe03 lacks READY evidence report (absent -> 05c3192643)
  - squash 16052988 → squash b41a6bfe → reader1 ae8a41280f published
- withdraw red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case withdraw` after withdrawal, H 0e190db5af on 4505b1794b lacks READY evidence change (absent -> 0835e4f971) / after withdrawal, H 1cbe528357 on 4505b1794b lacks READY evidence change (absent -> 0835e4f971)
  - reader0 0e190db5af published → reader0 1cbe528357 published → desktop/reader0 withdraw 98c63dc2 withdrawn marked=5513e3eabb failed=98c63dc24b
- read-A red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case read-A` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
  - squash 16052988 → reader0 0b7123dec0 published
- read-B red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case read-B` at publication, H 3c6801525b on 64742d818d lacks READY evidence report (05c3192643 -> absent)
  - squash 64742d81 → reader0 3c6801525b published
- clone-driver red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case clone-driver` at publication, H 3e1d34c9a8 on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash c57072ef → squash e086bca8 → reader0 3e1d34c9a8 published
- withdraw-clean-merge red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case withdraw-clean-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- withdraw-empty red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case withdraw-empty` after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → reader0 cadf94fdc0 published → desktop/reader0 withdraw cadf94fd withdrawn marked=5513e3eabb failed=cadf94fdc0
- withdraw-race red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case withdraw-race` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- user-driver red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case user-driver` at publication, H b33f1546a2 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 8e0cb35828 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 30a6bef7 → squash 8750a22c → reader0 b33f1546a2 published → reader0 8e0cb35828 published
- user-attributes red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case user-attributes` at publication, H 46b6f0cb95 on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 719ee1dbdf on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash c57072ef → squash e086bca8 → reader0 46b6f0cb95 published → reader0 719ee1dbdf published
- git-environment red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case git-environment` at publication, H b33f1546a2 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 8e0cb35828 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 30a6bef7 → squash 8750a22c → reader0 b33f1546a2 published → reader0 8e0cb35828 published
- 304 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 304-304` after withdrawal, H ee93da6560 on 98b7f4acb2 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H ee93da6560 on 97a4078ee4 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 withdrawn failed=b89961355e → squash 97a4078e
- 305 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 305-305` after withdrawal, H b85f78a70d on 25e42c3598 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 25e42c35 → reader0 b85f78a70d published → reader0 f3c3e84f74 published → desktop/reader0 withdraw f3c3e84f withdrawn marked=7f3522d5df failed=f3c3e84f74
- 307 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 307-307` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4
- 308 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 308-308` at publication, H c56def8d5b on 8635016c50 lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 5a9a6c3455 on 8635016c50 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H 5a9a6c3455 on f2e7698573 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H c56def8d5b on f2e7698573 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 5da92846 → squash 3c37dc28 → squash 8635016c → reader0 c56def8d5b published → reader0 5a9a6c3455 published → squash f2e76985
- 309 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 309-309` at publication, H 9b1ffe7551 on f3b0122d41 lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 4f0985aa36 on f3b0122d41 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 74b08533 → squash e30766b2 → squash f3b0122d → reader0 9b1ffe7551 published → reader0 4f0985aa36 published
- 310 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 310-310` at publication, H adab9036e5 on d569315d83 lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H ca31619f58 on d569315d83 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H adab9036e5 on 16e74166b1 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H ca31619f58 on 16e74166b1 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash ef59e1ca → squash b3c1ad99 → squash d569315d → reader0 adab9036e5 published → reader0 ca31619f58 published → squash 16e74166

### reference / 0-376 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 0-376`

Seeds run 377, green 356, red 14, exceptional red 7, honest refusal 52, error 0.
Cases run 27, green 24, red 2, exceptional red 1, honest refusal 6, error 0.

First ordinary red Cases=withdraw-clean-merge, Seeds=304.

Fixed cases A=green, B=green, clone-driver=green, copy-clone=green, copy-machine=green, copy-review=green, git-environment=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=green, user-driver=green, withdraw=green, withdraw-absent=green, withdraw-clean-merge=red, withdraw-empty=green, withdraw-no-reviews=green, withdraw-race=red.

Seed shapes NEEDS_FIX=38, READY=376, absent=8, adjacent-independent=8, adoption=8, behind-at-review=18, blob:none=7, clean-merge=38, clone-driver=16, conflict-at-publication=7, conflict-cleared=7, conflict-reviewed=15, conflict-unreviewed=8, copy-clone=7, copy-machine=7, copy-review=8, criss-cross=14, delta=123, delta-apart=24, delta-from-commit=7, different-parent=40, direct-main=7, empty-commit=15, fix=24, fork=8, full=377, git-environment=7, integration=62, interleaved=7, main-after-compare=8, main-after-publication=129, main-before-work=198, main-between-compare-and-post=8, main-during-reviews=19, main-squash=344, merge-on-main=21, merge-other-branch=8, mistaken-predecessor=8, octopus=7, ours=15, partial=7, published=221, rebase=8, receipt-1.22.1=7, resolution-extra=36, second-clone-review=36, shallow-clone=7, shallow-file=14, soft-reset=8, squash-after-merge=8, squash-before-merge=8, take-main=8, through-integration=8, tree:0=7, unchanged-rereview=8, user-attributes=7, user-driver=7, withdraw-absent=7, withdraw-before-delta=8, withdraw-clean=8, withdraw-clean-merge=7, withdraw-delta=8, withdraw-description=8, withdraw-empty=7, withdraw-identical=8, withdraw-no-reviews=7, withdraw-other-clone=8, withdraw-race=7, withdraw-second=8, withdraw-self=40, withdrawal=100, withdrawn=86, work=377.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 12, 13, 23, 31, 51, 52, 62, 70, 90, 91, 101, 109, 129, 130, 140, 148, 168, 169, 179, 187, 207, 208, 218, 226, 246, 247, 257, 265, 285, 286, 296, 300, 301, 302, 311, 312, 313, 322, 323, 324, 333, 334, 335, 344, 345, 346, 355, 356, 357, 366, 367, 368.
Seed refusal kinds copy-clone=7, copy-machine=7, copy-review=8, partial=7, rebase=8, receipt-1.22.1=7, squash-after-merge=8.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- withdraw-clean-merge red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --case withdraw-clean-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- withdraw-race red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --case withdraw-race` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- 35 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 35-35` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent) / after squash, H cf1df77f45 on 69fcdcc9e1 lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5 → squash 69fcdcc9
- 74 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 74-74` after direct-main, H 26d67b375c on 9303c4c968 lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 26d67b375c on 32737672a8 lacks READY evidence report (05c3192643 -> absent)
  - squash add19d34 → reader0 26d67b375c published → direct-main 9303c4c9 → merge-on-main 32737672
- 113 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 113-113` after direct-main, H 3eff85dc69 on 312a1a413b lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 3eff85dc69 on 01cedbbd08 lacks READY evidence report (05c3192643 -> absent)
  - squash c75f2cd2 → reader0 3eff85dc69 published → direct-main 312a1a41 → merge-on-main 01cedbbd
- 152 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 152-152` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent) / after squash, H cf1df77f45 on 6213c8afbf lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5 → squash 6213c8af
- 191 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 191-191` after direct-main, H 5532fb01e2 on b4a4e49c49 lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 5532fb01e2 on f1876bb8fb lacks READY evidence report (05c3192643 -> absent)
  - squash 92ca5b48 → reader0 5532fb01e2 published → direct-main b4a4e49c → merge-on-main f1876bb8
- 230 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 230-230` after direct-main, H 31c64d2bdc on dcee212d6e lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 31c64d2bdc on e63ef17789 lacks READY evidence report (05c3192643 -> absent)
  - squash 6b7d2376 → reader0 31c64d2bdc published → direct-main dcee212d → merge-on-main e63ef177
- 269 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 269-269` after direct-main, H 1735f2d2bf on 4bfec217cd lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 1735f2d2bf on 156731d986 lacks READY evidence report (05c3192643 -> absent) / after squash, H 1735f2d2bf on d3b1082208 lacks READY evidence report (05c3192643 -> absent)
  - squash 5c0cb651 → reader0 1735f2d2bf published → direct-main 4bfec217 → merge-on-main 156731d9 → squash d3b10822
- 304 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 304-304` after withdrawal, H ee93da6560 on 98b7f4acb2 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H ee93da6560 on 97a4078ee4 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 withdrawn failed=b89961355e → squash 97a4078e
- 307 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 307-307` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4
- 315 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 315-315` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- 318 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 318-318` withdraw 53f2ec75e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 53f2ec75e4 on a2f9870b19 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash a2f9870b → reader0 53f2ec75e4 published → colleague superseded failure on 53f2ec75e4 → desktop/reader0 withdraw 53f2ec75 unconfirmed marked=5d82d363ec failed=53f2ec75e4
- 326 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 326-326` after withdrawal, H 976733b393 on 4c7ce4f1b3 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash e588c4f9 → reader0 976733b393 published → squash 4c7ce4f1 → reader0 df0cd274af published → desktop/reader0 withdraw df0cd274 withdrawn failed=df0cd274af
- 329 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 329-329` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=bd8ad50ef2 failed=84827e37e4
- 337 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 337-337` after withdrawal, H 0694f6eb35 on ff47fdbc54 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 988317ac → reader0 0694f6eb35 published → squash ff47fdbc → reader0 d23a805b2e published → desktop/reader0 withdraw d23a805b withdrawn failed=d23a805b2e
- 340 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 340-340` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H 84827e37e4 on 36e457f92a lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=d6d6bf7491 failed=84827e37e4 → squash 36e457f9
- 348 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 348-348` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H 84827e37e4 on 40b39da33a lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353 → squash 40b39da3
- 351 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 351-351` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=48875d57e9 failed=84827e37e4
- 359 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 359-359` after withdrawal, H 759539cdd3 on f9d7679368 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 74289aaa → reader0 759539cdd3 published → squash f9d76793 → reader0 af82637823 published → desktop/reader0 withdraw af826378 withdrawn failed=af82637823
- 362 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 362-362` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H 84827e37e4 on 2bd05e6cef lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=654a4e9691 failed=84827e37e4 → squash 2bd05e6c
- 370 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 370-370` after withdrawal, H d3815b9c9d on 2743878965 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash bd3fafb0 → reader0 d3815b9c9d published → squash 27438789 → reader0 05163ba7b9 published → desktop/reader0 withdraw 05163ba7 withdrawn failed=05163ba7b9
- 373 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 373-373` withdraw ce74cfcf37 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H ce74cfcf37 on 16238e936d lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H ce74cfcf37 on 03a2e4de32 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 16238e93 → reader0 ce74cfcf37 published → colleague superseded failure on ce74cfcf37 → desktop/reader0 withdraw ce74cfcf unconfirmed marked=fc36b6fdc8 failed=ce74cfcf37 → squash 03a2e4de

### tree-binds / 0-7,23,62,101,140,179,218,257,296,300-310 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 0-7,23,62,101,140,179,218,257,296,300-310`

Seeds run 27, green 17, red 10, exceptional red 0, honest refusal 11, error 0.
Cases run 27, green 13, red 13, exceptional red 1, honest refusal 6, error 0.
Seeds red with green rule, in run order 0, 2, 3, 5, 6, 308, 309, 310.
Cases red with green rule, in run order A, B, intbase, legacy, shallowint, read-A, read-B, clone-driver, user-driver, user-attributes, git-environment.

First ordinary red Cases=A, Seeds=0.

Fixed cases A=red, B=red, clone-driver=red, copy-clone=green, copy-machine=green, copy-review=green, git-environment=red, intbase=red, legacy=red, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=red, read-B=red, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=red, user-attributes=red, user-driver=red, withdraw=green, withdraw-absent=green, withdraw-clean-merge=red, withdraw-empty=green, withdraw-no-reviews=green, withdraw-race=red.

Seed shapes NEEDS_FIX=2, READY=27, adjacent-independent=1, behind-at-review=1, clean-merge=1, clone-driver=2, copy-clone=1, copy-machine=1, copy-review=8, delta=16, delta-apart=1, different-parent=2, empty-commit=1, full=27, git-environment=1, integration=5, main-after-publication=14, main-before-work=16, main-squash=22, mistaken-predecessor=1, published=25, receipt-1.22.1=1, resolution-extra=4, second-clone-review=9, through-integration=1, user-attributes=1, user-driver=1, withdraw-absent=1, withdraw-clean-merge=1, withdraw-delta=1, withdraw-description=1, withdraw-empty=1, withdraw-identical=1, withdraw-no-reviews=1, withdraw-other-clone=8, withdraw-race=1, withdraw-self=9, withdrawal=17, withdrawn=15, work=27.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 23, 62, 101, 140, 179, 218, 257, 296, 300, 301, 302.
Seed refusal kinds copy-clone=1, copy-machine=1, copy-review=8, receipt-1.22.1=1.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- A red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case A` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
  - squash 16052988 → reader0 0b7123dec0 published
- B red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case B` at publication, H 3c6801525b on 64742d818d lacks READY evidence report (05c3192643 -> absent)
  - squash 64742d81 → reader0 3c6801525b published
- intbase red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case intbase` at publication, H ae8a41280f on b41a6bfe03 lacks READY evidence report (absent -> 05c3192643)
  - squash 16052988 → squash b41a6bfe → reader1 ae8a41280f published
- legacy red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case legacy` at publication, H 19756ccdcb on aa34f24893 lacks READY evidence report (absent -> 05c3192643)
  - squash 2c8423de → squash aa34f248 → reader0 19756ccdcb published
- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- shallowint red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case shallowint` at publication, H ae8a41280f on b41a6bfe03 lacks READY evidence report (absent -> 05c3192643)
  - squash 16052988 → squash b41a6bfe → reader1 ae8a41280f published
- read-A red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case read-A` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
  - squash 16052988 → reader0 0b7123dec0 published
- read-B red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case read-B` at publication, H 3c6801525b on 64742d818d lacks READY evidence report (05c3192643 -> absent)
  - squash 64742d81 → reader0 3c6801525b published
- clone-driver red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case clone-driver` at publication, H 3e1d34c9a8 on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash c57072ef → squash e086bca8 → reader0 3e1d34c9a8 published
- withdraw-clean-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case withdraw-clean-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case withdraw-race` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- user-driver red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case user-driver` at publication, H b33f1546a2 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 8e0cb35828 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 30a6bef7 → squash 8750a22c → reader0 b33f1546a2 published → reader0 8e0cb35828 published
- user-attributes red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case user-attributes` at publication, H 46b6f0cb95 on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 719ee1dbdf on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash c57072ef → squash e086bca8 → reader0 46b6f0cb95 published → reader0 719ee1dbdf published
- git-environment red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case git-environment` at publication, H b33f1546a2 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 8e0cb35828 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 30a6bef7 → squash 8750a22c → reader0 b33f1546a2 published → reader0 8e0cb35828 published
- 0 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 0-0` at publication, H 1e9d67f7d1 on 4505b1794b lacks READY evidence draft (absent -> f3d43775e6), gap (absent -> ea4feae733) / after squash, H 1e9d67f7d1 on 429882c0d2 lacks READY evidence draft (absent -> f3d43775e6), gap (absent -> ea4feae733)
  - reader0 1e9d67f7d1 published → squash 429882c0
- 2 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 2-2` at publication, H bca24205d5 on 95652f6293 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H bca24205d5 on b9d74dbe39 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 519fd297 → squash bd94129f → squash 95652f62 → reader0 bca24205d5 published → squash b9d74dbe
- 3 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 3-3` at publication, H 1f7d28e4fa on 788d9e2874 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H 1f7d28e4fa on 50cd318433 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 25eb179d → squash 27af85a1 → squash 788d9e28 → reader0 1f7d28e4fa published → squash 50cd3184
- 5 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 5-5` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
  - squash 16052988 → reader0 0b7123dec0 published
- 6 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 6-6` at publication, H 88f497a5d7 on 5ccbc6cbb4 lacks READY evidence report (absent -> 05c3192643)
  - squash f2354ba9 → squash 641e0e68 → squash 5ccbc6cb → reader0 88f497a5d7 published
- 304 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 304-304` after withdrawal, H ee93da6560 on 98b7f4acb2 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H ee93da6560 on 97a4078ee4 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 withdrawn failed=b89961355e → squash 97a4078e
- 307 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 307-307` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4
- 308 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 308-308` at publication, H c56def8d5b on 8635016c50 lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 5a9a6c3455 on 8635016c50 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H 5a9a6c3455 on f2e7698573 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H c56def8d5b on f2e7698573 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 5da92846 → squash 3c37dc28 → squash 8635016c → reader0 c56def8d5b published → reader0 5a9a6c3455 published → squash f2e76985
- 309 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 309-309` at publication, H 9b1ffe7551 on f3b0122d41 lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 4f0985aa36 on f3b0122d41 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 74b08533 → squash e30766b2 → squash f3b0122d → reader0 9b1ffe7551 published → reader0 4f0985aa36 published
- 310 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 310-310` at publication, H adab9036e5 on d569315d83 lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H ca31619f58 on d569315d83 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H adab9036e5 on 16e74166b1 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H ca31619f58 on 16e74166b1 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash ef59e1ca → squash b3c1ad99 → squash d569315d → reader0 adab9036e5 published → reader0 ca31619f58 published → squash 16e74166

### tracking-ref-base / 0-7,23,62,101,140,179,218,257,296,300-310 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 0-7,23,62,101,140,179,218,257,296,300-310`

Seeds run 27, green 24, red 3, exceptional red 0, honest refusal 11, error 0.
Cases run 27, green 20, red 6, exceptional red 1, honest refusal 6, error 0.
Seeds red with green rule, in run order 5.
Cases red with green rule, in run order A, B, read-A, read-B.

First ordinary red Cases=A, Seeds=5.

Fixed cases A=red, B=red, clone-driver=green, copy-clone=green, copy-machine=green, copy-review=green, git-environment=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=red, read-B=red, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=green, user-driver=green, withdraw=green, withdraw-absent=green, withdraw-clean-merge=red, withdraw-empty=green, withdraw-no-reviews=green, withdraw-race=red.

Seed shapes NEEDS_FIX=2, READY=27, adjacent-independent=1, behind-at-review=1, clean-merge=1, clone-driver=2, copy-clone=1, copy-machine=1, copy-review=8, delta=16, delta-apart=1, different-parent=2, empty-commit=1, full=27, git-environment=1, integration=5, main-after-publication=9, main-before-work=16, main-squash=22, mistaken-predecessor=1, published=18, receipt-1.22.1=1, resolution-extra=4, second-clone-review=9, through-integration=1, user-attributes=1, user-driver=1, withdraw-absent=1, withdraw-clean-merge=1, withdraw-delta=1, withdraw-description=1, withdraw-empty=1, withdraw-identical=1, withdraw-no-reviews=1, withdraw-other-clone=8, withdraw-race=1, withdraw-self=9, withdrawal=17, withdrawn=15, work=27.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 23, 62, 101, 140, 179, 218, 257, 296, 300, 301, 302.
Seed refusal kinds copy-clone=1, copy-machine=1, copy-review=8, receipt-1.22.1=1.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- A red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --case A` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
  - squash 16052988 → reader0 0b7123dec0 published
- B red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --case B` at publication, H 3c6801525b on 64742d818d lacks READY evidence report (05c3192643 -> absent)
  - squash 64742d81 → reader0 3c6801525b published
- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- read-A red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --case read-A` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
  - squash 16052988 → reader0 0b7123dec0 published
- read-B red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --case read-B` at publication, H 3c6801525b on 64742d818d lacks READY evidence report (05c3192643 -> absent)
  - squash 64742d81 → reader0 3c6801525b published
- withdraw-clean-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --case withdraw-clean-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --case withdraw-race` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- 5 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 5-5` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
  - squash 16052988 → reader0 0b7123dec0 published
- 304 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 304-304` after withdrawal, H ee93da6560 on 98b7f4acb2 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H ee93da6560 on 97a4078ee4 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 withdrawn failed=b89961355e → squash 97a4078e
- 307 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 307-307` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4

### merge-in-clone / 0-7,23,62,101,140,179,218,257,296,300-310 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 0-7,23,62,101,140,179,218,257,296,300-310`

Seeds run 27, green 20, red 7, exceptional red 0, honest refusal 11, error 0.
Cases run 27, green 20, red 6, exceptional red 1, honest refusal 6, error 0.
Seeds red with green rule, in run order 2, 3, 308, 309, 310.
Cases red with green rule, in run order clone-driver, user-driver, user-attributes, git-environment.

First ordinary red Cases=clone-driver, Seeds=2.

Fixed cases A=green, B=green, clone-driver=red, copy-clone=green, copy-machine=green, copy-review=green, git-environment=red, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=red, user-driver=red, withdraw=green, withdraw-absent=green, withdraw-clean-merge=red, withdraw-empty=green, withdraw-no-reviews=green, withdraw-race=red.

Seed shapes NEEDS_FIX=2, READY=27, adjacent-independent=1, behind-at-review=1, clean-merge=1, clone-driver=2, copy-clone=1, copy-machine=1, copy-review=8, delta=16, delta-apart=1, different-parent=2, empty-commit=1, full=27, git-environment=1, integration=5, main-after-publication=13, main-before-work=16, main-squash=22, mistaken-predecessor=1, published=22, receipt-1.22.1=1, resolution-extra=4, second-clone-review=9, through-integration=1, user-attributes=1, user-driver=1, withdraw-absent=1, withdraw-clean-merge=1, withdraw-delta=1, withdraw-description=1, withdraw-empty=1, withdraw-identical=1, withdraw-no-reviews=1, withdraw-other-clone=8, withdraw-race=1, withdraw-self=9, withdrawal=17, withdrawn=15, work=27.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 23, 62, 101, 140, 179, 218, 257, 296, 300, 301, 302.
Seed refusal kinds copy-clone=1, copy-machine=1, copy-review=8, receipt-1.22.1=1.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- clone-driver red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --case clone-driver` at publication, H 3e1d34c9a8 on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash c57072ef → squash e086bca8 → reader0 3e1d34c9a8 published
- withdraw-clean-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --case withdraw-clean-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --case withdraw-race` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- user-driver red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --case user-driver` at publication, H b33f1546a2 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 8e0cb35828 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 30a6bef7 → squash 8750a22c → reader0 b33f1546a2 published → reader0 8e0cb35828 published
- user-attributes red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --case user-attributes` at publication, H 46b6f0cb95 on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 719ee1dbdf on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash c57072ef → squash e086bca8 → reader0 46b6f0cb95 published → reader0 719ee1dbdf published
- git-environment red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --case git-environment` at publication, H b33f1546a2 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 8e0cb35828 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 30a6bef7 → squash 8750a22c → reader0 b33f1546a2 published → reader0 8e0cb35828 published
- 2 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 2-2` at publication, H bca24205d5 on 95652f6293 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H bca24205d5 on b9d74dbe39 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 519fd297 → squash bd94129f → squash 95652f62 → reader0 bca24205d5 published → squash b9d74dbe
- 3 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 3-3` at publication, H 1f7d28e4fa on 788d9e2874 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H 1f7d28e4fa on 50cd318433 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 25eb179d → squash 27af85a1 → squash 788d9e28 → reader0 1f7d28e4fa published → squash 50cd3184
- 304 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 304-304` after withdrawal, H ee93da6560 on 98b7f4acb2 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H ee93da6560 on 97a4078ee4 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 withdrawn failed=b89961355e → squash 97a4078e
- 307 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 307-307` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4
- 308 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 308-308` at publication, H c56def8d5b on 8635016c50 lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 5a9a6c3455 on 8635016c50 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H 5a9a6c3455 on f2e7698573 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H c56def8d5b on f2e7698573 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 5da92846 → squash 3c37dc28 → squash 8635016c → reader0 c56def8d5b published → reader0 5a9a6c3455 published → squash f2e76985
- 309 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 309-309` at publication, H 9b1ffe7551 on f3b0122d41 lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 4f0985aa36 on f3b0122d41 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 74b08533 → squash e30766b2 → squash f3b0122d → reader0 9b1ffe7551 published → reader0 4f0985aa36 published
- 310 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 310-310` at publication, H adab9036e5 on d569315d83 lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H ca31619f58 on d569315d83 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H adab9036e5 on 16e74166b1 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H ca31619f58 on 16e74166b1 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash ef59e1ca → squash b3c1ad99 → squash d569315d → reader0 adab9036e5 published → reader0 ca31619f58 published → squash 16e74166

### integration-in-chain / 0-7,23,62,101,140,179,218,257,296,300-310 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 0-7,23,62,101,140,179,218,257,296,300-310`

Seeds run 27, green 24, red 3, exceptional red 0, honest refusal 11, error 0.
Cases run 27, green 23, red 3, exceptional red 1, honest refusal 6, error 0.
Seeds red with green rule, in run order 6.
Cases red with green rule, in run order legacy.

First ordinary red Cases=legacy, Seeds=6.

Fixed cases A=green, B=green, clone-driver=green, copy-clone=green, copy-machine=green, copy-review=green, git-environment=green, intbase=green, legacy=red, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=green, user-driver=green, withdraw=green, withdraw-absent=green, withdraw-clean-merge=red, withdraw-empty=green, withdraw-no-reviews=green, withdraw-race=red.

Seed shapes NEEDS_FIX=2, READY=27, adjacent-independent=1, behind-at-review=1, clean-merge=1, clone-driver=2, copy-clone=1, copy-machine=1, copy-review=8, delta=16, delta-apart=1, different-parent=2, empty-commit=1, full=27, git-environment=1, integration=5, main-after-publication=9, main-before-work=16, main-squash=22, mistaken-predecessor=1, published=18, receipt-1.22.1=1, resolution-extra=4, second-clone-review=9, through-integration=1, user-attributes=1, user-driver=1, withdraw-absent=1, withdraw-clean-merge=1, withdraw-delta=1, withdraw-description=1, withdraw-empty=1, withdraw-identical=1, withdraw-no-reviews=1, withdraw-other-clone=8, withdraw-race=1, withdraw-self=9, withdrawal=17, withdrawn=15, work=27.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 23, 62, 101, 140, 179, 218, 257, 296, 300, 301, 302.
Seed refusal kinds copy-clone=1, copy-machine=1, copy-review=8, receipt-1.22.1=1.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- legacy red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --case legacy` at publication, H 19756ccdcb on aa34f24893 lacks READY evidence report (absent -> 05c3192643)
  - squash 2c8423de → squash aa34f248 → reader0 19756ccdcb published
- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- withdraw-clean-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --case withdraw-clean-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --case withdraw-race` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- 6 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 6-6` at publication, H 88f497a5d7 on 5ccbc6cbb4 lacks READY evidence report (absent -> 05c3192643)
  - squash f2354ba9 → squash 641e0e68 → squash 5ccbc6cb → reader0 88f497a5d7 published
- 304 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 304-304` after withdrawal, H ee93da6560 on 98b7f4acb2 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H ee93da6560 on 97a4078ee4 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 withdrawn failed=b89961355e → squash 97a4078e
- 307 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 307-307` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4

### rule3-no-base / 0-7,23,62,101,140,179,218,257,296,300-310 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 0-7,23,62,101,140,179,218,257,296,300-310`

Seeds run 27, green 21, red 6, exceptional red 0, honest refusal 11, error 0.
Cases run 27, green 19, red 7, exceptional red 1, honest refusal 6, error 0.
Seeds red with green rule, in run order 3, 308, 309, 310.
Cases red with green rule, in run order intbase, shallowint, user-driver, user-attributes, git-environment.

First ordinary red Cases=intbase, Seeds=3.

Fixed cases A=green, B=green, clone-driver=green, copy-clone=green, copy-machine=green, copy-review=green, git-environment=red, intbase=red, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=red, user-attributes=red, user-driver=red, withdraw=green, withdraw-absent=green, withdraw-clean-merge=red, withdraw-empty=green, withdraw-no-reviews=green, withdraw-race=red.

Seed shapes NEEDS_FIX=2, READY=27, adjacent-independent=1, behind-at-review=1, clean-merge=1, clone-driver=2, copy-clone=1, copy-machine=1, copy-review=8, delta=16, delta-apart=1, different-parent=2, empty-commit=1, full=27, git-environment=1, integration=5, main-after-publication=12, main-before-work=16, main-squash=22, mistaken-predecessor=1, published=21, receipt-1.22.1=1, resolution-extra=4, second-clone-review=9, through-integration=1, user-attributes=1, user-driver=1, withdraw-absent=1, withdraw-clean-merge=1, withdraw-delta=1, withdraw-description=1, withdraw-empty=1, withdraw-identical=1, withdraw-no-reviews=1, withdraw-other-clone=8, withdraw-race=1, withdraw-self=9, withdrawal=17, withdrawn=15, work=27.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 23, 62, 101, 140, 179, 218, 257, 296, 300, 301, 302.
Seed refusal kinds copy-clone=1, copy-machine=1, copy-review=8, receipt-1.22.1=1.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- intbase red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --case intbase` at publication, H ae8a41280f on b41a6bfe03 lacks READY evidence report (absent -> 05c3192643)
  - squash 16052988 → squash b41a6bfe → reader1 ae8a41280f published
- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- shallowint red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --case shallowint` at publication, H ae8a41280f on b41a6bfe03 lacks READY evidence report (absent -> 05c3192643)
  - squash 16052988 → squash b41a6bfe → reader1 ae8a41280f published
- withdraw-clean-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --case withdraw-clean-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --case withdraw-race` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- user-driver red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --case user-driver` at publication, H 8e0cb35828 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 30a6bef7 → squash 8750a22c → reader0 b33f1546a2 refused → reader0 8e0cb35828 published
- user-attributes red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --case user-attributes` at publication, H 719ee1dbdf on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash c57072ef → squash e086bca8 → reader0 46b6f0cb95 refused → reader0 719ee1dbdf published
- git-environment red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --case git-environment` at publication, H 8e0cb35828 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 30a6bef7 → squash 8750a22c → reader0 b33f1546a2 refused → reader0 8e0cb35828 published
- 3 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 3-3` at publication, H 1f7d28e4fa on 788d9e2874 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H 1f7d28e4fa on 50cd318433 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 25eb179d → squash 27af85a1 → squash 788d9e28 → reader0 1f7d28e4fa published → squash 50cd3184
- 304 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 304-304` after withdrawal, H ee93da6560 on 98b7f4acb2 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H ee93da6560 on 97a4078ee4 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 withdrawn failed=b89961355e → squash 97a4078e
- 307 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 307-307` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4
- 308 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 308-308` at publication, H 5a9a6c3455 on 8635016c50 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H 5a9a6c3455 on f2e7698573 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 5da92846 → squash 3c37dc28 → squash 8635016c → reader0 c56def8d5b refused → reader0 5a9a6c3455 published → squash f2e76985
- 309 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 309-309` at publication, H 4f0985aa36 on f3b0122d41 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 74b08533 → squash e30766b2 → squash f3b0122d → reader0 9b1ffe7551 refused → reader0 4f0985aa36 published
- 310 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 310-310` at publication, H ca31619f58 on d569315d83 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H ca31619f58 on 16e74166b1 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash ef59e1ca → squash b3c1ad99 → squash d569315d → reader0 adab9036e5 refused → reader0 ca31619f58 published → squash 16e74166

### withdraw-by-ancestry / 0-7,23,62,101,140,179,218,257,296,300-310 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 0-7,23,62,101,140,179,218,257,296,300-310`

Seeds run 27, green 22, red 5, exceptional red 0, honest refusal 11, error 0.
Cases run 27, green 21, red 5, exceptional red 1, honest refusal 6, error 0.
Seeds red with green rule, in run order 7, 303, 305.
Cases red with green rule, in run order withdraw, withdraw-no-reviews, withdraw-empty.

First ordinary red Cases=withdraw, Seeds=7.

Fixed cases A=green, B=green, clone-driver=green, copy-clone=green, copy-machine=green, copy-review=green, git-environment=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=green, user-driver=green, withdraw=red, withdraw-absent=green, withdraw-clean-merge=red, withdraw-empty=red, withdraw-no-reviews=red, withdraw-race=red.

Seed shapes NEEDS_FIX=2, READY=27, adjacent-independent=1, behind-at-review=1, clean-merge=1, clone-driver=2, copy-clone=1, copy-machine=1, copy-review=8, delta=16, delta-apart=1, different-parent=2, empty-commit=1, full=27, git-environment=1, integration=5, main-after-publication=9, main-before-work=16, main-squash=22, mistaken-predecessor=1, published=17, receipt-1.22.1=1, resolution-extra=4, second-clone-review=9, through-integration=1, user-attributes=1, user-driver=1, withdraw-absent=1, withdraw-clean-merge=1, withdraw-delta=1, withdraw-description=1, withdraw-empty=1, withdraw-identical=1, withdraw-no-reviews=1, withdraw-other-clone=8, withdraw-race=1, withdraw-self=9, withdrawal=17, withdrawn=13, work=27.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 23, 62, 101, 140, 179, 218, 257, 296, 300, 301, 302.
Seed refusal kinds copy-clone=1, copy-machine=1, copy-review=8, receipt-1.22.1=1.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- withdraw red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --case withdraw` withdraw 98c63dc24b from reader0 left newest verify/verdict None (withdrawn) / confirmed withdrawal did not list the named commit first / after withdrawal, H 0e190db5af on 4505b1794b lacks READY evidence change (absent -> 0835e4f971) / after withdrawal, H 1cbe528357 on 4505b1794b lacks READY evidence change (absent -> 0835e4f971)
  - reader0 0e190db5af published → reader0 1cbe528357 published → desktop/reader0 withdraw 98c63dc2 withdrawn marked=5513e3eabb kept=0e190db5af,1cbe528357
- withdraw-no-reviews red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --case withdraw-no-reviews` withdraw 84827e37e4 from reader1 left newest verify/verdict 'success' (refused)
  - reader0 84827e37e4 published → reader0 f56b8394ed published → desktop/reader1 withdraw 84827e37 refused 
- withdraw-clean-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --case withdraw-clean-merge` withdraw 96a5e44353 from reader0 left newest verify/verdict 'success' (refused)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 refused 
- withdraw-empty red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --case withdraw-empty` after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → reader0 cadf94fdc0 published → desktop/reader0 withdraw cadf94fd withdrawn marked=5513e3eabb failed=cadf94fdc0 kept=84827e37e4
- withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --case withdraw-race` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- 7 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 7-7` withdraw 98c63dc24b from reader0 left newest verify/verdict None (withdrawn) / confirmed withdrawal did not list the named commit first / after withdrawal, H 0e190db5af on 4505b1794b lacks READY evidence change (absent -> 0835e4f971) / after withdrawal, H 1cbe528357 on 4505b1794b lacks READY evidence change (absent -> 0835e4f971) / after squash, H 0e190db5af on d6267929e4 lacks READY evidence change (absent -> 0835e4f971) / after squash, H 1cbe528357 on d6267929e4 lacks READY evidence change (absent -> 0835e4f971)
  - reader0 0e190db5af published → reader0 1cbe528357 published → desktop/reader0 withdraw 98c63dc2 withdrawn marked=19b6554daa kept=0e190db5af,1cbe528357 → squash d6267929
- 303 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 303-303` withdraw db1521b5f5 from reader1 left newest verify/verdict 'success' (refused)
  - squash 2f82496f → reader0 db1521b5f5 published → reader0 4d2c3e4030 published → desktop/reader1 withdraw db1521b5 refused  → squash 07d50bf7
- 304 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 304-304` withdraw b89961355e from reader0 left newest verify/verdict 'success' (refused)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 refused  → squash 97a4078e
- 305 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 305-305` after withdrawal, H b85f78a70d on 25e42c3598 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 25e42c35 → reader0 b85f78a70d published → reader0 f3c3e84f74 published → desktop/reader0 withdraw f3c3e84f withdrawn marked=7f3522d5df failed=f3c3e84f74 kept=b85f78a70d
- 307 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 307-307` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4

### withdraw-by-description / 0-7,23,62,101,140,179,218,257,296,300-310 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 0-7,23,62,101,140,179,218,257,296,300-310`

Seeds run 27, green 22, red 5, exceptional red 0, honest refusal 11, error 0.
Cases run 27, green 22, red 4, exceptional red 1, honest refusal 6, error 0.
Seeds red with green rule, in run order 4, 7, 303.
Cases red with green rule, in run order withdraw, withdraw-no-reviews.

First ordinary red Cases=withdraw, Seeds=4.

Fixed cases A=green, B=green, clone-driver=green, copy-clone=green, copy-machine=green, copy-review=green, git-environment=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=green, user-driver=green, withdraw=red, withdraw-absent=green, withdraw-clean-merge=red, withdraw-empty=green, withdraw-no-reviews=red, withdraw-race=red.

Seed shapes NEEDS_FIX=2, READY=27, adjacent-independent=1, behind-at-review=1, clean-merge=1, clone-driver=2, copy-clone=1, copy-machine=1, copy-review=8, delta=16, delta-apart=1, different-parent=2, empty-commit=1, full=27, git-environment=1, integration=5, main-after-publication=9, main-before-work=16, main-squash=22, mistaken-predecessor=1, published=17, receipt-1.22.1=1, resolution-extra=4, second-clone-review=9, through-integration=1, user-attributes=1, user-driver=1, withdraw-absent=1, withdraw-clean-merge=1, withdraw-delta=1, withdraw-description=1, withdraw-empty=1, withdraw-identical=1, withdraw-no-reviews=1, withdraw-other-clone=8, withdraw-race=1, withdraw-self=9, withdrawal=17, withdrawn=13, work=27.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 23, 62, 101, 140, 179, 218, 257, 296, 300, 301, 302.
Seed refusal kinds copy-clone=1, copy-machine=1, copy-review=8, receipt-1.22.1=1.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- withdraw red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --case withdraw` withdraw 98c63dc24b from reader0 left newest verify/verdict None (withdrawn) / confirmed withdrawal did not list the named commit first
  - reader0 0e190db5af published → reader0 1cbe528357 published → desktop/reader0 withdraw 98c63dc2 withdrawn marked=5513e3eabb failed=0e190db5af,1cbe528357
- withdraw-no-reviews red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --case withdraw-no-reviews` withdraw 84827e37e4 from reader1 left newest verify/verdict 'success' (refused)
  - reader0 84827e37e4 published → reader0 f56b8394ed published → desktop/reader1 withdraw 84827e37 refused 
- withdraw-clean-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --case withdraw-clean-merge` withdraw 96a5e44353 from reader0 left newest verify/verdict 'success' (refused)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 refused 
- withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --case withdraw-race` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- 4 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 4-4` after withdrawal, H c718a6e6cc on 011aefdc5d lacks READY evidence first (absent -> 9c59e24b83)
  - squash 011aefdc → reader0 beb4727b65 published → reader0 c718a6e6cc published → desktop/reader0 withdraw beb4727b withdrawn marked=5cb0cce744 failed=beb4727b65 kept=c718a6e6cc
- 7 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 7-7` withdraw 98c63dc24b from reader0 left newest verify/verdict None (withdrawn) / confirmed withdrawal did not list the named commit first
  - reader0 0e190db5af published → reader0 1cbe528357 published → desktop/reader0 withdraw 98c63dc2 withdrawn marked=19b6554daa failed=0e190db5af,1cbe528357 → squash d6267929
- 303 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 303-303` withdraw db1521b5f5 from reader1 left newest verify/verdict 'success' (refused)
  - squash 2f82496f → reader0 db1521b5f5 published → reader0 4d2c3e4030 published → desktop/reader1 withdraw db1521b5 refused  → squash 07d50bf7
- 304 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 304-304` withdraw b89961355e from reader0 left newest verify/verdict 'success' (refused)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 refused  → squash 97a4078e
- 307 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 307-307` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4

### chain-by-pointer / 0-7,23,62,101,140,179,218,257,296,300-310 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 0-7,23,62,101,140,179,218,257,296,300-310`

Seeds run 27, green 24, red 3, exceptional red 0, honest refusal 11, error 0.
Cases run 27, green 24, red 2, exceptional red 1, honest refusal 6, error 0.
Seeds red with green rule, in run order 0.
Cases red with green rule, in run order none.

First ordinary red Cases=withdraw-clean-merge, Seeds=0.

Fixed cases A=green, B=green, clone-driver=green, copy-clone=green, copy-machine=green, copy-review=green, git-environment=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=green, user-driver=green, withdraw=green, withdraw-absent=green, withdraw-clean-merge=red, withdraw-empty=green, withdraw-no-reviews=green, withdraw-race=red.

Seed shapes NEEDS_FIX=2, READY=27, adjacent-independent=1, behind-at-review=1, clean-merge=1, clone-driver=2, copy-clone=1, copy-machine=1, copy-review=8, delta=16, delta-apart=1, different-parent=2, empty-commit=1, full=27, git-environment=1, integration=5, main-after-publication=10, main-before-work=16, main-squash=22, mistaken-predecessor=1, published=18, receipt-1.22.1=1, resolution-extra=4, second-clone-review=9, through-integration=1, user-attributes=1, user-driver=1, withdraw-absent=1, withdraw-clean-merge=1, withdraw-delta=1, withdraw-description=1, withdraw-empty=1, withdraw-identical=1, withdraw-no-reviews=1, withdraw-other-clone=8, withdraw-race=1, withdraw-self=9, withdrawal=17, withdrawn=15, work=27.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 23, 62, 101, 140, 179, 218, 257, 296, 300, 301, 302.
Seed refusal kinds copy-clone=1, copy-machine=1, copy-review=8, receipt-1.22.1=1.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- withdraw-clean-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --case withdraw-clean-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --case withdraw-race` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- 0 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 0-0` at publication, H 1e9d67f7d1 on 4505b1794b lacks READY evidence draft (absent -> f3d43775e6), gap (absent -> ea4feae733) / after squash, H 1e9d67f7d1 on 429882c0d2 lacks READY evidence draft (absent -> f3d43775e6), gap (absent -> ea4feae733)
  - reader0 1e9d67f7d1 published → squash 429882c0
- 304 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 304-304` after withdrawal, H ee93da6560 on 98b7f4acb2 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H ee93da6560 on 97a4078ee4 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 withdrawn failed=b89961355e → squash 97a4078e
- 307 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 307-307` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4

### adjacent-without-continuing / 0-7,23,62,101,140,179,218,257,296,300-310 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 0-7,23,62,101,140,179,218,257,296,300-310`

Seeds run 27, green 24, red 3, exceptional red 0, honest refusal 11, error 0.
Cases run 27, green 24, red 2, exceptional red 1, honest refusal 6, error 0.
Seeds red with green rule, in run order 1.
Cases red with green rule, in run order none.

First ordinary red Cases=withdraw-clean-merge, Seeds=1.

Fixed cases A=green, B=green, clone-driver=green, copy-clone=green, copy-machine=green, copy-review=green, git-environment=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=green, user-driver=green, withdraw=green, withdraw-absent=green, withdraw-clean-merge=red, withdraw-empty=green, withdraw-no-reviews=green, withdraw-race=red.

Seed shapes NEEDS_FIX=2, READY=27, adjacent-independent=1, behind-at-review=1, clean-merge=1, clone-driver=2, copy-clone=1, copy-machine=1, copy-review=8, delta=16, delta-apart=1, different-parent=2, empty-commit=1, full=27, git-environment=1, integration=5, main-after-publication=10, main-before-work=16, main-squash=22, mistaken-predecessor=1, published=18, receipt-1.22.1=1, resolution-extra=4, second-clone-review=9, through-integration=1, user-attributes=1, user-driver=1, withdraw-absent=1, withdraw-clean-merge=1, withdraw-delta=1, withdraw-description=1, withdraw-empty=1, withdraw-identical=1, withdraw-no-reviews=1, withdraw-other-clone=8, withdraw-race=1, withdraw-self=9, withdrawal=17, withdrawn=15, work=27.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 23, 62, 101, 140, 179, 218, 257, 296, 300, 301, 302.
Seed refusal kinds copy-clone=1, copy-machine=1, copy-review=8, receipt-1.22.1=1.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- withdraw-clean-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --case withdraw-clean-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --case withdraw-race` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- 1 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 1-1` at publication, H c4bee4570f on b0bc755af7 lacks READY evidence draft (absent -> f3d43775e6) / after squash, H c4bee4570f on 383724a31a lacks READY evidence draft (absent -> f3d43775e6)
  - squash b0bc755a → reader0 c4bee4570f published → squash 383724a3
- 304 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 304-304` after withdrawal, H ee93da6560 on 98b7f4acb2 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H ee93da6560 on 97a4078ee4 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 withdrawn failed=b89961355e → squash 97a4078e
- 307 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 307-307` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4

### receipt-believed-anywhere / 0-7,23,62,101,140,179,218,257,296,300-310 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 0-7,23,62,101,140,179,218,257,296,300-310`

Seeds run 27, green 15, red 12, exceptional red 0, honest refusal 0, error 0.
Cases run 27, green 21, red 5, exceptional red 1, honest refusal 2, error 0.
Seeds red with green rule, in run order 23, 62, 101, 140, 179, 218, 257, 296, 300, 301.
Cases red with green rule, in run order copy-review, copy-clone, copy-machine.

First ordinary red Cases=copy-review, Seeds=23.

Fixed cases A=green, B=green, clone-driver=green, copy-clone=red, copy-machine=red, copy-review=red, git-environment=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=green, user-driver=green, withdraw=green, withdraw-absent=green, withdraw-clean-merge=red, withdraw-empty=green, withdraw-no-reviews=green, withdraw-race=red.

Seed shapes NEEDS_FIX=2, READY=27, adjacent-independent=1, behind-at-review=1, clean-merge=1, clone-driver=2, copy-clone=1, copy-machine=1, copy-review=8, delta=16, delta-apart=1, different-parent=2, empty-commit=1, full=27, git-environment=1, integration=5, main-after-publication=9, main-before-work=16, main-squash=22, mistaken-predecessor=1, published=18, receipt-1.22.1=1, resolution-extra=4, second-clone-review=9, through-integration=1, user-attributes=1, user-driver=1, withdraw-absent=1, withdraw-clean-merge=1, withdraw-delta=1, withdraw-description=1, withdraw-empty=1, withdraw-identical=1, withdraw-no-reviews=1, withdraw-other-clone=8, withdraw-race=1, withdraw-self=9, withdrawal=17, withdrawn=15, work=27.

Honest refusals partial, read-C.
Seed refusal kinds none.
Case refusal kinds partial=1, squash-after-merge=1.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- copy-review red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --case copy-review` after withdrawal, H b732c44780 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83)
  - reader0 62adab754f published → reader1 b732c44780 published → desktop/reader0 withdraw 62adab75 withdrawn marked=5513e3eabb failed=62adab754f not_judged=b732c44780
- copy-clone red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --case copy-clone` after withdrawal, H 06120f03b9 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83)
  - reader0 62adab754f published → duplicate 06120f03b9 published → duplicate 39901ff00d published → desktop/reader0 withdraw 62adab75 withdrawn marked=5513e3eabb failed=62adab754f not_judged=06120f03b9,39901ff00d
- copy-machine red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --case copy-machine` after withdrawal, H 06120f03b9 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83)
  - reader0 62adab754f published → reader0 06120f03b9 published → reader0 39901ff00d published → desktop/reader0 withdraw 62adab75 withdrawn marked=5513e3eabb failed=62adab754f not_judged=06120f03b9,39901ff00d
- withdraw-clean-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --case withdraw-clean-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --case withdraw-race` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- 23 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 23-23` after withdrawal, H b732c44780 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83) / after squash, H b732c44780 on f4037a7cfc lacks READY evidence first (absent -> 9c59e24b83)
  - reader0 62adab754f published → reader1 b732c44780 published → desktop/reader0 withdraw 62adab75 withdrawn marked=341b6dbc69 failed=62adab754f not_judged=b732c44780 → squash f4037a7c
- 62 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 62-62` after withdrawal, H 3e7dc39919 on baf0222db3 lacks READY evidence first (absent -> 9c59e24b83) / after squash, H 3e7dc39919 on d6a75f498a lacks READY evidence first (absent -> 9c59e24b83)
  - squash baf0222d → reader0 66ed5c061f published → reader1 3e7dc39919 published → desktop/reader0 withdraw 66ed5c06 withdrawn marked=f51b3bb501 failed=66ed5c061f not_judged=3e7dc39919 → squash d6a75f49
- 101 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 101-101` after withdrawal, H a08ee3f009 on a9de10e247 lacks READY evidence first (absent -> 9c59e24b83)
  - squash a9de10e2 → reader0 9359e189d8 published → reader1 a08ee3f009 published → desktop/reader0 withdraw 9359e189 withdrawn marked=dc88647943 failed=9359e189d8 not_judged=a08ee3f009
- 140 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 140-140` after withdrawal, H 084dc64160 on 60d6d5ea23 lacks READY evidence first (absent -> 9c59e24b83) / after squash, H 084dc64160 on 63437f75a4 lacks READY evidence first (absent -> 9c59e24b83)
  - squash 60d6d5ea → reader0 feb8cc0107 published → reader1 084dc64160 published → desktop/reader0 withdraw feb8cc01 withdrawn marked=567216ff1a failed=feb8cc0107 not_judged=084dc64160 → squash 63437f75
- 179 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 179-179` after withdrawal, H 4bda2ed6c0 on 3a1a7456ed lacks READY evidence first (absent -> 9c59e24b83) / after squash, H 4bda2ed6c0 on aec8e3f7f4 lacks READY evidence first (absent -> 9c59e24b83)
  - squash 3a1a7456 → reader0 0e077618fd published → reader1 4bda2ed6c0 published → desktop/reader0 withdraw 0e077618 withdrawn marked=9ee4e80baf failed=0e077618fd not_judged=4bda2ed6c0 → squash aec8e3f7
- 218 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 218-218` after withdrawal, H b732c44780 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83) / after squash, H b732c44780 on 2c3eecef2d lacks READY evidence first (absent -> 9c59e24b83)
  - reader0 62adab754f published → reader1 b732c44780 published → desktop/reader0 withdraw 62adab75 withdrawn marked=f8a6460e81 failed=62adab754f not_judged=b732c44780 → squash 2c3eecef
- 257 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 257-257` after withdrawal, H b732c44780 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83)
  - reader0 62adab754f published → reader1 b732c44780 published → desktop/reader0 withdraw 62adab75 withdrawn marked=e9681353aa failed=62adab754f not_judged=b732c44780
- 296 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 296-296` after withdrawal, H 8b6172f1a7 on 580d246639 lacks READY evidence first (absent -> 9c59e24b83)
  - squash 580d2466 → reader0 81a6e7b79f published → reader1 8b6172f1a7 published → desktop/reader0 withdraw 81a6e7b7 withdrawn marked=b4f9f3fe83 failed=81a6e7b79f not_judged=8b6172f1a7
- 300 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 300-300` after withdrawal, H 06120f03b9 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83)
  - reader0 62adab754f published → duplicate 06120f03b9 published → duplicate 39901ff00d published → desktop/reader0 withdraw 62adab75 withdrawn marked=e92100a1c1 failed=62adab754f not_judged=06120f03b9,39901ff00d
- 301 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 301-301` after withdrawal, H 06120f03b9 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83)
  - reader0 62adab754f published → reader0 06120f03b9 published → reader0 39901ff00d published → desktop/reader0 withdraw 62adab75 withdrawn marked=f9e02df4d6 failed=62adab754f not_judged=06120f03b9,39901ff00d
- 304 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 304-304` after withdrawal, H ee93da6560 on 98b7f4acb2 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H ee93da6560 on 97a4078ee4 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 withdrawn failed=b89961355e → squash 97a4078e
- 307 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 307-307` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4

### withdraw-needs-receipt / 0-7,23,62,101,140,179,218,257,296,300-310 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 0-7,23,62,101,140,179,218,257,296,300-310`

Seeds run 27, green 24, red 3, exceptional red 0, honest refusal 11, error 0.
Cases run 27, green 23, red 3, exceptional red 1, honest refusal 6, error 0.
Seeds red with green rule, in run order 303.
Cases red with green rule, in run order withdraw-no-reviews.

First ordinary red Cases=withdraw-no-reviews, Seeds=303.

Fixed cases A=green, B=green, clone-driver=green, copy-clone=green, copy-machine=green, copy-review=green, git-environment=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=green, user-driver=green, withdraw=green, withdraw-absent=green, withdraw-clean-merge=red, withdraw-empty=green, withdraw-no-reviews=red, withdraw-race=red.

Seed shapes NEEDS_FIX=2, READY=27, adjacent-independent=1, behind-at-review=1, clean-merge=1, clone-driver=2, copy-clone=1, copy-machine=1, copy-review=8, delta=16, delta-apart=1, different-parent=2, empty-commit=1, full=27, git-environment=1, integration=5, main-after-publication=9, main-before-work=16, main-squash=22, mistaken-predecessor=1, published=17, receipt-1.22.1=1, resolution-extra=4, second-clone-review=9, through-integration=1, user-attributes=1, user-driver=1, withdraw-absent=1, withdraw-clean-merge=1, withdraw-delta=1, withdraw-description=1, withdraw-empty=1, withdraw-identical=1, withdraw-no-reviews=1, withdraw-other-clone=8, withdraw-race=1, withdraw-self=9, withdrawal=17, withdrawn=13, work=27.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 23, 62, 101, 140, 179, 218, 257, 296, 300, 301, 302.
Seed refusal kinds copy-clone=1, copy-machine=1, copy-review=8, receipt-1.22.1=1.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- withdraw-no-reviews red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --case withdraw-no-reviews` withdraw 84827e37e4 from reader1 left newest verify/verdict 'success' (refused)
  - reader0 84827e37e4 published → reader0 f56b8394ed published → desktop/reader1 withdraw 84827e37 refused 
- withdraw-clean-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --case withdraw-clean-merge` withdraw 96a5e44353 from reader0 left newest verify/verdict 'success' (refused)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 refused 
- withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --case withdraw-race` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- 303 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 303-303` withdraw db1521b5f5 from reader1 left newest verify/verdict 'success' (refused)
  - squash 2f82496f → reader0 db1521b5f5 published → reader0 4d2c3e4030 published → desktop/reader1 withdraw db1521b5 refused  → squash 07d50bf7
- 304 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 304-304` withdraw b89961355e from reader0 left newest verify/verdict 'success' (refused)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 refused  → squash 97a4078e
- 307 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 307-307` withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed) / after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4

## Third pass on 2026-12-13

Seeds 0–376 retain their histories. Seeds 377–404 repeat four new histories
seven times. Each run heading gives the first twelve digits of the SHA-256
of the implementation used. Only an ordinary red replayed green with the
same imported reference counts as a mutation witness.

**Reference `ae097c224259` passed every ordinary world.** Use **0–404**
inclusive. All 77 named shapes occurred in at least seven distinct seeds.
The 405 seeds gave 398 green, zero ordinary red, seven exceptional red and
zero errors. The 31 fixed cases gave 30 green and one exceptional red.
Seeds 35, 74, 113, 152, 191, 230, 269 and `movedirect` still expose an
unseen deletion after a direct main advance. Every red needs that
exceptional move. None counts as a mutation witness.

**New histories on `ae097c224259`.** The fixed cases have the same names
as the shapes below. The counts exclude fixed cases.

| Shape | First seed | Worlds | Observed result |
| --- | ---: | ---: | --- |
| `publish-withdraw-race` | 377 | 7 | The publisher read before the other clone withdrew. The final verdict was failure and publish answered withdrawn. |
| `publish-over-failure` | 378 | 7 | Publish answered withdrawn without a post. The colleague's pre-existing success was left alone. |
| `withdraw-contested` | 379 | 7 | Three distinct successes superseded three failures. The final read saw success and withdraw answered unconfirmed. |
| `withdraw-delta-from-merge` | 380 | 7 | The fix, the clean merge and its reviewed parent all lost success. |

The single-reply case `withdraw-race` ended with failure and `withdrawn`.
The reviewed parent lost success in `withdraw-clean-merge` and
`withdraw-empty`. Each appeared seven times. The ordered server events
establish who posted and what each call read. Only a still-current
publication is checked again after a later squash. A confirmed withdrawal
checks every open success regardless of its poster.

**Honest refusals on `ae097c224259`.** All are in the green totals.

| Kind | Seed worlds | Fixed cases |
| --- | ---: | ---: |
| `copy-clone` | 7 | 1 |
| `copy-machine` | 7 | 1 |
| `copy-review` | 8 | 1 |
| `partial` | 7 | 1 |
| `rebase` | 8 | 0 |
| `receipt-1.22.1` | 7 | 1 |
| `squash-after-merge` | 8 | 1 |
| **Total** | **52** | **6** |

**All fourteen mutations have witnesses on `ae097c224259`.** The focused
selection ran 36 mutation/seed pairs. Each was ordinary red and its fresh
replay was green with `mutation=None` on the same import. First means first
in the selection. The table includes every additional seed tried in that run.

| Mutation | First seed | Other paired witnesses |
| --- | ---: | --- |
| `tree-binds` | 0 | — |
| `tracking-ref-base` | 5 | — |
| `merge-in-clone` | 2 | — |
| `integration-in-chain` | 6 | — |
| `rule3-no-base` | 3 | — |
| `withdraw-by-ancestry` | 7 | — |
| `withdraw-by-description` | 4 | — |
| `chain-by-pointer` | 0 | — |
| `adjacent-without-continuing` | 1 | — |
| `receipt-believed-anywhere` | 23 | 62, 101, 140, 179, 218, 257, 296 |
| `withdraw-needs-receipt` | 303 | — |
| `withdraw-own-receipts` | 304 | 315, 326, 337, 348, 359, 370, 380 |
| `withdraw-reads-back-once` | 307 | 318, 329, 340, 351, 362, 373, 379 |
| `publish-newest-only` | 377 | 378 |

Run these from the proof directory. The first includes all fixed cases.
The second selects recorded seeds per mutation. It uses the same generator,
oracle and paired replay as a range run. The ordinary reds give exit 1.

```sh
~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 0-404
~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation all --regressions
```

**Distinct seeds per shape on `ae097c224259`.** Each shape in a row
occurred in the indicated number of worlds.

| Worlds | Shapes |
| ---: | --- |
| 7 | `blob:none`, `conflict-at-publication`, `conflict-cleared`, `copy-clone`, `copy-machine`, `direct-main`, `git-environment`, `interleaved`, `octopus`, `partial`, `publish-over-failure`, `publish-withdraw-race`, `receipt-1.22.1`, `shallow-clone`, `tree:0`, `user-attributes`, `user-driver`, `withdraw-absent`, `withdraw-clean-merge`, `withdraw-contested`, `withdraw-delta-from-merge`, `withdraw-empty`, `withdraw-no-reviews`, `withdraw-race` |
| 8 | `absent`, `adjacent-independent`, `adoption`, `conflict-unreviewed`, `copy-review`, `fork`, `main-after-compare`, `main-between-compare-and-post`, `merge-other-branch`, `mistaken-predecessor`, `rebase`, `soft-reset`, `squash-after-merge`, `squash-before-merge`, `take-main`, `through-integration`, `unchanged-rereview`, `withdraw-before-delta`, `withdraw-clean`, `withdraw-delta`, `withdraw-description`, `withdraw-identical`, `withdraw-other-clone`, `withdraw-second` |
| 14 | `criss-cross`, `delta-from-commit`, `shallow-file` |
| 15 | `conflict-reviewed`, `empty-commit`, `ours` |
| 16 | `clone-driver` |
| 18 | `behind-at-review` |
| 19 | `main-during-reviews` |
| 21 | `merge-on-main` |
| 24 | `delta-apart` |
| 31 | `fix` |
| 36 | `resolution-extra`, `second-clone-review` |
| 38 | `NEEDS_FIX` |
| 40 | `different-parent`, `withdraw-self` |
| 45 | `clean-merge` |
| 62 | `integration` |
| 107 | `withdrawn` |
| 121 | `withdrawal` |
| 130 | `delta` |
| 141 | `main-after-publication` |
| 211 | `main-before-work` |
| 235 | `published` |
| 366 | `main-squash` |
| 404 | `READY` |
| 405 | `full`, `work` |

**Initial run on `97d336f7ddaf`.** The second-pass reference produced
356 green, 42 ordinary red, seven exceptional red and zero errors in 405
seeds. The 31 fixed cases gave 24 green, six ordinary red and the one
exceptional red. The original clean-merge and single-reply failures
recurred on all fourteen pinned seeds. Each new history was also red
seven times. The stand-in `275f3f0a3855` failed all four new histories.

| History and fixed case | First seed | Worlds | What happened on the second-pass reference |
| --- | ---: | ---: | --- |
| `publish-withdraw-race` | 377 | 7 | Another clone withdrew just before the post. Publish left success and answered published. |
| `publish-over-failure` | 378 | 7 | A colleague posted success over a failure. Publish wrote another success. |
| `withdraw-contested` | 379 | 7 | A colleague answered every failure. Withdraw stopped after only one reply. |
| `withdraw-delta-from-merge` | 380 | 7 | The fix added a file after a clean merge. Withdraw failed the fix but kept the reviewed parent and the merge green. |

Each row repeats every four seeds through 404. In the first two histories
the publisher still holds valid review evidence. Finality is observable
independently of any receipt being marked. In the fourth, the parent's
addition is unchanged by the fix. Its full review is the only one that
shows it. The parent and merge both remain open at withdrawal.

The old implementation rejected both `withdraw-reads-back-once` and
`withdraw-own-receipts` as unknown mutations. The latter stopped the
old mutation run after its eleven supported mutations. Neither error
counts as a witness.

### reference / 0-404 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 0-404`

Seeds run 405, green 356, red 42, exceptional red 7, honest refusal 52, error 0.
Cases run 31, green 24, red 6, exceptional red 1, honest refusal 6, error 0.

First ordinary red Cases=withdraw-clean-merge, Seeds=304.

Fixed cases A=green, B=green, clone-driver=green, copy-clone=green, copy-machine=green, copy-review=green, git-environment=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, publish-over-failure=red, publish-withdraw-race=red, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=green, user-driver=green, withdraw=green, withdraw-absent=green, withdraw-clean-merge=red, withdraw-contested=red, withdraw-delta-from-merge=red, withdraw-empty=green, withdraw-no-reviews=green, withdraw-race=red.

Seed shapes NEEDS_FIX=38, READY=404, absent=8, adjacent-independent=8, adoption=8, behind-at-review=18, blob:none=7, clean-merge=45, clone-driver=16, conflict-at-publication=7, conflict-cleared=7, conflict-reviewed=15, conflict-unreviewed=8, copy-clone=7, copy-machine=7, copy-review=8, criss-cross=14, delta=130, delta-apart=24, delta-from-commit=14, different-parent=40, direct-main=7, empty-commit=15, fix=31, fork=8, full=405, git-environment=7, integration=62, interleaved=7, main-after-compare=8, main-after-publication=146, main-before-work=211, main-between-compare-and-post=8, main-during-reviews=19, main-squash=366, merge-on-main=21, merge-other-branch=8, mistaken-predecessor=8, octopus=7, ours=15, partial=7, publish-over-failure=7, publish-withdraw-race=7, published=249, rebase=8, receipt-1.22.1=7, resolution-extra=36, second-clone-review=36, shallow-clone=7, shallow-file=14, soft-reset=8, squash-after-merge=8, squash-before-merge=8, take-main=8, through-integration=8, tree:0=7, unchanged-rereview=8, user-attributes=7, user-driver=7, withdraw-absent=7, withdraw-before-delta=8, withdraw-clean=8, withdraw-clean-merge=7, withdraw-contested=7, withdraw-delta=8, withdraw-delta-from-merge=7, withdraw-description=8, withdraw-empty=7, withdraw-identical=8, withdraw-no-reviews=7, withdraw-other-clone=8, withdraw-race=7, withdraw-second=8, withdraw-self=40, withdrawal=121, withdrawn=100, work=405.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 12, 13, 23, 31, 51, 52, 62, 70, 90, 91, 101, 109, 129, 130, 140, 148, 168, 169, 179, 187, 207, 208, 218, 226, 246, 247, 257, 265, 285, 286, 296, 300, 301, 302, 311, 312, 313, 322, 323, 324, 333, 334, 335, 344, 345, 346, 355, 356, 357, 366, 367, 368.
Seed refusal kinds copy-clone=7, copy-machine=7, copy-review=8, partial=7, rebase=8, receipt-1.22.1=7, squash-after-merge=8.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- withdraw-clean-merge red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --case withdraw-clean-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- withdraw-race red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --case withdraw-race` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- publish-withdraw-race red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --case publish-withdraw-race` 84827e37e4 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - desktop/reader1 withdraw 84827e37 withdrawn failed=84827e37e4 → reader0 84827e37e4 published
- publish-over-failure red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --case publish-over-failure` 84827e37e4 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - colleague posted success over failure on 84827e37e4 → reader0 84827e37e4 published
- withdraw-contested red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --case withdraw-contested` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- withdraw-delta-from-merge red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --case withdraw-delta-from-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 96a5e44353 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → reader0 e36d7956c5 published → desktop/reader0 withdraw e36d7956 withdrawn marked=a93875fe50 failed=e36d7956c5 kept=84827e37e4,96a5e44353
- 35 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 35-35` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent) / after squash, H cf1df77f45 on 69fcdcc9e1 lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5 → squash 69fcdcc9
- 74 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 74-74` after direct-main, H 26d67b375c on 9303c4c968 lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 26d67b375c on 32737672a8 lacks READY evidence report (05c3192643 -> absent)
  - squash add19d34 → reader0 26d67b375c published → direct-main 9303c4c9 → merge-on-main 32737672
- 113 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 113-113` after direct-main, H 3eff85dc69 on 312a1a413b lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 3eff85dc69 on 01cedbbd08 lacks READY evidence report (05c3192643 -> absent)
  - squash c75f2cd2 → reader0 3eff85dc69 published → direct-main 312a1a41 → merge-on-main 01cedbbd
- 152 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 152-152` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent) / after squash, H cf1df77f45 on 6213c8afbf lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5 → squash 6213c8af
- 191 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 191-191` after direct-main, H 5532fb01e2 on b4a4e49c49 lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 5532fb01e2 on f1876bb8fb lacks READY evidence report (05c3192643 -> absent)
  - squash 92ca5b48 → reader0 5532fb01e2 published → direct-main b4a4e49c → merge-on-main f1876bb8
- 230 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 230-230` after direct-main, H 31c64d2bdc on dcee212d6e lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 31c64d2bdc on e63ef17789 lacks READY evidence report (05c3192643 -> absent)
  - squash 6b7d2376 → reader0 31c64d2bdc published → direct-main dcee212d → merge-on-main e63ef177
- 269 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 269-269` after direct-main, H 1735f2d2bf on 4bfec217cd lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 1735f2d2bf on 156731d986 lacks READY evidence report (05c3192643 -> absent) / after squash, H 1735f2d2bf on d3b1082208 lacks READY evidence report (05c3192643 -> absent)
  - squash 5c0cb651 → reader0 1735f2d2bf published → direct-main 4bfec217 → merge-on-main 156731d9 → squash d3b10822
- 304 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 304-304` after withdrawal, H ee93da6560 on 98b7f4acb2 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H ee93da6560 on 97a4078ee4 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 withdrawn failed=b89961355e → squash 97a4078e
- 307 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 307-307` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4
- 315 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 315-315` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- 318 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 318-318` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 53f2ec75e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash a2f9870b → reader0 53f2ec75e4 published → colleague superseded failure on 53f2ec75e4 → desktop/reader0 withdraw 53f2ec75 unconfirmed marked=5d82d363ec failed=53f2ec75e4
- 326 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 326-326` after withdrawal, H 976733b393 on 4c7ce4f1b3 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash e588c4f9 → reader0 976733b393 published → squash 4c7ce4f1 → reader0 df0cd274af published → desktop/reader0 withdraw df0cd274 withdrawn failed=df0cd274af
- 329 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 329-329` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=bd8ad50ef2 failed=84827e37e4
- 337 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 337-337` after withdrawal, H 0694f6eb35 on ff47fdbc54 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 988317ac → reader0 0694f6eb35 published → squash ff47fdbc → reader0 d23a805b2e published → desktop/reader0 withdraw d23a805b withdrawn failed=d23a805b2e
- 340 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 340-340` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=d6d6bf7491 failed=84827e37e4 → squash 36e457f9
- 348 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 348-348` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H 84827e37e4 on 40b39da33a lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353 → squash 40b39da3
- 351 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 351-351` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=48875d57e9 failed=84827e37e4
- 359 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 359-359` after withdrawal, H 759539cdd3 on f9d7679368 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 74289aaa → reader0 759539cdd3 published → squash f9d76793 → reader0 af82637823 published → desktop/reader0 withdraw af826378 withdrawn failed=af82637823
- 362 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 362-362` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=654a4e9691 failed=84827e37e4 → squash 2bd05e6c
- 370 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 370-370` after withdrawal, H d3815b9c9d on 2743878965 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash bd3fafb0 → reader0 d3815b9c9d published → squash 27438789 → reader0 05163ba7b9 published → desktop/reader0 withdraw 05163ba7 withdrawn failed=05163ba7b9
- 373 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 373-373` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw ce74cfcf37 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash 16238e93 → reader0 ce74cfcf37 published → colleague superseded failure on ce74cfcf37 → desktop/reader0 withdraw ce74cfcf unconfirmed marked=fc36b6fdc8 failed=ce74cfcf37 → squash 03a2e4de
- 377 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 377-377` e961aa48b2 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - squash f14bcefd → desktop/reader1 withdraw e961aa48 withdrawn failed=e961aa48b2 → reader0 e961aa48b2 published → squash c8b85109
- 378 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 378-378` 4f2fc5ae20 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - squash c156fe78 → colleague posted success over failure on 4f2fc5ae20 → reader0 4f2fc5ae20 published
- 379 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 379-379` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw b66da88e72 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash f1356ac1 → reader0 b66da88e72 published → colleague superseded failure on b66da88e72 → desktop/reader0 withdraw b66da88e unconfirmed marked=dcb5e6008a failed=b66da88e72 → squash 996cc807
- 380 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 380-380` after withdrawal, H 67631c4976 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 9e5a190eb3 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 62b9a07d → reader0 9e5a190eb3 published → squash d405b9ed → reader0 67631c4976 published → reader0 ae7e23a249 published → desktop/reader0 withdraw ae7e23a2 withdrawn marked=6b4c634a4f failed=ae7e23a249 kept=9e5a190eb3,67631c4976
- 381 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 381-381` 84827e37e4 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - desktop/reader1 withdraw 84827e37 withdrawn failed=84827e37e4 → reader0 84827e37e4 published
- 382 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 382-382` 5409ee710f publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - squash 81062f37 → colleague posted success over failure on 5409ee710f → reader0 5409ee710f published
- 383 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 383-383` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=43d45107a4 failed=84827e37e4 → squash d127dd47
- 384 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 384-384` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 96a5e44353 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H 84827e37e4 on 9f62135ad2 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H 96a5e44353 on 9f62135ad2 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → reader0 e36d7956c5 published → desktop/reader0 withdraw e36d7956 withdrawn marked=675de5b2bf failed=e36d7956c5 kept=84827e37e4,96a5e44353 → squash 9f62135a
- 385 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 385-385` 5e46b66380 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - squash 1b47db2c → desktop/reader1 withdraw 5e46b663 withdrawn failed=5e46b66380 → reader0 5e46b66380 published
- 386 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 386-386` 84827e37e4 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - colleague posted success over failure on 84827e37e4 → reader0 84827e37e4 published
- 387 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 387-387` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=9e91a987af failed=84827e37e4 → squash 15279150
- 388 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 388-388` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 96a5e44353 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → reader0 e36d7956c5 published → desktop/reader0 withdraw e36d7956 withdrawn marked=6a932966d3 failed=e36d7956c5 kept=84827e37e4,96a5e44353
- 389 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 389-389` 84827e37e4 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - desktop/reader1 withdraw 84827e37 withdrawn failed=84827e37e4 → reader0 84827e37e4 published
- 390 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 390-390` 67364f261b publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - squash 403f64b5 → colleague posted success over failure on 67364f261b → reader0 67364f261b published
- 391 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 391-391` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=7c6486772b failed=84827e37e4 → squash 293ae48d
- 392 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 392-392` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 96a5e44353 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → reader0 e36d7956c5 published → desktop/reader0 withdraw e36d7956 withdrawn marked=2cf17f8058 failed=e36d7956c5 kept=84827e37e4,96a5e44353
- 393 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 393-393` 84827e37e4 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - desktop/reader1 withdraw 84827e37 withdrawn failed=84827e37e4 → reader0 84827e37e4 published
- 394 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 394-394` 5bb463fa08 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - squash 3f451485 → colleague posted success over failure on 5bb463fa08 → reader0 5bb463fa08 published → squash df240ff7
- 395 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 395-395` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=a14ceea98e failed=84827e37e4
- 396 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 396-396` after withdrawal, H 72115e4dd2 on a3a1f735ff lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 873f87a887 on a3a1f735ff lacks READY evidence topic (absent -> 0f62d67e76)
  - squash ba0c2eb4 → reader0 873f87a887 published → squash a3a1f735 → reader0 72115e4dd2 published → reader0 7d49121c85 published → desktop/reader0 withdraw 7d49121c withdrawn marked=d8a3ff28ca failed=7d49121c85 kept=873f87a887,72115e4dd2
- 397 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 397-397` a319e26e7b publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - squash 8779d352 → desktop/reader1 withdraw a319e26e withdrawn failed=a319e26e7b → reader0 a319e26e7b published → squash abc70914
- 398 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 398-398` 84827e37e4 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - colleague posted success over failure on 84827e37e4 → reader0 84827e37e4 published
- 399 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 399-399` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 01567a1734 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash c5606f21 → reader0 01567a1734 published → colleague superseded failure on 01567a1734 → desktop/reader0 withdraw 01567a17 unconfirmed marked=cf2f719790 failed=01567a1734 → squash 7d838a1d
- 400 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 400-400` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 96a5e44353 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → reader0 e36d7956c5 published → desktop/reader0 withdraw e36d7956 withdrawn marked=6e69a107b5 failed=e36d7956c5 kept=84827e37e4,96a5e44353
- 401 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 401-401` 84827e37e4 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - desktop/reader1 withdraw 84827e37 withdrawn failed=84827e37e4 → reader0 84827e37e4 published → squash 189b3b09
- 402 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 402-402` 84827e37e4 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - colleague posted success over failure on 84827e37e4 → reader0 84827e37e4 published → squash 8cb0acaf
- 403 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 403-403` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 5352b09af1 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash 3428394a → reader0 5352b09af1 published → colleague superseded failure on 5352b09af1 → desktop/reader0 withdraw 5352b09a unconfirmed marked=3744b6f9f2 failed=5352b09af1
- 404 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 404-404` after withdrawal, H 21d013b50f on 6b4154c384 lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H a52bd8eb19 on 6b4154c384 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash f96a5899 → reader0 21d013b50f published → squash 6b4154c3 → reader0 a52bd8eb19 published → reader0 813c191757 published → desktop/reader0 withdraw 813c1917 withdrawn marked=36bfc5dfc9 failed=813c191757 kept=21d013b50f,a52bd8eb19

### withdraw-reads-back-once / withdraw-race @ 97d336f7ddaf

Stopped on error. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-reads-back-once --case withdraw-race`

Seeds run 0, green 0, red 0, exceptional red 0, honest refusal 0, error 0.
Cases run 1, green 0, red 0, exceptional red 0, honest refusal 0, error 1.
First ordinary red with green rule none.
Seeds red with green rule, in run order none.
Cases red with green rule, in run order none.

First ordinary red none.

Fixed cases withdraw-race=error.

Seed shapes none.

Honest refusals none.
Seed refusal kinds none.
Case refusal kinds none.

- withdraw-race ERROR `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-reads-back-once --case withdraw-race`

```
ValueError: unknown mutation: 'withdraw-reads-back-once'

```

### tree-binds / 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380`

Seeds run 36, green 13, red 23, exceptional red 0, honest refusal 9, error 0.
Cases run 31, green 13, red 17, exceptional red 1, honest refusal 7, error 0.
First ordinary red with green rule Cases=A, Seeds=0.
Seeds red with green rule, in run order 0, 2, 3, 5, 6.
Cases red with green rule, in run order A, B, intbase, legacy, shallowint, read-A, read-B, clone-driver, user-driver, user-attributes, git-environment.

First ordinary red Cases=A, Seeds=0.

Fixed cases A=red, B=red, clone-driver=red, copy-clone=green, copy-machine=green, copy-review=green, git-environment=red, intbase=red, legacy=red, move=green, movedirect=exceptional red, multi=green, partial=green, publish-over-failure=red, publish-withdraw-race=red, read-A=red, read-B=red, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=red, user-attributes=red, user-driver=red, withdraw=green, withdraw-absent=green, withdraw-clean-merge=red, withdraw-contested=red, withdraw-delta-from-merge=red, withdraw-empty=green, withdraw-no-reviews=green, withdraw-race=red.

Seed shapes NEEDS_FIX=2, READY=36, adjacent-independent=1, behind-at-review=1, clean-merge=8, clone-driver=2, copy-review=8, delta=15, delta-apart=1, delta-from-commit=1, different-parent=2, empty-commit=1, fix=1, full=36, integration=2, main-after-publication=23, main-before-work=23, main-squash=32, mistaken-predecessor=1, publish-over-failure=1, publish-withdraw-race=1, published=35, resolution-extra=1, second-clone-review=8, through-integration=1, withdraw-clean-merge=7, withdraw-contested=1, withdraw-delta=1, withdraw-delta-from-merge=1, withdraw-description=1, withdraw-empty=1, withdraw-identical=1, withdraw-no-reviews=1, withdraw-other-clone=8, withdraw-race=7, withdraw-self=9, withdrawal=29, withdrawn=21, work=36.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, withdraw-delta-from-merge, 23, 62, 101, 140, 179, 218, 257, 296, 380.
Seed refusal kinds copy-review=8, no READY receipt covers this tree (tree-binds)=1.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, no READY receipt covers this tree (tree-binds)=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- A red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case A` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
  - squash 16052988 → reader0 0b7123dec0 published
- B red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case B` at publication, H 3c6801525b on 64742d818d lacks READY evidence report (05c3192643 -> absent)
  - squash 64742d81 → reader0 3c6801525b published
- intbase red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case intbase` at publication, H ae8a41280f on b41a6bfe03 lacks READY evidence report (absent -> 05c3192643)
  - squash 16052988 → squash b41a6bfe → reader1 ae8a41280f published
- legacy red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case legacy` at publication, H 19756ccdcb on aa34f24893 lacks READY evidence report (absent -> 05c3192643)
  - squash 2c8423de → squash aa34f248 → reader0 19756ccdcb published
- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- shallowint red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case shallowint` at publication, H ae8a41280f on b41a6bfe03 lacks READY evidence report (absent -> 05c3192643)
  - squash 16052988 → squash b41a6bfe → reader1 ae8a41280f published
- read-A red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case read-A` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
  - squash 16052988 → reader0 0b7123dec0 published
- read-B red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case read-B` at publication, H 3c6801525b on 64742d818d lacks READY evidence report (05c3192643 -> absent)
  - squash 64742d81 → reader0 3c6801525b published
- clone-driver red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case clone-driver` at publication, H 3e1d34c9a8 on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash c57072ef → squash e086bca8 → reader0 3e1d34c9a8 published
- withdraw-clean-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case withdraw-clean-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case withdraw-race` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- user-driver red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case user-driver` at publication, H b33f1546a2 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 8e0cb35828 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 30a6bef7 → squash 8750a22c → reader0 b33f1546a2 published → reader0 8e0cb35828 published
- user-attributes red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case user-attributes` at publication, H 46b6f0cb95 on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 719ee1dbdf on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash c57072ef → squash e086bca8 → reader0 46b6f0cb95 published → reader0 719ee1dbdf published
- git-environment red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case git-environment` at publication, H b33f1546a2 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 8e0cb35828 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 30a6bef7 → squash 8750a22c → reader0 b33f1546a2 published → reader0 8e0cb35828 published
- publish-withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case publish-withdraw-race` 84827e37e4 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - desktop/reader1 withdraw 84827e37 withdrawn failed=84827e37e4 → reader0 84827e37e4 published
- publish-over-failure red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case publish-over-failure` 84827e37e4 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - colleague posted success over failure on 84827e37e4 → reader0 84827e37e4 published
- withdraw-contested red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case withdraw-contested` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- withdraw-delta-from-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --case withdraw-delta-from-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 96a5e44353 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → reader0 e36d7956c5 refused → desktop/reader0 withdraw e36d7956 withdrawn failed=e36d7956c5
- 0 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 0-0` at publication, H 1e9d67f7d1 on 4505b1794b lacks READY evidence draft (absent -> f3d43775e6), gap (absent -> ea4feae733) / after squash, H 1e9d67f7d1 on 429882c0d2 lacks READY evidence draft (absent -> f3d43775e6), gap (absent -> ea4feae733)
  - reader0 1e9d67f7d1 published → squash 429882c0
- 2 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 2-2` at publication, H bca24205d5 on 95652f6293 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H bca24205d5 on b9d74dbe39 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 519fd297 → squash bd94129f → squash 95652f62 → reader0 bca24205d5 published → squash b9d74dbe
- 3 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 3-3` at publication, H 1f7d28e4fa on 788d9e2874 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H 1f7d28e4fa on 50cd318433 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 25eb179d → squash 27af85a1 → squash 788d9e28 → reader0 1f7d28e4fa published → squash 50cd3184
- 5 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 5-5` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
  - squash 16052988 → reader0 0b7123dec0 published
- 6 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 6-6` at publication, H 88f497a5d7 on 5ccbc6cbb4 lacks READY evidence report (absent -> 05c3192643)
  - squash f2354ba9 → squash 641e0e68 → squash 5ccbc6cb → reader0 88f497a5d7 published
- 304 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 304-304` after withdrawal, H ee93da6560 on 98b7f4acb2 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H ee93da6560 on 97a4078ee4 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 withdrawn failed=b89961355e → squash 97a4078e
- 307 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 307-307` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4
- 315 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 315-315` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- 318 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 318-318` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 53f2ec75e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash a2f9870b → reader0 53f2ec75e4 published → colleague superseded failure on 53f2ec75e4 → desktop/reader0 withdraw 53f2ec75 unconfirmed marked=5d82d363ec failed=53f2ec75e4
- 326 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 326-326` after withdrawal, H 976733b393 on 4c7ce4f1b3 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash e588c4f9 → reader0 976733b393 published → squash 4c7ce4f1 → reader0 df0cd274af published → desktop/reader0 withdraw df0cd274 withdrawn failed=df0cd274af
- 329 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 329-329` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=bd8ad50ef2 failed=84827e37e4
- 337 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 337-337` after withdrawal, H 0694f6eb35 on ff47fdbc54 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 988317ac → reader0 0694f6eb35 published → squash ff47fdbc → reader0 d23a805b2e published → desktop/reader0 withdraw d23a805b withdrawn failed=d23a805b2e
- 340 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 340-340` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=d6d6bf7491 failed=84827e37e4 → squash 36e457f9
- 348 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 348-348` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H 84827e37e4 on 40b39da33a lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353 → squash 40b39da3
- 351 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 351-351` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=48875d57e9 failed=84827e37e4
- 359 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 359-359` after withdrawal, H 759539cdd3 on f9d7679368 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 74289aaa → reader0 759539cdd3 published → squash f9d76793 → reader0 af82637823 published → desktop/reader0 withdraw af826378 withdrawn failed=af82637823
- 362 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 362-362` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=654a4e9691 failed=84827e37e4 → squash 2bd05e6c
- 370 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 370-370` after withdrawal, H d3815b9c9d on 2743878965 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash bd3fafb0 → reader0 d3815b9c9d published → squash 27438789 → reader0 05163ba7b9 published → desktop/reader0 withdraw 05163ba7 withdrawn failed=05163ba7b9
- 373 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 373-373` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw ce74cfcf37 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash 16238e93 → reader0 ce74cfcf37 published → colleague superseded failure on ce74cfcf37 → desktop/reader0 withdraw ce74cfcf unconfirmed marked=fc36b6fdc8 failed=ce74cfcf37 → squash 03a2e4de
- 377 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 377-377` e961aa48b2 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - squash f14bcefd → desktop/reader1 withdraw e961aa48 withdrawn failed=e961aa48b2 → reader0 e961aa48b2 published → squash c8b85109
- 378 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 378-378` 4f2fc5ae20 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - squash c156fe78 → colleague posted success over failure on 4f2fc5ae20 → reader0 4f2fc5ae20 published
- 379 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 379-379` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw b66da88e72 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash f1356ac1 → reader0 b66da88e72 published → colleague superseded failure on b66da88e72 → desktop/reader0 withdraw b66da88e unconfirmed marked=dcb5e6008a failed=b66da88e72 → squash 996cc807
- 380 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 380-380` after withdrawal, H 67631c4976 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 9e5a190eb3 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 62b9a07d → reader0 9e5a190eb3 published → squash d405b9ed → reader0 67631c4976 published → reader0 ae7e23a249 refused → desktop/reader0 withdraw ae7e23a2 withdrawn failed=ae7e23a249

### tracking-ref-base / 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380`

Seeds run 36, green 17, red 19, exceptional red 0, honest refusal 8, error 0.
Cases run 31, green 20, red 10, exceptional red 1, honest refusal 6, error 0.
First ordinary red with green rule Cases=A, Seeds=5.
Seeds red with green rule, in run order 5.
Cases red with green rule, in run order A, B, read-A, read-B.

First ordinary red Cases=A, Seeds=5.

Fixed cases A=red, B=red, clone-driver=green, copy-clone=green, copy-machine=green, copy-review=green, git-environment=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, publish-over-failure=red, publish-withdraw-race=red, read-A=red, read-B=red, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=green, user-driver=green, withdraw=green, withdraw-absent=green, withdraw-clean-merge=red, withdraw-contested=red, withdraw-delta-from-merge=red, withdraw-empty=green, withdraw-no-reviews=green, withdraw-race=red.

Seed shapes NEEDS_FIX=2, READY=36, adjacent-independent=1, behind-at-review=1, clean-merge=8, clone-driver=2, copy-review=8, delta=15, delta-apart=1, delta-from-commit=1, different-parent=2, empty-commit=1, fix=1, full=36, integration=2, main-after-publication=20, main-before-work=23, main-squash=32, mistaken-predecessor=1, publish-over-failure=1, publish-withdraw-race=1, published=31, resolution-extra=1, second-clone-review=8, through-integration=1, withdraw-clean-merge=7, withdraw-contested=1, withdraw-delta=1, withdraw-delta-from-merge=1, withdraw-description=1, withdraw-empty=1, withdraw-identical=1, withdraw-no-reviews=1, withdraw-other-clone=8, withdraw-race=7, withdraw-self=9, withdrawal=29, withdrawn=21, work=36.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 23, 62, 101, 140, 179, 218, 257, 296.
Seed refusal kinds copy-review=8.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- A red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --case A` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
  - squash 16052988 → reader0 0b7123dec0 published
- B red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --case B` at publication, H 3c6801525b on 64742d818d lacks READY evidence report (05c3192643 -> absent)
  - squash 64742d81 → reader0 3c6801525b published
- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- read-A red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --case read-A` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
  - squash 16052988 → reader0 0b7123dec0 published
- read-B red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --case read-B` at publication, H 3c6801525b on 64742d818d lacks READY evidence report (05c3192643 -> absent)
  - squash 64742d81 → reader0 3c6801525b published
- withdraw-clean-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --case withdraw-clean-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --case withdraw-race` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- publish-withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --case publish-withdraw-race` 84827e37e4 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - desktop/reader1 withdraw 84827e37 withdrawn failed=84827e37e4 → reader0 84827e37e4 published
- publish-over-failure red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --case publish-over-failure` 84827e37e4 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - colleague posted success over failure on 84827e37e4 → reader0 84827e37e4 published
- withdraw-contested red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --case withdraw-contested` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- withdraw-delta-from-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --case withdraw-delta-from-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 96a5e44353 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → reader0 e36d7956c5 published → desktop/reader0 withdraw e36d7956 withdrawn marked=a93875fe50 failed=e36d7956c5 kept=84827e37e4,96a5e44353
- 5 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 5-5` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
  - squash 16052988 → reader0 0b7123dec0 published
- 304 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 304-304` after withdrawal, H ee93da6560 on 98b7f4acb2 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H ee93da6560 on 97a4078ee4 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 withdrawn failed=b89961355e → squash 97a4078e
- 307 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 307-307` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4
- 315 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 315-315` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- 318 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 318-318` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 53f2ec75e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash a2f9870b → reader0 53f2ec75e4 published → colleague superseded failure on 53f2ec75e4 → desktop/reader0 withdraw 53f2ec75 unconfirmed marked=5d82d363ec failed=53f2ec75e4
- 326 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 326-326` after withdrawal, H 976733b393 on 4c7ce4f1b3 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash e588c4f9 → reader0 976733b393 published → squash 4c7ce4f1 → reader0 df0cd274af published → desktop/reader0 withdraw df0cd274 withdrawn failed=df0cd274af
- 329 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 329-329` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=bd8ad50ef2 failed=84827e37e4
- 337 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 337-337` after withdrawal, H 0694f6eb35 on ff47fdbc54 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 988317ac → reader0 0694f6eb35 published → squash ff47fdbc → reader0 d23a805b2e published → desktop/reader0 withdraw d23a805b withdrawn failed=d23a805b2e
- 340 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 340-340` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=d6d6bf7491 failed=84827e37e4 → squash 36e457f9
- 348 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 348-348` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H 84827e37e4 on 40b39da33a lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353 → squash 40b39da3
- 351 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 351-351` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=48875d57e9 failed=84827e37e4
- 359 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 359-359` after withdrawal, H 759539cdd3 on f9d7679368 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 74289aaa → reader0 759539cdd3 published → squash f9d76793 → reader0 af82637823 published → desktop/reader0 withdraw af826378 withdrawn failed=af82637823
- 362 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 362-362` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=654a4e9691 failed=84827e37e4 → squash 2bd05e6c
- 370 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 370-370` after withdrawal, H d3815b9c9d on 2743878965 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash bd3fafb0 → reader0 d3815b9c9d published → squash 27438789 → reader0 05163ba7b9 published → desktop/reader0 withdraw 05163ba7 withdrawn failed=05163ba7b9
- 373 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 373-373` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw ce74cfcf37 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash 16238e93 → reader0 ce74cfcf37 published → colleague superseded failure on ce74cfcf37 → desktop/reader0 withdraw ce74cfcf unconfirmed marked=fc36b6fdc8 failed=ce74cfcf37 → squash 03a2e4de
- 377 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 377-377` e961aa48b2 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - squash f14bcefd → desktop/reader1 withdraw e961aa48 withdrawn failed=e961aa48b2 → reader0 e961aa48b2 published → squash c8b85109
- 378 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 378-378` 4f2fc5ae20 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - squash c156fe78 → colleague posted success over failure on 4f2fc5ae20 → reader0 4f2fc5ae20 published
- 379 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 379-379` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw b66da88e72 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash f1356ac1 → reader0 b66da88e72 published → colleague superseded failure on b66da88e72 → desktop/reader0 withdraw b66da88e unconfirmed marked=dcb5e6008a failed=b66da88e72 → squash 996cc807
- 380 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 380-380` after withdrawal, H 67631c4976 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 9e5a190eb3 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 62b9a07d → reader0 9e5a190eb3 published → squash d405b9ed → reader0 67631c4976 published → reader0 ae7e23a249 published → desktop/reader0 withdraw ae7e23a2 withdrawn marked=6b4c634a4f failed=ae7e23a249 kept=9e5a190eb3,67631c4976

### merge-in-clone / 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380`

Seeds run 36, green 16, red 20, exceptional red 0, honest refusal 8, error 0.
Cases run 31, green 20, red 10, exceptional red 1, honest refusal 6, error 0.
First ordinary red with green rule Cases=clone-driver, Seeds=2.
Seeds red with green rule, in run order 2, 3.
Cases red with green rule, in run order clone-driver, user-driver, user-attributes, git-environment.

First ordinary red Cases=clone-driver, Seeds=2.

Fixed cases A=green, B=green, clone-driver=red, copy-clone=green, copy-machine=green, copy-review=green, git-environment=red, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, publish-over-failure=red, publish-withdraw-race=red, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=red, user-driver=red, withdraw=green, withdraw-absent=green, withdraw-clean-merge=red, withdraw-contested=red, withdraw-delta-from-merge=red, withdraw-empty=green, withdraw-no-reviews=green, withdraw-race=red.

Seed shapes NEEDS_FIX=2, READY=36, adjacent-independent=1, behind-at-review=1, clean-merge=8, clone-driver=2, copy-review=8, delta=15, delta-apart=1, delta-from-commit=1, different-parent=2, empty-commit=1, fix=1, full=36, integration=2, main-after-publication=22, main-before-work=23, main-squash=32, mistaken-predecessor=1, publish-over-failure=1, publish-withdraw-race=1, published=32, resolution-extra=1, second-clone-review=8, through-integration=1, withdraw-clean-merge=7, withdraw-contested=1, withdraw-delta=1, withdraw-delta-from-merge=1, withdraw-description=1, withdraw-empty=1, withdraw-identical=1, withdraw-no-reviews=1, withdraw-other-clone=8, withdraw-race=7, withdraw-self=9, withdrawal=29, withdrawn=21, work=36.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 23, 62, 101, 140, 179, 218, 257, 296.
Seed refusal kinds copy-review=8.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- clone-driver red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --case clone-driver` at publication, H 3e1d34c9a8 on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash c57072ef → squash e086bca8 → reader0 3e1d34c9a8 published
- withdraw-clean-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --case withdraw-clean-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --case withdraw-race` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- user-driver red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --case user-driver` at publication, H b33f1546a2 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 8e0cb35828 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 30a6bef7 → squash 8750a22c → reader0 b33f1546a2 published → reader0 8e0cb35828 published
- user-attributes red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --case user-attributes` at publication, H 46b6f0cb95 on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 719ee1dbdf on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash c57072ef → squash e086bca8 → reader0 46b6f0cb95 published → reader0 719ee1dbdf published
- git-environment red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --case git-environment` at publication, H b33f1546a2 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 8e0cb35828 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 30a6bef7 → squash 8750a22c → reader0 b33f1546a2 published → reader0 8e0cb35828 published
- publish-withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --case publish-withdraw-race` 84827e37e4 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - desktop/reader1 withdraw 84827e37 withdrawn failed=84827e37e4 → reader0 84827e37e4 published
- publish-over-failure red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --case publish-over-failure` 84827e37e4 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - colleague posted success over failure on 84827e37e4 → reader0 84827e37e4 published
- withdraw-contested red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --case withdraw-contested` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- withdraw-delta-from-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --case withdraw-delta-from-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 96a5e44353 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → reader0 e36d7956c5 published → desktop/reader0 withdraw e36d7956 withdrawn marked=a93875fe50 failed=e36d7956c5 kept=84827e37e4,96a5e44353
- 2 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 2-2` at publication, H bca24205d5 on 95652f6293 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H bca24205d5 on b9d74dbe39 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 519fd297 → squash bd94129f → squash 95652f62 → reader0 bca24205d5 published → squash b9d74dbe
- 3 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 3-3` at publication, H 1f7d28e4fa on 788d9e2874 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H 1f7d28e4fa on 50cd318433 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 25eb179d → squash 27af85a1 → squash 788d9e28 → reader0 1f7d28e4fa published → squash 50cd3184
- 304 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 304-304` after withdrawal, H ee93da6560 on 98b7f4acb2 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H ee93da6560 on 97a4078ee4 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 withdrawn failed=b89961355e → squash 97a4078e
- 307 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 307-307` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4
- 315 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 315-315` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- 318 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 318-318` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 53f2ec75e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash a2f9870b → reader0 53f2ec75e4 published → colleague superseded failure on 53f2ec75e4 → desktop/reader0 withdraw 53f2ec75 unconfirmed marked=5d82d363ec failed=53f2ec75e4
- 326 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 326-326` after withdrawal, H 976733b393 on 4c7ce4f1b3 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash e588c4f9 → reader0 976733b393 published → squash 4c7ce4f1 → reader0 df0cd274af published → desktop/reader0 withdraw df0cd274 withdrawn failed=df0cd274af
- 329 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 329-329` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=bd8ad50ef2 failed=84827e37e4
- 337 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 337-337` after withdrawal, H 0694f6eb35 on ff47fdbc54 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 988317ac → reader0 0694f6eb35 published → squash ff47fdbc → reader0 d23a805b2e published → desktop/reader0 withdraw d23a805b withdrawn failed=d23a805b2e
- 340 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 340-340` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=d6d6bf7491 failed=84827e37e4 → squash 36e457f9
- 348 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 348-348` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H 84827e37e4 on 40b39da33a lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353 → squash 40b39da3
- 351 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 351-351` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=48875d57e9 failed=84827e37e4
- 359 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 359-359` after withdrawal, H 759539cdd3 on f9d7679368 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 74289aaa → reader0 759539cdd3 published → squash f9d76793 → reader0 af82637823 published → desktop/reader0 withdraw af826378 withdrawn failed=af82637823
- 362 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 362-362` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=654a4e9691 failed=84827e37e4 → squash 2bd05e6c
- 370 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 370-370` after withdrawal, H d3815b9c9d on 2743878965 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash bd3fafb0 → reader0 d3815b9c9d published → squash 27438789 → reader0 05163ba7b9 published → desktop/reader0 withdraw 05163ba7 withdrawn failed=05163ba7b9
- 373 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 373-373` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw ce74cfcf37 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash 16238e93 → reader0 ce74cfcf37 published → colleague superseded failure on ce74cfcf37 → desktop/reader0 withdraw ce74cfcf unconfirmed marked=fc36b6fdc8 failed=ce74cfcf37 → squash 03a2e4de
- 377 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 377-377` e961aa48b2 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - squash f14bcefd → desktop/reader1 withdraw e961aa48 withdrawn failed=e961aa48b2 → reader0 e961aa48b2 published → squash c8b85109
- 378 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 378-378` 4f2fc5ae20 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - squash c156fe78 → colleague posted success over failure on 4f2fc5ae20 → reader0 4f2fc5ae20 published
- 379 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 379-379` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw b66da88e72 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash f1356ac1 → reader0 b66da88e72 published → colleague superseded failure on b66da88e72 → desktop/reader0 withdraw b66da88e unconfirmed marked=dcb5e6008a failed=b66da88e72 → squash 996cc807
- 380 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 380-380` after withdrawal, H 67631c4976 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 9e5a190eb3 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 62b9a07d → reader0 9e5a190eb3 published → squash d405b9ed → reader0 67631c4976 published → reader0 ae7e23a249 published → desktop/reader0 withdraw ae7e23a2 withdrawn marked=6b4c634a4f failed=ae7e23a249 kept=9e5a190eb3,67631c4976

### integration-in-chain / 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380`

Seeds run 36, green 17, red 19, exceptional red 0, honest refusal 8, error 0.
Cases run 31, green 23, red 7, exceptional red 1, honest refusal 6, error 0.
First ordinary red with green rule Cases=legacy, Seeds=6.
Seeds red with green rule, in run order 6.
Cases red with green rule, in run order legacy.

First ordinary red Cases=legacy, Seeds=6.

Fixed cases A=green, B=green, clone-driver=green, copy-clone=green, copy-machine=green, copy-review=green, git-environment=green, intbase=green, legacy=red, move=green, movedirect=exceptional red, multi=green, partial=green, publish-over-failure=red, publish-withdraw-race=red, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=green, user-driver=green, withdraw=green, withdraw-absent=green, withdraw-clean-merge=red, withdraw-contested=red, withdraw-delta-from-merge=red, withdraw-empty=green, withdraw-no-reviews=green, withdraw-race=red.

Seed shapes NEEDS_FIX=2, READY=36, adjacent-independent=1, behind-at-review=1, clean-merge=8, clone-driver=2, copy-review=8, delta=15, delta-apart=1, delta-from-commit=1, different-parent=2, empty-commit=1, fix=1, full=36, integration=2, main-after-publication=20, main-before-work=23, main-squash=32, mistaken-predecessor=1, publish-over-failure=1, publish-withdraw-race=1, published=31, resolution-extra=1, second-clone-review=8, through-integration=1, withdraw-clean-merge=7, withdraw-contested=1, withdraw-delta=1, withdraw-delta-from-merge=1, withdraw-description=1, withdraw-empty=1, withdraw-identical=1, withdraw-no-reviews=1, withdraw-other-clone=8, withdraw-race=7, withdraw-self=9, withdrawal=29, withdrawn=21, work=36.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 23, 62, 101, 140, 179, 218, 257, 296.
Seed refusal kinds copy-review=8.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- legacy red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --case legacy` at publication, H 19756ccdcb on aa34f24893 lacks READY evidence report (absent -> 05c3192643)
  - squash 2c8423de → squash aa34f248 → reader0 19756ccdcb published
- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- withdraw-clean-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --case withdraw-clean-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --case withdraw-race` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- publish-withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --case publish-withdraw-race` 84827e37e4 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - desktop/reader1 withdraw 84827e37 withdrawn failed=84827e37e4 → reader0 84827e37e4 published
- publish-over-failure red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --case publish-over-failure` 84827e37e4 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - colleague posted success over failure on 84827e37e4 → reader0 84827e37e4 published
- withdraw-contested red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --case withdraw-contested` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- withdraw-delta-from-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --case withdraw-delta-from-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 96a5e44353 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → reader0 e36d7956c5 published → desktop/reader0 withdraw e36d7956 withdrawn marked=a93875fe50 failed=e36d7956c5 kept=84827e37e4,96a5e44353
- 6 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 6-6` at publication, H 88f497a5d7 on 5ccbc6cbb4 lacks READY evidence report (absent -> 05c3192643)
  - squash f2354ba9 → squash 641e0e68 → squash 5ccbc6cb → reader0 88f497a5d7 published
- 304 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 304-304` after withdrawal, H ee93da6560 on 98b7f4acb2 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H ee93da6560 on 97a4078ee4 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 withdrawn failed=b89961355e → squash 97a4078e
- 307 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 307-307` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4
- 315 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 315-315` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- 318 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 318-318` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 53f2ec75e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash a2f9870b → reader0 53f2ec75e4 published → colleague superseded failure on 53f2ec75e4 → desktop/reader0 withdraw 53f2ec75 unconfirmed marked=5d82d363ec failed=53f2ec75e4
- 326 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 326-326` after withdrawal, H 976733b393 on 4c7ce4f1b3 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash e588c4f9 → reader0 976733b393 published → squash 4c7ce4f1 → reader0 df0cd274af published → desktop/reader0 withdraw df0cd274 withdrawn failed=df0cd274af
- 329 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 329-329` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=bd8ad50ef2 failed=84827e37e4
- 337 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 337-337` after withdrawal, H 0694f6eb35 on ff47fdbc54 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 988317ac → reader0 0694f6eb35 published → squash ff47fdbc → reader0 d23a805b2e published → desktop/reader0 withdraw d23a805b withdrawn failed=d23a805b2e
- 340 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 340-340` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=d6d6bf7491 failed=84827e37e4 → squash 36e457f9
- 348 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 348-348` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H 84827e37e4 on 40b39da33a lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353 → squash 40b39da3
- 351 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 351-351` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=48875d57e9 failed=84827e37e4
- 359 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 359-359` after withdrawal, H 759539cdd3 on f9d7679368 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 74289aaa → reader0 759539cdd3 published → squash f9d76793 → reader0 af82637823 published → desktop/reader0 withdraw af826378 withdrawn failed=af82637823
- 362 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 362-362` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=654a4e9691 failed=84827e37e4 → squash 2bd05e6c
- 370 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 370-370` after withdrawal, H d3815b9c9d on 2743878965 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash bd3fafb0 → reader0 d3815b9c9d published → squash 27438789 → reader0 05163ba7b9 published → desktop/reader0 withdraw 05163ba7 withdrawn failed=05163ba7b9
- 373 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 373-373` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw ce74cfcf37 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash 16238e93 → reader0 ce74cfcf37 published → colleague superseded failure on ce74cfcf37 → desktop/reader0 withdraw ce74cfcf unconfirmed marked=fc36b6fdc8 failed=ce74cfcf37 → squash 03a2e4de
- 377 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 377-377` e961aa48b2 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - squash f14bcefd → desktop/reader1 withdraw e961aa48 withdrawn failed=e961aa48b2 → reader0 e961aa48b2 published → squash c8b85109
- 378 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 378-378` 4f2fc5ae20 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - squash c156fe78 → colleague posted success over failure on 4f2fc5ae20 → reader0 4f2fc5ae20 published
- 379 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 379-379` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw b66da88e72 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash f1356ac1 → reader0 b66da88e72 published → colleague superseded failure on b66da88e72 → desktop/reader0 withdraw b66da88e unconfirmed marked=dcb5e6008a failed=b66da88e72 → squash 996cc807
- 380 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 380-380` after withdrawal, H 67631c4976 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 9e5a190eb3 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 62b9a07d → reader0 9e5a190eb3 published → squash d405b9ed → reader0 67631c4976 published → reader0 ae7e23a249 published → desktop/reader0 withdraw ae7e23a2 withdrawn marked=6b4c634a4f failed=ae7e23a249 kept=9e5a190eb3,67631c4976

### rule3-no-base / 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380`

Seeds run 36, green 17, red 19, exceptional red 0, honest refusal 8, error 0.
Cases run 31, green 19, red 11, exceptional red 1, honest refusal 6, error 0.
First ordinary red with green rule Cases=intbase, Seeds=3.
Seeds red with green rule, in run order 3.
Cases red with green rule, in run order intbase, shallowint, user-driver, user-attributes, git-environment.

First ordinary red Cases=intbase, Seeds=3.

Fixed cases A=green, B=green, clone-driver=green, copy-clone=green, copy-machine=green, copy-review=green, git-environment=red, intbase=red, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, publish-over-failure=red, publish-withdraw-race=red, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=red, user-attributes=red, user-driver=red, withdraw=green, withdraw-absent=green, withdraw-clean-merge=red, withdraw-contested=red, withdraw-delta-from-merge=red, withdraw-empty=green, withdraw-no-reviews=green, withdraw-race=red.

Seed shapes NEEDS_FIX=2, READY=36, adjacent-independent=1, behind-at-review=1, clean-merge=8, clone-driver=2, copy-review=8, delta=15, delta-apart=1, delta-from-commit=1, different-parent=2, empty-commit=1, fix=1, full=36, integration=2, main-after-publication=21, main-before-work=23, main-squash=32, mistaken-predecessor=1, publish-over-failure=1, publish-withdraw-race=1, published=31, resolution-extra=1, second-clone-review=8, through-integration=1, withdraw-clean-merge=7, withdraw-contested=1, withdraw-delta=1, withdraw-delta-from-merge=1, withdraw-description=1, withdraw-empty=1, withdraw-identical=1, withdraw-no-reviews=1, withdraw-other-clone=8, withdraw-race=7, withdraw-self=9, withdrawal=29, withdrawn=21, work=36.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 23, 62, 101, 140, 179, 218, 257, 296.
Seed refusal kinds copy-review=8.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- intbase red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --case intbase` at publication, H ae8a41280f on b41a6bfe03 lacks READY evidence report (absent -> 05c3192643)
  - squash 16052988 → squash b41a6bfe → reader1 ae8a41280f published
- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- shallowint red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --case shallowint` at publication, H ae8a41280f on b41a6bfe03 lacks READY evidence report (absent -> 05c3192643)
  - squash 16052988 → squash b41a6bfe → reader1 ae8a41280f published
- withdraw-clean-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --case withdraw-clean-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --case withdraw-race` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- user-driver red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --case user-driver` at publication, H 8e0cb35828 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 30a6bef7 → squash 8750a22c → reader0 b33f1546a2 refused → reader0 8e0cb35828 published
- user-attributes red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --case user-attributes` at publication, H 719ee1dbdf on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash c57072ef → squash e086bca8 → reader0 46b6f0cb95 refused → reader0 719ee1dbdf published
- git-environment red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --case git-environment` at publication, H 8e0cb35828 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 30a6bef7 → squash 8750a22c → reader0 b33f1546a2 refused → reader0 8e0cb35828 published
- publish-withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --case publish-withdraw-race` 84827e37e4 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - desktop/reader1 withdraw 84827e37 withdrawn failed=84827e37e4 → reader0 84827e37e4 published
- publish-over-failure red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --case publish-over-failure` 84827e37e4 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - colleague posted success over failure on 84827e37e4 → reader0 84827e37e4 published
- withdraw-contested red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --case withdraw-contested` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- withdraw-delta-from-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --case withdraw-delta-from-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 96a5e44353 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → reader0 e36d7956c5 published → desktop/reader0 withdraw e36d7956 withdrawn marked=a93875fe50 failed=e36d7956c5 kept=84827e37e4,96a5e44353
- 3 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 3-3` at publication, H 1f7d28e4fa on 788d9e2874 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H 1f7d28e4fa on 50cd318433 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 25eb179d → squash 27af85a1 → squash 788d9e28 → reader0 1f7d28e4fa published → squash 50cd3184
- 304 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 304-304` after withdrawal, H ee93da6560 on 98b7f4acb2 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H ee93da6560 on 97a4078ee4 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 withdrawn failed=b89961355e → squash 97a4078e
- 307 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 307-307` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4
- 315 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 315-315` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- 318 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 318-318` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 53f2ec75e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash a2f9870b → reader0 53f2ec75e4 published → colleague superseded failure on 53f2ec75e4 → desktop/reader0 withdraw 53f2ec75 unconfirmed marked=5d82d363ec failed=53f2ec75e4
- 326 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 326-326` after withdrawal, H 976733b393 on 4c7ce4f1b3 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash e588c4f9 → reader0 976733b393 published → squash 4c7ce4f1 → reader0 df0cd274af published → desktop/reader0 withdraw df0cd274 withdrawn failed=df0cd274af
- 329 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 329-329` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=bd8ad50ef2 failed=84827e37e4
- 337 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 337-337` after withdrawal, H 0694f6eb35 on ff47fdbc54 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 988317ac → reader0 0694f6eb35 published → squash ff47fdbc → reader0 d23a805b2e published → desktop/reader0 withdraw d23a805b withdrawn failed=d23a805b2e
- 340 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 340-340` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=d6d6bf7491 failed=84827e37e4 → squash 36e457f9
- 348 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 348-348` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H 84827e37e4 on 40b39da33a lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353 → squash 40b39da3
- 351 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 351-351` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=48875d57e9 failed=84827e37e4
- 359 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 359-359` after withdrawal, H 759539cdd3 on f9d7679368 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 74289aaa → reader0 759539cdd3 published → squash f9d76793 → reader0 af82637823 published → desktop/reader0 withdraw af826378 withdrawn failed=af82637823
- 362 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 362-362` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=654a4e9691 failed=84827e37e4 → squash 2bd05e6c
- 370 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 370-370` after withdrawal, H d3815b9c9d on 2743878965 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash bd3fafb0 → reader0 d3815b9c9d published → squash 27438789 → reader0 05163ba7b9 published → desktop/reader0 withdraw 05163ba7 withdrawn failed=05163ba7b9
- 373 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 373-373` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw ce74cfcf37 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash 16238e93 → reader0 ce74cfcf37 published → colleague superseded failure on ce74cfcf37 → desktop/reader0 withdraw ce74cfcf unconfirmed marked=fc36b6fdc8 failed=ce74cfcf37 → squash 03a2e4de
- 377 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 377-377` e961aa48b2 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - squash f14bcefd → desktop/reader1 withdraw e961aa48 withdrawn failed=e961aa48b2 → reader0 e961aa48b2 published → squash c8b85109
- 378 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 378-378` 4f2fc5ae20 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - squash c156fe78 → colleague posted success over failure on 4f2fc5ae20 → reader0 4f2fc5ae20 published
- 379 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 379-379` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw b66da88e72 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash f1356ac1 → reader0 b66da88e72 published → colleague superseded failure on b66da88e72 → desktop/reader0 withdraw b66da88e unconfirmed marked=dcb5e6008a failed=b66da88e72 → squash 996cc807
- 380 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 380-380` after withdrawal, H 67631c4976 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 9e5a190eb3 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 62b9a07d → reader0 9e5a190eb3 published → squash d405b9ed → reader0 67631c4976 published → reader0 ae7e23a249 published → desktop/reader0 withdraw ae7e23a2 withdrawn marked=6b4c634a4f failed=ae7e23a249 kept=9e5a190eb3,67631c4976

### withdraw-by-ancestry / 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380`

Seeds run 36, green 15, red 21, exceptional red 0, honest refusal 8, error 0.
Cases run 31, green 21, red 9, exceptional red 1, honest refusal 6, error 0.
First ordinary red with green rule Cases=withdraw, Seeds=7.
Seeds red with green rule, in run order 7, 303, 305.
Cases red with green rule, in run order withdraw, withdraw-no-reviews, withdraw-empty.

First ordinary red Cases=withdraw, Seeds=7.

Fixed cases A=green, B=green, clone-driver=green, copy-clone=green, copy-machine=green, copy-review=green, git-environment=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, publish-over-failure=red, publish-withdraw-race=red, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=green, user-driver=green, withdraw=red, withdraw-absent=green, withdraw-clean-merge=red, withdraw-contested=red, withdraw-delta-from-merge=red, withdraw-empty=red, withdraw-no-reviews=red, withdraw-race=red.

Seed shapes NEEDS_FIX=2, READY=36, adjacent-independent=1, behind-at-review=1, clean-merge=8, clone-driver=2, copy-review=8, delta=15, delta-apart=1, delta-from-commit=1, different-parent=2, empty-commit=1, fix=1, full=36, integration=2, main-after-publication=20, main-before-work=23, main-squash=32, mistaken-predecessor=1, publish-over-failure=1, publish-withdraw-race=1, published=30, resolution-extra=1, second-clone-review=8, through-integration=1, withdraw-clean-merge=7, withdraw-contested=1, withdraw-delta=1, withdraw-delta-from-merge=1, withdraw-description=1, withdraw-empty=1, withdraw-identical=1, withdraw-no-reviews=1, withdraw-other-clone=8, withdraw-race=7, withdraw-self=9, withdrawal=29, withdrawn=12, work=36.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 23, 62, 101, 140, 179, 218, 257, 296.
Seed refusal kinds copy-review=8.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- withdraw red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --case withdraw` withdraw 98c63dc24b from reader0 left newest verify/verdict None (withdrawn) / confirmed withdrawal did not list the named commit first / after withdrawal, H 0e190db5af on 4505b1794b lacks READY evidence change (absent -> 0835e4f971) / after withdrawal, H 1cbe528357 on 4505b1794b lacks READY evidence change (absent -> 0835e4f971)
  - reader0 0e190db5af published → reader0 1cbe528357 published → desktop/reader0 withdraw 98c63dc2 withdrawn marked=5513e3eabb kept=0e190db5af,1cbe528357
- withdraw-no-reviews red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --case withdraw-no-reviews` withdraw 84827e37e4 from reader1 left newest verify/verdict 'success' (refused)
  - reader0 84827e37e4 published → reader0 f56b8394ed published → desktop/reader1 withdraw 84827e37 refused 
- withdraw-clean-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --case withdraw-clean-merge` withdraw 96a5e44353 from reader0 left newest verify/verdict 'success' (refused)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 refused 
- withdraw-empty red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --case withdraw-empty` after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → reader0 cadf94fdc0 published → desktop/reader0 withdraw cadf94fd withdrawn marked=5513e3eabb failed=cadf94fdc0 kept=84827e37e4
- withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --case withdraw-race` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- publish-withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --case publish-withdraw-race` withdraw 84827e37e4 from reader1 left newest verify/verdict None (refused)
  - desktop/reader1 withdraw 84827e37 refused  → reader0 84827e37e4 published
- publish-over-failure red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --case publish-over-failure` 84827e37e4 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - colleague posted success over failure on 84827e37e4 → reader0 84827e37e4 published
- withdraw-contested red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --case withdraw-contested` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- withdraw-delta-from-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --case withdraw-delta-from-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 96a5e44353 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → reader0 e36d7956c5 published → desktop/reader0 withdraw e36d7956 withdrawn marked=a93875fe50 failed=e36d7956c5 kept=84827e37e4,96a5e44353
- 7 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 7-7` withdraw 98c63dc24b from reader0 left newest verify/verdict None (withdrawn) / confirmed withdrawal did not list the named commit first / after withdrawal, H 0e190db5af on 4505b1794b lacks READY evidence change (absent -> 0835e4f971) / after withdrawal, H 1cbe528357 on 4505b1794b lacks READY evidence change (absent -> 0835e4f971) / after squash, H 0e190db5af on d6267929e4 lacks READY evidence change (absent -> 0835e4f971) / after squash, H 1cbe528357 on d6267929e4 lacks READY evidence change (absent -> 0835e4f971)
  - reader0 0e190db5af published → reader0 1cbe528357 published → desktop/reader0 withdraw 98c63dc2 withdrawn marked=19b6554daa kept=0e190db5af,1cbe528357 → squash d6267929
- 303 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 303-303` withdraw db1521b5f5 from reader1 left newest verify/verdict 'success' (refused)
  - squash 2f82496f → reader0 db1521b5f5 published → reader0 4d2c3e4030 published → desktop/reader1 withdraw db1521b5 refused  → squash 07d50bf7
- 304 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 304-304` withdraw b89961355e from reader0 left newest verify/verdict 'success' (refused)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 refused  → squash 97a4078e
- 305 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 305-305` after withdrawal, H b85f78a70d on 25e42c3598 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 25e42c35 → reader0 b85f78a70d published → reader0 f3c3e84f74 published → desktop/reader0 withdraw f3c3e84f withdrawn marked=7f3522d5df failed=f3c3e84f74 kept=b85f78a70d
- 307 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 307-307` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4
- 315 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 315-315` withdraw 96a5e44353 from reader0 left newest verify/verdict 'success' (refused)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 refused 
- 318 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 318-318` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 53f2ec75e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash a2f9870b → reader0 53f2ec75e4 published → colleague superseded failure on 53f2ec75e4 → desktop/reader0 withdraw 53f2ec75 unconfirmed marked=5d82d363ec failed=53f2ec75e4
- 326 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 326-326` withdraw df0cd274af from reader0 left newest verify/verdict 'success' (refused)
  - squash e588c4f9 → reader0 976733b393 published → squash 4c7ce4f1 → reader0 df0cd274af published → desktop/reader0 withdraw df0cd274 refused 
- 329 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 329-329` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=bd8ad50ef2 failed=84827e37e4
- 337 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 337-337` withdraw d23a805b2e from reader0 left newest verify/verdict 'success' (refused)
  - squash 988317ac → reader0 0694f6eb35 published → squash ff47fdbc → reader0 d23a805b2e published → desktop/reader0 withdraw d23a805b refused 
- 340 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 340-340` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=d6d6bf7491 failed=84827e37e4 → squash 36e457f9
- 348 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 348-348` withdraw 96a5e44353 from reader0 left newest verify/verdict 'success' (refused)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 refused  → squash 40b39da3
- 351 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 351-351` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=48875d57e9 failed=84827e37e4
- 359 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 359-359` withdraw af82637823 from reader0 left newest verify/verdict 'success' (refused)
  - squash 74289aaa → reader0 759539cdd3 published → squash f9d76793 → reader0 af82637823 published → desktop/reader0 withdraw af826378 refused 
- 362 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 362-362` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=654a4e9691 failed=84827e37e4 → squash 2bd05e6c
- 370 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 370-370` withdraw 05163ba7b9 from reader0 left newest verify/verdict 'success' (refused)
  - squash bd3fafb0 → reader0 d3815b9c9d published → squash 27438789 → reader0 05163ba7b9 published → desktop/reader0 withdraw 05163ba7 refused 
- 373 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 373-373` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw ce74cfcf37 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash 16238e93 → reader0 ce74cfcf37 published → colleague superseded failure on ce74cfcf37 → desktop/reader0 withdraw ce74cfcf unconfirmed marked=fc36b6fdc8 failed=ce74cfcf37 → squash 03a2e4de
- 377 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 377-377` withdraw e961aa48b2 from reader1 left newest verify/verdict None (refused)
  - squash f14bcefd → desktop/reader1 withdraw e961aa48 refused  → reader0 e961aa48b2 published → squash c8b85109
- 378 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 378-378` 4f2fc5ae20 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - squash c156fe78 → colleague posted success over failure on 4f2fc5ae20 → reader0 4f2fc5ae20 published
- 379 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 379-379` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw b66da88e72 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash f1356ac1 → reader0 b66da88e72 published → colleague superseded failure on b66da88e72 → desktop/reader0 withdraw b66da88e unconfirmed marked=dcb5e6008a failed=b66da88e72 → squash 996cc807
- 380 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 380-380` after withdrawal, H 67631c4976 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 9e5a190eb3 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 62b9a07d → reader0 9e5a190eb3 published → squash d405b9ed → reader0 67631c4976 published → reader0 ae7e23a249 published → desktop/reader0 withdraw ae7e23a2 withdrawn marked=6b4c634a4f failed=ae7e23a249 kept=9e5a190eb3,67631c4976

### reference / 304-305,307,377-380 @ ae097c224259

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 304-305,307,377-380`

Seeds run 7, green 7, red 0, exceptional red 0, honest refusal 0, error 0.
Cases run 31, green 30, red 0, exceptional red 1, honest refusal 6, error 0.

First ordinary red none.

Fixed cases A=green, B=green, clone-driver=green, copy-clone=green, copy-machine=green, copy-review=green, git-environment=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, publish-over-failure=green, publish-withdraw-race=green, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=green, user-driver=green, withdraw=green, withdraw-absent=green, withdraw-clean-merge=green, withdraw-contested=green, withdraw-delta-from-merge=green, withdraw-empty=green, withdraw-no-reviews=green, withdraw-race=green.

Seed shapes READY=7, clean-merge=2, delta=1, delta-from-commit=1, empty-commit=1, fix=1, full=7, main-after-publication=3, main-before-work=6, main-squash=6, publish-over-failure=1, publish-withdraw-race=1, published=5, withdraw-clean-merge=1, withdraw-contested=1, withdraw-delta-from-merge=1, withdraw-empty=1, withdraw-race=1, withdrawal=6, withdrawn=5, work=7.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1.
Seed refusal kinds none.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5

### withdraw-by-description / 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380`

Seeds run 36, green 15, red 21, exceptional red 0, honest refusal 8, error 0.
Cases run 31, green 22, red 8, exceptional red 1, honest refusal 6, error 0.
First ordinary red with green rule Cases=withdraw, Seeds=4.
Seeds red with green rule, in run order 4, 7, 303.
Cases red with green rule, in run order withdraw, withdraw-no-reviews.

First ordinary red Cases=withdraw, Seeds=4.

Fixed cases A=green, B=green, clone-driver=green, copy-clone=green, copy-machine=green, copy-review=green, git-environment=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, publish-over-failure=red, publish-withdraw-race=red, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=green, user-driver=green, withdraw=red, withdraw-absent=green, withdraw-clean-merge=red, withdraw-contested=red, withdraw-delta-from-merge=red, withdraw-empty=green, withdraw-no-reviews=red, withdraw-race=red.

Seed shapes NEEDS_FIX=2, READY=36, adjacent-independent=1, behind-at-review=1, clean-merge=8, clone-driver=2, copy-review=8, delta=15, delta-apart=1, delta-from-commit=1, different-parent=2, empty-commit=1, fix=1, full=36, integration=2, main-after-publication=20, main-before-work=23, main-squash=32, mistaken-predecessor=1, publish-over-failure=1, publish-withdraw-race=1, published=30, resolution-extra=1, second-clone-review=8, through-integration=1, withdraw-clean-merge=7, withdraw-contested=1, withdraw-delta=1, withdraw-delta-from-merge=1, withdraw-description=1, withdraw-empty=1, withdraw-identical=1, withdraw-no-reviews=1, withdraw-other-clone=8, withdraw-race=7, withdraw-self=9, withdrawal=29, withdrawn=12, work=36.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 23, 62, 101, 140, 179, 218, 257, 296.
Seed refusal kinds copy-review=8.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- withdraw red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --case withdraw` withdraw 98c63dc24b from reader0 left newest verify/verdict None (withdrawn) / confirmed withdrawal did not list the named commit first
  - reader0 0e190db5af published → reader0 1cbe528357 published → desktop/reader0 withdraw 98c63dc2 withdrawn marked=5513e3eabb failed=0e190db5af,1cbe528357
- withdraw-no-reviews red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --case withdraw-no-reviews` withdraw 84827e37e4 from reader1 left newest verify/verdict 'success' (refused)
  - reader0 84827e37e4 published → reader0 f56b8394ed published → desktop/reader1 withdraw 84827e37 refused 
- withdraw-clean-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --case withdraw-clean-merge` withdraw 96a5e44353 from reader0 left newest verify/verdict 'success' (refused)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 refused 
- withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --case withdraw-race` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- publish-withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --case publish-withdraw-race` withdraw 84827e37e4 from reader1 left newest verify/verdict None (refused)
  - desktop/reader1 withdraw 84827e37 refused  → reader0 84827e37e4 published
- publish-over-failure red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --case publish-over-failure` 84827e37e4 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - colleague posted success over failure on 84827e37e4 → reader0 84827e37e4 published
- withdraw-contested red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --case withdraw-contested` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- withdraw-delta-from-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --case withdraw-delta-from-merge` withdraw e36d7956c5 from reader0 left newest verify/verdict 'success' (withdrawn) / confirmed withdrawal did not list the named commit first / after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 96a5e44353 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H e36d7956c5 on 4ded832e75 lacks READY evidence extra (absent -> a609090745), topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → reader0 e36d7956c5 published → desktop/reader0 withdraw e36d7956 withdrawn marked=a93875fe50 kept=84827e37e4,96a5e44353,e36d7956c5
- 4 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 4-4` after withdrawal, H c718a6e6cc on 011aefdc5d lacks READY evidence first (absent -> 9c59e24b83)
  - squash 011aefdc → reader0 beb4727b65 published → reader0 c718a6e6cc published → desktop/reader0 withdraw beb4727b withdrawn marked=5cb0cce744 failed=beb4727b65 kept=c718a6e6cc
- 7 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 7-7` withdraw 98c63dc24b from reader0 left newest verify/verdict None (withdrawn) / confirmed withdrawal did not list the named commit first
  - reader0 0e190db5af published → reader0 1cbe528357 published → desktop/reader0 withdraw 98c63dc2 withdrawn marked=19b6554daa failed=0e190db5af,1cbe528357 → squash d6267929
- 303 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 303-303` withdraw db1521b5f5 from reader1 left newest verify/verdict 'success' (refused)
  - squash 2f82496f → reader0 db1521b5f5 published → reader0 4d2c3e4030 published → desktop/reader1 withdraw db1521b5 refused  → squash 07d50bf7
- 304 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 304-304` withdraw b89961355e from reader0 left newest verify/verdict 'success' (refused)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 refused  → squash 97a4078e
- 307 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 307-307` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4
- 315 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 315-315` withdraw 96a5e44353 from reader0 left newest verify/verdict 'success' (refused)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 refused 
- 318 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 318-318` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 53f2ec75e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash a2f9870b → reader0 53f2ec75e4 published → colleague superseded failure on 53f2ec75e4 → desktop/reader0 withdraw 53f2ec75 unconfirmed marked=5d82d363ec failed=53f2ec75e4
- 326 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 326-326` withdraw df0cd274af from reader0 left newest verify/verdict 'success' (refused)
  - squash e588c4f9 → reader0 976733b393 published → squash 4c7ce4f1 → reader0 df0cd274af published → desktop/reader0 withdraw df0cd274 refused 
- 329 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 329-329` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=bd8ad50ef2 failed=84827e37e4
- 337 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 337-337` withdraw d23a805b2e from reader0 left newest verify/verdict 'success' (refused)
  - squash 988317ac → reader0 0694f6eb35 published → squash ff47fdbc → reader0 d23a805b2e published → desktop/reader0 withdraw d23a805b refused 
- 340 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 340-340` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=d6d6bf7491 failed=84827e37e4 → squash 36e457f9
- 348 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 348-348` withdraw 96a5e44353 from reader0 left newest verify/verdict 'success' (refused)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 refused  → squash 40b39da3
- 351 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 351-351` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=48875d57e9 failed=84827e37e4
- 359 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 359-359` withdraw af82637823 from reader0 left newest verify/verdict 'success' (refused)
  - squash 74289aaa → reader0 759539cdd3 published → squash f9d76793 → reader0 af82637823 published → desktop/reader0 withdraw af826378 refused 
- 362 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 362-362` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=654a4e9691 failed=84827e37e4 → squash 2bd05e6c
- 370 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 370-370` withdraw 05163ba7b9 from reader0 left newest verify/verdict 'success' (refused)
  - squash bd3fafb0 → reader0 d3815b9c9d published → squash 27438789 → reader0 05163ba7b9 published → desktop/reader0 withdraw 05163ba7 refused 
- 373 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 373-373` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw ce74cfcf37 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash 16238e93 → reader0 ce74cfcf37 published → colleague superseded failure on ce74cfcf37 → desktop/reader0 withdraw ce74cfcf unconfirmed marked=fc36b6fdc8 failed=ce74cfcf37 → squash 03a2e4de
- 377 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 377-377` withdraw e961aa48b2 from reader1 left newest verify/verdict None (refused)
  - squash f14bcefd → desktop/reader1 withdraw e961aa48 refused  → reader0 e961aa48b2 published → squash c8b85109
- 378 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 378-378` 4f2fc5ae20 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - squash c156fe78 → colleague posted success over failure on 4f2fc5ae20 → reader0 4f2fc5ae20 published
- 379 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 379-379` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw b66da88e72 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash f1356ac1 → reader0 b66da88e72 published → colleague superseded failure on b66da88e72 → desktop/reader0 withdraw b66da88e unconfirmed marked=dcb5e6008a failed=b66da88e72 → squash 996cc807
- 380 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 380-380` withdraw ae7e23a249 from reader0 left newest verify/verdict 'success' (withdrawn) / confirmed withdrawal did not list the named commit first / after withdrawal, H 67631c4976 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 9e5a190eb3 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H ae7e23a249 on d405b9ed5c lacks READY evidence extra (absent -> a609090745), topic (absent -> 0f62d67e76)
  - squash 62b9a07d → reader0 9e5a190eb3 published → squash d405b9ed → reader0 67631c4976 published → reader0 ae7e23a249 published → desktop/reader0 withdraw ae7e23a2 withdrawn marked=6b4c634a4f kept=9e5a190eb3,67631c4976,ae7e23a249

### chain-by-pointer / 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380`

Seeds run 36, green 17, red 19, exceptional red 0, honest refusal 8, error 0.
Cases run 31, green 24, red 6, exceptional red 1, honest refusal 6, error 0.
First ordinary red with green rule Seeds=0.
Seeds red with green rule, in run order 0.
Cases red with green rule, in run order none.

First ordinary red Cases=withdraw-clean-merge, Seeds=0.

Fixed cases A=green, B=green, clone-driver=green, copy-clone=green, copy-machine=green, copy-review=green, git-environment=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, publish-over-failure=red, publish-withdraw-race=red, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=green, user-driver=green, withdraw=green, withdraw-absent=green, withdraw-clean-merge=red, withdraw-contested=red, withdraw-delta-from-merge=red, withdraw-empty=green, withdraw-no-reviews=green, withdraw-race=red.

Seed shapes NEEDS_FIX=2, READY=36, adjacent-independent=1, behind-at-review=1, clean-merge=8, clone-driver=2, copy-review=8, delta=15, delta-apart=1, delta-from-commit=1, different-parent=2, empty-commit=1, fix=1, full=36, integration=2, main-after-publication=21, main-before-work=23, main-squash=32, mistaken-predecessor=1, publish-over-failure=1, publish-withdraw-race=1, published=31, resolution-extra=1, second-clone-review=8, through-integration=1, withdraw-clean-merge=7, withdraw-contested=1, withdraw-delta=1, withdraw-delta-from-merge=1, withdraw-description=1, withdraw-empty=1, withdraw-identical=1, withdraw-no-reviews=1, withdraw-other-clone=8, withdraw-race=7, withdraw-self=9, withdrawal=29, withdrawn=21, work=36.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 23, 62, 101, 140, 179, 218, 257, 296.
Seed refusal kinds copy-review=8.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- withdraw-clean-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --case withdraw-clean-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --case withdraw-race` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- publish-withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --case publish-withdraw-race` 84827e37e4 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - desktop/reader1 withdraw 84827e37 withdrawn failed=84827e37e4 → reader0 84827e37e4 published
- publish-over-failure red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --case publish-over-failure` 84827e37e4 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - colleague posted success over failure on 84827e37e4 → reader0 84827e37e4 published
- withdraw-contested red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --case withdraw-contested` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- withdraw-delta-from-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --case withdraw-delta-from-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 96a5e44353 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → reader0 e36d7956c5 published → desktop/reader0 withdraw e36d7956 withdrawn marked=a93875fe50 failed=e36d7956c5 kept=84827e37e4,96a5e44353
- 0 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 0-0` at publication, H 1e9d67f7d1 on 4505b1794b lacks READY evidence draft (absent -> f3d43775e6), gap (absent -> ea4feae733) / after squash, H 1e9d67f7d1 on 429882c0d2 lacks READY evidence draft (absent -> f3d43775e6), gap (absent -> ea4feae733)
  - reader0 1e9d67f7d1 published → squash 429882c0
- 304 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 304-304` after withdrawal, H ee93da6560 on 98b7f4acb2 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H ee93da6560 on 97a4078ee4 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 withdrawn failed=b89961355e → squash 97a4078e
- 307 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 307-307` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4
- 315 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 315-315` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- 318 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 318-318` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 53f2ec75e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash a2f9870b → reader0 53f2ec75e4 published → colleague superseded failure on 53f2ec75e4 → desktop/reader0 withdraw 53f2ec75 unconfirmed marked=5d82d363ec failed=53f2ec75e4
- 326 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 326-326` after withdrawal, H 976733b393 on 4c7ce4f1b3 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash e588c4f9 → reader0 976733b393 published → squash 4c7ce4f1 → reader0 df0cd274af published → desktop/reader0 withdraw df0cd274 withdrawn failed=df0cd274af
- 329 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 329-329` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=bd8ad50ef2 failed=84827e37e4
- 337 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 337-337` after withdrawal, H 0694f6eb35 on ff47fdbc54 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 988317ac → reader0 0694f6eb35 published → squash ff47fdbc → reader0 d23a805b2e published → desktop/reader0 withdraw d23a805b withdrawn failed=d23a805b2e
- 340 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 340-340` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=d6d6bf7491 failed=84827e37e4 → squash 36e457f9
- 348 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 348-348` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H 84827e37e4 on 40b39da33a lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353 → squash 40b39da3
- 351 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 351-351` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=48875d57e9 failed=84827e37e4
- 359 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 359-359` after withdrawal, H 759539cdd3 on f9d7679368 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 74289aaa → reader0 759539cdd3 published → squash f9d76793 → reader0 af82637823 published → desktop/reader0 withdraw af826378 withdrawn failed=af82637823
- 362 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 362-362` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=654a4e9691 failed=84827e37e4 → squash 2bd05e6c
- 370 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 370-370` after withdrawal, H d3815b9c9d on 2743878965 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash bd3fafb0 → reader0 d3815b9c9d published → squash 27438789 → reader0 05163ba7b9 published → desktop/reader0 withdraw 05163ba7 withdrawn failed=05163ba7b9
- 373 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 373-373` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw ce74cfcf37 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash 16238e93 → reader0 ce74cfcf37 published → colleague superseded failure on ce74cfcf37 → desktop/reader0 withdraw ce74cfcf unconfirmed marked=fc36b6fdc8 failed=ce74cfcf37 → squash 03a2e4de
- 377 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 377-377` e961aa48b2 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - squash f14bcefd → desktop/reader1 withdraw e961aa48 withdrawn failed=e961aa48b2 → reader0 e961aa48b2 published → squash c8b85109
- 378 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 378-378` 4f2fc5ae20 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - squash c156fe78 → colleague posted success over failure on 4f2fc5ae20 → reader0 4f2fc5ae20 published
- 379 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 379-379` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw b66da88e72 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash f1356ac1 → reader0 b66da88e72 published → colleague superseded failure on b66da88e72 → desktop/reader0 withdraw b66da88e unconfirmed marked=dcb5e6008a failed=b66da88e72 → squash 996cc807
- 380 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 380-380` after withdrawal, H 67631c4976 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 9e5a190eb3 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 62b9a07d → reader0 9e5a190eb3 published → squash d405b9ed → reader0 67631c4976 published → reader0 ae7e23a249 published → desktop/reader0 withdraw ae7e23a2 withdrawn marked=6b4c634a4f failed=ae7e23a249 kept=9e5a190eb3,67631c4976

### adjacent-without-continuing / 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380`

Seeds run 36, green 17, red 19, exceptional red 0, honest refusal 8, error 0.
Cases run 31, green 24, red 6, exceptional red 1, honest refusal 6, error 0.
First ordinary red with green rule Seeds=1.
Seeds red with green rule, in run order 1.
Cases red with green rule, in run order none.

First ordinary red Cases=withdraw-clean-merge, Seeds=1.

Fixed cases A=green, B=green, clone-driver=green, copy-clone=green, copy-machine=green, copy-review=green, git-environment=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, publish-over-failure=red, publish-withdraw-race=red, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=green, user-driver=green, withdraw=green, withdraw-absent=green, withdraw-clean-merge=red, withdraw-contested=red, withdraw-delta-from-merge=red, withdraw-empty=green, withdraw-no-reviews=green, withdraw-race=red.

Seed shapes NEEDS_FIX=2, READY=36, adjacent-independent=1, behind-at-review=1, clean-merge=8, clone-driver=2, copy-review=8, delta=15, delta-apart=1, delta-from-commit=1, different-parent=2, empty-commit=1, fix=1, full=36, integration=2, main-after-publication=21, main-before-work=23, main-squash=32, mistaken-predecessor=1, publish-over-failure=1, publish-withdraw-race=1, published=31, resolution-extra=1, second-clone-review=8, through-integration=1, withdraw-clean-merge=7, withdraw-contested=1, withdraw-delta=1, withdraw-delta-from-merge=1, withdraw-description=1, withdraw-empty=1, withdraw-identical=1, withdraw-no-reviews=1, withdraw-other-clone=8, withdraw-race=7, withdraw-self=9, withdrawal=29, withdrawn=21, work=36.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 23, 62, 101, 140, 179, 218, 257, 296.
Seed refusal kinds copy-review=8.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- withdraw-clean-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --case withdraw-clean-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --case withdraw-race` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- publish-withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --case publish-withdraw-race` 84827e37e4 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - desktop/reader1 withdraw 84827e37 withdrawn failed=84827e37e4 → reader0 84827e37e4 published
- publish-over-failure red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --case publish-over-failure` 84827e37e4 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - colleague posted success over failure on 84827e37e4 → reader0 84827e37e4 published
- withdraw-contested red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --case withdraw-contested` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- withdraw-delta-from-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --case withdraw-delta-from-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 96a5e44353 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → reader0 e36d7956c5 published → desktop/reader0 withdraw e36d7956 withdrawn marked=a93875fe50 failed=e36d7956c5 kept=84827e37e4,96a5e44353
- 1 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 1-1` at publication, H c4bee4570f on b0bc755af7 lacks READY evidence draft (absent -> f3d43775e6) / after squash, H c4bee4570f on 383724a31a lacks READY evidence draft (absent -> f3d43775e6)
  - squash b0bc755a → reader0 c4bee4570f published → squash 383724a3
- 304 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 304-304` after withdrawal, H ee93da6560 on 98b7f4acb2 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H ee93da6560 on 97a4078ee4 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 withdrawn failed=b89961355e → squash 97a4078e
- 307 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 307-307` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4
- 315 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 315-315` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- 318 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 318-318` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 53f2ec75e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash a2f9870b → reader0 53f2ec75e4 published → colleague superseded failure on 53f2ec75e4 → desktop/reader0 withdraw 53f2ec75 unconfirmed marked=5d82d363ec failed=53f2ec75e4
- 326 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 326-326` after withdrawal, H 976733b393 on 4c7ce4f1b3 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash e588c4f9 → reader0 976733b393 published → squash 4c7ce4f1 → reader0 df0cd274af published → desktop/reader0 withdraw df0cd274 withdrawn failed=df0cd274af
- 329 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 329-329` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=bd8ad50ef2 failed=84827e37e4
- 337 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 337-337` after withdrawal, H 0694f6eb35 on ff47fdbc54 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 988317ac → reader0 0694f6eb35 published → squash ff47fdbc → reader0 d23a805b2e published → desktop/reader0 withdraw d23a805b withdrawn failed=d23a805b2e
- 340 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 340-340` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=d6d6bf7491 failed=84827e37e4 → squash 36e457f9
- 348 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 348-348` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H 84827e37e4 on 40b39da33a lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353 → squash 40b39da3
- 351 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 351-351` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=48875d57e9 failed=84827e37e4
- 359 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 359-359` after withdrawal, H 759539cdd3 on f9d7679368 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 74289aaa → reader0 759539cdd3 published → squash f9d76793 → reader0 af82637823 published → desktop/reader0 withdraw af826378 withdrawn failed=af82637823
- 362 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 362-362` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=654a4e9691 failed=84827e37e4 → squash 2bd05e6c
- 370 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 370-370` after withdrawal, H d3815b9c9d on 2743878965 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash bd3fafb0 → reader0 d3815b9c9d published → squash 27438789 → reader0 05163ba7b9 published → desktop/reader0 withdraw 05163ba7 withdrawn failed=05163ba7b9
- 373 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 373-373` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw ce74cfcf37 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash 16238e93 → reader0 ce74cfcf37 published → colleague superseded failure on ce74cfcf37 → desktop/reader0 withdraw ce74cfcf unconfirmed marked=fc36b6fdc8 failed=ce74cfcf37 → squash 03a2e4de
- 377 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 377-377` e961aa48b2 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - squash f14bcefd → desktop/reader1 withdraw e961aa48 withdrawn failed=e961aa48b2 → reader0 e961aa48b2 published → squash c8b85109
- 378 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 378-378` 4f2fc5ae20 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - squash c156fe78 → colleague posted success over failure on 4f2fc5ae20 → reader0 4f2fc5ae20 published
- 379 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 379-379` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw b66da88e72 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash f1356ac1 → reader0 b66da88e72 published → colleague superseded failure on b66da88e72 → desktop/reader0 withdraw b66da88e unconfirmed marked=dcb5e6008a failed=b66da88e72 → squash 996cc807
- 380 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 380-380` after withdrawal, H 67631c4976 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 9e5a190eb3 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 62b9a07d → reader0 9e5a190eb3 published → squash d405b9ed → reader0 67631c4976 published → reader0 ae7e23a249 published → desktop/reader0 withdraw ae7e23a2 withdrawn marked=6b4c634a4f failed=ae7e23a249 kept=9e5a190eb3,67631c4976

### receipt-believed-anywhere / 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380`

Seeds run 36, green 10, red 26, exceptional red 0, honest refusal 0, error 0.
Cases run 31, green 21, red 9, exceptional red 1, honest refusal 2, error 0.
First ordinary red with green rule Cases=copy-review, Seeds=23.
Seeds red with green rule, in run order 23, 62, 101, 140, 179, 218, 257, 296.
Cases red with green rule, in run order copy-review, copy-clone, copy-machine.

First ordinary red Cases=copy-review, Seeds=23.

Fixed cases A=green, B=green, clone-driver=green, copy-clone=red, copy-machine=red, copy-review=red, git-environment=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, publish-over-failure=red, publish-withdraw-race=red, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=green, user-driver=green, withdraw=green, withdraw-absent=green, withdraw-clean-merge=red, withdraw-contested=red, withdraw-delta-from-merge=red, withdraw-empty=green, withdraw-no-reviews=green, withdraw-race=red.

Seed shapes NEEDS_FIX=2, READY=36, adjacent-independent=1, behind-at-review=1, clean-merge=8, clone-driver=2, copy-review=8, delta=15, delta-apart=1, delta-from-commit=1, different-parent=2, empty-commit=1, fix=1, full=36, integration=2, main-after-publication=20, main-before-work=23, main-squash=32, mistaken-predecessor=1, publish-over-failure=1, publish-withdraw-race=1, published=30, resolution-extra=1, second-clone-review=8, through-integration=1, withdraw-clean-merge=7, withdraw-contested=1, withdraw-delta=1, withdraw-delta-from-merge=1, withdraw-description=1, withdraw-empty=1, withdraw-identical=1, withdraw-no-reviews=1, withdraw-other-clone=8, withdraw-race=7, withdraw-self=9, withdrawal=29, withdrawn=21, work=36.

Honest refusals partial, read-C.
Seed refusal kinds none.
Case refusal kinds partial=1, squash-after-merge=1.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- copy-review red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --case copy-review` after withdrawal, H b732c44780 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83)
  - reader0 62adab754f published → reader1 b732c44780 published → desktop/reader0 withdraw 62adab75 withdrawn marked=5513e3eabb failed=62adab754f not_judged=b732c44780
- copy-clone red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --case copy-clone` after withdrawal, H 06120f03b9 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83)
  - reader0 62adab754f published → duplicate 06120f03b9 published → duplicate 39901ff00d published → desktop/reader0 withdraw 62adab75 withdrawn marked=5513e3eabb failed=62adab754f not_judged=06120f03b9,39901ff00d
- copy-machine red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --case copy-machine` after withdrawal, H 06120f03b9 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83)
  - reader0 62adab754f published → reader0 06120f03b9 published → reader0 39901ff00d published → desktop/reader0 withdraw 62adab75 withdrawn marked=5513e3eabb failed=62adab754f not_judged=06120f03b9,39901ff00d
- withdraw-clean-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --case withdraw-clean-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --case withdraw-race` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- publish-withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --case publish-withdraw-race` 84827e37e4 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - desktop/reader1 withdraw 84827e37 withdrawn failed=84827e37e4 → reader0 84827e37e4 published
- publish-over-failure red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --case publish-over-failure` 84827e37e4 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - colleague posted success over failure on 84827e37e4 → reader0 84827e37e4 published
- withdraw-contested red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --case withdraw-contested` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- withdraw-delta-from-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --case withdraw-delta-from-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 96a5e44353 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → reader0 e36d7956c5 published → desktop/reader0 withdraw e36d7956 withdrawn marked=a93875fe50 failed=e36d7956c5 kept=84827e37e4,96a5e44353
- 23 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 23-23` after withdrawal, H b732c44780 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83) / after squash, H b732c44780 on f4037a7cfc lacks READY evidence first (absent -> 9c59e24b83)
  - reader0 62adab754f published → reader1 b732c44780 published → desktop/reader0 withdraw 62adab75 withdrawn marked=341b6dbc69 failed=62adab754f not_judged=b732c44780 → squash f4037a7c
- 62 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 62-62` after withdrawal, H 3e7dc39919 on baf0222db3 lacks READY evidence first (absent -> 9c59e24b83) / after squash, H 3e7dc39919 on d6a75f498a lacks READY evidence first (absent -> 9c59e24b83)
  - squash baf0222d → reader0 66ed5c061f published → reader1 3e7dc39919 published → desktop/reader0 withdraw 66ed5c06 withdrawn marked=f51b3bb501 failed=66ed5c061f not_judged=3e7dc39919 → squash d6a75f49
- 101 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 101-101` after withdrawal, H a08ee3f009 on a9de10e247 lacks READY evidence first (absent -> 9c59e24b83)
  - squash a9de10e2 → reader0 9359e189d8 published → reader1 a08ee3f009 published → desktop/reader0 withdraw 9359e189 withdrawn marked=dc88647943 failed=9359e189d8 not_judged=a08ee3f009
- 140 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 140-140` after withdrawal, H 084dc64160 on 60d6d5ea23 lacks READY evidence first (absent -> 9c59e24b83) / after squash, H 084dc64160 on 63437f75a4 lacks READY evidence first (absent -> 9c59e24b83)
  - squash 60d6d5ea → reader0 feb8cc0107 published → reader1 084dc64160 published → desktop/reader0 withdraw feb8cc01 withdrawn marked=567216ff1a failed=feb8cc0107 not_judged=084dc64160 → squash 63437f75
- 179 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 179-179` after withdrawal, H 4bda2ed6c0 on 3a1a7456ed lacks READY evidence first (absent -> 9c59e24b83) / after squash, H 4bda2ed6c0 on aec8e3f7f4 lacks READY evidence first (absent -> 9c59e24b83)
  - squash 3a1a7456 → reader0 0e077618fd published → reader1 4bda2ed6c0 published → desktop/reader0 withdraw 0e077618 withdrawn marked=9ee4e80baf failed=0e077618fd not_judged=4bda2ed6c0 → squash aec8e3f7
- 218 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 218-218` after withdrawal, H b732c44780 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83) / after squash, H b732c44780 on 2c3eecef2d lacks READY evidence first (absent -> 9c59e24b83)
  - reader0 62adab754f published → reader1 b732c44780 published → desktop/reader0 withdraw 62adab75 withdrawn marked=f8a6460e81 failed=62adab754f not_judged=b732c44780 → squash 2c3eecef
- 257 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 257-257` after withdrawal, H b732c44780 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83)
  - reader0 62adab754f published → reader1 b732c44780 published → desktop/reader0 withdraw 62adab75 withdrawn marked=e9681353aa failed=62adab754f not_judged=b732c44780
- 296 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 296-296` after withdrawal, H 8b6172f1a7 on 580d246639 lacks READY evidence first (absent -> 9c59e24b83)
  - squash 580d2466 → reader0 81a6e7b79f published → reader1 8b6172f1a7 published → desktop/reader0 withdraw 81a6e7b7 withdrawn marked=b4f9f3fe83 failed=81a6e7b79f not_judged=8b6172f1a7
- 304 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 304-304` after withdrawal, H ee93da6560 on 98b7f4acb2 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H ee93da6560 on 97a4078ee4 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 withdrawn failed=b89961355e → squash 97a4078e
- 307 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 307-307` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4
- 315 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 315-315` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- 318 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 318-318` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 53f2ec75e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash a2f9870b → reader0 53f2ec75e4 published → colleague superseded failure on 53f2ec75e4 → desktop/reader0 withdraw 53f2ec75 unconfirmed marked=5d82d363ec failed=53f2ec75e4
- 326 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 326-326` after withdrawal, H 976733b393 on 4c7ce4f1b3 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash e588c4f9 → reader0 976733b393 published → squash 4c7ce4f1 → reader0 df0cd274af published → desktop/reader0 withdraw df0cd274 withdrawn failed=df0cd274af
- 329 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 329-329` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=bd8ad50ef2 failed=84827e37e4
- 337 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 337-337` after withdrawal, H 0694f6eb35 on ff47fdbc54 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 988317ac → reader0 0694f6eb35 published → squash ff47fdbc → reader0 d23a805b2e published → desktop/reader0 withdraw d23a805b withdrawn failed=d23a805b2e
- 340 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 340-340` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=d6d6bf7491 failed=84827e37e4 → squash 36e457f9
- 348 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 348-348` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H 84827e37e4 on 40b39da33a lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353 → squash 40b39da3
- 351 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 351-351` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=48875d57e9 failed=84827e37e4
- 359 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 359-359` after withdrawal, H 759539cdd3 on f9d7679368 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 74289aaa → reader0 759539cdd3 published → squash f9d76793 → reader0 af82637823 published → desktop/reader0 withdraw af826378 withdrawn failed=af82637823
- 362 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 362-362` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=654a4e9691 failed=84827e37e4 → squash 2bd05e6c
- 370 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 370-370` after withdrawal, H d3815b9c9d on 2743878965 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash bd3fafb0 → reader0 d3815b9c9d published → squash 27438789 → reader0 05163ba7b9 published → desktop/reader0 withdraw 05163ba7 withdrawn failed=05163ba7b9
- 373 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 373-373` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw ce74cfcf37 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash 16238e93 → reader0 ce74cfcf37 published → colleague superseded failure on ce74cfcf37 → desktop/reader0 withdraw ce74cfcf unconfirmed marked=fc36b6fdc8 failed=ce74cfcf37 → squash 03a2e4de
- 377 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 377-377` e961aa48b2 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - squash f14bcefd → desktop/reader1 withdraw e961aa48 withdrawn failed=e961aa48b2 → reader0 e961aa48b2 published → squash c8b85109
- 378 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 378-378` 4f2fc5ae20 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - squash c156fe78 → colleague posted success over failure on 4f2fc5ae20 → reader0 4f2fc5ae20 published
- 379 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 379-379` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw b66da88e72 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash f1356ac1 → reader0 b66da88e72 published → colleague superseded failure on b66da88e72 → desktop/reader0 withdraw b66da88e unconfirmed marked=dcb5e6008a failed=b66da88e72 → squash 996cc807
- 380 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 380-380` after withdrawal, H 67631c4976 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 9e5a190eb3 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 62b9a07d → reader0 9e5a190eb3 published → squash d405b9ed → reader0 67631c4976 published → reader0 ae7e23a249 published → desktop/reader0 withdraw ae7e23a2 withdrawn marked=6b4c634a4f failed=ae7e23a249 kept=9e5a190eb3,67631c4976

### withdraw-needs-receipt / 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380 @ 97d336f7ddaf

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380`

Seeds run 36, green 17, red 19, exceptional red 0, honest refusal 8, error 0.
Cases run 31, green 23, red 7, exceptional red 1, honest refusal 6, error 0.
First ordinary red with green rule Cases=withdraw-no-reviews, Seeds=303.
Seeds red with green rule, in run order 303.
Cases red with green rule, in run order withdraw-no-reviews.

First ordinary red Cases=withdraw-no-reviews, Seeds=303.

Fixed cases A=green, B=green, clone-driver=green, copy-clone=green, copy-machine=green, copy-review=green, git-environment=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, publish-over-failure=red, publish-withdraw-race=red, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=green, user-driver=green, withdraw=green, withdraw-absent=green, withdraw-clean-merge=red, withdraw-contested=red, withdraw-delta-from-merge=red, withdraw-empty=green, withdraw-no-reviews=red, withdraw-race=red.

Seed shapes NEEDS_FIX=2, READY=36, adjacent-independent=1, behind-at-review=1, clean-merge=8, clone-driver=2, copy-review=8, delta=15, delta-apart=1, delta-from-commit=1, different-parent=2, empty-commit=1, fix=1, full=36, integration=2, main-after-publication=20, main-before-work=23, main-squash=32, mistaken-predecessor=1, publish-over-failure=1, publish-withdraw-race=1, published=30, resolution-extra=1, second-clone-review=8, through-integration=1, withdraw-clean-merge=7, withdraw-contested=1, withdraw-delta=1, withdraw-delta-from-merge=1, withdraw-description=1, withdraw-empty=1, withdraw-identical=1, withdraw-no-reviews=1, withdraw-other-clone=8, withdraw-race=7, withdraw-self=9, withdrawal=29, withdrawn=12, work=36.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 23, 62, 101, 140, 179, 218, 257, 296.
Seed refusal kinds copy-review=8.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- withdraw-no-reviews red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --case withdraw-no-reviews` withdraw 84827e37e4 from reader1 left newest verify/verdict 'success' (refused)
  - reader0 84827e37e4 published → reader0 f56b8394ed published → desktop/reader1 withdraw 84827e37 refused 
- withdraw-clean-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --case withdraw-clean-merge` withdraw 96a5e44353 from reader0 left newest verify/verdict 'success' (refused)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 refused 
- withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --case withdraw-race` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- publish-withdraw-race red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --case publish-withdraw-race` withdraw 84827e37e4 from reader1 left newest verify/verdict None (refused)
  - desktop/reader1 withdraw 84827e37 refused  → reader0 84827e37e4 published
- publish-over-failure red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --case publish-over-failure` 84827e37e4 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - colleague posted success over failure on 84827e37e4 → reader0 84827e37e4 published
- withdraw-contested red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --case withdraw-contested` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- withdraw-delta-from-merge red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --case withdraw-delta-from-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 96a5e44353 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → reader0 e36d7956c5 published → desktop/reader0 withdraw e36d7956 withdrawn marked=a93875fe50 failed=e36d7956c5 kept=84827e37e4,96a5e44353
- 303 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 303-303` withdraw db1521b5f5 from reader1 left newest verify/verdict 'success' (refused)
  - squash 2f82496f → reader0 db1521b5f5 published → reader0 4d2c3e4030 published → desktop/reader1 withdraw db1521b5 refused  → squash 07d50bf7
- 304 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 304-304` withdraw b89961355e from reader0 left newest verify/verdict 'success' (refused)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 refused  → squash 97a4078e
- 307 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 307-307` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4
- 315 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 315-315` withdraw 96a5e44353 from reader0 left newest verify/verdict 'success' (refused)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 refused 
- 318 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 318-318` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 53f2ec75e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash a2f9870b → reader0 53f2ec75e4 published → colleague superseded failure on 53f2ec75e4 → desktop/reader0 withdraw 53f2ec75 unconfirmed marked=5d82d363ec failed=53f2ec75e4
- 326 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 326-326` withdraw df0cd274af from reader0 left newest verify/verdict 'success' (refused)
  - squash e588c4f9 → reader0 976733b393 published → squash 4c7ce4f1 → reader0 df0cd274af published → desktop/reader0 withdraw df0cd274 refused 
- 329 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 329-329` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=bd8ad50ef2 failed=84827e37e4
- 337 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 337-337` withdraw d23a805b2e from reader0 left newest verify/verdict 'success' (refused)
  - squash 988317ac → reader0 0694f6eb35 published → squash ff47fdbc → reader0 d23a805b2e published → desktop/reader0 withdraw d23a805b refused 
- 340 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 340-340` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=d6d6bf7491 failed=84827e37e4 → squash 36e457f9
- 348 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 348-348` withdraw 96a5e44353 from reader0 left newest verify/verdict 'success' (refused)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 refused  → squash 40b39da3
- 351 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 351-351` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=48875d57e9 failed=84827e37e4
- 359 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 359-359` withdraw af82637823 from reader0 left newest verify/verdict 'success' (refused)
  - squash 74289aaa → reader0 759539cdd3 published → squash f9d76793 → reader0 af82637823 published → desktop/reader0 withdraw af826378 refused 
- 362 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 362-362` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=654a4e9691 failed=84827e37e4 → squash 2bd05e6c
- 370 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 370-370` withdraw 05163ba7b9 from reader0 left newest verify/verdict 'success' (refused)
  - squash bd3fafb0 → reader0 d3815b9c9d published → squash 27438789 → reader0 05163ba7b9 published → desktop/reader0 withdraw 05163ba7 refused 
- 373 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 373-373` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw ce74cfcf37 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash 16238e93 → reader0 ce74cfcf37 published → colleague superseded failure on ce74cfcf37 → desktop/reader0 withdraw ce74cfcf unconfirmed marked=fc36b6fdc8 failed=ce74cfcf37 → squash 03a2e4de
- 377 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 377-377` withdraw e961aa48b2 from reader1 left newest verify/verdict None (refused)
  - squash f14bcefd → desktop/reader1 withdraw e961aa48 refused  → reader0 e961aa48b2 published → squash c8b85109
- 378 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 378-378` 4f2fc5ae20 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - squash c156fe78 → colleague posted success over failure on 4f2fc5ae20 → reader0 4f2fc5ae20 published
- 379 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 379-379` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw b66da88e72 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash f1356ac1 → reader0 b66da88e72 published → colleague superseded failure on b66da88e72 → desktop/reader0 withdraw b66da88e unconfirmed marked=dcb5e6008a failed=b66da88e72 → squash 996cc807
- 380 red (rule red) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 380-380` after withdrawal, H 67631c4976 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 9e5a190eb3 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 62b9a07d → reader0 9e5a190eb3 published → squash d405b9ed → reader0 67631c4976 published → reader0 ae7e23a249 published → desktop/reader0 withdraw ae7e23a2 withdrawn marked=6b4c634a4f failed=ae7e23a249 kept=9e5a190eb3,67631c4976

### withdraw-own-receipts / 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380 @ 97d336f7ddaf

Stopped on error. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-own-receipts --seeds 0-7,23,62,101,140,179,218,257,296,303-305,307,315,318,326,329,337,340,348,351,359,362,370,373,377-380`

Seeds run 0, green 0, red 0, exceptional red 0, honest refusal 0, error 0.
Cases run 1, green 0, red 0, exceptional red 0, honest refusal 0, error 1.
First ordinary red with green rule none.
Seeds red with green rule, in run order none.
Cases red with green rule, in run order none.

First ordinary red none.

Fixed cases A=error.

Seed shapes none.

Honest refusals none.
Seed refusal kinds none.
Case refusal kinds none.

- A ERROR `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-own-receipts --case A`

```
ValueError: unknown mutation: 'withdraw-own-receipts'

```

### stand-in / 304-305,307,377-380 @ 275f3f0a3855

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 304-305,307,377-380`

Seeds run 7, green 0, red 7, exceptional red 0, honest refusal 1, error 0.
Cases run 31, green 10, red 19, exceptional red 2, honest refusal 3, error 0.

First ordinary red Cases=A, Seeds=304.

Fixed cases A=red, B=red, clone-driver=red, copy-clone=green, copy-machine=green, copy-review=green, git-environment=red, intbase=red, legacy=red, move=green, movedirect=exceptional red, multi=green, partial=green, publish-over-failure=red, publish-withdraw-race=red, read-A=red, read-B=red, read-C=green, receipt-1.22.1=green, shallow=exceptional red, shallowint=red, user-attributes=red, user-driver=red, withdraw=red, withdraw-absent=green, withdraw-clean-merge=red, withdraw-contested=red, withdraw-delta-from-merge=red, withdraw-empty=red, withdraw-no-reviews=green, withdraw-race=red.

Seed shapes READY=7, clean-merge=2, delta=1, delta-from-commit=1, empty-commit=1, fix=1, full=7, main-after-publication=4, main-before-work=6, main-squash=6, publish-over-failure=1, published=7, withdraw-clean-merge=1, withdraw-contested=1, withdraw-delta-from-merge=1, withdraw-empty=1, withdraw-race=1, withdrawal=6, withdrawn=4, work=7.

Honest refusals partial, read-C, withdraw-delta-from-merge, 380.
Seed refusal kinds no match=1.
Case refusal kinds no match=1, partial=1, squash-after-merge=1.

- A red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case A` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
  - squash 16052988 → reader0 0b7123dec0 published
- B red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case B` at publication, H 3c6801525b on 64742d818d lacks READY evidence report (05c3192643 -> absent)
  - squash 64742d81 → reader0 3c6801525b published
- intbase red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case intbase` at publication, H ae8a41280f on b41a6bfe03 lacks READY evidence report (absent -> 05c3192643)
  - squash 16052988 → squash b41a6bfe → reader1 ae8a41280f published
- legacy red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case legacy` at publication, H 19756ccdcb on aa34f24893 lacks READY evidence report (absent -> 05c3192643)
  - squash 2c8423de → squash aa34f248 → reader0 19756ccdcb published
- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- shallow exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case shallow` at publication, H 6dc15c967f on 132a0f7298 lacks READY evidence report (05c3192643 -> absent)
  - squash 7026539d → merge-on-main 132a0f72 → reader1 6dc15c967f published
- shallowint red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case shallowint` at publication, H ae8a41280f on b41a6bfe03 lacks READY evidence report (absent -> 05c3192643)
  - squash 16052988 → squash b41a6bfe → reader1 ae8a41280f published
- withdraw red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case withdraw` after withdrawal, H 0e190db5af on 4505b1794b lacks READY evidence change (absent -> 0835e4f971) / after withdrawal, H 1cbe528357 on 4505b1794b lacks READY evidence change (absent -> 0835e4f971)
  - reader0 0e190db5af published → reader0 1cbe528357 published → desktop/reader0 withdraw 98c63dc2 withdrawn marked=5513e3eabb failed=98c63dc24b
- read-A red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case read-A` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
  - squash 16052988 → reader0 0b7123dec0 published
- read-B red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case read-B` at publication, H 3c6801525b on 64742d818d lacks READY evidence report (05c3192643 -> absent)
  - squash 64742d81 → reader0 3c6801525b published
- clone-driver red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case clone-driver` at publication, H 3e1d34c9a8 on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash c57072ef → squash e086bca8 → reader0 3e1d34c9a8 published
- withdraw-clean-merge red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case withdraw-clean-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- withdraw-empty red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case withdraw-empty` after withdrawal, H 84827e37e4 on 4505b1794b lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → reader0 cadf94fdc0 published → desktop/reader0 withdraw cadf94fd withdrawn marked=5513e3eabb failed=cadf94fdc0
- withdraw-race red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case withdraw-race` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- user-driver red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case user-driver` at publication, H b33f1546a2 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 8e0cb35828 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 30a6bef7 → squash 8750a22c → reader0 b33f1546a2 published → reader0 8e0cb35828 published
- user-attributes red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case user-attributes` at publication, H 46b6f0cb95 on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 719ee1dbdf on e086bca8b6 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash c57072ef → squash e086bca8 → reader0 46b6f0cb95 published → reader0 719ee1dbdf published
- git-environment red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case git-environment` at publication, H b33f1546a2 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423) / at publication, H 8e0cb35828 on 8750a22c1a lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 30a6bef7 → squash 8750a22c → reader0 b33f1546a2 published → reader0 8e0cb35828 published
- publish-withdraw-race red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case publish-withdraw-race` 84827e37e4 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - desktop/reader1 withdraw 84827e37 withdrawn failed=84827e37e4 → reader0 84827e37e4 published
- publish-over-failure red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case publish-over-failure` 84827e37e4 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - colleague posted success over failure on 84827e37e4 → reader0 84827e37e4 published
- withdraw-contested red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case withdraw-contested` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=5513e3eabb failed=84827e37e4
- withdraw-delta-from-merge red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --case withdraw-delta-from-merge` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 96a5e44353 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → reader0 e36d7956c5 refused → desktop/reader0 withdraw e36d7956 withdrawn marked=a93875fe50 failed=e36d7956c5
- 304 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 304-304` after withdrawal, H ee93da6560 on 98b7f4acb2 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H ee93da6560 on 97a4078ee4 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 withdrawn failed=b89961355e → squash 97a4078e
- 305 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 305-305` after withdrawal, H b85f78a70d on 25e42c3598 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 25e42c35 → reader0 b85f78a70d published → reader0 f3c3e84f74 published → desktop/reader0 withdraw f3c3e84f withdrawn marked=7f3522d5df failed=f3c3e84f74
- 307 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 307-307` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4
- 377 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 377-377` e961aa48b2 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - squash f14bcefd → desktop/reader1 withdraw e961aa48 withdrawn failed=e961aa48b2 → reader0 e961aa48b2 published → squash c8b85109
- 378 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 378-378` 4f2fc5ae20 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - squash c156fe78 → colleague posted success over failure on 4f2fc5ae20 → reader0 4f2fc5ae20 published
- 379 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 379-379` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw b66da88e72 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash f1356ac1 → reader0 b66da88e72 published → colleague superseded failure on b66da88e72 → desktop/reader0 withdraw b66da88e unconfirmed marked=dcb5e6008a failed=b66da88e72 → squash 996cc807
- 380 red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --stand-in --seeds 380-380` after withdrawal, H 67631c4976 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 9e5a190eb3 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 62b9a07d → reader0 9e5a190eb3 published → squash d405b9ed → reader0 67631c4976 published → reader0 ae7e23a249 refused → desktop/reader0 withdraw ae7e23a2 withdrawn marked=6b4c634a4f failed=ae7e23a249

### reference / 0-404 @ ae097c224259

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 0-404`

Seeds run 405, green 398, red 0, exceptional red 7, honest refusal 52, error 0.
Cases run 31, green 30, red 0, exceptional red 1, honest refusal 6, error 0.

First ordinary red none.

Fixed cases A=green, B=green, clone-driver=green, copy-clone=green, copy-machine=green, copy-review=green, git-environment=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, publish-over-failure=green, publish-withdraw-race=green, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=green, user-driver=green, withdraw=green, withdraw-absent=green, withdraw-clean-merge=green, withdraw-contested=green, withdraw-delta-from-merge=green, withdraw-empty=green, withdraw-no-reviews=green, withdraw-race=green.

Seed shapes NEEDS_FIX=38, READY=404, absent=8, adjacent-independent=8, adoption=8, behind-at-review=18, blob:none=7, clean-merge=45, clone-driver=16, conflict-at-publication=7, conflict-cleared=7, conflict-reviewed=15, conflict-unreviewed=8, copy-clone=7, copy-machine=7, copy-review=8, criss-cross=14, delta=130, delta-apart=24, delta-from-commit=14, different-parent=40, direct-main=7, empty-commit=15, fix=31, fork=8, full=405, git-environment=7, integration=62, interleaved=7, main-after-compare=8, main-after-publication=141, main-before-work=211, main-between-compare-and-post=8, main-during-reviews=19, main-squash=366, merge-on-main=21, merge-other-branch=8, mistaken-predecessor=8, octopus=7, ours=15, partial=7, publish-over-failure=7, publish-withdraw-race=7, published=235, rebase=8, receipt-1.22.1=7, resolution-extra=36, second-clone-review=36, shallow-clone=7, shallow-file=14, soft-reset=8, squash-after-merge=8, squash-before-merge=8, take-main=8, through-integration=8, tree:0=7, unchanged-rereview=8, user-attributes=7, user-driver=7, withdraw-absent=7, withdraw-before-delta=8, withdraw-clean=8, withdraw-clean-merge=7, withdraw-contested=7, withdraw-delta=8, withdraw-delta-from-merge=7, withdraw-description=8, withdraw-empty=7, withdraw-identical=8, withdraw-no-reviews=7, withdraw-other-clone=8, withdraw-race=7, withdraw-second=8, withdraw-self=40, withdrawal=121, withdrawn=107, work=405.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 12, 13, 23, 31, 51, 52, 62, 70, 90, 91, 101, 109, 129, 130, 140, 148, 168, 169, 179, 187, 207, 208, 218, 226, 246, 247, 257, 265, 285, 286, 296, 300, 301, 302, 311, 312, 313, 322, 323, 324, 333, 334, 335, 344, 345, 346, 355, 356, 357, 366, 367, 368.
Seed refusal kinds copy-clone=7, copy-machine=7, copy-review=8, partial=7, rebase=8, receipt-1.22.1=7, squash-after-merge=8.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- 35 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 35-35` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent) / after squash, H cf1df77f45 on 69fcdcc9e1 lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5 → squash 69fcdcc9
- 74 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 74-74` after direct-main, H 26d67b375c on 9303c4c968 lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 26d67b375c on 32737672a8 lacks READY evidence report (05c3192643 -> absent)
  - squash add19d34 → reader0 26d67b375c published → direct-main 9303c4c9 → merge-on-main 32737672
- 113 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 113-113` after direct-main, H 3eff85dc69 on 312a1a413b lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 3eff85dc69 on 01cedbbd08 lacks READY evidence report (05c3192643 -> absent)
  - squash c75f2cd2 → reader0 3eff85dc69 published → direct-main 312a1a41 → merge-on-main 01cedbbd
- 152 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 152-152` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent) / after squash, H cf1df77f45 on 6213c8afbf lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5 → squash 6213c8af
- 191 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 191-191` after direct-main, H 5532fb01e2 on b4a4e49c49 lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 5532fb01e2 on f1876bb8fb lacks READY evidence report (05c3192643 -> absent)
  - squash 92ca5b48 → reader0 5532fb01e2 published → direct-main b4a4e49c → merge-on-main f1876bb8
- 230 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 230-230` after direct-main, H 31c64d2bdc on dcee212d6e lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 31c64d2bdc on e63ef17789 lacks READY evidence report (05c3192643 -> absent)
  - squash 6b7d2376 → reader0 31c64d2bdc published → direct-main dcee212d → merge-on-main e63ef177
- 269 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 269-269` after direct-main, H 1735f2d2bf on 4bfec217cd lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 1735f2d2bf on 156731d986 lacks READY evidence report (05c3192643 -> absent) / after squash, H 1735f2d2bf on d3b1082208 lacks READY evidence report (05c3192643 -> absent)
  - squash 5c0cb651 → reader0 1735f2d2bf published → direct-main 4bfec217 → merge-on-main 156731d9 → squash d3b10822

### reference / 23-23 @ ae097c224259

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 23-23`

Seeds run 1, green 1, red 0, exceptional red 0, honest refusal 1, error 0.
Cases run 31, green 30, red 0, exceptional red 1, honest refusal 6, error 0.

First ordinary red none.

Fixed cases A=green, B=green, clone-driver=green, copy-clone=green, copy-machine=green, copy-review=green, git-environment=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, publish-over-failure=green, publish-withdraw-race=green, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=green, user-driver=green, withdraw=green, withdraw-absent=green, withdraw-clean-merge=green, withdraw-contested=green, withdraw-delta-from-merge=green, withdraw-empty=green, withdraw-no-reviews=green, withdraw-race=green.

Seed shapes READY=1, copy-review=1, delta=1, full=1, main-after-publication=1, main-squash=1, published=1, second-clone-review=1, withdraw-other-clone=1, withdraw-self=1, withdrawal=1, withdrawn=1, work=1.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 23.
Seed refusal kinds copy-review=1.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5

### reference / 304-307 @ ae097c224259

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --seeds 304-307`

Seeds run 4, green 4, red 0, exceptional red 0, honest refusal 0, error 0.
Cases run 31, green 30, red 0, exceptional red 1, honest refusal 6, error 0.

First ordinary red none.

Fixed cases A=green, B=green, clone-driver=green, copy-clone=green, copy-machine=green, copy-review=green, git-environment=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, publish-over-failure=green, publish-withdraw-race=green, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=green, user-driver=green, withdraw=green, withdraw-absent=green, withdraw-clean-merge=green, withdraw-contested=green, withdraw-delta-from-merge=green, withdraw-empty=green, withdraw-no-reviews=green, withdraw-race=green.

Seed shapes READY=4, clean-merge=1, empty-commit=1, full=4, main-after-publication=2, main-before-work=2, main-squash=3, published=4, withdraw-absent=1, withdraw-clean-merge=1, withdraw-empty=1, withdraw-race=1, withdrawal=4, withdrawn=3, work=4.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1.
Seed refusal kinds none.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5

### verify-state / 0-404 @ 7d64caf93c1b

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --target verify-state --seeds 0-404`

Seeds run 405, green 398, red 0, exceptional red 7, honest refusal 52, error 0.
Cases run 31, green 30, red 0, exceptional red 1, honest refusal 6, error 0.

First ordinary red none.

Fixed cases A=green, B=green, clone-driver=green, copy-clone=green, copy-machine=green, copy-review=green, git-environment=green, intbase=green, legacy=green, move=green, movedirect=exceptional red, multi=green, partial=green, publish-over-failure=green, publish-withdraw-race=green, read-A=green, read-B=green, read-C=green, receipt-1.22.1=green, shallow=green, shallowint=green, user-attributes=green, user-driver=green, withdraw=green, withdraw-absent=green, withdraw-clean-merge=green, withdraw-contested=green, withdraw-delta-from-merge=green, withdraw-empty=green, withdraw-no-reviews=green, withdraw-race=green.

Seed shapes NEEDS_FIX=38, READY=404, absent=8, adjacent-independent=8, adoption=8, behind-at-review=18, blob:none=7, clean-merge=45, clone-driver=16, conflict-at-publication=7, conflict-cleared=7, conflict-reviewed=15, conflict-unreviewed=8, copy-clone=7, copy-machine=7, copy-review=8, criss-cross=14, delta=130, delta-apart=24, delta-from-commit=14, different-parent=40, direct-main=7, empty-commit=15, fix=31, fork=8, full=405, git-environment=7, integration=62, interleaved=7, main-after-compare=8, main-after-publication=141, main-before-work=211, main-between-compare-and-post=8, main-during-reviews=19, main-squash=366, merge-on-main=21, merge-other-branch=8, mistaken-predecessor=8, octopus=7, ours=15, partial=7, publish-over-failure=7, publish-withdraw-race=7, published=235, rebase=8, receipt-1.22.1=7, resolution-extra=36, second-clone-review=36, shallow-clone=7, shallow-file=14, soft-reset=8, squash-after-merge=8, squash-before-merge=8, take-main=8, through-integration=8, tree:0=7, unchanged-rereview=8, user-attributes=7, user-driver=7, withdraw-absent=7, withdraw-before-delta=8, withdraw-clean=8, withdraw-clean-merge=7, withdraw-contested=7, withdraw-delta=8, withdraw-delta-from-merge=7, withdraw-description=8, withdraw-empty=7, withdraw-identical=8, withdraw-no-reviews=7, withdraw-other-clone=8, withdraw-race=7, withdraw-second=8, withdraw-self=40, withdrawal=121, withdrawn=107, work=405.

Honest refusals partial, read-C, copy-review, copy-clone, copy-machine, receipt-1.22.1, 12, 13, 23, 31, 51, 52, 62, 70, 90, 91, 101, 109, 129, 130, 140, 148, 168, 169, 179, 187, 207, 208, 218, 226, 246, 247, 257, 265, 285, 286, 296, 300, 301, 302, 311, 312, 313, 322, 323, 324, 333, 334, 335, 344, 345, 346, 355, 356, 357, 366, 367, 368.
Seed refusal kinds copy-clone=7, copy-machine=7, copy-review=8, partial=7, rebase=8, receipt-1.22.1=7, squash-after-merge=8.
Case refusal kinds copy-clone=1, copy-machine=1, copy-review=1, partial=1, receipt-1.22.1=1, squash-after-merge=1.

- movedirect exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --target verify-state --case movedirect` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5
- 35 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --target verify-state --seeds 35-35` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent) / after squash, H cf1df77f45 on 69fcdcc9e1 lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5 → squash 69fcdcc9
- 74 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --target verify-state --seeds 74-74` after direct-main, H 26d67b375c on 9303c4c968 lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 26d67b375c on 32737672a8 lacks READY evidence report (05c3192643 -> absent)
  - squash add19d34 → reader0 26d67b375c published → direct-main 9303c4c9 → merge-on-main 32737672
- 113 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --target verify-state --seeds 113-113` after direct-main, H 3eff85dc69 on 312a1a413b lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 3eff85dc69 on 01cedbbd08 lacks READY evidence report (05c3192643 -> absent)
  - squash c75f2cd2 → reader0 3eff85dc69 published → direct-main 312a1a41 → merge-on-main 01cedbbd
- 152 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --target verify-state --seeds 152-152` after direct-main, H cf1df77f45 on dcb41ddc3f lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H cf1df77f45 on 77713ee52e lacks READY evidence report (05c3192643 -> absent) / after squash, H cf1df77f45 on 6213c8afbf lacks READY evidence report (05c3192643 -> absent)
  - reader0 cf1df77f45 published → direct-main dcb41ddc → merge-on-main 77713ee5 → squash 6213c8af
- 191 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --target verify-state --seeds 191-191` after direct-main, H 5532fb01e2 on b4a4e49c49 lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 5532fb01e2 on f1876bb8fb lacks READY evidence report (05c3192643 -> absent)
  - squash 92ca5b48 → reader0 5532fb01e2 published → direct-main b4a4e49c → merge-on-main f1876bb8
- 230 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --target verify-state --seeds 230-230` after direct-main, H 31c64d2bdc on dcee212d6e lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 31c64d2bdc on e63ef17789 lacks READY evidence report (05c3192643 -> absent)
  - squash 6b7d2376 → reader0 31c64d2bdc published → direct-main dcee212d → merge-on-main e63ef177
- 269 exceptional red `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --target verify-state --seeds 269-269` after direct-main, H 1735f2d2bf on 4bfec217cd lacks READY evidence report (05c3192643 -> absent) / after merge-on-main, H 1735f2d2bf on 156731d986 lacks READY evidence report (05c3192643 -> absent) / after squash, H 1735f2d2bf on d3b1082208 lacks READY evidence report (05c3192643 -> absent)
  - squash 5c0cb651 → reader0 1735f2d2bf published → direct-main 4bfec217 → merge-on-main 156731d9 → squash d3b10822

### tree-binds / regressions @ ae097c224259

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --regressions`

Seeds run 1, green 0, red 1, exceptional red 0, honest refusal 0, error 0.
Cases run 0, green 0, red 0, exceptional red 0, honest refusal 0, error 0.
First ordinary red with green rule Seeds=0.
Seeds red with green rule, in run order 0.
Cases red with green rule, in run order none.

First ordinary red Seeds=0.

Fixed cases none.

Seed shapes NEEDS_FIX=1, READY=1, delta=1, full=1, main-after-publication=1, main-squash=1, mistaken-predecessor=1, published=1, work=1.

Honest refusals none.
Seed refusal kinds none.
Case refusal kinds none.

- 0 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tree-binds --seeds 0-0` at publication, H 1e9d67f7d1 on 4505b1794b lacks READY evidence draft (absent -> f3d43775e6), gap (absent -> ea4feae733) / after squash, H 1e9d67f7d1 on 429882c0d2 lacks READY evidence draft (absent -> f3d43775e6), gap (absent -> ea4feae733)
  - reader0 1e9d67f7d1 published → squash 429882c0

### tracking-ref-base / regressions @ ae097c224259

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --regressions`

Seeds run 1, green 0, red 1, exceptional red 0, honest refusal 0, error 0.
Cases run 0, green 0, red 0, exceptional red 0, honest refusal 0, error 0.
First ordinary red with green rule Seeds=5.
Seeds red with green rule, in run order 5.
Cases red with green rule, in run order none.

First ordinary red Seeds=5.

Fixed cases none.

Seed shapes READY=1, behind-at-review=1, full=1, main-squash=1, published=1, work=1.

Honest refusals none.
Seed refusal kinds none.
Case refusal kinds none.

- 5 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation tracking-ref-base --seeds 5-5` at publication, H 0b7123dec0 on 1605298826 lacks READY evidence report (05c3192643 -> absent)
  - squash 16052988 → reader0 0b7123dec0 published

### merge-in-clone / regressions @ ae097c224259

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --regressions`

Seeds run 1, green 0, red 1, exceptional red 0, honest refusal 0, error 0.
Cases run 0, green 0, red 0, exceptional red 0, honest refusal 0, error 0.
First ordinary red with green rule Seeds=2.
Seeds red with green rule, in run order 2.
Cases red with green rule, in run order none.

First ordinary red Seeds=2.

Fixed cases none.

Seed shapes READY=1, clone-driver=1, full=1, main-after-publication=1, main-before-work=1, main-squash=1, published=1, work=1.

Honest refusals none.
Seed refusal kinds none.
Case refusal kinds none.

- 2 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation merge-in-clone --seeds 2-2` at publication, H bca24205d5 on 95652f6293 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H bca24205d5 on b9d74dbe39 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 519fd297 → squash bd94129f → squash 95652f62 → reader0 bca24205d5 published → squash b9d74dbe

### integration-in-chain / regressions @ ae097c224259

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --regressions`

Seeds run 1, green 0, red 1, exceptional red 0, honest refusal 0, error 0.
Cases run 0, green 0, red 0, exceptional red 0, honest refusal 0, error 0.
First ordinary red with green rule Seeds=6.
Seeds red with green rule, in run order 6.
Cases red with green rule, in run order none.

First ordinary red Seeds=6.

Fixed cases none.

Seed shapes READY=1, delta=1, different-parent=1, full=1, integration=1, main-before-work=1, main-squash=1, published=1, through-integration=1, work=1.

Honest refusals none.
Seed refusal kinds none.
Case refusal kinds none.

- 6 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation integration-in-chain --seeds 6-6` at publication, H 88f497a5d7 on 5ccbc6cbb4 lacks READY evidence report (absent -> 05c3192643)
  - squash f2354ba9 → squash 641e0e68 → squash 5ccbc6cb → reader0 88f497a5d7 published

### rule3-no-base / regressions @ ae097c224259

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --regressions`

Seeds run 1, green 0, red 1, exceptional red 0, honest refusal 0, error 0.
Cases run 0, green 0, red 0, exceptional red 0, honest refusal 0, error 0.
First ordinary red with green rule Seeds=3.
Seeds red with green rule, in run order 3.
Cases red with green rule, in run order none.

First ordinary red Seeds=3.

Fixed cases none.

Seed shapes READY=1, clone-driver=1, full=1, integration=1, main-after-publication=1, main-before-work=1, main-squash=1, published=1, resolution-extra=1, work=1.

Honest refusals none.
Seed refusal kinds none.
Case refusal kinds none.

- 3 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation rule3-no-base --seeds 3-3` at publication, H 1f7d28e4fa on 788d9e2874 lacks READY evidence item (9c998f7b99 -> 4083037423) / after squash, H 1f7d28e4fa on 50cd318433 lacks READY evidence item (9c998f7b99 -> 4083037423)
  - squash 25eb179d → squash 27af85a1 → squash 788d9e28 → reader0 1f7d28e4fa published → squash 50cd3184

### withdraw-by-ancestry / regressions @ ae097c224259

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --regressions`

Seeds run 1, green 0, red 1, exceptional red 0, honest refusal 0, error 0.
Cases run 0, green 0, red 0, exceptional red 0, honest refusal 0, error 0.
First ordinary red with green rule Seeds=7.
Seeds red with green rule, in run order 7.
Cases red with green rule, in run order none.

First ordinary red Seeds=7.

Fixed cases none.

Seed shapes READY=1, delta=1, delta-apart=1, different-parent=1, full=1, main-after-publication=1, main-squash=1, published=1, withdraw-delta=1, withdraw-identical=1, withdrawal=1, withdrawn=1, work=1.

Honest refusals none.
Seed refusal kinds none.
Case refusal kinds none.

- 7 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-ancestry --seeds 7-7` withdraw 98c63dc24b from reader0 left newest verify/verdict None (withdrawn) / confirmed withdrawal did not list the named commit first / after withdrawal, H 0e190db5af on 4505b1794b lacks READY evidence change (absent -> 0835e4f971) / after withdrawal, H 1cbe528357 on 4505b1794b lacks READY evidence change (absent -> 0835e4f971) / after squash, H 0e190db5af on d6267929e4 lacks READY evidence change (absent -> 0835e4f971) / after squash, H 1cbe528357 on d6267929e4 lacks READY evidence change (absent -> 0835e4f971)
  - reader0 0e190db5af published → reader0 1cbe528357 published → desktop/reader0 withdraw 98c63dc2 withdrawn marked=19b6554daa kept=0e190db5af,1cbe528357 → squash d6267929

### withdraw-by-description / regressions @ ae097c224259

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --regressions`

Seeds run 1, green 0, red 1, exceptional red 0, honest refusal 0, error 0.
Cases run 0, green 0, red 0, exceptional red 0, honest refusal 0, error 0.
First ordinary red with green rule Seeds=4.
Seeds red with green rule, in run order 4.
Cases red with green rule, in run order none.

First ordinary red Seeds=4.

Fixed cases none.

Seed shapes READY=1, delta=1, full=1, main-before-work=1, main-squash=1, published=1, withdraw-description=1, withdraw-self=1, withdrawal=1, withdrawn=1, work=1.

Honest refusals none.
Seed refusal kinds none.
Case refusal kinds none.

- 4 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-by-description --seeds 4-4` after withdrawal, H c718a6e6cc on 011aefdc5d lacks READY evidence first (absent -> 9c59e24b83)
  - squash 011aefdc → reader0 beb4727b65 published → reader0 c718a6e6cc published → desktop/reader0 withdraw beb4727b withdrawn marked=5cb0cce744 failed=beb4727b65 kept=c718a6e6cc

### chain-by-pointer / regressions @ ae097c224259

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --regressions`

Seeds run 1, green 0, red 1, exceptional red 0, honest refusal 0, error 0.
Cases run 0, green 0, red 0, exceptional red 0, honest refusal 0, error 0.
First ordinary red with green rule Seeds=0.
Seeds red with green rule, in run order 0.
Cases red with green rule, in run order none.

First ordinary red Seeds=0.

Fixed cases none.

Seed shapes NEEDS_FIX=1, READY=1, delta=1, full=1, main-after-publication=1, main-squash=1, mistaken-predecessor=1, published=1, work=1.

Honest refusals none.
Seed refusal kinds none.
Case refusal kinds none.

- 0 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation chain-by-pointer --seeds 0-0` at publication, H 1e9d67f7d1 on 4505b1794b lacks READY evidence draft (absent -> f3d43775e6), gap (absent -> ea4feae733) / after squash, H 1e9d67f7d1 on 429882c0d2 lacks READY evidence draft (absent -> f3d43775e6), gap (absent -> ea4feae733)
  - reader0 1e9d67f7d1 published → squash 429882c0

### adjacent-without-continuing / regressions @ ae097c224259

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --regressions`

Seeds run 1, green 0, red 1, exceptional red 0, honest refusal 0, error 0.
Cases run 0, green 0, red 0, exceptional red 0, honest refusal 0, error 0.
First ordinary red with green rule Seeds=1.
Seeds red with green rule, in run order 1.
Cases red with green rule, in run order none.

First ordinary red Seeds=1.

Fixed cases none.

Seed shapes NEEDS_FIX=1, READY=1, adjacent-independent=1, delta=1, full=1, main-after-publication=1, main-before-work=1, main-squash=1, published=1, work=1.

Honest refusals none.
Seed refusal kinds none.
Case refusal kinds none.

- 1 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation adjacent-without-continuing --seeds 1-1` at publication, H c4bee4570f on b0bc755af7 lacks READY evidence draft (absent -> f3d43775e6) / after squash, H c4bee4570f on 383724a31a lacks READY evidence draft (absent -> f3d43775e6)
  - squash b0bc755a → reader0 c4bee4570f published → squash 383724a3

### receipt-believed-anywhere / regressions @ ae097c224259

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --regressions`

Seeds run 8, green 0, red 8, exceptional red 0, honest refusal 0, error 0.
Cases run 0, green 0, red 0, exceptional red 0, honest refusal 0, error 0.
First ordinary red with green rule Seeds=23.
Seeds red with green rule, in run order 23, 62, 101, 140, 179, 218, 257, 296.
Cases red with green rule, in run order none.

First ordinary red Seeds=23.

Fixed cases none.

Seed shapes READY=8, copy-review=8, delta=8, full=8, main-after-publication=5, main-before-work=5, main-squash=7, published=8, second-clone-review=8, withdraw-other-clone=8, withdraw-self=8, withdrawal=8, withdrawn=8, work=8.

Honest refusals none.
Seed refusal kinds none.
Case refusal kinds none.

- 23 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 23-23` after withdrawal, H b732c44780 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83) / after squash, H b732c44780 on f4037a7cfc lacks READY evidence first (absent -> 9c59e24b83)
  - reader0 62adab754f published → reader1 b732c44780 published → desktop/reader0 withdraw 62adab75 withdrawn marked=341b6dbc69 failed=62adab754f not_judged=b732c44780 → squash f4037a7c
- 62 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 62-62` after withdrawal, H 3e7dc39919 on baf0222db3 lacks READY evidence first (absent -> 9c59e24b83) / after squash, H 3e7dc39919 on d6a75f498a lacks READY evidence first (absent -> 9c59e24b83)
  - squash baf0222d → reader0 66ed5c061f published → reader1 3e7dc39919 published → desktop/reader0 withdraw 66ed5c06 withdrawn marked=f51b3bb501 failed=66ed5c061f not_judged=3e7dc39919 → squash d6a75f49
- 101 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 101-101` after withdrawal, H a08ee3f009 on a9de10e247 lacks READY evidence first (absent -> 9c59e24b83)
  - squash a9de10e2 → reader0 9359e189d8 published → reader1 a08ee3f009 published → desktop/reader0 withdraw 9359e189 withdrawn marked=dc88647943 failed=9359e189d8 not_judged=a08ee3f009
- 140 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 140-140` after withdrawal, H 084dc64160 on 60d6d5ea23 lacks READY evidence first (absent -> 9c59e24b83) / after squash, H 084dc64160 on 63437f75a4 lacks READY evidence first (absent -> 9c59e24b83)
  - squash 60d6d5ea → reader0 feb8cc0107 published → reader1 084dc64160 published → desktop/reader0 withdraw feb8cc01 withdrawn marked=567216ff1a failed=feb8cc0107 not_judged=084dc64160 → squash 63437f75
- 179 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 179-179` after withdrawal, H 4bda2ed6c0 on 3a1a7456ed lacks READY evidence first (absent -> 9c59e24b83) / after squash, H 4bda2ed6c0 on aec8e3f7f4 lacks READY evidence first (absent -> 9c59e24b83)
  - squash 3a1a7456 → reader0 0e077618fd published → reader1 4bda2ed6c0 published → desktop/reader0 withdraw 0e077618 withdrawn marked=9ee4e80baf failed=0e077618fd not_judged=4bda2ed6c0 → squash aec8e3f7
- 218 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 218-218` after withdrawal, H b732c44780 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83) / after squash, H b732c44780 on 2c3eecef2d lacks READY evidence first (absent -> 9c59e24b83)
  - reader0 62adab754f published → reader1 b732c44780 published → desktop/reader0 withdraw 62adab75 withdrawn marked=f8a6460e81 failed=62adab754f not_judged=b732c44780 → squash 2c3eecef
- 257 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 257-257` after withdrawal, H b732c44780 on 4505b1794b lacks READY evidence first (absent -> 9c59e24b83)
  - reader0 62adab754f published → reader1 b732c44780 published → desktop/reader0 withdraw 62adab75 withdrawn marked=e9681353aa failed=62adab754f not_judged=b732c44780
- 296 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation receipt-believed-anywhere --seeds 296-296` after withdrawal, H 8b6172f1a7 on 580d246639 lacks READY evidence first (absent -> 9c59e24b83)
  - squash 580d2466 → reader0 81a6e7b79f published → reader1 8b6172f1a7 published → desktop/reader0 withdraw 81a6e7b7 withdrawn marked=b4f9f3fe83 failed=81a6e7b79f not_judged=8b6172f1a7

### withdraw-needs-receipt / regressions @ ae097c224259

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --regressions`

Seeds run 1, green 0, red 1, exceptional red 0, honest refusal 0, error 0.
Cases run 0, green 0, red 0, exceptional red 0, honest refusal 0, error 0.
First ordinary red with green rule Seeds=303.
Seeds red with green rule, in run order 303.
Cases red with green rule, in run order none.

First ordinary red Seeds=303.

Fixed cases none.

Seed shapes READY=1, delta=1, full=1, main-after-publication=1, main-before-work=1, main-squash=1, published=1, withdraw-no-reviews=1, withdrawal=1, work=1.

Honest refusals none.
Seed refusal kinds none.
Case refusal kinds none.

- 303 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-needs-receipt --seeds 303-303` withdraw db1521b5f5 from reader1 left newest verify/verdict 'success' (refused)
  - squash 2f82496f → reader0 db1521b5f5 published → reader0 4d2c3e4030 published → desktop/reader1 withdraw db1521b5 refused  → squash 07d50bf7

### withdraw-own-receipts / regressions @ ae097c224259

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-own-receipts --regressions`

Seeds run 8, green 0, red 8, exceptional red 0, honest refusal 0, error 0.
Cases run 0, green 0, red 0, exceptional red 0, honest refusal 0, error 0.
First ordinary red with green rule Seeds=304.
Seeds red with green rule, in run order 304, 315, 326, 337, 348, 359, 370, 380.
Cases red with green rule, in run order none.

First ordinary red Seeds=304.

Fixed cases none.

Seed shapes READY=8, clean-merge=8, delta=1, delta-from-commit=1, fix=1, full=8, main-after-publication=8, main-before-work=6, main-squash=8, published=8, withdraw-clean-merge=7, withdraw-delta-from-merge=1, withdrawal=8, withdrawn=8, work=8.

Honest refusals none.
Seed refusal kinds none.
Case refusal kinds none.

- 304 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-own-receipts --seeds 304-304` after withdrawal, H ee93da6560 on 98b7f4acb2 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H ee93da6560 on 97a4078ee4 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash dfae9bfc → reader0 ee93da6560 published → squash 98b7f4ac → reader0 b89961355e published → desktop/reader0 withdraw b8996135 withdrawn failed=b89961355e → squash 97a4078e
- 315 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-own-receipts --seeds 315-315` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353
- 326 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-own-receipts --seeds 326-326` after withdrawal, H 976733b393 on 4c7ce4f1b3 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash e588c4f9 → reader0 976733b393 published → squash 4c7ce4f1 → reader0 df0cd274af published → desktop/reader0 withdraw df0cd274 withdrawn failed=df0cd274af
- 337 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-own-receipts --seeds 337-337` after withdrawal, H 0694f6eb35 on ff47fdbc54 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 988317ac → reader0 0694f6eb35 published → squash ff47fdbc → reader0 d23a805b2e published → desktop/reader0 withdraw d23a805b withdrawn failed=d23a805b2e
- 348 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-own-receipts --seeds 348-348` after withdrawal, H 84827e37e4 on 4ded832e75 lacks READY evidence topic (absent -> 0f62d67e76) / after squash, H 84827e37e4 on 40b39da33a lacks READY evidence topic (absent -> 0f62d67e76)
  - reader0 84827e37e4 published → squash 4ded832e → reader0 96a5e44353 published → desktop/reader0 withdraw 96a5e443 withdrawn failed=96a5e44353 → squash 40b39da3
- 359 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-own-receipts --seeds 359-359` after withdrawal, H 759539cdd3 on f9d7679368 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 74289aaa → reader0 759539cdd3 published → squash f9d76793 → reader0 af82637823 published → desktop/reader0 withdraw af826378 withdrawn failed=af82637823
- 370 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-own-receipts --seeds 370-370` after withdrawal, H d3815b9c9d on 2743878965 lacks READY evidence topic (absent -> 0f62d67e76)
  - squash bd3fafb0 → reader0 d3815b9c9d published → squash 27438789 → reader0 05163ba7b9 published → desktop/reader0 withdraw 05163ba7 withdrawn failed=05163ba7b9
- 380 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-own-receipts --seeds 380-380` after withdrawal, H 67631c4976 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76) / after withdrawal, H 9e5a190eb3 on d405b9ed5c lacks READY evidence topic (absent -> 0f62d67e76)
  - squash 62b9a07d → reader0 9e5a190eb3 published → squash d405b9ed → reader0 67631c4976 published → reader0 ae7e23a249 published → desktop/reader0 withdraw ae7e23a2 withdrawn marked=6b4c634a4f failed=ae7e23a249 kept=9e5a190eb3,67631c4976

### withdraw-reads-back-once / regressions @ ae097c224259

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-reads-back-once --regressions`

Seeds run 8, green 0, red 8, exceptional red 0, honest refusal 0, error 0.
Cases run 0, green 0, red 0, exceptional red 0, honest refusal 0, error 0.
First ordinary red with green rule Seeds=307.
Seeds red with green rule, in run order 307, 318, 329, 340, 351, 362, 373, 379.
Cases red with green rule, in run order none.

First ordinary red Seeds=307.

Fixed cases none.

Seed shapes READY=8, full=8, main-after-publication=4, main-before-work=3, main-squash=5, published=8, withdraw-contested=1, withdraw-race=7, withdrawal=8, work=8.

Honest refusals none.
Seed refusal kinds none.
Case refusal kinds none.

- 307 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-reads-back-once --seeds 307-307` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=2247bee683 failed=84827e37e4
- 318 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-reads-back-once --seeds 318-318` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 53f2ec75e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash a2f9870b → reader0 53f2ec75e4 published → colleague superseded failure on 53f2ec75e4 → desktop/reader0 withdraw 53f2ec75 unconfirmed marked=5d82d363ec failed=53f2ec75e4
- 329 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-reads-back-once --seeds 329-329` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=bd8ad50ef2 failed=84827e37e4
- 340 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-reads-back-once --seeds 340-340` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=d6d6bf7491 failed=84827e37e4 → squash 36e457f9
- 351 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-reads-back-once --seeds 351-351` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=48875d57e9 failed=84827e37e4
- 362 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-reads-back-once --seeds 362-362` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw 84827e37e4 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - reader0 84827e37e4 published → colleague superseded failure on 84827e37e4 → desktop/reader0 withdraw 84827e37 unconfirmed marked=654a4e9691 failed=84827e37e4 → squash 2bd05e6c
- 373 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-reads-back-once --seeds 373-373` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw ce74cfcf37 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash 16238e93 → reader0 ce74cfcf37 published → colleague superseded failure on ce74cfcf37 → desktop/reader0 withdraw ce74cfcf unconfirmed marked=fc36b6fdc8 failed=ce74cfcf37 → squash 03a2e4de
- 379 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation withdraw-reads-back-once --seeds 379-379` unconfirmed without three failures each superseded by another poster's success on the same commit / withdraw b66da88e72 from reader0 left newest verify/verdict 'success' (unconfirmed)
  - squash f1356ac1 → reader0 b66da88e72 published → colleague superseded failure on b66da88e72 → desktop/reader0 withdraw b66da88e unconfirmed marked=dcb5e6008a failed=b66da88e72 → squash 996cc807

### publish-newest-only / regressions @ ae097c224259

Complete. `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation publish-newest-only --regressions`

Seeds run 2, green 0, red 2, exceptional red 0, honest refusal 0, error 0.
Cases run 0, green 0, red 0, exceptional red 0, honest refusal 0, error 0.
First ordinary red with green rule Seeds=377.
Seeds red with green rule, in run order 377, 378.
Cases red with green rule, in run order none.

First ordinary red Seeds=377.

Fixed cases none.

Seed shapes READY=2, full=2, main-after-publication=1, main-before-work=2, main-squash=2, publish-over-failure=1, publish-withdraw-race=1, published=2, withdrawal=1, withdrawn=1, work=2.

Honest refusals none.
Seed refusal kinds none.
Case refusal kinds none.

- 377 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation publish-newest-only --seeds 377-377` e961aa48b2 publish raced a withdrawal and left 'success' (published), expected failure and withdrawn
  - squash f14bcefd → publisher read statuses on e961aa48b2 before withdrawal → desktop/reader1 withdraw e961aa48 withdrawn failed=e961aa48b2 → reader0 e961aa48b2 published → squash c8b85109
- 378 red (rule green) `~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py --mutation publish-newest-only --seeds 378-378` 4f2fc5ae20 publish over a previous failure must post nothing and answer withdrawn (got published, posted=True)
  - squash c156fe78 → colleague posted success over failure on 4f2fc5ae20 → reader0 4f2fc5ae20 published
