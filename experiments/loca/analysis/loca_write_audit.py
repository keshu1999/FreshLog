"""Write audit: which LOCA tools change state, and which record each one touches.

Reads the tool lists the proxy saved in the two probes, thinking off and on (tools_offered/request_<sha>.json inside
data/loca_probe_out.tgz and data/loca_think_out.tgz): 14 distinct lists, all 15 task types.

  python3 analysis/loca_write_audit.py [archives ...] > results/write_audit/audit.txt

Each tool gets a kind from the verb in its name (after the server prefix), with the exceptions listed in OVERRIDES:
  write   changes service state (create, update, delete, send, upload, load, move, ...)
  read    returns state without changing it (get, list, search, read, ...)
  either  depends on the arguments (a SQL query, a shell command, Python code)
  control ends the episode (claim_done)
Key arguments are the parameters that name the record a call touches (ids, paths, ranges, tables, buckets). They are
the input for the relay that versions records (relay/relay.py). The verb rule is checked by hand for every
tool it cannot place (printed as "unplaced") and for the overrides below. Standard library only.
"""
import csv
import io
import json
import os
import re
import sys
import tarfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT = [os.path.join(ROOT, "data", "loca_probe_out.tgz"),
           os.path.join(ROOT, "data", "loca_think_out.tgz")]
SERVERS = ["google_cloud", "google_sheet", "python_execute", "claim_done", "pdf_tools", "filesystem", "woocommerce",
           "canvas", "email", "excel", "memory", "terminal", "snowflake", "calendar"]
WRITE = {"create", "add", "update", "delete", "remove", "set", "send", "post", "put", "insert", "upload", "write",
         "edit", "move", "rename", "copy", "append", "clear", "reply", "forward", "mark", "archive", "enroll", "submit",
         "grade", "publish", "import", "load", "save", "modify", "assign", "cancel", "close", "restore", "empty", "drop",
         "truncate", "merge", "share", "flag", "transfer", "batch", "bulk", "format", "apply", "unenroll", "conclude",
         "reset", "duplicate", "unpublish", "attach", "detach", "upsert", "store", "commit", "lock", "unlock", "star",
         "complete", "trash", "untrash", "refund", "fulfill", "sort", "merge_cells", "unmerge", "freeze", "validate"}
READ = {"get", "list", "search", "read", "view", "find", "fetch", "describe", "download", "export", "check", "count",
        "show", "info", "inspect", "preview", "stat", "directory", "query", "lookup", "retrieve", "open", "browse",
        "summary", "summarize", "extract", "parse", "convert", "split", "compare", "analyze", "diff", "dry",
        "allowed", "login", "whoami", "me", "health", "status", "test", "explain"}
OVERRIDES = {
    "google_cloud_bigquery_run_query": ("either", "SQL: SELECT reads, INSERT/UPDATE/DELETE/CREATE/DROP/MERGE write"),
    "snowflake_write_query": ("write", "SQL that changes data"),
    "snowflake_read_query": ("read", "SQL SELECT"),
    "snowflake_create_table": ("write", "DDL"),
    "terminal_run_command": ("either", "shell command, limited to the agent workspace"),
    "python_execute_python_execute": ("either", "runs Python in the agent workspace (uv run)"),
    "claim_done_claim_done": ("control", "ends the episode"),
    "canvas_canvas_login": ("read", "authenticates, changes no course data"),
    "excel_validate_formula_syntax": ("read", "checks a formula"),
    "excel_validate_excel_range": ("read", "checks a range"),
    "pdf_tools_merge_pdfs": ("write", "writes a new PDF file"),
    "pdf_tools_split_pdf": ("write", "writes new PDF files"),
    # placed by hand (the verb rule could not place them)
    "canvas_canvas_logout": ("read", "ends the session, changes no course data"),
    "email_logout": ("read", "ends the session, changes no mail"),
    "canvas_canvas_start_quiz_attempt": ("write", "creates a quiz attempt"),
    "google_cloud_compute_start_instance": ("write", "changes the instance state"),
    "google_cloud_compute_stop_instance": ("write", "changes the instance state"),
    "google_cloud_compute_restart_instance": ("write", "changes the instance state"),
    "google_cloud_compute_wait_for_operation": ("read", "waits, changes nothing"),
    "google_cloud_storage_enable_versioning": ("write", "changes a bucket setting"),
    "google_cloud_storage_generate_signed_url": ("read", "returns a URL, changes nothing"),
    "woocommerce_woo_system_tools_run": ("write", "runs a store maintenance tool, which can change data"),
    **{f"woocommerce_woo_reports_{r}": ("read", "a report") for r in
       ("customers", "low_stock", "orders", "products", "sales", "stock", "top_sellers")},
}
KEY = re.compile(r"(^|_)(id|ids|path|paths|range|sheet|sheet_name|table|table_id|dataset|dataset_id|bucket|bucket_name|"
                 r"blob_name|object_name|spreadsheet_id|filepath|file_path|folder|course_id|quiz_id|assignment_id|"
                 r"user_id|email_id|message_id|uid|order_id|product_id|customer_id|event_id|name)$", re.I)


def tool_lists(archives):
    for arc in archives:
        with tarfile.open(arc) as tf:
            for m in tf.getmembers():
                if m.isfile() and "/tools_offered/" in "/" + m.name and m.name.endswith(".json"):
                    yield json.load(tf.extractfile(m))


def usage(archives):
    """Tool calls per tool name in the probes' trajectories (loca_out/tasks/*/state0/trajectory.json). A trajectory keeps
    the conversation in more than one list, so only the longest list is counted, as check_smoke.py does."""
    calls = {}
    for arc in archives:
        with tarfile.open(arc) as tf:
            for m in tf.getmembers():
                if not (m.isfile() and m.name.endswith("/trajectory.json")):
                    continue
                best, stack = [], [json.load(tf.extractfile(m))]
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
                for msg in best:
                    if isinstance(msg, dict) and msg.get("role") == "assistant":
                        for tc in msg.get("tool_calls") or []:
                            n = (tc.get("function") or {}).get("name")
                            calls[n] = calls.get(n, 0) + 1
    return calls


def server_of(name):
    return next((s for s in SERVERS if name.startswith(s + "_")), name.split("_")[0])


def kind_of(name):
    if name in OVERRIDES:
        return OVERRIDES[name]
    op = name[len(server_of(name)) + 1:]
    words = re.split(r"[_\W]+", re.sub(r"([a-z])([A-Z])", r"\1_\2", op).lower())
    if words and words[0] == server_of(name).split("_")[0]:
        words = words[1:]                                   # canvas_canvas_..., excel_excel_...
    for w in words:                                         # the first verb decides
        if w in WRITE:
            return "write", ""
        if w in READ:
            return "read", ""
    return "unplaced", ""


def main():
    archives = sys.argv[1:] or DEFAULT
    tools = {}
    for body in tool_lists(archives):
        for t in body.get("tools") or []:
            fn = t.get("function") or t
            tools[fn["name"]] = fn
    used = usage(archives)
    rows = []
    for name, fn in sorted(tools.items()):
        kind, note = kind_of(name)
        params = list(((fn.get("parameters") or {}).get("properties") or {}).keys())
        keys = [p for p in params if KEY.search(re.sub(r"([a-z])([A-Z])", r"\1_\2", p))]
        rows.append({"server": server_of(name), "tool": name, "kind": kind, "calls_in_probes": used.get(name, 0),
                     "key_arguments": " ".join(keys),
                     "note": note, "description": (fn.get("description") or "").split("\n")[0][:160]})
    out = csv.DictWriter(io.StringIO(), fieldnames=list(rows[0]))
    by = {}
    for r in rows:
        by.setdefault(r["server"], []).append(r)
    print(f"{len(rows)} distinct tools from {len(archives)} archives")
    print(f"{'server':15s} {'tools':>5s} {'write':>5s} {'read':>5s} {'either':>6s} {'control':>7s} {'unplaced':>8s}")
    for s, rs in sorted(by.items()):
        c = lambda k: sum(1 for r in rs if r["kind"] == k)
        print(f"{s:15s} {len(rs):5d} {c('write'):5d} {c('read'):5d} {c('either'):6d} {c('control'):7d} {c('unplaced'):8d}")
    tot = lambda k: sum(r["calls_in_probes"] for r in rows if r["kind"] == k)
    print(f"\ncalls in the two probes (thinking off and on): write {tot('write')}, read {tot('read')}, either {tot('either')}, "
          f"control {tot('control')}")
    print("most used writes and either-tools:", ", ".join(f"{r['tool']} {r['calls_in_probes']}" for r in
          sorted((r for r in rows if r["kind"] in ("write", "either")), key=lambda r: -r["calls_in_probes"])[:10]))
    for k in ("unplaced", "either", "write"):
        print(f"\n== {k}")
        for r in rows:
            if r["kind"] == k:
                print(f"  {r['tool']:58s} calls {r['calls_in_probes']:3d}  keys: {r['key_arguments'] or '-':40s} {r['note']}")
    dest = os.path.join(ROOT, "results", "write_audit", "tools.csv")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"\nwrote {os.path.relpath(dest, ROOT)}")


if __name__ == "__main__":
    main()
