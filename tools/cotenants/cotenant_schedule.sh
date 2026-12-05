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
#
#   usage: tools/cotenants/cotenant_schedule.sh FEED LOG DIR SCHEDULE [PHASE_REQS=200] [MAX_GB=430] [CPU_WORKERS=nproc-4]
FEED=${1:?feed}; LOG=${2:?log}; DIR=${3:?writer dir}; SCHEDULE=${4:?schedule}; PH=${5:-200}; MAXGB=${6:-430}; NW=${7:-$(( $(nproc) - 4 ))}
case "$DIR" in /mnt/tier/*|/tmp/*|/home/*) ;; *) echo "refusing writer dir '$DIR'"; exit 2;; esac
case "$SCHEDULE" in *[!qscbnm,]*|""|,*|*,) echo "SCHEDULE must be a comma list of q, s, c, b, n, m -- not '$SCHEDULE'"; exit 2;; esac
case "$PH" in *[!0-9]*|""|0) echo "PHASE_REQS must be a positive number, not '$PH'"; exit 2;; esac
IFS=, read -r -a PHASES <<< "$SCHEDULE"
WRITER=${RLKV_COTENANT_WRITER:-".venv/bin/python3 tools/cotenants/cotenant_probe.py writer"}                      # tests supply fakes
CPUJOB=${RLKV_COTENANT_CPUJOB:-".venv/bin/python3 tools/cotenants/cpu_cotenant.py --workers $NW --buf-mb 256"}
NF=${RLKV_COTENANT_NET_FLOWS:-8}; NHOST=${RLKV_COTENANT_NET_HOST:-10.77.0.2}                                        # T279
NETJOB=${RLKV_COTENANT_NETJOB:-"taskset -c 0-$(( $(nproc) - 5 )) iperf3 -c $NHOST -R -P $NF -t 86400"}           # T279: off the server's cores
case "$SCHEDULE" in *[nm]*) case "$NF" in *[!0-9]*|""|0) echo "RLKV_COTENANT_NET_FLOWS must be a positive number, not '$NF'"; exit 2;; esac;; esac
cd "$(dirname "$0")/../.." || exit 1
mkdir -p "$DIR"
WPID=""; CPID=""; NPID=""; WSTART=0; CAPPED_PHASE=-1
say() { echo "$(date '+%H:%M:%S') $*" >> "$LOG"; }
stop_w() { if [ -n "$WPID" ]; then kill -TERM "$WPID" 2>/dev/null; wait "$WPID" 2>/dev/null; WPID=""; fi; }
stop_c() { if [ -n "$CPID" ]; then kill -TERM "$CPID" 2>/dev/null; wait "$CPID" 2>/dev/null; CPID=""; fi; }
stop_n() { if [ -n "$NPID" ]; then kill -TERM "$NPID" 2>/dev/null; wait "$NPID" 2>/dev/null; NPID=""; fi; }   # T279
finish() { trap - TERM INT EXIT; N=$(wc -l < "$FEED" 2>/dev/null || echo '?')
  [ -n "$WPID" ] && { stop_w; say "SSD OFF at feed $N (the arm's end)"; }
  [ -n "$CPID" ] && { stop_c; say "CPU OFF at feed $N (the arm's end)"; }
  [ -n "$NPID" ] && { stop_n; say "NET OFF at feed $N (the arm's end)"; }
  find "${DIR:?}" -mindepth 1 -delete 2>/dev/null; say "DRIVER END"; exit 0; }
trap finish TERM INT EXIT
NETNOTE=""; case "$SCHEDULE" in *[nm]*) NETNOTE=" net_flows=$NF net_host=$NHOST";; esac
say "DRIVER START schedule=$SCHEDULE phase_reqs=$PH max_gb_per_start=$MAXGB cpu_workers=$NW feed=$FEED dir=$DIR$NETNOTE"
while true; do
  N=$(wc -l < "$FEED" 2>/dev/null || echo 0); N=${N:-0}
  K=$(( N / PH )); L=q; [ "$K" -lt "${#PHASES[@]}" ] && L=${PHASES[$K]}
  WANT_W=0; WANT_C=0; WANT_N=0; case "$L" in s) WANT_W=1;; c) WANT_C=1;; b) WANT_W=1; WANT_C=1;; n) WANT_N=1;; m) WANT_N=1; WANT_C=1;; esac
  if [ -n "$WPID" ] && ! kill -0 "$WPID" 2>/dev/null; then
    wait "$WPID" 2>/dev/null; WPID=""; CAPPED_PHASE=$K
    say "WRITER STOPPED BY ITSELF at feed $N phase $K after $(( $(date +%s) - WSTART )) s (its cap) -- not restarted in this phase"; say "SSD OFF at feed $N phase $K (its cap)"
  fi
  if [ -n "$CPID" ] && ! kill -0 "$CPID" 2>/dev/null; then wait "$CPID" 2>/dev/null; CPID=""; say "CPU JOB DIED at feed $N phase $K"; say "CPU OFF at feed $N phase $K (died)"; fi
  if [ -n "$NPID" ] && ! kill -0 "$NPID" 2>/dev/null; then wait "$NPID" 2>/dev/null; NPID=""; say "NET JOB DIED at feed $N phase $K"; say "NET OFF at feed $N phase $K (died)"; fi   # T279
  if [ "$WANT_W" = 1 ] && [ -z "$WPID" ] && [ "$CAPPED_PHASE" != "$K" ]; then
    $WRITER --dir "$DIR" --rate-mbps max --max-gb "$MAXGB" --parent-pid $$ >> "$LOG" 2>&1 &
    WPID=$!; WSTART=$(date +%s); say "SSD ON at feed $N phase $K (writer pid $WPID, up to $MAXGB GB)"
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
  sleep 1
done
