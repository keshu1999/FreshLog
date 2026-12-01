#!/usr/bin/env python3
"""A fake vLLM server for local tests (no GPU, no model). Speaks the subset of the OpenAI API our scripts use.

  python3 mock_openai_server.py --port 8000 --served-model-name Qwen/Qwen3-32B [--reasoning-parser deepseek_r1]

It does NOT just return a well-formed answer. It first writes the raw text Qwen3 would emit, then runs vLLM 0.8.5.post1's
own server-side logic on it, ported line for line from:
  vllm/reasoning/deepseek_r1_reasoning_parser.py     (extract_reasoning_content)
  vllm/entrypoints/openai/serving_chat.py            (non-streaming: tool calls are parsed from `content` only)
  vllm/entrypoints/openai/tool_parsers/hermes_tool_parser.py
  vllm/entrypoints/openai/protocol.py                (tools without tool_choice -> "auto")
Raw text: with thinking ON (Qwen3's default) "<think>..</think>\\n\\n" comes first. With thinking OFF, the chat template puts
"<think>\\n\\n</think>\\n\\n" in the PROMPT, so the reply has no think tags at all.
usage.prompt_tokens is a rough size estimate (NOT a real count).
Env: MOCK_LATENCY seconds per request (default 0.05), MOCK_MAX_LEN (reject longer prompts, default 122880).
"""
import argparse
import json
import os
import re
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ARGS = None
TOOL_RE = re.compile(r"<tool_call>(.*?)</tool_call>|<tool_call>(.*)", re.DOTALL)   # hermes_tool_parser.py


def fake_args(fn):
    vals = {"string": "x", "integer": 1, "number": 1, "boolean": False}
    params = fn.get("parameters") or {}
    return {p: vals.get((params.get("properties") or {}).get(p, {}).get("type"), "x") for p in params.get("required", [])}


def raw_model_text(body):
    """What Qwen3 itself would generate for this request (before any server-side parsing)."""
    thinking = (body.get("chat_template_kwargs") or {}).get("enable_thinking", True)
    text = "<think>\nmock reasoning: 17*23 = 391\n</think>\n\n" if thinking else ""
    if body.get("tools") and body.get("tool_choice", "auto") != "none":
        fn = body["tools"][0]["function"]
        for t in body["tools"]:          # prefer a tool with arguments, like a real agent step
            if (t["function"].get("parameters") or {}).get("required"):
                fn = t["function"]
                break
        text += ("Let me look at the code first.\n<tool_call>\n"
                 + json.dumps({"name": fn["name"], "arguments": fake_args(fn)}) + "\n</tool_call>")
    else:
        text += "391" if thinking else "ready"
    return text


def deepseek_r1_extract(model_output):
    """vLLM 0.8.5.post1 DeepSeekR1ReasoningParser.extract_reasoning_content, same logic."""
    parts = model_output.partition("<think>")
    model_output = parts[2] if parts[1] else parts[0]
    if "</think>" not in model_output:
        return model_output, None
    reasoning, _, content = model_output.partition("</think>")
    return reasoning, (content or None)


def hermes_extract(model_output):
    """vLLM 0.8.5.post1 Hermes2ProToolParser.extract_tool_calls -> (tools_called, tool_calls, content)."""
    if "<tool_call>" not in model_output:
        return False, [], model_output
    calls = []
    for a, b in TOOL_RE.findall(model_output):
        fc = json.loads(a if a else b)
        calls.append({"id": f"chatcmpl-tool-{uuid.uuid4().hex}", "type": "function",
                      "function": {"name": fc["name"], "arguments": json.dumps(fc["arguments"], ensure_ascii=False)}})
    content = model_output[:model_output.find("<tool_call>")]
    return True, calls, (content if content else None)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.rstrip("/") == "/v1/models":
            return self.send(200, {"object": "list", "data": [{"id": ARGS.served_model_name, "object": "model"}]})
        self.send(404, {"error": "not found"})

    def do_POST(self):
        if self.path.rstrip("/") != "/v1/chat/completions":
            return self.send(404, {"error": "not found"})
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        time.sleep(float(os.environ.get("MOCK_LATENCY", "0.05")))
        if body.get("model") != ARGS.served_model_name:
            return self.send(404, {"object": "error", "message": f"The model `{body.get('model')}` does not exist."})
        prompt_tokens = len(json.dumps(body.get("messages")) + json.dumps(body.get("tools") or [])) // 4
        if prompt_tokens > int(os.environ.get("MOCK_MAX_LEN", "122880")):
            return self.send(400, {"object": "error", "message": "maximum context length exceeded"})
        text = raw_model_text(body)
        if ARGS.reasoning_parser == "deepseek_r1":
            reasoning, content = deepseek_r1_extract(text)
        else:
            reasoning, content = None, text
        msg = {"role": "assistant", "content": content, "reasoning_content": reasoning, "tool_calls": []}
        called = False
        if body.get("tools") and body.get("tool_choice", "auto") == "auto":
            called, calls, rest = hermes_extract(content if content is not None else "")
            if called:
                msg["tool_calls"], msg["content"] = calls, rest
        self.send(200, {"id": "chatcmpl-mock", "object": "chat.completion", "model": body["model"],
                        "choices": [{"index": 0, "message": msg, "finish_reason": "tool_calls" if called else "stop"}],
                        "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": max(1, len(text) // 4),
                                  "total_tokens": prompt_tokens + max(1, len(text) // 4)}})


def main():
    global ARGS
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--served-model-name", default="Qwen/Qwen3-32B")
    ap.add_argument("--reasoning-parser", default=None)
    ARGS, _ = ap.parse_known_args()
    print(f"mock vLLM on {ARGS.host}:{ARGS.port} serving {ARGS.served_model_name}, "
          f"reasoning parser {ARGS.reasoning_parser}", flush=True)
    print("INFO:     Application startup complete.", flush=True)
    ThreadingHTTPServer((ARGS.host, ARGS.port), H).serve_forever()


if __name__ == "__main__":
    main()
