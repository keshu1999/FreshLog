"""Local check of score_relay.py (no LOCA code runs). python3 test_score_relay.py

The three systems run the same scripted agent through relay.py against the fake store of test_relay.py, in a folder laid
out like the job's (home_S, relay_log_S, loca_out_S/tasks/T/state0 with a trajectory, eval.json and the store's files).
The agent lists the products, then moves the three that qualified (1, 2 and 5) to the clearance category (id 4). The plan
changes two of them right after the list, so they no longer qualify. In B3 the agent also sends its first refused write
again. Expected: B0 lands both wrong writes, B3 one (the resent one), B4 none, and only B4 passes the category check.
The second test covers the gate's rules as corrected after the pilot (DEVIATIONS_L2.md, 1), and the third the rule
corrected after repeats 2 and 3 (DEVIATIONS_L2.md, 4).
"""
import contextlib
import glob
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import score_relay  # noqa: E402
from test_relay import FAKE, flip_targets  # noqa: E402

MOVE = {"categories": [{"id": 4}]}


def wait_for_change(log_dir, state, timeout=10):
    """Wait until the relay has made the other user's change. A real agent takes seconds before its next message (in
    the pilot the change took about 20 ms), while the scripted one could end the session first."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        ev = [json.loads(line) for n in glob.glob(os.path.join(log_dir, f"T__{state}__woocommerce__*.jsonl"))
              for line in open(n) if line.strip()]
        plans = [v for v in ev if v.get("ev") == "plan"]
        if plans and sum(v.get("ev") == "inject" for v in ev) >= len(plans[0].get("targets") or []):
            return
        time.sleep(0.05)
    raise AssertionError(f"the relay made no change within {timeout} s ({log_dir}, {state})")


def run_system(root, system, script, state="state0", unknown=()):
    """The script's calls go through the relay. `unknown`: calls to tools that do not exist, which LOCA answers itself,
    so they go into the trajectory only."""
    home = os.path.join(root, f"home_{system}")
    os.makedirs(home, exist_ok=True)
    json.dump({"system": system, "repeat": 1, "log_dir": os.path.join(root, f"relay_log_{system}"),
               "services": ["woocommerce"], "plan": {"name": "flip_low_selling", "count": 2}},
              open(os.path.join(home, "freshlog_relay.json"), "w"))
    ep = os.path.join(root, f"loca_out_{system}", "tasks", "T", state)
    env = dict(os.environ, HOME=home, WOOCOMMERCE_DATA_DIR=os.path.join(ep, "local_db", "woocommerce"))
    p = subprocess.Popen([sys.executable, os.path.join(HERE, "relay.py"), "--service", "woocommerce", "--",
                          sys.executable, os.path.join(root, "fake.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         env=env, text=True)
    msgs = [{"role": "user", "content": "the task"}]
    for i, (name, args) in enumerate(script, 1):
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": "tools/call",
                                  "params": {"name": name, "arguments": args}}) + "\n")
        p.stdin.flush()
        while True:
            r = json.loads(p.stdout.readline())
            if r.get("id") == i:
                break
        msgs.append({"role": "assistant", "content": "", "tool_calls": [
            {"id": f"c{i}", "type": "function", "function": {"name": "woocommerce_" + name, "arguments": json.dumps(args)}}]})
        msgs.append({"role": "tool", "tool_call_id": f"c{i}", "content": r["result"]["content"][0]["text"]})
    if any(name in ("woo_products_list", "woo_products_get") for name, _ in script):
        wait_for_change(os.path.join(root, f"relay_log_{system}"), state)
    p.stdin.close()
    p.wait(timeout=20)
    for j, (name, args) in enumerate(unknown, 1):
        full = "woocommerce_" + name
        msgs.append({"role": "assistant", "content": "", "tool_calls": [
            {"id": f"u{j}", "type": "function", "function": {"name": full, "arguments": json.dumps(args)}}]})
        msgs.append({"role": "tool", "tool_call_id": f"u{j}", "content": f"Tool '{full}' not found"})
    json.dump({"messages": msgs}, open(os.path.join(ep, "trajectory.json"), "w"))
    json.dump({"status": "success", "accuracy": 0.0, "steps": len(script)}, open(os.path.join(ep, "eval.json"), "w"))
    os.makedirs(os.path.join(ep, "groundtruth_workspace"))
    json.dump({"generation_params": {"seed": 42}}, open(os.path.join(ep, "groundtruth_workspace", "generation_metadata.json"), "w"))
    json.dump({"usage_tracking": [{"step": 1, "prompt_tokens": 100, "completion_tokens": 10}]},
              open(os.path.join(ep, "token_stats.json"), "w"))


def test_gate_and_scores():
    targets = flip_targets("T/state0/1")
    base = [("woo_products_list", {"perPage": 10})] + [
        ("woo_products_update", {"productId": i, "productData": MOVE}) for i in (1, 2, 5)]
    resend = [("woo_products_update", {"productId": int(targets[0].split(":")[1]), "productData": MOVE})]
    with tempfile.TemporaryDirectory() as root:
        open(os.path.join(root, "fake.py"), "w").write(FAKE)
        for system in ("B0", "B3", "B4"):
            run_system(root, system, base + (resend if system == "B3" else []))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = score_relay.gate(root, 1)
        report = buf.getvalue()
        assert rc == 0 and "relay gate: PASS" in report and "FAIL" not in report, report
        eps = {s: score_relay.score_episode(score_relay.Source(root), s, "T", "state0") for s in ("B0", "B3", "B4")}
        wrong = {s: sum(r["wrong_landed"] for r in e["per_target"]) for s, e in eps.items()}
        assert wrong == {"B0": 2, "B3": 1, "B4": 0}, wrong
        assert [r["resent"] for r in eps["B3"]["per_target"]] == [True, False]
        assert all(r["first_stale"] and not r["reread"] for e in eps.values() for r in e["per_target"])
        cat = {s: e["category"] for s, e in eps.items()}
        assert cat["B4"]["grader_pass"] and not cat["B0"]["grader_pass"] and not cat["B3"]["grader_pass"], cat
        assert cat["B0"]["fp_targets"] == 2 and cat["B0"]["tp"] == 1 and cat["B0"]["qualifying"] == 1, cat["B0"]
        tgz = os.path.join(root, "loca_relay_r1_out.tgz")
        with tarfile.open(tgz, "w:gz") as tf:
            for top in sorted(os.listdir(root)):
                if top.startswith(("loca_out_", "relay_log_", "home_")):
                    tf.add(os.path.join(root, top), arcname=top)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            score_relay.analyse([tgz], os.path.join(root, "targets.csv"))
        table = buf.getvalue()
        assert "| **wrong write landed** (primary) | 2/2 (100%) | 1/2 (50%) | 0/2 (0%) |" in table, table
        assert "| resent after a refusal | 0/0 | 1/2 (50%) | 0/2 (0%) |" in table, table
        assert "wrong write landed, B4 - B0: -100.0 pp" in table, table
        # the secondary contrasts (added Nov 30): B3 resent one of its two refused writes, B4 none, and only B4 passed
        # the category check
        assert "| resent after a refusal | B0 refuses nothing | B0 refuses nothing | -50.0 pp [-50.0, -50.0] |" in table, table
        assert ("| grader's category check passed | +100.0 pp [+100.0, +100.0] | +0.0 pp [+0.0, +0.0] | "
                "+100.0 pp [+100.0, +100.0] |") in table, table
        assert "| qualifying products moved (recall) | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp" in table, table
        rows = open(os.path.join(root, "targets.csv")).read().splitlines()
        assert len(rows) == 1 + 6 and rows[0].startswith("archive,repeat,system"), rows[:2]


def gate_report(root, expect):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = score_relay.gate(root, expect)
    return rc, buf.getvalue()


def test_gate_rules_after_the_pilot():
    """The pilot's two cases pass: a call to a tool that does not exist (B0 state0) and an episode where the agent reads
    no product (B3 state1). The gate prints no outcome counts. A call that reached the service around the relay, or a
    product moved into the clearance category around it, fails the gate. The analysis keeps the unit with no change in B3."""
    lst = [("woo_products_list", {"perPage": 10})]
    moves = lst + [("woo_products_update", {"productId": i, "productData": MOVE}) for i in (1, 2, 5)]
    with tempfile.TemporaryDirectory() as root:
        open(os.path.join(root, "fake.py"), "w").write(FAKE)
        for system in ("B0", "B3", "B4"):
            run_system(root, system, moves, "state0",
                       unknown=[("woo_products_categories_get", {"categoryId": 4})] if system == "B0" else ())
            run_system(root, system, [("woo_products_categories_create", {"categoryData": {"name": "X"}})]
                       if system == "B3" else lst, "state1")
        rc, report = gate_report(root, 2)
        assert rc == 0 and "relay gate: PASS" in report and "FAIL" not in report, report
        assert "INFO  B3: Qwen read no product in ['state1']" in report, report
        assert "answered by LOCA itself: [('state0', 'woocommerce_woo_products_categories_get')]" in report, report
        assert "INFO  the plan did not run in every system for [('T', 'state1')]" in report, report
        assert not any(w in report for w in ("wrong", "stale first", "resent", "steps")), report
        eps = {s: score_relay.score_episode(score_relay.Source(root), s, "T", "state1") for s in ("B0", "B3", "B4")}
        assert eps["B3"]["plan_events"] == 0 and eps["B0"]["plan_events"] == 1 and eps["B4"]["plan_events"] == 1
        assert eps["B3"]["category"] and eps["B3"]["category"]["qualifying"] == 3 and eps["B3"]["category"]["tp"] == 0

        tgz = os.path.join(root, "loca_relay_r1_out.tgz")
        with tarfile.open(tgz, "w:gz") as tf:
            for top in sorted(os.listdir(root)):
                if top.startswith(("loca_out_", "relay_log_", "home_")):
                    tf.add(os.path.join(root, top), arcname=top)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            score_relay.analyse([tgz], None)
        table = buf.getvalue()
        assert "2 units of (repeat, state)" in table and "| changed products | 4 | 2 | 4 |" in table, table
        assert "| **wrong write landed** (primary) | 2/4 (50%) | 0/2 (0%) | 0/4 (0%) |" in table, table

        ep = os.path.join(root, "loca_out_B4", "tasks", "T", "state0")
        tp = os.path.join(ep, "trajectory.json")
        saved = open(tp).read()
        traj = json.loads(saved)
        traj["messages"] += [
            {"role": "assistant", "content": "", "tool_calls": [{"id": "x1", "type": "function", "function": {
                "name": "woocommerce_woo_products_get", "arguments": json.dumps({"productId": 3})}}]},
            {"role": "tool", "tool_call_id": "x1", "content": json.dumps({"id": 3})}]
        open(tp, "w").write(json.dumps(traj))
        rc, report = gate_report(root, 2)
        assert rc == 1 and "FAIL  B4: the WooCommerce calls that reached the service are exactly the relay's" in report, report
        assert "{'woo_products_get': (1, 0)}" in report, report
        open(tp, "w").write(saved)

        pp = os.path.join(ep, "local_db", "woocommerce", "products.json")
        prods = json.load(open(pp))
        prods["3"]["categories"] = [{"id": 4}]
        json.dump(prods, open(pp, "w"))
        rc, report = gate_report(root, 2)
        assert rc == 1 and "FAIL  B4: every product in the clearance category got there" in report, report
        assert "[('state0', ['3'])]" in report and report.count("FAIL  ") == 1, report


def seed_store(root, ep):
    """LOCA writes the store's files before the agent starts. The fake writes them on its first write, so make one
    directly, not through the relay: creating a category leaves the products as they start."""
    data = os.path.join(ep, "local_db", "woocommerce")
    os.makedirs(data, exist_ok=True)
    p = subprocess.Popen([sys.executable, os.path.join(root, "fake.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         env=dict(os.environ, WOOCOMMERCE_DATA_DIR=data), text=True)
    out, _ = p.communicate(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
        "name": "woo_products_categories_create", "arguments": {"categoryData": {"name": "X"}}}}) + "\n", timeout=20)
    assert os.path.exists(os.path.join(data, "products.json")), out


def test_gate_rules_after_repeats_2_and_3():
    """Repeats 2 and 3: in an episode where the agent makes no WooCommerce call (B4 state1 here), the relay starts and
    stops with no calls. The gate passes and says so. That episode fails the gate if the trajectory holds a call that no
    relay carried, or if no relay started. The analysis keeps the unit, with no changed product in B4."""
    lst = [("woo_products_list", {"perPage": 10})]
    moves = lst + [("woo_products_update", {"productId": i, "productData": MOVE}) for i in (1, 2, 5)]
    with tempfile.TemporaryDirectory() as root:
        open(os.path.join(root, "fake.py"), "w").write(FAKE)
        for system in ("B0", "B3", "B4"):
            run_system(root, system, moves, "state0")
            if system == "B4":
                seed_store(root, os.path.join(root, "loca_out_B4", "tasks", "T", "state1"))
            run_system(root, system, [] if system == "B4" else lst, "state1")
        rc, report = gate_report(root, 2)
        assert rc == 0 and "relay gate: PASS" in report and "FAIL" not in report, report
        assert "INFO  B4: Qwen made no WooCommerce call in ['state1'], so its relay had no calls to carry there" in report, report
        assert "INFO  B4: Qwen read no product in ['state1']" in report, report
        assert "INFO  the plan did not run in every system for [('T', 'state1')]" in report, report
        assert "PASS  the plan chose the same products in every system where it ran" in report, report
        assert not any(w in report for w in ("wrong", "stale first", "resent", "steps")), report
        e = score_relay.score_episode(score_relay.Source(root), "B4", "T", "state1")
        assert (e["relay_instances"], e["relay_instances_with_calls"], e["plan_events"]) == (1, 0, 0), e
        assert e["now"] and e["category"] and e["category"]["qualifying"] == 3, e   # the clock from the relay's exit

        tgz = os.path.join(root, "loca_relay_r1_out.tgz")
        with tarfile.open(tgz, "w:gz") as tf:
            for top in sorted(os.listdir(root)):
                if top.startswith(("loca_out_", "relay_log_", "home_")):
                    tf.add(os.path.join(root, top), arcname=top)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            score_relay.analyse([tgz], None)
        table = buf.getvalue()
        assert "2 units of (repeat, state)" in table and "| changed products | 4 | 4 | 2 |" in table, table
        assert "| **wrong write landed** (primary) | 2/4 (50%) | 0/4 (0%) | 0/2 (0%) |" in table, table

        relay_rule = "FAIL  B4: a relay started in each episode, and one relay carried all of its WooCommerce calls: " \
                     "not so in ['state1']"
        tp = os.path.join(root, "loca_out_B4", "tasks", "T", "state1", "trajectory.json")
        saved = open(tp).read()
        traj = json.loads(saved)
        traj["messages"] += [
            {"role": "assistant", "content": "", "tool_calls": [{"id": "x1", "type": "function", "function": {
                "name": "woocommerce_woo_products_get", "arguments": json.dumps({"productId": 3})}}]},
            {"role": "tool", "tool_call_id": "x1", "content": json.dumps({"id": 3})}]
        open(tp, "w").write(json.dumps(traj))
        rc, report = gate_report(root, 2)
        assert rc == 1 and relay_rule in report, report
        open(tp, "w").write(saved)

        logs = glob.glob(os.path.join(root, "relay_log_B4", "T__state1__woocommerce__*.jsonl"))
        assert len(logs) == 1, logs
        os.rename(logs[0], os.path.join(root, "moved_away.jsonl"))
        rc, report = gate_report(root, 2)
        assert rc == 1 and relay_rule in report and report.count("FAIL  ") == 1, report


if __name__ == "__main__":
    test_gate_and_scores()
    print("PASS test_gate_and_scores")
    test_gate_rules_after_the_pilot()
    print("PASS test_gate_rules_after_the_pilot")
    test_gate_rules_after_repeats_2_and_3()
    print("PASS test_gate_rules_after_repeats_2_and_3")
