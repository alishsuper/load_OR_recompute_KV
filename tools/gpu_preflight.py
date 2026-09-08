#!/usr/bin/env python3
"""Is the GPU actually ready for an engine? Refuse to start when it is not (2026-09-08).

WHY, AND WHAT THIS IS NOT. T58's first arm needed three attempts: a CUDA fault in vLLM's cudagraph capture, then an
engine that never became ready, then success. The GPU state before all three was IDENTICAL and clean -- 38 MiB used, 0%
utilisation, no compute processes -- so those were genuine transients inside vLLM, not a state anything could have
detected. A rule of "never start after a CUDA error" would have abandoned an arm that then ran perfectly.

So this does NOT try to predict the flake. It catches the case that flake is easily confused with: an engine started on
a GPU that is not free. Tonight's reap at 17:14 had to force-kill a process, so an incompletely released engine is a
real scenario -- and starting an arm on top of one wastes an arm and produces numbers that look merely slow.

THRESHOLDS ARE MEASURED, NOT CHOSEN. The idle state before all three of tonight's starts was 38 MiB and 0% on both
GPUs; a busy one is 23.7 GB and 100%. The bars below sit between those, far from either.

Exit: 0 ready, 1 not ready (and it says which check failed and what to do).
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

MEM_MIB_MAX = 1024        # measured idle 38 MiB; a held engine is ~23,500. Anything over 1 GiB is not idle.
UTIL_MAX = 10             # measured idle 0%; a running engine is 100%.
TEMP_WARN = 80            # RTX 3090s throttle in the low 80s. Reported, never blocking: I have no measured basis
                          # for a temperature at which a START fails, and blocking on a guess would stall the queue.


def _run(cmd, timeout=30):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def read_state(smi_file=None):
    """[(index, mem_mib, util_pct, temp_c)], and the list of compute-process pids. None if nvidia-smi is unusable."""
    if smi_file:
        with open(smi_file) as fh:
            body = fh.read()
        gpu_txt, _, proc_txt = body.partition("---PROCS---")
    else:
        rc, gpu_txt = _run(["nvidia-smi", "--query-gpu=index,memory.used,utilization.gpu,temperature.gpu",
                            "--format=csv,noheader,nounits"])
        if rc != 0 or not gpu_txt:
            return None, None
        _, proc_txt = _run(["nvidia-smi", "--query-compute-apps=pid", "--format=csv,noheader"])
    gpus = []
    for line in gpu_txt.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 4 and parts[0].isdigit():
            gpus.append(tuple(int(float(p)) for p in parts[:4]))
    pids = [p.strip() for p in (proc_txt or "").strip().splitlines() if p.strip() and p.strip()[0].isdigit()]
    return gpus, pids


def check(gpus, pids):
    """(ok, lines). Every failure says what to do, because a guard that only says NO gets overridden."""
    out, ok = [], True
    if gpus is None:
        return False, ["FAIL  nvidia-smi did not answer -- do not start an engine blind; check the driver"]
    if not gpus:
        return False, ["FAIL  nvidia-smi answered but reported no GPUs"]
    if pids:
        ok = False
        out.append(f"FAIL  {len(pids)} compute process(es) still hold the GPU: {', '.join(pids)}")
        out.append("      an engine was not fully reaped. Reap it BY PID and re-check; starting on top of one wastes")
        out.append("      the arm and its numbers look merely slow rather than wrong.")
    else:
        out.append("PASS  no compute processes hold the GPU")
    for idx, mem, util, temp in gpus:
        if mem > MEM_MIB_MAX:
            ok = False
            out.append(f"FAIL  gpu{idx} holds {mem} MiB (limit {MEM_MIB_MAX}; measured idle is 38) -- memory was not released")
        elif util > UTIL_MAX:
            ok = False
            out.append(f"FAIL  gpu{idx} is {util}% busy (limit {UTIL_MAX}%; measured idle is 0)")
        else:
            note = f"   [{temp} C -- above {TEMP_WARN}, reported not blocking]" if temp > TEMP_WARN else f"   [{temp} C]"
            out.append(f"PASS  gpu{idx} idle: {mem} MiB, {util}%{note}")
    return ok, out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--smi-file", default=None, help="canned nvidia-smi output (tests); GPU block, ---PROCS---, pids")
    ap.add_argument("--quiet", action="store_true", help="print only on failure")
    a = ap.parse_args()
    gpus, pids = read_state(a.smi_file)
    ok, lines = check(gpus, pids)
    if not ok or not a.quiet:
        print("GPU PREFLIGHT: " + ("READY" if ok else "NOT READY"))
        for l in lines:
            print("  " + l)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
