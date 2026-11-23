# Engine race: MLX vs llama.cpp vs mistral.rs on a 32 GB M1 Pro

**Question:** switching my tools from Python to Apple's MLX made a big difference. So is there one engine that's
fastest on a Mac, and does the programming language matter?

**Short answer:** MLX won on writing speed (decode) by **+60% on a 9B** and **+14% on a 35B MoE**. Reading speed
(prefill) was about a tie. Rust and C++ ran almost the same on the same file, so the language isn't what makes
the difference. The Metal GPU code (the kernels) is.

## The race

Same model and prompt on every engine, temperature 0, 300 new tokens, thinking off. There was 1 warm-up run (not
counted), then the median of 3 timed runs, all measured from the client side.

**Every run starts with a random number**, so no engine can reuse a cached prompt. My first try didn't do that,
and mistral.rs showed 8,600 tok/s prefill because it was reusing the last run's prompt. A benchmark that doesn't
account for prompt caching is measuring the cache, not the engine.

### Qwen3.5 9B (1.9K-token prompt)

| Engine | Language | Model file | Prefill | Decode |
|---|---|---|---:|---:|
| mistral.rs 0.9.5 (Metal) | Rust | GGUF Q4_K_M | 195 tok/s | 20.2 tok/s |
| Ollama (llama.cpp, Metal) | C++ | the **same** GGUF | 225 tok/s | 19.4 tok/s |
| **mlx_lm.server** | Python + MLX | MLX 4-bit (group 64) | 195 tok/s | **31.7 tok/s** |

### Qwen3.6 35B-A3B (MoE, real 64K context)

| Engine | Prefill | Decode |
|---|---:|---:|
| Ollama (llama.cpp) | 410 tok/s | 38.1 tok/s |
| **MLX** | 404 tok/s | **43.3 tok/s** |

## What I take from it

- **Language doesn't decide it.** Rust and C++ on the identical GGUF were within a few percent of each other. The
  real work happens in the Metal kernels, so the outer language barely matters.
- **MLX is built for unified memory.** Writing tokens is limited by memory bandwidth, and MLX's kernels and
  4-bit format get more out of the M1's shared memory.
- **Reading the prompt is GPU math,** and every engine is close there.
- **Caveat:** MLX 4-bit (group 64) is a bit smaller than GGUF Q4_K_M, so part of the decode gap is file size.
  That's still a real-world win, because the coding results didn't get worse. The 35B on MLX scored 8/8 on my
  regular exam.

## What I changed

All my models now run on MLX behind a small router that speaks the Ollama API, so every app I'd already built
kept working without changes. Pictures and tool calls work, and the router swaps models on request, one loaded at a
time. The only thing left on Ollama is a tiny safety model that has its own locked copy.

## Run it yourself

The race client is one Python file with no extra packages: [`bench/engine_race.py`](bench/engine_race.py).

```
python3 engine_race.py mlx  http://127.0.0.1:8080  <model>     # mlx_lm.server
python3 engine_race.py cpp  http://127.0.0.1:11434 <model>     # Ollama
python3 engine_race.py rust http://127.0.0.1:1234  <model>     # mistral.rs
```

If you run it on a different Mac, post your numbers in [Discussions](../../discussions). I'd like to see how M2,
M3 and M4 compare.
