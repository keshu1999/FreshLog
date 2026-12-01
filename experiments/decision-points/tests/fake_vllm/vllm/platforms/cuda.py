"""Fake vllm.platforms.cuda for local tests.

device_id_to_physical_device_id below is copied VERBATIM from vLLM v0.8.5.post1 vllm/platforms/cuda.py
(lines 37-54, file sha256 f2a80d4df5733f5d...), so the tests hit the same int() that crashed on CHTC.
The class mimics NvmlCudaPlatform's methods that call it.
"""
import os

from vllm.utils import import_pynvml   # as in vLLM 0.8.5: the vendored NVML, no top-level pynvml

pynvml = import_pynvml()


def device_id_to_physical_device_id(device_id: int) -> int:
    if "CUDA_VISIBLE_DEVICES" in os.environ:
        device_ids = os.environ["CUDA_VISIBLE_DEVICES"].split(",")
        if device_ids == [""]:
            msg = (
                "CUDA_VISIBLE_DEVICES is set to empty string, which means"
                " GPU support is disabled. If you are using ray, please unset"
                " the environment variable `CUDA_VISIBLE_DEVICES` inside the"
                " worker/actor. "
                "Check https://github.com/vllm-project/vllm/issues/8402 for"
                " more information.")
            raise RuntimeError(msg)
        physical_device_id = device_ids[device_id]
        return int(physical_device_id)
    else:
        return device_id


class CudaPlatform:
    @classmethod
    def get_device_capability(cls, device_id=0):
        h = pynvml.nvmlDeviceGetHandleByIndex(device_id_to_physical_device_id(device_id))
        return pynvml.nvmlDeviceGetCudaComputeCapability(h)

    @classmethod
    def get_device_name(cls, device_id=0):
        return pynvml.nvmlDeviceGetName(pynvml.nvmlDeviceGetHandleByIndex(device_id_to_physical_device_id(device_id)))

    @classmethod
    def get_device_uuid(cls, device_id=0):
        return pynvml.nvmlDeviceGetUUID(pynvml.nvmlDeviceGetHandleByIndex(device_id_to_physical_device_id(device_id)))
