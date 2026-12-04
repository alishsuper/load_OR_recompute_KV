# T144 — the coin on Llama-2 at a light load (registered 2026-10-06, before any arm ran; the user's "ok")

**The question.** Proposition 1 says the faster path depends on the state of the engine and the tier, not on the hit alone.
Three models now have a coin result at the anchor load: on Qwen2.5 and on Llama-3 loading is faster (T137, T143, T142
session j1); on Llama-2 recompute is faster. Does Llama-2's sign belong to the model, or to the state its own arms put
the drive in?

**What is known about that state.** In T136's B=4 cells of these lengths recompute beat loading by 188, 249, 345 and 465 µs
per hit token on hits with SSD chunks (mean 312). A long-hit Llama-2 arm writes 2,228 GB in 2,252 s — about 1 GB/s for the
whole arm — and LMCache's own retrieve costs on those arms split into loads that found the drive free (≈ 170 µs per token)
and loads behind the write stream (1,000–1,600). The drive's idle floor is 86 µs per Llama-2 token (524,288 B at 6.11 GB/s);
recomputing at batch 1 costs 105–144 (the roofline).

**Treatment.** The same coin (P(load) = 0.5 keyed on the request, the rule pricing every hit, measure mode), B=4, the page
cache evicted in every arm as in T143 (a load reads the device; what a request stored is on the device about two seconds
later). Three cells per session:

| cell | hits (tokens) | load | requests |
|---|---|---|---|
| s light | 1,536 / 3,328 | one request in flight, issued ≥ 8 s apart (`data/sched/light_p8.json`) | 400 |
| l light | 3,328 / 6,656 | the same | 400 |
| l anchor — **the control** | 3,328 / 6,656 | `stoch_a`, up to 8 offered (T136's cell) | 1,000 |

Two sessions: m1 (seed 151, forward), m2 (seed 152, reverse). The light schedule (`tools/mk_light_sched.py 8`): one worker
for every index and a pause of 8 s opened at every index; the client opens the pause for request i when request i−1 has
been issued, so requests go out max(the previous request's duration, about 8.3 s) apart.

**Quantity.** g = (mean TTFT(loaded) − mean TTFT(recomputed)) / mean hit tokens on hits with SSD chunks; interval from
d ± 1.96 se.

**Verdict.**
* **CONFIRMS** "on Llama-2 the gap closes when the load is light": in both sessions both light cells have g wholly below
  **+130 µs per token** — under every one of T136's four anchor estimates and under half their mean — and the control's
  interval is not wholly below zero.
* A **FLIP** (the strong form, reported, not required): a light cell's interval wholly below zero — loading faster on Llama-2.
* **REFUTES**: in both sessions both light cells have g wholly above +130.
* **INCONCLUSIVE** otherwise, including a control wholly below zero (no reference).

**Power check (before registering).** From T136's banked anchor arms, SSD hits only: d/se was +4.6, +3.3, +2.7, +2.1 with
1,000 requests and +2.1, +3.3, +1.5, +1.4 with the first 400. A 400-request anchor arm would not clear zero in one session
of two, so the control keeps 1,000 requests and is asked only not to contradict T136. A light arm's TTFT has no waiting in
it; 400 requests give about 100 SSD hits per coin side.

**VALID per arm** as T136's coin arm AND ≥ 15 SSD hits per coin side AND the loads were the device's (the evictor evicted;
device share ≥ 0.8), as T143.

**A risk named in advance.** The effect gate's price band is 100–1,000 µs per token and an idle Llama-2 prefill is
105–144. If a light arm's price reads just under 100 the gate will refuse it; the band is the user's to move.

**Cost.** About 3.7 h and 4.4 TB of drive writes per session (the control is 2.2 TB of it). Chain:
`scripts/gated_t144_launch.sh` behind T142's owed session. Reader: `tools/t144_analysis.py lm_m1 lm_m2`.
