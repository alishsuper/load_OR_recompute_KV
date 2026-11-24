# T171 and T172: two off-GPU readings of the waiting queue, on banked arms (registered 2026-10-17, before any number was computed)

## Why

The user, 10-17: "yeah go ahead" -- steps 1 and 2 of the waiting-queue plan. Prof. Du's 10-09 suggestion was "waiting queue -> do
preload" (the user's note). T150, T152 and T154 preloaded during the wait and lost; T165 (Llama-2) and T169 (Qwen2.5) measured what a
load started at arrival still costs at admission: 0.80 / 0.77 and 0.45 / 0.46 of the whole load, against slide 14's window model
max(0, T_SSD - W_q), which predicted about a quarter of it. Two questions before any GPU time:

* **T171, the room for reordering:** how often was a request admitted while its hit was still on the drive although another waiting
  request's hit was already in CPU memory -- and what could admitting that one instead have saved at most?
* **T172, the window with a preload queue:** T150's preload (the one T165 and T169 ran) promotes ONE request at a time per worker
  (`lmcache_hook/rlkv_prefetch.py`, `_promote_loop`, a single thread on a FIFO queue). A request's preload then finishes only after
  the preloads ahead of it. Does a model with that queue predict what the requests saw?

## Data (banked, every arm valid)

T165's prefetch arms `lm_a5lf_s8b4`, `lm_b5lf_s8b4` (Llama-2) and their no-prefetch twins `lm_a5la_s8b4`, `lm_b5la_s8b4`; T169's
`lm_g7qf_s8b4`, `lm_h7qf_s8b4` (Qwen2.5) and twins `lm_g7qa_s8b4`, `lm_h7qa_s8b4`. Busy load, B = 4, every hit loaded (the coin at
P(load) = 1), the page cache evicted, the fixed copy. Per request: the client's send time (`started_at`, seconds from the run's start);
the wait to admission (the decision line's `admit_ms`); where the hit sat at admission (`hC`, `hS` chunks); the preload's enqueue
(the scheduler's `RLKV-PF` line, its order and `rtt_us`) and its own read time (the worker's `RLKV-PF-W ... ms`, the slower rank);
LMCache's own load at admission (`Retrieved ... cost`, the slower rank; T165's reader).

## T171 -- the room for reordering (`tools/t171_t172_analysis.py --t171`)

Times on the client's clock: arrival a_i = started_at; admission t_i = a_i + admit_ms. A request is READY at time t if its preload
finished by t (T172's reconstruction: c_i <= t) or its hit sat wholly in CPU memory at its own admission with t >= t_i. At each
admission of a NOT-ready request R (hS > 0 at admission), an OPPORTUNITY exists if a waiting request W (a_W < t_R < t_W, a hit) was
ready at t_R. LMCache 0.5.4's load blocks the engine step, so admitting R stalls everyone in the system for R's load at admission
(`Retrieved` cost, ms).

* Reported per session: admissions; not-ready admissions; opportunities; the stall they carried (sum of R's load, ms).
* **The bound:** UB = sum over opportunities of stall_R x n_R / N, where n_R = requests in the system at t_R (running and waiting) --
  every one of them is delayed by the stall -- and N the requests in the arm. An upper bound on what perfect reordering could save
  in mean TTFT: it assumes R's hit would be ready, at no cost, by the time it is admitted later.
* **Gate (fixed now):** T170 (the defer pilot) is worth proposing on a model only if UB >= 300 ms (the bar every TTFT verdict uses)
  in both of its sessions. Below it on Llama-2, reordering and deferral are dropped there.

## T172 -- the window with a preload queue (`tools/t171_t172_analysis.py --t172`)

The FIFO reconstruction: enqueue e_i = a_i + rtt_i (the lookup at arrival); the single worker starts i at s_i = max(e_i, c_prev) and
finishes at c_i = s_i + d_i, d_i = the promotion's own read time (`RLKV-PF-W ms`, the slower rank), in enqueue order. The corrected
prediction of what is left at admission, per request: PRED_Q_i = min(T_SSD_i, max(0, c_i - t_i)), over hit tokens (us per token);
slide 14's PRED_i = max(0, T_SSD_i - W_q,i) beside it. SEEN_i as T165 / T169 read it.

* **Verdict (fixed now; T165's band):** CONFIRMS "the window is a preload queue" if the mean of SEEN - PRED_Q per request has its 95 %
  interval within +/- 0.10 x mean T_SSD in both sessions of a model; REFUTES if wholly outside; INCONCLUSIVE otherwise. Per model.
* Reported: the share of the old model's gap the queue explains, 1 - mean(SEEN - PRED_Q) / mean(SEEN - PRED); the mean preload
  queue ahead at arrival; each preload's own read rate (bytes / d_i).

## What could mislead, named now

* **Clocks.** Arrival and admission are on the client's clock plus the engine's admit_ms (measured from the engine's arrival_time);
  the network gap is about a millisecond. Enqueue order comes from the scheduler's lines, read in file order.
* **Two ranks (Llama-2).** Each rank runs its own promote thread; the request is ready when the slower rank finishes: c_i is computed
  per rank and the later one kept.
* **The bound is an upper bound.** A later admission does not make R's hit free; the realistic gain is below UB. A small UB is
  decisive; a large one only says the pilot is not ruled out.
