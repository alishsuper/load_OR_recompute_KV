# 4A bench_client integration (apply ONLY after the bbL pair completes)

The detached Llama pair launches leg 1 unattended from disk; bench_client.py,
run_baseline.sh and rlkv_engine_ext.py are FROZEN until
`results/prefetch_ceiling/bbL_b3_oracle.json` exists. Anchors below are from
the 2026-08-14 read of bench_client.py.

## 1. Aperiodic schedule (new env RLKV_SCHED_FILE)

At the `RLKV_IPHASES` block (~line 158): if `RLKV_SCHED_FILE` is set, load
the generator JSON instead and precompute two arrays:

- `workers_at[i]` — allowance per request index, from `segments`.
- `pause_at[i]` — seconds, nonzero where `pauses[].at_index == i`.

Worker loop changes (~line 288-306): replace `divmod(i, _icyc)` cycle logic:

```python
if pause_at[i] and istate["paused_idx"] < i:
    istate["paused_idx"] = i          # under the cursor lock, opens once
    istate["pause_until"] = time.perf_counter() - t0 + pause_at[i]
if time.perf_counter() - t0 < istate["pause_until"]: sleep; continue
if wid >= workers_at[i]: sleep; continue
```

`istate` gains `paused_idx` (replaces `paused_cycle`); keep the same
open-once-under-lock discipline. Periodic RLKV_IPHASES path stays untouched
(bb-series remains reproducible).

## 2. Policy hook in warmer() (~line 237)

Replace the two `warm_trough_only` gate branches with one policy gate:

```python
policy = warm_policy.from_env(os.environ.get("RLKV_WARM_POLICY", "trough"))
...
obs = {"t": now, "cursor": c, "inflight": inflight_ctr[0],
       "in_pause": now < istate["pause_until"],
       "pause_remaining": max(0.0, istate["pause_until"] - now),
       "since_issue": now - last_issue[0], "ewma_rate": ewma[0],
       "budget_left": budget_left}
if not policy.allow(obs):
    async with lock: fired = max(fired, cursor - 1)   # watermark advance
    await asyncio.sleep(0.3); continue
```

KEEP: exit-check-first at loop top (bb3 leg-2 hang), watermark advance while
gated (stale-index rule), warm_one() unchanged.

New bookkeeping (worker loop): `inflight_ctr[0] += 1` at issue / `-= 1` at
completion; `last_issue[0] = now`; EWMA of completions/sec with tau ~10s
updated at completion. All under existing locks — no new lock.

Sidecar: record `policy.name` and each fire's `obs` dict in warm_log entries
(training data for the Learned policy comes from exactly these logs).

## 3. Budget semantics

Per-opportunity budget stays 3 (gate-3 geometry). `budget_left` counts down
within a trough window and resets when `in_pause` flips false->true edge.
Blanket ignores budget by design? NO — blanket also respects budget 3 per
window; its badness must come from TIMING (firing into load), not from
spamming more warms than other arms. Equal-budget arms isolate the
when-axis; that is the whole point of 4A.

## 4. Arms for the first sweep (step 3 of the plan)

env RLKV_WARM_POLICY per arm, same RLKV_SCHED_FILE + seed everywhere:
none | blanket | trough | qthresh:1 | rate:0.5 | clair:data/sched/S.json:12
Selection file: reuse mk_bb3_budget.py oracle sel (fixed across arms).

## 5. Shift eval (step 5)

Regenerate schedule with a new seed AND shifted REGIME weights/pause range
(e.g. burst weight 0.45->0.25, PAUSE_S (5,35)->(3,20)); rerun best-fixed
and learned WITHOUT retuning. Headline table: minimax regret, train vs
shifted.

## 6. Step-4 patches (apply ONLY after the sweep completes — both files are
## re-imported at every arm start)

**bench_client.py — RLKV_WARM_OBSLOG**: BC training needs HOLD rows, not
just fires. In the warmer's policy branch, after computing `_cur_obs` and
`policy.allow(...)`, if `RLKV_WARM_OBSLOG` is set append
`{"obs": _cur_obs, "decision": <allow result>}` as JSONL (open once,
line-buffered). One clair run with this on produces train_warm_policy.py's
input. Keep the tick sleep at 0.3s — ~3 rows/s is plenty.

**warm_policy.py — Learned.allow overflow**: clamp before exp:
`z = max(-30.0, min(30.0, z))`. Found by train_warm_policy's self-test
(unclamped exp overflows on separable data). Learned is unused by the
sweep arms, but the module is shared — do not touch it mid-sweep.

**Learned feature honesty**: trainer already excludes pause_remaining /
cursor / t (BANNED set). Keep warm_policy.Learned's weights file as the
single source of features so the arm cannot accidentally see banned obs.

## 7. Post-sweep patches round 2 (2026-08-16, after the deferral wedge)

**vllm async_lookup worker fence** (prevention, not just containment):
wrap `AsyncLookupManager`'s worker loop (the thread running batch_lookup)
in try/except: log the exception, continue the loop (or mark the tier
lookup-dead so guard #3's timeouts resolve everything fast). Today the
thread has no fence and dies silently. Patch in rlkv_engine_ext next to
guard #3; do NOT apply mid-sweep.

**bench_client partial-result checkpoints** (arm death != total loss):
env RLKV_CHECKPOINT_EVERY=N -- every N completions, atomically write
`out` so far (tmp + os.replace) to `<out>.partial.json`. A dead arm then
yields its completed prefix; analyze_4a already intersects ok-indices
across arms, so paired analysis over the common prefix needs zero code
change. Do NOT resume-continue a dead arm (cold-cache discontinuity makes
the resumed half incomparable) -- salvage the prefix, rerun the arm when
time allows.

**Root-cause kit now live** (from arm 2 of the 08-16 sweep): every engine
process registers SIGUSR1 -> full thread dump into its serve log
(same-user, no sudo). Black-box recorder (scripts/blackbox.sh pattern)
auto-captures /metrics + USR1 dumps at 10-min stalls, gated on the
handler marker so it never signals a handler-less engine.
