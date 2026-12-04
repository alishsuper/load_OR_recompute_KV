# T262 result (step 15a): one run whose load changes on Qwen3-8B -- D1 FOLLOWS, D2 HOLDS; the full system is the fastest of seven, two sessions stand

Registered 11-17, amended 11-19 before any arm (docs/notes/changing_load_three_models_2026-11-17.md: T267's fix on x q s, two sessions a model).
Run 11-19 20:34 (gate) to 11-21 02:25: two sessions, lm_dn4w (forward) and lm_dn5w (reverse), seven arms of 2,000 requests on step 16d's
setting (ten phases of 200, q s c b q c s q b q, the writer on for the whole busy phase), Qwen3-8B (TP=2, 144 KiB a token), the Crucial.
All 14 ARM VERDICT PASS; the drive did not throttle (T1 406 s, T2 0 throughout); no alert, no other user. **No technical trigger: two
sessions stand.** Read: `tools/analysis/analyze_changing_load.py --model qwen3`; per-cell parts: `~/rlkv_ops/dive1120/explain_cells.py lm_dn4w lm_dn5w`.

## 1. TTFT per request, s (pooled; the two sessions in brackets)
| arm | whole run | quiet | SSD busy | CPU busy | both busy |
|---|---|---|---|---|---|
| s full system | **21.92** (22.04, 21.79) | **11.29** | 22.45 | **25.10** | **39.47** |
| x decision 1 | 23.07 (23.10, 23.03) | 12.92 | 22.64 | 27.03 | 39.81 |
| q decision 1 + plain preload | 24.33 (24.16, 24.50) | 11.76 | 27.65 | 25.82 | 44.66 |
| n always recompute | 26.04 (26.05, 26.04) | 17.91 | **22.32** | 32.31 | 39.75 |
| h CachedAttention-style | 43.23 (43.72, 42.73) | 12.47 | 83.20 | 26.97 | 81.07 |
| e offline estimate (Mooncake-style) | 55.12 (54.71, 55.52) | 13.40 | 105.26 | 28.42 | 115.08 |
| a always load (LMCache) | 55.15 (54.96, 55.34) | 13.47 | 105.77 | 27.79 | 115.25 |

Every policy repeats between the sessions to within 2.3 % (n to 0.04 %).

## 2. The bars (pooled, +- the 25-request block standard error)
- **D1, the full system over the whole run: FOLLOWS** (not behind the best of the six others; the best is q): s - q **-2.41 +- 0.45**.
- **D2, decision 1 over the whole run: HOLDS** (not behind the better of a and n; the better is n): x - n **-2.98 +- 0.27**.
- The full system against each: x -1.14 +- 0.11 (5 %), q -2.41 +- 0.45 (10 %), n -4.12 +- 0.34 (16 %), h -21.31 +- 2.36 (49 %),
  e -33.20 +- 3.24 (60 %), a -33.23 +- 3.27 (60 %). Decision 1 against a: -32.10 +- 3.33 (58 %).
- Llama-3.1-8B (step 16d, slide 50) for comparison: s 19.86; against n 18 %, h 46 %, a 58 %, x 5 %. Same order, same sizes.

## 3. Against the model (rule (4): load when R > R* = b / p)
- Quiet and CPU busy: the model says load; s loads (quiet 532 all + 689 CPU-tier of 1,247 decisions) and leads n by 6.63 / 7.21 s.
- SSD busy and both busy: the model says recompute; s recomputes 632 of 676 / 690 of 724 and is level with n:
  s - n +0.13 +- 0.17 (SSD busy), -0.29 +- 0.27 (both busy).

## 4. Every cell explained (the user, 11-20: "we need to make sure that we can explain every number in the experiment table")
With ~11-15 requests in flight, a phase's TTFT ~ requests in flight x the engine's seconds per request. A policy's gap to n splits into
an engine part (what it does per request) and a queue part (the carry-in at the phase's start and the decode tail):
| cell | gap to n | engine part | queue part | why |
|---|---|---|---|---|
| s, quiet | -6.63 | -7.88 | +1.25 | loads cost 0.13 s where recomputing costs 1.7 s: 1.27 s a request against 1.96 |
| s, CPU busy | -7.21 | -9.15 | +1.94 | the same, the GPU unchanged: 2.68 s a request against 3.46 |
| s, SSD busy | +0.13 | -0.28 | +0.41 | recomputes like n; 43 CPU-tier hits save a little; 1-2 loads sent as the writer starts block for 5-12 s |
| x, SSD busy | +0.33 | +0.01 | +0.32 | as s without the CPU-tier hits; the start-of-phase loads (3 + 4 a run, 5-7 s each) are the gap |
| q, SSD busy | +5.34 | +6.15 | -0.82 | the plain preload has no pay test: it keeps reading the busy drive to fill CPU memory, and those reads hold the engine (~0.44 s a request) |
| h, SSD busy | +60.88 | +69.13 | -8.25 | loads every hit from the busy drive: 6.96 s a request against 1.98 |
| a / e, SSD busy | +83.5 / +82.9 | +94 / +93 | -10 | the same, without the preload: 8.75 s a request |
| a, quiet | -4.45 | -4.54 | +0.09 | loads every hit at the quiet drive's speed: 1.56 s a request; slower than s, which also uses CPU memory |
Open (small; no verdict depends on it): decision 1's seconds a request in the steady middle of the SSD-busy phase moved by 1.5 % between
the sessions (+0.9 % then -0.6 % against n, the same decisions and the same lookup time), where n repeats to 0.1 % and Llama's x to 0.2 %.

## 5. Possible fix (after the chain; serving path; the user's call)
No load in the first seconds after the drive's read time jumps: removes the start-of-phase blocking reads (~0.3 s in the SSD-busy cells).

## 6. Deck
Slide 52 (main), filled live; final text 11-21. Slides 24 and 46 updated.

## 7. Addendum 11-21 16:40: the open item closed -- the GPU's boost clock
Decision 1's seconds a request in the steady middle of the SSD-busy phases moved 1.6-2.3 % between the sessions because the GPUs ran at a
different boost clock: session 1's x and s ran at 80-81 C and 1,835-1,865 MHz, session 2's at 78-79 C and 1,872-1,899 MHz (logs/gpu_state.csv,
the phase's middle; n ran at 1,850-1,898 MHz in both). Multiplied by the clock (GPU cycles a request) the sessions agree: x 3.361 / 3.366
(phase 2) and 3.328 / 3.320 (phase 7), s 3.360 / 3.367; n 3.394 / 3.392 and 3.314 / 3.303. On Llama-3.1-8B the same: x 3.086 / 3.091,
n 3.080 / 3.099 -- its "x faster than n" was x's 0.7 % higher clock. So with the SSD busy, decision 1 costs the same GPU work a request as
always recompute (within ~1 %), and its TTFT gap there is the start-of-phase loads alone. The 3090s' boost clock moves ~2 % with their
temperature from run to run; it is inside every cell's spread. Locking the clock (nvidia-smi -lgc, needs sudo) would remove it in future
runs (the user's call; not mid-chain).
