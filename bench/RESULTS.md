# Bench results

Numbers from bench runs on the author's computer. n is the number of
runs; with n below 10 a difference of one or two solved tasks is
within noise. A feature becomes a default only when its result is
clearly better at a sufficient n.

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
