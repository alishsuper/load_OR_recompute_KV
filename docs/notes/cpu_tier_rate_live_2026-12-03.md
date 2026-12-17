# T276 (step 21), registered 12-03 before any arm: the CPU tier's rate measured live, Llama-3.1-8B, slide 56's setting

The user, 11-30: "why don't we just measure them? ... i think we should do it, please add it to the slide 24", "also measure
R_PCIe"; 12-03: "keep going with step 21 and 28". Slide 24 rank #3 (this paper).

## 1. The case (no engine time; slide 56's own logs, ~/rlkv_ops/step21/step21_logs.json, ~/rlkv_ops/step21/DESIGN.md, slide 25)
Loads served WHOLE from CPU memory in slide 56's six full-system sessions, timed by LMCache's own per-load line on GPU 0 and joined
by request id to the rule's decision line:
- quiet and SSD-busy phases: 9.3-9.8 GB/s a GPU (one 3,328-token document 23-25 ms);
- CPU-busy and both-busy phases: 0.7-0.8 GB/s a GPU (280-316 ms) -- about 12 times slower;
- the rule priced every one at the link's 13.47 GB/s (16 ms): rC_mbps = 0 in every decision line. Priced / measured, median
  (reproduced 12-03 by tools/analyze_cpu_tier_rate_live.py on lm_dx1vs): quiet 0.71, SSD busy 0.70, CPU busy 0.058, both 0.063.
- margin of loading over recomputing a token: ~40x quiet, 3-4x (p10 2-3x) with the CPU busy; 4 of ~3,600 loads were slower than
  recomputing. The decisions held; the price was 17-20x too cheap with the CPU busy.
Why it was never measured: the hook's tier-C timer wraps the CPU backend's batched_get (a lookup of objects already in CPU memory);
the copy to the GPU happens later in the GPU connector's to_gpu / batched_to_gpu (ours: lmcache_hook/rlkv_fused_copy.py, T163).

## 2. What runs
experiments/cpu_tier_rate_live/run_cpu_tier_rate_live.sh: T269's runner (slide 56's Llama full-system arm, its setting, schedule and checks) with named
changes T276-1..3 only. TWO arms: **s** exactly slide 56's s; **u** = s + RLKV_SCHED_CPU_LIVE=1:
- rlkv_fused_copy times every batched_to_gpu (the queueing of each chunk's copy on the CPU, then the load stream's wait), prints
  RLKV-H2D lines and hands each load to the worker, which turns it into a tier-C rate sample (_note_rate, published as r_c_bps);
- decision 1 prices the CPU part at that rate (cpu_rate: no faster than the link) and charges the SSD part its CPU-to-GPU stage
  too (blocking stages: the times add, assumption A3 of the formal statement).
Llama-3.1-8B, hiloc4800T3L, 2,000 requests an arm, ten co-tenant phases of 200 (q s c b q c s q b q), B = 4, TP 2, CPU tier 4 GB a
GPU, the Crucial. Sessions **lm_cl1 forward, lm_cl2 reverse** (unused), fixed now; a third (lm_cl3) only on a technical trigger
(an arm NOT READ, the drive throttled during an arm, another user's work), never on who won. The three standing baselines (n, a, e)
are NOT re-run: they cost hours and slide 56 has them on this setting (listed as such on the slide, per the standing rule).
Launcher experiments/cpu_tier_rate_live/launch_cpu_tier_rate_live.sh (logs/T276_GO: the user's word; waits for T275's launcher; the chain gate; starts nothing
after itself). Effect gate (tools/effect_gate.py, T276): under u's banner, from 300 requests, the H2D timer installed, loads timed
and decisions priced with rC > 0 (a NOTE before any load at all, the 10-04 rule); a timer on s fails as a control acting.

## 3. Predictions and bars (tools/analyze_cpu_tier_rate_live.py; pooled over the two sessions)
1. **The price is right.** On loads served whole from CPU memory, u's priced / measured CPU-part time has a median within
   1/1.5 .. 1.5 in EVERY phase (q, s, c, b). s beside it is expected to repeat slide 56's 0.06-0.7. CONFIRMS if all four phases of
   u are inside; REFUTES if any is outside.
2. **TTFT level with s.** u - s over all requests, pooled, +- the 25-request block bootstrap SE (as slide 56's readers). LEVEL if
   |u - s| <= 2 SE -- the expected outcome, since the margin stayed 3-4x even with the CPU busy, so few decisions can flip; it
   reads as "the price is now right", NOT as a gain. BETTER (u - s < -2 SE) or WORSE (> +2 SE) are reported as such. Scale of the
   noise: slide 56's s on Llama-3.1-8B, two sessions: 19.88 / 19.84 s; paired s-minus-policy SEs on this setting 0.07-0.67 s
   (T266 / T267 / T269).
INCONCLUSIVE: an arm NOT READ that a third session cannot replace.

## 4. Described, no bar
- The decisions the measured rate changed: u's decision lines priced twice by rlkv_sched_rule.decide from the same logged inputs
  (at the link without the SSD stage, and at the logged rC with it), per phase.
- The H2D timer's split per phase: the queueing on the CPU (Python, kernel launches) against the stream's wait (the transfer) --
  whether a busy CPU slows the CPU's work or the memory bandwidth.
- Per phase the TTFT means of s and u.

## 5. What follows either way
CONFIRMS (1): assumption A9 of the formal statement becomes "the CPU tier's rate is measured live"; slide 25 gets its part 2.
REFUTES (1): the timer's split says which side is mispriced (CPU time vs transfer) -- the next step prices that side.

## 6. Result (12-04; closed with 3 of 4 arms on the user's word)

Banked: lm_cl1vs, lm_cl1vu, lm_cl2vu. Session 2's control lm_cl2vs did not complete, so the registered pooled reading (two
complete sessions) is not available. The user closed the step with the three banked arms (12-04 ~18:30).

**Prediction 1 (the price within 1.5x in every phase): FAILS** -- read from both u arms (it needs no s arm). Priced / measured
time of the CPU part, median over loads served whole from CPU memory (s from lm_cl1vs only):

| phase | s (the link's 13.47 GB/s) | u (the measured rate) |
|---|---|---|
| quiet | 0.71 | 0.98 |
| SSD busy | 0.69 | 1.03 |
| CPU busy | 0.06 | 0.71 |
| both busy | 0.06 | **0.55** |

The measured rate fixes the price in three phases; with both busy it is still ~2x too cheap. Cause (u's own decision lines):
in the both-busy phases only ~19 decisions a run carry a CPU part, so the 20-s window that prices them holds older, faster
samples -- u priced the CPU part at a median 1.5-1.7 GB/s while the timer measured 0.84-0.88 GB/s (CPU busy, ~260 decisions a
run: priced ~1.05 against 0.79). A lag of the window under sparse loads, not a wrong model; the fix would drop stale samples once
the CPU reads busy (as the SSD's busy flag does). Not built.

**Where the time goes (the H2D timer, both sessions):** with the CPU busy a load from CPU memory waits 248-312 ms queued on the
CPU and 0.16-0.17 ms on the GPU stream (0.79-0.88 GB/s); quiet: 22 ms and 1.1 ms (9.8 GB/s). The slowdown is LMCache's CPU-side
work, not the PCIe link (step 28's pilot: a bare pinned copy keeps 8.6 GB/s under the same CPU job).

**Prediction 2 (TTFT level with s): session 1 only, not the registered reading.** u - s = +0.21 +- 0.14 s whole run (quiet
+0.33, SSD busy +0.29, CPU busy +0.43, both busy -0.33 +- 0.59). u's measured rate changed 9 of ~3,400 decisions (both u arms),
so a TTFT effect cannot come from the decisions; session 1 ran s first, so +0.21 is most likely run-order drift.

**Disclosures:** session 1's control was run a second time under the same name (the first attempt did not complete); the three
banked arms passed every check at 300 requests and at the end.

## 7. Step 21b: the rate over the last loads (registered 2026-12-16, before any arm)

**Correction to section 6's cause.** No 20-s window priced the CPU part: the 20-s window is the SSD's (RLKV_SCHED_RATE_NOW). The CPU
tier's rate was the per-load average of the rates (0.9 / 0.1), which needs about ten loads to follow a change and leans to the fast
loads. Replaying that average over the u arms' own RLKV-H2D lines gives the logged prices back (below).

**The case, from the two u arms' logs** (no engine; worker 0's loads in log order; the same loads served whole from CPU memory as
section 6; median priced / measured, and the share of loads within 1.5x):

| the CPU rate from | quiet | SSD busy | CPU busy | both busy |
|---|---|---|---|---|
| as logged | 0.98 (98 %) | 1.03 (63 %) | 0.71 (47 %) | 0.55 (23 %) |
| the per-load average, replayed | 0.98 (98 %) | 1.03 (63 %) | 0.65 (39 %) | 0.56 (27 %) |
| that average restarted when the CPU turns busy or quiet | 0.97 (98 %) | 0.99 (80 %) | 0.69 (46 %) | 0.70 (47 %) |
| the last load alone | 0.95 (98 %) | 0.95 (86 %) | 0.94 (63 %) | 0.94 (87 %) |
| **bytes / seconds of the last 20 s of loads (else the last load)** | 0.97 (98 %) | 1.03 (60 %) | 0.92 (74 %) | 0.94 (87 %) |

711 / 35 / 426 / 30 loads. The restart that section 6 proposed leaves the bias of averaging rates; the last row is how the SSD is priced already.

**The switch.** RLKV_SCHED_CPU_LIVE_NOW=1 (only with RLKV_SCHED_CPU_LIVE=1; off by default): the published CPU rate is the bytes over
the seconds of the loads that ended in the last 20 s; with fewer than two of them, the last load alone, whatever its age.

**What runs.** The same runner with RLKV_T276_ARMS="s w": **s** as in section 2 and **w** = u + the switch, 2,000 requests an arm, sessions
**lm_cn1 forward, lm_cn2 reverse** (unused); a third (lm_cn3) only on section 2's technical triggers.
The tier drive is the Crucial T500 (since 12-16): its quiet read rate in this setting is 2,733 MB/s (one short quiet
run, arm lm_qt1vx_s16b4; `RLKV_T262_DEVQ_RS=2733`), and it counts as busy at a mean read of 5 ms, as before (0.15 ms quiet, 26.6 ms
beside the job). The job of the SSD-busy phases READS: 128 threads of random 1 MiB direct reads, `RLKV_COTENANT_SSD_JOB=reads`
(`docs/notes/ssd_busy_by_reads_2026-12-16.md`; the writer does not make this drive busy). u is not re-run (its logs
gave the replay); n, a and e are not re-run, as in section 2. Launcher: RLKV_T276_SESSIONS="llama31 cn1 forward|llama31 cn2 reverse".

**Predictions and bars: section 3's, with w in u's place** (tools/analysis/analyze_cpu_tier_rate_live.py --arm w).
1. w's median priced / measured within 1/1.5 .. 1.5 in EVERY phase: CONFIRMS; any phase outside: REFUTES. Expected 0.9-1.05.
2. TTFT w - s LEVEL (|w - s| <= 2 SE) is the expected outcome: u's measured rate changed 9 of ~3,400 weighed decisions.

### Result of step 21b (2026-12-17 10:21; lm_cn1 forward, lm_cn2 reverse; 4 of 4 arms banked, 2,000 of 2,000 requests in each)

**Prediction 1 (the price within 1.5x in every phase): CONFIRMS.** Median priced / measured, both sessions:

| | quiet | SSD busy | CPU busy | both busy |
|---|---|---|---|---|
| s (the fixed price) | 0.71 | 0.71 | 0.06 | 0.06 |
| **w (the rate of the last 20 s)** | **0.96** | **1.00** | **0.93** | **0.87** |

**Prediction 2 (TTFT): LEVEL.** w - s -0.03 +- 0.13 s over the run (20.33 and 20.37 s); quiet -0.03 +- 0.17, SSD busy +0.14 +- 0.13,
CPU busy +0.43 +- 0.16, both busy -0.68 +- 0.54. The measured rate changed 24 of 3,432 weighed decisions. The CPU-busy phases are slower
by the same 0.43 s as u's in section 6 (+- 0.15); the cause is not known.

**The drive's temperature limit** (the user's decision, 12-17 11:00, after these arms): an arm counts with at most 60 s at reduced speed
from temperature (under 1 % of an arm). It changes nothing here: the drive's counter did not move during any of the four arms.
