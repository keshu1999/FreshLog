"""Render reader-facing worked examples from real stale events.

Auto-selects the most readable event of each type (short snippets, few changes, modest gap),
or renders the exact events passed with --pick dataset/traj_id/step.
Output: out/examples/examples.md and examples.html
"""
import html
import json
import os

from .datasets import DATASETS
from .run import OUT, analyze_one, list_trajs

TITLES = {
    "own_edit_failed": "The agent tries to make an edit it already made",
    "view_failed": "The agent edits from an outdated view of the file",
    "masked_failed": "The context was compacted, and the agent edited from an out-of-date memory",
    "shell_failed": "A shell command changed the file behind the agent's back",
    "silent_duplicate_edit": "The agent re-applies its own change, and the code is silently duplicated",
    "line_number_after_change": "The agent inserts at a line number that has since shifted",
}
WRONG = {
    "own_edit_failed": "The agent's own edit at step {j} had already replaced this text, but the agent "
                       "kept acting on its earlier picture of the file.",
    "view_failed": "The view from step {j} went stale when the file changed at step {c}. Nothing marked it as outdated.",
    "masked_failed": "The step-{j} view had been masked out of the prompt; the agent reconstructed the text from "
                     "an older belief that the file had since changed.",
    "shell_failed": "A shell command at step {c} rewrote the file, but the agent kept acting on its step-{j} view.",
    "silent_duplicate_edit": "The edit from step {j} was already applied. Re-applying it succeeded silently and duplicated "
                             "code; no error tells the agent anything is wrong.",
    "line_number_after_change": "Line numbers from the step-{j} view shifted after the edit at step {c}; the insert "
                                "landed relative to stale numbering.",
}


def category(s):
    if s["consequence"] != "failed_edit":
        return s["consequence"]
    if s["stale_type"] == "S3":
        return "shell_failed"
    if s["stale_type"] == "S2":
        return "masked_failed"
    return "own_edit_failed" if s["belief_source"] == "own_edit" else "view_failed"


def score(s):
    b = s["believed"]
    lines = b.count("\n") + 1
    sc = 0
    sc += 3 if lines <= 3 else (1 if lines <= 6 else -3)
    sc += 2 if 12 <= len(b) <= 160 else -1
    sc += 2 if 1 <= len(s["change_steps"]) <= 2 else -len(s["change_steps"]) / 3
    sc += 2 if 3 <= s["gap_steps"] <= 40 else 0
    sc += 1 if s.get("recovery_steps", 0) and s["recovery_steps"] >= 2 else 0
    sc -= len(s["file"]) / 60
    return sc


def short(text, n=3, width=90):
    lines = (text or "").replace("\r\n", "\n").strip("\n").split("\n")
    lines = [l if len(l) <= width else l[:width] + "…" for l in lines[:n]]
    return "\n".join(lines) + ("\n…" if len((text or "").strip("\n").split("\n")) > n else "")


def act_summary(e):
    ed = e["edit"]
    if ed and ed["op"] == "replace":
        return f"edit: replace\n{short(ed['search'], 2)}\n→ with\n{short(ed['replace'], 3)}"
    if ed and ed["op"] in ("insert", "line_range"):
        return f"insert at line {ed.get('line')}:\n{short(ed['replace'], 3)}"
    if ed:
        return f"{ed['op']} {e['file']}"
    return short(e["action"], 2)


def _steps(n):
    return f"{n} step{'s' if n != 1 else ''} of other work"


def build(ds, tid, s, events):
    j, t, f = s["last_seen_step"], s["step"], s["file"]
    by = {e["step"]: e for e in events}
    cat = category(s)
    own = s["belief_source"] == "own_edit"
    rows = []
    if own:
        # the agent's own edit at step j is both where the belief comes from and the change itself
        e = by[j]
        rows.append({"step": j, "did": act_summary(e),
                     "believed": short(s["believed"]) + "  ✅ (true just before this edit)",
                     "truth": "now:\n" + short(e["edit"]["replace"]) if e["edit"] else ""})
        chs = [c for c in s["change_steps"] if c != j]
        last = j
    else:
        rows.append({"step": j, "did": "viewed " + f,
                     "believed": short(s["believed"]) + "  ✅ (true at this point)", "truth": "same"})
        chs = s["change_steps"]
        last = j
    for c in chs[:2]:
        if c - last - 1 > 0:
            rows.append({"step": "…", "did": _steps(c - last - 1), "believed": "", "truth": ""})
        e = by[c]
        truth = ("now:\n" + short(e["edit"]["replace"])) if e["edit"] and e["edit"].get("replace") else "file rewritten by the command"
        rows.append({"step": c, "did": act_summary(e), "believed": "(does not re-read this text)", "truth": truth})
        last = c
    if len(chs) > 2:
        rows.append({"step": "…", "did": f"{len(chs) - 2} more changes to {f}", "believed": "", "truth": ""})
        last = chs[-1]
    if t - last - 1 > 0:
        rows.append({"step": "…", "did": _steps(t - last - 1), "believed": "", "truth": ""})
    e = by[t]
    if s["consequence"] == "failed_edit":
        truth = "that text is no longer in the file.\nTool error: “not found”"
    elif s["consequence"] == "silent_duplicate_edit":
        lines = [l.strip() for l in (e["view"]["lines"].values() if e["view"] else [])]
        dups = [l for l in dict.fromkeys(lines) if len(l) > 8 and lines.count(l) >= 2]
        truth = "edit “succeeds”. These lines now appear twice:\n" + short("\n".join(dups), 3)
    else:
        truth = "lines above were added/removed since that view, so line numbers moved"
    rows.append({"step": t, "did": act_summary(e), "believed": short(s["believed"]) + "  ❌", "truth": truth})
    if s["consequence"] == "failed_edit":
        if s.get("never_recovered"):
            out = f"never recovered: the run ended {s['recovery_steps']} steps later without a successful edit to {f}"
        else:
            out = (f"recovered {s['recovery_steps']} steps later "
                   f"({s['recovery_tokens']:,} tokens of tool output spent in between)")
    elif s["consequence"] == "silent_duplicate_edit":
        out = "no error at all; the duplicated code stays unless the agent happens to notice it"
    else:
        out = "the insert is placed using out-of-date line numbers"
    c0 = (chs[0] if chs else j)
    if cat == "masked_failed":
        wrong = (f"Its step-{j} {'edit' if own else 'view'} had already been "
                 f"{'summarized' if 'summary' in s['context'] else 'masked'} out of the prompt, and the file had "
                 f"changed since. The agent acted on an out-of-date memory of the file.")
    else:
        wrong = WRONG[cat].format(j=j, c=c0)
    b2 = (f"recall(step {j}) returns the old text of {f} with no sign that it is out of date." if not own else
          f"The archive keeps the step-{j} action and older views of {f}, but nothing marks that this "
          f"text was already replaced.")
    return {
        "dataset": ds, "traj_id": tid, "step": t, "category": cat, "title": TITLES[cat],
        "setup": DATASETS[ds]["desc"], "file": f, "rows": rows, "outcome": out,
        "wrong": wrong, "freshlog": s["freshlog_warning"], "b2": b2,
        "fresh_visible": s["fresh_content_visible"],
    }


def select(stale, per_cat=1, picks=None):
    if picks:
        want = {tuple(p.split("/")) for p in picks}
        return [s for s in stale if (s["dataset"], s["traj_id"], str(s["step"])) in want]
    chosen, used = [], set()
    for cat in [c for c in TITLES if c != "line_number_after_change"]:  # hard to show in one table
        pool = sorted((s for s in stale if category(s) == cat and s["stale_type"] != "S3?"), key=score, reverse=True)
        k = 0
        for s in pool:
            if s["traj_id"] in used:
                continue
            chosen.append(s)
            used.add(s["traj_id"])
            k += 1
            if k == per_cat:
                break
    return chosen


def md_card(n, c):
    L = [f"### Example {n}: {c['title']}",
         f"*Task:* `{c['traj_id']}` · *Agent:* {c['setup']} · *File:* `{c['file']}`", "",
         "| Step | What the agent did | What the agent believed | What the file actually said |",
         "|---|---|---|---|"]
    cell = lambda x: str(x).replace("|", "\\|").replace("\n", "<br>")
    for r in c["rows"]:
        L.append(f"| {r['step']} | {cell(r['did'])} | {cell(r['believed'])} | {cell(r['truth'])} |")
    L += ["", f"**Outcome:** {c['outcome']}", f"**What went wrong:** {c['wrong']}",
          f"**FreshLog at step {c['step']}:** {c['freshlog']}", f"**Plain lossless archive (B2):** {c['b2']}",
          f"<sub>Source: {c['dataset']}/{c['traj_id']}, step {c['step']}. Fresh content was "
          f"{'visible' if c['fresh_visible'] else 'not visible'} in the prompt at that step.</sub>", ""]
    return "\n".join(L)


def html_page(cards):
    e = lambda s: html.escape(str(s))
    css = """:root{--bg:#fff;--fg:#101828;--mut:#667085;--line:#eaecf0;--bad:#b42318;--good:#067647;--card:#f9fafb}
@media (prefers-color-scheme:dark){:root{--bg:#0c111d;--fg:#f5f5f6;--mut:#94969c;--line:#1f242f;--card:#161b26;--bad:#f97066;--good:#47cd89}}
body{background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif;max-width:1000px;margin:0 auto;padding:16px}
.card{border:1px solid var(--line);border-radius:10px;padding:16px;margin:20px 0;background:var(--card)}
table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid var(--line);padding:6px;vertical-align:top;text-align:left}
th{color:var(--mut);font-size:13px}pre{font:12.5px/1.4 ui-monospace,Menlo,monospace;white-space:pre-wrap;margin:0}
.mut{color:var(--mut)}.fl{border-left:4px solid var(--good);padding:6px 10px;margin:8px 0}
.b2{border-left:4px solid var(--bad);padding:6px 10px;margin:8px 0}"""
    out = [f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
           f"<title>Stale-State Examples</title><style>{css}</style><h1>Stale-state examples from real agent runs</h1>"]
    for n, c in enumerate(cards, 1):
        out.append(f"<div class=card><h2>Example {n}: {e(c['title'])}</h2><p class=mut>Task <code>{e(c['traj_id'])}</code> · "
                   f"{e(c['setup'])} · file <code>{e(c['file'])}</code></p><table><tr><th>Step</th>"
                   "<th>What the agent did</th><th>What it believed</th><th>What the file actually said</th></tr>")
        for r in c["rows"]:
            out.append(f"<tr><td>{e(r['step'])}</td><td><pre>{e(r['did'])}</pre></td><td><pre>{e(r['believed'])}</pre></td>"
                       f"<td><pre>{e(r['truth'])}</pre></td></tr>")
        out.append(f"</table><p><b>Outcome:</b> {e(c['outcome'])}</p><p><b>What went wrong:</b> {e(c['wrong'])}</p>"
                   f"<div class=fl><b>FreshLog at step {c['step']}:</b> {e(c['freshlog'])}</div>"
                   f"<div class=b2><b>Plain lossless archive:</b> {e(c['b2'])}</div>"
                   f"<p class=mut>Source: {e(c['dataset'])}/{e(c['traj_id'])} step {c['step']}</p></div>")
    return "".join(out)


def render(src_dir, picks=None, per_cat=1):
    stale = [json.loads(l) for l in open(os.path.join(src_dir, "stale.jsonl"))]
    chosen = select(stale, per_cat, picks)
    paths = {}
    cards = []
    for s in chosen:
        ds = s["dataset"]
        paths.setdefault(ds, dict(list_trajs(ds)))
        res = analyze_one(ds, s["traj_id"], paths[ds][s["traj_id"]], keep_events=True)
        cards.append(build(ds, s["traj_id"], s, res["events"]))
    d = os.path.join(OUT, "examples")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "examples.md"), "w") as fh:
        fh.write("\n".join(md_card(n, c) for n, c in enumerate(cards, 1)))
    with open(os.path.join(d, "examples.html"), "w") as fh:
        fh.write(html_page(cards))
    with open(os.path.join(d, "examples.json"), "w") as fh:
        json.dump(cards, fh, indent=1)
    return cards
