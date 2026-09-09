#!/bin/bash
# LAUNCH GATE (2026-09-09): run the checks BEFORE handing the machine to the next task.
#
# WHY. The chain was stopped on 09-08 after seven consecutive start failures, and re-arming it only makes sense if a
# launch is gated on something. The failures were the driver's host DMA mapping (fixed by the reboot; 5/5 clean
# starts since) and, separately, arms whose treatment never engaged -- T58's measured arm ran twice, on two nights,
# and never executed its own decision rule. A hand launch at 03:00 checks none of that either, so the gate is
# strictly more protection than the manual path it replaces.
#
# Usage: tools/chain_gate.sh NEXT_RUNNER [ARG]     -- exits 0 to launch, 1 to refuse (and says why).
set -u
NEXT=${1:?runner}; ARG=${2:-}
LOG=logs/chain_gate.log
say() { echo "$(date '+%m-%d %H:%M:%S') $*" | tee -a "$LOG"; }

[ -f "$NEXT" ] || { say "REFUSE: $NEXT does not exist"; exit 1; }

# 1. the box: no leftover mapping failures, no Xid, nobody else computing, memory for the offload region
if ! tools/post_reboot_check.sh > /tmp/chain_gate_host.$$ 2>&1; then
  say "REFUSE: host check failed --"; sed 's/^/    /' /tmp/chain_gate_host.$$ | tail -6 | tee -a "$LOG"
  rm -f /tmp/chain_gate_host.$$; exit 1
fi
rm -f /tmp/chain_gate_host.$$

# 2. the tier: capacity for the arms that follow.
#
# 09-09: this asked df alone, and would have refused tonight's T66 launch on a tier holding 856G of CAPACITY --
# 55G free and 801G of the finished phase's LMCache residue. Every runner clears that residue itself before EVERY
# engine (the ENOSPC guard of 09-03), so residue is not occupancy: it is space the next arm reclaims before it
# needs it. T62 clears only ahead of its own engines and never after its last one, so the tier is ALWAYS left full
# at a chain boundary -- which is precisely where this gate reads it. df alone turns every healthy hand-off from an
# LMCache phase into a refused night, and the refusal would have been found at breakfast.
#
# Residue counts only if the runner being launched actually clears it, so ask that runner instead of assuming it:
# one that does not clear is held to the df number, which for it is the truth. The gate itself deletes nothing --
# the runner does that, under its own no-engine-is-alive guard, and a gate that frees disks unattended is a worse
# failure than the one being fixed. The match is -F because what is being looked for is a literal line of shell
# containing regex-significant characters, not a pattern.
#
# 09-10 00:25, THE FIRST TIME THIS RAN FOR REAL, it refused anyway: "319G free + 0G reclaimable by
# scripts/t66_launch.sh". The chain does not hand this the runner, it hands it the LAUNCHER, and the clearing lives
# in the runner the launcher execs. I verified the fix by passing the runner myself, so the dry run passed and the
# real path failed. Follow the exec, and ask every script that will actually run.
FREE=$(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9)
CLEARERS="$NEXT"
# The exec target is written relative to the repo root the launcher cd's into, not to whatever cwd we have, so
# resolve it against the launcher's own location before falling back to cwd.
NEXT_ROOT=$(cd "$(dirname "$NEXT")/.." 2>/dev/null && pwd)
for e in $(grep -oE 'exec bash (scripts/[A-Za-z0-9_.-]+\.sh)' "$NEXT" 2>/dev/null | awk '{print $3}'); do
  for cand in "${NEXT_ROOT:-.}/$e" "$e"; do
    [ -f "$cand" ] && { CLEARERS="$CLEARERS $cand"; break; }
  done
done
RECLAIM=0
for f in $CLEARERS; do
  if grep -qF 'rm -rf "${LM_DISK_DIR:?}"' "$f" && grep -qF 'rm -rf "${TIER_DIR:?}"' "$f"; then
    for d in /mnt/tier/lmcache_disk /mnt/tier/ssd_tier; do
      R=$(timeout 120 du -sBG "$d" 2>/dev/null | cut -f1 | tr -dc 0-9)
      RECLAIM=$(( RECLAIM + ${R:-0} ))
    done
    break
  fi
done
ROOM=$(( ${FREE:-0} + RECLAIM ))
[ "$ROOM" -ge 450 ] || { say "REFUSE: /mnt/tier has ${FREE}G free + ${RECLAIM}G reclaimable by $NEXT = ${ROOM}G, need >= 450G (risk 15: LMCache's budget is PER RANK)"; exit 1; }

# 3. the tree: an arm that starts dirty is stamped "not reproducible" (it did that to T54, and to T49 c11 today)
if [ -n "$(git status --porcelain | grep -v '^?? results/' || true)" ]; then
  say "WARN: the tree is dirty -- the next arms will stamp code_version 'not reproducible'"
  git status --porcelain | grep -v '^?? results/' | head -5 | sed 's/^/    /' | tee -a "$LOG"
fi

say "GATE PASSED for $NEXT $ARG (tier ${FREE}G free + ${RECLAIM}G reclaimable = ${ROOM}G)"
exit 0
