"""Fake: like vLLM, current_platform is resolved lazily by importing vllm.platforms.cuda."""


def __getattr__(name):
    if name == "current_platform":
        from . import cuda
        return cuda.CudaPlatform
    raise AttributeError(name)
