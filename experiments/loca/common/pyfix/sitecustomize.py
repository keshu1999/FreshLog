"""Loaded automatically by every Python process when this folder is on PYTHONPATH (harness/serve_vllm.sh sets that).

WHY: HTCondor tells a job which GPU it owns by setting CUDA_VISIBLE_DEVICES to that GPU's UUID, for example
"GPU-8ca65bdc-4208-329a-d93f-6b9a4013e7ef". CUDA and torch accept that form. vLLM 0.8.5.post1 does not: its NVML code
path, vllm/platforms/cuda.py device_id_to_physical_device_id(), runs int(CUDA_VISIBLE_DEVICES.split(",")[i]) and
crashes with "ValueError: invalid literal for int()". That crash stopped one of our jobs on 2026-11-06.

WHAT THIS DOES: when (and only when) vllm.platforms.cuda is imported, it replaces that one function with a version
that also accepts UUIDs, by asking NVML which index belongs to the UUID HTCondor assigned. It never changes
CUDA_VISIBLE_DEVICES and never picks a different GPU. CHTC's GPU guide: "Your code should not modify this environment
variable or manually select which GPU to run on". Plain integer values behave exactly as before.
"""
import importlib.abc
import os
import sys

_TARGET = "vllm.platforms.cuda"


def _nvml():
    """vLLM 0.8.5 ships NVML as vllm.third_party.pynvml; the container has no top-level pynvml (run 3, job 7916245).
    By the time this runs, vLLM is already imported, so this import is cheap."""
    try:
        import vllm.third_party.pynvml as nvml
        return nvml
    except ImportError:
        import pynvml as nvml
        return nvml


def _uuid_to_index(dev):
    pynvml = _nvml()
    pynvml.nvmlInit()
    try:
        for arg in (dev, dev.encode()):
            try:
                return int(pynvml.nvmlDeviceGetIndex(pynvml.nvmlDeviceGetHandleByUUID(arg)))
            except Exception:
                pass
        for i in range(pynvml.nvmlDeviceGetCount()):     # fallback: a short UUID such as "GPU-8ca65bdc"
            u = pynvml.nvmlDeviceGetUUID(pynvml.nvmlDeviceGetHandleByIndex(i))
            u = u.decode() if isinstance(u, bytes) else u
            if u == dev or u.startswith(dev):
                return i
    finally:
        pynvml.nvmlShutdown()
    raise RuntimeError(f"no GPU visible to NVML has UUID {dev!r} (CUDA_VISIBLE_DEVICES={os.environ.get('CUDA_VISIBLE_DEVICES')!r})")


def device_id_to_physical_device_id(device_id):
    """Same contract as vLLM 0.8.5's function, plus UUID support."""
    if "CUDA_VISIBLE_DEVICES" in os.environ:
        device_ids = os.environ["CUDA_VISIBLE_DEVICES"].split(",")
        if device_ids == [""]:
            raise RuntimeError("CUDA_VISIBLE_DEVICES is set to empty string, which means GPU support is disabled.")
        dev = device_ids[device_id].strip()
        return int(dev) if dev.isdigit() else _uuid_to_index(dev)
    return device_id


class _PatchAfterImport(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name != _TARGET:
            return None
        for finder in sys.meta_path:
            if finder is self or not hasattr(finder, "find_spec"):
                continue
            spec = finder.find_spec(name, path, target)
            if spec is not None and spec.loader is not None:
                break
        else:
            return None
        original_exec = spec.loader.exec_module

        def exec_module(module):
            original_exec(module)
            module.device_id_to_physical_device_id = device_id_to_physical_device_id
            sys.stderr.write("[freshlog pyfix] vllm.platforms.cuda.device_id_to_physical_device_id now accepts GPU UUIDs\n")

        spec.loader.exec_module = exec_module
        return spec


if os.environ.get("FRESHLOG_PYFIX", "1") == "1":
    sys.meta_path.insert(0, _PatchAfterImport())
