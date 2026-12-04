# T266 result (DY3, step 16c): one run whose load changes, the writer on for the whole busy phase, Llama-3.1-8B -- D1 FOLLOWS and D2 HOLDS; the full system is the fastest of seven policies; always recompute still leads where the SSD is busy

Registered 11-17 (docs/notes/changing_load_llama31_2026-11-17.md; amended before session 1's first arm banked: two sessions, a
third only on a technical trigger). Run 11-17 17:37 to 11-18 21:41: two sessions, lm_dw1 (forward) and lm_dw2 (reverse), seven arms
of 2,000 requests each, ten phases of 200 (q s c b q c s q b q). All 14 ARM VERDICT PASS; in every arm the writer wrote to the end of
every busy phase (none stopped by itself); the drive did not throttle in any arm (T1 406 s, T2 0 throughout); no alert, no other
user. **TWO SESSIONS STAND (no technical trigger).** Read: `tools/analysis/analyze_changing_load.py --model llama31`.

## 1. TTFT per request, s (pooled; the two sessions in brackets)
| arm | whole run | quiet | CPU busy | SSD busy | both busy |
|---|---|---|---|---|---|
| s decision 1 + decision 2 (rate variant) | **21.06** (21.03, 21.08) | **10.32** | **22.97** | 22.01 | 39.66 |
| q decision 1 + the plain preload | 22.22 (22.28, 22.17) | 10.61 | 23.40 | 23.84 | 42.64 |
| x decision 1 | 22.42 (22.47, 22.37) | 11.86 | 25.08 | 22.76 | 40.52 |
| n always recompute | 24.22 (24.26, 24.19) | 16.88 | 29.73 | **21.15** | **36.49** |
| h always load + preload (CachedAttention-style) | 36.97 (36.77, 37.17) | 11.03 | 23.92 | 72.77 | 66.10 |
| e the offline estimate | 46.67 (46.28, 47.06) | 12.06 | 25.40 | 87.40 | 96.43 |
| a always load | 47.23 (47.17, 47.28) | 11.90 | 25.06 | 88.86 | 98.41 |

The sessions agree within 0.8 s on every arm's whole-run mean (within 0.11 s on s, x, q, n, a).

## 2. The bars (pooled, +- the 25-request block standard error)
- **D1, the full system over the whole run: FOLLOWS.** The best baseline is q: s - q **-1.16 +- 0.32** (3.6 standard errors ahead).
  s - n -3.17 +- 0.42; s - h -15.91 +- 1.96; s - e -25.61 +- 2.57; s - a -26.17 +- 2.62; s - x -1.36 +- 0.11.
- **D2, decision 1 over the whole run: HOLDS.** The better fixed policy is n: x - n **-1.81 +- 0.36**; x - a -24.81 +- 2.66.
- Registered expectation: D1 FOLLOWS about 80 %, s ahead of the best baseline by two standard errors about 50 %; D2 HOLDS about 80 %.
  The always-load family near 100 s with the SSD busy: 73-89 s.

## 3. By condition
- Quiet and CPU busy: s is the fastest policy. s - h -0.71 +- 0.51 and -0.94 +- 0.74 (T263's 0.5 s deficit is gone: it was the capped
  writer); s - n -6.55 +- 0.48 and -6.76 +- 0.42.
- **SSD busy: n leads s by 0.86 +- 0.15 s; both busy: by 3.17 +- 0.47 s** (x: 1.61 +- 0.09 and 4.03 +- 0.20). s leads h by 50.8 and
  26.4 s there, a and e by 57-67 s.
- The settled requests alone (without the first 25 after each change) read the same: s - q -1.13 +- 0.35, s - n -3.16 +- 0.47.

## 4. The mechanism (session 1's deep dive, ~/rlkv_ops/dive1118/findings.md)
1. Where the SSD is busy s's decisions are right (both busy: 261 of 357 hits recomputed, 63 probed, 31 from the CPU tier, 2 loaded),
   but every request is slower than under n (recomputed +3.81 s, no hit +3.52 s) and the phases last 9-11 % longer.
2. The identifiable cost is decision 1's probes: one about every 20 s while it declines (101 in the run, ALL while the drive flag read
   busy), ~1 s each at 16 MB/s with the engine held -- about 97 s of a 121 s longer both-busy phase, with 8 whole loads sent on a
   stale rate. About a fifth is not explained (LMCache's lookup path under a busy CPU was not traced).
3. The requests that beat n where the SSD is busy are those whose prefix is already in the CPU tier (2.0 s faster; 31 of 357).
4. T267 (registered 11-18) tests the fix -- no probe while the drive flag reads busy, the busy spell's rate held; T268 (held until after
   the 11-23 meeting) holds the further improvements.

## 5. Limits
One model, one SSD (the Crucial, 184 % wear). A busy phase lasts as long as an arm needs for its 200 requests, so a slow arm is beside
the writer for more seconds (h 943-1,433 s, a and e 1,206-1,708 s, s 359-670 s a phase). T263 (the pilot, the capped writer) is not
pooled with these sessions.
