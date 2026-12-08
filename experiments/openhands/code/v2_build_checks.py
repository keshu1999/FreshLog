"""Checks 1 to 5 of the replay's second build (Amendments 2 and 3), and the draw for check 6 (the V2 hand check).

Compares build 2's out/ with build 1's. Prints counts only, and writes the 10 drawn replies with their versions to
--hand (keep local: case ids and SWE-Gym text).
  1 nothing else changed: every request of build 1 is byte-identical in build 2, except SWE-Gym's B1 (Amendment 3)
  2 every main moment with B0 has V2
  3 V2 equals B0 except the editor's message, and keeps B0's text up to ERROR:\\n
  4 every verdict is already_applied, clean_merge or conflict, with B1's source and changed steps
  5 the verdict counts per dataset equal the dry run's

    python3 code/v2_build_checks.py --b1 <build 1 out/> --b2 <build 2 out/> --hand <hand-check folder>
"""
import argparse
import collections
import glob
import hashlib
import json
import os
import random
import sys

EXPECT = {"swe_rebench_oh": {"already_applied": 12, "clean_merge": 9, "conflict": 28},
          "swegym_oh": {"already_applied": 132, "clean_merge": 22, "conflict": 242}}
KINDS = ("already_applied", "clean_merge", "conflict")


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def tree(d):
    return {os.path.relpath(p, d): p for p in glob.glob(os.path.join(d, "**", "*"), recursive=True) if os.path.isfile(p)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--b1", required=True)
    ap.add_argument("--b2", required=True)
    ap.add_argument("--hand", required=True)
    a = ap.parse_args()
    out, ok = [], True

    def say(s):
        out.append(s)
        print(s)

    # ---- check 1: nothing else changed
    t1, t2 = tree(a.b1), tree(a.b2)
    req1 = {k for k in t1 if k.startswith("poc/requests/")}
    same = b1fix = bad = 0
    bad_list = collections.Counter()
    for k in sorted(req1):
        if k not in t2:
            bad += 1; bad_list["missing in build 2"] += 1; continue
        if sha(t1[k]) == sha(t2[k]):
            same += 1; continue
        o, n = json.load(open(t1[k])), json.load(open(t2[k]))
        fixed = (k.endswith("_B1.json") and os.path.basename(k).startswith("swegym_oh__")
                 and {x: y for x, y in o.items() if x != "messages"} == {x: y for x, y in n.items() if x != "messages"}
                 and o["messages"][:-1] == n["messages"][:-1]
                 and {x: y for x, y in o["messages"][-1].items() if x != "content"} ==
                 {x: y for x, y in n["messages"][-1].items() if x != "content"}
                 and n["messages"][-1]["content"] == "OBSERVATION:\n" + o["messages"][-1]["content"])
        if fixed:
            b1fix += 1
        else:
            bad += 1; bad_list[k.rsplit("_", 1)[-1]] += 1
    new = sorted(k for k in t2 if k.startswith("poc/requests/") and k not in req1)
    new_other = [k for k in new if not k.endswith("_V2.json")]
    fixed_files = {}
    for part in ("states", "prompts"):
        ks = {k for k in t1 if k.startswith(part + "/")} | {k for k in t2 if k.startswith(part + "/")}
        fixed_files[part] = sum(k in t1 and k in t2 and sha(t1[k]) == sha(t2[k]) for k in ks), len(ks)
    cases_same = sha(t1["cases.jsonl"]) == sha(t2["cases.jsonl"])
    c1 = bad == 0 and not new_other and cases_same and all(x == y for x, y in fixed_files.values())
    ok &= c1
    say(f"1. Nothing else changed: {'PASS' if c1 else 'FAIL'}. Build 1 request files: {len(req1)}; byte-identical "
        f"{same}; SWE-Gym B1 = 'OBSERVATION:\\n' + build 1's B1: {b1fix}; other differences {bad} {dict(bad_list)}. "
        f"New request files: {len(new)} (all V2: {not new_other}). states identical {fixed_files['states'][0]}/"
        f"{fixed_files['states'][1]}, prompts {fixed_files['prompts'][0]}/{fixed_files['prompts'][1]}, "
        f"cases.jsonl identical: {cases_same}.")

    # ---- checks 2-5 from build 2's poc rows and requests
    cases = {}
    for c in map(json.loads, open(os.path.join(a.b2, "cases.jsonl"))):
        cases[f"{c['dataset']}__{c['case_uid'].split('/')[-1]}"] = c
    rows = {r["case"]: r for r in map(json.loads, open(os.path.join(a.b2, "poc", "build_status.jsonl")))}
    rq = os.path.join(a.b2, "poc", "requests")
    main = [cid for cid, c in cases.items() if c["in_main_analysis"]]
    hasb0 = [cid for cid in main if os.path.exists(os.path.join(rq, f"{cid}_B0.json"))]
    hasv2 = [cid for cid in hasb0 if os.path.exists(os.path.join(rq, f"{cid}_V2.json"))]
    k15v2 = sum("V2" in (rows[cid].get("k15_dropped") or {}) for cid in main)
    c2 = len(hasv2) == len(hasb0) == 445
    ok &= c2
    say(f"2. Coverage: {'PASS' if c2 else 'FAIL'}. {len(hasv2)} of {len(hasb0)} main moments with B0 have V2 "
        f"(main moments: {len(main)}); V2 dropped by K15: {k15v2}.")
    c3bad, after = 0, collections.Counter()
    for cid in hasv2:
        b0, v2 = (json.load(open(os.path.join(rq, f"{cid}_{c}.json"))) for c in ("B0", "V2"))
        vm = rows[cid]["v2"]
        w = vm["b0_wrapper"] or ""
        good = (w and {x: y for x, y in b0.items() if x != "messages"} == {x: y for x, y in v2.items() if x != "messages"}
                and b0["messages"][:-1] == v2["messages"][:-1]
                and {x: y for x, y in b0["messages"][-1].items() if x != "content"} ==
                {x: y for x, y in v2["messages"][-1].items() if x != "content"}
                and b0["messages"][-1]["content"].startswith(w) and v2["messages"][-1]["content"].startswith(w)
                and vm["b0_editor_message"])
        c3bad += not good
        after[cid.split("__")[0]] += bool(vm["b0_text_after_message"])
    c3 = c3bad == 0
    ok &= c3
    say(f"3. Only the message differs: {'PASS' if c3 else 'FAIL'}. {len(hasv2) - c3bad} of {len(hasv2)} V2 requests equal "
        f"B0 except the editor's message, keeping B0's text up to ERROR:\\n. B0 replies with text after the editor's "
        f"message: SWE-rebench {after['swe_rebench_oh']}, SWE-Gym {after['swegym_oh']}.")
    cnt = collections.defaultdict(collections.Counter)
    c4bad = 0
    for cid in hasv2:
        vm = rows[cid]["v2"]
        cnt[cid.split("__")[0]][vm["verdict"]] += 1
        c4bad += (vm["verdict"] not in KINDS or
                  (vm["source_step"], vm["changed_steps"]) != (vm.get("b1_source_step"), vm.get("b1_changed_steps")))
    c4 = c4bad == 0
    ok &= c4
    say(f"4. Verdicts: {'PASS' if c4 else 'FAIL'}. {len(hasv2) - c4bad} of {len(hasv2)} are already_applied, clean_merge or "
        f"conflict with v2's source and changed steps equal to B1's.")
    c5 = all(dict(cnt[ds]) == EXPECT[ds] for ds in EXPECT)
    ok &= c5
    for ds in EXPECT:
        say(f"5. {ds}: " + ", ".join(f"{k} {cnt[ds][k]}" for k in KINDS) + f" ({sum(cnt[ds].values())}); dry run "
            + "/".join(str(EXPECT[ds][k]) for k in KINDS) + f": {'same' if dict(cnt[ds]) == EXPECT[ds] else 'DIFFERENT'}")

    # ---- check 6: the draw (seed 0, >= 2 per verdict), written locally for the checkers
    rng = random.Random(0)
    by = {k: sorted(c for c in hasv2 if rows[c]["v2"]["verdict"] == k) for k in KINDS}
    pick = []
    for k in KINDS:
        pick += rng.sample(by[k], min(2, len(by[k])))
    rest = sorted(set(hasv2) - set(pick))
    pick += rng.sample(rest, 10 - len(pick))
    os.makedirs(a.hand, exist_ok=True)
    sheet = ["# V2 hand check (keep local: it quotes SWE-Gym code)", "",
             "For each: is the verdict right for the versions, and are the lines shown the current file's (or the "
             "proposed merge's)? Write `correct` or `wrong: why` after **Check:**.", ""]
    for i, cid in enumerate(pick, 1):
        st = json.load(open(os.path.join(a.b2, "states", f"{cid}.json")))
        b0 = json.load(open(os.path.join(rq, f"{cid}_B0.json")))
        v2 = json.load(open(os.path.join(rq, f"{cid}_V2.json")))
        call = json.loads(b0["messages"][-2]["tool_calls"][0]["function"]["arguments"])
        vm = rows[cid]["v2"]
        bs = [json.loads(l) for l in open(os.path.join(a.b2, "build_status.jsonl"))]
        vsteps = next(r["version_steps"] for r in bs if f"{r['dataset']}__{r['case'].split('/')[-1]}" == cid)
        d = os.path.join(a.hand, f"{i:02d}")
        os.makedirs(d, exist_ok=True)
        for j, (txt, s) in enumerate(zip(st["old"] + [st["current"]], vsteps)):
            open(os.path.join(d, f"version_{j}_step{s}{'_CURRENT' if j == len(vsteps) - 1 else ''}.txt"), "w").write(txt)
        sheet += [f"## {i}. {cid} ({vm['verdict']}; quoted version step {vm['source_step']}, changed at {vm['changed_steps']})",
                  f"Versions: `{d}/`", "", "old_str:", "```", call.get("old_str", ""), "```", "new_str:", "```",
                  call.get("new_str", "") or "", "```", "V2 tool content:", "```", v2["messages"][-1]["content"], "```",
                  "**Check:** ", ""]
    open(os.path.join(a.hand, "HAND_CHECK.md"), "w").write("\n".join(sheet))
    say(f"6. Hand check: 10 drawn (seed 0; " + ", ".join(f"{k} {sum(rows[c]['v2']['verdict'] == k for c in pick)}"
                                                          for k in KINDS) + f"), sheet {a.hand}/HAND_CHECK.md")
    say("ALL CHECKS 1-5 PASS" if ok else "A CHECK FAILED: stop and tell the team (counts only)")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
