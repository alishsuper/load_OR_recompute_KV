# Monday 2026-08-31 — 15 minutes, 6 slides (proposal with evidence)

*Audience: the advisor's group. Shape: idea → problem → evidence we are on the right track →
the learned controller proposal → plan and asks. Numbers below are banked as of 08-28 23:40; the
bracketed items land over the weekend and replace or add one line each. Figures: reuse from
`../08282026/svg` where named; the figure session owns rendering (see HANDOFF.md here).*

## 1. The idea (1.5 min)
Multi-tier KV cache for RAG serving (GPU → DRAM → SSD) on vLLM's official offloading connector.
A tier hit is normally always fetched. **Our idea: decide per hit whether to fetch or recompute,
from what the system measures at that moment.** One sentence on why it matters: TTFT is mostly
prefill; a hit saves prefill only if fetching it is faster than recomputing it *right now*.
Figure: `04a_architecture` (three tiers, decision point on the SSD-hit path).

## 2. The problem, measured (2.5 min)
Same code, workload and tier on three 7B-class models: **GQA pays for the tier — Qwen2.5-7B
+1,434 ms per request (t=48, seven pairs), Llama-3-8B +1,496 ms (t=54, banked 08-29 06:51);
MHA (Llama-2-7B) does not pay on the mean but bills the tail** (p99 3.5× worse). Llama-3 shares
Llama-2's family and differs in KV heads (8 vs 32): the sign went with the geometry. Why: an MHA
request pulls ~10× the bytes; the tier saturates the SSD's service
rate (queue ~1,600 deep, 120–230 ms per request); GQA never does. The value of a fetch depends on
a device state the host cannot see but can measure. Figure: `tier_value_by_model` (relabelled per
HANDOFF: "substrate state", not "CPU state") + one panel from `data/sar_await_by_arm.csv` (Llama-3 keep arm: queue 35 / 7 ms; Llama-2: 1,532 / 200 ms).

## 3. A simple decision already works — and shows its limit (2.5 min)
The congestion gate: recompute when > 256 MB of fetches are in flight. **Closed loop, same
session: +957 ± 96 ms per request on Llama (t=10), p99 34.9 → 18.5 s, at −3.4% throughput.**
Open loop: it loses at 74% load (−164 ms) and pays at 84–92% (+1.75–2.0 s, p99 78 → 11 s).
On Qwen it costs −85 ms (t=−5): an MHA/saturation remedy, not a universal one. **One constant
cannot be right everywhere — the case for a learned decision.** Figure: `gate_vs_load` +
`gate_results` (numbers per HANDOFF 17:10).

## 4. Is the decision learnable? (2.5 min)
Hindsight ceiling of the per-request decision: 1,944 ms over the best constant. The fixed gate
captures 26%. **A policy on pre-decision state (in-flight work, recent latency, hit tier and size)
captures 59% out of fold**; congestion features alone 51%, the hit's own features 18%. Robust at
41–51% on other pairs; 19% in the slow drive state (the state must be an input). This is the
justification for RL/ML: there is something to learn, and we know what carries the signal.
Figure: a four-bar figure (oracle / learned / fixed / …) — new, from `tools/gate_learnability.py`.

## 5. The proposal: a learned fetch-or-recompute controller (3 min)
Per hit, a contextual bandit over measured context (bytes and requests in flight, recent TTFT,
hit tier and size, **the SSD's service latency**) with the request's outcome as reward; adaptive
rule as the hand baseline it must beat; full RL only if sequencing headroom remains. Built and
pre-registered with falsifiers (step 1 adaptive rule: +200..+600 ms over the constant; step 2
bandit: ≥ +300 ms over the adaptive rule, t > 3). **Step 1 banked Sat 11:17: the adaptive rule beats
the constant by +241 ± 68 ms (t=3.5), p99 20.7 → 18.0 s, throughput +6.4% — in the pre-registered band;
it loses the fill phase (−270) and wins steady state (+278 / +340), which is exactly the room a learned
policy has.** **Step 2 (Sat 15:58): the fetch-delay bandit LOST to the rule, −887 ± 68 ms (t=−13) — it learned the
delay correctly (weights collapsed onto bytes ÷ rate) but compared it to a nominal recompute constant
(0.5 s, ~half the true cost) and recomputed 52% of hits: tail 22.3 → 14.3 s, median 4.6 → 8.0 s. The
lesson is the paper's own thesis — a nominal constant loses to a measurement — so the next learner is
rewarded with the request's measured TTFT on both arms (T20, built; runs Sunday).** [Sunday result
replaces this sentence if it lands in time.] Position: MTDS decides by a nominal estimate; LMCache's own paper
asks for this decision; KVP shows RL on eviction is information-limited — ours is the decision with
measured headroom. Figure: one diagram — context → learner → fetch/recompute → outcome.

## 6. Plan and asks (2 min)
Next two weeks: slow-state robustness and the GQA side of the controller; Llama-3 (same family, GQA) is
banked — see slide 2; store admission (write less); HotpotQA workload. **Ask: an A100 window in
the week of 09-07** for the replication set (signs transfer; enterprise SSD removes the device
state) — ~1.5 days exclusive GPU + local NVMe. Risks stated in one line: the device-state
variance is measured and guarded (three layers), not assumed away.

## Backup (not in the 15 min)
Methodology (`A1_methodology`), the drive-state probe (bimodal latency, T19), LMCache set
(−108 / −195 / −303), the pairing gate with check 9, the risk register.
