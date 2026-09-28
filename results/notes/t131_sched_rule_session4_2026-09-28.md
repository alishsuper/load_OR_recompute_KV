# T131 -- T118 session 4: the scheduler-side rule against LMCache as shipped and K=4096, both models, two loads (banked 2026-09-28)

Runner `scripts/t118_sched_rule.sh <phase> z4`, launched into the idle box 10:55 (`scripts/gated_t131_launch.sh`, no marker); gate passed
alone 11:10; Llama 11:36-16:55, Qwen 17:22-19:27; `=== T131 FINISHED (worst runner exit 0) ===`. Ten arms, every effect gate PASS, no
Errno 28. Read with `tools/t118_analysis.py lm_z4 --phase {llama,qwen}`.

**Llama VALID, the fourth session of one sign. Qwen INVALID by the registration's band on the rule's prefill-cost reading -- an
estimator defect found by this session, with the decisions and the TTFT unaffected.**

## Llama-2 (six arms) -- VALID

* **(a) MET** -- rule - K=4096: anchor -587 ms mean (P50 +45, P95 -4,048); deep waiting -3,809 ms (P50 -1,875, P95 -9,265). Against
  shipped: -3,155 / -18,497 ms. Four sessions: anchor -498 / -799 / -589 / -587 (mean -618); deep waiting -3,787 / -3,634 / -4,190 /
  -3,809 (mean -3,855); the anchor P50 flat in all four (+39 / +19 / +8 / +45).
* **(b) MET** -- acted +443.4 s over 554 requests vs unacted +11.6 s over 12 at the anchor; +2,300 s over 546 vs -14.4 s over 16 under
  deep waiting.
* **(c) NOT MET** -- worst decision end to end 25.48 ms (four sessions: 26 / 38.75 / 29.33 / 25.48); p read 304 / 309 us per token.
* **(d) NOT MET** -- CPU reads 0 / 0 / 26 / 26 / 143 / 91, the same pattern as sessions 1-3.
* Decision mix: anchor 557 = 537 recompute / 8 cpu / 12 all (7 ties); deep waiting 553 = 531 / 6 / 16 (52 ties).

## Qwen2.5-7B (four arms) -- INVALID by the letter; the measurement stands

* TTFT: rule - shipped +16 ms at the anchor (3,671 vs 3,655), +22 ms under deep waiting (20,535 vs 20,513) -- the same tie as sessions
  1-3 (+6/+1, +9/+20, +13/-13). Decision mix identical to session 3 to the request: 0 recompute / 202 cpu-cut / 565 load-all at the
  anchor, 0 / 204 / 572 under deep waiting. CPU reads 3,233-3,296 on every arm ((d) MET).
* **INVALID:** the rule's prefill-cost reading `sched_p_us` ended at 808 / 788 us per token and the analysis reads 1,782 / 2,129 for the
  arms -- outside the registered 150-700 band. Sessions 1-3 read 342-372.

## The estimator defect (found here; the decisions never moved)

Per-decision `p_us` in both Qwen rule arms is normal (250-290) for the first 539 / 541 decisions and jumps IN ONE STEP to 2,346 / 2,337
at decision #540 / #542 -- the same request in both arms, `cmpl-rlkv000752` -- then decays as an EMA (0.9 per observation) to 808 / 788
over the remaining 235 decisions. Session 3 shows a smaller jump at the same request (272 -> 372, one observation of ~1,270 us per token);
session 4's single observation was ~21,000 us per token. Mechanism (`lmcache_hook/rlkv_sched_rule.py`, `_p_observe`): p is a per-request
wall over the tokens the GPU prefills for that request (prompt minus computed), averaged with alpha = 0.1; a request with a small
denominator (few tokens to prefill) whose wall spans a scheduler stall or an admission gap produces one enormous sample, and one sample
moves the EMA by an order of magnitude. The rule's own arithmetic at that lookup also took 5.5 ms (rule_us=5466 vs ~600 typical) in
session 4 and 3.0 ms in session 3 -- a stall at that step in both sessions. Why it did not change a decision: on Qwen the load wins at
p = 270 already, so a larger p only confirms load; the mix and the TTFT are identical to session 3. Why it matters: on the tier-bound
model a leak like this would push the rule toward loading when it should recompute. It did not occur in the Llama arms (p 304 / 309).

**Fix (T132, after the meeting, serving-path code with a test):** price only requests with at least a floor of tokens to prefill (a
chunk, 256), or replace the per-request EMA with a tokens-weighted mean over a window; log the per-request sample so a jump is
attributable; add the band check to the effect gate so a run is stopped, not merely marked INVALID at the end. Outline A2 gets its
caveat: "p is observable" holds when the estimator ignores requests too small to price.

## What four sessions license

Llama: four sessions of one sign at both loads; the mean of four rule - K differences -618 ms at the anchor and -3,855 ms under deep
waiting; the gain on the acted requests in all four; the anchor median flat in all four. Qwen: three valid ties, a fourth session whose
decisions and TTFT tie again but whose estimator reading fails the band -- reported as such, never folded into the mean.

## Log

Launched 10:55 into the idle box on the user's word; gate alone; Llama arms 65 min, Qwen 37; docs-only commits in cool-downs (12:25
BatchLLM full read). One stumble before launch: the watchdog's list was edited while it ran (the guard refused the commit) and a
pattern lookup killed my own shell twice; stopped by pid, committed, relaunched in the right order.
