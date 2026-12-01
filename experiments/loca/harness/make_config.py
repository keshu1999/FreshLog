"""Write a LOCA config that holds only the chosen tasks, copied unchanged from one of LOCA's own config files.

  python make_config.py <LOCA config.json> <out.json> TaskName:seed [TaskName:seed ...]

`loca run` has no option to pick tasks: it runs every entry of the config file. Each entry is copied as it is
(environment class, its parameters, its MCP servers). It stops if a task:seed is not found exactly once.
"""
import json
import sys


def main(src, out, picks):
    cfgs = json.load(open(src))["configurations"]
    chosen = []
    for p in picks:
        name, seed = p.rsplit(":", 1)
        hits = [c for c in cfgs if c.get("name") == name and str(c.get("env_params", {}).get("seed")) == seed]
        if len(hits) != 1:
            sys.exit(f"{p}: found {len(hits)} entries in {src}, expected 1")
        chosen.append(hits[0])
    json.dump({"configurations": chosen}, open(out, "w"), indent=1)
    print(f"wrote {out}: " + ", ".join(f"{c['name']} (seed {c['env_params']['seed']}, servers "
                                       f"{sorted(v['type'] for v in c['mcp_servers'].values() if v.get('enabled', True))})"
                                       for c in chosen))


if __name__ == "__main__":
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
