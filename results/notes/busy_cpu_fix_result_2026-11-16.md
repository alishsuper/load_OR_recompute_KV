# T260 result (BC2): the busy CPU again with the CPU fix, Llama-3.1-8B -- R1 DECISION 1 HOLDS, R2 BEHIND

Registered 11-16 (docs/notes/busy_cpu_fix_2026-11-16.md). Run 11-16 10:15 (gate) to 15:58: one session b2 (forward: n a h e x s),
1,000 requests an arm, 6 arms banked, every ARM VERDICT PASS, the preflight proved each arm's switches by their banners (the fast split
on h e x s, the quiet-drive pricing on x s, neither on n a), no alert, no other user. The other job: 2 starts an arm, 44 workers,
21-22 GB/s copied, CPU 100 % while it ran. Read: `tools/t260_analysis.py`.

## 1. TTFT per request, s (mean; busy = requests 250-499 and 750-999)
| policy | whole | CPU busy | CPU quiet | T256 (no fix), whole |
|---|---|---|---|---|
| n always recompute | 25.57 | 31.82 | 19.31 | 25.51 |
| a always load | 19.79 | 26.87 | 12.70 | 19.42 |
| h always load + preload (CachedAttention-style) | **18.14** | **24.44** | 11.84 | 18.61 |
| e offline estimate | 19.90 | 27.15 | 12.66 | 19.99 |
| x decision 1 | 19.86 | 27.29 | 12.43 | 20.24 |
| s decision 1 + decision 2's rate variant | 18.90 | 25.96 | **11.84** | 19.20 |

## 2. Pairs (+- the 25-request block standard error; one session)
| pair | whole | busy | quiet | T256 whole |
|---|---|---|---|---|
| x - a | +0.07 +- 0.19 | +0.42 +- 0.21 | -0.27 +- 0.27 | +0.82 +- 0.18 |
| x - e | -0.04 +- 0.16 | +0.14 +- 0.16 | -0.22 +- 0.24 | +0.26 +- 0.11 |
| e - a | +0.11 +- 0.07 | +0.27 +- 0.11 | -0.05 +- 0.07 | +0.56 +- 0.14 |
| h - a | -1.65 +- 0.23 | -2.43 +- 0.26 | -0.86 +- 0.26 | -0.81 +- 0.13 |
| s - h | +0.76 +- 0.25 | +1.52 +- 0.41 | -0.00 +- 0.02 | +0.58 +- 0.21 |
| s - x | -0.96 +- 0.16 | -1.33 +- 0.28 | -0.59 +- 0.08 | -1.05 +- 0.23 |
| s - a | -0.89 +- 0.19 | -0.91 +- 0.26 | -0.86 +- 0.26 | -0.23 +- 0.19 |

**R1 DECISION 1 HOLDS** (x not behind always load beyond two standard errors on the whole run or the busy requests; loaded 100 % quiet,
100 % busy). **R2 BEHIND** (s - h above two standard errors on the whole run and the busy requests).

## 3. The fix at work (described)
- (A) the fast split: the hook's own time on the busy requests, median, h 3.9 / e 3.9 / x 3.4 ms (T256: 25.1 / 21.9 / 21.1); LMCache's
  lookup 29-36 ms (T256: 87-108). e - a on the busy requests fell from +0.85 to +0.27 s: about two thirds of the hook's cost removed.
- (B) the quiet-drive pricing: decision 1 read the drive as quiet on 100 % of its busy decisions and repriced 699; it recomputed 2 of
  440 busy hits (T256: 32) and priced loads at 2,198 MB/s with a 50 ms wait (T256: 492 MB/s, 365 ms).

## 4. Why R2 is behind (the deep dive)
On the busy requests s started 233 preloads where h started 425 (T256's s: 416). Its pay test refused 190 (T256: 11): a preload pays if
bytes / (k D) < 0.9 x p x tokens; D, a preload's end-to-end rate, stayed ~390 MB/s with the CPU busy in both runs, while the cheaper code
lowered the measured p (median 278 -> 247 us), so the bar rose above D. Yet every one of the 454 busy candidates fit 0.8 x its predicted
wait (median 26.1 s; the read 1.1 s). On the busy SSD the same test makes every refusal (336-356 an arm, T240-T242), so it is kept there.
The fix, T261 (registered 11-16): with the drive quiet, the pay test prices a preload at the quiet drive's rate (fit and headroom keep D).

## 5. Limits
One session, one model; always load ran 0.37 s slower than in T256 (no hook: the spread between sessions).
