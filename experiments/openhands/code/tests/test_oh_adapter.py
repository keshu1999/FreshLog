"""Checks for code/oh_adapter.py on small synthetic parquet files in both dataset layouts.

Needs pyarrow (skipped without it). From experiments/openhands/:
    python3 code/tests/test_oh_adapter.py
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import oh_adapter   # noqa: E402

P = "/workspace/proj__proj__1.0/pkg/mod.py"
VIEW = f"Here's the result of running `cat -n` on {P}:\n     1\ta = 1\n     2\tb = 2\n"
OK = f"The file {P} has been edited. Here's the result of running `cat -n` on a snippet of {P}:\n     1\ta = 2\n"
FAIL = f"ERROR:\nNo replacement was performed, old_str `a = 1` did not appear verbatim in {P}."


def tc(i, name, **args):
    return {"id": f"c{i}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def traj(stale=True, extra=0):
    """system, user, then tool calls: view, a successful edit, (a stale repeat of the same old_str), extra bash calls."""
    calls = [(tc(1, "str_replace_editor", command="view", path=P), VIEW),
             (tc(2, "str_replace_editor", command="str_replace", path=P, old_str="a = 1", new_str="a = 2"), OK)]
    if stale:
        calls.append((tc(3, "str_replace_editor", command="str_replace", path=P, old_str="a = 1", new_str="a = 3"), FAIL))
    calls += [(tc(10 + k, "execute_bash", command="ls"), "pkg") for k in range(extra)]
    calls.append((tc(99, "finish", message="done"), ""))
    msgs = [{"role": "system", "content": "sys", "tool_calls": None, "tool_call_id": None, "name": None},
            {"role": "user", "content": "fix it", "tool_calls": None, "tool_call_id": None, "name": None}]
    for call, obs in calls:
        msgs.append({"role": "assistant", "content": "", "tool_calls": [call], "tool_call_id": None, "name": None})
        msgs.append({"role": "tool", "content": obs, "tool_calls": None, "tool_call_id": call["id"],
                     "name": call["function"]["name"]})
    return msgs


def write_parquet(path, rows):
    import pyarrow as pa
    import pyarrow.parquet as pq
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows), path)


def run_pipeline(tmp, dataset, longest, per_group=0):
    out, raw, det = (os.path.join(tmp, x) for x in ("sel", f"raw/{dataset}", "det"))
    pq = os.path.join(tmp, "pq")
    args = ["select", "--dataset", dataset, "--parquet", pq, "--out", out, "--longest", str(longest)]
    oh_adapter.main(args + (["--per-group", str(per_group)] if per_group else []))
    oh_adapter.main(["convert", "--dataset", dataset, "--parquet", pq, "--selection", f"{out}/selection.txt", "--raw", raw])
    oh_adapter.main(["run", "--dataset", dataset, "--raw", raw, "--out", det])
    rc = oh_adapter.main(["check", "--raw", raw, "--out", f"{det}/check.json"])
    return out, raw, det, rc


def test_swe_rebench_layout():
    with tempfile.TemporaryDirectory() as tmp:
        rows = [{"trajectory_id": f"t{i}", "instance_id": f"proj__proj-{i}", "repo": "proj/proj", "resolved": i % 2,
                 "trajectory": traj(stale=i != 2, extra=2 * i)} for i in range(5)]
        # two files, as HF shards them; a row id with a slash must become a safe file name
        write_parquet(os.path.join(tmp, "pq/data/train-00000.parquet"), rows[:3])
        write_parquet(os.path.join(tmp, "pq/data/train-00001.parquet"), rows[3:] + [
            {"trajectory_id": "x/y", "instance_id": "i", "repo": "proj/proj", "resolved": 0, "trajectory": traj(extra=0)}])
        out, raw, det, rc = run_pipeline(tmp, "swe_rebench_oh", longest=3)
        assert open(f"{out}/selection.txt").read().split() == ["t2", "t3", "t4"]   # longest three (most bash calls)
        assert sorted(os.listdir(raw)) == ["results.json", "t2.json", "t3.json", "t4.json"]
        assert json.load(open(f"{raw}/results.json")) == {"resolved": ["t3"]}
        assert "x_y" in open(f"{out}/index.csv").read()
        m = json.load(open(f"{raw}/t3.json"))
        assert "tool_calls" not in m[0] and m[2]["tool_calls"][0]["function"]["name"] == "str_replace_editor"
        summ = [json.loads(x) for x in open(f"{det}/summary.jsonl")]
        assert len(summ) == 3 and {s["resolved"] for s in summ} == {True, False}
        stale = [json.loads(x) for x in open(f"{det}/stale.jsonl")]
        flagged = {s.get("traj_id") or s.get("trajectory") or s.get("id") for s in stale}
        assert len(stale) == 2, stale              # t3 and t4 repeat a replaced old_str; t2 does not
        ck = json.load(open(f"{det}/check.json"))
        assert rc == 0 and ck["parse_rate"] == 1.0 and not ck["sre_calls_unmapped"], ck
        assert ck["sre_events_by_subcommand"] == {"sre_str_replace": 5, "sre_view": 3}, ck
        print("   flagged:", sorted(map(str, flagged)))


def test_swegym_layout_and_json_string_messages():
    with tempfile.TemporaryDirectory() as tmp:
        rows = []
        for run, n in (("runA", 3), ("runB", 2), ("runC", 1)):
            for k in range(n):
                rows.append({"instance_id": f"proj__proj-{k}", "run_id": run, "resolved": False,
                             "messages": json.dumps(traj(extra=k))})   # messages stored as a JSON string
        # the same instance twice in one run (as in the real SWE-Gym data): the second becomes __dup2
        rows.append({"instance_id": "proj__proj-0", "run_id": "runA", "resolved": True, "messages": json.dumps(traj(extra=9))})
        write_parquet(os.path.join(tmp, "pq/train.parquet"), rows)
        out, raw, det, rc = run_pipeline(tmp, "swegym_oh", longest=1, per_group=2)
        # the longest run per run_id, for the 2 largest run_ids
        assert open(f"{out}/selection.txt").read().split() == ["proj__proj-0__runA__dup2", "proj__proj-1__runB"]
        assert json.load(open(f"{raw}/results.json")) == {"resolved": ["proj__proj-0__runA__dup2"]}
        assert rc == 0


def test_random_sample():
    with tempfile.TemporaryDirectory() as tmp:
        rows = [{"trajectory_id": f"t{i:02d}", "repo": "p/p", "resolved": 0, "trajectory": traj(extra=i % 3)} for i in range(40)]
        write_parquet(os.path.join(tmp, "pq/a.parquet"), rows)
        out = os.path.join(tmp, "sel")
        oh_adapter.main(["select", "--dataset", "swe_rebench_oh", "--parquet", f"{tmp}/pq", "--out", out, "--random", "10"])
        a = open(f"{out}/selection.txt").read().split()
        oh_adapter.main(["select", "--dataset", "swe_rebench_oh", "--parquet", f"{tmp}/pq", "--out", out, "--random", "10"])
        assert len(a) == 10 and a == open(f"{out}/selection.txt").read().split()   # seed 0: the same draw again


def test_detector_flags_a_duplicate_in_openhands_format():
    # R0 found 0 duplicate flags in 1,100 runs; this shows the detector can flag one in OpenHands format, so that
    # zero is a finding, not a blind spot. (Added lines of 8 characters or fewer are ignored by fstale on purpose.)
    oh_adapter._fstale()
    from fstale.detect import detect
    from fstale.parse_openhands import parse
    line = "result = compute(value)"
    shown = lambda *ls: (f"The file {P} has been edited. Here's the result of running `cat -n` on a snippet of {P}:\n"
                         + "".join(f"     {i}\t{x}\n" for i, x in enumerate(ls, 1)))
    calls = [(tc(1, "str_replace_editor", command="view", path=P), VIEW)] + [
        (tc(k, "str_replace_editor", command="str_replace", path=P, old_str="a = 1", new_str="a = 1\n" + line), obs)
        for k, obs in ((2, shown("a = 1", line, "b = 2")), (3, shown("a = 1", line, line, "b = 2")))]
    msgs = [{"role": "user", "content": "x"}]
    for c, o in calls:
        msgs += [{"role": "assistant", "content": "", "tool_calls": [c]}, {"role": "tool", "content": o, "tool_call_id": c["id"]}]
    with tempfile.TemporaryDirectory() as tmp:
        json.dump(msgs, open(f"{tmp}/d.json", "w"))
        ev, meta = parse(f"{tmp}/d.json")
        r = detect(ev, meta, "d", "test")
    assert [(s["step"], s["consequence"]) for s in r["stale"]] == [(2, "silent_duplicate_edit")], r["stale"]


def test_reused_call_ids_get_their_own_reply():
    # SWE-Gym reuses tool_call ids. The detector the experiments ran (8bd65c1) matched replies by id, so without unique
    # ids call 2 got call 3's reply
    m = traj()   # view (ok), edit (ok), stale repeat (fails)
    for x in m:
        if x.get("tool_calls"):
            x["tool_calls"][0]["id"] = "same"
        if x.get("role") == "tool":
            x["tool_call_id"] = "same"
    fixed = oh_adapter.unique_call_ids(json.loads(json.dumps(m)))
    pairs = {tc["id"]: None for x in fixed if x.get("tool_calls") for tc in x["tool_calls"]}
    assert len(pairs) == 4                                   # 4 calls, 4 different ids
    replies = {x["tool_call_id"]: x["content"] for x in fixed if x.get("role") == "tool"}
    calls = [tc for x in fixed if x.get("tool_calls") for tc in x["tool_calls"]]
    assert replies[calls[1]["id"]] == OK and replies[calls[2]["id"]] == FAIL
    oh_adapter._fstale()
    from fstale.parse_openhands import parse
    with tempfile.TemporaryDirectory() as tmp:
        json.dump(m, open(f"{tmp}/bad.json", "w"))
        json.dump(fixed, open(f"{tmp}/good.json", "w"))
        bad = [e["edit"]["status"] for e in parse(f"{tmp}/bad.json")[0] if e["edit"]]
        good = [e["edit"]["status"] for e in parse(f"{tmp}/good.json")[0] if e["edit"]]
    # At 8bd65c1 the raw file gave ["error", "error"]. The parser now pairs each call with the reply that follows it,
    # so both files parse the same.
    assert good == ["ok", "not_found"] and bad == good, (bad, good)
    unchanged = traj()
    assert oh_adapter.unique_call_ids(json.loads(json.dumps(unchanged))) == unchanged   # unique ids: untouched


def test_check_separates_model_errors_from_parser_errors():
    with tempfile.TemporaryDirectory() as tmp:
        raw = os.path.join(tmp, "raw", "swe_rebench_oh")
        os.makedirs(raw)
        m = traj()
        m[4]["tool_calls"][0]["function"]["arguments"] = "{not json"   # a str_replace_editor call with broken args
        json.dump(m, open(f"{raw}/t.json", "w"))
        rc = oh_adapter.main(["check", "--raw", raw, "--out", f"{tmp}/check.json"])
        ck = json.load(open(f"{tmp}/check.json"))
        # broken JSON from the model: kept by the parser as event "sre_" with a parse error; the check counts it as
        # the model's invalid call, not a parser failure
        assert ck["parse_rate"] == 1.0 and ck["sre_calls_unmapped"] == [], ck
        assert ck["sre_calls_invalid_by_model"] == 1 and ck["sre_events_by_subcommand"].get("sre_") == 1, ck
        assert rc == 0
        # a model-invented subcommand ("search") is also the model's error
        m2 = traj()
        m2[4]["tool_calls"][0]["function"]["arguments"] = json.dumps({"command": "search", "path": P})
        json.dump(m2, open(f"{raw}/t.json", "w"))
        oh_adapter.main(["check", "--raw", raw, "--out", f"{tmp}/check.json"])
        ck = json.load(open(f"{tmp}/check.json"))
        assert ck["sre_calls_invalid_by_model"] == 1 and ck["sre_calls_unmapped"] == [], ck


if __name__ == "__main__":
    try:
        import pyarrow  # noqa: F401
    except ImportError:
        print("SKIP: pyarrow not installed")
        raise SystemExit(0)
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print("PASS", name)
        except AssertionError as e:
            failed += 1
            print("FAIL", name, e)
    print(f"{len(tests) - failed}/{len(tests)} passed")
    raise SystemExit(1 if failed else 0)
