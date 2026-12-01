"""Gate 2: pilot report. One HTML page with a coverage check and a readable timeline per trajectory.

Read it end to end: every highlighted row should be a real stale event, and no obvious stale
event should be unhighlighted. The coverage table shows any field that is never populated.
"""
import collections
import html
import os

from .datasets import DATASETS

BADGE = {
    "S1": ("#b42318", "S1 stale (source in view)"), "S2": ("#c4320a", "S2 stale (source masked)"),
    "S3": ("#7a2e0e", "S3 stale (shell change)"), "S3?": ("#93370d", "S3? possible script change"),
    "never_seen": ("#475467", "never seen (not stale)"), "mismatch_unchanged": ("#475467", "mismatch, unchanged"),
    "R_visible": ("#175cd3", "wasted re-read"), "R_masked": ("#6941c6", "re-read forced by masking"),
    "H": ("#067647", "history lookup"),
}
CSS = """
:root{--bg:#fff;--fg:#101828;--mut:#667085;--line:#eaecf0;--hl:#fef3f2;--card:#f9fafb}
@media (prefers-color-scheme:dark){:root{--bg:#0c111d;--fg:#f5f5f6;--mut:#94969c;--line:#1f242f;--hl:#2a1310;--card:#161b26}}
body{background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,sans-serif;margin:0 auto;max-width:1200px;padding:16px}
h1{font-size:22px}h2{font-size:18px;margin-top:28px}table{border-collapse:collapse;width:100%;margin:8px 0}
td,th{border-bottom:1px solid var(--line);padding:4px 6px;text-align:left;vertical-align:top}
th{color:var(--mut);font-weight:600}tr.flag{background:var(--hl)}
code,pre{font:12px/1.35 ui-monospace,Menlo,monospace;white-space:pre-wrap;word-break:break-word;margin:0}
.b{display:inline-block;color:#fff;border-radius:4px;padding:0 5px;margin:1px;font-size:11px}
details{border:1px solid var(--line);border-radius:6px;margin:8px 0;padding:6px 10px;background:var(--card)}
summary{cursor:pointer}.mut{color:var(--mut)}.warn{color:#b42318}.ok{color:#067647}
.stale{border-left:3px solid #b42318;padding:4px 8px;margin:6px 0;background:var(--hl)}
"""


def esc(s, n=None):
    s = s if isinstance(s, str) else str(s)
    if n and len(s) > n:
        s = s[:n] + " …"
    return html.escape(s)


def badges(flags):
    out = []
    for f in flags:
        col, label = BADGE.get(f, ("#344054", f))
        out.append(f'<span class="b" style="background:{col}" title="{esc(label)}">{esc(f)}</span>')
    return "".join(out)


def coverage(results):
    """Per-dataset field population + classification check."""
    rows = []
    for ds in sorted({r[0] for r in results}):
        evs = [e for d, _, res in results if d == ds for e in res["events"]]
        stale = [s for d, _, res in results if d == ds for s in res["stale"]]
        tool = [e for e in evs if e["kind"] != "no_action"]
        c = collections.Counter
        status = c(e["edit"]["status"] for e in evs if e["edit"])
        shell_first = c((e["action"].split() or ["?"])[0] for e in evs if e["kind"] == "shell")
        fields = {
            "events with a file key": sum(1 for e in evs if e["file"]),
            "events with a parsed view": sum(1 for e in evs if e["view"]),
            "edits with search text": sum(1 for e in evs if e["edit"] and e["edit"].get("search")),
            "edits with a line number": sum(1 for e in evs if e["edit"] and e["edit"].get("line")),
            "shell cmds flagged as writes": sum(1 for e in evs if e["shell"] and e["shell"]["write_kinds"]),
            "shell writes with known target file": sum(1 for e in evs if e["shell"] and e["shell"]["targets"]),
            "untracked script runs": sum(1 for e in evs if e["shell"] and e["shell"]["unknown_write"]),
            "history commands": sum(1 for e in evs if e["history"]),
            "obs_tokens > 0": sum(1 for e in evs if e["obs_tokens"] > 0),
            "stale: freshlog_warning text": sum(1 for s in stale if s["freshlog_warning"]),
            "stale: change_steps": sum(1 for s in stale if s["change_steps"]),
            "stale: recovery_steps": sum(1 for s in stale if s.get("recovery_steps") is not None),
        }
        rows.append({
            "ds": ds, "trajs": sum(1 for d, *_ in results if d == ds), "steps": len(evs),
            "classified": 100.0 * sum(1 for e in tool if e["kind"] != "other") / max(1, len(tool)),
            "parse_errors": [e["parse_error"] for e in evs if e["parse_error"]][:10],
            "kinds": dict(c(e["kind"] for e in evs)), "status": dict(status),
            "fields": fields, "shell_top": shell_first.most_common(25),
        })
    return rows


def timeline(ds, tid, res):
    stale_at = {s["step"]: s for s in res["stale"]}
    out = [f'<details{" open" if res["stale"] else ""}><summary><b>{esc(tid)}</b> '
           f'<span class="mut">{esc(ds)} · {res["summary"]["context"]} · {len(res["events"])} steps · '
           f'{res["summary"]["stale_total"]} stale · {res["summary"]["never_seen"]} never-seen · '
           f'{res["summary"]["R_visible"] + res["summary"]["R_masked"]} re-reads</span></summary>']
    out.append("<table><tr><th>#</th><th>kind</th><th>file</th><th>action</th><th>result</th><th>flags</th></tr>")
    for e in res["events"]:
        fl = e.get("flags", [])
        res_txt = e["edit"]["status"] if e["edit"] else ("view" if e["view"] else "")
        out.append(f'<tr class="{"flag" if any(f in ("S1", "S2", "S3", "S3?") for f in fl) else ""}">'
                   f'<td>{e["step"]}</td><td>{e["kind"]}</td><td><code>{esc(e["file"] or "", 60)}</code></td>'
                   f'<td><details><summary><code>{esc(e["action"], 140)}</code></summary>'
                   f'<pre class="mut">{esc(e["obs"], 1500)}</pre></details></td>'
                   f'<td>{esc(res_txt)}</td><td>{badges(fl)}</td></tr>')
        s = stale_at.get(e["step"])
        if s:
            out.append(f'<tr class="flag"><td></td><td colspan="5"><div class="stale">'
                       f'<b>{s["stale_type"]}</b> · {esc(s["consequence"])} · belief from <b>{s["belief_source"]}</b> '
                       f'at step {s["last_seen_step"]} · changed at {s["change_steps"]} by {s["change_source"]} · '
                       f'source visible: {s["source_visible"]} · fresh content visible: {s["fresh_content_visible"]}'
                       f'<br><span class="warn">{esc(s["freshlog_warning"] or "")}</span>'
                       f'<pre>{esc(s["believed"])}</pre></div></td></tr>')
    out.append("</table></details>")
    return "".join(out)


def write(results, path, title="Pilot report"):
    cov = coverage(results)
    parts = [f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
             f"<title>{esc(title)}</title><style>{CSS}</style><h1>{esc(title)}</h1>",
             "<p class=mut>Gate 2 check: (1) coverage numbers look sane and no field is stuck at 0; "
             "(2) every red row is a real stale event; (3) no obvious stale event is missed. "
             "Click an action to see the raw observation.</p>"]
    for c in cov:
        ok = c["classified"] >= 98
        parts.append(f"<h2>Coverage: {esc(c['ds'])} <span class=mut>({esc(DATASETS.get(c['ds'], {}).get('desc', ''))})</span></h2>"
                     f"<p>{c['trajs']} trajectories, {c['steps']} steps. Tool steps classified: "
                     f"<b class={'ok' if ok else 'warn'}>{c['classified']:.1f}%</b> (target ≥ 98%). "
                     f"Parse errors: {len(c['parse_errors'])} {esc('; '.join(c['parse_errors'][:3]))}</p>")
        parts.append("<table><tr><th>tracked field</th><th>count</th></tr>" + "".join(
            f"<tr><td>{esc(k)}</td><td class={'warn' if v == 0 else ''}>{v}</td></tr>" for k, v in c["fields"].items())
            + "</table>")
        parts.append(f"<p><b>Step kinds</b> {esc(c['kinds'])}<br><b>Edit outcomes</b> {esc(c['status'])}</p>")
        parts.append("<details><summary>Top shell commands (check that file-writing ones are caught)</summary><p>"
                     + ", ".join(f"<code>{esc(k)}</code>×{v}" for k, v in c["shell_top"]) + "</p></details>")
    parts.append("<h2>Timelines</h2>")
    parts += [timeline(ds, tid, res) for ds, tid, res in results]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write("".join(parts))
    return cov
