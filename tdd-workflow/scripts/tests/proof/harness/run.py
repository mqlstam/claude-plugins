"""Run local histories against the rule and print what the oracle finds.

It writes no file in the tree: every world lives in its own directory under /tmp."""

import argparse
import hashlib
import json
import os
import sys
import tempfile
import time
import traceback
from collections import Counter, defaultdict
from pathlib import Path

sys.dont_write_bytecode = True

from cases import CASES
from generator import generate
from mutations import MUTATIONS, RULE, WITNESSES, DoesNotApply, load, source
from server import REFUSALS
from world import World

HERE = Path(__file__).resolve().parent
REPOSITORY = HERE.parents[4]
COMMAND = "~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py"
# Counts of shapes and honest refusals are by distinct world, even when a world publishes
# several heads. Exceptional reds need a direct push or merge on main and cannot witness a
# mutation. On the rule as it is, exit 1 signals an ordinary red and a run whose only reds
# are exceptional exits 0. With --mutation, exit 1 signals a mutation that does not apply or
# that no world in the selection turned red while the rule kept it green; with
# --regressions, one of the four faults `regressions` names. Exit 2 is a harness error.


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
    parser.add_argument("--seeds", help="inclusive ranges e.g. 0-299 or 0-7,23,62, plus fixed cases")
    parser.add_argument("--no-cases", action="store_true",
                        help="with --seeds, judge the seeds alone (the unit run judges the cases)")
    parser.add_argument("--plan", type=int, metavar="N",
                        help="print N contiguous shards covering the one range of --seeds, as JSON")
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
    if args.no_cases and (args.case or not args.seeds):
        parser.error("--no-cases takes --seeds")
    if args.summary and Path(args.summary).resolve().is_relative_to(REPOSITORY):
        parser.error("the runner writes no file in the repository: "
                     "give --summary a path outside it")
    args.selections = []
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
            status = "exceptional red" if all(x for x, _ in world.problems) else "red"
            if status == "red":
                self.first.setdefault(label, str(name))
                if comparison == "green":
                    self.witnesses[label].append(str(name))
                    self.caught.append(str(name))
            reasons = list(dict.fromkeys(msg for _, msg in world.problems))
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
            else:
                lines.append(f"Between, {command}: before each of requests 1-"
                             f"{max((n for _, n in requests), default=0)}, "
                             f"{sum(cuts.values())} runs in {self.cut_worlds[command]} worlds.")
        return lines

    def save(self, state):
        lines = [self.title, "", f"{state}. `{self.command}`", ""]
        fields = ["run", "green", "red", "exceptional red", "honest refusal", "error"]
        for label, totals in self.stats.items():
            lines.append(label + " " + ", ".join(f"{f} {totals[f]}" for f in fields) + ".")
        if self.mutation:
            first = {label: names[0] for label, names in self.witnesses.items() if names}
            lines.append("First ordinary red with green rule " + counts(first) + ".")
            for label, names in self.witnesses.items():
                lines.append(f"{label} red with green rule, in run order "
                             + (", ".join(names) or "none") + ".")
        lines.extend(["", "First ordinary red " + counts(self.first) + ".",
                      "", "Fixed cases " + counts(self.cases) + ".",
                      "", "Seed shapes " + counts(self.shapes) + ".",
                      "", "Honest refusals " + (", ".join(self.refusals) or "none") + ".",
                      "Seed refusal kinds " + counts(self.kinds["Seeds"]) + ".",
                      "Case refusal kinds " + counts(self.kinds["Cases"]) + ".",
                      "", *self.coverage(),
                      "", f"Run time {time.monotonic() - self.started:.0f} s."])
        if self.failures:
            lines.extend(["", "Red, exceptional red and errors, in run order:", "",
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
                 "| | run | green | red | exceptional red | error | honest refusal |",
                 "|---|---|---|---|---|---|---|"]
        for label, totals in (("Seeds", seeds), ("Cases", cases)):
            if totals["run"]:
                lines.append(f"| {label} | " + " | ".join(
                    str(totals[f]) for f in ("run", "green", "red", "exceptional red", "error",
                                             "honest refusal")) + " |")
        lines.extend(["", "Honest refusals by kind, in worlds: "
                      + (", ".join(f"{k} {v}" for k, v in sorted(
                          (self.kinds["Seeds"] + self.kinds["Cases"]).items())) or "none")
                      + " (a world can hold more than one kind, and counts under its outcome"
                        " too).",
                      "", *(f"- {line}" for line in self.coverage()), "",
                      f"Run time {time.monotonic() - self.started:.0f} s."])
        reds = [f for f in self.failures if " red" in f.split("`")[0] or " ERROR" in f]
        ordinary = [f for f in reds if " exceptional red" not in f.split("`")[0]]
        if ordinary:
            lines.extend(["", "Red and errors:", "", *ordinary])
        return "\n".join(lines) + "\n"


def exercise(name, build, rule, reader_shift=0, cut=None):
    with tempfile.TemporaryDirectory(prefix="review-world-", dir="/tmp") as root:
        # Keep host-level attributes and configuration out of every baseline world.
        os.environ.update(HOME=root, XDG_CONFIG_HOME=str(Path(root) / ".config"))
        seed = name if isinstance(name, int) else 0
        world = World(Path(root), seed, rule, reader_shift=reader_shift, cut=cut)
        build(world)
        return world


def differences(uncut, cut):
    """Section 1, Cut off, then run again: what the rerun left that the uncut call did not."""
    (first, (verdicts, marks)), (again, (verdicts2, marks2)) = uncut, cut
    found = []
    if first != again:
        found.append(f"answered {again} where the uncut call answered {first}")
    for commit_id in sorted(verdicts.keys() | verdicts2.keys()):
        if verdicts.get(commit_id) != verdicts2.get(commit_id):
            found.append(f"left {verdicts2.get(commit_id)!r} the newest verify/verdict on "
                         f"{commit_id[:10]}, the uncut call {verdicts.get(commit_id)!r}")
    for clone in sorted(marks.keys() | marks2.keys()):
        if marks.get(clone, []) != marks2.get(clone, []):
            found.append(f"left marks {marks2.get(clone, [])} in {clone}, the uncut call "
                         f"{marks.get(clone, [])}")
    return found


def judge(name, build, rule, *, rename, report=None):
    """One world, its renamed replay, and, for the cut-off class, every cut of it."""
    world = exercise(name, build, rule)
    if rename:
        renamed = exercise(name, build, rule, reader_shift=1)
        if renamed.outcomes != world.outcomes:
            changed = next(f"{a} became {b}" for a, b in zip(world.outcomes, renamed.outcomes)
                           if a != b) if len(world.outcomes) == len(renamed.outcomes) else (
                f"{len(world.outcomes)} answers became {len(renamed.outcomes)}")
            world.red("renaming readers changed covers/publish/withdraw outcomes: " + changed)
    for cut in world.trace or ():
        method, occurrence, mode = cut
        label = (f"{world.subject}, before its request #{occurrence}" if method == "between"
                 else f"cut at {method}#{occurrence}"
                 + ("" if mode == "unanswered" else f" ({mode})"))
        other = exercise(name, build, rule, cut=cut)
        common = next((i for i, (a, b) in enumerate(zip(world.events, other.events)) if a != b),
                      min(len(world.events), len(other.events)))
        trail = " | then " + " → ".join(other.events[common:]) if other.events[common:] else ""
        for exceptional, why in other.problems:
            world.problems.append((exceptional, f"{label}: {why}{trail}"))
        # After a refusal the rerun is refused again: the report is judged, not the end.
        if world.compare and mode not in REFUSALS:
            for found in differences(world.final, other.final):
                world.red(f"{label}: {found}{trail}")
        if report:
            report.cuts[world.subject][cut] += 1
    if world.trace and report:
        report.cut_worlds[world.subject] += 1
    return world


def run(args, jobs, rule, digest):
    report = Report(args, digest)
    real = load(None)
    for name, build in jobs:
        error = comparison = world = None
        try:
            world = judge(name, build, rule, report=report, rename=not args.mutation)
            if args.mutation and any(not exceptional for exceptional, _ in world.problems):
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


def regressions(args, names, witnesses=WITNESSES, resolve=world_of):
    """INTERFACE.md section 6, held: each named mutation is red on every one of its pinned
    worlds, and the rule as it is is green on each. Red (1) when a replacement does not
    apply exactly once, a mutation has no pinned world, a mutation is green on one of its
    pinned worlds, or the rule is red on one; 2 when a world or a mutant errors. Prints a
    line per mutation and, with --summary, appends the table as Markdown."""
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
        for witness in pinned if mutant else ():
            try:
                world, build = resolve(witness)
                if witness not in on_rule:
                    on_rule[witness] = judge(world, build, real, rename=False).problems
                if on_rule[witness]:
                    faults.append(f"the rule is red on {witness}: {on_rule[witness][0][1]}")
                elif not any(not exceptional for exceptional, _
                             in judge(world, build, mutant, rename=False).problems):
                    faults.append(f"green on {witness}")
            except Exception as exc:
                status = 2
                faults.append(f"error on {witness}: {type(exc).__name__}: {exc}")
        status = max(status, int(bool(faults)))
        rows.append((name, pinned, faults))
        print(f"- {name}: " + ("; ".join(faults) if faults else "red on " + ", ".join(
            map(str, pinned))), flush=True)
    held = sum(not faults for _, _, faults in rows)
    clean = sum(not problems for problems in on_rule.values())
    state = "Stopped on error" if status == 2 else "Complete"
    head = (f"{state}. {len(rows)} mutations: {held} red on every pinned world, "
            f"{len(rows) - held} not. {len(on_rule)} distinct pinned worlds judged, the rule "
            f"green on {clean}.")
    timing = f"Run time {time.monotonic() - started:.0f} s."
    print("", head, timing, sep="\n", flush=True)
    if args.summary:
        digest = hashlib.sha256(RULE.read_bytes()).hexdigest()
        lines = [f"### Property suite: mutations / regressions @ {digest[:12]}", "", head, "",
                 "| Mutation | Pinned worlds | Verdict |", "|---|---|---|"]
        lines.extend(f"| `{name}` | {', '.join(map(str, pinned)) or 'none'} | "
                     + ("; ".join(faults).replace("|", "\\|") if faults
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
