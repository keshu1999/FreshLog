"""Decision-point conditions for OpenHands moments, phrased for str_replace_editor.

Same conditions and the same wording as the SWE-agent decision points' poc/experiment.py build_case, except
what OpenHands needs: the agent edits with `old_str` (not a search text), sees files as `cat -n` (not SWE-agent's
`n:line` windows), and replies come back as tool messages. A5 and B5 are dropped (FreshLog v2 adopted).

  A0  the recorded prompt: the messages before the assistant message that makes the stale edit, and the run's tools
  A1  A0 + the 25 current lines around the last change, appended to the last message
      "[Current content of F, lines a-b]\\n" + cat -n lines        (SWE-agent: changed_region, pad 12)
  A2  A0 with FreshLog STALE labels on every out-of-date view or edit snippet of F:
      "[FreshLog: STALE. F changed at step(s) S (by your edits) since step J. This output is out of date.]\\n" + reply
  A4  A0 + the whole current file, appended to the last message ("[Current content of F, whole file]\\n" + cat -n)
  B0  A0 + the recorded assistant message (only the stale str_replace call) + the recorded error reply
  B1  B0 with the error replaced by FreshLog's edit check (SWE-agent's precheck_message, old_str wording); not built when
      the old_str is in the current file or in no earlier version (as on SWE-agent)
  B2  B0 with the whole current file appended to the error
  V2  (only with build(v2=True); Amendment 2, Dec 2) B0 with only the editor's error message replaced by FreshLog v2's
      check_edit reply (the v2 the experiments ran, freshlog/poc/freshlog/v2_as_run.py), cat -n lines and "the base version" for
      step -1. B0's text up to and including "ERROR:\n" stays ("OBSERVATION:\nERROR:\n" on SWE-Gym), and so does any
      text after the editor's message (the condition's specification, written before the run); not built when v2's verdict is not
      already_applied, clean_merge or conflict
  b1_wrapper=True (Amendment 3, Dec 2): B1 keeps B0's text before "ERROR:\n" too, so SWE-Gym's B1 gets its
      "OBSERVATION:\n" line back (Amendment 3); without it B1 is the frozen one

Steps in labels and in B1 are the run's 0-based tool-call steps, the numbering fstale and the case manifest use.
"""
import ast
import copy
import difflib
import hashlib
import importlib.util
import json
import os

RE_EDITS = "your edits"


def _text(c):
    if isinstance(c, str):
        return c
    return "\n".join(x.get("text", "") for x in c or [] if isinstance(x, dict))


def clean(msgs):
    """API-ready messages: parquet structs give every message every key; keep the ones a chat request uses."""
    out = []
    for m in msgs:
        r = {"role": m["role"], "content": _text(m.get("content"))}
        if m.get("tool_calls"):
            r["tool_calls"] = [{"id": tc["id"], "type": "function",
                                "function": {"name": tc["function"]["name"], "arguments": tc["function"]["arguments"]}}
                               for tc in m["tool_calls"]]
        if m["role"] == "tool":
            r["tool_call_id"] = m.get("tool_call_id")
            if m.get("name"):
                r["name"] = m["name"]
        out.append(r)
    return out


def catn(text, a=None, b=None):
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]
    a, b = max(1, a or 1), min(len(lines), b or len(lines))
    return "\n".join(f"{n:6d}\t{lines[n - 1]}" for n in range(a, b + 1)), a, b


def changed_region(prev, cur, pad=12):
    p, c = prev.split("\n"), cur.split("\n")
    sm = difflib.SequenceMatcher(a=p, b=c, autojunk=False)
    lines = [j for tag, _, _, j1, j2 in sm.get_opcodes() if tag != "equal" for j in range(j1, max(j2, j1 + 1))]
    mid = (min(lines) + 1) if lines else 1
    return max(1, mid - pad), mid + pad


def step_messages(msgs):
    """step -> (index of the assistant message, the tool call, index of its reply)."""
    out, k = {}, 0
    reply = {m.get("tool_call_id"): i for i, m in enumerate(msgs) if m.get("role") == "tool"}
    for i, m in enumerate(msgs):
        if m.get("role") == "assistant":
            for tc in m.get("tool_calls") or []:
                out[k] = (i, tc, reply.get(tc.get("id")))
                k += 1
    return out


def changes_since(vsteps, j):
    return [s for s in vsteps if s > j]


def precheck_message(f, old_str, versions, vsteps, contains):
    """FreshLog's reply to a str_replace whose old_str is not in the current version (SWE-agent's wording)."""
    if contains(versions[-1], old_str):
        return None
    src = [i for i in range(len(versions) - 1) if contains(versions[i], old_str)]
    if not src:
        return None
    s_step = vsteps[src[-1]]
    later = changes_since(vsteps, s_step)
    steps = ", ".join(str(x) for x in later)
    origin = "the base version" if s_step < 0 else f"the version from step {s_step}"
    return (f"ERROR:\nNo replacement was performed (file not modified). FreshLog: the old_str you gave is not in the "
            f"current version of {f}. It matches {origin}, which was replaced at step{'s' if len(later) > 1 else ''} "
            f"{steps} (by {RE_EDITS}). View the file to see the current lines before editing.")


# ---------------------------------------------------------------------------------------------------- V2 (Amendment 2)
# The replay ran v2.py with sha256 V2_SHA256. This repository keeps that code as freshlog/poc/freshlog/v2_as_run.py,
# with rewritten docstrings and comments, so load_v2 compares code, not bytes: the sha256 of the syntax tree without
# docstrings, the value the live runs' test also checks (experiments/live-runs/analysis/test_a7_analysis.py).
V2_SHA256 = "5d49f8e1d9452e9014d109909fbab9ebe762dcc5faf5cfcfc13fd472caa5829b"   # the file the replay ran
V2_CODE_SHA256 = "8aeb6e787d007dd569c8d3669fa6f1d1f057b887f552bb2eb5d6bab7bd435065"
V2_KINDS = ("already_applied", "clean_merge", "conflict")
_FLV2 = None


def _canon(node):
    """A text form of a syntax tree: node names and their non-empty fields, the same on Python 3.9 to 3.14."""
    if isinstance(node, ast.AST):
        parts = [f"{k}={_canon(v)}" for k, v in ast.iter_fields(node) if v is not None and v != []]
        return f"{type(node).__name__}({', '.join(parts)})"
    if isinstance(node, list):
        return "[" + ", ".join(_canon(x) for x in node) + "]"
    return repr(node)


def v2_code_sha256(path):
    """sha256 of a v2 file's syntax tree without docstrings."""
    tree = ast.parse(open(path, encoding="utf-8").read())
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if (isinstance(body, list) and body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str)):
            node.body = body[1:] or [ast.Pass()]
    return hashlib.sha256(_canon(tree).encode()).hexdigest()


def load_v2():
    """The v2 the experiments ran (freshlog/poc/freshlog/v2_as_run.py), loaded by path (standard library only; skips
    poc/freshlog/__init__, which imports the engine). Stops unless its code is the code the replay ran."""
    global _FLV2
    if _FLV2 is None:
        here = os.path.dirname(os.path.abspath(__file__))
        for cand in (os.environ.get("FRESHLOG_MEASUREMENT", ""), os.path.join(here, "..", "..", "..", "freshlog")):
            path = os.path.join(cand, "poc", "freshlog", "v2_as_run.py") if cand else ""
            if path and os.path.isfile(path):
                break
        else:
            raise SystemExit("V2: poc/freshlog/v2_as_run.py not found (FRESHLOG_MEASUREMENT)")
        got = v2_code_sha256(path)
        if got != V2_CODE_SHA256:
            raise SystemExit(f"V2: {path} has code sha256 {got}, expected {V2_CODE_SHA256}")
        spec = importlib.util.spec_from_file_location("freshlog_v2_as_run", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _FLV2 = mod
    return _FLV2


def _window_catn(text, a, b, pad=2):
    """v2's _window, with OpenHands' cat -n line format instead of SWE-agent's N:line (the same lines)."""
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]
    lo, hi = max(1, a - pad), min(len(lines), b + pad)
    return "\n".join(f"{n:6d}\t{lines[n - 1]}" for n in range(lo, hi + 1))


NOTE_OLD = " The quoted text occurs more than once in the version from step -1, so FreshLog did not apply it."
NOTE_NEW = " The quoted text occurs more than once in the base version, so FreshLog did not apply it."


def _base_words(reply):
    """B1's words for the base commit's version (step -1), in v2's sentences only, never in the file lines shown."""
    head, nl, rest = reply.partition("\n")
    head = head.replace("from the version at step -1", "from the base version").replace("from step -1", "from the base version")
    if rest.endswith(NOTE_OLD):
        rest = rest[:-len(NOTE_OLD)] + NOTE_NEW
    assert "step -1" not in head, head
    return head + nl + rest


def v2_check(f, old_str, new_str, rb):
    """-> (Verdict or None, v2's reply or None). check_edit looks up _window when it runs, so it is swapped for
    the call (and restored)."""
    if not rb["versions"] or any(t is None for t in rb["versions"]):
        return None, None
    FLV2 = load_v2()
    vs = [{"step": s, "text": t, "source": "initial" if s < 0 else "edit_tool"}
          for t, s in zip(rb["versions"], rb["version_steps"])]
    saved, FLV2._window = FLV2._window, _window_catn
    try:
        v = FLV2.check_edit(vs, old_str, new_str, f)
    finally:
        FLV2._window = saved
    if v.kind not in V2_KINDS or not v.reply:
        return v, None
    return v, (_base_words(v.reply) if v.source_step == -1 else v.reply)


def b0_wrapper(recorded):
    """B0's own text up to and including "ERROR:\n": "ERROR:\n" (SWE-rebench) or "OBSERVATION:\nERROR:\n" (SWE-Gym)."""
    i = recorded.find("ERROR:\n")
    return recorded[:i + len("ERROR:\n")] if i >= 0 else None


def editor_message(recorded, old_str, path):
    """(wrapper, editor's message, text after it) when B0's reply holds OpenHands' str_replace not-found message
    after the wrapper; None otherwise."""
    w = b0_wrapper(recorded)
    msg = f"No replacement was performed, old_str `{old_str}` did not appear verbatim in {path}."
    if w is None or not recorded[len(w):].startswith(msg):
        return None
    return w, msg, recorded[len(w) + len(msg):]


def build(raw_msgs, step, f, rb, tools, contains, temperature=0.8, top_p=1.0, v2=False, b1_wrapper=False):
    """raw_msgs: the run's messages (adapter output); rb: oh_rebuild.rebuild(..) for (f, step). -> (requests, meta)
    v2=True adds V2 and meta["v2"] (Amendment 2); b1_wrapper=True keeps B0's text before "ERROR:\n" in B1
    (Amendment 3). With both False the requests and meta are exactly those of the frozen build."""
    sm = step_messages(raw_msgs)
    ai, call, ri = sm[step]
    pos = [tc.get("id") for tc in raw_msgs[ai].get("tool_calls") or []].index(call.get("id"))
    a0 = raw_msgs[:ai]
    versions, vsteps = rb["versions"], rb["version_steps"]
    cur = versions[-1] if versions else ""
    prev = versions[-2] if len(versions) > 1 else cur
    req = lambda msgs: {"messages": clean(msgs), "tools": tools, "temperature": temperature, "top_p": top_p}

    def append_last(msgs, text):
        msgs = copy.deepcopy(msgs)
        msgs[-1]["content"] = _text(msgs[-1].get("content")) + "\n\n" + text
        return msgs

    a, b = changed_region(prev, cur)
    region, a, b = catn(cur, a, b)
    whole, _, n_lines = catn(cur)
    whole_txt = f"[Current content of {f}, whole file]\n{whole}"
    conds = {"A0": req(a0),
             "A1": req(append_last(a0, f"[Current content of {f}, lines {a}-{b}]\n{region}")),
             "A4": req(append_last(a0, whole_txt))}
    # A2: label every view/snippet of f shown before the moment whose version is no longer current
    lab = copy.deepcopy(a0)
    labels = []
    last = len(versions) - 1
    for j, vi in rb["seen"]:
        if vi >= last or j not in sm or sm[j][2] is None or sm[j][2] >= ai:
            continue
        ch = changes_since(vsteps, vsteps[vi])
        if not ch:
            continue
        txt = (f"[FreshLog: STALE. {f} changed at step{'s' if len(ch) > 1 else ''} {', '.join(map(str, ch))} "
               f"(by {RE_EDITS}) since step {j}. This output is out of date.]\n")
        k = sm[j][2]
        lab[k]["content"] = txt + _text(lab[k].get("content"))
        labels.append(j)
    conds["A2"] = req(lab)
    # B: the stale call itself, then the reply
    amsg = copy.deepcopy(raw_msgs[ai])
    amsg["tool_calls"] = [call]
    recorded = _text(raw_msgs[ri].get("content")) if ri is not None else ""

    def b_req(reply):
        return req(a0 + [amsg, {"role": "tool", "tool_call_id": call["id"], "name": call["function"]["name"],
                                "content": reply}])
    args = json.loads(call["function"]["arguments"] or "{}") or {}
    old_str = args.get("old_str") or ""
    pre = precheck_message(f, old_str, versions, vsteps, contains)
    conds["B0"] = b_req(recorded)
    wrap = b0_wrapper(recorded)
    if pre:
        # precheck_message starts with "ERROR:\n"; Amendment 3 puts B0's text before it back in front
        conds["B1"] = b_req(wrap[:-len("ERROR:\n")] + pre if b1_wrapper and wrap else pre)
    v2meta = None
    if v2:
        vd, reply = v2_check(f, old_str, args.get("new_str") or "", rb)
        em = editor_message(recorded, old_str, args.get("path") or "")
        content = None
        if reply and wrap:
            content = wrap + reply + (em[2] if em else "")
            conds["V2"] = b_req(content)
        v2meta = {"verdict": vd.kind if vd else None, "source_step": vd.source_step if vd else None,
                  "changed_steps": list(vd.changed_steps) if vd else [], "region": list(vd.region) if vd and vd.region else None,
                  "reply_chars": len(reply) if content else None, "built": bool(content), "b0_wrapper": wrap,
                  "b0_editor_message": bool(em), "b0_editor_message_chars": len(em[1]) if em else None,
                  "b0_text_after_message": em[2] if em else None}
        # B1's quoted version and later steps (precheck_message's rule), for check 4 of the spec
        src = [i for i in range(len(versions) - 1) if contains(versions[i], old_str)] if versions else []
        if pre and src:
            s_step = vsteps[src[-1]]
            v2meta["b1_source_step"], v2meta["b1_changed_steps"] = s_step, changes_since(vsteps, s_step)
    conds["B2"] = b_req(recorded + "\n\n" + whole_txt)
    meta = {"region": [a, b], "file_lines": n_lines, "labels": labels, "precheck": pre, "call_index_in_message": pos,
            "parallel_calls": len(raw_msgs[ai].get("tool_calls") or []), "recorded_reply": recorded[:500],
            "a0_messages": len(a0)}
    if v2:
        meta["v2"] = v2meta
    return conds, meta
