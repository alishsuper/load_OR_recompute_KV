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
# PILOT (RLKV_T282_MODE=pilot): arm u only, 300 requests, phases q,t,q of 100 -- the drive and the hit share before the session.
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
TIER_ROOT=${RLKV_T282_TIER_ROOT:-/mnt/tier}
case "$TIER_ROOT" in /mnt/tier|/tmp/?*) ;; *) echo "RLKV_T282_TIER_ROOT is for the tests: /mnt/tier or a directory under /tmp, not '$TIER_ROOT'"; exit 2;; esac
STORE_DIR=${RLKV_T282_STORE_DIR:-$TIER_ROOT/kv_cache_store}; CAP_GB=${RLKV_T282_CAP_GB:-400}; CLEAR_WAIT_S=${RLKV_T282_CLEAR_WAIT_S:-900}
MARGIN_GB=20; GUARD_IV=5
case "$CAP_GB" in *[!0-9]*|""|0) echo "RLKV_T282_CAP_GB must be a positive whole number, not '$CAP_GB'"; exit 2;; esac
case "$CLEAR_WAIT_S" in *[!0-9]*|""|0) echo "RLKV_T282_CLEAR_WAIT_S must be a positive whole number, not '$CLEAR_WAIT_S'"; exit 2;; esac
case "$STORE_DIR" in "$TIER_ROOT"/?*) ;; *) echo "RLKV_T282_STORE_DIR must be a directory under $TIER_ROOT/, not '$STORE_DIR'"; exit 2;; esac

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
NEED=$((CAP_GB + MARGIN_GB))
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
  [ "${FREE:-0}" -ge "$NEED" ] || { say "ABORT $1: only ${FREE}G free on the store's drive after CLEAR, need >= ${NEED}G (the cap ${CAP_GB}G + ${MARGIN_GB}G)"; return 1; }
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
store_ready "the session's start" || { alert "the store was not ready at the session's start" STORE_NOT_READY; exit 1; }

run_cell() { # ARM KIND NREQ SCHEDULE PHASE_REQS -- the store emptied and checked, the drive guard beside the arm, then stage 3's lm_run
  local ARM=$1 RC SUM
  [ -s "results/prefetch_ceiling/$ARM.json" ] && { say "$ARM already banked -- skipping (resume)"; return 0; }
  store_ready "$ARM" || { alert "the store was not ready for $ARM -- the session stops" STORE_NOT_READY; return 3; }
  # 12-10 (T284): the lookup's arms ask the cache server which keys it holds in one exchange -- a server started before it had that
  # query would answer none, and the arm would be its twin under another name: asked here, and the session stops (the user's restart)
  case "$2" in P|Q|R|Y) ctl exists >> "$LOG" 2>&1 || { alert "the cache server does not answer the batched existence query $ARM needs (it was started before the query existed) -- $SETUP_DISK; the session stops" NO_BATCHED_QUERY; return 3; };; esac
  case "$2" in H|I) ctl exists >> "$LOG" 2>&1 || { alert "the cache server does not answer the batched existence query $ARM needs (it was started before the query existed) -- $SETUP_DISK; the session stops" NO_BATCHED_QUERY; return 3; };; esac   # T285: h and i batch their arrival lookup too
  rm -f "logs/kv_drive_guard_${ARM}.csv" "logs/kv_drive_guard_${ARM}.abort" "logs/.substrate_void_${ARM}"
  python3 tools/guards/kv_drive_guard.py "$ARM" --dir "$STORE_DIR" --host $KV_HOST --port $KV_CTL --interval $GUARD_IV >> logs/kv_drive_guard.out 2>&1 &
  GD_PID=$!; sleep $((GUARD_IV * 2 + 3))
  # a guard that is not running is a guard that passes: it must be alive and have written a sample before the arm starts
  { kill -0 "$GD_PID" 2>/dev/null && [ "$(wc -l < "logs/kv_drive_guard_${ARM}.csv" 2>/dev/null || echo 0)" -ge 2 ]; } \
    || { stop_guard; alert "the drive guard did not start for $ARM -- the arm is not run, the session stops" GUARD_DOWN; return 3; }
  say "  drive guard pid $GD_PID beside $ARM: the server's STATS and the device's counters every $GUARD_IV s -> logs/kv_drive_guard_${ARM}.csv"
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
# 12-09 (the user, after stage 3's dive: "three rows first"): RLKV_T282_ARMS names the letters of the full list to run, in the list's own
# order (default: all five). The decision-2 rows v and d were level with always preloading in every stage 3 run; they are added back
# (a second start of the same session: banked cells are skipped) if the pilot shows the preload reaching its pinned budget.
T282_ARMS=${RLKV_T282_ARMS:-v d u c a}
# 12-10 (T285): the fit's letters (the library's FIT_KINDS) may be named here too; they are taken out before the five letters are
# checked and added below; a session that names one runs its cells in the order RLKV_T282_ARMS names them
FIT_NAMED=""; FIT_REST=""; for K in $T282_ARMS; do case " $(echo $FIT_KINDS | tr A-Z a-z) " in *" $K "*) FIT_NAMED="$FIT_NAMED $K";; *) FIT_REST="$FIT_REST $K";; esac; done
[ -z "$FIT_NAMED" ] || { T282_ARMS=${FIT_REST# }; [ "$DMODE" != pilot ] || { say "ABORT: the fit's arms ($FIT_NAMED ) are not run in the pilot"; exit 1; }; }
# 12-10 (T284): the lookup's letters (p q r y) may be named here too; they are taken out before the five letters are checked, added
# below, and the session then runs its cells in the order RLKV_T282_ARMS names them
LK_ARMS=""; BASE_ARMS=""; for K in $T282_ARMS; do case $K in p|q|r|y) LK_ARMS="$LK_ARMS $K";; *) BASE_ARMS="$BASE_ARMS $K";; esac; done
[ -z "$LK_ARMS" ] || T282_ARMS=${BASE_ARMS# }
if [ "$DMODE" != pilot ]; then
  for K in $T282_ARMS; do case $K in v|d|u|c|a) ;; *) say "ABORT: RLKV_T282_ARMS takes the letters v d u c a, not '$K'"; exit 1;; esac; done
  KEPT=""; for C in $LIST; do K=${C%%_s16b4*}; K=${K: -1}; case " $T282_ARMS " in *" $K "*) KEPT="$KEPT $C";; esac; done
  LIST=${KEPT# }; [ -n "$FIT_NAMED$LIST$LK_ARMS" ] || { say "ABORT: RLKV_T282_ARMS leaves no arm to run"; exit 1; }
fi
for K in $FIT_NAMED; do LIST="${LIST:+$LIST }${LMP}v${K}_s16b4|$(echo "$K" | tr a-z A-Z)"; done   # T285: the fit's cells
if [ -n "$FIT_NAMED" ]; then                                    # ... and the session in the order its cells were named
  KEPT=""; for K in ${RLKV_T282_ARMS}; do for C in $LIST; do [ "$C" = "${LMP}v${K}_s16b4|$(echo "$K" | tr a-z A-Z)" ] && KEPT="$KEPT $C"; done; done
  for C in $LIST; do case " $KEPT " in *" $C "*) ;; *) KEPT="$KEPT $C";; esac; done
  LIST=${KEPT# }
fi
[ "$DMODE" = pilot ] && [ -n "$LK_ARMS" ] && { case " $T282_ARMS " in *" u "*) ;; *) LIST="";; esac; }   # a pilot that names the lookup's letters runs u only if it names u
# 12-10 (T284, the lookup in one round trip; docs/notes/network_lookup_one_round_trip_2026-12-10.md): RLKV_T282_LOOKUP_ARMS adds
# stage 3's lookup arms (letters of "p q r y": p = u, q = c, r = p, y = v, each with the lookup's switches -- the library's arm_env) after
# the cells kept above, in the pilot too; RLKV_T282_ARM_ORDER then names every cell of the session in the order to run them (a pair
# side by side: "u p c q"). Both unset: the list above, unchanged.
for K in $LK_ARMS ${RLKV_T282_LOOKUP_ARMS:-}; do
  case $K in p|q|r|y) C="${LMP}v${K}_s16b4|$(echo "$K" | tr a-z A-Z)"; case " $LIST " in *" $C "*) ;; *) LIST="${LIST:+$LIST }$C";; esac;; *) say "ABORT: RLKV_T282_LOOKUP_ARMS takes the letters p q r y, not '$K'"; exit 1;; esac
done
ARM_ORDER=${RLKV_T282_ARM_ORDER:-}; [ -n "$ARM_ORDER" ] || [ -z "$LK_ARMS" ] || ARM_ORDER=$RLKV_T282_ARMS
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
if [ "$DMODE" = pilot ]; then
  .venv/bin/python3 tools/analysis/analyze_network_preload.py --drive-pilot "$LMP" >> "$LOG" 2>&1 || say "pilot summary PENDING -- tools/analysis/analyze_network_preload.py"
else
  .venv/bin/python3 tools/analysis/analyze_network_preload.py --drive-session "$LMP" >> "$LOG" 2>&1 || say "analysis PENDING -- tools/analysis/analyze_network_preload.py"
fi
echo "=== T282 COMPLETE $DMODE $SUFFIX ($ARMS)$([ "$STOPPED" = 1 ] && echo ' STOPPED EARLY') ===" >> "$LOG"
[ "$STOPPED" = 0 ]
