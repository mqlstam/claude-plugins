"""One way to run a subprocess with a deadline (agent-github-token.py's `run` and its
openssl).

The child runs in a session of its own, so it and whatever it starts (a hook, ssh, a
credential helper) form one process group, killed whole at the bound: SIGTERM first
when a grace is given, SIGKILL after it. A bound that passed answers 124, as
timeout(1) does, with the reason on stderr and `timed_out` set, so a caller reports it
like any failure and tells it apart from an exit 124.

A group of its own also leaves the group the caller's shell kills, so the child is
tied to this process instead: SIGTERM, SIGINT or SIGHUP here kills the child's group
first and then goes on to the caller's own handling of it (Python's KeyboardInterrupt
for SIGINT, the default action otherwise). One that arrives before the child is known
is kept and acted on the moment it is: Python runs signal handlers on the main thread
between its own steps, so the handler and the code that records the child never
interleave. Outside the main thread no handler can be installed and the child is tied
only by the kernel (below). On Linux the child is killed
by the kernel when this process dies of anything, SIGKILL included
(PR_SET_PDEATHSIG; a child whose parent died before that was set ends itself before
exec). macOS has no such signal: there a SIGKILL of this process alone leaves the
child running to its own end.

`run` captures: `subprocess.run(timeout=...)` reads its pipes to EOF, and a process the
child started that keeps them open holds that read for ever. So the child writes to
temporary files, never to a pipe. `run_attached` passes the caller's own stdin, stdout
and stderr through instead, for a command whose input and output are the caller's
(`gh pr edit --body-file -`, git's progress).
"""
from __future__ import annotations

import contextlib
import ctypes
import os
import shlex
import signal
import subprocess
import sys
import tempfile
import threading

TIMED_OUT = 124

# How long to wait for the killed child itself to be reaped: SIGKILL is not ignorable,
# so this is only the kernel's own delay.
REAP_S = 5

_FORWARDED = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)
_PR_SET_PDEATHSIG = 1


def _own_session(parent: int) -> None:
    """In the child, before exec: a session of its own, and on Linux death with its parent."""
    os.setsid()
    if sys.platform.startswith("linux"):
        with contextlib.suppress(OSError, AttributeError):
            ctypes.CDLL(None, use_errno=True).prctl(_PR_SET_PDEATHSIG, signal.SIGKILL)
        if os.getppid() != parent:  # the parent died before the death signal was set
            os._exit(TIMED_OUT)


def _kill(child: subprocess.Popen, sig: int) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(child.pid, sig)


@contextlib.contextmanager
def _tied():
    """While installed, SIGTERM, SIGINT and SIGHUP end the child's group, then reach the
    handler that was there before. Yields `started(child)`, which records the child and
    acts on a signal that came before it."""
    box: dict = {"child": None, "pending": []}
    previous: dict = {}

    def pass_on(signum, frame):
        before = previous.get(signum, signal.SIG_DFL)
        if callable(before):
            before(signum, frame)
        elif before == signal.SIG_DFL:
            signal.signal(signum, signal.SIG_DFL)
            os.kill(os.getpid(), signum)
        # SIG_IGN: the caller ignores it, and so does this process.

    def end(signum, frame):
        if box["child"] is None:
            box["pending"].append((signum, frame))
            return
        _kill(box["child"], signal.SIGKILL)
        pass_on(signum, frame)

    if threading.current_thread() is threading.main_thread():
        for sig in _FORWARDED:
            previous[sig] = signal.signal(sig, end)

    def started(child: subprocess.Popen | None) -> None:
        box["child"] = child
        for signum, frame in box["pending"]:
            if child is not None:
                _kill(child, signal.SIGKILL)
            pass_on(signum, frame)
        box["pending"].clear()

    try:
        yield started
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def _spawn(argv: list[str], started, **kwargs) -> subprocess.Popen:
    parent = os.getpid()
    try:
        child = subprocess.Popen(argv, preexec_fn=lambda: _own_session(parent), **kwargs)
    except OSError:
        started(None)
        raise
    started(child)
    return child


def _wait(child: subprocess.Popen, timeout: float, grace: float | None) -> bool:
    """Wait for the child up to the bound; past it, end its group. True when it timed out."""
    try:
        child.wait(timeout=timeout)
        return False
    except subprocess.TimeoutExpired:
        if grace:
            _kill(child, signal.SIGTERM)
            with contextlib.suppress(subprocess.TimeoutExpired):
                child.wait(timeout=grace)
        _kill(child, signal.SIGKILL)
        with contextlib.suppress(subprocess.TimeoutExpired):
            child.wait(timeout=REAP_S)
        return True


def _note(argv: list[str], timeout: float) -> str:
    return f"\n`{shlex.join(str(a) for a in argv[:3])}` did not finish within {timeout:g} s; it was stopped\n"


def run(argv: list[str], timeout: float, cwd=None, env=None, input: bytes | str | None = None,
        text: bool = True, grace: float | None = None) -> subprocess.CompletedProcess:
    """`argv` in its own process group, ended at `timeout` seconds, its output captured."""
    with tempfile.TemporaryFile() as out_file, tempfile.TemporaryFile() as err_file, \
            tempfile.TemporaryFile() as in_file:
        if input is not None:
            in_file.write(input.encode() if isinstance(input, str) else input)
            in_file.seek(0)
        with _tied() as started:
            try:
                child = _spawn(argv, started, cwd=cwd, env=env,
                               stdin=in_file if input is not None else subprocess.DEVNULL,
                               stdout=out_file, stderr=err_file)
            except OSError as error:
                message = f"{argv[0]} could not start: {error}"
                failed = subprocess.CompletedProcess(argv, 127, "" if text else b"",
                                                     message if text else message.encode())
                failed.timed_out = False
                return failed
            timed_out = _wait(child, timeout, grace)
        out_file.seek(0)
        err_file.seek(0)
        out, err = out_file.read(), err_file.read()
        if timed_out:
            err += _note(argv, timeout).encode()
        if text:
            out, err = out.decode(errors="replace"), err.decode(errors="replace")
        done = subprocess.CompletedProcess(argv, TIMED_OUT if timed_out else child.returncode, out, err)
        done.timed_out = timed_out
        return done


def run_attached(argv: list[str], timeout: float, env=None, grace: float | None = None) -> int:
    """`argv` with this process's stdin, stdout and stderr, in its own process group,
    ended at `timeout` seconds; its exit status, or 124 with the reason on stderr."""
    with _tied() as started:
        try:
            child = _spawn(argv, started, env=env)
        except OSError as error:
            print(f"{argv[0]} could not start: {error}", file=sys.stderr)
            return 127
        if _wait(child, timeout, grace):
            print(_note(argv, timeout).strip("\n"), file=sys.stderr, flush=True)
            return TIMED_OUT
        return child.returncode
