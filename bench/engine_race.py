#!/usr/bin/env python3
"""ENGINE RACE (11/20): same Qwen3.5 9B, three engines.
  rust = mistral.rs 0.9.5 (Metal)   -> GGUF Q4_K_M (unsloth)       OpenAI API
  cpp  = Ollama (llama.cpp, Metal)  -> the SAME GGUF file           Ollama API
  mlx  = mlx_lm.server (Apple MLX)  -> MLX 4-bit (group 64)         OpenAI API
Same prompt (~1.5K tokens of context + a coding ask), temperature 0, 300 new tokens max, thinking off where the engine
allows. 1 warm-up (not counted, loads the model) + 3 timed runs, median. Each run starts with a random number so no engine can reuse a cached prompt. Measured from the CLIENT side for every engine:
  prefill = prompt tokens / time to first token      decode = new tokens after the first / time after the first token
Usage: engine_race.py rust|cpp|mlx <base_url> <model_name>
"""
import json, random, statistics, sys, time, urllib.request

ENGINE, BASE, MODEL = sys.argv[1], sys.argv[2].rstrip("/"), sys.argv[3]
CONTEXT = open(__file__).read() * 2   # ~1.5K tokens of real code as context, identical for every engine
ASK = ("Here is a Python file for context:\n```python\n" + CONTEXT[:6000] + "\n```\n\n"
       "Now write a NEW Python function `parse_ini(text)` that parses INI text into a dict of dicts. "
       "Handle comments starting with ; or #, section headers, key = value pairs, and blank lines. Code only.")


def stream_openai():
    body = {"model": MODEL, "stream": True, "temperature": 0, "max_tokens": 300, "stream_options": {"include_usage": True},
            "messages": [{"role": "user", "content": f"Run {random.random()}. " + ASK}], "chat_template_kwargs": {"enable_thinking": False},
            "enable_thinking": False}
    req = urllib.request.Request(BASE + "/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    t0, first, n_chunks, usage = time.time(), None, 0, None
    with urllib.request.urlopen(req, timeout=900) as r:
        for line in r:
            line = line.decode().strip()
            if not line.startswith("data:") or line == "data: [DONE]": continue
            d = json.loads(line[5:])
            if d.get("usage"): usage = d["usage"]
            for ch in d.get("choices", []):
                delta = ch.get("delta", {})
                if delta.get("content") or delta.get("reasoning_content") or delta.get("reasoning"):
                    n_chunks += 1
                    if first is None: first = time.time()
    end = time.time()
    pt = (usage or {}).get("prompt_tokens"); ct = (usage or {}).get("completion_tokens") or n_chunks
    return pt, ct, first - t0, end - first


def stream_ollama():
    body = {"model": MODEL, "stream": True, "think": False, "messages": [{"role": "user", "content": f"Run {random.random()}. " + ASK}],
            "options": {"temperature": 0, "num_predict": 300, "num_ctx": int(__import__("os").environ.get("RACE_CTX", "8192"))}}
    req = urllib.request.Request(BASE + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    t0, first, last = time.time(), None, None
    with urllib.request.urlopen(req, timeout=900) as r:
        for line in r:
            d = json.loads(line)
            if not d.get("done") and (d.get("message", {}).get("content") or d.get("message", {}).get("thinking")):
                if first is None: first = time.time()
            if d.get("done"): last = d
    end = time.time()
    return last.get("prompt_eval_count"), last.get("eval_count"), first - t0, end - first


run = stream_ollama if ENGINE == "cpp" else stream_openai
print(f"[{ENGINE}] warm-up (loads the model, not counted)...", flush=True)
run()
rows = []
for i in range(3):
    pt, ct, ttft, gen = run()
    pre = pt / ttft if pt and ttft > 0 else None
    dec = (ct - 1) / gen if ct and gen > 0 else None
    rows.append((pt, ct, ttft, pre, dec))
    print(f"[{ENGINE}] run {i+1}: prompt {pt} tok, out {ct} tok, first token {ttft:.2f}s, "
          f"prefill {pre or 0:.0f} tok/s, decode {dec or 0:.1f} tok/s", flush=True)
med = lambda k: statistics.median([r[k] for r in rows if r[k] is not None]) if any(r[k] is not None for r in rows) else None
res = {"engine": ENGINE, "prompt_tokens": rows[0][0], "out_tokens": med(1), "first_token_s": med(2),
       "prefill_tps": med(3), "decode_tps": med(4)}
print("RESULT " + json.dumps(res), flush=True)
