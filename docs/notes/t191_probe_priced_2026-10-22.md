# T191: the probe priced -- Llama-2 with another job writing to the same SSD (registered 2026-10-22, before any arm ran)

The user, 10-22, on T184's REFUTES ("so do you think we should do anything for refutes result?" -> the probe priced proposed ->
"register t191 and run it before Monday if possible").

## What T184 found (results/notes/t184_result_2026-10-22.md)

On Llama-2 with another job writing to the SSD, the rule beats LMCache as shipped by 17.5 s a request (bar 2 CONFIRMS) and trails
never-load, the better fixed policy, by 1.5 s (+1,582 / +1,411 ms; bar 1 REFUTES). The loss sits in the writer's halves (2,767 and
2,557 ms against 396 and 264 in the quiet halves) and in the probes: a probe loads one chunk to read the drive's rate, 256 tokens =
128 MB on Llama-2 (32 MB on Llama-3, 14 MB on Qwen2.5), seconds on a drive serving 39 MB/s, and LMCache 0.5.4's blocking retrieve
holds the engine step meanwhile; the probing requests saw 13.5-13.9 s, the recomputing ones 9.0 s, never-load's 6.8-6.9 s; 48-52
probes per half, one every 15 s at most (RLKV_SCHED_PROBE_S=15, T155b).

## The change: the probe priced (lmcache_hook/rlkv_sched_rule.py, tests/test_sched_rule_probe_priced.py)

Two knobs, both off by default so every other arm is unchanged: `RLKV_SCHED_PROBE_DUTY=K` and `RLKV_SCHED_PROBE_MAX_S`. With K > 0
the interval between probes is at least K times the expected read of one chunk at the held disk rate (bytes per chunk over
r_s_bps, the rate the rule already reads), floored at PROBE_S and capped at PROBE_MAX_S: a probe may take at most 1/K of the time
it covers. The model never enters; the bytes per chunk and the measured rate do. Here K = 100 and the cap 300 s:

| drive | Llama-2 chunk, 128 MB | Llama-3, 32 MB | Qwen2.5, 14 MB |
|---|---|---|---|
| another job writing, 39 MB/s | 3.4 s a read -> 300 s (the cap) | 0.86 s -> 86 s | 0.36 s -> 36 s |
| quiet, about 744 MB/s | 0.17 s -> 17 s | 15 s (the floor) | 15 s (the floor) |

So on the quiet drive nothing changes, on the light models little, and on Llama-2 under the writer the probes fall from one every
46 s or so (T184: 48-52 per 40-minute half) to one every five minutes. The stats line carries `sched_probe_held` (probes the
pricing withheld) and `sched_probe_iv_s` (the last interval); the banner `RLKV: SCHED PROBE PRICED duty=100 max_s=300` prints only
under the duty variable. The lag after the writer stops (T178) grows to at most the cap on heavy models; on Llama-2 recompute is
the right choice in the quiet half too, so a stale slow rate costs nothing there.

## The design

`scripts/t191_probe_priced.sh llama <suffix> [order]` -- T184's runner VERBATIM except the named lines (tests/test_t191_probe_priced.py
diffs it): the names, the priced-probe env on the rule arm (RLKV_SCHED_PROBE_DUTY=100 RLKV_SCHED_PROBE_MAX_S=300) and its
preflight (the banner under its env, none without), two cells. Two arms per session at the busy load (stoch_a, up to 8 offered,
B = 4), 1,000 requests, the page cache evicted, RLKV_FUSED_COPY_FIX=1 in both:

| arm | policy | env |
|---|---|---|
| `<sfx>ln_s8b4` | never-load: LMCache's own threshold at the context (LMCACHE_MIN_RETRIEVE_TOKENS=8192) | nothing of ours decides |
| `<sfx>lz_s8b4` | the rule + the priced probe, deciding at each hit from the measured rates | T184's env + the two knobs |

LMCache as shipped is not re-run: T184's bar 2 (the rule beats it by 17.5 s) is banked and the pricing does not touch it. The
co-tenant (tools/cotenant_phases.sh, T155a's writer, unpaced, on the same drive) is switched by the arm's own progress: off for
completed requests 0-249, on for 250-499, off for 500-749, on for 750-999; each writer phase capped at 1,500 GB.
Sessions w0 (cells forward) and x0 (cells reverse); names unused on this drive (the launcher checks). (10-23: renamed from g0 / h0
before any T191 arm ran: T186's Llama-2 half, armed the same morning, banked lm_g0lz / lm_h0lz, and the launcher would have refused.)

Launcher `scripts/gated_t191_launch.sh`: after T190's FINISHED marker (the chain T185 -> T186 -> T189 -> T188 -> T190, then T191), the
quiet point; it refuses to start unless the priced probe is on main's tree (the serving-path change merges from branch t191-probe
at T190's marker, in the gap, so no running pair straddles it); the chain gate (the full suite) with its responder; then the two
sessions; honours logs/T191_HOLD and logs/T191_RESUME. Reader `tools/t191_analysis.py lm_w0 lm_x0`.

## The bars, set before the run

The loss in a half = the rule's mean TTFT minus never-load's over that half (by completion index, T155b's phases), ms; d = the rule
minus never-load per request joined by id over the whole arm, with its 95 % interval.

* **(1) The probe's price is gone:** CONFIRMS if (writer-on loss) <= (quiet loss) + 300 ms in both sessions; REFUTES if > in both;
  INCONCLUSIVE otherwise. T184 read 2,767 against 396 (a0) and 2,557 against 264 (b0).
* **(2) The rule sits next to never-load:** CONFIRMS if d <= +500 ms in both sessions; REFUTES if > +500 in both; INCONCLUSIVE
  otherwise. T184: +1,582 / +1,411. Why 500 and not T184's 300: the quiet halves' 0.3-0.4 s are the rule's own choices on a quiet
  drive (its CPU-part loads, its few full loads, its cheap probes) and stay; the bar asks that the writer's halves add no more.

Reported, not judged: the probes per arm (T184: 95 / 90) and the probes the pricing withheld; the rule's decisions per phase; its
requests by decision class in the writer's halves; the writer's bytes; the device's reads.

**Expectation, stated before the run:** (1) CONFIRMS and (2) CONFIRMS: with the probes one per five minutes under the writer, the
writer-on loss falls to the quiet loss. A surprise would be the loss staying with few probes: then the cost is the blocking read of
the CPU parts (22-23 per half in T184), not the probe, and the follow-up is a non-blocking read.

## Where it goes

Slide 13 (another job on the SSD): a row "the rule, probe priced" under Llama-2 and a sentence in the third card; the closing slide's
queue. The note results/notes/t191_result_<date>.md carries the reading. Runs Saturday night after T190 (about four hours), read Sunday.
