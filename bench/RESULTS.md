# Bench results

Numbers from bench runs on the author's computer. n is the number of
runs; with n below 10 a difference of one or two solved tasks is
within noise. A feature becomes a default only when its result is
clearly better at a sufficient n.

## The computer

All numbers below come from one laptop: Intel Core i9-14900HX, NVIDIA
GeForce RTX 4070 Laptop GPU with 8 GB, 32 GB of RAM, an NVMe SSD,
Windows 11, llama.cpp with CUDA. "No GPU" means the same laptop with
the video card hidden (CUDA_VISIBLE_DEVICES=-1). Other processors,
AMD and Intel video cards and 16 GB of RAM are not measured yet.

## 15 agent tasks × 2 (bench/harness_ab.py, OpenCode, profile "Qwen Coding 32K")

The tasks of bench/tasks, tasks2 and tasks_new: Python, Node.js and
web pages, each judged by hidden checks the agent never sees. Time is
the whole run, all 30 tasks one after another.

| Date | Model | Setting | Solved | Time |
|---|---|---|---|---|
| 2026-12-19 | Qwen3.8 35B A3B Q4_K_M | | 20/30 | 137 min |
| 2026-12-19 | Qwen3.8 35B A3B Q4_K_M | the same, again | 21/30 | 156 min |
| 2026-12-21 | Qwen4 35B A3B Q4_K_M (ggml-org) | | 28/30 | 327 min |
| 2026-12-22 | ISTA Qwen4 35B A3B GSQ-RCO Q3_K | without MTP, old sandbox | 26/30 | 98 min |
| 2026-12-22 | ISTA Qwen4 35B A3B GSQ-RCO Q3_K | MTP | 28/30 | 58 min |
| 2026-12-23 | ISTA Qwen4 35B A3B GSQ-RCO Q3_K | MTP + ngram, page check that plays with the page | 27/30 | 81 min |
| 2026-12-25 | ISTA Qwen4 35B A3B GSQ-RCO Q3_K | today's code (0.1.0-alpha.4), no GPU | 29/30 | 198 min |
| 2026-12-25 | ISTA Qwen4 35B A3B GSQ-RCO Q3_K | today's code (0.1.0-alpha.4) | 30/30 | 69 min |

Without the video card the ISTA model (38 GB) does not fit in 32 GB of
RAM: llama.cpp reads the rest from the NVMe disk as it goes. It solved
as many tasks, about three times slower; a slow SSD or a hard disk is
not measured. MTP on the processor alone: answers 7-32 % faster,
reading the prompt 7 % slower (two requests each, 2026-12-26).

## Emulated weak PC: the agent and the window (gemma-4-E2B, first 5 Python tasks)

The small model the program picks for 8 GB without a video card, run with
the video card hidden and 4 threads, on bench/tasks (config, duration,
sales, todo, words). One run each, 2026-12-26.

| Agent | Window | Solved (hidden) | Visible checks kept | Errors | Note |
|---|---|---|---|---|---|
| pi | 16K | 2/5 | 2/5 | 3 | faster, but three runs end after three failed attempts |
| OpenCode | 24K | 2/5 | 5/5 | 0 | finishes every run, no loops; slower, more tokens |

At 16K OpenCode only looped (re-reading the job file); at 24K it runs to
the end and keeps every visible check intact. The window was the block,
not the agent: a q8_0 24K cache is about 1 GB, which fits beside a 2.6 GB
model even on 8 GB of RAM. The model itself is still weak for agent coding
(2 of 5 either way). Open question for a follow-up with more runs: give
the 8 GB profile 24K for OpenCode instead of 16K, or default such PCs to
pi.

## Speculative decoding (bench/spec_speed.py)

| Model | Setting | Effect |
|---|---|---|
| gemma-4-E4B | ngram-mod | file read back by the agent 6.1x faster |
| ISTA Qwen4 Q3_K | ngram-mod | 2x faster; 1.33x on top of MTP; generation speed unchanged |

## Prompt cache (bench/cache_disk.py)

| Model | Setting | Effect |
|---|---|---|
| Qwen4 A3B | on-disk prompt cache | restart 0.19 s instead of 15.4 s, 400 MiB on disk |
| gemma-4 | on-disk prompt cache | nothing written |
| Qwen4 A3B | --moe-cache-fit | prompt 2.5x faster (520 to 1317 tok/s), same memory |

## Agent tasks (bench/harness_ab.py, hidden checks solved)

| Date | Model | Tasks | Setting | Result | n |
|---|---|---|---|---|---|
| 2026-12-23 | gemma-4-E4B, OpenCode | 4 children's | empty folder | 4/8 | 8 |
| 2026-12-23 | gemma-4-E4B, OpenCode | 4 children's | starters | 6/8 | 8 |
| 2026-12-23 | gemma-4-E4B, pi | 4 children's | starters | 4/8 | 8 |
| 2026-12-23 | gemma-4-E4B, OpenCode | 4 children's | starters, accept, ladder | 4/8 | 8 |
| 2026-12-23 | ISTA Qwen4, OpenCode | gallery, landing, splitpkg | none | 2/6 | 6 |
| 2026-12-23 | ISTA Qwen4, OpenCode | gallery, landing, splitpkg | accept with requirements list, ladder | 4/6 | 6 |

The children's tasks with starters gave 6/8 in one run and 4/8 (with
accept and ladder) in another: at n=8 neither starters nor accept is
shown to help or hurt yet.
