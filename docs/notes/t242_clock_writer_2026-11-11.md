# T242 (CW), registered 11-11 before any arm: the clock writer on Llama-3.1-8B -- is the plain preload still punished on a busy drive once decision 1 runs at the current rate, and does a gate remove it?

The user, 11-11: "seems like we need to have busy workload to have some good results" and "ok, start the build now". Nothing runs before
the user has read this note (the launcher holds itself: logs/T242_HOLD).

## 1. Why this run (from the logs, ~/rlkv_ops/options/report.md; no engine time was used)
- Engine time = client TTFT - the admission wait of the rule's decision line: the seconds the arm itself spends on a request. The queue
  turns one engine-second into 4-8 s of TTFT. How long the other job wrote cannot inflate it.
- **Ten old heavy-writer sessions (old decision 1):** while the writer ran the plain preload cost +0.44 to +1.52 engine-seconds a
  request against decision 1 alone, and the drive gate removed it (-0.49 to -1.41), in 10 of 10. Over the whole run the gate was
  0.21-0.71 engine-seconds a request ahead of the plain preload in 10 of 10.
- **T241 (decision 1 with the fix, one session):** while the writer ran the plain preload cost nothing (2.34 against 2.32 s). But its
  writer was not equal (the same 430 GB took 252-460 s) and only 66 preloads moved bytes under it.
- So one question is open and decides whether any gate is worth more GPU time on this model: **with the fixed decision 1, is the
  plain preload still punished while the drive is busy?**

## 2. What changes: the other job is tied to the clock
- tools/cotenant_phases.sh, new MODE=clock (default behaviour of every earlier runner unchanged; tests/test_cotenant_phases.py):
  counted from the arm's first completed request, the writer starts at +300 s and +900 s and is stopped 360 s later each time. Not
  paced, no byte cap that matters.
- Every arm therefore meets the same 720 seconds of a busy drive, however fast it runs. (Old writer: until the arm's request mark --
  a slower arm got more writes. T241: equal bytes -- 252 to 460 s.) The fastest arm so far (decision 1, T241) took about 1,380 s from
  its first completion to its last, so both windows end (at +1,260 s) before any arm does; an arm whose end cuts a window is not banked.
- Nothing else changes: T241's runner, model, workload (hiloc4800), up to 16 offered, 1,000 requests, B = 4, CPU tier 4 GB a rank,
  the same code. No serving-path change.

## 3. Arms and sessions
| letter | arm |
|---|---|
| n | always-recompute |
| a | always-load (LMCache as shipped) |
| x | decision 1 at the current rate (T239's fix) |
| q | x + the plain preload (2 GB pinned) |
| j | x + the drive gate (T241's j: the gated timing choice + the drive gate, 2 GB pinned) |
| s | x + the throughput rule (T240's s, 2 GB pinned) |
Two sessions: k5 (forward), m5 (reverse). About 50 min an arm with its cool-down: about 5 h a session, about 10.5 h with the gate.
The estimate baseline (e) is not in this run; it joins the confirming sessions before anything goes to a results slide.

## 4. Checks before any prediction is read (an arm that fails one is not read)
- Banners and counters per arm as in T241 / T240 (the rule and the current rate in x q j s; the preload alone in q; the drive gate and
  the outcome gate in j; the rate rule and no wait-based gate in s; 2 GB pinned in q j s; LMCache's own knob in n and a).
- The writer (prediction E): two starts, two whole windows, each 360 s +- 5 s, starting at +300 s and +900 s +- 5 s; no window cut.
- Other users: the GPU keeper voids an arm if another user's process is on a GPU while it serves (11-11: this happened twice).

## 5. Predictions (per session; differences per request joined by id; +- = the 25-request block standard error)
A request is "under the writer" in an arm when its index lies between that arm's COTENANT ON and OFF feed counts; W = the requests
under the writer in both arms compared.
- **A -- the plain preload is punished while the writer runs:** q - x engine time on W >= +0.30 s.
  (Old sessions +0.44 to +1.52 with a standard error of 0.19-0.52; T241 +0.02.) NOT punished: <= +0.10 s.
- **B -- a gate removes it:** j - q or s - q engine time on W <= -0.30 s.
- **C -- goal 1 (TTFT, whole run):** j or s at least 0.5 s ahead of q and not behind x.
- **D -- goal 2 (TTFT, whole run):** x - n <= -1.0 s and x - a <= -1.0 s. (T241: -3.07 +- 0.62 and -6.24 +- 3.37.)
- **E -- the writer is equal:** section 4.
Where the thresholds come from: a session's standard error on these differences is 0.1-0.5 engine-seconds and 0.6-1.3 s of TTFT under
a heavy writer (T241 and the old sessions). 0.30 engine-seconds is the smallest old effect less one standard error; an effect under
about 0.5-1 s of TTFT cannot be shown by two sessions and will read UNCLEAR or NO ROOM SHOWN.

## 6. Outcomes (over the two sessions; tools/t242_analysis.py lm_k5 lm_m5)
| outcome | rule | what follows |
|---|---|---|
| PUNISHED + GATE REMOVES IT | A in both sessions, B for the same gate in both | goal 1 has room on a busy drive in a setting that is equal for every arm: a third session, then Qwen3-14B (35 % of its preloads did not pay) |
| PUNISHED, NO GATE REMOVES IT | A in both, B fails | the harm is real and our gates miss it: back to the logs of this run before any build |
| NOT PUNISHED | q - x on W <= +0.10 s in both | the fix protects the preload; no more GPU time on gates for this model; goal 1 becomes "one rule, never behind either fixed policy across models" (Llama-2 with the throughput rule) |
| UNCLEAR | anything else | the sessions disagree: report the noise and what a third session could resolve |
GOAL 1 HAS ROOM (C for the same gate in both sessions) and GOAL 2 HOLDS (D in both) are reported beside it.

## 7. What I expect, written before the run
NOT PUNISHED, about 60 %: T241's plain-preload arm met an unpaced writer for 450 s a start and its engine time under it equalled
decision 1's. GOAL 2 HOLDS. If so, the night still gives goal 2 two sessions in a setting equal for every arm and retires the gates
on this model with evidence.
**Added 11-11 22:00, before the launch -- T241's fifth arm (j, 21:29-21:54):** the fastest of T241's five arms (14.98 s; j - q
-0.56 +- 0.66 s, j - x -0.57 +- 0.33 s). In engine time with the writer running in both arms: q - x -0.17 +- 0.14 s (prediction A's
measure: NOT punished), j - q +0.11 +- 0.12 s. j's TTFT lead over q is its shorter writer (430 GB in 283 / 395 s against 454 / 456 s),
which the clock writer removes by design. My expectation moves to NOT PUNISHED, about 70 %; the bars above are unchanged.

## 8. Cost and risks
- About 10.5 h on both GPUs; 0.7-1.2 TB written an arm, 8-14 TB in all (wear 167 %, no faults).
- The box is shared: another user's GPU job stops the affected arm (it is voided, not banked) and the reading says which arms are missing.
- The clock mode is new: its tests cover the windows, an arm that cuts one, and bad arguments; the first arm's writer log is checked
  by hand at +11 minutes (window 1 ended after 360 s) before the night is left to run.

## AMENDMENT 2026-11-13, before any arm ran
The user, 11-13: "ok, go, start mistral now and chain the other two", "can we just run all the sessions so we don't need to re-run
something again, consider this as a final run".
- **A seventh arm, e:** the offline estimate (after Mooncake), with T245's constants for this setting (p 243 us, R_S 2,198 MB/s),
  between a and x. The three-baselines rule: this run's arm list left it for "the confirming sessions"; a final run carries it.
- **A third session, t4 (forward),** after k5 (forward) and m5 (reverse). About 50 min an arm with its cool-down: about 5.8 h a session,
  about 18 h with the gate.
- **Predecessor:** T247's FINISHED / NOT RUN marker (the estimate sessions), not T241's.
- **Launcher:** scripts/gated_t242b_launch.sh (own hold: logs/T242B_HOLD / logs/T242B_GO). The 11-11 launcher is armed and held and is
  left untouched; it stays on logs/T242_HOLD.
- **Predictions A-E and their outcome lines are unchanged,** read over the three sessions.
- **Added, F (not part of those lines):** x - e <= -1.0 s in every session and pooled (each session one weight) more than two
  standard errors below zero -> BEATS THE ESTIMATE; else NOT SHOWN AGAINST THE ESTIMATE. From T245 / T247's noise: one session's
  error against a load-everything policy is 3.3-3.9 s under the fixed-bytes writer; under the clock writer it is not yet known.
