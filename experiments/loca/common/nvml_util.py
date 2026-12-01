#!/usr/bin/env python3
"""Find NVML the way the vLLM 0.8.5 container provides it, and read THIS job's GPU memory (standard library only).

vLLM 0.8.5 ships its own copy of NVIDIA's NVML wrapper as vllm/third_party/pynvml.py. The container has NO top-level
`pynvml` module: run 3's preflight failed on `import pynvml` (job 7916245). load_nvml() loads vLLM's copy straight from
its file, WITHOUT running vllm/__init__.py (which would import torch and the whole engine), and falls back to a plain
`pynvml` elsewhere.
  python3 nvml_util.py mem   -> MiB in use on the GPU named by CUDA_VISIBLE_DEVICES (read only, never changed)
"""
import importlib.util
import os
import sys


def load_nvml():
    spec = importlib.util.find_spec("vllm")          # locates the package without importing it
    if spec is not None and spec.origin:
        path = os.path.join(os.path.dirname(spec.origin), "third_party", "pynvml.py")
        if os.path.exists(path):
            s = importlib.util.spec_from_file_location("_vllm_vendored_pynvml", path)
            mod = importlib.util.module_from_spec(s)
            # The file runs `sys.modules[__name__]` while loading (line 1027 in vLLM 0.8.5), so it must be
            # registered first. Without this the load fails with KeyError (run 4: GPU memory "unknown").
            sys.modules[s.name] = mod
            s.loader.exec_module(mod)
            return mod
    import pynvml                                     # not the vLLM container: a normal nvidia-ml-py install
    return pynvml


def handle_for_job_gpu(nvml):
    dev = (os.environ.get("CUDA_VISIBLE_DEVICES") or "0").split(",")[0].strip()
    if dev.isdigit():
        return nvml.nvmlDeviceGetHandleByIndex(int(dev))
    try:
        return nvml.nvmlDeviceGetHandleByUUID(dev)
    except TypeError:                                 # an old wrapper that wants bytes
        return nvml.nvmlDeviceGetHandleByUUID(dev.encode())


if __name__ == "__main__" and sys.argv[1:] == ["mem"]:
    nvml = load_nvml()
    nvml.nvmlInit()
    try:
        print(nvml.nvmlDeviceGetMemoryInfo(handle_for_job_gpu(nvml)).used // (1 << 20))
    finally:
        nvml.nvmlShutdown()
