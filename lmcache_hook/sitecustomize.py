"""Auto-loaded by Python when this directory is on PYTHONPATH.

Installs the RLKV congestion gate into LMCache's disk backend when
RLKV_LMCACHE_GATE_BYTES is set. Inert otherwise, and never raises into the
host process -- a failed install must degrade the EXPERIMENT, not the engine.
"""
import os

if int(os.environ.get("RLKV_LMCACHE_GATE_BYTES", "0") or 0) > 0:
    try:
        import rlkv_lmcache_gate
        rlkv_lmcache_gate.install()
    except Exception as exc:  # noqa: BLE001
        print(f"RLKV: LMCache gate install FAILED ({exc!r}); arm is INVALID", flush=True)
