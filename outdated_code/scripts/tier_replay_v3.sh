#!/bin/bash
# T22 v3 — TIER-PATTERN REPLAY UNDER ENGINE CONTENTION (08-29 09:00; user's go 08:45: "queue T22 v3
# after the bandit pair").
#
# WHY. v1 (fio) and v2 (the tier's exact pattern, tools/tier_replay.py) both ran the Kingston FAST when
# alone: v2 held 3.3 GB/s mixed for 75 min at the same ~1,800-deep queue the arms show, where the arms
# get 1.5 GB/s (fast state) or 0.9 (slow state) from the same drive. The slow state therefore needs the
# engine. This run keeps the replay going WHILE an engine runs that moves KV between GPU and DRAM at
# full rate but never touches the SSD: vLLM's OWN TieringOffloadingSpec with a DRAM tier only (STOCK_TIER=1,
# no fs tier at all -- the config fixed in run_baseline.sh after the 08-28 04:23 unbounded-fs incident;
# verified by effect: no RLKV hook banner, data/ssd_tier stays empty). Phases, all in one session:
#   during -- replay + engine (from "server ready" until no vllm process remains);
#   after  -- replay alone for TAIL seconds once the engine is gone (the same-session alone reference).
# The arm itself banks as stock_dram_replay (its TTFT is the reverse-direction readout: does disk traffic
# cost a DRAM-only engine? compare with gpuonly_v4 6.67 s / bypass_v4c 6.85 s, other sessions); T11's
# clean stock number stays a separate, planned run.
#
# PRE-REGISTERED 2026-08-29 09:00, before it ran (tools/tier_replay.py analyze_phases):
#   * CONSISTENT: the replay's mixed throughput under the engine <= 2.0 GB/s (toward the arms' 1.5) and
#     back to >= 2.8 GB/s once the engine is gone => host-side contention on the shared data path.
#   * FALSIFIER: >= 3.0 GB/s under the engine (or >= 90% of the after level) => the engine's GPU<->CPU
#     data movement does not touch the drive's service; the next suspect is the tier's own I/O threads
#     inside the worker (GIL / scheduling / NUMA).
#   * PARTIAL (2.0..3.0) and INCONCLUSIVE (no recovery after) are reported as such, never upgraded.
#   * The verdict needs >= 30 min of steady replay windows under a live engine, else FAILED.
# Needs the GPU (one engine) and the disk to itself apart from that engine; holds the trim keeper;
# removes its 400 GB file set on exit. Never writes a false marker.
set -u
cd "$(dirname "$0")/.."
RUNTIME=${1:-14400}; SIZE_GB=${2:-400}; THREADS=${3:-32}; TAIL=${4:-900}
LOCK=logs/.tier_replay_v3.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate tier_replay_v3, exiting" >> logs/tier_replay_v3_chain.log; exit 0; }
LOG=logs/tier_replay_v3_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
DIR=data/tier_replay_v3; OUT=logs/tier_replay_v3; STOP=logs/.tier_replay_v3.stop
ARM=stock_dram_replay; PORT=8055; V='vllm '; B='bench_cl'
trap 'touch "$STOP"; rm -f logs/TRIM_HOLD; sleep 15; rm -rf "$DIR"; rm -f "$STOP"; rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG; rm -f "$STOP"; mkdir -p "$OUT"
temps() { tail -1 logs/nvme_temp.csv 2>/dev/null; }
Q=0
say "waiting for 5 quiet minutes (no engine)"
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done
FREE_GB=$(df -BG --output=avail / | tail -1 | tr -dc '0-9')
[ "$FREE_GB" -gt $((SIZE_GB + 200)) ] || { say "REFUSING: only ${FREE_GB} GB free on /"; echo "=== TIER REPLAY V3 FAILED: disk ===" >> $LOG; exit 1; }
touch logs/TRIM_HOLD
T=$(sudo -n /usr/sbin/fstrim -v / 2>>$LOG) && say "fstrim before the run: $T"
say "profile: $(powerprofilesctl get 2>/dev/null) (the keeper pins performance)"

T0=""; T1=""; RPID=""
start_replay() {
  nohup setsid .venv/bin/python tools/tier_replay.py --dir "$DIR" --footprint-gb "$SIZE_GB" --block-mb 8 --threads "$THREADS" \
      --read-ratio 0.5 --duration-s "$RUNTIME" --sample-s 10 --csv "$OUT/replay.csv" --stop-file "$STOP" > "$OUT/replay.out" 2>&1 &
  RPID=$!; say "replay started pid $RPID (footprint=${SIZE_GB}G threads=$THREADS nvme=$(temps))"
}

# run_arm ATTEMPT -> 0 arm finished (banked or not, engine was up), 2 engine never ready
run_arm() {
  local TRY=$1
  tools/reap_shm.sh >> $LOG 2>&1
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json"
  [ -f "logs/${ARM}.out" ] && mv "logs/${ARM}.out" "logs/${ARM}.out.attempt$((TRY-1))"
  say "=== $ARM START attempt $TRY (vLLM's own TieringOffloadingSpec, GPU+DRAM, no fs tier; nvme=$(temps)) ==="
  nohup setsid bash tools/idle_sampler.sh "$ARM" 250 > /dev/null 2>&1 &
  # stock_tier_control.sh's config verbatim (the T11 arm), preflight inside run_baseline.sh.
  # No SSD_BYTES and STOCK_TIER=1 => no secondary tier of any kind (run_baseline.sh, 08-28 fix).
  env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 STOCK_TIER=1 \
    RLKV_MODEL=$PWD/models/llama-2-7b-hf \
    DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$ARM" \
    bash run_baseline.sh standard_lru $PORT \
    "$PWD/data/workload/hiloc4800L/requests.jsonl" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1 &
  local ARMPID=$!
  # The engine must reach "server ready" (~25% of TP=2 starts wedge in cudagraph capture; 25 min cap).
  for i in $(seq 1 150); do
    grep -q 'server ready' "logs/${ARM}.out" 2>/dev/null && break
    kill -0 $ARMPID 2>/dev/null || break
    sleep 10
  done
  if ! grep -q 'server ready' "logs/${ARM}.out" 2>/dev/null; then
    say "  engine never ready (attempt $TRY) — reaping"; kill -TERM $ARMPID 2>/dev/null; sleep 5
    tools/reap_engine.sh >> $LOG 2>&1 || true; pkill -f "idle_sampler.sh $ARM" 2>/dev/null; sleep 30; return 2
  fi
  T0=$(date +%s); say "  engine ready at $T0 ($(date +%H:%M:%S)); replay starts now"
  start_replay
  ( LAST=-1; ST=0
    for i in $(seq 1 400); do sleep 60
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && ! pgrep -f "${V}serve" >/dev/null 2>&1; then
        say "  ORPHANED CLIENT on $ARM — ending the client"; pkill -TERM -f "${B}ient.py"; break; fi
      S=logs/serve_standard_lru_${ARM}.log; [ -f "$S" ] || continue
      N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 8 ] && { say "  $ARM STALLED 8 min"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi; LAST=$N
    done ) & local WD=$!
  wait $ARMPID; local RC=$?
  kill $WD 2>/dev/null; pkill -f "idle_sampler.sh $ARM" 2>/dev/null
  for i in $(seq 1 30); do pgrep -f "${V}serve" >/dev/null 2>&1 || break; sleep 10; done
  pgrep -f "${V}serve" >/dev/null 2>&1 && { say "  engine still up after the runner — reaping"; tools/reap_engine.sh >> $LOG 2>&1 || true; }
  T1=$(date +%s); say "  $ARM exit $RC; engine gone at $T1 ($(date +%H:%M:%S)); nvme=$(temps)"
  # VERIFY BY EFFECT: stock spec, none of our hooks, nothing written to the tier directory.
  say "  STOCK_TIER banner: $(grep -c 'STOCK_TIER' logs/${ARM}.out 2>/dev/null); RLKV hooks present (MUST be 0): $(grep -c 'SYNC LOOKUP ACTIVE\|RLKV-SSD tier\|CONGESTION-GATED' logs/serve_standard_lru_${ARM}.log 2>/dev/null); tier dir: $(du -sh data/ssd_tier 2>/dev/null | cut -f1) (expect 0)"
  [ -s "results/prefetch_ceiling/${ARM}.json" ] && say "  BANKED $ARM" || say "  $ARM did NOT bank (the replay readout stands on its own if >= 30 min ran under the engine)"
  return 0
}

RC=2
for TRY in 1 2; do run_arm $TRY; RC=$?; [ "$RC" = 0 ] && break; done
if [ "$RC" != 0 ]; then
  say "engine never came up in two attempts; no replay ran"
  echo "=== TIER REPLAY V3 FAILED: engine never ready ===" >> $LOG
  echo "ARM_FAILED tier_replay_v3 $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
  exit 1
fi

say "engine gone; replay continues alone for ${TAIL}s (the same-session reference)"
sleep "$TAIL"
touch "$STOP"
for i in $(seq 1 12); do kill -0 $RPID 2>/dev/null || break; sleep 10; done
kill -0 $RPID 2>/dev/null && { say "replay did not stop on the stop file — TERM"; kill -TERM $RPID 2>/dev/null; sleep 5; }
say "replay ended (nvme=$(temps)); analysis over engine window $T0..$T1"
if [ -s "$OUT/replay.csv" ]; then
  .venv/bin/python tools/tier_replay.py --analyze "$OUT/replay.csv" --engine-window "$T0" "$T1" >> $LOG 2>&1
  DN=$(grep -oE 'V3 DURING_N=[0-9]+' $LOG | tail -1 | cut -d= -f2)
  # sar's view of the same window, the instrument that separated the arms (10-min samples).
  LC_ALL=C sar -dp -f /var/log/sysstat/sa$(date +%d) -s "$(date -d @$T0 +%H:%M:%S)" -e "$(date -d @$T1 +%H:%M:%S)" 2>/dev/null \
    | awk '$NF=="nvme0n1" && $1 ~ /^[0-9]/ {a+=$8; q+=$7; r+=$3; w+=$4; c++} END {if (c) printf "  sar during the engine: n=%d rkB/s %.0f wkB/s %.0f aqu-sz %.0f await %.0f ms\n", c, r/c, w/c, q/c, a/c}' >> $LOG
  if [ "${DN:-0}" -ge 180 ]; then
    echo "=== TIER REPLAY V3 COMPLETE ===" >> $LOG
  else
    echo "=== TIER REPLAY V3 FAILED: only ${DN:-0} steady windows under the engine (need 180) ===" >> $LOG
    echo "ARM_FAILED tier_replay_v3 $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
  fi
else
  echo "=== TIER REPLAY V3 FAILED: no replay csv ===" >> $LOG
  echo "ARM_FAILED tier_replay_v3 $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
