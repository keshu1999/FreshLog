"""File-state rebuild for OpenHands moments (the approach of the SWE-agent decision points, no task image needed).

For one moment (run, step, target file):
  1. the target file at the task's base commit (`git show <base_commit>:<path>`; absent = the agent creates it);
  2. replay the run's recorded str_replace_editor commands on that file, in order, up to the moment:
     create, str_replace, insert, undo_edit, each only when the recorded reply says it succeeded;
  3. check the rebuild against the run itself:
     - every recorded view of the target (full or view_range) must show exactly the rebuilt lines: target_matched of
       target_views (a perfect rebuild has target_matched == target_views);
     - every recorded str_replace must agree with the rebuild: a success had old_str exactly once, a "did not appear
       verbatim" had it zero times, a "Multiple occurrences" more than once (edit_consistent of edit_checks);
  4. return the state the scorer needs: {"file", "current", "old"} (current = the file just before the moment, old = the
     earlier versions), plus the counts.

The editor semantics follow OpenHands' str_replace_editor (the reference implementation it adopted): the file, old_str
and new_str are tab-expanded (`expandtabs()`) before matching, the expanded file is written back, and views show
`cat -n` of the expanded text. insert puts new_str after line insert_line (0 = at the top). undo_edit restores the
version before the last edit of that file.
Edit replies that show a `cat -n` snippet (str_replace, insert, undo_edit) are checked like views (snippets_matched of
snippets). A rebuild is perfect when every check agrees, there is at least one, and no shell command wrote the file.
A shell command that writes the target (fstale's shell targets) cannot be replayed: the rebuild is marked `shell_write`
and is not perfect (exclusion K14 in the plan). A script that rewrites the file without naming it as a target shows up as a view mismatch.
History follows the reference editor: str_replace and insert store the text before the edit, create stores the created
text, and undo_edit writes back the last stored text (so undoing a create keeps the file).
"""
import re
import subprocess

CATN = re.compile(r"^\s*(\d+)\t(.*)$")


def git_show(repo_dir, commit, path):
    r = subprocess.run(["git", "-C", repo_dir, "show", f"{commit}:{path}"], capture_output=True)
    return r.stdout.decode("utf-8", "surrogateescape") if r.returncode == 0 else None


def shown_lines(obs):
    """{line number: text} from a str_replace_editor view reply (`cat -n` style), or None."""
    if "result of running `cat -n`" not in obs:
        return None
    body = obs.split(":\n", 1)[1] if ":\n" in obs else obs
    out = {}
    for ln in body.split("\n"):
        if "<response clipped>" in ln:
            break   # OpenHands cuts long output mid-line: the clipped line is partial, so it is not compared
        m = CATN.match(ln)
        if m:
            out[int(m.group(1))] = m.group(2)
    return out or None


def _check_shown(res, kind, step, shown, text):
    if kind == "snippets" and shown and shown[max(shown)] == "":
        # OpenHands v0.54 (SWE-rebench) prints the last line of an edit snippet empty, whatever the file holds there
        shown = {n: t for n, t in shown.items() if n != max(shown)}
        if not shown:
            return
    cur = (text or "").split("\n")
    bad = next((n for n, t in shown.items() if not (0 < n <= len(cur) and cur[n - 1] == t)), None)
    res[kind] += 1
    res[kind + "_matched"] += bad is None
    if bad is not None:
        res["mismatches"].append({"step": step, "kind": kind, "line": bad})


def rebuild(events, target, step, base_text, expand=True):
    """events: fstale.parse_openhands events (with the reused-id fix applied by the adapter); target: normalised path.
    expand: apply expandtabs() as OpenHands' reference editor does. The build job runs both and keeps the one whose
    recorded views match (the v0.54 editor's behaviour is checked against the data, not assumed)."""
    X = (lambda s: s.expandtabs()) if expand else (lambda s: s)
    text = X(base_text) if base_text is not None else None
    versions = [text] if text is not None else []
    vsteps = [-1] if text is not None else []    # the step that produced each version (-1 = base commit)
    seen = []                                     # (step, version index shown) for every view or snippet of the file
    history = []                      # stack for undo_edit
    res = {"expand_tabs": expand, "file": target, "base_exists": base_text is not None, "target_views": 0,
           "target_views_matched": 0, "snippets": 0, "snippets_matched": 0, "edit_checks": 0, "edit_consistent": 0,
           "edits_applied": 0, "shell_write": False, "mismatches": []}
    for e in events:
        if e["step"] >= step:
            break
        if e.get("shell") and target in (e["shell"].get("targets") or []):
            res["shell_write"] = True
            continue
        if not e["cmd"].startswith("sre_") or e.get("file") != target:
            continue
        sub, obs = e["cmd"][4:], e["obs"] or ""
        ed = e.get("edit") or {}
        status = ed.get("status")
        if sub == "view":
            shown = shown_lines(obs)
            if shown is None:
                continue
            _check_shown(res, "target_views", e["step"], shown, text)
            seen.append((e["step"], len(versions) - 1))
            continue
        if sub == "str_replace":
            old = X(ed.get("search") or "")
            k = (text or "").count(old) if old else 0
            want = {"ok": 1, "not_found": 0}.get(status)
            res["edit_checks"] += 1
            consistent = (k == want) if want is not None else (k > 1 if status == "multiple" else True)
            res["edit_consistent"] += consistent
            if not consistent:
                res["mismatches"].append({"step": e["step"], "kind": "str_replace", "status": status, "count": k})
            if status == "ok" and k >= 1:
                history.append(text)
                text = text.replace(old, X(ed.get("replace") or ""), 1)
                versions.append(text)
                vsteps.append(e["step"])
                res["edits_applied"] += 1
                if shown_lines(obs):
                    _check_shown(res, "snippets", e["step"], shown_lines(obs), text)
                    seen.append((e["step"], len(versions) - 1))
            continue
        if status != "ok":
            continue
        if sub == "create":
            text = X(ed.get("replace") or "")
            history.append(text)          # the reference editor stores the created text (undo then keeps it)
        elif sub == "insert":
            lines = (text or "").split("\n")
            n = int(ed.get("line") or 0)
            new = X(ed.get("replace") or "").split("\n")
            history.append(text)
            text = "\n".join(lines[:n] + new + lines[n:])
        elif sub == "undo_edit":
            if history:
                text = history.pop()      # the reference editor writes back the last stored text
        else:
            continue
        versions.append(text)
        vsteps.append(e["step"])
        res["edits_applied"] += 1
        if shown_lines(obs):
            _check_shown(res, "snippets", e["step"], shown_lines(obs), text)
            seen.append((e["step"], len(versions) - 1))
    # The pilot counted target_matched == target_views. Snippets in edit replies and the edit outcomes are further checks.
    # A rebuild is perfect when every available check agrees, at least one exists, and no shell command wrote the file.
    res["target_matched"] = res["target_views_matched"]
    n_checks = res["target_views"] + res["snippets"] + res["edit_checks"]
    res["perfect"] = (n_checks > 0 and res["target_views_matched"] == res["target_views"]
                      and res["snippets_matched"] == res["snippets"] and res["edit_consistent"] == res["edit_checks"]
                      and not res["shell_write"])
    res["state"] = {"file": target, "current": text if text is not None else "",
                    "old": [v for v in versions[:-1] if v is not None]}
    res["versions"], res["version_steps"], res["seen"] = versions, vsteps, seen
    return res
