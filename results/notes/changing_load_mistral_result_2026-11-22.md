# T265 result (step 15b): one run whose load changes on Mistral-7B -- D1 FOLLOWS, D2 HOLDS; the full system is the fastest of seven, two sessions stand

Registered 11-17 with T262 (docs/notes/changing_load_three_models_2026-11-17.md; amended 11-19 before any arm: T267's fix on x q s, two sessions
a model). Run 11-21 03:10 (gate) to 11-22 05:58: two sessions, lm_dn7m (forward) and lm_dn8m (reverse), seven arms of 2,000 requests on
step 16d's setting (ten phases of 200, q s c b q c s q b q, the writer on for the whole busy phase), Mistral-7B-v0.3 (TP=2, 128 KiB a token),
the Crucial. All 14 ARM VERDICT PASS; the drive did not throttle (T1 406 s, T2 0 throughout); no alert, no other user. **No technical
trigger: two sessions stand.** Read: `tools/analysis/analyze_changing_load.py --model mistral`; per-cell parts: `~/rlkv_ops/dive1120/explain_cells.py lm_dn7m lm_dn8m`.

## 1. TTFT per request, s (pooled; the two sessions in brackets)
| arm | whole run | quiet | SSD busy | CPU busy | both busy |
|---|---|---|---|---|---|
| s full system | **19.91** (19.87, 19.96) | **10.13** | **20.74** | **22.55** | **36.03** |
| q decision 1 + plain preload | 20.81 (20.92, 20.70) | 10.43 | 21.05 | 23.14 | 38.99 |
| x decision 1 | 21.06 (20.98, 21.15) | 11.70 | 21.12 | 24.51 | 36.30 |
| n always recompute | 23.99 (23.97, 24.01) | 16.62 | 20.81 | 29.72 | 36.19 |
| h CachedAttention-style | 37.14 (37.08, 37.20) | 10.86 | 72.85 | 24.30 | 66.81 |
| e offline estimate (Mooncake-style) | 47.00 (47.91, 46.09) | 12.10 | 89.71 | 25.39 | 95.68 |
| a always load (LMCache) | 47.37 (47.62, 47.13) | 11.86 | 89.77 | 25.06 | 98.31 |

Every policy repeats between the sessions to within 3.8 % (n to 0.2 %).

## 2. The bars (pooled, +- the 25-request block standard error)
- **D1, the full system over the whole run: FOLLOWS** (the best of the six others is q): s - q **-0.89 +- 0.23**.
- **D2, decision 1 over the whole run: HOLDS** (the better of a and n is n): x - n **-2.93 +- 0.28**.
- The full system against each: q -0.89 +- 0.23 (4 %), x -1.15 +- 0.11 (5 %), n -4.08 +- 0.35 (17 %), h -17.22 +- 2.04 (46 %),
  e -27.08 +- 2.67 (58 %), a -27.46 +- 2.72 (58 %). Decision 1 against a: -26.31 +- 2.78 (56 %); against n 12 %.
- Three models side by side (full system against n / h / a): Llama-3.1-8B 18 / 46 / 58 %, Qwen3-8B 16 / 49 / 60 %, Mistral-7B 17 / 46 / 58 %.

## 3. Against the model (rule (4): load when R > R* = b / p)
- Quiet and CPU busy: the model says load; s loads (quiet 485 all + 665 CPU-tier of 1,177 decisions) and leads n by 6.49 / 7.17 s.
- SSD busy and both busy: the model says recompute; s recomputes 597 of 646 / 626 of 662 and is level with n:
  s - n -0.07 +- 0.13 (SSD busy), -0.17 +- 0.31 (both busy).

## 4. Every cell explained (as for Qwen3; ~/rlkv_ops/dive1120/explain_cells.py)
| cell | gap to n | engine part | queue part | why |
|---|---|---|---|---|
| s, quiet | -6.49 | -7.62 | +1.13 | loads cost ~0.09 s where recomputing costs ~1.3 s: 1.14 s a request against 1.81 |
| s, CPU busy | -7.17 | -8.65 | +1.49 | the same with a busy CPU: 2.41 s a request against 3.14 |
| s, SSD busy | -0.07 | -0.34 | +0.27 | recomputes like n; 44 CPU-tier hits save a little; 1-2 loads sent as the writer starts block for seconds |
| x, SSD busy | +0.31 | +0.06 | +0.24 | as s without the CPU-tier hits: the start-of-phase loads are the gap (settled: x - n +0.04 +- 0.04) |
| q, both busy | +2.80 | | | the plain preload keeps reading the busy drive (s - q -2.96 +- 0.93 there) |
| h, SSD busy | +52.04 | +58.68 | -6.65 | loads every hit from the busy drive: 6.06 s a request against 1.82 |
| a / e, SSD busy | +69.0 / +68.9 | +77.7 | -8.7 | the same, without the preload: 7.43 s a request |
| a, quiet | -4.76 | -4.74 | -0.02 | loads every hit at the quiet drive's speed: 1.39 s a request; slower than s, which also uses CPU memory |
The GPUs' boost clock (logs/gpu_state.csv) moves ~1-2 % between runs; no gap above depends on it (Qwen3's note, section 7).

## 5. Deck
Slide 53 (main), filled live; final text 11-22. Slides 24, 46 and A51 updated.
