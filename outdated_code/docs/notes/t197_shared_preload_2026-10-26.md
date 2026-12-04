# T197: the wait used on a shared drive -- the preload with another job writing to the SSD, Llama-3 (registered 2026-10-26, before any arm ran)

## Why

Part 2's claim: "the wait before admission can hide a load, and the rule uses it only where loading pays". The second half is shown
per model (T185: Llama-3 gains 0.61 s, Qwen2.5 has nothing to hide; T193: Llama-2's loss held to 0.13 s), always on a quiet drive.
Part 1's strongest slide (14) shows the load-or-recompute choice following the drive within one run when another job writes to it.
This is the same test for the preload: while the job writes a load from the drive takes seconds (T178, Llama-3: LMCache as shipped
23.3 s a request against never-load's 6.8 s), so preloads started then only crowd the drive; while it is quiet a preload pays as at the
busy load. The user, 10-26, offered three runs to make part 2 stronger: "All three". This is the second.

## The design: `scripts/t197_shared_preload.sh llama3 <suffix> [forward|reverse]`

T195's runner (T178's design) verbatim except the named lines (`tests/test_t197_shared_preload.py` diffs it): Llama-3-8B TP=2, the
busy load (B = 4, up to 8 offered), 1,000 requests, `hiloc4800T3L`, the page cache evicted, the co-tenant writer at full speed on
completions 250-499 and 750-999, our copy in every arm. Every arm is the rule + its one-chunk probe every 15 s (T178's tz):

| arm | treatment |
|---|---|
| `lm_<sfx>tz_s8b4` | the rule alone |
| `lm_<sfx>tp_s8b4` | the rule + the plain preload at arrival (T185's env) -- never says no |
| `lm_<sfx>to_s8b4` | the rule + the gated timing choice (T193's env: T187's fit at the full rate, whole hits, + the outcome gate) |

**T195's read fix, by a rule set now:** every rule arm carries `RLKV_SCHED_READ_AFFINE=1` only if T195 CONFIRMED both its bar 1 (the
rule follows the drive back) and its bar 2 (no cost while the job writes); otherwise none does. The launcher reads T195's two verdict
lines from `logs/t195_launch.log`, exports the decision to the runner and writes it in its own log before any arm.

Sessions **i4 (cells forward) and j4 (reverse)** -- names no file carries. Launcher `scripts/gated_t197_launch.sh`, after T196's
FINISHED marker and T175's answer check on Llama-3. No serving-path change.

## The bars -- `tools/t197_analysis.py lm_i4 lm_j4`

Means of TTFT per phase, ms; "writer on" = completions 250-499 + 750-999, "quiet" = the rest (T155b's phases).

1. **The choice does not preload into a saturated drive:** CONFIRMS if (o - z) with the writer on <= +300 ms in both sessions; REFUTES
   if > +300 in both; INCONCLUSIVE otherwise.
2. **... and preloads on the quiet drive:** CONFIRMS if (o - z) on the quiet drive < -300 ms in both sessions; REFUTES if >= -300 in
   both; INCONCLUSIVE otherwise.

Reported beside, never judged: the plain preload's (p - z) per phase, the whole-run means, the timing choice's share preloaded and its
gate, the preload's counters.

**Expectation, stated before the run:** (1) CONFIRMS -- under the writer a preload reads at a saturated drive's rate, the fit's
measured promotion rate falls and the outcome gate closes as started preloads miss their admission. (2) CONFIRMS if the choice
re-opens within the quiet phases; the risk is the second quiet phase, where T178's rule never came back (the probe's fixed cost read
as a slow drive, T195), and where the gate's window of 20 outcomes may still hold the writer phase's misses -- the exploration slot
(one request in eight) is what re-opens it. Beside: the plain preload expected to lose with the writer on (it starts every preload into
the saturated drive) and to gain on the quiet drive.

**Valid per arm:** T155b's conditions (the writer ran both phases, >= 50 GB) and the copy fix's banner; the rule and probe banners;
the preload's banner in p and o, the outcome gate's in o; the effect gate's in-run checks.

## Cost and schedule

Six arms of 1,000 requests, about 6.5 hours with the cool-downs (T178: 13:51 to 20:00); drive writes about 10 TB (the writer at full
speed and the KV) on a drive at 120 % of its rated wear with no faults (the user: run on, report any SSD issue at once). After T196
(ends about 18:00 Mon 10-26): about 18:45 Mon to 01:30 Tue.

## On the slide

A row on slide 18, or a main slide beside slide 14 if the result earns it: the preload's choice following the drive within one run.
