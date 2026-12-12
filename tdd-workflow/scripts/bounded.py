"""One way to run a subprocess with a deadline (agent-github-token.py's `run` and its
openssl).

The child runs in a session of its own, so it and whatever it starts (a hook, ssh, a
credential helper) form one process group, killed whole at the bound: SIGTERM first
when a grace is given, SIGKILL after it. A bound that passed answers 124, as
timeout(1) does, with the reason on stderr and `timed_out` set, so a caller reports it
like any failure and tells it apart from an exit 124.

A group of its own also leaves the group the caller's shell kills, so the child is
tied to this process instead: SIGTERM, SIGINT or SIGHUP here kills the child's group
first, and on Linux the child is killed by the kernel when this process dies of
anything, SIGKILL included (PR_SET_PDEATHSIG). macOS has no such signal: there a
SIGKILL of this process alone leaves the child running to its own end.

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

TIMED_OUT = 124

# How long to wait for the killed child itself to be reaped: SIGKILL is not ignorable,
# so this is only the kernel's own delay.
REAP_S = 5

_FORWARDED = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)
_PR_SET_PDEATHSIG = 1


def _own_session() -> None:
    """In the child, before exec: a session of its own, and on Linux death with its parent."""
    os.setsid()
    if sys.platform.startswith("linux"):
        with contextlib.suppress(OSError, AttributeError):
            ctypes.CDLL(None, use_errno=True).prctl(_PR_SET_PDEATHSIG, signal.SIGKILL)


def _kill(child: subprocess.Popen, sig: int) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(child.pid, sig)


@contextlib.contextmanager
def _tied(child: subprocess.Popen):
    """While the child runs: a signal that ends this process ends the child's group first."""
    def end(signum, _frame):
        _kill(child, signal.SIGKILL)
        signal.signal(signum, signal.SIG_DFL)
        os.kill(os.getpid(), signum)

    previous = {}
    for sig in _FORWARDED:
        with contextlib.suppress(ValueError):  # not the main thread: nothing to install
            previous[sig] = signal.signal(sig, end)
    try:
        yield
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def _wait(child: subprocess.Popen, timeout: float, grace: float | None) -> bool:
    """Wait for the child up to the bound; past it, end its group. True when it timed out."""
    with _tied(child):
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
        try:
            child = subprocess.Popen(argv, cwd=cwd, env=env, preexec_fn=_own_session,
                                     stdin=in_file if input is not None else subprocess.DEVNULL,
                                     stdout=out_file, stderr=err_file)
        except OSError as error:
            message = f"{argv[0]} could not start: {error}"
            failed = subprocess.CompletedProcess(argv, 127, "" if text else b"", message if text else message.encode())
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
    try:
        child = subprocess.Popen(argv, env=env, preexec_fn=_own_session)
    except OSError as error:
        print(f"{argv[0]} could not start: {error}", file=sys.stderr)
        return 127
    if _wait(child, timeout, grace):
        print(_note(argv, timeout).strip("\n"), file=sys.stderr, flush=True)
        return TIMED_OUT
    return child.returncode
