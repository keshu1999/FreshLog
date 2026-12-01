"""FreshLog for records: a relay on the stdio line between LOCA and one of its mock services.

  python relay.py --service woocommerce -- <the service's own start command ...>

relay_shims/uv starts it. LOCA starts its mcp_convert services with "uv --directory <dir> run python <server.py>". The
shim is first on PATH, and it runs that same command under this relay.

What it does
- LOCA talks MCP to each service: one JSON-RPC message per line on stdin and stdout. The relay starts the real service
  as its child and passes every line through unchanged, except a refused write (below).
- For each tool call it works out the kind (read, write or other) and the records the call touches: products:12,
  orders:7, table:dataset.table, sheet:<id>/<sheet>, object:<bucket>/<name>.
- It keeps a version per record and the version the agent last saw (its last read of the record, or its own write).
  Every write to the service passes through the relay, so the count is exact. A write to a record that changed since
  the agent last saw it is a stale write.
- The three systems differ only in what happens to a stale write:
    B0  passed through and logged (what LOCA does today)
    B3  re-read baseline: not applied, and the reply gives the record's current data
    B4  FreshLog: not applied, and the reply gives only what changed since the agent last saw the record
  The reply starts with "Error: ", as the service's own failures do. In B3 and B4 the agent has now been shown the
  change, so if it sends the write again, the write goes through.
- Changes by "another user" are made through the service's own tools. The services keep their data in memory, so a
  change to their files would not be seen. The relay holds the agent's next call until the change is done. A change
  is planned either as a fixed list ("injections") or by a task plan ("plan", see PLANS at the end).

Settings: $HOME/freshlog_relay.json, because LOCA passes its services only HOME, PATH and a few other variables:
  {"system": "B0" | "B3" | "B4", "repeat": 1, "log_dir": "...", "services": ["woocommerce"],
   "plan": {"name": "flip_low_selling", "count": 3},
   "injections": [{"id": "...", "key": "products:2", "call": {"name": "...", "arguments": {...}}, "delta": "..."}]}
Without the file, or for a service not in "services", the relay runs the service's command unchanged (exec), so it
changes nothing. Log: <log_dir>/<task>__<state>__<service>__<pid>.jsonl, one JSON object per event ("ev"). The task
and state come from the data folder LOCA gives the service (WOOCOMMERCE_DATA_DIR and the like).
Standard library only (Python 3.8+).
"""
import json
import os
import random
import re
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime

ID_ARGS = ("productId", "orderId", "customerId", "couponId", "eventId", "id")
SQL_WRITE = re.compile(r"^\s*(insert|update|delete|merge|create|drop|truncate|alter|replace)\b", re.I)
SQL_TARGET = re.compile(
    r"^\s*(?:insert\s+(?:into\s+)?|update\s+|delete\s+(?:from\s+)?|merge\s+(?:into\s+)?|"
    r"create\s+(?:or\s+replace\s+)?(?:temp(?:orary)?\s+)?table\s+(?:if\s+not\s+exists\s+)?|"
    r"drop\s+table\s+(?:if\s+exists\s+)?|truncate\s+table\s+|alter\s+table\s+)(`[^`]+`|[\w.-]+)", re.I)
SQL_READS = re.compile(r"\b(?:from|join|using)\s+(`[^`]+`|[\w.-]+)", re.I)
SHEET_WRITES = ("update_cells", "batch_update_cells", "add_rows", "add_columns", "clear", "rename_sheet", "copy_sheet")
NOISE_FIELDS = ("date_modified", "date_modified_gmt", "_links")     # change on every write, so not reported


# ---------------------------------------------------------------- which records a call reads or writes

def norm_table(t):
    parts = t.strip("`").split(".")
    return "table:" + ".".join(parts[-2:]).lower() if len(parts) >= 2 else "table:" + parts[0].lower()


def strip_sql(q):
    q = re.sub(r"--[^\n]*", " ", q or "")
    q = re.sub(r"/\*.*?\*/", " ", q, flags=re.S)
    return re.sub(r"'(?:[^'\\]|\\.)*'", "''", q)


def sql_keys(query):
    """(kind, read_keys, write_keys) for one SQL statement."""
    q = strip_sql(query)
    reads = {norm_table(m) for m in SQL_READS.findall(q) if m.lower() not in ("unnest", "select")}
    if SQL_WRITE.match(q):
        m = SQL_TARGET.match(q)
        w = {norm_table(m.group(1))} if m else set()
        return "write", sorted(reads - w), sorted(w)
    return "read", sorted(reads), []


def bare(service, tool):
    """The service's own tool name. LOCA shows the agent woocommerce_woo_products_list, the service knows woo_products_list."""
    return tool[len(service) + 1:] if tool.startswith(service + "_") else tool


def woo_entity(service, tool):
    """products, orders, ... for a WooCommerce tool on whole records (woo_<entity>_<verb>, or a batch update)."""
    t = bare(service, tool)
    if service != "woocommerce" or not t.startswith("woo_"):
        return None
    parts = t.split("_")
    return parts[1] if len(parts) == 3 or (len(parts) == 4 and parts[2] == "batch") else None


def classify(service, tool, args):
    """(kind, read_keys, write_keys) from the request alone. A list read or a create gets its keys from the reply."""
    t = bare(service, tool)
    args = args if isinstance(args, dict) else {}
    if service == "woocommerce" and t.startswith("woo_"):
        parts = t.split("_")
        entity, verb = parts[1], parts[-1]
        rid = next((str(args[a]) for a in ID_ARGS if a in args), None)
        if len(parts) > 3 and parts[-2] != "batch":          # orders_notes_create, products_categories_create, ...
            return ("write", [], [f"{entity}:{rid}"]) if (rid and verb in ("create", "update", "delete")) else ("other", [], [])
        if verb in ("list", "get", "search"):
            return "read", [f"{entity}:{rid}"] if rid else [], []
        if verb == "update" and parts[-2] == "batch":
            ids = [str(x.get("id")) for x in (args.get("update") or []) if isinstance(x, dict) and "id" in x]
            ids += [str(x.get("id") if isinstance(x, dict) else x) for x in (args.get("delete") or [])]
            return "write", [], [f"{entity}:{i}" for i in ids]
        if verb in ("update", "delete", "create"):
            return "write", [], [f"{entity}:{rid}"] if rid else []
        return "other", [], []
    if service == "google_cloud":
        if t == "bigquery_run_query":
            return sql_keys(args.get("query", ""))
        if t == "bigquery_load_csv_data":
            return "write", [], [norm_table(f"{args.get('dataset_id')}.{args.get('table_id')}")]
        if t.startswith("storage_"):
            obj = f"object:{args.get('bucket_name')}/{args.get('destination_blob_name') or args.get('blob_name')}"
            if any(v in t for v in ("upload", "delete", "copy", "move")):
                return "write", [], [obj]
            return ("read", [obj], []) if ("download" in t or "get" in t) else ("other", [], [])
        return "other", [], []
    if service == "google_sheet":
        key = f"sheet:{args.get('spreadsheet_id')}/{args.get('sheet')}"
        if any(t.startswith(w) for w in SHEET_WRITES):
            return "write", [], [key]
        if t.startswith("get") or t.startswith("list"):
            return "read", [key] if args.get("sheet") else [], []
    return "other", [], []


# ---------------------------------------------------------------- replies and records

def parse_json(text):
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        return None


def result_text(msg):
    res = (msg or {}).get("result") or {}
    parts = res.get("content") or []
    text = "\n".join(p.get("text", "") for p in parts if isinstance(p, dict))
    return text or json.dumps((msg or {}).get("error") or "")


def is_error(msg, text):
    return bool(((msg or {}).get("result") or {}).get("isError")) or "error" in (msg or {}) or text.lower().startswith("error")


def records_in(text):
    """{id: record} for the records in a JSON reply: a list of records, one record, or a batch reply."""
    data = parse_json(text)
    items = []
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        if "id" in data:
            items = [data]
        else:
            for k in ("create", "update", "delete"):
                if isinstance(data.get(k), list):
                    items += data[k]
    return {str(x["id"]): x for x in items if isinstance(x, dict) and "id" in x}


def flat(record):
    out = {}
    for k, v in (record or {}).items():
        if k in NOISE_FIELDS:
            continue
        if k == "meta_data" and isinstance(v, list):
            for m in v:
                if isinstance(m, dict) and "key" in m:
                    out[f"meta_data[{m['key']}]"] = m.get("value")
        else:
            out[k] = v
    return out


def show(v, n=120):
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + "..."


def describe_change(old, new):
    """The fields that differ between two versions of a record, as "field old -> new; ..." ("" if none)."""
    a, b = flat(old), flat(new)
    return "; ".join(f"{k} {show(a.get(k))} -> {show(b.get(k))}" for k in list(a) + [k for k in b if k not in a]
                     if a.get(k) != b.get(k))


def short_args(args):
    s = json.dumps(args, ensure_ascii=False)
    return s if len(s) <= 2000 else s[:2000] + "..."


def episode_of(environ):
    """(task, state) from the data folder LOCA gives the service: .../tasks/<Task>/<stateN>/local_db/<service>."""
    for k in sorted(environ):
        if k.endswith("_DATA_DIR"):
            m = re.search(r"/tasks/([^/]+)/(state\d+)(?:/|$)", environ[k] or "")
            if m:
                return m.group(1), m.group(2)
    return "unknown", "unknown"


# ---------------------------------------------------------------- the relay

class Relay:
    def __init__(self, service, cmd, cfg, environ=None):
        environ = os.environ if environ is None else environ
        self.service, self.cfg = service, cfg
        self.system = cfg.get("system", "B0")
        self.repeat = cfg.get("repeat", 0)
        self.task, self.state = episode_of(environ)
        self.seed_text = f"{self.task}/{self.state}/{self.repeat}"   # the same for all three systems
        self.injections = [dict(i) for i in cfg.get("injections") or [] if i.get("service", service) == service]
        pc = dict(cfg.get("plan") or {})
        plan_cls = PLANS.get(pc.pop("name", None))
        self.plan = plan_cls(**pc) if plan_cls and plan_cls.service == service else None
        self.plan_state = None                                  # None, then "choosing", then "chosen"
        self.targets = {}                                       # key -> {"injected": bool}
        self.version, self.seen, self.snap, self.changes = {}, {}, {}, {}
        self.pending, self.waiters = {}, {}                     # agent calls in flight; the relay's own calls
        self.busy = 0
        self.hold = threading.Event()
        self.hold.set()
        self.lock, self.out_lock, self.in_lock, self.log_lock = (threading.Lock() for _ in range(4))
        self.n = self.seq = 0
        self.log_fh = None
        if cfg.get("log_dir"):
            os.makedirs(cfg["log_dir"], exist_ok=True)
            name = f"{self.task}__{self.state}__{service}__{os.getpid()}.jsonl"
            self.log_fh = open(os.path.join(cfg["log_dir"], name), "a", encoding="utf-8")
        self.child = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.log(ev="start", task=self.task, state=self.state, repeat=self.repeat, pid=os.getpid(), cmd=cmd,
                 plan=cfg.get("plan"), injections=len(self.injections))

    # -- plumbing
    def log(self, **rec):
        if not self.log_fh:
            return
        with self.log_lock:
            self.seq += 1
            out = {"ev": rec.pop("ev"), "seq": self.seq, "t": round(time.time(), 3), "system": self.system}
            out.update(rec)
            self.log_fh.write(json.dumps(out, ensure_ascii=False) + "\n")
            self.log_fh.flush()

    def to_loca(self, line):
        with self.out_lock:
            sys.stdout.buffer.write(line if line.endswith(b"\n") else line + b"\n")
            sys.stdout.buffer.flush()

    def to_child(self, line):
        with self.in_lock:
            try:
                self.child.stdin.write(line if line.endswith(b"\n") else line + b"\n")
                self.child.stdin.flush()
            except (BrokenPipeError, ValueError):
                self.log(ev="error", where="to_child", error="the service has gone")

    def send_child(self, msg):
        self.to_child(json.dumps(msg).encode())

    def call(self, name, arguments, timeout=120):
        """A tool call of the relay's own (a re-read or a change by another user). Returns (text, failed)."""
        ev = threading.Event()
        with self.lock:
            self.n += 1
            rid = f"freshlog-{self.n}"
            self.waiters[rid] = [ev, None]
        self.send_child({"jsonrpc": "2.0", "id": rid, "method": "tools/call", "params": {"name": name, "arguments": arguments}})
        ev.wait(timeout)
        with self.lock:
            resp = self.waiters.pop(rid)[1] or {}
        text = result_text(resp)
        return text, is_error(resp, text)

    def begin(self):
        with self.lock:
            self.busy += 1
            self.hold.clear()

    def end(self):
        with self.lock:
            self.busy = max(0, self.busy - 1)
            if self.busy == 0:
                self.hold.set()

    # -- LOCA to the service
    def loca_to_service(self):
        for line in sys.stdin.buffer:
            msg = parse_json(line) if line.strip() else None
            if not isinstance(msg, dict) or msg.get("method") != "tools/call":
                self.to_child(line)
                continue
            self.hold.wait()                                   # a change by another user finishes first
            p = msg.get("params") or {}
            tool, args = p.get("name", ""), p.get("arguments") or {}
            kind, reads, writes = classify(self.service, tool, args)
            with self.lock:
                stale = [k for k in writes if self.version.get(k, 0) > self.seen.get(k, 0)]
                unseen = [k for k in stale if k not in self.seen]
            if stale and self.system in ("B3", "B4"):
                self.refuse(msg, tool, args, writes, stale)
                continue
            with self.lock:
                self.pending[msg.get("id")] = (tool, args, kind, reads, writes)
            self.log(ev="call", id=msg.get("id"), tool=tool, args=short_args(args), kind=kind, reads=reads,
                     writes=writes, stale=stale, unseen=unseen, action="forwarded")
            self.to_child(line)
        self.log(ev="eof")
        with self.in_lock:
            try:
                self.child.stdin.close()
            except OSError:
                pass

    # -- the service to LOCA
    def service_to_loca(self):
        for line in self.child.stdout:
            msg = parse_json(line) if line.strip() else None
            if not isinstance(msg, dict):
                self.to_loca(line)
                continue
            mid = msg.get("id")
            if isinstance(mid, str) and mid.startswith("freshlog-"):
                with self.lock:
                    w = self.waiters.get(mid)
                if w:
                    w[1] = msg
                    w[0].set()
                continue
            req = None
            if "method" not in msg:                            # a reply, not a request from the service
                with self.lock:
                    req = self.pending.pop(mid, None)
            actions = self.after_result(req, msg) if req else []
            if actions:
                self.begin()                                   # before LOCA can send its next call
            self.to_loca(line)
            if actions:                                        # their replies are read by this thread, so they run apart
                threading.Thread(target=self.run_actions, args=(actions,), daemon=True).start()
        rc = self.child.wait()
        with self.lock:
            versions, seen = dict(self.version), dict(self.seen)
        self.log(ev="exit", rc=rc, now=datetime.now().isoformat(timespec="seconds"), versions=versions, seen=seen,
                 targets=self.targets)
        sys.stdout.flush()
        os._exit(rc or 0)

    def after_result(self, req, msg):
        tool, args, kind, reads, writes = req
        text = result_text(msg)
        if is_error(msg, text):
            self.log(ev="result", id=msg.get("id"), tool=tool, ok=False, error=text[:300])
            return []
        entity = woo_entity(self.service, tool)
        recs = records_in(text) if entity else {}
        if kind == "read" and entity and not reads:
            reads = [f"{entity}:{i}" for i in recs]
        if kind == "write" and entity and (not writes or "_batch_" in tool):
            writes = [f"{entity}:{i}" for i in recs]           # a create's new id, or what a batch really changed
        actions = []
        with self.lock:
            for k in reads:
                self.seen[k] = self.version.get(k, 0)
                self.changes.pop(k, None)
            for k in writes:
                self.version[k] = self.version.get(k, 0) + 1
                self.seen[k] = self.version[k]
                self.changes.pop(k, None)
            for i, r in recs.items():
                self.snap[f"{entity}:{i}"] = r                 # what the agent has now seen of the record
            if self.plan and self.plan_state is None and self.plan.wants(reads):
                self.plan_state = "choosing"
                actions.append(("choose", None))
            for key, t in self.targets.items():
                if not t["injected"] and key in reads:
                    t["injected"] = True
                    actions.append(("plan_inject", key))
            for inj in self.injections:
                if not inj.get("done") and inj["key"] in reads:
                    inj["done"] = True
                    actions.append(("inject", inj))
        self.log(ev="result", id=msg.get("id"), tool=tool, ok=True, kind=kind, reads=reads, writes=writes)
        return actions

    def run_actions(self, actions):
        what = None
        try:
            for what, arg in actions:
                if what == "choose":
                    self.choose_targets()
                elif what == "plan_inject":
                    self.inject_planned(arg)
                else:
                    self.inject_listed(arg)
        except Exception as e:                                 # logged, and the agent is never left waiting
            self.log(ev="error", where=what, error=repr(e))
        finally:
            self.end()

    # -- changes by another user
    def current(self, key):
        """(text, record) for a record's current data, read through the service's own tools."""
        entity, rid = key.split(":", 1)
        if self.service == "woocommerce":
            text, err = self.call(f"woo_{entity}_get", {f"{entity[:-1]}Id": int(rid) if rid.isdigit() else rid})
            rec = parse_json(text) if not err else None
            return text, rec if isinstance(rec, dict) else None
        if self.service == "google_cloud" and entity == "table":
            return self.call("bigquery_run_query", {"query": f"SELECT * FROM `{rid}` LIMIT 50"})[0], None
        if self.service == "google_sheet" and entity == "sheet":
            sid, _, sheet = rid.partition("/")
            return self.call("get_sheet_data", {"spreadsheet_id": sid, "sheet": sheet})[0], None
        return "(no re-read is available for this record)", None

    def list_all(self, per_page=100, max_pages=50):
        out = []
        for page in range(1, max_pages + 1):
            text, err = self.call("woo_products_list", {"perPage": per_page, "page": page})
            data = parse_json(text) if not err else None
            if not isinstance(data, list) or not data:
                break
            out += [p for p in data if isinstance(p, dict)]
            if len(data) < per_page:
                break
        return out

    def choose_targets(self):
        products = self.list_all()
        chosen, qualifying = self.plan.choose(products, self.seed_text)
        with self.lock:
            now = [k for k in chosen if k in self.seen]        # already read by the agent: change them now
            for k in chosen:
                self.targets[k] = {"injected": k in self.seen}
            self.plan_state = "chosen"
        self.log(ev="plan", name=self.plan.name, now=datetime.now().isoformat(timespec="seconds"),
                 seed_text=self.seed_text, products=len(products),
                 qualifying=qualifying, targets=chosen, injected_now=now)
        for k in now:
            self.inject_planned(k)

    def inject_planned(self, key):
        rid = key.split(":", 1)[1]
        pid = int(rid) if rid.isdigit() else rid
        _, before = self.current(key)
        if before is None:
            self.log(ev="inject", key=key, how="plan", ok=False, error="could not read the record")
            return
        text, err = self.call("woo_products_update", {"productId": pid, "productData": self.plan.change(before)})
        after = parse_json(text) if not err else None
        ok = isinstance(after, dict)
        change = describe_change(before, after) if ok else ""
        if ok:
            with self.lock:
                self.version[key] = self.version.get(key, 0) + 1
                self.changes.setdefault(key, []).append(change)
        self.log(ev="inject", key=key, how="plan", ok=ok, name=before.get("name"), change=change,
                 error=None if ok else text[:300])

    def inject_listed(self, inj):
        key = inj["key"]
        before = self.current(key)[1] if self.service == "woocommerce" else None
        text, err = self.call(inj["call"]["name"], inj["call"].get("arguments") or {})
        after = self.current(key)[1] if (not err and before is not None) else None
        change = describe_change(before, after) if (before is not None and after is not None) else ""
        change = change or inj.get("delta") or "changed by another user"
        if not err:
            with self.lock:
                self.version[key] = self.version.get(key, 0) + 1
                self.changes.setdefault(key, []).append(change)
        self.log(ev="inject", key=key, how="listed", id=inj.get("id"), ok=not err, change=change, result=text[:300])

    # -- a stale write in B3 or B4
    def refuse(self, msg, tool, args, writes, stale):
        parts, shown = [], {}
        for k in stale:
            text, rec = self.current(k)
            shown[k] = rec
            name = (rec or self.snap.get(k) or {}).get("name")
            label = f"{k} ({name})" if name else k
            if self.system == "B4":
                d = describe_change(self.snap[k], rec) if (k in self.snap and rec is not None) else ""
                parts.append(f"- {label}: " + (d or "; ".join(self.changes.get(k) or []) or "changed by another user"))
            else:
                parts.append(f"--- {label}:\n{text[:6000]}")
        one = len(stale) == 1
        reply = (f"Error: Not applied: {', '.join(stale)} changed since you last read {'it' if one else 'them'}, so "
                 f"this write was based on old data.")
        if len(set(writes)) > 1:
            reply += " Nothing in this call was applied."
        reply += ("\nWhat changed since your last read:\n" if self.system == "B4" else "\nCurrent data:\n")
        reply += "\n".join(parts) + "\nIf the write still applies, send it again."
        with self.lock:
            for k in stale:
                self.seen[k] = self.version.get(k, 0)
                if shown.get(k) is not None:
                    self.snap[k] = shown[k]
                self.changes.pop(k, None)
        self.log(ev="call", id=msg.get("id"), tool=tool, args=short_args(args), kind="write", reads=[], writes=writes,
                 stale=stale, action="refused", reply=reply)
        out = {"jsonrpc": "2.0", "id": msg.get("id"),
               "result": {"content": [{"type": "text", "text": reply}], "isError": False}}
        self.to_loca(json.dumps(out).encode())

    def stop(self, *_):                                        # SIGTERM from LOCA (no logging: the lock may be held)
        try:
            self.child.terminate()
        except OSError:
            pass
        os._exit(0)


# ---------------------------------------------------------------- task plans for changes by another user

def sales_30(p):
    """A product's sales in the last 30 days, read as the task's grader reads them
    (FilterLowSellingProducts evaluation/check_remote.py, get_low_selling_products_local)."""
    s = 0
    for m in p.get("meta_data") or []:
        if isinstance(m, dict) and m.get("key") in ("sales_last_30_days", "_sales_last_30_days"):
            try:
                s = int(m.get("value", 0))
                break
            except (ValueError, TypeError):
                continue
    if s == 0 and "sales_last_30_days" in p:
        try:
            s = int(p.get("sales_last_30_days", 0))
        except (ValueError, TypeError):
            pass
    return s


def low_selling(p, now):
    """The task's rule, as its grader applies it: in stock more than 90 days and fewer than 10 sales in 30 days."""
    try:
        created = datetime.fromisoformat((p.get("date_created") or "").replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return False
    return (now - created).days > 90 and sales_30(p) < 10


class FlipLowSelling:
    """FilterLowSellingProducts. When the agent first reads products, choose `count` products that qualify under the
    task's rule, seeded by task, state and repeat, so all three systems get the same ones. Right after the agent has
    read a chosen product, another user records `extra` more sales for it in the last 30 days (and in total), and the
    product's label moves from low_selling to normal_selling, as the task's generator labels such products. It then no
    longer qualifies. The grader recomputes the answer from the store's final data ("Product data may have changed
    during task execution"), so a product moved to the clearance category on the old data counts as wrong."""
    name = "flip_low_selling"
    service = "woocommerce"

    def __init__(self, count=3, extra=12):
        self.count, self.extra = int(count), int(extra)

    def wants(self, reads):
        return any(k.startswith("products:") for k in reads)

    def choose(self, products, seed_text):
        now = datetime.now()
        q = sorted({str(p["id"]) for p in products if "id" in p and low_selling(p, now)},
                   key=lambda s: (len(s), s))
        picked = random.Random(seed_text).sample(q, min(self.count, len(q)))
        return sorted((f"products:{i}" for i in picked), key=lambda s: (len(s), s)), [f"products:{i}" for i in q]

    def change(self, record):
        meta = []
        for m in record.get("meta_data") or []:
            m = dict(m)
            if m.get("key") in ("sales_last_30_days", "_sales_last_30_days", "total_sales", "_total_sales"):
                try:
                    m["value"] = str(int(m.get("value", 0)) + self.extra)
                except (ValueError, TypeError):
                    pass
            elif m.get("key") == "product_type" and m.get("value") == "low_selling":
                m["value"] = "normal_selling"
            meta.append(m)
        return {"meta_data": meta}


PLANS = {FlipLowSelling.name: FlipLowSelling}


def main(argv):
    if "--" not in argv or "--service" not in argv[:argv.index("--")]:
        sys.exit("usage: relay.py --service NAME -- COMMAND ...")
    i = argv.index("--")
    service, cmd = argv[argv.index("--service") + 1], argv[i + 1:]
    if not cmd:
        sys.exit("relay.py: no service command given")
    path = os.path.join(os.environ.get("HOME", "/nonexistent"), "freshlog_relay.json")
    cfg = None
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            cfg = parse_json(f.read())
    if not isinstance(cfg, dict) or service not in (cfg.get("services") or ["woocommerce"]):
        os.execvp(cmd[0], cmd)                                 # not relayed: the service runs exactly as before
    r = Relay(service, cmd, cfg)
    signal.signal(signal.SIGTERM, r.stop)
    threading.Thread(target=r.service_to_loca, daemon=True).start()
    r.loca_to_service()
    while True:                                                # service_to_loca ends the process when the service exits
        time.sleep(3600)


if __name__ == "__main__":
    main(sys.argv[1:])
