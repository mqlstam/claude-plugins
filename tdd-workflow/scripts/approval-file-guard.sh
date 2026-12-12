#!/usr/bin/env bash
# PreToolUse(Write|Edit|MultiEdit|NotebookEdit): the owner's standing-approval file
# (~/.config/claude-tdd-workflow/release-approval.json, read by
# release-approval-gate.py) is his alone; no agent creates, edits or removes it
# (CLAUDE.md, "The owner's"). A Bash write of it is refused by bash-shape-guard.py,
# rule 5; this covers the file tools, which no Bash hook sees.
#
# One bash with no child process, because it runs on every file edit: the payload's
# own "file_path" (or "notebook_path") field is matched in the JSON text. A path in
# the file's CONTENT is escaped there (\"file_path\"), so it does not match.
IFS= read -r -d "" input
re='"(file_path|notebook_path)"[[:space:]]*:[[:space:]]*"[^"]*claude-tdd-workflow/release-approval\.json"'
if [[ $input =~ $re ]]; then
  printf '%s\n' '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"Refused before running: ~/.config/claude-tdd-workflow/release-approval.json is the owner'"'"'s alone: no agent creates, edits or removes it. Read it if you need to, and ask the owner for a change. Nothing ran."}}'
fi
exit 0
