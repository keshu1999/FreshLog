"""Side-by-side check: poc/winsim.py vs the REAL SWE-agent 1.0.1 windowed tools, on random operation sequences.

It runs SWE-agent's own tools/defaults/lib/windowed_file.py and the bin scripts edit, goto, open, scroll_up and
scroll_down on temporary files. It applies the same random operations to WindowSim and compares, after every
operation, the file text, the window position and what the model would see.

  git clone --depth 1 --branch v1.0.1 https://github.com/SWE-agent/SWE-agent.git ~/swe-agent-v1.0.1
  python3 -m poc.tools.diff_vs_sweagent --sweagent ~/swe-agent-v1.0.1 [--trials 1000] [--seed 0] [--lint]

With --lint, both sides run REAL flake8 (the real tool through SWE-agent's own flake8_utils.py, the simulator through
poc.winsim.flake8_linter). flake8 must be on PATH. Without --lint, the lint step is off on both sides.

Safety (added 2026-11-16 after a run exhausted the laptop's memory):
  * the real tool loops forever on an EMPTY search with replace-all (SWE-agent's _find_all never advances), so that
    input is never sent to the real code; the simulator must answer "unsupported" for it, which is checked instead;
  * backstops: every operation has a 2 s time limit (10 s with --lint), the whole run a --max-seconds limit (120), and a watchdog kills the process
    if its memory passes 1 GB. Progress is printed every 100 trials.

Only SWE-agent's file-backed `registry` is stubbed: an in-memory dict with the same keys and the recorded settings
WINDOW=100 and OVERLAP=2. Without --lint, `flake8_utils` is also stubbed to report no errors and the simulator runs
without a linter, so the lint step is off on both sides. Everything runs locally, writes only to a temp folder, and
makes no network calls.
"""
import argparse
import contextlib
import resource
import signal
import threading
import time
import importlib.machinery
import io
import os
import random
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, HERE)
from poc.winsim import WindowSim, flake8_linter, replace_all_flag   # noqa: E402

MEMORY_CAP_BYTES = 1 << 30      # 1 GB
OP_SECONDS = [2]          # per operation; --lint raises it to 10 (each edit runs flake8 twice)


def _rss_bytes():
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return r if sys.platform == "darwin" else r * 1024     # macOS reports bytes, Linux kilobytes


def start_memory_watchdog():
    def watch():
        while True:
            if _rss_bytes() > MEMORY_CAP_BYTES:
                print("ABORT: memory passed 1 GB, stopping (a hang in the code under test)", flush=True)
                os._exit(3)
            time.sleep(0.2)
    threading.Thread(target=watch, daemon=True).start()


class OpTimeout(Exception):
    pass


def _on_alarm(signum, frame):
    raise OpTimeout()


class _Registry(dict):
    def get_if_none(self, value, key, default=None):
        return value if value is not None else self.get(key, default)


def load_real_tools(sweagent_dir, lint=False):
    lib = os.path.join(sweagent_dir, "tools", "defaults", "lib")
    if not os.path.isfile(os.path.join(lib, "windowed_file.py")):
        sys.exit(f"windowed_file.py not found under {lib}: is --sweagent a SWE-agent v1.0.1 checkout?")
    reg = _Registry()
    sys.modules["registry"] = types.SimpleNamespace(registry=reg)
    if not lint:     # without --lint, the real lint step is switched off (and so is the simulator's)
        sys.modules["flake8_utils"] = types.SimpleNamespace(flake8=lambda path: "",
                                                            format_flake8_output=lambda *a, **k: "")
    sys.path.insert(0, lib)          # with --lint, the REAL flake8_utils.py from this folder is used
    import windowed_file   # noqa: F401  (the real one)

    def script(rel, name):
        return importlib.machinery.SourceFileLoader(name, os.path.join(sweagent_dir, rel)).load_module()
    tools = {
        "edit": script("tools/edit_replace/bin/edit", "real_edit"),
        "goto": script("tools/defaults/bin/goto", "real_goto"),
        "open": script("tools/defaults/bin/open", "real_open"),
        "up": script("tools/defaults/bin/scroll_up", "real_up"),
        "down": script("tools/defaults/bin/scroll_down", "real_down"),
    }
    return reg, windowed_file, tools


def run(fn, *a):
    buf = io.StringIO()
    signal.alarm(OP_SECONDS[0])
    try:
        with contextlib.redirect_stdout(buf):
            try:
                fn(*a)
            except SystemExit:
                pass
    except OpTimeout:
        return "__TIMEOUT__"            # reported as a mismatch by the caller, never a crash or a hang
    finally:
        signal.alarm(0)
    return buf.getvalue()


def category(out):
    if out.startswith("Your proposed edit has introduced new syntax error"):
        return "lint"
    if out.startswith("Your search and replace"):
        return "same"
    if "more than one occurrence" in out:
        return "multiple"
    if "not found in displayed lines.\n" in out:
        return "elsewhere"
    if "anywhere in the file" in out:
        return "notfound"
    if out.startswith("Text replaced") or out.startswith("Replaced "):
        return "edited"
    return "other"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sweagent", required=True, help="path to a SWE-agent v1.0.1 checkout")
    ap.add_argument("--trials", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--max-seconds", type=int, default=120, help="stop the whole run after this many seconds")
    ap.add_argument("--lint", action="store_true",
                    help="use real flake8 in both (needs flake8 on PATH; files become valid Python)")
    a = ap.parse_args()
    reg, windowed_file, real = load_real_tools(os.path.expanduser(a.sweagent), lint=a.lint)
    linter = flake8_linter() if a.lint else None
    if a.lint:
        OP_SECONDS[0] = 10
    start_memory_watchdog()
    signal.signal(signal.SIGALRM, _on_alarm)
    t0 = time.time()
    skipped_hang_inputs = timeouts = 0

    rnd = random.Random(a.seed)
    tok = ["foo", "bar", "baz", "    return x", "dup", ""]
    if a.lint:       # valid Python with some undefined names, so flake8 finds real F821 errors
        tok = ["foo = 1", "bar = undefined_a", "print(undefined_b)", "dup = 2", "", "x = y"]
    checked = mismatches = 0
    cats = {}
    # realpath: the real tool shows the resolved path (on macOS /var is a link to /private/var)
    tmpd = os.path.realpath(tempfile.mkdtemp(prefix="winsim_diff_"))
    for trial in range(a.trials):
        if trial % 100 == 0:
            print(f"... trial {trial}/{a.trials}, {checked} operations, {mismatches} mismatches", flush=True)
        if time.time() - t0 > a.max_seconds:
            print(f"STOP: {a.max_seconds} s limit reached after {trial} trials", flush=True)
            break
        n = rnd.choice([3, 10, 99, 100, 101, 102, 150, 200, 250, 400])
        filler = (lambda i: f"v{i} = {i}") if a.lint else (lambda i: f"line {i}")
        lines = [rnd.choice(tok) if rnd.random() < 0.15 else filler(i) for i in range(1, n + 1)]
        text = "\n".join(lines) + "\n"
        path = os.path.join(tmpd, f"f{trial}.py")
        with open(path, "w") as fh:
            fh.write(text)
        first = rnd.randint(1, n)
        reg.clear()
        reg.update({"WINDOW": 100, "OVERLAP": 2, "CURRENT_FILE": path, "FIRST_LINE": first - 1})
        windowed_file.WindowedFile(exit_on_exception=False)     # applies the real clamp to FIRST_LINE
        sim = WindowSim(os.path.basename(path), text, first=first, linter=linter)
        for step in range(6):
            op = rnd.choice(["edit", "edit", "edit", "goto", "up", "down", "open", "open_line"])
            if op == "edit":
                cur = open(path).read().split("\n")
                kind = rnd.choice(["one", "tok", "multi", "missing", "dup"])
                if kind == "one":
                    s = rnd.choice(cur)
                elif kind == "multi":
                    i = rnd.randrange(max(1, len(cur) - 1))
                    s = "\n".join(cur[i:i + 2])
                elif kind == "missing":
                    s = f"NOT_THERE_{step}"
                elif kind == "dup":
                    s = rnd.choice(["foo", "bar", "dup"])
                else:
                    s = rnd.choice(tok)
                r = rnd.choice(["new = 1", "a = 1\nb = zzz", "", s, "w = undefined_c"]) if a.lint else \
                    rnd.choice(["new", "a\nb", "", s])
                args = {"search": s, "replace": r}
                x = rnd.random()
                if x < 0.2:
                    args["replace-all"] = False
                elif x < 0.3:
                    args["replace-all"] = True
                elif x < 0.35:
                    args["replace-all"] = ""
                if s == "" and r != "" and replace_all_flag(args):
                    # The real tool would loop forever on this input; never run it. The simulator must refuse it.
                    # (With r == "" too, the real tool stops earlier at "search and replace are the same".)
                    skipped_hang_inputs += 1
                    checked += 1
                    if sim.edit(args) != (None, "unsupported"):
                        mismatches += 1
                        print(f"MISMATCH trial {trial}: simulator did not refuse an empty search with replace-all")
                    continue
                real_out = run(real["edit"].main, s, r, replace_all_flag(args))
                if real_out == "__TIMEOUT__":
                    timeouts += 1
                    mismatches += 1
                    print(f"TIMEOUT trial {trial} step {step}: real edit took over {OP_SECONDS[0]} s, args={args!r}")
                    break
                sim_out, sim_kind = sim.edit(args)
                rc = category(real_out)
                sc = {"edited": "edited", "not_found": "notfound"}.get(sim_kind) or category(sim_out or "")
                ok = rc == sc
                if ok and rc == "elsewhere":
                    part = lambda o: o.split("in the file:")[1].split("You can use")[0].strip()   # noqa: E731
                    ok = part(real_out) == part(sim_out)
                if ok and rc == "lint":
                    errs = lambda o: o.split("ERRORS:")[1].split("This is how your edit")[0].strip()   # noqa: E731
                    ok = errs(real_out) == errs(sim_out)
                if ok and rc == "edited":
                    ok = real_out.rstrip("\n").endswith(sim.render(label=path))
                cats[rc] = cats.get(rc, 0) + 1
            elif op == "goto":
                ln = rnd.randint(-2, n + 3)
                real_out = run(real["goto"].main, [str(ln)])
                sim_out, _ = sim.goto(ln)
                ok = real_out.rstrip("\n") == (sim_out if sim_out.startswith("Error") else sim.render(label=path))
            elif op in ("up", "down"):
                real_out = run(real[op].main)
                sim.scroll(op == "down")
                ok = real_out.rstrip("\n") == sim.render(label=path)
            else:
                ln = rnd.randint(-1, n + 5) if op == "open_line" else None
                real_out = run(real["open"].main, path, None if ln is None else str(ln))
                sim_out, _ = sim.open(ln, label=path)
                ok = real_out.rstrip("\n") == sim_out
            same_state = open(path).read() == sim.text and reg["FIRST_LINE"] == sim.first0
            checked += 1
            if not (ok and same_state):
                mismatches += 1
                if mismatches <= 10:
                    print(f"MISMATCH trial {trial} step {step} op {op}: output_ok={ok} state_ok={same_state} "
                          f"real_first={reg.get('FIRST_LINE')} sim_first={sim.first0}")
                    expect = sim.render(label=path) if op != "edit" else (sim_out or "")
                    for i, (x, y) in enumerate(zip(real_out.rstrip("\n").split("\n"), expect.split("\n"))):
                        if x != y:
                            print(f"   first differing line {i}: real={x[:100]!r} sim={y[:100]!r}")
                            break
    print(f"operations compared: {checked}, mismatches: {mismatches}, "
          f"empty-search/replace-all inputs checked without running the real tool: {skipped_hang_inputs}, "
          f"timeouts: {timeouts}, seconds: {time.time() - t0:.1f}")
    print("edit outcomes covered:", dict(sorted(cats.items())))
    sys.exit(1 if mismatches else 0)


if __name__ == "__main__":
    main()
