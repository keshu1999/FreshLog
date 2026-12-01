#!/usr/bin/env python3
"""Check HTCondor submit files offline (we have no condor_submit on the Mac).

  python3 lint_submit.py FILE.sub [...]

For each file: follows `include :`, expands $(MACROS), and checks the mistakes that would cost a round trip on CHTC:
undefined macros, missing executable / input files, GPU jobs without the GPU Lab settings, container jobs without
an image, unquoted environment / remaps, missing queue line, wrong URL schemes for /staging inputs.
Exit code 1 if any file has an ERROR.
"""
import os
import re
import sys

GENERATED = {"poc_inputs.tgz": "made on CHTC by Step 5, 05_poc/build.sub"}   # inputs an earlier job creates
BUILTIN = {"Cluster", "ClusterId", "Process", "ProcId", "Item", "Step", "Node", "Row"}
MACRO = re.compile(r"\$\(([A-Za-z_][A-Za-z0-9_.]*)\)")


def parse(path, d, order, errors):
    base = os.path.dirname(os.path.abspath(path))
    queued = False
    for n, raw in enumerate(open(path), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"(?i)^include\s*:\s*(.+)$", line)
        if m:
            inc = os.path.join(base, m.group(1).strip())
            if not os.path.exists(inc):
                errors.append(f"{path}:{n}: include file not found: {inc}")
            else:
                parse(inc, d, order, errors)
            continue
        if re.match(r"(?i)^queue\b", line):
            queued = True
            m = re.match(r"(?i)^queue\s+(\w+)\s+in\s*\(\s*([^)\s]+)", line)   # "queue VAR in (a b c)" defines $(VAR)
            if m:
                d[m.group(1).lower()] = m.group(2)
            continue
        m = re.match(r"^(\+?[A-Za-z_][A-Za-z0-9_.]*)\s*=\s*(.*)$", line)
        if not m:
            errors.append(f"{path}:{n}: cannot parse: {line}")
            continue
        k = m.group(1).lower() if not m.group(1).startswith("+") else m.group(1)
        if re.search(r"\s#", m.group(2)):
            errors.append(f"{path}:{n}: '#' after a value is NOT a comment in HTCondor (it becomes part of the value): {line}")
        d[k] = m.group(2)
        order.append(k)
    return queued


def expand(v, d, errors, where, depth=0):
    def rep(m):
        name = m.group(1)
        if name in BUILTIN:
            return "0"
        val = d.get(name.lower(), d.get(name))
        if val is None:
            errors.append(f"{where}: undefined macro $({name})")
            return ""
        return expand(val, d, errors, where, depth + 1) if depth < 10 else val
    return MACRO.sub(rep, v)


def lint(path):
    d, order, errors, warns = {}, [], [], []
    queued = parse(path, d, order, errors)
    base = os.path.dirname(os.path.abspath(path))
    if not queued:
        errors.append("no `queue` line")
    x = {k: expand(v, d, errors, f"{path}: {k}") for k, v in d.items()}
    uni = x.get("universe", "vanilla").lower()
    interactive_build = x.get("+IsBuildJob", "").lower() == "true"   # condor_submit -i: no output/error files
    need = ("executable", "log", "request_cpus", "request_memory", "request_disk")
    for k in need + (() if interactive_build else ("output", "error")):
        if not x.get(k):
            errors.append(f"missing {k}")
    exe = x.get("executable")
    if exe and exe.startswith(("/usr/bin/", "/bin/")):
        pass   # a system command on the CHTC machine (e.g. /usr/bin/hostname for condor_submit -i); can't check here
    elif exe and not os.path.exists(os.path.join(base, exe)):
        errors.append(f"executable not found: {exe}")
    elif exe and not os.access(os.path.join(base, exe), os.X_OK):
        warns.append(f"executable is not chmod +x: {exe}")
    if uni == "container" and not x.get("container_image"):
        errors.append("universe = container but no container_image")
    img = x.get("container_image", "")
    if img and not re.match(r"^(docker://|osdf:///|file:///|/|[\w.-]+\.sif$)", img):
        errors.append(f"container_image has an unexpected form: {img}")
    for item in [s.strip() for s in x.get("transfer_input_files", "").split(",") if s.strip()]:
        if "://" in item:
            if not re.match(r"^(osdf:///chtc/staging/|file:///staging/|https?://)", item):
                errors.append(f"input URL is not a CHTC staging/osdf/http URL: {item}")
            if item.startswith("file:///staging/") and "HasCHTCStaging" not in x.get("requirements", ""):
                errors.append("file:///staging inputs need requirements = (HasCHTCStaging == true)")
        elif os.path.basename(item) in GENERATED and not os.path.exists(os.path.join(base, item)):
            warns.append(f"{item} does not exist yet ({GENERATED[os.path.basename(item)]})")
        elif not os.path.exists(os.path.join(base, item)):
            errors.append(f"input file not found: {item}")
    if "request_gpus" in x:
        if x.get("+WantGPULab", "").lower() != "true":
            errors.append("GPU job without +WantGPULab = true")
        if x.get("+GPUJobLength") not in ('"short"', '"medium"', '"long"'):
            errors.append(f"+GPUJobLength must be \"short\"/\"medium\"/\"long\" (quoted), got {x.get('+GPUJobLength')}")
        gm = x.get("gpus_minimum_memory")
        if gm is not None and not re.match(r"^\d+M$", gm):
            errors.append(f"gpus_minimum_memory must be megabytes with the M suffix (e.g. 120000M), got {gm!r}")
    for part in [p.strip() for p in x.get("transfer_output_remaps", "").strip('"').split(";") if p.strip()]:
        src, _, dst = part.partition("=")
        dst = dst.strip()
        if "://" in dst and not re.match(r"^(osdf:///chtc/staging/|file:///staging/)", dst):
            errors.append(f"output remap target is not a CHTC staging URL: {dst}")
        if dst.startswith("file:///staging/") and "HasCHTCStaging" not in x.get("requirements", ""):
            errors.append("file:///staging outputs need requirements = (Target.HasCHTCStaging == true)")
        if src.strip() and src.strip() not in [f.strip() for f in x.get("transfer_output_files", "").split(",")]:
            errors.append(f"remapped file {src.strip()} is not in transfer_output_files")
    for k in ("environment", "transfer_output_remaps"):
        if k in x and not (x[k].startswith('"') and x[k].endswith('"')):
            errors.append(f"{k} must be in double quotes")
    for k in ("request_memory", "request_disk"):
        if x.get(k) and not re.match(r"^\d+(\.\d+)?\s*(KB|MB|GB|TB|K|M|G|T)?$", x[k], re.I):
            errors.append(f"{k} has an unexpected value: {x[k]}")
    return errors, warns, x


def main():
    bad = 0
    for p in sys.argv[1:]:
        errors, warns, x = lint(p)
        status = "OK  " if not errors else "FAIL"
        bad += bool(errors)
        n_in = len([s for s in x.get("transfer_input_files", "").split(",") if s.strip()])
        print(f"[{status}] {p}  (universe={x.get('universe', 'vanilla')}, inputs={n_in}, "
              f"gpus={x.get('request_gpus', 0)}, image={x.get('container_image', '-')[:70]})")
        for e in errors:
            print(f"        ERROR {e}")
        for w in warns:
            print(f"        warn  {w}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
