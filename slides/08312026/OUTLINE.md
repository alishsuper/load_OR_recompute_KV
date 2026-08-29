# Monday 2026-08-31 — 15 minutes, 6 slides (proposal with evidence) — v2, Saturday 19:10

*Audience: the advisor's group. Shape: idea → problem → evidence we are on the right track → the
learned controller: what we tried, what we learned, what runs next → plan and asks. Numbers are banked
as of 08-29 19:00 (`NUMBERS.md` is the single source; `data/` holds the plotting inputs). Items marked
[Sun] land overnight and replace one sentence each; final refresh Sunday ~17:00. The figure session
owns rendering (see `HANDOFF.md`, figure list in slide order).*

## 1. The idea (1.5 min)
Multi-tier KV cache for RAG serving (GPU → DRAM → SSD) on vLLM's official offloading connector. A tier
hit is normally always fetched. **Our idea: decide per hit whether to fetch or recompute, from what the
system measures at that moment.** Why it matters: TTFT is mostly prefill; a hit saves prefill only if
fetching it is faster than recomputing it *right now* — and "right now" is a device state the host
cannot see but can measure. Figure 01: architecture with the decision point on the SSD-hit path.

## 2. The problem, measured (2.5 min)
Same code, workload and tier on three 7B-class models. **GQA pays for the tier: Qwen2.5-7B +1,434 ms
per request (t=48, seven pairs), Llama-3-8B +1,496 ms (t=54). MHA (Llama-2-7B) does not pay on the
mean and bills the tail (p99 3.5×).** Llama-3 shares Llama-2's family and differs in KV heads (8 vs 32):
the sign went with the geometry, not the family. Mechanism: an MHA request pulls ~10× the bytes; the
tier saturates the SSD's service (queue ~1,500, 120–230 ms per request) — Llama-3 runs the same drive at
queue 35 / 7 ms. And the "slow state" that made this hard to measure has a cause now: **the engine's own
GPU↔CPU data movement starves the NVMe path** — a DRAM-only engine with zero SSD traffic holds the drive
at 0.9 GB/s, the drive alone does 3.3, and it recovers minutes after the engine stops (backup figure B1).
Figure 02: tier value by model, three bars ordered by KV heads (+ the sar panel if it fits).

## 3. A simple decision already works — and shows its limit (2.5 min)
The congestion gate: recompute when > 256 MB of fetches are in flight. **Closed loop, same session:
+957 ± 96 ms per request on Llama (t=10), p99 34.9 → 18.5 s, −3.4% throughput.** Open loop: it loses at
74% load (−164) and pays at 84–92% (+1.75–2.0 s). On Qwen it costs −85 ms (t=−5): a saturation remedy,
not a universal one. **A measured threshold beats the constant: the adaptive rule (cap = what the drive
delivered in the last 2 s × 0.5 s) adds +241 ± 68 ms (t=3.5), p99 20.7 → 18.0, throughput +6.4% — and it
loses the fill phase (−270) while winning steady state (+278 / +340): the state changes faster than a
rule follows.** Figure 03: the gate ladder (no gate → fixed → adaptive → learners) with the per-segment inset.

## 4. Is the decision learnable? (2 min)
Hindsight ceiling of the per-request decision: 1,944 ms over the best constant. The constant captures
26%; the adaptive rule ~38% online. **A policy on pre-decision state captures 59% out of fold**;
congestion features alone 51%, the hit's own features 18%; 19% in the slow drive state (the state must
be an input). There is something left to learn, and we know what carries the signal — the drive's
delivered rate. Figure 04: four bars — oracle / learned / adaptive rule / constant.

## 5. The learner: what we tried, what it taught us, what runs next (3.5 min)
Per hit, a contextual bandit over measured context (bytes and jobs in flight, delivered rate, store
traffic, recent TTFT). **Step 2, Saturday: the fetch-delay bandit lost to the rule by −887 ± 68 ms
(t=−13).** It learned the delay *correctly* — its weights collapsed onto bytes ÷ rate, the rule's own
quantity — and then compared that measurement with a **nominal** recompute cost (0.5 s, about half the
true cost), so it recomputed 52% of hits: tail 22.3 → 14.3 s, median 4.6 → 8.0 s. The lesson is the
paper's own thesis, reproduced inside our controller: *a nominal estimate loses to a measurement* — MTDS's
Eq. 9 failure, at home. So the reward changed, not the learner: **T20 rewards both arms with the request's
measured TTFT** (fed back from the client), decides once per request, and sees the rule's wait estimate
as a feature. [Sun: T20 result — ≥ +300 over the rule at t > 3 is the pre-registered win; 0..+300 means it
re-learned the rule; the fitted weights say which.] **And the design that cannot lose: the rule as the
floor (T24, built) — the learner overrides only when confident by a margin, capped, and reverts when its
overrides underperform its own estimate of the rule.** Position: MTDS decides by a nominal estimate;
LMCache's paper asks for this decision; KVP shows RL on eviction is information-limited — ours is the
decision with measured headroom and a guaranteed floor. Figure 05: context → learner → fetch/recompute
→ measured outcome feeds back; the floor drawn as the default path.

## 6. Plan and asks (1.5 min)
This week: the controller in the induced slow state (where the constant fails and a measuring controller
should shine — inducible on demand via the CPU power state) [Sun: result]; the GQA side (Qwen, Llama-3:
the controller must do no harm where fetching is cheap); store admission (write less); HotpotQA.
**Ask: an A100 window in the week of 09-07** for the replication set — signs transfer; and the slow-state
mechanism is a host property (NVMe sharing the engine's data path), so a box with the drive on its own
root complex is the direct test — ~1.5 days exclusive GPU + local NVMe. Risks in one line: the substrate
state is measured, induced and guarded (three layers), not assumed away.

## Backup (not in the 15 min)
B1 risk-1 mechanism panel (replay under a DRAM-only engine); B2 methodology + pairing gate (13 checks, check 9
substrate); B3 LMCache set (−108 / −195 / −303); B4 the risk register; B5 the fetch-delay bandit diagnostic
(defer share, SSD reads); [Sun: ol375 crossing; stock-tier control].
