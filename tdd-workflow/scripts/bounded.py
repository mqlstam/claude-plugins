"""One way to run a subprocess with a deadline (agent-github-token.py's `run` and its
openssl).

The child stays in the caller's process group and session, so whatever controls the
caller controls it too: a terminal's Ctrl-C and its `/dev/tty` (git's SSH passphrase
prompt), and a Bash tool that ends the whole group when it cancels a command. At the
bound this process ends the child's own tree instead: every process descended from it,
read from /proc on Linux (always there, where `ps` may not be) and from `ps` elsewhere,
before any is signalled (a killed parent hands its children to init, out
of reach), frozen, then killed. SIGTERM first when a grace is given, SIGKILL after it. A
bound that passed answers 124, as timeout(1) does, with the reason on stderr and
`timed_out` set, so a caller reports it like any failure and tells it apart from an
exit 124. A descendant that left the tree on purpose (a daemon that forked twice) is
not followed. A killed prompt (ssh's passphrase, openssl's) cannot put the terminal
back, so the terminal settings read before the start are restored at the bound.

On Linux the kernel also kills the child when this process dies of anything, SIGKILL
included, without its group (PR_SET_PDEATHSIG; a child whose parent died before that
was set ends itself before exec). macOS has no such signal: there a signal sent to this
process alone, rather than its group, leaves the child running to its own end.

`run` captures: `subprocess.run(timeout=...)` reads its pipes to EOF, and a process the
child started that keeps them open holds that read for ever. So the child writes to
temporary files, never to a pipe. `run_secret` is the one exception: what it carries (a
token, a signature) must not touch a file, so its child talks through pipes, and it is only
for a command that starts nothing outliving it. `run_attached` passes the caller's own
stdin, stdout and stderr through instead, for a command whose input and output are the
caller's (`gh pr edit --body-file -`, git's progress).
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

try:
    import termios
except ImportError:  # not a POSIX terminal: nothing to restore
    termios = None

TIMED_OUT = 124

# How long to wait for the killed child itself to be reaped: SIGKILL is not ignorable,
# so this is only the kernel's own delay.
REAP_S = 5

# One `ps` of the process table: milliseconds; a bound so a broken one cannot hold the
# kill it serves.
PS_TIMEOUT_S = 10

# Reads of the tree at the bound, at most: far beyond any command's depth (see
# _signal_tree), and each read is milliseconds.
FREEZE_PASSES = 16

_PR_SET_PDEATHSIG = 1


def _tie_to(parent: int) -> None:
    """In the child, before exec: on Linux, death with its parent."""
    if sys.platform.startswith("linux"):
        with contextlib.suppress(OSError, AttributeError):
            ctypes.CDLL(None, use_errno=True).prctl(_PR_SET_PDEATHSIG, signal.SIGKILL)
        if os.getppid() != parent:  # the parent died before the death signal was set
            os._exit(TIMED_OUT)


def _parents() -> dict[int, int] | None:
    """pid -> parent pid for every process, or None when the table cannot be read."""
    if os.path.isdir("/proc/self"):
        table: dict[int, int] = {}
        for name in os.listdir("/proc"):
            if name.isdigit():
                try:
                    with open(f"/proc/{name}/stat", encoding="utf-8", errors="replace") as fh:
                        # The command name is in parentheses and may hold spaces: split after it.
                        table[int(name)] = int(fh.read().rsplit(")", 1)[1].split()[1])
                except (OSError, ValueError, IndexError):
                    continue  # it ended while being read
        return table
    try:
        # By its path first: a PATH without it must not cost the tree (macOS has /bin/ps).
        ps = "/bin/ps" if os.access("/bin/ps", os.X_OK) else "ps"
        out = subprocess.run([ps, "-A", "-o", "pid=", "-o", "ppid="], capture_output=True, text=True,
                             timeout=PS_TIMEOUT_S, stdin=subprocess.DEVNULL).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    pairs = (line.split() for line in out.splitlines())
    return {int(p[0]): int(p[1]) for p in pairs if len(p) == 2 and p[0].isdigit() and p[1].isdigit()}


def _tree(root: int) -> list[int]:
    """`root` and every process descended from it, from one read of the process table;
    just `root` when the table cannot be read."""
    table = _parents()
    if table is None:
        return [root]
    children: dict[int, list[int]] = {}
    for pid, ppid in table.items():
        children.setdefault(ppid, []).append(pid)
    found, todo = [], [root]
    while todo:
        pid = todo.pop()
        if pid not in found:
            found.append(pid)
            todo.extend(children.get(pid, []))
    return found


@contextlib.contextmanager
def _terminal_kept():
    """Yields `restore()`, which puts the controlling terminal's settings back as they
    were on entry; a no-op without a terminal."""
    saved = None
    if termios is not None:
        with contextlib.suppress(OSError):
            fd = os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY)
            try:
                saved = (fd, termios.tcgetattr(fd))
            except termios.error:
                os.close(fd)

    def restore() -> None:
        # Only from the terminal's foreground group: a background job that sets it is
        # stopped by SIGTTOU until someone brings it forward.
        if saved is not None:
            with contextlib.suppress(termios.error, OSError):
                if os.tcgetpgrp(saved[0]) == os.getpgrp():
                    termios.tcsetattr(saved[0], termios.TCSANOW, saved[1])

    try:
        yield restore
    finally:
        if saved is not None:
            os.close(saved[0])


def _signal_tree(child: subprocess.Popen, sig: int) -> None:
    """Freeze the child's tree, reading it again for what was born meanwhile, then signal
    every process in it (a frozen one is let go on to receive a signal it can handle)."""
    frozen: list[int] = []
    seen: set[int] = set()  # read once, frozen or not (one that cannot be signalled is not retried)
    # A frozen process forks no more, but one born between a read and its freeze is
    # still running and may fork in turn: read again until a pass freezes nothing new.
    # Each pass freezes at least one generation, and a command's tree (git, its ssh, a
    # hook and what it runs) is a few deep; FREEZE_PASSES ends a tree that forks faster
    # than it is read, after which what was frozen is killed and the rest is not.
    for _ in range(FREEZE_PASSES):
        new = [pid for pid in _tree(child.pid) if pid not in seen]
        seen.update(new)
        for pid in new:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.kill(pid, signal.SIGSTOP)
                frozen.append(pid)
        if not new:
            break
    for pid in frozen:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.kill(pid, sig)
            if sig != signal.SIGKILL:
                os.kill(pid, signal.SIGCONT)


def _wait(child: subprocess.Popen, timeout: float, grace: float | None, restore) -> bool:
    """Wait for the child up to the bound; past it, end its tree and put the terminal
    back. True when it timed out."""
    try:
        child.wait(timeout=timeout)
        return False
    except subprocess.TimeoutExpired:
        if grace:
            _signal_tree(child, signal.SIGTERM)
            with contextlib.suppress(subprocess.TimeoutExpired):
                child.wait(timeout=grace)
        _signal_tree(child, signal.SIGKILL)
        with contextlib.suppress(subprocess.TimeoutExpired):
            child.wait(timeout=REAP_S)
        restore()
        return True


def _spawn(argv: list[str], **kwargs) -> subprocess.Popen:
    parent = os.getpid()
    return subprocess.Popen(argv, preexec_fn=lambda: _tie_to(parent), **kwargs)


def _note(argv: list[str], timeout: float) -> str:
    return f"\n`{shlex.join(str(a) for a in argv[:3])}` did not finish within {timeout:g} s; it was stopped\n"


def run(argv: list[str], timeout: float, cwd=None, env=None, input: bytes | str | None = None,
        text: bool = True, grace: float | None = None) -> subprocess.CompletedProcess:
    """`argv` ended with its tree at `timeout` seconds, its output captured."""
    with tempfile.TemporaryFile() as out_file, tempfile.TemporaryFile() as err_file, \
            tempfile.TemporaryFile() as in_file:
        if input is not None:
            in_file.write(input.encode() if isinstance(input, str) else input)
            in_file.seek(0)
        with _terminal_kept() as restore:
            try:
                child = _spawn(argv, cwd=cwd, env=env, stdin=in_file if input is not None else subprocess.DEVNULL,
                               stdout=out_file, stderr=err_file)
            except OSError as error:
                message = f"{argv[0]} could not start: {error}"
                failed = subprocess.CompletedProcess(argv, 127, "" if text else b"",
                                                     message if text else message.encode())
                failed.timed_out = False
                return failed
            timed_out = _wait(child, timeout, grace, restore)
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


def run_secret(argv: list[str], timeout: float, env=None, input: bytes | None = None) -> subprocess.CompletedProcess:
    """`argv` ended with its tree at `timeout` seconds, its stdin, stdout and stderr through
    pipes only, never a file: for what must not be written anywhere (a token, a signature).
    Only for a command that starts no process outliving it (`gh auth token`, `openssl`): a
    pipe held open by one would hold the read, so past the bound the pipes are given up."""
    with _terminal_kept() as restore:
        try:
            child = _spawn(argv, env=env, stdin=subprocess.PIPE if input is not None else subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as error:
            failed = subprocess.CompletedProcess(argv, 127, b"", f"{argv[0]} could not start: {error}".encode())
            failed.timed_out = False
            return failed
        try:
            out, err = child.communicate(input=input, timeout=timeout)
            timed_out = False
        except subprocess.TimeoutExpired:
            _signal_tree(child, signal.SIGKILL)
            try:
                out, err = child.communicate(timeout=REAP_S)
            except subprocess.TimeoutExpired:  # a process that left the tree holds the pipes
                for pipe in (child.stdin, child.stdout, child.stderr):
                    if pipe is not None:
                        pipe.close()
                with contextlib.suppress(subprocess.TimeoutExpired):
                    child.wait(timeout=REAP_S)
                out, err = b"", b""
            restore()
            timed_out = True
            err += _note(argv, timeout).encode()
    done = subprocess.CompletedProcess(argv, TIMED_OUT if timed_out else child.returncode, out, err)
    done.timed_out = timed_out
    return done


def run_attached(argv: list[str], timeout: float, env=None, grace: float | None = None) -> int:
    """`argv` with this process's stdin, stdout and stderr, ended with its tree at
    `timeout` seconds; its exit status, or 124 with the reason on stderr."""
    with _terminal_kept() as restore:
        try:
            child = _spawn(argv, env=env)
        except OSError as error:
            print(f"{argv[0]} could not start: {error}", file=sys.stderr)
            return 127
        if _wait(child, timeout, grace, restore):
            print(_note(argv, timeout).strip("\n"), file=sys.stderr, flush=True)
            return TIMED_OUT
        return child.returncode
