# The learned fetch-or-recompute controller — plan and pre-registration

*Written 2026-08-28 17:45 after the advisor's 1:1: he accepted the decision (fetch or recompute a tier
hit) as the place where the value is, and objected to the mechanism — one constant, 256 MB of fetches
in flight, is too simple. Our own data agree: the constant loses at 74% load and wins at 84% (open-loop
sweep), captures 26% of the per-request ceiling (same-state triple), and the right threshold moves with
the SSD's service state (risk 1). The paper's shape becomes: a learned per-hit controller, with the
constant gate as the baseline it must beat. This lane is now PRIMARY for next week.*

## What is already established (no GPU needed to cite)

| fact | number | source |
|---|---|---|
| the decision has a ceiling | per-request oracle 1,944 ms over the best constant (v9 triple); 1,769 on the v4 pair | ledger 08-27, 08-28 16:50 |
| the constant gate's share | 497 ms = 26% of the ceiling (gated_g9 on the v9 sequence); closed-loop same-session +957 ± 96 (t=10) vs always-fetch | ledger 08-28 17:08 |
| the decision is learnable from pre-decision state | out-of-fold policy 1,147 ms = **59%**; congestion features alone 51%, hit features alone 18%; 41–51% on two other pairs; 19% on the slow-state pair | `tools/gate_learnability.py`, ledger 08-28 16:50 |
| what carries the signal | with 4–6 requests in flight fetching wins +1,561 ms (71% of requests); with 7–8 it loses −6,972 ms; SSD-resident hits pay +850..+1,090 to fetch | same |
| why one constant cannot be right | value depends on load (sweep) and on the drive's service latency (121–163 ms fast vs 187–227 ms slow, risk 1) | ledger 08-28 12:35 |

## The controller (what "smarter" means here)

Per tier hit, choose **fetch** or **recompute** from a context vector measured at decision time:
`bytes_in_flight, requests_in_flight, ema_ttft_recent, hit_tier (GPU/DRAM/SSD), hit_bytes,
ssd_service_latency (EMA of the lookup wait, or the drive's await)`. Two actions; reward = the TTFT
of that request (assignable per request, arrives seconds later). Learner: a contextual bandit
(Thompson sampling over a linear model per action, or LinUCB), updated online inside the serving loop —
`bounded_fs_tier.py` already has the decision point (the 256 MB test); the learner replaces the test.
No long-horizon credit assignment in step 2; full RL only if step 2 leaves headroom that depends on
sequencing (fetching now hurting later requests).

## Steps, in order, each with its falsifier

| step | arms (GPU) | what it establishes | pre-registered outcome | falsifier |
|---|---|---|---|---|
| 0 offline (done 08-28) | none | learnable share of the ceiling | ≥ 40% | < 30% ⇒ lane stops, constant + adaptive rule only |
| 1 **adaptive rule** | 2 × 2.4 h, same session: fixed 256 MB vs cap set from `ema_ttft_recent` / utilisation (~20 lines + contract test) | the strongest *hand* baseline; also the instrumented arm that logs the context per hit for step 2 | adaptive beats fixed by +200..+600 ms (t > 3); reaches ~40–50% of the ceiling | adaptive ≤ fixed at t > 2 ⇒ the congestion signal is not usable online; step 2 still runs but must beat the fixed gate |
| 2 **contextual bandit** | 2 × 2.4 h, same session: adaptive rule vs bandit (context above, online updates, exploration ≤ 10% of hits) | the learned controller | bandit beats the adaptive rule by ≥ 300 ms (t > 3) and reaches ≥ 55% of the ceiling; p99 not worse | not ≥ 300 ms at t > 3 ⇒ contribution is "adaptive rule", reported as such |
| 3 slow-state robustness | 1 pair when the box is in the slow state (guard-detected) or under `power-saver` | does the controller adapt where the constant fails? | bandit's advantage over the fixed gate is larger in the slow state | smaller ⇒ the drive signal is not being used; feature ablation |
| 4 GQA side | Qwen: fixed vs bandit, 2 × 2 h | the controller must not hurt the model that pays for fetching | within ±150 ms of the fixed gate | < −300 ms ⇒ the controller is MHA-only and is scoped so |
| 5 full RL | only if step 2's residual (ceiling − bandit) depends on sequencing | — | — | — |

Strong baselines a reviewer will ask for, all in the step-2 comparison table: fixed gate · adaptive
rule · MTDS-style estimate rule (decline iff estimated load time > recompute time, nominal bandwidth;
resolved by arithmetic to "always fetch" on our hardware, ledger 08-28) · oracle (upper bound).

## Guards and honesty rules for every learned arm

- Same-session pairs only; the runner's same-state guard on both arms; check 9 at the end; both arms'
  lookup waits reported beside the delta; throughput reported beside TTFT (closed loop amplifies ~5×).
- Verify by effect: the learner must log its decisions and its parameter updates (a learner that never
  updates is a constant with extra steps); the pair is VOID if the update count is zero.
- The context must be *measured*, never estimated from nominal numbers — that is the sentence that
  separates us from MTDS.
- Pre-registration before any arm; falsifiers as above; results reported as measured.

## Cost and calendar

Step 1 ~5 h GPU (Sat evening, after the recovery test), step 2 ~5 h (Tue), step 3 ~3 h, step 4 ~4 h.
Code: adaptive rule ~½ day; bandit ~1½ days with tests; both are inside `bounded_fs_tier.py`'s
decision point plus a small learner module with contract tests. First learned result: Tue/Wed 09-01/02.
