# T155 step b: the rule against both fixed policies on a drive whose state changes (registered 2026-10-12, before any arm ran)

## Why

C10's open gap 1: the rule ties the best fixed policy on each model. On Llama-2 a disk load never beats recompute (T144: a tie at
a light load; T145: a tie with the drive idle 15 s), so no load schedule there separates the rule from never-load; on Qwen2.5
loading wins on a quiet drive (T146: the rule 3,055 ms ahead of never-load), so always-load is as good as the rule. A rule that
reads the drive's state at the hit can only beat both where the faster path flips inside one run.

T155 step a (`results/notes/t155a_probe_result_2026-10-12.md`, PASS) found such a state: a second writer on the tier's drive at
full speed (about 1,012 MB/s) cuts a Qwen2.5 hit's load from 4,501 to 39 MB/s, below the about 220 MB/s at which recomputing
wins, and the drive recovers when the writer stops. On a shared drive the same hit is fast to load or slower than recomputing,
depending on the drive's state at the hit.

## The design

Qwen2.5-7B on one RTX 3090, the busy load (stoch_a), B = 4, 1,000 requests per arm, hiloc4800, the CPU tier 24 GB, the disk tier
400 GB, the page cache evicted for the whole arm (`tools/pagecache_evictor.py`, as in T143 and T150 to T154: on Qwen the page cache
served most loads before). Runner `scripts/t155_cotenant_phases.sh`, generated from T154's (`tools/gen_t155_runner.py`).

**The co-tenant.** `tools/cotenant_phases.sh` runs T155a's writer, unpaced, on the same drive, switched by the arm's own progress:
off for completed requests 0 to 249, on for 250 to 499, off for 500 to 749, on for 750 to 999. Each writer start is capped at
600 GB with a 100 GB footprint; the same index ranges in every arm.

**Three arms per session.**

| arm | treatment | right when | wrong when |
|---|---|---|---|
| qn | never-load (LMCACHE_MIN_RETRIEVE_TOKENS=8192) | the writer runs | the drive is quiet |
| qa | LMCache as shipped: always load | the drive is quiet | the writer runs |
| qz | the rule (T117) with the one-chunk probe | (it reads the drive at the hit) | |

**The probe** (`RLKV_SCHED_PROBE_S=15`, new in `lmcache_hook/rlkv_sched_rule.py`, off by default). The rule's drive rate and
finished-load wait are averages of COMPLETED loads; a rule that declines every disk hit stops measuring, and after a writer phase
it would stay a never-load arm (T108's trap). With the probe, a disk hit the rule would decline loads its CPU part and ONE disk
chunk when the rule's last disk sample is older than 15 s, at most once per 15 s: 14 MB, about 0.36 s beside the writer and a few
ms without. The decision line reads class=probe.

**Sessions.** o1 (cells forward: qn, qa, qz) and o2 (reverse); after the amendment below, o3 and o4. About 2.5 to 3 hours each; the always-load arm stalls while the
writer runs (LMCache 0.5.4's retrieve blocks the engine), so it may run longer.

## The verdict (fixed now)

d = mean TTFT(the rule) - min(mean TTFT(never-load), mean TTFT(always-load)), per session.

* **CONFIRMS** "the rule beats both fixed policies when the drive's state changes" if d < -300 ms in every valid session (two).
* **REFUTES** if d >= -300 ms in every valid session.
* **INCONCLUSIVE** otherwise.

Reported, not judged: the per-request differences joined by id; each arm's mean in the writer's phases and the quiet ones; the
rule's decisions per phase (load, CPU part, recompute, probe); the writer's bytes; the device's reads.

## Validity, per session

All three arms banked, none VOID or stopped by the effect gate; in every arm the writer ran in both of its phases and wrote at
least 50 GB; the never-load arm read min_retrieve_tokens 8192; the as-shipped arm carries no rule banner; the rule arm carries the
rule and the probe banners.

## What could make it fail, named now

* **The rule reacts slowly.** Its rate is an average of read rates (0.9 / 0.1), slow to fall; the finished-load wait (same
  weights) should push it to recompute after about two slow loads. If it does not, the always-load arm's losses carry into it.
* **The probe is too slow to recover.** If the wait average has risen far, several probes are needed to bring it back.
* **Qwen's own writes.** If Qwen's stores plus the writer slow even the quiet phases, the flip narrows.

## Cost

About 6 engine hours. The writer adds up to about 1.2 TB per arm (two starts, each capped at 600 GB), up to about 7 TB over
two sessions on a drive at 94 % of its rated wear with about 61 TB to its rated limit; the user's rule: run until the drive's
measurements say stop.

## Amendment, 2026-10-13 08:30 (before any rerun arm; the bar and the arms unchanged)

**Session o1 is VOID.** Its first two arms (never-load, as shipped) each ran ONE writer phase instead of two: the writer was capped
at 600 GB per start, the first writer phase on Qwen2.5 lasted longer than ten minutes at about 1 GB/s, so the writer stopped by
its cap inside that phase, and the driver then refused to restart it for the rest of the arm. Both arms failed their
verification ("the co-tenant did not run as registered -- not banked"), as designed; the run was stopped in the cool-down before
the rule's arm (logs/T155B_HOLD, the runner stopped with no engine alive), and session o2 never started. What o1 showed is
reported as void, not as a result.

**The fix** (tools/cotenant_phases.sh, tested): the cap is per writer PHASE, 1,500 GB, and a writer capped in one phase is not
restarted within that phase but the next writer phase starts a fresh one. **The rerun** is sessions o3 (forward) and o4
(reverse): new names, because tools/arm_banked.sh skips a cell whose file exists. Everything else stands as registered above.
Drive cost: up to about 1.5 TB per writer phase, two per arm; the user's rule: run until the drive's measurements say stop.
