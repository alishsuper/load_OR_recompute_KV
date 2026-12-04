# T241 (HW), REGISTERED 2026-11-11 before any arm: the heavy, decoupled writer on Llama-3.1-8B -- a pilot of the SETTING: does it have room for the two goals?

The user, 11-11: "ok, let's go with option A" -- after "let's be 100% careful about work we do (not just try and fail)" and the deep dive of
the same day (~/rlkv_ops/dive1111/findings.md; the draft the user read: ~/rlkv_ops/dive1111/pilot_prediction_draft.md). Nothing launches
on this registration alone: the launcher holds itself (logs/T241_HOLD) until the user has seen it.

## 1. Why
- Under the paced writer of T238-T240 (800 MB/s) a preload still reads at 180-650 MB/s (quiet drive: 1.8-2.0 GB/s). Nothing punishes
  preloading, and a gate has at most 0.3 s to gain over the plain preload (the composite of each phase's best decision-2 arm is 0.10 /
  0.28 / 0.00 s ahead of it in r8 / s8 / z8). T238-T240 could not show goal 1.
- Under the old unpaced writer a preload read at 36-48 MB/s, and both goals' comparisons had one sign in ten sessions on four models
  (decision 1 against the best fixed policy -1.46 +- 0.26 s; the drive gate against the plain preload -2.71 +- 0.43 s, 10 / 10). But that
  writer ran until the arm reached a request mark: slower arms got more writes (r = +0.97), which is why the sizes disagreed between
  sessions.
- Never run: a writer that is unpaced AND decoupled from the arm, with decision 1 at the drive's current rate (T239's fix, which removed
  the sticking after the writer that decided the old sessions' after-writer phase).

## 2. The setting: ONE change against T240
Llama-3.1-8B TP=2, hiloc4800, up to 16 offered, B = 4, 1,000 requests, 4 GB CPU tier a rank -- T238-T240's. The other job starts at
completions 250 and 750 (as now) and writes a FIXED 430 GB each time (as now: a byte cap, never cut by the arm; the driver's fixed mode),
but NOT paced: rate `max` (T238-T240: 800 MB/s to 320 GB). At the old writer's ~0.95 GB/s that is ~450 s a start, the length of a
fast arm's 250 requests.

## 3. Arms: ONE session (i5, forward), five arms, about 4.5 h with the gate
| letter | arm | env | why it is in |
|---|---|---|---|
| n | always-recompute | ENV_N, as T238 ran it (LMCache's min_retrieve_tokens 8192) | the floor under the writer; the old decision 1 lost 1.9 s to it in the writer phases on the Llamas |
| a | always-load | ENV_A, as g6 / h6 ran it (LMCache as shipped: no rule, no probe, no preload) | not run since the writer changed; 38-39 s under the old writer |
| x | decision 1 at the current rate | T239's / T240's ENV_X | the candidate decision 1; never run under a heavy writer |
| q | x + the plain preload | T240's ENV_Q (at arrival, pinned share 0.5, no fit, no gate) | goal 1's comparator |
| j | x + arm d's env, 2 GB pinned | T239's ENV_J with RLKV_PREFETCH_PIN_FRAC 0.25 -> 0.5, nothing else | the decision-2 version ahead of the plain preload in 10 / 10 old sessions, with the plain preload's memory (T240: the second GB is worth 0.43 s to the rule) |

Arm j is arm d as it always ran -- the gated timing choice (T202: the fit at the full rate, whole hits, the outcome gate with window 8)
plus the drive gate (no preload while the drive's measured wait is over 500 ms) -- on decision 1 at the current rate. "The drive gate"
on the slides is this arm; the outcome gate is part of it and stays.
Not in: the old decision 1 (T239 carries x against it), the estimate, E2 and the throughput rule -- for the re-run, if the setting has room.
No serving-path change: T239's code; the co-tenant driver already takes `max` and a byte cap in fixed mode; one new env combination
(arm j's pinned share), checked by the treatment preflight together with always-load's env and the writer's three values.

## 4. The predictions, written before the run
Differences are per request joined by id, in seconds; writer phases = requests 250-499 and 750-999; from the four Llama-3.1 old-writer
sessions (g6, h6, q7, q8), T239 and T240.

| # | what | predicted | from |
|---|---|---|---|
| P1 | the stress is back: median read speed of arm q's preloads in the writer phases | under 100 MB/s (old: 36-48; paced: 180-650) | serve logs, RLKV-PF-W, rank 0 |
| P2 | the writer is equal for every arm | each start 430 GB +- 2 %, two an arm, no overlap; seconds a start within 15 % of each other over all ten starts | co-tenant logs |
| P3 | always-load is far behind: a - x, whole run | at least +5 s (old: +21 s) | the pooled old sessions |
| P4 | the fix un-sticks under the heavy writer: RESUME in x, q and j | 10 or fewer each (T239: 2-14; before the fix, old writer: 31-115) | T239's measure |
| P5 | decision 1 no longer loses the writer phases to always-recompute: x - n there | at most +1.0 s (old decision 1: +1.9 s) | finding 11 |
| P6 | the plain preload is punished in the writer phases: q - x there | at least +1.0 s (old: +1.0 to +15.7 s, 8 / 8 phases) | m2.py |
| P7 | the drive gate is not: j - x in the writer phases | at most 0.0 s (old: -0.21 to -0.79 s, 8 / 8) | m2.py |
| P8 | goal 1's comparison: j - q, whole run | at most -1.0 s (old: -0.48 to -4.98 s) | the pooled old sessions |
| P9 | goal 1's other half: j - x, whole run | between -0.9 and -0.2 s (old Llama: -0.63 +- 0.12) | the pooled old sessions |

**It is ONE session.** One session's standard error on a whole-run difference is 0.2-0.5 s for arms without a plain preload and up to
1.5 s with it. P8 (at least 1 s, expected 2-5) is readable; P9 is NOT -- its expected size is about one standard error, and one session
reads its sign only, weakly. The reader prints a block-bootstrap standard error (25-request blocks) beside every difference.
This pilot does not decide a goal. It decides whether the setting is worth the two-model re-run.

## 5. The checks before any prediction (an arm that fails one is not read)
n: no rule, min_retrieve_tokens 8192. a: no rule, no probe, no preload, min_retrieve_tokens 0. x: "SCHED RULE ACTIVE" and "SCHED CURRENT
RATE ACTIVE", no preload. q: + "PREFETCH AT ARRIVAL ACTIVE", no lever, rule or gate, 2 GB pinned. j: the drive gate and the outcome gate,
no rate rule, no gate v2, 2 GB pinned. Every arm: two writer starts, each 430 GB +- 2 % (the runner does not bank an arm without them).

## 6. What each outcome means (the reader prints one of these)
- **ROOM** -- P1, P2, P6 and P8 hold: the setting has room and equal writes. Then, and only then, size the two-model re-run in it
  (Llama-3.1-8B + Qwen3-8B, 3 sessions, random arm order, bars = the sign in every session + a pooled interval).
- **NO STRESS** -- P1 fails (the drive stays usable): an unpaced writer with a byte cap is not the old stress. Stop, back to the logs.
- **UNEQUAL WRITES** -- P2 fails: the writes are equal in bytes but not in time; a rate floor is needed. Stop.
- **NO ROOM FOR GOAL 1** -- P1 and P2 hold but P6 or P8 fails: the old lead over the plain preload came from the coupling, not from the
  drive's state. Goal 1 has no setting on this drive with these hits; the user hears it before anything else.
- **DECISION 1 FIRST** (added to any of the above) -- P4 fails (RATE_NOW does not hold under the heavy writer) or P5 fails (decision
  1's own writer-phase loss stays: its probes and loads at ~45 MB/s are the next thing to read).
- **NOT READABLE** -- an arm a prediction needs is missing or did not run as registered.
P3, P7 and P9 are reported with the others and do not enter the outcome line.

## 7. Cost and risk
- Engine: ~4.5 h (five arms of 25-45 min; always-load under the heavy writer is the long one). Drive: 2 x 430 GB x 5 arms = 4.3 TB
  (wear 166 %, spare 99 %, no media errors; the user, 10-15: keep going).
- A second start that finds the first still writing waits for it (the driver logs OVERLAP and the reader fails P2): possible only if an
  arm serves 500 requests in less than a start's ~450 s -- no arm has.
- Logs added on 11-11 (the user: "more logs, more information"): logs/gpu_state.csv every 10 s -- GPU temperature, clocks, power,
  utilisation, other users' CPU share, GPU memory held by a foreign process; the reader prints them per arm.

## 8. How it runs
scripts/gated_t241_launch.sh waits for T240's FINISHED marker, then for logs/T241_HOLD to go (it creates the hold at arming unless
logs/T241_GO exists: `touch logs/T241_GO; rm logs/T241_HOLD` launches), then the chain gate (drive probe + full suite), then
scripts/t241_heavy_writer_llama31.sh llama31 i5 forward. Read with `tools/analyze_heavy_writer_llama31.py lm_i5`. After the last arm: the result note,
the slide, and the deep dive (standing order of 11-11).

## Addendum, registered 11-11 22:15 before any new arm: two more sessions (the user: "go")
Session i5 (five arms, the fifth three hours after the others): the full system j is the fastest arm (14.98 s; j - q -0.56 +- 0.66 s,
j - x -0.57 +- 0.33 s) -- under two standard errors, one session. The same runner, setting, arms and writer (430 GB a start, not paced)
run twice more: **g5 (reverse order), h5 (forward)**. Nothing else changes; no code changes.
How the setting is read from now on: the other job has a FIXED AMOUNT OF WORK (430 GB a start). How long it keeps the drive busy
(252-460 s in i5) is then an outcome of the arm, not a fault of the design: in i5 the arms that read the drive while it wrote
(always-load, the plain preload) kept it busy 420-460 s, the others 252-395 s. P2 of the pilot (equal seconds) is not read again.
Predictions for the new sessions (whole-run TTFT per request joined by id; a session's standard error: j - x 0.33 s, j - q 0.66 s, x - n 0.62 s):
- **R1 (each new session):** j - x <= 0 and j - q <= 0.
- **R2 (the three sessions pooled, each session one weight):** j - x <= -0.30 s and more than two standard errors below zero.
- **R3 (pooled):** j - q below zero by more than two standard errors.
- **R4 (each new session), goal 2:** x - n <= -1.0 s and x - a <= -1.0 s.
- **Reported, no bar:** every arm's whole-run spread over the three sessions; the writer's seconds a start per arm; engine time by the
  writer's true state.
Outcome: **REPLICATES** if R1 holds in both new sessions and R2 and R3 hold (goal 1 on three sessions in this setting);
**AHEAD OF DECISION 1 ONLY** if R1's j - x half and R2 hold but R3 does not (the full system beats decision 1 alone and ties the plain
preload); **DOES NOT REPLICATE** if j is behind x in either new session; anything else INCONCLUSIVE. Goal 2 is reported beside it.
Expected by the author: R1's j - x half about 65 %, j - q about even; R4 holds.
