"""Local test: the pyfix patch must also be active in a child process started with 'spawn' (how vLLM's V1 engine
core starts). Run with PYTHONPATH=pipeline/common/pyfix:tests/fake_vllm and a UUID in CUDA_VISIBLE_DEVICES.
Prints the index the child got; exit 0 if it equals FAKE_ASSIGNED_INDEX (default 3)."""
import multiprocessing as mp
import os
import sys


def child(q):
    from vllm.platforms.cuda import device_id_to_physical_device_id
    q.put(device_id_to_physical_device_id(0))


if __name__ == "__main__":
    mp.set_start_method("spawn")
    q = mp.Queue()
    p = mp.Process(target=child, args=(q,))
    p.start()
    got = q.get(timeout=60)
    p.join(timeout=60)
    print("child process got GPU index", got)
    sys.exit(0 if got == int(os.environ.get("FAKE_ASSIGNED_INDEX", "3")) else 1)
