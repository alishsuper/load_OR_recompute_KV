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

if int(os.environ.get("RLKV_LMCACHE_GATE_BYTES", "0") or 0) > 0:
    try:
        import rlkv_lmcache_gate
        rlkv_lmcache_gate.install()
    except Exception as exc:  # noqa: BLE001
        print(f"RLKV: LMCache gate install FAILED ({exc!r}); arm is INVALID", flush=True)
