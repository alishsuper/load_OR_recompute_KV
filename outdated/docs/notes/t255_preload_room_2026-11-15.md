# T255 (PR), registered 11-15 before any arm: more CPU memory for preloads on Llama-3.1-8B -- BUILT AND HELD (after T256)

The user, 11-15: "if we keep CPU with 2gb for preload, what will happen if that 2gb is busy?" -- "can you add this task into queue? i
think we can do it after Monday" -- ~19:45 "i feel like the task 11 is very important one, please add it after the task 5" -- then
"just make it the task 7, and task 6 will be busy CPU task". So: built, registered, HELD; its launcher (scripts/gated_t255_launch.sh,
started by hand, not armed) waits for a new end marker of the busy-CPU run (T256) and runs only on the user's word (logs/T255_GO).

## 1. The question
A preload moves a waiting request's cached prefix from the SSD into CPU memory and pins it until the request is admitted. The pinned
share is RLKV_PREFETCH_PIN_FRAC 0.5 of the CPU tier: 2 GB of 4 GB a rank. When it is full the promoter stops (pf_no_room) and the rest
of that prefix stays on the SSD; decision 1 then loads it or recomputes at admission. CachedAttention makes room instead (it evicts
what no waiting job needs; 128 GB of host memory). Does decision 2 gain from 4 GB pinned of an 8 GB tier?

## 2. The case from the logs (zero engine time: `tools/analyze_preload_cpu_room.py --case ARM ...`, 11-15)
Arms that already ran at 4 GB a rank, 2 GB pinned, 1,000 requests each. "Cut short" = a preload that promoted fewer chunks than its
request had on the SSD (rank 0's lines); pf_no_room is the promoter's own count of the no-room stops.

| arm (setting) | pf_no_room | preloads | completed | cut short | then loaded from the SSD | priced load time, s | recomputed | all in CPU |
|---|---|---|---|---|---|---|---|---|
| lm_i5 j (T241, heavy writer) | 101 | 368 | 267 | 101 | 85 | 36.6 | 11 | 4 |
| lm_g5 j | 98 | 396 | 301 | 95 | 81 | 31.9 | 8 | 5 |
| lm_h5 j | 92 | 317 | 225 | 92 | 72 | 39.8 | 16 | 3 |
| lm_k5 j (T242, clock writer) | 105 | 383 | 278 | 105 | 99 | 50.0 | 2 | 4 |
| lm_m5 j | 69 | 327 | 258 | 69 | 65 | 26.9 | 3 | 1 |
| lm_t4 j | 44 | 269 | 225 | 44 | 35 | 14.8 | 7 | 2 |
| lm_k5 / m5 / t4 s (the rate variant) | 96 / 102 / 103 | 389 / 387 / 387 | 286 / 278 / 282 | 103 / 109 / 105 | 95 / 100 / 98 | 41.2 / 46.2 / 43.8 | 3 / 5 / 3 | 5 / 4 / 4 |
| lm_i5 / g5 / h5 q (preload every hit) | 228 / 255 / 265 | 549 / 623 / 579 | 340 / 364 / 322 | 209 / 259 / 257 | 107 / 122 / 129 | 16.7 / 25.0 / 17.6 | 89 / 109 / 110 | 5 / 18 / 8 |

So in the heavy-writer setting a quarter to a third of arm j's preloads are cut short for room (92-101 of 317-396), and 72-85 of
those requests then load the rest from the SSD at admission, for 32-40 s of priced load time a run.
* The direct bound: 32-40 s over 1,000 requests = 0.03-0.04 s a request.
* That is too low a bound, because a load at admission holds the engine (LMCache 0.5.4's retrieve is blocking) and every waiting
  request waits with it. Measured in the same sessions: arm j hides about 112 s of priced loads that arm x pays (x 192 s, j 80 s in
  lm_i5) and is 0.53 s a request faster (15.15 against 15.68, three sessions) -- about 4.7 ms a request per second of load hidden.
  At that rate, hiding the 32-40 s that the cut-short preloads leave is worth about 0.15-0.19 s a request; the ceiling, if the
  whole closed-loop queue scaled with the engine's held time (36 s of a 1,381 s run), is about 0.4 s.
* The footprint (the tier-footprint lesson): at 4 GB a rank decision 1's hits are almost never in CPU memory by themselves (lm_i5 x:
  774 of 775 hits had chunks on the SSD; 117 of 13,403 hit chunks in CPU), so a tier twice as large is not expected to take the SSD
  off the path: x at 8 GB should read close to x at 4 GB, and the effect gate's "whole loads are timed" check still has SSD loads.
* The cost side (T211, 11-01): pinned preloads starved LMCache's stores when they could pin too much; the share stays 0.5, and the
  reader counts the store path's waits ("No eviction candidates") per arm.

## 3. The setup: T241's, with the named changes
T241's runner, model (Llama-3.1-8B), workload (hiloc4800T3L, 1,000 requests, up to 16 offered, B = 4), tiers on the Crucial, and the
other job (430 GB a start at completions 250 and 750, not paced, fixed work) -- the setting whose noise is known. Named changes
(scripts/t255_preload_room_llama31.sh): the arm list, and the CPU tier per arm (LMCACHE_MAX_LOCAL_CPU_SIZE). No serving-path change:
the pinned cap is tier x share in lmcache_hook/rlkv_prefetch.py (2.0 GB of 4, 4.0 GB of 8; the preflight asks the banner for both).

Four arms, ONE session, in this order (forward):
| arm | name | policy | CPU tier a rank | pinned cap |
|---|---|---|---|---|
| x4 | lm_t1vx_s16b4 | decision 1 | 4 GB | -- |
| j4 | lm_t1vj_s16b4 | decision 1 + decision 2 (the drive gate; today's) | 4 GB | 2 GB |
| x8 | lm_t2vx_s16b4 | decision 1 (the control for the larger tier) | 8 GB | -- |
| j8 | lm_t2vj_s16b4 | decision 1 + decision 2 | 8 GB | 4 GB |

The 8 GB arms carry their own session prefix (lm_t2) so that every tool that reads an arm by its letter (the effect gate, the arm
verdict, T241's reader) works unchanged; lm_t1 and lm_t2 were unused on 11-15 (lm_p4, the first choice, was taken by an October session). Memory: 8 GB x 2 ranks = 16 GB pinned + 27 GB of
weights against tools/check_mem_budget.py's ceiling (60 % of about 167 GB available); the engine's cgroup stays 120 G.
Not in this run: always-recompute, always-load, the estimate and the plain preload (the question is inside decision 2; the three
baselines stand in the three-model result). Order effects are not controlled with one session.

## 4. The reading and the bars (tools/analyze_preload_cpu_room.py; written before the run)
Per request joined by id over the whole run, +- the 25-request block standard error:
* G = (j8 - x8) - (j4 - x4): what decision 2 adds at 8 GB a rank minus what it adds at 4 GB a rank. Negative = more room helps.
* Described, no bar: j4 - x4, j8 - x8, j8 - j4, x8 - x4; per arm pf_no_room, the pinned peak, preloads completed / cut short, what the
  cut-short requests did at admission and their priced load time, the store path's waits.
Noise: a session's j - x carries about +- 0.35 s in this setting, so G carries about +- 0.5 s with one session.
Prediction: G about -0.15 to -0.2 s (section 2), at most about -0.4 s; pf_no_room in j8 well below j4's 92-101; x8 within the noise
of x4. With a standard error of 0.5 s, ONE session is expected to read NO MEASURABLE DIFFERENCE on G even if the prediction is
right; three sessions (about +- 0.3 s) would not resolve 0.2 s either. What one session CAN show is the mechanism (the counters) and
whether the effect is far larger than the logs suggest, or whether more pinning costs the store path (T211).

Outcome: MORE ROOM HELPS (G more than two standard errors below zero) / MORE ROOM HURTS (more than two above) / NO MEASURABLE
DIFFERENCE (within two) / NOT READ (an arm failed a check) / RUNNING (an arm is missing).
Checks per arm: T241's banners and writer (two starts, each 430 GB +-2 %); the serve log shows the registered CPU tier; arm j's
banner states its pinned cap and its pinned bytes peaked above 0 and at most the cap (T249's amended form).

## 5. Cost
About 2.5-3 h for four arms plus the launch gate's 40 minutes; both GPUs; about 0.86 TB of the other job's writes an arm, about
3.5 TB in all, on the Crucial at 177 % of its rated wear (0 media errors on 11-15).

## 6. State and open points
BUILT 11-15 (runner, launcher, reader, tests), nothing run, launcher not armed, not in the watchdog's list; HELD for the user's word,
after the busy-CPU run (T256).
* A cheaper first step that needs no engine: section 2's table already bounds the gain; the user may decide from it.
* If it runs and reads NO MEASURABLE DIFFERENCE with pf_no_room near zero in j8, the 2 GB cap is not what limits decision 2 here.
* The alternative design (not built): make room by evicting what no waiting request needs, as CachedAttention does -- a serving-path
  change.

## 7. Amendment before the start (11-15, about 22:45)
The user, 11-15, on decision 2's rate variant (the throughput rule: a preload starts only if it pays, fits and leaves headroom at the
SSD's current read rate; no fixed wait threshold): "yeah that's a right experiment and the right logic"; and to "the natural follow-up
is to repeat step 7 with the rate variant": "yeah do it for step 7". Nothing had run; the launcher was armed and waiting for T256.

- SEVEN arms, one session, in this order so that the rate variant's comparison completes first: x4 s4 x8 s8 q4 j4 j8.
  (The seventh, about 23:00 -- the user: "we can run decision 1 + preload run for step 7 too if it can help later for step 9 to
  have less sessions": q = decision 1 + the plain preload, ENV_Q as T241 ran it, pinned share 0.5, at 4 GB a rank only, arm lm_t1vq.)
  x = decision 1; s = decision 1 + decision 2's rate variant (ENV_S, as T242 and T256's arm s run it: T187's timing env with the
  pinned share 0.5 and the throughput rule re-priced every 4 chunks; no drive gate, no outcome gate); j = decision 1 + decision 2
  as on the main slides (the drive gate). Arms lm_t1vx, lm_t1vs, lm_t1vj at 4 GB a rank (2 GB pinned), lm_t2vx, lm_t2vs, lm_t2vj
  at 8 GB a rank (4 GB pinned); lm_t1vq at 4 GB a rank. The three new names are unused in results/prefetch_ceiling and logs (checked by hand: the launcher's
  own collision check lists the first four names only and was not edited, since it is running).
- The preflight asks arm s's banner too for "pinned at most 2.0 GB of the 4 GB tier" and "4.0 GB of the 8 GB tier" (confirmed
  without an engine at both sizes, with "PREFETCH RATE RULE ACTIVE" and no gate banner beside it).
- Readings, each rule by itself: G = (j8 - x8) - (j4 - x4) as registered, and G_s = (s8 - x8) - (s4 - x4), the same bars and the
  same four outcomes (outcome_s). G_s is read as soon as x4 s4 x8 s8 are in. Why the rate variant may differ: it wastes fewer
  preloads (it refuses those that would not fit), so it may need less pinned room than the drive gate.
- Described, no bar: s4 - x4, s8 - x8, s8 - s4; s4 - j4 and s8 - j8 -- the first numbers of the rate variant beside the drive gate
  under the heavy writer. That is one session; T253 (three sessions, seven arms) remains the registered test of that question and
  nothing here replaces it. Per s arm: pf_rr_started, pf_rr_skip_pay, pf_rr_skip_fit, pf_rr_skip_headroom, pf_rr_abandon, the
  preloads completed and cut short, pf_no_room, the pinned peak against the arm's cap.
- With q4, the 4 GB side carries x, q, j and s: four of T253's seven policies in T253's setting (the heavy writer, Llama-3.1-8B).
  Described, no bar: q4 - x4, s4 - q4, j4 - q4. One session; T253 stays the registered test, and how many more sessions it needs
  is decided after this look. The 8 GB side has no q arm, and q4 enters neither G nor G_s.
- Cost: about 5.2 h with the gate (seven arms), both GPUs, about 6 TB of the other job's writes on the Crucial at 177 % of its
  rated wear. The expectation of section 2 stands for each rule: NO MEASURABLE DIFFERENCE is the likely reading of one session.

## Amendment 11-16 ~21:45, before any arm: started by hand after T261
The user, 11-16 ~21:40, asked whether the 16-run load sweep (T258) is needed on the Crucial; chose "Hold it for the new SSD; run step 8".
T258 was stopped during its gate's suite, before any arm. T255 runs tonight as registered: nothing in its runner, arms or bars changes.
Its launcher's wait for a NEW T256 marker (T256 ended at 07:18) becomes "a marker already there counts". T260's / T261's switches are not
in this run (off by default). Why tonight: T261's deep dive found the one limit the two preload policies share on the quiet SSD -- about
210 preloads an arm found no room in the 2 GB pinned -- which is what this run measures (beside the heavy writer, as registered).

