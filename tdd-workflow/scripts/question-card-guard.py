#!/usr/bin/env python3
"""PreToolUse hook on AskUserQuestion: a question card never holds up work.

The owner on 2026-12-22: a question to him must never block other work, because he loses
progress when he does not react. A question card stops the thread until he answers it.
That is acceptable in a thread he works in himself, where he answers within minutes. It
is not acceptable in a thread that steers other threads or is steered by one. There a
question goes through `pnpm owner:dm` (Endoxia docs/runbooks/owner-dm.md): it states its
default and whether it can be undone, goes on one list, and his answer reaches the thread
by itself.

The card is refused, with the command to use instead, in a T3 thread that:
- is a child: it has a parent thread, or another thread or a scheduled task created it;
- has children: another thread names it as its parent.

Two rows of T3's are neither. A fork the owner made himself is his own thread, and does not
make its source one that steers. A native subagent (`creationSource` `provider`) lives inside
its caller's turn; T3 only keeps a row for it.

It is let through:
- outside T3 (no `T3CODE_THREAD_ID`);
- in an ordinary thread of his own;
- when his own last message in the thread asks to be asked, even in a thread with
  children. Only a message he typed counts. In T3's database his messages carry
  `createdBy` `user`. Those sent by other threads (the Slack bridge included) or by
  scheduled tasks carry `agent`;
- when T3's database cannot be read within READ_BOUND_S. A guard that cannot see does
  not block the owner.

Source: the owner, 2026-12-22 (Endoxia slice 2003, design part 4).
Case: one thread asked on 19 December whether to repair a production fault and stood still for almost
  three days, until another agent found it.
Lifted by: the owner's own last message in the thread asking to be asked.
Lapses: when a question card in T3 no longer stops the turn that asks it.

T3's database is read read-only, only through its indexes: it is tens of GB on the Mac.
"""
import json
import os
import re
import sqlite3
import sys
import time

# The bound on the whole read. An indexed lookup of one thread answers in milliseconds;
# a second means the database is locked or the disk is starved. The card then passes.
READ_BOUND_S = 1.0

# How many of the thread's newest user-role messages are read to find his last one. They
# come newest first through T3's own partial index. 200 is many turns of messages from
# other threads; past that his last word is old.
USER_MESSAGES_READ = 200

# His own words asking to be asked, in English and Dutch: what he types when he wants
# the card ("ask user", "ask me", "vraag het mij", "stel me een paar vragen", "met een
# vragenkaart"). The card's name alone is no request: he also uses it to complain about one.
ASKS_TO_BE_ASKED = re.compile(
    r"\bask\s*(?:the\s+)?(?:user|me)\b"
    r"|\bvraag\s+(?:het\s+)?(?:aan\s+)?(?:mij|me)\b"
    r"|\bstel\s+(?:me|mij)\s+(?:\w+\s+){0,3}vra(?:ag|gen)\b"
    r"|\b(?:met|gebruik|stuur|with|use|send)\s+(?:een\s+|de\s+|an?\s+|the\s+)?(?:vragenkaart|question\s*card|askuserquestion)\b",
    re.IGNORECASE,
)
# A clause that forbids it instead ("don't ask me", "stel me geen vragen", "vraag me dit niet
# meer"), or only wonders ("ik vraag me ook af"). A condition after the request is a clause of
# its own: "vraag me als je het niet weet" asks. What stays unclear is refused.
FORBIDS = re.compile(
    r"(?:n['’]t|\bdont|\bcannot)\b|\b(?:not|never|no|nothing|stop|without|niet|niets|niks|geen|nooit|nergens|zonder)\b"
    r"|\bvraag\s+(?:me|mij)\b.*\baf\b",
    re.IGNORECASE,
)
CLAUSES = re.compile(r"[.,;:!?\n]|\b(?=(?:if|when|before|unless|als|wanneer|voordat|tenzij)\b)", re.IGNORECASE)


def asks_to_be_asked(text):
    return any(ASKS_TO_BE_ASKED.search(c) and not FORBIDS.search(c) for c in CLAUSES.split(text))


REFUSAL = (
    "No question card here: this thread {why}, so a card would hold up the work until the "
    "owner answers. Ask him with `pnpm owner:dm` instead: a question states its default and "
    "whether it can be undone (docs/runbooks/owner-dm.md). If it can be undone, take the "
    "default now and go on. If it cannot, only the step it names waits; do everything else, "
    "then end your turn, and his answer reaches this thread."
)


def t3_db(env):
    home = env.get("T3CODE_HOME") or os.path.join(os.path.expanduser("~"), ".t3")
    return os.path.join(home, "userdata", "statev2.sqlite")


def read_facts(db, thread_id, bound_s=READ_BOUND_S):
    """`{child, has_children, owner_asks}` for the thread, or None when unread in time."""
    if not os.path.exists(db):
        return None
    deadline = time.monotonic() + bound_s
    try:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=bound_s)
    except sqlite3.Error:
        return None
    try:
        # Abort any statement that runs past the bound (checked every 1000 VM steps).
        conn.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 1000)
        conn.execute("PRAGMA query_only = ON")
        row = conn.execute(
            "SELECT json_extract(payload_json, '$.lineage.parentThreadId'),"
            " json_extract(payload_json, '$.lineage.relationshipToParent'),"
            " json_extract(payload_json, '$.lineage.rootThreadId'),"
            " json_extract(payload_json, '$.createdBy')"
            " FROM orchestration_v2_projection_threads WHERE thread_id = ?",
            (thread_id,),
        ).fetchone()
        if row is None:
            return None
        parent, relationship, root, created_by = row
        own_fork = relationship == "fork" and created_by == "user"
        child = created_by == "agent" or (parent is not None and not own_fork)
        # Found through T3's index on the root: a child carries its parent's root, which for
        # a fork is the root of the thread it was forked from. A child is refused whatever it has.
        has_children = False
        if not child:
            has_children = (
                conn.execute(
                    "SELECT 1 FROM orchestration_v2_projection_threads"
                    " WHERE (CASE WHEN json_valid(payload_json)"
                    " THEN json_extract(payload_json, '$.lineage.rootThreadId') END) = ?"
                    " AND json_extract(payload_json, '$.lineage.parentThreadId') = ?"
                    " AND json_extract(payload_json, '$.creationSource') IS NOT 'provider'"
                    " AND NOT (json_extract(payload_json, '$.lineage.relationshipToParent') IS 'fork'"
                    " AND json_extract(payload_json, '$.createdBy') IS 'user') LIMIT 1",
                    (root or thread_id, thread_id),
                ).fetchone()
                is not None
            )
        owner_asks = False
        for (payload,) in conn.execute(
            "SELECT payload_json FROM orchestration_v2_projection_messages"
            " WHERE thread_id = ? AND role = 'user'"
            " ORDER BY updated_at DESC, message_id DESC LIMIT ?",
            (thread_id, USER_MESSAGES_READ),
        ):
            message = json.loads(payload)
            if message.get("createdBy") == "user":
                owner_asks = asks_to_be_asked(message.get("text") or "")
                break
        return {"child": child, "has_children": has_children, "owner_asks": owner_asks}
    except (sqlite3.Error, ValueError):
        return None
    finally:
        conn.close()


def decide(env, db=None):
    """None to let the card through, or the refusal's reason."""
    thread_id = (env.get("T3CODE_THREAD_ID") or "").strip()
    if not thread_id:
        return None
    facts = read_facts(db or t3_db(env), thread_id)
    if facts is None or facts["owner_asks"]:
        return None
    if facts["child"]:
        return REFUSAL.format(why="was started by another thread or a scheduled task")
    if facts["has_children"]:
        return REFUSAL.format(why="steers other threads")
    return None


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    if event.get("tool_name") != "AskUserQuestion":
        return 0
    reason = decide(os.environ)
    if reason is not None:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
