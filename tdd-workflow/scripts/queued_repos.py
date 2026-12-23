"""The repositories whose default branch lands only through GitHub's merge queue.

GitHub's own answer is not enough to choose the direct route: on 2026-12-23 at 00:29Z the
organisation fell back to the free plan, the queue and the branch's protection went with it, and
"no queue" read as "merge directly", which would have landed work nothing had proven. So the
repositories that need one are declared (`queuedRepos` in release-approval-gate.json), and for
those a missing queue is a stop: in `verify-state.py publish`, in `merge-queue.py mode` and in the
release gate, which reads it again before a merge or a push to main.
"""
from __future__ import annotations

import functools
import json
import os

CONFIG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "release-approval-gate.json")


@functools.lru_cache(maxsize=1)
def _declared() -> frozenset[str] | None:
    try:
        with open(CONFIG) as f:
            return frozenset(str(r).lower() for r in json.load(f)["queuedRepos"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def requires_queue(slug: str | None) -> bool:
    """Whether `owner/name` lands only through a queue. One that cannot be told does."""
    declared = _declared()
    return declared is None or not slug or slug.lower() in declared


def gone(slug: str, branch: str) -> str:
    return (f"{slug} lands only through its merge queue, and GitHub names none on {branch} now: STOP. "
            f"Merge nothing and push nothing to {branch}, since nothing would prove the result, and report it. "
            "It ends when the queue is back, or when the owner takes the repository off `queuedRepos` "
            "in the plugin's release-approval-gate.json")
