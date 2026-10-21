# T184: another job writing to the same SSD, on Llama-2 -- T168 / T178's design on the third model (registered 2026-10-21, before any arm ran)

The user, 10-21, on slide 6 ("A second writer on the same SSD: the rule beats both fixed policies on two models"): "do we need
llama-2 results here?" -> T184 proposed -> "sounds good". Slide 6 shows Qwen2.5 (T168, one GPU) and Llama-3 (T178, two GPUs); the
design was never run on Llama-2.

## The design, unchanged

`scripts/t184_llama2_cotenant.sh llama <suffix> [order]` -- T178's runner VERBATIM except the named lines (tests/test_t184_cotenant_llama2.py
diffs it): the phase (llama: Llama-2-7B, TP=2 on the same two RTX 3090s as Llama-3, T167's line), the prefill fallback (T167's
constant, 300 us per token), the workload (hiloc4800L), the arm letters (l), the names. Three arms per session at the busy load
(stoch_a, up to 8 offered, B = 4), 1,000 requests, the page cache evicted, RLKV_FUSED_COPY_FIX=1 in every arm:

| arm | policy | env |
|---|---|---|
| `<sfx>ln_s8b4` | never-load: LMCache's own threshold at the context (LMCACHE_MIN_RETRIEVE_TOKENS=8192) | nothing of ours decides |
| `<sfx>la_s8b4` | always-load: LMCache as shipped, every hit loaded | no rule |
| `<sfx>lz_s8b4` | the rule + its one-chunk probe, deciding at each hit from the measured rates | T168's env |

The co-tenant (tools/cotenant_phases.sh, T155a's writer, unpaced, on the same drive) is switched by the arm's own progress: off for
completed requests 0-249, on for 250-499, off for 500-749, on for 750-999; each writer phase capped at 1,500 GB. Sessions a0 (cells
forward) and b0 (cells reverse); names unused on this drive (the launcher checks).

Launcher `scripts/gated_t184_launch.sh`: after T182's FINISHED marker (the 10-20 order T179 -> T181 -> T183 -> T180 -> T182, then
T184), the quiet point, the chain gate (the full suite) with its responder, then the two sessions; honours logs/T184_HOLD and
logs/T184_RESUME. Reader `tools/t184_analysis.py lm_a0 lm_b0`.

## The bars, set before the run

Per request joined by id, ms; the BETTER fixed policy in a session is the one with the lower mean TTFT over the whole arm.

* **(1) The rule matches the better fixed policy:** CONFIRMS if (the rule - the better) <= +300 ms in both sessions; REFUTES if
  > +300 ms in both; INCONCLUSIVE otherwise.
* **(2) The rule beats the worse fixed policy:** CONFIRMS if (the rule - the worse) < -300 ms in both sessions; REFUTES if >= -300
  in both; INCONCLUSIVE otherwise.

These are T167 / T177's bars, not T155b's single d (the rule beats BOTH by 300 ms). **Why:** on Llama-2 loading never pays at the
busy load (slide 4: 688 us per token to load against 275 to recompute; T175 d = +1,029 / +1,785 ms), so the rule should recompute
in both phases and sit next to never-load, which is the better fixed policy on the quiet drive too (T167: 7.74 against 10.93 s).
T155b's d would then read near zero and fail its bar for the right reason. T155b's d is reported beside T168's (-1,364 / -1,276)
and T178's (-531 / -543), not judged.

**Expectation, stated before the run:** bar (1) CONFIRMS (a tie with never-load within 300 ms); bar (2) CONFIRMS (always-load
collapses while the other job writes, as on both other models: 13.1 s slower on Qwen2.5, 16.5 s on Llama-3); the rule's decisions
recompute in both phases. A surprise would be the rule LOADING in the quiet phase on Llama-2 (slide 4 says it should not) or the
tie failing (the probe's cost on 512 KB per token).

## Validity, per arm

T167's checks (>= 900 answers, the fix's banner, never-load at 8,192, as shipped without the rule) AND T155b's (the writer ran in
both of its phases, the device served the loads; tools/t155_analysis.problems with the letter l read as T155b's q). An arm the
effect gate stops is void; a session with a void arm is INVALID and judged on the other session alone only as INCONCLUSIVE.

## Reported, not judged

Each arm's mean TTFT in the writer's phases and the quiet ones and over the whole arm; the rule's decisions per phase; the writer's
bytes; the device's reads; the per-request differences joined by id. For the deck: slide 6 gains a Llama-2 block (one row per policy,
the mean of the two runs, as the other models), and the closing slide's queue drops the row.

## Cost

About 6 h on both GPUs (T178 took 5.7 h), and heavy drive writes (the other job writes at full speed for half of each arm; T178's
chain wrote about 15-20 TB). The drive is at 107 % of its rated wear with no faults; the user, 10-15 and 10-18: run on, report any
SSD issue at once.
