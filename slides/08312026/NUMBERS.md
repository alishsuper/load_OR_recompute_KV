# NUMBERS for the 08-31 deck — single source for the figure session (08-29 19:10; refreshed Sun ~17:00)

All Llama numbers: Llama-2-7B, TP=2, concurrency 8, hiloc4800L, `performance` pinned, same-session pairs
unless noted. Files in `data/` are the plotting inputs; do not retype.

## Slide 2 — tier value by model (`data/tier_value_by_model.csv`)
| model | KV heads | tier value per request | drive under the keep arm |
|---|---|---|---|
| Qwen2.5-7B (GQA) | 4 | **+1,434 ± 30 ms (t=48)**, seven pairs one sign | never saturates |
| Llama-3-8B (GQA, Llama family) | 8 | **+1,496 ± 28 ms (t=54)** | queue 35, await 7 ms |
| Llama-2-7B (MHA) | 32 | **−100 ± 105 ms (t=−1.0)**; median +486; p99 44.4 vs 12.8 s | queue ~1,500, await 120–230 ms |
Caption: three 7B-class models, two signs, one variable — KV heads. Optional panel: `data/sar_await_by_arm.csv`.

## Slide 3 — the gate ladder (`data/gate_ladder.csv`)
| step | TTFT | p99 | thr | vs previous step |
|---|---|---|---|---|
| no gate | 6.92 s | 34.9 | 0.647 | — |
| fixed gate 256 MB | 5.96 s | 18.5 | 0.626 | **+957 ± 96 (t=10)** |
| adaptive rule (rate × 0.5 s) | 5.85 s | 18.0 | 0.648 | **+241 ± 68 (t=3.5)**; fill −270, steady +278 / +340 |
| fetch-delay bandit | 6.84 s | 14.3 | 0.554 | **−887 ± 68 (t=−13)**; deferred 52% of hits |
| TTFT-reward learner (measured TTFT, both arms) | 6.81 s | 20.0 | 0.553 | **−853 ± 69 (t=−12.4)**; recomputed 89% of hits |
Open loop (sweep, `data/gate_vs_load.csv`): −164 at 0.35 req/s · **−71 ± 59 (t=−1.2) at 0.375 (banked Sun 03:24)** · +1,753 at 0.40 · +1,996 at 0.44 (p99 78 → 11 s) — the crossing is in (0.375, 0.40): the gate pays from ~80% of the tier-on ceiling upward. Qwen fixed gate: −85 ± 17 (t=−5.2).

## Slide 4 — learnability (`data/learnability.csv`)
ceiling 1,944 ms · learned policy 1,147 (59%) · congestion-only 51% · hit-only 18%.
Online, scored on the same sequence against the v9 constant (T9, Sun 10:45; cross-session, so ranges): **fixed gate 26–49%
(three arms) · adaptive rule 49–55% (three arms) · fetch-delay bandit 4% · measured-TTFT learner 5%.** The offline learned
policy (59%, hindsight labels) sits ~5 points above the rule's best arm: the learnable room above the measured rule is small.

## Slide 5 — the learner: what happened
Step 2 bandit: learned the fetch delay correctly (weights w_bytes 0.49, w_rate −0.64, w_jobs 0.02 = bytes ÷ rate),
priced recompute with a nominal 0.5 s (≈ half the true cost), recomputed 52% of hits: p50 4.6 → 8.0 s, p99 22.3 → 14.3 s,
SSD reads 427 → 24 MB/s. Offline dry run of the TTFT learner: −244 (v9) / −45 (v8b) on proxies lacking the bytes/rate signal.
T20 (Sat night): both arms rewarded with the request's measured TTFT — lost −853 (t=−12.4), recomputed 89%; the fetch arm starved itself (288 vs 2,619 observations) and its wait weight drifted +2.9 → −2.6. Root cause: TTFT is a shared-queue signal; a mean-linear model of a bimodal payoff calls fetching expensive; feedback trap. Next: the action's own measured cost on both arms (T26) under the T24 floor.
T24 (built): the rule as the floor — overrides only with a confident margin, capped, self-check revert.

## Backup — risk 1 mechanism (`data/tier_replay_v3_phases.csv`)
Tier I/O pattern on the Kingston: alone 3.3 GB/s at 63–80 ms await (T22 v2) · under a DRAM-only engine with zero SSD
traffic **0.92 GB/s, 98% slow windows, await 265 ms** for 2 h 23 min · 2.9 → 3.9 GB/s within minutes of the engine leaving.
The engine itself under that disk load: +43 ± 15 ms vs no tiers (asymmetric). Power-saver reproduces the slow state 1.76×.

## Backup — LMCache set (equal length)
−108 (t=−3.1) · with our gate −195 (t=−5.3) · −303 (t=−10.6).

## Backup — stock-tier control (T11, banked Sun 09:18)
gpuonly_v4 (native vLLM, no tiers) 6.67 s · vLLM's own DRAM tier (`stock_dram`, clean box) 6.70 s = **+30 ± 14 ms (t=2.1)** ·
the same under T22 v3's disk load 6.71 (+43) · our tier with reads bypassed (`bypass_v4c`) 6.85 (+187). Reading: the
DRAM tier of the shipped stack costs ~30 ms; the effects this paper is about (+957 gate, +1,434 / +1,496 tier value) are
30–50× that — they belong to the SSD tier and the decision, not to our implementation. Cross-session reference (08-24).

## Slide 3/6 — the rule in the induced slow state (T16, banked Sun 12:08)
Both arms under power-saver (the on-demand slow state; EPP verified; same session): **fixed gate 7.158 s (p99 41.9, wait 14.3 s/lookup)
vs adaptive rule 7.368 s (p99 49.4, wait 16.1) → −217 ± 171 ms (t=−1.3): a tie.** The rule deferred 78% more hits (7,140 vs 4,012): on a
bursty drive (0.14–0.9 GB/s under contention) its 2-s rate window swings the cap 64 MB–1.8 GB and over-defers, while its fixed 0.5 s wait
budget cannot say whether recomputing was cheaper. Fail condition met (the pre-registered "larger advantage in the slow state"). Reading:
the rule's +241 is a fast-state effect (opening the cap when the drive is fast); its remaining guess — the wait budget — and its noisy rate
estimate are what the fully measured rule (T30) replaces. Fast-state twin for the same arms: 6.09 / 5.85 s, p99 20.7 / 18.0.
