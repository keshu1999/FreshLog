"""Baseline / R / FreshLog v2 inside SWE-agent (the fork the-complexity-trap @ bf15b5f, SWE-agent 1.0.1), agent side.

install(system, log_path, v2_path) patches DefaultAgent.handle_action at runtime (the same style as the ReplayModel
patches in 13_g03/g03_tools.py); nothing in the fork is changed on disk. The task image's python is 3.6, so v2 runs
here, in the agent process, and reads files through SWE-ReX (env.read_file).

Per step (the trajectory's 0-based index = len(agent.trajectory) when the action runs; failed attempts that SWE-agent
re-asks also get an index, because handle_error_with_retry adds them to the trajectory):
  before an `edit <search> <replace>` of the open file (registry CURRENT_FILE):
      v2 = check_edit(versions, search, replace, path, prior_edits)   and   rr = reread_check(versions, search, path)
      baseline  run the edit as recorded; the verdicts are only logged (shadow mode)
      reread    rr.kind == "reread"  -> the edit is not run; the agent gets rr.reply
      v2        v2.kind != "run"     -> the edit is not run; the agent gets v2.reply (clean merges proposed, not applied)
    A reply replaces the tool output and ends with RETRY_WITH_OUTPUT_TOKEN, exactly like the windowed edit tool's own
    failure output, so SWE-agent treats it as a failed edit (kept out of the history, model re-asked with this error).
  after every step: the open file becomes tracked (first version: "initial", or "edit_tool" if the step created it);
    every tracked file is read again and gets a new version when its sha256 changed: source "edit_tool" if the step was
    edit / insert / create, else "shell".
One line per edit attempt goes to the log in all three systems (verdicts of v2 AND R, acted, hashes), plus one line per
new file version, so the primary metric is counted the same way for every system.
"""
import hashlib
import importlib.util
import json
import os
import shlex
import time

SYSTEMS = ("baseline", "reread", "v2")
EDIT_TOOLS = ("edit", "insert", "create")
REGISTRY = "/root/.swe-agent-env"


def sha(text):
    return None if text is None else hashlib.sha256(text.encode("utf-8", "surrogateescape")).hexdigest()


def load_v2(path):
    spec = importlib.util.spec_from_file_location("freshlog_v2", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def tool_call(step):
    """(name, args) of the step's tool call: function-calling arguments when present, else the shell action."""
    calls = getattr(step, "tool_calls", None) or []
    if calls:
        fn = (calls[0] or {}).get("function") or {}
        args = fn.get("arguments")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = None
        if fn.get("name") and isinstance(args, dict):
            return fn["name"], args
    action = (getattr(step, "action", "") or "").strip()
    if not action:
        return None, {}
    try:
        parts = shlex.split(action)
    except ValueError:
        return action.split()[0], {}
    name, rest = parts[0], parts[1:]
    if name == "edit" and len(rest) >= 2:
        return name, {"search": rest[0], "replace": rest[1]}
    if name in ("open", "create") and rest:
        return name, {"path": rest[0]}
    return name, {}


class Core:
    """The bookkeeping and the decision, independent of SWE-agent (unit-tested with a fake env)."""

    def __init__(self, system, log_path, v2, run_info=None):
        if system not in SYSTEMS:
            raise ValueError(f"FRESHLOG_SYSTEM must be one of {SYSTEMS}, not {system!r}")
        self.system, self.v2 = system, v2
        self.versions = {}      # path -> [{"step", "text", "source", "hash"}], oldest first
        self.prior = {}         # path -> [{"step", "search", "replace"}]: this run's successful edits of the file
        self.pending = None     # the edit attempt of the running step
        self._log = open(log_path, "a", encoding="utf-8")
        self.write({"event": "start", "system": system, **(run_info or {})})

    def write(self, rec):
        rec.setdefault("t", round(time.time(), 3))
        self._log.write(json.dumps(rec) + "\n")
        self._log.flush()

    @staticmethod
    def read(env, path):
        try:
            return env.read_file(path)
        except Exception:        # deleted or unreadable: an empty version, as v2.versions_from_engine does
            return ""

    @classmethod
    def current_file(cls, env):
        try:
            return json.loads(env.read_file(REGISTRY) or "{}").get("CURRENT_FILE")
        except Exception:
            return None

    def _add(self, path, idx, text, source):
        vs = self.versions.setdefault(path, [])
        h = sha(text)
        if vs and vs[-1]["hash"] == h:
            return False
        vs.append({"step": idx, "text": text, "source": source, "hash": h})
        self.write({"event": "version", "step": idx, "file": path, "hash": h, "source": source, "n": len(vs)})
        return True

    def before(self, env, idx, name, args):
        """Called before the action runs. Returns the reply that replaces the tool output, or None to run it."""
        self.pending = None
        if name != "edit" or "search" not in args or "replace" not in args:
            return None
        path = self.current_file(env)
        if not path:
            self.write({"event": "edit", "step": idx, "file": None, "note": "no open file", "acted": False})
            return None
        if path not in self.versions:       # an edit of a file never seen: track it from now
            self._add(path, idx, self.read(env, path), "initial")
        vlist = [{k: v[k] for k in ("step", "text", "source")} for v in self.versions[path]]
        search, replace = str(args["search"]), str(args["replace"])
        prior = self.prior.get(path, [])
        v2v = self.v2.check_edit(vlist, search, replace, path, prior)
        rrv = self.v2.reread_check(vlist, search, path)
        reply = None
        if self.system == "v2" and v2v.kind != "run":
            reply = v2v.reply
        elif self.system == "reread" and rrv.kind != "run":
            reply = rrv.reply
        self.pending = {
            "event": "edit", "step": idx, "file": path, "system": self.system,
            "search_len": len(search), "replace_len": len(replace), "replace_all": bool(args.get("replace-all")),
            "search_sha": sha(search), "replace_sha": sha(replace),
            "current_hash": self.versions[path][-1]["hash"], "n_versions": len(vlist),
            "v2_kind": v2v.kind, "v2_source_step": v2v.source_step, "v2_changed_steps": v2v.changed_steps,
            "v2_region": list(v2v.region) if v2v.region else None, "reread_kind": rrv.kind,
            "acted": reply is not None, "reply_sha": sha(reply), "search": search, "replace": replace,
        }
        return reply

    def after(self, env, idx, name, args, observation=None):
        """Called after the step (also when SWE-agent raised to re-ask): new versions, the edit attempt's outcome."""
        source = "edit_tool" if name in EDIT_TOOLS else "shell"
        cur = self.current_file(env)
        if cur and cur not in self.versions:
            self._add(cur, idx, self.read(env, cur), "edit_tool" if name == "create" else "initial")
        changed = {p for p in list(self.versions) if self._add(p, idx, self.read(env, p), source)}
        p = self.pending
        self.pending = None
        if p is None:
            return
        p["executed"] = not p["acted"]
        p["file_changed"] = p["file"] in changed
        p["hash_after"] = self.versions[p["file"]][-1]["hash"]
        p["success"] = p["executed"] and p["file_changed"]
        if p["success"]:
            self.prior.setdefault(p["file"], []).append({"step": idx, "search": p["search"], "replace": p["replace"]})
        if observation is not None:
            p["observation_head"] = str(observation)[:300]
        self.write(p)


def install(system, log_path, v2_path, run_info=None):
    """Patch DefaultAgent.handle_action. Returns the Core (tests use it)."""
    from sweagent.agent import agents as A

    core = Core(system, log_path, load_v2(v2_path), run_info=run_info)
    if getattr(A.DefaultAgent.handle_action, "_freshlog", False):
        raise RuntimeError("freshlog_hook installed twice")
    orig = A.DefaultAgent.handle_action
    token = A.RETRY_WITH_OUTPUT_TOKEN

    def handle_action(self, step):
        env = self._env
        idx = len(self.trajectory)
        name, args = tool_call(step)
        reply = core.before(env, idx, name, args) if env is not None else None
        real = None
        if reply is not None:
            # the edit is not run: the tool output is the reply, ending with the token the edit tool prints on failure
            real = env.communicate

            def communicate(*a, **k):
                return reply.rstrip("\n") + "\n" + token + "\n"
            env.communicate = communicate
        try:
            return orig(self, step)
        finally:
            if real is not None:
                env.communicate = real
            if env is not None:
                core.after(env, idx, name, args, getattr(step, "observation", None))

    handle_action._freshlog = True
    A.DefaultAgent.handle_action = handle_action
    return core


def patch_swerex():
    """swe-rex 1.3.0 bug: RemoteDeployment.is_alive() takes no `timeout`, unlike the abstract deployment and
    DockerDeployment (which the recorded runs used). The fork's autosubmission after an error or a limit calls
    deployment.is_alive(timeout=10), which then raises TypeError and the run ends with no patch (pilot job, sympy-13372
    baseline at the 250-call limit). Accept the timeout and pass it to the runtime's is_alive, as DockerDeployment does.
    Applied in every system, before the run."""
    import inspect
    from swerex.deployment.remote import RemoteDeployment
    if "timeout" in inspect.signature(RemoteDeployment.is_alive).parameters:
        return False

    async def is_alive(self, *, timeout=None):
        return await self.runtime.is_alive(timeout=timeout)
    RemoteDeployment.is_alive = is_alive
    print("patched: swerex RemoteDeployment.is_alive accepts timeout (as DockerDeployment)")
    return True


def install_from_env():
    """FRESHLOG_SYSTEM (baseline | reread | v2), FRESHLOG_LOG (jsonl path), FRESHLOG_V2 (path of poc/freshlog/v2.py),
    FRESHLOG_COMMIT (freshlog-measurement commit, recorded in the log). Always applies patch_swerex()."""
    patch_swerex()
    system = os.environ.get("FRESHLOG_SYSTEM")
    if not system:
        return None
    v2_path = os.environ["FRESHLOG_V2"]
    info = {"v2_path": v2_path, "v2_sha256": hashlib.sha256(open(v2_path, "rb").read()).hexdigest(),
            "freshlog_commit": os.environ.get("FRESHLOG_COMMIT"), "instance": os.environ.get("FRESHLOG_INSTANCE")}
    core = install(system, os.environ["FRESHLOG_LOG"], v2_path, run_info=info)
    print(f"freshlog_hook: system={system} v2={info['v2_sha256'][:12]} commit={info['freshlog_commit']}")
    return core


def summarize(log_path):
    """One line: edit attempts, verdicts by kind (v2 and R), acted, stale attempts and stale repeats.
    Stale attempt = v2 found the search text only in an older version (already_applied | clean_merge | conflict).
    Stale repeat  = a stale attempt with the same (file, search) as an earlier stale attempt in this run."""
    import collections
    recs = [json.loads(line) for line in open(log_path, encoding="utf-8")]
    start = next((r for r in recs if r.get("event") == "start"), {})
    ed = [r for r in recs if r.get("event") == "edit" and r.get("file")]
    stale = [r for r in ed if r.get("v2_kind") in ("already_applied", "clean_merge", "conflict")]
    seen, repeats = set(), 0
    for r in stale:
        k = (r["file"], r["search_sha"])
        repeats += k in seen
        seen.add(k)
    v2k = dict(collections.Counter(r["v2_kind"] for r in ed))
    rrk = dict(collections.Counter(r["reread_kind"] for r in ed))
    acted = [f"{r['step']}:{r['v2_kind'] if start.get('system') != 'reread' else r['reread_kind']}" for r in ed if r["acted"]]
    flagged = [f"{r['step']}:{r['v2_kind']}" for r in ed if r["v2_kind"] != "run"]
    return (f"system={start.get('system')} edits={len(ed)} v2_kinds={v2k} reread_kinds={rrk} "
            f"stale_attempts={len(stale)} stale_repeats={repeats} acted={len(acted)} {acted} v2_not_run_at={flagged}")


if __name__ == "__main__":
    import sys
    print(summarize(sys.argv[1]))
