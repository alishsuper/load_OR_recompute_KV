# T253 (RV), registered 11-15 before any of its arms: the rate variant of decision 2 beside the heavy writer, Llama-3.1-8B

The user, 11-15: "ok, write the registration and queue it held". HELD: nothing of T253 runs without the user's word
(scripts/gated_t253_launch.sh waits for a NEW T247 marker and does not start while logs/T253_HOLD exists unless logs/T253_GO exists).

Policies: n always-recompute, a always-load, e the offline estimate, x decision 1, q = x + the plain preload, j = x + decision 2's
drive gate (2 GB pinned), s = x + decision 2's throughput rule, "the rate variant" (2 GB pinned).

## 1. Why (from the logs; no engine time used)
- T242 (the other job stopped by the clock, Llama-3.1-8B, three sessions; results/notes/t242_result_2026-11-15.md):
  - s - x = -1.45 +- 0.33 s pooled, negative in every session (-1.35, -1.45, -1.56);
  - s - q = -1.03 +- 0.62 s pooled, negative in every session (-1.16, -0.87, -1.05);
  - j - x = -0.84 +- 0.27 s pooled; j - q = -0.41 +- 0.64 s pooled, with j level with q in two sessions of three (+0.03, -0.07);
  - whole-run means: j 15.19 / 15.98 / 15.92 s, s 15.21 / 15.08 / 14.95 s.
- The dive of T242: on the quiet drive j started 306 -> 266 -> 223 preloads over the sessions (the drive gate stays shut after a
  window ends) where s started 309-313 in every session; the 15-25 preloads j started inside the writing windows ran at 78-85 MB/s
  in two sessions (891 MB/s in the first). So the throughput rule is the steadier of the two variants.
- But s has run in ONE setting on ONE model. The three-model result beside the heavy writer (T241 Llama-3.1-8B, T244 Qwen3-8B,
  T246 Mistral-7B-v0.3: j has the lowest mean on each) is j's; s was not an arm of any of them.
- The question: in the heavy-writer setting, is s at least as good as j?

## 2. What runs
- T241's runner and setting EXACTLY (scripts/t253_rate_variant_llama31.sh): Llama-3.1-8B, TP=2, B=4, CPU tier 4 GB per rank,
  hiloc4800T3L, up to 16 offered (stoch_a_w16), 1,000 requests; the other job writes 430 GB a start, not paced (rate max, mode
  fixed), at completions 250 and 750. No serving-path change.
- ONE change: seven arms, n a e x q j s. e runs with T245's constants for this setting (p 243 us, R_S 2,198 MB/s); s runs exactly
  as T242 ran it (T240's throughput rule, re-priced every 4 chunks, the pinned share 0.5).
- Three unused sessions: f4 (forward), u4 (reverse), v4 (forward). Checked on 11-15: no file named lm_f4*, lm_u4* or lm_v4* under
  results/ or logs/, no launcher or chain log that names them.
- Read: tools/t253_analysis.py.

## 3. The noise the bars stand on (this setting, three sessions a model; +- is the 25-request block standard error, s)
| run | j - x a session | j - x pooled | j - q a session | j - q pooled |
|---|---|---|---|---|
| T241, Llama-3.1-8B | 0.33 / 0.47 / 0.38 | -0.53 +- 0.23 | 0.66 / 1.10 / 0.53 | -0.99 +- 0.46 |
| T244, Qwen3-8B | 0.49 / 0.35 / 0.30 | -0.48 +- 0.23 | 1.89 / 0.88 / 0.61 | -1.15 +- 0.72 |
| T246, Mistral-7B-v0.3 | 0.40 / 0.40 / 0.37 | -0.92 +- 0.22 | 0.77 / 0.96 / 0.79 | -1.42 +- 0.48 |

T242's own errors for s (the clock writer): s - x 0.56-0.57 a session, 0.33 pooled; s - q 0.54-1.69 a session, 0.62 pooled.
So a pooled difference of a gated arm against decision 1 carries about 0.22-0.33 s, against the plain preload about 0.46-0.72 s
(the plain preload is the unstable arm: its spread over the sessions was 1.54 s in T241 and 2.04 s in T244). s - j compares two
gated arms; its error is expected near that of j - x (about 0.25-0.35 s pooled), so a lead of s over j under about 0.6 s reads LEVEL.

## 4. The bars
Differences per request joined by id, +- the 25-request block standard error; pooled over three sessions, each one weight:
- **R1** s - x <= 0 in every session and the pooled difference more than two standard errors below zero.
- **R2** s - q <= 0 in every session and the pooled difference more than two standard errors below zero.
- **R3** s against j, the pooled s - j: LEADS if more than two standard errors below zero; LEVEL if within two standard errors
  of zero; BEHIND if more than two standard errors above zero.
- **G2** as T246's: x - n, x - a and x - e negative in every session, each pooled difference more than two standard errors below
  zero. Reported beside the outcome, not part of it.
- **M** the writer's seconds beside q, j and s, reported. The work is fixed (2 x 430 GB), so a slower arm meets the writer longer:
  the setting's known property (T241: 910-925 s beside q, 673-692 s beside j), not a bar.

Outcome lines:
- **RATE VARIANT LEADS**: R1 and R2 hold and R3 is LEADS.
- **RATE VARIANT LEVEL**: R1 and R2 hold and R3 is LEVEL -- either variant can be decision 2; the steadier one is s, per T242.
- **KEEP THE DRIVE GATE**: R3 is BEHIND, or R1 fails.
- **INCONCLUSIVE** otherwise.
- **RUNNING** until s - x, s - q and s - j are read in three sessions.
An arm that fails a check is NOT READ. The checks: T244's / T246's for n a e x q j (banners, min_retrieve_tokens, the pinned bytes
read as reaching the 2 GB cap, the writer two starts of 430 GB +-2 % with no overlap, every decision of e priced from the
constants); T242's for s (the rule + the current rate + the throughput-rule banner, no drive gate, no outcome gate, pinned 2 GB),
with the same check of the writer.

First look after session one (not a result): stop and report to the user if s - x is more than two standard errors ABOVE zero.

Expected by the author before the run: R1 about 85 %, R2 about 70 %; LEADS about 35 %, LEVEL about 50 %, BEHIND about 15 %.

## 5. Cost, stated plainly
- Seven arms x about 50 min + cool-downs: about 6 h a session, 18 h for three sessions, both GPUs.
- The other job writes 2 x 430 GB an arm: about 6.0 TB a session, about 18 TB in all, on a tier SSD that is at 176 % of its rated
  wear (0 media errors, critical warning 0).
- The option: ONE session first (6 h, 6 TB; RLKV_T253_SESSIONS="llama31 f4 forward"), then the user decides on the other two.

## 6. Risks named before the run
- s has never met the fixed-work writer. Its rule prices a preload from the drive's current rate; here a preload that reads while
  the other job writes also lengthens that job's work (M), which the clock writer of T242 could not show. This is the reason
  BEHIND is not a small chance.
- One session's s - q carries up to 1.7 s of error (T242's first session); R2 needs the three sessions.
- The drive: 18 TB more on a part at 176 % wear. The runner's own drive checks and logs/DRIVE_HOLD stand as in every run.

## 7. What is not blind
T241's result in this setting for n a x q j and T242's result for s under the clock writer are known. No arm of T253 has run.

## 8. What each outcome changes
- RATE VARIANT LEADS or RATE VARIANT LEVEL: the same run on Qwen3-8B, before s replaces j on the main slides.
- KEEP THE DRIVE GATE: j stays decision 2 on the main slides; T242's result for s is reported as the clock-writer setting's own.
- INCONCLUSIVE: reported with the mean over the sessions and the spread; no change to the slides.
