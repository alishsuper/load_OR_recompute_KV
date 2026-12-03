# T245 (EA) REGISTERED 11-12, before any arm: the estimate in the heavy-writer setting, an add-on

The user, 11-12: "why we didn't run estimate?" ... "ok, build the estimate add-on for tonight".

## 1. Why
T241 (Llama-3.1-8B, three sessions) and T244 (Qwen3-8B) were registered as pilots with five arms and became the results; the third
baseline of goal 2 -- the offline estimate (after Mooncake) -- was left "for the final re-run". With the current decision 1 it has
not been run in any fair setting. The earlier sessions (the earlier writer, the earlier decision 1): the estimate behaved as
always-load on Llama-3-8B, Llama-3.1-8B and Qwen3-14B (decision 1 21-23 s ahead, inflated by that writer) and recomputed every hit
on Qwen3-8B (its R_S was fitted at 291 MB/s; decision 1 1.0 s ahead).

## 2. The design
- T241's / T244's setting and writer, unchanged: up to 16 offered, 1,000 requests, B = 4, CPU tier 4 GB a rank, the other job
  writing 430 GB a start, not paced, from completions 250 and 750.
- One session a model: Llama-3.1-8B (c3), Qwen3-8B (d3). Three arms, in this order: n always-recompute, e the estimate, x decision 1
  at the current rate. The control (x) runs beside the treatment (e) in the same session; e takes always-load's slot of a forward session.
- The estimate is T220's (the rule's cut from constants; no probe, no queue term; T0 60 ms). Its constants are refitted in THIS
  setting by the registered rule (T225's: the medians of p and R_S over the quiet part of a decision-1 arm) -- the first 250
  requests of arm x of each model's first session: Llama-3.1-8B (i5) p 243 us, R_S 2,198 MB/s; Qwen3-8B (a3) p 267 us, R_S 1,376 MB/s.
  With them a 3,328-token hit loads on both models (0.25 / 0.41 s against 0.81 / 0.89 s to recompute), so the estimate is expected
  to load nearly everything, as a quiet-drive profile says it should.
- About 2.6 h and 2.6 TB of writes a model; after T244 ends.

## 3. The checks before any bar
n no rule and min_retrieve_tokens 8192; x the rule + the current rate, no preload; e the rule + "SCHED OFFLINE ESTIMATE ACTIVE", no
current rate, no probe, no preload, every decision priced from the constants, the registered p on its decision lines; the writer two
starts of 430 GB +-2 %, no overlap. An arm that fails a check is not read.

## 4. The bars, per model (one session each; a baseline comparison's noise is about 0.6 s a session, the expected gap 3-7 s)
- **E1** decision 1 beats the estimate: x - e more than two standard errors below zero.
- **E2** the session is the setting: x - n within 1.0 s of the model's earlier sessions (-2.91 s, -2.88 s).
- Outcome: BEATS THE ESTIMATE (E1 and E2); TIES THE ESTIMATE (x - e within two standard errors of zero); BEHIND THE ESTIMATE (more
  than two standard errors above zero); NOT THE SETTING (E2 fails: x - e reported, not read).
- Reported: the share of hits the estimate loaded in the quiet and the writer phases; e - n.

## 5. What I expect (not a bar)
The estimate near always-load (21.7 s on Llama-3.1-8B, 24.1 s on Qwen3-8B): decision 1 ahead by 5-7 s on both. One session a model
supports "ahead by several seconds" if the gap is that large; it does not support a small difference.

## 6. To launch
`touch logs/T245_GO; rm -f logs/T245_HOLD; nohup setsid bash scripts/gated_t245_launch.sh > /dev/null 2>&1 &` -- it waits for a new
T244 FINISHED / NOT RUN marker, a quiet box and the chain gate. Read: `tools/analyze_offline_estimate_heavy_writer.py`.
