# The network tier: decision 2 as on the local tier -- does it beat always preload when both have the better fetch path? (T288) -- REGISTRATION

**Status: BINDING (2026-12-11; the user approved the run on 12-11 and set it ahead of the CPU-busy session, with the twin only). Sessions lm_ud1 forward (s, e) and lm_ud2 reverse (e, s) as in section 5. No arm had run when this line was written.**

## 1. The question
On the local tier the rule's decision 2 led always preload by 2.33 +- 0.50 s of mean TTFT (the dynamic run, lm_dx1 / lm_dx2). On
the network tier decision 2 (fetch the number of chunks that fits, T285) is level with it: +0.04 +- 0.13 s with the twin over two
sessions. The user's question: bring over what made decision 2 win on the local tier. **With the same fetch path on both sides,
does decision 1 + decision 2 beat decision 1 + always preload, both using the twin (e - s)?**

## 2. The case from the logs (read-only, before anything was built; lm_dx1 / lm_dx2, lm_tz1 / lm_tz2)
- **Where the local lead came from.** 84 % of it (1.95 of 2.33 s) came from NOT preloading into a busy drive: always preload's
  fetches slowed the loads at admission, 0.9-1.1 s a request that nothing had priced. That is what the fit already does on the
  network. The local rule's deadline queue, its re-check at the start and its re-pricing acted on almost nothing (about 0 s).
- **Where the network run still loses time.** (A) LMCache's own lookup at admission holds the engine 160-190 ms a decision,
  254-324 s a run -- about as much as all the loads at admission; asked of the remote tier one chunk at a time on the worker's one
  data connection. (B) 418-540 fetches a run end because the pinned memory is full. (C) The fit decides K once, at arrival, and
  what it cuts is never fetched, also when the path turns out free: 53-79 requests cut or given nothing in the quiet phases,
  92-97 in the on-off ones, while the fetching thread is idle half of the time in the quiet phases.
- **A and B are the fetch path, not a decision:** always preload can use both just as well, so both arms carry them. **C is the
  only change that is a decision**, and the only one that separates the two arms.
- **Bounds from the logs** (a closed-loop work model; at most): A 1.4-1.8 s, B 0.4-0.7 s, for either arm; C at most 0.5 s, and
  what decision 2 loses there today is 0.12 s. Not built: a second connection a worker (a larger gain, but taken from the other
  flows on the link), a different order of the fetches (they already run in admission order), several chunks an exchange.

## 3. What changes
1. **The lookup at admission in one exchange** (`RLKV_SCHED_NET_BATCH_LOOKUP=1`, T284; it has never been in a run): the worker
   asks the cache server which of the hit's chunks it holds in one question, on a connection of its own. Both arms.
2. **A fetch that finds the pinned memory full waits for room** (`RLKV_PREFETCH_NET_ROOM_WAIT=1`, T286) instead of ending, until
   an earlier request is admitted, its own is, or 30 s passed. Both arms.
3. **The fit's tail** (`RLKV_PREFETCH_NET_FIT_TAIL=1`, T288, decision 2 only): the chunks past K are queued behind every
   first-pass preload and fetched one at a time while nothing else is queued, the request still waits and the pinned memory has
   room. So decision 2 orders the fetches -- every request's fitting prefix first -- and no longer forbids the rest. A tail stops
   before its next chunk when a first-pass preload arrives and goes on later where it stopped; it is not in the number the
   next arrival's K is computed from.

## 4. Arms
| arm | policy | settings |
|---|---|---|
| s | decision 1 (the twin) + always preload | T286's arm m + the lookup at admission in one exchange (= T285's p + changes 1 and 2) |
| **e** | decision 1 + decision 2, both using the twin | T286's arm z + the same + the tail (= T285's h + changes 1, 2 and 3) |
| w, l | s and e without the twin | built and checked; **not run in these sessions** |

e and s differ in decision 2 alone: the gate in fit mode, its share of the wait and its window, and the tail. The runner's
preflight compares the two environments before the first engine.

## 5. Sessions
Two, back to back, the default schedule (q t q o q t q o q o, 200 requests a phase, 2,000 an arm): lm_ud1 forward (s, e), lm_ud2
reverse (e, s). Setup: stage 4's and T285's, unchanged (three switches, the 400 GB store behind the cache server, Llama-3.1-8B at
TP 2, 8 competing flows).

```bash
RLKV_T282_MODE=full RLKV_T282_SESSIONS="ud1 forward|ud2 reverse" RLKV_T282_ARMS="s e" bash experiments/network_tier/launch_network_cache_on_a_drive.sh
.venv/bin/python3 tools/analysis/analyze_network_preload.py --port-session lm_ud1 lm_ud2
```

## 6. Readings
Per request by index, the 25-request block bootstrap over both sessions' blocks; HELPS / LEVEL / HURTS at 2 SE.
- **Primary: e - s on the whole run over both sessions.** "Decision 2 beats always preload on the same path, with the twin"
  **fails if** e - s is not below -2 SE, or if the two sessions disagree in sign.
- "It costs nothing against always preload" **fails if** e - s reads above +2 SE.
- Described only: e - s by phase type and by session; s and e against T285's p and h (another day, not side by side); the
  mechanism (tails queued and fetched, waits for room, the lookup at admission, the hits whole / in part / not in CPU memory at
  admission, the hits recomputed, the chunks only one worker held).
- l - w (the pair without the twin) is **not run in these sessions** and nothing is claimed of it.

**Expected, written before the run.** e - s about -0.1 +- 0.13 s: LEVEL is the likely word (T285's +0.04, moved by the tail alone;
one session's SE was 0.16-0.33 s). Both arms faster than T285's p and h (13.5 s): by up to about 0.5 s from change 2; change 1
is bounded at 1.4-1.8 s, but T284's fix of the lookup at ARRIVAL removed a similar time and moved nothing, because that time was
not inside the engine's step. The tail should raise the hits whole in CPU memory at admission in the quiet and on-off phases.

## 7. Checks (`tools/guards/effect_gate.py`; a failed arm is ended and reported, not retried)
T285's and T286's, and: an arm with the lookup at admission in one exchange has answered lookups that way, and its fallbacks to
LMCache's path stay fewer than its answers; an arm with the tail has queued at least one by its end and, if any ran, fetched a
chunk; a tail in an arm without its banner fails.

## 8. Limits
- One model, two sessions, an emulated network on one machine; stage 4's limits stand.
- **The comparison tests one thing: the tail and the fit against always preload.** Changes 1 and 2 are on both sides; what they
  are worth themselves is not tested here (no arm without them runs beside s).
- **A tail can leave the two workers with different numbers of chunks.** K is the same on both, but each worker fetches its own
  tail. Decision 1 reads one worker's split, so a hit one worker holds whole can be priced as in CPU memory while the other
  loads its half over the link. It costs no correctness, and little time: in lm_tz1 / lm_tz2 such hits took 0.3-0.5 s longer from
  admission to the first token, 117-121 of them a run in p and 71-74 in h (chunks held by one worker only: 4,784-5,459 and
  2,369-2,796) -- a tail that brought e to p's count would cost about 0.01-0.02 s a request. The reader counts it.
- A tail's chunk on the wire delays a first-pass preload that arrives meanwhile by up to that one chunk (about 40 ms quiet, up to
  0.4 s on a full link), and its pinned chunks leave less room for later requests' fetches, as always preload's do.
- A request whose preload was dropped at its start, or whose pinned chunks have a hole, gets no tail; a tail that finds the pinned
  memory full ends and is not taken up again.
- The twin sees the host's own fetches: more of them can make it read the path busy more often.
- **First live run** of the lookup at admission in one exchange, of the wait for room and of the tail.

## RESULT of the registered sessions (12-11 18:25; lm_ud1 forward, lm_ud2 reverse; arms s, e; 4 of 4 runs banked, every effect check passed)
Mean TTFT over the run, s, session 1 / session 2 / both: s 12.42 / 13.44 / 12.93; e 12.59 / 12.96 / 12.78. e - s per request by
index, the 25-request block bootstrap over both sessions' blocks:

| reading | whole run, both | session 1 | session 2 | quiet | steady busy | on-off |
|---|---|---|---|---|---|---|
| e - s | -0.15 +- 0.24 | +0.17 +- 0.23 | -0.47 +- 0.42 | -0.05 +- 0.11 | -1.70 +- 1.02 | +0.71 +- 0.28 |

- **"Decision 2 beats always preload on the same path, with the twin": FAILS** (not below -2 SE, and the sessions disagree in sign).
  **"It costs nothing against always preload": STANDS.** As expected before the run: LEVEL.
- **Both arms beside T285's p and h (not side by side):** 12.93 and 12.78 s against 13.53 and 13.57 s. The admission-time lookup
  in one exchange held the engine 6 ms a decision (about 95 ms before), with no fallback; no fetch ended for pinned room.
- **Where e loses: the on-off phases**, +0.71 +- 0.28 s, the same sign in both sessions. Not a late twin: in lm_ud1 92 of e's 107
  cuts in those phases were made while the competing traffic was ON (15 while it was off). The fit prices the whole wait (12-13 s)
  at the speed of the moment, and the path frees within 20 s. e recomputes 213 / 215 hits a run at admission against 113 / 121.
- **Where e leads: the steady-busy phases**, -1.70 +- 1.02 s (both sessions negative, under 2 SE): s varied by 4.8 s there between
  the sessions (20.02 / 24.86).
- The tail: 879 / 949 tails queued, 310 / 284 turns, 1,894 / 2,006 chunks fetched (both workers).
- The drive: four runs, no error, the guard stopped nothing. Limits as section 8.

## The final check, as registered (2026-12-11, before any arm of it)
Two sessions on the default schedule: lm_vb1 forward (s, e, w, l) and lm_vb2 reverse (l, w, e, s); w and l are s and e without the
twin. Everything else as section 5. Why, after e - s read LEVEL: whether the TWIN helps has only unregistered or older readings
(always preload: -0.13 +- 0.12 s in stage 4, -0.51 +- 0.19 s in lm_tz1 / lm_tz2, the latter going with a larger share of the
link), none on the better fetch path. Readings, per request by index, the 25-request block bootstrap over both sessions' blocks:
- **Primary: s - w** (the twin's worth to always preload) **and e - l** (to decision 2), whole run. "The twin helps" **fails if** the
  difference is not below -2 SE over both sessions, or if the sessions disagree in sign. "It costs nothing" **fails if** it reads
  above +2 SE.
- Secondary: e - s and l - w (decision 2 against always preload), with section 6's words. e - s repeats lm_ud1 / lm_ud2.
- Described: by phase type and session; each arm's own fetch rate on the busy path beside its TTFT (in lm_tz1 / lm_tz2 the two
  went together, r = -0.91 over 16 busy phases, so a difference that goes with the link share is reported as such).

## RESULT of the final check (12-12 06:50; lm_vb1 forward, lm_vb2 reverse; arms s, e, w, l; 8 of 8 runs banked, every effect check passed)
Mean TTFT over the run, s, session 1 / session 2 / both: s 13.17 / 12.98 / 13.08; e 12.82 / 13.20 / 13.01; w 13.16 / 12.86 / 13.01;
l 12.27 / 13.25 / 12.76. Per request by index, the 25-request block bootstrap over both sessions' blocks:

| reading | whole run, both | session 1 | session 2 | quiet | steady busy | on-off |
|---|---|---|---|---|---|---|
| s - w (the twin, always preload) | +0.07 +- 0.27 | +0.01 | +0.13 | +0.29 +- 0.14 | -0.31 +- 1.25 | -0.05 +- 0.22 |
| e - l (the twin, decision 2) | +0.25 +- 0.24 | +0.54 | -0.04 | +0.07 +- 0.07 | +1.52 +- 1.14 | -0.30 +- 0.22 |
| e - s (decision 2, with the twin) | -0.07 +- 0.25 | -0.35 | +0.22 | -0.16 +- 0.10 | -0.12 +- 1.17 | +0.13 +- 0.24 |
| l - w (decision 2, without) | -0.25 +- 0.25 | -0.89 | +0.39 | +0.06 +- 0.08 | -1.96 +- 1.19 | +0.38 +- 0.21 |

- **"The twin helps": FAILS for always preload and for decision 2** (neither below -2 SE). **"It costs nothing": STANDS** for both over
  the run; in the quiet phases s - w reads +0.29 +- 0.14 in both sessions (described, not a claim).
- **Decision 2 against always preload: FAILS with the twin and without** (the sessions disagree in sign); no cost.
- lm_vb1's l - w (-0.89 +- 0.41, from the steady-busy phases, -5.46 +- 1.54) did not repeat in lm_vb2 (+0.39; steady busy +1.53):
  the steady-busy phases moved by up to 4.6 s between identical arms of the two sessions, as in stage 3 and lm_tz1 / lm_tz2.
- On the better fetch path all four arms are within 0.32 s of each other over the run (12.76-13.08 s).
