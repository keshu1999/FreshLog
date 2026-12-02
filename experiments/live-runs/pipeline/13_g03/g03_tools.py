"""Helpers for the G0.3 job (13_g03/g03.sh, not included here). Two interpreters run this file inside the agent .sif:

  /opt/agentenv/bin/python g03_tools.py config   ...   (SWE-agent side: build the run config)
  /opt/agentenv/bin/python g03_tools.py replay   ...   (SWE-agent side: replay the recorded actions)
  /opt/agentenv/bin/python g03_tools.py compare  ...   (compare replayed observations with the recorded ones)
  /opt/evalenv/bin/python  g03_tools.py evalprep ...   (SWE-bench side: write eval.sh for one instance)
  /opt/evalenv/bin/python  g03_tools.py grade    ...   (SWE-bench side: grade a test log -> report.json)
  any python               g03_tools.py patch    ...   (pull the submitted patch out of a .traj)

Every subcommand prints one summary line and writes its output file(s); g03.sh logs both.
"""
import argparse
import difflib
import json
import os
import sys
from pathlib import Path

RECORDED_TOOLS_PREFIX = "/home/lindenbauer/swe-agent-distillation/tools"   # path in the recorded config
FORK_TOOLS_DIR = "/opt/sweagent/tools"                                     # same bundles, in the agent .sif


def load_recorded_config(path):
    """The recorded <iid>.config.yaml is a YAML file holding one JSON string (SWE-agent's own dump)."""
    import yaml
    raw = yaml.safe_load(Path(path).read_text())
    return json.loads(raw) if isinstance(raw, str) else raw


def fix_bundles(agent_cfg):
    n = 0
    for b in agent_cfg["tools"]["bundles"]:
        if b["path"].startswith(RECORDED_TOOLS_PREFIX):
            b["path"] = FORK_TOOLS_DIR + b["path"][len(RECORDED_TOOLS_PREFIX):]
            n += 1
        if not Path(b["path"]).is_dir():
            sys.exit(f"tool bundle not found in the agent image: {b['path']}")
    return n


def remote_deployment(port, token):
    return {"type": "remote", "host": "http://127.0.0.1", "port": int(port), "auth_token": token}


def cmd_config(a):
    """Recorded per-instance config -> our run config. Changes, all printed: deployment (remote SWE-ReX server in the
    Apptainer task image instead of Docker), tool bundle paths, the model's api_base, output_dir, and (optional) a seed
    in completion_kwargs. Everything else (templates, tools, masking N=1 M=10, temperature 0.8, top_p 1.0, call limit
    250, max_input_tokens 122880, max_output_tokens 8192, use_reasoning false) stays as recorded."""
    import yaml
    cfg = load_recorded_config(a.recorded)
    changes = []
    old = cfg["env"]["deployment"]
    cfg["env"]["deployment"] = remote_deployment(a.rex_port, a.token)
    changes.append(f"env.deployment: {old.get('type')} {old.get('image')} -> remote 127.0.0.1:{a.rex_port}")
    changes.append(f"agent.tools.bundles: {fix_bundles(cfg['agent'])} paths -> {FORK_TOOLS_DIR}")
    m = cfg["agent"]["model"]
    changes.append(f"agent.model.api_base: {m.get('api_base')} -> {a.api_base}")
    m["api_base"] = a.api_base
    if a.seed is not None:
        m["completion_kwargs"] = dict(m.get("completion_kwargs") or {}, seed=int(a.seed))
        changes.append(f"agent.model.completion_kwargs.seed: {a.seed}")
    if getattr(a, "max_tokens", None) is not None:
        # the recorded max_output_tokens (8192) reaches the request only for one provider's models in the fork, so vLLM let
        # the output run to the full context (A6 pilot: 20,218 tokens in one reply, then timeouts). Send it explicitly.
        m["completion_kwargs"] = dict(m.get("completion_kwargs") or {}, max_tokens=int(a.max_tokens))
        changes.append(f"agent.model.completion_kwargs.max_tokens: {a.max_tokens}")
    cfg["output_dir"] = a.output_dir
    Path(a.out).write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    kept = {k: m.get(k) for k in ("name", "temperature", "top_p", "per_instance_call_limit", "max_input_tokens",
                                  "max_output_tokens", "use_reasoning")}
    print("config written:", a.out)
    for c in changes:
        print("  changed", c)
    print("  kept agent.model", json.dumps(kept))
    print("  kept history_processors", json.dumps(cfg["agent"].get("history_processors")))


def cmd_replay(a):
    """Replay the recorded actions (SWE-agent's own RunReplay) against our SWE-ReX server. RunReplay's update_config
    replaces whole top-level sections, so the bundle paths are fixed inside a copy of the trajectory instead."""
    traj = json.loads(Path(a.traj).read_text())
    rc = traj["replay_config"]
    rc = json.loads(rc) if isinstance(rc, str) else rc
    fix_bundles(rc["agent"])
    rc["env"]["deployment"] = remote_deployment(a.rex_port, a.token)
    traj["replay_config"] = rc
    fixed = Path(a.workdir) / Path(a.traj).name           # same stem: RunReplay uses it as the instance id
    fixed.write_text(json.dumps(traj))
    from swerex.deployment.config import RemoteDeploymentConfig
    from sweagent.run.run_replay import RunReplay
    # Fork bug: the-complexity-trap adds the abstract AbstractModel.query_for_summary (for its LLM-summary runs) but
    # never implements it in ReplayModel, so ReplayModel cannot be built. Masking (our config) never calls it; the
    # stub raises if anything does.
    import sweagent.agent.models as sm
    if "query_for_summary" in getattr(sm.ReplayModel, "__abstractmethods__", ()):
        def _no_summary(self, *args, **kwargs):
            raise RuntimeError("query_for_summary called during replay (not expected with masking)")
        sm.ReplayModel.query_for_summary = _no_summary
        sm.ReplayModel.__abstractmethods__ = frozenset(sm.ReplayModel.__abstractmethods__ - {"query_for_summary"})
        print("patched: ReplayModel.query_for_summary stub (fork leaves it abstract)")
    # Fork bug 2: DefaultAgent.forward reads output["turn_statistics"] (set only by LiteLLMModel); ReplayModel.query
    # never sets it. None is what the agent already stores when there are no statistics (agents.py:1261).
    if not getattr(sm.ReplayModel.query, "_g03_wrapped", False):
        _orig_query = sm.ReplayModel.query
        def _query(self, history, *args, **kwargs):
            out = _orig_query(self, history, *args, **kwargs)
            out = dict(out)
            out.setdefault("turn_statistics", None)
            return out
        _query._g03_wrapped = True
        sm.ReplayModel.query = _query
        print("patched: ReplayModel.query adds turn_statistics=None (fork omits it)")
    if getattr(a, "all_attempts", False):
        # RunReplay replays the assistant messages of the HISTORY, which leaves out every attempt SWE-agent re-asked
        # (failed edits, i.e. the stale edits). Replay every attempt of the TRAJECTORY instead.
        def _create_actions_file(self):
            actions, bad = trajectory_actions(self._traj_data["trajectory"], self.config.agent.tools.commands)
            print(f"replay actions from the trajectory: {len(actions)} attempts, rebuilt action != recorded: {bad}")
            if bad:
                sys.exit("cannot rebuild every recorded action exactly; not replaying")
            self._replay_action_trajs_path.write_text(json.dumps({self.instance_id: actions}))
        RunReplay._create_actions_file = _create_actions_file
    if os.environ.get("FRESHLOG_SYSTEM"):       # Baseline / R / v2 hook (15_systems/freshlog_hook.py, next to this file)
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import freshlog_hook
        freshlog_hook.install_from_env()
    dep = RemoteDeploymentConfig(**{k: v for k, v in remote_deployment(a.rex_port, a.token).items() if k != "type"})
    RunReplay(traj_path=fixed, deployment=dep.get_deployment(), output_dir=Path(a.output_dir)).main()
    print("replay finished:", a.output_dir)


def trajectory_actions(trajectory, commands):
    """One replay action per recorded attempt with an action (format-error steps have none and ran nothing).

    The trajectory keeps only the shell form of each action (`edit '<search>' '<replace>'`), so the function call is
    rebuilt: a bundle command's arguments are its shell words in signature order, anything else is the bash tool. Every
    rebuilt call is turned back into the shell form with the fork's own parser and must equal the recorded action.
    Returns (actions, number of attempts whose rebuilt action differs)."""
    import re
    import shlex
    from sweagent.tools.parsing import FunctionCallingParser
    by_name = {c.name: c for c in commands}
    parser = FunctionCallingParser()
    actions, bad = [], 0
    for i, st in enumerate(trajectory):
        act = (st.get("action") or "").strip()
        if not act:
            continue
        words = None
        try:
            words = shlex.split(act)
        except ValueError:
            pass
        cmd = by_name.get(words[0]) if words else None
        if cmd is not None and cmd.name != "bash" and cmd.end_name is None:
            names = re.findall(r"{([A-Za-z0-9_-]+)}", cmd.invoke_format)
            args = dict(zip(names, words[1:]))
            name = cmd.name
        else:
            name, args = "bash", {"command": act}
        call = {"type": "function", "id": f"replay_{i}", "function": {"name": name, "arguments": json.dumps(args)}}
        try:
            rebuilt = parser._parse_tool_call(call, commands)
        except Exception as e:      # noqa: BLE001
            rebuilt = f"<{type(e).__name__}: {e}>"
        if rebuilt != act:
            bad += 1
            print(f"  attempt {i}: rebuilt {rebuilt[:120]!r} != recorded {act[:120]!r}")
        actions.append({"message": st.get("response") or st.get("thought") or "", "tool_calls": [call]})
    return actions, bad


def _norm(s):
    return "\n".join(line.rstrip() for line in (s or "").strip().splitlines())


def cmd_compare(a):
    """Step by step: is the replayed observation the recorded one? Writes compare.jsonl (one line per step, with a
    short diff when they differ) and prints the match count. Whitespace at line ends is ignored."""
    rec_all = json.loads(Path(a.recorded).read_text())["trajectory"]
    # Recorded steps with an empty action (format-error retries) are not replayed by RunReplay: drop them to align.
    rec = [s for s in rec_all if (s.get("action") or "").strip()]
    rep = [s for s in json.loads(Path(a.replayed).read_text())["trajectory"] if (s.get("action") or "").strip()]
    rows, same, same_unordered = [], 0, 0
    for i in range(max(len(rec), len(rep))):
        r = rec[i] if i < len(rec) else {}
        p = rep[i] if i < len(rep) else {}
        ro, po = _norm(r.get("observation")), _norm(p.get("observation"))
        ok = ro == po and r.get("action") == p.get("action")
        ok_unordered = sorted(ro.splitlines()) == sorted(po.splitlines()) and r.get("action") == p.get("action")
        same += ok
        same_unordered += ok_unordered
        row = {"step": i, "same": ok, "same_ignoring_line_order": ok_unordered, "action": (r.get("action") or "")[:200]}
        if not ok:
            row["action_replayed"] = (p.get("action") or "")[:200]
            row["diff"] = "\n".join(list(difflib.unified_diff(
                _norm(r.get("observation")).splitlines(), _norm(p.get("observation")).splitlines(),
                "recorded", "replayed", lineterm="", n=1))[:40])
        rows.append(row)
    Path(a.out).write_text("".join(json.dumps(x) + "\n" for x in rows))
    print(f"observations identical: {same}/{len(rows)} steps, {same_unordered}/{len(rows)} ignoring line order "
          f"(recorded {len(rec)} with an action of {len(rec_all)}, replayed {len(rep)})")


def cmd_patch(a):
    """The submitted patch of a .traj (info.submission), or the gold/test patch of the dataset row."""
    if a.traj:
        sub = (json.loads(Path(a.traj).read_text()).get("info") or {}).get("submission") or ""
    else:
        import pandas as pd
        df = pd.read_parquet(a.dataset)
        sub = df[df.instance_id == a.instance].iloc[0][a.field]
    Path(a.out).write_text(sub)
    print(f"patch written: {a.out} ({len(sub)} chars, {sub.count('diff --git')} files)")


def _row(dataset, iid):
    import pandas as pd
    df = pd.read_parquet(dataset)
    hit = df[df.instance_id == iid]
    if len(hit) != 1:
        sys.exit(f"{iid}: {len(hit)} rows in {dataset}")
    return hit.iloc[0].to_dict()


def cmd_evalprep(a):
    """eval.sh exactly as the SWE-bench harness builds it (reset test files, apply the test patch, run the tests)."""
    from swebench.harness.test_spec.test_spec import make_test_spec
    spec = make_test_spec(_row(a.dataset, a.instance))
    Path(a.out).write_text(spec.eval_script)
    print(f"eval script written: {a.out} ({len(spec.eval_script)} chars); FAIL_TO_PASS {len(spec.FAIL_TO_PASS)}, "
          f"PASS_TO_PASS {len(spec.PASS_TO_PASS)}")


def cmd_grade(a):
    """SWE-bench's own report from the test log: resolved or not, plus every test's status."""
    from swebench.harness.grading import get_eval_report
    from swebench.harness.test_spec.test_spec import make_test_spec
    spec = make_test_spec(_row(a.dataset, a.instance))
    pred = {"instance_id": a.instance, "model_name_or_path": a.label, "model_patch": Path(a.patch).read_text()}
    rep = get_eval_report(spec, pred, a.log, include_tests_status=True)
    r = rep.get(a.instance, {})
    ts = r.get("tests_status") or {}
    f2p = ts.get("FAIL_TO_PASS", {})
    p2p = ts.get("PASS_TO_PASS", {})
    # Adjusted result: tests that also fail with the GOLD patch in this environment are excluded (the same list for
    # every system). Example: astropy-7606 expects test id "test_compose_roundtrip[]", but pytest 3.3.1 in the task
    # image names it "[unit0]", so even the gold patch "fails" it. SWE-bench's own `resolved` is kept unchanged.
    # Rule (Nov 26): if the GOLD patch fails a FAIL_TO_PASS test here, the instance is reported separately and
    # left out of the resolve-rate comparison (excluding only that test could count a system resolved without it).
    excl = set()
    gold_f2p_fail = []
    g = None
    if a.label == "gold":            # grading the gold patch itself: its own failures are the exclusion list
        g = ts
    elif a.gold_report and Path(a.gold_report).is_file():
        g = json.loads(Path(a.gold_report).read_text()).get(a.instance, {}).get("tests_status") or {}
    if g is not None:
        for k in ("FAIL_TO_PASS", "PASS_TO_PASS"):
            excl |= set((g.get(k) or {}).get("failure", []))
        gold_f2p_fail = sorted((g.get("FAIL_TO_PASS") or {}).get("failure", []))
    f_bad = [t for t in f2p.get("failure", []) if t not in excl]
    p_bad = [t for t in p2p.get("failure", []) if t not in excl]
    applied = bool(r.get("patch_successfully_applied"))
    r["resolved_excluding_gold_failures"] = applied and not f_bad and not p_bad and bool(f2p.get("success"))
    r["excluded_tests_gold_failures"] = sorted(excl)
    r["gold_fails_fail_to_pass"] = gold_f2p_fail
    r["instance_in_resolve_rate"] = not gold_f2p_fail
    Path(a.out).write_text(json.dumps(rep, indent=1))
    print(f"grade {a.label}: resolved={r.get('resolved')} adjusted={r['resolved_excluding_gold_failures']} "
          f"in_resolve_rate={r['instance_in_resolve_rate']} (gold fails {len(gold_f2p_fail)} F2P) "
          f"(excluded {len(excl)} gold-failing tests) patch_applied={r.get('patch_successfully_applied')} "
          f"F2P pass {len(f2p.get('success', []))}/{len(f2p.get('success', [])) + len(f2p.get('failure', []))} "
          f"P2P pass {len(p2p.get('success', []))}/{len(p2p.get('success', [])) + len(p2p.get('failure', []))}")


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("config")
    for k in ("--recorded", "--out", "--rex-port", "--token", "--api-base", "--output-dir"):
        p.add_argument(k, required=True)
    p.add_argument("--seed", default=None)
    p.add_argument("--max-tokens", default=None)
    p = sp.add_parser("replay")
    for k in ("--traj", "--rex-port", "--token", "--workdir", "--output-dir"):
        p.add_argument(k, required=True)
    p.add_argument("--all-attempts", action="store_true", help="replay every attempt of the trajectory (failed edits too)")
    p = sp.add_parser("compare")
    for k in ("--recorded", "--replayed", "--out"):
        p.add_argument(k, required=True)
    p = sp.add_parser("patch")
    p.add_argument("--out", required=True)
    p.add_argument("--traj")
    p.add_argument("--dataset")
    p.add_argument("--instance")
    p.add_argument("--field", default="patch")
    p = sp.add_parser("evalprep")
    for k in ("--dataset", "--instance", "--out"):
        p.add_argument(k, required=True)
    p = sp.add_parser("grade")
    for k in ("--dataset", "--instance", "--patch", "--log", "--label", "--out"):
        p.add_argument(k, required=True)
    p.add_argument("--gold-report", default=None, help="report_gold.json: exclude tests that fail with the gold patch")
    a = ap.parse_args()
    {"config": cmd_config, "replay": cmd_replay, "compare": cmd_compare, "patch": cmd_patch,
     "evalprep": cmd_evalprep, "grade": cmd_grade}[a.cmd](a)


if __name__ == "__main__":
    main()
