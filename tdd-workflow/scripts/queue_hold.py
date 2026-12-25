#!/usr/bin/env python3
"""A hold on a repository's merge queue: who may queue a pull request now.

    python3 queue_hold.py show   --repo owner/name
    python3 queue_hold.py set    --repo owner/name --mode closed|holder --for 3h --reason "<why>"
                                 [--holder <thread id> --environment <id>] [--from <thread id>]
    python3 queue_hold.py extend --repo owner/name --for 2h [--from <thread id>]
    python3 queue_hold.py clear  --repo owner/name [--from <thread id>]

`closed`: nobody queues. `holder`: only the holder's thread does. The holder also receives the
pull requests of the lanes that may not queue. A first `set` names the calling T3 thread unless
told otherwise, and a later one keeps the holder. `extend` never brings the end nearer. Dequeuing is always free, and a hold leaves alone what is queued already.

`show` exits 0 when this thread may queue, 3 when it may not (its last line says what to do
instead), 2 when GitHub did not say. The other commands exit 0 when done, 1 when refused, 2 when
GitHub did not answer.

The hold is one JSON value in the repository variable MERGE_QUEUE_HOLD, which every machine reads.
No variable, or one past its `until`, is an open queue: a forgotten hold ends by itself. The
release gate reads it once before each merge (release-approval-gate.py).

Case: on 23 December at 22:25Z a lane's /ship put its pull request into a queue that another
thread had closed in words only.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from typing import Callable, NamedTuple

VARIABLE = "MERGE_QUEUE_HOLD"
PATH = os.path.abspath(__file__)
MODES = ("closed", "holder")
# A hold outlives a night's work and no more: past it, the holder extends it or it is forgotten.
MAX_HOURS = 24
# From here `show` says that the end is near: time for the holder to extend it (asked by the
# first holder, 6c52dafe).
WARN_MIN = 30
# The same bound as merge-queue.py's calls: `gh` reads take under a second.
CALL_TIMEOUT_S = 30

# (exit status, stdout) of `gh <args>`, None when it could not run or answer in time.
Gh = Callable[[list], "tuple[int, str] | None"]


class Hold(NamedTuple):
    mode: str
    thread: str
    environment: str
    reason: str
    until: float  # epoch seconds
    set_by: str

    def dump(self) -> str:
        return json.dumps({**self._asdict(), "until": stamp(self.until)})


class Unread(Exception):
    """The hold could not be read: the reason, without a retry line."""


class NoHold(Unread):
    """The variable is there and its value is no hold."""


def stamp(at: float) -> str:
    return datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(value: str) -> Hold:
    try:
        said = json.loads(value)
        until = datetime.strptime(said["until"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
        hold = Hold(said["mode"], said["thread"], said["environment"], said["reason"], until, said["set_by"])
    except (ValueError, KeyError, TypeError) as exc:
        raise NoHold(f"{VARIABLE} holds no hold that can be read ({type(exc).__name__}: {exc})") from None
    if hold.mode not in MODES or not all(isinstance(v, str) for v in hold[:4]) or not hold.thread:
        raise NoHold(f"{VARIABLE} holds no hold that can be read (mode {hold.mode!r}, thread {hold.thread!r})")
    return hold


def read(repo: str, gh: Gh) -> Hold | None:
    """The hold in the variable, also an expired one; None where there is none."""
    # The list, never the variable by name: for that one GitHub answers 404 both when it does
    # not exist (open) and when this login may not see it (unknown).
    out = gh(["api", "--paginate", f"repos/{repo}/actions/variables?per_page=30",
              "--jq", f'.variables[] | select(.name == "{VARIABLE}") | .value'])
    if out is None or out[0] != 0:
        raise Unread("GitHub did not give the repository's variables (no connection, no access, or its request "
                     "limit is spent)")
    return parse(out[1]) if out[1].strip() else None


def refusal(repo: str, thread: str | None, gh: Gh, now: float, pr: str | None = None,
            head: str | None = None) -> str | None:
    """Why `thread` may not queue in `repo` now, and what it does instead; None when it may."""
    try:
        hold = read(repo, gh)
    except NoHold as why:
        return (f"whether the merge queue of {repo} is held could not be read: {why}. Trying again changes nothing: "
                f"queue nothing and report it. The thread that holds the queue repairs it with `set` of {PATH}")
    except Unread as why:
        return (f"whether the merge queue of {repo} is held could not be read: {why}. Run the same command once more "
                "in a minute; if it is refused again, report it and queue nothing")
    if hold is None or hold.until <= now or (hold.mode == "holder" and thread == hold.thread):
        return None
    held = f"the merge queue of {repo} is held until {stamp(hold.until)}: {hold.reason.rstrip('. ')}"
    if thread == hold.thread:
        return (f"{held}. This thread holds it as `closed`, so nobody queues, itself included. To queue from here "
                f"alone: `set --mode holder` of {PATH}")
    who = "nobody queues" if hold.mode == "closed" else "only the holder queues"
    named = f"PR {pr or '<number>'} and its full READY head {head or '<SHA>'}"
    return (f"{held}. Now {who}. Send {named} to the holder with t3_thread_send (threadId `{hold.thread}`, "
            f"environmentId `{hold.environment}`) and end your turn: the holder lands it, and that hand-over is the "
            "end of your landing. Do not queue it by another route, and do not wait for it")


# --- the command ------------------------------------------------------------------

def _gh(args: list) -> tuple[int, str] | None:
    try:
        out = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=CALL_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode:
        print(out.stderr.strip(), file=sys.stderr)
    return out.returncode, out.stdout


def _this_environment() -> str:
    """The id of this machine's T3 environment, "" where there is none."""
    home = os.environ.get("T3CODE_HOME") or os.path.expanduser("~/.t3")
    try:
        with open(os.path.join(home, "userdata", "environment-id"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def _says(hold: Hold) -> str:
    return (f"hold={hold.mode} until={stamp(hold.until)} holder={hold.thread} environment={hold.environment} "
            f"set_by={hold.set_by} reason={hold.reason}")


def run(args: argparse.Namespace, gh: Gh = _gh, now: float | None = None) -> tuple[int, str]:
    now = time.time() if now is None else now
    me = (os.environ.get("T3CODE_THREAD_ID") or "").strip()
    if args.cmd == "show":
        # One read: what it shows is what it judges.
        try:
            hold = read(args.repo, gh)
        except Unread as why:
            again = "`set` replaces it" if isinstance(why, NoHold) else "Run it once more in a minute"
            return 2, f"hold=unread: {why}. {again}; until it answers, queue nothing"
        if hold is None or hold.until <= now:
            return 0, "hold=none: the queue is open" + (f" (an old hold ended {stamp(hold.until)})" if hold else "")
        why = refusal(args.repo, me, lambda _a: (0, hold.dump()), now)
        said, left = _says(hold), (hold.until - now) / 60
        if left <= WARN_MIN:
            said += f"\nends_in={left:.0f}min: then the queue is open to every thread; `extend` moves the end"
        return (3, f"{said}\nmay_queue=no: {why}") if why else (0, f"{said}\nmay_queue=yes")
    broken = False
    try:
        old = read(args.repo, gh)
    except NoHold as why:
        # A value no command wrote is replaced or removed here, or it would block for good.
        if args.cmd == "extend":
            return 2, f"nothing changed: {why}; `set` replaces it"
        old, broken = None, True
    except Unread as why:
        return 2, f"nothing changed: {why}"
    held = old if old and old.until > now else None
    if held and me not in (held.thread, held.set_by) and args.taken_from != held.thread:
        return 1, (f"nothing changed: this hold is not this thread's. {_says(held)}\nAsk its holder; to take it over, "
                   f"add `--from {held.thread}`")
    if args.cmd == "clear":
        out = gh(["variable", "delete", VARIABLE, "-R", args.repo]) if old or broken else (0, "")
        return (0, "hold=none: the queue is open") if out and out[0] == 0 else (2, "the hold was not cleared")
    until = now + args.hours * 3600
    if args.cmd == "extend":
        if not held:
            return 1, "nothing changed: there is no hold to extend; `set` makes one"
        new = held._replace(until=max(until, held.until))  # `set` is what shortens one
    else:
        if bool(args.holder) != bool(args.environment):
            return 1, "nothing changed: --holder and --environment go together"
        if args.holder:
            thread, environment = args.holder, args.environment
        elif held and not args.taken_from:  # another mode or end leaves the hold with its holder
            thread, environment = held.thread, held.environment
        else:
            thread, environment = me, _this_environment()
        if not thread or not environment:
            return 1, "nothing changed: this is no T3 thread; name the holder with --holder and --environment"
        new = Hold(args.mode, thread, environment, args.reason, until, me or thread)
    out = gh(["variable", "set", VARIABLE, "-R", args.repo, "--body", new.dump()])
    if not out or out[0] != 0:
        return 2, "the hold was not written"
    return 0, _says(new)


def _hours(text: str) -> float:
    m = re.fullmatch(r"(\d+)([mh])", text)
    hours = int(m[1]) / (60 if m[2] == "m" else 1) if m else 0
    if not 0 < hours <= MAX_HOURS:
        raise argparse.ArgumentTypeError(f"{text!r} is not a time such as 45m or 3h, at most {MAX_HOURS}h")
    return hours


def _repo(text: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", text):
        raise argparse.ArgumentTypeError(f"{text!r} is not owner/name")
    return text


def _line(text: str) -> str:
    if not text.strip():
        raise argparse.ArgumentTypeError("say why")
    return " ".join(text.split())


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="who may queue a pull request now")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("show", "set", "extend", "clear"):
        p = sub.add_parser(name)
        p.add_argument("--repo", required=True, type=_repo, help="owner/name")
        if name != "show":
            p.add_argument("--from", dest="taken_from", help="the thread id of the holder you take the hold from")
        if name in ("set", "extend"):
            p.add_argument("--for", dest="hours", required=True, type=_hours, help=f"from now: 45m, 3h; at most {MAX_HOURS}h")
        if name == "set":
            p.add_argument("--mode", required=True, choices=MODES)
            p.add_argument("--reason", required=True, type=_line)
            p.add_argument("--holder", help="thread id; default: this thread")
            p.add_argument("--environment", help="the holder's T3 environment id; default: this machine's")
    code, said = run(ap.parse_args(argv))
    print(said)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
