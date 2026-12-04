# T112 — the banked logs, split and tailed: what the already-banked arms know about the load time

**2026-09-22, off engine** (T124 was running on the box throughout; nothing here touched the GPU, the tier or an engine).
Tools: `tools/wait_arm_trace.py` (extended: P50 / P90 / P95 / P99 per hit length, `--c-us`) and the new sibling
`tools/load_time_profile.py`. Tests: `tests/test_wait_arm_trace.py` (+3 classes) and `tests/test_load_time_profile.py` (new, 23
tests). Full suite green: 2,694 tests, OK, 2 skipped.

Asked by the professors on 09-21: **is the load time in `h* = Q / (R·p − k)` the worst one or the average one?**, and give the
time from GPU / CPU memory / SSD / recompute / **the decision itself**, each against load, with no term called small. Three of
those questions can be put to arms that are already banked. This note answers them and says plainly where a banked log cannot.

Arms read: T108 `lm_k1l_disk`, `lm_k1l_minret`, `lm_k1l_wait`; T110 session 1 `lm_f1l_minret`, `lm_f1l_fin`, `lm_f1q_disk`,
`lm_f1q_fin`; T122 session 2 `lm_f2l_*`; T124 `lm_f3l_minret` (arm 1 of 4, complete; its rule partner `lm_f3l_fin` was still
running and is not in this note).

Reproduce:

```
python3 tools/load_time_profile.py lm_f1l_minret lm_f2l_minret lm_f3l_minret lm_k1l_minret lm_k1l_disk --c-us 300
python3 tools/load_time_profile.py lm_f1l_fin lm_f2l_fin lm_k1l_wait --c-us 300 --align
python3 tools/load_time_profile.py lm_f1q_disk lm_f2q_disk --c-us 240
python3 tools/load_time_profile.py lm_f1q_fin lm_f2q_fin --c-us 240 --align
```

---

## 1. The tail of the load time, per arm and per hit length

LMCache's own `Retrieved N out of M … size: X gb, cost Y ms` line, one per whole `LMCacheEngine.retrieve`. **Loads are pooled
over ranks**: under TP=2 each Llama rank loads its own 256 KiB/token shard of the same hit, so `n` is ranks × hits. "recompute"
is that length × the constant the rule actually uses (300 µs/token Llama-2, 240 Qwen2.5) — see §4 on how much of a constant it
is. Quantile estimator: `v[int(q·n)]` on the sorted sample, the one this tool printed before T112, so every number banked from
it (T108 / T110 / T122) keeps its value and only P95 / P99 are new.

### Llama-2-7B, TP=2 (Crucial tier)

| arm | what it is | hit | n | mean | P50 | P90 | P95 | P99 | max | recompute | slower than recompute |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `lm_f1l_fin` | **the rule**, session 1 | 3,328 | 54 | 2.60 | **0.39** | 5.84 | 8.27 | 10.14 | 10.14 | 1.00 | 46 % |
| `lm_f1l_fin` | | 6,656 | 10 | 2.83 | 0.72 | 7.23 | — | — | 7.23 | 2.00 | 40 % |
| `lm_f2l_fin` | **the rule**, session 2 | 3,328 | 74 | 1.52 | **0.37** | 5.39 | 6.96 | 7.37 | 7.37 | 1.00 | 30 % |
| `lm_f2l_fin` | | 6,656 | 10 | 3.31 | 0.71 | 9.68 | — | — | 9.68 | 2.00 | 40 % |
| `lm_f1l_minret` | fixed K = 4096, s1 | 6,656 | 170 | 3.98 | 3.66 | 8.81 | 9.15 | 11.07 | 11.08 | 2.00 | 58 % |
| `lm_f2l_minret` | fixed K = 4096, s2 | 6,656 | 172 | 3.78 | **3.24** | 7.74 | 8.18 | 11.60 | 11.63 | 2.00 | 55 % |
| `lm_f3l_minret` | fixed K = 4096, s3 | 6,656 | 172 | 3.95 | 3.58 | 8.50 | 9.34 | 10.18 | 10.21 | 2.00 | 58 % |
| `lm_k1l_minret` | fixed K = 4096, T108 | 6,656 | 172 | 3.58 | 2.29 | 7.60 | 9.12 | 11.98 | — | 2.00 | 51 % |
| `lm_k1l_disk` | LMCache as shipped | 3,328 | 952 | 2.04 | 1.02 | 5.18 | 5.94 | 6.99 | — | 1.00 | 51 % |
| `lm_k1l_disk` | | 6,656 | 172 | 2.95 | 1.77 | 6.83 | 8.15 | 9.66 | — | 2.00 | 42 % |
| `lm_k1l_wait` | the rule, T108 build | 3,328 | 926 | 2.03 | 0.99 | 5.50 | 6.25 | 6.66 | 7.54 | 1.00 | 49 % |
| `lm_k1l_wait` | | 6,656 | 168 | 2.87 | 1.55 | 7.07 | 7.67 | 9.31 | 9.31 | 2.00 | 39 % |

All seconds. `—` = n below 20, the tool's floor for a summary row; the 6,656-token rows of the `*_fin` arms are printed here with
their n because they are the arm's *other* length and the reader should see how few they are, not because 10 loads support a P95.

### Qwen2.5-7B, TP=1

| arm | what it is | hit | n | mean | P50 | P90 | P95 | P99 | max | recompute |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `lm_f1q_fin` | the rule, s1 | 3,328 | 530 | 0.02 | 0.02 | 0.03 | 0.06 | 0.06 | 0.12 | 0.80 |
| `lm_f1q_fin` | | 6,656 | 243 | 0.05 | 0.04 | 0.08 | 0.08 | 0.11 | 0.12 | 1.60 |
| `lm_f2q_fin` | the rule, s2 | 3,328 | 530 | 0.02 | 0.02 | 0.03 | 0.06 | 0.07 | 0.12 | 0.80 |
| `lm_f2q_fin` | | 6,656 | 243 | 0.05 | 0.04 | 0.09 | 0.11 | 0.16 | 0.19 | 1.60 |
| `lm_f1q_disk` | control | 3,328 | 530 | 0.02 | 0.02 | 0.03 | 0.06 | 0.06 | 0.11 | 0.80 |
| `lm_f1q_disk` | | 6,656 | 243 | 0.05 | 0.04 | 0.08 | 0.11 | 0.12 | 0.28 | 1.60 |
| `lm_f2q_disk` | control | 6,656 | 243 | 0.05 | 0.04 | 0.08 | 0.11 | 0.12 | 0.16 | 1.60 |

**On Qwen no load, at any quantile including the maximum, comes within a factor of 5.7 of the recompute it replaces.** The rule has
nothing to decide there, which is why it declines nothing (0 of 627 / 630) — the same statement `mtds_eq9_binding` makes about
MTDS's Eq. 9 on a 56 KB/token model, arrived at from the other side.

### Agreement with the banked numbers

Every known fact from T122 reproduces exactly: `lm_f2l_fin` 3,328-token loads **1.52 / 0.37 / 5.39**; `lm_f2l_minret`
6,656-token loads **3.78 / 3.24 / 7.74**; Qwen loads 0.02–0.05 s. TTFT, recomputed from the banked result files: session 2
P50 **+326** ms, P95 **−3,027**, P99 **−3,333**; session 1 **+542 / −3,312 / −1,568**; means −154 and −90. **Nothing
contradicts the banked record.** One presentational caveat: the tool's P50 is the upper of the two middle samples when n is
even; a P50 that interpolates would print 2.90 s instead of 3.24 s for `lm_f2l_minret`'s 172 loads. That is an estimator
difference of one order statistic, not a data disagreement, and the estimator was left as it was so no banked number moves.

---

## 2. The rule's prediction error — and how honestly it can be measured

**The join is not per-request, and this section does not pretend otherwise.**

The hook prices a wait before every decision and writes the last one into the periodic stats line
(`wait_last_wait_ms` / `wait_last_recompute_ms`, `rlkv_lmcache_gate.py:492`). LMCache logs what each load then cost. **Neither
side carries a request id**, the stats line is emitted every N gate calls rather than per decision, and the two populations are
not even about the same events: a priced wait exists for every decision (on the Llama rule arm 84 % of them are *declines*, which
produce no load at all), while an actual load cost exists only for the hits that were fetched. What can be reported is therefore
two distributions plus the sampling rate, and a conditional split of the priced side by what the window's own decision counters
say was decided in it.

| arm | decisions | priced waits sampled | window fetch (n) | P50 | P90 | window decline (n) | P50 | P90 | actual load, same arm, P50 / P90 |
|---|---:|---|---:|---:|---:|---:|---:|---:|---|
| `lm_f1l_fin` | 506 | 146 (29 %) | 21 | 1.73 | 4.01 | 87 | 3.50 | 4.50 | 0.39 / 5.84 |
| `lm_f2l_fin` | 525 | 143 (27 %) | 24 | 1.35 | 1.98 | 81 | 2.93 | 3.47 | 0.37 / 5.39 |
| `lm_k1l_wait` | 1,138 | 241 (21 %) | 225 | 0.48 | 0.79 | 0 (16 mixed) | — | — | 0.99 / 5.50 |
| `lm_f1q_fin` | 630 | 83 (13 %) | 83 | 0.03 | 0.05 | 0 | — | — | 0.02 / 0.03 |
| `lm_f2q_fin` | 627 | 81 (13 %) | 81 | 0.03 | 0.05 | 0 | — | — | 0.02 / 0.03 |

Seconds. "window fetch" = the sampled snapshot fell in a window in which only `wait_fetch` moved, so that snapshot can only have
come from a fetch; "decline" likewise; a window that moved both is "mixed" and is excluded from both columns (38 of 143 on
`lm_f2l_fin`).

What this supports, and only this:

1. **The rule separates the two populations, and by a lot.** On `lm_f2l_fin` a sampled decision that led to a fetch was priced
   at a P50 of 1.35 s; one that led to a decline, 2.93 s. The rule is not declining at random — it declines when it has just
   priced the wait roughly twice as high.
2. **On Qwen the priced wait tracks the actual load closely** (P50 0.03 s priced against 0.02 s actual, P90 0.05 against 0.03) —
   the only place in the banked data where priced and actual are the same order of magnitude, because there is no queue.
3. **On Llama the priced wait is much smoother than the load it is predicting.** Priced fetch waits run 1.35 s (P50) to 1.98 s
   (P90), a spread of 1.5×; the loads that actually happened run 0.37 s to 5.39 s, a spread of 15×. An EMA of the service rate
   cannot produce a 15× spread, so **the rule cannot be pricing the tail it is exposed to** — whatever the per-request errors
   are, the *shapes* do not match.

**What could not be done.** A per-decision join would need the snapshot to name the load it caused. The only handle is that the
snapshot's recompute term is the decision's tokens × c, and the load line prints tokens too — so if the tighter join were real,
one of the two attributions (load belongs to the preceding snapshot, or to the following one) would match almost always. It does
not: on `lm_f2l_fin`, of 56 windows holding exactly one load, the preceding snapshot names that load's token count 39 times and
the following one 45 times; on `lm_f1l_fin`, 25 and 34; on `lm_f2q_fin`, 4 and 5 of 6. Roughly 85 % of loads are the same length
on this workload, so a match at that rate is what chance gives. **The per-decision join is NOT VALIDATED and is not used.**
`tools/load_time_profile.py --align` prints these three numbers so nobody has to take the claim on trust. Closing this is T113's
per-request line with `RLKV_TTFT_FEED` set (T89).

---

## 3. The level that served the load — verdict

**Verdict: the COUNT split is recoverable and is an instrument, not an inference, but only on the four `*_fin` arms; the TIME
split is recoverable on the Llama `*_fin` arms only, for 95–100 % of their loads, and is NOT recoverable on the Qwen `*_fin`
arms (10 % typed) nor on ANY control arm (no counters at all). The comparison the model actually needs — the levels on the
fixed-K control beside the levels under the rule — CANNOT be made from banked logs. T113 must instrument the levels.**

Why, in order:

- LMCache's `Retrieved` line **names no backend**, as the handout said.
- The hook's `reads` / `read_bytes` wrap `LocalDiskBackend` only (`rlkv_lmcache_gate.py:623-674, 736-753`), so they are **disk
  reads by construction**.
- T110 added `wait_fin_no_disk` (`:410`): it counts whole `retrieve` calls that finished with **zero disk bytes attributed to
  them** — served from CPU memory, or nothing loaded. `wait_fin_samples` counts the ones that did have disk bytes;
  `wait_fin_overlap` counts loads that ran concurrently on a rank and are clean samples of neither. **This is a measurement of
  the level, made in-run, not a guess from a duration.** It is, however, a *count*: it carries no time.
- **The controls have no hook installed at all.** `lm_f1l_minret`, `lm_f2l_minret`, `lm_f3l_minret`, `lm_k1l_minret`,
  `lm_k1l_disk`, `lm_f1q_disk`, `lm_f2q_disk` print **zero** `gate stats:` lines. `lm_k1l_wait` (T108) has the hook but predates
  T110's counters. For those seven arms the tool returns `NO COUNTERS` and refuses to say anything about levels.

### The count split, from the counters (measured)

| arm | rank | loads that touched the disk | loads with no disk bytes | of those, loaded nothing at all | overlapped | DRAM share |
|---|---|---:|---:|---:|---:|---:|
| `lm_f1l_fin` | Worker_TP0 | 33 | 4 | 1 | 0 | ~8 % |
| `lm_f1l_fin` | Worker_TP1 | 33 | 4 | 1 | 0 | ~8 % |
| `lm_f2l_fin` | Worker_TP0 | 39 | 5 | 1 | 0 | ~9 % |
| `lm_f2l_fin` | Worker_TP1 | 38 | 6 | 1 | 0 | ~12 % |
| `lm_f1q_fin` | EngineCore | 580 | 189 | 0 | 0 | **25 %** |
| `lm_f2q_fin` | EngineCore | 577 | 188 | 0 | 0 | **25 %** |

"DRAM share" subtracts the zero-token retrieves; it may still include at most one cold load per rank (`_svc_bps` not yet set).
**On Qwen a quarter of every "disk-tier" load never touched the drive.** The number this project has been calling the SSD term on
Qwen (0.02–0.05 s) is a blend of two levels in a 3 : 1 ratio, and nothing in the banked record separates them by time.

**Why the counts can be trusted:** in every window between two consecutive stats lines, the counter deltas sum to exactly the
number of `Retrieved` lines in that window — 239 of 239 windows on `lm_f1l_fin`, 235 of 235 on `lm_f2l_fin`, 86 of 86 on each
Qwen arm. A load whose counter moved in a different window than its log line would break that equality in some window. It never
does. `join_is_tight()` computes it and `split_verdict()` downgrades the arm to `COUNTS ONLY` the moment it fails.

### The time split, from the window typing (partial, and labelled)

A load is typed **only** when its window's deltas add up *and* exactly one of the three buckets moved; a window that moved two
leaves its loads untyped, never apportioned. **Timing is never used to type a load** — it is printed beside the typing as an
independent cross-check.

| arm | rank | typed disk n | mean | P50 | P90 | cross-check | typed dram n | mean | P50 | cross-check | untyped |
|---|---|---:|---:|---:|---:|---|---:|---:|---:|---|---:|
| `lm_f1l_fin` | TP0 | 32 | 2.47 | 0.38 | 6.73 | 2.30 GB/s | 3 | 0.01 | 0.01 | 25.7 GB/s | 2 |
| `lm_f1l_fin` | TP1 | 32 | 2.35 | 0.39 | 5.78 | 2.29 GB/s | 3 | 0.01 | 0.01 | 25.8 GB/s | 2 |
| `lm_f2l_fin` | TP0 | 39 | 1.88 | 0.38 | 5.44 | 2.33 GB/s | 5 | 0.02 | 0.03 | 26.3 GB/s | 0 |
| `lm_f2l_fin` | TP1 | 38 | 1.90 | 0.37 | 6.97 | 2.36 GB/s | 6 | 0.02 | 0.03 | 26.3 GB/s | 0 |
| `lm_f1q_fin` | Engine | 73 | 0.04 | 0.03 | 0.06 | 8.53 GB/s | 6 | 0.01 | 0.01 | 23.7 GB/s | **690** |
| `lm_f2q_fin` | Engine | 71 | 0.04 | 0.03 | 0.06 | 8.51 GB/s | 6 | 0.01 | 0.01 | 22.7 GB/s | **688** |

The cross-check is the point: **the counter and the clock agree without being told to.** Every load the counter called "no disk
bytes" ran at 22–26 GB/s, DRAM speed; every load it called "touched the disk" ran at a median of 2.3 GB/s on Llama and 8.5 on
Qwen. Had they disagreed, the typing would be wrong and would have to be thrown away; they do not. But note the Llama numbers are
**n = 3 to 6 DRAM loads per rank** — enough to confirm the mechanism, nowhere near enough for a P95, and on Qwen 90 % of loads
stay untyped because 9 to 17 loads fall in one window there.

**Two limits that survive even where the typing works.** A load typed "disk" *touched* the disk; one `retrieve` can take some
chunks from DRAM and some from the drive and the counter only sees that at least one disk byte moved, so "disk" is an upper
bound on the DRAM share and the per-level *times* inside a mixed load are not separated at all. And nothing here is a **GPU**
term: the GPU-prefix hit is handled inside vLLM before LMCache is consulted and leaves no line in these logs.

---

## 4. T30's `p`, against the load it was measured at (the fourth term)

The rule's recompute term is `tokens × PREFILL_US_PER_TOKEN`, a constant `300` (`rlkv_lmcache_gate.py:64`); the Qwen runners pass
`240`. The module's own comment states why it cannot be re-measured there: the hook runs inside LMCache's worker and cannot see
vLLM's scheduler. But the value came from somewhere measurable — the scheduler-side estimator on **our own stack**
(`bounded_fs_tier.py:1015` `_wait_poll_prefill`, an EMA 0.9/0.1 of the per-step prefill seconds per token fed through
`PREFILL_DONE`, published as `wait_prefill_us_per_token`). 31 banked arms carry it; 30 of them also have a banked result file.

| model | arms | snapshots | min | P1 | P5 | **P50** | mean | P95 | P99 | max | constant the rule uses | snapshots above it |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Llama-2 | 28 | 6,953 | 193 | 218 | 231 | **284** | 288 | 355 | 382 | 881 | 300 | **34 %** |
| Qwen2.5 | 2 | 415 | 189 | 192 | 206 | **250** | 254 | 311 | 340 | 449 | 240 | **61 %** |

µs/token. Widest within-arm ranges: `flip_w8l` 214 → 881 (4.1×), `flip_w7q` 189 → 449 (2.4×), `t89_x00_d1l` 205 → 426 (2.1×).
`wait_w4q` is excluded: 208 → 17,691 µs/token, and `rlkv_engine_ext.py:1060` names it — that arm ran the pre-fix *per-request*
estimator, which inflates as the tier warms; the step-level estimator replaced it on 09-04 precisely because of that drift.

**The load these were measured at.** All 30 arms with a result file ran the SAME offered load: request rate 0.10, concurrency 8,
4,800 requests; achieved 0.570–0.651 req/s on the 27 Llama arms and 0.761–0.804 on the 3 Qwen ones. So this table is **not**
`p` as a function of load — it
is `p` varying **within one load level**, by 2× within a single run and 4.5× across the pooled Llama sample. There is no banked
arm that measured `p` at a second offered rate. **`p(load)` is not answerable from banked data**; that is exactly what T123's GPU
load pilot and T113's per-step timer are for. What the banked data does settle is that `p` is not a constant, and that the rule's
`300` sits above the median but below a third of the samples.

---

## 5. What this answers for the professors — worst, or average?

**Average. Specifically: a recent average, on every term the rule measures, while the thing it is predicting is heavy-tailed.**

The rule's transfer rate is an EMA 0.9/0.1 of the per-read service rate (`_note_service`, `:375`) and, since T110, its wait term
is an EMA of the wait finished loads just suffered (`_fin_end`, `:398`). Both are averages that forget at a fixed rate; neither
is a maximum, a quantile, or a worst case. The recompute term is not even an average taken in-run — it is one constant, 300 or
240 µs/token, measured once on another stack, against a quantity whose own banked spread is 193–881 µs/token at one load level.

The distribution those averages are predicting is not symmetric. On Llama under the rule, one-document loads have a **mean 4.1×
their median** (1.52 s vs 0.37 s) and a **P90 15× their median** (5.39 s); the worst single load observed on a rule arm is
9.68 s and on a fixed-K control arm 11.63 s, against a 2.00 s recompute — 5.8×. **30 % of the rule arm's one-document loads and
55–58 % of the control's two-document loads cost more than the prefill they replaced.** A rule priced on a recent average is
therefore right about the middle of the distribution and blind to the half of the mass that makes the decision matter.

And the TTFT it produces says exactly that, in both banked sessions: the rule's effect is **entirely in the tail** — P95 −3,027
and −3,312 ms, P99 −3,333 and −1,568 ms — while the **median gets slightly worse**, +326 and +542 ms. Pricing on a recent
average already buys the tail (the average is dragged up by the same slow loads); what it costs is the median, where the rule
declines hits that would in fact have been fast. That is the honest shape of the result, and it is the argument for the question
the professors are really asking: a rule that priced a *quantile* rather than a mean would be choosing where on that trade-off
to sit, instead of landing there by accident.

Two of the five terms are simply **not in these logs**: the **GPU** term (a GPU-prefix hit never reaches LMCache) and the
**decision time** (nothing times the lookup round trip; the 6 / 11 / 14 µs figure in proposal §3.3 is an offline dictionary walk
and excludes the blocking transport to every worker). Neither may be called small on this evidence. And the CPU-memory term
exists in the banked data only as a **count** — a quarter of Qwen's loads and about a tenth of Llama's — never as a time that can
be quoted separately.

---

## 6. What T113 must instrument (this is the hand-off)

1. **Per load, per level, bytes and wall, separately for `LocalCPUBackend` and `LocalDiskBackend`**, plus the copy to GPU. The
   count split above proves the levels are mixed in real proportions (25 % DRAM on Qwen) and proves the banked logs cannot give
   their times. A per-load level tag would also make §3's window typing unnecessary.
2. **The same counters on the CONTROL arms.** Everything in §3 is unavailable for `*_minret` / `*_disk` because the hook is not
   installed there at all. Whatever T113 adds must be installable in a read-only, decision-free mode so a control arm can carry
   it — otherwise the level comparison between the rule and fixed-K stays impossible for another three sessions.
3. **A request id on both sides.** §2's join failed for exactly this reason. `RLKV_TTFT_FEED` + one line per request, as T113's
   spec already says.
4. **`p` per step under a known GPU load** — §4 has 6,953 samples at one offered rate and none at a second. T123's pilot is the
   vehicle.
5. **The decision time**, timed where the scheduler blocks, not where the dictionary is walked.
