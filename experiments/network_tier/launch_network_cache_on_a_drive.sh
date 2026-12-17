#!/bin/bash
# T282 LAUNCHER -- the network tier with the remote cache on a drive (experiments/network_tier/run_network_cache_on_a_drive.sh).
# HELD: logs/T282_HOLD unless logs/T282_GO (the user's word). Before anything, the user's steps: the three-switch topology is up
# (sudo bash experiments/network_tier/setup_twin_topology.sh, as for stage 3) AND the cache server runs its DISK store:
#     mkdir -p /mnt/tier/kv_cache_store
#     sudo bash experiments/network_tier/setup_twin_topology.sh cache-server disk /mnt/tier/kv_cache_store 400
# The launcher refuses otherwise (the server's STATS must say: disk, that directory, 400 GB, reads past the page cache).
#   RLKV_T282_MODE=pilot  session lm_typ1: arm u only, 300 requests, phases q,t,q of 100 (the drive and the hit share first)
#   RLKV_T282_MODE=full   session lm_ty1 (forward): arms v d u c a, 2,000 requests, q,t,q,o,q,t,q,o,q,o -- only once the
#                         registration docs/notes/network_cache_on_a_drive_2026-12-09.md reads BINDING
# This experiment WRITES TO THE TIER DRIVE through the cache server: logs/DRIVE_HOLD stops it (here and before every arm), the
# launch gate's room and drive checks apply (tools/guards/chain_gate.sh), and logs/ARM_ALERT stops it. The store is emptied
# 12-10 (T285): RLKV_T282_ARMS may name the fit's arms (f g h i: decision 2 fetches what fits) beside the five; then the registration
# docs/notes/network_decision2_fetches_what_fits_2026-12-10.md must read BINDING too, and the fit must be on the tree.
# 12-11 (CPU-busy phases): RLKV_T282_SCHEDULE=cpu gives the runner's ten phases with the CPU-busy ones (q,t,q,c,q,x,q,c,q,x); then the
# registration docs/notes/network_cpu_busy_phases_2026-12-11.md must read BINDING, the co-tenant driver must know the letter x and
# the reader the CPU job's check, and every cell RLKV_T282_ARMS names must be unused. RLKV_T282_CPU_CORES as the runner's.
# 12-11 (T286): RLKV_T282_ARMS may name the arms whose remote fetches wait for pinned room (m x; z j also need the fit's registration);
# then docs/notes/network_preload_waits_for_room_2026-12-11.md must read BINDING, and the wait must be on the tree.
# 12-11 (T288): RLKV_T282_ARMS may name the arms of decision 2 as on the local tier (s w e l); then
# docs/notes/network_decision2_as_on_the_local_tier_2026-12-11.md must read BINDING and the three switches must be on the tree.
# 12-12 (T289): RLKV_T282_ARMS may name the arms of the twin and the host's own rate (so eo); then
# docs/notes/network_twin_and_own_rate_2026-12-12.md must read BINDING and the switch must be on the tree.
# 12-15 (the cache server's drive busy): RLKV_T282_SCHEDULE=ssd gives the runner's ten phases with the drive-busy ones
# (q,t,q,s,q,y,q,s,q,y; arms RLKV_T282_ARMS, default "s so e eo"); the full session only once docs/notes/network_busy_cache_drive_2026-12-15.md
# reads BINDING, its pilot (arm so, q,s,q,y; session "tspp1 forward" by default) before. Either needs RLKV_T282_WRITERS and
# RLKV_T282_TIER_DRIVE (the runner's), the driver's letter y, the reader's check of the writer, the guard's watch-only mode, T289's
# switch and its binding registration, and every cell it names unused. The store is emptied
# (CLEAR) before the gate reads the drive's room. RLKV_T282_SESSIONS="suffix order|..." (default "ty1 forward"; the pilot:
# "typ1 forward"); RLKV_T282_STORE_DIR / RLKV_T282_CAP_GB as the runner's (registered: /mnt/tier/kv_cache_store, 400).
MAIN=$(cd "$(dirname "$0")/../.." && pwd)   # the launcher sits in experiments/<what>/
LOG=$MAIN/logs/t282_launch.log
RUNNER=experiments/network_tier/run_network_cache_on_a_drive.sh
LIB=experiments/network_tier/run_network_preload.sh
NOTE=docs/notes/network_cache_on_a_drive_2026-12-09.md
MODE=${RLKV_T282_MODE:-full}
STORE_DIR=${RLKV_T282_STORE_DIR:-/mnt/tier/kv_cache_store}; CAP_GB=${RLKV_T282_CAP_GB:-400}; CLEAR_WAIT_S=${RLKV_T282_CLEAR_WAIT_S:-900}
say() { echo "$(date '+%m-%d %H:%M:%S') [t282] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T282 NOT RUN: $1 ===" >> "$LOG"; echo "T282_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
case "$MODE" in pilot) DEF="typ1 forward";; full) DEF="ty1 forward";; *) echo "RLKV_T282_MODE must be pilot or full"; exit 2;; esac
[ "${RLKV_T282_SCHEDULE:-link}" = ssd ] && [ "$MODE" = pilot ] && DEF="tspp1 forward"            # 12-15: the drive-busy pilot's own cell name
case "$CAP_GB" in *[!0-9]*|""|0) echo "RLKV_T282_CAP_GB must be a positive whole number, not '$CAP_GB'"; exit 2;; esac
SESSIONS_STR=${RLKV_T282_SESSIONS:-$DEF}
[ -f logs/T282_GO ] || touch logs/T282_HOLD
say "armed (mode $MODE); logs/T282_HOLD if present; sessions $SESSIONS_STR; the store: disk $STORE_DIR, cap ${CAP_GB}G"
HELD=0
while [ -f logs/T282_HOLD ]; do
  [ -f logs/T282_GO ] && { rm -f logs/T282_HOLD; say "logs/T282_GO present: the hold is released (the user's word)"; HELD=1; break; }
  [ "$HELD" = 0 ] && say "logs/T282_HOLD present -- waiting; logs/T282_GO (the user's word) lets it proceed"
  HELD=1; sleep 60
done
[ -f logs/T282_GO ] || stop "logs/T282_GO is absent -- the hold was removed without the user's word"
# the user's sudo setup: the topology, the cache, NDTwin, the traffic agent
SETUP="the user runs: sudo bash experiments/network_tier/setup_twin_topology.sh"
SETUP_DISK="the user runs: mkdir -p $STORE_DIR && sudo bash experiments/network_tier/setup_twin_topology.sh cache-server disk $STORE_DIR $CAP_GB"
ip link show ndgpu0 >/dev/null 2>&1 || stop "ndgpu0 does not exist -- $SETUP"
ip link show snds2-eth2 >/dev/null 2>&1 || stop "snds2-eth2 (the middle link's port) does not exist -- $SETUP"
ctl() { python3 experiments/network_tier/kv_server_ctl.py "$@" --host 10.78.0.2 --port 65433; }
STATS=$(ctl stats 2>/dev/null) || stop "the KV server at 10.78.0.2:65433 does not answer -- $SETUP"
python3 experiments/network_tier/twin_poller.py --path 3-2,2-1 --out /dev/shm/rlkv_twin_launch_check.json --once >/dev/null 2>&1 \
  || { rm -f /dev/shm/rlkv_twin_launch_check.json; stop "NDTwin's API at 127.0.0.1:8000 gives no state for the path 3-2,2-1 -- $SETUP"; }
rm -f /dev/shm/rlkv_twin_launch_check.json
[ -s /dev/shm/rlkv_twin_traffic.status ] && [ -w /dev/shm/rlkv_twin_traffic.cmd ] || stop "the traffic agent's status or control file is missing -- $SETUP"
# the store: on the drive, the registered directory and cap, reads past the page cache (O_DIRECT, or the fallback with its note)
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
case "$STORE_DIR" in /mnt/tier/?*) ;; *) stop "RLKV_T282_STORE_DIR must be a directory under /mnt/tier/, not '$STORE_DIR'";; esac
[ "$(tools/drive/tier_ident.sh "$STORE_DIR" 2>/dev/null | sed -n 's/^TIER_DRIVE=//p')" = t500 ] || stop "/mnt/tier is not the T500 (identity is by serial)"   # 12-16
ST=$(echo "$STATS" | store_state) || stop "the cache server's store is not the registered one: ${ST:-unreadable STATS} -- $SETUP_DISK"
say "the cache server's store: disk $STORE_DIR, cap ${CAP_GB}G, $ST"
case "$ST" in *fadvise*) say "NOTE: $ST";; esac
if [ "$MODE" = full ]; then
  # the registered session runs only on a BINDING registration (the pilot's findings written into it first)
  head -5 "$NOTE" 2>/dev/null | grep -q "Status: BINDING" || stop "$NOTE does not read 'Status: BINDING' -- the pilot comes first, then the registration is made binding"
fi
# a quiet box: no engine, no experiment runner, no other launcher, for two minutes
Q=0; while [ $Q -lt 12 ]; do
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash (scripts/t[0-9][0-9a-z_]*|experiments/[a-z0-9_]+/run_[a-z0-9_]+)\.sh' >/dev/null 2>&1 \
     || pgrep -af 'bash experiments/[a-z0-9_]+/launch_[a-z0-9_]+\.s[h]' | grep -v 'launch_network_cache_on_a_drive' | grep -q .; then Q=0; else Q=$((Q+1)); fi   # its own subshells share its command line
  sleep 10
done
say "quiet: no engine, no runner and no other launcher for two minutes"
[ -f logs/ARM_ALERT ] && stop "logs/ARM_ALERT present: $(head -c 160 logs/ARM_ALERT)"
# this experiment writes to the tier drive: a drive hold stops it, as it stops every SSD-writer run
[ -f logs/DRIVE_HOLD ] && stop "logs/DRIVE_HOLD present (a drive guard stopped an arm, or a probe failed) -- the user decides: $(head -c 160 logs/DRIVE_HOLD)"
[ "$(git rev-parse --abbrev-ref HEAD)" = "main" ] || stop "main is not checked out here"
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"
# the runner sources stage 3's runner up to its arm list and replaces its log-and-lock line: both lines must be where it cuts (the runner's own check)
ARMS_AT=$(sed -n "s/^ARMS_AT='\(.*\)'$/\1/p" "$RUNNER"); NAMES_AT=$(sed -n "s/^NAMES_AT='\(.*\)'$/\1/p" "$RUNNER")
[ -n "$ARMS_AT" ] && [ -n "$NAMES_AT" ] || stop "$RUNNER does not name the two lines it cuts $LIB at"
awk -v arms="$ARMS_AT" -v names="$NAMES_AT" '$0 == names { n++ } $0 == arms && !at { at = NR } at && NR == at + 1 { list = ($0 ~ /^  NREQ=/) } END { exit !(n == 1 && at && list) }' "$LIB" 2>/dev/null \
  || stop "$LIB does not have the two lines the runner cuts it at (its log and lock, exactly once; its arm list's first line followed by NREQ=)"
grep -q "PREFETCH NET ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the preload from the remote tier (RLKV_PREFETCH_NET, T281) is not on the tree"
grep -q "PREFETCH NET TWIN GATE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the twin gate (RLKV_PREFETCH_NET_TWIN_GATE, T281) is not on the tree"
grep -q "PREFETCH NET SELF GATE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the gate without the twin (RLKV_PREFETCH_NET_SELF_GATE, T281 arm d) is not on the tree"
grep -q "SCHED NET SELF FLAG ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the self flag (RLKV_SCHED_NET_SELF_FLAG, T281) is not on the tree"
grep -q '"store": "disk"\|store="disk"' experiments/network_tier/kv_disk_store.py 2>/dev/null || stop "the cache server's disk store (experiments/network_tier/kv_disk_store.py) is not on the tree"
[ -f tools/guards/kv_drive_guard.py ] || stop "the drive guard tools/guards/kv_drive_guard.py is not on the tree"
grep -q -- "--drive-session" tools/analysis/analyze_network_preload.py 2>/dev/null || stop "the reader has no --drive-session (tools/analysis/analyze_network_preload.py)"
[ -f "$NOTE" ] || stop "the registration $NOTE is not on the tree"
[ -d "$HOME/.cache/huggingface/hub/models--unsloth--Llama-3.1-8B-Instruct/snapshots" ] || stop "Llama-3.1-8B is not in the Hugging Face cache"
CPU_NOTE=docs/notes/network_cpu_busy_phases_2026-12-11.md
SSD_NOTE=docs/notes/network_busy_cache_drive_2026-12-15.md         # 12-15
case "${RLKV_T282_SCHEDULE:-link}" in                             # 12-11: the schedule with CPU-busy phases only on its own binding registration
  link) ;;
  cpu) [ "$MODE" = full ] || stop "RLKV_T282_SCHEDULE=cpu is the full session's schedule, not the pilot's"
    grep -q 'x) WANT_C=1' tools/cotenants/cotenant_schedule.sh 2>/dev/null || stop "the co-tenant driver has no link-and-CPU phase (letter x)"
    [ -f tools/cotenants/cpu_cotenant.py ] || stop "the CPU job tools/cotenants/cpu_cotenant.py is not on the tree"
    grep -q "^def cpu_effect" tools/analysis/analyze_network_preload.py 2>/dev/null || stop "the reader has no check of the CPU job (tools/analysis/analyze_network_preload.py)"
    grep -q 'SCHED_OPT=${RLKV_T282_SCHEDULE:-link}' "$RUNNER" 2>/dev/null || stop "$RUNNER has no CPU-busy schedule"
    head -5 "$CPU_NOTE" 2>/dev/null | grep -q "Status: BINDING" || stop "$CPU_NOTE does not read 'Status: BINDING' -- RLKV_T282_SCHEDULE=cpu";;
  ssd)                                                             # 12-15: the drive-busy schedule; its full session only on its own binding registration
    [ -f "$SSD_NOTE" ] || stop "the registration $SSD_NOTE is not on the tree"
    [ "$MODE" = pilot ] || head -5 "$SSD_NOTE" 2>/dev/null | grep -q "Status: BINDING" || stop "$SSD_NOTE does not read 'Status: BINDING' -- RLKV_T282_SCHEDULE=ssd (the pilot first, then the registration is made binding)"
    [ -n "${RLKV_T282_WRITERS:-}" ] || stop "RLKV_T282_SCHEDULE=ssd needs RLKV_T282_WRITERS (the writer level the drive's calibration gives)"
    [ -n "${RLKV_T282_TIER_DRIVE:-}" ] || stop "RLKV_T282_SCHEDULE=ssd needs RLKV_T282_TIER_DRIVE (the tier drive's registered name or serial)"
    grep -q 'y) WANT_W=1' tools/cotenants/cotenant_schedule.sh 2>/dev/null || stop "the co-tenant driver has no link-and-drive phase (letter y)"
    grep -q 'RLKV_COTENANT_WRITERS' tools/cotenants/cotenant_schedule.sh 2>/dev/null || stop "the co-tenant driver takes no writer level (RLKV_COTENANT_WRITERS)"
    grep -q "^def ssd_effect" tools/analysis/analyze_network_preload.py 2>/dev/null || stop "the reader has no check of the writer (tools/analysis/analyze_network_preload.py)"
    grep -q -- "--drive-busy-pilot" tools/analysis/analyze_network_preload.py 2>/dev/null || stop "the reader has no --drive-busy-pilot (tools/analysis/analyze_network_preload.py)"
    grep -q -- "--watch-only" tools/guards/kv_drive_guard.py 2>/dev/null || stop "the drive guard has no watch-only mode (tools/guards/kv_drive_guard.py)"
    grep -q 'link|cpu|ssd) ;;' "$RUNNER" 2>/dev/null || stop "$RUNNER has no drive-busy schedule"
    grep -q "SCHED NET TWIN AND OWN RATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the twin's view and the host's own rate (RLKV_SCHED_NET_TWIN_OWN, T289) is not on the tree"
    grep -q '^OWN_KINDS="SO EO"$' "$LIB" 2>/dev/null || stop "$LIB does not know the arms so and eo (T289)"
    head -5 docs/notes/network_twin_and_own_rate_2026-12-12.md 2>/dev/null | grep -q "Status: BINDING" || stop "docs/notes/network_twin_and_own_rate_2026-12-12.md does not read 'Status: BINDING' -- the drive-busy schedule runs its arms"
    if [ "$MODE" = pilot ]; then
      [ -z "${RLKV_T282_ARMS:-}${RLKV_T282_LOOKUP_ARMS:-}${RLKV_T282_ARM_ORDER:-}" ] || stop "the drive-busy pilot runs arm so alone: RLKV_T282_ARMS, RLKV_T282_LOOKUP_ARMS and RLKV_T282_ARM_ORDER are refused in it"
    else
      export RLKV_T282_ARMS=${RLKV_T282_ARMS:-s so e eo}           # the runner's default for this schedule, so the checks below read the same cells
    fi;;
  *) stop "RLKV_T282_SCHEDULE must be link, cpu or ssd, not '${RLKV_T282_SCHEDULE}'";;
esac
FIT_NOTE=docs/notes/network_decision2_fetches_what_fits_2026-12-10.md
case " ${RLKV_T282_ARMS:-} " in *" f "*|*" g "*|*" h "*|*" i "*)      # T285: the fit's arms only on their own binding registration
  grep -q "GATE ACTIVE mode=fit" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the gate's fit mode (RLKV_PREFETCH_NET_TWIN_GATE=fit, T285) is not on the tree"
  [ -f lmcache_hook/rlkv_net_fit.py ] || stop "lmcache_hook/rlkv_net_fit.py (T285) is not on the tree"
  grep -q -- "--fit-session" tools/analysis/analyze_network_preload.py 2>/dev/null || stop "the reader has no --fit-session (tools/analysis/analyze_network_preload.py)"
  head -5 "$FIT_NOTE" 2>/dev/null | grep -q "Status: BINDING" || stop "$FIT_NOTE does not read 'Status: BINDING' -- RLKV_T282_ARMS names an arm of the fit (f g h i)";;
esac
ROOM_NOTE=docs/notes/network_preload_waits_for_room_2026-12-11.md
case " ${RLKV_T282_ARMS:-} " in *" m "*|*" x "*|*" z "*|*" j "*)      # T286: the arms that wait for pinned room only on their own binding registration
  grep -q "PREFETCH NET ROOM WAIT ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the wait for pinned room (RLKV_PREFETCH_NET_ROOM_WAIT, T286) is not on the tree"
  grep -q "PREFETCH NET BATCH LOOKUP" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the arrival lookup in one exchange (RLKV_PREFETCH_NET_BATCH_LOOKUP, T284) is not on the tree"
  grep -q -- "--room-session" tools/analysis/analyze_network_preload.py 2>/dev/null || stop "the reader has no --room-session (tools/analysis/analyze_network_preload.py)"
  head -5 "$ROOM_NOTE" 2>/dev/null | grep -q "Status: BINDING" || stop "$ROOM_NOTE does not read 'Status: BINDING' -- RLKV_T282_ARMS names an arm that waits for pinned room (m x z j)";;
esac
PORT_NOTE=docs/notes/network_decision2_as_on_the_local_tier_2026-12-11.md
case " ${RLKV_T282_ARMS:-} " in *" s "*|*" w "*|*" e "*|*" l "*)      # T288: decision 2 as on the local tier only on its own binding registration
  grep -q "PREFETCH NET ROOM WAIT ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the wait for pinned room (RLKV_PREFETCH_NET_ROOM_WAIT, T286) is not on the tree"
  grep -q "PREFETCH NET FIT TAIL ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the fit's tail (RLKV_PREFETCH_NET_FIT_TAIL, T288) is not on the tree"
  grep -q "SCHED NET BATCH LOOKUP" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the admission-time lookup in one exchange (RLKV_SCHED_NET_BATCH_LOOKUP, T284) is not on the tree"
  grep -q "GATE ACTIVE mode=fit" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the gate's fit mode (T285) is not on the tree"
  grep -q -- "--port-session" tools/analysis/analyze_network_preload.py 2>/dev/null || stop "the reader has no --port-session (tools/analysis/analyze_network_preload.py)"
  head -5 "$PORT_NOTE" 2>/dev/null | grep -q "Status: BINDING" || stop "$PORT_NOTE does not read 'Status: BINDING' -- RLKV_T282_ARMS names an arm of decision 2 as on the local tier (s w e l)";;
esac
OWN_NOTE=docs/notes/network_twin_and_own_rate_2026-12-12.md
case " ${RLKV_T282_ARMS:-} " in *" so "*|*" eo "*)                        # T289: the arms of the host's own rate only on their own binding registration
  grep -q "SCHED NET TWIN AND OWN RATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the twin's view and the host's own rate (RLKV_SCHED_NET_TWIN_OWN, T289) is not on the tree"
  grep -q '^OWN_KINDS="SO EO"$' "$LIB" 2>/dev/null || stop "$LIB does not know the arms so and eo (T289)"
  grep -q "^def own_report" tools/analysis/analyze_network_preload.py 2>/dev/null || stop "the reader has no reading of the host's own rate (tools/analysis/analyze_network_preload.py --port-session)"
  head -5 "$OWN_NOTE" 2>/dev/null | grep -q "Status: BINDING" || stop "$OWN_NOTE does not read 'Status: BINDING' -- RLKV_T282_ARMS names an arm of the host's own rate (so eo)";;
esac
EITHER_NOTE=docs/notes/network_twin_or_own_flag_2026-12-17.md
case " ${RLKV_T282_ARMS:-} " in *" sb "*|*" eb "*)                        # 12-17: the arms of the two busy flags only on its own binding registration
  grep -q "SCHED NET TWIN OR OWN FLAG ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the two busy flags (RLKV_SCHED_NET_TWIN_OR_SELF) are not on the tree"
  grep -q '^EITHER_KINDS="SB EB"$' "$LIB" 2>/dev/null || stop "$LIB does not know the arms sb and eb"
  grep -q "^def either_report" tools/analysis/analyze_network_preload.py 2>/dev/null || stop "the reader has no reading of the two busy flags (tools/analysis/analyze_network_preload.py --port-session)"
  head -5 "$EITHER_NOTE" 2>/dev/null | grep -q "Status: BINDING" || stop "$EITHER_NOTE does not read 'Status: BINDING' -- RLKV_T282_ARMS names an arm of the two busy flags (sb eb)"
  for SESSION in $(echo "$SESSIONS_STR" | tr '|' '\n' | awk '{print $1}'); do
    for K in sb eb; do
      case " $RLKV_T282_ARMS " in *" $K "*) [ -f "results/prefetch_ceiling/lm_${SESSION}v${K}_s16b4.json" ] && [ ! -f logs/T282_RESUME ] && stop "results/prefetch_ceiling/lm_${SESSION}v${K}_s16b4.json exists -- the session name is taken (logs/T282_RESUME to resume)";; esac
    done
  done;;
esac
case " ${RLKV_T282_ARMS:-} " in *" z "*|*" j "*)                          # ... and z, j are the fit's arms too
  grep -q "GATE ACTIVE mode=fit" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the gate's fit mode (T285) is not on the tree -- RLKV_T282_ARMS names z or j"
  head -5 "$FIT_NOTE" 2>/dev/null | grep -q "Status: BINDING" || stop "$FIT_NOTE does not read 'Status: BINDING' -- RLKV_T282_ARMS names z or j (the fit + the wait for pinned room)";;
esac
IFS="|" read -r -a SESSIONS <<< "$SESSIONS_STR"
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; SFX=$1
  [ -n "$SFX" ] || stop "session '$SESSION' has no suffix"
  for K in v d u c a; do
    [ -f "results/prefetch_ceiling/lm_${SFX}v${K}_s16b4.json" ] && [ ! -f logs/T282_RESUME ] && stop "results/prefetch_ceiling/lm_${SFX}v${K}_s16b4.json exists -- the session name is taken (logs/T282_RESUME to resume)"
  done
  for K in s w e l p q; do                                       # T288: the cells of decision 2 as on the local tier and their controls, when the session names them
    case " ${RLKV_T282_ARMS:-} " in *" s "*|*" w "*|*" e "*|*" l "*) ;; *) continue;; esac
    case " ${RLKV_T282_ARMS:-} " in *" $K "*) [ -f "results/prefetch_ceiling/lm_${SFX}v${K}_s16b4.json" ] && [ ! -f logs/T282_RESUME ] && stop "results/prefetch_ceiling/lm_${SFX}v${K}_s16b4.json exists -- the session name is taken (logs/T282_RESUME to resume)";; esac
  done
  for K in m x z j p q; do                                       # T286: the cells that wait for pinned room and their controls, when the session names them
    case " ${RLKV_T282_ARMS:-} " in *" m "*|*" x "*|*" z "*|*" j "*) ;; *) continue;; esac
    case " ${RLKV_T282_ARMS:-} " in *" $K "*) [ -f "results/prefetch_ceiling/lm_${SFX}v${K}_s16b4.json" ] && [ ! -f logs/T282_RESUME ] && stop "results/prefetch_ceiling/lm_${SFX}v${K}_s16b4.json exists -- the session name is taken (logs/T282_RESUME to resume)";; esac
  done
  for K in so eo s e; do                                         # T289: the cells of the host's own rate and their controls, when the session names them
    case " ${RLKV_T282_ARMS:-} " in *" so "*|*" eo "*) ;; *) continue;; esac
    case " ${RLKV_T282_ARMS:-} " in *" $K "*) [ -f "results/prefetch_ceiling/lm_${SFX}v${K}_s16b4.json" ] && [ ! -f logs/T282_RESUME ] && stop "results/prefetch_ceiling/lm_${SFX}v${K}_s16b4.json exists -- the session name is taken (logs/T282_RESUME to resume)";; esac
  done
  for K in f g h i; do                                           # T285: the fit's cells, when the session names them
    case " ${RLKV_T282_ARMS:-} " in *" $K "*) [ -f "results/prefetch_ceiling/lm_${SFX}v${K}_s16b4.json" ] && [ ! -f logs/T282_RESUME ] && stop "results/prefetch_ceiling/lm_${SFX}v${K}_s16b4.json exists -- the session name is taken (logs/T282_RESUME to resume)";; esac
  done
done
if [ "${RLKV_T282_SCHEDULE:-link}" = cpu ]; then                  # 12-11: every cell the session names must be unused (p and q too)
  for SESSION in "${SESSIONS[@]}"; do
    set -- $SESSION; SFX=$1
    for K in ${RLKV_T282_ARMS:-v d u c a}; do
      [ -f "results/prefetch_ceiling/lm_${SFX}v${K}_s16b4.json" ] && [ ! -f logs/T282_RESUME ] && stop "results/prefetch_ceiling/lm_${SFX}v${K}_s16b4.json exists -- the session name is taken (logs/T282_RESUME to resume)"
    done
  done
fi
if [ "${RLKV_T282_SCHEDULE:-link}" = ssd ]; then                  # 12-15: the same for the drive-busy schedule (its pilot's one cell: so)
  for SESSION in "${SESSIONS[@]}"; do
    set -- $SESSION; SFX=$1
    for K in $([ "$MODE" = pilot ] && echo so || echo "$RLKV_T282_ARMS"); do
      [ -f "results/prefetch_ceiling/lm_${SFX}v${K}_s16b4.json" ] && [ ! -f logs/T282_RESUME ] && stop "results/prefetch_ceiling/lm_${SFX}v${K}_s16b4.json exists -- the session name is taken (logs/T282_RESUME to resume)"
    done
  done
fi
# the store emptied BEFORE the gate reads the drive's room (a full store takes minutes: wait for it), then required empty
ctl clear --timeout "$CLEAR_WAIT_S" >> "$LOG" 2>&1 || stop "the cache server did not clear its store (waited up to $CLEAR_WAIT_S s)"
ctl stats 2>/dev/null | python3 -c "import json,sys; d=json.load(sys.stdin); sys.exit(0 if all(d.get(k) == 0 for k in ('keys', 'bytes', 'files', 'disk_bytes')) else 1)" \
  || stop "the cache server's store is not empty after CLEAR"
say "the store is empty; /mnt/tier has $(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9)G free before the gate (the SSD runs' residue is cleared by the runner and counted by the gate)"
refused() {
  say "REFUSED by chain_gate: T282 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t282" > logs/ARM_ALERT
  echo "=== T282 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
}
tools/guards/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
say "gate passed; mode $MODE; sessions $SESSIONS_STR; the registration: $NOTE"
systemctl --user reset-failed 2>/dev/null
RC_ALL=0
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; SFX=$1; S_ORDER=${2:-forward}
  [ -f logs/T282_HOLD ] && { say "a hold appeared before $SFX -- stopping here"; break; }
  [ -f logs/ARM_ALERT ] && { say "ARM_ALERT appeared before $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; }
  [ -f logs/DRIVE_HOLD ] && { say "DRIVE_HOLD appeared before $SFX -- stopping: $(head -c 160 logs/DRIVE_HOLD)"; RC_ALL=1; break; }
  say "session $SFX: cells $S_ORDER"
  RLKV_T282_MODE=$MODE RLKV_T282_STORE_DIR=$STORE_DIR RLKV_T282_CAP_GB=$CAP_GB RLKV_T282_CLEAR_WAIT_S=$CLEAR_WAIT_S bash "$RUNNER" "$SFX" "$S_ORDER"; RC=$?
  say "session $SFX: runner exit $RC"; [ "$RC" = 0 ] || RC_ALL=$RC
done
echo "=== T282 FINISHED (mode $MODE, worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
