"""FreshLog POC engine: file resources only, as in the proposal's design.

  * an append-only event log of observations and mutations
  * a latest-state map latest[key] = (hash, snapshot, step) plus the last successful mutation
  * tracked files are re-hashed after every step, so changes made by any means (edit tool, shell,
    scripts) are detected at the next step; an unchanged hash (no-op write, touch) records nothing
  * staleness is derived from the map, never stored: something the agent saw is stale iff the
    file's current hash differs from the hash it saw
  * agent tools: latest(key), recall(obs_id), history(key), revalidate(key), plus a dashboard
"""
import hashlib
import json
import os


def _hash(data: bytes | None) -> str | None:
    return None if data is None else hashlib.sha256(data).hexdigest()[:16]


class FreshLog:
    def __init__(self, root: str, log_path: str | None = None):
        self.root = root
        self.log_path = log_path
        self.log = []          # append-only events
        self.snapshots = {}    # hash -> file text (content-addressed; one copy per distinct version)
        self.latest = {}       # key -> {"hash", "snapshot", "step"}: what the file is now
        self.last_mutation = {}  # key -> step
        self.versions = {}     # key -> [{"step", "hash", "source"}], oldest first
        self.seen = {}         # key -> {"step", "hash", "obs_id"}: the agent's last observation

    # ------------------------------------------------------------------ internals
    def _read(self, key):
        try:
            with open(os.path.join(self.root, key), "rb") as fh:
                return fh.read()
        except (FileNotFoundError, IsADirectoryError):
            return None

    def _append(self, ev):
        ev["id"] = len(self.log)
        self.log.append(ev)
        if self.log_path:
            with open(self.log_path, "a") as fh:
                fh.write(json.dumps(ev) + "\n")
        return ev["id"]

    def _store(self, data):
        h = _hash(data)
        if h is not None and h not in self.snapshots:
            self.snapshots[h] = data.decode("utf-8", errors="replace")
        return h

    # ------------------------------------------------------------------ harness side
    def track(self, key, step):
        """Start tracking a file (first time the agent opens, edits or creates it)."""
        if key in self.latest:
            return
        h = self._store(self._read(key))
        self.latest[key] = {"hash": h, "snapshot": h, "step": step}
        self.versions[key] = [{"step": step, "hash": h, "source": "initial"}]
        self._append({"op": "observe", "by": "harness", "key": key, "step": step, "hash": h})

    def after_step(self, step, source):
        """Re-hash every tracked file after a step. source: 'edit_tool' | 'shell' | other label."""
        changed = []
        for key, cur in self.latest.items():
            h = self._store(self._read(key))
            if h == cur["hash"]:
                continue
            self.latest[key] = {"hash": h, "snapshot": h, "step": step}
            self.last_mutation[key] = step
            self.versions[key].append({"step": step, "hash": h, "source": source})
            self._append({"op": "mutate", "key": key, "step": step, "hash": h, "source": source})
            changed.append(key)
        return changed

    def agent_observed(self, key, step):
        """The agent was shown (part of) the file's current content at this step."""
        self.track(key, step)
        h = self.latest[key]["hash"]
        oid = self._append({"op": "observe", "by": "agent", "key": key, "step": step, "hash": h})
        self.seen[key] = {"step": step, "hash": h, "obs_id": oid}
        return oid

    # ------------------------------------------------------------------ derived state
    def changes_since(self, key, step):
        return [v for v in self.versions.get(key, []) if v["step"] > step and v["source"] != "initial"]

    def is_stale_obs(self, obs_id):
        ev = self.log[obs_id]
        return self.latest[ev["key"]]["hash"] != ev["hash"]

    def stale_label(self, key, since_step):
        ch = self.changes_since(key, since_step)
        if not ch:
            return None
        steps = ", ".join(str(c["step"]) for c in ch)
        how = " and ".join(sorted({{"edit_tool": "your edits", "shell": "a shell command"}.get(c["source"], c["source"])
                                   for c in ch}))
        return (f"{key} changed at step{'s' if len(ch) > 1 else ''} {steps} (by {how}) "
                f"since step {since_step}")

    # ------------------------------------------------------------------ agent tools
    def dashboard(self):
        """Files that changed since the agent last read them (empty when every last read is current)."""
        out = []
        for key, s in sorted(self.seen.items()):
            if s["hash"] != self.latest[key]["hash"]:
                out.append(f"⚠ {self.stale_label(key, s['step'])}, after you last read it. "
                           f"Use latest(\"{key}\").")
        return out

    def latest_text(self, key, start=None, end=None):
        """Current content in SWE-agent's window format, lines start..end (1-based, inclusive)."""
        h = self.latest[key]["hash"]
        if h is None:
            return f"[File: {key} does not exist]"
        lines = self.snapshots[h].split("\n")
        if lines and lines[-1] == "":
            lines = lines[:-1]
        a, b = max(1, start or 1), min(len(lines), end or len(lines))
        body = "\n".join(f"{n}:{lines[n - 1]}" for n in range(a, b + 1))
        return f"[File: {key} ({len(lines)} lines total, version from step {self.latest[key]['step']})]\n{body}"

    def recall(self, obs_id):
        ev = self.log[obs_id]
        text = self.snapshots.get(ev["hash"], "")
        if self.is_stale_obs(obs_id):
            return f"[STALE: {self.stale_label(ev['key'], ev['step'])}]\n{text}"
        return text

    def history(self, key):
        return [dict(v) for v in self.versions.get(key, [])]

    def revalidate(self, key, step):
        self.after_step(step, "revalidate")
        return self.latest[key]
