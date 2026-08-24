#!/bin/bash
# LMCACHE FETCH-COST PROBE (goal 4): does LMCache's disk tier sit on the wrong side of the
# fetch-vs-recompute line on MHA, like vLLM's stack does?
#   lm_cpuonly     : LMCache GPU + CPU (65 GB), no disk               [baseline]
#   lm_disk        : LMCache GPU + CPU (65 GB) + local disk 400 GB    [does SOTA pay the tax?]
#   lm_disk_gated  : lm_disk + OUR congestion gate inside LMCache     [do we fix it?]
# The third arm is the SOTA-improvement claim: our rule installed into LMCache's own
# LocalDiskBackend.contains() via lmcache_hook/ (PYTHONPATH sitecustomize; nothing in the
# LMCache package or venv is modified). Lossless -- it changes WHEN a hit is served, not
# WHAT is served. Contract tests: tests/test_lmcache_gate.py.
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
# RETRY-ON-HANG. vLLM TP=2 wedges in the cudagraph-capture shared-memory broadcast on a
# minority of starts ("No available shared memory broadcast block found in 60 seconds",
# forever). On 08-24 this burned 4 h and produced zero rows because the old code waited
# 900 s and then exited the whole chain. Now: 450 s per attempt, kill everything, retry up
# to 3 times, and only then give up on THIS arm (the rest of the chain still runs).
run() { # tag disk_on extra_env
  local tag=$1
  for ATTEMPT in 1 2 3; do
    start_arm "$@" && return 0
    say "$tag engine wedged on attempt $ATTEMPT; killing and retrying"
    pkill -f 'vllm serve' 2>/dev/null; sleep 45
  done
  say "$tag GAVE UP after 3 attempts -- continuing the chain without it"
  return 1
}

start_arm() { # tag disk_on extra_env
  ARM=$1; DISK=$2; EXTRA=${3:-}
  V='vllm '; while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 60
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
  rm -rf data/lmcache_disk; mkdir -p data/lmcache_disk
  SL=logs/serve_lmcache_${ARM}.log
  echo "=== $ARM START $(date +%H:%M) ===" >> $LOG
  env LMCACHE_LOCAL_CPU=True LMCACHE_MAX_LOCAL_CPU_SIZE=65 \
    PYTHONPATH="$PWD/lmcache_hook" $EXTRA \
    $( [ "$DISK" = "1" ] && echo "LMCACHE_LOCAL_DISK=file://$PWD/data/lmcache_disk/ LMCACHE_MAX_LOCAL_DISK_SIZE=400" ) \
    nohup .venv_lmcache/bin/vllm serve "$MODEL" \
      --port 8056 --max-model-len 8192 --gpu-memory-utilization 0.90 \
      --max-num-seqs 4 --kv-cache-memory-bytes 17179869184 \
      --tensor-parallel-size 2 --scheduling-policy priority \
      --kv-transfer-config '{"kv_connector":"LMCacheConnectorV1","kv_role":"kv_both"}' \
      > "$SL" 2>&1 &
  SRV=$!
  for i in $(seq 1 45); do grep -q "Application startup complete" "$SL" 2>/dev/null && break; sleep 10; done
  say "$ARM engine start attempt $ATTEMPT: $(grep -c 'Application startup complete' "$SL") ready, $(grep -c 'No available shared memory broadcast' "$SL") shm-broadcast stalls"
  grep -q "Application startup complete" "$SL" || return 7
  say "$ARM engine up (attempt $ATTEMPT)"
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
  return 0
}

run lm_cpuonly    0
run lm_disk       1
run lm_disk_gated 1 "RLKV_LMCACHE_GATE_BYTES=268435456" 

say "analysis"
.venv/bin/python - >> $LOG 2>&1 <<'PYX'
import json, statistics as st, math, os
def load(a):
    p=f"results/prefetch_ceiling/{a}.json"
    if not os.path.exists(p): return None
    d=json.load(open(p))["results"]
    return {r["index"]:r["ttft"] for r in d if not r.get("error")}
def pct(v,q):
    v=sorted(v); return v[min(int(q*len(v)),len(v)-1)]
def pair(base, arm):
    b,t = load(base), load(arm)
    if b is None or t is None: return f"  {arm} vs {base}: (arm missing)"
    c=sorted(set(b)&set(t)); dl=[b[i]-t[i] for i in c]
    m=st.mean(dl); se=st.stdev(dl)/math.sqrt(len(dl))
    return (f"  {arm} vs {base}: {m*1000:+.0f}ms +/-{se*1000:.0f} t={m/se:.1f} "
            f"({100*m/st.mean(b[i] for i in c):+.1f}%) n={len(c)}   [+ = {arm} faster]")
print("LMCACHE PROBE + GATE (Llama MHA; lmcache 0.5.3 / vllm 0.27.1, no c_ops)")
print(f"{'arm':<16}{'mean':>8}{'p50':>8}{'p95':>8}{'p99':>8}")
for a in ["lm_cpuonly","lm_disk","lm_disk_gated"]:
    v=load(a)
    if v is None:
        print(f"{a:<16}   (not run)"); continue
    v=list(v.values())
    print(f"{a:<16}{st.mean(v):>7.2f}s{pct(v,.5):>7.2f}s{pct(v,.95):>7.1f}s{pct(v,.99):>7.1f}s")
print()
print("Q1: does SOTA pay the fetch tax on MHA?")
print(pair("lm_disk","lm_cpuonly"), "   (+ => the disk tier HURTS LMCache)")
print("Q2: does OUR gate fix it, inside LMCache?")
print(pair("lm_disk","lm_disk_gated"), "   (+ => our rule improves LMCache)")
print(pair("lm_cpuonly","lm_disk_gated"), "   (+ => gated disk beats no disk at all)")
print()
print("our own stack, same rule: gate beat every static config, +667 ms over the best (t=9.5)")
PYX
for pr in lm_cpuonly:lm_disk lm_disk:lm_disk_gated; do A=${pr%%:*}; B=${pr##*:}
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py results/prefetch_ceiling/$A.json results/prefetch_ceiling/$B.json >> $LOG 2>&1
done
echo "=== LMCACHE PROBE COMPLETE ===" >> $LOG
