#!/bin/bash
# T155 step b (2026-10-12): the CO-TENANT PHASE DRIVER for one arm. A second writer on the tier's drive (tools/cotenant_probe.py
# writer, unpaced: T155a measured it at ~1,012 MB/s, where a Qwen2.5 hit's load falls from 4,501 to 39 MB/s) is switched ON and OFF by
# the arm's own progress: the number of completed requests in the arm's TTFT feed. Phases of PHASE_REQS completions, starting OFF:
# completions [0, P) off, [P, 2P) on, [2P, 3P) off, [3P, 4P) on -- with P = 250 and 1,000 requests, half the arm on, half off,
# the same index ranges in every arm. Each writer phase is capped at MAX_GB; a writer that stops by itself (its cap) is not
# restarted within THAT PHASE, and the log says so; the next writer phase starts a fresh writer. (10-13 08:25: the first version
# blocked a capped writer for the rest of the ARM, so T155b's session o1 ran one writer phase instead of two and was voided.)
# The driver is the writer's parent: the writer stops when the driver dies.
#
# 11-10 (T238, the fixed-writer pilot; the session deep dive): MODE=fixed decouples the writer from the arm. The starts stay at the request
# marks (completions P and 3P), but the writer is PACED at RATE_MBPS and stops only at its MAX_GB cap -- never at the OFF mark -- so every
# arm gets the same bytes at the same rate for the same time, however fast it runs (the unpaced writer, stopped at the OFF mark, gave a
# slower arm more writes: r = +0.97 across 72 arms). When it stops, the log gets its seconds and a COTENANT OFF line (the phase parsers'
# format). A phase that starts while the previous writer still runs waits for it (logged OVERLAP). Default (MODE=phases, RATE=max): the
# behaviour above, unchanged, for every runner before T238.
#
#   usage: tools/cotenant_phases.sh FEED LOG DIR [PHASE_REQS=250] [MAX_GB=1500] [RATE_MBPS=max] [MODE=phases|fixed]
FEED=${1:?feed}; LOG=${2:?log}; DIR=${3:?writer dir}; PH=${4:-250}; MAXGB=${5:-1500}; RATE=${6:-max}; MODE=${7:-phases}
case "$DIR" in /mnt/tier/*|/tmp/*|/home/*) ;; *) echo "refusing writer dir '$DIR'"; exit 2;; esac
case "$MODE" in phases|fixed) ;; *) echo "mode must be phases or fixed, not '$MODE'"; exit 2;; esac
WRITER=${RLKV_COTENANT_WRITER:-".venv/bin/python3 tools/cotenant_probe.py writer"}   # tests supply a fake writer
cd "$(dirname "$0")/.." || exit 1
mkdir -p "$DIR"
WPID=""; CAPPED=0; CAPPED_PHASE=-1; WSTART=0; STARTED_PHASE=-1; OVERLAP_SAID=-1
say() { echo "$(date '+%H:%M:%S') $*" >> "$LOG"; }
stop_writer() { if [ -n "$WPID" ]; then kill -TERM "$WPID" 2>/dev/null; wait "$WPID" 2>/dev/null; WPID=""; fi; }
# 11-10 12:15 (T238, the user: "go with option 1"): in fixed mode an arm that reaches its last request before the writer reaches its cap
# must not cut the writer short (decision 1's arm in r8 ended 2 s early: 318.7 of 320 GB) -- asked to end, the driver lets the running
# writer finish first (at most its cap's seconds; the writer still dies with the driver), so every arm gets exactly the same bytes.
finish() {
  trap - TERM INT EXIT
  if [ "$MODE" = fixed ] && [ -n "$WPID" ] && kill -0 "$WPID" 2>/dev/null; then
    say "END REQUESTED at feed $(wc -l < "$FEED" 2>/dev/null || echo '?') -- the writer finishes its cap first"
    wait "$WPID" 2>/dev/null; WPID=""
    say "WRITER STOPPED BY ITSELF after the arm's last request, after $(( $(date +%s) - WSTART )) s (its cap)"
    say "COTENANT OFF after the arm's end (fixed: the writer reached its cap)"
  fi
  stop_writer; find "${DIR:?}" -mindepth 1 -delete 2>/dev/null; say "DRIVER END"; exit 0; }
trap finish TERM INT EXIT
say "DRIVER START phase_reqs=$PH max_gb_per_start=$MAXGB rate_mbps=$RATE mode=$MODE feed=$FEED dir=$DIR"
while true; do
  N=$(wc -l < "$FEED" 2>/dev/null || echo 0); N=${N:-0}
  PHI=$(( N / PH )); ON=$(( PHI % 2 ))
  [ "$CAPPED" = 1 ] && [ "$PHI" != "$CAPPED_PHASE" ] && CAPPED=0          # a new phase: a fresh writer may start
  if [ -n "$WPID" ] && ! kill -0 "$WPID" 2>/dev/null; then
    wait "$WPID" 2>/dev/null; WPID=""; CAPPED=1; CAPPED_PHASE=$PHI
    say "WRITER STOPPED BY ITSELF at feed $N after $(( $(date +%s) - WSTART )) s (its cap) -- not restarted in this phase"
    [ "$MODE" = fixed ] && say "COTENANT OFF at feed $N (fixed: the writer reached its cap)"
  fi
  if [ "$MODE" = fixed ]; then
    if [ "$ON" = 1 ] && [ "$PHI" != "$STARTED_PHASE" ]; then
      if [ -n "$WPID" ]; then
        [ "$OVERLAP_SAID" != "$PHI" ] && say "OVERLAP: the previous writer still runs at feed $N -- this phase starts when it stops"; OVERLAP_SAID=$PHI
      else
        $WRITER --dir "$DIR" --rate-mbps "$RATE" --max-gb "$MAXGB" --parent-pid $$ >> "$LOG" 2>&1 &
        WPID=$!; WSTART=$(date +%s); STARTED_PHASE=$PHI; say "COTENANT ON at feed $N (writer pid $WPID; fixed: $RATE MB/s up to $MAXGB GB)"
      fi
    fi
  elif [ "$ON" = 1 ] && [ -z "$WPID" ] && [ "$CAPPED" = 0 ]; then
    $WRITER --dir "$DIR" --rate-mbps "$RATE" --max-gb "$MAXGB" --parent-pid $$ >> "$LOG" 2>&1 &
    WPID=$!; WSTART=$(date +%s); say "COTENANT ON at feed $N (writer pid $WPID)"
  elif [ "$ON" = 0 ] && [ -n "$WPID" ]; then
    stop_writer; say "COTENANT OFF at feed $N"
  fi
  sleep 1
done
