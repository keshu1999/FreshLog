"""Check 6 of the replay's second build (Amendment 4): the hand check of 10 V2 replies, planned with two blind checkers.

`sheets` lays out the 10 cases d1_v2_checks.py drew (seed 0) for each checker: the stale call, v2's reply, and three
diffs (what the edit changes, what changed in the file since the quoted version, and for a clean merge what the
proposed result changes in the current file). The marks are the checkers' own. `compare` counts the marks: each
checker's correct out of 10 and how many replies got different marks. It prints counts only.
Everything it writes stays in the hand-check folder, which quotes SWE-Gym code and is not published.

    python3 code/v2_hand_check.py sheets --b2 <build 2 out/> --hand <hand-check folder> --checkers a,b
    python3 code/v2_hand_check.py compare --hand <hand-check folder> --checkers a,b
"""
import argparse
import csv
import difflib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

RULES = """## What to check (both questions per reply)
1. **Is the verdict right for the versions?** The quoted version is the last earlier version that contains `old_str`
   (folder file named in the header). Compare what the edit changes (diff A) with what changed in the file since then (diff B):
   - **already_applied:** every change of diff A is already in the current file.
   - **clean_merge:** diff A's changes touch lines that diff B did not change (and do not sit right next to them);
     the proposed result (diff C) is the current file plus exactly diff A's changes.
   - **conflict:** diff A changes lines that diff B also changed (or the merge is not safe: the quoted text occurs twice
     in the quoted version, or an added/removed line repeats inside the quoted lines).
2. **Are the lines shown right?** already_applied and conflict: the numbered lines must be the current file's lines
   (`version_*_CURRENT.txt`) at those numbers. clean_merge: they must be the proposed result's lines (diff C applied).
   The reply also names steps ("Your edit at step S", "changed at step(s) ..."): they must match the versions' steps.

Mark each case `correct` or `wrong: <what kind of error>` in your marks file. Do not look at the other checker's marks.
"""


def udiff(a, b, na, nb, n=2):
    d = list(difflib.unified_diff(a.split("\n"), b.split("\n"), na, nb, n=n, lineterm=""))
    return "\n".join(d) if d else "(no difference)"


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    x = sp.add_parser("sheets"); x.add_argument("--b2", required=True); x.add_argument("--hand", required=True)
    x.add_argument("--checkers", required=True)
    x = sp.add_parser("compare"); x.add_argument("--hand", required=True); x.add_argument("--checkers", required=True)
    a = ap.parse_args()
    who = a.checkers.split(",")
    if a.cmd == "sheets":
        sheets(a, who)
    else:
        compare(a, who)


def sheets(a, who):
    import oh_conditions as OC
    from fstale.common import contains  # noqa: F401  (path set by oh_conditions' callers; see below)
    src = open(os.path.join(a.hand, "HAND_CHECK.md")).read()
    cases = re.findall(r"^## (\d+)\. (\S+) \((\w+);", src, re.M)
    rows = {r["case"]: r for r in map(json.loads, open(os.path.join(a.b2, "poc", "build_status.jsonl")))}
    bs = {f"{r['dataset']}__{r['case'].split('/')[-1]}": r for r in map(json.loads, open(os.path.join(a.b2, "build_status.jsonl")))}
    rq = os.path.join(a.b2, "poc", "requests")
    FLV2 = OC.load_v2()
    out = ["# V2 hand check: 10 replies (build 2, check 6)", "",
           "Keep this local: it quotes SWE-Gym code.", "", RULES]
    for i, cid, verdict in cases:
        st = json.load(open(os.path.join(a.b2, "states", f"{cid}.json")))
        vs, steps = st["old"] + [st["current"]], bs[cid]["version_steps"]
        b0 = json.load(open(os.path.join(rq, f"{cid}_B0.json")))
        v2 = json.load(open(os.path.join(rq, f"{cid}_V2.json")))
        call = json.loads(b0["messages"][-2]["tool_calls"][0]["function"]["arguments"])
        old, new, f = call.get("old_str") or "", call.get("new_str") or "", bs[cid]["file"]
        vm = rows[cid]["v2"]
        qi = max(j for j in range(len(vs) - 1) if contains(vs[j], old))
        cur = vs[-1]
        quoted = vs[qi]
        intended = quoted.replace(old, new, 1) if old in quoted else None
        d = os.path.join(a.hand, f"{int(i):02d}")
        files = sorted(os.listdir(d))
        out += [f"## Case {i}", "",
                f"- File: `{f}`. Versions (oldest first) in `{d}/`: " + ", ".join(f"`{x}`" for x in files),
                f"- v2's verdict: **{verdict}**. Quoted version: step {vm['source_step']} "
                f"(`{files[qi]}`). Later changes at step(s) {vm['changed_steps']}.", "",
                "**The stale call** (`old_str` → `new_str`):", "```diff", udiff(old, new, "old_str", "new_str", n=3), "```", "",
                "**Diff A: what the edit changes in the quoted version**:", "```diff",
                udiff(quoted, intended, "quoted version", "quoted + edit") if intended is not None else
                "(old_str matches the quoted version only with trailing whitespace ignored; compare old_str/new_str above)",
                "```", "",
                "**Diff B: what changed in the file since the quoted version**:", "```diff",
                udiff(quoted, cur, f"quoted version (step {vm['source_step']})", "current file"), "```", ""]
        if verdict == "clean_merge":
            vers = [{"step": s, "text": t, "source": "initial" if s < 0 else "edit_tool"} for t, s in zip(vs, steps)]
            v = FLV2.check_edit(vers, old, new, f)
            out += ["**Diff C: what the proposed result changes in the current file**:", "```diff",
                    udiff(cur, v.proposed_text or "", "current file", "proposed result"), "```", ""]
        out += ["**v2's reply as the agent sees it (V2's tool message)**:", "```", v2["messages"][-1]["content"], "```", ""]
    for w in who:
        open(os.path.join(a.hand, f"HAND_CHECK_{w}.md"), "w").write("\n".join(out).replace(
            "# V2 hand check: 10 replies", f"# V2 hand check for {w}: 10 replies"))
        mp = os.path.join(a.hand, f"marks_{w}.csv")
        if not os.path.exists(mp):
            with open(mp, "w", newline="") as fh:
                wr = csv.writer(fh)
                wr.writerow(["case", "mark", "note"])
                for i, _, _ in cases:
                    wr.writerow([i, "", ""])
    print(f"{len(cases)} cases; sheets " + ", ".join(f"HAND_CHECK_{w}.md + marks_{w}.csv" for w in who) + f" in {a.hand}")


def compare(a, who):
    marks = {}
    for w in who:
        rows = list(csv.DictReader(open(os.path.join(a.hand, f"marks_{w}.csv"))))
        m = {r["case"]: r["mark"].strip().lower() for r in rows}
        blank = [c for c, x in m.items() if not x]
        if blank:
            sys.exit(f"{w}: {len(blank)} of {len(m)} cases not marked yet")
        marks[w] = m
    for w in who:
        ok = sum(x == "correct" for x in marks[w].values())
        print(f"{w}: {ok} of {len(marks[w])} correct")
    if len(who) == 2:
        diff = sum((marks[who[0]][c] == "correct") != (marks[who[1]][c] == "correct") for c in marks[who[0]])
        print(f"replies with different marks: {diff}")
    wrong = sum(x != "correct" for m in marks.values() for x in m.values())
    print("ANY WRONG REPLY: stop and tell the team the kind of error (no case id)" if wrong else "no reply marked wrong")


if __name__ == "__main__":
    for _c in (os.environ.get("FRESHLOG_MEASUREMENT", ""), os.path.join(HERE, "..", "..", "..", "freshlog")):
        if _c and os.path.isdir(os.path.join(_c, "fstale")):
            sys.path.insert(0, os.path.abspath(_c))
            break
    from fstale.common import contains   # noqa: E402,F401
    main()
