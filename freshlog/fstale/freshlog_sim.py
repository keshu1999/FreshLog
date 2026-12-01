"""Minimal FreshLog latest-state map, replayed over a trajectory's events.

This is the counterfactual: it answers "what would FreshLog have known at step t?" It does not
change the agent's behavior. Semantics follow the proposal:
  * an append-only event log of observations and mutations
  * latest[key] = (version, last_observed_step, last_mutation_step)
  * a snapshot taken at version v is stale iff the key's current version > v
"""


class FreshLogSim:
    def __init__(self):
        self.log = []          # (step, op, key, source, detail)
        self.version = {}      # key -> int
        self.observed = {}     # key -> last observed step

    def observe(self, key, step):
        self.log.append((step, "observe", key, None, None))
        self.observed[key] = step
        return self.version.get(key, 0)

    def mutate(self, key, step, source, detail=""):
        self.log.append((step, "mutate", key, source, detail))
        self.version[key] = self.version.get(key, 0) + 1
        return self.version[key]

    def current(self, key):
        return self.version.get(key, 0)

    def changes(self, key, after, before):
        """Mutations of key with after < step < before."""
        return [(s, src, d) for (s, op, k, src, d) in self.log
                if op == "mutate" and k == key and after < s < before]

    def modified_keys(self):
        return [k for k, v in self.version.items() if v > 0]

    def warning(self, key, since_step, since_what, before, after=None):
        """Dashboard line FreshLog shows before step `before`. `after` overrides the change-window start."""
        ch = self.changes(key, since_step if after is None else after, before)
        if not ch:
            return None
        steps = ", ".join(str(s) for s, _, _ in ch)
        how = sorted({src for _, src, _ in ch})
        how = " and ".join({"edit_tool": "your edits", "shell": "a shell command"}.get(h, h) for h in how)
        return (f"⚠ {key} changed at step{'s' if len(ch) > 1 else ''} {steps} (by {how}) "
                f"since your {since_what} at step {since_step}. Use latest({key}).")
