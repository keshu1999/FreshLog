"""Local checks for relay.py against a fake MCP service (no LOCA code runs). python3 test_relay.py

The fake service speaks MCP's stdio framing (one JSON-RPC message per line). It keeps five WooCommerce products shaped
like FilterLowSellingProducts' (date_created, regular_price, categories, meta_data with the sales counters and the
product_type label) and answers woo_products_list / get / update / batch_update, bigquery_run_query (an echo),
ping_client (sends the client a request first) and calls (every call it received, so a test can see what reached it).
Like LOCA's service, it saves the store to $WOOCOMMERCE_DATA_DIR on every write.
"""
import glob
import json
import os
import random
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from relay import classify, describe_change, sql_keys   # noqa: E402

FAKE = r'''
import json, os, sys
from datetime import datetime, timedelta
now = datetime.now()
def prod(i, name, days, s30, price):
    low = days > 90 and s30 < 10
    return {"id": i, "name": name, "date_created": (now - timedelta(days=days)).isoformat(),
            "date_modified": now.isoformat(), "regular_price": price, "categories": [],
            "meta_data": [{"key": "product_type", "value": "low_selling" if low else "normal_selling"},
                          {"key": "sales_last_30_days", "value": str(s30)}, {"key": "_sales_last_30_days", "value": str(s30)},
                          {"key": "total_sales", "value": str(s30 + 20)}, {"key": "_total_sales", "value": str(s30 + 20)}]}
products = {1: prod(1, "A", 200, 3, "5"), 2: prod(2, "B", 150, 1, "20"), 3: prod(3, "C", 120, 50, "7"),
            4: prod(4, "D", 30, 0, "9"), 5: prod(5, "E", 300, 9, "11")}
calls = []
DATA = os.environ.get("WOOCOMMERCE_DATA_DIR")
def save():                      # like LOCA's service: the store's files are rewritten on every write
    if DATA:
        os.makedirs(DATA, exist_ok=True)
        json.dump({str(k): v for k, v in products.items()}, open(os.path.join(DATA, "products.json"), "w"))
        json.dump({"4": {"id": 4, "name": "Outlet/Clearance"}}, open(os.path.join(DATA, "categories.json"), "w"))
save()
def out(m):
    sys.stdout.write(json.dumps(m) + "\n"); sys.stdout.flush()
def reply(i, text):
    out({"jsonrpc": "2.0", "id": i, "result": {"content": [{"type": "text", "text": text}], "isError": False}})
for line in sys.stdin:
    m = json.loads(line)
    if m.get("method") == "initialize":
        out({"jsonrpc": "2.0", "id": m["id"], "result": {"protocolVersion": "2025-03-26", "capabilities": {}}}); continue
    if m.get("method") != "tools/call":
        continue
    n, a = m["params"]["name"], m["params"].get("arguments") or {}
    calls.append(n + " " + json.dumps(a, sort_keys=True))
    if n == "woo_products_list":
        per, page = int(a.get("perPage", 10)), int(a.get("page", 1))
        reply(m["id"], json.dumps([products[k] for k in sorted(products)][(page - 1) * per: page * per], indent=2))
    elif n == "woo_products_get":
        p = products.get(int(a["productId"]))
        reply(m["id"], json.dumps(p, indent=2) if p else "Error: Product not found")
    elif n == "woo_products_update":
        p = products[int(a["productId"])]
        p.update(a.get("productData") or {}); p["date_modified"] = datetime.now().isoformat(); save()
        reply(m["id"], json.dumps(p, indent=2))
    elif n == "woo_products_batch_update":
        res = {"create": [], "update": [], "delete": []}
        for u in a.get("update") or []:
            u = dict(u); p = products[int(u.pop("id"))]; p.update(u); res["update"].append(p)
        save(); reply(m["id"], json.dumps(res))
    elif n == "bigquery_run_query":
        reply(m["id"], "ok: " + a["query"][:60])
    elif n == "ping_client":
        out({"jsonrpc": "2.0", "id": 1, "method": "roots/list"}); reply(m["id"], "pinged")
    elif n == "calls":
        reply(m["id"], json.dumps(calls))
    else:
        reply(m["id"], "Error: unknown tool")
'''


def session(cfg, service, script, task="T", state="state0", relayed=True):
    """Run the relay around the fake service and send the script's calls (cfg None: no settings file).
    Returns (replies by request id, other lines the client received, the relay's log events)."""
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, "fake.py"), "w").write(FAKE)
        if cfg is not None:
            cfg = dict(cfg, log_dir=os.path.join(d, "logs"))
            json.dump(cfg, open(os.path.join(d, "freshlog_relay.json"), "w"))
        env = dict(os.environ, HOME=d)
        env[service.upper() + "_DATA_DIR"] = f"{d}/loca_out/tasks/{task}/{state}/local_db/{service}"
        p = subprocess.Popen([sys.executable, os.path.join(HERE, "relay.py"), "--service", service, "--",
                              sys.executable, os.path.join(d, "fake.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             env=env, text=True)
        replies, other = {}, []

        def send(i, method, params=None):
            p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params or {}}) + "\n")
            p.stdin.flush()
            while True:
                r = json.loads(p.stdout.readline())
                if r.get("id") == i and "method" not in r:
                    replies[i] = r
                    return r
                other.append(r)

        send(0, "initialize")
        for i, (name, args) in enumerate(script, 1):
            send(i, "tools/call", {"name": name, "arguments": args})
        send(99, "tools/call", {"name": "calls", "arguments": {}})
        p.stdin.close()
        p.wait(timeout=20)
        files = sorted(glob.glob(os.path.join(d, "logs", "*.jsonl")))
        if cfg is not None and relayed:
            assert len(files) == 1 and os.path.basename(files[0]).startswith(f"{task}__{state}__{service}__"), files
        log = [json.loads(x) for f in files for x in open(f)]
    return replies, other, log


def text(r):
    return "".join(c.get("text", "") for c in r["result"]["content"])


def events(log, ev, **match):
    return [x for x in log if x["ev"] == ev and all(x.get(k) == v for k, v in match.items())]


PRICE_INJ = [{"id": "price-2", "key": "products:2",
              "call": {"name": "woo_products_update", "arguments": {"productId": 2, "productData": {"regular_price": "10"}}}}]
PRICE_SCRIPT = [("woo_products_list", {"perPage": 10}),
                ("woo_products_update", {"productId": 2, "productData": {"categories": [{"id": 4}]}}),
                ("woo_products_update", {"productId": 2, "productData": {"categories": [{"id": 5}]}}),
                ("woo_products_update", {"productId": 1, "productData": {"categories": [{"id": 4}]}})]


def test_classify_and_sql():
    assert sql_keys("SELECT a FROM `local-project.shop.orders` o JOIN shop.items i ON o.id = i.oid") == (
        "read", ["table:shop.items", "table:shop.orders"], [])
    assert sql_keys("-- note\nUPDATE `p.shop.orders` SET s = 'from x' WHERE id IN (SELECT id FROM shop.flags)") == (
        "write", ["table:shop.flags"], ["table:shop.orders"])
    assert sql_keys("CREATE OR REPLACE TABLE ds.t AS SELECT * FROM ds.src") == ("write", ["table:ds.src"], ["table:ds.t"])
    assert sql_keys("insert into ds.t values (1)") == ("write", [], ["table:ds.t"])
    assert classify("woocommerce", "woo_products_get", {"productId": 3}) == ("read", ["products:3"], [])
    assert classify("woocommerce", "woocommerce_woo_orders_update", {"orderId": 7}) == ("write", [], ["orders:7"])
    assert classify("woocommerce", "woo_orders_notes_create", {"orderId": 7}) == ("write", [], ["orders:7"])
    assert classify("woocommerce", "woo_products_categories_create", {"name": "x"}) == ("other", [], [])
    assert classify("woocommerce", "woo_products_categories_list", {}) == ("other", [], [])
    assert classify("woocommerce", "woo_products_batch_update", {"update": [{"id": 4}, {"id": 5}], "delete": [6]}) == (
        "write", [], ["products:4", "products:5", "products:6"])
    assert classify("google_cloud", "bigquery_load_csv_data", {"dataset_id": "DS", "table_id": "T"}) == (
        "write", [], ["table:ds.t"])
    assert classify("google_sheet", "update_cells", {"spreadsheet_id": "s1", "sheet": "BOM"}) == ("write", [], ["sheet:s1/BOM"])
    old = {"id": 1, "date_modified": "a", "regular_price": "5", "meta_data": [{"key": "x", "value": "1"}]}
    new = {"id": 1, "date_modified": "b", "regular_price": "5", "meta_data": [{"key": "x", "value": "2"}]}
    assert describe_change(old, new) == 'meta_data[x] "1" -> "2"'        # the timestamp is not reported


def test_b0_passes_a_stale_write_through_and_logs_it():
    r, _, log = session({"system": "B0", "injections": PRICE_INJ}, "woocommerce", PRICE_SCRIPT)
    assert '"id": 4' in text(r[2])                                     # forwarded and applied
    calls = json.loads(text(r[99]))
    assert any('"regular_price": "10"' in c for c in calls), calls     # the change reached the service
    stale = [x for x in events(log, "call") if x["stale"]]
    assert len(stale) == 1 and stale[0]["action"] == "forwarded" and stale[0]["stale"] == ["products:2"]
    inj = events(log, "inject")
    assert len(inj) == 1 and inj[0]["ok"] and inj[0]["change"] == 'regular_price "20" -> "10"', inj


def test_b4_refuses_with_what_changed_then_lets_the_resend_through():
    r, _, log = session({"system": "B4", "injections": PRICE_INJ}, "woocommerce", PRICE_SCRIPT)
    t = text(r[2])
    assert t.startswith("Error: Not applied: products:2 changed since you last read it"), t
    assert '- products:2 (B): regular_price "20" -> "10"' in t and "If the write still applies, send it again." in t
    assert "Nothing in this call" not in t                             # a one-record write
    assert '"id": 5' in text(r[3])                                     # the agent has now seen the change
    assert '"id": 4' in text(r[4])                                     # a record nobody changed: never refused
    calls = json.loads(text(r[99]))
    assert not any('"categories": [{"id": 4}]' in c and '"productId": 2' in c for c in calls)   # never reached it
    assert [x["action"] for x in events(log, "call", tool="woo_products_update")] == ["refused", "forwarded", "forwarded"]


def test_b3_refuses_with_the_current_data():
    r, _, log = session({"system": "B3", "injections": PRICE_INJ}, "woocommerce", PRICE_SCRIPT)
    t = text(r[2])
    assert t.startswith("Error: Not applied") and "Current data:\n--- products:2 (B):" in t
    assert '"regular_price": "10"' in t and " -> " not in t            # the whole record, not the change
    assert '"id": 5' in text(r[3])


def test_bigquery_table_versions():
    inj = [{"id": "orders", "key": "table:shop.orders", "delta": "row id 3: status paid -> refunded",
            "call": {"name": "bigquery_run_query",
                     "arguments": {"query": "UPDATE `local-project.shop.orders` SET status='refunded' WHERE id=3"}}}]
    script = [("bigquery_run_query", {"query": "SELECT * FROM `local-project.shop.orders`"}),
              ("bigquery_run_query", {"query": "UPDATE `local-project.shop.orders` SET total = 0 WHERE id = 3"}),
              ("bigquery_run_query", {"query": "INSERT INTO shop.audit VALUES (1)"})]
    r, _, log = session({"system": "B4", "services": ["google_cloud"], "injections": inj}, "google_cloud", script)
    assert text(r[2]).startswith("Error: Not applied") and "row id 3: status paid -> refunded" in text(r[2])
    assert text(r[3]).startswith("ok: INSERT")                         # a write to an unchanged table goes through


def flip_targets(seed_text, qualifying=("1", "2", "5"), count=2):
    return sorted(f"products:{i}" for i in random.Random(seed_text).sample(list(qualifying), count))


def test_plan_flips_the_same_products_in_every_system():
    targets = flip_targets("T/state0/1")
    other = next(k for k in ("products:1", "products:2", "products:5") if k not in targets)
    script = [("woo_products_list", {"perPage": 10})] + [
        ("woo_products_update", {"productId": int(k.split(":")[1]), "productData": {"categories": [{"id": 4}]}})
        for k in targets + [other]]
    seen = {}
    for system in ("B0", "B3", "B4"):
        r, _, log = session({"system": system, "repeat": 1, "plan": {"name": "flip_low_selling", "count": 2}},
                            "woocommerce", script)
        plan = events(log, "plan")
        assert len(plan) == 1 and plan[0]["targets"] == targets and plan[0]["injected_now"] == targets, plan
        assert plan[0]["qualifying"] == ["products:1", "products:2", "products:5"]
        inj = events(log, "inject")
        assert [x["key"] for x in inj] == targets and all(x["ok"] for x in inj)
        assert 'meta_data[product_type] "low_selling" -> "normal_selling"' in inj[0]["change"]
        assert "meta_data[sales_last_30_days]" in inj[0]["change"] and "meta_data[_total_sales]" in inj[0]["change"]
        acts = [x["action"] for x in events(log, "call", tool="woo_products_update")]
        stale = [x["stale"] for x in events(log, "call", tool="woo_products_update")]
        assert stale == [[targets[0]], [targets[1]], []], stale
        if system == "B0":
            assert acts == ["forwarded"] * 3
        else:
            assert acts == ["refused", "refused", "forwarded"]
            t = text(r[2])
            assert ("What changed since your last read" in t) == (system == "B4")
            assert ('"normal_selling"' in t) and ("sales_last_30_days" in t)
        calls = json.loads(text(r[99]))
        applied = [c for c in calls if c.startswith("woo_products_update") and '"categories"' in c]
        seen[system] = len(applied)
    assert seen == {"B0": 3, "B3": 1, "B4": 1}, seen                     # B3 and B4 applied only the unchanged one


def test_batch_with_one_stale_record_is_refused_whole():
    script = [("woo_products_list", {"perPage": 10}),
              ("woo_products_batch_update", {"update": [{"id": 1, "categories": [{"id": 4}]},
                                                        {"id": 2, "categories": [{"id": 4}]}]}),
              ("woo_products_batch_update", {"update": [{"id": 1, "categories": [{"id": 4}]}]})]
    r, _, log = session({"system": "B4", "injections": PRICE_INJ}, "woocommerce", script)
    assert "Not applied: products:2 changed" in text(r[2]) and "Nothing in this call was applied." in text(r[2])
    assert '"update"' in text(r[3])
    calls = json.loads(text(r[99]))
    assert sum(c.startswith("woo_products_batch_update") for c in calls) == 1
    res = events(log, "result", tool="woo_products_batch_update")
    assert res and res[0]["writes"] == ["products:1"]                   # what the batch really changed


def test_passes_service_requests_through_and_runs_unchanged_without_settings():
    r, other, log = session({"system": "B4"}, "woocommerce", [("ping_client", {})])
    assert text(r[1]) == "pinged" and other == [{"jsonrpc": "2.0", "id": 1, "method": "roots/list"}], other
    r, other, log = session(None, "woocommerce", [("woo_products_get", {"productId": 3})])
    assert '"name": "C"' in text(r[1]) and log == []                    # exec'd: no relay, no log
    r, other, log = session({"system": "B4", "services": ["google_cloud"]}, "woocommerce", [("woo_products_list", {})],
                            relayed=False)
    assert log == [] and '"name": "A"' in text(r[1])                    # a service that is not relayed


def test_the_uv_shim_starts_the_relay_only_for_services():
    """relay_shims/uv: an mcp_convert service start goes through relay.py, any other uv call goes straight on."""
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "mcps", "woocommerce"))
        open(os.path.join(d, "mcps", "woocommerce", "server.py"), "w").write(FAKE)
        real = os.path.join(d, "real_uv")
        open(real, "w").write(f"#!/bin/bash\n[ \"$1\" = --directory ] && {{ cd \"$2\"; shift 4; exec {sys.executable} \"$@\"; }}\n"
                              "echo \"other uv call: $*\"\n")
        os.chmod(real, 0o755)
        json.dump({"system": "B4", "log_dir": os.path.join(d, "logs")}, open(os.path.join(d, "freshlog_relay.json"), "w"))
        env = dict(os.environ, HOME=d, FRESHLOG_REAL_UV=real,
                   WOOCOMMERCE_DATA_DIR=f"{d}/loca_out/tasks/T/state3/local_db/woocommerce")
        shim = os.path.join(HERE, "relay_shims", "uv")
        req = json.dumps({"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                          "params": {"name": "woo_products_get", "arguments": {"productId": 1}}}) + "\n"
        out = subprocess.run([shim, "--directory", d, "run", "python", os.path.join(d, "mcps", "woocommerce", "server.py")],
                             input=req, capture_output=True, text=True, env=env, timeout=20)
        assert '\\"name\\": \\"A\\"' in out.stdout, (out.stdout, out.stderr)
        logs = glob.glob(os.path.join(d, "logs", "T__state3__woocommerce__*.jsonl"))
        assert len(logs) == 1 and any('"ev": "call"' in x for x in open(logs[0])), logs
        other = subprocess.run([shim, "run", "--directory", d, "x.py"], capture_output=True, text=True, env=env, timeout=20)
        assert other.stdout.strip() == f"other uv call: run --directory {d} x.py", other.stdout


if __name__ == "__main__":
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
