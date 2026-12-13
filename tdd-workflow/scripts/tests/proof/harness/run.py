"""Run local histories against the rule and print what the oracle finds.

It writes no file in the tree: every world lives in its own directory under /tmp."""

import argparse
import hashlib
import importlib.util
import os
import sys
import tempfile
import time
import traceback
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True

from cases import CASES
from world import World

HERE = Path(__file__).resolve().parent
# Small replay selection from the first two runs and the new histories. The
# full generator and oracle are shared by all runs, including these replays.
MUTATIONS = {
    "tree-binds": (0,),
    "tracking-ref-base": (5,),
    "merge-in-clone": (2,),
    "integration-in-chain": (6,),
    "rule3-no-base": (3,),
    "withdraw-by-ancestry": (7,),
    "withdraw-by-description": (4,),
    "chain-by-pointer": (0,),
    "adjacent-without-continuing": (1,),
    "receipt-believed-anywhere": (23, 62, 101, 140, 179, 218, 257, 296),
    "withdraw-needs-receipt": (303,),
    "withdraw-own-receipts": (304, 315, 326, 337, 348, 359, 370, 380),
    "withdraw-reads-back-once": (307, 318, 329, 340, 351, 362, 373, 379),
    "publish-newest-only": (377, 378),
}
COMMAND = "~/.endoxia-ops/heavy-slot.sh --line light python3 harness/run.py"
# Counts of shapes and honest refusals are by distinct world, even when a world publishes
# several heads. Exceptional reds need a direct push or merge on main and cannot witness a
# mutation. Exit 1 signals an ordinary red, exit 2 a harness error; a run whose only reds
# are exceptional exits 0.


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
    parser.add_argument("--case", choices=CASES, help="run this fixed case alone")
    parser.add_argument("--mutation", choices=(*MUTATIONS, "all"),
                        help="run one mutation, or repeat the selection for all mutations")
    parser.add_argument("--regressions", action="store_true",
                        help="run only the recorded seed witnesses for each selected mutation")
    parser.add_argument("--mode", choices=["1"], default="1")
    parser.add_argument("--stand-in", action="store_true", help="use the tree-binds stand-in")
    parser.add_argument("--target", choices=["reference", "verify-state"], default="reference",
                        help="rule implementation to test (default: reference)")
    args = parser.parse_args()
    if args.stand_in and args.mutation:
        parser.error("the stand-in already implements tree-binds")
    if args.target == "verify-state" and (args.stand_in or args.mutation):
        parser.error("--target verify-state tests the real script without mutations")
    if args.regressions and (not args.mutation or args.case or args.seeds):
        parser.error("--regressions takes --mutation NAME or all and selects its own seeds")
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
    return args


def counts(values):
    return ", ".join(f"{key}={value}" for key, value in sorted(values.items())) or "none"


class Report:
    def __init__(self, args, digest):
        label = "stand-in" if args.stand_in else (
            "verify-state" if args.target == "verify-state" else args.mutation or "reference"
        )
        self.option = " --stand-in" if args.stand_in else (
            " --target verify-state" if args.target == "verify-state" else ""
        )
        if args.mutation:
            self.option = " --mutation " + args.mutation
        self.title = label + " / " + ("regressions" if args.regressions
                                       else args.case or args.seeds or "fixed cases")
        # Keep runs distinct if the rule changes during development.
        self.title += " @ " + digest[:12]
        selection = f" --case {args.case}" if args.case else (
            f" --seeds {args.seeds}" if args.seeds else "")
        if args.regressions:
            selection = " --regressions"
        self.command = COMMAND + self.option + selection
        self.stats = {"Seeds": Counter(), "Cases": Counter()}
        self.shapes = Counter()
        self.cases = {}
        self.failures = []
        self.refusals = []
        self.kinds = {"Seeds": Counter(), "Cases": Counter()}
        self.first = {}
        self.witnesses = {"Seeds": [], "Cases": []}
        self.mutation = args.mutation
        self.errors = 0
        # The cut-off class: per command, how many worlds were cut at each request.
        self.cuts = {"publish": Counter(), "withdraw": Counter()}
        self.cut_worlds = Counter()
        self.started = time.monotonic()

    def add(self, name, world, error, comparison):
        fixed = isinstance(name, str)
        label = "Cases" if fixed else "Seeds"
        stats = self.stats[label]
        stats["run"] += 1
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
            listed = ", ".join(f"{method}#{n}" + (" (unrecorded, lost)" if method == "post_status"
                                                  else "")
                               for method, n in requests) or "none"
            lines.append(f"Cut-off {command}: {len(requests)} distinct requests cut, "
                         f"{sum(cuts.values())} cuts in {self.cut_worlds[command]} worlds: "
                         f"{listed}.")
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


def exercise(name, build, rule, mutation, reader_shift=0, cut=None):
    with tempfile.TemporaryDirectory(prefix="review-world-", dir="/tmp") as root:
        # Keep host-level attributes and configuration out of every baseline world.
        os.environ.update(HOME=root, XDG_CONFIG_HOME=str(Path(root) / ".config"))
        seed = name if isinstance(name, int) else 0
        world = World(Path(root), seed, rule, mutation, reader_shift=reader_shift, cut=cut)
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


def judge(name, build, rule, mutation, *, rename, report=None):
    """One world, its renamed replay, and, for the cut-off class, every cut of it."""
    world = exercise(name, build, rule, mutation)
    if rename:
        renamed = exercise(name, build, rule, mutation, reader_shift=1)
        if renamed.outcomes != world.outcomes:
            changed = next(f"{a} became {b}" for a, b in zip(world.outcomes, renamed.outcomes)
                           if a != b) if len(world.outcomes) == len(renamed.outcomes) else (
                f"{len(world.outcomes)} answers became {len(renamed.outcomes)}")
            world.red("renaming readers changed covers/publish/withdraw outcomes: " + changed)
    for cut in world.trace or ():
        method, occurrence, mode = cut
        label = f"cut at {method}#{occurrence}" + ("" if mode == "unanswered" else f" ({mode})")
        other = exercise(name, build, rule, mutation, cut=cut)
        common = next((i for i, (a, b) in enumerate(zip(world.events, other.events)) if a != b),
                      min(len(world.events), len(other.events)))
        trail = " | then " + " → ".join(other.events[common:]) if other.events[common:] else ""
        for exceptional, why in other.problems:
            world.problems.append((exceptional, f"{label}: {why}{trail}"))
        if world.compare:
            for found in differences(world.final, other.final):
                world.red(f"{label}: {found}{trail}")
        if report:
            report.cuts[world.subject][cut] += 1
    if world.trace and report:
        report.cut_worlds[world.subject] += 1
    return world


def run(args, jobs, rule, digest):
    report = Report(args, digest)
    for name, build in jobs:
        error = comparison = world = None
        try:
            world = judge(name, build, rule, args.mutation, report=report,
                          rename=not args.mutation and not args.stand_in)
            if args.mutation and any(not exceptional for exceptional, _ in world.problems):
                # Only a green run of the identical history can witness a mutation.
                baseline = judge(name, build, rule, None, rename=False)
                comparison = "red" if baseline.problems else "green"
        except Exception as exc:
            # Keep the two implementations separate even on an unsupported mutation.
            # A full traceback would copy lines of the reference into this report.
            frames = [f"{Path(frame.f_code.co_filename).name}:{line} in {frame.f_code.co_name}"
                      for frame, line in traceback.walk_tb(exc.__traceback__)
                      if Path(frame.f_code.co_filename).parent.resolve() == HERE]
            error = "\n".join([*frames, f"{type(exc).__name__}: {exc}"])
        report.add(name, world, error, comparison)
        if world is None:
            break
        # Show progress without streaming a line per passing seed.
        if report.stats["Seeds"]["run"] and report.stats["Seeds"]["run"] % 25 == 0:
            print("Seeds", counts(report.stats["Seeds"]), flush=True)
    report.save("Stopped on error" if report.errors else "Complete")
    return 2 if report.errors else int(bool(report.first))


def main():
    args = arguments()
    isolate()
    if args.stand_in:
        import standin as rule
        digest = hashlib.sha256(Path(rule.__file__).read_bytes()).hexdigest()
    elif args.target == "verify-state":
        scripts_dir = HERE.parents[2]
        script_path = scripts_dir / "verify-state.py"
        spec = importlib.util.spec_from_file_location("verify_state_real", script_path)
        rule = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rule)
        h = hashlib.sha256(script_path.read_bytes())
        verdict_path = scripts_dir / "verify_verdict.py"
        if verdict_path.is_file():
            h.update(verdict_path.read_bytes())
        digest = h.hexdigest()
    else:
        sys.path.insert(0, str(HERE.parent / "reference"))
        import reference as rule
        digest = hashlib.sha256(Path(rule.__file__).read_bytes()).hexdigest()
    jobs = [(name, CASES[name]) for name in ([args.case] if args.case else CASES)]
    if args.regressions or args.selections:
        from generator import generate
    if not args.case and args.selections:
        jobs.extend((n, generate) for group in args.selections for n in group)
    status = 0
    for mutation in MUTATIONS if args.mutation == "all" else [args.mutation]:
        args.mutation = mutation
        if args.regressions:
            jobs = [(n, generate) for n in MUTATIONS[mutation]]
        status = max(status, run(args, jobs, rule, digest))
        if status == 2:
            break
    return status


if __name__ == "__main__":
    sys.exit(main())
