#!/usr/bin/env python3
"""PreToolUse on T3 Code's delegate_task: refuses new work while T3 will still resume a failed child.

When a delegated child fails on an outage or limit with a reset time, T3 tells the parent "failed" at
once and resumes the child by itself after that time. Work relaunched in between gets done twice. T3
drops its resume when the child is settled, so the parent settles it, or says that this is other work.

Source: own measurement of 2026-12-22 (slice 2003).
Case: with a real T3 0.1.17 an unsettled child ran again 45 s after its replacement had finished; a
  settled one did not. In 19 of 57 real resumes other work had completed what looked like the same task.
Lifted by: the calling agent itself, by settling the child or with the LINE below in the task.
Lapses: when T3 itself drops the resume of a replaced child. Read again after four weeks of counting,
  on 2027-01-19.

It sees Claude agents only, and children in this machine's T3 only. Anything it does not expect, or
cannot read within DEADLINE, lets the call through: it must never be what stops work.
"""
import json
import os
import re
import sys
import time
from datetime import datetime

LINE = "Not a replacement for:"
# An ordinary read takes a few ms; past one second the parent would notice the wait.
DEADLINE = 1.0
# T3 no longer arms a limit whose reset passed longer ago than this (limitRecoveryCommand in 0.1.17).
ARM_WITHIN = 86400

# The children T3's own recovery sweep would still act on, by the rule and the partial index it uses
# itself: the latest run failed on a usage limit that resets after the failure, and the thread is not
# settled, archived, deleted or waiting for an answer.
CHILDREN = """
SELECT t.thread_id, t.title, r.run_id,
  json_extract(e.payload_json, '$.failure.resetAt') AS reset_at,
  json_extract(t.payload_json, '$.limitRecovery.runId') AS armed_run,
  json_extract(t.payload_json, '$.limitRecovery.resetAt') AS armed_reset,
  json_extract(t.payload_json, '$.limitRecovery.autoResume') AS armed
FROM (
  SELECT DISTINCT thread_id FROM orchestration_v2_projection_turn_items
  WHERE type = 'error' AND status = 'failed'
    AND CASE WHEN json_valid(payload_json) THEN
      json_extract(payload_json, '$.failure.class') = 'usage_limit'
      ELSE 0 END
) limited
CROSS JOIN orchestration_v2_projection_threads t ON t.thread_id = limited.thread_id
JOIN orchestration_v2_projection_runs r ON r.run_id = (
  SELECT run_id FROM orchestration_v2_projection_runs
  WHERE thread_id = t.thread_id AND status <> 'queued'
    AND NOT (status = 'cancelled' AND json_extract(payload_json, '$.startedAt') IS NULL)
  ORDER BY completed_at IS NULL DESC, completed_at DESC, ordinal DESC, run_id DESC LIMIT 1
)
JOIN orchestration_v2_projection_turn_items e ON e.turn_item_id = (
  SELECT turn_item_id FROM orchestration_v2_projection_turn_items
  WHERE thread_id = t.thread_id AND run_id = r.run_id AND type = 'error' AND status = 'failed'
    AND node_id IS json_extract(r.payload_json, '$.rootNodeId')
  ORDER BY updated_at DESC, ordinal DESC LIMIT 1
)
WHERE json_extract(t.payload_json, '$.lineage.parentThreadId') = ?
  AND json_extract(t.payload_json, '$.lineage.relationshipToParent') = 'subagent'
  AND t.archived_at IS NULL AND t.deleted_at IS NULL
  AND json_extract(t.payload_json, '$.settledOverride') IS NOT 'settled'
  AND r.status = 'failed' AND r.provider_instance_id = t.provider_instance_id
  AND json_extract(e.payload_json, '$.failure.class') = 'usage_limit'
  AND julianday(json_extract(e.payload_json, '$.failure.resetAt')) > julianday(r.completed_at)
  AND NOT EXISTS (
    SELECT 1 FROM orchestration_v2_projection_runtime_requests q
    WHERE q.thread_id = t.thread_id AND q.status = 'pending'
  )
"""


def will_resume(child, state, now):
    if child["armed_run"] == child["run_id"] and child["armed_reset"] == child["reset_at"]:
        return bool(child["armed"])
    # Not armed yet: T3's next sweep does it, a few seconds after the failure, where the setting is on.
    reset = datetime.fromisoformat(child["reset_at"].replace("Z", "+00:00")).timestamp()
    if now - reset > ARM_WITHIN:
        return False
    with open(os.path.join(state, "settings.json"), encoding="utf-8") as f:
        return json.load(f).get("autoResumeLimitedThreads") is True


def children_to_resume(thread, state):
    import sqlite3  # here, so that a Python without it lets the call through too

    db = sqlite3.connect(f"file:{state}/statev2.sqlite?mode=ro", uri=True, timeout=DEADLINE / 2)
    try:
        db.row_factory = sqlite3.Row
        end = time.monotonic() + DEADLINE
        db.set_progress_handler(lambda: time.monotonic() > end, 1000)
        return [c for c in db.execute(CHILDREN, (thread,)) if will_resume(c, state, time.time())]
    finally:
        db.close()


def refusal(children):
    named = "\n".join(
        f'- "{c["title"]}", thread {c["thread_id"]}, reset time {c["reset_at"]}' for c in children
    )
    lines = "\n".join(f"{LINE} {c['thread_id']}" for c in children)
    return (
        "T3 will resume this failed child by itself after its reset time, so relaunching its work now "
        f"gets it done twice:\n{named}\n"
        "If this task replaces it, settle it first (t3_thread_organize, action settle, that threadId): "
        "T3 then drops the resume. Then send this call again.\n"
        f"If this is other work, send this call again with this in the task:\n{lines}"
    )


def main():
    call = json.load(sys.stdin)
    thread = os.environ.get("T3CODE_THREAD_ID")
    if not thread:
        return
    state = os.path.join(os.environ.get("T3CODE_HOME") or os.path.expanduser("~/.t3"), "userdata")
    task = str(call.get("tool_input", {}).get("task", ""))
    other = set(re.findall(rf"^\s*{re.escape(LINE)}\s*(\S+)\s*$", task, re.M))
    children = [c for c in children_to_resume(thread, state) if c["thread_id"] not in other]
    if children:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": refusal(children),
        }}))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # noqa: BLE001 - see the header: it lets the call through, and says so
        print(f"relaunch-guard did not check this call: {error}", file=sys.stderr)
