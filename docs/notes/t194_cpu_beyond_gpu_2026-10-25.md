# T194: the CPU part counted beyond the GPU prefix, Llama-2 under the trace (registered 2026-10-25, before any arm ran)

## Why

Slide 12's one miss: under the Mooncake conversation trace the rule is **0.47 s** a request behind never-load on Llama-2 (T190,
sessions t0 / u0: +487 / +458 ms against the +300 ms band, bar 1 REFUTES). The user, 10-25, offered it as the first of three
follow-ups for the week the meeting moved (to 11-02): "yeah go for it"; then, on committing the fix: "No, wait for a gap" (no hook
skipped: the change reaches main only when no arm is live, with the hook's full suite).

The proposed cause (page-cache reads inflating the held SSD rate) was checked against T190's own arms first and is **wrong**
(results/notes/t190_result_2026-10-24.md, the correction):

* the device served the whole-hit loads (device read 176.4 / 206.2 GB against about 156 / 192 GB moved: a device share of about 1.0);
* **142 of 144** (t0) and **132 of 134** (u0) of the rule's "CPU part" decisions had their CPU chunks wholly inside the prefix vLLM's GPU
  cache already held (`gpu=512`, `hC=2`). `_cands()` counts the CPU chunks from token 0 but applies the cut beyond `num_computed`, so
  the part it loaded was the NEXT chunks, from the SSD: priced at the host link rate, 9 ms, and measured by LMCache at a mean of
  **382 / 328 ms** (0.49-0.50 GB/s a rank), replacing no recompute. Net, the load time alone: -57.4 / -43.9 s per arm.

## The fix: `RLKV_SCHED_CPU_BEYOND_GPU=1` (lmcache_hook/rlkv_sched_rule.py, off by default)

`beyond_gpu(h_c, h_s, num_computed, chunk)`: the GPU's `num_computed // chunk` chunks come off the CPU count first and, past it, off
the disk count, before the three cuts are priced. The decision line keeps the worker's raw `hC` / `hS` and adds the adjusted `hCb` /
`hSb`; the preload's notes keep the raw counts; stats `sched_beyond_gpu`, `sched_beyond_gpu_cpu_chunks`; banner "RLKV: SCHED CPU
PART COUNTED BEYOND THE GPU PREFIX". The effect gate FAILs a banner arm whose decision lines lack the adjusted counts or whose
GPU-covered lines did not move. Stamped in provenance.

Re-priced offline on T190's logged decisions (the same rates, waits and prices; the replay script is in the session's scratchpad, t194_replay.py): of
the 144 / 134 CPU-part choices, 137 / 128 become recompute and 5 / 4 load the whole hit; of the 69 / 92 whole-hit loads, 35 / 43
become recompute (their price had carried the phantom CPU part at the link rate). The rule would recompute about 7 hits in 10.

## The design: `scripts/t194_cpu_beyond_gpu.sh llama <suffix> [forward|reverse]`

T190's runner verbatim except the named lines (`tests/test_t194_cpu_beyond_gpu.py` diffs it): Llama-2-7B only (TP=2, the two GPUs),
the Mooncake conversation trace re-tokenized for Llama-2 (`data/workload/mcconv1500l`, 1,500 requests, open loop at the trace's
arrivals x the manifest's time scale: 0.55 requests/s), B = 4, disk on, our copy (`RLKV_FUSED_COPY_FIX=1`) in every arm:

| arm | treatment |
|---|---|
| `lm_<sfx>ln_mc` | never-load (LMCACHE_MIN_RETRIEVE_TOKENS=8192) |
| `lm_<sfx>lz_mc` | the scheduler-side rule (T117) + `RLKV_SCHED_CPU_BEYOND_GPU=1` |
| `lm_<sfx>la_mc` | LMCache as shipped |

Sessions **t3 (cells forward) and u3 (reverse)** -- names no file carries. Launcher `scripts/gated_t194_launch.sh`, after T193's
FINISHED marker; the code reaches main in that gap with the hook's full suite, then the gate's.

## The bars (T190's, unchanged) -- `tools/t194_analysis.py lm_t3 lm_u3`

Per request joined by id, ms; the better fixed policy in a session is the one with the lower mean TTFT.

1. **The rule matches the better fixed policy:** CONFIRMS if (the rule - the better) <= +300 ms in both sessions; REFUTES if > +300 ms
   in both; INCONCLUSIVE otherwise.
2. **The rule beats the worse fixed policy:** CONFIRMS if (the rule - the worse) < -300 ms in both sessions; REFUTES if >= -300 in
   both; INCONCLUSIVE otherwise.

Reported beside, never judged: the rule's decisions by class, the CPU-part decisions inside the GPU prefix (zero by construction; the
effect gate checks it in-run), LMCache's mean load time per class, T190's Llama-2 numbers for the same design.

**Expectation, stated before the run:** bar 1 CONFIRMS -- the phantom CPU parts go (they were 59-62 % of the rule's decisions) and
about half the whole-hit loads with them, so the rule lands within the band of never-load, the better policy here (T190: 2.69 s).
Bar 2 CONFIRMS on the same arithmetic: as shipped read 3.44 / 3.30 s in T190, 0.6-0.9 s behind never-load. What would refute bar 1:
the remaining whole-hit loads (break-even on their own time in T190, a long tail to 7.7 s, each one holding LMCache's blocking read)
still costing the requests behind them more than 300 ms a request.

**Valid per arm:** T182's checks (>= 1,350 answers of 1,500, the fix's banner, never-load at 8,192, as shipped without the rule, not
stopped by its effect gate).

## Cost and schedule

Two sessions of three 1,500-request arms, about 6.5 hours with the cool-downs (T190's Llama-2 half: 19:31 to 02:06); drive writes
about 10.5 TB (T190: 1.7-1.8 TB an arm) on a drive at 118 % of its rated wear with no faults (the user: run on, report any SSD
issue at once). After T193 (ends about 14:45 Sun 10-25): the gap commit and the gate, about 15:35 to 22:30.

## On the slide

Slide 12's Llama-2 trace row carries T194's two-run means with its verdict; T190's row stays in the note. A CONFIRMS changes the
takeaway from "every row but one" to every row. The correction (not the page cache) goes into the T190 note, already written.
