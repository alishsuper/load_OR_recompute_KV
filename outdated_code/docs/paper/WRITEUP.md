# Write-up — **One Bit Beats Foresight: Improving Multi-Tier KV Cache TTFT with Idle-Gated Client-Side Warming**

*(working title, improvement-first per the 2026-08-21 framing decision; the priced
landscape is the evidence spine, not the headline)*

> **STATUS 2026-08-21 (v4) — supersedes the note below:** two root-caused defects found
> in vLLM's shipped SSD tiering (chronically saturated async lookups — ~29 forced
> timeouts/request in every arm; unbounded store write queue). Substrate v4 fixes both;
> ALL tier-involving magnitudes re-measure this weekend, and the before/after becomes a
> core contribution. The traps section grows to six (un-normalized counters).

> **STATUS 2026-08-20 — read this first.** All effect sizes below that predate the engine
> fix (the `storable_chunks` clamp) are superseded by the **clean set**; the authoritative
> numbers live in `docs/meetings/meeting_2026-08-31.md`. Headline changes: trough is
> **+4,159 ms / 48.4% / t=19.2** (was 2,889/34.7); bypass **+1,985 ms / 22.9%** (was
> 1,618/19.4); foresight's marginal value **−1,753 ms / t=−10.3**; the combined system is
> **withdrawn** (the rules do not compose — warming is tier-mediated); **C8's 89–97%
> fill-transient is withdrawn** (defect artifact; clean split 65/35, steady state
> +2,904 ms t=13.6). C7 (the inversion) and the traps (C9) are confirmed and stronger.


**Working titles**

1. **"Priced Out: What Every Policy Decision in a Multi-Tier KV Cache Is Actually
   Worth"** (preferred — the thesis is the pricing, not any one win)
2. "Five Lanes, Five Ceilings: Policy Headroom in Multi-Tier KV Caching"
3. "Capture Is Not TTFT: Measuring Learned KV-Cache Policy in Serving"
   *(the Part-A-only title; retained for a possible split)*

**Venue shape:** systems/measurement track (MLSys, ATC, EuroSys, or a measurement
workshop). The evidence is instruments, bounds and mechanisms — not a leaderboard.

**Central claim, one sentence.** A one-bit, client-side, idle-gated warming rule —
deployable against stock engines with no foreknowledge — improves multi-tier KV cache
TTFT by X% (Llama/MHA) and Y% (Qwen/GQA), and it **beats full clairvoyance**; pricing
every other policy lane with oracle bounds shows nothing smarter (including RL) has
headroom to add, which closes the learned-policy question this project began with.

**Why this is a paper and not a lab notebook.** The field reports wins; almost nobody
reports *ceilings*. The closest published work on predictive multi-tier management
(arXiv 2604.26968, Bayesian six-tier) states that its end-to-end numbers are **analytical
projections**. Ours are paired live arms with oracle bounds, plus a reproduction and
ablation of a published peer (PCR). "Measured where the field projects" is the spine.

**Narrative spine.** Price each decision before betting on it. Five times the price came
back too low, or a one-line rule already collected it. Along the way three measurement
traps had to be disarmed — each of which had already produced a wrong answer inside this
project. Negative results are publishable when the escape routes are measured shut; that
is the design.

**What we must never claim** (see `docs/analysis/RL_DIRECTIONS.md` §6): never "beats PCR / PEEK /
LMCache / Tutti / HyMCache" — no head-to-head has been run and none claims what we tested;
never a bare "35% TTFT reduction" — it is cache-fill-dominated; never "SSD tiers don't
pay" — we measured vLLM's *stock filesystem* path with no GPUDirect Storage.

---

## 1. Introduction

- RAG and agentic serving are TTFT-bound; multi-tier KV caches (GPU/DRAM/SSD) attack it.
  Published policies are heuristic (PCR), statistical (Beta priors), or projected
  (Bayesian six-tier). Learning the policy is the obvious next step — KVP does it for
  lossy intra-sequence eviction; nobody has for lossless cross-request tiering.
- We tried, rigorously, and the result is a **landscape** rather than a win: five
  decisions, five ceilings, and a trivial rule on each.
- **Contributions**
  > **Claim ids.** C1–C11 below are the stable claim identifiers used by the task queue, the claims
  > register (`data/claims_context.json`) and every summary. Part/section labels are written with a
  > dot (B.3, C.4) so a bare "C4" always means the claim, never a section (T35, 2026-09-02).
  - **C1 — Measurement methodology.** Policy-scale effects on power-capped GPUs: drift
    95–115 ms/hr characterized (mechanism: power cap, not thermal throttle), an
    equilibrium protocol (residual 15.6 ms, ns), and the cache-metric veto.
  - **C2 — Priced ceilings for all five lanes** (the pricing method behind C10, C7 and C11; the paper is a method paper, 09-03):
    eviction ≤0.27 s (best signal recovers 0.02 s); prefetch selection ±0.06 s
    (foresight ≡ FCFS ≡ **random**); prefetch timing +2,889 ms — where the winner is a
    **one-bit rule**; tier placement, where the live SSD read path *costs* +2.163 s
    against recompute; store admission, where **80.4% of writes are never read** and
    `touch>=3` captures 85.4% of a 92.2% oracle.
  - **C3 — Six train/serve gaps** between cache simulators and serving engines, each with
    symptom → mechanism → fix → validation, plus a simulator that passes a
    sign-and-magnitude exit test on held-out live arms.
  - **C4 — *Capture is not TTFT*, twice.** The priced decomposition of the learned-eviction
    deficit; and independently, a **26.9 pp** LRU-vs-Belady hit-rate gap that is worth
    ~nothing because a block hit is ~1.79 ms and an SSD hit is *negative* time.
  - **C5 — The LMCache baseline on our tier.** LMCache 0.5.4's shipped disk backend, run
    on a saturated consumer SSD with hits served (PYTHONHASHSEED=0), costs **+4,710 ms**
    per request at a 47% hit share (T44 l7, 09-05; replicated +4,812 ms, T46 w8); the
    cap gates inside its `LocalDiskBackend` recover only 193–249 ms of it. Every LMCache
    number before 09-04 served zero hits and is void. (Was 'Mutual exclusivity' until
    09-06; that reproduction is now C12.)
  - **C6 — The lever survey**: optimizer, features, action granularity, semantics — each
    measured, none clears the priced bar (+19.5 ms best against a +100 ms bar).
  - **C7 — The inversion.** In prefetch timing, a **one-bit idle signal beats full
    clairvoyance by 1,127 ms**. Adaptivity is not merely unnecessary here; it is worse.
  - **C8 — The cache-fill decomposition.** **89–97%** of all prefetch benefit accrues
    while the hierarchy is filling; at steady state it is 0–13% and, on the held-out
    schedule, statistically zero (t=0.9).
  - **C9 — Three measurement traps**, each of which produced a wrong answer inside this
    project before being caught: the **hit-rate trap** (C4), the **min-of-two-runs trap**
    (an oracle built from the better of two runs manufactured a 40% mirage at
    per-request SD 7× the mean), and the **broken-instrument trap** (our own queue
    counter read 0.002 where the engine's native telemetry showed 95.6%).

  - **C10 — The congestion-gated fetch-or-recompute decision with a self-sizing rule** (the
    method). A tier hit is served only while the tier's *measured* delivered throughput makes the
    fetch cheaper than recomputing; the in-flight cap is measured, never nominal, re-sizes itself per
    substrate, and declines hits under saturation. Gate: +2.7 s vs no gate (Llama-2), +557 ms on
    LMCache's own disk tier; rule vs a tuned constant +241 ± 68 ms (Kingston). Nobody else declines a
    hit on measured congestion (LMCache names it and ships no rule; Cake/CacheFlow never withhold).
  - **C11 — Store admission by the recompute asymmetry.** Most KV writes to the tier are wasted: an
    oracle admitter cuts writes 92% and raises hits 52%; a trivial reuse rule (touch ≥ 3) sits near
    it (85% / +29%); on the Crucial admission halves the writes and is 227 ± 58 ms faster at once.
    The mechanism is classical (Flashield line); the finding and the asymmetry are ours.
  - **C12 — Mutual exclusivity** (evidence behind C4; Kingston, August; was C5 until 09-06).
    Reproducing a tiering system's headline speedup and studying its eviction policy are
    **incompatible configurations** (at ~100% ratio we reproduce 1.87× over native *and*
    LRU ≡ PCR at 44 ms / 84.8% both; at ≥70% ratio LRU and Belady are byte-identical). The
    70–84% hit rates other papers headline are a property of cache **sizing**, not
    prediction. The figures are to be re-checked against their result files before use.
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
  eviction never ablated, 10–20% hit rates. NOTE 2026-08-19: an earlier note here said
  "DRAM-only scope" -- WRONG. PCR spans GPU HBM + CPU DRAM + SSD (see docs/analysis/CONTRIBUTION_OPTIONS.md 9.1a).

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
- **Mutual exclusivity (C12):** at ~100% ratio we reproduce 1.87× over native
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

## 8. The Lever Survey (claim C6)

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

---

# PART B — The Warming Program (Routes 1–2; added 2026-08-15)

Act I ends with an escape route named, not taken: "MHA models invert tier
economics, resurrect prefetch" (§9). Part B takes it, with measurements.
OPEN DECISION: extended two-act paper vs. paper 2 ("The Byte Wall and the
Warming Ceiling") — HyMCache adjacency argues for speed either way.

## B.1 The warming primitive and what parking actually costs

- Warm = same prompt, `max_tokens=1`, priority −1, fired by a client-side
  policy; flows the stock path, prepays tier loads + the parking round-trip
  off the target's critical path. No engine surgery (credit now shared with
  HyMCache — see B.7).
- Qwen: parking ≈ 2.1 s/req of *machinery* (scheduling round-trip), DMA
  1.6% busy — transfer was never the cost. This is #37's first bound.

## B.2 Conservation under saturation (Route 1 closes)

- Saturated regime: oracle-timed warming nets **−40 ms** (≈0); per-warm
  benefit ≈ per-warm inflicted bystander cost ≈ warm occupancy. Warming
  under saturation is redistribution, priced at zero sum.

## B.3 The idle-capacity gate (Route 2 opens)

- Index-locked phase schedule (83:8,13:1 + 20 s pause; wall-clock phases
  rejected — they let treatment shift index→phase mapping, bb2's paired
  analysis broke exactly there).
- Net **+480 ms** (hiloc1200) replicated **+234 ms** (hiloc4800, n=147
  targets); spillover to shared-document bystanders +119–154 ms (t 3–9);
  trough arrivals free. Preconditions verified: engagement, free troughs,
  retention.

## B.4 Redistribution invariance (selection is dead — measured twice)

- Budget-3 arms, oracle vs first-k vs random: **total delivered benefit
  invariant** (~1.0–1.15 M ms); random's targets gain MORE (+4595 vs
  +3600, t=−3.08) while its bystanders gain less (+84 vs +154) — selection
  chooses who receives, never how much exists.
- Tails unreachable: retention horizon binds; extra warms self-evict
  (effective retention = GPU window − warm budget). Structural value
  flatness: burst candidates are uniformly non-GPU-fresh; no workload knob
  (repetition, Zipf) changes it at fixed prompt length.

## B.5 The byte wall: Llama-2-7B TP=2 (MHA, 512 KB/token ≈ 9× Qwen)

- Substrate: converted Meta weights, rope×2 in config.json, 65,536-token
  GPU KV (~9.6-req retention), 65 GiB/rank shm staging, 400 GB bounded SSD;
  drain measured 1.4 GB/s. Two vLLM 0.26 crash guards required to survive
  byte pressure (prepare_store KeyError; store-jobs length-desync assert:
  commit 88945c1) — 31,427 declined stores + 14 quarantines across one leg,
  zero deaths. Init-hang playbook in memory (shm_broadcast ring desync,
  ~25% of TP=2 starts; retry-on-"server ready").
- **Headline pair (n=4,800, identical trace/geometry):** no-warm 9.399 ±
  0.173 → oracle-warmed **8.137 ± 0.150 (−13.4%)**. Targets +5,889 ms
  (t=11.9); **bystanders +1,250 ms (t=5.1) — sign FLIPPED positive**; net
  **+1,262 ms/request = 5.4× Qwen's headroom**. Tail compression: p90
  22.5→18.4 s, p99 58.8→51.7 s.
- **Link-level mechanism:** sampled PCIe (30 s cadence, both legs): no-warm
  p90 15.8 GB/s ≈ saturating the observed ~16 GB/s ceiling during burst
  prefills; oracle-warmed p90 **6.3 GB/s** — warming moves bytes into
  troughs, visible at the bus. (Also #37's second bound: on PCIe-P2P TP
  hosts the link is contended at exactly the moments overlap would help.)

## B.6 4A — the adaptivity gap (**RESOLVED 2026-08-17**)

- Question: with WHOM dead (B.4), is WHEN worth intelligence? Stochastic aperiodic
  schedule, equal warm budget every arm, only fire/hold differs.
- **Gate 1 — answered, and the answer is an inversion.** Paired vs the same no-warming
  baseline (8.328 s), stoch_a, n≈4,600/arm:

  | arm | policy | mean TTFT | saved | cut | t |
  |---|---|---|---|---|---|
  | none | — | 8.328 s | — | — | — |
  | qthresh:1 | fire when in-flight ≤1 | 7.137 s | +1,202 ms | 14.4% | 4.5 |
  | blanket | always fire | 6.845 s | +1,525 ms | 18.2% | 6.7 |
  | clairvoyant | reads the true future schedule | 6.576 s | +1,762 ms | 21.2% | 7.6 |
  | **trough** | **fire only when the engine is idle** | **5.448 s** | **+2,889 ms** | **34.7%** | **12.7** |

  **A one-bit rule beats full knowledge of the future by 1,127 ms** (C7). Timing dominates
  volume: warming into a busy engine steals capacity from requests being served now.

- **Generalisation — held-out schedule (stoch_shift), full clean baseline:**
  **+1,595 ms ± 145, 25.9%, t=11.0, n=4,580**; burst +1,519, mid +1,971, drain +284, all
  positive. The rule was never tuned on this schedule.

- **The decomposition that reframes the headline (C8).** The benefit is a cache-fill
  transient:

  | | cold (idx<2400) | steady (idx≥2400) | share of savings from first half |
  |---|---|---|---|
  | stoch_a | **+5,043 ms** (44.0%, t=12.6) | +659 ms (12.9%, t=3.4) | **89%** |
  | stoch_shift | **+3,035 ms** (38.5%, t=11.6) | +103 ms (2.4%, **t=0.9**) | **97%** |

  Three artifact explanations tested and rejected: load is flat (mean workers 4.35–6.00,
  no trend); warms keep firing late (109 and 137 fires, evenly spread, slightly
  *back*-loaded); targets are not front-loaded (indices 20–4688 / 139–4796). Warming
  fires at the same rate throughout — it stops *helping* once the hierarchy saturates.
  **Report the decomposition, never a bare 35%.**

- **Gate 2 (behaviour cloning) abandoned, with cause.** The BC target was the clairvoyant
  policy, which *lost* to trough by 1,127 ms. Imitating a loser is not worth a GPU night.
  `train_warm_policy.py` and 60k obslog rows remain on disk.

## B.7 Related-work deltas (full texts read; see memory)

- **HyMCache** (CXL rack, hardware): reactive, request-bound prefetch of
  the ARRIVED request's own prefix; no queue, no speculation, no learning;
  its write buffer flushes "when read pressure is low" — our idle-capacity
  insight hard-coded at the device layer. Complementary; no-surgery credit
  shared; queue-informed warming of OTHER requests under a shared budget +
  quantified ceiling + conservation law remain ours alone.
- **PEEK**: GPU-only queue-informed admission; has failure-mode guards but
  no quantified denominator — our ceiling+conservation law is the missing
  denominator. **SAE-Cache**: online-learned eviction trails LRU 12–34%
  single-turn = in-the-wild compute-tax confirmation. **LMCache** ships
  layer-wise pipelining → #37 resolved by citation + B.1/B.5 bounds.
  **Tutti** collapses SSD miss price (economics §). **Mooncake** production
  anchor. RAGCache = strongest classical prior on the RAG axis (PGDSF).

## Part B gaps to close

1. Gate-1 sweep results + regret table (running; ETA 2026-08-16 morning).
2. Gate-2: obslog patch → BC → learned arm → shift eval (scripts staged).
3. Multi-seed repetition of the bbL pair headline (single run per arm today;
   direction beyond doubt at t≈12, magnitude wants a second seed).
4. Open-loop rate-sweep bridge arm (PCR framing insurance, appendix-grade).
5. One-paper-vs-two decision; if two, Part B title candidates: "The Byte
   Wall" / "Warming the Cache Without Reading the Future".

---

# PART C — The Priced Landscape (added 2026-08-18)

Parts A and B each answered one lane. Part C prices the remaining three, and the pattern
across all five becomes the paper's thesis.

## C.1 The five lanes and their ceilings

| lane | tier scope | ceiling | what captures it | learner's residual |
|---|---|---|---|---|
| Eviction / admission | GPU↔DRAM↔SSD | Belady −LRU ≤ **0.27 s** | best practical signal → **0.02 s** | ~0 |
| Prefetch selection | DRAM/SSD→GPU | **±0.06 s** | foresight ≡ FCFS ≡ **random** | 0 |
| Prefetch timing | client→engine | **+2,889 ms** | `inflight==0` — **one bit** | **negative** (beats clairvoyance) |
| Tier placement | DRAM↔SSD | live SSD costs **+2.163 s ± 0.223** (t=9.7) vs recompute | a constant ("do not read back") | ~0 |
| Store admission | GPU→DRAM/SSD | oracle cuts writes **92.2%**, hits +51.7% | **`touch>=3`** → 85.4% cut, hits **+28.8%** | 6.8 pp writes / +17.8% hits |

**Five lanes, five ceilings, five trivial rules sitting on them.** That is the result.

> ### ⚠ RETRACTED 2026-08-18 — the "+2.163 s SSD read penalty" is not supported
>
> The claim rested on `4a_none_deadssd.json`, described as a dead-read-path twin. An
> instrument audit shows **its read path was not dead**: it moved **4.92 TB in loads
> against the live arm's 4.20 TB** (4,868 vs 4,208 load ops) and more stores too. The
> faster arm did *more* tier I/O, so "fetching costs more than recomputing" is **not
> what this pair measured**.
>
> What survives: the two runs differ by **+2.163 s ± 0.223 (t=9.7)** and we do **not know
> why**. Their telemetry differs elsewhere — allocation failures 23,237 vs 10,992 — which
> points at cache-pressure differences rather than the read path. No serve log, script, or
> commit for the arm survives, so the configuration cannot be recovered.
>
> **To make this claim we must run a deliberately controlled read-bypass arm** (force tier
> lookups to miss so every hit is recomputed, with stores untouched) — a small code change
> plus one 6 h arm.

## C.2 Tier economics: the hierarchy is a liability on the stock path

Paired live-vs-dead read path (identical schedule, seed and write pressure): the live SSD
tier costs **+2.163 s ± 0.223 per request** (t=9.7, n=4,638) versus simply recomputing.
Reads from the tier are slower than the compute they were meant to save.

**Scope this claim carefully.** We measured vLLM's *stock filesystem* offloading, with no
GPUDirect Storage, on a commodity 2×RTX 3090 / PCIe Gen4 rig. Tutti and DUAL-BLADE exist
precisely to remove this bottleneck. The defensible statement is about the stock path on
commodity hardware — *and* it is what makes the KV setting different from classical
caching, where a miss **must** be fetched and recompute is not an option.

## C.3 Store admission: 80.4% of tier writes are never read

Simulated over the real 2.03M-block trace at the live operating point (GPU cap 8,320 /
tier cap 51,200, matching `resident=8320/8320` and `51,239/51,200`). Simulator totals
track the live counters (stores 1.24M sim vs 0.96–1.07M live; loads 619k vs 646–690k).

| rule | stores | loads | write cut | hit change |
|---|---|---|---|---|
| always (current, and vLLM's default) | 1,236,282 | 618,681 | — | — |
| touch ≥ 2 | 440,692 | 765,260 | 64.4% | +23.7% |
| **touch ≥ 3** | **180,453** | **796,599** | **85.4%** | **+28.8%** |
| ORACLE (clairvoyant) | 96,139 | 938,441 | 92.2% | +51.7% |

Live runs write **7.14 TB** per 4,800 requests (baseline) and **8.77 TB** with warming
(+23%) — roughly 30 TB/day, enough to exhaust a 1-DWPD NVMe in weeks. Admission control
is old (Flashield NSDI'19, CacheLib, CacheSack ATC'22, Baleen FAST'24) — **the mechanism
is not our contribution**; that KV-offloading tiers ship without it, and what it is worth
here, is.

## C.4 Three measurement traps (claim C9)

Each produced a wrong answer inside this project before being caught.

1. **The hit-rate trap.** LRU-vs-Belady leaves a **26.9 pp** hit-rate gap at live capacity
   (498,233 hits) — the largest number we measured, and worth ~nothing: a block hit is
   ~1.79 ms, and an SSD hit is *negative* time. Multi-tier papers that headline 70–84%
   hit rates are reporting a sizing property.
2. **The min-of-two-runs trap.** A per-request oracle choosing the better of the live-SSD
   and dead-SSD runs showed **40%** headroom. It is a mirage: per-request SD is
   **15,183 ms — 7× the mean** — so `min()` over two runs manufactures a gain from noise.
   Feature R² ≈ 0 (reuse 0.0010, output tokens 0.0000, index 0.0122); only **11%** of
   repeated prefixes keep a consistent sign; no trend across prompt-length quintiles.
   **Oracle bounds must be computed within a run or from a simulator, never across runs.**
3. **The broken-instrument trap.** Our `q_busy` counter reported the scheduler queue empty
   99.8% of the time; vLLM's native `Waiting:` telemetry showed it **non-empty in 995 of
   1,041 samples (95.6%)**, median depth 4, max 8 — a ~480× discrepancy. It nearly
   produced a retracted paper section, a wasted GPU night, and a false "we measured the
   wrong regime" narrative. **Cross-check every custom instrument against the engine's
   native telemetry.**

## C.5 Where this sits against multi-tier SOTA

Peer set and numbers in `docs/analysis/RL_DIRECTIONS.md` §8. Summary: LMCache reports 3.7–6.8×
lower TTFT (against vLLM with *no* KV reuse); Tutti −78.3% (against GDS-enabled LMCache);
the Bayesian six-tier work 1.4–2.1× (**analytical projections**). Ours is ≈1.35×, and
≈1.0× at steady state.

We are not competitive on the TTFT headline and must not claim to be. The baselines are
also not commensurable: LMCache's gain is largely prefix caching, which is *already inside
our baseline*. We measure a **marginal** lever on an already-optimised system; they measure
whole-system replacements against weaker ones.

**What we can defend:** the inversion (C7), the cache-fill decomposition (C8), the priced
ceilings (C2), mutual exclusivity (C12), the three traps (C9), and *measurement where the
closest predictive work publishes projections*.

## C.6 Open at time of writing

- **Capacity regime** (running 2026-08-18): every lane above was priced with external hit
  rate **23.6–34.0%** (corrected 2026-08-18; the long-quoted 14.5% was a stale comment) — the hierarchy served a minority of traffic. The `cap_none`/`cap_trough`
  pair (GPU KV 16→8 GiB, DRAM 65→8 GiB) tests whether the landscape holds under pressure.
  This is the one substrate caveat a reviewer will attack.
- **LMCache head-to-head** — the right in-family comparison; not yet run.
- **Live validation of `touch>=3`** — simulation only so far.
