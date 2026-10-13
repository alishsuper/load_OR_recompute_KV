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
#   usage: tools/cotenant_phases.sh FEED LOG DIR [PHASE_REQS=250] [MAX_GB=1500]
FEED=${1:?feed}; LOG=${2:?log}; DIR=${3:?writer dir}; PH=${4:-250}; MAXGB=${5:-1500}
case "$DIR" in /mnt/tier/*|/tmp/*|/home/*) ;; *) echo "refusing writer dir '$DIR'"; exit 2;; esac
cd "$(dirname "$0")/.." || exit 1
mkdir -p "$DIR"
WPID=""; CAPPED=0; CAPPED_PHASE=-1
say() { echo "$(date '+%H:%M:%S') $*" >> "$LOG"; }
stop_writer() { if [ -n "$WPID" ]; then kill -TERM "$WPID" 2>/dev/null; wait "$WPID" 2>/dev/null; WPID=""; fi; }
finish() { trap - TERM INT EXIT; stop_writer; find "${DIR:?}" -mindepth 1 -delete 2>/dev/null; say "DRIVER END"; exit 0; }
trap finish TERM INT EXIT
say "DRIVER START phase_reqs=$PH max_gb_per_start=$MAXGB feed=$FEED dir=$DIR"
while true; do
  N=$(wc -l < "$FEED" 2>/dev/null || echo 0); N=${N:-0}
  PHI=$(( N / PH )); ON=$(( PHI % 2 ))
  [ "$CAPPED" = 1 ] && [ "$PHI" != "$CAPPED_PHASE" ] && CAPPED=0          # a new phase: a fresh writer may start
  if [ -n "$WPID" ] && ! kill -0 "$WPID" 2>/dev/null; then
    wait "$WPID" 2>/dev/null; WPID=""; CAPPED=1; CAPPED_PHASE=$PHI; say "WRITER STOPPED BY ITSELF at feed $N (its cap) -- not restarted in this phase"
  fi
  if [ "$ON" = 1 ] && [ -z "$WPID" ] && [ "$CAPPED" = 0 ]; then
    .venv/bin/python3 tools/cotenant_probe.py writer --dir "$DIR" --rate-mbps max --max-gb "$MAXGB" --parent-pid $$ >> "$LOG" 2>&1 &
    WPID=$!; say "COTENANT ON at feed $N (writer pid $WPID)"
  elif [ "$ON" = 0 ] && [ -n "$WPID" ]; then
    stop_writer; say "COTENANT OFF at feed $N"
  fi
  sleep 1
done
