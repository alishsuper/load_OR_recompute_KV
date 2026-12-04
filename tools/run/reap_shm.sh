#!/bin/bash
# Remove ORPHANED vLLM shared-memory regions from /dev/shm.
#
# WHY. A vLLM engine mmaps its DRAM offload region as /dev/shm/vllm_offload_*.mmap (65 GB
# on our config). The file is unlinked when the creating process exits CLEANLY -- but our
# teardown uses `pkill -9`, and a wedged engine gets killed rather than asked. Each such
# kill leaks 65 GB of a 150 GB tmpfs.
#
# What that cost on 2026-08-26: a leak from 07:35 sat unnoticed; at 13:43 the preflight saw
# 21.5 GB free and passed; none_low2_v8's engine then failed to mmap its own region with
# `OSError: [Errno 14] Bad address` 90 s in; its runner wrote its COMPLETE marker anyway;
# that released the next script, whose preflight correctly aborted at 0 GB free -- and the
# two scripts behind it parked forever on markers that would never come.
#
# SAFETY. A region still mapped by a live process is NEVER removed: every candidate is
# checked against /proc/*/maps first. With no vLLM running, every region is by definition
# orphaned. Prints what it did; exits 0 even when there is nothing to do.
set -u
FREED=0
shopt -s nullglob
for f in /dev/shm/vllm_offload_*.mmap; do
  held=0
  for p in /proc/[0-9]*; do
    grep -qs "$(basename "$f")" "$p/maps" 2>/dev/null && { held=1; break; }
  done
  if [ "$held" = "1" ]; then
    echo "  keeping $(basename "$f") — still mapped by a live process"
  else
    SZ=$(stat -c%s "$f" 2>/dev/null || echo 0)
    rm -f "$f" && { FREED=$((FREED + SZ)); echo "  reaped $(basename "$f") ($((SZ/1024/1024/1024)) GB, orphaned)"; }
  fi
done
[ "$FREED" = "0" ] && echo "  nothing to reap"
echo "  /dev/shm now: $(df -h /dev/shm | tail -1 | awk '{print $4" free of "$2}')"
exit 0
