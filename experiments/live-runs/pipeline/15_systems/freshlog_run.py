"""`sweagent run ...` with the system chosen by FRESHLOG_SYSTEM (baseline | reread | v2); see freshlog_hook.py.

    FRESHLOG_SYSTEM=v2 FRESHLOG_LOG=out/freshlog_log.jsonl FRESHLOG_V2=/path/poc/freshlog/v2.py FRESHLOG_COMMIT=8bd65c1 \
      /opt/agentenv/bin/python freshlog_run.py run --config cfg.yaml

Without FRESHLOG_SYSTEM it is plain `sweagent` (nothing patched).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import freshlog_hook  # noqa: E402


def main():
    freshlog_hook.install_from_env()
    from sweagent.run.run import main as sweagent_main
    sweagent_main(sys.argv[1:])


if __name__ == "__main__":
    main()
