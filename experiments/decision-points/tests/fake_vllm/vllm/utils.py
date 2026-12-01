"""Fake vllm.utils: import_pynvml() exactly as vLLM 0.8.5 does it (vllm/utils.py): use the vendored copy."""


def import_pynvml():
    import vllm.third_party.pynvml as pynvml
    return pynvml
