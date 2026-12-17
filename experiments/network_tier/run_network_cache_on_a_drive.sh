#!/bin/bash
# T282 -- THE NETWORK TIER WITH THE REMOTE CACHE ON A DRIVE (step 29, stage 4): stage 3's experiment (both decisions on the network
# tier, T281) with the cache server's store on an NVMe drive, 400 GB, where stage 3 held 45 GB in the server's memory. Question:
# with the remote cache at the size of the local tier in the published table, do the decisions and the twin matter more than at
# 45 GB? Registration (a DRAFT until the pilot): docs/notes/network_cache_on_a_drive_2026-12-09.md.
#
# Everything an arm runs is stage 3's, UNCHANGED, and stage 3's runner is NOT TOUCHED (its sessions stay reproducible; it may be
# running): this file sources experiments/network_tier/run_network_preload.sh UP TO THE LINE WHERE ITS OWN ARM LIST BEGINS (the
# topology checks, the per-arm environments, the treatment preflight, lm_arm and lm_run with every sampler, the effect checks and
# the teardown), with its log and lock named for this task, and brings only what differs: the arm list, the store's checks, the
# drive guard, and the holds. It refuses if that file does not have the two lines it cuts at where it expects them. Same workload,
# network, traffic agent, twin poller, quiet-path rate (540 MB/s a worker) and schedule as stage 3; stage 3's knobs
# (RLKV_T281_*) are not taken from the environment here. Units and the co-tenant folder keep stage 3's names (rlkv-t281-<arm>).
#
# ARMS, ONE session (2,000 requests each; ten phases of 200: q,t,q,o,q,t,q,o,q,o), in this order:
#   v  decision 1 + decision 2, both using the twin          (stage 3's v)
#   d  decision 1 + decision 2 on the host's own measurements (stage 3's d)
#   u  decision 1 using the twin + always preload              (stage 3's u)
#   c  decision 1 on its own loads + always preload             (stage 3's c)
#   a  always load
# Always recompute is NOT run: it never loads, so the store's size cannot reach it -- the reader takes it from stage 3's sessions.
# ADDED 12-10 (T285, decision 2 fetches what fits; docs/notes/network_decision2_fetches_what_fits_2026-12-10.md) -- run only when
# RLKV_T282_ARMS names them, in the order it names every cell (so a pair runs side by side: "v f u"):
#   f  v with the twin's gate in fit mode          g  d with the gate without the twin in fit mode
#   h  f + the arrival lookup in one exchange (T284's switch)      i  g + the same (no twin)
# ADDED 12-11 (T286, the remote fetch waits for pinned room; docs/notes/network_preload_waits_for_room_2026-12-11.md) -- run only
# when RLKV_T282_ARMS names them, in the order it names every cell ("p m q x": each beside its control):
#   m  p + the wait for pinned room (RLKV_PREFETCH_NET_ROOM_WAIT=1)      x  q + the same (no twin)
#   z  h + the same (what fits and when)                                 j  i + the same (no twin)
# ADDED 12-11 (T288, decision 2 as on the local tier; docs/notes/network_decision2_as_on_the_local_tier_2026-12-11.md) -- run only when
# RLKV_T282_ARMS names them, in the order it names every cell ("p e q l": decision 2 as improved beside always preload as it ran;
# "s e w l": beside always preload on the same better path):
#   e  decision 1 + decision 2 as improved, with the twin: z + the admission-time lookup in one exchange + the fit's tail
#   l  the same without the twin: j + the same two
#   s  always preload on the better path, with the twin: m + the admission-time lookup in one exchange      w  x + the same (no twin)
# ADDED 12-12 (T289, the twin and the host's own rate; docs/notes/network_twin_and_own_rate_2026-12-12.md) -- run only when RLKV_T282_ARMS
# names them (two letters each), in the order it names every cell ("s so e eo": each beside its control), on either schedule:
#   so s + the own rate (RLKV_SCHED_NET_TWIN_OWN=1): while the twin reads the path quiet, the remote tier at the slower of the quiet
#      path's rate and the host's own fresh one      eo e + the same
# ADDED 12-17 (the CPU-busy session with ours and the baselines; docs/notes/network_cpu_busy_phases_2026-12-11.md, its third
# session) -- run only when RLKV_T282_ARMS names it, in the order it names every cell ("eo l n so w a"):
#   n  always recompute (the library's n, unchanged): stage 3's sessions had no CPU-busy phase, so it cannot be taken from them there
# PILOT (RLKV_T282_MODE=pilot): arm u only, 300 requests, phases q,t,q of 100 -- the drive and the hit share before the session.
# ADDED 12-11 (CPU-busy phases; docs/notes/network_cpu_busy_phases_2026-12-11.md) -- only with RLKV_T282_SCHEDULE=cpu (unset or
# "link": the schedule above, and nothing below is run): the full session's ten phases of 200 become q,t,q,c,q,x,q,c,q,x --
#   c  the CPU busy: the dynamic run's other job (tools/cotenants/cpu_cotenant.py, nproc - 4 = 44 workers copying 256 MB each),
#      started and stopped by the same driver (tools/cotenants/cotenant_schedule.sh) as that run's letter c
#   x  the middle link steadily busy (the letter t's traffic) AND the CPU busy
# The dynamic run's job is not pinned: its 44 workers float over all 48 cores. Here the cache server (cores 44-47) stands for
# ANOTHER machine, so the job is kept off its cores: taskset -c 0-43 (RLKV_T282_CPU_CORES; refused when the list meets the cache
# server's own cores). Before the first arm: the job's selftest, the driver's letter, another user's work on the CPU (60 s, as
# the dynamic run; again before every arm), and a 15 s check WITHOUT an engine that the job and the link's traffic run together --
# the box at least 85 % busy, the middle link at 600 MB/s or more, the twin and the cache server still answering. In the arm the
# reader's effect check (stage 3's, called by the library) also asks that the job ran in its phases and in no other.
# ADDED 12-15 (the cache server's drive busy; docs/notes/network_busy_cache_drive_2026-12-15.md) -- only with RLKV_T282_SCHEDULE=ssd:
# the full session's ten phases of 200 become q,t,q,s,q,y,q,s,q,y, its arms RLKV_T282_ARMS (default "s so e eo": T289's arms, each
# beside its control) --
#   s  the tier drive busy: the dynamic run's writer (tools/cotenants/cotenant_probe.py writer: O_DIRECT, not paced, 8 MiB files)
#      started and stopped by the same driver as that run's letter s, RLKV_T282_WRITERS of them (REQUIRED: the level the drive's
#      calibration gives; there is no default) in a folder of their own on the tier root (RLKV_T282_WRITER_DIR, default
#      <tier root>/busy_drive_writer: outside the store and every folder this runner clears), each keeping at most
#      RLKV_T282_WRITER_GB (default 100) on the drive and writing at most RLKV_T282_WRITER_BUDGET_GB (default 430) a start
#   y  the middle link steadily busy (the letter t's traffic) AND the writer
# The writer runs OFF the cache server's cores, like the CPU job (taskset -c 0-43, RLKV_T282_WRITER_CORES; refused when the list
# meets the cache server's): the cache server stands for another machine, and its drive -- not its CPU -- is what such a phase
# makes busy. The session refuses unless RLKV_T282_TIER_DRIVE (a registered drive's name or serial) is the drive tools/drive/tier_ident.sh
# finds under the store; the arms are stamped on that drive (RLKV_SSD_DIR is the store's directory, so the start stamp and the
# cool-down read the tier drive). The room before every arm is the store's cap + every writer's footprint + 20 G. The full session
# refuses unless the drive guard's thresholds RLKV_KV_GUARD_SLOW_READ_MS, _SLOW_K, _SLOW_N, _BACKLOG_BYTES and _BACKLOG_M are given
# (a busy drive is the treatment: the defaults would void its phases) and RLKV_T282_WRITER_MIN_MBPS (the writers' combined rate
# the calibration measured). Before the first arm: 15 s of the writer and the link's traffic together with no engine -- every
# writer running without an error, the drive writing (at RLKV_T282_WRITER_MIN_MBPS when given), the middle link at 600 MB/s or
# more, the twin and the cache server answering. In the arm the reader's effect check asks that the writer ran in its phases and
# in no other, never at its cap, that the own rate's banner is in so and eo only, and that the arm's start stamp names the drive.
# PILOT with RLKV_T282_SCHEDULE=ssd: arm so only, 800 requests, q,s,q,y of 200 -- one drive-busy and one link + drive phase of the
# session's length, each after a quiet one; the drive guard WATCHES ONLY (kv_drive_guard.py --watch-only: it marks what it would
# have stopped and stops nothing); the summary (analyze_network_preload.py --drive-busy-pilot) reads the registration's three
# conditions. RLKV_T282_ARMS / RLKV_T282_LOOKUP_ARMS / RLKV_T282_ARM_ORDER are refused in that pilot.
#
# THIS RUNNER WRITES TO THE TIER DRIVE, through the cache server (every stored chunk is a file under the store's directory). So:
#   * the cache server must already run its DISK store there, with the registered cap and reads that bypass the page cache (the
#     user's step: mkdir <dir>; sudo bash experiments/network_tier/setup_twin_topology.sh cache-server disk <dir> 400). The runner
#     REFUSES otherwise, and before every arm it CLEARs the store (a full one takes minutes: it waits) and requires it empty --
#     in the server's index and on the drive -- with room for the whole cap;
#   * the SSD runs' residue on the same drive is cleared at the start, as every SSD runner does (the launch gate counts it as room);
#   * logs/DRIVE_HOLD stops it before the next arm, like every SSD-writer runner; logs/ARM_ALERT and logs/T282_HOLD too;
#   * tools/guards/kv_drive_guard.py runs beside every arm (the server's STATS and the device's counters every 5 s ->
#     logs/kv_drive_guard_<arm>.csv) and stops the arm on an error, on reads that stay slow, on a write backlog that keeps
#     growing, or on a store with no room: it writes logs/DRIVE_HOLD and logs/ARM_ALERT and ends the client; nothing restarts.
#
#   usage: experiments/network_tier/run_network_cache_on_a_drive.sh <suffix> [forward|reverse]   (RLKV_T282_MODE=pilot|full, default full)
#   RLKV_T282_STORE_DIR (default /mnt/tier/kv_cache_store), RLKV_T282_CAP_GB (registered: 400), RLKV_T282_CLEAR_WAIT_S (900)
#   RLKV_T282_TIER_ROOT: FOR THE TESTS ONLY -- a directory under /tmp that stands for /mnt/tier (the test runs this file whole
#   against a stub library and a real disk-store server there); every run on the drive leaves it unset.
SUFFIX=${1:?suffix, e.g. ty1}; ORDER=${2:-forward}; DMODE=${RLKV_T282_MODE:-full}
case "$ORDER" in forward|reverse) ;; *) echo "order must be forward or reverse"; exit 2;; esac
case "$DMODE" in pilot|full) ;; *) echo "RLKV_T282_MODE must be pilot or full"; exit 2;; esac
SCHED_OPT=${RLKV_T282_SCHEDULE:-link}                            # 12-11: "cpu" = the ten phases with the CPU-busy ones (the header)
case "$SCHED_OPT" in link|cpu|ssd) ;; *) echo "RLKV_T282_SCHEDULE must be link, cpu or ssd, not '$SCHED_OPT'"; exit 2;; esac   # 12-15: "ssd" (the header)
CPU_CORES=${RLKV_T282_CPU_CORES:-0-$(( $(nproc) - 5 ))}          # the CPU job's cores (the cpu schedule only): every core but the cache server's last four
[ -n "$CPU_CORES" ] && [ -z "$(echo "$CPU_CORES" | tr -d '0-9,-')" ] || { echo "RLKV_T282_CPU_CORES must be a core list like 0-43, not '$CPU_CORES'"; exit 2; }
TIER_ROOT=${RLKV_T282_TIER_ROOT:-/mnt/tier}
case "$TIER_ROOT" in /mnt/tier|/tmp/?*) ;; *) echo "RLKV_T282_TIER_ROOT is for the tests: /mnt/tier or a directory under /tmp, not '$TIER_ROOT'"; exit 2;; esac
STORE_DIR=${RLKV_T282_STORE_DIR:-$TIER_ROOT/kv_cache_store}; CAP_GB=${RLKV_T282_CAP_GB:-400}; CLEAR_WAIT_S=${RLKV_T282_CLEAR_WAIT_S:-900}
MARGIN_GB=20; GUARD_IV=5
case "$CAP_GB" in *[!0-9]*|""|0) echo "RLKV_T282_CAP_GB must be a positive whole number, not '$CAP_GB'"; exit 2;; esac
case "$CLEAR_WAIT_S" in *[!0-9]*|""|0) echo "RLKV_T282_CLEAR_WAIT_S must be a positive whole number, not '$CLEAR_WAIT_S'"; exit 2;; esac
case "$STORE_DIR" in "$TIER_ROOT"/?*) ;; *) echo "RLKV_T282_STORE_DIR must be a directory under $TIER_ROOT/, not '$STORE_DIR'"; exit 2;; esac
if [ "$SCHED_OPT" = ssd ]; then                                  # 12-15: the drive-busy schedule's settings (the header); nothing here otherwise
  WRITERS=${RLKV_T282_WRITERS:-}; TIER_WANT=${RLKV_T282_TIER_DRIVE:-}; WRITER_MIN_MBPS=${RLKV_T282_WRITER_MIN_MBPS:-}
  WRITER_GB=${RLKV_T282_WRITER_GB:-100}; WRITER_BUDGET_GB=${RLKV_T282_WRITER_BUDGET_GB:-430}; WRITER_MBPS=${RLKV_T282_WRITER_MBPS:-max}
  WRITER_CORES=${RLKV_T282_WRITER_CORES:-0-$(( $(nproc) - 5 ))}; WRITER_DIR=${RLKV_T282_WRITER_DIR:-$TIER_ROOT/busy_drive_writer}
  SSD_JOB=${RLKV_T282_SSD_JOB:-writer}; READ_THREADS=${RLKV_T282_READ_THREADS:-128}   # 12-16: reads = the job reads (read_cotenant.py); no budget applies
  case "$SSD_JOB:$READ_THREADS" in writer:*|reads:[1-9]|reads:[1-9][0-9]|reads:[1-9][0-9][0-9]) ;; *) echo "RLKV_T282_SSD_JOB must be writer or reads and RLKV_T282_READ_THREADS 1 to 999, not '$SSD_JOB' '$READ_THREADS'"; exit 2;; esac
  [ "$SSD_JOB" = writer ] || { WRITER_BUDGET_GB=100000; [ "${WRITERS:-1}" = 1 ] || { echo "RLKV_T282_SSD_JOB=reads is one job of RLKV_T282_READ_THREADS threads: RLKV_T282_WRITERS must be 1, not '$WRITERS'"; exit 2; }; }
  case "$WRITERS" in *[!0-9]*|""|0) echo "RLKV_T282_SCHEDULE=ssd needs RLKV_T282_WRITERS, the writer level the drive's calibration gives (a positive whole number), not '$WRITERS' -- there is no default"; exit 2;; esac
  [ -n "$TIER_WANT" ] || { echo "RLKV_T282_SCHEDULE=ssd needs RLKV_T282_TIER_DRIVE: the tier drive's registered name or serial"; exit 2; }
  case "$WRITER_GB" in *[!0-9]*|""|0) echo "RLKV_T282_WRITER_GB must be a positive whole number, not '$WRITER_GB'"; exit 2;; esac
  case "$WRITER_BUDGET_GB" in *[!0-9]*|""|0) echo "RLKV_T282_WRITER_BUDGET_GB must be a positive whole number, not '$WRITER_BUDGET_GB'"; exit 2;; esac
  case "$WRITER_MBPS" in max) ;; *[!0-9]*|""|0) echo "RLKV_T282_WRITER_MBPS must be max or a positive whole number, not '$WRITER_MBPS'"; exit 2;; esac
  case "$WRITER_MIN_MBPS" in "") ;; *[!0-9]*|0) echo "RLKV_T282_WRITER_MIN_MBPS must be a positive whole number, not '$WRITER_MIN_MBPS'"; exit 2;; esac
  [ -n "$WRITER_CORES" ] && [ -z "$(echo "$WRITER_CORES" | tr -d '0-9,-')" ] || { echo "RLKV_T282_WRITER_CORES must be a core list like 0-43, not '$WRITER_CORES'"; exit 2; }
  case "$WRITER_DIR" in "$TIER_ROOT"/?*) ;; *) echo "RLKV_T282_WRITER_DIR must be a directory under $TIER_ROOT/, not '$WRITER_DIR'"; exit 2;; esac
  if [ "$DMODE" = full ]; then                                   # a busy drive is the treatment: the guard's numbers must be the session's own
    for G_K in SLOW_READ_MS SLOW_K SLOW_N BACKLOG_BYTES BACKLOG_M; do
      [ -n "$(printenv "RLKV_KV_GUARD_$G_K")" ] || { echo "RLKV_T282_SCHEDULE=ssd (full) needs the drive guard's thresholds given: RLKV_KV_GUARD_$G_K is not set (RLKV_KV_GUARD_SLOW_READ_MS, _SLOW_K, _SLOW_N, _BACKLOG_BYTES, _BACKLOG_M; from the pilot)"; exit 2; }
    done
    [ -n "$WRITER_MIN_MBPS" ] || { echo "RLKV_T282_SCHEDULE=ssd (full) needs RLKV_T282_WRITER_MIN_MBPS: the writers' combined rate at the calibrated level"; exit 2; }
  else
    [ -z "${RLKV_T282_ARMS:-}${RLKV_T282_LOOKUP_ARMS:-}${RLKV_T282_ARM_ORDER:-}" ] || { echo "the drive-busy pilot runs arm so alone: RLKV_T282_ARMS, RLKV_T282_LOOKUP_ARMS and RLKV_T282_ARM_ORDER are refused in it"; exit 2; }
  fi
  [ -n "${RLKV_T282_ARMS:-}" ] || [ "$DMODE" = pilot ] || RLKV_T282_ARMS="s so e eo"     # the registered arms, each beside its control
fi

# ---- stage 3's runner as a library: its checks, environments, preflight, lm_arm and lm_run -- under this task's log and lock.
# The file is read, never changed: everything before ARMS_AT (the first line of its own arm list: the first such line, the one
# followed by NREQ=) is sourced, and its one line naming the log and the lock (NAMES_AT) is replaced by this task's names. It
# changes to the repository's root itself (from this file's place: the two sit in one folder), so nothing here does before it.
LIB=$(cd "$(dirname "$0")" && pwd)/run_network_preload.sh
ARMS_AT='if [ "$MODE" = pilot ]; then'
NAMES_AT='LOG=logs/t281_network_preload_${SUFFIX}_chain.log; LOCK=logs/.t281_network_preload_${SUFFIX}.lock'
library_ok() { awk -v arms="$ARMS_AT" -v names="$NAMES_AT" '$0 == names { n++ } $0 == arms && !at { at = NR } at && NR == at + 1 { list = ($0 ~ /^  NREQ=/) } END { exit !(n == 1 && at && list) }' "$LIB" 2>/dev/null; }
library_ok || { echo "$LIB does not have the two lines this runner cuts it at (its log and lock, exactly once; its arm list's first line followed by NREQ=) -- not started"; exit 1; }
library() { awk -v arms="$ARMS_AT" -v names="$NAMES_AT" '$0 == arms { exit } $0 == names { print "LOG=$NETLIB_LOG; LOCK=$NETLIB_LOCK"; next } { print }' "$LIB"; }
unset RLKV_T281_FLOWS RLKV_T281_ONOFF RLKV_T281_WORKLOAD RLKV_T281_QUIET_MBPS RLKV_T281_EVERY_RANK RLKV_T281_SKIP_ARM   # stage 3's settings as registered
unset RLKV_T281_FIT_ARMS                                         # T285: stage 3's list knob acts after the line the library is cut at; this runner names its own cells
RLKV_T281_MODE=full
# T284 (12-10): the lookup's arms p q r y are stage 3's too (its library defines them); whether their admission-time lookup is batched
# as well is THIS task's knob (RLKV_T282_BATCH_AT_ADMISSION=1), handed to the library under its own name; stage 3's two list knobs
# act after the line the library is cut at and are dropped here
unset RLKV_T281_LOOKUP_ARMS RLKV_T281_ONLY_ARMS
RLKV_T281_SCHED_BATCH=${RLKV_T282_BATCH_AT_ADMISSION:-0}
NETLIB_LOG=logs/t282_network_cache_on_a_drive_${SUFFIX}_chain.log; NETLIB_LOCK=logs/.t282_network_cache_on_a_drive_${SUFFIX}.lock
set -- "$SUFFIX" "$ORDER"
# shellcheck disable=SC1090
. <(library)
[ "${LOG:-}" = "$NETLIB_LOG" ] && [ "${LOCK:-}" = "$NETLIB_LOCK" ] && declare -F lm_run >/dev/null && declare -F arm_env >/dev/null \
  || { echo "$LIB did not load as a library (no lm_run, or its log is not this task's)"; exit 1; }
GD_PID=""
stop_guard() { [ -n "$GD_PID" ] && { kill -TERM "$GD_PID" 2>/dev/null; wait "$GD_PID" 2>/dev/null; }; GD_PID=""; }
trap '[ -n "$CT_PID" ] && kill -TERM "$CT_PID" 2>/dev/null; stop_samplers; stop_guard; traffic_off; rmdir "$LOCK" 2>/dev/null' EXIT
# CLEAR on a full disk store unlinks every file before it answers: lm_arm's own `ctl clear` gets the long wait too
ctl() { if [ "$1" = clear ]; then python3 experiments/network_tier/kv_server_ctl.py clear --host $KV_HOST --port $KV_CTL --timeout "$CLEAR_WAIT_S"; else python3 experiments/network_tier/kv_server_ctl.py "$1" --host $KV_HOST --port $KV_CTL; fi; }
alert() { say "$1"; echo "T282_$2 $(date '+%m-%d %H:%M') $1 (see $LOG)" > logs/ARM_ALERT; }
if [ "$SCHED_OPT" = ssd ]; then                                  # 12-15: the tier drive, by the session's word, before anything touches it
  ID=$(bash tools/drive/tier_ident.sh "$STORE_DIR" 2>/dev/null)
  ID_DRIVE=$(echo "$ID" | sed -n 's/^TIER_DRIVE=//p'); ID_SERIAL=$(echo "$ID" | sed -n 's/^TIER_SERIAL=//p'); ID_DEV=$(echo "$ID" | sed -n 's/^TIER_DEVICE=//p')
  [ -n "$ID_DRIVE" ] || { say "ABORT: the drive under $STORE_DIR (${ID_DEV:-no device}, serial ${ID_SERIAL:-none}) is not a registered drive (data/arm_substrate.json) -- nothing was touched"; exit 1; }
  [ "$TIER_WANT" = "$ID_DRIVE" ] || [ "$TIER_WANT" = "$ID_SERIAL" ] \
    || { say "ABORT: the drive under $STORE_DIR is $ID_DRIVE (serial ${ID_SERIAL:-none}, $ID_DEV), not RLKV_T282_TIER_DRIVE=$TIER_WANT -- nothing was touched"; exit 1; }
  export RLKV_T282_TIER_DRIVE="$TIER_WANT" RLKV_T282_TIER_NAME="$ID_DRIVE" RLKV_T282_TIER_SERIAL="$ID_SERIAL"   # the reader's check of every arm's start stamp
  say "the tier drive: $ID_DRIVE (serial ${ID_SERIAL:-none}, $ID_DEV) under $STORE_DIR, as RLKV_T282_TIER_DRIVE=$TIER_WANT names it"
elif [ "$TIER_ROOT" = /mnt/tier ]; then                          # 12-16: the link and CPU schedules too -- the store is on the drive this session is for
  [ "$(bash tools/drive/tier_ident.sh "$STORE_DIR" 2>/dev/null | sed -n 's/^TIER_DRIVE=//p')" = t500 ] \
    || { say "ABORT: the drive under $STORE_DIR is not the T500 (identity is by serial, not by nvme name) -- nothing was touched"; exit 1; }
fi

# ---- the store: the cache server's STATS must say the DISK store, this directory, this cap, reads past the page cache
SETUP_DISK="the user runs: mkdir -p $STORE_DIR && sudo bash experiments/network_tier/setup_twin_topology.sh cache-server disk $STORE_DIR $CAP_GB"
store_state() {   # one STATS reply on stdin -> "reads bypass the page cache by o_direct" (exit 0) | why it is not the registered store (exit 1)
  python3 -c 'import json, os, sys
d = json.load(sys.stdin); want_dir, want_cap = os.path.abspath(sys.argv[1]), int(sys.argv[2]) * 10**9; bad = []
if d.get("store") != "disk":
    bad.append("the store is in memory (cap %g GB), not on a drive" % (d.get("cap_bytes", 0) / 1e9))
else:
    if d.get("disk_dir") != want_dir:
        bad.append("its directory is %s, not %s" % (d.get("disk_dir"), want_dir))
    if d.get("cap_bytes") != want_cap:
        bad.append("its cap is %g GB, not %g GB" % (d.get("cap_bytes", 0) / 1e9, want_cap / 1e9))
    if d.get("bypass") not in ("o_direct", "fadvise"):
        bad.append("its reads do not bypass the page cache (bypass=%s)" % d.get("bypass"))
if bad:
    print("; ".join(bad)); sys.exit(1)
note = d.get("bypass_note") or ""
if d["bypass"] == "fadvise":
    print("reads bypass the page cache by DROPPED PAGES (fadvise), not O_DIRECT -- the fallback; the server says why: %s" % (note or "no note"))
else:
    print("reads bypass the page cache by o_direct" + (" (%s)" % note if note else ""))' "$STORE_DIR" "$CAP_GB" 2>/dev/null
}
NEED=$((CAP_GB + MARGIN_GB)); NEED_WHY="the cap ${CAP_GB}G + ${MARGIN_GB}G"
[ "$SCHED_OPT" = ssd ] && { NEED=$((CAP_GB + WRITERS * WRITER_GB + MARGIN_GB)); NEED_WHY="the cap ${CAP_GB}G + the writer's ${WRITERS} x ${WRITER_GB}G + ${MARGIN_GB}G"; }   # 12-15
store_ready() {   # WHAT -- CLEAR (waits up to CLEAR_WAIT_S), then: the registered store, empty in the index AND on the drive, room for the cap
  local S ST LEFT FREE
  ctl clear >> "$LOG" 2>&1 || { say "ABORT $1: the cache server did not clear its store (waited up to $CLEAR_WAIT_S s)"; return 1; }
  S=$(ctl stats) || { say "ABORT $1: the cache server does not answer after the clear"; return 1; }
  ST=$(echo "$S" | store_state) || { say "ABORT $1: the cache server's store is not the registered one: ${ST:-unreadable STATS} -- $SETUP_DISK"; return 1; }
  echo "$S" | python3 -c "import json,sys; d=json.load(sys.stdin); sys.exit(0 if all(d.get(k) == 0 for k in ('keys', 'bytes', 'files', 'disk_bytes', 'writing_bytes')) else 1)" \
    || { say "ABORT $1: the store is not empty after CLEAR: $S"; return 1; }
  LEFT=$(find "$STORE_DIR" -mindepth 2 -type f -print -quit 2>/dev/null)
  [ -z "$LEFT" ] || { say "ABORT $1: CLEAR left a file on the drive: $LEFT"; return 1; }
  FREE=$(df -BG --output=avail "$STORE_DIR" | tail -1 | tr -dc 0-9)
  [ "${FREE:-0}" -ge "$NEED" ] || { say "ABORT $1: only ${FREE}G free on the store's drive after CLEAR, need >= ${NEED}G ($NEED_WHY)"; return 1; }
  case "$ST" in *fadvise*) say "NOTE: $ST";; esac
  say "store ready for $1: disk $STORE_DIR, cap ${CAP_GB}G, $ST; empty in the index and on the drive; ${FREE}G free (need ${NEED}G)"
}
[ -f logs/DRIVE_HOLD ] && { say "ABORT: logs/DRIVE_HOLD is set -- this runner writes to the tier drive; the user decides: $(head -c 160 logs/DRIVE_HOLD)"; exit 1; }
[ "$TIER_ROOT" = /mnt/tier ] || say "NOTE: the tier's root is $TIER_ROOT, not /mnt/tier -- a test, not a run on the drive"
mountpoint -q "$TIER_ROOT" || { say "ABORT: $TIER_ROOT is not mounted"; exit 1; }
[ -d "$STORE_DIR" ] && [ -O "$STORE_DIR" ] || { say "ABORT: $STORE_DIR is not a directory of $(id -un)'s -- $SETUP_DISK"; exit 1; }
[ "$(stat -c %d "$STORE_DIR")" = "$(stat -c %d "$TIER_ROOT")" ] || { say "ABORT: $STORE_DIR is not on $TIER_ROOT's file system"; exit 1; }
S0=$(ctl stats) || { say "ABORT: the cache server does not answer"; exit 1; }
ST0=$(echo "$S0" | store_state) || { say "ABORT: the cache server's store is not the registered one: ${ST0:-unreadable STATS} -- $SETUP_DISK"; exit 1; }
say "the cache server's store: disk $STORE_DIR, cap ${CAP_GB}G, $ST0"

# ---- the drive's room: the SSD runs leave their residue there (up to the whole LMCache disk tier); cleared as every SSD runner does
TIER_DIR=$TIER_ROOT/ssd_tier; LM_DISK_DIR=$TIER_ROOT/lmcache_disk
case "$STORE_DIR/" in "$TIER_DIR"/*|"$LM_DISK_DIR"/*) say "ABORT: the store's directory $STORE_DIR is inside a directory this runner clears"; exit 1;; esac
if ! pgrep -f "${V}serve" >/dev/null 2>&1; then
  RES=$(du -sBG "$TIER_DIR" 2>/dev/null | cut -f1); find "${TIER_DIR:?}" -mindepth 1 -delete 2>/dev/null || true
  mkdir -p "$LM_DISK_DIR"; RES2=$(du -sBG "$LM_DISK_DIR" 2>/dev/null | cut -f1); find "${LM_DISK_DIR:?}" -mindepth 1 -delete 2>/dev/null || true
  LEFT=$(find "$TIER_DIR" "$LM_DISK_DIR" -mindepth 1 -print -quit 2>/dev/null)
  [ -z "$LEFT" ] || { say "ABORT: the SSD runs' residue did not clear ($LEFT is still there)"; exit 1; }
  say "cleared the SSD runs' residue on the store's drive: tier ${RES:-?}, lmcache disk ${RES2:-?}"
else
  say "ABORT: an engine is alive at the start of the session -- nothing was cleared"; exit 1
fi
if [ "$SCHED_OPT" = ssd ]; then                                  # 12-15: the writer's folder -- its own, on the tier root, holding only its residue
  case "$WRITER_DIR/" in "$STORE_DIR"/*|"$TIER_DIR"/*|"$LM_DISK_DIR"/*) say "ABORT: the writer's folder $WRITER_DIR is inside the store or a folder this runner clears"; exit 1;; esac
  case "$STORE_DIR/" in "$WRITER_DIR"/*) say "ABORT: the writer's folder $WRITER_DIR holds the store $STORE_DIR"; exit 1;; esac
  case "$TIER_DIR/ $LM_DISK_DIR/" in "$WRITER_DIR"/*|*" $WRITER_DIR"/*) say "ABORT: the writer's folder $WRITER_DIR holds a folder this runner clears"; exit 1;; esac
  mkdir -p "$WRITER_DIR" && [ -O "$WRITER_DIR" ] || { say "ABORT: $WRITER_DIR is not a directory of $(id -un)'s"; exit 1; }
  [ "$(stat -c %d "$WRITER_DIR")" = "$(stat -c %d "$TIER_ROOT")" ] || { say "ABORT: the writer's folder $WRITER_DIR is not on $TIER_ROOT's file system"; exit 1; }
  OTHER=$(find "$WRITER_DIR" -mindepth 1 -regextype posix-extended ! -regex '.*/(w_[0-9]+|w[0-9]+(/w_[0-9]+)?)' -print -quit 2>/dev/null)
  [ -z "$OTHER" ] || { say "ABORT: the writer's folder $WRITER_DIR holds something that is not the writer's ($OTHER) -- nothing was cleared"; exit 1; }
  RES3=$(du -sBG "$WRITER_DIR" 2>/dev/null | cut -f1); find "${WRITER_DIR:?}" -mindepth 1 -delete 2>/dev/null || true
  say "the writer's folder $WRITER_DIR: its residue cleared (${RES3:-?})"
fi
store_ready "the session's start" || { alert "the store was not ready at the session's start" STORE_NOT_READY; exit 1; }

# ---- 12-11, the cpu schedule only: the dynamic run's CPU job beside the network run (the header; nothing here runs otherwise)
CPU_WORKERS=$(( $(nproc) - 4 )); CPU_BUF_MB=256; CPU_CHECK_S=15; CPU_MIN_BUSY=85; LINK_MIN_MBPS=600; FOREIGN_S=60
[ "$TIER_ROOT" = /mnt/tier ] || FOREIGN_S=1
CPUJOB_CMD="taskset -c $CPU_CORES .venv/bin/python3 tools/cotenants/cpu_cotenant.py --workers $CPU_WORKERS --buf-mb $CPU_BUF_MB"
cores_apart() {   # CORES KV_CTL [LABEL] -- 0 when the cache server (the process whose command line names kv_server.py and this control port) is pinned off CORES
  python3 -c 'import os, sys
def cores(s):
    out = set()
    for part in s.split(","):
        a, _, b = part.partition("-"); out |= set(range(int(a), int(b or a) + 1))
    return out
mine, port, found = cores(sys.argv[1]), sys.argv[2], []
label = sys.argv[3] if len(sys.argv) > 3 else "the CPU job cores"
for d in os.listdir("/proc"):
    if not d.isdigit():
        continue
    try:
        with open("/proc/%s/cmdline" % d, "rb") as fh:
            a = fh.read().decode(errors="replace").split("\0")
        if not any(x.endswith("kv_server.py") for x in a) or "--ctl-port" not in a or a[a.index("--ctl-port") + 1] != port:
            continue
        with open("/proc/%s/status" % d) as fh:
            found.append((d, [ln.split(":")[1].strip() for ln in fh if ln.startswith("Cpus_allowed_list")][0]))
    except (OSError, IndexError, ValueError):
        continue
if not found:
    print("no process runs kv_server.py with --ctl-port %s: its cores cannot be read" % port); sys.exit(1)
bad = [(p, c) for p, c in found if cores(c) & mine]
if bad:
    print("the cache server (pid %s) may run on cores %s, which meet %s %s" % (bad[0][0], bad[0][1], label, sys.argv[1])); sys.exit(1)
print("the cache server (pid %s) is pinned to cores %s, apart from %s %s" % (found[0][0], found[0][1], label, sys.argv[1]))' "$1" "$2" ${3:+"$3"} 2>&1
}
foreign_ok() {   # WHAT -- the dynamic run's check: another user's process above 50 % of a CPU for FOREIGN_S seconds stops the session
  .venv/bin/python3 tools/cotenants/cpu_cotenant.py foreign --secs "$FOREIGN_S" --pct 50 >> "$LOG" 2>&1 && return 0
  say "OTHER USER'S WORK on the CPU before $1 -- the CPU job is not started; logs/T282_HOLD set (the user decides)"
  touch logs/T282_HOLD; echo "T282_OTHER_USER $1 $(date '+%m-%d %H:%M') another user's process is using the CPU; the CPU job was not started (see $LOG)" > logs/ARM_ALERT
  return 1
}
busy_now() { local U N S I W Q SQ ST; read -r _ U N S I W Q SQ ST _ < /proc/stat; echo "$((U+N+S+I+W+Q+SQ+ST)) $((I+W))"; }
cpu_link_check() {   # no engine: the CPU job and the middle link's traffic together for CPU_CHECK_S seconds -- do they still run as registered?
  local CP A B R0 R1 MB PCT BAD="" CK=/dev/shm/rlkv_twin_cpu_check_$SUFFIX.json
  echo "on $FLOWS" > "$TRAFFIC_CMD.$$.tmp" && mv "$TRAFFIC_CMD.$$.tmp" "$TRAFFIC_CMD" || { say "ABORT: the traffic agent's control file could not be written for the CPU-and-link check"; return 1; }
  $CPUJOB_CMD --secs $((CPU_CHECK_S + 12)) > "logs/cpu_link_check_${SUFFIX}.log" 2>&1 &
  CP=$!; sleep 8
  A=$(busy_now); R0=$(cat "/sys/class/net/$MID_IF/statistics/rx_bytes"); touch "$TRAFFIC_CMD"; sleep "$CPU_CHECK_S"
  B=$(busy_now); R1=$(cat "/sys/class/net/$MID_IF/statistics/rx_bytes")
  timeout 5 python3 experiments/network_tier/twin_poller.py --api "$TWIN_API" --path "$TWIN_PATH" --out "$CK" --once >/dev/null 2>&1 || BAD="$BAD the twin gave no state for the path within 5 s;"
  rm -f "$CK"
  timeout 5 python3 experiments/network_tier/kv_server_ctl.py ping --host $KV_HOST --port $KV_CTL >/dev/null 2>&1 || BAD="$BAD the cache server did not answer within 5 s;"
  traffic_off; kill -TERM "$CP" 2>/dev/null; wait "$CP" 2>/dev/null
  set -- $A $B; PCT=$(( 100 - 100 * ($4 - $2) / ($3 - $1) )); MB=$(( (R1 - R0) / CPU_CHECK_S / 1000000 ))
  grep -q "^CPUJOB START t=[0-9]* workers=$CPU_WORKERS buf_mb=$CPU_BUF_MB" "logs/cpu_link_check_${SUFFIX}.log" || BAD="$BAD the CPU job did not start its $CPU_WORKERS workers;"
  [ "$PCT" -ge "$CPU_MIN_BUSY" ] || BAD="$BAD the box was $PCT % busy, under $CPU_MIN_BUSY %;"
  [ "$MB" -ge "$LINK_MIN_MBPS" ] || BAD="$BAD the middle link carried $MB MB/s beside the CPU job, under $LINK_MIN_MBPS (the traffic generator is starved: RLKV_T282_CPU_CORES can keep the job off its cores too);"
  say "  the CPU job and the link's traffic together for $CPU_CHECK_S s, no engine: the box $PCT % busy, the middle link $MB MB/s${BAD:+ -- FAILED:$BAD}"
  [ -z "$BAD" ]
}
if [ "$SCHED_OPT" = cpu ]; then
  [ "$DMODE" = full ] || { say "ABORT: the CPU-busy schedule (RLKV_T282_SCHEDULE=cpu) is the full session's; the pilot keeps its own"; exit 1; }
  grep -q 'x) WANT_C=1' tools/cotenants/cotenant_schedule.sh 2>/dev/null && [ -f tools/cotenants/cpu_cotenant.py ] && grep -q "^def cpu_effect" tools/analysis/analyze_network_preload.py 2>/dev/null \
    || { say "ABORT: the CPU-busy schedule needs the driver's letter x, the CPU job and the reader's check of it on the tree"; exit 1; }
  APART=$(cores_apart "$CPU_CORES" "$KV_CTL") || { say "ABORT: the CPU job must stay off the cache server's cores: $APART -- set RLKV_T282_CPU_CORES, or pin the cache server (the setup's KV_CORES)"; exit 1; }
  CPU_SELF=$(taskset -c "$CPU_CORES" .venv/bin/python3 tools/cotenants/cpu_cotenant.py --workers 1 --buf-mb 16 --secs 2 2>&1)   # the dynamic run's selftest, on this run's cores
  echo "$CPU_SELF" | grep -q "^CPUJOB START t=[0-9]* workers=1 buf_mb=16" && echo "$CPU_SELF" | grep -qE "^CPUJOB t=[0-9]+ workers=1 gb_s=[1-9]" && echo "$CPU_SELF" | grep -q "^CPUJOB END" \
    || { say "ABORT: the CPU job's selftest did not copy on cores $CPU_CORES: $(echo "$CPU_SELF" | tail -1)"; exit 1; }
  say "the CPU-busy schedule: the dynamic run's CPU job, $CPU_WORKERS workers x $CPU_BUF_MB MB on cores $CPU_CORES (nproc $(nproc)); $APART; its selftest: $(echo "$CPU_SELF" | grep -E '^CPUJOB t=' | tail -1)"
  export RLKV_COTENANT_CPUJOB="$CPUJOB_CMD"                      # the driver's CPU job for its letters c and x (the library starts the driver)
  foreign_ok "the session's first arm" || exit 1
  if [ "$TIER_ROOT" = /mnt/tier ]; then
    cpu_link_check || { alert "the CPU job and the link's traffic did not run together as registered -- no arm is started" CPU_LINK_CHECK; exit 1; }
  else
    say "NOTE: the CPU-and-link check is not run in a test tree (no topology)"
  fi
else
  unset RLKV_COTENANT_CPUJOB                                     # no schedule but the cpu one starts a CPU job
fi

# ---- 12-15, the ssd schedule only: the writer on the tier drive beside the network run (the header; nothing here runs otherwise)
WRITER_CHECK_S=15
dev_written() {   # the bytes the writer's drive has written (its /sys/block stat), empty if unreadable
  python3 -c 'import sys; sys.path.insert(0, "tools/guards"); import kv_drive_guard as G
p = G.device_stat_path(sys.argv[1]); c = G.device_counters(p) if p else None
print((c[1] if sys.argv[2] == "reads" else c[4]) if c else "")' "$WRITER_DIR" "$SSD_JOB" 2>/dev/null   # 12-16: the bytes read when the job reads
}
writer_link_check() {   # no engine: the writer at its level and the middle link's traffic together for WRITER_CHECK_S seconds
  local I P PIDS="" W0 W1 R0 R1 MB WMB="" BAD="" CK=/dev/shm/rlkv_twin_writer_check_$SUFFIX.json WL=logs/writer_link_check_${SUFFIX}.log
  : > "$WL"
  echo "on $FLOWS" > "$TRAFFIC_CMD.$$.tmp" && mv "$TRAFFIC_CMD.$$.tmp" "$TRAFFIC_CMD" || { say "ABORT: the traffic agent's control file could not be written for the writer-and-link check"; return 1; }
  for I in $(seq 1 "$WRITERS"); do
    $RLKV_COTENANT_WRITER --dir "$WRITER_DIR/w$I" --rate-mbps "$WRITER_MBPS" --max-gb "$WRITER_BUDGET_GB" --parent-pid $$ >> "$WL" 2>&1 &
    PIDS="$PIDS $!"
  done
  sleep 8
  W0=$(dev_written); R0=$(cat "/sys/class/net/$MID_IF/statistics/rx_bytes"); touch "$TRAFFIC_CMD"; sleep "$WRITER_CHECK_S"
  W1=$(dev_written); R1=$(cat "/sys/class/net/$MID_IF/statistics/rx_bytes")
  timeout 5 python3 experiments/network_tier/twin_poller.py --api "$TWIN_API" --path "$TWIN_PATH" --out "$CK" --once >/dev/null 2>&1 || BAD="$BAD the twin gave no state for the path within 5 s;"
  rm -f "$CK"
  timeout 5 python3 experiments/network_tier/kv_server_ctl.py ping --host $KV_HOST --port $KV_CTL >/dev/null 2>&1 || BAD="$BAD the cache server did not answer within 5 s;"
  for P in $PIDS; do kill -0 "$P" 2>/dev/null || BAD="$BAD a writer (pid $P) ended before the check did;"; done
  traffic_off; kill -TERM $PIDS 2>/dev/null; for P in $PIDS; do wait "$P" 2>/dev/null; done
  find "${WRITER_DIR:?}" -mindepth 1 -delete 2>/dev/null
  MB=$(( (R1 - R0) / WRITER_CHECK_S / 1000000 ))
  if [ -n "$W0" ] && [ -n "$W1" ]; then WMB=$(( (W1 - W0) / WRITER_CHECK_S / 1000000 )); else BAD="$BAD the drive's counters could not be read;"; fi
  [ "$(grep -c '^DONE [0-9]* 0 0 ' "$WL")" = "$WRITERS" ] || BAD="$BAD not every one of the $WRITERS writer(s) ended without its cap and an error ($(grep '^DONE' "$WL" | tr '\n' ' '));"
  [ -z "$WMB" ] || [ "$WMB" -gt 0 ] || BAD="$BAD the drive wrote nothing;"
  [ -z "$WMB" ] || [ -z "$WRITER_MIN_MBPS" ] || [ "$WMB" -ge "$WRITER_MIN_MBPS" ] || BAD="$BAD the drive wrote $WMB MB/s, under the writer's level $WRITER_MIN_MBPS MB/s;"
  [ "$MB" -ge "$LINK_MIN_MBPS" ] || BAD="$BAD the middle link carried $MB MB/s beside the writer, under $LINK_MIN_MBPS;"
  say "  the writer ($WRITERS x $WRITER_MBPS MB/s on cores $WRITER_CORES) and the link's traffic together for $WRITER_CHECK_S s, no engine: the drive written ${WMB:-?} MB/s, the middle link $MB MB/s${BAD:+ -- FAILED:$BAD}"
  [ -z "$BAD" ]
}
if [ "$SCHED_OPT" = ssd ]; then
  grep -q 'y) WANT_W=1' tools/cotenants/cotenant_schedule.sh 2>/dev/null && grep -q 'RLKV_COTENANT_WRITERS' tools/cotenants/cotenant_schedule.sh 2>/dev/null \
    && grep -q "^def ssd_effect" tools/analysis/analyze_network_preload.py 2>/dev/null && grep -q -- "--watch-only" tools/guards/kv_drive_guard.py 2>/dev/null \
    || { say "ABORT: the drive-busy schedule needs the driver's letter y and its writer level, the reader's check of the writer and the guard's watch-only mode on the tree"; exit 1; }
  GUARD_TH=$(python3 -c 'import sys; sys.path.insert(0, "tools/guards"); import kv_drive_guard as G; print(G.thresholds())' 2>&1) \
    || { say "ABORT: the drive guard's thresholds make no rule: $(echo "$GUARD_TH" | tail -1)"; exit 1; }
  APART=$(cores_apart "$WRITER_CORES" "$KV_CTL" "the writer's cores") || { say "ABORT: the writer must stay off the cache server's cores: $APART -- set RLKV_T282_WRITER_CORES, or pin the cache server (the setup's KV_CORES)"; exit 1; }
  export RLKV_SSD_DIR=$STORE_DIR                                 # the start stamp names the store's drive; the cool-down reads its temperature
  export RLKV_COTENANT_WRITER="taskset -c $WRITER_CORES .venv/bin/python3 tools/cotenants/cotenant_probe.py writer --footprint-gb $WRITER_GB"
  if [ "$SSD_JOB" = reads ]; then                                # 12-16: the job reads; its data set is outside the store and every cleared folder
    export RLKV_COTENANT_SSD_JOB=reads RLKV_COTENANT_READ_THREADS=$READ_THREADS RLKV_COTENANT_WRITER="taskset -c $WRITER_CORES .venv/bin/python3 tools/cotenants/read_cotenant.py --threads $READ_THREADS"
    RD=$(.venv/bin/python3 tools/cotenants/read_cotenant.py --preflight 2>&1 | tail -1)
    case "$RD" in "READJOB OK"*) say "the SSD-busy job READS (below, 'written' counts the bytes it read): $RD";; *) say "ABORT: the reading job's preflight: $RD"; exit 1;; esac
  fi
  export RLKV_COTENANT_WRITERS=$WRITERS RLKV_COTENANT_WRITER_MBPS=$WRITER_MBPS RLKV_COTENANT_WRITER_DIR=$WRITER_DIR RLKV_COTENANT_WRITER_MAX_GB=$WRITER_BUDGET_GB
  export RLKV_T282_WRITERS=$WRITERS                              # the reader's check: the driver's writer level is the session's
  [ -z "$WRITER_MIN_MBPS" ] || export RLKV_T282_WRITER_MIN_MBPS=$WRITER_MIN_MBPS
  say "the drive-busy schedule: $WRITERS writer(s) on $ID_DRIVE, each at $WRITER_MBPS MB/s (max: not paced), at most ${WRITER_GB}G on the drive and ${WRITER_BUDGET_GB}G a start, in $WRITER_DIR on cores $WRITER_CORES; $APART; the drive guard's thresholds $GUARD_TH"
  if [ "$TIER_ROOT" = /mnt/tier ]; then
    writer_link_check || { alert "the writer and the link's traffic did not run together as registered -- no arm is started" WRITER_LINK_CHECK; exit 1; }
  else
    say "NOTE: the writer-and-link check is not run in a test tree (no topology)"
  fi
else
  unset RLKV_COTENANT_SSD_JOB RLKV_COTENANT_READ_THREADS
  unset RLKV_COTENANT_WRITER RLKV_COTENANT_WRITERS RLKV_COTENANT_WRITER_MBPS RLKV_COTENANT_WRITER_DIR RLKV_COTENANT_WRITER_MAX_GB   # no schedule but the ssd one starts a writer
fi
GUARD_OPT=""; [ "$SCHED_OPT" = ssd ] && [ "$DMODE" = pilot ] && GUARD_OPT="--watch-only"   # 12-15: the pilot measures what the guard would do

run_cell() { # ARM KIND NREQ SCHEDULE PHASE_REQS -- the store emptied and checked, the drive guard beside the arm, then stage 3's lm_run
  local ARM=$1 RC SUM
  [ -s "results/prefetch_ceiling/$ARM.json" ] && { say "$ARM already banked -- skipping (resume)"; return 0; }
  if [ "$SCHED_OPT" = cpu ]; then foreign_ok "$ARM" || return 3; fi    # 12-11: the CPU job would slow another user's work
  store_ready "$ARM" || { alert "the store was not ready for $ARM -- the session stops" STORE_NOT_READY; return 3; }
  # 12-10 (T284): the lookup's arms ask the cache server which keys it holds in one exchange -- a server started before it had that
  # query would answer none, and the arm would be its twin under another name: asked here, and the session stops (the user's restart)
  case "$2" in P|Q|R|Y) ctl exists >> "$LOG" 2>&1 || { alert "the cache server does not answer the batched existence query $ARM needs (it was started before the query existed) -- $SETUP_DISK; the session stops" NO_BATCHED_QUERY; return 3; };; esac
  case "$2" in M|X|Z|J) ctl exists >> "$LOG" 2>&1 || { alert "the cache server does not answer the batched existence query $ARM needs (it was started before the query existed) -- $SETUP_DISK; the session stops" NO_BATCHED_QUERY; return 3; };; esac   # T286: m x z j batch their arrival lookup too
  case "$2" in S|W|E|L) ctl exists >> "$LOG" 2>&1 || { alert "the cache server does not answer the batched existence query $ARM needs (it was started before the query existed) -- $SETUP_DISK; the session stops" NO_BATCHED_QUERY; return 3; };; esac   # T288: s w e l batch their arrival lookup and their admission-time lookup
  case "$2" in SO|EO) ctl exists >> "$LOG" 2>&1 || { alert "the cache server does not answer the batched existence query $ARM needs (it was started before the query existed) -- $SETUP_DISK; the session stops" NO_BATCHED_QUERY; return 3; };; esac   # T289: so and eo are s and e
  case "$2" in SB|EB) ctl exists >> "$LOG" 2>&1 || { alert "the cache server does not answer the batched existence query $ARM needs (it was started before the query existed) -- $SETUP_DISK; the session stops" NO_BATCHED_QUERY; return 3; };; esac   # 12-17: sb and eb are s and e too
  case "$2" in H|I) ctl exists >> "$LOG" 2>&1 || { alert "the cache server does not answer the batched existence query $ARM needs (it was started before the query existed) -- $SETUP_DISK; the session stops" NO_BATCHED_QUERY; return 3; };; esac   # T285: h and i batch their arrival lookup too
  rm -f "logs/kv_drive_guard_${ARM}.csv" "logs/kv_drive_guard_${ARM}.abort" "logs/.substrate_void_${ARM}"
  python3 tools/guards/kv_drive_guard.py "$ARM" --dir "$STORE_DIR" --host $KV_HOST --port $KV_CTL --interval $GUARD_IV $GUARD_OPT >> logs/kv_drive_guard.out 2>&1 &
  GD_PID=$!; sleep $((GUARD_IV * 2 + 3))
  # a guard that is not running is a guard that passes: it must be alive and have written a sample before the arm starts
  { kill -0 "$GD_PID" 2>/dev/null && [ "$(wc -l < "logs/kv_drive_guard_${ARM}.csv" 2>/dev/null || echo 0)" -ge 2 ]; } \
    || { stop_guard; alert "the drive guard did not start for $ARM -- the arm is not run, the session stops" GUARD_DOWN; return 3; }
  say "  drive guard pid $GD_PID beside $ARM: the server's STATS and the device's counters every $GUARD_IV s -> logs/kv_drive_guard_${ARM}.csv${GUARD_OPT:+ -- WATCH ONLY (the pilot): it stops nothing}"
  lm_run "$@"; RC=$?
  if ! kill -0 "$GD_PID" 2>/dev/null; then
    GD_PID=""; alert "the drive guard died during $ARM -- the arm ran unwatched for a time; the session stops and the user decides about $ARM" GUARD_DIED; RC=3
  fi
  stop_guard
  SUM=$(python3 tools/guards/kv_drive_guard.py --summary "$ARM" 2>/dev/null); say "  drive guard $ARM: ${SUM:-no summary}"
  if [ -f "logs/kv_drive_guard_${ARM}.abort" ]; then
    say "  $ARM STOPPED BY THE DRIVE GUARD: $(cat "logs/kv_drive_guard_${ARM}.abort") -- VOID by substrate, not banked, not retried; logs/DRIVE_HOLD is set and nothing is restarted"
    rm -f "logs/.effect_fail_${ARM}"; RC=3
  fi
  return $RC
}

if [ "$DMODE" = pilot ]; then
  NREQ=300; PH=100; SCHEDULE="q,t,q"; LIST="${LMP}vu_s16b4|U"
else
  NREQ=2000; PH=200; SCHEDULE="q,t,q,o,q,t,q,o,q,o"; LIST="${LMP}vv_s16b4|V ${LMP}vd_s16b4|D ${LMP}vu_s16b4|U ${LMP}vc_s16b4|C ${LMP}va_s16b4|A"
fi
[ "$SCHED_OPT" = cpu ] && SCHEDULE="q,t,q,c,q,x,q,c,q,x"         # 12-11: quiet, link busy, quiet, CPU busy, quiet, link + CPU, quiet, CPU busy, quiet, link + CPU
if [ "$SCHED_OPT" = ssd ]; then                                  # 12-15: quiet, link busy, quiet, drive busy, quiet, link + drive, ... (the pilot: arm so, q,s,q,y of 200)
  if [ "$DMODE" = pilot ]; then NREQ=800; PH=200; SCHEDULE="q,s,q,y"; LIST="${LMP}vso_s16b4|SO"; else SCHEDULE="q,t,q,s,q,y,q,s,q,y"; fi
fi
# 12-09 (the user, after stage 3's dive: "three rows first"): RLKV_T282_ARMS names the letters of the full list to run, in the list's own
# order (default: all five). The decision-2 rows v and d were level with always preloading in every stage 3 run; they are added back
# (a second start of the same session: banked cells are skipped) if the pilot shows the preload reaching its pinned budget.
T282_ARMS=${RLKV_T282_ARMS:-v d u c a}
# 12-10 (T285): the fit's letters (the library's FIT_KINDS) may be named here too; they are taken out before the five letters are
# checked and added below; a session that names one runs its cells in the order RLKV_T282_ARMS names them
FIT_NAMED=""; FIT_REST=""; for K in $T282_ARMS; do case " $(echo $FIT_KINDS | tr A-Z a-z) " in *" $K "*) FIT_NAMED="$FIT_NAMED $K";; *) FIT_REST="$FIT_REST $K";; esac; done
[ -z "$FIT_NAMED" ] || { T282_ARMS=${FIT_REST# }; [ "$DMODE" != pilot ] || { say "ABORT: the fit's arms ($FIT_NAMED ) are not run in the pilot"; exit 1; }; }
# 12-11 (T286): the letters of the arms whose fetches wait for pinned room (the library's ROOM_KINDS) may be named here too; they are
# taken out before the five letters are checked and added below; a session that names one runs its cells in the order named
ROOM_NAMED=""; ROOM_REST=""; for K in $T282_ARMS; do case " $(echo $ROOM_KINDS | tr A-Z a-z) " in *" $K "*) ROOM_NAMED="$ROOM_NAMED $K";; *) ROOM_REST="$ROOM_REST $K";; esac; done
[ -z "$ROOM_NAMED" ] || { T282_ARMS=${ROOM_REST# }; [ "$DMODE" != pilot ] || { say "ABORT: the arms that wait for pinned room ($ROOM_NAMED ) are not run in the pilot"; exit 1; }; }
# 12-11 (T288): the letters of decision 2 as on the local tier (the library's PORT_KINDS: s w e l) may be named here too; taken out
# before the five letters are checked and added below; a session that names one runs its cells in the order named
PORT_NAMED=""; PORT_REST=""; for K in $T282_ARMS; do case " $(echo $PORT_KINDS | tr A-Z a-z) " in *" $K "*) PORT_NAMED="$PORT_NAMED $K";; *) PORT_REST="$PORT_REST $K";; esac; done
[ -z "$PORT_NAMED" ] || { T282_ARMS=${PORT_REST# }; [ "$DMODE" != pilot ] || { say "ABORT: the arms of decision 2 as on the local tier ($PORT_NAMED ) are not run in the pilot"; exit 1; }; }
# 12-12 (T289): the arms of the twin and the host's own rate (the library's OWN_KINDS: so eo) may be named here too; taken out before the
# five letters are checked and added below; a session that names one runs its cells in the order named (12-17: sb eb, EITHER_KINDS, likewise)
OWN_NAMED=""; OWN_REST=""; for K in $T282_ARMS; do case " $(echo ${OWN_KINDS:-} ${EITHER_KINDS:-} | tr A-Z a-z) " in *" $K "*) OWN_NAMED="$OWN_NAMED $K";; *) OWN_REST="$OWN_REST $K";; esac; done
[ -z "$OWN_NAMED" ] || { T282_ARMS=${OWN_REST# }; [ "$DMODE" != pilot ] || { say "ABORT: the arms of the host's own rate ($OWN_NAMED ) are not run in the pilot"; exit 1; }; }
# 12-17: always recompute (the library's n) may be named here too; taken out before the five letters are checked and added below; a
# session that names it runs its cells in the order named
N_NAMED=""; N_REST=""; for K in $T282_ARMS; do case $K in n) N_NAMED=" n";; *) N_REST="$N_REST $K";; esac; done
[ -z "$N_NAMED" ] || { T282_ARMS=${N_REST# }; [ "$DMODE" != pilot ] || { say "ABORT: always recompute (n) is not run in the pilot"; exit 1; }; }
# 12-10 (T284): the lookup's letters (p q r y) may be named here too; they are taken out before the five letters are checked, added
# below, and the session then runs its cells in the order RLKV_T282_ARMS names them
LK_ARMS=""; BASE_ARMS=""; for K in $T282_ARMS; do case $K in p|q|r|y) LK_ARMS="$LK_ARMS $K";; *) BASE_ARMS="$BASE_ARMS $K";; esac; done
[ -z "$LK_ARMS" ] || T282_ARMS=${BASE_ARMS# }
if [ "$DMODE" != pilot ]; then
  for K in $T282_ARMS; do case $K in v|d|u|c|a) ;; *) say "ABORT: RLKV_T282_ARMS takes the letters v d u c a, not '$K'"; exit 1;; esac; done
  KEPT=""; for C in $LIST; do K=${C%%_s16b4*}; K=${K: -1}; case " $T282_ARMS " in *" $K "*) KEPT="$KEPT $C";; esac; done
  LIST=${KEPT# }; [ -n "$N_NAMED$OWN_NAMED$PORT_NAMED$ROOM_NAMED$FIT_NAMED$LIST$LK_ARMS" ] || { say "ABORT: RLKV_T282_ARMS leaves no arm to run"; exit 1; }
fi
for K in $FIT_NAMED; do LIST="${LIST:+$LIST }${LMP}v${K}_s16b4|$(echo "$K" | tr a-z A-Z)"; done   # T285: the fit's cells
if [ -n "$FIT_NAMED" ]; then                                    # ... and the session in the order its cells were named
  KEPT=""; for K in ${RLKV_T282_ARMS}; do for C in $LIST; do [ "$C" = "${LMP}v${K}_s16b4|$(echo "$K" | tr a-z A-Z)" ] && KEPT="$KEPT $C"; done; done
  for C in $LIST; do case " $KEPT " in *" $C "*) ;; *) KEPT="$KEPT $C";; esac; done
  LIST=${KEPT# }
fi
for K in $ROOM_NAMED; do LIST="${LIST:+$LIST }${LMP}v${K}_s16b4|$(echo "$K" | tr a-z A-Z)"; done   # T286: the cells that wait for pinned room
for K in $PORT_NAMED; do LIST="${LIST:+$LIST }${LMP}v${K}_s16b4|$(echo "$K" | tr a-z A-Z)"; done   # T288: the cells of decision 2 as on the local tier
for K in $OWN_NAMED; do LIST="${LIST:+$LIST }${LMP}v${K}_s16b4|$(echo "$K" | tr a-z A-Z)"; done    # T289: the cells of the twin and the host's own rate
[ -z "$N_NAMED" ] || LIST="${LIST:+$LIST }${LMP}vn_s16b4|N"                                         # 12-17: always recompute
[ "$DMODE" = pilot ] && [ -n "$LK_ARMS" ] && { case " $T282_ARMS " in *" u "*) ;; *) LIST="";; esac; }   # a pilot that names the lookup's letters runs u only if it names u
# 12-10 (T284, the lookup in one round trip; docs/notes/network_lookup_one_round_trip_2026-12-10.md): RLKV_T282_LOOKUP_ARMS adds
# stage 3's lookup arms (letters of "p q r y": p = u, q = c, r = p, y = v, each with the lookup's switches -- the library's arm_env) after
# the cells kept above, in the pilot too; RLKV_T282_ARM_ORDER then names every cell of the session in the order to run them (a pair
# side by side: "u p c q"). Both unset: the list above, unchanged.
for K in $LK_ARMS ${RLKV_T282_LOOKUP_ARMS:-}; do
  case $K in p|q|r|y) C="${LMP}v${K}_s16b4|$(echo "$K" | tr a-z A-Z)"; case " $LIST " in *" $C "*) ;; *) LIST="${LIST:+$LIST }$C";; esac;; *) say "ABORT: RLKV_T282_LOOKUP_ARMS takes the letters p q r y, not '$K'"; exit 1;; esac
done
ARM_ORDER=${RLKV_T282_ARM_ORDER:-}; [ -n "$ARM_ORDER" ] || [ -z "$LK_ARMS" ] || ARM_ORDER=$RLKV_T282_ARMS
[ -n "$ARM_ORDER" ] || [ -z "$ROOM_NAMED" ] || ARM_ORDER=$RLKV_T282_ARMS                                # T286: ... and so does a session that names one of these
[ -n "$ARM_ORDER" ] || [ -z "$PORT_NAMED" ] || ARM_ORDER=$RLKV_T282_ARMS                                # T288: ... or one of these
[ -n "$ARM_ORDER" ] || [ -z "$OWN_NAMED" ] || ARM_ORDER=$RLKV_T282_ARMS                                 # T289: ... or one of these
[ -n "$ARM_ORDER" ] || [ -z "$N_NAMED" ] || ARM_ORDER=$RLKV_T282_ARMS                                   # 12-17: ... or always recompute
if [ -n "$ARM_ORDER" ]; then
  KEPT=""
  for K in $ARM_ORDER; do
    HIT=""; for C in $LIST; do [ "$C" = "${LMP}v${K}_s16b4|$(echo "$K" | tr a-z A-Z)" ] && HIT=$C; done
    [ -n "$HIT" ] || { say "ABORT: RLKV_T282_ARM_ORDER names '$K', which is not a cell of this session ($(echo $LIST | tr ' ' '\n' | cut -d'|' -f2 | tr 'A-Z\n' 'a-z '))"; exit 1; }
    case " $KEPT " in *" $HIT "*) ;; *) KEPT="$KEPT $HIT";; esac
  done
  [ "$(echo $KEPT | wc -w)" = "$(echo $LIST | wc -w)" ] || { say "ABORT: RLKV_T282_ARM_ORDER must name every cell of this session once ($(echo $LIST | tr ' ' '\n' | cut -d'|' -f2 | tr 'A-Z\n' 'a-z ')), not '$ARM_ORDER'"; exit 1; }
  LIST=${KEPT# }
fi
[ "$ORDER" = reverse ] && LIST=$(echo $LIST | tr ' ' '\n' | tac | tr '\n' ' ')
say "T282 the network tier with the remote cache on a drive, mode $DMODE, session $SUFFIX ($ORDER): $(echo $LIST | tr ' ' '\n' | cut -d'|' -f1 | tr '\n' ' ')| $NREQ requests, schedule $SCHEDULE of $PH, workload $WL, quiet path rate $QUIET_MBPS MB/s, $FLOWS flows, on/off $ONOFF s; the store: disk $STORE_DIR, cap ${CAP_GB}G"
ARMS=""; STOPPED=0
for C in $LIST; do
  IFS='|' read -r ARM KIND <<< "$C"
  [ -f logs/T282_HOLD ] && { say "logs/T282_HOLD is set -- $ARM and the cells after it are not started"; STOPPED=1; break; }
  [ -f logs/ARM_ALERT ] && { say "logs/ARM_ALERT is set -- $ARM and the cells after it are not started: $(head -c 160 logs/ARM_ALERT)"; STOPPED=1; break; }
  [ -f logs/DRIVE_HOLD ] && { say "logs/DRIVE_HOLD is set (a drive guard stopped an arm) -- $ARM and the cells after it are not started; the user decides"; STOPPED=1; break; }
  say "cell $ARM: kind $KIND"
  run_cell "$ARM" "$KIND" "$NREQ" "$SCHEDULE" "$PH"; RC=$?; ARMS="$ARMS $ARM"
  [ "$RC" = 3 ] && { say "the session stops after $ARM (the store, the guard or the drive: see the lines above)"; STOPPED=1; break; }
done
say "analysis"
if [ "$DMODE" = pilot ] && [ "$SCHED_OPT" = ssd ]; then          # 12-15: the drive-busy pilot's three conditions
  .venv/bin/python3 tools/analysis/analyze_network_preload.py --drive-busy-pilot "$LMP" >> "$LOG" 2>&1 || say "pilot summary PENDING -- tools/analysis/analyze_network_preload.py --drive-busy-pilot"
elif [ "$DMODE" = pilot ]; then
  .venv/bin/python3 tools/analysis/analyze_network_preload.py --drive-pilot "$LMP" >> "$LOG" 2>&1 || say "pilot summary PENDING -- tools/analysis/analyze_network_preload.py"
else
  .venv/bin/python3 tools/analysis/analyze_network_preload.py --drive-session "$LMP" >> "$LOG" 2>&1 || say "analysis PENDING -- tools/analysis/analyze_network_preload.py"
  if [ -z "$PORT_NAMED" ] && [ -n "$OWN_NAMED" ]; then           # T289: the own rate's arms without their controls (with them: the line below)
    .venv/bin/python3 tools/analysis/analyze_network_preload.py --port-session "$LMP" >> "$LOG" 2>&1 || say "analysis PENDING -- tools/analysis/analyze_network_preload.py --port-session"
  fi
  if [ -n "$PORT_NAMED" ]; then                                  # T288: decision 2 as improved against always preload, by phase type
    .venv/bin/python3 tools/analysis/analyze_network_preload.py --port-session "$LMP" >> "$LOG" 2>&1 || say "analysis PENDING -- tools/analysis/analyze_network_preload.py --port-session"
  fi
  if [ "$SCHED_OPT" = cpu ]; then                                # 12-11: this schedule's pairs (h - p, i - q) by its phase types
    .venv/bin/python3 tools/analysis/analyze_network_preload.py --fit-session "$LMP" >> "$LOG" 2>&1 || say "analysis PENDING -- tools/analysis/analyze_network_preload.py --fit-session"
  fi
  if [ "$SCHED_OPT" = ssd ]; then                                # 12-15: the writer, the guard, the twin and the own rate per arm and phase type
    .venv/bin/python3 tools/analysis/analyze_network_preload.py --drive-busy-session "$LMP" >> "$LOG" 2>&1 || say "analysis PENDING -- tools/analysis/analyze_network_preload.py --drive-busy-session"
  fi
fi
echo "=== T282 COMPLETE $DMODE $SUFFIX ($ARMS)$([ "$STOPPED" = 1 ] && echo ' STOPPED EARLY') ===" >> "$LOG"
[ "$STOPPED" = 0 ]
