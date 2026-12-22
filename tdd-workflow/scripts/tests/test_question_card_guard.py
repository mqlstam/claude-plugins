"""Tests for question-card-guard.py. Run: python3 -I -m unittest discover -s scripts/tests

Each case builds a small T3 state database: the two tables the guard reads, with the
indexes T3 0.1.0 declares for them (read from statev2.sqlite on 2026-12-22). The guard
then runs as Claude Code starts it: a child process, the event on stdin.
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), "question-card-guard.py")

SCHEMA = """
CREATE TABLE orchestration_v2_projection_threads (
  thread_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, title TEXT NOT NULL,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, archived_at TEXT, deleted_at TEXT,
  payload_json TEXT NOT NULL);
CREATE INDEX orchestration_v2_projection_threads_root_thread_idx
  ON orchestration_v2_projection_threads(
    CASE WHEN json_valid(payload_json) THEN json_extract(payload_json, '$.lineage.rootThreadId') END);
CREATE TABLE orchestration_v2_projection_messages (
  message_id TEXT PRIMARY KEY, thread_id TEXT NOT NULL, run_id TEXT, node_id TEXT,
  role TEXT NOT NULL, streaming INTEGER NOT NULL, created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL, payload_json TEXT NOT NULL);
CREATE INDEX orchestration_v2_projection_messages_latest_user_idx
  ON orchestration_v2_projection_messages(thread_id, updated_at DESC, message_id DESC)
  WHERE role = 'user';
"""


class World:
    def __init__(self):
        self.home = tempfile.mkdtemp(prefix="question-card-guard-")
        os.makedirs(os.path.join(self.home, "userdata"))
        self.db = os.path.join(self.home, "userdata", "statev2.sqlite")
        self.conn = sqlite3.connect(self.db)
        self.conn.executescript(SCHEMA)
        self.clock = 0

    def close(self):
        self.conn.close()
        shutil.rmtree(self.home, ignore_errors=True)

    def thread(self, thread_id, parent=None, root=None, created_by="user", relation="subagent", source="web"):
        payload = {
            "createdBy": created_by,
            "creationSource": source,
            "lineage": {
                "parentThreadId": parent,
                "relationshipToParent": relation if parent else None,
                "rootThreadId": root or thread_id,
            },
        }
        self.conn.execute(
            "INSERT INTO orchestration_v2_projection_threads VALUES (?, 'p', 't', '', '', NULL, NULL, ?)",
            (thread_id, json.dumps(payload)),
        )
        self.conn.commit()

    def message(self, thread_id, text, created_by, **extra):
        self.clock += 1
        at = f"2026-12-22T08:{self.clock:02d}:00Z"
        payload = {"createdBy": created_by, "role": "user", "text": text, **extra}
        self.conn.execute(
            "INSERT INTO orchestration_v2_projection_messages VALUES (?, ?, NULL, NULL, 'user', 0, ?, ?, ?)",
            (f"m{self.clock}", thread_id, at, at, json.dumps(payload)),
        )
        self.conn.commit()

    def ask(self, thread_id, tool="AskUserQuestion", home=None):
        env = {k: v for k, v in os.environ.items() if not k.startswith("T3CODE")}
        env["T3CODE_HOME"] = home or self.home
        if thread_id is not None:
            env["T3CODE_THREAD_ID"] = thread_id
        out = subprocess.run(
            [sys.executable, SCRIPT],
            input=json.dumps({"tool_name": tool, "tool_input": {"questions": []}}),
            capture_output=True, text=True, env=env, check=True,
        ).stdout
        if out.strip() == "":
            return None
        decision = json.loads(out)["hookSpecificOutput"]
        self.assertDeny(decision)
        return decision["permissionDecisionReason"]

    @staticmethod
    def assertDeny(decision):
        assert decision["hookEventName"] == "PreToolUse"
        assert decision["permissionDecision"] == "deny"


class QuestionCardGuardTest(unittest.TestCase):
    def setUp(self):
        self.w = World()
        self.addCleanup(self.w.close)

    def test_outside_t3_the_card_passes(self):
        self.assertIsNone(self.w.ask(None))

    def test_an_ordinary_thread_of_his_own_lets_the_card_through(self):
        self.w.thread("mine")
        self.w.message("mine", "bouw dit", "user")
        self.assertIsNone(self.w.ask("mine"))

    def test_a_child_thread_is_refused_and_told_the_command(self):
        self.w.thread("parent")
        self.w.thread("child", parent="parent", root="parent")
        reason = self.w.ask("child")
        self.assertIn("pnpm owner:dm", reason)
        self.assertIn("started by another thread", reason)

    def test_a_thread_another_thread_or_a_scheduled_task_created_is_a_child(self):
        self.w.thread("launched", created_by="agent")
        self.assertIn("pnpm owner:dm", self.w.ask("launched"))

    def test_a_thread_with_children_is_refused(self):
        self.w.thread("orchestrator")
        self.w.thread("lane", parent="orchestrator", root="orchestrator")
        self.w.message("orchestrator", "draai het plan", "user")
        self.assertIn("steers other threads", self.w.ask("orchestrator"))

    def test_a_fork_he_made_is_his_own_thread_and_so_is_its_source(self):
        self.w.thread("mine")
        self.w.thread("fork", parent="mine", root="mine", relation="fork")
        self.assertIsNone(self.w.ask("fork"))
        self.assertIsNone(self.w.ask("mine"))
        # A lane the fork started carries the source's root: the fork steers, the source does not.
        self.w.thread("lane", parent="fork", root="mine", created_by="agent")
        self.assertIn("steers other threads", self.w.ask("fork"))
        self.assertIsNone(self.w.ask("mine"))

    def test_a_native_subagent_does_not_make_his_thread_one_that_steers(self):
        self.w.thread("mine")
        self.w.thread("explore", parent="mine", root="mine", created_by="agent", source="provider")
        self.assertIsNone(self.w.ask("mine"))

    def test_what_he_types_about_being_asked_is_read_with_its_negation(self):
        self.w.thread("orchestrator")
        self.w.thread("lane", parent="orchestrator", root="orchestrator")
        for text, passes in [
            ("vraag me wat je wilt weten", True),
            ("stel me een paar vragen", True),
            ("niet gokken, vraag het me", True),
            ("ask me if you are not sure", True),
            ("don't ask me, just decide", False),
            ("Do not ask me again", False),
            ("vraag mij niets meer", False),
            ("geen vragenkaart meer", False),
            ("stop using AskUserQuestion", False),
            ("ik vraag me af of dit klopt", False),
            ("ik vraag me ook af of dit klopt", False),
            ("stel me geen vragen", False),
            ("stel me niet steeds vragen", False),
            ("vraag me dit niet meer", False),
            ("vraag me daar niet meer over, beslis zelf", False),
            ("vraag me verder niets", False),
            ("vraag me als je het niet weet", True),
            ("als je twijfelt vraag het mij", True),
            ("leg het me voor met een vragenkaart", True),
            ("use AskUserQuestion", True),
            ("waarom krijg ik een vragenkaart", False),
            ("gebruik owner:dm in plaats van een vragenkaart", False),
            ("use owner:dm instead of a question card", False),
            ("hou op met vragenkaarten", False),
            ("avoid question cards", False),
            ("de vragenkaart hield alles op", False),
            ("you shouldn't ask me", False),
            ("you won't ask me again", False),
            ("I can't answer a question card now", False),
            ("vraag me nergens om", False),
        ]:
            with self.subTest(text):
                self.w.message("orchestrator", text, "user")
                self.assertEqual(self.w.ask("orchestrator") is None, passes)

    def test_his_own_last_message_asking_to_be_asked_lets_the_card_through_even_with_children(self):
        self.w.thread("orchestrator")
        self.w.thread("lane", parent="orchestrator", root="orchestrator")
        self.w.message("orchestrator", "Ask user before you pick the plan", "user")
        self.assertIsNone(self.w.ask("orchestrator"))
        self.w.message("orchestrator", "stel me vragen als je twijfelt", "user")
        self.assertIsNone(self.w.ask("orchestrator"))

    def test_only_his_own_typed_message_counts_not_a_thread_a_slack_delivery_or_a_schedule(self):
        self.w.thread("orchestrator")
        self.w.thread("lane", parent="orchestrator", root="orchestrator")
        self.w.message("orchestrator", "ga door", "user")
        # After his last word: another thread (the Slack bridge's router is one) and a
        # scheduled task, both asking to be asked. Neither is him.
        self.w.message("orchestrator", "ask user which one", "agent", creationSource="mcp")
        self.w.message("orchestrator", "vraag het mij", "agent", scheduledTaskId="s1")
        self.assertIn("steers other threads", self.w.ask("orchestrator"))

    def test_his_later_message_that_does_not_ask_ends_the_permission(self):
        self.w.thread("orchestrator")
        self.w.thread("lane", parent="orchestrator", root="orchestrator")
        self.w.message("orchestrator", "ask me first", "user")
        self.w.message("orchestrator", "ok, ga verder", "user")
        self.assertIsNotNone(self.w.ask("orchestrator"))

    def test_an_unreadable_or_missing_database_or_an_unknown_thread_lets_the_card_through(self):
        self.assertIsNone(self.w.ask("not-in-the-database"))
        self.assertIsNone(self.w.ask("anything", home=os.path.join(self.w.home, "nowhere")))
        with open(self.w.db, "wb") as broken:
            broken.write(b"not a database")
        self.assertIsNone(self.w.ask("anything"))

    def test_another_tool_is_not_looked_at(self):
        self.w.thread("parent")
        self.w.thread("child", parent="parent", root="parent")
        self.assertIsNone(self.w.ask("child", tool="Bash"))


if __name__ == "__main__":
    unittest.main()
