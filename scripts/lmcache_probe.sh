#!/bin/bash
# LMCACHE FETCH-COST PROBE (goal 4): does LMCache's disk tier sit on the wrong side of the
# fetch-vs-recompute line on MHA, like vLLM's stack does?
#   lm_cpuonly : LMCache GPU + CPU (65 GB), no disk            [baseline]
#   lm_disk    : LMCache GPU + CPU (65 GB) + local disk 400 GB [the probe]
# Same workload/schedule/geometry as the Llama v4 set; Llama-2-7B TP=2, conc 8 / 4 slots.
# Pre-registered (08-24 08:20): on MHA the disk tier makes TTFT WORSE (its hits cost more
# than recompute) -> claim 1's gate, applied to LMCache, is a measured SOTA improvement.
# DISCLOSURES: lmcache 0.5.3 on ITS OWN vLLM 0.27.1 (in-pair comparison only; never compare
# against our 0.26 arms) and no compiled c_ops kernels on this box (no nvcc) — pure-Python
# fallback; disk I/O path unaffected, CPU-side ops slower in BOTH arms equally.
set -u
cd /home/alisher/RL_KV
LOG=logs/lmcache_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG
say "waiting for the fetch-gate arms (method claim runs first)"
for i in $(seq 1 400); do
  grep -q "FETCH GATE ANALYSIS COMPLETE" logs/fetch_gate_chain.log 2>/dev/null && break
  sleep 120
done
say "starting LMCache probe"

MODEL=$PWD/models/llama-2-7b-hf
run() { # tag disk_on
  ARM=$1; DISK=$2
  V='vllm '; while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 60
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
  rm -rf data/lmcache_disk; mkdir -p data/lmcache_disk
  SL=logs/serve_lmcache_${ARM}.log
  echo "=== $ARM START $(date +%H:%M) ===" >> $LOG
  env LMCACHE_LOCAL_CPU=True LMCACHE_MAX_LOCAL_CPU_SIZE=65 \
    $( [ "$DISK" = "1" ] && echo "LMCACHE_LOCAL_DISK=file://$PWD/data/lmcache_disk/ LMCACHE_MAX_LOCAL_DISK_SIZE=400" ) \
    nohup .venv_lmcache/bin/vllm serve "$MODEL" \
      --port 8056 --max-model-len 8192 --gpu-memory-utilization 0.90 \
      --max-num-seqs 4 --kv-cache-memory-bytes 17179869184 \
      --tensor-parallel-size 2 --scheduling-policy priority \
      --kv-transfer-config '{"kv_connector":"LMCacheConnectorV1","kv_role":"kv_both"}' \
      > "$SL" 2>&1 &
  SRV=$!
  for i in $(seq 1 90); do grep -q "Application startup complete" "$SL" 2>/dev/null && break; sleep 10; done
  grep -q "Application startup complete" "$SL" || { say "$ARM ENGINE FAILED TO START"; kill $SRV 2>/dev/null; exit 1; }
  say "$ARM engine up"
  ( LAST=-1; ST=0
    for i in $(seq 1 300); do sleep 300
      N=$(grep -c "200 OK" "$SL" 2>/dev/null || echo 0)
      if pgrep -f 'bench_client.py' >/dev/null 2>&1 && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); say "  watchdog strike $ST at n=$N"
        [ "$ST" -ge 3 ] && { say "  WEDGED"; pkill -TERM -f 'bench_client.py'; ST=0; }
      else ST=0; fi; LAST=$N
    done ) & WD=$!
  RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json RLKV_CHECKPOINT_EVERY=200 \
  .venv/bin/python3 bench_client.py \
    --requests "$PWD/data/workload/hiloc4800L/requests.jsonl" \
    --base http://localhost:8056 --model "$MODEL" \
    --rate 0.10 --burst 1 --concurrency 8 --label lmcache \
    --out "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "$ARM client exit $?"
  kill $WD 2>/dev/null
  kill -TERM $SRV 2>/dev/null; sleep 20; pkill -f "${V}serve" 2>/dev/null
  if [ ! -s "results/prefetch_ceiling/${ARM}.json" ] && [ -s "results/prefetch_ceiling/${ARM}.json.partial.json" ]; then
    .venv/bin/python -c "
import json, statistics as st
rows=json.load(open('results/prefetch_ceiling/${ARM}.json.partial.json'))['results']
ok=[r for r in rows if r.get('error') is None and r.get('ttft') is not None]
json.dump({'summary':{'label':'lmcache','n_requests':len(rows),'n_ok':len(ok),
  'ttft_mean':st.mean([r['ttft'] for r in ok]),'SALVAGED':True},'results':rows},
  open('results/prefetch_ceiling/${ARM}.json','w'))" >> $LOG 2>&1
  fi
}

run lm_cpuonly 0
run lm_disk    1

say "analysis"
.venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, statistics as st, math
def load(a):
    d=json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"]
    return {r["index"]:r["ttft"] for r in d if not r.get("error")}
b=load("lm_cpuonly"); t=load("lm_disk"); c=sorted(set(b)&set(t))
dl=[b[i]-t[i] for i in c]; m=st.mean(dl); se=st.stdev(dl)/math.sqrt(len(dl))
print(f"LMCACHE PROBE (Llama MHA, lmcache 0.5.3 / vllm 0.27.1, no c_ops): n={len(c)}")
print(f"  cpuonly={st.mean(b[i] for i in c):.3f}s  +disk={st.mean(t[i] for i in c):.3f}s")
print(f"  disk-tier effect: {-m*1000:+.0f}ms per request (negative = disk tier HURTS)  t={-m/se:.1f}")
print(f"  vLLM-stack reference (our engine): SSD tier costs 3,865 ms on MHA / pays 1,434 ms on GQA")
PY
PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py results/prefetch_ceiling/lm_cpuonly.json results/prefetch_ceiling/lm_disk.json >> $LOG 2>&1
echo "=== LMCACHE PROBE COMPLETE ===" >> $LOG
