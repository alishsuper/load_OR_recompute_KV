# The learned fetch-or-recompute controller — plan and pre-registration

*Written 2026-08-28 17:45 after the advisor's 1:1: he accepted the decision (fetch or recompute a tier
hit) as the place where the value is, and objected to the mechanism — one constant, 256 MB of fetches
in flight, is too simple. Our own data agree: the constant loses at 74% load and wins at 84% (open-loop
sweep), captures 26% of the per-request ceiling (same-state triple), and the right threshold moves with
the SSD's service state (risk 1). The paper's shape becomes: a learned per-hit controller, with the
constant gate as the baseline it must beat. This lane is now PRIMARY for next week.*

## What is already established (no GPU needed to cite)

| fact | number | source |
|---|---|---|
| the decision has a ceiling | per-request oracle 1,944 ms over the best constant (v9 triple); 1,769 on the v4 pair | ledger 08-27, 08-28 16:50 |
| the constant gate's share | 497 ms = 26% of the ceiling (gated_g9 on the v9 sequence); closed-loop same-session +957 ± 96 (t=10) vs always-fetch | ledger 08-28 17:08 |
| the decision is learnable from pre-decision state | out-of-fold policy 1,147 ms = **59%**; congestion features alone 51%, hit features alone 18%; 41–51% on two other pairs; 19% on the slow-state pair | `tools/gate_learnability.py`, ledger 08-28 16:50 |
| what carries the signal | with 4–6 requests in flight fetching wins +1,561 ms (71% of requests); with 7–8 it loses −6,972 ms; SSD-resident hits pay +850..+1,090 to fetch | same |
| why one constant cannot be right | value depends on load (sweep) and on the drive's service latency (121–163 ms fast vs 187–227 ms slow, risk 1) | ledger 08-28 12:35 |

## The controller (what "smarter" means here)

Per tier hit, choose **fetch** or **recompute** from a context vector measured at decision time:
`bytes_in_flight, requests_in_flight, ema_ttft_recent, hit_tier (GPU/DRAM/SSD), hit_bytes,
ssd_service_latency (EMA of the lookup wait, or the drive's await)`. Two actions; reward = the TTFT
of that request (assignable per request, arrives seconds later). Learner: a contextual bandit
(Thompson sampling over a linear model per action, or LinUCB), updated online inside the serving loop —
`bounded_fs_tier.py` already has the decision point (the 256 MB test); the learner replaces the test.
No long-horizon credit assignment in step 2; full RL only if step 2 leaves headroom that depends on
sequencing (fetching now hurting later requests).

## Steps, in order, each with its falsifier

| step | arms (GPU) | what it establishes | pre-registered outcome | falsifier |
|---|---|---|---|---|
| 0 offline (done 08-28) | none | learnable share of the ceiling | ≥ 40% | < 30% ⇒ lane stops, constant + adaptive rule only |
| 1 **adaptive rule** | 2 × 2.4 h, same session: fixed 256 MB vs cap set from `ema_ttft_recent` / utilisation (~20 lines + contract test) | the strongest *hand* baseline; also the instrumented arm that logs the context per hit for step 2 | adaptive beats fixed by +200..+600 ms (t > 3); reaches ~40–50% of the ceiling | adaptive ≤ fixed at t > 2 ⇒ the congestion signal is not usable online; step 2 still runs but must beat the fixed gate |
| 2 **contextual bandit** | 2 × 2.4 h, same session: adaptive rule vs bandit (context above, online updates, exploration ≤ 10% of hits) | the learned controller | bandit beats the adaptive rule by ≥ 300 ms (t > 3) and reaches ≥ 55% of the ceiling; p99 not worse | not ≥ 300 ms at t > 3 ⇒ contribution is "adaptive rule", reported as such |
| 3 slow-state robustness | 1 pair when the box is in the slow state (guard-detected) or under `power-saver` | does the controller adapt where the constant fails? | bandit's advantage over the fixed gate is larger in the slow state | smaller ⇒ the drive signal is not being used; feature ablation |
| 4 GQA side | Qwen: fixed vs bandit, 2 × 2 h | the controller must not hurt the model that pays for fetching | within ±150 ms of the fixed gate | < −300 ms ⇒ the controller is MHA-only and is scoped so |
| 5 full RL | only if step 2's residual (ceiling − bandit) depends on sequencing | — | — | — |

Strong baselines a reviewer will ask for, all in the step-2 comparison table: fixed gate · adaptive
rule · MTDS-style estimate rule (decline iff estimated load time > recompute time, nominal bandwidth;
resolved by arithmetic to "always fetch" on our hardware, ledger 08-28) · oracle (upper bound).

## Guards and honesty rules for every learned arm

- Same-session pairs only; the runner's same-state guard on both arms; check 9 at the end; both arms'
  lookup waits reported beside the delta; throughput reported beside TTFT (closed loop amplifies ~5×).
- Verify by effect: the learner must log its decisions and its parameter updates (a learner that never
  updates is a constant with extra steps); the pair is VOID if the update count is zero.
- The context must be *measured*, never estimated from nominal numbers — that is the sentence that
  separates us from MTDS.
- Pre-registration before any arm; falsifiers as above; results reported as measured.

## Cost and calendar

Step 1 ~5 h GPU (Sat evening, after the recovery test), step 2 ~5 h (Tue), step 3 ~3 h, step 4 ~4 h.
Code: adaptive rule ~½ day; bandit ~1½ days with tests; both are inside `bounded_fs_tier.py`'s
decision point plus a small learner module with contract tests. First learned result: Tue/Wed 09-01/02.

## T21 — store admission (write less), added 2026-08-28 23:05

*Why:* T19 shows the drive switching into its slow service level on its own under ~1.5 GB/s of
sustained mixed I/O, 55–70% of the time once busy. The tier stores EVERY evicted block (400–900 MB/s
of writes); most stored blocks are never fetched (v9: 777k stores vs 129k loads on Qwen-scale numbers,
6.0 TB evicted in 2 h). Writing less keeps the drive in its fast regime more of the time AND is itself
a per-block decision the controller can own — the write-side twin of fetch-or-recompute.

*Design, cheapest first:* (1) a hand rule — store only blocks whose prefix was seen ≥ 2 times
(reuse-gated admission, as flash caches do: Flashield/CacheLib prior art for the mechanism) or store
at most X MB/s (rate cap); (2) the same-state pair store-all vs admission-gated on Llama, 4,800 each,
gate fixed; (3) if the drive's await drops and TTFT does not rise, the learned controller gets a
second action. *Pre-registration to write before the arm:* drive await falls into the fast band
(< 165 ms) for the whole arm; hit rate falls by less than the fetch-wait gain; TTFT not worse than
store-all. *Falsifier:* TTFT worse at t > 2 ⇒ the tier needs every block and the drive's regime is the
price. GPU ~5 h; code ~½ day (admission at `submit_store` in `bounded_fs_tier.py`, contract tests).
State: **planned, slot TBD** (after T5/T16; candidate for Sunday if the weekend chain finishes early).

## T22 — drive-only replay of the tier's I/O pattern (no GPU, exclusive disk), added 2026-08-28 23:15

*Purpose:* the last step that turns "the drive switches levels on its own" from inference into
demonstration: reproduce the tier's access pattern on the Kingston WITHOUT vLLM — ~1,600 outstanding
128 kB requests, reads ≈ writes at ~1.5 GB/s, files created and unlinked as the tier does — for
60–90 min while sampling per-request latency every 10 s. If the latency alternates between the
~120–160 ms and ~190–230 ms levels with no engine, no client and no host change, the cause is the
drive's own regime under sustained mixed load, full stop. If it never leaves one level, something in
our stack (not the drive) makes the difference and we look there. *Tool:* fio if present, else a
small Python O_DIRECT driver with a thread pool. *Placement:* needs the disk to itself — the first
gap in the chain (Sunday ~05:30 after ctx_sweep, before deck work) or any aborted-arm gap. ~1.5 h.
*Pre-registration:* both levels appear within 90 min; share of slow ≥ 30%. *Falsifier:* one level
only for 90 min at the tier's load ⇒ the switching needs vLLM's specific pattern (then instrument the
tier's own per-load latency and look there).

## T23 — the final paper run, added 2026-08-28 23:30 (user)

*When:* after every queued task is done and every open risk is closed or scoped. *What:* one
clean, continuous re-run of every pair the paper cites — same code version (tagged), same boot,
pinned profile, trimmed drive, all watchers and guards up, every arm same-session with its control,
pre-registration restated from the banked numbers, check 9 on every pair — so that every number in
the paper comes from one reproducible chain and every result can be explained on the spot. Pairs:
Qwen tier on/off · Llama tier on/off · Llama gate pair · Qwen gate pair · adaptive pair · bandit pair
· LMCache 3-arm set · open-loop sweep (3 points) · Llama-3 pair · warming (Llama + Qwen) · T21 store
admission if it made the paper. *Cost:* ~40 h of GPU (≈ 2 days) plus a day to regenerate figures and
tables from the fresh files. *Falsifier for the whole paper:* any pair whose sign flips against its
banked version ⇒ that claim is reported at the weaker of the two. State: **planned, after all risks.**

## T15 — A100 replication set (advisor offered access 2026-08-28; needs advance notice)

*What it answers:* risk 5 (do the signs and the controller's value transfer to datacenter hardware?)
and the hardware half of risk 1 (does the slow substrate state exist at all on an enterprise SSD?).

*What we need to know about the server before asking for dates (send as a checklist):*
GPU count and memory (A100 40/80 GB), CPU and DRAM, **the local NVMe** (model, capacity we may use —
we need ~450 GB for the tier — enterprise or consumer, mount options), OS access (sudo for
`powerprofilesctl`/`fstrim`/`nvme smart-log` or not; we can run without, with fewer traces), Python
3.12 + CUDA driver for vLLM 0.26, and whether we may keep ~30 GB of model weights (Llama-2-7B,
Qwen2.5-7B, Llama-3-8B) and ~100 GB of logs on it for a week.

*What we run (same session each, all guards and watchers up, geometry from `tools/tier_geometry.py`
recomputed for the A100's KV size):* Qwen tier on/off · Llama tier on/off · Llama gate pair (fixed) ·
adaptive pair · bandit pair · one open-loop point — ~26 h of GPU, plus ~6 h of setup and smoke
arms. Pre-registered before it runs: signs as on the 3090 box; the slow state absent (drive await
unimodal) if the NVMe is enterprise-class; the controller's value present on both boxes.

*When to ask:* only once the runners are proven unattended here (after this weekend) and the
controller result is in — i.e. propose a window for the week of 09-07, told to the advisor at the
Monday meeting so he can coordinate with the other students. State: **planned, date to request Mon.**

## Reorder and the T20 decision rule (agreed 2026-08-28 23:50)

*Step order after the weekend:* **step 3 (slow-state robustness) BEFORE step 4 (GQA side).** The slow
drive state is where the constant fails and where a measuring controller should shine — the
advisor's argument in one experiment — and it can now be induced on demand (`power-saver` with
`logs/PROFILE_HOLD` set, EPP re-verified before the engine starts). The GQA side is a scoping check
and runs after it.

*T20 decision rule (TTFT reward + richer context), decided from step 2's data, not in advance:*
after `bandit_pair` lands, read the bandit's fitted weights and its per-arm stats
(`bandit_w_bytes`, `bandit_w_rate`, `bandit_w_jobs`, share of deferrals, and the delta vs the adaptive
arm).
- If the learned delay model is essentially bytes-in-flight ÷ rate (the adaptive rule's own quantity
  — |w_bytes| and |w_rate| dominate, w_jobs ≈ 0) AND the delta vs adaptive is < +300 ms at t > 3, the
  delay reward is exhausted: **build T20** on Tuesday (per-request TTFT from the API layer back to the
  tier, keyed by request id; context adds the hit's size and tier and the recent-TTFT trend) and run
  the TTFT-reward bandit as the Wednesday pair, before step 3.
- If the bandit clears +300 ms at t > 3, T20 is deferred; step 3 runs Wednesday as planned.
- If the learner was inert (VOID by the runner), fix and re-run before either.

**Step 1 RESULT (08-29 11:17, `gated_g11 : adaptive_g11`, same session, same-state guarded):** the
adaptive rule beats the constant by **+241 ± 68 ms (t = 3.5, n = 4,796)**, p99 20.7 → 18.0 s, throughput
+6.4%; both arms' waits 6.9 / 6.0 s/lookup (check 9 WARN 1.16×, the treatment lowers the wait as the
gate does). By segment: fill 0–600 **−270** (the 256 MB fallback until loads complete, then a cap that
opens toward 2 GB while the fill rate is high), steady 600–2,400 +278, 2,400–4,800 +340. Verified by
effect: ADAPTIVE banner, cap moved 64 MB … 1.94 GB over 156,674 updates, 1,116 deferrals (fixed arm
1,462), measured load rate ~0.9 GB/s. Pre-registered +200..+600 at t > 3: **consistent, at the low end**;
the ceiling share is ~38% (constant 26% + 12%), short of the hoped 40–50%. What it says for step 2:
the online congestion signal is usable, the hand rule is a real baseline, and the +300 the bandit must
clear over it is now a hard target (a better fill-phase policy alone is worth ~270 ms per request over
600 requests). The bandit pair started 11:17.

**Step 2 RESULT (08-29 15:58, `adaptive_g12 : bandit_g12`, same session, same-state guarded): FALSIFIER
TRIPPED — the fetch-delay bandit LOSES to the adaptive rule by −887 ± 68 ms (t = −13, n = 4,800)**,
throughput −12.8%; p50 4.56 → 8.00 s but p99 22.3 → 14.3 s. Verified by effect: banner, 1,991 delay
observations, both actions (29,896 fetch / 32,376 defer, 1,745 explorations). The learner deferred 52% of
SSD hits and cut the drive's reads by 94% (sar 24 vs 427 MB/s) — it removed the tail by recomputing
almost everything, and the median paid. Why: its recompute arm's reward was the CONSTANT c = 0.5 s
(the one-sided design), while the fitted fetch-delay prediction sat at ~1.2 s, so "defer" won nearly
every comparison; the true recompute cost is roughly twice c (the offline data: SSD-resident hits pay
+850..+1,090 ms to fetch). The learner learned the delay well — weights w_bytes 0.49, w_rate −0.64,
w_jobs 0.02: the model collapsed onto bytes ÷ rate, the adaptive rule's own quantity — and then compared
it against a nominal constant. That is the MTDS Eq.-9 failure inside our own controller, and the reason
T20 exists. **T20 rule: both conditions met (delay model = bytes/rate, delta < +300 at t > 3) → run the
TTFT-reward bandit (built 13:30) as the Sunday pair.** Step 3 with `bandit` is moot; `robust_pair.sh ttft`
follows if T20 wins. Pairing: 12 PASS, WARN traversal 18.5 min (the effect), WARN substrate 1.25× (the
treatment lowers the wait), **FAIL code_version by the letter** — the T20 commit (13:30) changed
`bounded_fs_tier.py` / `bench_client.py` between the arms; the changes are inert in bandit mode (the
`ttft` branch is never entered, the client sends no header without `RLKV_TTFT_FEED`), but the rule is
the rule: recorded as FAIL, and no serving-path commit will land mid-pair again.

*Chances, stated for the record (08-28 23:50):* step 1 ~75% to beat the constant; step 2 as built
~40% to clear +300 ms over step 1 (its reward, the fetch delay, is close to what the rule computes);
with the TTFT reward and richer context ~55–60%; a publishable learned-decision result (adaptive
rule or bandit beating the constant, with the ceiling and the learned share behind it) ~85%.

*Chances revised 08-29 11:35, after step 1 landed in band (user's ask):* step 1 — done, +241 (t=3.5).
Step 2 as built **~45%** (was 40%) to clear +300 ms over the adaptive rule at t > 3: the preconditions
for learning are now shown online (the decision's value moves with a measurable state and acting on
it pays), but the bandit's reward is the fetch delay, close to what the rule already computes, and the
fill phase — the rule's visible weakness — is only ~+35 ms per request on the mean; the +300 must come
from steady state, where the offline learned policy's 59% vs the rule's ~38% of the ceiling leaves
roughly +400 ms if the online learner matches it. With the TTFT reward and the drive's service latency
in the context (steps 3–4, T20) **~55–60%** (unchanged). A publishable learned-decision result **~90%**
(was 85%): the measured-state decision now has a closed-loop number against the constant whatever the
bandit does, and each of the bandit's three outcomes (≥ +300; 0..+300; ≤ 0 with the T20 diagnosis) is
a reportable result. Full sequential RL: no evidence of sequencing headroom; not promised.


## T22 v3 — replay under engine contention (proposed 2026-08-29 03:20; needs the user's ordering decision)

v1 (fio) and v2 (the tier's exact pattern) both ran the Kingston FAST when alone (v2: 3.3 GB/s mixed,
~75 ms per 8 MB op, 75 min, one brief stall class). The slow state therefore needs the engine. v3 runs
`tools/tier_replay.py` on the Kingston concurrently with `stock_dram` (T11: GPU + DRAM tiers, no SSD
traffic from the engine, full GPU↔CPU copy traffic) for the arm's duration. Pre-registered: the
replay's throughput drops from ~3.3 toward ~1.5 GB/s and shows the two levels while the engine runs;
falsifier: ≥ 3 GB/s throughout ⇒ contention is not on the shared data path; next suspect is the
tier's own I/O threads inside the worker (GIL / scheduling / NUMA). Cost ~2.5 h (T11 runs anyway).
Proposed slot: after the bandit pair, before ol375 (Sat ~19:00). **RESULT 08-29 18:44: CONSISTENT — during
the DRAM-only engine 0.92 GB/s (98% slow windows, await 265 ms), after it 2.94 → 3.94 GB/s within minutes;
the slow state is host-side contention from the engine's data movement (ledger 18:44). Risk 1 → 🟡.** State was: **QUEUED 08-29 08:25** — the
user's go at 08:45 ("queue T22 v3 after the bandit pair"); `scripts/tier_replay_v3.sh`, chain v5.

*Engine choice, decided at build time.* The plan named `stock_dram` (T11). Its first run (08-28 04:01)
was stopped because `STOCK_TIER=1` without `SSD_BYTES` handed vLLM's unbounded fs tier to the arm;
`run_baseline.sh` was fixed the same night so that `STOCK_TIER=1` now means vLLM's own
`TieringOffloadingSpec` with a DRAM tier only and **no fs tier at all** — the only config on this stack
with full GPU↔CPU KV movement and zero engine SSD traffic (our `bypass` arms still store to the SSD:
0.28 GB/s of writes on `bypass_l3`). The v3 arm therefore runs that config, tagged `stock_dram_replay`;
its TTFT is the reverse-direction readout (does disk traffic cost a DRAM-only engine? coarse compare
with `gpuonly_v4` 6.67 s / `bypass_v4c` 6.85 s, other sessions). T11's clean stock number stays a
separate planned run. Phases in one session: replay from "server ready" until no vLLM process remains
(during), then 15 min alone (after). Verdict by `tools/tier_replay.py --analyze --engine-window T0 T1`
(`analyze_phases`): CONSISTENT during ≤ 2.0 GB/s with after ≥ 2.8; FALSIFIER during ≥ 3.0 or ≥ 90% of
after; PARTIAL between; INCONCLUSIVE if no recovery; needs ≥ 180 steady windows (30 min) under the
engine, else FAILED. Cost ~2.7 h (engine ~2.4 h + 15 min tail).

## Sunday runners, prepared 2026-08-29 13:30 (user's decisions at 13:00: defer ctx_sweep; prepare both)

`ctx_sweep` (T7) is deferred to next week; chain v6 runs bandit pair → T22 v3 → ol375 → waits for
`logs/SUNDAY_GO` and runs the runner(s) named in `logs/SUNDAY_PLAN`. Nothing starts without the GO.

**T20 — the TTFT-reward bandit (`scripts/ttft_bandit_pair.sh`, `adaptive_g13 : ttft_g13`).** Built
today rather than Tuesday so it can run Sunday if step 2 lands below +300. `bandit_gate.TTFTBandit`:
two Bayesian linear TTFT models, one per arm (fetch / recompute), Thompson sampling picks the arm with
the lower sampled TTFT; **one decision per request** (sticky for its SSD hits — the unit the reward is
measured on); reward = the request's own TTFT, fed back by `bench_client.py` (header
`X-Request-Id: rlkv<index>`, which vLLM embeds in its `cmpl-…` request id; one JSON line per request into
`RLKV_TTFT_FEED`), matched by the tier at `get_finished_jobs` by substring on the scheduler's request
id. Both arms get observations — the recompute arm is no longer the constant c. Context = step 2's plus
the recent-TTFT EMA. Cold start: the adaptive rule decides until both arms have 20 observations.
Pre-registered ≥ +300 ms over the adaptive rule at t > 3; falsifier: not ≥ +300 ⇒ a TTFT reward with
this context does not beat the hand rule either. Verified by effect: banner, `ttft_updates > 0`, both
actions, feed lines > 0. Tests: `tests/test_ttft_bandit.py` (6).

**Step 3 — slow-state robustness (`scripts/robust_pair.sh [bandit|ttft|adaptive]`, `gated_ps : <mode>_ps`).**
Fixed 256 MB gate vs the learned controller under the induced slow state: `power-saver` with
`PROFILE_HOLD` set (the keeper does not re-pin), EPP re-verified right before each engine starts (a
mismatch VOIDs the arm), `performance` restored on exit. Absolute guard lifted to 20 s/lookup (the
induced state sits at 11–12), relative guard 1.4× kept. Pre-registered: the controller's advantage
over the fixed gate in the slow state exceeds its fast-state advantage (computed at analysis from the
banked pairs, index-paired) at t > 3; falsifier: smaller ⇒ the drive-state signal is not being used.
Note: `wait_watch` will raise `WAIT_SLOW` on these arms by design (the state is induced); the flag is
informational and is cleared by hand. Tests: `tests/test_sunday_runners.py` (9).

*Sunday choice, DECIDED 15:58 by the T20 rule:* `ttft_bandit_pair.sh` first (~5 h), then `robust_pair.sh ttft` if it wins; `SUNDAY_PLAN` written, `SUNDAY_GO` is the user's. Previous text: bandit ≥ +300 → `robust_pair.sh bandit`; below →
`ttft_bandit_pair.sh` first, then `robust_pair.sh ttft` if it wins and time allows; T11 `stock_dram`
clean control if a slot remains. The user writes `SUNDAY_PLAN` and touches `SUNDAY_GO` (or asks me to).

## T20 dry run and the Sunday auto-fill (2026-08-29 17:45)

**Dry run (`tools/ttft_dry_run.py`, CPU, before the GPU pair):** the TTFT-reward learner replayed
offline on the v9 and v8b keep/bypass pairs (both outcomes known per request; reward = the outcome of
the arm it chose; fallback alternates so both arms warm). Result: **it does not beat the best constant
on either pair — v9 −244 ms, v8b −45 ms on the steady half, every grid point (σ 0.3–3, ε 0.02–0.1,
20/50 warm-up) — and a quadratic basis does not rescue it (−228 / −38).** Its weights say why: on the
offline proxies (requests in flight, since-last-seen, hit size, recent TTFT) the recompute arm's TTFT
rises *faster* with load than the fetch arm's, a counterfactual artefact of two diverging timelines,
and no linear combination of those proxies separates the arms. The GBM policy that took 59% used the
same proxies nonlinearly with both labels per row — a batch luxury the online learner does not have.
The proxies also lack the one signal the adaptive rule proved online: bytes in flight ÷ delivered
rate. Chosen defaults (σ 1.0, ε 0.05, 20 observations per arm) are the grid's best on both pairs.
Synthetic check: on a separable label the learner takes 76% of the steady ceiling within 40 requests.

**Change before any T20 arm ran (17:25):** `context_ttft` gains a 7th feature, the rule's own wait
estimate (bytes / rate, clipped 10 s), so the linear model can express TTFT_fetch ≈ a + b·wait; the
runner header records it. **Revised chance for T20 tonight: ~35%** (was 50%) — the dry run is a weak
proxy for the online context, but it is the only evidence we have and it points down.

**Auto-fill (user's yes at 16:50), chain v8:** after T20 — win: robust ttft → ol375 → second seed
(`adaptive_g14 : ttft_g14`, seed 1) → `stock_dram_v2` (T11, chain-ready); not win: ol375 → `robust_pair
adaptive` (the measured rule under the induced slow state — the thesis where it matters) → `stock_dram_v2`;
then `SUNDAY_GO` for extras. `ttft_bandit_pair.sh` takes SUFFIX and SEED. 6 tests.

## T20 RESULT (08-29 23:26): FAIL CONDITION MET — the TTFT-reward learner loses to the rule by −853 ± 69 ms (t = −12.4)

`adaptive_g13` 5.959 s (p50 4.73, p99 21.0, thr 0.632, wait 6.4) vs `ttft_g13` 6.814 s (p50 7.40, p99 20.0,
thr 0.553 −12.5%, wait 8.3); by segment −487 / −886 / −920. Verified by effect: both banners, 4,796 TTFTs fed
back, 2,907 updates, both arms observed (288 fetch / 2,619 recompute). The learner recomputed 89% of hits.
Its fetch-arm wait weight went +2.0 → +2.9 → −2.6 over the arm: once it stopped fetching, the fetch arm
starved (288 observations against 2,619) and its model drifted; 5% exploration could not recover it.
Check 9 FAIL at 1.31× (6.4 vs 8.3 s/lookup): the treatment changes the lookup stream (89% recompute), and the
equal-state partial at 800 requests was already −540 — the state is not the story; the runner's automatic
re-run (`ttft_g13_r`) was stopped by hand 40 s into engine start at the user's pause.

**Root cause (three, stacked).** (1) The reward is mostly not caused by the decision: a request's TTFT is
shared-queue state + prefill + (if fetched) load wait; the learner fits noise. (2) The fetch arm's payoff is
bimodal (offline: +1.6 s at 4–6 in flight, −7 s at 7–8); a mean-linear model is dragged up by the tail, so
"fetch" looks expensive almost everywhere; minimising predicted mean TTFT then says "recompute" — the right
answer to the wrong model. (3) The feedback trap: recompute-heavy → no fetch observations → the fetch model
drifts → more recompute. The delay bandit leaned the same way for a different reason (a nominal recompute
cost); this one talks itself into it. **What "measured on both arms" should have meant:** the decision's own
cost, observable per request without shared-queue noise — the load delay for a fetch (measured already) and
the prefill time of exactly those tokens for a recompute (a scheduler-side quantity; not plumbed yet).
That is T26; run under the T24 floor so it cannot lose. The T20 rule's branch is closed: both learners with
the reward designs we had are negative; the measured rule stands as the lane's result.

**T26 (proposed, not built):** reward = measured cost of the action taken, both arms (fetch: load delay;
recompute: prefill time of the declined blocks, plumbed from the scheduler per request), one model of the
*advantage* around the rule's threshold rather than two TTFT models; T24's floor on top. ~2–3 h of code
with tests; a same-session pair after.

## T24 — the conservative (safe) learner: the rule as the floor (built 2026-08-29 17:05; PLANNED, not queued)

The user's requirement for RL on this lane (16:55): it must not degrade the adaptive rule. Built as a
mode of the TTFT-reward learner (`bandit_gate.TTFTBandit`, `RLKV_TTFT_BANDIT_MARGIN_S > 0`): the
adaptive rule decides by default; the learner overrides only when its posterior-mean TTFT gap in
favour of the other action is ≥ the margin (default 0.3 s) and its override share is under a cap
(default 30%); a self-check reverts to the rule for a hold (200 requests) whenever the last window of
overrides realised worse TTFT than the learner's own estimate of the rule's action. Banner
`CONSERVATIVE LEARNER ACTIVE`; stats `ttft_override / ttft_follow / ttft_reverts / ttft_override_regret_ms`.
Known framing: conservative / safe bandits — improve on a baseline policy with a floor. Runner
`scripts/safe_ttft_pair.sh [SUFFIX] [SEED] [MARGIN] [CAP]` (`adaptive_s1 : safe_s1`), pre-registered:
not worse than the rule (≥ −100 ms) and overrides pay (> 0 at t > 2); fail condition: worse by > 100 ms
at t > 3 ⇒ the floor mechanism failed. Margin 0 leaves T20 unchanged. Tests: 5 in
`tests/test_ttft_bandit.py`, 2 in `tests/test_sunday_runners.py`. Not in any chain; the user decides.

## T25 — controller neutrality on Llama-3-8B (planned 2026-08-29 17:10, not queued)

The controller results (C6–C7) are Llama-2 (MHA) results, by design: the decision matters where the
tier saturates the device. Step 4 (T16, Qwen) tests "do no harm" on GQA; T25 repeats it on Llama-3-8B
(gate / adaptive / learner arms on the `belady_rec_l3` config, ~4.5 h) so that neutrality is shown to
be a GQA property, not a Qwen quirk. Pre-registered as step 4: within ±150 ms of the fixed gate; fail
condition < −300 ms ⇒ the controller is MHA-only and is scoped so. Serves C6, C7, risk 5.

## T26 QUEUED (user's "add it", 2026-08-30 09:45)

Built and tested on branch `t26` (`0537e15`): `bandit_gate.context_cost` (8 dims), `TTFTBandit(dim, prefix)`,
tier mode `cost` (one sticky decision per request; fetch reward = the request's load delay at job completion;
recompute reward = prefill wall time × declined blocks' share of computed tokens, fed by scheduler-side
hooks `record_request` / `record_prefill` installed only in cost mode), `scripts/cost_pair.sh` (`adaptive_c1 :
cost_c1`, under the T24 floor: margin 0.3 s, cap 30%, self-check revert). Merge into main only after the
robustness pair's marker (no serving-path change while a pair is in flight), then launch by hand: ~12:00 →
~16:30, before the 17:00 deck refresh. Pre-registered (10:10): floor holds (≥ −100 ms) and overrides pay (> 0
at t > 2); stretch ≥ +300 at t > 3; fail: worse than the rule by > 100 at t > 3; VOID if `cost_obs_defer = 0`.

## T29 — cap sweep around the 256 MB constant (QUEUED 2026-08-30 14:55 after T27, chain v12 — `scripts/cap_sweep.sh`; ~9.5 h, lands ~16:30 Mon; T30 discussed after it)

The constant was set by hand on 08-27 ("~30 Llama blocks in flight"); its sensitivity was never measured. Three
arms, same session, fast state, Llama-2 conc 8, config verbatim from `gate_pair_llama_v2.sh`, one variable
(`RLKV_FETCH_GATE_BYTES`): 128 MB / 512 MB / 1,024 MB, each paired against a fresh 256 MB arm in the same
session (or against the banked `gated_g11`-class arm if the guard confirms the same state), ~2.4 h per arm.
Reads: the shape of the loss surface the adaptive rule navigates (the rule's cap ran 64 MB–2 GB in the fast
state and settled ~256 MB in the slow state). Pre-registered: TTFT is convex in the cap with the optimum
well above 256 MB in the fast state (512 or 1,024 better than 256 by > +100 ms at t > 3); fail condition:
256 is the best of the four ⇒ the rule's +241 came from the transitions, not the level. Serves C7, risk 6
(the "why 256?" question), and the argument that a measured cap is needed at all.

## T30 — the fully measured rule (IDEA, recorded 2026-08-30 11:55; not built, not scheduled; decide before Thursday)

*The advisor's objection (08-28, restated by the user 08-30): a presented constant is a guess; the controller
must adapt to any infrastructure state and be the best one for it, with nothing derived by hand.* Count of
guesses: fixed gate 1 (the cap); adaptive rule 1 (the 0.5 s wait budget, plus clip bounds); **T30: none.**

**Rule:** fetch iff `bytes_in_flight / measured_delivered_rate < measured_recompute_cost(hit)` — the wait a
fetch would face (already measured, the adaptive rule's quantity) against the cost of recomputing *this* hit
(prefill time × the hit's share of computed tokens, measured per request by T26's scheduler-side plumbing,
`record_prefill`), tracked as a running estimate per hit size / GPU load. Zero constants; valid on any
drive/GPU pair; the floor a learner (T26) would then sit on.

**Dependencies, in order of weight:**
1. **T26 (today):** whether the measured recompute cost is a clean, usable signal (its fitted recompute-cost
   model's shape; VOID ⇒ fix the plumbing first). Decides *whether T30 can work*.
2. **T16 (today):** the rule's limit in the slow state is the fixed 0.5 s budget — the term T30 removes.
   Decides *whether T30 is needed*.
3. **T25 / T28 (tonight):** the rule on GQA — neutral or harmful; T30's GQA pre-registration is written from
   these (a measured budget closes the cap earlier where recompute is cheap).
4. **T27 (tonight):** the no-gate baseline for T30's headline.
5. **T29 (planned):** the cap loss surface — how precise the measured budget must be, how much is gainable.
6. **T15 (after Thursday):** the hardware test of "any infra" — both measured terms change, nothing retuned.

**Cost when built:** ~1 h on top of T26's plumbing (a running per-size recompute-cost estimate in the tier;
`RLKV_FETCH_GATE_MODE=measured`), tests, one same-session pair vs the adaptive rule (~4.5 h). To be planned
before Thursday's meeting once 1–4 are read; may change.

## T31 — daytime drive A/B: Kingston (throttled) vs Crucial `/mnt/tier` (planned 2026-08-30 17:55; discuss after Monday's meeting)

The 08-28 A/B (drift D, night, healthy Kingston) made the Crucial the slower tier drive (13.5 s/lookup vs ~7) despite
running 15 °C cooler and never throttling. The afternoon of 08-30 showed the Kingston throttled 85–95% of the time
and the host in a slow state that aborted even a Llama-3 arm. T31 repeats the A/B in the daytime window: two arms of one
config (the fixed gate on Llama-2, `gate_pair_llama_v2` env), same session, `RLKV_SSD_DIR` the only variable, ~5 h.
Pre-registered: if the Crucial's lookup wait is ≤ the Kingston's by day, daytime pairs move to the Crucial and the
Kingston keeps the nights; fail condition: the Crucial is ≥ 1.3× slower by day too ⇒ the tier stays on the Kingston and
daytime is not usable for Llama-2 pairs until the physical fix (heatsink + airflow). Serves risk 1, risk 8 (scheduling),
C3. Physical fixes noted 17:45: M.2 heatsink with a fan; side panel + desk fan on the M.2 area; the tier's write stream (T21).
