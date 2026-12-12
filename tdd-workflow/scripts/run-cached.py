#!/usr/bin/env python3
"""Run one of this folder's hook scripts from its cached bytecode: `python3
run-cached.py <script>.py [args]` behaves as `python3 <script>.py [args]`.

Python compiles the script it is started with on every start and caches only what
it imports. A PreToolUse hook starts once per tool call, so compiling there is paid
on every Bash call: release-approval-gate.py (3,300 lines) took 21.5 ms of its 42 ms
to compile, measured 2026-12-12 on endoxia-worker-1. Loaded through the import
machinery instead, the compiled code is kept in __pycache__ beside the script and
read back while the script is unchanged. Where __pycache__ cannot be written, the
script is compiled as before.
"""
import importlib.machinery
import os
import sys
import types

path = os.path.join(os.path.dirname(os.path.abspath(__file__)), sys.argv[1])
sys.argv = [path] + sys.argv[2:]
sys.path[0] = os.path.dirname(path)  # as `python3 <script>` sets it
module = types.ModuleType("__main__")
module.__file__ = path
sys.modules["__main__"] = module
exec(importlib.machinery.SourceFileLoader("__main__", path).get_code("__main__"), module.__dict__)
