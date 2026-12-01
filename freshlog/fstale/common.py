"""Shared helpers: event construction, view parsing, shell-write detection, context visibility."""
import re
import shlex

# ---------------------------------------------------------------- tokens
try:
    import tiktoken
    _ENC = tiktoken.get_encoding("cl100k_base")

    def ntokens(text: str) -> int:
        return len(_ENC.encode(text, disallowed_special=()))
except Exception:  # offline fallback: rough 4 chars/token
    def ntokens(text: str) -> int:
        return len(text) // 4


# ---------------------------------------------------------------- paths
_WS_PREFIXES = (
    re.compile(r"^/testbed/"),
    re.compile(r"^/workspace/[^/]+/"),        # OpenHands: /workspace/<repo>__<repo>__<ver>/
    re.compile(r"^/[a-z0-9_-]+__[a-z0-9_-]+/"),  # old SWE-agent: /astropy__astropy/
)


def norm_path(path: str, cwd: str = "/testbed") -> str:
    """Map an absolute or cwd-relative path to a repo-relative key like 'astropy/table/table.py'."""
    path = path.strip().strip("'\"")
    if not path:
        return path
    if not path.startswith("/"):
        path = cwd.rstrip("/") + "/" + path
    path = re.sub(r"/\./", "/", path)
    for rx in _WS_PREFIXES:
        if rx.match(path):
            return rx.sub("", path, count=1)
    return path.lstrip("/")


# ---------------------------------------------------------------- views
_WIN_HDR = re.compile(r"\[File: (.+?) \((\d+) lines total\)\]")
_WIN_LINE = re.compile(r"^(\d+):(.*)$")
_CATN_HDR = re.compile(r"Here's the result of running `cat -n` on (?:a snippet of )?(\S+?):?\s*$", re.M)
_CATN_LINE = re.compile(r"^\s*(\d+)\t(.*)$")
_SEARCH_HDR = re.compile(r'Found \d+ matches for ".*?" in (\S+?):\s*$', re.M)
_SEARCH_LINE = re.compile(r"^Line (\d+):(.*)$")


def parse_view(obs: str, cwd: str = "/testbed"):
    """Return {'file', 'lines': {lineno: text}, 'total'} if the observation shows file content, else None.

    Handles SWE-agent's windowed viewer ([File: ...] + 'N:text'), str_replace_editor / OpenHands
    'cat -n' output, and SWE-agent search_file results ('Line N:text').
    """
    obs = obs.replace("\r\n", "\n")
    m = _WIN_HDR.search(obs)
    if m:
        lines = {}
        for ln in obs[m.end():].split("\n"):
            mm = _WIN_LINE.match(ln)
            if mm:
                lines[int(mm.group(1))] = mm.group(2)
        return {"file": norm_path(m.group(1), cwd), "lines": lines, "total": int(m.group(2))}
    m = _CATN_HDR.search(obs)
    if m:
        lines = {}
        for ln in obs[m.end():].split("\n"):
            mm = _CATN_LINE.match(ln)
            if mm:
                lines[int(mm.group(1))] = mm.group(2)
        if lines:
            return {"file": norm_path(m.group(1), cwd), "lines": lines, "total": None}
    m = _SEARCH_HDR.search(obs)
    if m:
        lines = {}
        for ln in obs[m.end():].split("\n"):
            mm = _SEARCH_LINE.match(ln)
            if mm:
                lines[int(mm.group(1))] = mm.group(2)
        if lines:
            return {"file": norm_path(m.group(1), cwd), "lines": lines, "total": None, "partial": True}
    return None


def view_text(lines: dict) -> str:
    """Join viewed lines in order; a gap in line numbers breaks contiguity (marked with \\x00)."""
    out, prev = [], None
    for n in sorted(lines):
        if prev is not None and n != prev + 1:
            out.append("\x00")
        out.append(lines[n])
        prev = n
    return "\n".join(out)


def contains(view: str, text: str) -> bool:
    if not text.strip():
        return False
    if text in view:
        return True
    # tolerate trailing-whitespace differences only
    strip = lambda s: "\n".join(l.rstrip() for l in s.split("\n"))
    return strip(text).strip("\n") in strip(view)


# ---------------------------------------------------------------- shell commands
_WRITE_PATTERNS = [
    (re.compile(r"\bsed\s+(-[a-zA-Z]*i|--in-place)"), "sed -i"),
    (re.compile(r"(?<![<>&0-9])>>?\s*(?!&|/dev/null)[\w./-]+"), "redirect"),
    (re.compile(r"\btee\b"), "tee"),
    (re.compile(r"(^|[;&|]\s*)(mv|cp|rm|touch|truncate)\s"), "fileop"),
    (re.compile(r"\bgit\s+(checkout|restore|stash|apply|reset|am|cherry-pick|revert)\b"), "git"),
    (re.compile(r"(^|[;&|]\s*)patch\b"), "patch"),
    (re.compile(r"\bperl\s+-[a-zA-Z]*i"), "perl -i"),
]
_UNKNOWN_WRITE = re.compile(r"(^|[;&|]\s*)(python3?|pip|pytest|\./[\w./-]+\.(sh|py)|bash|sh|make|tox)\b")
_HISTORY = re.compile(
    r"\bgit\s+(diff|stash|show|checkout\s+(--\s+|HEAD)|restore|log\s+-p|blame)|\.orig\b|\.bak\b|\bcp\s+\S+\s+\S+\.(bak|orig)\b")


def shell_info(cmd: str, known_files: set, cwd: str = "/testbed"):
    """Classify a shell command: does it (maybe) write files, which known files, is it a history lookup."""
    kinds = [name for rx, name in _WRITE_PATTERNS if rx.search(cmd)]
    # `git diff > x` style outputs aside, stash/checkout/reset can touch every modified file
    wide = bool(re.search(r"\bgit\s+(stash|reset|checkout\s+\.|restore\s+\.)", cmd))
    targets = set()
    if kinds:
        try:
            toks = shlex.split(cmd, posix=True)
        except ValueError:
            toks = cmd.split()
        for tok in toks:
            tok = tok.strip(";&|()")
            if "/" in tok or "." in tok:
                key = norm_path(tok, cwd)
                if key in known_files:
                    targets.add(key)
        # sed -i 's/a/b/' path: path may be relative to a `cd` earlier in the same command
        m = re.search(r"\bcd\s+(\S+)", cmd)
        if m:
            sub = norm_path(m.group(1), cwd)
            for tok in toks:
                key = (sub + "/" + tok.strip(";&|()")).lstrip("/")
                if key in known_files:
                    targets.add(key)
    return {
        "write_kinds": kinds,
        "targets": sorted(targets),
        "wide": wide and bool(kinds),
        "unknown_write": bool(_UNKNOWN_WRITE.search(cmd)) and not targets,
        "history": bool(_HISTORY.search(cmd)),
    }


# ---------------------------------------------------------------- context visibility
def make_visibility(proc: dict | None, recorded=None):
    """Return (obs_visible(j, t), act_visible(j, t), label), from recorded prompts where available.

    recorded(t) -> (obs_set, act_set) | None is the prompt the agent actually saw at step t
    (parse_sweagent.recorded_context). It is ground truth and wins; the config rules below are the
    fallback for steps (or runs) without a usable recorded prompt.
    """
    obs_rule, act_rule, label = _rule_visibility(proc)
    if recorded is None:
        return obs_rule, act_rule, label

    def obs(j, t):
        r = recorded(t)
        return j in r[0] if r else obs_rule(j, t)

    def act(j, t):
        r = recorded(t)
        return j in r[1] if r else act_rule(j, t)
    return obs, act, label


def _rule_visibility(proc: dict | None):
    """Return (obs_visible(j, t), act_visible(j, t), label) for the agent's history processor.

    obs_visible(j, t): is the observation of step j shown verbatim to the model when it chooses step t?
    Rules mirror the SWE-agent / Complexity Trap source:
      last_n_observations(n): step-j output elided iff j < t - n; actions never elided.
      summarize_every_n_turns(N, M): turns j < N * floor((t - M) / N) are replaced by a summary
                                     (action and observation both).
    """
    if not proc or proc.get("type") in (None, "default", "cache_control"):
        return (lambda j, t: True), (lambda j, t: True), "full history"
    if proc["type"] == "last_n_observations":
        n = int(proc["n"])
        return (lambda j, t: j >= t - n), (lambda j, t: True), f"observation masking (last {n})"
    if proc["type"] == "summarize_every_n_turns":
        N, M = int(proc["n"]), int(proc.get("keep_last_m_turns", 0))

        def cut(t):
            return N * ((t - M) // N) if t - M >= N else 0
        return (lambda j, t: j >= cut(t)), (lambda j, t: j >= cut(t)), f"LLM summary (every {N}, keep {M})"
    return (lambda j, t: True), (lambda j, t: True), f"unknown processor {proc.get('type')}"
