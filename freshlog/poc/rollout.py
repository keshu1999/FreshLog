"""Continue the retry samples (B0 / B1) for a few steps to see what the agent does after the stale edit fails.

The file tools are simulated on the rebuilt current file by poc/winsim.py, which mirrors SWE-agent 1.0.1's
windowed tools (open, goto, scroll_up/down, edit) line by line, including window-only replacement, the
"more than one occurrence" refusal, replace-all parsing and WINDOW=100 / OVERLAP=2. A failed edit is re-queried
with only the latest failure appended, as SWE-agent does; a successful step enters the history. The rollout stops
at the first successful edit, after --steps steps, or at an action we cannot simulate (bash, search, submit, another
file, arguments SWE-agent would reject). Those stops are CENSORED (outcome unknown), not failures. SWE-agent's parser
(sweagent/tools/parsing.py FunctionCallingParser) answers a reply with no tool call or several tool calls, invalid
JSON arguments, or missing or unexpected arguments with a format error and re-queries. That re-query isn't simulated,
so those replies stop the rollout too (kinds no_action / unsupported, censored).

Serving: this file was written for the Gemini API (an earlier proof of concept). Against vLLM, make the four changes
the v1 sampling job made (experiments/decision-points/pipeline/06_poc_sample/poc_sample.py, clean_messages): remove
Gemini's "extra_content" from tool calls, send chat_template_kwargs={"enable_thinking": False}, use a seed per sample,
and set max_tokens to 8192. Not done here yet. The real edit
also runs flake8 and undoes edits that add new errors; that check is simulated by default (--no-lint turns it
off; it needs flake8 installed, see poc/winsim.py FLAKE8_PIN).

  python -m poc.rollout --cases poc/cases_flashlite.yaml --case S2-xarray-7393-summary-239 --n 10
"""
import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from poc.experiment import OUT, _create, api_messages, build_case, client, precheck_message   # noqa: E402
from poc.prompt import _render, config                                                         # noqa: E402
from poc.replay import load_cases, traj_path                                                     # noqa: E402

from poc.winsim import FLAKE8_PIN, WindowSim, flake8_linter                                       # noqa: E402

FileSim = WindowSim   # the old name, kept for callers; the old in-file simulator replaced the wrong occurrence

CENSORED = ("other", "unsupported", "no_action")      # kinds that stop a rollout with an unknown outcome
CWD = "/testbed"                                      # the agent's working directory (bash, which could change it, stops)
# (required, allowed) arguments of the windowed file tools, from SWE-agent v1.0.1 tools/defaults/config.yaml
TOOL_ARGS = {"open": ({"path"}, {"path", "line_number"}), "goto": ({"line_number"}, {"line_number"}),
             "scroll_up": (set(), set()), "scroll_down": (set(), set())}


def on_target(path, key, cwd=CWD):
    """True if `path` names the simulated file. The tool resolves a relative path against the working directory, so
    another file with the same name (e.g. a different __init__.py) is NOT the target."""
    return os.path.normpath(os.path.join(cwd, str(path))) == os.path.normpath(os.path.join(cwd, key))


def step_obs(sim, fl, name, args, freshlog):
    """(observation, kind) for one action.

    kind: view / tool_error (shown to the model, enters the history) / failed / failed_stale (re-queried) / edited /
    other / unsupported (the rollout stops here and the sample is censored).
    """
    if name in TOOL_ARGS:
        required, allowed = TOOL_ARGS[name]
        if not required <= set(args) or set(args) - allowed:     # SWE-agent's parser rejects the call
            return None, "unsupported"
    if name == "open":
        if not on_target(args["path"], sim.key):
            return None, "other"
        return sim.open(args.get("line_number"))
    if name == "goto":
        return sim.goto(args["line_number"])
    if name in ("scroll_down", "scroll_up"):
        return sim.scroll(name == "scroll_down")
    if name == "edit":
        obs, kind = sim.edit(args)
        if kind != "not_found":
            return obs, kind
        s = str(args.get("search", ""))
        pre = precheck_message(fl, sim.key, s)
        if freshlog and pre:
            return pre, "failed_stale"
        return obs, "failed_stale" if pre else "failed"
    return None, "other"


def rollout(cli, fl, base_msgs, retry_pair, sim, tools, tmpl, freshlog, steps, model, temperature, top_p):
    hist = list(base_msgs)
    pending = list(retry_pair)
    log = []
    for _ in range(steps):
        for _attempt in range(4):
            r = _create(cli, model=model, messages=hist + pending, tools=tools, temperature=temperature, top_p=top_p)
            m = r.choices[0].message
            if m.tool_calls or (m.content or "").strip():
                break
        calls = m.tool_calls or []
        if len(calls) != 1:              # SWE-agent: format error ("missing" / "multiple") and a re-query
            log.append({"action": [c.function.name for c in calls] or None,
                        "kind": "unsupported" if calls else "no_action", "content": m.content})
            break
        call = calls[0]
        try:
            args = json.loads(call.function.arguments or "{}")
        except ValueError:
            args = None
        if not isinstance(args, dict):   # invalid JSON (format error) or not an object (SWE-agent itself fails)
            log.append({"action": call.function.name, "args": call.function.arguments, "kind": "unsupported",
                        "content": m.content, "obs": ""})
            break
        obs, kind = step_obs(sim, fl, call.function.name, args, freshlog)
        log.append({"action": call.function.name, "args": args, "kind": kind, "content": m.content,
                    "obs": (obs or "")[:600]})
        if kind in CENSORED:             # censored: we cannot simulate what would happen next
            break
        nxt = _render(tmpl, observation=obs, open_file=f"/testbed/{sim.key}", working_dir="/testbed")
        if kind.startswith("failed"):
            # SWE-agent re-queries with only the latest failure appended; it is not added to the history
            text = (m.content or "") + f"\n{call.function.name} {json.dumps(args)}"
            pending = [{"role": "assistant", "content": text}, {"role": "user", "content": nxt}]
            continue
        pending = []
        hist = hist + [{"role": "assistant", "content": m.content or "",
                        "tool_calls": [{"id": call.id, "type": "function",
                                        "function": {"name": call.function.name, "arguments": call.function.arguments},
                                        "extra_content": {"google": {"thought_signature": "skip_thought_signature_validator"}}}]},
                       {"role": "tool", "tool_call_id": call.id, "content": nxt}]
        if kind == "edited":
            break
    return log


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases")
    ap.add_argument("--case", required=True)
    ap.add_argument("--cond", default="B0,B1")
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--steps", type=int, default=6)
    ap.add_argument("--first", type=int, required=True, help="first line of the window on screen at the retry")
    ap.add_argument("--model", default="gemini-3.1-flash-lite")
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--no-lint", action="store_true",
                    help=f"skip the flake8 check the real edit tool runs (default: on; needs {FLAKE8_PIN})")
    a = ap.parse_args()
    case = next(c for c in load_cases(a.cases) if c["id"] == a.case)
    fl, root, conds, meta = build_case(case)
    with open(traj_path(case)) as fh:
        tmpl = config(json.load(fh))["agent"]["templates"]["next_step_template"]
    state = json.load(open(os.path.join(OUT, f"state_{case['id']}.json")))
    linter = None if a.no_lint else flake8_linter()        # fails loudly here if flake8 is missing
    cli = client()
    os.makedirs(os.path.join(OUT, "rollout"), exist_ok=True)
    for cond in a.cond.split(","):
        msgs = api_messages(conds[cond]["history"])
        base, pair = msgs[:-2], msgs[-2:]

        def one(i):
            sim = FileSim(case["file"], state["current"], a.first, linter=linter)
            return rollout(cli, fl, base, pair, sim, conds[cond]["tools"], tmpl, cond == "B1", a.steps, a.model,
                           meta["temperature"], meta["top_p"])
        with ThreadPoolExecutor(a.workers) as ex:
            logs = list(ex.map(one, range(a.n)))
        path = os.path.join(OUT, "rollout", f"{case['id']}_{cond}.jsonl")
        with open(path, "w") as fh:
            for i, lg in enumerate(logs):
                fh.write(json.dumps({"sample": i, "lint": linter is not None, "log": lg}) + "\n")
        for i, lg in enumerate(logs):
            print(cond, i, " -> ".join(f"{s['action']}[{s['kind']}]" for s in lg), flush=True)


if __name__ == "__main__":
    main()
