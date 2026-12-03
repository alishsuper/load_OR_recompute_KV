# T263 (DY), registered 11-16 before any arm: one run whose load changes -- a pilot on Llama-3.1-8B

Prof. Du, 11-16: "the final goal is to say they maybe change dynamically ... in reality, they are going to be up and down"; the user's
takeaway, agreed: one run with the SSD busy, the CPU busy and both. The user, 11-16 ~22:00: "maybe we can try dynamic run for one
model" -- "let's try 2000 first and we need something to run until noon ... don't queue anything after that yet" -- the policies "as in
slide 43" without the drive-gate decision 2 ("we can just use rate variant from now on") -- "i don't need gpu at noon".
Built in ~/rlkv_wt/t263 (branch t263_dynamic). A PILOT: one session, one model; not a result for the main table.

## 1. The case (from the logs; no engine time was used)
- Each condition alone is measured: the SSD quiet (load and preload win), the Crucial beside the heavy writer (T241-T246: recompute wins,
  decision 1 + decision 2 fastest in 5 of 6 rows), the CPU busy with the SSD quiet (T260 / T261: decision 1 level with always load, the
  rate variant level with CachedAttention-style). The simple model (slides 47, 48) places each on one scale, the SSD's read rate per GPU
  against b / p (~270 MB/s).
- Not measured: the CHANGES between conditions within a run, and today's fixes beside a busy SSD (the drive flag reads busy within a
  second at >= 5 ms a read -- 19-30 ms beside the writer -- and quiet after three quiet seconds; decision 1's rate window is 20 s).
  T241's dive already showed a cost in the first seconds after a writer starts.

## 2. What runs
T261's runner, model, workload (hiloc4800T3L), tiers (CPU tier 4 GB a rank, 2 GB pinned for preloads), up to 16 clients, B = 4 and
switches, with these named changes (scripts/t263_dynamic_llama31.sh):
- 2,000 requests an arm; the other jobs follow TEN PHASES of 200 completions, driven by tools/cotenant_schedule.sh from the arm's own
  feed: **q s c b q c s q b q** -- q quiet; s the SSD busy (T241's writer, not paced, up to 430 GB a start, stopped at the phase's end);
  c the CPU busy (T256's job: 44 workers of 256 MB copies); b both. Every condition twice, each entered from a different one.
- Seven arms, in run order (the important first): **s** decision 1 + decision 2's rate variant (every fix of T260 / T261), **h** always
  load + preload (CachedAttention-style; the fast split), **x** decision 1 and **q** decision 1 + the plain preload (the fast split, the
  quiet-drive pricing), **e** the offline estimate (the fast split), **a** always load, **n** always recompute. Session lm_d1 (unused).
- Launcher scripts/gated_t263_launch.sh: after a NEW T255 marker, a quiet box, logs/T263_HOLD unless logs/T263_GO, the chain gate; it
  starts nothing after itself (the user: nothing queued after it).

## 3. The bars (tools/analyze_changing_load_pilot.py's docstring is the registration the reader prints)
TTFT per request joined by id, +- the 25-request block standard error. A request's condition is its phase by request index.
- **D1, the full system over the whole run**: FOLLOWS if s is not behind the best of the baselines n a h e q (by whole-run mean) by more
  than two standard errors; BEHIND otherwise.
- **D2, decision 1 over the whole run**: HOLDS if x is not behind the better of n and a by more than two standard errors; LOSES otherwise.
- **NOT READ**: an arm failed a check (banners, switches, or the other jobs off the schedule: 4 writer starts in phases 1 3 6 8, 3 CPU-job
  starts in phases 2 5 8, each writer start at least 50 GB, the CPU at least 85 % busy while its job ran).
- Described, no bar: per condition each arm's mean and s against each baseline; decision 1's loaded share and the drive flag per condition;
  the preloads s, h and q started per condition; the first 25 requests after each change against the rest of the phase.

## 4. Expected, written before the run
- By the model: load and preload in q and c, recompute in s and b. Decision 1 should load nearly all hits in q and c and few in s and b.
- D1 FOLLOWS about 60 %: no fixed policy is right in all four conditions (h and a pay for loads from the busy SSD; n never loads; q
  preloads into it), so s should be level with or ahead of each. The risks: the changes (slow loads sent before the rate is re-read; the
  flag's three seconds), and the writer stopped at a phase's end leaving the SSD busy with its own flush into the next phase.
- D2 HOLDS about 70 %.

## 5. Cost and limits
About 13 h with the gate (seven arms of about 1.7 h: ~80 minutes of requests and the 20-minute cool-down), both GPUs; about 1.7 TB of
the writer's writes an arm, ~12 TB in all, on the Crucial (178 % wear, 0 media errors); 44 of 48 CPUs loaded in four phases an arm on
the shared box (the 60 s look before every arm). A request's phase is by index while the driver switches on completions; the writer is
stopped at the phase's end, so a slower arm meets more writes within a phase (T238's point) -- accepted for a pilot and stated here.
