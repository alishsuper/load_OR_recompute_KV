# T168: T155b on the fixed copy -- the rule against both fixed policies on a drive whose state changes (registered 2026-10-16, before any arm ran)

## Why

T155b (10-13, sessions o3 and o4; `results/notes/t155b_result_2026-10-13.md`) CONFIRMED "the rule beats both fixed policies when
the drive's state changes" on Qwen2.5: d = -1,297 and -1,366 ms. Every load in it went through LMCache 0.5.4's copy into vLLM
0.27.1's fused KV layout, which returns wrong KV and moves only part of each hit (T161 step a, T162); T163's copy fixes it
(`RLKV_FUSED_COPY_FIX=1`). Qwen2.5 loads most hits it prices, so the copy is on nearly every request there; T167 (10-16) found the
correct copy costs Qwen2.5 about 50 ms a request at the busy load on a quiet drive, and no verdict moved. T155b is the one result in
which the rule beats BOTH fixed policies, so it is re-run on the correct copy. The user, 10-16: "re-run t155b on the fixed copy after
t165".

## The design: T155b's, unchanged, with the fix in every arm

`scripts/t168_cotenant_fixed.sh qwen <suffix> [order]` is `scripts/t155_cotenant_phases.sh` verbatim except the named lines (the
names; `RLKV_FUSED_COPY_FIX=1` in every arm's env; the fix's banner checked by effect at each milestone, on the finished arm and in
the per-arm report). Qwen2.5-7B on one RTX 3090, the busy load (stoch_a), B = 4, 1,000 requests per arm, hiloc4800, the CPU tier
24 GB, the disk tier 400 GB, the page cache evicted for the whole arm, the co-tenant writer (`tools/cotenant_phases.sh`, unpaced, each
writer PHASE capped at 1,500 GB: T155b's amended driver) on for completions 250-499 and 750-999, off for 0-249 and 500-749.

| arm | treatment |
|---|---|
| `<sfx>qn_s8b4` | never-load: LMCACHE_MIN_RETRIEVE_TOKENS=8192 |
| `<sfx>qa_s8b4` | LMCache as shipped: always load |
| `<sfx>qz_s8b4` | the rule (T117) with the one-chunk probe (RLKV_SCHED_PROBE_S=15) |

Two sessions: o5 (cells forward) and o6 (reverse) -- names no banked arm carries. Arms `lm_{o5,o6}q{n,a,z}_s8b4` (6). Launcher
`scripts/gated_t168_launch.sh`, after T165's re-run (its SECOND marker in logs/t165_launch.log; the first is its 04:33 launch that
ended at the coin gate).

## The verdict (fixed now) -- `tools/t168_analysis.py lm_o5 lm_o6`

d = mean TTFT(the rule) - min(mean TTFT(never-load), mean TTFT(always-load)), ms, per session.

* **CONFIRMS** "the rule beats both fixed policies when the drive's state changes" if d < -300 ms in every valid session (two).
* **REFUTES** if d >= -300 ms in every valid session.
* **INCONCLUSIVE** otherwise.

T155b's bar, unchanged. Reported, not judged (as in T155b): the per-request differences joined by id; each arm's mean in the writer's
phases and the quiet ones; the rule's decisions per phase; the writer's bytes; the device's reads; and T155b's d on LMCache's copy
(o3 -1,297, o4 -1,366) beside the new d.

## Validity, per session

T155b's: all three arms banked, none VOID or stopped by the effect gate; in every arm the writer ran in both of its phases and wrote
at least 50 GB; the never-load arm read min_retrieve_tokens 8192; the as-shipped arm carries no rule banner; the rule arm carries the
rule and the probe banners. And: the fused-copy fix's banner in every arm's serve log (the reader refuses T155b's own arms on it).

## What could move, named now

* **The copy's cost in the quiet phases.** The correct copy moves the whole hit (T164: 5.9 us per token against 2-4 on the broken
  copy), so always-load's quiet phases and the rule's loads cost a little more; T167 measured about 50 ms a request on a quiet drive.
* **The writer's phases.** There the loads are bound by the drive (39 MB/s beside the writer, T155a), not the copy; the copy should
  matter little.

## Cost

About 6 engine hours. Drive writes about 12 TB over two sessions, almost all of it the co-tenant writer (T155b: 5.9 TB per session),
on a drive at 99 % of its rated wear that T166 and T165 take past 100 % first; the user, 10-15: run on, report wear each hour and at
100 %, a replacement is fine if needed. Told to the user before the build (10-16): "about 12 TB".
