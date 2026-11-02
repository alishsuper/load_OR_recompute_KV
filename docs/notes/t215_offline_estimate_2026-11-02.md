# T215: the offline-estimate rule, after Mooncake's Algorithm 1 -- the closest named prior rule beside ours on slide 14 (registered 2026-11-02, before any arm ran)

## Why

Prof. Du asked on 11-02 what separates our work from Mooncake. Mooncake's paper (arXiv 2407.00079, FAST'25) compares only with vLLM; its
Algorithm 1 chooses load over recompute "if the estimated additional prefill time is shorter than the transfer time", the prefill time from
"a polynomial regression model fitted with offline data" and the transfer time from a bandwidth estimate: nothing is read at the hit. The
user, after the answer: "put this on slide 30"; then "let's go for three models, let's run overnight". Slide 14 gets a fourth column: the
same decision priced from constants fitted before the run, so "measured at the hit" is the one thing that separates the two rules.

## The design (`scripts/t215_offline_estimate.sh` = `scripts/t213_llama2_cells.sh` verbatim except the named lines; `tests/test_t215_offline_estimate.py` diffs it)

- The serving-path change, `lmcache_hook/rlkv_sched_rule.py`: `RLKV_SCHED_OFFLINE=1` prices the rule's three cuts from constants --
  `RLKV_SCHED_OFFLINE_P_US` (the prefill cost), `_RS_MBPS` (the drive's read rate), `_WS_MS` (its queue wait; 0 here: Mooncake's transfer
  estimate has no queue term), `_T0_MS` (a read's fixed cost; 60 ms, T195's quiet fit), `_RC_MBPS` (0 = the host link). The worker's
  measured terms are logged beside each decision (`off=1 mp_us= mrS_mbps= mwaitS_ms= mt0S_ms=`) and never used. The tier split, the cut
  sizes and the tie rule are the rule's own. Off by default; the banner `SCHED OFFLINE ESTIMATE ACTIVE` carries the constants; the effect
  gate checks that every decision was priced from them (`sched_offline_decisions` = `sched_decisions`, every line at the banner's p_us).
- The constants, fitted before the run from the banked rule runs of the same cell (`slides/11092026/data/breakdown14.json`, two-run means):

  | cell | p (us/token) | R_S (MB/s) |
  |---|---|---|
  | Llama-2, up to 8 / 32 | 282 / 277 | 2,530 / 3,307 |
  | Qwen2.5, up to 8 / 32 | 268 / 271 | 11,786 / 9,458 |
  | Llama-3, up to 8 / 32 | 251 / 238 | 3,503 / 3,461 |

  The most favourable fit the comparator could have: its prefill cost and bandwidth are right on average for that very cell. What it lacks
  is the state at the hit -- the drive's queue wait (1.3-1.8 s on Llama-2 under the run's own stores) and the live prefill cost.
- Per session one model at one load, two arms: `z` the rule alone, `e` the offline-estimate rule (`$RULE_ENV_P $OFF_ENV`). Sessions e8
  (forward) and f8 (reverse) at up to 8 on the three models, then g8 and h8 at up to 32: the busy column first, both runs, so the morning
  has three models; `logs/T215_HOLD` between sessions stops the chain.

## The reading -- `tools/t215_analysis.py`

Per request joined by id, d = e - z, ms, per model and load:
(1) Llama-2: "the estimate loads where the state at the hit says recompute, and pays" -- CONFIRMS if d > +300 ms in both sessions;
    REFUTES if d <= +300 in both; else INCONCLUSIVE.
(2) Llama-3, Qwen2.5: "the estimate is right there, and ties the rule" -- CONFIRMS if |d| <= 300 ms in both sessions; REFUTES if
    |d| > 300 in both; else INCONCLUSIVE.
Reported beside: decisions by class per arm; the estimate's mean priced load time against the queue wait the worker measured at the same
hits; the two means; the queue wait per arm. Expectation: (1) CONFIRMS at both loads (as shipped, which loads every hit, sits +3.2 s at 8
and +21.5 s at 32 behind the rule on slide 14); (2) CONFIRMS everywhere (every hit loads under both rules there). Fails if (1) REFUTES
(the queue wait is not what separates the rules on Llama-2) or (2) REFUTES (the constants mis-price a cell the live terms price right).

## Cost and schedule

24 arms (12 pairs): Llama-2 ~45 min an arm, Qwen2.5 ~35, Llama-3 ~20, plus ~20 min between arms; the busy column (12 arms) ~10 h from
the launch on the night of 11-02, the overloaded column (12 arms) ~11 h after it. Nothing else runs meanwhile; D follows.

## On the slide

Slide 14 of the 11-09 folder gains a column, "an offline-estimate rule, after Mooncake's Algorithm 1", never "Mooncake" (theirs picks a
prefill instance over a network; this keeps only its load-or-recompute core on one box). Slide 14_1 gains, per cell, the estimate's priced
load time against the measured queue wait at the same hits: the why.
