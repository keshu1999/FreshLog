"""Adapter: OpenHands chat-format trajectory (list of messages with tool_calls) -> step events.

Each tool call is one step. Tools: str_replace_editor (same semantics as SWE-agent's),
execute_bash (shell), think/finish/task_tracker (no environment effect).
"""
import json
import re

from .common import norm_path, ntokens, parse_view, shell_info
from .parse_sweagent import SEARCH, SHELL_READ, _sre_status

CWD = "/workspace/repo"  # norm_path strips any /workspace/<repo>/ prefix


def _text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(c.get("text", "") for c in content if isinstance(c, dict))
    return ""


def parse(path: str, mask=None):
    with open(path) as fh:
        msgs = json.load(fh)
    results = {m.get("tool_call_id"): _text(m.get("content")) for m in msgs if m.get("role") == "tool"}
    events, known = [], set()
    i = 0
    for m in msgs:
        if m.get("role") != "assistant":
            continue
        for tc in m.get("tool_calls") or []:
            fn = (tc.get("function") or {}).get("name", "")
            raw = (tc.get("function") or {}).get("arguments") or "{}"
            obs = results.get(tc.get("id"), "")
            ev = {"step": i, "action": "", "obs": obs, "obs_tokens": ntokens(obs), "kind": "other",
                  "cmd": fn, "file": None, "view": None, "edit": None, "shell": None,
                  "history": False, "parse_error": None}
            try:
                args = json.loads(raw) if isinstance(raw, str) else raw
            except ValueError as e:
                args, ev["parse_error"] = {}, f"bad arguments json: {e}"
            if fn == "str_replace_editor":
                sub = args.get("command", "")
                f = norm_path(args.get("path", ""), CWD) if args.get("path") else None
                ev["cmd"], ev["file"] = "sre_" + sub, f
                ev["action"] = f"str_replace_editor {sub} {args.get('path', '')}"
                if sub == "view":
                    ev["kind"] = "read"
                elif sub in ("str_replace", "insert", "create", "undo_edit"):
                    ev["kind"] = "edit"
                    ev["edit"] = {"op": {"str_replace": "replace", "undo_edit": "undo"}.get(sub, sub),
                                  "search": args.get("old_str") if sub == "str_replace" else None,
                                  "replace": args.get("new_str", args.get("file_text", "")) or "",
                                  "line": args.get("insert_line"), "status": _sre_status(obs)}
                    if sub == "str_replace":
                        ev["action"] += f" --old_str {args.get('old_str', '')!r} --new_str {args.get('new_str', '')!r}"
                    ev["history"] = sub == "undo_edit"
                else:
                    ev["parse_error"] = f"unknown str_replace_editor subcommand {sub}"
            elif fn in ("execute_bash", "bash"):
                cmd = args.get("command", "")
                ev["action"] = cmd
                m2 = re.match(r"^\s*cd\s+(\S+)\s*&&\s*(.*)$", cmd, re.S)
                cd, body = (m2.group(1), m2.group(2)) if m2 else (None, cmd)
                first = body.split()[0] if body.split() else ""
                sh = shell_info(body, known, cd or CWD)
                ev["shell"], ev["history"] = sh, sh["history"]
                ev["kind"] = "search" if first in SEARCH else "shell"
                if SHELL_READ.match(body) and not sh["write_kinds"]:
                    ev["kind"] = "read"
            elif fn == "finish":
                ev["kind"], ev["action"] = "submit", "finish"
            elif fn in ("think", "task_tracker"):
                ev["kind"], ev["action"] = "think", fn
            else:
                ev["action"] = f"{fn} {raw[:200]}"
                ev["parse_error"] = f"unknown tool {fn}"
            v = None if (ev["edit"] and ev["edit"]["status"] != "ok") else parse_view(obs, CWD)
            if v:
                ev["view"] = v
                known.add(v["file"])
                ev["file"] = ev["file"] or v["file"]
            if ev["file"]:
                known.add(ev["file"])
            events.append(ev)
            i += 1
    return events, {"processor": None, "n_steps": i, "exit_status": None, "submission": None}
