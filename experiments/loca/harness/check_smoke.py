"""Check the L1 LOCA smoke run against its gate and print a report. Standard library only.

  python check_smoke.py --out loca_out --proxy-log proxy_log.jsonl [--shim-log F] [--writes F] [--expect N]

Required for "L1 LOCA SMOKE PASSED":
  * every expected task wrote eval.json with status "success" (any accuracy: this tests the stack, not the model);
  * every task has trajectory.json and token_stats.json (requests, tokens and steps are recorded);
  * every model request reached vLLM and got HTTP 200;
  * tool calls parse: no answer carries "<tool_call>" text that vLLM failed to turn into tool_calls;
  * thinking is off: no answer contains "<think>" text.
Reported as warnings (they decide settings for the full grid, not whether the stack works): requests where LOCA's
client had already given up (it waits 60 s), launcher calls the image did not expect, files written inside /opt/loca.
Also printed, for the behaviour probe (--label probe): how each episode ended (claim_done, an answer without a tool
call, which LOCA treats as the end, or a last tool call cut off by a limit), and a summary of steps, accuracy,
endings and tool calls per server. These never change PASS or FAIL.
The thinking probe adds --thinking on: the last criterion becomes "thinking was on" (answers carry <think>
text), completion tokens per request are printed, and --client-kept-alive words the 60 s warning for the proxy's
keep-alive. Unparsed <tool_call> text is looked for after the reasoning (after </think>), which changes nothing for
answers without thinking.
"""
import argparse
import glob
import json
import os
import statistics


def load_jsonl(path):
    out = []
    if path and os.path.isfile(path):
        for line in open(path):
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    return out


def messages_of(traj):
    """The longest message list found in a LOCA trajectory (layout: conversation.{messages,full_messages_history})."""
    best = []
    stack = [traj]
    while stack:
        x = stack.pop()
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ("messages", "full_messages_history") and isinstance(v, list) and len(v) > len(best):
                    best = v
                elif isinstance(v, (dict, list)):
                    stack.append(v)
        elif isinstance(x, list):
            stack.extend(i for i in x if isinstance(i, (dict, list)))
    return best


def tool_names(m):
    return [((tc.get("function") or {}).get("name") or "?") for tc in (m.get("tool_calls") or []) if isinstance(tc, dict)]


def ending(asst):
    """How an episode ended, from its last assistant message."""
    if not asst:
        return "no model turn"
    names = tool_names(asst[-1])
    if any("claim_done" in n for n in names):
        return "claim_done"
    if not names:
        return "answer without a tool call"
    return "last turn was a tool call (a limit or an error stopped it)"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--proxy-log", required=True)
    ap.add_argument("--shim-log", default=None)
    ap.add_argument("--writes", default=None)
    ap.add_argument("--expect", type=int, default=2, help="number of tasks in the config")
    ap.add_argument("--label", default="smoke", help="smoke or probe; names the gate in the report")
    ap.add_argument("--thinking", choices=("off", "on"), default="off", help="on for the thinking probe")
    ap.add_argument("--client-kept-alive", action="store_true", help="the proxy ran with --keepalive (the thinking probe)")
    a = ap.parse_args()
    req, warn = [], []

    print("== tasks (LOCA output)")
    evals = sorted(glob.glob(os.path.join(a.out, "**", "eval.json"), recursive=True))
    n_ok = n_assistant = n_toolcalls = 0
    episodes, server_calls = [], {}
    for ep in evals:
        d = os.path.dirname(ep)
        ev = json.load(open(ep))
        traj_p, stats_p = os.path.join(d, "trajectory.json"), os.path.join(d, "token_stats.json")
        msgs = messages_of(json.load(open(traj_p))) if os.path.isfile(traj_p) else []
        asst = [m for m in msgs if isinstance(m, dict) and m.get("role") == "assistant"]
        calls = sum(len(m.get("tool_calls") or []) for m in asst)
        n_assistant += len(asst)
        n_toolcalls += calls
        for m in asst:
            for n in tool_names(m):
                server_calls[n.split("_")[0]] = server_calls.get(n.split("_")[0], 0) + 1
        ok = ev.get("status") == "success" and os.path.isfile(traj_p) and os.path.isfile(stats_p)
        n_ok += ok
        end = ending(asst)
        episodes.append((ev.get("steps"), ev.get("accuracy"), end, ev.get("status")))
        print(f"  {os.path.relpath(d, a.out)}: status {ev.get('status')}, accuracy {ev.get('accuracy')}, "
              f"steps {ev.get('steps')}, {len(asst)} model turns, {calls} tool calls, "
              f"trajectory.json {'yes' if os.path.isfile(traj_p) else 'NO'}, "
              f"token_stats.json {'yes' if os.path.isfile(stats_p) else 'NO'}")
        print(f"    ended: {end}")
        print(f"    feedback: {str(ev.get('feedback'))[:300]!r}")
    if episodes:
        steps = sorted(s for s, _, _, _ in episodes if isinstance(s, (int, float)))
        accs = [x for _, x, _, _ in episodes if isinstance(x, (int, float))]
        ends = {}
        for _, _, e, _ in episodes:
            ends[e] = ends.get(e, 0) + 1
        print("== episodes (summary)")
        if steps:
            print(f"  steps: min {steps[0]}, median {statistics.median(steps)}, max {steps[-1]} over {len(steps)} episodes")
        if accs:
            print(f"  accuracy: mean {statistics.mean(accs):.3f}, {sum(1 for x in accs if x and x > 0)} of {len(accs)} above 0")
        print(f"  how they ended: {ends}")
        print(f"  tool calls per server (by name prefix): {dict(sorted(server_calls.items(), key=lambda kv: -kv[1]))}")
    req.append((f"{a.expect} tasks finished with status success and all three files", n_ok == a.expect and len(evals) == a.expect,
                f"{n_ok} task(s) OK out of {len(evals)} eval.json files found (expected {a.expect})"))

    print("== model requests (proxy log)")
    log = load_jsonl(a.proxy_log)
    status = {}
    for r in log:
        status[r.get("status")] = status.get(r.get("status"), 0) + 1
    lat = sorted(r.get("latency_s", 0) for r in log)
    gone = sum(1 for r in log if r.get("over_client_timeout"))
    slow = sum(1 for x in lat if x >= 55)
    with_calls = unparsed = thinking = answers = 0
    finish, comp, prompt_max, comp_each = {}, 0, 0, []
    for r in log:
        for ch in (r.get("response") or {}).get("choices") or []:
            m = ch.get("message") or {}
            content = m.get("content") or ""
            answers += 1
            with_calls += bool(m.get("tool_calls"))
            unparsed += "<tool_call>" in content.split("</think>")[-1]
            thinking += "<think>" in content
            finish[ch.get("finish_reason")] = finish.get(ch.get("finish_reason"), 0) + 1
        u = (r.get("response") or {}).get("usage") or {}
        comp += u.get("completion_tokens") or 0
        comp_each.append(u.get("completion_tokens") or 0)
        prompt_max = max(prompt_max, u.get("prompt_tokens") or 0)
    if log:
        print(f"  {len(log)} requests, HTTP status {status}, finish reasons {finish}")
        print(f"  latency: median {statistics.median(lat):.1f} s, max {lat[-1]:.1f} s, {slow} at >= 55 s")
        print(f"  answers with tool calls {with_calls}, completion tokens {comp:,}, largest prompt {prompt_max:,} tokens")
        print(f"  sampling sent by LOCA: max_tokens {sorted({r.get('max_tokens') for r in log}, key=str)}, "
              f"temperature {sorted({r.get('temperature') for r in log}, key=str)}, "
              f"top_p {sorted({r.get('top_p') for r in log}, key=str)}")
        print(f"  requests that already set chat_template_kwargs: {sum(1 for r in log if r.get('had_chat_template_kwargs'))}")
        if a.thinking == "on":
            print(f"  completion tokens per request: median {statistics.median(comp_each):.0f}, max {max(comp_each)}, "
                  f"answers cut at max_tokens (finish 'length'): {finish.get('length', 0)}")
    print(f"  model turns in trajectories {n_assistant} vs requests {len(log)} (retries and timeouts explain a gap)")
    req.append(("every request reached vLLM and got HTTP 200", bool(log) and set(status) == {200}, f"{status}"))
    req.append(("tool calls parse (no unparsed <tool_call> text)", bool(log) and unparsed == 0,
                f"{unparsed} unparsed, {with_calls} answers with tool calls, {n_toolcalls} calls in trajectories"))
    if a.thinking == "on":
        req.append(("thinking was on (answers carry <think> text)", bool(log) and thinking > 0,
                    f"{thinking} of {answers} answers with <think>"))
    else:
        req.append(("thinking is off (no <think> text in answers)", bool(log) and thinking == 0, f"{thinking} answers with <think>"))
    if gone and a.client_kept_alive:
        warn.append(f"{gone} answers took >= 60 s: LOCA's own client would have given up on them, the proxy's "
                    f"keep-alive held the connection open")
    elif gone:
        warn.append(f"{gone} answers took >= 60 s, so LOCA's client had already given up and retried them")
    if slow:
        warn.append(f"{slow} requests took >= 55 s (LOCA's client timeout is 60 s)")

    print("== the image's launchers and writes")
    shim = [line.rstrip() for line in open(a.shim_log)] if a.shim_log and os.path.isfile(a.shim_log) else []
    print(f"  unexpected npx/uvx/uv calls: {len(shim)}" + "".join(f"\n    {s}" for s in shim[:10]))
    if shim:
        warn.append(f"{len(shim)} launcher calls the image did not expect (each may download at run time)")
    writes = [line.rstrip() for line in open(a.writes)] if a.writes and os.path.isfile(a.writes) else []
    print(f"  files written inside /opt/loca during the run: {len(writes)}" + "".join(f"\n    {w}" for w in writes[:20]))
    if writes:
        warn.append(f"{len(writes)} files written inside /opt/loca (needs the overlay; see the list)")

    print(f"\n################ GATE L1 ({a.label}) ################")
    for name, ok, detail in req:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    for w in warn:
        print(f"  [WARN] {w}")
    failed = [name for name, ok, _ in req if not ok]
    tag = f"L1 LOCA {a.label.upper()}"
    print(f"RESULT: {tag} PASSED" if not failed else f"RESULT: {tag} FAILED: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
