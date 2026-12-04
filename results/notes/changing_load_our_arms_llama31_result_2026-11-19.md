# T269 result (DF, step 16d): the dynamic run with the fix -- F1 FOLLOWS, F2 HOLDS, F3 LEVEL; the full system is the fastest policy in every phase, two sessions stand

Registered 11-18 (docs/notes/changing_load_our_arms_llama31_2026-11-18.md, before T267's result). Run 11-19 04:56 (gate) to 18:00: two
sessions, lm_dx1 (forward) and lm_dx2 (reverse), four arms of 2,000 requests on T266's setting (ten phases of 200, q s c b q c s q b q,
the writer on for the whole busy phase), Llama-3.1-8B, the Crucial. All 8 ARM VERDICT PASS; no writer stopped by itself; the drive
did not throttle (T1 406 s, T2 0 throughout); no alert, no other user. **No technical trigger: two sessions stand** (s - q differs
between the sessions by 1.72 s against an allowed 1.90; x - n by 0.04 against 1.07). Read: `tools/analysis/analyze_changing_load_our_arms_llama31.py`.

## 1. TTFT per request, s (pooled; the two sessions in brackets) -- h, e, a from T266 (the bridge below)
| arm | whole run | quiet | CPU busy | SSD busy | both busy |
|---|---|---|---|---|---|
| s full system, with the fix | **19.86** (19.88, 19.84) | **10.12** | **22.53** | **20.65** | **35.87** |
| x decision 1, with the fix | 20.99 (20.99, 20.98) | 11.77 | 24.44 | 21.03 | 35.94 |
| q decision 1 + preload, with the fix | 22.19 (23.06, 21.31) | 10.57 | 23.54 | 25.79 | 40.48 |
| n always recompute | 24.15 (24.13, 24.16) | 16.80 | 29.71 | 21.06 | 36.37 |
| h CachedAttention-style (T266) | 36.97 | 11.03 | 23.92 | 72.77 | 66.10 |
| e offline estimate (T266) | 46.67 | 12.06 | 25.40 | 87.40 | 96.43 |
| a always load (T266) | 47.23 | 11.90 | 25.06 | 88.86 | 98.41 |

## 2. The bars (pooled, +- the 25-request block standard error)
- **F1, the full system over the whole run: FOLLOWS.** The better of n and q is q: s - q **-2.33 +- 0.50** (s - n -4.29 +- 0.35).
- **F2, decision 1 over the whole run: HOLDS.** x - n **-3.16 +- 0.27**.
- **F3, where the SSD is busy: LEVEL.** s - n **-0.44 +- 0.17** over the 800 SSD-busy and both-busy requests (SSD busy -0.42 +- 0.17,
  both busy -0.47 +- 0.28) -- ahead by 2.6 standard errors, where T266 (without the fix) was behind by 2.46 +- 0.39.
- **The bridge: SOUND.** n here 24.15 against T266's 24.22 (-0.08 s, allowed +- 0.62): T266's h, e, a stand beside these arms.
- Registered expectation: F1 about 85 %, F2 about 85 %, F3 LEVEL about 55 %. Whole run: s about 20.3 expected, 19.86 measured.

## 3. Against T266 (the same setting without the fix)
s -1.20 s on the whole run (21.06 -> 19.86), x -1.43 (22.42 -> 20.99), q -0.03 (22.22 -> 22.19, one slow session). Per phase, s's gain
is in the busy phases (-1.39, -3.64, -1.32, -3.93 s) and near zero elsewhere (-0.03 to -0.71). Its busy phases now take as long as
n's (333-345 / 590-610 s against n's 334-346 / 600-604; without the fix 348-360 / 642-672).

## 4. The mechanism and the deep dive
1. No probe was sent by s, x or q in either session; s withheld 667 / 653, x 699 / 699; s priced 599 / 585 decisions at the held rate.
2. s is ahead of n in all ten phases (busy phases by 0.26-0.67 s, quiet / CPU-busy by 3.4-9.1 s).
3. In the busy phases s served 43 / 38 hits from the CPU tier (T266: 60 / 61, partly the probes' CPU parts); everything else was
   recomputed. More hot prefixes kept in CPU memory is T268's item (1).
4. q's session 1 (23.06) lost 1.75 s to one stretch of its second SSD-busy phase: 75 requests at 49-68 s, 14 load-path reads over 10 s
   (up to 41 s) beside the writer; session 2 (21.31) did not repeat it. Not the fix: q sends 1-2 probes a busy phase either way and
   its held rate engaged on 0 decisions (~/rlkv_ops/dive1118/findings.md). The plain preload has no pay test and meets the busy
   drive's latency spikes -- it was the unstable arm before.

## 5. Limits
One model, one SSD (the Crucial, 187 % wear). h, e, a come from T266's sessions (joined through n). T262 (Qwen3-8B) and T265
(Mistral-7B) would carry the fix on s, x, q; they wait for the user's word.
