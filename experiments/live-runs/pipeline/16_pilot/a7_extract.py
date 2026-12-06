#!/usr/bin/env python3
"""Pull the small files the A7 gate and analysis need out of the jobs' archives (run on the access point, nice'd).

    nice -n 19 python3 a7_extract.py QUEUE_FILE RESULTS_DIR OUT_DIR

For every task in QUEUE_FILE (e.g. a7_queue_A.txt) it reads RESULTS_DIR/pilot_<IID>_out.tgz once, as a stream, and
writes, without the large logs (proxy, sweagent, swerex, test):
  OUT_DIR/logs/pilot_<IID>/freshlog_<system>.jsonl, config_<system>.txt, exit_<system>.txt, end_<system>.txt
  OUT_DIR/rows/pilot_runs_<IID>.tsv          (copied from RESULTS_DIR; see time_limit below)
  OUT_DIR/reports/pilot_<IID>_report.txt     (copied from RESULTS_DIR)
  OUT_DIR/proxy_params.tsv                   one line per run: the sampling settings every request carried
  OUT_DIR/missing.txt                        tasks with no archive, row file or report (infrastructure failures)
proxy_params.tsv holds only settings and transport counts (no outcomes): requests, the distinct values of model,
temperature, top_p, enable_thinking and max_tokens, whether request i was sent with seed i for every i (seed_ok),
the HTTP statuses, and how many replies the client never received (client_no_reply, a client-side timeout retry).
time_limit (plan amendment of Dec 2, 2026): a row with no exit status whose run pilot.sh's per-run time limit stopped
(the job report says "<IID> <system>: finished, exit 124 after N s", N at least the report's "limit Ns/run") gets
exit_status time_limit. Nothing else in the row changes. Each such row is printed and listed in time_limit.txt.
Standard library only, Python 3.6+.
"""
import json
import os
import re
import shutil
import sys
import tarfile

KEEP = re.compile(r"^pilot_[^/]+/(freshlog|config|exit|end)_(baseline|reread|v2)\.(jsonl|txt)$")
PROXY = re.compile(r"^pilot_[^/]+/proxy_(baseline|reread|v2)\.jsonl$")


def vals(s):
    return "|".join(sorted(str(x) for x in s))


def proxy_summary(fh):
    n, seen, statuses, noreply = 0, {k: set() for k in ("model", "temperature", "top_p", "thinking", "max_tokens")}, {}, 0
    idx = []
    for line in fh:
        if not line.strip():
            continue
        r = json.loads(line)
        n += 1
        q = r.get("request") or {}
        seen["model"].add(q.get("model"))
        seen["temperature"].add(q.get("temperature"))
        seen["top_p"].add(q.get("top_p"))
        seen["thinking"].add((q.get("chat_template_kwargs") or {}).get("enable_thinking"))
        seen["max_tokens"].add(q.get("max_tokens"))
        st = str(r.get("status"))
        statuses[st] = statuses.get(st, 0) + 1
        if r.get("client_got_reply") is False:
            noreply += 1
        sr = r.get("seed_rewrite") or {}
        idx.append((sr.get("index"), sr.get("seed_sent"), q.get("seed")))
    order = sorted(i for i, _, _ in idx if i is not None)
    seed_ok = (len(order) == n and order == list(range(n))
               and all(s == i and q == i for i, s, q in idx))
    return [n] + [vals(seen[k]) for k in ("model", "temperature", "top_p", "thinking", "max_tokens")] + [
        seed_ok, json.dumps(statuses, sort_keys=True), noreply]


def copy_rows(src, dst, report_text, iid):
    """Copy the run table, setting exit_status time_limit where the run was stopped by the time limit. Returns those systems."""
    m = re.search(r"limit (\d+)s/run", report_text)
    limit = int(m.group(1)) if m else None
    lines = open(src).read().split("\n")
    cols = lines[0].split("\t")
    ie, isys = cols.index("exit_status"), cols.index("system")
    changed = []
    for n in range(1, len(lines)):
        f = lines[n].split("\t")
        if len(f) != len(cols) or f[ie].strip():
            continue
        ends = re.findall(r"%s %s: (?:restart )?finished, exit (\S*) after (\d+) s" % (re.escape(iid), re.escape(f[isys])),
                          report_text)
        if limit and ends and ends[-1][0] == "124" and int(ends[-1][1]) >= limit:
            f[ie] = "time_limit"
            lines[n] = "\t".join(f)
            changed.append(f[isys])
    with open(dst, "w") as fh:
        fh.write("\n".join(lines))
    return changed


def main():
    queue, results, out = sys.argv[1:4]
    iids = [l.split(",")[0].strip() for l in open(queue) if l.strip() and not l.startswith("#")]
    for d in ("logs", "rows", "reports"):
        os.makedirs(os.path.join(out, d), exist_ok=True)
    params = open(os.path.join(out, "proxy_params.tsv"), "w")
    params.write("instance\tsystem\trequests\tmodel\ttemperature\ttop_p\tenable_thinking\tmax_tokens\tseed_ok"
                 "\tstatuses\tclient_no_reply\n")
    missing, timed = [], []
    for k, iid in enumerate(iids, 1):
        tgz = os.path.join(results, "pilot_%s_out.tgz" % iid)
        rows = os.path.join(results, "pilot_runs_%s.tsv" % iid)
        rep = os.path.join(results, "pilot_%s_report.txt" % iid)
        if os.path.exists(rep):
            shutil.copy(rep, os.path.join(out, "reports"))
        if os.path.exists(rows):
            rtext = open(rep, errors="replace").read() if os.path.exists(rep) else ""
            for s in copy_rows(rows, os.path.join(out, "rows", os.path.basename(rows)), rtext, iid):
                timed.append("%s\t%s" % (iid, s))
                print("time_limit: %s %s" % (iid, s), flush=True)
        if not (os.path.exists(tgz) and os.path.exists(rows) and os.path.exists(rep)):
            missing.append(iid)
            continue
        got = set()
        try:
            with tarfile.open(tgz, "r|gz") as tf:
                for m in tf:
                    if not m.isfile():
                        continue
                    if KEEP.match(m.name):
                        dest = os.path.join(out, "logs", m.name)
                        os.makedirs(os.path.dirname(dest), exist_ok=True)
                        with open(dest, "wb") as f:
                            shutil.copyfileobj(tf.extractfile(m), f)
                    else:
                        pm = PROXY.match(m.name)
                        if pm:
                            fh = (l.decode("utf-8") for l in tf.extractfile(m))
                            params.write("\t".join(str(x) for x in [iid, pm.group(1)] + proxy_summary(fh)) + "\n")
                            got.add(pm.group(1))
        except (tarfile.TarError, OSError, EOFError, ValueError) as e:
            missing.append("%s (archive unreadable: %s)" % (iid, e))
            continue
        for s in ("baseline", "reread", "v2"):
            if s not in got:
                params.write("%s\t%s\tNO PROXY LOG\n" % (iid, s))
        if k % 25 == 0:
            print("%d/%d" % (k, len(iids)), flush=True)
    params.close()
    with open(os.path.join(out, "time_limit.txt"), "w") as f:
        f.write("".join(t + "\n" for t in timed))
    with open(os.path.join(out, "missing.txt"), "w") as f:
        f.write("".join(m + "\n" for m in missing))
    print("done: %d tasks, %d missing or unreadable, %d time_limit" % (len(iids), len(missing), len(timed)))


if __name__ == "__main__":
    main()
