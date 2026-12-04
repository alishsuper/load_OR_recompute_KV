# T238 (FW), REGISTERED 2026-11-10 before any arm ran: the fixed-writer pilot -- does decoupling the other job make sessions agree?

Approved by the user 11-10 ~10:00: "yes add both bars, six arms, 800 MB/s, go ahead". Runner scripts/t238_fixed_writer_llama31.sh, launcher
scripts/gated_t238_launch.sh (sessions r8 forward, s8 reverse), reader tools/analyze_fixed_writer_pilot.py (the bars below, verbatim in its docstring). H31 (T237) deferred by the user 11-10:
"H31 is not needed now ... more important is to fix the different results between sessions".

## 1. The question
The deep dive (11-09) found that sessions agree before the other job writes (each arm's Q1 within 0.26 s) and differ only while it
writes and in the minutes after. The amplifier is our own design: the writer is unpaced and runs until the arm finishes 250 requests,
so a slower arm gets more writes (r = +0.97). Then the drive recovers more slowly, the arm runs slower still, and small differences grow into flips.
**Pilot question: if every arm faces exactly the same writes (same rate, same bytes, same duration), do two sessions agree within
the 0.30 s our goal bars need?** It also answers a second question that came up today: does the new kernel / driver (after the
11-10 reboot: 7.0.0-31 + 595.84 -> 7.0.0-42 + 595.99.02) reproduce the past numbers before the writer?

## 2. What changes -- ONLY the other job
| | Today (every past run) | Pilot |
|---|---|---|
| Starts | request 250, request 750 | same |
| Rate | unpaced: 914-1,635 MB/s, depending on how hard the arm reads | **paced at 800 MB/s** (below the slowest rate the unpaced writer reached in any Llama-3.1 arm, 914 MB/s, so the pace always holds) |
| Stops | when the arm reaches request 500 / 1000: 410-816 s, slower arms write longer | **after 320 GB = 400 s**, regardless of the arm's progress |
| Writes per arm | 0.95-1.4 TB (always-load 3.2 TB) | **640 GB, the same for every arm** |

400 s is about the shortest writer phase any arm saw before (always-recompute: 410-426 s). Everything else stays as in T235 (E2 on
Llama-3.1, sessions q7 / q8). That includes the model, engine, workload (s16b4), the six arms, forward / reverse order, the drive and
its checks, and every rule's code. One change at a time: no throughput-aware rule and no randomized order yet. Those are the
next steps, depending on this result.

## 3. Arms, sessions, cost
- Arms: the six of T235's sessions, in order n z p g d f (forward), then f d g p z n (reverse). These are always-recompute, decision 1, the
  plain preload, the gate, the drive gate and E2. This makes the pilot directly comparable arm by arm with q7 / q8, and with g6 / h6 for the first five.
- 2 sessions, about 4.7 h each (q7 / q8 took 4.2 h from first to last arm start), so about 10 h including the gate. Launched this afternoon,
  the result lands tomorrow morning.
- Drive writes: about 7.7 TB in total (q7 + q8 wrote about 13.8 TB). The drive is at 163 % wear.
- No always-load (a) or estimate (e): these are the user's three baselines, but on Llama-3.1 they run about 20 s behind decision 1. Their spread (0.69 / 1.56 s)
  cannot change any conclusion, and they would add about 3 h per session. The three-baselines rule applies to every RESULTS run after the
  pilot. **(Choice A for the user.)**

## 4. Checks before reading the bar (validity)
- **V1, the new kernel / driver**: each arm's Q1 (requests 0-249) is unchanged in design, since the writer has not started yet. Each arm's Q1 mean must be
  within 0.30 s of its past Llama-3.1 mean (n 18.36, z 14.51, d 14.20, f 14.20, g 14.19, p 14.03 s). Past Q1 pair spreads were
  <= 0.20 s. If an arm misses in BOTH sessions, the new kernel or driver moved the baseline. Report it and do not compare old and new numbers.
  The pilot's own spreads stay valid.
- **V2, the writer did what was registered**: every writer phase of every arm wrote 320 GB +-2 % at >= 760 MB/s (95 % of the pace),
  so it lasted 400-421 s. Writer 2 started only after writer 1 had stopped. The runner does not bank an arm whose two starts did not both
  reach 320 GB +-2 %. Pre-check 11-10: the writer alone held 797 MB/s for 16 GB on the tier (quiet drive).
- V3: the usual checks (effect gate, pairing, guards, drive probe).

## 5. The bars (registered before the run; the user: "add both bars")
Whole-run mean TTFT per arm = the mean over its 1,000 requests (the session deep dive's measure; the reader reproduces q7 / q8's gaps from
the arm files). Gap = |r8 - s8|. Past gaps, Llama-3.1 (pairs g6/h6, q7/q8): n 0.02 / 0.10, z 0.48 / 0.76, d 0.18 / 0.25, f 0.11,
g 1.97 / 0.49, p 1.36 / 4.26 s.
**Bar 1 -- each arm agrees with itself.**
- CONFIRMS: all six gaps <= 0.30 s (the goals' bar). Under the old design, z, g and p were above 0.48 s in all six observations.
- REFUTES: any of z, g or p no better than its smaller past gap (z >= 0.48, g >= 0.49, p >= 1.36 s): equal writes did not remove the cause.
- INCONCLUSIVE: anything between.
**Bar 2 -- decision 2's lead over decision 1 agrees (slide P.6's example).** The drive gate's margin over decision 1 (d - z, whole run;
the version that leads on Llama-3.1) was -1.31 / -1.03 / -0.70 / -0.19 s over the four old sessions, a 1.12 s span.
- CONFIRMS: the two new sessions' margins within 0.56 s (half of it). REFUTES: 1.12 s or more apart. INCONCLUSIVE: between.
- Stated before the run: the old design's own PAIRS were already 0.28 and 0.51 s apart, so bar 2 alone cannot tell the designs apart;
  bar 1 does. Bar 2 guards against decision 2's lead turning less stable.
**Verdict**: CONFIRMS if both bars CONFIRM; REFUTES if either REFUTES; else INCONCLUSIVE.
- Reported, not a bar (the mechanism): the after-writer window spread (requests arriving between writer 1's stop and request 750)
  for z, d, f against half their past Q2 spread (z 1.02, d 0.59, f 0.98 s). Also the drive's quiet / writing / after speeds
  per arm (tools/writer_slowdown.py) and which arm leads in each session (information only: no goal claim from a pilot).

## 6. What each outcome means
- CONFIRMS: the fixed writer becomes the protocol for every new run. Next: (2) a throughput-aware decision-2 rule as a new registered
  version under it, then (3) randomized arm order + 3 sessions for results runs. Old results stand with a note on the old protocol.
- INCONCLUSIVE: one more session (about 5 h) before deciding.
- REFUTES: the drive's own recovery dominates even with equal writes. Then per-arm drive covariates + randomized order + more
  sessions (mitigation 3) become the main remedy, and the rules must read the drive's throughput (mitigation 2) to be robust.

## 7. What gets built (none of it is serving-path code, so no side branch)
1. tools/cotenant_phases.sh: two optional arguments, the rate (MB/s) and a "fixed" mode. Starts stay at the request marks. The writer
   is paced and stops at its byte cap, never by the request count. It logs bytes, seconds and achieved rate per phase. The default stays
   today's behavior, so old runners are unchanged. Test with a fake feed.
2. scripts/t238_fixed_writer_llama31.sh (T235's runner with the fixed writer; unused session names) + scripts/gated_t238_launch.sh
   (chain gate, full suite) + the launcher-watchdog entry + the queue row (T238; T237 H31 -> deferred) + README.
3. tools/analyze_fixed_writer_pilot.py: windows from the writer's logged on/off times, V1 / V2, the bar; tests.
4. After the result: one slide, past vs new spread per arm.
Launch: the chain gate (drive probe about 20 min: the drive gate asks for one; full suite about 23 min), then the two sessions.

## 8. The user's choices (11-10)
- A. Arms: the six above (not always-load / the estimate).
- B. The writer: 800 MB/s x 400 s.
- Both bars.

## 9. Change during the run (11-10 12:21, after two arms; the user: "go with option 1")
r8's decision-1 arm reached request 1,000 two seconds before its second writer phase reached 320 GB; the runner ended the driver and the
writer stopped at 318.7 GB (inside V2's +-2 %; the arm is banked and read). The 400 s phase is too close to the time the last 250 requests
take, and the drive gate and E2 run as fast. From r8's third arm on, the driver lets a running writer reach its cap when the arm ends first
(tools/cotenant_phases.sh, d7980c6c): every arm gets exactly 320 GB a phase, the last seconds of writing after the requests end (27 s in
the plain preload's arm). The bars, the arms and the pace are unchanged. The reader times a writer from its start to its stop or the
driver's end. Also seen after two arms, before any gap can be read: decision 1's whole-run mean is 15.00 s against 16.9-17.8 s under the
old writer -- the pilot's absolute numbers are not comparable with the old design's; only its own two sessions' gaps are read.
