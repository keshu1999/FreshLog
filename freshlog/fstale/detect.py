"""Stale-state detection over normalized step events.

Ground truth comes from the environment itself, so no replay is needed:
  * a view shows exactly what the file contained at that step;
  * an edit tool reporting "text not found" proves the text is gone at that step;
  * successful edits (and targeted shell writes) mark when a file changed.

Event types (see README):
  S1  stale belief, its source still visible in the prompt
  S2  stale belief whose source was masked/summarized away
  S3  stale belief where the change came from a shell command
  S3? text seen, no recorded change, but an untracked script ran in between (possible S3)
  never_seen          failed edit on text the agent never saw (hallucination, NOT staleness)
  mismatch_unchanged  text seen, file unchanged, still not found (tool/whitespace issue, NOT staleness)
  R   wasted re-read of unchanged content (R_visible: still in prompt; R_masked: forced by masking)
  H   history-recovery command (git diff/stash/show, undo_edit, .bak copies)
"""
from .common import contains, make_visibility, view_text
from .freshlog_sim import FreshLogSim

REREAD_OVERLAP = 0.8


def _snip(text, n=3):
    lines = (text or "").strip("\n").split("\n")
    out = "\n".join(lines[:n])
    return out + ("\n…" if len(lines) > n else "")


def _duplicated_in_view(e, view):
    """Confirm a re-applied edit really duplicated code: an added line shows up twice in the result."""
    if not view:
        return False
    added = [l.strip() for l in e["replace"].split("\n")
             if len(l.strip()) > 8 and l.strip() not in e["search"]]
    shown = [l.strip() for l in view["lines"].values()]
    return any(shown.count(a) >= 2 for a in added)


def _own_warning(fl, f, j, t):
    later = [c[0] for c in fl.changes(f, j, t)]
    more = f" (and changed again at step{'s' if len(later) > 1 else ''} {', '.join(map(str, later))})" if later else ""
    return f"⚠ {f}: your edit at step {j} already replaced this text{more}. Use latest({f})."


def detect(events, meta, traj_id, dataset):
    obs_vis, act_vis, ctx_label = make_visibility(meta.get("processor"), meta.get("recorded_context"))
    fl = FreshLogSim()
    views = {}      # file -> [ {step, version, text, lines:set, partial} ]
    ok_edits = {}   # file -> [ {step, search, replace, version_after} ]
    unknown_writes = []
    stale, rereads, hist = [], [], []
    change_src = {"edit_tool": 0, "shell": 0}

    def recovery(t, f):
        """Steps/tokens until the next successful edit of f (the cost of the failure)."""
        toks, k = 0, 0
        for e2 in events[t + 1:]:
            k += 1
            toks += e2["obs_tokens"]
            if e2["file"] == f and e2["edit"] and e2["edit"]["status"] == "ok":
                return k, toks, False
        return k, toks, True

    def fresh_visible(f, t, region=None):
        """Is a current-version window of f in the prompt? With region, it must show that line."""
        cur = fl.current(f)
        return any(v["version"] == cur and obs_vis(v["step"], t) and (region is None or region in v["lines"])
                   for v in views.get(f, []))

    def visible_copies(text, t):
        """Earlier steps whose command or output, as shown in the prompt at t, contains text.

        The agent's own commands count: masking never removes them, so the step-87 edit command still
        quotes text whose step-87 output was masked (sympy-21379). Failed edits are skipped: their
        command and error message only echo the stale text back, which is the mistake, not a source."""
        out = []
        for j in range(t):
            e2 = events[j]
            if e2["edit"] and e2["edit"]["status"] != "ok":
                continue
            # the parsed edit text too: the raw command is shell-quoted ('"'"' for a quote)
            cmd = [e2["action"]] + ([e2["edit"].get("search") or "", e2["edit"].get("replace") or ""] if e2["edit"] else [])
            seen = (act_vis(j, t) and any(contains(c, text) for c in cmd)) or (obs_vis(j, t) and (
                contains(e2["obs"], text) or (e2["view"] and contains(view_text(e2["view"]["lines"]), text))))
            if seen:
                out.append(j)
        rc = meta.get("recorded_context")
        if rc and contains(rc.extra_text(t), text):
            out.append(-1)   # -1: in the issue text or an LLM summary, not tied to one step
        return out

    def change_region(f, ch):
        """Line where the latest change landed (edit tool only; a shell write has no known region)."""
        if not ch or ch[-1][1] != "edit_tool":
            return None
        return next((o["at"] for o in ok_edits.get(f, []) if o["step"] == ch[-1][0]), None)

    def record_stale(kind, t, f, belief, ev, consequence, extra=None):
        j = belief["step"]
        after = j - 1 if belief.get("self_change") else j   # own edit with same search text IS the change
        ch = fl.changes(f, after, t)
        rec = {
            "traj_id": traj_id, "dataset": dataset, "context": ctx_label,
            "step": t, "file": f, "stale_type": kind,
            "belief_source": belief["kind"], "last_seen_step": j,
            "last_changed_step": ch[-1][0] if ch else None,
            "change_steps": [c[0] for c in ch],
            "change_source": sorted({c[1] for c in ch}) or (["unknown_script"] if kind == "S3?" else []),
            "gap_steps": t - j,
            "source_visible": (obs_vis if belief["kind"] == "view" else act_vis)(j, t),
            # other places in the prompt the stale text could have been copied from (failed edits only)
            "stale_text_visible_at": belief.get("copies"),
            # the changed lines themselves, as they are now, were in the prompt (falls back to any window
            # of the current version when the change has no known region, e.g. a shell write)
            "fresh_content_visible": fresh_visible(f, t, change_region(f, ch)),
            "fresh_any_window_visible": fresh_visible(f, t),
            "consequence": consequence,
            "believed": (f"line {ev['edit']['line']} is: {ev['edit']['_line_was'].strip()}"
                         if "_line_was" in ev["edit"] else _snip(ev["edit"].get("search") or ev["edit"].get("replace"), 6)),
            "freshlog_would_warn": bool(ch) or kind == "S3?",
            "freshlog_warning": (_own_warning(fl, f, j, t) if belief.get("self_change") else
                                 fl.warning(f, j, "view" if belief["kind"] == "view" else "edit", t, after))
                                or (f"⚠ {f} may have changed (script ran at step "
                                    f"{', '.join(map(str, extra or []))}) since your view at step {j}; "
                                    f"re-hash detected a change." if kind == "S3?" else None),
            "reread_would_catch": bool(ch) or kind == "S3?",
        }
        if consequence == "failed_edit":
            rec["recovery_steps"], rec["recovery_tokens"], rec["never_recovered"] = recovery(t, f)
        stale.append(rec)
        ev.setdefault("flags", []).append(kind)

    for ev in events:
        t, f, e = ev["step"], ev["file"], ev["edit"]

        # ---- edits: classify failures, detect silent duplicate re-application, then mutate
        if e and f:
            if e["op"] == "replace" and e["status"] == "not_found" and e.get("search"):
                s = e["search"]
                vsrc = [v for v in views.get(f, []) if contains(v["text"], s)]
                osrc = [o for o in ok_edits.get(f, []) if o["search"] == s or contains(o["replace"], s)]
                cands = []
                if vsrc:
                    cands.append({"kind": "view", "step": vsrc[-1]["step"], "version": vsrc[-1]["version"]})
                if osrc:
                    same = osrc[-1]["search"] == s
                    cands.append({"kind": "own_edit", "step": osrc[-1]["step"], "self_change": same,
                                  "version": osrc[-1]["version_after"] - 1 if same else osrc[-1]["version_after"]})
                if cands:
                    belief = max(cands, key=lambda c: c["step"])
                    if fl.current(f) > belief["version"]:
                        ch = fl.changes(f, belief["step"] - (1 if belief.get("self_change") else 0), t)
                        belief["copies"] = sorted(set(visible_copies(s, t)) | (
                            {belief["step"]} if (obs_vis if belief["kind"] == "view" else act_vis)(belief["step"], t) else set()))
                        if any(c[1] == "shell" for c in ch):
                            kind = "S3"
                        elif not belief["copies"]:
                            kind = "S2"   # compaction removed every copy of the stale text, not just its source
                        else:
                            kind = "S1"
                        record_stale(kind, t, f, belief, ev, "failed_edit")
                    else:
                        scripts = [w for w in unknown_writes if belief["step"] < w < t]
                        if scripts:
                            record_stale("S3?", t, f, belief, ev, "failed_edit", scripts)
                        else:
                            ev.setdefault("flags", []).append("mismatch_unchanged")
                else:
                    ev.setdefault("flags", []).append("never_seen")
            if e["status"] == "ok":
                if e["op"] == "replace" and e.get("search"):
                    dup = [o for o in ok_edits.get(f, [])
                           if o["search"] == e["search"] and o["replace"] == e["replace"]
                           and e["search"] in e["replace"]]
                    if dup and _duplicated_in_view(e, ev["view"]):
                        b = {"kind": "own_edit", "step": dup[-1]["step"], "version": dup[-1]["version_after"] - 1,
                             "self_change": True}
                        kind = "S1" if act_vis(b["step"], t) else "S2"
                        record_stale(kind, t, f, b, ev, "silent_duplicate_edit")
                if e["op"] in ("insert", "line_range") and e.get("line"):
                    ln = e["line"][0] if isinstance(e["line"], list) else e["line"]
                    cov = [v for v in views.get(f, []) if ln in v["lines"] and not v["partial"]]
                    # only a change that altered the file length at/above line ln can shift it
                    if cov and any(o["step"] > cov[-1]["step"] and o.get("delta") and o.get("at") is not None
                                   and o["at"] <= ln for o in ok_edits.get(f, [])):
                        b = {"kind": "view", "step": cov[-1]["step"], "version": cov[-1]["version"]}
                        kind = "S1" if obs_vis(b["step"], t) else "S2"
                        e["_line_was"] = cov[-1]["text_at"].get(ln, "")
                        record_stale(kind, t, f, b, ev, "line_number_after_change")
                v_after = fl.mutate(f, t, "edit_tool", e["op"])
                change_src["edit_tool"] += 1
                # where the change landed and whether it changed the length (from the post-edit window)
                pv = ev["view"]
                prev_total = next((x["total"] for x in reversed(views.get(f, [])) if x["total"]), None)
                delta = (pv["total"] - prev_total) if (pv and pv.get("total") and prev_total) else None
                at = e["line"] if e["op"] == "insert" and isinstance(e.get("line"), int) else (
                    (min(pv["lines"]) + max(pv["lines"])) // 2 if pv and pv["lines"] and pv.get("total") else None)
                # better: the line where the replacement text starts in the post-edit window
                first = next((l.strip() for l in (e.get("replace") or "").split("\n") if l.strip()), None)
                if first and pv and pv["lines"] and e["op"] == "replace":
                    at = next((n for n, l in sorted(pv["lines"].items()) if l.strip() == first), at)
                ok_edits.setdefault(f, []).append({"step": t, "search": e.get("search") or "",
                                                   "replace": e.get("replace") or "", "version_after": v_after,
                                                   "delta": delta, "at": at})

        # ---- shell writes
        sh = ev["shell"]
        if sh:
            for tgt in sh["targets"]:
                fl.mutate(tgt, t, "shell", ev["action"][:80])
                change_src["shell"] += 1
            if sh["wide"]:
                for k in fl.modified_keys():
                    if k not in sh["targets"]:
                        fl.mutate(k, t, "shell", ev["action"][:80])
                        change_src["shell"] += 1
            if sh["unknown_write"]:
                unknown_writes.append(t)
        if ev["history"]:
            hist.append({"traj_id": traj_id, "dataset": dataset, "step": t, "action": ev["action"][:200]})
            ev.setdefault("flags", []).append("H")

        # ---- views (after any mutation, so edit snippets carry the new version)
        v = ev["view"]
        if v and v["lines"]:
            vf = v["file"]
            ls = set(v["lines"])
            cur = fl.observe(vf, t)
            if ev["kind"] == "read":
                prev = [p for p in views.get(vf, []) if p["version"] == cur and not p["partial"]
                        and len(ls & p["lines"]) >= REREAD_OVERLAP * len(ls)]
                if prev:
                    j = prev[-1]["step"]
                    sub = "R_visible" if obs_vis(j, t) else "R_masked"
                    rereads.append({"traj_id": traj_id, "dataset": dataset, "step": t, "file": vf,
                                    "prev_step": j, "type": sub, "tokens": ev["obs_tokens"]})
                    ev.setdefault("flags", []).append(sub)
            views.setdefault(vf, []).append({"step": t, "version": cur, "text": view_text(v["lines"]),
                                             "lines": ls, "partial": bool(v.get("partial")),
                                             "total": v.get("total"), "text_at": v["lines"]})

    kinds = {}
    for ev in events:
        kinds[ev["kind"]] = kinds.get(ev["kind"], 0) + 1
    flags = [x for ev in events for x in ev.get("flags", [])]
    n_edit_attempts = sum(1 for ev in events if ev["edit"])
    summary = {
        "traj_id": traj_id, "dataset": dataset, "context": ctx_label,
        "steps": len(events), "kinds": kinds,
        "edit_attempts": n_edit_attempts,
        "edit_ok": sum(1 for ev in events if ev["edit"] and ev["edit"]["status"] == "ok"),
        "edit_not_found": sum(1 for ev in events if ev["edit"] and ev["edit"]["status"] == "not_found"),
        "edit_not_in_window": sum(1 for ev in events if ev["edit"] and ev["edit"]["status"] == "not_in_window"),
        "S1": flags.count("S1"), "S2": flags.count("S2"), "S3": flags.count("S3"), "S3?": flags.count("S3?"),
        "stale_total": sum(flags.count(k) for k in ("S1", "S2", "S3")),
        "stale_episodes": len({(s["file"], s["believed"]) for s in stale if s["stale_type"] != "S3?"}),
        "silent_duplicates": sum(1 for s in stale if s["consequence"] == "silent_duplicate_edit"),
        "line_shift": sum(1 for s in stale if s["consequence"] == "line_number_after_change"),
        "never_seen": flags.count("never_seen"), "mismatch_unchanged": flags.count("mismatch_unchanged"),
        "R_visible": flags.count("R_visible"), "R_masked": flags.count("R_masked"),
        "R_tokens": sum(r["tokens"] for r in rereads),
        "obs_tokens": sum(ev["obs_tokens"] for ev in events),
        "H": len(hist),
        "changes_edit_tool": change_src["edit_tool"], "changes_shell": change_src["shell"],
        "unknown_script_runs": len(unknown_writes),
        "parse_errors": sum(1 for ev in events if ev["parse_error"]),
        "unclassified": kinds.get("other", 0),
        "tool_steps": len(events) - kinds.get("no_action", 0),
        "exit_status": meta.get("exit_status"),
        # steps whose visibility came from the recorded prompt rather than the config rule
        "ctx_recorded_steps": sum(1 for ev in events if meta.get("recorded_context") and meta["recorded_context"](ev["step"])),
    }
    return {"stale": stale, "rereads": rereads, "history": hist, "summary": summary}
