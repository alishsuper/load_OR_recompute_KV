# T147: the GPU-hit term, measured (2026-10-09 00:38)

Registration: `docs/notes/t147_gpu_hit_2026-10-08.md`. Workload hiloc4800LG (every second request a twin of the previous one on
the same two documents, shared prefix 6,749-6,755 tokens; 1,000 requests at the busy load, 400 at the light load). Per load two
arms differing only in `--enable-prefix-caching` / `--no-enable-prefix-caching`, both LMCache never-load (K = 8,192), no disk
tier. Two sessions (v1 forward 16:16-20:27, v2 reverse 20:27-00:38 on 10-08/09), eight arms, every arm PASS, both sessions VALID
(the effect gate checked the prefix-cache property at 300 requests: hit rate 51.2-51.5 % in the ON arms, 0.0 % in the OFF arms).
`tools/t147_analysis.py lm_v1 lm_v2` -> **VERDICT: CONFIRMS** -- a GPU hit costs far less than recomputing it: the twins' saving
g exceeds the registered 150 us per cached token at the light load in every valid session.

| session | load | prefix cache ON, mean TTFT | OFF, mean TTFT | twins' saving g, us per cached token | originals (control), ms |
|---|---|---|---|---|---|
| v1 | light (one in flight, 8 s apart) | 883 ms | 1,688 ms | +232 [+231, +232], 200 twins (d +1,563 ms) | +49 [+24, +74] |
| v2 | light | 883 ms | 1,689 ms | +232 [+232, +232], 200 twins (d +1,564 ms) | +47 |
| v1 | busy (up to 8 offered) | 4,893 ms | 7,817 ms | +438 [+420, +456], 500 twins (d +2,957 ms) | +2,892 [+2,759, +3,025] |
| v2 | busy | 4,902 ms | 7,780 ms | +429 [+410, +447], 499 twins (d +2,894 ms) | +2,85x (every request gained) |

**Reading.** At the light load a twin whose shared prefix sits in vLLM's GPU prefix cache reaches its first token 1.56 s sooner
than the same request with the prefix cache off: 232 us per cached token, in both sessions, with an interval one microsecond
wide. That is more than the recompute price per token at that load (223 us, the five-terms note), so the hit's own cost is at or
below what this measurement resolves: the implied T_GPU = p - g = -10 us per cached token against the roofline floor of 6.68
(0.28 HBM read + 6.4 attention of the tail). The control is clean: the originals, which the prefix cache cannot serve, moved by
+47 to +49 ms, zero within the light load's noise. At the busy load the twins save 429-438 us per cached token but the originals
gained 2.85-2.89 s as well: with half the requests served from the GPU cache the whole arm runs faster (the GPU has slack), so that
cell is reported, not judged, as registered.

**For slide 5 (the five terms, measured), GPU-hit row:** light load, "the hit saves 232 us per cached token (two sessions, 200
twins each): its cost is at or below the 6.68 floor"; busy load, "saves 429-438; every request gained (the control moved)". The
row stays per cached token. The decision is unchanged: every cut pays this term.

**Addendum 2026-10-09 11:40 (the 10-19 deck's roofline slide; the user: every cell a value, never the word "reported").** The
implied T_GPU at the busy load against the five-terms note's busy recompute price (272 us per token, the rule arms' mean):
272 - 438 = -166 (v1) and 272 - 429 = -157 (v2) us per cached token. Negative because every request gained there (the control
moved: the originals' TTFT fell too), so it bounds no cost; the slide shows the value with that note in place of the word.
