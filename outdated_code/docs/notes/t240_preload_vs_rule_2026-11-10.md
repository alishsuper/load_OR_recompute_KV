# T240 (PR), REGISTERED 2026-11-10 before any arm: on decision 1 at the drive's current rate, does the plain preload win, and does the throughput rule keep up with it once it has the same pinned memory?

The user, 11-10 (~22:40): "build them now and run them after t239 if it makes sense" -- after the pilot's logs showed why the gated
decision-2 versions lost to the plain preload.

## 1. What the pilot (T238) showed, from its logs
Whole-run TTFT, r8 / s8: decision 1 15.00 / 14.92 s; + the plain preload **14.09 / 14.17**; + the gate 14.54 / 14.96; + the drive gate
14.65 / 14.58; + E2 14.32 / 14.41. The gated versions preload far less:

| arm | preloaded, GB | hits fully in memory at admission | refused for no room | refused by its gate(s) |
|---|---|---|---|---|
| p plain preload | 144 / 146 | 351 / 355 | 190 / 194 | -- |
| g the gate | 78 / 68 | 234 / 204 | 369 / 334 | 29 / 170 |
| d the drive gate | 49 / 49 | 149 / 148 | 269 / 256 | 260 + 74 / 346 + 3 |
| f E2 | 58 / 51 | 186 / 160 | 241 / 186 | 210 + 63 / 261 + 127 |

Two causes are mixed in the gated arms: their gates refuse preloads that would have paid under the paced writer, and they run with
stricter settings than the plain preload (pinned share 0.25 = 1 GB against 0.5 = 2 GB; whole hits only) -- they lose 0.1-0.3 s to it
even before any writer. The plain preload also sidesteps decision 1's sticking: a hit already in memory needs no decision about the
drive (its RESUME is the worst, 90 / 67, its TTFT the best).

## 2. The arms (four, all on decision 1 at the current rate -- T239's x)
| letter | arm | env |
|---|---|---|
| x | decision 1 at the current rate (the control) | T239's ENV_X |
| q | x + the plain preload | ENV_X + arm p's PREFETCH_ENV (at arrival, pinned share 0.5, no fit, no gate) |
| r | x + the throughput rule as T239 ran it | T239's ENV_R (pinned share 0.25, whole hits only) |
| s | x + the throughput rule with the plain preload's pinned share | ENV_R with RLKV_PREFETCH_PIN_FRAC 0.25 -> 0.5, nothing else |

No serving-path change: T239's code, two new env combinations (both checked by the treatment preflight). Not changed in s: "whole hits
only" -- "the whole hit fits" is part of the rule as built; the pinned share is tested first.

## 3. Design
T239's runner, setting and writer verbatim (Llama-3.1-8B TP=2, hiloc4800, up to 16 offered, B = 4, 1,000 requests, 4 GB CPU tier a
rank; the other job at completions 250 / 750, 800 MB/s to 320 GB). Sessions z8 (forward), l8 (reverse); about 3.2 h a session, about
7 h with the gate. Not in this run: always-recompute (agreed between T238's sessions to 0.02 s in every phase), the three baselines
(they return in the final re-run), decision 1 as it was (T239 carries x against z).

**It runs only if T239 did not refute the decision-1 fix**: the launcher reads T239's verdict; on REFUTES or no verdict it creates
logs/T240_HOLD and waits for the user (logs/T240_GO overrides).

## 4. Checks before any bar
All four carry "SCHED CURRENT RATE ACTIVE"; x has no preload; q carries "PREFETCH AT ARRIVAL ACTIVE" and no lever, rule or gate;
r and s carry "PREFETCH RATE RULE ACTIVE" and no wait-based gate; r pinned 1 GB and s 2 GB (pf_pinned_bytes); the writer as
registered (T238's V2). An arm that fails a check is not read.

## 5. Bars (per request joined by id, whole run, both sessions)
- **Bar 1 -- goal 1 on the fixed decision 1.** q - x <= -0.30 s in both sessions CONFIRMS; >= 0 in both REFUTES; else INCONCLUSIVE.
  (T238, on the old decision 1: -0.91 / -0.75 s.)
- **Bar 2 -- the rule with the same memory keeps up with the plain preload.** s - q <= +0.30 s in both CONFIRMS; > +0.30 s in both
  REFUTES; else INCONCLUSIVE.
- **Bar 3 -- the sessions agree.** Each arm's whole-run gap between the sessions <= 0.30 s CONFIRMS; else INCONCLUSIVE.
- Verdict: CONFIRMS if 1, 2 and 3 CONFIRM; REFUTES if 1 or 2 REFUTES; else INCONCLUSIVE.
- Reported, no bar: s - r (what the pinned share alone is worth to the rule); bytes preloaded, hits fully in memory at admission and
  refusals by reason in each arm; RESUME in all four; the leading arm of each session.

## 6. What each outcome means
- Bar 1 CONFIRMS: goal 1 holds on the fixed decision 1 with the simplest decision 2; the re-run carries q.
- Bar 1 fails: the plain preload's lead in T238 came from sidestepping decision 1's sticking -- with the fix, decision 1 alone
  recovers what the preload bought.
- Bar 2 CONFIRMS: the rule costs nothing where preloading is safe; what it adds must show where the plain preload hurts (the unpaced
  writer, Qwen3-14B) -- a setting for the re-run.
- Bar 2 REFUTES: the rule's own refusals cost it here (the counters say which test: pays, fits, headroom) -- back to the rule before
  any re-run.

## 7. Read with
`tools/analyze_plain_preload_vs_rate_rule.py lm_z8 lm_l8`
