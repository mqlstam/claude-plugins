"""Tests whose result no operating system can change: the macOS unit job skips them.

A test that drives git, the file system, processes or the clock can answer differently per
system, and runs on every runner. A test that proves the rule's judgement over many
histories, once git has answered, proves the same on every system: Linux runs it, and the
macOS job, which sets `TDD_WORKFLOW_SYSTEM_ONLY=1`, keeps one test of each kind of git
use it makes (as `cases.SYSTEM` does for the harness's fixed cases). A new test runs on
both until someone marks it, with the reason the system cannot change its result.
"""
import os
import unittest


def logic_only(reason: str):
    """Skip the decorated test class or method where `TDD_WORKFLOW_SYSTEM_ONLY=1`; `reason`
    says why no system can change its result."""
    if not reason.strip():
        raise ValueError("logic_only needs the reason the system cannot change the result")
    return unittest.skipIf(os.environ.get("TDD_WORKFLOW_SYSTEM_ONLY") == "1", f"logic only: {reason}")
