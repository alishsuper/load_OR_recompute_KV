# LLM KV-cache: To Restore or To Recompute, That Is the Question (HotStorage '26, Prague, 28-29 Sep 2026)

Najafizadeh, Zadok (Stony Brook University), Tarasov, Merenstein, Zhu (IBM Research) · DOI 10.1145/3837053.3837336 ·
`reference_papers/top10/restore-or-recompute-hotstorage26.pdf` (8 pp, the authors' lab copy -- the ACM copy returned 403; peer-reviewed
workshop) · simulator code github.com/sbu-fsl/KVC-TierSim · **[read: full text 2026-10-27; every quotation below grepped in the PDF's
text]** · found by the 10-27 sweep (new papers, and the forward citations of Cake, IMPRESS and LMCache)

> ### OUR PART 1 QUESTION, IN ITS TITLE, FROM A STORAGE GROUP -- IN SIMULATION ONLY. A per-request split of the disk-tier blocks
> between restoring and recomputing, from a GPU throughput and a storage throughput taken as given, checked against a P95 bound and
> two utilisation limits. No engine, no measured state at the hit, no queue term, no CPU-DRAM decision.

| axis | answer |
|---|---|
| the question | *"The fundamental question then is: when to restore vs. when to recompute?"*; thresholds *"often requires deployment-specific benchmarking"*, which *"can quickly become suboptimal as workloads and system conditions change"* |
| what it claims | *"we introduce a new approach that dynamically switches between recomputation and restoration based on the current system state"*, a policy *"that makes decisions based on service-level objectives (SLOs) requests and real-time observations of GPU and storage performance"* -- but *"our prototype simulator enforces a cache policy"* |
| the rule | with GPU recompute throughput X and storage restore throughput Y (bytes/s), N blocks of which M miss: move k hit blocks to recompute so the two paths finish together, k = max(0, min(N - M, N·X/(X+Y) - M)); accept if T_req = max(T_c, T_s) ≤ p (the P95 target) and r·T_c ≤ 1, r·T_s ≤ 1; *"Otherwise, the request cannot simultaneously satisfy the throughput and tail-latency objectives"* and it runs *"in a best-effort mode by selecting the allocation that minimizes the maximum constraint violation"* |
| a split, not a choice | the same Cake-style balance (both paths in parallel, *"their maximum completion time is minimized when the paths finish together"*); our rule picks one of three cuts and loads it or recomputes, priced per hit |
| where X and Y come from | parameters of the simulator's model (a roofline compute estimate with *"we assume that 𝜂 = 1, corresponding to perfect GPU utilization"*; device bandwidths *"collected from NVIDIA [39], FS [15], Bizon-Tech [3], and UserBenchmark"*); the overhead section says *"the parameters this scheduler reads already exist in the cache subsystem and the inference engine"* -- not measured in a run |
| scope | *"we apply the policy at the disk tier"*; *"extending it to CPU DRAM is left as future work"*; *"CPU DRAM is used only as a transient transfer buffer"*; *"we omit complex mechanisms such as prefetching, inter-tier data movement, and random-access patterns"* -- no queue wait, no preload |
| evaluation | *"we used the simulator described in Section 3 and measured the success rate of satisfying both throughput and tail-latency objectives"* over 1,764 hardware configurations; a measured case study (H200 and RTX A5000 *"together with a SATA"* SSD, Llama-3.1-8B, ShareGPT sessions) shows restore against recompute times, not the policy; *"While this paper relies on simulation"* |
| decision cost | *"The proposed policy averages 5.07𝜇s per decision"* (in the simulator) |
| future work = our work | *"we plan to implement the proposed policy in a production-grade"* LLM-serving system, which *"would enable us to quantify runtime overheads, validate the accuracy of our performance models, and measure end-to-end inference performance under realistic operating conditions"* |
| related work it knows | LMCache, vLLM, SGLang, Cake, IMPRESS; none of py-kvcache, MTDS, CacheFlow, HiCache |

## Where it stands against us

- It asks our question, says a static threshold goes stale *"as workloads and system conditions change"*, and calls for decisions on
  *"real-time observations"* -- then evaluates a simulator with throughputs taken as given. What we add is the thing it lists as
  future work: the decision inside a serving engine (vLLM + LMCache), every term measured while serving (the drive's rate from the
  loads that just finished and a probe, the GPU's per-token price on the batch it is serving), a CPU-DRAM part priced separately,
  the drive changing under another job, and the wait before admission.
- **Wording consequence:** never "no paper decides restore vs recompute adaptively" -- this one proposes it. Say "proposed and
  simulated (HotStorage'26); we measure it in a running engine".

## Rule score (five criteria, 10-27)

(1) fetch-vs-recompute decision: 1 -- (2) real SSD tier: 0.5 (the policy runs on a modelled disk; a SATA SSD only in its case study)
-- (3) composes with LMCache / vLLM: 0 (a simulator) -- (4) priced from measured state: 0.5 (from given throughputs, an SLO check) --
(5) uses the wait: 0. **2.0 of 5.** ADMITTED 2026-10-27 at rank 6 with the user's go ("yes").
