# T263 result (DY): one run whose load changes, a pilot on Llama-3.1-8B -- D1 FOLLOWS and D2 HOLDS; the full system is the fastest of seven policies over the whole run

Registered 11-16 (docs/notes/changing_load_pilot_2026-11-16.md). Run 11-17 03:37 (gate) to 15:22: one session (lm_d1, forward), seven arms
of 2,000 requests, the other jobs on ten phases of 200 (q s c b q c s q b q). Every ARM VERDICT PASS; every arm passed the schedule
check (4 writer starts, 3 CPU-job starts, the CPU 99-100 % busy while its job ran); no alert, no other user. Read: `tools/analysis/analyze_changing_load_pilot.py lm_d1`.
A PILOT: one session, one model, and a writer capped at 430 GB a start (see 4.3). The corrected run is T266.

## 1. TTFT per request, s
| arm | whole run | quiet | CPU busy | SSD busy | both busy |
|---|---|---|---|---|---|
| s decision 1 + decision 2 (rate variant) | **19.87** | 9.97 | 22.64 | 21.33 | **35.42** |
| q decision 1 + the plain preload | 20.70 | 10.13 | 23.42 | 23.41 | 36.40 |
| x decision 1 | 20.99 | 11.60 | 23.99 | 21.33 | 36.41 |
| n always recompute | 23.91 | 16.63 | 29.71 | **20.75** | 35.86 |
| h always load + preload (CachedAttention-style) | 24.65 | **9.47** | **22.08** | 37.86 | 44.39 |
| a always load | 26.35 | 10.33 | 23.63 | 37.93 | 49.54 |
| e the offline estimate | 26.73 | 10.44 | 23.65 | 37.72 | 51.38 |

## 2. Pairs over the whole run (+- the 25-request block standard error; one session)
s - q -0.83 +- 0.46; s - x -1.12 +- 0.16; s - n -4.05 +- 0.58; s - h -4.79 +- 2.02; s - a -6.49 +- 2.40; s - e -6.86 +- 2.43.
x - n -2.93 +- 0.50; x - a -5.37 +- 2.43; x - h -3.67 +- 2.05; x - e -5.75 +- 2.45; x - q +0.28 +- 0.50.

**D1, the full system over the whole run: FOLLOWS** (the best baseline is q; s - q -0.83 +- 0.46, 1.8 standard errors ahead -- not
behind, and not yet ahead beyond two). **D2, decision 1 over the whole run: HOLDS** (the better fixed policy is n; x - n -2.93 +- 0.50).
Registered expectation: D1 FOLLOWS about 60 %, D2 HOLDS about 70 %.

## 3. By condition (s against each)
- Quiet: s - h +0.50 +- 0.24, s - n -6.66 +- 0.64, s - x -1.63 +- 0.22. CPU busy: s - h +0.56 +- 0.26, s - n -7.07 +- 0.60, s - x -1.34 +- 0.16.
- SSD busy: s - h -16.53 +- 8.00, s - a -16.60 +- 8.69, s - n +0.58 +- 0.68, s - x +0.01 +- 0.26. Both busy: s - h -8.97 +- 3.49, s - n -0.44 +- 1.53.
- No fixed policy is right in all four: h, a, e pay 16-17 s a request beside the writer; n pays 6.7-7.1 s when the SSD is quiet.
  s is within 0.6 s of the best policy in every condition.

## 4. The mechanism (the deep dive, ~/rlkv_ops/dive1117/dive.py)
1. **Decision 1 follows the changes.** Loaded share of hits (s): quiet 99 %, CPU busy 100 %, SSD busy 29 %, both busy 61 %; x the same
   (100 / 100 / 24 / 57). The drive flag read quiet on 98-100 % of decisions in q and c, 2-22 % in s. In the both-busy phases the writer
   reached its 430 GB cap inside the phase, so the drive was quiet for part of them (flag quiet 42-47 %): the 61 % is the rule following that.
2. **Decision 2 stops preloading into the busy SSD.** Preloads started in the s phases: s 30 and 13, h 143 and 180, q 231 over both.
   The pay test refused 524 preloads, the fit test 3. Where h finished a preload and s started none, s was 17-22 s a request faster.
3. **Where s trails h (0.5 s in q and c): the setup, not the decisions (traced 11-17 afternoon).** Phases switch on completed
   requests while a writer start stops at 430 GB. h is slow beside the writer, so its phase 6 outlasted the writer: the cap came at
   request 1264 (after 471 s) and h served 136 of that phase's 200 requests, and all of phase 7, beside a quiet drive (its preloads at
   requests 1400-1408: 1,100-1,900 MB/s). s's writer was stopped at request 1400, still writing; for s's next ~11 requests its test
   reads measured 9-78 MB/s (break-even 527), the flag stayed busy, decision 1 recomputed and decision 2 refused 35 preloads --
   correctly -- and s lost 6.6 s a request over the first 25 of phase 7 (+0.86 s over the phase). q, also cut at 1400, read
   150-470 MB/s there. Phases 5 (c) and 9 (q): +1.0 and +1.2 s with the same preloads started and finished and the same share of hits
   already in the CPU tier: not explained by the policies in one session.
   **Consequence:** the capped writer understates what a busy SSD costs the slow policies and hands them a settled drive in the next
   phase. T264 (two more sessions of this design) was stopped before any arm; T266 repeats the run with the writer on for the whole
   busy phase (docs/notes/changing_load_llama31_2026-11-17.md). This pilot is read apart from it.
4. **The offline estimate and always load are the slowest**: constants fitted on the quiet drive load every hit (100 % in every
   condition); 44 s a request in the first 25 after a change.
5. First 25 requests after a change against the rest of the phase: s 23.42 / 20.06, x 25.27 / 21.18, h 31.08 / 25.04, n 28.00 / 24.12.

## 5. Limits and what follows
One session, one model; the SSD-busy pairs carry +- 8 s. A request's phase is by index while the driver switches on completions.
T266 (registered 11-17: the writer on for the whole busy phase, three sessions) is the result; this pilot is not pooled with it.
Open, not built: the drive flag's two-window rule (T261's watch item).
