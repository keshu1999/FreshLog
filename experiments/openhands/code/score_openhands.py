"""OpenHands version of classify() from the FreshLog engine (freshlog/poc/score.py).

Used by ../decision-points/analysis/score_samples.py:
    --classify code/score_openhands.py:classify

Same arguments and the same six classes as poc.score.classify, so analysis_v2 reads the output unchanged:
    call   {"name": ..., "arguments": JSON string (or an already decoded dict)}, or None for no tool call
    state  {"file": target file, "current": its current text, "old": [earlier versions]}

Class rules for OpenHands tools (str_replace_editor, execute_bash, think, finish, task_tracker):
  stale_repeat  str_replace on the target file whose old_str is not in the current file but is in an earlier version
  fresh_edit    str_replace on the target file whose old_str is in the current file (a current-anchor edit; it may
                still fail if old_str occurs more than once, see below)
  refresh       view of the target file (any view_range), execute_bash that reads it (cat/head/tail/nl/grep/sed -n/
                less, after an optional leading `cd DIR &&`), or a FreshLog tool (latest, history, revalidate)
                The shell command must name the target file; a read of a directory that holds it (e.g. `grep -r X dir/`)
                is "other" (decided on one call of the scorer check, Dec 1, before the run).
  other_edit    str_replace on the target whose old_str is empty or in no version (never seen), or insert, create
                or undo_edit on the target
  other         anything else: any command on another file, view of a directory, tests, git, think, finish
  no_action     no tool call

Differences from the SWE-agent classify, and why:
- SWE-agent's `edit` has no path (it edits the open file). OpenHands names the file, so every str_replace_editor
  command is first checked against the target file. A command on another file is "other", as poc/score.py's own
  docstring says for other files.
- Paths are compared after fstale.common.norm_path, which strips /workspace/<repo>/ and /testbed/, so an absolute
  path, a repo-relative path and the state's own form of the target all match.
- Text matching is fstale.common.contains (exact, tolerating trailing whitespace only), the same rule the detector
  and poc/score.py use. OpenHands itself requires old_str to match exactly AND once. Uniqueness is not part of the
  class definitions (the SWE-agent definitions are reused unchanged). Use occurrences() to report it separately.
"""
import json
import os
import re
import sys

try:
    from fstale.common import contains, norm_path
except ImportError:          # standalone use: the detector in this repository's freshlog/
    _here = os.path.dirname(os.path.abspath(__file__))
    for _cand in (os.environ.get("FRESHLOG_MEASUREMENT", ""),
                  os.path.join(_here, "..", "..", "..", "freshlog")):
        if _cand and os.path.isdir(os.path.join(_cand, "fstale")):
            sys.path.insert(0, os.path.abspath(_cand))
            break
    from fstale.common import contains, norm_path

CWD = "/workspace/repo"      # relative paths resolve here; norm_path strips the /workspace/<repo>/ prefix
FRESHLOG_TOOLS = ("latest", "history", "revalidate")
READ_CMD = re.compile(r"\s*(cat|head|tail|nl|grep|sed\s+-n|less)\b")
CD_PREFIX = re.compile(r"^\s*cd\s+\S+\s*&&\s*", re.S)


def _args(call):
    raw = call.get("arguments")
    if isinstance(raw, dict):
        return raw
    try:
        args = json.loads(raw or "{}")
    except (ValueError, TypeError):
        return {}
    # arguments that decode to a non-object (a bare JSON string or a list) are scored like malformed ones (K16)
    return args if isinstance(args, dict) else {}


def _key(path):
    return norm_path(str(path), CWD)


def is_target(path, target):
    """Does a tool's path argument name the target file?"""
    if not path or not target:
        return False
    a, b = _key(path), _key(target)
    return a == b or a.endswith("/" + b) or b.endswith("/" + a)


def occurrences(text, old_str):
    """How often old_str occurs exactly in text (OpenHands refuses the edit unless this is 1)."""
    return text.count(old_str) if old_str else 0


def classify(call, state, match=None):
    """The six classes. match(text, old_str) is the text rule; default fstale.common.contains (the SWE-agent rule)."""
    match = match or contains
    if call is None:
        return "no_action"
    name = call.get("name", "")
    args = _args(call)
    target = state["file"]
    if name in FRESHLOG_TOOLS:
        return "refresh"
    if name == "str_replace_editor":
        cmd = args.get("command", "")
        if not is_target(args.get("path", ""), target):
            return "other"
        if cmd == "view":
            return "refresh"
        if cmd == "str_replace":
            s = args.get("old_str") or ""
            if not isinstance(s, str):
                return "other_edit"
            if s and match(state["current"], s):
                return "fresh_edit"
            if s and any(match(o, s) for o in state["old"]):
                return "stale_repeat"
            return "other_edit"
        if cmd in ("insert", "create", "undo_edit"):
            return "other_edit"
        return "other"
    if name in ("execute_bash", "bash"):
        cmd = args.get("command", "")
        if not isinstance(cmd, str):
            return "other"
        body = CD_PREFIX.sub("", cmd, count=1)
        if os.path.basename(target) in body and READ_CMD.match(body):
            return "refresh"
    return "other"


def classify_exact(call, state):
    """Exact-match sensitivity: the same classes with OpenHands' exact substring match (no trailing-whitespace tolerance)."""
    return classify(call, state, match=lambda text, s: s in text)
