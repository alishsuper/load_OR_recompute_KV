# T267 (NP, step 17), registered 11-18 before any arm: no probe while the drive reads busy -- a test on Llama-3.1-8B

The user, 11-18 about 09:30, on T266 session 1's deep dive: "can you dive deep now for it?" -- "let session 2 finish and we don't start
anything until we fix, so we do it after session 2" -- "you said you can [do] the test-read fix now". Built in ~/rlkv_wt/t267 (branch
t267_no_probe_busy) while T266's session 2 ran: no engine, no GPU, nothing on main; the serving-path commit and the full suite after it ended.

## 1. The case (T266 session 1, lm_dw1; ~/rlkv_ops/dive1118/findings.md; no engine time)
- With the writer on for the whole busy phase, always recompute is the fastest policy where the SSD is busy: s - n **+3.35 +- 0.67 s**
  with both busy, **+0.52 +- 0.15 s** with the SSD busy alone, +1.94 +- 0.43 s over those 800 requests together. Elsewhere s leads n
  by 6.6-6.7 s.
- s's DECISIONS there are right: of 357 hits with both busy it recomputed 261, probed 63 (one test chunk, then recompute), served 31
  from the CPU tier (2.0 s FASTER than n) and loaded 2. But every request is slower, hits or not (recomputed +3.81 s, no hit +3.52 s),
  and the phases last longer: s 655 / 672 s, n 602 / 604 s for the same 200 requests.
- The identifiable cost is the probes: RLKV_SCHED_PROBE_S=15, one about every 20 s while the rule declines -- 126 rank-reads and 131.5
  rank-seconds with both busy (1.04 s each at 16 MB/s, the engine held), 74 / 101.1 s with the SSD busy; plus 8 whole loads sent on a
  stale rate (3.9 s each). Halved for two ranks: ~97 s of a 121 s longer phase with both busy. **All 101 probes of the run went out
  while the drive flag read busy** (tools/analyze_no_probe_busy_drive.py on lm_dw1).
- The probes are redundant since T260: the drive's own read latency (/proc/diskstats, each second) says busy at once and quiet after
  three quiet seconds, and a quiet drive is priced as quiet without any read.
- Not explained: ~20 % of the both-busy gap (LMCache's lookup path under a busy CPU was not traced), and with the SSD busy alone the
  reads' seconds (73 s) exceed the phase's extra seconds (23 s), so a read does not always hold the engine one-to-one.

## 2. The fix (lmcache_hook/rlkv_sched_rule.py, RLKV_SCHED_DEVQ_NOPROBE=1, off by default; tests/test_sched_rule_no_probe_busy.py)
- **A due probe is withheld while the drive flag reads busy** (with DEVQ on and its device); while it reads quiet the probe is as before.
- **The busy spell's rate is held.** Without probes the worker's current rate goes stale after 60 s and falls back to the EMA, which a
  busy spell's few slow reads barely move (0.9 x 2,198 + 0.1 x 59 MB/s is four times the break-even of 527): the rule would send a
  whole load to the busy drive about once a minute. So while the flag reads busy the scheduler prices the SSD part no better than the
  last FRESH read of this busy spell; a quiet flag drops the hold and T260's quiet pricing takes over.
- The flag, not a read, now says when the drive recovered. Limit: a drive the flag calls busy but that would still pay is not loaded
  from until the flag reads quiet (5 ms a read; 19-30 ms beside the writer, 0.3 ms quiet on the Crucial).

## 3. What runs
scripts/t267_no_probe_llama31.sh -- T266's runner (ten phases of 200, **q s c b q c s q b q**, the writer on for the whole busy phase,
2,000 requests an arm, Llama-3.1-8B, the Crucial) with three arms in this order: **t** = s + the fix, **s** decision 1 + decision 2's
rate variant as it is (the control, beside the treatment), **n** always recompute. One session, lm_np1, forward. Launcher
scripts/gated_t267_launch.sh (logs/T267_GO: the user's word; the chain gate; nothing after itself).

## 4. The bars (tools/analyze_no_probe_busy_drive.py; TTFT per request joined by id, +- the 25-request block standard error)
The noise: s - x over these 800 requests is about +- 0.3 s in one session (T266: +- 0.11 SSD busy, +- 0.57 both busy).
- **G1, where the SSD is busy** (the 800 requests of the SSD-busy and both-busy phases): HELPS if t - s is more than two standard errors
  below zero; HARMS if more than two above; NO MEASURABLE GAIN otherwise.
- **G2, elsewhere** (the 1,200 requests of the quiet and CPU-busy phases): NO COST if t - s is not more than two standard errors above
  zero; COSTS otherwise.
- **NOT READ**: an arm failed a check (T263's banners and schedule, the writer stopped by itself, the fix's banner missing on t or
  present on s, t sent a probe while the flag read busy).
- Described: t - n and s - n per condition; probes sent / withheld, decisions at the held rate, whole loads in the busy phases; the
  first 25 requests after each change (does t resume loading after a busy phase as fast as s); the busy phases' seconds.

## 5. Expected, written before the run
- G1 HELPS about 65 %: t - s about -1.5 s over the busy requests (four fifths of s - n's +1.94), about -2.7 s with both busy and
  -0.4 s with the SSD busy alone. t - n within +- 1 s where the SSD is busy.
- G2 NO COST about 85 %: nothing changes while the flag reads quiet. The risk is the first requests after a busy phase: s's probe
  could report a recovered drive a second before the flag's three quiet seconds.
- If HELPS and NO COST: the fix is offered for T262 / T265 and a Llama-3.1-8B re-run of the decision-1 arms -- the user decides.
  Otherwise it is dropped and T266 stands as run.

## 6. Cost and limits
Three arms of about 1.1 h with cool-downs and the gate: about 5 h, both GPUs; about 4 TB of writes on the Crucial (182 % wear, 0 media
errors). One session, one model: a test of a mechanism, not a result for the main table.
