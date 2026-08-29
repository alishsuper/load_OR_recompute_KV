"""Provenance stamp for a banked arm — what was compared, when, under what code.

WHY THIS EXISTS. Five claims reversed this week. NONE was a code bug; the software computed
exactly what it was asked. Two of the largest reversals — claim 2's apparent falsification and
claim 1's magnitude — came from comparing arms banked days apart under different code, which
nothing in the pipeline checked or even recorded.

Before this, a banked arm carried n_ok, durations and percentiles and nothing else. Provenance
was inferred from FILE MTIME, which already lied once: `trough_low2`'s file was written
post-outage (08-23 19:39) while its data was recorded pre-outage, so mtime placed it in the
wrong comparability era.

Stamping at bank time makes the comparison machine-checkable instead of remembered. Everything
here is best-effort and never raises: a provenance failure must not lose an arm that took three
hours to run.
"""
import json
import os
import socket
import subprocess
import time


def _run(cmd, default=""):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10,
                              cwd=os.path.dirname(os.path.abspath(__file__)) + "/..").stdout.strip() or default
    except Exception:
        return default


def stamp(extra_env=()):
    """Best-effort provenance. Never raises — losing a 3 h arm to a stamp bug is unacceptable."""
    p = {}
    try:
        p["wall_clock"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        p["epoch"] = time.time()
        p["host"] = socket.gethostname()
        p["git_sha"] = _run(["git", "rev-parse", "--short", "HEAD"], "unknown")
        # A dirty tree means the banked arm cannot be reproduced from the recorded SHA.
        p["git_dirty"] = bool(_run(["git", "status", "--porcelain"], ""))
        p["kernel"] = _run(["uname", "-r"], "unknown")
        try:
            import vllm
            p["vllm"] = getattr(vllm, "__version__", "unknown")
        except Exception:
            p["vllm"] = "unavailable"
        # The env vars that define WHAT the arm measured. A pair differing in more than one
        # of these is not a controlled comparison.
        keys = ("RLKV_MODEL", "CONCURRENCY", "RATE", "TENSOR_PARALLEL", "MAX_NUM_SEQS",
                "KV_CACHE_BYTES", "DRAM_BYTES", "SSD_BYTES", "RLKV_TIER_READ_BYPASS",
                "RLKV_FETCH_GATE_BYTES", "RLKV_FETCH_GATE_ADAPTIVE", "RLKV_FETCH_GATE_MODE", "RLKV_PCIE_PAD_FACTOR", "RLKV_TIER_PAD_FACTOR",
                "RLKV_WARM_POLICY", "RLKV_SCHED_FILE", "RLKV_SCHED_POLICY",
                "RLKV_PYTHONPATH_PREPEND") + tuple(extra_env)
        p["config"] = {k: os.environ[k] for k in keys if k in os.environ}
    except Exception as e:
        p["error"] = repr(e)
    return p


if __name__ == "__main__":
    print(json.dumps(stamp(), indent=2))
