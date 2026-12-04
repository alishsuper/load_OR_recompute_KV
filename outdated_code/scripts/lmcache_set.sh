#!/bin/bash
# LMCACHE 3-ARM SET AT EQUAL LENGTH (goal 4) — removes the caveat on R5.
#
# WHY. The banked LMCache result (lm_cpuonly -> lm_disk +190 ms t=2.4; disk -> disk+gate -557
# t=-6.8; cpu-only -> gated disk -367 t=-14.1) compares two 1,000-request arms against the
# first 1,000 requests of a 4,800-request arm. The pairing gate flags the length mismatch and a
# reviewer would too. This re-runs all three at 1,000 requests, back to back, same session.
#
# CONFIG. Verbatim from scripts/lmcache_probe.sh (LMCache 0.5.3 on its own venv, port 8056,
# cpu tier 16 GB/worker, MemoryMax 120G, disk 800 GB at data/lmcache_disk, our gate installed
# through lmcache_hook/ as a sitecustomize; nothing in the LMCache package is modified).
#
# PRE-REGISTERED 2026-08-27 20:20, before the arms ran: same signs as banked -- disk tier
# COSTS vs cpu-only (t > 2), gate RECOVERS it (t < -2), gated disk BEATS cpu-only (t < -2).
# FALSIFIER: gated disk does not beat cpu-only at t < -2 => R5 is stated as "recovers the
# disk tier's cost" only, not as "gated disk beats no disk".
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.lmcache_set.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate lmcache_set, exiting" >> logs/lmcache_set_chain.log; exit 0; }
LOG=logs/lmcache_set_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
trap 'rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG

hard_teardown() {
  tools/reap_engine.sh >> $LOG 2>&1 || true
  pkill -9 -f 'from multiprocessing.spawn' 2>/dev/null; sleep 10
  for i in $(seq 1 30); do
    BUSY=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null | wc -l)
    [ "$BUSY" = "0" ] && return 0; sleep 10
  done
  say "  WARNING: GPUs still busy after teardown -- refusing to start another engine"; return 1
}

LM_CPU_GB=16; LM_REQS=1000; LM_MEM_MAX=120G
MODEL=$PWD/models/llama-2-7b-hf
V='vllm '; B='bench_cl'

start_arm() { # tag disk_on extra_env
  local ARM=$1 DISK=$2 EXTRA=${3:-}
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 60
  tools/reap_shm.sh >> $LOG 2>&1
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; return 1; }
  .venv/bin/python3 tools/check_mem_budget.py --cpu-gb "$LM_CPU_GB" --tp 2 >> $LOG 2>&1 \
    || { say "MEM BUDGET REFUSED for $ARM -- not starting"; return 1; }
  rm -rf data/lmcache_disk; mkdir -p data/lmcache_disk
  local SL=logs/serve_lmcache_${ARM}.log
  echo "=== $ARM START $(date +%H:%M) (nvme=$(tail -1 logs/nvme_temp.csv 2>/dev/null)) ===" >> $LOG
  env PYTHONHASHSEED=0 LMCACHE_LOCAL_CPU=True LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB \
    VLLM_USE_FLASHINFER_SAMPLER=0 \
    PYTHONPATH="$PWD/lmcache_hook" $EXTRA \
    $( [ "$DISK" = "1" ] && echo "LMCACHE_LOCAL_DISK=file://$PWD/data/lmcache_disk/ LMCACHE_MAX_LOCAL_DISK_SIZE=400" ) \
    nohup systemd-run --user --scope --quiet --unit=rlkv-lm2-${ARM} \
      -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
      .venv_lmcache/bin/vllm serve "$MODEL" \
      --port 8056 --max-model-len 8192 --gpu-memory-utilization 0.90 \
      --max-num-seqs 4 --kv-cache-memory-bytes 17179869184 \
      --tensor-parallel-size 2 --scheduling-policy priority \
      --kv-transfer-config '{"kv_connector":"LMCacheConnectorV1","kv_role":"kv_both"}' \
      > "$SL" 2>&1 &
  local SRV=$! LAST_SZ=0 STUCK=0
  for i in $(seq 1 150); do
    grep -q "Application startup complete" "$SL" 2>/dev/null && break
    local SZ; SZ=$(stat -c%s "$SL" 2>/dev/null || echo 0)
    if [ "$SZ" = "$LAST_SZ" ]; then STUCK=$((STUCK+1)); else STUCK=0; fi; LAST_SZ=$SZ
    [ "$STUCK" -ge 30 ] && { say "  $ARM: log frozen 5 min -> wedged"; break; }
    sleep 10
  done
  grep -q "Application startup complete" "$SL" || return 7
  say "$ARM engine up"
  ( LAST=-1; ST=0
    for i in $(seq 1 300); do sleep 300
      N=$(grep -c "200 OK" "$SL" 2>/dev/null || echo 0)
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 3 ] && { say "  $ARM WEDGED"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi; LAST=$N
    done ) & local WD=$!
  RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json RLKV_CHECKPOINT_EVERY=200 \
  .venv/bin/python3 bench_client.py \
    --requests "$PWD/data/workload/hiloc4800L/requests.jsonl" \
    --base http://localhost:8056 --model "$MODEL" \
    --rate 0.10 --burst 1 --concurrency 8 --label lmcache --limit $LM_REQS \
    --out "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "$ARM client exit $?"
  kill $WD 2>/dev/null; kill -TERM $SRV 2>/dev/null; sleep 20; hard_teardown
  [ -s "results/prefetch_ceiling/${ARM}.json" ]
}

run() { # tag disk_on extra_env
  for ATTEMPT in 1 2 3; do
    start_arm "$@" && { say "  BANKED $1"; return 0; }
    say "$1 attempt $ATTEMPT failed; teardown then retry"
    hard_teardown || { say "$1 ABORTING: could not free the GPUs"; return 1; }
  done
  say "$1 GAVE UP after 3 attempts"; return 1
}

run lm2_cpuonly    0
run lm2_disk       1
run lm2_disk_gated 1 "RLKV_LMCACHE_GATE_BYTES=268435456"
# VERIFY BY EFFECT: the gated arm must show the hook's banner in its serve log.
say "  gate hook in lm2_disk_gated: $(grep -ciE 'RLKV.*gate' logs/serve_lmcache_lm2_disk_gated.log 2>/dev/null) banner line(s)"

if [ -s results/prefetch_ceiling/lm2_cpuonly.json ] && [ -s results/prefetch_ceiling/lm2_disk.json ] && [ -s results/prefetch_ceiling/lm2_disk_gated.json ]; then
  say "analysis"
  .venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, math, statistics as st
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def pair(a,b,lab):
    A,B=rows(a),rows(b); c=sorted(set(A)&set(B)); d=[B[i]-A[i] for i in c]; m=st.mean(d); se=st.stdev(d)/math.sqrt(len(c))
    print(f"  {lab:<44}{m*1000:>+7.0f} +/- {se*1000:<4.0f} t={m/se:>+5.1f} n={len(c)}")
    return m/se
print("LMCACHE SET, equal length (1,000 each, same session). second minus first; NEGATIVE = second arm faster")
t1=pair("lm2_cpuonly","lm2_disk","cpu-only -> +disk tier   (disk COSTS if >0)")
t2=pair("lm2_disk","lm2_disk_gated","disk -> disk + OUR GATE  (gate recovers if <0)")
t3=pair("lm2_cpuonly","lm2_disk_gated","cpu-only -> gated disk   (gated beats no-disk if <0)")
print("  pre-registered: t1>2, t2<-2, t3<-2.", "FALSIFIER TRIPPED: gated disk does not beat cpu-only" if not t3 < -2 else "all three signs as banked")
PY
  for p in lm2_cpuonly:lm2_disk lm2_disk:lm2_disk_gated; do
    PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py results/prefetch_ceiling/${p%%:*}.json results/prefetch_ceiling/${p##*:}.json >> $LOG 2>&1
  done
  rm -rf data/lmcache_disk; say "lmcache_disk removed after the set (08-28: a 696 GB leftover squeezed the next tier arm to 392 GB free)"
echo "=== LMCACHE SET COMPLETE ===" >> $LOG
else
  echo "=== LMCACHE SET FAILED: an arm did not bank ===" >> $LOG
  echo "ARM_FAILED lmcache_set $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
