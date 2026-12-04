# T140 — the short-hit coin sweep on Qwen2.5: two sessions, 2026-10-03/04

Registered question (`docs/notes/t140_qwen_short_sweep_2026-10-03.md`): T137 put Qwen's break-even below 768 tokens; with
hits of 256 / 512 / 1,024 tokens at three loads, where is it, and does it move with the load? Coin mode (every hit loaded or
recomputed by a coin on the request id), 1,000 requests per arm, B = 4 / 8, loads s8 / s16 / s32, sessions e1 (seed 136,
forward) and e2 (seed 137, reverse).

## What ran

| session | cells | outcome |
|---|---|---|
| e1, q6 (562-token prompts; hits 256 / 512) | 6 | **all six REFUSED by the end gate** — `levels stamped per load: 0 disk, ~120–143 cpu-only`; `wait_fin_samples=0`, `r_s=0`: the SSD term never engaged. Files in `results/invalid/`. |
| e1, q11 (1,062-token prompts; hits ~730 mean) | 6 | banked, ARM VERDICT PASS; levels ~7 disk / 204 cpu-only / 8 mixed |
| e2, q11 (T140B: q11 cells only, user's "drop" for q6, 10-04) | 6 | banked, ARM VERDICT PASS; same level split |

**Registered verdict: NOT JUDGED.** The reader needs both lengths in both sessions; the q6 cells are invalid by the
registration's SSD validity and were dropped. Design fault, mine: on Qwen (57 KB of KV per token) a 562-token prompt costs
32 MB, so the 16 GB CPU tier holds ~500 requests' KV — more than the reuse distance (p50 240 requests). Short hits never
reach the SSD on this stack. T137's shortest prompt (1,662 tokens) was long enough to spill; these were not.

## What the valid half says (12 arms; load − recompute on the coin, per-request TTFT, ms)

| load | B=4, e1 | B=4, e2 | **B=4 mean ± se (t)** | B=8, e1 | B=8, e2 | **B=8 mean ± se (t)** |
|---|---|---|---|---|---|---|
| s8 (anchor) | −128 ± 35 | −177 ± 38 | **−153 ± 26 (−5.9)** | −125 ± 23 | −124 ± 24 | **−125 ± 17 (−7.4)** |
| s16 | −108 ± 77 | −207 ± 78 | **−157 ± 55 (−2.9)** | −141 ± 55 | −186 ± 58 | **−164 ± 40 (−4.1)** |
| s32 (deep waiting) | −141 ± 166 | −257 ± 171 | **−199 ± 119 (−1.7)** | −179 ± 127 | −226 ± 130 | **−202 ± 91 (−2.2)** |

Loading is faster than recomputing in **12 of 12 arms**, at every load and both batches, for hits of ~730 tokens; 48–50 of
~504 hits per arm carry any SSD chunk — nine loads in ten are CPU-tier loads. The gain does not shrink under load (−153 →
−199 at B=4, −125 → −202 at B=8; the intervals widen with the queue).

## Exploratory: the six refused q6 arms (one session, NOT registered-valid — the coin was valid, the SSD validity was not)

| load | B | 256-token hits | 512-token hits |
|---|---|---|---|
| s8 | 4 | −59 ± 50 | −65 ± 41 |
| s8 | 8 | −44 ± 29 | −78 ± 26 (t −3.0) |
| s16 | 4 | −70 ± 104 | −29 ± 90 |
| s16 | 8 | −44 ± 69 | −124 ± 59 (t −2.1) |
| s32 | 4 | −179 ± 219 | +9 ± 196 |
| s32 | 8 | −115 ± 152 | −84 ± 132 |

Even at one and two LMCache chunks — the smallest hits that exist — a CPU-tier load is not slower than recomputing.

## Reading

1. **There is no break-even on Qwen on this stack.** T137: loading wins from 768 to 7,936 tokens (SSD loads). T140: it wins at
   ~730 tokens (12/12, mostly CPU loads) and does not lose at 256 / 512 (exploratory). The sweep was built to find a crossing
   that does not exist; the registered "crossing index rises with load" cannot be confirmed or refuted because the index is 0
   everywhere.
2. **That is proposition 1's content across models:** the break-even n\* is below one chunk on Qwen (2,048 B/token/layer) and
   ~3,300 tokens on Llama-2 at the anchor load (T136; 16,384 B/token/layer). It also explains T133's Qwen tie in five sessions:
   "always load" is already the right rule there, so an adaptive rule has nothing to add.
3. **Prof. Du's sentence** ("a KV cache has value whenever it produces a hit, regardless of its length") is TRUE on Qwen at
   every length we could produce, and FALSE on Llama above ~3,300 tokens at the anchor load. One slide, both models.
4. **Where short prefixes live:** under a 16 GB CPU tier, sub-kilotoken hits never reach the SSD. The model's CPU-load term
   (rate measured as 0, priced at the link rate; W_C unmeasured) is what these arms exercised — the open term.

## Process notes

- The effect keeper's 300-request check false-alerted on six q11 arms (no disk load before the CPU tier fills; every end gate
  passed). One alert skipped e2 (02:47) and refused T97 twice (02:49, 06:37). Fixed 10-04 (user's go): in a running arm with
  only CPU-tier loads so far the two checks say NOTE and are judged at the end; the end verdict is unchanged.
- Not run: a second q6 session, or a smaller CPU tier to force short hits onto the SSD (a configuration nobody deploys).
