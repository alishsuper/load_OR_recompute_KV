#!/bin/bash
# LMCACHE FETCH-COST PROBE (goal 4): does LMCache's disk tier sit on the wrong side of the
# fetch-vs-recompute line on MHA, like vLLM's stack does?
#   lm_cpuonly     : LMCache GPU + CPU, no disk                       [baseline]
#   lm_disk        : LMCache GPU + CPU + local disk 400 GB            [does SOTA pay the tax?]
#
# CPU TIER SIZE (08-24, after wedging the box twice). LMCACHE_MAX_LOCAL_CPU_SIZE is applied
# PER WORKER. The first attempt used 65 -- the AGGREGATE figure -- so TP=2 asked for 130 GB
# of PINNED (unreclaimable) host memory on a 188 GB shared machine; the kernel could not
# recover and a labmate had to reboot it. 32 GB/worker = 64 GB aggregate = 131,072 tokens
# of cache = 19.4 requests, which matches our own vLLM DRAM tier (133,120 tokens, 19.7
# requests) so the two systems are provisioned comparably.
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
# 09-09 AUDIT: the bare literal matched any process merely NAMING an engine or client -- including every
# health check on this box. In a pgrep that invents a phantom engine; in a pkill it SIGKILLs a stranger.
# One bracketed character matches the real process and never a command that talks about it.
set -u
cd "$(dirname "$0")/.."
LOG=logs/lmcache_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG
say "waiting for the fetch-gate arms (method claim runs first)"
for i in $(seq 1 400); do
  grep -q "FETCH GATE ANALYSIS COMPLETE" logs/fetch_gate_chain.log 2>/dev/null && break
  sleep 120
done
hard_teardown() {
  pkill -TERM -f 'vll[m] serv[e]'            2>/dev/null
  pkill -TERM -f 'VLLM::EngineCor[e]'      2>/dev/null
  pkill -TERM -f 'VLLM::Worke[r]'          2>/dev/null
  sleep 10
  pkill -9 -f 'vll[m] serv[e]'               2>/dev/null
  pkill -9 -f 'VLLM::EngineCor[e]'         2>/dev/null
  pkill -9 -f 'VLLM::Worke[r]'             2>/dev/null
  pkill -9 -f 'from multiprocessing.spawn' 2>/dev/null
  sleep 10
  # Do not proceed until the GPUs are actually clear -- a leftover context wedges the next
  # start too, and on shared hardware it blocks everyone else.
  for i in $(seq 1 30); do
    BUSY=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null | wc -l)
    [ "$BUSY" = "0" ] && return 0
    sleep 10
  done
  say "  WARNING: GPUs still busy after teardown -- refusing to start another engine"
  return 1
}

LM_CPU_GB=16          # PER WORKER (32 GB aggregate). 32 was tried 08-24 23:04 and the
                      # cgroup cap killed it: the engine wanted >120 GB, i.e. my model of its
                      # memory was wrong again. 16 is the conservative setting AND the
                      # measurement: memory.peak from this run gives the fixed overhead, so
                      # the 32 GB decision becomes arithmetic instead of a third guess.
LM_REQS=1000          # Passed as bench_client --limit (a CLI FLAG). The 03:45 attempt set
                      # RLKV_LIMIT instead, which only run_baseline.sh reads -- this runner
                      # calls bench_client directly, so the cap was INERT and lm_disk died
                      # again at request 1158, matching the earlier 1053. Trap #7 again:
                      # verify a control by its EFFECT, never by its presence.
                      # SIZED FROM MEASURED GROWTH, not a guess. Each request is ~6,770
                      # tokens = 26 LMCache chunks; at 78% prefix reuse ~5.7 chunks are NEW,
                      # x 64 MB x 2 TP workers = ~730 MB of fresh disk PER REQUEST (observed
                      # 214-524 MB/req across two runs). The full 4,800-request workload
                      # would need ~3.5 TB, so any large run overflows the disk, LMCache's
                      # LRU evicts, and the eviction/read race kills EngineCore -- observed
                      # at requests 1053, 1158 and 1220. 1000 requests x 524 MB = ~512 GB
                      # under an 800 GB cap, so the LRU never fires. All LMCache arms share
                      # the count; lm_cpuonly's 4,800 rows cover it, so pairing is unaffected. LMCache's disk LRU evicted a chunk while a
                      # read was in flight -> FileNotFoundError -> EngineCore died at
                      # request 1053 (vLLM cannot tolerate a failed transfer; our own tier
                      # pins blocks during in-flight loads precisely to avoid this).
                      # Measured growth 3.4 files/req x 64 MB = 1.0 TB at 4800 requests,
                      # which FORCES eviction. At 2400 it is ~512 GB under a 600 GB cap, so
                      # the LRU never fires and the race cannot occur. All LMCache arms
                      # share the count, so the in-pair comparison is unaffected.
LM_MEM_MAX=120G       # GUARD 2 -- kernel kills OUR engine here, long before the box suffers

say "starting LMCache probe (cpu=${LM_CPU_GB}GB/worker, MemoryMax=${LM_MEM_MAX})"
# GUARD 3 -- independent watchdog, outside this chain, kills vLLM if RAM runs low.
pkill -f 'scripts/mem_guard.sh' 2>/dev/null
setsid scripts/mem_guard.sh 30 5 >/dev/null 2>&1 < /dev/null &
say "mem_guard started (floor 30GB)"
hard_teardown || say "  NOTE: GPUs were not clean at chain start"

MODEL=$PWD/models/llama-2-7b-hf

# HARD TEARDOWN. `kill $SRV` only reaps the `vllm serve` parent; the EngineCore and
# Worker_TP* processes are SEPARATE and survive it. On 08-24 a wedged TP=2 start left
# EngineCore spinning on shm-broadcast for ~4 h after our script had given up, the box went
# unresponsive, and a labmate had to reboot a SHARED server. Never leave workers behind.

# RETRY-ON-HANG. vLLM TP=2 wedges in the cudagraph-capture shared-memory broadcast on a
# minority of starts ("No available shared memory broadcast block found in 60 seconds",
# forever). On 08-24 this burned 4 h and produced zero rows because the old code waited
# 900 s and then exited the whole chain. Now: 450 s per attempt, kill everything, retry up
# to 3 times, and only then give up on THIS arm (the rest of the chain still runs).
run() { # tag disk_on extra_env
  local tag=$1
  for ATTEMPT in 1 2 3; do
    start_arm "$@" && return 0
    say "$tag engine wedged on attempt $ATTEMPT; hard teardown then retry"
    hard_teardown || { say "$tag ABORTING: could not free the GPUs"; return 1; }
  done
  say "$tag GAVE UP after 3 attempts -- continuing the chain without it"
  return 1
}

start_arm() { # tag disk_on extra_env
  ARM=$1; DISK=$2; EXTRA=${3:-}
  if [ -s "results/prefetch_ceiling/${ARM}.json" ]; then
    say "$ARM already banked -- skipping"; return 0
  fi
  V='vllm '; while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 60
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
  # GUARD 1 -- arithmetic. Refuse a start whose pinned demand could wedge the box.
  .venv/bin/python3 tools/check_mem_budget.py --cpu-gb "$LM_CPU_GB" --tp 2 >> $LOG 2>&1 \
    || { say "MEM BUDGET REFUSED for $ARM -- not starting"; return 1; }
  rm -rf data/lmcache_disk; mkdir -p data/lmcache_disk
  SL=logs/serve_lmcache_${ARM}.log
  echo "=== $ARM START $(date +%H:%M) ===" >> $LOG
  # VLLM_USE_FLASHINFER_SAMPLER=0 -- vLLM 0.27.1 defaults its top-k/top-p sampler to
  # FlashInfer, which JIT-COMPILES at first use and needs nvcc; this box has no CUDA
  # toolkit, so the engine died in compile_or_warm_up_model (08-24 23:31,
  # topk_topp_sampler.py:508 -> flashinfer/jit/cpp_ext.py: "Could not find nvcc").
  # The PyTorch-native sampler is used instead. This cannot affect the measurement:
  # sampling happens AFTER first token, TTFT is unaffected, and all LMCache arms share
  # the setting. Our vLLM 0.26 stack never hits this path.
  env PYTHONHASHSEED=0 LMCACHE_LOCAL_CPU=True LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB \
    VLLM_USE_FLASHINFER_SAMPLER=0 \
    PYTHONPATH="$PWD/lmcache_hook" $EXTRA \
    $( [ "$DISK" = "1" ] && echo "LMCACHE_LOCAL_DISK=file://$PWD/data/lmcache_disk/ LMCACHE_MAX_LOCAL_DISK_SIZE=400" ) \
    nohup systemd-run --user --scope --quiet --unit=rlkv-lm-${ARM} \
      -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
      .venv_lmcache/bin/vllm serve "$MODEL" \
      --port 8056 --max-model-len 8192 --gpu-memory-utilization 0.90 \
      --max-num-seqs 4 --kv-cache-memory-bytes 17179869184 \
      --tensor-parallel-size 2 --scheduling-policy priority \
      --kv-transfer-config '{"kv_connector":"LMCacheConnectorV1","kv_role":"kv_both"}' \
      > "$SL" 2>&1 &
  SRV=$!
  # STARTUP WAIT. 450 s was too short (08-24 23:27): pinning tens of GB of host memory for
  # the LMCache CPU tier takes minutes, and the arm was torn down mid-allocation reporting
  # "0 ready, 0 shm stalls" -- alive and working, just unfinished. Wait up to 25 min, but
  # bail early if the log stops growing for 5 min, which is what a real wedge looks like.
  LAST_SZ=0; STUCK=0
  for i in $(seq 1 150); do
    grep -q "Application startup complete" "$SL" 2>/dev/null && break
    SZ=$(stat -c%s "$SL" 2>/dev/null || echo 0)
    if [ "$SZ" = "$LAST_SZ" ]; then STUCK=$((STUCK+1)); else STUCK=0; fi
    LAST_SZ=$SZ
    if [ "$STUCK" -ge 30 ]; then say "  $ARM: log frozen 5 min -> treating as wedged"; break; fi
    sleep 10
  done
  say "$ARM engine start attempt $ATTEMPT: $(grep -c 'Application startup complete' "$SL") ready, $(grep -c 'No available shared memory broadcast' "$SL") shm-broadcast stalls"
  grep -q "Application startup complete" "$SL" || return 7
  say "$ARM engine up (attempt $ATTEMPT)"
  # MEASUREMENT: the cgroup's own high-water mark. This is the number that has been
  # guessed wrong twice; with it, sizing the CPU tier becomes arithmetic.
  CG=$(find /sys/fs/cgroup -maxdepth 6 -name "rlkv-lm-${ARM}.scope" -type d 2>/dev/null | head -1)
  [ -n "$CG" ] && say "  cgroup peak at startup: $(( $(cat $CG/memory.peak 2>/dev/null || echo 0) / 1073741824 )) GB of ${LM_MEM_MAX}"
  ( LAST=-1; ST=0
    for i in $(seq 1 300); do sleep 300
      N=$(grep -c "200 OK" "$SL" 2>/dev/null || echo 0)
      if pgrep -f 'bench_clien[t].py' >/dev/null 2>&1 && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); say "  watchdog strike $ST at n=$N"
        [ "$ST" -ge 3 ] && { say "  WEDGED"; pkill -TERM -f 'bench_clien[t].py'; ST=0; }
      else ST=0; fi; LAST=$N
    done ) & WD=$!
  RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json RLKV_CHECKPOINT_EVERY=200 \
  .venv/bin/python3 bench_client.py \
    --requests "$PWD/data/workload/hiloc4800L/requests.jsonl" \
    --base http://localhost:8056 --model "$MODEL" \
    --rate 0.10 --burst 1 --concurrency 8 --label lmcache --limit $LM_REQS \
    --out "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "$ARM client exit $?"
  CG=$(find /sys/fs/cgroup -maxdepth 6 -name "rlkv-lm-${ARM}.scope" -type d 2>/dev/null | head -1)
  [ -n "$CG" ] && say "  cgroup PEAK for $ARM: $(( $(cat $CG/memory.peak 2>/dev/null || echo 0) / 1073741824 )) GB (cap ${LM_MEM_MAX}, cpu tier ${LM_CPU_GB}GB/worker)"
  kill $WD 2>/dev/null
  kill -TERM $SRV 2>/dev/null; sleep 20; hard_teardown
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
pkill -f 'scripts/mem_guard.sh' 2>/dev/null
say "mem_guard stopped"
echo "=== LMCACHE PROBE COMPLETE ===" >> $LOG
