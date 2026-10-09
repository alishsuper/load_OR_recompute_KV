# T149 -- the CPU-load and GPU-hit terms at every state, both models (registered 2026-10-09 10:45, before any arm ran)

**Why.** The 10-09 meeting's priority one (the user: "I didn't include CPU and GPU times cause I thought they were not very full,
but next time we should be ready for sure"). The five-terms slide carries, for each of the two terms, one judged cell (one in
flight: T147's twins for the GPU hit, T148's coin for the CPU load) and one reported cell (the busy load, where the control
moved: with half the requests served from the GPU cache, or half the hits loaded, every request gained). This fills both rows at
all four states on both models, with a control that holds under load.

**The one change that makes the control hold: a small treated share under load.** With a tenth of the twins hitting (gpu) or a
tenth of the hits loaded (cpu), the engine's slack hardly moves and the untreated side is a control under the same queue. At one
in flight the share does not matter (nothing shares the engine), so it stays at a half there, as in T147 / T148.

**Design.**
* gpu term, per arm: the twins workload with a coin IN THE PROMPT (`tools/ctx_workloads.py --gpu-twins 500 --hit-share S --seed
  149`): a hit twin repeats its original's document prefix exactly, so vLLM's GPU prefix cache serves it at reuse distance one; a
  miss twin carries `MISS_PREFACE` first, so no block of its prefix matches and it is prefilled whole -- the control, same arm,
  same queue. Share 0.5 at idle and light (hiloc4800LGh50 / QGh50), 0.1 at busy and overloaded (LGh10 / QGh10). vLLM
  `--enable-prefix-caching`; LMCache never-load (K = 8,192; it stores, never retrieves); no disk tier. Nothing differs between
  the two kinds of twin but the GPU cache.
* cpu term, per arm: every twin an exact CPU-resident hit (hiloc4800LG / the new hiloc4800QG; no disk tier; `--no-enable-prefix-
  caching` so the hit is LMCache's); the scheduler's coin loads a share of the hits (RLKV_SCHED_COIN = 0.5 at idle and light,
  0.1 at busy and overloaded; seeds 181 / 182). T148's reading: loaded against recomputed CPU-only hits, same arm.
* States: idle (light_p15: one in flight, 15 s apart, 400 requests), light (light_p8: 8 s apart, 400), busy (stoch_a: bursts up
  to 8, 1,000), overloaded (stoch_a_w32: up to 32, 1,000). B = 4. Both models: Llama-2-7B (TP=2) and Qwen2.5-7B (TP=1).
* Sessions: z1 (seed 181, cells forward) and z2 (seed 182, reverse), for each (model, term): 8 runner sessions, 32 arms, about
  41 engine hours. Runner `scripts/t149_terms.sh <llama|qwen> <gpu|cpu> <suffix> <seed> [order]` (T147's machinery verbatim
  except the unit name; tests/test_t149_terms.py). Launcher `scripts/gated_t149_launch.sh` waits on "=== T92 FINISHED", merges
  branch t149, runs the task's tests on the merged tree and the chain gate, then the eight sessions.

**Reader.** `tools/t149_analysis.py lm_z1 lm_z2 --phase <llama|qwen> --term <gpu|cpu>`, per state:
* gpu: d = mean TTFT(miss twins) - mean TTFT(hit twins), ms, interval from the two sides' variances; g = d / mean shared prefix
  tokens of the hit twins, us per cached token = what the GPU hit saved. Implied T_GPU = p - g, p the recompute price per token at
  that state from the five-terms note.
* cpu: T148's g on CPU-only hits (loaded against recomputed), us per token; implied T_CPU = p - g with p the arm's own mean
  scheduler price.

**Passes if** (per model, term, state): CONFIRMS "the term costs far less than recomputing" when g's interval is wholly above
150 in every valid session, two at least. **Fails if**: REFUTES when the interval is wholly below 100 in every valid session.
INCONCLUSIVE otherwise. The light cells on Llama-2 replicate T147 / T148 (232 and 222-223); a cell far from them is a finding
about the method, to be read before the number.

**Valid per arm.** gpu: banked; never-load (min_retrieve_tokens 8,192, nothing loaded); vLLM's config says
enable_prefix_caching=True and reports a hit rate above 0; at least 15 hit twins and 15 miss twins joined to the TTFT feed.
cpu: T136's coin validity (banked, banners, measure mode, the worker deciding nothing, p in the band, both coin sides present,
the feed joined); every hit CPU-only; enable_prefix_caching=False with a hit rate of 0.0 %; at least 15 CPU-only hits per side.
The effect gate's CPU-only checks (10-09: the disk-path hook and the finished-load samples are not asked of an arm with no disk
tier) and its coin check (the share within 0.15 of the banner's p_load) cover these arms at 300 requests and at the end.

**What it does not measure.** The externality of the treated loads on the untreated requests is what the small share
suppresses, by design; T92 measures it. The GPU hit's cost per cached token is bounded, not resolved, when the saving exceeds the
price (T147 read it at or below the floor); the reader reports the implied term either way.

**Reported beside the verdict.** The realised hit share per arm; the originals' TTFT (the untreated requests) as a second
control; vLLM's prefix-cache hit rate; the per-state price p.
