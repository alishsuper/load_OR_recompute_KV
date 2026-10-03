# The waiting queue in banked arms — a free look (2026-10-03, off-GPU)

Prompted by the professors' brainstorm at the 09-30 meeting (reported by the user 10-03): "check the waiting queue too to make
the load-or-recompute decision". Discussion only; no task registered. Script: the session scratchpad `queue_look.py` (joins each
request's `started_at` to vLLM's 10 s `Running: N reqs, Waiting: M reqs` stats line by wall clock; alignment cross-checked against
the arm's duration, |drift| ≤ 20 s on all arms).

## 1. Does the queue vary within an arm at a fixed offered load? Yes.

T139 session 2 (Llama, conversation workload, B=4):

| arm | q mean | sd | min–max | first third → last third |
|---|---|---|---|---|
| anchor s8 (×3 arms) | 2.0–2.6 | 1.4–1.5 | 0–4 | 2.7–3.2 → 1.5–2.5 |
| deep s32 (×3 arms) | 21.1–21.7 | 8.8–9.2 | 0–29 | 23.3–23.6 → 17.6–20.1 |

Under deep waiting the queue is at 25+ for ~70 % of requests and drifts DOWN by ~4–6 requests over the arm. TTFT rises
~+0.4–0.7 s per waiting request in every arm — that is the request's own queue wait (Little's law), not an externality, and it
is the visible form of the 3–8 s within-arm drift that made T139's between-arm pairing unreadable: **q is the drift variable.**

## 2. Does the rule already see it? Indirectly.

The rule reads B_used, the tier rate and the finished-load wait, not the waiting deque. Yet in the rule arm `lm_v2lz_s32b4`
its load share falls from 30–55 % (q ≤ 24) to 11 % (q ≥ 25) at equal hit lengths (~2,800 tokens), because the tier's wait and
rate co-move with q (waitS 421–504 → 563 ms, r_S 2.8–3.5 → 2.4 GB/s). p_us does NOT move with q (201–259 µs/token, no trend) —
p follows the batch, as T114/T128/T130 said. So part of "check the queue" is already implicit in the tier terms; the open
question is the MARGINAL information in q.

## 3. Does the request's own load-vs-recompute gap grow with the queue? No detectable growth (coin arms).

T136 Llama coin arms, deep waiting s32, B=4, sessions c1+c2 pooled (coin-randomised within the arm, so the difference is
unconfounded by the rule's choice):

| hit length | q 5–12: load−rec ± se | q ≥ 25: load−rec ± se | priced gap pr_load−pr_rec |
|---|---|---|---|
| xs (~1,060 tok) | +90 ± 227 | +4 ± 142 | +76 |
| s (~2,000) | +1,205 ± 577 | +478 ± 398 | +770 |
| l (~3,870) | +699 ± 1,420 | +302 ± 707 | +1,435 |
| l8 (~4,480) | +2,405 ± 1,152 | +671 ± 930 | +1,930 |

Loading is slower than recompute at every length under deep waiting on Llama (same sign as T136's anchor result from ~3,300
tokens, here already at ~2,000), and the gap does not widen with q — if anything it narrows at q ≥ 25, inside the noise.
Consistent with the model: a request's own T_load and T_rec are set by the tier state and B, not by how many wait behind it.
TTFT LEVELS at q ≥ 25 are 12–73 s (vs 4–8 s at q ≤ 4): that is the regime where one request's choice is paid by 25 others.

## 4. What this says about the professors' idea

- The queue is a live within-arm state and readable where the rule sits (`len(scheduler.waiting)`, no IPC; vLLM already logs it).
- It does not change the request's OWN decision beyond what the tier terms already carry (§2–3).
- Its proper place is the ENGINE-WIDE term (T92): the number of requests that inherit one load's or recompute's externality
  (T138: a load costs Llama neighbours +0.2–0.4 s, helps Qwen neighbours −0.12–0.19 s). λ·q replaces the binary B_used ≥ B_MAX.
- And it is the stratification variable that makes that term identifiable: condition on q (or block on it) and the within-arm
  drift that killed T139's pairing becomes a covariate instead of noise. T138's estimator stratified by q is the next free step
  (heavier: neighbour windows), still off-GPU, still on banked coin arms.
- RL (the user's guess, not the professors'): in RL words this is "q in the state, engine TTFT in the reward" — the one place
  RL is principled here (policy footprint: our seven learners lost because a per-request reward is blind to the queue it
  creates). No evidence it beats the rule; the ladder (gated → adaptive → RL) keeps it as the top rung, mentioned only if asked.
