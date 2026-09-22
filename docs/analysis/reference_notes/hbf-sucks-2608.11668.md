# HBF Sucks? A Full-Stack Characterization of High-Bandwidth Flash for KV-Centric LLM Serving

arXiv **2608.11668v3** (25 Aug 2026) · Zhuoran Li, Zhuohang Bian, Xin Huang, Yibo Zhao, Guangyu Sun,
**Youwei Zhuo** (Peking U. + Fudan) · `reference_papers/top10/hbf-sucks-2608.11668.pdf` (13 pp) ·
**[read: full text 2026-09-02]** (was abstract-only earlier the same day)

> ### The strongest independent corroboration of our write-side motivation, from a device that does not
> exist yet. It names all three of our write-side mechanisms as requirements and builds none. It is
> **simulated**, its SSD pool is **16–66× faster than our device**, and it **bounds a lever — just not ours.**

## What the paper is (verified against the text)

| axis | answer |
|---|---|
| question | swap the SSD tier of a Mooncake-style KV-offload stack for High-Bandwidth Flash (HBF, package-local stacked NAND on the GPU memory path) — does serving get faster? *"A faster storage device should make serving faster. We find the opposite."* |
| method | **simulation**: extended TokenSim (base is public, footnote 1; their extensions are not linked) with Mooncake-style lookup, 16-token hash blocks, SSD/HBF tiers, per-tier byte counters; **3D-ICE** thermal model of a 16-Hi TLC stack; an endurance budget. *"HBF remains projected hardware, so its service parameters are sourced or swept, not claimed as measured silicon."* |
| workload | four anonymised **2-hour Aliyun Qwen-Bailian production traces** (traceA, traceB, coder, thinking) from *KVCache Cache in the Wild* (ATC'25); reused-block fraction 46.8 % / 6.0 % / 39.0 % / 14.3 % |
| models / hardware | Qwen3-4B, Qwen3-32B, DeepSeek-V3.2-685B, GLM-5.2-753B, Kimi-K2.7-Code-1.1T; 8× H100 / B200, TP8; loads 0.05–32 QPS |
| tiers | SSD baseline: HBM (96/192 GB) + host DRAM + shared **KIOXIA CM7-V pool, 12/24/48 TB at 54.7–218.8 GB/s aggregate read**. HBF-1 (2028): GDDR7 near tier pushed off the interposer + 24–48 TB HBF at 1.2–2.4 TB/s. HBF-2 (2030): HBM halved + 12–24 TB HBF |
| the model | Eq. 6: ΔHBF = f·Δt_media − C_move − C_pkg − C_var − C_life. Three necessary conditions: **C1** read I/O on the critical path (f large), **C2** reads outweigh writes (ρ > ρ* ≳ 1), **C3** sustained bandwidth near peak. Six findings, two per condition, all falsify |
| decision | **none** — no fetch-vs-recompute policy. TokenSim models recomputation only as the consequence of preemption |
| bound | **yes, for the device-speed lever**: Eq. 7, ΔT/T = f(1 − 1/k) ≤ f — *"even an infinitely fast tier cannot beat f"*. Recovered f ≈ 1 % from a k = 3.75× media sweep. **Not a bound on any policy decision** |
| code | TokenSim public; the HBF extension is not linked |

## The six findings, with numbers

1. **F1 — HBF trades GPU capacity for flash.** Every HBF configuration worse than its capacity-matched SSD pair: mean E2E **2–5.5×**, throughput −4–34 %, max SLO goodput −1.1–2.7×. A 3.75× media-latency change moves E2E **0.75–0.88 %** → f ≈ 1 %. GLM-5.2 / traceA / B200 / 32 QPS: connector service 3.2× lower (399 vs 1,293 s) yet E2E 2.6× higher. *"The result is a ceiling, not a tuning outcome."*
2. **F2 — base-die attention compute cannot raise f.** NMP engine on HBF: −0.03 % average, slower at 16 of 40 points; mean HBF-resident KV fraction only 15.48 %.
3. **F3 — the hierarchy makes the far tier write-heavy.** Flash-tier write/read by bytes: **2.14× / 4.90× / 1.14× / 2.20×** (traceA / traceB / coder / thinking), ρ = 0.47 / 0.20 / 0.88 / 0.45, prefix hit rate 38–53 %. Reuse is extremely skewed: top decile of blocks supplies 64–100 % of reuse reads, Gini 0.80–1.0. *"A cache tier that mostly writes is therefore the hierarchy doing its job, not a misconfiguration."*
4. **F4 — SSD write-batching does not transfer.** Mooncake bucketing: request p50 −8.9–21.1 % on SSD, +2.69 % on HBF (negative at 512-token blocks).
5. **F5 — write-heavy traffic overheats the stack.** 3D-ICE: the 80 °C limit is hit at **202.27 GB/s and 53.72 W per stack**, well below interface peak; throttling closes the hottest planes. *"A scheduler that assumes a fixed flash bandwidth will mispredict service time and build queues it did not expect."*
6. **F6 — it wears out sooner.** Traces write **48–140 TB/day** against an SSD-pool budget of 38.4 TB/day (3 DWPD) and an HBF budget of 21.7 TB/day; HBF lasts **0.56×** the SSD pool. Coarsening blocks 16 → 128 → 512 tokens raises write volume 188 → 237 → 258 TB (1.38×) because partial-block reuse rewrites whole blocks.

Synthesis (§9.1): *"A working runtime requires flat GPU-managed access, reuse-aware admission, and
thermal-aware write budgeting. This paper's role is to establish, with measurements, why that design is
needed."* Abstract: HBF *"earns its place in LLM serving when used selectively with reuse-aware
placement, write budgeting, and thermal coordination."* Limitations (§9.3): *"it does not show that SSD
is the better isolated medium."*

## What it does for us

**Corroboration, from an unrelated device class:**
- **Writes outnumber reads on every trace** (1.14–4.90× by bytes). Our T21 motivation: 777k stores vs
  129k loads (6.0× by count), 80.4 % of tier writes never read. Same shape, ours heavier.
- **Thermal limits bind below rated bandwidth and delivered bandwidth is not a constant** (F5). That is
  the argument for our per-arm cool-down, thermal stamping, and for measuring congestion rather than
  assuming a nominal rate — F5's sentence about mispredicting service time is the cleanest published
  statement of our objection to MTDS's nominal-bandwidth model.
- **The write side has a life cost** (F6). The Kingston story (172.5 TB in 4.9 days), in simulation.
- **Reuse skew** (top decile of blocks = 64–100 % of reuse reads) is the reason reuse-gated admission
  (T21) can halve device bytes without losing hits.

**Third incumbent to name our mechanisms as unbuilt** — reuse-aware placement/admission = T21 store
admission; write budgeting = the write-budget keeper; thermal coordination = per-arm cool-down and
thermal stamping. After LMCache §8.4/§8.7 and Cake §5.3/§5.4.

## Where it does NOT reach us — and one thing to handle carefully

- **Their SSD is never a bottleneck.** The baseline pool delivers 54.7–218.8 GB/s aggregate read;
  our device delivers 1.2–3.3 GB/s and we saturate it. Nothing in their world has a per-lookup wait.
- **f ≈ 1 % is an end-to-end number, not a TTFT number.** E2E on their traces is dominated by decode
  (outputs up to ~13k tokens) and the restore is overlapped. Their own Fig. 4(a) shows HBF TTFT 2.65×
  worse. Our metric is TTFT on a saturated consumer NVMe, where the exposed load wait is ≥ 31 % of TTFT
  (no-gate 8.65 s vs rule 5.93 s). **A reviewer may quote "f ≈ 1 %" against "tier I/O matters"; the
  answer is the metric and the device, not a dispute of their number.**
- **Everything is simulated**, including the SSD baseline; we measure, and we destroyed a drive.
- **No decision, no policy.** They bound how much a faster *device* can help; nobody bounds how much
  *deciding* can help. That remains C2 / lane 4.

## Leads from its bibliography — checked 2026-09-02

None of the four were in our corpus. Verdicts:
- **Strata** (2508.18572, SGLang, Stanford/NVIDIA): read at the targeted level, **not top-10** — GPU + DRAM
  only, schedules rather than decides; 5× TTFT over vLLM+LMCache on the DRAM path; the SGLang-side
  comparator for meeting point 5. `reference_notes/strata-2508.18572.md`.
- **FlashAccel** (2607.10186): abstract only — HBF hardware co-design, no policy. Not admitted.
- **H3** (IEEE CAL 2026) and ***KVCache Cache in the Wild*** (ATC'25, the trace source): unread; the latter
  is the production-trace reference to cite for reuse skew if a reviewer asks where our workload sits.

---

## Re-read 2026-09-23 against the three questions (GPU price / decision cost / per-level)

Brief targeted pass over §4.1–4.2, §5, §6.1, §8. Quotes grepped in
`txt10/hbf-sucks-2608.11668.flow.txt`; line numbers are that file's.

**Q1 — `no`.** No runtime policy exists, so no decision arithmetic to price. The three conditions are
**design-time placement tests**, not per-request rules (Fig. 12, L2777, is a placement map). GPU
state does appear inside the model's denominator — *"we / decompose end-to-end time as 𝑇 = 𝑇rest +
𝑡 io , where 𝑡 io is the exposed, non-overlapped secondary-tier service and 𝑇rest covers compute,
near-tier service, batching, and queueing; 𝑓 = 𝑡 io /𝑇 is the / exposed fraction"* (§5, L843) — and 𝑓
is recovered from serving runs, but it is an aggregate campaign statistic, never consumed by any
decision. The nearest thing to our concern is an *observation*, not a mechanism: *"A scheduler that
assumes a fixed flash bandwidth will mispredict service time and build queues it did not expect"*
(§8, L2619).

**Q2 — `ABSENT` for decision cost.** No lookup, hash, index, matching or planning time is modelled.
The connector is specified purely as a matching scheme with no cost: *"The connector uses 16-token
hash / blocks: prefix lookup matches consecutive identifiers from the prompt / start, missing full
blocks are saved during prefill after existing- / block filtering, and a later matching request
restores them before / its missing suffix executes"* (§4.1, L623–626). They do add *"connector wait
accounting"* to TokenSim (L615) and report *"queueing and connector delay"* (L778) with a number —
*"HBF-1's cumulative connector service time across all requests is 3.2× / lower than SSD's (399 vs
1,293 s)"* (L1072) — but that is **transfer service plus wait**, i.e. the cost of *using* the tier,
not the cost of *deciding*. Greps for `negligib|we ignore|lookup time|hash cost` return nothing.

**Q3 — `one hop`.** The same L623–626 sentence is the whole story: a matched prefix is restored from
the far tier and the *"missing suffix"* is prefilled. Standard prefix/compute split, single source
per hit. The near tier keeps hot blocks and HBF gets the write-once tail (L870) — a *placement*
outcome, not a per-hit split, and nothing chooses a stopping point.

**At risk / what this changes.** The one live hazard is our claim (c), the ceiling. Eq. 7 —
*"The exposed fraction is a hard ceiling on any media improvement; / even an infinitely fast tier
(𝑘 → ∞) cannot beat 𝑓 "* (L851–852) — plus *"The result is a ceiling, not a tuning outcome"*
(L1082) and their own novelty claim *"which no serving study has measured"* (L932). Ours must stay
scoped to a ceiling on **what deciding is worth**, theirs is a ceiling on **what a faster device is
worth**; never write "we are the first to bound the tier" unqualified.

**Rank.** Still 7, and the pending-eviction case is **weaker** than it looked: on the ceiling axis it
is the closest published competitor to our claim (c), so evict it from the top-10 only if we also
move the ceiling sentence's citation elsewhere.
