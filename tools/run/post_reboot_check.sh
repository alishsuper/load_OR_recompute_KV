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
cd "$(dirname "$0")/../.."
# Every source is overridable so the checks can be tested against captured states instead of the live box -- the same
# reason gpu_preflight.py reads its nvidia-smi state from a path. A guard that can only be exercised by breaking the
# machine is a guard nobody re-tests after they change it.
KMSG=${RLKV_KMSG_CMD:-"journalctl -k -b 0 --no-pager"}
SMI=${RLKV_SMI_COMPUTE_CMD:-"nvidia-smi --query-compute-apps=pid --format=csv,noheader"}
MEMINFO=${RLKV_MEMINFO:-/proc/meminfo}
NVVER=${RLKV_NV_DRIVER_FILE:-/proc/driver/nvidia/version}
FAIL=0
ok()   { printf '  OK    %s\n' "$*"; }
warn() { printf '  WARN  %s\n' "$*"; }
bad()  { printf '  FAIL  %s\n' "$*"; FAIL=1; }

echo "POST-REBOOT CHECK $(date '+%m-%d %H:%M')"
echo "uptime: $(uptime -p)  (booted $(who -b 2>/dev/null | awk '{print $3, $4}'))"

# 0. the NVIDIA kernel module is loaded at all. 11-10: an unattended upgrade had installed kernel 7.0.0-42 but not its
# linux-modules-nvidia package; the reboot booted -42 with NO driver, nvidia-smi could not talk to it, and every check
# below still said OK ("no GPU compute processes" -- because there was no GPU) and the verdict was "fit to launch".
DRV=$(grep -oE 'Kernel Module( for [^ ]+)? +[0-9]+\.[0-9]+(\.[0-9]+)?' "$NVVER" 2>/dev/null | grep -oE '[0-9]+\.[0-9]+(\.[0-9]+)?$')
if [ -n "$DRV" ]; then ok "NVIDIA driver $DRV loaded (kernel $(uname -r))"
else bad "no NVIDIA kernel module loaded for kernel $(uname -r) -- install linux-modules-nvidia-<ver>-open-$(uname -r) (or boot the kernel that has one), then modprobe nvidia"; fi

# 1. the fault itself, since THIS boot only
N=$($KMSG 2>/dev/null | grep -c "Cannot map memory")
if [ "$N" -eq 0 ]; then ok "no host DMA mapping failures since boot"
else bad "$N 'Cannot map memory' since boot -- the reboot did NOT clear it; a cold power cycle is the next step"; fi

# 2. GPU hardware is quiet
X=$($KMSG 2>/dev/null | grep -ci "Xid")
[ "$X" -eq 0 ] && ok "no Xid errors since boot" || bad "$X Xid error(s) -- that IS the GPU, not driver state"

# 3. nobody else is computing.
#
# THE VERDICT HERE IS STILL A WARNING, DELIBERATELY. tests/test_post_reboot_check.py pins the 09-08 decision: on a
# shared box another user's process is a reason to ASK, not for this guard to veto unilaterally. That still holds --
# this file is also run by hand as a diagnostic, and a standing veto on someone else's long job would block our own
# work with no way to say "yes, I know".
#
# What changed on 09-19 is WHAT IT CAN TELL YOU, and where the refusal lives. It warned "check whose" because it
# could not say whose; /proc/<pid> is world-stat'able, so now it names them. And the refusal that was genuinely
# missing is in tools/guards/gpu_gate.py --launch, called from tools/guards/chain_gate.sh (2c): that one refuses, and it can be
# overridden on purpose (remove logs/GPU_HOLD, or RLKV_GATE_SKIP_GPU=1) rather than by editing a guard.
# RLKV_PROC_OWNER_CMD lets the tests supply ownership without fabricating /proc entries -- the same reason every
# other source in this file is overridable.
OWNER_CMD=${RLKV_PROC_OWNER_CMD:-'stat -c %u /proc/$P'}
PIDS=$($SMI 2>/dev/null | tr -d ' ' | cut -d, -f1 | grep -E '^[0-9]+$')
C=$(echo "$PIDS" | grep -c .)
MINE=$(id -u); WHO=""
for P in $PIDS; do
  U=$(eval "$OWNER_CMD" 2>/dev/null)
  [ -z "$U" ] && continue                             # it exited between the query and the stat
  if [ "$U" = "$MINE" ]; then WHO="$WHO $P(ours)"
  else WHO="$WHO $P($(id -nu "$U" 2>/dev/null || echo "uid $U"))"; fi
done
[ "$C" -eq 0 ] && ok "no GPU compute processes (shared box: Xorg/gnome-shell do not count)" \
                || warn "$C GPU compute process(es):$WHO -- check whose before launching (gpu_gate.py --launch refuses)"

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
