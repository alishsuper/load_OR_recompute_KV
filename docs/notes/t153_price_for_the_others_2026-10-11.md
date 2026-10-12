# T153 -- the price of a load for the others, inside the rule: the design (2026-10-11, before any code or arm)

The user, 10-11 22:30: build the three follow-ups now and queue them after T99; this is the third, after T152.

## What T92 measured, and what it asks of the rule

T92 (results/notes/t92_result_2026-10-11.md): when the coin's share of loads alternates by blocks of 50, the RECOMPUTED requests
are slower in the high-share blocks on Llama-2 (+149 to +260 ms per extra neighbour load, four of four arms) and FASTER on
Qwen2.5 (-84 to -92 ms per extra load at the anchor, four of four). The loaded requests pay too on Llama-2 (+0.5 to +3.1 s for a
load among many loads). The rule (rlkv_sched_rule.decide) prices a hit for its own request only: T_load (W_S + bytes/R_S, the CPU
part at its rate) against T_rec (p(B) x tokens), the user's decision of 09-23 until the externality was measured.

## The model: who waits for what

LMCache 0.5.4's retrieve is BLOCKING (T117's smoke): a request admitted with a load holds its first forward step until the load
finishes. Every request in that step -- the running batch, up to B -- waits with it, and every request in line waits for the slot.
Recomputing instead adds p(B) x n of GPU time to the steps it shares, which every request in those steps also waits for. So with
k requests exposed (the batch plus the line), the two paths cost everyone:

    total(load)      = T_load (1 + k)   [+ the drive term below]
    total(recompute) = T_rec  (1 + k)

The GPU-side externality is the request's own time times the same k on BOTH paths. It flips no decision: the rule's own-cost
argmin already minimises the total. It explains T92's sign, though: where a load is slower than the recompute it replaces (Llama-2,
hits beyond ~3,300 tokens at the anchor, T136) the others are slower in the high-share blocks; where it is faster (Qwen2.5, every
length, T137) they are faster. T92's measured cost per extra neighbour load (+149 to +260 ms on Llama-2) is the exposed share of
(T_load - T_rec) for each extra load -- a prediction T151 can check in size, not only in sign.

ONE shared resource is used by one path only: the DRIVE. A load's reads sit in the drive's queue, and every other load that
arrives while it is queued or served waits its transfer s = bytes_S / R_S longer. With loads arriving at rate lambda_L, the
expected number that arrive during its stay W_S + s is lambda_L (W_S + s), so the load delays the other loads by

    ext(load) = s x lambda_L x (W_S + s)

-- the first-order marginal cost of one job in a single-server queue. Each delayed load then stalls its own step, so the drive term
carries the same (1 + k) as everything else and divides out. Recompute uses no drive and pays nothing here; a load from the CPU tier
neither. The price term is therefore one addition to the cuts that read the SSD:

    T_load(all) := T_load(all) + s x lambda_L x (W_S + s),     s = (SSD bytes of the cut) / R_S

measured in-run: s and W_S as the rule already measures them; lambda_L = the rule's own SSD-load decisions per second over the last
60 s, counted on the scheduler side where the decisions are made. No constant: with no other loads (lambda_L = 0) the term is zero
and the rule is T118's.

## What it predicts, before any run

* Llama-2 at the busy load: the rule recomputes almost every hit (534 of 556 in T150's rule arms), so lambda_L is near zero and
  nothing changes: rule + price ties the rule.
* Qwen2.5: the rule loads every hit; where those hits come from the SSD and queue (the overloaded load, a small CPU tier), the term
  grows with lambda_L and W_S and pushes the LONGEST SSD loads to recompute first (the term grows with s^2).
* The size is checked offline first (tools/t153_replay.py): every banked rule arm's decision lines carry the hit split, p, R_S
  and W_S; the replay re-prices each decision with the term (lambda_L from the arm's own SSD-load decisions per second) and counts
  the decisions it would flip. A GPU pair is worth running only where the replay flips a material share.

## The offline replay (`tools/t153_replay.py`, 10-11 23:12, every banked rule and coin arm with decision lines)

194 arms (prefetch arms left out), 79,639 decisions with an SSD part re-priced with the term at each arm's own drive load rate:

| model | arms | decisions weighed | flipped | share |
|---|---|---|---|---|
| Llama-2-7B | 96 | 42,338 | 291 | 0.69 % |
| Qwen2.5-7B | 98 | 37,301 | 0 | 0.00 % |

The largest share in one arm is 9.6 % (lm_v1lz_s8b4, 66 of 690, lambda_L 0.25 loads/s, the term 74 ms on average); every other arm
is at or under 3 %. On Qwen2.5 nothing flips: its KV is a ninth of Llama-2's per token, the transfer s is small, and the term grows
with s squared. On Llama-2 the rule already recomputes almost every hit at the loads we run (T150's rule arms sent 9 SSD loads in
1,000 requests, lambda_L 0.005 /s), so there is almost nothing for the term to price.

**What this says.** The model's prediction holds in the banked data: the externality T92 measured is the GPU-side one, already
inside the rule's own-cost argmin, and the drive-side term moves well under 1 % of decisions at the loads and tiers we run. A GPU
pair (rule against rule + price) would be expected to tie within noise. Whether to spend about eleven engine hours on confirming
a predicted tie is the user's call; the code is built and tested either way.

## The build

* `lmcache_hook/rlkv_sched_rule.py`: RLKV_SCHED_PRICE_OTHERS=1 (unset = T118 exactly); `decide(..., ext_rate=lambda_L)` adds the
  term to the SSD-reading cut; a trailing 60-s count of the rule's own SSD-load decisions; the decision line carries lam= and
  ext_ms=; a banner "SCHED PRICE FOR THE OTHERS ACTIVE"; counters sched_ext_checked / sched_ext_flipped.
* `tools/effect_gate.py`: an arm with the banner must have weighed the term (sched_ext_checked > 0 by 300 requests).
* `tools/t153_replay.py`: the offline flip count over banked arms.
* Registration, runner and launcher after the replay, chained on "=== T152 FINISHED".

## The GPU pair, dropped (the user, 2026-10-12 09:30)

The effect a GPU pair (the rule against the rule + the term) could show, bounded from the replay over every banked decision:
Llama-2 296 of 52,493 decisions change (0.6 %); each change costs that request about 144 ms and saves the others about 92 ms, about
1 ms per request averaged over all of them; Qwen2.5 none of 65,239. Two identical rule arms differed by -41 and +65 ms in T99, so the
pair would read a tie whatever the term is worth: it cannot confirm or refute it. The user, 10-12: "drop the t153 gpu pair, keep the
code". The code stays on branch t153, off by default. Where the term would be worth a GPU test: many loads competing for one drive --
Qwen2.5 overloaded with a small CPU tier, or two engines sharing one SSD (Prof. Du's shared-storage frame) -- after the replay shows
it flipping a material share of decisions there.
