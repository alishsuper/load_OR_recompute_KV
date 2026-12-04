#!/bin/bash
# DRIFT A/B — name the host variable behind the 3,710 ms Era-8a -> 8b drift.
#
# WHAT IS KNOWN (08-27, all from banked data + journals): same code (engine args identical
# to the byte; no serving-path file changed with effect), same kernel, hardware, memory,
# PCIe links, driver; loads, bytes, PCIe rate, stores, SSD hit count identical. The ONLY
# moved quantity is the SSD-lookup wait: 14.3 s/lookup (belady_rec_v4, boot 8a) vs 8.6
# (belady_rec_v8b, boot 8b), uniformly lower per minute, not saw-tooth. Two candidates left:
#   * CPU power state -- amd-pstate-epp; the engine is 74-89% CPU; a desktop session exists
#     only in the fast boot; the EPP at 8a time is unknowable after the fact.
#   * Drive state -- Kingston SFYRD2000G at 73-75 C composite / 88 C sensor-2 under load,
#     root fs mounted without discard, ~10 TB tier churn per arm, TRIM weekly (Mon 01:00).
#     Every slow clean arm sat 4.5-6.5 d after a trim; every fast one within 3 d.
#
# DESIGN: three SHORT arms of belady_rec_v4's exact config (RLKV_LIMIT=1000, ~45 min each).
# The discriminator is the per-lookup wait, stable by ~600 lookups; TTFT needs 4,800 and is
# NOT the readout here. Same boot, same code, back to back (control-runs-beside-treatment).
#   A  as-is                      -> today's reference
#   B  powerprofilesctl power-saver, restored to balanced after   (EPP verified BY EFFECT)
#   C  after `fstrim -v /`                                        (bytes trimmed logged)
#   D  tier on the OTHER drive (Crucial P5 Plus at /mnt/tier, continuous discard, 66 C idle)
#      via RLKV_SSD_DIR -- skipped if /mnt/tier is not a mountpoint. Added 16:20 after the
#      Kingston's HCTM thresholds read 76/79 C composite against a 74 C peak on a LIGHT arm.
#
# PRE-REGISTERED 2026-08-27 16:05 (D added 16:20, before any arm ran):
#   * B/A >= 1.3x  => CPU power is the variable; every Llama number gets a stated profile.
#   * C/A <= 0.77x => drive STATE (untrimmed) is the variable; trim before every arm.
#   * D/A <= 0.77x => the DRIVE is the variable (thermal or hardware); the tier moves to
#                     /mnt/tier for every arm from here on. D with C flat => thermal, not trim.
#   * none         => all ELIMINATED, variable stays unnamed, and the paper reports claim 1
#                     as a range (0.4-4.0 s) with the sign. Also reportable.
#   * A itself far from 8.6 s/lookup (>11) => today's drive is already in the slow state and
#     C/D are the decisive arms. The throttle clock (T1/T2 delta) across A says directly
#     whether the Kingston throttled during a normal arm.
#
# QUEUE SAFETY: waits for the gate sweep's marker, then for the box to be free of any engine
# for 5 continuous minutes -- stock_tier_control (if it runs) starts its engine within ~3
# min of the box going quiet, so this can never race it; it simply runs after. Lockfile
# against duplicate runners. Never launches while an engine is up. The power profile is
# restored on ANY exit path (trap), so a killed runner cannot leave the box in power-saver.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.drift_ab.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate drift_ab, exiting" >> logs/drift_ab_chain.log; exit 0; }
LOG=logs/drift_ab_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
restore_profile() { sudo -n powerprofilesctl set balanced 2>/dev/null; }
trap 'restore_profile; rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
say "waiting for the gate sweep marker"
for i in $(seq 1 720); do grep -qE "GATE SWEEP (COMPLETE|FAILED)" logs/gate_sweep_chain.log 2>/dev/null && break; sleep 60; done
say "gate sweep marker seen; waiting for 5 quiet minutes (no engine)"
V='vllm '; Q=0
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done

epp() { cat /sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference 2>/dev/null; }
temps() { tail -1 logs/nvme_temp.csv 2>/dev/null; }
# The drive's OWN throttle clock (NVMe HCTM): "Thermal Management T1/T2 Total Time" counts
# seconds spent throttled, lifetime. Lifetime reads 346 h T1 + 84 h T2 over 21,498 power-on
# hours. The delta across one arm says whether the drive throttled DURING that arm -- a
# readout no banked arm has. Needs the rlkv-ssd sudoers line; degrades to '?' without it.
# 09-02 (T32): thermal() read /dev/nvme0n1 unconditionally, so every Crucial arm recorded the
# KINGSTON's throttle counters. Resolve the tier's own device once, here.
TIER_NVME=$(tools/tier_ident.sh "${TIER_DIR:-${RLKV_SSD_DIR:-data/ssd_tier}}" 2>/dev/null | sed -n 's/^TIER_DEVICE=//p')
TIER_NVME=${TIER_NVME:-/dev/nvme0n1}
thermal() {
  sudo -n /usr/sbin/nvme smart-log "${TIER_NVME:-/dev/nvme0n1}" 2>/dev/null \
    | awk -F: '/Thermal Management T1 Total Time/{t1=$2} /Thermal Management T2 Total Time/{t2=$2} /Data Units Written/{w=$2}
               END{gsub(/[ \t]/,"",t1); gsub(/[ \t]/,"",t2); sub(/^[ \t]*/,"",w); sub(/ .*/,"",w); printf "t1=%s t2=%s written_units=%s", t1?t1:"?", t2?t2:"?", w?w:"?"}'
}

run_arm() {  # $1 = arm tag; $2 = optional SSD tier dir (RLKV_SSD_DIR), default = project dir
  local ARM=$1 B='bench_cl' TIER_DIR=${2:-}
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 30
  tools/reap_shm.sh >> $LOG 2>&1
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED for $ARM"; return 1; }
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json"
  local TH0; TH0=$(thermal)
  say "=== $ARM START (tier=${TIER_DIR:-data/ssd_tier} epp=$(epp) profile=$(powerprofilesctl get 2>/dev/null) nvme=$(temps) thermal_before: $TH0) ==="
  nohup setsid bash tools/idle_sampler.sh "$ARM" 250 > /dev/null 2>&1 &
  ( for i in $(seq 1 90); do sleep 60
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && ! pgrep -f "${V}serve" >/dev/null 2>&1; then
        say "ORPHANED CLIENT on $ARM — ending the client"; pkill -TERM -f "${B}ient.py"; break; fi
    done ) & local WD=$!
  # belady_rec_v4's config VERBATIM (scripts/belady_v4_pair.sh), plus RLKV_LIMIT only.
  env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
    RLKV_MODEL=$PWD/models/llama-2-7b-hf \
    SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 RLKV_LIMIT=1000 RUN_TAG="$ARM" \
    ${TIER_DIR:+RLKV_SSD_DIR="$TIER_DIR"} \
    bash run_baseline.sh standard_lru 8055 \
    "$PWD/data/workload/hiloc4800L/requests.jsonl" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  local RC=$?
  say "  $ARM exit $RC (epp at end=$(epp) nvme=$(temps) thermal_before: $TH0 thermal_after: $(thermal))"
  kill $WD 2>/dev/null; pkill -f "idle_sampler.sh $ARM" 2>/dev/null
  [ -s "results/prefetch_ceiling/${ARM}.json" ] && { say "  BANKED $ARM"; return 0; }
  say "  $ARM did NOT bank; reaping engine"
  tools/reap_engine.sh >> $LOG 2>&1 || true
  sleep 20; return 1
}

# A: as-is
run_arm drift_a

# B: power-saver. VERIFY BY EFFECT: EPP must read 'power' before launch, else B is VOID.
if sudo -n powerprofilesctl set power-saver 2>>$LOG; then
  sleep 5
  if [ "$(epp)" = "power" ]; then run_arm drift_b; else say "B VOID: profile set but EPP reads '$(epp)', not 'power'"; fi
  restore_profile; sleep 5; say "profile restored: $(powerprofilesctl get 2>/dev/null) epp=$(epp)"
else
  say "B SKIPPED: cannot switch profile (sudo)"
fi

# C: after trim. VERIFY BY EFFECT: fstrim must report bytes trimmed.
if T=$(sudo -n /usr/sbin/fstrim -v / 2>>$LOG); then
  say "fstrim: $T"; sleep 120
  run_arm drift_c
else
  say "C SKIPPED: cannot run fstrim (sudo) — add '/usr/sbin/fstrim' to /etc/sudoers.d/rlkv-ssd"
fi

# D: same arm, tier on the other drive. VERIFY BY EFFECT: the mount must exist and the tier
# dir must fill on THAT filesystem (checked after the arm by df on the dir).
if mountpoint -q /mnt/tier && [ -w /mnt/tier ]; then
  run_arm drift_d /mnt/tier/ssd_tier
  say "  D tier landed on: $(df --output=source /mnt/tier/ssd_tier 2>/dev/null | tail -1) (must NOT be the OS drive)"
else
  say "D SKIPPED: /mnt/tier is not a writable mountpoint"
fi

say "analysis"
.venv/bin/python tools/drift_ab_report.py results/prefetch_ceiling/drift_a.json results/prefetch_ceiling/drift_b.json results/prefetch_ceiling/drift_c.json results/prefetch_ceiling/drift_d.json >> $LOG 2>&1
echo "=== DRIFT AB COMPLETE ===" >> $LOG
