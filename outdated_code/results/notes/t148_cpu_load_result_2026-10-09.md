# T148: the CPU-load term, measured by the coin (2026-10-09 05:17)

Registration: `docs/notes/t148_cpu_load_2026-10-08.md`. Llama-2-7B on two RTX 3090s, workload hiloc4800LG, no disk tier
(`'local_disk': None`: every hit is CPU-resident), vLLM's prefix cache off (`--no-enable-prefix-caching`), the coin deciding each
hit on the scheduler side (RLKV_SCHED_COIN=0.5, seeds 161 and 162). Per session two arms: one in flight (light_p8, 400 requests,
the judged cell) and the busy load (stoch_a, up to 8 offered, 1,000 requests, reported). Two sessions (x1 forward 00:54-03:05,
x2 reverse 03:06-05:17), four arms, every arm PASS, both sessions VALID. `tools/t148_analysis.py lm_x1 lm_x2` ->
**VERDICT: CONFIRMS** -- a CPU load costs far less than recomputing it: on CPU-only hits at one in flight the loaded side saves
more than the registered 150 us per token in every valid session.

| session | load | price p, us per token | CPU-only hits, loaded vs recomputed: saving g, us per token | d, ms | hits (loaded/recomputed; mean tokens) | implied T_CPU = p - g | LMCache's own timer |
|---|---|---|---|---|---|---|---|
| x1 | one in flight | 230 | +222 [+216, +228] | -1,436 [-1,474, -1,399] | 106/106; 6,468 | 8 us per token | 9.9 us per token (median) |
| x2 | one in flight | 229 | +223 [+218, +229] | -1,443 [-1,478, -1,408] | 102/110; 6,468 | 6 us per token | 9.9 |
| x1 | busy load | 293 | +398 [+282, +515] | -1,610 [-2,080, -1,139] | 274/260; 4,041 | -105 (reported) | 9.9 |
| x2 | busy load | 288 | +295 [+178, +412] | -1,191 [-1,665, -717] | 274/260; 4,037 | -7 (reported) | 9.9 |

**Reading.** At one in flight a hit loaded from LMCache's CPU tier reaches its first token 1.44 s sooner than the same hit
recomputed: 222-223 us per token in both sessions, intervals a dozen microseconds wide. Against the arm's own recompute price
(229-230 us per token) the load's own cost is 6-8 us per token: below the 19.5 us roofline floor of the link (each GPU's half of
524,288 B over 13.47 GB/s), which says the copy overlaps with work the floor counts serially -- consistent with LMCache's own
retrieve timer, 9.9 us per token, that the five-terms note set aside because it reads below the floor. At the busy load the
loaded side saves 295-398 us per token, more than the price itself, because a loaded request there also skips its wait in the
queue: reported, not judged, as registered (T143's Qwen2.5 CPU hits read the same at load).

**What it closes.** The five-terms estimate left T_CPU with "no valid timer". It now has a measured value by the honest route
(TTFT with and against the load, a coin per hit): about 7 us per token at one in flight, a third of its floor's serial estimate,
and in any case far below recompute. With T147 (the GPU hit at or below its 6.68 floor) all five terms carry a measured value.

**For slide 5 (the five terms, measured), CPU-load row:** one in flight, "a CPU load saves 222-223 us per token on CPU-only hits
(two sessions, 106 and 102 hits): its own cost is 6-8 us per token, below the 19.5 floor"; busy load, "saves 295-398, more than
the price: the loaded request skips its wait (reported)". The decision is unchanged: on this box a CPU-resident hit is always worth
loading, which is what the rule did on Qwen2.5 (T137, T143) and what never-load forgoes on Llama-2.

**Per request (slide 6):** 7 us per token x 6,656 tokens = 46,592 us = 0.047 s for the whole hit's CPU load, against the floor's
0.13 s; the GPU hit stays at its floor's 0.044 s (T147 read it at or below the floor).
