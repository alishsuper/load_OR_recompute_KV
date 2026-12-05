# A real data loader as the CPU co-tenant -- registration (T278; 2026-12-05, before any arm)

## 1. The question
Slide 56's runs make the CPU busy with a synthetic job (44 processes copying 256 MB buffers). Does the full system still follow the
best policy, phase by phase, when the CPU co-tenant is a REAL job -- a training job's data loader tokenizing text on the same cores?

## 2. Why
A reviewer will ask whether a busy CPU happens in practice. The no-GPU pilot of 12-04 (step 28, heavy set) ran a data loader
(`tools/cotenants/data_loader_cotenant.py`'s job: N processes tokenizing Wikipedia text with Llama-3.1-8B's own tokenizer) beside an
LMCache-style hit load: with 48 processes it held the CPU at 99 % and cut the bare CPU-memory -> GPU copy to 8.76 GB/s, as the
synthetic job did (8.58 GB/s). So the condition the synthetic job stands for has a realistic counterpart; this run checks the decisions
under it.

## 3. What runs
- Llama-3.1-8B, the engine settings of slide 56's Llama runs, its RAG workload (`data/workload/hiloc4800T3L`, 2,000 requests), the
  arrival load `stoch_a_w16`; `experiments/real_data_loader/run_real_data_loader.sh` (a copy of
  `experiments/ttft_under_changing_load/run_changing_load_three_models.sh`; `tests/test_run_real_data_loader.py` diffs the two).
- The other job follows a schedule of ten phases of 200 completions: **q c q c q c q c q c** -- q quiet, c the data loader (44 workers,
  `nproc` - 4, one core each). The SSD-busy phases are left out of this run: no writer phase, no writer footprint; the driver's writer
  command is `false`, so a writer could not start even if a phase asked for one.
- Four arms: **s** (the full system: `config/decision1.env` + `config/decision2.env`, exactly as slide 56's s), **e** (the offline
  estimate, Llama-3.1-8B's constants 243 us / 2,198 MB/s), **a** (always load, LMCache as shipped), **n** (always recompute) --
  `baselines/*.env`.
- Two sessions, fixed before any data: **lm_dl1** (forward: s e a n) and **lm_dl2** (reverse: n a e s). A third (lm_dl3) runs only on a
  technical trigger -- an arm NOT READ, or the two sessions differing on s - best by more than their own noise -- never on who won.
- Launcher: `experiments/real_data_loader/launch_real_data_loader.sh`, held until `logs/T278_GO` (the user's word); it waits while any
  other experiment launcher runs, refuses to start on `logs/ARM_ALERT` or `logs/DRIVE_HOLD`, and runs the full suite first.
- Cost: four arms of ~1.3-1.5 h a session plus cool-downs, ~12-13 h for both sessions, both GPUs.

## 4. The bars (`tools/analysis/analyze_real_data_loader.py`; pooled over the two sessions; TTFT per request joined by index within a
session; the 25-request block bootstrap standard error over all the sessions' blocks -- the method of slide 56's reader)
For the WHOLE run, the QUIET phases and the DATA-LOADER phases, each against the best of n, a, e there (by pooled mean):
- **LEADS** if s - best < -2 SE; **FOLLOWS** if |s - best| <= 2 SE; **BEHIND** if s - best > +2 SE.
- The question is answered YES if the full system LEADS or FOLLOWS in all three; it **fails if** it is BEHIND in any of them.
- **NOT READ**: an arm failed a check -- its banners or switches not as registered, the other job not following the schedule
  (`tools/analysis/analyze_changing_load_pilot.py --effect ARM --schedule q,c,q,c,q,c,q,c,q,c`: no writer start, five data-loader
  starts in phases 1, 3, 5, 7, 9), the CPU under 85 % busy while the data loader ran. **RUNNING**: a session or an arm is missing.
- The noise these bars sit in, measured: slide 56's two Llama sessions differ by 0.04 s for s over the whole run (0.16 s in its
  CPU-busy phases); e is the noisiest baseline (0.78 s between sessions).

## 5. What we expect (from slide 56's Llama runs; not a bar)
In slide 56's synthetic CPU-busy phases s was the fastest: s 22.5 s, a 25.1, e 25.4, n 29.7; in its quiet phases s 10.1 against a 11.9.
With the CPU busy, loads from CPU memory slow ~12x (step 21) but stay cheaper than recomputing, so the decisions should hold:
s LEADS or FOLLOWS in the data-loader phases and LEADS over the whole run. A data loader is compute-bound where the memory-copy job is
memory-bound, so the CPU-side slowdown of a load may differ; the reader prints it beside the bars.

## 6. Described beside the bars (no bar)
Per condition the pooled means of every arm; the same pairs over the settled requests (without the first 25 after each change); slide
56's synthetic CPU-busy cells beside the data-loader ones; the data loader's token rate and the CPU's busy share while it ran.

## 7. Disclosures fixed before any data
- The SSD-busy phases are left out of this run; it answers the CPU question only and is not a replacement for slide 56's table.
- The data loader is one realistic CPU job, not every one; its share of the cores (44 of 48) matches the synthetic job's.

## 8. Result (12-06 05:37; `tools/analysis/analyze_real_data_loader.py`, pooled over lm_dl1 and lm_dl2; +- the 25-request block SE)

| arm | whole | quiet | data loader |
|---|---|---|---|
| s (the full system) | 11.44 | 9.62 | 13.25 |
| a (always load) | 13.14 | 11.12 | 15.17 |
| e (offline estimate) | 13.15 | 11.17 | 15.13 |
| n (always recompute) | 21.15 | 17.58 | 24.73 |
| s - best | -1.71 +- 0.12 (a) | -1.49 +- 0.19 (a) | -1.88 +- 0.15 (e) |

**THE WHOLE RUN: LEADS. THE QUIET PHASES: LEADS. THE DATA-LOADER PHASES: LEADS.** The question is answered YES. Every arm
passed its checks (five data-loader starts and no writer start an arm; nothing NOT READ); the two sessions agree to 0.01 s on s
over the whole run (11.44 / 11.44) and to 0.08 s by phase.

Mechanism (from the logs, ~/rlkv_ops/dive1206): with no SSD-busy phase the rule never recomputes (s: 513-520 "cpu" and 302-381
"all" decisions a phase type, 0 recompute); the lead over always load is decision 2's preload -- s's loads at admission come from
CPU memory (median 44 ms a load quiet, 78-85 ms beside the data loader) where a's come from the SSD (286-296 ms quiet, 419-422 ms
beside it). The data loader slows a load from CPU memory 2.3x (8.4 -> 3.5-3.6 GB/s a GPU), far less than slide 56's memory-copy job
(9.5 -> 0.8 GB/s): a compute-bound co-tenant leaves the copy path more room than a memory-bound one. Always recompute is the
slowest by ~10 s: these hits are worth loading whenever the SSD is not busy.

Limits: one model, no SSD-busy phase (left out of this run), one kind of real CPU job.
