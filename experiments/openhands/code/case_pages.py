"""Case pages for blind audits, and the sheet of the development audit (30 cases per dataset from the pilot runs).

events_of and context_md also build the case pages of the validation audit (audit_sample.py). The development audit
checked the parser and the detector on 1,100 pilot runs before the measurement (R0).

Per dataset, drawn with seed 0 from the R0 output (r0_out.tgz, unpacked):
  10 failed-edit flags        stale.jsonl, consequence failed_edit (S1/S2/S3/S3?)
  10 duplicate flags          stale.jsonl, consequence silent_duplicate_edit
  10 unflagged failed edits   events the detector marks never_seen / mismatch_unchanged (a failed edit it did not
                              call stale)
If a group has fewer than 10, all are taken and the shortfall is written in the sheet's header.

Writes to --dest:
  audit_sheet_<dataset>.csv   what the auditor fills in. Group and detector verdict are NOT in it. Failed-edit flags
                              and unflagged failed edits look alike there (both failed edits), so the label is blind
  audit_key_<dataset>.csv     the detector's verdict per case id. Do not open until the sheet is filled
  cases/<case>.md             the evidence for one case: every recorded action on that file up to the case step and
                              2 steps after, with the tool's reply, and the full old_str
Development audit only: these numbers are never quoted as precision or prevalence.

    python3 code/case_pages.py --r0 <unpacked pilot output> --dest <audit folder> \
        --dataset swe_rebench_oh=swe_rebench_oh_longest25,swe_rebench_oh_random1000 --dataset swegym_oh=swegym_oh_longest25x3
"""
import argparse
import csv
import glob
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from oh_adapter import _fstale   # noqa: E402

SHEET = ["case", "traj_id", "step", "file", "what_the_agent_did", "label", "failure_reason", "notes"]
KEY = ["case", "group", "detector_says", "stale_type", "consequence", "last_seen_step", "change_steps", "tag"]
HELP = ("label: stale / not_stale / unsure.  failure_reason (failed edits only): non_unique / whitespace / never_seen / "
        "stale_text / other.  Judge from cases/<case>.md (and the raw file if needed), not from this sheet's order.")


def load_tag(r0, tag):
    base = os.path.join(r0, tag)
    raw = glob.glob(os.path.join(base, "raw", "*"))[0]
    stale = [json.loads(x) for x in open(os.path.join(base, "det", "stale.jsonl"))]
    return raw, stale


def events_of(parse, raw, tid, cache={}):   # noqa: B006  (memo across calls is intended)
    """Parsed events with the detector's per-event flags (never_seen, mismatch_unchanged, ...), which detect() adds."""
    if (raw, tid) not in cache:
        from fstale.detect import detect
        events, meta = parse(os.path.join(raw, tid + ".json"))
        detect(events, meta, tid, "audit")
        cache[(raw, tid)] = events
    return cache[(raw, tid)]


def context_md(case, tid, ev_list, step, file):
    out = [f"# {case}: `{tid}`, step {step}, file `{file}`", "",
           "Every recorded action on this file up to the case step (including shell commands that name it), then 2 "
           "steps after. Tool replies cut at 3,000 characters. The case step is marked **>>>**.", ""]
    base = os.path.basename(file)
    # the file's own events, plus any shell step whose command names the file (git stash, mv, sed -i, python script
    # runs that print it...), so changes no edit recorded are visible; then the 2 steps after the case
    keep = [e for e in ev_list if (e["step"] <= step and (e.get("file") == file or
            (e["cmd"] in ("execute_bash", "bash") and base in (e.get("action") or "")))) or step < e["step"] <= step + 2]
    for e in keep:
        mark = "**>>> CASE STEP**  " if e["step"] == step else ""
        out.append(f"## {mark}step {e['step']}: `{e['cmd']}` ({e['kind']})")
        if e.get("edit") and e["edit"].get("search") is not None:
            out += ["old_str:", "```", e["edit"]["search"], "```", "new_str:", "```", e["edit"].get("replace", ""), "```"]
        elif e.get("edit") and e["edit"].get("op") in ("create", "insert"):
            out += ["```", e["action"][:300], "```", f"{e['edit']['op']} text:", "```", e["edit"].get("replace", ""), "```"]
        else:
            out += ["```", e["action"][:1500], "```"]
        out += ["reply:", "```", (e["obs"] or "")[:3000], "```", ""]
    return "\n".join(out)


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--r0", required=True, help="unpacked r0_out.tgz")
    p.add_argument("--dest", required=True)
    p.add_argument("--dataset", action="append", required=True, help="NAME=tag1,tag2 (tags pooled)")
    p.add_argument("--n", type=int, default=10)
    p.add_argument("--seed", type=int, default=0)
    a = p.parse_args(argv)
    _fstale()
    from fstale.parse_openhands import parse
    os.makedirs(os.path.join(a.dest, "cases"), exist_ok=True)
    for spec in a.dataset:
        name, tags = spec.split("=")
        rng = random.Random(a.seed)
        pools = {"failed_edit_flag": [], "duplicate_flag": [], "unflagged_failed_edit": []}
        seen_traj = set()
        for tag in tags.split(","):
            raw, stale = load_tag(a.r0, tag)
            for s in stale:
                grp = {"failed_edit": "failed_edit_flag", "silent_duplicate_edit": "duplicate_flag"}.get(s["consequence"])
                if grp and (s["traj_id"], s["step"]) not in seen_traj:
                    pools[grp].append((tag, raw, s["traj_id"], s["step"], s["file"], s))
            for f in sorted(glob.glob(os.path.join(raw, "*.json"))):
                tid = os.path.basename(f)[:-5]
                if tid == "results" or tid in seen_traj:
                    continue
                seen_traj.add(tid)
                for e in events_of(parse, raw, tid):
                    if set(e.get("flags") or []) & {"never_seen", "mismatch_unchanged"}:
                        pools["unflagged_failed_edit"].append((tag, raw, tid, e["step"], e["file"], None))
            seen_traj |= {(s["traj_id"], s["step"]) for s in stale}
        picks, short = [], []
        for grp in sorted(pools):
            pool = sorted(pools[grp], key=lambda x: (x[2], x[3]))
            take = rng.sample(pool, min(a.n, len(pool)))
            if len(take) < a.n:
                short.append(f"{grp}: {len(take)} of {a.n} (all there are)")
            picks += [(grp,) + t for t in take]
        rng.shuffle(picks)
        with open(os.path.join(a.dest, f"audit_sheet_{name}.csv"), "w", newline="") as sh, \
                open(os.path.join(a.dest, f"audit_key_{name}.csv"), "w", newline="") as kh:
            ws, wk = csv.writer(sh), csv.writer(kh)
            sh.write(f"# {HELP}\n")
            if short:
                sh.write(f"# shortfall: {'; '.join(short)}\n")
            ws.writerow(SHEET)
            wk.writerow(KEY)
            for i, (grp, tag, raw, tid, step, file, s) in enumerate(picks, 1):
                case = f"{name}-{i:02d}"
                evs = events_of(parse, raw, tid)
                ev = next(e for e in evs if e["step"] == step)
                ws.writerow([case, tid, step, file, ev["action"][:300].replace("\n", "\\n"), "", "", ""])
                wk.writerow([case, grp, "stale" if s else "not_stale (" + ",".join(ev.get("flags") or []) + ")",
                             (s or {}).get("stale_type", ""), (s or {}).get("consequence", ""),
                             (s or {}).get("last_seen_step", ""), (s or {}).get("change_steps", ""), tag])
                with open(os.path.join(a.dest, "cases", case + ".md"), "w") as fh:
                    fh.write(context_md(case, tid, evs, step, file))
        print(f"[{name}] {len(picks)} cases; pools: { {k: len(v) for k, v in pools.items()} }"
              + (f"; shortfall: {'; '.join(short)}" if short else ""))


if __name__ == "__main__":
    main()
