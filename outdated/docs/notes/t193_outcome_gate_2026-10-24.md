# T193: the outcome gate on the timing choice -- Llama-2 (registered 2026-10-24, before any arm ran)

The user, 10-24: "so slide 18 we leave as is?" -> T193 proposed -> "yeah register t193 please". The design first proposed -- price
the preload at the smaller of the rule's SSD rate and the completed-promotion rate -- was checked against T187's own Llama-2 arms
before any code: the rule's held SSD rate had a median of 1,552 MB/s in y0's timing arm and 264 MB/s in z0's, so it would have said
yes in one session and no in the other. Put to the user with the alternative: "Gate on measured outcome". Runs after T188 (the
searching time stays last of the night's chain; T193 uses Sunday's otherwise idle engine).

## What T187 found (results/notes/t187_result_2026-10-24.md)

On Llama-2 the timing choice at the full promotion rate, whole hits only, lost 1.38 / 1.40 s a request to the rule alone (REFUTES
both bars). The rate it measured was a promotion running nearly alone, 2.9-7.7 GB/s with the page cache, so the fit never said no;
of the preloads it started, 65 (y0) and 80 (z0) were still loading at their request's admission (pf_stale) -- fewer than half done.
On Llama-3 the same choice tied the plain preload and its started preloads finished (CONFIRMS both).

T187's bar 2 read "wholly in CPU memory at admission" over every prefetched request (pf_admit_cpu_only over cpu_only + mixed +
disk_only, at the scheduler). That counts preloads the worker refused and hits already in LMCache's CPU tier; it cannot say whether a
STARTED preload finished. The worker can: every entry in its pending table is a started preload, and at the request's admission it is
either done or still queued / loading.

## The change: the outcome gate (lmcache_hook/rlkv_prefetch.py, tests/test_prefetch_outcome_gate.py)

Off by default (every arm before T193 unchanged): `RLKV_PREFETCH_OUTCOME=<target>`, `_N` (window, default 20), `_EXPLORE` (one in K,
default 8). At each admission the worker records whether the request's started preload was done (`pf_outcome_done`) or not
(`pf_outcome_late`); a request whose preload was never started records nothing. When the fit (T187's: the full rate, the whole hit)
would start a preload, it is refused (`pf_skip_outcome`) while at least N / 2 outcomes are recorded and fewer than the target of
the last N were done -- unless the request id is an exploration slot (one id in K by an MD5 of the id, so every tensor-parallel rank
agrees; `pf_outcome_explore`), which keeps the measurement alive and lets the gate reopen when the drive quiets. Here: target 0.8,
window 20, explore 1 in 8. The banner `RLKV: PREFETCH OUTCOME GATE ACTIVE target=0.80 window=20 explore=1/8` prints only under the
variable; `tools/effect_gate.py` FAILs a gate arm whose admissions of started preloads went unrecorded; `tools/provenance.py` stamps
the three variables (and T187's two, which were not stamped).

The model never enters: the gate reads what happened to this drive's preloads in this run. On Llama-3 (T187: about 96 % of started
preloads done) it stays open and changes nothing; on Llama-2 (fewer than half) it closes.

## The design

`scripts/t193_outcome_gate.sh llama <suffix> [order]` -- T187's runner VERBATIM except the named lines (tests/test_t193_outcome_gate.py
diffs it): Llama-2 only, the outcome env (`O_ENV` = T187's `F_ENV` + `RLKV_PREFETCH_OUTCOME=0.8 RLKV_PREFETCH_OUTCOME_N=20
RLKV_PREFETCH_OUTCOME_EXPLORE=8`) and its preflight (the banner under its env, none under T187's), the cells, the names. Two arms per
session at the busy load (stoch_a, B = 4, hiloc4800L, 1,000 requests), our copy in both:

| arm | policy | env |
|---|---|---|
| `<sfx>lz_s8b4` | the rule, deciding at admission (T186 / T187's base on Llama-2) | the rule's env |
| `<sfx>lo_s8b4` | the rule + T187's timing choice + the outcome gate | the rule's env + O_ENV |

Sessions d2 (cells forward) and e2 (cells reverse); names unused on this drive (the launcher checks; logs/T193_RESUME to resume).

Launcher `scripts/gated_t193_launch.sh` (on main): after T188's FINISHED marker, the quiet point; it merges branch t193-outcome (which
carries T192's branch beneath it, so the two merges cannot conflict) in that gap, runs T193's tests on the merged tree and rolls main
back if any is red; it refuses unless the gate is on the merged tree; then the chain gate (the full suite) with its responder, the two
sessions, the reader. Honours logs/T193_HOLD and logs/T193_RESUME. Reader `tools/analyze_outcome_gate.py lm_d2 lm_e2`.

## The bars, set before the run

d = o - z per request joined by id over the whole arm, with its 95 % interval; the done share = pf_outcome_done / (pf_outcome_done +
pf_outcome_late) over the arm, the worker's own record.

* **(1) The gated timing choice never hurts:** CONFIRMS if d <= +300 ms in both sessions; REFUTES if > +300 in both; INCONCLUSIVE
  otherwise. T187 (ungated): +1,377 / +1,402.
* **(2) A started preload finishes:** CONFIRMS if the done share >= 0.80 in both sessions; REFUTES if < 0.60 in both; INCONCLUSIVE
  otherwise. T187's resident share (0.37 / 0.31) is reported beside for continuity, not judged.

Reported, not judged: the preloads the gate refused and explored, the fit's own refusals, T187's resident share.

**Expectation, stated before the run:** (1) CONFIRMS -- the gate stops most Llama-2 preloads within the first window, and the few it
starts (explored, or while it is open) finish; (2) CONFIRMS if the gate holds the done share near its 0.8 target, INCONCLUSIVE if its
open spells crowd the drive between closings. A surprise would be (1) REFUTES with the gate mostly closed: then the explored preloads
alone, one in eight, cost more than they save on Llama-2, and the right answer there is no preload at all.

## Where it goes

Slide 18 (the wait, used by the rule): the Llama-2 row's T187 line, read beside T193's; the second card; the closing slide's queue.
The note results/notes/t193_result_<date>.md carries the reading. Runs Sunday after T188 (about three and a half hours), read Sunday.
