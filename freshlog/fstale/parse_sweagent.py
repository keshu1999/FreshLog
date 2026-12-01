"""Adapter: SWE-agent .traj -> list of normalized step events.

Covers both SWE-agent editors seen in public trajectories:
  * windowed tools (open/goto/scroll/edit <search> <replace>/insert/create/search_*), Complexity Trap runs
  * str_replace_editor (view/create/str_replace/insert/undo_edit), SWE-agent 1.x leaderboard runs
  * legacy line-range `edit N:M` (SWE-agent 0.x)
Anything else is a shell command.
"""
import json
import os
import re
import shlex

import yaml

from .common import norm_path, ntokens, parse_view, shell_info

WINDOW_READ = {"open", "goto", "scroll_up", "scroll_down"}
SEARCH = {"search_file", "search_dir", "find_file", "grep", "find", "ls", "rg"}
SHELL_READ = re.compile(r"^(cat|head|tail|nl|sed\s+-n)\b")


def load_processor(traj: dict, traj_path: str):
    """Return the first non-cache history processor config, or None (full history)."""
    cfg = None
    side = traj_path[: -len(".traj")] + ".config.yaml"
    if os.path.exists(side):
        with open(side) as fh:
            cfg = yaml.safe_load(fh)
    elif traj.get("replay_config"):
        rc = traj["replay_config"]
        cfg = json.loads(rc) if isinstance(rc, str) else rc
    if isinstance(cfg, str):  # some runs store the config as a JSON string inside YAML
        cfg = json.loads(cfg)
    if not cfg:
        return None
    procs = (cfg.get("agent") or {}).get("history_processors") or []
    for p in procs:
        if p.get("type") not in ("cache_control", "default", "tag_tool_call_observations"):
            return p
    return None


def _state(step):
    st = step.get("state") or {}
    if isinstance(st, str):
        try:
            st = json.loads(st)
        except ValueError:
            st = {}
    return st


def _windowed_edit_status(obs: str) -> str:
    head = obs[:400]
    if "Text replaced" in head or re.search(r"Replaced \d+ occurrences", head):
        return "ok"
    if "However, we found the following occurrences" in obs:
        return "not_in_window"   # text exists elsewhere in the file: a navigation problem, not staleness
    if "not found in displayed lines" in head or ("not applied" in head and "not found" in head):
        return "not_found"
    # a long search string pushes "not found" past `head`: the message is "...not applied...: Text '<search>' not found..."
    if head.lstrip().startswith("Your edit was not applied") and "not found in displayed lines (or anywhere in the file)" in obs:
        return "not_found"
    if "more than one occurrence" in head:
        return "multiple"
    if "syntax error" in head or "have NOT been applied" in obs:
        return "rejected"
    if "strings are the same" in head:
        return "noop"
    if head.lstrip().startswith("[File:"):
        return "ok"
    return "error"


def _sre_status(obs: str) -> str:
    if "did not appear verbatim" in obs:
        return "not_found"
    if "Multiple occurrences" in obs:
        return "multiple"
    if "No replacement was performed" in obs:
        return "error"
    if "has been edited" in obs or "created successfully" in obs or "undone successfully" in obs:
        return "ok"
    return "error"


def _msg_text(msg) -> str:
    c = (msg or {}).get("content")
    return c if isinstance(c, str) else " ".join(x.get("text", "") for x in c or [] if isinstance(x, dict))


def recorded_context(steps):
    """Visibility read from the history SWE-agent saved with each step (`messages`), instead of re-derived.

    Returns at(t) -> (obs_visible: set, act_visible: set) of step indices, or None when there is no usable
    recorded history for step t. How the recording works (checked against the Complexity Trap runs):
      * messages[i] is the processed history *after* step i, i.e. the prompt for the next query. It holds one
        (assistant action, tool output) pair per kept step, oldest first; summaries replace the oldest
        pairs and masking replaces outputs with "Old environment output: ...".
      * failed edit attempts (not found, syntax-rejected, multiple matches, no-op) are shown once as an
        error for the retry and then dropped from the history, so messages[i] does not end with step i.
    The prompt when choosing step t is therefore messages[p] for the last kept step p < t, plus the error
    outputs of the dropped attempts between p and t. Pairs are aligned to kept steps from the end and checked
    by exact action text; an output counts as visible only if the step's observation appears in it verbatim.
    """
    acts = [(s.get("action") or "").strip() for s in steps]
    pairs_at, kept, extra_at = [], [], []
    for i, s in enumerate(steps):
        msgs = s.get("messages") or []
        pairs, in_pair = [], set()
        for k, m in enumerate(msgs):
            if m.get("role") == "assistant" and "action" in m:
                nxt = msgs[k + 1] if k + 1 < len(msgs) and msgs[k + 1].get("role") in ("tool", "user") else None
                pairs.append(((m.get("action") or "").strip(), _msg_text(nxt)))
                in_pair |= {k, k + 1} if nxt is not None else {k}
        pairs_at.append(pairs)
        # prompt text that belongs to no step: the issue statement and LLM summaries ("Checkpoint for ...")
        extra_at.append("\n".join(_msg_text(m) for k, m in enumerate(msgs)
                                  if k not in in_pair and m.get("role") != "system"))
        # kept: the history grew by this step (an identical retry of the previous step leaves it unchanged)
        grew = i == 0 or len(msgs) != len(steps[i - 1].get("messages") or []) or \
            (pairs and pairs_at[i - 1] and pairs[-1] != pairs_at[i - 1][-1])
        if acts[i] and pairs and pairs[-1][0] == acts[i] and grew:
            kept.append(i)
    cache = {}

    def at(t):
        if t in cache:
            return cache[t]
        res = None
        prev = [i for i in kept if i < t]
        if prev and pairs_at[prev[-1]]:
            p = prev[-1]
            obs_vis, act_vis = set(), set()
            for (a, o), j in zip(reversed(pairs_at[p]), reversed(prev)):
                if a != acts[j]:
                    break   # misaligned: fall back to the config rule for this step
                act_vis.add(j)
                if (steps[j].get("observation") or "").strip()[:500] in o:
                    obs_vis.add(j)
            else:
                dropped = {j for j in range(p + 1, t) if acts[j]}   # retry errors are shown until the next kept step
                res = (obs_vis | dropped, act_vis | dropped)
        cache[t] = res
        return res

    def extra_text(t):
        """Issue text and summaries in the prompt at step t ('' when there is no recorded prompt)."""
        prev = [i for i in kept if i < t]
        return extra_at[prev[-1]] if prev else ""
    at.extra_text = extra_text
    return at


def _strip_cd(action: str):
    """'cd /testbed && python x.py' -> ('/testbed', 'python x.py')."""
    m = re.match(r"^\s*cd\s+(\S+)\s*&&\s*(.*)$", action, re.S)
    return (m.group(1), m.group(2)) if m else (None, action)


def parse(path: str, mask=None):
    with open(path) as fh:
        traj = json.load(fh)
    steps = traj.get("trajectory") or []
    proc = load_processor(traj, path)
    events, known = [], set()
    open_file = None
    cwd = "/testbed"
    for i, s in enumerate(steps):
        action = (s.get("action") or "").strip()
        obs = s.get("observation") or ""
        st = _state(s)
        # the action runs in the directory recorded after the previous step (agents do `cd sub` as its own command)
        wd = _state(steps[i - 1]).get("working_dir") if i else None
        if wd and wd != "n/a":
            cwd = wd
        ev = {"step": i, "action": action, "obs": obs, "obs_tokens": ntokens(obs),
              "kind": "other", "cmd": "", "file": None, "view": None, "edit": None,
              "shell": None, "history": False, "parse_error": None}
        if not action:
            ev["kind"] = "no_action"   # model produced no tool call (format error / autosubmit)
            events.append(ev)
            continue
        cd, body = _strip_cd(action)
        cmd = body.split()[0] if body.split() else ""
        ev["cmd"] = cmd
        try:
            if cmd in WINDOW_READ:
                ev["kind"] = "read"
            elif cmd == "create":
                ev["kind"], ev["cmd"] = "edit", "create"
                f = norm_path(shlex.split(body)[1], cwd)
                ev["file"] = f
                ev["edit"] = {"op": "create", "search": None, "replace": "", "line": None,
                              "status": "ok" if "[File:" in obs or "created" in obs else "error"}
            elif cmd == "edit" and re.match(r"edit\s+\d+:\d+", body):          # legacy line-range edit
                a, b = map(int, re.match(r"edit\s+(\d+):(\d+)", body).groups())
                ev["kind"], ev["file"] = "edit", open_file
                ev["edit"] = {"op": "line_range", "search": None, "replace": body.split("\n", 1)[-1],
                              "line": [a, b],
                              "status": "rejected" if "Your proposed edit has introduced" in obs else "ok"}
            elif cmd == "edit":
                args = shlex.split(body)[1:]
                ev["kind"], ev["file"] = "edit", open_file
                ev["edit"] = {"op": "replace", "search": args[0] if args else "",
                              "replace": args[1] if len(args) > 1 else "",
                              "line": None, "status": _windowed_edit_status(obs)}
            elif cmd == "insert":
                args = shlex.split(body)[1:]
                line = int(args[1]) if len(args) > 1 and args[1].isdigit() else None
                ev["kind"], ev["file"] = "edit", open_file
                ev["edit"] = {"op": "insert", "search": None, "replace": args[0] if args else "",
                              "line": line, "status": _windowed_edit_status(obs)}
            elif cmd == "str_replace_editor":
                args = shlex.split(body)[1:]
                sub, f = args[0], norm_path(args[1], cwd) if len(args) > 1 else None
                opts = {}
                k = 2
                while k < len(args):
                    if args[k].startswith("--") and k + 1 < len(args):
                        opts[args[k][2:]] = args[k + 1]
                        k += 2
                    else:
                        k += 1
                ev["cmd"], ev["file"] = "sre_" + sub, f
                if sub == "view":
                    ev["kind"] = "read"
                elif sub in ("str_replace", "insert", "create", "undo_edit"):
                    ev["kind"] = "edit"
                    ev["edit"] = {"op": {"str_replace": "replace", "undo_edit": "undo"}.get(sub, sub),
                                  "search": opts.get("old_str") if sub == "str_replace" else None,
                                  "replace": opts.get("new_str", opts.get("file_text", "")),
                                  "line": int(opts["insert_line"]) if opts.get("insert_line", "").isdigit() else None,
                                  "status": _sre_status(obs)}
                    if sub == "undo_edit":
                        ev["history"] = True
                else:
                    ev["parse_error"] = f"unknown str_replace_editor subcommand {sub}"
            elif cmd == "submit":
                ev["kind"] = "submit"
            elif cmd in SEARCH:
                ev["kind"] = "search"
            else:
                ev["kind"] = "shell"
                sh = shell_info(body, known, cd or cwd)
                ev["shell"] = sh
                ev["history"] = sh["history"]
                if SHELL_READ.match(body) and not sh["write_kinds"]:
                    ev["kind"] = "read"
        except (ValueError, IndexError) as e:
            ev["parse_error"] = f"{type(e).__name__}: {e}"

        # a rejected edit's message previews the *hypothetical* file, which is not a real view
        v = None if (ev["edit"] and ev["edit"]["status"] != "ok") else parse_view(obs, cwd)
        if v is None and ev["kind"] == "read" and cmd in ("cat", "head") and "|" not in body:
            # plain `cat file` / `head -n K file`: number lines from 1
            toks = body.split()
            f = norm_path(toks[-1], cd or cwd)
            v = {"file": f, "lines": {k + 1: l for k, l in enumerate(obs.replace("\r\n", "\n").split("\n"))},
                 "total": None}
        if v:
            ev["view"] = v
            known.add(v["file"])
            if ev["file"] is None:
                ev["file"] = v["file"]
        if ev["file"]:
            known.add(ev["file"])

        # windowed editor: the open file after this step
        nxt = st.get("open_file")
        if nxt and nxt != "n/a":
            open_file = norm_path(nxt, cwd)
        elif ev["view"] and cmd in WINDOW_READ | {"create"}:
            open_file = ev["view"]["file"]
        if ev["kind"] == "edit" and ev["file"] is None:
            ev["file"] = open_file
        events.append(ev)

    meta = {"processor": proc, "n_steps": len(steps), "recorded_context": recorded_context(steps),
            "exit_status": (traj.get("info") or {}).get("exit_status"),
            "submission": (traj.get("info") or {}).get("submission")}
    return events, meta
