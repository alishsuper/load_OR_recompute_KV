#!/bin/bash
# NEVER-READY DETECTOR — the hole that let bypass_low2 burn 1 h 20 m on 2026-08-26.
#
# THE FAILURE. Worker_TP1 died at 09:35:48 in cudagraph capture with
# `torch.AcceleratorError: CUDA error: invalid argument`. EngineCore did NOT die; it spun
# on the dead peer, logging one `No available shared memory broadcast block` line every
# 60 s, for 79 minutes, until a human looked.
#
# WHY ALL THREE GUARDS MISSED IT -- three different proxies, one shared mistake:
#   arm_health STALLED   needs a .partial.json, and none exists before the first request,
#                        so its whole block is skipped when an arm never starts.
#   in-script watchdog   requires 200-OK > 0 before it counts a stall; N stays 0 forever.
#   run_baseline startup bails on a FROZEN log -- but this wedge logs every 60 s, so
#                        mtime never goes stale.
# Each keyed on a proxy (file growth, request count, log mtime) instead of the condition
# it means to catch: an engine that should have become ready and has not. Same root shape
# as the chain_watchdog counting bug and the arm_health false positive.
#
# Kept as a separate script so the decision is unit-testable without running the watcher
# loop (see tests/test_never_ready_check.py).
#
# Usage:  never_ready_check.sh <serve_log> <engine_uptime_seconds> [ready_min]
# Prints: "OK" or "ALERT <reason>"; exit 0 = healthy, 1 = alert, 2 = usage error.
set -u
[ $# -ge 2 ] || { echo "usage: $0 <serve_log> <uptime_s> [ready_min]" >&2; exit 2; }
LOG=$1; UP=$2; READY_MIN=${3:-25}

# A missing log so soon after launch is normal; treat it as not-yet-ready, not an alert.
[ -f "$LOG" ] || { [ "$UP" -gt $((READY_MIN*60)) ] && { echo "ALERT no-serve-log after $((UP/60))m"; exit 1; }; echo "OK"; exit 0; }

count() { grep -c "$1" "$LOG" 2>/dev/null | head -1 || echo 0; }
READY=$(count 'Application startup complete')
SERVED=$(count '200 OK')

# Either marker means the engine got up. Nothing to report.
if [ "${READY:-0}" -gt 0 ] || [ "${SERVED:-0}" -gt 0 ]; then echo "OK"; exit 0; fi

# FAST PATH: the exact 08-26 signature. Five of these means five minutes of spinning on a
# peer that is not coming back -- catches the wedge in ~6 min instead of never.
SPIN=$(count 'No available shared memory broadcast block')
if [ "${SPIN:-0}" -ge 5 ]; then
  echo "ALERT shm-broadcast spin x${SPIN} with no startup-complete (dead worker; 08-26 09:35 pattern)"; exit 1
fi

# FAST PATH: a worker raised a CUDA/accelerator error during bring-up.
WERR=$(grep -cE 'AcceleratorError|CUDA error|EngineCore failed|Worker.*ERROR' "$LOG" 2>/dev/null | head -1)
if [ "${WERR:-0}" -gt 0 ]; then
  echo "ALERT worker error x${WERR} during startup, no startup-complete"; exit 1
fi

# SLOW PATH: anything else that simply never comes up inside the documented budget.
if [ "$UP" -gt $((READY_MIN*60)) ]; then
  echo "ALERT engine up $((UP/60))m with no startup-complete (budget ${READY_MIN}m)"; exit 1
fi
echo "OK"; exit 0
