"""Auto-loaded by Python when this directory is on PYTHONPATH.

TWO installs, deliberately separate (2026-09-08, T49 c10):

  * install_crash_guard() runs ALWAYS. It patches only LMCache 0.5.4's eviction bug -- remove() raising
    FileNotFoundError and killing the worker -- and nothing else. The arm that needs it most is the UNMODIFIED
    plain-disk baseline, which sets no RLKV variable at all; putting this behind the gate condition is what let c9
    and c10 both die at request ~892 with the guard imported and never applied.

  * install() runs only when RLKV_LMCACHE_GATE_BYTES is set. That is the experiment: the congestion gate, the wait
    rule, the store admission. A baseline must not receive any of it.

Neither may raise into the host process -- a failed install must degrade the EXPERIMENT, not the engine.
"""
import os

try:
    import rlkv_lmcache_gate
    rlkv_lmcache_gate.install_crash_guard()
except Exception as exc:  # noqa: BLE001
    print(f"RLKV: LMCache crash guard install FAILED ({exc!r}); a bounded-disk arm may not survive eviction", flush=True)

# T113 (2026-09-22): the term timers are ACCOUNTING ONLY and install independently of the gate, so a CONTROL arm can carry
# them. That is the whole point: with the counters behind the gate condition, the control arms of every pair print nothing
# and the levels cannot be compared between an arm that decides and one that does not.
# T163 (2026-10-15): LMCache 0.5.4's copy into vLLM 0.27.1's fused KV layout does not restore the KV (T161a, T162: loaded hits
# give garbage answers). With RLKV_FUSED_COPY_FIX=1 the V2 connector's to_gpu / from_gpu are replaced for the two fused formats
# by a plain torch copy. Off by default: every registered runner before T163 ran without it, and says so.
if os.environ.get("RLKV_FUSED_COPY_FIX", "0") == "1":
    try:
        import rlkv_fused_copy
        rlkv_fused_copy.install_fused_copy_fix()
    except Exception as exc:  # noqa: BLE001
        print(f"RLKV: FUSED COPY FIX install FAILED ({exc!r}); loads into the fused layout stay LMCache's own (broken)", flush=True)

if os.environ.get("RLKV_TERM_TIMERS", "0") == "1":
    try:
        import rlkv_lmcache_gate
        rlkv_lmcache_gate.install_term_timers()
    except Exception as exc:  # noqa: BLE001
        print(f"RLKV: TERM TIMERS install FAILED ({exc!r}); the arm measures no level and no decision time", flush=True)

if os.environ.get("RLKV_SCHED_RULE", "0") == "1":
    # T117 (09-23): the scheduler-side decision. Separate from the gate on purpose: the gate's measure-only mode runs
    # UNDER it in the worker (rates, the finished-load wait) and decides nothing; this decides, once per engine.
    try:
        import rlkv_sched_rule
        rlkv_sched_rule.install_sched_rule()
    except Exception as exc:  # noqa: BLE001
        print(f"RLKV: SCHED RULE install FAILED ({exc!r}); the decision stays LMCache's own", flush=True)
if os.environ.get("RLKV_ADMIT_LOG", "0") == "1":
    # T158 (10-13): accounting only -- each admission attempt prints the request's wait in line; installed AFTER the rule, which
    # makes it a no-op where the rule runs (the rule's decision line already carries admit_ms).
    try:
        import rlkv_sched_rule
        rlkv_sched_rule.install_admit_log()
    except Exception as exc:  # noqa: BLE001
        print(f"RLKV: ADMIT LOG install FAILED ({exc!r}); the arm carries no admit_ms lines", flush=True)
if os.environ.get("RLKV_PREFETCH_AT_ARRIVAL", "0") == "1":
    # T150 (10-09): prefetch during the wait -- installed AFTER the rule (its worker wrap must be the outer one, and the install
    # refuses without the rule: a prefetch nobody prices is LMCache's own always-load under a treatment's name).
    try:
        import rlkv_prefetch
        rlkv_prefetch.install_prefetch()
    except Exception as exc:  # noqa: BLE001
        print(f"RLKV: PREFETCH install FAILED ({exc!r}); the arm prefetches nothing", flush=True)
if os.environ.get("RLKV_PREFETCH_DEFER", ""):
    # T170 (10-17): the measured defer -- installed AFTER the preload (its admission wrap must be the outermost, and the install
    # refuses without the rule and the preload: a defer with no preload to wait for is not the treatment).
    try:
        import rlkv_defer
        rlkv_defer.install_defer()
    except Exception as exc:  # noqa: BLE001
        print(f"RLKV: PREFETCH DEFER install FAILED ({exc!r}); the arm defers nothing", flush=True)
if os.environ.get("RLKV_ABANDON", "0") == "1":
    # T273 (11-26): stop a load from the SSD half-way when it runs below break-even AND the drive reads busy; the rest is
    # recomputed (the runner sets vLLM's kv_load_failure_policy=recompute). Off by default: every arm before T273 ran without it.
    try:
        import rlkv_abandon
        rlkv_abandon.install_abandon()
    except Exception as exc:  # noqa: BLE001
        print(f"RLKV: ABANDON install FAILED ({exc!r}); the arm abandons nothing", flush=True)
if int(os.environ.get("RLKV_LMCACHE_GATE_BYTES", "0") or 0) > 0:
    try:
        import rlkv_lmcache_gate
        rlkv_lmcache_gate.install()
    except Exception as exc:  # noqa: BLE001
        print(f"RLKV: LMCache gate install FAILED ({exc!r}); arm is INVALID", flush=True)
