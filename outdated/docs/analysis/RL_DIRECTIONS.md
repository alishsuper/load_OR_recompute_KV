# Why RL Did Not Improve TTFT in a Multi-Tier KV Cache

> **v4 note (2026-08-21):** all tier-involving magnitudes below are superseded by the v4
> re-measurement running this weekend (see the meeting brief banner); directions are
> expected to hold. The Llama eviction-ceiling scope note near lane 1 carries the
> provisional live number.

**A measurement report.** 2026-08-19 · vLLM 0.26 · Llama-2-7B (MHA) · TP=2 on 2×RTX 3090
GPU KV 16 GiB → DRAM 65 GiB → SSD 400 GiB · 4,800-request RAG workload, two schedules

*Working notes and the full option analysis are archived separately; this document is the
presentable summary. The positive findings are in `docs/analysis/CONTRIBUTION_OPTIONS.md`.*

---

## 1. The answer in one sentence

> **Every decision a multi-tier KV cache makes is either worth very little, or is already
> captured by a rule you can write in one line — so there is nothing left for a learner to
> learn.**

This is a result about the *problem*, not a failure of the *method*. We did not fail to
train a good agent; we measured that a good agent has nowhere to go.

### The two words this report depends on

| term | meaning | examples |
|---|---|---|
| **lane** | a **decision** the cache must make — a question, not an answer | *"which block do I evict?"*, *"when do I fire a prefetch?"* |
| **policy** | a **rule for answering** one lane | LRU, Belady, PCR's look-ahead, `trough`, **a trained RL agent** |

**RL is a policy, not a lane.** For each lane we asked two questions: how much could *any*
policy win (the oracle ceiling), and how much does a *trivial* policy already collect?

**Important — what this report does NOT say.** It does **not** say these decisions are
unimportant for TTFT. Two of them are worth a great deal:

| policy | lane | TTFT saved (clean engine, 2026-08-20) |
|---|---|---|
| **`trough`** | timing | **+4,159 ms (48.4%, t=19.2)** |
| read-bypass | placement | +1,985 ms (22.9%, t=8.5) |
| both together | — | +1,758 ms — **they do not compose**: warming is tier-mediated, so the two are *alternatives* |

The finding is narrower and more interesting than "policies don't help":

> **In every lane the best policy is either worth very little, or is a rule you can write in
> one line. Smart policies never beat dumb ones.**

---

## 2. How we tested it: price before you build

For each decision we first computed an **oracle bound** — how well a policy could do if it
knew the future perfectly. The oracle is not deployable; it is a *ceiling*. Then we asked:

1. **How big is the ceiling?** If perfect knowledge is worth 0.02 s, no algorithm helps.
2. **How much does a trivial rule already get?** If a one-line rule reaches the ceiling,
   learning has nothing to add.

This costs hours of CPU instead of weeks of GPU, and it is why we can say *why* RL failed
rather than only *that* it did.

---

## 3. The five lanes, and what the best policy in each is worth

| # | The **lane** (a decision) | Ceiling — what the BEST policy could win | What a TRIVIAL policy already wins | Room left for a learner |
|---|---|---|---|---|
| 1 | **Eviction** — which blocks keep a seat in fast memory | **0.27 s** *(measured live on **Qwen/GQA** only — see scope note)* | LRU + best signal → **0.02 s** (7% of the oracle) | **~0 on Qwen; UNMEASURED live on Llama** |
| 2 | **Prefetch selection** — whose blocks to warm | **±0.06 s** — perfect foresight, first-come and **random** all tie | any of them | **0** |
| 3 | **Prefetch timing** — when to warm | **the simple rule IS the ceiling** (see §4) | `trough`, one line | **negative** |
| 4 | **Fetch or recompute** — is a tier hit worth collecting? | **1,769 ms** — per-request oracle, measured 2026-08-27 | our gate: **665 ms (38%)** | **⚠️ 1,105 ms, t=16.0 — the LARGEST of any lane** |

> ⚠️ **READ THE RESIDUALS AS REACHABILITY, NOT HEADROOM (added 2026-08-27 12:10).** Lane 1's
> 704 ms and lane 4's 1,105 ms are both **oracle** residuals and are NOT comparable. What
> separates them is how much of each ceiling a realizable policy has ever reached:
>
> | lane | oracle ceiling | best realizable capture | reads as |
> |---|---|---|---|
> | 1 · eviction | 749 ms (Belady, needs the future) | **6–7%** — KVP's learned recipe +45 ms; LRU+best signal 7% on Qwen | information-limited |
> | 4 · fetch/recompute | 1,769 ms (per-request oracle) | **38%** — one hand-written rule, live signal only | policy-limited |
>
> A trained RL policy and a hand-picked heuristic independently land at the **same 6–7%** on
> lane 1. That convergence is the evidence: the unclaimed 93% is knowledge no online policy
> has, not headroom a better learner could take. **Lane 1 is not an RL opportunity.** Lane 4
> is the only lane where a simple policy already reaches a large fraction, which is what makes
> its residual worth chasing.

> ⚠️ **THIS ROW WAS WRONG AND IS CORRECTED 2026-08-27.** It previously read *"recompute beats
> fetching by 1,618 ms · a constant: don't fetch · room left ~0"*. That verdict closed the lane
> by ASSERTING the optimum is a constant, without measuring a ceiling — the only lane closed
> that way. **Our own claim 3 disproves it**: the congestion gate beats the "never fetch"
> constant by 665 ms. And the per-request oracle — min(keep, bypass) over 4,781 paired indices
> from `belady_rec_v4` / `bypass_v4c` / `gated_v4` — puts the ceiling at **1,769 ms over the
> best constant**, of which our hand-written rule captures **38%**.
>
> **1,105 ms (t=16.0) is left on the table, and no learned policy has ever been tested here.**
> For scale: that residual is LARGER than lane 1's entire Llama eviction ceiling (749 ms), which
> is the measurement we used to close RL. **The RL closure is incomplete in exactly the lane
> where the value is.**
>
> *Caveats, stated because the bound is loose:* the oracle picks per request from two SEPARATE
> runs, so it ignores that choosing differently changes queueing for everyone — the same
> caveat Belady carries and we already accept. The arms are 08-24, inside the post-outage
> window, so absolute values move with the drift re-derivation; the ratio should not.
| 5 | **Store admission** — what to write to the tier | **92.2%** of writes avoidable | `touch>=3` → **85.4%** | **6.8 pp** |

**Lane 1 is where RL was actually pointed.** The agent's action space was "pick the
eviction victim." We later measured that lane's entire prize at 0.27 s, of which the best
real signal recovers 0.02 s — against a ±2–2.5 pp noise floor. The agent was aimed at the
smallest prize on the board.

**Scope note (added 2026-08-20, after a challenge from a labmate via the KVP paper).**
The live windowed-Belady ceiling and the 7% recovery were measured in the **Qwen2.5-7B
(GQA)** era — the writeup's own limitations say "one model family". On **Llama (MHA)** we
have only a membership simulation, re-run today with a Llama-calibrated cost constant
(5.2–6.8 ms/block measured, vs the stale Qwen-era 1.79 ms):

| stage | LRU misses | Belady misses | oracle gap | per-request bound |
|---|---|---|---|---|
| DRAM (8,320 blocks, after GPU 4,096) | 1,856,909 | 1,336,259 | 520,650 blocks | **~570–730 ms** |

So the Llama eviction ceiling is **~2–3× the Qwen one**, and it has **never been tested
live**. Context that keeps it in perspective: if the live recovery rate matched Qwen's 7%,
that is ~40–50 ms — under this machine's 93–114 ms thermal drift; and the whole ceiling is
~6× smaller than what trough already banks (+4,159 ms). But "eviction is dead on Llama" is
an **extrapolation, not a measurement** — a live Belady record/replay pair (~6 h,
`belady_oracle.py` exists) would settle it.

**Lane 2 is a conservation law.** Warming does not remove delay at the average; it moves it
between requests. Choosing *cleverly* whom to warm is worth nothing, because random already
ties perfect foresight.

---

## 4. The decisive experiment: timing (lane 3)

If intelligence pays anywhere, it should be here — *when* to spend spare capacity. We ran
**six** policies with identical warm budgets and identical targets. Only the fire/hold
decision differed.

| policy | what it knows | TTFT saved | t |
|---|---|---|---|
| `qthresh:0` | queue is empty | **−439 ms** | −1.6 |
| `qthresh:1` | ≤1 request in flight | +1,202 ms | 4.5 |
| `blanket` | nothing — always fires | +1,525 ms | 6.7 |
| `clairvoyant` v1 | **the entire future arrival schedule** | +1,762 ms | 7.6 |
| `clairv2` ⁺ | trough's bit **plus** genuine foreknowledge | +2,435 ms | 10.9 |
| **`trough`** ⁺ | **one present-state bit: "have I stopped issuing?"** | **+4,159 ms (48.4%)** | **19.2** |

⁺ = clean-engine numbers (2026-08-20 five-arm set; foresight's marginal value on top of
occupancy: **−1,753 ms, t=−10.3**). The unmarked rows are from the pre-fix engine and are
retained for shape only — every policy's relative order was preserved by the re-run.

**Three findings:**

1. **The one-line rule wins.** `trough` beats every alternative, including the one that
   reads the future, by 1,127 ms.
2. **More information makes it worse.** `clairv2` has *strictly more* information than
   `trough` — same idle signal, plus the schedule. It is 2,366 ms worse, because it fires
   during busy periods where warming steals capacity from live requests. The information is
   accurate; acting on it is harmful.
3. **The obvious implementation fails.** "Fire when the queue is empty" is worth nothing:
   the queue is empty in only **0.2%** of moments, versus **4.8%** for "I have stopped
   issuing." By the time the queue drains, the idle window is over.

**Why this closes RL.** A learner approximates the best achievable policy. Six policies
have been measured and the best is a one-line rule; the fair oracle with more information
is *worse*. There is no demonstrated headroom above the simple rule for a learner to reach.

**Replication:** `trough` was re-tested on a held-out schedule it was never tuned on:
**+1,595 ms, t=11.0, n=4,580.**

---

## 5. Directions we could still try, and why we judge them not worth it

Chance = our estimate that the direction yields a publishable *positive RL* result.

| Direction | Chance | Why we judge it not worth the GPU time |
|---|---|---|
| **Warm budget / lead time (2-D)** | 15% | Genuinely untested — both frozen at 3 and 12. But `trough`'s dominance over five alternatives suggests one bit already suffices |
| **Tail-targeted selection (p95/p99)** | 15% | The p99/mean ratio is **invariant at 7.6–8.7 across all five policies**. Nothing redistributes delay from tail to median — the tail simply tracks the mean |
| **Preemption / recompute-vs-restore** | 20% | Only meaningful under memory pressure our workload does not create |
| **Admission ordering (PEEK-class)** | 5–25% | Needs queue depth to matter; our queue is ~4 deep and the mechanism is already published |
| **Per-block compression / precision** | 25% | The one genuine trade-off left (quality vs capacity) — but weeks of work and needs a quality-evaluation harness we do not have |
| **Online RL on the decision log** | 10% | We have 60k labelled rows and a working trainer. The ceiling it would chase is `trough` — a one-line rule |

**Other metrics, all priced and all closed:**

| Metric | What we measured | Chance |
|---|---|---|
| NVMe write endurance | 7.14 TB written per run, **80.4% never read** — but `touch>=3` captures 85.4% of a 92.2% oracle | 20–25% |
| Tail latency | p99/mean invariant across five policies | 15% |
| Capacity efficiency | LRU-vs-Belady hit gap is **26.9 pp** — worth ~0.19 s, and an SSD hit is *negative* time | 10% |
| PCIe / interconnect | Link **idle 66%** of the time, mean **4.6%** of a Gen4 ×16 | 5% |
| Energy per request | 1,087–1,159 J/req; the sign flips between schedules | 5% |

**A calibration note we owe the reader:** every one of these estimates was revised *down*
once measured — write endurance 60% → 20–25%, PCIe 40% → 5%, tail latency 30% → 15%, and a
proposed fetch-vs-recompute arbitrator that looked like 40% headroom turned out to be pure
measurement noise. Treat the remaining percentages as upper bounds.

---

## 6. Three measurement traps we hit (and how we caught them)

Each produced a confident wrong answer inside this project before being detected. They are
the reason we trust the numbers above.

| Trap | What happened | The rule it produced |
|---|---|---|
| **Hit-rate trap** | A **26.9 pp** hit-rate gap — our largest measured number — is worth almost nothing, because a block hit saves ~1.79 ms and an SSD hit is *negative* time | Cache metrics do not predict latency; never headline hit rate |
| **Min-of-two-runs trap** | An "oracle" formed by taking the better of two runs showed **40%** headroom. Per-request SD is **15,183 ms — 7× the mean**, so `min()` manufactures a gain from noise | Compute oracle bounds **within** a run or in a simulator, never across runs |
| **Broken-instrument trap** | Our queue counter reported the scheduler queue empty 99.8% of the time; vLLM's own telemetry showed it non-empty in **95.6%** of samples — a ~480× error that nearly produced a false "we measured the wrong regime" conclusion | Cross-check every custom instrument against the engine's native telemetry |

---

## 7. What we found instead

The same experiments that closed RL produced three positive results, detailed in
`docs/analysis/CONTRIBUTION_OPTIONS.md`:

- **Recomputing beats fetching** from the SSD tier: **+1,985 ms (22.9%, t=8.5)** on the
  clean engine, verified with `loads=0` — *on an unwarmed tier*. (An earlier "42.4%
  combined system" figure is withdrawn: on the clean engine the two rules do not compose —
  warming's benefit is tier-mediated, so they are alternatives.)
- **A present-state idle signal beats foreknowledge** — the inversion in §4, which is also
  the cleanest explanation of why RL had no room.
- **Warming benefit concentrates in the cache-fill phase** — 65/35 split on the clean
  engine (the earlier "89–97%, zero at steady state" was an engine-defect artifact, caught
  by our own audit; steady state is +2,904 ms, t=13.6).

**The honest summary for this project:** RL was a reasonable hypothesis, aimed at the one
lane we had not yet priced. Pricing it — and the four lanes beside it — is what produced
both the negative result and the positive ones.


## 2026-08-28 — Lane 4 learnability, offline (advisor asked for RL/ML on the gate)

`tools/gate_learnability.py`: out-of-fold policy on pre-decision features vs the hindsight oracle.
Same-state triple (v9 / bypass_v9 / gated_g9): ceiling 1,944 ms; **learned policy 1,147 ms (59%)**;
fixed gate 497 ms (26%). Congestion features alone 51%, hit features alone 18%. Other pairs 41–51%;
the slow-state pair 19%. Offline and optimistic (arms' queues diverge; decisions interact) — the
online same-session pair is the test. Order: adaptive rule → contextual bandit → RL only if
sequencing headroom remains. Ledger 2026-08-28 16:50.

Plan and pre-registration for the learned controller (primary lane from 08-28): `docs/notes/learned_gate_plan.md`.
