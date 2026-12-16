#!/bin/bash
# T263 (2026-11-16): THE SCHEDULED OTHER-JOB DRIVER for one arm -- a load that changes within the run (Prof. Du, 11-16: "in reality
# they are going to be up and down"). The arm's own progress (completed requests in its TTFT feed) selects the phase; each phase of
# PHASE_REQS completions has one letter of SCHEDULE:
#     q  quiet            s  the SSD busy (tools/cotenants/cotenant_probe.py writer, not paced, up to MAX_GB a start)
#     c  the CPU busy (tools/cotenants/cpu_cotenant.py, CPU_WORKERS x 256 MB memory copies)          b  both
#     n  the LINK busy (T279, the network tier: iperf3 -c NET_HOST -R -P NET_FLOWS, the server->engine direction, pinned off the
#        KV server's last 4 cores)                                                                  m  the link and the CPU busy
# e.g. "q,s,c,b,q,c,s,q,b,q" with PHASE_REQS=200 and 2,000 requests. Past the last phase: quiet. A job that stays on across a phase
# boundary is not restarted (c then b: the CPU job runs on, the writer starts). A writer that reaches its cap inside a phase is not
# restarted in THAT phase (as tools/cotenants/cotenant_phases.sh), and the log says so. Both jobs are the driver's children and die with it.
# The log: "SSD ON|OFF at feed N phase K", "CPU ON|OFF at feed N phase K", "NET ON|OFF at feed N phase K", the writer's DONE line
# and the CPU job's CPUJOB lines. A schedule without n or m runs exactly as before (its log lines unchanged).
# T279: RLKV_COTENANT_NET_FLOWS (default 8), RLKV_COTENANT_NET_HOST (default 10.77.0.2), RLKV_COTENANT_NETJOB (tests supply fakes).
# T280 (12-07, the twin topology: experiments/network_tier/setup_twin_topology.sh) -- two letters for the MIDDLE link, whose flows
# run between two namespaces the driver cannot enter; it steers the traffic agent there through its control file instead:
#     t  the middle link steadily busy ("on N")          o  the middle link switching on and off ("onoff N ON_S OFF_S")
# Any other letter in such a schedule writes "off". The file is written under a temporary name and renamed, and touched every
# second as a heartbeat (the agent turns a command off that nobody has touched for 30 s). The log: "TWINNET ON|ONOFF|OFF at feed N
# phase K", and "TWINNET AGENT SILENT ..." if the agent's status has not taken the command 5 s after it was written.
# RLKV_COTENANT_TWIN_FLOWS (default 8), RLKV_COTENANT_TWIN_ONOFF (default "20 20"), RLKV_COTENANT_TWIN_CMD (default
# /dev/shm/rlkv_twin_traffic.cmd), RLKV_COTENANT_TWIN_STATUS (default /dev/shm/rlkv_twin_traffic.status).
# 12-11 (the network tier with CPU-busy phases) -- one more letter for the twin topology:
#     x  the middle link steadily busy AND the CPU busy ("on N" to the agent, and the CPU job of the letter c)
# c in such a schedule is the CPU job alone (the agent is told "off"). The log lines are the letters' own ("TWINNET ON ...", "CPU
# ON|OFF ..."); a job that stays on across a boundary is not restarted (c then x: the CPU job runs on, the traffic starts). A
# schedule without x runs exactly as before.
# 12-15 (the network tier with the cache server's drive busy; docs/notes/network_busy_cache_drive_2026-12-15.md) -- one more letter
# for the twin topology:
#     y  the middle link steadily busy AND the SSD busy ("on N" to the agent, and the writer of the letter s)
# s in such a schedule is the writer alone (the agent is told "off"). A caller that cannot change the arguments it starts this file
# with (stage 3's library names /tmp/rlkv_t281_cotenant and MAX_GB 0) gives its writer through the environment:
# RLKV_COTENANT_WRITER_DIR and RLKV_COTENANT_WRITER_MAX_GB override DIR and MAX_GB; RLKV_COTENANT_WRITERS=N (default 1) starts N
# writers as ONE start, each in its own folder DIR/w1 .. DIR/wN ("SSD ON at feed N phase K (N writers, pids P1 P2 ..., up to G GB
# each)"; one that stops by itself stops them all: the cap, as for one writer); RLKV_COTENANT_WRITER_MBPS (default max: not paced)
# is each writer's rate. The start line then ends in " writers=N writer_mbps=R". All four unset and no y: exactly as before.
# 12-16: RLKV_COTENANT_SSD_JOB=reads makes the SSD-busy job (the letters s, b, y) a job that READS (tools/cotenants/read_cotenant.py,
# RLKV_COTENANT_READ_THREADS, default 128) instead of the writer: on the T500 one writer leaves our loads at 2,565 MB/s, the reads at
# 34. It is started, stopped and logged as the writer is (the log's "writer pid", its DONE line counts bytes READ) and the start line
# ends in " ssd_job=reads read_threads=N". Unset or "writer": exactly as before.
#
#   usage: tools/cotenants/cotenant_schedule.sh FEED LOG DIR SCHEDULE [PHASE_REQS=200] [MAX_GB=430] [CPU_WORKERS=nproc-4]
FEED=${1:?feed}; LOG=${2:?log}; DIR=${3:?writer dir}; SCHEDULE=${4:?schedule}; PH=${5:-200}; MAXGB=${6:-430}; NW=${7:-$(( $(nproc) - 4 ))}
DIR=${RLKV_COTENANT_WRITER_DIR:-$DIR}; MAXGB=${RLKV_COTENANT_WRITER_MAX_GB:-$MAXGB}                                  # 12-15: the caller's writer
NWR=${RLKV_COTENANT_WRITERS:-1}; WRATE=${RLKV_COTENANT_WRITER_MBPS:-max}
case "$NWR" in *[!0-9]*|""|0) echo "RLKV_COTENANT_WRITERS must be a positive whole number, not '$NWR'"; exit 2;; esac
case "$WRATE" in max) ;; *[!0-9]*|""|0) echo "RLKV_COTENANT_WRITER_MBPS must be max or a positive whole number, not '$WRATE'"; exit 2;; esac
[ -z "${RLKV_COTENANT_WRITER_MAX_GB:-}" ] || case "$MAXGB" in *[!0-9]*) echo "RLKV_COTENANT_WRITER_MAX_GB must be a whole number of GB, not '$MAXGB'"; exit 2;; esac
case "$DIR" in /mnt/tier/*|/tmp/*|/home/*) ;; *) echo "refusing writer dir '$DIR'"; exit 2;; esac
case "$SCHEDULE" in *[!qscbnmtoxy,]*|""|,*|*,) echo "SCHEDULE must be a comma list of q, s, c, b, n, m, t, o, x, y -- not '$SCHEDULE'"; exit 2;; esac
case "$PH" in *[!0-9]*|""|0) echo "PHASE_REQS must be a positive number, not '$PH'"; exit 2;; esac
IFS=, read -r -a PHASES <<< "$SCHEDULE"
SSDJOB=${RLKV_COTENANT_SSD_JOB:-writer}; RTH=${RLKV_COTENANT_READ_THREADS:-128}                                       # 12-16
case "$SSDJOB" in writer|reads) ;; *) echo "RLKV_COTENANT_SSD_JOB must be writer or reads, not '$SSDJOB'"; exit 2;; esac
[ "$SSDJOB" = reads ] && { case "$RTH" in *[!0-9]*|""|0) echo "RLKV_COTENANT_READ_THREADS must be a positive whole number, not '$RTH'"; exit 2;; esac
  RLKV_COTENANT_WRITER=${RLKV_COTENANT_WRITER:-".venv/bin/python3 tools/cotenants/read_cotenant.py --threads $RTH"}; }
WRITER=${RLKV_COTENANT_WRITER:-".venv/bin/python3 tools/cotenants/cotenant_probe.py writer"}                      # tests supply fakes
CPUJOB=${RLKV_COTENANT_CPUJOB:-".venv/bin/python3 tools/cotenants/cpu_cotenant.py --workers $NW --buf-mb 256"}
NF=${RLKV_COTENANT_NET_FLOWS:-8}; NHOST=${RLKV_COTENANT_NET_HOST:-10.77.0.2}                                        # T279
NETJOB=${RLKV_COTENANT_NETJOB:-"taskset -c 0-$(( $(nproc) - 5 )) iperf3 -c $NHOST -R -P $NF -t 86400"}           # T279: off the server's cores
case "$SCHEDULE" in *[nm]*) case "$NF" in *[!0-9]*|""|0) echo "RLKV_COTENANT_NET_FLOWS must be a positive number, not '$NF'"; exit 2;; esac;; esac
TWIN=0; case "$SCHEDULE" in *[toxy]*) TWIN=1;; esac                                                                  # T280 (12-15: y)
TF=${RLKV_COTENANT_TWIN_FLOWS:-8}; TONOFF=${RLKV_COTENANT_TWIN_ONOFF:-20 20}
TCMD=${RLKV_COTENANT_TWIN_CMD:-/dev/shm/rlkv_twin_traffic.cmd}; TSTATUS=${RLKV_COTENANT_TWIN_STATUS:-/dev/shm/rlkv_twin_traffic.status}
if [ "$TWIN" = 1 ]; then
  case "$TF" in *[!0-9]*|""|0) echo "RLKV_COTENANT_TWIN_FLOWS must be a positive number, not '$TF'"; exit 2;; esac
  case "$TONOFF" in [1-9]*" "[1-9]*) ;; *) echo "RLKV_COTENANT_TWIN_ONOFF must be 'ON_S OFF_S' (two positive whole numbers), not '$TONOFF'"; exit 2;; esac
  case "$TONOFF" in *[!0-9\ ]*|*" "*" "*) echo "RLKV_COTENANT_TWIN_ONOFF must be 'ON_S OFF_S' (two positive whole numbers), not '$TONOFF'"; exit 2;; esac
fi
cd "$(dirname "$0")/../.." || exit 1
mkdir -p "$DIR"
WPID=""; CPID=""; NPID=""; WSTART=0; CAPPED_PHASE=-1
say() { echo "$(date '+%H:%M:%S') $*" >> "$LOG"; }
stop_w() { local p; if [ -n "$WPID" ]; then kill -TERM $WPID 2>/dev/null; for p in $WPID; do wait "$p" 2>/dev/null; done; WPID=""; fi; }   # 12-15: every writer of the start
w_alive() { local p; for p in $WPID; do kill -0 "$p" 2>/dev/null || return 1; done; }                     # 12-15: all of them still writing
stop_c() { if [ -n "$CPID" ]; then kill -TERM "$CPID" 2>/dev/null; wait "$CPID" 2>/dev/null; CPID=""; fi; }
stop_n() { if [ -n "$NPID" ]; then kill -TERM "$NPID" 2>/dev/null; wait "$NPID" 2>/dev/null; NPID=""; fi; }   # T279
TNOW=""; TSINCE=0; TSAID=0                                                                                       # T280
twin_cmd() { echo "$1" > "$TCMD.$$.tmp" && mv "$TCMD.$$.tmp" "$TCMD"; }                                          # atomic: the agent never reads half a command
finish() { trap - TERM INT EXIT; N=$(wc -l < "$FEED" 2>/dev/null || echo '?')
  [ -n "$WPID" ] && { stop_w; say "SSD OFF at feed $N (the arm's end)"; }
  [ -n "$CPID" ] && { stop_c; say "CPU OFF at feed $N (the arm's end)"; }
  [ -n "$NPID" ] && { stop_n; say "NET OFF at feed $N (the arm's end)"; }
  [ "$TWIN" = 1 ] && { twin_cmd off; [ -n "$TNOW" ] && [ "$TNOW" != off ] && say "TWINNET OFF at feed $N (the arm's end)"; }
  find "${DIR:?}" -mindepth 1 -delete 2>/dev/null; say "DRIVER END"; exit 0; }
trap finish TERM INT EXIT
NETNOTE=""; case "$SCHEDULE" in *[nm]*) NETNOTE=" net_flows=$NF net_host=$NHOST";; esac
[ "$TWIN" = 1 ] && NETNOTE="$NETNOTE twin_flows=$TF twin_onoff=${TONOFF/ /,} twin_cmd=$TCMD"
[ -n "${RLKV_COTENANT_WRITERS:-}${RLKV_COTENANT_WRITER_MBPS:-}" ] && NETNOTE="$NETNOTE writers=$NWR writer_mbps=$WRATE"                 # 12-15
[ "$SSDJOB" = reads ] && NETNOTE="$NETNOTE ssd_job=reads read_threads=$RTH"                                             # 12-16
say "DRIVER START schedule=$SCHEDULE phase_reqs=$PH max_gb_per_start=$MAXGB cpu_workers=$NW feed=$FEED dir=$DIR$NETNOTE"
while true; do
  N=$(wc -l < "$FEED" 2>/dev/null || echo 0); N=${N:-0}
  K=$(( N / PH )); L=q; [ "$K" -lt "${#PHASES[@]}" ] && L=${PHASES[$K]}
  WANT_W=0; WANT_C=0; WANT_N=0; case "$L" in s) WANT_W=1;; c) WANT_C=1;; b) WANT_W=1; WANT_C=1;; n) WANT_N=1;; m) WANT_N=1; WANT_C=1;; x) WANT_C=1;; y) WANT_W=1;; esac
  if [ -n "$WPID" ] && ! w_alive; then
    stop_w; CAPPED_PHASE=$K
    say "WRITER STOPPED BY ITSELF at feed $N phase $K after $(( $(date +%s) - WSTART )) s (its cap) -- not restarted in this phase"; say "SSD OFF at feed $N phase $K (its cap)"
  fi
  if [ -n "$CPID" ] && ! kill -0 "$CPID" 2>/dev/null; then wait "$CPID" 2>/dev/null; CPID=""; say "CPU JOB DIED at feed $N phase $K"; say "CPU OFF at feed $N phase $K (died)"; fi
  if [ -n "$NPID" ] && ! kill -0 "$NPID" 2>/dev/null; then wait "$NPID" 2>/dev/null; NPID=""; say "NET JOB DIED at feed $N phase $K"; say "NET OFF at feed $N phase $K (died)"; fi   # T279
  if [ "$WANT_W" = 1 ] && [ -z "$WPID" ] && [ "$CAPPED_PHASE" != "$K" ]; then
    if [ "$NWR" = 1 ]; then
      $WRITER --dir "$DIR" --rate-mbps "$WRATE" --max-gb "$MAXGB" --parent-pid $$ >> "$LOG" 2>&1 &
      WPID=$!; WSTART=$(date +%s); say "SSD ON at feed $N phase $K (writer pid $WPID, up to $MAXGB GB)"
    else                                                                                                      # 12-15: N writers, one start
      for I in $(seq 1 "$NWR"); do
        $WRITER --dir "$DIR/w$I" --rate-mbps "$WRATE" --max-gb "$MAXGB" --parent-pid $$ >> "$LOG" 2>&1 &
        WPID="${WPID:+$WPID }$!"
      done
      WSTART=$(date +%s); say "SSD ON at feed $N phase $K ($NWR writers, pids $WPID, up to $MAXGB GB each)"
    fi
  elif [ "$WANT_W" = 0 ] && [ -n "$WPID" ]; then stop_w; say "SSD OFF at feed $N phase $K after $(( $(date +%s) - WSTART )) s"
  fi
  if [ "$WANT_C" = 1 ] && [ -z "$CPID" ]; then
    $CPUJOB --parent-pid $$ >> "$LOG" 2>&1 &
    CPID=$!; say "CPU ON at feed $N phase $K (job pid $CPID, $NW workers)"
  elif [ "$WANT_C" = 0 ] && [ -n "$CPID" ]; then stop_c; say "CPU OFF at feed $N phase $K"
  fi
  if [ "$WANT_N" = 1 ] && [ -z "$NPID" ]; then                                                              # T279: the link busy
    $NETJOB > /dev/null 2>&1 &
    NPID=$!; say "NET ON at feed $N phase $K (job pid $NPID, $NF flows to $NHOST)"
  elif [ "$WANT_N" = 0 ] && [ -n "$NPID" ]; then stop_n; say "NET OFF at feed $N phase $K"
  fi
  if [ "$TWIN" = 1 ]; then                                                                                    # T280: the middle link, through the agent
    case "$L" in t|x|y) TW="on $TF";; o) TW="onoff $TF $TONOFF";; *) TW=off;; esac
    if [ "$TW" != "$TNOW" ]; then
      twin_cmd "$TW" || say "TWINNET COMMAND NOT WRITTEN at feed $N phase $K ($TCMD)"
      case "$L" in t|x|y) say "TWINNET ON at feed $N phase $K ($TF flows, steady)";;
                   o) say "TWINNET ONOFF at feed $N phase $K ($TF flows, $TONOFF s on / off)";;
                   *) [ -n "$TNOW" ] && say "TWINNET OFF at feed $N phase $K";; esac
      TNOW=$TW; TSINCE=$(date +%s); TSAID=0
    else
      touch "$TCMD" 2>/dev/null                                                                                 # the heartbeat
      if [ "$TSAID" = 0 ] && [ $(( $(date +%s) - TSINCE )) -ge 5 ]; then
        TSAID=1; grep -q "\"cmd\": \"$TW\"" "$TSTATUS" 2>/dev/null || say "TWINNET AGENT SILENT at feed $N phase $K (its status $TSTATUS does not show '$TW')"
      fi
    fi
  fi
  sleep 1
done
