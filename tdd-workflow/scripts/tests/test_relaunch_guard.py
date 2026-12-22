"""relaunch-guard.py against rows a real T3 wrote (fixtures/relaunch_guard_rows.sql), through the
command hooks.json registers. Each case is one way the guard could stop work or let work be done twice."""
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[2]
ROWS = Path(__file__).parent / "fixtures" / "relaunch_guard_rows.sql"
P = "orchestration_v2_projection_"
COMMAND = next(
    group["hooks"][0]["command"]
    for group in json.loads((PLUGIN / "hooks/hooks.json").read_text())["hooks"]["PreToolUse"]
    if group["matcher"] == "mcp__t3-code__delegate_task"
)


class RelaunchGuard(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home)
        (self.home / "userdata").mkdir()
        self.settings(True)
        self.file = self.home / "userdata/statev2.sqlite"
        self.db = sqlite3.connect(self.file, isolation_level=None)
        self.addCleanup(self.db.close)
        self.db.executescript(ROWS.read_text())
        (self.keep, self.parent), (self.settled, self.settled_parent) = (
            self.db.execute(
                f"SELECT thread_id, json_extract(payload_json, '$.lineage.parentThreadId') "
                f"FROM {P}threads WHERE title LIKE ?", (f"LAB-CHILD-{name}%",)
            ).fetchone() for name in ("KEEP", "SETTLE")
        )

    def settings(self, resume):
        (self.home / "userdata/settings.json").write_text(json.dumps({"autoResumeLimitedThreads": resume}))

    def before_the_resume(self):
        """The KEEP child as T3 showed it while its parent started the replacement."""
        self.db.execute(f"DELETE FROM {P}runs WHERE thread_id = ? AND ordinal = 2", (self.keep,))
        self.thread("$.settledOverride", None)
        self.thread("$.limitRecovery.autoResume", 1)

    def thread(self, path, value):
        self.db.execute(f"UPDATE {P}threads SET payload_json = json_set(payload_json, ?, ?) "
                        "WHERE thread_id = ?", (path, value, self.keep))

    def call(self, thread, task="Do it", stdin=None):
        env = {k: v for k, v in os.environ.items() if k != "T3CODE_THREAD_ID"}
        env.update(CLAUDE_PLUGIN_ROOT=str(PLUGIN), T3CODE_HOME=str(self.home))
        if thread:
            env["T3CODE_THREAD_ID"] = thread
        run = subprocess.run(["bash", "-c", COMMAND], input=stdin or json.dumps({"tool_input": {"task": task}}),
                             capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        if not run.stdout:
            return None
        out = json.loads(run.stdout)["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        return out["permissionDecisionReason"]

    def test_a_child_t3_will_resume_is_named_and_the_two_ways_on_work(self):
        self.before_the_resume()
        reason = self.call(self.parent)
        for part in (self.keep, "LAB-CHILD-KEEP8642-first", "2026-12-22T19:45:17.536Z", "settle"):
            self.assertIn(part, reason)
        line = reason.splitlines()[-1]
        self.assertIsNone(self.call(self.parent, f"Other work.\n{line}\nMore."))
        self.assertIsNotNone(self.call(self.parent, "Not a replacement for: another-thread"))
        self.thread("$.settledOverride", "settled")
        self.assertIsNone(self.call(self.parent))

    def test_a_child_not_armed_yet_is_refused_only_where_t3_will_arm_it(self):
        self.before_the_resume()
        self.thread("$.limitRecovery", None)
        reset = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() + 3600))
        self.db.execute(f"UPDATE {P}turn_items SET payload_json = "
                        "json_set(payload_json, '$.failure.resetAt', ?) WHERE thread_id = ?", (reset, self.keep))
        self.assertIsNotNone(self.call(self.parent))
        self.settings(False)
        self.assertIsNone(self.call(self.parent))

    def test_children_t3_will_not_resume_pass(self):
        self.assertIsNone(self.call(self.settled_parent), "settled before the relaunch")
        self.thread("$.settledOverride", None)
        self.assertIsNone(self.call(self.parent), "already continued")
        self.before_the_resume()
        self.thread("$.limitRecovery.autoResume", 0)
        self.assertIsNone(self.call(self.parent), "resume switched off")
        self.before_the_resume()
        self.db.execute(f"UPDATE {P}turn_items SET payload_json = json_set(payload_json, "
                        "'$.failure.class', 'provider_error') WHERE thread_id = ?", (self.keep,))
        self.assertIsNone(self.call(self.parent), "failed otherwise")

    def test_what_it_cannot_read_passes(self):
        self.before_the_resume()
        self.assertIsNone(self.call(None), "outside T3")
        self.assertIsNone(self.call(self.parent, stdin="not json"))
        self.db.execute("BEGIN EXCLUSIVE")
        self.assertIsNone(self.call(self.parent), "locked")
        self.db.execute("ROLLBACK")
        self.db.execute(f"DROP TABLE {P}runtime_requests")
        self.assertIsNone(self.call(self.parent), "another shape")
        self.db.close()
        self.file.write_bytes(b"not a database" * 100)
        self.assertIsNone(self.call(self.parent), "damaged")
        self.file.unlink()
        self.assertIsNone(self.call(self.parent), "missing")
        self.assertFalse(self.file.exists(), "it must not make a database")

    def test_a_read_that_does_not_end_passes_within_its_deadline(self):
        self.before_the_resume()
        self.db.execute(f"ALTER TABLE {P}turn_items RENAME TO items")
        self.db.execute(f"CREATE VIEW {P}turn_items AS WITH RECURSIVE n(x) AS "
                        "(SELECT 1 UNION ALL SELECT x + 1 FROM n) SELECT items.* FROM items, n")
        self.assertIsNone(self.call(self.parent))


if __name__ == "__main__":
    unittest.main()
