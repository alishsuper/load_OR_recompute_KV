# T244 (HQ) REGISTERED 11-12, before any arm: the heavy writer with fixed work on Qwen3-8B -- does T241's result carry to the second model?

The user, 11-12 08:10: "ok, option 1, and prepare the Qwen3-8B runner". Nothing runs before the user's word (logs/T244_HOLD).

## 1. The case, from the logs
- **T241, Llama-3.1-8B, three sessions (results/notes/t241_result_2026-11-11.md):** the full system (j) is the fastest arm in each
  session (14.98 / 15.29 / 15.17 s); j - x -0.53 +- 0.23 s, j - q -0.99 +- 0.46 s pooled; x - n -2.91 +- 0.36 s, x - a -6.02 +- 1.92 s.
  The dive: j's saving is earned on the quiet drive (11.9-12.5 s against x's 13.2-13.7 s) and it ties x while the other job writes;
  the plain preload loses by making the other job's 2 x 430 GB last 910-925 s instead of 673-692 s.
- **Qwen3-8B so far (T229, the old writer, sessions f5 / j5):** decision 1 (the old one, z) 19.18 / 19.07 s against always-recompute
  20.13 / 20.13 s and always-load 42.02 / 42.15 s. On the quiet phases z read 16.56 / 16.50 s where always-load read 13.93 / 13.88 s:
  it stayed in recompute after the writer (63 / 67 decisions before loading resumed) -- what the current-rate fix (x) removes on
  Llama-3.1 (2-14 decisions). The plain preload read 15.00 / 15.49 s on the quiet phases (1.0-1.5 s ahead of z) and lost the run
  in the writer phases under the old decision 1.
- **Never run on Qwen3-8B:** decision 1 at the current rate (x), q, j, and a writer the arm cannot stretch.
- **Why it may not carry:** a preload pays less often on Qwen3-8B (75 % of the old plain-preload reads beat recomputing, against
  88 % on Llama-3.1 in T241); its always-load is far worse under a writer (42 s against 21.7 s), so every read under the writer costs
  more; decision 1's old margin over always-recompute was 1.0 s, not 3 s.

## 2. The design: ONE change against T241 -- the model
- scripts/t244_heavy_writer_qwen3.sh = T241's runner verbatim except the named lines: T229's qwen3 phase (Qwen/Qwen3-8B, TP=2, the
  4 GB KV budget), its workload hiloc4800, its arm letter w, T229's fitted constants for the (unused) estimate env.
- Up to 16 offered (stoch_a_w16), 1,000 requests, B = 4, CPU tier 4 GB a rank, the page cache evicted; the other job starts at
  completions 250 and 750 and writes 430 GB a start, not paced, never cut by the arm.
- Five arms: n always-recompute; a always-load; x decision 1 at the current rate; q = x + the plain preload; j = x + the gated timing
  choice + the drive gate, 2 GB pinned (the full system). The estimate arm stays with the final re-run, as in T241.
- Three sessions: a3 forward, b3 reverse, e3 forward (T241's orders). About 4.6 h a session, 14 h in all; about 4.3 TB of writes
  a session (the tier drive stands at 168 % of its rated wear, no media errors).

## 3. The checks before any bar (T241's)
n no rule and min_retrieve_tokens 8192; a no rule, probe or preload and min_retrieve_tokens 0; x the rule + the current rate; q the
plain preload alone; j the drive gate + the outcome gate; q and j pinned 2 GB; the writer two starts of 430 GB +-2 %, no overlap.
An arm that fails a check is not read.

**Amended 11-12 13:20** (after the first preload arm, a3's q, banked; before any difference with it was read): T241's reader checks
"pinned 2 GB" as the pinned bytes' peak being EQUAL to the cap. Llama-3.1's chunks fill 2 GB exactly; Qwen3-8B's do not (peak
2,132,803,584 of 2,147,483,648 bytes -- the next 36.9 MB chunk does not fit), so the reader refused a correctly run arm. T244's reader
checks it as "the peak is within 64 MB below the cap and never above it". No bar, prediction or outcome changes.

## 4. The bars (differences per request joined by id, s, +- the 25-request block standard error; pooled = each session one weight)
The noise is T241's: per session 0.33-0.47 s on j - x and 0.62 s on x - n; pooled over three sessions 0.23 s and 0.36 s.
- **G2 (goal 2):** x - n < 0 and x - a < 0 in every session, each pooled difference more than two standard errors below zero.
- **G1x (goal 1 against decision 1 alone):** j - x <= 0 in every session, the pooled difference more than two standard errors below zero.
- **G1q (goal 1 against the plain preload):** j - q <= 0 in every session, the pooled difference more than two standard errors below zero.

The mechanism as predictions (reported; not part of the outcome):
- **M1** j - x in engine time on hits with the writer running in neither arm, pooled, more than two standard errors below zero.
- **M2** the writer's seconds beside q at least 1.15 x its seconds beside j, in every session (Llama-3.1: 1.34-1.36 x).
- **M3** always-recompute's whole-run mean within 0.30 s over the sessions (Llama-3.1: 0.05 s).

## 5. The outcome
- RUNNING until three sessions are read.
- **DECISION 1 DOES NOT CARRY** if the pooled x - n is above zero: goal 2 is lost on this model; decision 2 is not read; back to the logs.
- **CARRIES OVER** if G2, G1x and G1q hold: both goals on both of the re-run's models in this setting -- the final re-run is sized in it.
- **AHEAD OF DECISION 1 ONLY** if G2 and G1x hold and G1q does not: preloading helps, the gates add nothing measurable on this model.
- **DOES NOT CARRY** if j - x is above zero in two or more sessions: T241's lead is Llama-3.1's; the dive says why before any re-run.
- Else INCONCLUSIVE (reported with the sessions' mean and spread, the user's rule of 11-11).
- **Futility after session one** (the launcher stops the run): x - n more than two standard errors above zero.

## 6. What I expect (not a bar)
Goal 2: likely (about 3 in 4) -- the fix should recover the quiet phases z lost; the margin over always-recompute may be 1-2 s, not 3.
Goal 1: about even. The quiet-drive gain is in the old logs (1.0-1.5 s); whether the gates keep the other job's work short on a
model whose reads under the writer cost twice as much is not known.

## 7. To launch (the user's word only)
`touch logs/T244_GO; rm -f logs/T244_HOLD; nohup setsid bash scripts/gated_t244_launch.sh > /dev/null 2>&1 &` -- the launcher waits
for a quiet box, runs the chain gate (the full suite), then the three sessions. Read: `tools/analyze_heavy_writer_qwen3.py`.
