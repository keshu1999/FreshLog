"""Rebuild the real file state of a recorded run up to step t, and feed the FreshLog engine.

The repo is checked out at the run's base commit, then steps 0..t-1 are replayed:
  * successful edit / insert / create: applied, then checked against the window the tool printed
  * shell commands that write named files (git restore/checkout/stash, sed -i, redirects, mv/cp/rm):
    run in the checkout with /testbed mapped to it
  * other shell commands (python, pytest, ...): skipped; flagged if they might write files
After each step the engine re-hashes tracked files; file windows shown to the agent are recorded as
agent observations. Every printed window is compared with the rebuilt file (fidelity check).

  python -m poc.replay --check        # all cases: fidelity + dashboard at t
"""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys

import yaml

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from fstale.parse_sweagent import parse   # noqa: E402
from fstale.run import list_trajs         # noqa: E402
from poc.freshlog import FreshLog         # noqa: E402

REPOS = os.path.join(HERE, "data", "repos")
WORK = os.path.join(HERE, "data", "poc_worktrees")
SAFE_SHELL = re.compile(r"^\s*(cd\s+\S+\s*&&\s*)?(git\s+(restore|checkout|stash)|sed\s+-i|rm|mv|cp|mkdir|touch|echo|cat|printf)\b")


def load_cases(path=None):
    """Cases from poc/cases.yaml, or another case file (argument, or the POC_CASES environment variable)."""
    path = path or os.environ.get("POC_CASES") or os.path.join(HERE, "poc", "cases.yaml")
    with open(path) as fh:
        return yaml.safe_load(fh)


def traj_path(case):
    return dict(list_trajs(case["dataset"]))[case["instance"]]


def base_commit(traj):
    rc = traj["replay_config"]
    rc = json.loads(rc) if isinstance(rc, str) else rc
    return rc["env"]["repo"]["base_commit"]


def checkout(case, commit):
    name = case["repo"].rstrip("/").split("/")[-1].removesuffix(".git")
    src = os.path.join(REPOS, name)
    if not os.path.isdir(src):
        subprocess.run(["git", "clone", "-q", "--filter=blob:none", "--no-checkout", case["repo"], src], check=True)
    dst = os.path.join(WORK, case["id"])
    if os.path.isdir(dst):
        subprocess.run(["git", "-C", src, "worktree", "remove", "--force", dst], check=False, capture_output=True)
    os.makedirs(WORK, exist_ok=True)
    subprocess.run(["git", "-C", src, "worktree", "add", "-q", "--detach", "--force", dst, commit],
                   check=True, capture_output=True)
    return dst


def _lines(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    out = text.split("\n")
    return out[:-1] if out and out[-1] == "" else out


def _write(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _matches(path, view):
    """Do the rebuilt file's lines equal the lines the tool printed?"""
    if not os.path.exists(path):
        return False
    lines = _lines(path)
    # FreshLog v1-run patch 3: the window header states the file's total length ("(16 lines total)"); compare it too.
    # Without this, an extra blank line after the printed lines passes (ct_qwen_masking django-13012 step 18) and every
    # later window is off by one. This makes the fidelity check stricter, never looser.
    if view.get("total") is not None and len(lines) != view["total"]:
        return False
    return all(0 < n <= len(lines) and lines[n - 1].rstrip() == txt.rstrip() for n, txt in view["lines"].items())


def _apply_replace(path, search, replace, replace_all, view):
    """Apply SWE-agent's windowed edit. Pick the occurrence whose result matches the printed window."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    starts = [m.start() for m in re.finditer(re.escape(search), text)]
    candidates = []
    if replace_all:
        candidates.append(text.replace(search, replace))
    candidates += [text[:i] + replace + text[i + len(search):] for i in starts]
    if not replace_all and len(starts) > 1:
        # FreshLog v1-run patch 2: recorded runs show the tool replacing EVERY occurrence even with replace-all False
        # ("Replaced 18 occurrences", ct_qwen_masking pytest-7982 step 45). Try that last; the printed window decides.
        candidates.append(text.replace(search, replace))
    for cand in candidates:
        _write(path, cand)
        if view is None or _matches(path, view):
            return True
    _write(path, candidates[0] if candidates else text)
    return False


def _apply_insert(path, text, line, view=None):
    lines = _lines(path) if os.path.exists(path) else []
    new = text.split("\n")
    # FreshLog v1-run patch 1: what the tool did can differ from its docs, so build the possible results and keep the
    # one that matches the window the tool printed (as _apply_replace already does for edits). The original result
    # is always candidate 0, so whenever it was right, nothing changes.
    #   (a) position: documented "after <line>", but recorded windows show text landing AT <line>
    #       (ct_qwen_raw pytest-6197 step 12: insert ... 5 -> "5:changedir = .")
    #   (b) trailing newlines of the text add no empty lines: one dropped (ct_qwen_masking django-13012 step 21: 5 lines,
    #       16 -> 21) or all of them (ct_masking django-12304 step 12: text ends "\n\n", tool shows 20 lines, not 21/22)
    variants = [new]
    if len(new) > 1 and new[-1] == "":
        variants.append(new[:-1])
        stripped = list(new)
        while len(stripped) > 1 and stripped[-1] == "":
            stripped.pop()
        if stripped != new[:-1]:
            variants.append(stripped)
    candidates = []
    for nv in variants:
        if line is None:
            candidates.append(lines + nv)
        else:
            candidates.append(lines[:line] + nv + lines[line:])
            if line > 0:
                candidates.append(lines[:line - 1] + nv + lines[line - 1:])
    for cand in candidates:
        _write(path, "\n".join(cand) + "\n")
        if view is None or _matches(path, view):
            return True
    _write(path, "\n".join(candidates[0]) + "\n")
    return False


def replay(case, verbose=False):
    with open(traj_path(case)) as fh:
        traj = json.load(fh)
    events, meta = parse(traj_path(case))
    root = checkout(case, base_commit(traj))
    fl = FreshLog(root)
    t = case["t"]
    report = {"case": case["id"], "views_checked": 0, "views_matched": 0, "target_views": 0,
              "target_matched": 0, "mismatches": [], "skipped_shell": [], "ran_shell": [], "edit_unverified": []}

    for ev in events[:t]:
        s, f, e = ev["step"], ev["file"], ev["edit"]
        source = "edit_tool"
        if e and f and e["status"] == "ok":
            fl.track(f, s)
            path = os.path.join(root, f)
            if e["op"] == "create":
                _write(path, "")
            elif e["op"] == "replace":
                args = shlex.split(ev["action"].split(None, 0)[0])[1:]
                replace_all = len(args) > 2 and args[2].lower() == "true"
                if not os.path.exists(path) or not _apply_replace(path, e["search"], e["replace"], replace_all, ev["view"]):
                    report["edit_unverified"].append(s)
            elif e["op"] == "insert":
                if not _apply_insert(path, e["replace"], e["line"], ev["view"]):
                    report["edit_unverified"].append(s)
        elif ev["shell"]:
            source = "shell"
            sh = ev["shell"]
            cmd = ev["action"]
            if sh["write_kinds"] and SAFE_SHELL.match(cmd):
                cmd = cmd.replace("/testbed", root)
                for k in sh["targets"]:
                    fl.track(k, s)
                subprocess.run(cmd, shell=True, cwd=root, capture_output=True, timeout=60)
                report["ran_shell"].append(s)
            elif sh["write_kinds"] or sh["unknown_write"]:
                report["skipped_shell"].append((s, cmd[:80]))
        fl.after_step(s, source)

        v = ev["view"]
        if v and v["file"] and not v.get("partial") and v["lines"]:
            fl.agent_observed(v["file"], s)
            ok = _matches(os.path.join(root, v["file"]), v)
            report["views_checked"] += 1
            report["views_matched"] += ok
            if v["file"] == case["file"]:
                report["target_views"] += 1
                report["target_matched"] += ok
            if not ok:
                report["mismatches"].append((s, v["file"]))
    report["dashboard_at_t"] = fl.dashboard()
    report["history"] = fl.history(case["file"])
    return fl, root, events, report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--case")
    a = ap.parse_args()
    for case in load_cases():
        if a.case and case["id"] != a.case:
            continue
        _, root, _, r = replay(case)
        print(f"\n== {case['id']} {case['instance']} t={case['t']}  ({root})")
        print(f"   views matched: {r['views_matched']}/{r['views_checked']}   "
              f"target file views matched: {r['target_matched']}/{r['target_views']}")
        print(f"   shell run: {r['ran_shell']}   edits unverified: {r['edit_unverified']}")
        print(f"   shell skipped (may write): {r['skipped_shell'][:6]}")
        print(f"   mismatched views: {r['mismatches'][:10]}")
        print(f"   {case['file']} versions: {[(v['step'], v['source']) for v in r['history']]}")
        print(f"   dashboard at t: {r['dashboard_at_t'] or '(empty: every last read is current)'}")


if __name__ == "__main__":
    main()
