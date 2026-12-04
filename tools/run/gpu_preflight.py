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
        rc, gpu_txt = _run(["nvidia-smi", "--query-gpu=index,memory.used,utilization.gpu,temperature.gpu,persistence_mode",
                            "--format=csv,noheader,nounits"])
        if rc != 0 or not gpu_txt:
            return None, None
        _, proc_txt = _run(["nvidia-smi", "--query-compute-apps=pid", "--format=csv,noheader"])
    gpus = []
    for line in gpu_txt.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 4 and parts[0].isdigit():
            row = [int(float(x)) for x in parts[:4]]
            row.append(parts[4] if len(parts) >= 5 else "")     # persistence_mode, "" when the caller did not ask
            gpus.append(tuple(row))
    pids = [p.strip() for p in (proc_txt or "").strip().splitlines() if p.strip() and p.strip()[0].isdigit()]
    return gpus, pids


def check(gpus, pids, require_persistence=False):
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
    # 09-08: persistence_mode DEFAULTS TO DISABLED ON EVERY BOOT, and nothing here noticed. With it off the driver
    # tears down and reloads state between engines; tonight seven starts in seven failed in vLLM's cudagraph capture
    # after four succeeded this morning when they were spread across nine hours. That is correlation, not proof, which
    # is why this WARNS by default -- a FAIL on an unproven hypothesis blocks a run for nothing. --require-persistence
    # escalates it once the hypothesis is confirmed, and the hourly snapshot surfaces a reboot that silently reset it.
    persistence = [str(g[4]).strip().lower() for g in gpus if len(g) > 4 and str(g[4]).strip()]
    if persistence and any(p not in ("enabled", "1") for p in persistence):
        msg = ("persistence_mode is DISABLED -- the driver reloads between engines. Seven starts in seven failed with "
               "it off on 09-08; run: sudo nvidia-smi -pm 1  (it resets to Disabled on every boot)")
        if require_persistence:
            ok = False
            out.append("FAIL  " + msg)
        else:
            out.append("WARN  " + msg)
    elif persistence:
        out.append("PASS  persistence_mode enabled on all GPUs (it resets to Disabled on every boot)")
    for g in gpus:
        idx, mem, util, temp = g[0], g[1], g[2], g[3]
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
    ap.add_argument("--require-persistence", action="store_true",
                    help="treat persistence_mode=Disabled as a FAIL rather than a warning")
    ap.add_argument("--quiet", action="store_true", help="print only on failure")
    a = ap.parse_args()
    gpus, pids = read_state(a.smi_file)
    ok, lines = check(gpus, pids, require_persistence=a.require_persistence)
    if not ok or not a.quiet:
        print("GPU PREFLIGHT: " + ("READY" if ok else "NOT READY"))
        for l in lines:
            print("  " + l)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
