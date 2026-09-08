#!/bin/bash
# POST-REBOOT CHECK -- is the box fit to run an arm on? (2026-09-08)
#
# WHY. The engine-start CUDA fault was diagnosed on 09-08 as the nvidia driver failing to DMA-map the 69.79 GB host
# offload region: the kernel logs "Cannot map memory ... 0x1040000 pages" at the second the serve log says
# cudaHostRegister failed, and vLLM then dies in cudagraph capture reporting a fault that is not the cause. It
# DEGRADES WITH UPTIME -- 0 occurrences 08-31..09-06, 2 on 09-07, 7 on 09-08 across 14 starts -- so a reboot is the
# remedy. This script answers the only question that matters afterwards: did the reboot actually clear it, and is
# anything else in the way before we spend three arms' machine hours.
set -u
cd "$(dirname "$0")/.."
# Every source is overridable so the checks can be tested against captured states instead of the live box -- the same
# reason gpu_preflight.py reads its nvidia-smi state from a path. A guard that can only be exercised by breaking the
# machine is a guard nobody re-tests after they change it.
KMSG=${RLKV_KMSG_CMD:-"journalctl -k -b 0 --no-pager"}
SMI=${RLKV_SMI_COMPUTE_CMD:-"nvidia-smi --query-compute-apps=pid --format=csv,noheader"}
MEMINFO=${RLKV_MEMINFO:-/proc/meminfo}
FAIL=0
ok()   { printf '  OK    %s\n' "$*"; }
warn() { printf '  WARN  %s\n' "$*"; }
bad()  { printf '  FAIL  %s\n' "$*"; FAIL=1; }

echo "POST-REBOOT CHECK $(date '+%m-%d %H:%M')"
echo "uptime: $(uptime -p)  (booted $(who -b 2>/dev/null | awk '{print $3, $4}'))"

# 1. the fault itself, since THIS boot only
N=$($KMSG 2>/dev/null | grep -c "Cannot map memory")
if [ "$N" -eq 0 ]; then ok "no host DMA mapping failures since boot"
else bad "$N 'Cannot map memory' since boot -- the reboot did NOT clear it; a cold power cycle is the next step"; fi

# 2. GPU hardware is quiet
X=$($KMSG 2>/dev/null | grep -ci "Xid")
[ "$X" -eq 0 ] && ok "no Xid errors since boot" || bad "$X Xid error(s) -- that IS the GPU, not driver state"

# 3. nobody else is computing
C=$($SMI 2>/dev/null | grep -c .)
[ "$C" -eq 0 ] && ok "no GPU compute processes (shared box: Xorg/gnome-shell do not count)" \
                || warn "$C GPU compute process(es) -- check whose before launching"

# 4. host memory is there for the 69.79 GB region
FREE_GB=$(awk '/^MemAvailable/{print int($2/1048576)}' "$MEMINFO")
[ "${FREE_GB:-0}" -ge 100 ] && ok "MemAvailable ${FREE_GB} GB (region needs 69.79 GB)" \
                            || bad "MemAvailable only ${FREE_GB} GB -- the region needs 69.79 GB"

# 5. the guards the crontab re-arms at +60s / +75s
for g in mem_guard chain_watchdog arm_health wait_watch engine_start_watchdog; do
  pgrep -f "[/ ]$g\.sh" >/dev/null && ok "$g up" || warn "$g not up yet (crontab arms it ~75 s after boot)"
done

echo
[ "$FAIL" -eq 0 ] && echo "VERDICT: fit to launch. The first engine start still has to log a CLEAN cudaHostRegister --" \
                  && echo "         grep the serve log before trusting the arm." \
                  || echo "VERDICT: DO NOT LAUNCH -- a check above failed."
exit $FAIL
