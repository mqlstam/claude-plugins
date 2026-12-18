"""Run local histories against the rule and print what the oracle finds.

It writes no file in the tree: every world lives in its own directory under /tmp."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import traceback
from collections import Counter, defaultdict
from pathlib import Path

sys.dont_write_bytecode = True

from cases import CASES
from generator import RANGE, generate
from mutations import (MUTATIONS, RULE, UNIT, UNIT_WORDS, WITNESSES, DoesNotApply, load,
                       source)
from server import REFUSALS
from oracle import Red
from world import CureMade, World

HERE = Path(__file__).resolve().parent
REPOSITORY = HERE.parents[4]
COMMAND = "~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py"
# Counts of shapes and honest refusals are by distinct world, even when a world publishes
# several heads. Nothing is an expected red (section 1): on the rule as it is, exit 1
# signals a red. With --mutation, exit 1 signals a mutation that does not apply or that no
# world in the selection turned red while the rule kept it green; with --regressions, one
# of the faults `regressions` names. Exit 2 is a harness error.


def isolate():
    for key in list(os.environ):
        if key.startswith("GIT_"):
            del os.environ[key]
    os.environ.update(LC_ALL="C", TZ="UTC", GIT_CONFIG_GLOBAL=os.devnull,
                      GIT_CONFIG_NOSYSTEM="1", GIT_ATTR_NOSYSTEM="1",
                      GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1",
                      GIT_ALLOW_PROTOCOL="file", GIT_TERMINAL_PROMPT="0")
    for role in ("AUTHOR", "COMMITTER"):
        os.environ.update({f"GIT_{role}_NAME": "Reader",
                           f"GIT_{role}_EMAIL": "reader@example.invalid",
                           f"GIT_{role}_DATE": "2001-02-03T04:05:06Z"})


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", help="inclusive ranges e.g. 0-299 or 0-7,23,62, plus fixed "
                                            "cases; without it the suite's own range "
                                            f"{RANGE.start}-{RANGE.stop - 1}")
    parser.add_argument("--no-cases", action="store_true",
                        help="judge the seeds alone (the unit run judges the cases)")
    parser.add_argument("--plan", type=int, metavar="N",
                        help="print N contiguous shards covering the suite's range (or the one "
                             "range of --seeds), as JSON")
    parser.add_argument("--summary", metavar="FILE",
                        help="also append the counts as Markdown to FILE, outside the repository "
                             "(a CI job's $GITHUB_STEP_SUMMARY)")
    parser.add_argument("--case", choices=CASES, help="run this fixed case alone")
    parser.add_argument("--mutation", choices=(*MUTATIONS, "all"),
                        help="run one mutation, or repeat the selection for all mutations")
    parser.add_argument("--regressions", action="store_true",
                        help="run only the pinned worlds of each selected mutation")
    parser.add_argument("--first", action="store_true",
                        help="stop each mutation at the first world it turns red on a green rule")
    parser.add_argument("--mode", choices=["1"], default="1")
    args = parser.parse_args()
    if args.regressions and (not args.mutation or args.case or args.seeds):
        parser.error("--regressions takes --mutation NAME or all and selects its own worlds")
    if args.first and not args.mutation:
        parser.error("--first searches for a mutation's witness: give --mutation")
    if args.no_cases and args.case:
        parser.error("--no-cases judges seeds, --case one fixed case")
    if args.summary and Path(args.summary).resolve().is_relative_to(REPOSITORY):
        parser.error("the runner writes no file in the repository: "
                     "give --summary a path outside it")
    args.selections = []
    if not (args.seeds or args.case or args.regressions):
        # The range the suite claims is the runner's own (section 7): the workflow names none.
        args.seeds = f"{RANGE.start}-{RANGE.stop - 1}"
    if args.seeds:
        try:
            for selection in args.seeds.split(","):
                low, dash, high = selection.partition("-")
                lo, hi = int(low), int(high if dash else low)
                if not 0 <= lo <= hi or (args.selections and lo <= args.selections[-1][-1]):
                    raise ValueError
                args.selections.append(range(lo, hi + 1))
        except ValueError:
            parser.error("use increasing, disjoint ranges of nonnegative seeds")
    if args.plan is not None and (len(args.selections) != 1 or args.mutation or args.case
                                  or not 1 <= args.plan <= len(args.selections[0])):
        parser.error("--plan N takes one range of at least N seeds and nothing else")
    return args


def shards(seeds, count):
    """`count` contiguous ranges, as even as whole seeds allow, that together are `seeds`
    exactly: every seed in one shard, none twice, none missing (checked here)."""
    edges = [seeds.start + len(seeds) * k // count for k in range(count + 1)]
    parts = [range(low, high) for low, high in zip(edges, edges[1:])]
    if [seed for part in parts for seed in part] != list(seeds) or not all(parts):
        raise AssertionError(f"shards {parts} do not cover {seeds} exactly")
    return [f"{part[0]}-{part[-1]}" for part in parts]


def counts(values):
    return ", ".join(f"{key}={value}" for key, value in sorted(values.items())) or "none"


class Report:
    def __init__(self, args, digest):
        label = args.mutation or "verify_verdict.py"
        self.option = " --mutation " + args.mutation if args.mutation else ""
        self.title = label + " / " + (args.case or args.seeds or "fixed cases")
        # Keep runs distinct if the rule changes during development.
        self.title += " @ " + digest[:12]
        selection = f" --case {args.case}" if args.case else (
            f" --seeds {args.seeds}" if args.seeds else "")
        self.command = COMMAND + self.option + selection
        self.stats = {"Seeds": Counter(), "Cases": Counter()}
        self.shapes = Counter()
        self.cases = {}
        self.failures = []
        self.refusals = []
        self.kinds = {"Seeds": Counter(), "Cases": Counter()}
        self.first = {}
        self.witnesses = {"Seeds": [], "Cases": []}
        # Worlds red under the mutation and green on the rule, in run order.
        self.caught = []
        # Seeds judged, in run order: a range that shrinks shows here.
        self.judged = []
        self.named = args.seeds
        self.mutation = args.mutation
        self.errors = 0
        # The cut-off class: per command, how many worlds were cut at each request; and the
        # class that runs a whole command between two requests, per pair of commands.
        self.cuts = defaultdict(Counter, publish=Counter(), withdraw=Counter())
        self.cut_worlds = Counter()
        # The cure class: the refusals of publish that named a review, by the review's
        # kind, made READY in a rebuild each.
        self.cures = Counter()
        self.cure_worlds = 0
        self.started = time.monotonic()

    def add(self, name, world, error, comparison):
        fixed = isinstance(name, str)
        label = "Cases" if fixed else "Seeds"
        stats = self.stats[label]
        stats["run"] += 1
        if not fixed:
            self.judged.append(name)
        if not fixed and world:
            self.shapes.update(world.shapes)
        replay = COMMAND + self.option + (f" --case {name}" if fixed else f" --seeds {name}-{name}")
        if error:
            status = "error"
            self.errors += 1
            self.failures.append(f"- {name} ERROR `{replay}`\n\n```\n{error}\n```")
        elif world.problems:
            status = "red"
            self.first.setdefault(label, str(name))
            if comparison == "green":
                self.witnesses[label].append(str(name))
                self.caught.append(str(name))
            reasons = list(dict.fromkeys(str(red) for red in world.problems))
            trace = " → ".join(world.events)
            paired = f" (rule {comparison})" if comparison else ""
            self.failures.append(f"- {name} {status}{paired} `{replay}` " + " / ".join(reasons)
                                 + f"\n  - {trace}")
        else:
            status = "green"
        stats[status] += 1
        if world and world.refusals:
            stats["honest refusal"] += 1
            self.kinds[label].update(world.refusals)
            self.refusals.append(str(name))
        if fixed:
            self.cases[name] = status
        if fixed or status != "green":
            print(name, status, *(world.events if world else []), flush=True)
            if error or world.problems:
                print(self.failures[-1], flush=True)

    def coverage(self):
        lines = []
        for command, cuts in self.cuts.items():
            requests = sorted({(method, n) for method, n, _ in cuts})
            if command in ("publish", "withdraw"):
                listed = ", ".join(f"{method}#{n}" + (" (unrecorded, lost, refused)"
                                                      if method == "post_status" else "")
                                   for method, n in requests) or "none"
                scopes = ", ".join(f"{mode} {sum(c for (_, _, m), c in cuts.items() if m == mode)}"
                                   for mode in REFUSALS)
                lines.append(f"Cut-off {command}: {len(requests)} distinct requests cut, "
                             f"{sum(cuts.values())} cuts in {self.cut_worlds[command]} "
                             f"worlds: {listed}. Refusals: {scopes}.")
            elif command == "objects":
                kinds = Counter(mode for _, _, mode in cuts.elements())
                lines.append(f"Objects inside a call: {sum(cuts.values())} runs in "
                             f"{self.cut_worlds[command]} worlds, "
                             + ", ".join(f"{mode} {n}" for mode, n in sorted(kinds.items()))
                             + ".")
            else:
                lines.append(f"Between, {command}: before each of requests 1-"
                             f"{max((n for _, n in requests), default=0)}, "
                             f"{sum(cuts.values())} runs in {self.cut_worlds[command]} worlds.")
        lines.append(f"The cure holds: {sum(self.cures.values())} refusals of publish named a "
                     f"review, in {self.cure_worlds} worlds, each made READY in a rebuild: "
                     f"{counts(self.cures)}.")
        return lines

    def save(self, state):
        lines = [self.title, "", f"{state}. `{self.command}`", ""]
        fields = ["run", "green", "red", "honest refusal", "error"]
        for label, totals in self.stats.items():
            lines.append(label + " " + ", ".join(f"{f} {totals[f]}" for f in fields) + ".")
        if self.mutation:
            first = {label: names[0] for label, names in self.witnesses.items() if names}
            lines.append("First red with green rule " + counts(first) + ".")
            for label, names in self.witnesses.items():
                lines.append(f"{label} red with green rule, in run order "
                             + (", ".join(names) or "none") + ".")
        lines.extend(["", "First red " + counts(self.first) + ".",
                      "", "Fixed cases " + counts(self.cases) + ".",
                      "", "Seed shapes " + counts(self.shapes) + ".",
                      "", "Honest refusals " + (", ".join(self.refusals) or "none") + ".",
                      "Seed refusal kinds " + counts(self.kinds["Seeds"]) + ".",
                      "Case refusal kinds " + counts(self.kinds["Cases"]) + ".",
                      "", *self.coverage(),
                      "", f"Run time {time.monotonic() - self.started:.0f} s."])
        if self.failures:
            lines.extend(["", "Reds and errors, in run order:", "",
                          *self.failures])
        print("\n".join(lines), flush=True)

    def markdown(self, state, expected):
        """The counts a CI job shows: the seeds named and judged, each outcome, the honest
        refusals by kind, and every red seed or error with the command that rebuilds it."""
        seeds, cases = self.stats["Seeds"], self.stats["Cases"]
        lines = [f"### Property suite: {self.title}", "",
                 f"{state}. Seeds named `{self.named}` ({len(expected)}), judged "
                 f"{len(self.judged)}" + ("." if self.judged == expected
                                          else ": **not the seeds named**."), "",
                 "| | run | green | red | error | honest refusal |",
                 "|---|---|---|---|---|---|"]
        for label, totals in (("Seeds", seeds), ("Cases", cases)):
            if totals["run"]:
                lines.append(f"| {label} | " + " | ".join(
                    str(totals[f]) for f in ("run", "green", "red", "error",
                                             "honest refusal")) + " |")
        lines.extend(["", "Honest refusals by kind, in worlds: "
                      + (", ".join(f"{k} {v}" for k, v in sorted(
                          (self.kinds["Seeds"] + self.kinds["Cases"]).items())) or "none")
                      + " (a world can hold more than one kind, and counts under its outcome"
                        " too).",
                      "", *(f"- {line}" for line in self.coverage()), "",
                      f"Run time {time.monotonic() - self.started:.0f} s."])
        reds = [f for f in self.failures if " red" in f.split("`")[0] or " ERROR" in f]
        if reds:
            lines.extend(["", "Red and errors:", "", *reds])
        return "\n".join(lines) + "\n"


def exercise(name, build, rule, reader_shift=0, cut=None, cure=None, reorder=False,
             objects_before=False):
    with tempfile.TemporaryDirectory(prefix="review-world-", dir="/tmp") as root:
        # Keep host-level attributes and configuration out of every baseline world.
        os.environ.update(HOME=root, XDG_CONFIG_HOME=str(Path(root) / ".config"))
        seed = name if isinstance(name, int) else 0
        world = World(Path(root), seed, rule, reader_shift=reader_shift, cut=cut, label=name,
                      cure=cure, reorder=reorder, objects_before=objects_before)
        try:
            build(world)
        except CureMade:
            pass
        return world


def differences(uncut, cut):
    """Section 1, Cut off, then run again: what the rerun left that the uncut call did not.
    Its two exceptions, on an open head another caller's `success` landed on while a call
    ran (`World.standing`'s ends): it raced the call, and one end is the call's `failure`,
    the other that `success` the newest, where *Afterwards* lets it stand, or a hold's
    `pending` of the cut call over it that the rerun left; or it landed
    after the call's last read of the head, and one end is that `success` standing, the
    other what *Afterwards* gives for it (a run that read it judged it so)."""
    (first, (verdicts, marks, ends, holds)), (again, (verdicts2, marks2, ends2, holds2)) = (
        uncut, cut)
    found = []
    if first != again:
        found.append(f"answered {again} where the uncut call answered {first}")

    def after(end, other):
        return isinstance(end, tuple) and end[1] == other

    for commit_id in sorted(verdicts.keys() | verdicts2.keys()):
        end, end2 = ends.get(commit_id), ends2.get(commit_id)
        # The call's failure against that success the newest, or against a hold's pending
        # over it that the rerun left: each refuses the head's landing.
        if {end, end2} in ({"failure", "success"}, {"failure", "held"}) or after(
                end, verdicts2.get(commit_id)) or after(end2, verdicts.get(commit_id)):
            continue
        if verdicts.get(commit_id) != verdicts2.get(commit_id):
            found.append(f"left {verdicts2.get(commit_id)!r} the newest verify/verdict on "
                         f"{commit_id[:10]}, the uncut call {verdicts.get(commit_id)!r}")
    for clone in sorted(marks.keys() | marks2.keys()):
        if marks.get(clone, []) != marks2.get(clone, []):
            found.append(f"left marks {marks2.get(clone, [])} in {clone}, the uncut call "
                         f"{marks.get(clone, [])}")
    for clone in sorted(holds.keys() | holds2.keys()):
        if holds.get(clone, []) != holds2.get(clone, []):
            found.append(f"left holds {holds2.get(clone, [])} in {clone}, the uncut call "
                         f"{holds.get(clone, [])}")
    return found


def by_review(world):
    """The world's answers with each receipt id read as the order it was made in, for the
    replay with other ids. Which receipts `covers` and `publish` say they used is left out:
    of several ways it names one, and which one may follow the ids (section 1, Withdrawn
    (b): only what a withdrawal takes may not)."""
    made = {rid: f"#{number}" for number, rid in enumerate(world.reviews)}
    answers = []
    for answer in world.outcomes:
        if answer[0] == "withdraw":
            marked = tuple(sorted(made.get(rid, rid) for rid in answer[4]))
            answers.append((*answer[:4], marked, *answer[5:]))
        else:
            answers.append(answer[:-1])
    return answers


def changed(first, then):
    if len(first) != len(then):
        return f"{len(first)} answers became {len(then)}"
    return next(f"{a} became {b}" for a, b in zip(first, then) if a != b)


def judge(name, build, rule, *, rename, report=None):
    """One world, its renamed replay and its replay with other receipt ids, for the cut-off
    class every cut of it, and for the cure class every refusal of publish that named a
    review, cured."""
    world = exercise(name, build, rule)
    if rename:
        renamed = exercise(name, build, rule, reader_shift=1)
        if renamed.outcomes != world.outcomes:
            world.red("renaming readers changed covers/publish/withdraw outcomes: "
                      + changed(world.outcomes, renamed.outcomes), "renamed")
        # Section 1, Withdrawn (b): the same world with every receipt id in the reverse
        # order answers the same, review for review, and is judged as a world of its own.
        reordered = exercise(name, build, rule, reorder=True)
        if by_review(reordered) != by_review(world):
            world.red("other receipt ids changed covers/publish/withdraw outcomes: "
                      + changed(by_review(world), by_review(reordered)), "order")
        for red in reordered.problems:
            world.problems.append(Red(red.prop, f"with other receipt ids: {red.why}"))
    for cut in world.trace or ():
        method, occurrence, mode = cut
        label = (f"{world.subject}, before its request #{occurrence}" if method == "between"
                 else "the object {1} before its {0} #{2}".format(*mode.split(), occurrence)
                 if method == "objects"
                 else f"cut at {method}#{occurrence}"
                 + ("" if mode == "unanswered" else f" ({mode})"))
        other = exercise(name, build, rule, cut=cut)
        if method == "objects" and other.problems:
            # Section 1, Cannot tell: git may answer one question of a call before the change
            # and the next after it. An answer is right when it is right with the objects
            # as the call left them or as they were before the change (`World.move_inside`).
            before = exercise(name, build, rule, cut=cut, objects_before=True)
            if not before.problems:
                other.problems = []
            other.problems += [Red(red.prop, f"(with the objects as before it) {red.why}")
                               for red in before.problems]
        common = next((i for i, (a, b) in enumerate(zip(world.events, other.events)) if a != b),
                      min(len(world.events), len(other.events)))
        trail = " | then " + " → ".join(other.events[common:]) if other.events[common:] else ""
        for red in other.problems:
            world.problems.append(Red(red.prop, f"{label}: {red.why}{trail}"))
        # After a refusal the rerun is refused again: the report is judged, not the end.
        # A rebuild whose second command ran inside the first (another clone, a push)
        # ends in its own world (`World.between`).
        if world.compare and other.compare and mode not in REFUSALS:
            for found in differences(world.final, other.final):
                world.red(f"{label}: {found}{trail}", "cut-off")
        if report:
            report.cuts[world.subject][cut] += 1
    if world.trace and report:
        report.cut_worlds[world.subject] += 1
    for number in world.cures:
        # Section 1, The cure holds: the same world, its refusal numbered so cured.
        other = exercise(name, build, rule, cure=number)
        made = sorted(shape[5:] for shape in other.shapes if shape.startswith("cure-"))
        for red in other.problems:
            world.problems.append(Red(red.prop, f"cure of refusal #{number}: {red.why}"))
        if report:
            report.cures.update(made or ["not made"])
    if world.cures and report:
        report.cure_worlds += 1
    return world


def run(args, jobs, rule, digest):
    report = Report(args, digest)
    real = load(None)
    for name, build in jobs:
        error = comparison = world = None
        try:
            world = judge(name, build, rule, report=report, rename=not args.mutation)
            if args.mutation and world.problems:
                # Only a green run of the identical history on the rule as it is can
                # witness a mutation.
                baseline = judge(name, build, real, rename=False)
                comparison = "red" if baseline.problems else "green"
        except Exception as exc:
            frames = [f"{Path(frame.f_code.co_filename).name}:{line} in {frame.f_code.co_name}"
                      for frame, line in traceback.walk_tb(exc.__traceback__)]
            error = "\n".join([*frames, f"{type(exc).__name__}: {exc}"])
        report.add(name, world, error, comparison)
        if world is None:
            break
        if args.first and comparison == "green":
            break
        # Show progress without streaming a line per passing seed.
        if report.stats["Seeds"]["run"] and report.stats["Seeds"]["run"] % 25 == 0:
            print("Seeds", counts(report.stats["Seeds"]), flush=True)
    state = "Stopped on error" if report.errors else "Complete"
    report.save(state)
    status = 2 if report.errors else int(bool(report.first))
    if not args.mutation and not args.case:
        # Every seed named is judged, once, in order: a range that shrinks is an error.
        expected = [seed for group in args.selections for seed in group]
        if report.judged != expected:
            print(f"Judged {len(report.judged)} of the {len(expected)} seeds named.", flush=True)
            status = 2
        if args.summary:
            with open(args.summary, "a", encoding="utf-8") as out:
                out.write(report.markdown(state, expected))
    return status, report.caught


def world_of(name):
    """A pinned world: a fixed case by its name, or a seed by its number."""
    return (name, CASES[name]) if isinstance(name, str) else (name, generate)


# A pinned world the harness cannot judge is a unit test of the plugin's own (the builder's
# deep worlds, where the oracle's search of every set of marks does not end): run in a
# process of its own with the rule, or the mutant, in verify_verdict's place. Its property
# is read from the words of the assertion that failed.
UNIT_RUN = """
import sys, unittest
tests, harness, test, name = sys.argv[1:5]
sys.path[:0] = [harness, tests]
import mutations
if name:
    sys.modules["verify_verdict"] = mutations.load(name)
result = unittest.TextTestRunner(stream=sys.stderr, verbosity=0).run(
    unittest.defaultTestLoader.loadTestsFromName(test))
for _, text in result.failures + result.errors:
    print(text)
sys.exit(0 if result.wasSuccessful() and result.testsRun else 1)
"""


def unit_problems(witness, mutation=None):
    """The reds of a pinned unit test (`unit:<module.Class.test>`), each as (property,
    text): one per property whose words `UNIT_WORDS` gives in the failure, else `claim`.
    None when it passes."""
    test = witness.removeprefix(UNIT)
    proc = subprocess.run([sys.executable, "-c", UNIT_RUN, str(HERE.parents[1]), str(HERE),
                           test, mutation or ""], capture_output=True, text=True,
                          timeout=1800, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    if proc.returncode == 0:
        return []
    text = proc.stdout.strip() or proc.stderr.strip()[-2000:]
    found = [Red(prop, text[-600:]) for prop, words in UNIT_WORDS.items() if words in text]
    return found or [Red("claim", text[-600:])]


def regressions(args, names, witnesses=WITNESSES, resolve=world_of):
    """INTERFACE.md section 6, held: each named mutation is red on every one of its pinned
    worlds for the property that world names, and the rule as it is is green on each. Red
    (1) when a replacement does not apply exactly once, a mutation has no pinned world, a
    mutation is green on one of its pinned worlds or red there only for another property,
    or the rule is red on one; 2 when a world or a mutant errors. Prints a line per
    mutation and, with --summary, appends the table as Markdown."""
    started = time.monotonic()
    real = load(None)
    # The rule's verdict on a pinned world, judged once however many mutations pin it.
    on_rule = {}
    rows, status = [], 0
    for name in names:
        pinned, faults = tuple(witnesses.get(name) or ()), []
        try:
            mutant = load(name)
        except DoesNotApply as exc:
            mutant, faults = None, [str(exc)]
        except Exception as exc:
            mutant, status = None, 2
            faults = [f"{name} does not load: {type(exc).__name__}: {exc}"]
        if mutant and not pinned:
            faults.append(f"{name} has no pinned world")
        for witness, wanted in pinned if mutant else ():
            try:
                unit = isinstance(witness, str) and witness.startswith(UNIT)
                if not unit:
                    world, build = resolve(witness)
                if witness not in on_rule:
                    on_rule[witness] = (unit_problems(witness) if unit
                                        else judge(world, build, real, rename=False).problems)
                if on_rule[witness]:
                    first = on_rule[witness][0]
                    faults.append(f"the rule is red on {witness}: [{first.prop}] {first.why}")
                    continue
                found = {red.prop for red in (
                    unit_problems(witness, name) if unit
                    else judge(world, build, mutant, rename=False).problems)}
                if not found:
                    faults.append(f"green on {witness}")
                elif wanted not in found:
                    faults.append(f"red on {witness} for {', '.join(sorted(found))}, not for "
                                  f"{wanted}")
            except Exception as exc:
                status = 2
                faults.append(f"error on {witness}: {type(exc).__name__}: {exc}")
        status = max(status, int(bool(faults)))
        rows.append((name, pinned, faults))
        print(f"- {name}: " + ("; ".join(faults) if faults else "red on " + ", ".join(
            f"{world} ({prop})" for world, prop in pinned)), flush=True)
    held = sum(not faults for _, _, faults in rows)
    clean = sum(not problems for problems in on_rule.values())
    state = "Stopped on error" if status == 2 else "Complete"
    head = (f"{state}. {len(rows)} mutations: {held} red on every pinned world for its "
            f"property, {len(rows) - held} not. {len(on_rule)} distinct pinned worlds judged, "
            f"the rule green on {clean}.")
    timing = f"Run time {time.monotonic() - started:.0f} s."
    print("", head, timing, sep="\n", flush=True)
    if args.summary:
        digest = hashlib.sha256(RULE.read_bytes()).hexdigest()
        lines = [f"### Property suite: mutations / regressions @ {digest[:12]}", "", head, "",
                 "| Mutation | Pinned worlds (property) | Verdict |", "|---|---|---|"]
        lines.extend(f"| `{name}` | "
                     + (", ".join(f"{world} ({prop})" for world, prop in pinned) or "none")
                     + " | " + ("; ".join(faults).replace("|", "\\|") if faults
                                else "red on every pinned world") + " |"
                     for name, pinned, faults in rows)
        rebuild = [f"- `{COMMAND} --regressions --mutation {name}`"
                   for name, _, faults in rows if faults]
        if rebuild:
            lines.extend(["", "Rebuild:", "", *rebuild])
        lines.extend(["", timing])
        with open(args.summary, "a", encoding="utf-8") as out:
            out.write("\n".join(lines) + "\n")
    return status


def main():
    args = arguments()
    if args.plan is not None:
        print(json.dumps(shards(args.selections[0], args.plan)))
        return 0
    isolate()
    jobs = [] if args.no_cases else [
        (name, CASES[name]) for name in ([args.case] if args.case else CASES)]
    if not args.case and args.selections:
        jobs.extend((n, generate) for group in args.selections for n in group)
    if not args.mutation:
        rule = load(None)
        digest = hashlib.sha256(RULE.read_bytes()).hexdigest()
        return run(args, jobs, rule, digest)[0]
    if args.regressions:
        return regressions(args, list(MUTATIONS) if args.mutation == "all" else [args.mutation])
    status, table = 0, []
    for name in MUTATIONS if args.mutation == "all" else [args.mutation]:
        args.mutation = name
        try:
            rule = load(name)
        except DoesNotApply as exc:
            print(f"{name} red: {exc}", flush=True)
            status = max(status, 1)
            table.append((name, "does not apply"))
            continue
        digest = hashlib.sha256(source(name).encode()).hexdigest()
        code, caught = run(args, jobs, rule, digest)
        if code == 2:
            return 2
        # A mutation is caught only by a world it turns red that the rule keeps green.
        if not caught:
            status = max(status, 1)
        table.append((name, "red on " + ", ".join(caught) if caught
                      else "not turned red on a world the rule keeps green"))
    print("\nMutations:", flush=True)
    for name, verdict in table:
        print(f"- {name}: {verdict}", flush=True)
    return status


if __name__ == "__main__":
    sys.exit(main())
