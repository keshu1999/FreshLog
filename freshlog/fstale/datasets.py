"""Registry of trajectory datasets used in the measurement study.

Every dataset is public. Nothing here needs credentials: the HF files are public,
and the SWE-bench S3 bucket allows anonymous (UNSIGNED) reads.
"""

HF = "https://huggingface.co/datasets/JetBrains-Research/the-complexity-trap/resolve/main/sweagent/"
CT_EVAL = "https://github.com/JetBrains-Research/the-complexity-trap/raw/main/auxiliary-data/eval_results-swe_agent.tar"
S3_BUCKET = "swe-bench-submissions"

DATASETS = {
    # Complexity Trap [5]: same model, same 500 SWE-bench Verified tasks, three context strategies.
    "ct_raw": {
        "desc": "SWE-agent + Gemini 2.5 Flash, no context management (B0)",
        "format": "sweagent",
        "source": "hf",
        "url": HF + "gemini_2.5_flash-agent-t_0.8-baseline_raw.0-verified-500.tar.gz",
        "eval": "swe-agent-eval-results/gemini_2.5_flash-agent-t_0.8-baseline_raw.0-verified-500.gemini_2.5_flash-agent-t_0.8-baseline_raw.0-verified-500.json",
    },
    "ct_masking": {
        "desc": "SWE-agent + Gemini 2.5 Flash, observation masking M=10 (B1)",
        "format": "sweagent",
        "source": "hf",
        "url": HF + "gemini_2.5_flash-agent-t_0.8-baseline_N_1_M_10.0-verified-500.tar.gz",
        "eval": "swe-agent-eval-results/gemini_2.5_flash-agent-t_0.8-baseline_N_1_M_10.0-verified-500.gemini_2.5_flash-agent-t_0.8-baseline_N_1_M_10.0-verified-500.json",
    },
    "ct_summary": {
        "desc": "SWE-agent + Gemini 2.5 Flash, LLM summarization N=21 M=10",
        "format": "sweagent",
        "source": "hf",
        "url": HF + "gemini_2.5_flash-agent-t_0.8-turn-summaries-t_0-N_21_M_10_openhands.0-verified-500.tar.gz",
        "eval": "swe-agent-eval-results/gemini_2.5_flash-agent-t_0.8-turn-summaries-t_0-N_21_M_10_openhands.0-verified-500.gemini_2.5_flash-agent-t_0.8-turn-summaries-t_0-N_21_M_10_openhands.0-verified-500.json",
    },
    # Same study, open-weight Qwen3-32B: the closest model class to FreshLog's planned Qwen3.6-35B-A3B.
    "ct_qwen_raw": {
        "desc": "SWE-agent + Qwen3-32B, no context management (B0)",
        "format": "sweagent",
        "source": "hf",
        "url": HF + "local-qwen3-32b-baseline_raw.0-verified-500.tar.gz",
        "eval": "swe-agent-eval-results/local-qwen3-32b-baseline_raw.0-verified-500.local-qwen3-32b-baseline_raw.0-verified-500.json",
    },
    "ct_qwen_masking": {
        "desc": "SWE-agent + Qwen3-32B, observation masking M=10 (B1)",
        "format": "sweagent",
        "source": "hf",
        "url": HF + "local-qwen3-32b-baseline_N_1_M_10.0-verified-500.tar.gz",
        "eval": "swe-agent-eval-results/local-qwen3-32b-baseline_N_1_M_10.0-verified-500.local-qwen3-32b-baseline_N_1_M_10.0-verified-500.json",
    },
    # SWE-bench leaderboard submissions with a frontier model (no masking).
    "sa_claude4": {
        "desc": "SWE-agent + Claude 4 Sonnet (str_replace_editor), leaderboard run",
        "limit": 100,   # the subset the published table used: every fifth of the 500 instances, sorted by id
        "format": "sweagent",
        "source": "s3",
        "prefix": "verified/20250522_sweagent_claude-4-sonnet-20250514/trajs/",
        "suffixes": (".traj", ".config.yaml"),
        "results": "https://raw.githubusercontent.com/SWE-bench/experiments/main/evaluation/verified/"
                   "20250522_sweagent_claude-4-sonnet-20250514/results/results.json",
    },
    "oh_claude4": {
        "desc": "OpenHands CodeAct + Claude 4 Sonnet, leaderboard run",
        "format": "openhands",
        "source": "s3",
        "prefix": "verified/20250524_openhands_claude_4_sonnet/trajs/",
        "suffixes": (".json",),
        "results": "https://raw.githubusercontent.com/SWE-bench/experiments/main/evaluation/verified/"
                   "20250524_openhands_claude_4_sonnet/results/results.json",
    },
}
