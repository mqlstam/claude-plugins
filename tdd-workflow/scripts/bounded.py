"""One way to run a subprocess with a deadline (agent-github-token.py's `run` and its
openssl).

`subprocess.run(timeout=...)` kills only the process it started and then reads its
pipes to EOF: a hook, ssh, a credential helper or a test runner that child started
(in a session of its own, even) keeps them open, and the read never ends. So the child
writes to temporary files, never to a pipe, and runs in its own process group, which
is killed whole at the bound: SIGTERM first when a grace is given (a check runner
passes it on and writes its verdict), SIGKILL after it. Only the child itself is
waited for; whatever it left behind holds a file, not this process. A bound that
passed answers 124, as timeout(1) does, with the reason on stderr and `timed_out` set,
so a caller reports it like any failure and tells it apart from an exit 124.
"""
from __future__ import annotations

import contextlib
import os
import shlex
import signal
import subprocess
import tempfile

TIMED_OUT = 124

# How long to wait for the killed child itself to be reaped: SIGKILL is not ignorable,
# so this is only the kernel's own delay.
REAP_S = 5


def _kill(child: subprocess.Popen, sig: int) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(child.pid, sig)


def _read(handle, text: bool):
    handle.seek(0)
    data = handle.read()
    return data.decode(errors="replace") if text else data


def run(argv: list[str], timeout: float, cwd=None, env=None, input: bytes | str | None = None,
        text: bool = True, stdout=None, grace: float | None = None) -> subprocess.CompletedProcess:
    """`argv` in its own process group, ended at `timeout` seconds. Output is captured
    unless `stdout` is a file, which then takes stdout and stderr both."""
    with tempfile.TemporaryFile() as out_file, tempfile.TemporaryFile() as err_file, \
            tempfile.TemporaryFile() as in_file:
        if input is not None:
            in_file.write(input.encode() if isinstance(input, str) else input)
            in_file.seek(0)
        try:
            child = subprocess.Popen(argv, cwd=cwd, env=env, start_new_session=True,
                                     stdin=in_file if input is not None else subprocess.DEVNULL,
                                     stdout=stdout if stdout is not None else out_file,
                                     stderr=subprocess.STDOUT if stdout is not None else err_file)
        except OSError as error:
            message = f"{argv[0]} could not start: {error}"
            failed = subprocess.CompletedProcess(argv, 127, "" if text else b"", message if text else message.encode())
            failed.timed_out = False
            return failed
        timed_out = False
        try:
            child.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            if grace:
                _kill(child, signal.SIGTERM)
                try:
                    child.wait(timeout=grace)
                except subprocess.TimeoutExpired:
                    pass
            _kill(child, signal.SIGKILL)
            with contextlib.suppress(subprocess.TimeoutExpired):
                child.wait(timeout=REAP_S)
        out, err = _read(out_file, text), _read(err_file, text)
        if timed_out:
            note = f"\n`{shlex.join(str(a) for a in argv[:3])}` did not finish within {timeout:g} s; it was stopped"
            err += note if text else note.encode()
        done = subprocess.CompletedProcess(argv, TIMED_OUT if timed_out else child.returncode, out, err)
        done.timed_out = timed_out
        return done
