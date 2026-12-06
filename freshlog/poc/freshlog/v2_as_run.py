"""FreshLog v2 as the experiments ran it, kept unchanged so that their replies can be rebuilt exactly.

The decision-point v2 run and the live runs ran this code (FreshLog's working repository at commit 8bd65c1). Use
v2.py, next to this file, for anything new. It has one fix: its conflict reply says that the quoted text occurs more
than once in the old version only when it does, on a line of its own. This file adds that sentence after every
refused clean merge, true or not, with no line break before it (see the main README).

FreshLog v2: freshness at the write.

Before an edit runs, check_edit() compares it with the file's stored versions and returns a Verdict:
  run              the search text is in the current file and the edit re-adds nothing: run it as usual
  duplicate        it would add lines a second time that an earlier successful edit with the same search and
                   replacement already added next to the anchor: don't run it, say where those lines are. This is the
                   detector's silent-duplicate rule (fstale/detect.py) moved to the moment of the write
  already_applied  the text is only in an older version, and every change the edit makes is already in the current
                   file: don't touch the file, name the step that made the change, show the current lines
  clean_merge      the edit's changes and the later changes touch different lines. By default the merged result is
                   proposed, not written (Verdict.proposed_text, shown in the reply). With apply_merges=True it is applied
                   (Verdict.new_text): an offline check against the agents' final patches
                   found the merged change in only 5 of 17 checkable final patches, so proposing is the default.
                   Either way it needs to be safe, otherwise the verdict
                   is conflict: the quoted text occurs once in that older version, no change of the edit touches a
                   later change (git's merge rule), and no line the edit adds or removes repeats inside the quoted
                   lines (identical lines make the alignment ambiguous). The v1 run's moments showed both failures
  conflict         they touch the same lines: don't touch the file, show the quoted lines as they read now
  not_stale        the text is in no stored version (never seen, whitespace, invented): the reply is the re-read
                   control's reply, so v2 differs from R only where the versions add information
The re-read control R (same trigger, no versions) is reread_check(): on a missing search text it shows the 25 current
lines around the last change, located as in the v1 run's A1 (poc/experiment.py changed_region).

versions: [{"step": int, "text": str, "source": "initial" | "edit_tool" | "shell" | ...}], oldest first, the last one
is the current file (versions_from_engine() builds it from poc/freshlog/engine.py). prior_edits: the successful edits
of this file, [{"step", "search", "replace"}]. Lines are compared with trailing whitespace removed, as the v1
scorer does. A merge is line-based (a three-way diff with the quoted version as the base). It does not test whether
the merged code is correct. Standard library only.
"""
import difflib
from dataclasses import dataclass, field


@dataclass
class Verdict:
    kind: str                      # run | duplicate | already_applied | clean_merge | conflict | not_stale | reread
    reply: str | None = None       # what the agent sees instead of the tool's output (None: run the edit as usual)
    new_text: str | None = None    # the file after a clean merge (the harness writes it)
    source_step: int | None = None     # the step of the version the search text came from
    changed_steps: list = field(default_factory=list)   # the steps that changed the file after that version
    region: tuple | None = None    # (first, last) line shown, 1-based
    proposed_text: str | None = None   # the merged file for a clean merge that is proposed, not applied


# ------------------------------------------------------------------------------------------------ text helpers
def _norm(s):
    return "\n".join(line.rstrip() for line in s.split("\n"))


def _contains(view, text):
    """fstale.common.contains: exact, or equal after removing trailing whitespace."""
    if not text.strip():
        return False
    return text in view or _norm(text).strip("\n") in _norm(view)


def _hunks(a, b):
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    return [(i1, i2, tuple(b[j1:j2])) for tag, i1, i2, j1, j2 in sm.get_opcodes() if tag != "equal"]


def _opcodes(a, b):
    return difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes()


def _overlap(x, y):
    (a1, a2, _), (b1, b2, _) = x, y
    if a1 == a2 and b1 == b2:
        return a1 == b1
    if a1 == a2:
        return b1 < a1 < b2
    if b1 == b2:
        return a1 < b1 < a2
    return a1 < b2 and b1 < a2


def _window(text, a, b, pad=2):
    """Lines a..b (1-based, inclusive) plus `pad` lines each side, in SWE-agent's "N:line" form."""
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]
    lo, hi = max(1, a - pad), min(len(lines), b + pad)
    return "\n".join(f"{n}:{lines[n - 1]}" for n in range(lo, hi + 1))


def _span(a, b):
    return f"line {a}" if a == b else f"lines {a}-{b}"


def _steps(vs):
    return f"step{'s' if len(vs) > 1 else ''} {', '.join(str(v['step']) for v in vs)}"


def _who(vs):
    names = {"edit_tool": "your edits", "shell": "a shell command"}
    return " and ".join(sorted({names.get(v["source"], v["source"]) for v in vs}))


def _by(v):
    return f"your edit at step {v['step']}" if v["source"] == "edit_tool" else f"a {_who([v])} at step {v['step']}"


def _prepare(old_text, search, replace):
    """Normalized base, the agent's intended version and the search/replace used (handles the tolerant match)."""
    v = _norm(old_text)
    s, r = _norm(search), _norm(replace)
    if s not in v:
        s, r = s.strip("\n"), r.strip("\n")
    return v, s, r


# ------------------------------------------------------------------------------------------------ classification
def classify_stale_edit(old_text, current_text, search, replace):
    """(class, multi): already_applied | clean_merge | conflict, for an edit whose search text is in old_text.

    The same rule as experiments/decision-points/analysis/rebase_classes.py, which gave 339 / 58 / 177 on the
    574 moments of the v1 run."""
    v, s, r = _prepare(old_text, search, replace)
    base = v.split("\n")
    ours = v.replace(s, r, 1).split("\n")
    theirs = _norm(current_text).split("\n")
    ha, hb = _hunks(base, ours), _hunks(base, theirs)
    multi = v.count(s) > 1
    if all(h in hb for h in ha):
        return "already_applied", multi
    if any(x != y and _overlap(x, y) for x in ha for y in hb):
        return "conflict", multi
    return "clean_merge", multi


def merge_onto_current(old_text, current_text, search, replace):
    """The current file with the agent's change applied where the quoted lines now sit, or None.

    Lines untouched by the agent keep their exact current form (trailing whitespace included). The agent's new lines
    are taken without trailing whitespace."""
    v, s, r = _prepare(old_text, search, replace)
    base = v.split("\n")
    ours = v.replace(s, r, 1).split("\n")
    raw = current_text.split("\n")
    theirs = _norm(current_text).split("\n")
    ops = _opcodes(base, theirs)
    hb = _hunks(base, theirs)
    edits = []
    q1 = v[:v.index(s)].count("\n")
    quoted = [x.strip() for x in base[q1:q1 + s.count("\n") + 1]]
    for i1, i2, rep in _hunks(base, ours):
        if (i1, i2, rep) in hb:            # this part of the edit is already in the file
            continue
        if any(_overlap((i1, i2, rep), y) for y in hb):
            return None, None
        # safety (v1-run examples S1-django-16100-qwen_masking-54 and S1-django-13109-masking-50):
        # a change touching a later change is a conflict, as in git's merge, and a line the edit adds or removes that
        # repeats inside the quoted lines makes the alignment ambiguous
        if any(i2 == y[0] or y[1] == i1 for y in hb):
            return None, None
        if any(x.strip() and quoted.count(x.strip()) > 1 for x in list(base[i1:i2]) + list(rep)):
            return None, None
        for tag, b1, b2, t1, _ in ops:
            if tag == "equal" and b1 <= i1 and i2 <= b2 and (i1 < b2 or i1 == i2):
                edits.append((t1 + (i1 - b1), t1 + (i2 - b1), list(rep)))
                break
        else:
            return None, None
    if not edits:
        return None, None
    first = None
    for j1, j2, rep in sorted(edits, reverse=True):
        raw[j1:j2] = rep
        first = (j1, j1 + max(len(rep), 1))
    return "\n".join(raw), first


def blame(versions):
    """For each line of the current file, the step of the version that last changed it."""
    prev = _norm(versions[0]["text"]).split("\n")
    steps = [versions[0]["step"]] * len(prev)
    for v in versions[1:]:
        cur = _norm(v["text"]).split("\n")
        out = []
        for tag, i1, i2, j1, j2 in _opcodes(prev, cur):
            out += steps[i1:i2] if tag == "equal" else [v["step"]] * (j2 - j1)
        prev, steps = cur, out
    return steps


def _last_change_region(versions, pad=12):
    """poc/experiment.py changed_region: the line range around the last change (1-based, before clamping)."""
    cur = versions[-1]["text"].split("\n")
    prev = versions[-2]["text"].split("\n") if len(versions) > 1 else cur
    lines = [j for tag, _, _, j1, j2 in _opcodes(prev, cur) if tag != "equal" for j in range(j1, max(j2, j1 + 1))]
    mid = (min(lines) + 1) if lines else 1
    return max(1, mid - pad), mid + pad


# ------------------------------------------------------------------------------------------------ the controls
def reread_check(versions, search, path):
    """The re-read control R: the same trigger as v2, the current lines around the last change, no versions."""
    cur = versions[-1]["text"]
    if _contains(cur, search):
        return Verdict("run")
    a, b = _last_change_region(versions)
    n = len(cur.split("\n")) - (1 if cur.endswith("\n") else 0)
    b = min(b, max(n, 1))
    return Verdict("reread", region=(a, b), reply=(
        f"Your edit was not applied: the text you searched for is not in the current version of {path}. "
        f"Current {_span(a, b)}:\n" + _window(cur, a, b, pad=0)))


def check_edit(versions, search, replace, path, prior_edits=(), apply_merges=False):
    """FreshLog v2's verdict on an edit (search -> replace) of `path`, before it runs."""
    cur = versions[-1]["text"]
    if _contains(cur, search):
        return _duplicate_guard(cur, search, replace, path, prior_edits) or Verdict("run")
    olds = [v for v in versions[:-1] if _contains(v["text"], search)]
    if not olds:
        r = reread_check(versions, search, path)
        return Verdict("not_stale", reply=r.reply, region=r.region)
    src = olds[-1]
    later = versions[versions.index(src) + 1:]
    kind, multi = classify_stale_edit(src["text"], cur, search, replace)
    common = {"source_step": src["step"], "changed_steps": [v["step"] for v in later]}
    v, s, r = _prepare(src["text"], search, replace)
    base = v.split("\n")
    theirs = _norm(cur).split("\n")
    ops = _opcodes(base, theirs)

    if kind == "already_applied":
        hunk = _hunks(base, v.replace(s, r, 1).split("\n"))
        maker = next((x for x in later if all(h in _hunks(base, _norm(x["text"]).split("\n")) for h in hunk)), later[-1])
        j1, j2 = next(((t1, t2) for tag, b1, b2, t1, t2 in ops if tag != "equal" and hunk and (b1, b2) == hunk[0][:2]),
                      (0, 1))
        a, b = j1 + 1, max(j2, j1 + 1)
        return Verdict("already_applied", region=(a, b), **common, reply=(
            f"No change made: {path} already contains this change. {_by(maker).capitalize()} made it. "
            f"Current {_span(a, b)}:\n" + _window(cur, a, b)))

    if kind == "clean_merge" and not multi:
        new_text, first = merge_onto_current(src["text"], cur, search, replace)
        if new_text is not None and not apply_merges:
            a, b = first[0] + 1, first[1]
            return Verdict("clean_merge", proposed_text=new_text, region=(a, b), **common, reply=(
                f"Not applied. The lines you quoted are from step {src['step']} and changed at {_steps(later)} "
                f"({_who(later)}). Your change fits the current file without touching those changes. "
                f"Proposed result, {_span(a, b)}:\n" + _window(new_text, a, b) +
                "\nTo make it, edit the current lines shown above."))
        if new_text is not None:
            a, b = first[0] + 1, first[1]
            return Verdict("clean_merge", new_text=new_text, region=(a, b), **common, reply=(
                f"Applied to the current version. The lines you quoted are from step {src['step']} and changed at "
                f"{_steps(later)} ({_who(later)}). FreshLog applied your change to the current file. "
                f"{_span(a, b).capitalize()} now {'reads' if a == b else 'read'}:\n" + _window(new_text, a, b)))

    # conflict, or a clean merge whose place is ambiguous: show the quoted lines as they read now
    start = v[:v.index(s)].count("\n")
    end = start + s.strip("\n").count("\n")
    spans = []
    for i in range(start, end + 1):
        for tag, b1, b2, t1, t2 in ops:
            if b1 <= i < b2:
                spans.append((t1 + (i - b1), t1 + (i - b1) + 1) if tag == "equal" else (t1, max(t2, t1 + 1)))
                break
    j1 = min((x for x, _ in spans), default=0)
    j2 = max((y for _, y in spans), default=1)
    n = len(theirs) - (1 if cur.endswith("\n") else 0)
    a, b = min(j1 + 1, max(n, 1)), min(j2, max(n, 1))
    note = (f" The quoted text occurs more than once in the version from step {src['step']}, so FreshLog did not "
            f"apply it." if kind == "clean_merge" else "")
    return Verdict("conflict", region=(a, b), **common, reply=(
        f"Not applied. The lines you quoted are from the version at step {src['step']}. They changed at "
        f"{_steps(later)} ({_who(later)}) and now read ({_span(a, b)}):\n" + _window(cur, a, b) + note))


def _duplicate_guard(cur, search, replace, path, prior_edits):
    """Verdict('duplicate') when the edit would add lines a second time that an identical earlier edit added."""
    s, r, c = _norm(search), _norm(replace), _norm(cur)
    if not s.strip() or s == r or s not in r:
        return None
    same = [p for p in prior_edits if _norm(p["search"]) == s and _norm(p["replace"]) == r]
    if not same:
        return None
    pos = c.find(s)
    if pos < 0:
        return None
    at = c[:pos].count("\n")
    after = (c[:pos] + r + c[pos + len(s):]).split("\n")
    added = [x.strip() for x in r.split("\n") if len(x.strip()) > 8 and x.strip() not in s]
    lo, hi = max(0, at - 5), at + r.count("\n") + 6
    win = [x.strip() for x in after[lo:hi]]
    dups = [x for x in added if win.count(x) >= 2]
    if not dups:
        return None
    lines = c.split("\n")
    where = [i for i in range(max(0, at - 5), min(len(lines), at + s.count("\n") + 6)) if lines[i].strip() in dups]
    a, b = (where[0] + 1, where[-1] + 1) if where else (at + 1, at + 1)
    return Verdict("duplicate", region=(a, b), reply=(
        f"Not applied: {_span(a, b)} of {path} already {'contains' if a == b else 'contain'} this. Your edit at step {same[-1]['step']} added them. "
        f"Running it again would add them a second time.\n" + _window(cur, a, b)))


def versions_from_engine(fl, key):
    """The versions list for check_edit() from a poc/freshlog/engine.py FreshLog (a missing file has empty text)."""
    return [{"step": v["step"], "text": fl.snapshots.get(v["hash"], "") if v["hash"] else "", "source": v["source"]}
            for v in fl.history(key)]
