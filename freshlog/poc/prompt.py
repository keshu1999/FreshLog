"""Rebuild the exact request SWE-agent 1.0.1 sent to the model when it chose step t.

How SWE-agent builds it (sweagent/agent/agents.py and models.py at v1.0.1):
  * normal step: self.messages, the history after the history processors (masking / summaries);
    this is saved with every step as `messages`, so the prompt for t is `messages` of the last kept step p < t
  * after a failed edit (_RetryWithOutput, e.g. "not found", "strings are the same"): the failed step is
    added to the trajectory but not the history, and the model is re-queried with
    self.messages + [assistant: <raw model output>, user: next_step_template(<error>)]. Only the latest
    failure is appended; earlier ones in a row are not.
  * history -> API messages: tool messages carry tool_call_id = tool_call_ids[0]; assistant messages keep tool_calls
  * tools: one function per command (bash + bundles), built from the command docs; temperature 0.8, top_p 1.0

  python -m poc.prompt --check     # print a summary of each case's rebuilt prompt
"""
import argparse
import copy
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from poc.replay import load_cases, traj_path   # noqa: E402

_ARG = re.compile(r"^    - (\S+) \((\w+)\) \[(required|optional)\]: (.*)$")


def config(traj):
    rc = traj["replay_config"]
    return json.loads(rc) if isinstance(rc, str) else rc


def tools_from_docs(docs: str):
    """Invert sweagent.tools.utils.generate_command_docs back into Command.get_function_calling_tool()."""
    tools = []
    # a new command starts with "name:" followed by its indented docstring/signature line
    for block in re.split(r"\n+(?=[\w-]+:\n  (?:docstring|signature):)", docs.strip("\n")):
        name, _, rest = block.partition(":\n")
        doc = re.search(r"^  docstring: (.*?)\n  signature:", rest, re.S | re.M)
        props, required = {}, []
        for line in rest.split("\n"):
            m = _ARG.match(line)
            if m:
                props[m.group(1)] = {"type": m.group(2), "description": m.group(4)}
                if m.group(3) == "required":
                    required.append(m.group(1))
        tools.append({"type": "function", "function": {
            "name": name.strip(), "description": doc.group(1) if doc else "",
            "parameters": {"type": "object", "properties": props, "required": required}}})
    return tools


def _text(content):
    return content if isinstance(content, str) else "".join(x.get("text", "") for x in content or [] if isinstance(x, dict))


def _render(template, **kw):
    return re.sub(r"\{\{\s*(\w+)\s*\}\}", lambda m: str(kw.get(m.group(1), "")), template)


def kept_steps(steps):
    """Steps that entered the history (same rule as fstale.parse_sweagent.recorded_context)."""
    acts = [(s.get("action") or "").strip() for s in steps]
    kept, prev_pairs = [], None
    for i, s in enumerate(steps):
        msgs = s.get("messages") or []
        pairs = [((m.get("action") or "").strip(), k) for k, m in enumerate(msgs)
                 if m.get("role") == "assistant" and "action" in m]
        prev = steps[i - 1].get("messages") or [] if i else []
        grew = i == 0 or len(msgs) != len(prev) or (msgs and prev and _text(msgs[-1]) != _text(prev[-1]))
        if acts[i] and pairs and pairs[-1][0] == acts[i] and grew:
            kept.append(i)
    return kept


def history_at(traj, t):
    """SWE-agent history items for the query at step t, and a note on how they were built."""
    steps = traj["trajectory"]
    kept = kept_steps(steps)
    p = max(k for k in kept if k < t)
    hist = copy.deepcopy(steps[p]["messages"])
    note = {"base_step": p, "retry_of": None}
    last = t - 1
    if last > p and (steps[last].get("action") or "").strip():
        # re-query after a failed attempt: only the latest failure is appended
        st = steps[last].get("state") or {}
        st = json.loads(st) if isinstance(st, str) else st
        tmpl = config(traj)["agent"]["templates"]["next_step_template"]
        hist += [{"role": "assistant", "content": steps[last].get("response") or ""},
                 {"role": "user", "content": _render(tmpl, observation=steps[last].get("observation") or "",
                                                     open_file=st.get("open_file", ""),
                                                     working_dir=st.get("working_dir", ""))}]
        note["retry_of"] = last
    return hist, note


def to_api(hist):
    """sweagent.agent.models._history_to_messages (system role kept; content flattened to text)."""
    out = []
    for h in hist:
        role = h["role"]
        if role == "tool":
            out.append({"role": "tool", "content": _text(h["content"]), "tool_call_id": h["tool_call_ids"][0]})
        elif h.get("tool_calls") is not None:
            out.append({"role": role, "content": _text(h["content"]), "tool_calls": h["tool_calls"]})
        else:
            out.append({"role": role, "content": _text(h["content"])})
    return out


def build_request(case):
    with open(traj_path(case)) as fh:
        traj = json.load(fh)
    cfg = config(traj)
    hist, note = history_at(traj, case["t"])
    model = cfg["agent"]["model"]
    st = traj["trajectory"][case["t"]].get("turn_statistics") or {}
    tok = st.get("tokens") or {}
    return {
        "messages": to_api(hist),
        "history": hist,
        "tools": tools_from_docs(cfg["agent"]["tools"]["command_docs"]),
        "temperature": model.get("temperature"), "top_p": model.get("top_p"),
        "recorded_model": model.get("name"),
        "recorded_input_tokens": (tok.get("raw_input") or 0) + (tok.get("cached_input") or 0),
        "recorded_action": traj["trajectory"][case["t"]].get("action"),
        "note": note,
    }, traj


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--dump", help="write the request for this case id to out/poc/request_<id>.json")
    a = ap.parse_args()
    for case in load_cases():
        req, _ = build_request(case)
        roles = [m["role"] for m in req["messages"]]
        print(f"\n== {case['id']} t={case['t']}: {len(roles)} messages (history of step {req['note']['base_step']}"
              f"{', + retry of step ' + str(req['note']['retry_of']) if req['note']['retry_of'] is not None else ''})")
        print(f"   tools: {[x['function']['name'] for x in req['tools']]}")
        print(f"   temperature {req['temperature']}, top_p {req['top_p']}, recorded model {req['recorded_model']}")
        print(f"   recorded input tokens at t: {req['recorded_input_tokens']}")
        print(f"   last message ({roles[-1]}): {req['messages'][-1]['content'][:160]!r}")
        print(f"   recorded action at t: {req['recorded_action'][:120]!r}")
        if a.dump == case["id"]:
            os.makedirs(os.path.join(HERE, "out", "poc"), exist_ok=True)
            with open(os.path.join(HERE, "out", "poc", f"request_{case['id']}.json"), "w") as fh:
                json.dump({k: req[k] for k in ("messages", "tools", "temperature", "top_p")}, fh, indent=1)


if __name__ == "__main__":
    main()
