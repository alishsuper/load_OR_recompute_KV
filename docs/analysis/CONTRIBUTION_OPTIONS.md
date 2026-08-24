# Beyond a Measurement Paper: What Could We Actually *Improve*?

> **SUPERSEDED FRAMING — final claims as of 2026-08-24** (see `meetings/meeting_2026-08-31.md`,
> the authoritative doc): the paper leads with **claim 1, the byte-rate rule** (fetch-vs-
> recompute per tier; crossover measured live: SSD bypass −35% TTFT on MHA vs +31% on GQA)
> and **claim 2, policy value downstream of the fetch asymmetry** (warming flips sign at
> the same crossover: −863 ms MHA / +56 ms GQA). Idle-gated warming as an improvement claim
> is DEAD (its 48.4% was a sick-substrate artifact; on v4.1 it is negative at saturation
> and ~0 with slack). RL/KVP closure moved out of the paper to the lab deliverable
> `KVP_ASSESSMENT.md` (user decision 08-24). The options analysis below is kept as history
> of how the claims evolved; where it contradicts the brief, the brief wins.

**Written 2026-08-18** in response to: *a measurement paper is not acceptable — find a
metric of a multi-tier KV cache we can improve, novelly, with or without RL.*

Everything here is derived from measurements already banked. Nothing assumes RL.

> **⚠ 2026-08-21 v4: every TIER-INVOLVING magnitude here is superseded** — the true
> root cause (chronically saturated async lookups, ~29 forced timeouts/request in every
> arm; unbounded store queue) means **claim 1 is the most exposed**: part of the bypass
> win was the broken lookup machine. bypass_v4 re-tests it Sun AM. *(older banner below)*

> **⚠ 2026-08-21: every warm-arm magnitude in this document is under re-measurement**
> (600s-stall traversal contamination, root-caused and fixed as substrate v3.1; clean
> five-arm numbers land Sat ~17:00 — see the meeting brief banner for the mechanism).
> Directions expected to hold; do not quote magnitudes until the v3 refresh.

> **This document is a layered working record — it keeps its own corrections and
> retractions on purpose. For the current authoritative numbers, read
> `docs/meetings/meeting_2026-08-31.md` first; where they conflict, the brief wins.**

## Novelty verdict — after reading the closest works at source

*Updated 2026-08-19: PCR corrected to a three-tier peer; every tier claim source-checked in §9.4.*

| work | tiers | models | metric | compares fetch vs **recompute**? |
|---|---|---|---|---|
| **PCR** (2603.23049) — **nearest neighbour** | GPU+DRAM+**SSD** | RAG workloads on vLLM | TTFT | **NO** — it prefetches SSD→DRAM by queue look-ahead, and never asks whether fetching pays |
| **Meng, Lee & Zhang** (2601.19910) | GPU+DRAM | LLaMA-3.1-70B, Qwen3-235B — **GQA only** | TTFT | **NO** |
| **HotCarbon 2026** (Mao & Zhou) | GPU+DRAM | Llama-3.1-8B — **GQA** | **energy** | No — assumes offloading *avoids* a "recomputation tax" |
| **Tutti** (2605.03375) | GPU+SSD (bypasses DRAM) | long-context | TTFT | No — its goal is making fetch *fast* |
| **Backend.AI** engineering blog | offloading generally | — | qualitative | States the crossover exists; **never measures it**; not peer-reviewed |
| **ours** | GPU+DRAM+**SSD** | Llama-2-7B — **MHA** (~9× bytes/token) | TTFT | **YES — controlled, `loads=0` verified, +1,618 ms (t=7.9)** |

**Meng et al. give us the framing rather than pre-empting us.** They define `kappa_crit`
(the cached-to-prefill token ratio at which execution becomes memory-bound), show real
workloads exceed it by **100× (conversations) to 5000× (document queries)**, and report that
offloaded serving spends **99% of latency on transfers** with GPUs at **28% of rated TDP**
and PCIe overhead reaching **86× prefill compute**. They prove the transfer-bound regime is
ubiquitous — and never ask whether you should transfer at all.

**PCR is the sharpest contrast.** Same three tiers, same engine, same workload class, and it
*does* prefetch — but by queue look-ahead, firing **more when the queue is fuller**. We
measure that firing under load costs **−2,366 ms** (full run) to **−3,077 ms** (clean
region). The two reconcile because PCR spends **I/O bandwidth** moving SSD→DRAM while our
warming spends **GPU compute** — the same resource serving live requests.

**The pitch:** *if transfers dominate latency, should you transfer at all? We measure the
counterfactual nobody ran.* Cite Meng et al. as motivation, not competition.

**Still not novel** (do not claim): that offloading is transfer-bound; that a crossover
exists; learned cache admission (Flashield / CacheSack / Baleen); idle-time tier work
(HyMCache); client-side prefix replay (Keepalive Economics); queue-informed prefetching
(**PCR**).

**RESULTS 2026-08-20 — the clean set (five arms, one fixed engine build).**
Claim 2 **CONFIRMED and strengthened**: trough **+4,159 ms, 48.4%, t=19.2**; foresight's
marginal value **−1,753 ms, t=−10.3**. Claim 1 **CONFIRMED**: bypass **+1,985 ms, 22.9%,
t=8.5**, `loads=0` verified. **The 42.4% "combined" headline is WITHDRAWN**: on the clean
engine R1+R2 measure **+1,758 ms — worse than trough alone by 2,400 ms** (29% of additive).
Same 109 warm fires in both arms; the only variable was tier reads. **Warming's benefit is
tier-mediated** — warmed KV pays off by being read back from DRAM, not via the GPU prefix
cache. R1 and R2 are **alternatives, not complements**: warm through the tier if you can
predict prompts (48.4%); bypass reads if you cannot (22.9%). Claim 1 re-scoped accordingly:
recompute beats fetching **on an unwarmed tier**. Claim 3 weakened (§10.5).

---|---|---|---|---|
| **Meng, Lee & Zhang 2025** (arXiv:2601.19910) — closest | GPU+DRAM | LLaMA-3.1-70B, Qwen3-235B — **GQA only** | TTFT | **NO** |
| **HotCarbon 2026** (Mao & Zhou, ACM SIGENERGY) | GPU+DRAM | Llama-3.1-8B — **GQA** | **energy** | No — assumes offloading *avoids* a "recomputation tax" |
| **Backend.AI** engineering blog | offloading generally | — | qualitative | States the crossover exists; **never measures it**; not peer-reviewed |
| **ours** | GPU+DRAM+**SSD** | Llama-2-7B — **MHA** (~9x bytes/token) | TTFT | **YES — controlled, `loads=0` verified, +1,618 ms (t=7.9)** |

> **Meng et al. give us the framing rather than pre-empting us.** They define `kappa_crit`
> (the cached-to-prefill token ratio where execution becomes memory-bound), show real
> workloads exceed it by **100x (conversations) to 5000x (document queries)**, and report
> that offloaded serving spends **99% of latency on transfers** with GPUs at **28% of rated
> TDP** and PCIe overhead reaching **86x prefill compute**. They prove the transfer-bound
> regime is ubiquitous — and never ask whether you should transfer at all.
>
> **The pitch:** *if transfers dominate latency, should you transfer? We measure the
> counterfactual nobody ran.* Cite Meng et al. as motivation, not as competition.
>
> **Still not novel** (do not claim): that offloading is transfer-bound; that a crossover
> exists; learned cache admission (Flashield/CacheSack/Baleen); idle-time tier work
> (HyMCache); client-side prefix replay (Keepalive Economics).
>
> **RESULTS 2026-08-19 10:30.** R1 is **CONFIRMED** by a controlled arm (`loads=0`
> verified): **+1,618 ms, 19.4%, t=7.9**. R1+R2 combined: **+3,548 ms, 42.4%, t=17.8**
> (79% of additive — they genuinely compose). Claim 2 required **rewording** after
> `qthresh:0`, and was then **strengthened** by `clairv2`. See §0.

---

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

---

## 0. The three novelty claims, stated plainly

Each is one sentence, one number, and one reason nobody else has it. Claims 2 and 3 are
**hardware-independent and bulletproof**; claim 1 is the most striking and the most
attackable.

### Claim 1 — We ran the counterfactual the field assumes away

> **Every multi-tier KV cache assumes fetching from a tier beats recomputing. We tested it
> and it is false: turning SSD-tier reads OFF made TTFT 19.4% BETTER.**

**Clean engine (2026-08-20): +1,985 ms ± 234, 22.9%, t=8.5** (`bypass_fx`; buggy-engine
first measurement was +1,618 ms), `loads=0` verified on the SSD tier with the DRAM tier
still serving. **CONFIRMED by a designed control** — this
replaces the discredited `4a_none_deadssd` artifact, which was a pre-fix run whose read
path was never dead.

**It composes with R2, and each adds value to the other:**

| configuration | mean TTFT | vs baseline | t |
|---|---|---|---|
| baseline | 8.328 s | — | — |
| R1 alone | 6.718 s | +1,618 ms (19.4%) | 7.9 |
| R2 alone | 5.449 s | +2,889 ms (34.7%) | 12.7 |
| **R1 + R2** | **4.822 s** | **+3,548 ms (42.4%)** | **17.8** |

Marginal value of each *given* the other: adding R1 to R2 is **+623 ms ± 139 (t=4.5)**;
adding R2 to R1 is **+1,904 ms ± 58 (t=32.7)**. That is **79% of additive** — they overlap
(both avoid the same fetch cost) but genuinely compose. An earlier partial read suggested
58%/'~45%, nearly all from R2'; the full run corrected it.

**A bonus result, measured:** recompute is *not* paid for in energy. It draws 2x the power
(126 W -> 245 W) but finishes in less than half the wall time, netting **987 vs 1,159 J per
request (14.8% better)**, and 4.0% better on marginal energy with idle subtracted. The real
cost is **GPU capacity** (36% -> 70% of TDP), which a single-tenant benchmark does not
charge us for, and **generality to long context**: prefill attention is O(n^2) while KV
bytes are O(n), so the result must reverse somewhere above our 6,557-token prompts.

*Unclaimed because:* the SSD-tier papers — **Tutti** (2605.03375), **KVDrive**
(2605.18071), **DUAL-BLADE** (2604.26557), **CHEOPS '25** (Ren et al., I/O
characterization only) — all work on making the tier *faster*; none tests whether it pays.
The papers that question tier economics — **Meng et al.** (2601.19910), **HotCarbon 2026**
— have **no SSD tier** and are **GQA-only**. Flash-caching work (Flashield, CacheSack,
Baleen) cannot ask the question: a key-value store has no recompute alternative.

*Mandatory caveat, stated first:* vLLM's stock filesystem offload, **no GPUDirect
Storage**, one rig, one MHA model. Say *"at MHA byte rates on commodity storage paths"* —
never *"SSD tiers don't pay."* **The crossover sweep is what upgrades this from an
observation to a policy.**

### Claim 2 — A present-state idle signal beats foreknowledge  ✅ **CONFIRMED ON A CLEAN ENGINE 2026-08-20**

> **The signal that works is "am I currently not issuing work?" — a present-state
> observable. Adding correct foreknowledge of future arrivals makes TTFT 1,753 ms WORSE.
> And the obvious implementation of the idle signal — "is my queue empty?" — is worth
> nothing, because it fires too late.**

**Verdict, all arms on one engine build with the root-cause fix active (§10.5):**

| arm | rule | vs baseline | t |
|---|---|---|---|
| `qthresh:0` | `inflight == 0` — queue empty | −439 ms | −1.6 |
| `clair` v1 | future schedule (crippled: late-fire only) | +1,762 ms | 7.6 |
| **`clairv2_fx`** | **occupancy + genuine foreknowledge** | **+2,435 ms ± 224** | **10.9** |
| **`trough_fx`** | **`in_pause` — "I have stopped issuing"** | **+4,159 ms ± 216** | **19.2** |
| | **foresight's marginal value on top of occupancy** | **−1,753 ms ± 170** | **−10.3** |

Baseline `none_fx` = 8.590 s. `trough_fx` = 4.432 s (**48.4%** cut).
Conservative floor, charging all 156 of trough's timeouts a full 60 s: **+2,416 ms, t=9.5**.

**The confound quantified — and it ran the other way.** On the buggy engine the penalty
measured −3,077 ms (clean region) / −1,902 ms (all rows). On a clean engine it is
**−1,753 ms**. So roughly **43%** of the originally measured penalty was **engine
degradation**, not policy: `clairv2` provoked 198 store-job assertions to `trough`'s 117,
and each firing triggered a destructive quarantine. Direction and significance survive
comfortably (t=−10.3).

Equally, the confound was **suppressing** trough's own benefit: 34.7% on the buggy engine
→ **48.4%** clean. We had assumed contamination inflates effects; here it did the opposite.

**Why this is still a present-state signal, not foresight.** `pause_until` is set when the
client *begins* a pause — it never looks ahead. `Trough.allow()` reads only the boolean and
never touches `pause_remaining`. `clairv2` by contrast consumes pause durations and future
burst locations. Any deployed client knows when it has stopped issuing (user thinking, tool
call running) without predicting anything.

**Remaining caveats.** (a) `clairv2` is *our* construction — trough's gate ∪ firing during
pre-burst drains — so a critic may argue a better oracle exists (one that uses foresight
only to *prioritise among idle moments*). (b) The "isn't this just idle-time scheduling?"
objection cannot be removed by experiment. (c) No external demonstration yet (§10).

### Claim 3 — The benefit is a transient the field does not report

> **89–97% of all prefetch benefit accrues while the cache is FILLING. At steady state it
> is statistically zero.**

Cold phase **+5,043 ms** (44.0%, t=12.6) vs steady state **+103 ms** (2.4%, **t=0.9**) on
the held-out schedule. Three artifact explanations tested and rejected: load is flat
(workers 4.35–6.00, no trend), warms keep firing late (evenly spread, slightly
back-loaded), targets are not front-loaded.

*Unclaimed because:* every multi-tier paper reports steady-state TTFT; none decomposes
benefit by cache-fill phase. The implication is pointed — **published headline numbers may
themselves be fill-dominated.**

**Refinement from the combined arm (2026-08-19).** The decay is specific to **warming**,
not to the system. R1 (recompute instead of fetching) pays whenever a fetch would have
happened, which is exactly what steady state is full of:

| | cold (idx<2400) | steady (idx>=2400) |
|---|---|---|
| trough alone | +5,043 ms (44.0%) | +659 ms (12.9%) |
| **R1+R2 combined** | **+5,343 ms (46.6%)** | **+1,670 ms (32.5%, t=9.8)** |

So the honest statement is *"prefetching decays, recompute-instead-of-fetch does not"* —
which makes the combined system far more attractive operationally than warming alone.

### How they fit together

**Claim 2 explains why RL was the wrong bet** (not a failure of execution — the lane's
optimum is trivial). **Claims 1 and 3 are what we found instead**, and they are about tier
*economics* rather than policy learning. The story: *we priced every decision, learning had
no room, and the real money turned out to be in whether the tier should serve at all.*


## 1. The asymmetry nobody in this literature has used *(hypothesis under test)*

Every multi-tier KV system — LMCache, Tutti, HyMCache, Mooncake, PCR — inherits an
assumption from classical caching:

> **a miss must be fetched from a slower tier, so a hit is always better than a miss.**

**In KV caching that assumption need not hold.** A miss can be *recomputed* on the GPU, so
recompute competes with fetching. Flash-cache work (Flashield, CacheSack, Baleen) cannot
make this observation — a key-value cache has no "recompute" button. **If it holds, this
is the one genuinely unclaimed conceptual position we have.**

### What the evidence actually is, as of now

| source | status |
|---|---|
| `4a_none_deadssd` vs `4a_none`: +2,163 ms (t=9.7) | **DISCREDITED.** Not a dead-read-path arm — it moved *more* load bytes (4.92 TB vs 4.20 TB). Its real identity: a **pre-fix run** (2026-08-16 05:46) on the old `os.path.exists` lookup with a 60 s guard that avalanched into ~202k forced misses. It recomputed *by accident* and was 2.163 s faster — suggestive, but confounded by two commits (`0e3dce9`, `6c1c57c`) landing between the runs |
| **`readbypass` arm — RUNNING, launched 17:15, due ~23:15** | The deliberate control: `RLKV_TIER_READ_BYPASS=1` forces every tier lookup to MISS so resident blocks are recomputed; stores/evictions/byte traffic untouched; config otherwise byte-identical to banked `4a_none`, same code. Self-verifying via a startup banner and a `read_bypass_suppressed` counter |

**Read the −25.7% below as the number to beat, not a number we hold.** If the controlled
arm reproduces it, R1 is real *and* we learn our own wedge fix costs ~2 s of TTFT. If it
does not, R1 dies and §3's ranking changes with it.

## 2. Three rules we have already priced, each from a bound

| rule | what it does | measured effect | bound it came from |
|---|---|---|---|
| **R1 — recompute-aware read admission** | fetch from a tier only when fetching beats recomputing | **UNPROVEN** — target −25.7%, controlled arm due ~23:15 | the discredited pair (§1); being re-measured |
| **R2 — idle-gated prefetch** (`trough`) | warm only when the engine is idle | **−34.3% TTFT** (fill phase −44%) | dose-response across 5 policies; beats clairvoyance by 1,127 ms |
| **R3 — third-touch store admission** | write to the tier only on a block's 3rd miss | **−85.4% writes and +28.8% hits** | oracle cuts writes 92.2%; simulated on the real 2.03M-block trace |

**R2 is the only one measured on live paired arms** (and replicated on a held-out
schedule: +1,595 ms, t=11.0). R1 is under test tonight. R3 is simulated against a model
whose totals track the live counters (stores 1.24 M sim vs 0.96–1.07 M live).

**If R1 survives tonight and is additive with R2, the combination lands near 3.34 s — a
60% cut.** That is two conditionals, not a result. They may
overlap, so **the combined arm is the single highest-value experiment we have left.**

---

## 3. Candidate contributions, ranked

### #1 — A recompute-aware multi-tier KV cache *(recommended)*

**Claim shape.** *Existing multi-tier KV caches optimise how fast the tier is. We show the
tier's **economics** — when to write, when to read, when to prefetch — and derive three
rules from measured bounds that together cut TTFT ~50–60% while cutting tier writes 85%.*

- **Novel:** the recompute-vs-fetch framing (§1); the composition; the derivation of each
  rule from an oracle bound rather than intuition.
- **Not novel, must cite:** touch-based admission (Flashield NSDI'19, CacheLib,
  CacheSack ATC'22, Baleen FAST'24); idle-time tier work (HyMCache's write buffering
  "when read pressure is low"); client-side prefix replay (Keepalive Economics).
- **Metrics improved:** TTFT; **bytes written per request** (a metric no KV paper reports);
  **bytes moved per second of TTFT saved** (see #4).
- **Experiments needed:** (a) the combined arm R1+R2 — 1 night; (b) R3 implemented live —
  ~½ day of code plus 1 night; (c) a cost-crossover sweep showing *when* fetch beats
  recompute, which is what makes R1 a policy rather than a config flag.
- **Chance of acceptance:** **45–55%** as a systems paper; higher with an LMCache baseline.
- **Biggest risk:** our SSD path is vLLM's stock filesystem offload with **no GPUDirect
  Storage** on 2×RTX 3090. Tutti exists to fix exactly this. A reviewer will say "you
  measured a slow I/O path." **Mitigation:** frame R1 as a *policy* that compares measured
  fetch cost against measured recompute cost — on GDS hardware it will sometimes say
  "fetch," and the policy still holds. Report the crossover, not the verdict.

### #2 — Cache warm-up as a first-class problem

**Claim shape.** *Multi-tier KV papers report steady-state TTFT. We show **89–97% of all
tier benefit accrues while the hierarchy is filling**, propose time-to-useful-cache as a
metric, and optimise fill order.*

- **Novel:** the decomposition is ours and unpublished; the metric does not exist in this
  literature; fill-order scheduling is unstudied.
- **Why it matters operationally:** caches go cold on every deploy, restart, autoscale
  event and traffic shift — exactly when latency SLOs are most visible.
- **Experiments:** fill-order arms (populate by predicted reuse vs arrival order) — 1–2
  nights.
- **Chance:** **35–45%**. **Risk:** a reviewer may answer "steady state is what we serve."
  Strongest as a *section* of #1 rather than a standalone paper.

### #3 — Write endurance for KV tiers

**Claim shape.** *KV offloading writes **7.14 TB per 4,800 requests** (~30 TB/day, enough
to exhaust a 1-DWPD NVMe in weeks) and **80.4% of those writes are never read**. A
third-touch admission rule cuts writes 85.4% **and raises hit rate 28.8%**.*

- **Novel:** the measurement and the domain transfer. **Not the mechanism.**
- **Metrics:** TB written per request; device lifetime.
- **Chance:** **35–45%** standalone; strong as a component of #1.

### #4 — A new efficiency metric: bytes moved per second of TTFT saved

We move **~1.49 GB of tier traffic per request** and the read path *costs* 2.163 s. On the
stock path the denominator is **negative** — we are paying 1.5 GB per request for a
slowdown. No multi-tier paper reports byte cost against latency benefit; all report hit
rate, which we show is worth ~nothing here (a 26.9 pp LRU-vs-Belady gap buys ~0.19 s).

Best used as the *evaluation axis* of #1 rather than a paper of its own — it is the metric
that makes R1 and R3 look like one idea instead of two.

---

## 4. What I would do

0. **[RUNNING] Establish R1 first.** The controlled read-bypass arm, due ~23:15. Until it
   lands, the combined arm has nothing to combine — this replaced the plan below after the
   audit discredited the original evidence.
1. **Then the combined arm (R1+R2).** One night. It converts "two separate effects"
   into a system result, and it is the number the paper lives or dies on. If it lands near
   50–60%, you have a contribution paper rather than a measurement paper.
2. **Implement R3 live** (~½ day: a bounded ghost list in `bounded_fs_tier.py` plus an
   admission check). Then a second arm gives the write-reduction claim on real hardware.
3. **Run the crossover sweep** — vary prefix length and tier latency to find where fetch
   starts beating recompute. This is what upgrades R1 from "we turned the SSD off" to a
   policy with a decision rule, and it directly defuses the no-GDS objection.
4. **Then LMCache**, as the in-family baseline.

**Honest framing for the advisor.** This is not "RL improves TTFT" and not a pure
measurement paper. It is: *we measured what each decision in a multi-tier KV cache is
worth, found the standard assumption (fetch beats recompute) to be false in this domain,
and built a cache whose policies follow the measured economics — cutting TTFT ~50–60% and
tier writes 85% at once.* The measurement work becomes the paper's justification section
rather than its contribution.

**What still must never be claimed:** a head-to-head win over LMCache/Tutti/HyMCache/PCR
until one is actually run; a bare "35%" without the cache-fill decomposition; and "SSD
tiers don't pay" as a general statement rather than one about the stock path.

---

## 9. Comparison against state of the art — status and plan

**First, a distinction that governs what we actually owe.** *Novelty* (nobody measured
this) and *superiority* (our system is faster) are different obligations:

- **Claims 2 and 3 are mechanism findings.** "Foresight hurts when speculation contends
  with serving" and "prefetch benefit is a cache-fill transient" are statements about the
  decision problem. They apply to LMCache, Tutti and HyMCache as much as to us, and they do
  **not** require beating any of them. A reviewer asks *is it true and is it new*, not *is
  it faster*.
- **Claim 1 does invite a head-to-head.** "Recomputing beats fetching from the SSD tier"
  is a statement about tier economics, and the obvious rebuttal is *"Tutti made SSD fetch
  fast — try it there."*

### 9.1 The peer set — and which are actually multi-tier

**CORRECTED 2026-08-19.** An earlier version of this table listed PCR as "DRAM-only,
two-tier", taken from a stale note in `docs/paper/WRITEUP.md`. **That was wrong.** PCR manages KV
chunks across **GPU HBM + CPU DRAM + SSD**, is built on **vLLM**, and targets **RAG
serving** — our exact setting. It is a true three-tier peer, and it is the one we have
already run.

| system | GPU | DRAM | SSD | true GPU/DRAM/SSD peer? |
|---|---|---|---|---|
| **ours** | Y | Y | Y | — |
| **PCR** (2603.23049) | Y | Y | **Y** | **YES — and ALREADY COMPARED** |
| **LMCache** | Y | Y | Y | **YES — runnable, installing** |
| **Mooncake** | Y | Y | Y | yes, but needs a cluster |
| **Bayesian multi-tier** (2604.26968) | Y | Y | Y | yes, but its numbers are projections |
| Tutti (2605.03375) | Y | **bypassed** | Y | partly — two-tier HBM<->SSD by design; **does NOT need GDS** (removing CPU-centric GDS I/O is its contribution). Reports **-78.3% TTFT vs GDS-LMCache**, **-69.1% vs DRAM** |
| HyMCache (2607.18141) | Y | Y (CXL) | Y | partly (CXL hardware) |
| Meng et al. (2601.19910) | Y | Y | **NO** | no — two-tier |
| PEEK (2607.02525) | Y | — | **NO** | no — single-tier |

### 9.1a PCR is the nearest neighbour, and we have measured it

**PCR — "A Prefetch-Enhanced Cache Reuse System for Low-Latency RAG Serving".** Its three
techniques:

1. a prefix-tree cache with a **look-ahead LRU** policy that uses **pending requests in the
   scheduler queue** to improve hit ratio;
2. **layer-wise overlapping** — pipelining KV load against GPU compute across CUDA streams;
3. **queue-based prefetching** — proactively loading KV from **SSD into DRAM** before it is
   needed.

Reported: **~15% average TTFT reduction** vs state of the art, and **up to 2.47x** vs
existing KV-cache reuse methods.

**What we already measured about it:**

- **Reproduced its headline**: 1.87x over native vLLM at ~100% cache ratio.
- **Ablated its replacement policy**: **LRU ≡ PCR** — 44 ms apart, hit rate 84.8% both. Its
  own paper never ablates eviction.
- **Tested its queue signal directly**: given a queue of depth K drawn from the *real future*
  arrival order, PCR's look-ahead captured **essentially none** of the available headroom.
- **Priced its chunk mechanism**: contiguity is worth ~31 ms of a 268 ms ceiling;
  chunk-PCR ≡ block-PCR.

**The relationship to claim 2 — a contrast, not a collision.** PCR uses the queue to decide
**WHAT** to prefetch (look ahead at pending requests and fetch what they need), and it
prefetches **more when the queue is fuller** — its own text notes that at higher request
rates "more requests accumulate in the queue, creating more opportunities for prefetching."
**Our finding is the opposite on timing:** firing while the system is busy costs
**-2,366 ms** (full run) to **-3,077 ms** (clean region). Two things reconcile them:

- **Different resources.** PCR's prefetch is an SSD→DRAM *data movement*, which spends I/O
  bandwidth. Our warming issues a real prefill, which spends **GPU compute** — the same
  resource serving live requests. Contention is central for us and largely absent for PCR.
- **Different decisions.** PCR studies *selection* under queue contents; we study *timing*
  under occupancy. Nobody has compared occupancy-gating against arrival foresight.

**This is the citation that must be handled most carefully in the paper.** It is the closest
work in tiers, engine, workload and mechanism. Framed correctly it *strengthens* us — PCR
prefetches harder under load, and we measure that doing so is where the cost is.

### 9.2 What we can and cannot say today

- **Can say:** we reproduced and ablated a published multi-tier system (PCR) and found its
  eviction policy statistically indistinguishable from LRU. That is real in-family
  engagement, and more than a position paper offers. **PCR is a genuine GPU/DRAM/SSD peer
  on vLLM for RAG serving**, so this is in-family engagement with three-tier state of the
  art — though a reproduction plus ablation is not the same as a full head-to-head under a
  single harness.
- **Cannot say:** that we beat LMCache, Tutti, HyMCache or Mooncake. **No head-to-head has
  been run.** Any such claim would be caught immediately.
- **Should say:** the mechanism claims (2, 3) are orthogonal to those systems and would
  apply *inside* them — which is a complementary framing, not a competitive one.

### 9.3 Plan

| priority | action | cost | why |
|---|---|---|---|
| 1 | **LMCache head-to-head** — same workload, same rig, same schedule | ~1 day setup + ~12 h GPU (2 arms) | The comparison the field recognises. Lifts honest acceptance odds from 40-50% to **50-60%** |
| 2 | **Crossover sweep for claim 1** — vary prefix length and effective tier bandwidth to find where fetch starts beating recompute | ~6 h | Converts claim 1 from "our SSD was slow" into a decision boundary, and pre-empts the Tutti rebuttal *without* needing Tutti |
| 3 | PEEK, in an isolated vLLM 0.19.1 venv | ~2 days | Adjacent, single-tier, and it does **no prefetching at all** — only worth it if a reviewer demands it |
| — | Tutti | — | Blocker is code availability, **not** hardware — it does not need GDS |
| — | HyMCache / Mooncake | — | Not feasible: CXL hardware / multi-node cluster |

**Note on parallelism:** none of this can run alongside current work — there is one GPU
pair and it is occupied until ~19:00 today. LMCache setup is CPU-only, so *installation*
can proceed in parallel; only its arms need the GPU.

### 9.4 Verification log — every tier claim checked at source (2026-08-19)

Two of my own claims were wrong and are corrected here. `docs/paper/WRITEUP.md`'s note also
contradicted the memory file; the memory file was right.

| system | claim checked | verdict |
|---|---|---|
| **PCR** | "DRAM-only, two-tier" | **WRONG — corrected.** Manages KV chunks across **GPU HBM + CPU DRAM + SSD** on vLLM for RAG. A true three-tier peer. (`docs/paper/WRITEUP.md` said DRAM-only; memory note `related-work-four-papers` correctly said "the only one sharing our RAG workload AND our three tiers") |
| **Tutti** | "likely needs GDS hardware we lack" | **WRONG — corrected.** Tutti explicitly does *not* require GDS; eliminating CPU-centric GDS I/O is one of its contributions. It is **two-tier HBM<->SSD, bypassing CPU DRAM** |
| **PEEK** | "GPU-only, no tiers" | **CONFIRMED.** Full text: manages GPU memory only, no DRAM/SSD tier, **no prefetching at all**, and no consideration of engine idleness for background work |
| **Meng et al.** | "GPU+DRAM, no SSD" | **CONFIRMED** — "CPU DRAM only (no SSD evaluation in experiments)"; models are GQA only |
| **HotCarbon** | "GPU+DRAM, energy, GQA" | **CONFIRMED** — HBM->host DRAM over PCIe; metric is marginal GPU energy/token; Llama-3.1-8B (GQA) |
| **Bayesian multi-tier** | "6 tiers, projections" | **CONFIRMED** — GPU HBM / DRAM / CXL / NVMe+GDS / RDMA / parallel FS; end-to-end numbers are analytical projections |
| **HyMCache** | "CXL DRAM + SSD" | **CONFIRMED** (full text read 2026-08-14): CXL memory-rack prototype, device DRAM staging + SSD behind CXL |
| **LMCache** | "DRAM + local SSD + remote" | **CONFIRMED** from its repo: CPU RAM, local storage, remote backends (Redis/Mooncake/S3/NIXL/GDS) |
| **Mooncake** | "disaggregated CPU/DRAM/SSD" | **CONFIRMED** — disaggregated KVCache pool over underutilised CPU, DRAM and SSD |

**Standing rule:** no tier claim about a peer goes into the paper without a source check
logged here. Two of nine were wrong on first pass.

### 9.5 Is it fair to compare only against multi-tier systems?

**Partly, and the omission is a real weakness we should name before a reviewer does.**

**The case for restricting to multi-tier.** Multi-tier systems exist to serve working sets
that do not fit in GPU memory. Ours is one: ~1,890 unique prefixes x ~3.2 GB of KV state
each is on the order of **6 TB**, against a 16 GiB GPU KV pool. A GPU-only scheduler cannot
address that problem at all — it can only reorder what already fits.

**The case against, and it is sharp.** Our headline is a **TTFT** number, and TTFT invites
comparison with *any* technique that improves TTFT, tiered or not. **PEEK reports up to
7.9x on the same engine** while managing GPU memory alone. A reviewer will ask the obvious
question: *why not just use PEEK?* We currently have no answer beyond "different problem",
and that answer is weaker because of our own findings:

- the tiers serve only **23.6-34.0%** of traffic (§2.1), and
- the SSD tier's reads are **net-negative** (+1,618 ms to bypass them).

Taken together those say: on this workload, GPU + DRAM is doing the useful work and the SSD
tier is carrying cost. Someone can reasonably conclude *"your workload did not need three
tiers — use a better GPU-cache scheduler."*

**The honest position to take in the paper:**

1. **State the comparison set as a capability class**, not a category label: *systems that
   manage KV beyond GPU capacity*. That legitimately includes PCR, LMCache, Tutti,
   HyMCache, Mooncake and excludes PEEK — on grounds of problem, not convenience.
2. **Engage PEEK explicitly anyway.** It is GPU-only and does **no prefetching at all**
   (verified 2026-08-19), so it is orthogonal rather than competing — but its 7.9x must be
   acknowledged and positioned, not omitted.
3. **Own the uncomfortable implication.** Our own data suggests the SSD tier does not earn
   its place at MHA byte rates on a commodity path. That is a finding, not an embarrassment
   — but it must be stated by us, not discovered by a reviewer, and it argues that the
   defensible architecture here is **GPU + DRAM**, with SSD justified only when capacity
   forces it.
4. **Claims 2 and 3 do not depend on any of this.** They are statements about the
   prefetch decision and would apply inside PCR, LMCache or HyMCache equally.

### 9.6 Compare against SOTA, or improve it? — **improve it**

Two framings were considered for engaging LMCache:

| framing | claim | verdict |
|---|---|---|
| **A — head-to-head** | "our system beats LMCache" | **reject** |
| **B — composition** | "our rule improves LMCache" | **adopt** |

**Why not A.** The baselines are incommensurable: LMCache reports 3.7–6.8x against vLLM
with **no KV reuse at all**, while our 42.4% is against our own already-tiered baseline.
Beyond that, LMCache is a production system with engineering we have not done (layer-wise
pipelining, GDS backends, hardening). A research prototype racing it on absolute TTFT is a
race we do not need to enter — and losing it would damage claims 2 and 3, which do not
depend on the outcome at all.

**Why B is stronger.** *"Our rule improves the state of the art"* beats *"our system beats
it"* both scientifically and strategically: it demonstrates the finding generalises beyond
our stack, which is exactly the objection claim 2 is most exposed to, and it is the standard
positioning for a mechanism paper.

**And it is unusually cheap here.** Our warming is **client-side** — a duplicate request
with `max_tokens=1` fired when idle, over the stock OpenAI API. It needs **zero
modification to LMCache**. The composition test is just pointing `bench_client` at an
LMCache-backed server with the warming policy on or off.

**Three-arm design — answers both questions for the price of one:**

| arm | configuration | answers |
|---|---|---|
| 1 | vLLM alone (in `.venv_lmcache`) | version-controlled baseline |
| 2 | vLLM + LMCache | **LMCache's real gain on our workload** — the comparison, free |
| 3 | vLLM + LMCache + idle-gated warming | **does our rule improve SOTA?** |

(2 vs 1) is LMCache's contribution; **(3 vs 2) is our rule's marginal value on top of the
state of the art**; and both can be set against our own numbers without ever claiming a win.

**The honest risk.** LMCache's own prefetching may already fill the cache, leaving little
for warming to add — and claim 3 says our benefit lives in the **fill phase**, which
LMCache may shorten. If arm 3 shows nothing, that is a real limit on claim 2's generality.
It would still be a publishable boundary condition, and far better learned now than after
submission.

**Cost:** ~12 h of GPU for three arms, plus the setup already begun (`.venv_lmcache`,
lmcache 0.5.3 + vLLM installed 2026-08-19). **Fairness caveat that must be disclosed:**
`nvcc` is absent on this machine, so LMCache runs without its compiled CUDA extension
(`c_ops`), on the torch baseline for all ops. That handicaps LMCache, and no result obtained
under it may be presented as beating LMCache.

---

## 10. How strong is each claim — for publication?

**The distinction that governs this section.** *Internal evidence* = we measured it on our
system. *External demonstration* = we showed it makes a **multi-tier system other than ours**
better. Reviewers of a systems paper ask for the second. **Today we have the first for all
three claims and the second for none.** That is the single biggest gap between what we have
and a publishable contribution.

### 10.1 Scorecard

| | **Claim 1** — recompute beats fetching | **Claim 2** — occupancy beats foresight ✅ | **Claim 3** — benefit is a fill transient |
|---|---|---|---|
| **internal evidence** | +1,618 ms, t=7.9, `loads=0` verified | strongest we have: 4 independent measurements, 2 schedules | 89–97%, 2 schedules, 3 artifacts ruled out |
| **replicated on held-out schedule?** | **no** (attempt confounded, re-run pending) | **yes** (+1,595 ms, t=11.0) | **yes** |
| **external comparison run?** | **no** | **no** | **not applicable** — it is a property of the phenomenon, not of a system |
| **shown to improve someone else's system?** | **no** | **no** | **no** |
| **nearest prior art** | Backend.AI blog (qualitative); Meng et al. (characterises, never tests the counterfactual) | HyMCache (device-level idle gating); Keepalive Economics (client-side replay); **PCR triggers on queue depth — the opposite** | none found — nobody decomposes by fill phase |
| **known scope limit** | **reverses on GQA** — our own Qwen data shows 5.4x less headroom; also no GDS, one rig | contention mechanism is architecture-independent, but magnitude scales with byte rate | sub-run split; same-config runs differ 2–5 s per index window |
| **biggest attack** | *"Tutti exists to make fetch fast — you measured a slow I/O path"* | *"isn't this just idle-time scheduling?"* | *"obvious in hindsight"* / *"standard benchmarking hygiene"* |
| **publication strength today** | **weak-moderate** | **strong** (clean-engine confirmed, t=−10.3) | **weakened — see §10.5** |

### 10.2 Why none of them yet "proves a contribution to multi-tier systems"

All three are measured **on our own prototype**. A reviewer's objection writes itself:
*"you improved your own system by 42%; show me it helps a system anyone uses."* Neither the
size of the effect nor the number of seeds answers that — only an external demonstration
does.

There are exactly two ways to answer it, and we have started neither:

1. **Composition** — apply the rule to an existing system and show it improves. For claim 2
   this is nearly free: our warming is client-side over the stock API, so it needs **zero
   modification to LMCache** (§9.6). This is the strongest available move.
2. **Head-to-head** — run the peer on our workload and compare. Weaker: incommensurable
   baselines, and we would likely lose on absolute TTFT to a production system (§9.6).

### 10.3 What each claim needs to become publishable

| claim | required | cost | lifts it to |
|---|---|---|---|
| **1** | crossover sweep (where does fetch start winning?) **plus** the held-out replication | ~6 h + ~3 h | moderate — converts *"our SSD was slow"* into a decision boundary, and pre-empts the Tutti rebuttal **without needing Tutti** |
| **2** | (a) busy-vs-idle trigger arm — makes the PCR contrast *measured* rather than inferred; (b) LMCache composition — shows it improves a real system | ~4 h; ~1 day + 12 h | **strong** — (b) is what converts a finding into a contribution |
| **3** | same-config replicate to bound sub-run variance; optionally a double-length run | ~3 h; ~6 h | moderate-strong — removes the only technical attack; the "obvious in hindsight" attack cannot be removed by experiment |

### 10.4 Honest overall read

- **Claim 2 is the paper.** It has the most evidence, the best replication, and the sharpest
  contrast with published practice (PCR triggers the opposite way). It is also the only one
  whose external demonstration is cheap.
- **Claim 3 is the most robust but the least actionable** — it is a boundary condition, not
  an improvement. It becomes a contribution only via Idea D (`docs/analysis/NOVELTY.md`).
- **Claim 1 is the most attackable** and the most architecture-bound. Present it as a
  measured observation with the crossover as committed next work, not as a general law.

**Ranked by what one night of GPU buys:** busy-vs-idle trigger (~4 h, hardens claim 2's
novelty) > same-config replicate (~3 h, closes claim 3's only technical hole) > crossover
sweep (~6 h, rescues claim 1). **LMCache composition is the highest-value item overall but
costs a day plus 12 h** — and it is the only one that answers the reviewer's real question.

### 10.5 Claim 3 is weakened by the clean-engine re-run (2026-08-20)

The cache-fill decomposition was measured on the engine with the un-fixed
`_build_store_jobs` defect, whose damage **accumulated over a run**. Re-measured cleanly:

| | cold (idx<2400) | steady (idx>=2400) | split |
|---|---|---|---|
| **buggy engine** (`4a_none`/`4a_trough`) | +5,043 ms | **+659 ms (t=3.4)** | 89 / 11 |
| **clean engine** (`none_fx`/`trough_fx`) | +5,392 ms (t=14.5) | **+2,904 ms (t=13.6)** | **65 / 35** |

**The steady-state benefit is 4.4x larger than we reported.** Warming does not stop working
once the cache fills — on the buggy engine it *appeared* to, because the engine was
degrading as the run progressed and that decay was being attributed to cache saturation.

**Consequences:**

1. **"89–97% is a cache-fill transient" must be withdrawn as stated.** The clean-engine
   split is 65/35, still front-loaded but nowhere near "statistically zero at steady state".
2. **The held-out replication of claim 3 is also suspect** — `s2_none_v3`/`s2_trough` both
   ran on the buggy engine. Two clean shift-schedule arms (~7 h) would settle it.
3. **Idea D loses most of its motivation** (`docs/analysis/NOVELTY.md`). It exploits the assumption
   that warming is worthless at steady state; at +2,904 ms (t=13.6) it plainly is not.
4. **This is the third measurement trap, made concrete twice.** A defect that accumulates
   over a run masquerades as a property of run position. Any claim about *when during a run*
   an effect occurs must be re-verified on a defect-free engine.

**Silver lining for the paper's headline:** warming is worth far more at steady state than
we thought, which makes the technique more useful operationally, not less. Claim 3 shrinks;
the practical value of claim 2 grows.
