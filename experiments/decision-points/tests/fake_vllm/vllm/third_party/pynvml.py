"""Fake of vLLM 0.8.5's vendored vllm/third_party/pynvml.py (the container has NO top-level pynvml). For local tests: 8 GPUs; the UUID in FAKE_ASSIGNED_UUID sits at index FAKE_ASSIGNED_INDEX (default 3)."""
import os
import sys

this_module = sys.modules[__name__]   # the real vendored file does this while loading (line 1027): loaders must register it

_A = os.environ.get("FAKE_ASSIGNED_UUID", "GPU-8ca65bdc-4208-329a-d93f-6b9a4013e7ef")
_I = int(os.environ.get("FAKE_ASSIGNED_INDEX", "3"))
_UUIDS = [f"GPU-0000000{i}-0000-0000-0000-000000000000" for i in range(8)]
_UUIDS[_I] = _A


class _Mem:
    used = 0
    total = 143771 << 20


def nvmlInit(): pass
def nvmlShutdown(): pass
def nvmlDeviceGetCount(): return len(_UUIDS)
def nvmlDeviceGetHandleByIndex(i): return int(i)
def nvmlDeviceGetIndex(h): return h
_BYTES = os.environ.get("FAKE_NVML_BYTES") == "1"   # mimic old nvidia-ml-py (bytes in, bytes out)


def nvmlDeviceGetUUID(h): return _UUIDS[h].encode() if _BYTES else _UUIDS[h]
def nvmlDeviceGetName(h): return "NVIDIA H200 (fake)"
def nvmlDeviceGetCudaComputeCapability(h): return (9, 0)
def nvmlDeviceGetMemoryInfo(h):
    if os.environ.get("FAKE_NVML_FAIL_MEM") == "1":
        raise RuntimeError("NVML_ERROR_NO_PERMISSION (fake)")
    return _Mem()


def nvmlDeviceGetHandleByUUID(u):
    if _BYTES and not isinstance(u, bytes):
        raise TypeError("bytes or integer address expected instead of str instance")
    u = u.decode() if isinstance(u, bytes) else u
    if u not in _UUIDS:
        raise RuntimeError("NVML_ERROR_NOT_FOUND")
    return _UUIDS.index(u)
