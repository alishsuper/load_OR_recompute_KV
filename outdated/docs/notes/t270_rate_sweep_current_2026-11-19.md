# T270 (RS2, step 12b), registered 11-19 before any arm: the rate sweep again for our two policies with the current code -- Llama-3.1-8B. BUILT, NOT QUEUED

The user, 11-19 about 16:45, on slide 34: "with the fixes that was done, do you think slide 34 would need the whole re-run?" -- the
recommended option -- "yeah add recommended task but don't queue it yet, just build it without impact on the current experiment? no
rush btw. just wanna keep it so i won't forget about it". Built in ~/rlkv_wt/t270 (branch t270_rate_sweep_current) while T269 ran:
no engine, no GPU, nothing on main while an arm ran. Starts only on the user's word (logs/T270_GO).

## 1. The case (T248, slide 34, run 11-14; no engine time)
- T248 ran decision 1 (x) and the full system (j: decision 1 + the drive-gate decision 2) as they were on 11-14. Since then: the CPU
  fixes (T260 / T261: the cheaper split, the quiet drive priced as quiet), the rate variant as decision 2 (11-16) and no probe while
  the drive reads busy (T267: G1 HELPS, -2.91 s where the SSD is busy). Under the rule "main slides show only the latest version",
  all six of our rows on slide 34 are out of date.
- At 0.50 requests/s T248's decision 1 was behind always recompute (8.25 against 5.25 s) although it recomputed most hits beside the
  writer: its probes held the engine (T252's case, docs/notes/t252_bg_probe_2026-11-15.md). T267 removed those probes.
- None of the changes touch always recompute or always load, so T248's always-load row can stay, tied to these runs by n.

## 2. What runs
scripts/t270_rate_sweep_current_llama31.sh -- T248's runner unchanged (open loop: Poisson arrivals, seed 0, the same arrival times
for every arm of a rate; 1,000 requests; Llama-3.1-8B; the heavy writer, 430 GB a start at completions 250 and 750; the Crucial)
with three arms: **n** always recompute (the control), **x** decision 1 and **s** the full system (decision 1 + decision 2's rate
variant), x and s with RLKV_SCHED_FAST_SPLIT, RLKV_SCHED_DEVQ (2,198 MB/s), RLKV_SCHED_DEVQ_NOPROBE and, on s,
RLKV_PREFETCH_RR_DEVQ. Sessions **lm_r1 (0.35, forward), lm_r2 (0.50, reverse), lm_r3 (0.65, forward)**: nine arms, one session a rate,
as T248. Launcher scripts/gated_t270_launch.sh (held on logs/T270_GO, the chain gate, nothing after itself).

## 3. The bars (tools/t270_analysis.py; TTFT per answered request joined by index, +- the 25-request block standard error)
- **G1, at 0.50**: decision 1 against always recompute -- LEVEL OR AHEAD if x - n is not more than two standard errors above zero;
  STILL BEHIND otherwise.
- **G2, at every rate**: the full system NOT BEHIND decision 1 if s - x is not more than two standard errors above zero; BEHIND otherwise.
- **NOT READ**: an arm failed a check (the writer's two starts to 430 GB +- 2 %, the banners, the registered switches, at least 950 of
  1,000 answered at 0.35 and 0.50).
- **The bridge to T248**: at each rate n here against T248's n on the mean; SOUND within 15 % of T248's, else T248's always-load row
  of that rate is not joined and the user is told.
- Described: T248's measures (attainment within 2x / 4x / 6x of R = 1.65 s over every offered request, mean, median, p95, p99) for
  n, x, s beside T248's always load and its 11-14 decision 1 and full system.

## 4. Expected, written before the run
- G1 LEVEL OR AHEAD about 70 %: the probes were the identified cost at 0.50; at 0.50 the open loop turns lost engine time into a
  queue, so the gain could be larger than the closed loop's.
- G2 NOT BEHIND about 75 % at each rate (at 0.35 a preload has little waiting to hide behind -- T248's C).
- At 0.35 and 0.65 small changes against T248's x (1.94 / 27.25 s).

## 5. Cost and limits
Nine arms, about 1 h each with cool-downs at 0.35 and 0.50 (more at 0.65, where always recompute is past its limit): about 9-10 h with
the gate; about 0.9 TB of writes an arm, ~8 TB in all on the Crucial (186 % wear). One session a rate, as T248: a first look, no error
bar. The writer is T248's capped one (430 GB a start); in the open loop it costs a slow arm less than in T263's closed loop, but
always load at 0.50 / 0.65 lags so far that its writer starts later -- that favours the baseline, and T248's row is kept as it is.
