"""Print the raw steps of one trajectory, for checking examples by hand.

Usage:
  .venv/bin/python show_steps.py <dataset> <instance_id> <from_step> <to_step> [--full]
      actions and tool outputs for a range of steps
  .venv/bin/python show_steps.py <dataset> <instance_id> prompt <step> [--full]
      the prompt the model actually received at that step (SWE-agent saves it per step)

Steps are numbered from 0, the same as in stale.jsonl and the examples.
Long texts are cut to 40 lines unless --full is given.
"""
import json
import sys

from fstale.run import list_trajs


def cut(text, full):
    lines = text.splitlines()
    if not full and len(lines) > 40:
        lines = lines[:40] + [f"... ({len(text.splitlines()) - 40} more lines; use --full)"]
    return "\n".join(lines)


def text_of(msg):
    c = msg.get("content")
    return c if isinstance(c, str) else " ".join(x.get("text", "") for x in c or [])


ds, iid = sys.argv[1], sys.argv[2]
full = "--full" in sys.argv
path = dict(list_trajs(ds))[iid]
if not path.endswith(".traj"):
    raise SystemExit("OpenHands format: open the .json directly")
traj = json.load(open(path))["trajectory"]
print(f"file: {path}  ({len(traj)} steps)\n")

if sys.argv[3] == "prompt":
    t = int(sys.argv[4])
    msgs = traj[t].get("messages") or []
    print(f"prompt at step {t}: {len(msgs)} messages (the last tool message is the output of step {t - 1})\n")
    for i, m in enumerate(msgs):
        call = m.get("tool_calls")
        call = call[0]["function"]["arguments"] if call else ""
        body = text_of(m)
        print(f"--- message {i} [{m.get('role')}] {len(body)} chars {call[:200]}")
        print(cut(body, full) if full else body[:300])
else:
    lo, hi = int(sys.argv[3]), int(sys.argv[4])
    for i in range(lo, min(hi, len(traj) - 1) + 1):
        act, obs = traj[i].get("action") or "", traj[i].get("observation") or ""
        print(f"===== step {i} =====\nACTION:\n{act.rstrip()}\nOBSERVATION:\n{cut(obs, full)}\n")
