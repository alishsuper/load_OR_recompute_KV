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

# 2. the tier: capacity for the arms that follow, and the residue of the previous phase cleared
FREE=$(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9)
[ "${FREE:-0}" -ge 450 ] || { say "REFUSE: /mnt/tier has ${FREE}G free, need >= 450G (risk 15: LMCache's budget is PER RANK)"; exit 1; }

# 3. the tree: an arm that starts dirty is stamped "not reproducible" (it did that to T54, and to T49 c11 today)
if [ -n "$(git status --porcelain | grep -v '^?? results/' || true)" ]; then
  say "WARN: the tree is dirty -- the next arms will stamp code_version 'not reproducible'"
  git status --porcelain | grep -v '^?? results/' | head -5 | sed 's/^/    /' | tee -a "$LOG"
fi

say "GATE PASSED for $NEXT $ARG (tier ${FREE}G free)"
exit 0
