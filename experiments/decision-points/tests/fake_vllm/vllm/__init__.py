"""Fake vllm for local tests only."""
__version__ = "0.8.5.post1-fake"
import os as _os
if _os.environ.get("FAKE_VLLM_INIT_FORBIDDEN") == "1":   # tests: prove a helper did NOT import the vllm package
    raise ImportError("vllm/__init__.py was executed (the real one imports torch and the whole engine)")
