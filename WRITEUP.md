# Write-up skeleton — working title candidates

1. **"Capture Is Not TTFT: Why Learned KV-Cache Eviction Wins Offline and
   Loses in Serving"** (headline finding as title — preferred)
2. "Six Ways Your Cache Simulator Lies: A Measurement Study of Learned
   KV-Cache Tiering in vLLM"
3. "The Price of a Miss: Measuring the Real Headroom for Learned KV-Cache
   Eviction in LLM Serving"

**Venue shape:** systems/measurement track (MLSys, ATC, EuroSys, or a
measurement workshop). This is a paper whose evidence is instruments and
mechanisms, not leaderboards.

**Central claim, one sentence:** Offline cache-quality metrics systematically
mispredict serving latency for learned eviction policies; we trace the
mispredictions to six specific simulator-vs-engine gaps, build a simulator
that closes them (validated by predicting live results it has never seen),
and show that with every gap fixed and every lever tried, the priced headroom
for per-block learned eviction on stock vLLM tops out near +20 ms against a
268 ms clairvoyant bound.

**Narrative spine:** a detective story told honestly — hypothesis, instrument
building forced by artifacts, live failures despite offline wins, six
root-caused gaps, a validated environment, and a lever survey that closes
every escape route. Negative results are publishable when the escape routes
are measured shut; that is the design of the paper.

---

## 1. Introduction

- RAG serving is TTFT-bound; tiered KV caches (GPU/DRAM/SSD) attack it;
  published policies are heuristic (PCR) or statistical (Beta priors).
  Learning the policy is the obvious next step — KVP does it for lossy
  intra-sequence eviction; nobody has for lossless cross-request tiering.
- We did, rigorously, and the headline is the surprise: **a learned policy
  that improves hit rate over LRU (29.4% vs 28.8%) loses 109 ms of TTFT** —
  and offline capture of 38–55% became live regressions of +90/+109 ms.
- Contributions:
  - **C1** A measurement methodology for policy-scale effects on power-capped
    GPUs: drift of 95–115 ms/hr characterized (mechanism: power cap, not
    thermal throttle), non-linearity demonstrated, equilibrium protocol
    (residual 15.6 ms, ns), and the cache-metric veto.
  - **C2** A live windowed-Belady bound: 98.2 ms (`loaded1200`) / 268 ms
    (`hiloc1200`), with reuse distance as the governing variable.
  - **C3** A taxonomy of **six train/serve gaps** between cache simulators
    and serving engines, each with symptom → mechanism → fix → validation,
    plus a recency-faithful simulator that passes a sign-and-magnitude exit
    test on held-out live arms.
  - **C4** *Capture is not TTFT*: the priced decomposition (fragmentation
    +23.7% load ops for +2.3% bytes; compute tax 36–41 ms) that closes the
    live deficit to ~1 ms.
  - **C5** Reproducing a tiering system's headline speedup and studying its
    eviction policy are **mutually exclusive experiments** (measured at both
    cache ratios).
  - **C6** The completed lever survey: optimizer, features, action
    granularity, semantics — each measured, none clears the priced bar.

## 2. Background & Related Work

- PCR (2603.23049), Bayesian multi-tier (2604.26968), KVP (2602.10238),
  ForesightKV (2602.03203), PBKV (2605.06472), CacheTune (2605.24022).
- The organizing axis: **what generates reuse** and whether eviction is
  **lossy** (KVP/ForesightKV: dropped tokens change outputs) or **lossless**
  (ours: bit-identical outputs; the cost is latency). No shared metric with
  the lossy line — they are related work, never baselines.
- The gap table (RL × multi-tier × cross-request × semantic state), now with
  the "this project" row filled by *measurement* rather than plan.
- KVP's own text names our setting as its future work ("powerful synergy";
  "requiring online training") — the gap statement in the prior art's words.
- PCR read at source: chunk-granular leaf-only eviction (contiguity by
  construction — the design whose *mechanism* we measure), window=4,
  eviction never ablated, DRAM-only scope, 10–20% hit rates.

## 3. The Instrument (platform + measurement discipline)

- vLLM 0.26, `spec_module_path` adapter, bounded SSD tier, all policies
  behind one ranker interface; 2×RTX 3090 (TP=2 measured 1.15×, rejected —
  no NVLink), Qwen2.5-7B (GQA), RAG workloads built to PCR §6.1.
- **3.1 Drift.** Six LRU runs spanning 8.034–7.862 s; within-session +93.8 ms
  (t=+5.68) and +114.2 ms (t=+6.54); *non-linear* (segments +114/−30 ms,
  difference t=−4.28); mechanism measured: 349.4 W against a 350 W cap at
  83 °C, SM clocks 1815→1755 MHz. A t=+6.90 "effect" manufactured from
  nothing. Equilibrium protocol: burn one arm, anchors must agree
  (residual −15.6 ms, ns). Per-run clock telemetry.
- **3.2 The veto.** Three significant-looking TTFT results retracted; cache
  metrics reproduce to three decimals across days while TTFT moves 100 ms →
  cache metrics are primary, TTFT confirmatory, and later used as a
  *forward predictor* (PCR null predicted from +0.1pp before the arm landed).
- **3.3 The live oracle.** Record/replay with pinned hashes; recognition /
  underrun gates; ORACLE-BLIND quarantine (a blind oracle otherwise writes a
  normal-looking result — the mechanism behind three early nulls).

## 4. How Much Can Any Policy Win?

- Ceilings: **268 ms** (`hiloc1200`) / 98.2 ms (`loaded1200`), |t|>3–6,
  +4.9pp hit rate mechanism. Governing variable: **reuse distance in
  requests** (11 pts of hit rate at distance 13; 0.7 at 150) — also exactly
  PCR's operating condition (#19), which its paper does not measure.
- Tier-ratio inverted-U: headroom peaks at ~9–18% of working set; at ≥70%
  ratio LRU and Belady are byte-identical.
- **Mutual exclusivity (C5):** at ~100% ratio we reproduce 1.87× over native
  (residual consistent with the unimplemented overlap technique) and
  LRU ≡ PCR (44 ms apart, hit 84.8% both) — the 70–84% hit rates other papers
  headline are a property of cache sizing, not prediction. You may have the
  system's speedup or the policy question, not both in one configuration.
- Promotion lever priced: 20.7 ms/req ceiling; a joint policy costs more to
  compute than that — measured and rejected.

## 5. Learned Policies Lose While Winning

- Imitation of windowed Belady (features, soft targets, DAgger); offline
  capture 37.9–54.7%.
- Live, anchored, equilibrium: **+108.8 ms and +90.2 ms** slower than LRU
  (all four anchor comparisons significant) — with `m_single` *better* on
  hit rate. **Capture is not TTFT.**
- Decomposition (C4): fragmentation (+23.7% ops for +2.3% bytes; LRU evicts
  whole prefixes *by accident of age order*, per-block scorers shatter them;
  parked-time arithmetic closes to 0.9 ms), compute tax (85.7 µs × ~70k calls
  = 36–41 ms/req), and plain weaker decisions (`m_loo`).

## 6. Six Train/Serve Gaps (the taxonomy — core section)

| # | gap | symptom | mechanism | fix | validated by |
|---|-----|---------|-----------|-----|--------------|
| G1 | constant-live features | `in_dram`, `queue_depth` learn arbitrary weights | per-decision scalars broadcast to candidates | feature rebuild | collapse diagnostic |
| G2 | unwired provenance | `block_pos` would be constant live | store-batch is a *subset* (BLOCK_LEVEL) — enumerate() rescales tails onto [0,1] | scheduler-hook registry, prompt-relative | prov_cov=1.000; equivalence test |
| G3 | action-space subset | sim trains SSD-only; live ranks DRAM too (97% of calls!) | `_admit_dram` was plain LRU | `dram_ranker` | dram_runs 426-const → varies |
| G4 | **recency semantics** | sim windows prefix-heavy (block_pos 0.209) vs live 0.766 | sim ages blocks one-at-a-time; engine ages request/chunk *batches*, interleaved | BatchedCacheEnv (chunk=128 from need p50=127) | window 0.595; LRU/belady hit within 0.3pp; m_loo −7.8% vs live −9% |
| G5 | metric cadence | `hits` fires 6.1× per logical access live | scheduler-step touches | `reuses` (distinct requesters); rename forces checkpoint rejection | count identity in sim; cadence-immune live |
| G6 | timing sensitivity | `m_single` alone diverges | deterministic schedule flatters "protect for imminent reuse" bets | schedule jitter / documented bias → acceptance rule | decision-log arm; residual ~60 ms bounded |

- Each found by **decision-level diffing** (log what the evictor saw and
  chose; diff against replay) — the method is itself reusable.

## 7. A Validated Environment and a Priced Reward

- BatchedCacheEnv: interleaved chunks (128 blocks = the 2,048-token prefill
  unit, discovered from need p50=127), batch recency, burst evictions, ranker
  interface (the live action *is* a ranking whose top-k die).
- Validation: LRU 29.1 vs 28.8–28.9 live; Belady 33.9 vs 34.2; need 128 vs
  127; load-op ratios +23.0/+24.3/+3.2 vs live +23.7/+23.7/−1.6 — **out of
  sample, before any fitting**.
- Pricing `ΔTTFT = a·Δmisses + b·Δops + tax`; fit on two arms; **exit test:
  sign-correct on both held-out arms; `b_chunk` within 4.8 ms of a 245 ms
  effect**. Residual optimism (~60 ms, queue-protective arms) documented and
  converted into the +100 ms acceptance rule. `a` lands on the 13.6 ms
  load-amplified miss cost estimated independently days earlier.
- ~100× cheaper episodes → RL becomes affordable.

## 8. The Lever Survey (C6)

| lever | result | verdict |
|-------|--------|---------|
| imitation, truthful env | +29.5% capture → **+3.6 ms** priced | ops-blind teacher: obeys "grab every miss-win", pays in shattered loads |
| RLOO (PL prefix log-prob over bursts) | **+19.5 ms** best | 5× over imitation — the reward sees the trade imitation can't — then plateaus; temperature (noise 114× boundary signal) and segment-variance fixes each verified |
| chunk actions | contiguity ~31 ms of 268; chunk-PCR ≡ block-PCR | real, small; PCR ships the design, we supply its mechanism |
| semantic features | kill-test passes (ρ≈0.5; thin-history 0.55) but ΔR²=+0.013; 12-feat retrain **−2.5 ms** | doc identity predicts reuse — and the behaviorals already encode it |
| bar | **+100 ms priced** | best achieved +19.5 ms — no live arm earned |

- The wall, stated: not the optimizer (verified), not the environment
  (validated) — the *information available to a per-block scorer* in this
  regime is largely exhausted by recency + position, and the priced headroom
  net of fragmentation and compute is ~+20 ms.

## 9. Discussion

- **For practitioners:** LRU has unearned structural virtues (contiguity by
  age-order accident); hit-rate benchmarking is unsafe for latency claims;
  policy compute is first-order (budget in µs — KVP-style offline evaluation
  never faces this).
- **What would change the answer:** layer-wise overlap (#37 — removes the
  fragmentation term and raises miss value; measured feasible: vLLM's
  `wait_for_layer_load` is a `pass`, loads park requests ~2.35 s while the
  DMA path is 1.6% busy — the *scheduling round-trip*, not the transfer, is
  where the large money is); MHA models (SSD hit costs > recompute at 512
  KB/token — inverts tier economics, resurrects prefetch); different policy
  classes (request/document-level admission rather than block eviction).
- **Limitations:** one model family (GQA 7B), one rig, windowed oracle
  (bounds under our constraints, not textbook MIN), v2's documented ~60 ms
  optimism for queue-protective arms, in-sample deployment story for
  training, single live run per learned arm (anchored both sides).

## 10. Conclusion

One paragraph: the negative, its completeness, and the instruments left
behind.

---

## Figure & table plan (all data on disk)

- **F1** TTFT of identical LRU arms vs session position (drift + anchors) —
  `results/settle1200/*`, aba sweeps.
- **F2** Tier-ratio inverted-U — `sim_tier_bound.py` table.
- **T1** Related-work gap table (now "tested" column).
- **T2** Live hiloc1200 sweep: anchors, learned arms, Belady, with cache
  metrics — `results/hiloc_learned/*`, `results/hiloc_ceiling/*`.
- **F3** Fragmentation: bytes/op and ops vs LRU per arm (live + v2) —
  kv_offload counters, v2 stats.
- **T3** The six-gap taxonomy (section 6 table).
- **T4** v2 validation: sim vs live per arm per metric.
- **F4** Window `block_pos` distributions: v1 (0.209) / v2 (0.595) / live
  (0.766) / population (0.709).
- **T5** Lever survey summary (section 8 table).
- Commit hashes as internal evidence pointers: drift `e645ff7`/`ad62d1b`,
  live regression `104f6fc`, recency gap `35dc034`, v2 `f83e739`, exit test
  `a83499b`, RLOO `e95388d`/`eeb6a17`, semantics `c99cb94`.

## Gaps to close before submission

1. **Repetition of the headline live regressions** (each learned arm ran
   live once, anchored; a second run of `m_single` would pin the +109 ms).
2. **Optional #37 measurement** — even a bound on the parking recovery
   sharpens the "where the large money is" claim.
3. Optional: MHA fork as a forward-looking measurement, or clearly framed
   as speculation.
4. Repro packaging: seeds, traces, configs; the derived artifacts are
   regenerable but the recipe should be one script.
5. Decide the PCR framing sentence with care: "PCR's placement logic on
   stock vLLM transfers, in the regime where its lookahead pays" — never
   "beats PCR".
