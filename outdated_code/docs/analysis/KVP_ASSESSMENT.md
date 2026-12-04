# KVP and multi-tier KV caching — tested, with evidence

*Status 2026-08-24 07:20. Complete — the live Llama ceiling landed (matched v4.1 pair,
Era 8): **+749 ms ± 208, t=3.6**, inside the simulation's 570–730 ms band. Applying the §5
pre-registered arithmetic: net ≈ 0.06 × 749 ≈ **+45 ms, below the +100 ms bar → no live
learned-eviction arm is earned. RL/KVP is closed on both models by measurement.***

**Question from the lab:** KVP ("Learning to Evict from Key-Value Cache", Moschella,
Manduchi, Sener — Apple, ICML 2026, arXiv:2602.10238) shows RL works for KV-cache
eviction. Why not use it for our GPU → DRAM → SSD tiering?

**Answer in one paragraph.** KVP solves a different problem (lossy, per-head token deletion
inside one sequence, on the GPU) whose reward is output quality — a real gradient. Our
problem is lossless block placement across tiers whose only signal is latency, and the
*maximum* any eviction policy can win there is bounded by a clairvoyant oracle. We ported
KVP's learning recipe (Plackett–Luce ranking, Gumbel-sort sampling, REINFORCE with an RLOO
baseline) to our block-level problem and ran it on both Qwen and Llama: imitation of the
oracle captures 20–30% of the oracle's miss reduction, RL adds nothing over imitation on
either model, and the priced result is ~+20 ms on Qwen against a +100 ms bar. On the
healthy substrate the policy landscape is flat: trough, clairvoyant and no-policy warming
are statistically indistinguishable. There is nothing for a learner to climb.

---

## 1. What KVP actually is (read at source)

| | KVP | this project |
|---|---|---|
| decision | rank **tokens** within one sequence's KV cache, delete the lowest-ranked to meet a GPU memory budget | place **blocks** (16 tokens) across GPU / DRAM / SSD; evicted blocks move down a tier |
| lossy? | **yes** — a dropped token is gone; the model's output changes | **no** — output is bit-identical whatever the policy does; the cost is latency |
| agents | 112 (28 layers × 4 KV heads), per-head, query-independent (key, value, position) | one policy over block features (recency, touch count, position, …) |
| reward | oracle-normalised AUC of task accuracy over all cache budgets (RULER-128K, OASST2) | latency: misses × cost + load ops × cost, priced in ms |
| training | entirely offline on pre-computed generation traces; 8 GPUs | offline on block traces derived from the workload; CPU |
| tiers | GPU only | GPU + DRAM + SSD |
| cross-request reuse | none (one sequence) | the whole point (prefix sharing across requests) |

**KVP's own text names our setting as its future work** (both quotes verified at source):

> Related Work: *"the learned ranking it produces provides a principled, data-driven signal
> for such hierarchical management: the lowest-ranked entries are natural candidates for
> being moved to slower memory, representing a powerful synergy between our approaches."*

> Future Work: *"A powerful extension would be to explore joint, end-to-end optimization of
> all policies, which could capture these complex dynamics at the cost of requiring online
> training."*

So the question "can KVP's ranking drive hierarchical placement?" is one KVP asks and does
not answer. We answered it by measurement.

**Why "miss" is not the same event.** In KVP, evicting a token that is later attended to
degrades the answer — a quality gradient the agent can learn from, and one that gets
steeper as the budget shrinks. In lossless tiering, evicting a block that is later needed
costs a reload (DRAM) or a recompute (SSD or gone); the request is delayed, not damaged.
The signal is latency only, and its total size is bounded by how much a perfect oracle
could save. That bound is measurable, and we measured it.

## 2. What we ported from KVP

Reimplemented (Apple sample-code licence; not copied), in `rl_agent.py`, `tools/rl_env2.py`,
`tools/stage3_train.py`, `tools/rl_train2.py`:

| KVP mechanism | our port |
|---|---|
| Plackett–Luce distribution over rankings | PL log-likelihood via cumsum-masked logits (`rl_train2.py`, `test_rl_train2.py: test_matches_the_hand_formula`) |
| Gumbel-sort one-shot sampling of a permutation | Gumbel noise on scores → argsort (`rl_train2.py`) |
| REINFORCE with RLOO (leave-one-out) baseline, no value net | `(batch_sum − r)/(N−1)` per episode (`rl_train2.py`) |
| oracle-normalised reward | reward priced against the LRU→Belady miss gap; capture = fraction of the oracle's miss reduction achieved |
| warm start | imitation (DAgger) of the clairvoyant ranker, then RLOO (`stage3_train.py` → `rl_train2.py`) |

The environment (`BatchedCacheEnv`) replays the workload's block trace through a GPU
prefix cache and a bounded DRAM/SSD tier at the live geometry (Qwen: 1755/5336/10672
blocks; Llama: 4096/8320/51200 — the deployed config). It was validated against the live
engine (exit test sign-correct; per-op cost within 4.8 ms).

## 3. The ceiling: what any eviction policy could win at most

Belady (clairvoyant, evict the block whose next use is farthest) is optimal for misses. We
measured it two ways.

| model | method | LRU → Belady headroom | source |
|---|---|---|---|
| Qwen2.5-7B (GQA) | **live** record/replay, windowed Belady | **≤ 270 ms / request**; best practical signal recovers **~20 ms (7%)** | Era 0, `docs/paper/WRITEUP.md` |
| Qwen2.5-7B | offline sim, hiloc1200 | 268 ms / request | WRITEUP §8 |
| Llama-2-7B (MHA) | offline membership sim, Llama cost constant (5.2–6.8 ms/block) | **570–730 ms / request** (DRAM stage) | `RL_DIRECTIONS.md` scope note |
| Llama-2-7B | live record/replay, sick substrate (cross-substrate pair, gate FAIL) | +2,737 ms — **provisional, discounted** | ledger 08-21 |
| Llama-2-7B | **live, clean substrate (v4.1, Era 8, matched pair)** | **+749 ms ± 208 (t=3.6), gate-passed** — the final number | ledger 08-24 07:16 |

Everything a learned eviction policy can earn lives inside that headroom. On Qwen it is
a quarter of a second per request; ~7% of it was practically recoverable live.

## 4. The agent: what KVP's recipe actually recovers

### Qwen2.5-7B (Era 0, trace hiloc1200, ceiling 268 ms)

| stage | capture of the oracle gap | priced win (ms, net of rank tax and load fragmentation) |
|---|---|---|
| imitation of Belady (DAgger) | +29.5% | **+3.6 ms** |
| **RLOO (KVP recipe)** | — | **+19.5 ms** best, then plateau |
| + chunk actions | contiguity worth ~31 ms of 268; chunk-PCR ≡ block-PCR | small, real |
| + semantic features (doc identity) | kill-test passes (ρ≈0.5) but ΔR²=+0.013 | −2.5 ms (no gain) |
| **bar for a live arm** | | **+100 ms** — never reached |

RL did 5× better than imitation because the reward sees the miss-vs-fragmentation trade
imitation cannot — and then plateaued. Temperature and variance fixes were each verified
not to be the wall (WRITEUP §8): the information available to a per-block scorer is
largely exhausted by recency and position.

### Llama-2-7B (2026-08-22, trace hiloc4800L — pure tokenisation, substrate-independent)

```
stage 3  imitation, 3 seeds:   capture +24.3% / +19.7% / +19.5%  → mean +21.1% ± 2.7
stage 4  RLOO, 12 rounds:      warm start +51.8 ms → best +52.2 ms at round 0
                                rounds 1–11: +51.6 … +51.9 ms (flat); rollouts +12 … +20 ms
```
(ms here are in Qwen's cost units — only the *shape* is the result: RL adds nothing over
imitation on Llama either.) Artifacts: `models/llama_stage3/s*_result.json`,
`models/llama_stage4/`, `logs/rl_llama/pipeline.log`.

## 5. Pre-registered pricing for the Llama verdict

Written before the live ceiling is known (08-22 18:57, ledger):

- gross recovery ≈ **0.21 × live ceiling** (the measured capture);
- on Qwen only ~27% of gross survived the live rank tax (36 ms) and load fragmentation
  (72 ms gross → 19.5 ms net); so **net ≈ 0.06 × live ceiling**;
- with the simulated ceiling of 570–730 ms: **net ≈ 35–45 ms** → below the +100 ms bar →
  no live arm;
- **MEASURED (08-24): live ceiling +749 ms → net ≈ +45 ms — below the bar. Verdict: no
  live arm; the recipe cannot pay on Llama either.**
- a live ceiling **≳ 1.7 s** would clear the bar and earn a live learned-eviction arm on
  Llama (~3 h GPU). We will run it if that happens.

Whatever the ceiling turns out to be, the verdict is the arithmetic above applied to it.

## 6. Why the landscape is flat on the healthy substrate (independent evidence)

Substrate v4 (synchronous lookup + store backpressure; 0 stalls, hit rate 40.6%) removed
the artifacts that earlier made policies look different. On it, over 4,800 paired requests
per arm:

| warming policy (Llama, saturation) | vs no-warming | t |
|---|---|---|
| one-bit occupancy gate (trough) | −863 ms (stoch_a), −364 ms (shift); pooled **−607 ± 156** | −3.9 |
| occupancy + clairvoyant foresight (clairv2) | +202 ± 200 | 1.0 |

Perfect foresight and a one-bit heuristic are indistinguishable from each other and from
doing nothing — and both slightly negative. A learner trained here would learn "don't
warm", which is the baseline. The same conservation law (a warm steals a slot 1:1 from live
traffic at saturation) caps what any prefetch policy, learned or not, can do at this
operating point. The low-load pair (Sun 08-23) tests whether slack changes that.

## 7. What *does* move TTFT (so the lab knows where the headroom went)

| lever | TTFT effect (Llama, clean substrate) | kind |
|---|---|---|
| fetch-vs-recompute gate on the SSD tier (claim 1) | **−35.4% mean, p95 41→11 s, t=21** | data-path decision |
| lookup protocol: synchronous + bounded (claim A) | +24% throughput, 23→40.6% hits; TTFT at fixed load measured Sun 01:40 | data-path design |
| learned eviction (KVP recipe) | ≤ +20 ms (Qwen); Llama pending, pre-registered ≈ 0.06 × ceiling | policy |
| warming, any policy | −607 ms at saturation | policy |

The headroom is in the data path, not the policy. That is the paper's thesis and the
reason the RL direction — KVP's or ours — is closed for this setting.

## 8. What would reopen it (honest falsifiers)

1. The live Llama ceiling ≳ 1.7 s (see §5).
2. A regime with far more DRAM pressure than ours (e.g. DRAM ≪ working set) where the
   oracle gap is seconds, not hundreds of ms — not our hardware's operating point.
3. Online, end-to-end training with a latency reward (KVP's own "future work") — which
   would have to beat the oracle-bounded numbers above, and cannot exceed the ceiling.

## 9. Reproduce

```bash
# block trace (pure tokenisation; Llama tokenizer)
.venv/bin/python tools/derive_trace.py hiloc4800L
# imitation → RLOO at the Llama geometry (CPU)
export PYTHONPATH=.:tools RLKV_ENV_GPU_BLOCKS=4096 RLKV_ENV_DRAM_BLOCKS=8320 RLKV_ENV_TIER_BLOCKS=51200
.venv/bin/python tools/stage3_train.py --trace data/traces/derived/hiloc4800L.jsonl --out models/llama_stage3 --seeds 0 1 2
.venv/bin/python tools/rl_train2.py   --trace data/traces/derived/hiloc4800L.jsonl --init models/llama_stage3/s0.json --rounds 12 --out models/llama_stage4
# live ceiling (record pass, then Belady replay)   — see scripts/belady_v4_pair.sh
```
Tests: `tests/test_rl_env2.py`, `tests/test_rl_train2.py`, `tests/test_belady_oracle.py`
(`scripts/run_tests.sh`).

## References inside this repo
`docs/analysis/RL_DIRECTIONS.md` (every RL lane tried, with numbers) ·
`docs/paper/WRITEUP.md` §§1–8 (Qwen era in full) · `docs/meetings/professor_message.md`
("0.02 s of 0.27 s") · `docs/notes/experiment_ledger.md` (chronology) ·
`docs/paper/rl-kv-cache-tiering-spec.md` §3 (KVP read at source).
