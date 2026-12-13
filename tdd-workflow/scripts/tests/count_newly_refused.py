"""The cost of a change to the standing-refusal reader, counted on real Bash calls: the
calls a candidate reader refuses that the released one lets through.

    python3 count_newly_refused.py <candidate scripts dir> <released standing_refusals.py> \
        <transcript roots, joined by os.pathsep> <since, ISO time> <out json>

Prints the counts per form; writes each newly refused call (command, cwd, reason) to
<out json>, to be read by hand. The command text stays on the machine that counts.
Not a test: a measurement a reader change reports in its pull request.
"""
import importlib.util
import json
import os
import sys
from collections import Counter

new_dir, old_file, root, since, out_path = sys.argv[1:6]
sys.path.insert(0, new_dir)
import standing_refusals as new  # noqa: E402

spec = importlib.util.spec_from_file_location("sr_old", old_file)
old = importlib.util.module_from_spec(spec)
spec.loader.exec_module(old)

GUARDED = frozenset({"endoxiabv/endoxia", "mqlstam/endoxia"})
new_r, old_r = new.Resolver(GUARDED), old.Resolver(GUARDED)

seen = set()
calls = 0
files = 0
newly = []
crashes = Counter()
for dirpath, _dirs, names in (w for r in root.split(os.pathsep) for w in os.walk(os.path.expanduser(r))):
    for name in names:
        if not name.endswith(".jsonl"):
            continue
        files += 1
        try:
            fh = open(os.path.join(dirpath, name), errors="replace")
        except OSError:
            continue
        with fh:
            for line in fh:
                if '"Bash"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if entry.get("type") != "assistant" or (entry.get("timestamp") or "") < since:
                    continue
                for block in (entry.get("message") or {}).get("content") or []:
                    if not isinstance(block, dict) or block.get("type") != "tool_use" or block.get("name") != "Bash":
                        continue
                    command = (block.get("input") or {}).get("command")
                    key = block.get("id") or (command, entry.get("timestamp"))
                    if not command or key in seen:
                        continue
                    seen.add(key)
                    calls += 1
                    cwd = entry.get("cwd")
                    try:
                        after = new.refusal(command, cwd, new_r)
                    except Exception as error:  # noqa: BLE001
                        crashes[type(error).__name__] += 1
                        continue
                    if not after:
                        continue
                    try:
                        before = old.refusal(command, cwd, old_r)
                    except Exception:  # noqa: BLE001
                        before = None
                    if before:
                        continue
                    newly.append({"command": command, "cwd": cwd, "why": after, "ts": entry.get("timestamp")})

forms = Counter()
for n in newly:
    why = n["why"]
    forms[why[why.find("(") + 1:why.find(")")] if "cannot read" in why else why[:60]] += 1
print(f"files {files}, distinct Bash calls since {since}: {calls}")
print(f"refused by the candidate, not by the released reader: {len(newly)}")
for form, count in forms.most_common():
    print(f"  {count:5d}  {form}")
print(f"reader crashes (new): {dict(crashes)}")
with open(out_path, "w") as f:
    json.dump(newly, f, indent=1)
