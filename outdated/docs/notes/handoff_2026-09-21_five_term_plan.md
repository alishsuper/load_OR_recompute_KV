# Handout 2026-09-21 — the five-term plan for the meeting of Fri 2026-10-02

*Written in a DISCUSSION session (no queue edits, no runs were made there). This file is the input for the session that creates the
tasks in `data/task_queue.json` and runs them. Everything under "Verified today" was read in the code or produced by a shipped tool
on 09-21; everything under "Proposed" is a plan, not a fact. Full meeting record: `docs/meetings/meeting_2026-09-21_feedback.md`.*

## 0. What happened, in five lines

- 09-21 09:00 meeting: **the A100 is approved** for the experiments (details pending; the A100 is OUT of this plan — user: "skip A100
  for now").
- On slide 3 (`h* = Q / (R·p − k)`) the professors asked for the MODEL to be completed: Q1 why only the SSD time — CPU? GPU?;
  Q2 is the load time worst or average?; Q3 does the recompute time consider **GPU load** (they care about GPU load, not only SSD
  load)?; Q4 the **decision time** matters, check it; Q5 say exactly **where and when** the decision happens.
- User's clarification: the model has **five terms** — time from GPU, time from CPU, time from SSD, time to recompute, **plus the time
  to decide**. **No term is dropped because it is small**: *"under some GPU load the value of some of those times might be huge."*
- Never write "free", "≈ 0" or "negligible" for any of the five. Each is a measured function of load, reported as average AND tail.
- The advisor asked for a short to-do list: §4 of the meeting record (six items). This handout turns it into tasks.

## 1. The user's decisions (09-21) — do not re-ask

| decision | the user's words |
|---|---|
| Target the **Fri 2026-10-02** end of the window (Tue 09-29 – Fri 10-02). | "I think we can target Friday first." |
| Partial is fine. | "Even some tasks are not complete, it's fine. we present what we have that moment." |
| A100: not in this plan. | "let's skip A100 for now, it doesn't impact our gpu server I guess" |
| **The Crucial matters in ONE way: when to stop it and replace it.** Buying a new one has no blocker EXCEPT that the user must PROVE to the advisor that the old one cannot be used any more; a working drive cannot be replaced. So: never ration writes, never reorder tasks to spare it — but keep the stop rule sharp and the proof ready (§7, T120). | "we still should care about crucial but only in terms of when to stop it and replace it ... we don't have a blocker to buy a new crucial. but I must prove to my advisor that we can't use the old one anymore" (refines the earlier "don't worry about crucial") |
| Task creation and runs happen in the other session; this one only discussed. | "this kinda of work with adding to the queue will be done in another session" |

The drive guard still runs — it protects the RESULTS (arms on a slow drive are void), not the drive. State on 09-21 afternoon:
`tools/drive_gate.py --launch` → **PROBE** (slow-sample fraction 62 % on 09-20, 80 % on 09-21; both were store-all LMCache nights with
24 and 15 busy samples; the last probe PASSED 09-20 16:46 and is the baseline: p25 1.24 GB/s, 0 % slow windows; worst within-arm slope
+93 ms/1k; SMART: 583.48 TB written, used 57 %, spare 99 %, media errors 0). So the first engine session starts with the 20-minute
probe; that is the machinery working, not a reason to reorder anything.

## 2. Verified today (facts the tasks can build on)

1. **Where the prototype decides.** In every tensor-parallel worker, at `LocalDiskBackend.batched_contains`
   (`lmcache_hook/rlkv_lmcache_gate.py:657`, `_wait_declines` at `:469`); a decline returns 0 hit chunks = a MISS; the scheduler takes
   the minimum over workers. It prices ONLY the disk backend.
2. **When.** Once per request, at the scheduler step that first takes the request from the waiting queue: the connector's
   `get_num_new_matched_tokens` (`.venv_lmcache/.../lmcache/integration/vllm/vllm_v1_adapter.py:1359`), AFTER vLLM's own GPU prefix
   match (`num_computed_tokens`), BEFORE KV blocks are allocated. The load runs later, in `start_load_kv` (`:763`), inside the first
   forward step (`enable_async_loading: False`).
3. **Where LMCache applies its own token threshold** — the proposed decision point: `vllm_v1_adapter.py:1457`
   (`min_retrieve = self.config.min_retrieve_tokens`; below it LMCache skips the retrieve "but record[s] for save skip", i.e. the hit
   count is kept and declined chunks are NOT re-written — the prototype's decline-as-MISS re-writes them: T110's +40 % writes).
4. **The decision is on the scheduler's critical path.** `lmcache/v1/lookup_client/lmcache_lookup_client.py`: `lookup()` →
   `self.transport.send_and_recv_all(msg_buf)` (`:140`, blocking, to every worker) → `min(results)` (`:158`); the server side is a
   THREAD inside each worker process (`:200`, `:262`). Our 6 / 11 / 14 µs "checking time" (proposal §3.3) is the dictionary walk
   alone, measured offline on LMCache's class; it excludes the round trip and the wait for a busy worker's thread.
5. **GPU load is not in the rule.** `PREFILL_US_PER_TOKEN = 300` is a constant (`rlkv_lmcache_gate.py:64`); the module's own comment
   (`:61-63`): the hook "cannot see vLLM's scheduler, so it cannot re-measure it or the GPU backlog here". T30's banked step-level
   range (244–313 µs/token Llama-2, 208–405 Qwen) already hints that `p` moves up to 2× with load.
6. **"Worst or average?" — a recent average.** EMA 0.9 / 0.1 of the per-read service rate (`_note_service`, `:375`) and of the wait
   finished loads suffered (`_fin_end`, `:398`). We report mean TTFT.
7. **The tail is already visible in banked data.** `tools/wait_arm_trace.py lm_f1l_minret lm_f1l_fin lm_f1q_disk` (T110):
   Llama-2, the rule's arm, one-document loads (3,328 tokens, n = 54): **median 0.39 s, mean 2.60 s, p90 5.84 s**; the fixed-K arm's
   two-document loads (n = 170): median 3.66 / mean 3.98 / p90 8.81 s; Qwen as shipped: 0.02 s / 0.05 s, p90 0.03 / 0.08 s. The
   "recompute" column beside them is the constant 300 µs × tokens. The tool does not split a load by the level that served it, and
   LMCache's `Retrieved … cost … ms` line does not name the backend.
8. **A CPU-only LMCache arm already exists in the runners.** `scripts/t108_length_threshold.sh:144-149`: `DISK=0` drops
   `LMCACHE_LOCAL_DISK`, leaving `LMCACHE_LOCAL_CPU=True`; engine `--max-num-seqs 4 … --scheduling-policy priority`; client
   `--rate 0.10 --burst 1 --concurrency 8` (`:174`). So **four of the five terms (GPU, CPU, recompute, decision) can be measured
   against GPU load with no SSD in the path.**
9. Queue: `data/task_queue.json`, fields `id, status, priority, title, why, passes_if, fails_if, claims, risks, machine_hours,
   work_hours, start, eta_end, notes, order, result`; the last registered id is T110, so the ids below (T111–T118) are free
   suggestions — the creating session assigns the real ones.

## 3. The model to write down (the spec the other tasks measure against)

For one request with prompt `L`, whose cached prefix is found `h_G` tokens in the GPU, then `h_C` in CPU memory, then `h_S` on the
SSD (a prefix: each part starts where the previous ends), under GPU load `g` (running requests, waiting requests, tokens in the step)
and drive load `d`:

    TTFT(cut) = W(g) + t_dec(g) + T_GPU(h_G; g) + [cut ≥ C]·T_CPU(h_C; g) + [cut = S]·T_SSD(h_S; g, d) + T_rec(L − loaded(cut); g)

    decision:  cut* = argmin over cut ∈ {GPU only, GPU+CPU, GPU+CPU+SSD} of TTFT(cut)

- `t_dec` is paid on every cut, and — because the scheduler blocks on it — by every running request too (report both).
- Slide 3's `h* = Q / (R·p − k)` is the special case: `h_G = h_C = 0`, `t_dec = 0`, `T_rec = p·h` with `p` constant, and `T_SSD`'s
  wait `Q/R` measured as a recent average. State it as that: the simplification, with each dropped term named.
- For each term say what the estimator is (recent average / quantile) and what it would be if priced at an upper quantile.
- Wording rules that still hold: never "scheduling" for our rule (it READS the scheduler's state; it reorders, delays, drops
  nothing); "waiting reads", never "backlog"; "write admission", never bare "admission"; no numbered novelty.

## 4. Proposed tasks (priority order; "must" = present on 10-02 even if everything else slips)

**T111 — MUST — the five-term model, written.** Rewrite proposal §3 around §3 above; replace "a GPU hit is free" (§3.3),
"`t_chk ≈ 0` is a safe assumption" (A3) and the single-tier inequality; add the estimator column (average vs tail). Off engine.
Deliverable: 1 page + the content for one slide. *work ≈ 4 h.* Do it FIRST: it is the spec for T113's timers.

**T112 — the banked logs, split and tailed.** Extend `tools/wait_arm_trace.py` (test in the same commit): per arm and hit length,
mean / P50 / P95 / P99 of LMCache's whole-load time; the rule's priced load time against the load's actual wall time (prediction
error); try to split DRAM-only loads from loads that touched the disk (join the hook's read accounting to the `Retrieved` lines by
time and rank; `wait_fin_no_disk` only counts). **Known risk:** the split may be impossible from banked logs — then say so and let
T113 provide it. Also pull T30's `p` values against the load they were measured at. Off engine. *work ≈ 4 h.*

**T113 — timers for every term (default off, one flag).** Suggested `RLKV_TERM_TIMERS=1`, one log line per request keyed by the
request id (**needs `RLKV_TTFT_FEED` set, or the join degenerates** — T89):
  - `t_dec`: wall time of the lookup as the SCHEDULER sees it (around `lookup_client.lookup` inside `get_num_new_matched_tokens`),
    and, inside the worker, the rule's own arithmetic (`_wait_declines`) — perf_counter_ns;
  - the scheduler's state at that moment: running, waiting, tokens scheduled in the step, free KV blocks (= the board's B / S / G);
  - per load, per level: bytes and wall from `LocalCPUBackend` and from `LocalDiskBackend` separately (so `T_CPU` and `T_SSD` stop
    being one number), and the whole `retrieve` wall;
  - `T_rec`: prefill tokens and wall per engine step with the step's batch composition → effective seconds per token under load;
  - `T_GPU`: what a GPU-prefix hit costs the request (block-table match time; and whether the matched blocks were still there
    when the request ran).
  Process: side branch / worktree (serving path); a contract test per monkeypatch + a smoke test on the real classes; **add the new
  counters to `tools/effect_gate.py` first**; all banked arms stay reproducible with the flag off. **The timers themselves are a
  term:** T114 must carry one timers-on / timers-off pair at one load level — by the professors' own principle "the timers cost
  nothing" is a measurement, not an assumption. *work ≈ 1–1.5 days.*

**T114 — MUST — the GPU-load sweep, CPU tier only (no SSD in the path).** Both models, `DISK=0`, offered load at four levels — vary
the client's `--concurrency` (suggest 1 / 4 / 8 / 16) at the banked `--max-num-seqs 4`; if a second night exists, repeat at
`--max-num-seqs 8` to separate "queue wait" from "bigger batch". All levels of one model in ONE session (control beside treatment;
concurrency 8 is the banked configuration and is the anchor). n = 1,000 per arm unless a truncation check says otherwise.
Deliverable: THE table — five terms × load level × {mean, P50, P95, P99}, with `T_SSD` left blank. Register before the run:
  - *valid if* every arm has hit tokens > 0 (`PYTHONHASHSEED=0`), timer lines for ≥ 95 % of requests, and the join to the client's
    results is 1:1; *invalid* otherwise;
  - registered predictions (so the result can surprise us): (a) effective recompute seconds per token grows with load — by how much
    is the open number; (b) `t_dec` as the scheduler sees it is ≥ 10× the offline 14 µs at the highest load; (c) `T_CPU` for a
    one-document hit stays under its recompute time at every level. A prediction that fails is a finding, not a failed task.
  *machine ≈ 8 arms × ~45 min ≈ 6 h (one night) + the timers pair; work ≈ 3 h.*

**T115 — the SSD term under the same load levels.** `DISK=1`, timers on: Qwen as shipped, and on Llama-2 LMCache's K = 4,096 beside
the corrected rule (T110's pair), at two load levels (concurrency 8 = banked, and 16). If T114's timers pair shows no TTFT shift
(|Δ| within the pairing band), the concurrency-8 half **counts as T110's second session** (three owed, one banked); otherwise it is
a separate measurement and T110's sessions stay owed. Starts with the drive gate's probe (§1). Read the arm with
`tools/wait_arm_trace.py` BEFORE reading its TTFT; grep the serve log for `Errno 28`. *machine ≈ 6–7 h; work ≈ 3 h.*

**T116 — MUST — the where / when figure.** One request's life on a timeline: arrival → waiting queue → the scheduler step takes it →
vLLM's GPU prefix match → LMCache lookup (round trip to the workers) → **the decision** → block allocation → first forward step:
load from CPU / SSD → prefill of the rest → first token. Mark the prototype's decision point (in each worker, at the disk lookup)
and the proposed one (scheduler side, LMCache's `min_retrieve_tokens` line), and where each of the five terms is spent. Schematic,
no measured number on it. Deck rules: the slides session owns `slides/`; **propose the figure and wait for the user's go**; svg +
png + editable pptx; self-contained meeting folder `slides/10022026/`. *work ≈ 4 h.*

**T117 — STRETCH — decide on the scheduler side, with the GPU's state.** Only after T114 says which terms move. Move the decision to
`vllm_v1_adapter.py:1457`'s comparison (monkeypatch from `lmcache_hook/`, nothing edited inside the venv): one decision per engine
(ends the rank split, A4), hit count kept (ends the re-writes), scheduler state visible. The workers' drive state (`R`, the
finished-load wait) has to reach the scheduler: piggy-back on the lookup reply or publish to `/dev/shm` as the admission latch does
(`_gate_publish`). Replace the constant `p` with the value measured at the hit. Default off; contract + smoke tests; side branch.
If it is not finished by Tue 09-29, present the design and T116's figure, not a half-built arm. *work ≈ 2–3 days.*

**T118 — STRETCH — first run of T117** against LMCache as shipped and K = 4,096, both models, one session, bars registered before
the run. Only if T117 is merged and smoke-tested by Tue 09-29 night.

**T119 — MUST — the 10-02 deck.** The model (T111), the table (T114, + T115's column if banked), the decision time (from T114), the
where/when figure (T116), "what is next" (T117, the A100, alternating load). Every mean has its P50 / P95 / P99 beside it.

Deliberately NOT in this plan: the A100 bring-up; the alternating light / heavy load experiment; the remaining two T110 sessions
beyond what T115 yields; anything whose purpose is to spare the drive (§7 is about PROVING its end, not postponing it).

## 5. Calendar (target Fri 10-02; slip order = drop from the bottom of §4's stretch items upward)

| days | work | engine |
|---|---|---|
| Mon 09-21 – Tue 09-22 | T111 model; T112 banked logs | idle (or T110 session 2 if the other session wants the night) |
| Tue 09-22 – Wed 09-23 | T113 timers + tests, on a side branch | smoke only |
| Wed 09-23 night – Thu 09-24 | T114 sweep (+ the timers pair) | one night |
| Fri 09-25 – Sat 09-26 | T115 SSD term; analysis of T114 | one night (probe first) |
| Sat 09-26 – Tue 09-29 | T117 build (stretch); T116 figure proposal to the user | — |
| Tue 09-29 night | T118 (stretch) | one night |
| Wed 09-30 – Thu 10-01 | T119 deck; T116 final; dry run of the answers to Q1–Q5 | — |
| Fri 10-02 | meeting (day inside the window not yet fixed — if it moves earlier, the MUSTs still stand by Mon 09-28) | — |

## 6. Process reminders that bite on exactly these tasks

- Tests in the same commit for every fix / feature; contract tests for monkeypatches; smoke on the real class.
- Serving-path changes on a side branch / worktree, merged by the launch wrapper at the last marker; no serving-path commit mid-pair;
  never touch main between a marker and the launcher's commit; never edit a running script.
- Verify by effect at request 300 / 1,500; new counters go into `tools/effect_gate.py` first.
- `PYTHONHASHSEED=0` on every LMCache arm and hit tokens > 0 required; `RLKV_TTFT_FEED` set for any per-request join.
- Control beside treatment in the same session; full suite at the chain gate; preflight + GPU gate (shared box); retry-on-hang for
  Llama TP = 2 starts; kill by pid.
- Llama's sign flips at n = 600: truncation-check any shortened arm.
- Commit locally after every task; no push; `slides/` is gitignored.

## 7. The Crucial: the stop rule, and the proof for the advisor (added 09-21 evening, after the user's refinement)

**Status today: there is NO case for replacement, and the record should say so.** The same 400 GB footprint replay, same parameters:
nearly new (09-01, 80 h, 2 % used): p25 1.21 / p75 1.27 GB/s, no stalls (`docs/notes/experiment_ledger.md`, "Test 2"); on 09-20
(57 % used, ~565 TB written): p25 1.24, mean 1.25, 0 % slow windows — the recorded baseline. It is as fast as when it was new. SMART
09-21: 583.48 TB written of a 600 TBW rating, used 57 %, spare 99 % (threshold 5 %), media errors 0, critical warning 0. The one amber
light is the slow-sample fraction (62 % / 80 % on 09-20 / 09-21), taken on store-all nights with 24 / 15 busy samples; the gate
answers it with a probe, and the probe decides.

**Proposed stop rule (to be agreed with the user, and ideally shown to the advisor BEFORE it fires — a rule agreed in advance is a
proof; a rule written afterwards is an argument):**

| tier | condition | why the advisor can accept it |
|---|---|---|
| HARD — any one | SMART `critical_warning` ≠ 0, or `media_errors` > 0, or `available_spare` ≤ 10 %, or `percentage_used` ≥ 100 %; or kernel I/O errors / the drive turns read-only | the manufacturer's own counters; no interpretation (the gate already REFUSES on these) |
| PERFORMANCE — the Kingston's way, the likely one | the footprint probe FAILS against the baseline (p25 < 60 % of 1.24 = 0.74 GB/s, or slow windows > 10 %) **twice, ≥ 12 h apart, the second after TRIM and an idle period** | the same byte-identical test, new → 09-20 → failing: one table, as in `docs/notes/ssd_purchase_case.md` (that format convinced once) |
| CONSEQUENCE — supports the above | ≥ 2 arms VOIDED by the in-arm drive keeper (wait slope ≥ +500 ms per 1,000 requests, or stall share ≥ 50 %) | shows the research is blocked, not only a benchmark |
| SUPPORTING FACT — not a trigger alone | past the rated 600 TBW (16.5 TB to go on 09-21; T115 + T118 + probes ≈ 13–15 TB, so it is crossed around the week of 09-28) | "past rated endurance, out of warranty" is understood at once — but a drive that still passes the probe is a working drive, and by the user's own rule a working drive is not replaced |

**T120 (proposed, small, off engine) — make the proof collectable on the day it is needed.** Two gaps found 09-21:
(1) SMART is not archived (`logs/nvme_smart/` holds one file, from 08-27; `logs/write_budget.csv` keeps sectors written only) → a
daily snapshot by serial, so every counter has a trend; (2) only ONE probe exists (the 09-20 baseline) because probes run only when
the gate asks → run the probe on a fixed rhythm as well (before every SSD session, at least weekly; 20 min, ~0.75 TB), so the
advisor sees a line, not a single point. Plus `tools/drive_case.py`: one page generated from the logs — SMART table, TB written
against the rating, the probe series against the day-0 and 09-20 numbers, the slow-sample trend, the voided arms, the replacement
part (2 TB, per the 09-09 note) — with a test. *work ≈ 3–4 h.* Nothing in T111–T119 waits for it.

## 8. GPU load and the novelty: what is already published (added 09-21 evening) — READ BEFORE ANY NOVELTY SENTENCE

The user asked whether "compute the GPU / CPU / SSD / recompute times and pick the best, with GPU load in it" can be a new novelty.
**As a structure it is published.** Verified at source on 09-21 (`reference_papers/mooncake-2407.00079.pdf`, §6.1 + Algorithm 1,
quotes grepped in the PDF text):

- Mooncake's Conductor computes, per prefill instance, `TTFT ← Ttransfer + Tqueue + Tprefill` and takes the minimum; *"a cache-aware
  global scheduling algorithm that accounts for both the prefill time due to the prefix cache and the queuing time associated with
  the load on the instance"*.
- Its estimators are OFFLINE: *"we employ a predictive model derived from offline test data"*; *"The queuing time for a request is
  calculated by aggregating the prefill times of all queued requests."*
- It names the hard part we measure: *"More difficulty lies in predicting the transfer time because it is determined not only by the
  size of the transferred data but also by the current network status, especially whether the sending node is under congestion."*
- It ASSERTS the decision time away — the professors' Q4: *"TTFTs are computed in parallel, rendering the processing time negligible
  compared to the inference time."*
- §6.2: *"This threshold is currently adjusted manually, but can be adaptively adjusted by an algorithm in the future."*

From the project's own record (`docs/analysis/RELATED_WORK.md`; read in full earlier, not re-verified today): **py-kvcache**'s code
has a load / defer / decline planner that prices a MODELLED storage queue and the GPU backlog, calibrated offline (*"Nothing is
measured or fitted while serving"*); **Cake** never decides — it computes from the front while loading from the back, so the GPU's
share moves the split by itself (GPU share emulated by a token budget; the single-resource fallback is its future work);
**CacheFlow** has a batch-aware restoration scheduler and names *"resource contention under batched serving"* (emulated link, never
declines); **CachedAttention** fetches from the job queue (scheduler-aware prefetch; never decides); **PBKV / LLM-Prefetch** let GPU
idleness gate PREFETCH, not fetch-or-recompute. NOT yet read at source here: SGLang HiCache's prefetch-stop policies (recalled: a
best-effort mode stops the prefetch when the GPU is ready and recomputes the rest — GPU readiness sets the cut), Strata (2508.18572,
in the corpus).

**Recommendation given to the user (09-21; the user has not decided):** do NOT add a novelty; WIDEN the one we have — "the threshold
is computed per hit from what BOTH resources are doing at that moment: the drive and the GPU; every term measured while serving" —
against Mooncake (offline fits, cluster routing, manual threshold) and py-kvcache (offline calibration, modelled backlog). Never
write "first to consider GPU load" or present "compute the times, take the minimum" as new. The possible SECOND novelty, later and
only if T114 shows the GPU terms move: pricing what a declined hit costs the OTHER requests on a busy GPU (the externality; today
"open, and not claimed").

**T121 (proposed, off engine, ≈ 1 day, before T119's deck): prior-art sweep on GPU-load-aware load-or-recompute** — read at source:
Mooncake §6 in full, py-kvcache's planner code, SGLang HiCache prefetch policies, Strata, CacheFlow's scheduler, plus a fresh search;
update RELATED_WORK §0 and the quotes registry; every quotation grepped in the PDF text.

## 9. Host CPU load (added 09-21 evening, the user's question: "how about cpu load? is it important too?")

**Yes, and our own record already shows it.** 08-27 A/B on our own tier stack (`docs/notes/experiment_ledger.md`, "B/A = 1.58×"):
switching the host's CPU power state from `performance` to `power-saver` moved the tier's per-lookup wait 1.58× (14.7 vs ~9
s/lookup) with EngineCore at 74 % and the workers at 89 % CPU, while the GPU-bound bypass arm did not move; restated two days later
as "the host's power state and the drive's state both move it". `logs/host_state.csv` (load1, PSI, MHz, profile) runs beside every
arm, so every banked arm already has its host state.

**Two meanings to keep apart on every slide:** (1) CPU MEMORY is a level of the cache — "time from CPU" is one of the five terms;
(2) the HOST CPU is a shared resource that stretches several terms at once: the SSD read path (kernel I/O, LMCache's serial event
loop, copies into pinned buffers), the CPU→GPU copy, the decision (a lookup thread competing under the GIL inside the busy worker;
one scheduler process), even recompute (kernel launch from a busy worker). So host-CPU load is a LOAD VARIABLE, not a sixth term:
the terms become functions of (GPU load, host-CPU load, drive load).

**What it does for the novelty:** it is the strongest argument for "measured while serving". With three resources moving the
answer, an offline fit (Mooncake) or an offline calibration (py-kvcache) knows the state of none of them; a rule that measures each
term as it finishes follows whichever resource is slowing the machine, with no CPU model at all. Say it that way; do not add a
"CPU-aware" claim. Two honest limits: the measurement follows a change only as fast as its average does, and only on paths that
are exercised (the probe question again). Prior art on host CPU in this decision: NOT checked — add to T121's sweep (the two
LMCache / NVMe characterisation papers in `reference_papers/` are the first to read).

**On this 48-core box "CPU load" will not look like high utilisation** — the suspects are single threads (the GIL in each worker,
LMCache's event loop, the scheduler process). Measure per process / thread, never the machine-wide load average.

**Plan impact (small, no new axis next week):** T113 adds per-process CPU % (EngineCore, each worker) and the split of a load's
wall time into disk read / queued inside LMCache / copy to the GPU; T119 cites the 08-27 A/B; OPTIONAL T114b: one load level of
T114 repeated under the `power-saver` profile (the knob of the 08-27 A/B; the profile keeper needs its hold marker; it is
machine-wide, so check the shared-hardware etiquette first) to show which of the five terms stretch. No GPU × CPU × drive sweep.
