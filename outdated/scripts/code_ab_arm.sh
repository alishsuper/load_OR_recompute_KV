#!/bin/bash
# CODE A/B — is the degraded Llama-2 arm OUR CODE or the MACHINE? (08-31 23:30, user's instruction:
# "we don't move forward until we understand the root cause".)
#
# Every degraded arm falls after the T26 merge (08-30 12:10); no arm before it was degraded. Three
# serving-path commits landed over the weekend and only three files differ between e610477 (08-29 03:16,
# the HEAD under which six consecutive fast arms ran) and HEAD: bounded_fs_tier.py, rlkv_engine_ext.py,
# bench_client.py. This runs ONE no-gate Llama-2 arm (2,400 requests, ~1 h) with those three files checked
# out at REF, samples the secondary-tier lookup wait at the same milestones the pair runners use, and
# restores HEAD on ANY exit path (trap). Config is the no-gate arm's, verbatim; the tier directory, the
# workload, the schedule and the geometry are identical, so the ONLY variable is the serving-path code.
#
# Reads: the wait TRAJECTORY, not one number. Good arms flatten or decline (gated_g11: 4.9 6.0 5.7 5.6);
# degraded arms climb monotonically (adaptive_c1: 3.1 6.4 9.6 12.0 13.7). If the old code is FAST, our own
# change caused it and the weekend's Llama-2 conclusions need re-checking; if the old code is SLOW too,
# the code is exonerated and the cause is the machine.
set -u
cd "$(dirname "$0")/.."
REF=${1:-e610477}; TAG=${2:-llama2_ab_old}; LIMIT=${3:-2400}
FILES="bounded_fs_tier.py rlkv_engine_ext.py bench_client.py"
LOG=logs/code_ab_${TAG}.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG
git diff --quiet -- $FILES || { say "REFUSING: serving-path files already differ from HEAD"; exit 1; }
pgrep -f 'vll[m] serv[e]' > /dev/null && { say "REFUSING: an engine is running"; exit 1; }
# 09-01 00:50: `git checkout -- $FILES` restores from the INDEX, and `git checkout $REF -- $FILES` stages
# the OLD versions there -- so that form would have "restored" the old code. HEAD must be named explicitly;
# it resets both the index and the working tree.
restore() { cd /home/alisher/RL_KV; git checkout HEAD -- $FILES 2>/dev/null; say "restored HEAD serving path: $(git status --porcelain -- $FILES | wc -l) files still modified (0 = clean)"; }
trap restore EXIT INT TERM
git checkout "$REF" -- $FILES || { say "checkout of $REF failed"; exit 1; }
say "=== CODE A/B: serving path at $REF ($(git log -1 --format=%h --date=short $REF)), arm $TAG, $LIMIT requests ==="
say "  files: $(for f in $FILES; do printf '%s@%s ' $f $(git log -1 --format=%h $REF -- $f); done)"
tools/cool_down.sh 45 1200 "$LOG"
.venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
PORT=8055
wait_now() {
  curl -s -m 5 "localhost:$PORT/metrics" 2>/dev/null | awk '
    $1 ~ /^vllm:kv_offload_lookup_async_delay_seconds_sum\{/   {s=$2}
    $1 ~ /^vllm:kv_offload_lookup_async_delay_seconds_count\{/ {c=$2}
    END {if (c > 0) printf "%.2f", s/c}'
}
( DONE=""; for i in $(seq 1 200); do sleep 60
    S=logs/serve_standard_lru_${TAG}.log; [ -f "$S" ] || continue
    N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
    for M in 600 1200 1800 2400; do
      case " $DONE " in *" $M "*) continue;; esac
      [ "$N" -ge "$M" ] || break
      DONE="$DONE $M"; W=$(wait_now); [ -n "$W" ] || continue
      echo "$M $W" >> logs/code_ab_waits_${TAG}.txt; say "  $TAG wait at $M requests: $W s/lookup"
    done
  done ) & WD=$!
: > logs/code_ab_waits_${TAG}.txt
env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 RLKV_LIMIT=$LIMIT \
  RLKV_MODEL=$PWD/models/llama-2-7b-hf \
  SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
  RLKV_FETCH_GATE_BYTES=0 \
  RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
  RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$TAG" \
  bash run_baseline.sh standard_lru $PORT \
  "$PWD/data/workload/hiloc4800L/requests.jsonl" \
  "$PWD/results/prefetch_ceiling/${TAG}.json" >> "logs/${TAG}.out" 2>&1
say "  $TAG exit $? — trajectory: $(tr '\n' ' ' < logs/code_ab_waits_${TAG}.txt)"
kill $WD 2>/dev/null
echo "=== CODE A/B COMPLETE ($TAG at $REF) ===" >> $LOG
