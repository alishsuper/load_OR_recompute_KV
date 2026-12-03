# T261 result (BC3): the busy CPU with decision 2's pay test fixed, Llama-3.1-8B -- R2 LEVEL, R1 DECISION 1 HOLDS

Registered 11-16 (docs/notes/quiet_drive_pay_2026-11-16.md). Run 11-16 17:35 (gate) to 21:18: one session b3 (forward: a h x s), 1,000
requests an arm, 4 arms banked, every ARM VERDICT PASS, the preflight proved the switches (the quiet-drive pay on s only), no alert, no
other user. Read: `tools/t261_analysis.py`.

## 1. TTFT per request, s (mean; busy = requests 250-499 and 750-999)
| policy | whole | CPU busy | CPU quiet | T260, whole |
|---|---|---|---|---|
| a always load | 19.65 | 26.89 | 12.42 | 19.79 |
| h always load + preload (CachedAttention-style) | 18.21 | 24.60 | **11.83** | 18.14 |
| x decision 1 | 19.66 | 26.87 | 12.44 | 19.86 |
| s decision 1 + decision 2's rate variant | **18.19** | **24.52** | 11.86 | 18.90 |
Beside, from T260 (the same code, another session; not read): n 25.57, e 19.90.

## 2. Pairs (+- the 25-request block standard error)
| pair | whole | busy | quiet | T260 whole |
|---|---|---|---|---|
| s - h | -0.02 +- 0.08 | -0.08 +- 0.14 | +0.04 +- 0.06 | +0.76 +- 0.25 |
| x - a | +0.00 +- 0.11 | -0.02 +- 0.19 | +0.03 +- 0.06 | +0.07 +- 0.19 |
| s - a | -1.46 +- 0.18 | -2.37 +- 0.19 | -0.55 +- 0.09 | -0.89 +- 0.19 |
| s - x | -1.46 +- 0.19 | -2.35 +- 0.23 | -0.58 +- 0.08 | -0.96 +- 0.16 |
| h - a | -1.44 +- 0.17 | -2.29 +- 0.20 | -0.59 +- 0.07 | -1.65 +- 0.23 |

**R2 LEVEL** (expected LEVEL about 70 %). **R1 DECISION 1 HOLDS** (a second session).

## 3. The deep dive
- The fix acted as designed: s's pay test refused 2 preloads (T260: 190); 138 were refused at D and paid at the quiet drive's rate
  (pf_rr_pay_repriced); the fit and headroom tests refused none; 3 had no rate yet. On the busy requests s started 424 preloads
  (313 done) against h's 426 (314); over the arm 730 against 735.
- s and h now behave alike everywhere measured: pf_no_room 210 / 209, the pinned peak 2.0 GB both (the cap), recomputed hits 0 / 0.
  What still separates them is the 2 GB of CPU memory: about 210 preloads an arm found no room in both -- T255 (4 GB) measures that.
- The drive flag: quiet on 733 of 735 preload checks and on all 767 of s's decisions. After its start it went busy TWICE in arm s, for about 3 s each (single
  1 s windows at 6.2 and 6.0 ms a read against the 5 ms threshold; the median window 0.37 ms) on a quiet SSD -- LMCache's own stores, most
  likely. Harmless here (2 checks), but the margin over the quiet drive's WORST second is thin (the calibration used 30 s windows:
  p90 0.9 ms). To watch in the final run; a two-window rule for "busy" would remove it at the cost of one second of reaction.
- No drift across the session: the quiet halves of h and s agree to 0.03 s; a and x to 0.02 s.
- A flaw in the runner's own end-of-run line ("T260 ARM: ... decisions=0"): it reads the LAST stats line, which another process
  prints with zeros. Cosmetic: the reader takes each counter's maximum. To fix in the next runner derived from it.

## 4. What it shows, and what it does not
On a busy CPU with a quiet SSD the full system (decision 1 + the rate variant) is level with the best fixed policy
(CachedAttention-style) and 1.46 s ahead of always load; decision 1 alone is level with always load. A tie, not a win: with a quiet SSD
loading and preloading everything is the right policy. One session, one model. The fixes' behaviour beside a busy SSD is unchanged by
construction (the flag reads busy while a writer runs: 19-30 ms a read) and is not measured here.
