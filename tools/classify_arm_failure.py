#!/usr/bin/env python3
"""Why did this arm fail? One line, from the signatures we have already paid to learn (2026-09-08).

WHY. T58's first arm died at 16:35 and the chain log said only "attempt 1 failed (rc=1)". The cause -- a CUDA error in
vLLM's cudagraph capture, the known Llama TP=2 start flake -- was forty lines into a 65 KB serve log behind a wall of
config dump, and finding it took the better part of an hour. Every signature below has already cost us hours at least
once; this turns that history into a line in the chain log.

WHAT IT IS NOT. It does not decide whether to retry -- the runners already do that, three attempts with the third
unguarded. It answers "what happened", so a person reading the log at 03:00 does not have to reconstruct it.

Usage: .venv/bin/python3 tools/classify_arm_failure.py ARM [--log PATH]
Exit: 0 if a known cause was identified, 1 if not (the first fatal line is printed either way).
"""
from __future__ import annotations

import argparse
import os
import re
import sys

# (key, [patterns ALL of which must appear], what it means, what to do). Order matters: the most specific wins.
#
# 09-08: the LMCache signature was a single regex "FileNotFoundError.*local_disk_backend", which is line-bound and so
# missed the two markers when they landed on different lines. Widening it to match local_disk_backend ALONE would have
# been worse: a HEALTHY LMCache arm mentions that module six times, so every clean run would have been reported as the
# eviction crash. A signature therefore takes a LIST of markers, all of which must be present somewhere in the log.
SIGNATURES = [
    ("lmcache_evict_crash",
     [r"FileNotFoundError", r"local_disk_backend|LocalDiskBackend|lmcache_disk"],
     "LMCache 0.5.4's disk backend called os.remove on a chunk file that was already gone and killed the worker",
     "the crash guard must be installed in THIS arm -- an ungated baseline gets it only via install_crash_guard() "
     "(T49 c9 and c10 both died here with 0 RLKV lines in their logs)"),

    ("enospc",
     [r"Errno 28|No space left on device|ENOSPC"],
     "the tier filled during the run: writes failed and the arm's numbers are not comparable",
     "clear the other phase's residue and re-check free space before the engine; a full tier fails silently while "
     "TTFT still looks fine (T34a, 09-03)"),

    # 09-08, the evening cascade: this signature must be tried BEFORE cudagraph_capture, which matches the same CUDA
    # error one line later. The cudagraph traceback is where the fault SURFACES, not where it comes from. Across the
    # 240 arms in logs/ that reached CPU-tensor allocation, exactly two logs contain "cudaHostRegister failed" -- and
    # they are exactly the two arms that never reached "Application startup complete". Every one of the other ~238
    # registered cleanly and started. vLLM treats the failure as recoverable ("transfers will still work but may be
    # slower") and continues without clearing the error, so the process dies ~11 s later inside capture_model on a
    # torch.arange, reporting a cudagraph fault that had nothing to do with cudagraphs.
    ("host_register_failed",
     [r"cudaHostRegister failed", r"AcceleratorError|cudaErrorInvalidValue|CUDA error: invalid argument"],
     "cudaHostRegister could not pin the offload region, and the CUDA context stayed poisoned: the engine then died "
     "at cudagraph capture on the next CUDA call, which is a SYMPTOM and not the cause",
     "the kernel names it: `journalctl -k | grep 'Cannot map memory'` logs the SAME 0x1040000 pages (17,039,360 x "
     "4 KiB = 69.79 GB, exactly cpu_bytes_to_use) at the second the register fails. It is the nvidia driver failing "
     "to build the DMA mapping, and it DEGRADES WITH UPTIME: zero occurrences 08-31 to 09-06, two on 09-07, seven on "
     "09-08 across 14 engine starts (50%). Retrying is not enough at that rate -- REBOOT (uptime was 8 days when it "
     "reached 50%). Do NOT accept a run that logs this and somehow survives: unpinned DMA changes the transfer speed "
     "being measured, so the arm is not comparable to one that registered. GPU persistence_mode is NOT the fix -- "
     "the failures straddle the 22:22 change with identical signatures (T58, 09-08)"),

    ("cudagraph_capture",
     [r"AcceleratorError|cudaErrorInvalidValue|CUDA error: invalid argument"],
     "a CUDA fault at engine start that surfaced in cudagraph capture, with no host-register failure above it",
     "let the runner retry; it has three attempts and the third runs unguarded. NEVER fall back to eager mode, which "
     "changes the thing being measured (T58, 09-08). If the log DOES carry 'cudaHostRegister failed', the "
     "host_register_failed signature above is the real story"),

    ("engine_dead_midrun",
     [r"EngineDeadError|EngineCore encountered a fatal error"],
     "the engine died DURING the run, so the arm's rows stop early and the client logs errors",
     "check the worker traceback above it for the real cause; a mid-run death is never the flake above, which happens "
     "before the first request"),

    ("engine_never_ready",
     [r"NEVER_READY|ENGINE_WEDGED|never became ready"],
     "the engine started but never reached 'server ready': the known Llama TP=2 init hang, where the workers wedge in "
     "the cudagraph-capture broadcast and nothing raises",
     "the engine_start_watchdog kills it so run_baseline exits and the arm retries -- that is working as designed. "
     "It is a HANG, not the CUDA fault: no exception is thrown, so only the watchdog notices (T58 attempt 2, 09-08)"),

    ("cuda_oom",
     [r"CUDA out of memory|torch\.cuda\.OutOfMemoryError"],
     "the GPU ran out of memory",
     "check kv-cache-memory-bytes and gpu-memory-utilization against what else was resident"),

    ("hook_install_failed",
     [r"install FAILED|gate install FAILED|crash guard install FAILED"],
     "our hook raised while installing, so the arm ran WITHOUT the treatment it claims",
     "the arm is INVALID, not merely odd -- verify by effect at request 300 rather than trusting the banner"),
]

FATAL = re.compile(r"(ERROR|Traceback|Error:|Exception|assert)", re.I)
# 09-08: first_fatal reported "RLKV: storable_chunks clamp ACTIVE (root-cause fix for the _build_store_jobs assertion)"
# as the fatal line of a HEALTHY arm, because the word "assertion" appears in a startup banner describing a fix. A
# diagnostic that points at a benign line is worse than one that says nothing, so our own banners are noise here.
NOISE = re.compile(r"WARNING|deprecat|resource_tracker|leaked semaphore|RLKV:|ACTIVE \(", re.I)


def classify(text):
    """The first signature ALL of whose markers appear. All-of matters: see the note on SIGNATURES."""
    for key, pats, meaning, advice in SIGNATURES:
        if all(re.search(p, text, re.I) for p in pats):
            return key, meaning, advice
    return None, None, None


def first_fatal(text, skip_config=True):
    for line in text.splitlines():
        if NOISE.search(line):
            continue
        if FATAL.search(line):
            # the engine's startup config dump is one enormous INFO line that contains the word "error" in field names
            if skip_config and ("Initializing a V1 LLM engine" in line or len(line) > 2000):
                continue
            return line.strip()[:300]
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("arm")
    ap.add_argument("--log", default=None)
    a = ap.parse_args()
    paths = [a.log] if a.log else [f"logs/serve_standard_lru_{a.arm}.log", f"logs/serve_lmcache_{a.arm}.log"]
    text = ""
    for p in paths:
        if p and os.path.exists(p):
            text = open(p, errors="ignore").read()
            break
    if not text:
        print(f"ARM FAILURE {a.arm}: no serve log found ({', '.join(str(p) for p in paths)})")
        return 1
    key, meaning, advice = classify(text)
    if key:
        print(f"ARM FAILURE {a.arm}: {key.upper()} -- {meaning}")
        print(f"  what to do: {advice}")
        return 0
    line = first_fatal(text)
    print(f"ARM FAILURE {a.arm}: UNRECOGNISED. First fatal line:")
    print(f"  {line or '(none found -- the arm may have failed outside the engine)'}")
    print("  add it to SIGNATURES in this file once the cause is known, so the next one costs a line and not an hour")
    return 1


if __name__ == "__main__":
    sys.exit(main())
