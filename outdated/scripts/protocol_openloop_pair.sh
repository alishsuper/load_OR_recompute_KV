#!/bin/bash
# PROTOCOL PAIR, OPEN LOOP: the lookup-protocol design measured in TTFT at fixed offered load.
#
# Claim A so far is a throughput/hit-rate result (165 vs 205 min wall, 23 -> 40.6% hits)
# because the closed-loop harness cannot express it in TTFT: on the shipped async path the
# stalls PARK the client, so its TTFT distribution reflects less offered load, not a slower
# cache. Open loop fixes the offered load: Poisson arrivals at RATE req/s regardless of
# what the server does. Same code, same workload; the protocol is switched by flag.
#   sync_ol   : substrate v4.1 (synchronous lookup + 4 GiB store backpressure)   [ours]
#   async_ol  : RLKV_SYNC_LOOKUP=0 (shipped async RETRY protocol) + cap disabled  [stock]
# RATE=0.40 req/s ~ 82% of v4's measured closed-loop capacity (4800/165 min = 0.485/s).
# Pre-registered expectation (08-22 16:50): async_ol TTFT >> sync_ol (queue build-up from
# forced misses + stalls); the gap is claim A in the advisor's metric. The client reports
# max arrival lag; if it fell behind the Poisson schedule the offered load was NOT fixed
# and the arm is flagged.
#
# Runs after bypass_v4b (waits for its result file). combined_v4b was dropped for this.
set -u
cd "$(dirname "$0")/.."
LOG=logs/protocol_ol_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG
say "waiting for bypass_v4b to bank"
for i in $(seq 1 300); do
  [ -s results/prefetch_ceiling/bypass_v4b.json ] && break
  sleep 60
done
say "bypass_v4b banked; starting protocol open-loop pair"

run() { # tag extra
  ARM=$1; EXTRA=${2:-}
  V='vllm '; while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 90
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
  echo "=== $ARM START $(date +%H:%M) ===" >> $LOG
  ( LAST=-1; ST=0; B='bench_cl'
    for i in $(seq 1 300); do sleep 300
      S=logs/serve_standard_lru_${ARM}.log; [ -f "$S" ] || continue
      N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
         && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 4 ] && { say "$ARM WEDGED (20 min no progress)"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi; LAST=$N
    done ) & WD=$!
  env CONCURRENCY=0 RATE=0.40 BURST=1 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
    RLKV_MODEL=$PWD/models/llama-2-7b-hf \
    SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
    RLKV_SCHED_POLICY=priority \
    RLKV_CHECKPOINT_EVERY=200 $EXTRA RUN_TAG="$ARM" \
    bash run_baseline.sh standard_lru 8055 \
    "$PWD/data/workload/hiloc4800L/requests.jsonl" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "$ARM exit $?"
  kill $WD 2>/dev/null
  if [ ! -s "results/prefetch_ceiling/${ARM}.json" ] && [ -s "results/prefetch_ceiling/${ARM}.json.partial.json" ]; then
    .venv/bin/python -c "
import json, statistics as st
rows=json.load(open('results/prefetch_ceiling/${ARM}.json.partial.json'))['results']
ok=[r for r in rows if r.get('error') is None and r.get('ttft') is not None]
json.dump({'summary':{'label':'standard_lru','n_requests':len(rows),'n_ok':len(ok),
  'ttft_mean':st.mean([r['ttft'] for r in ok]),'SALVAGED':True},'results':rows},
  open('results/prefetch_ceiling/${ARM}.json','w'))" >> $LOG 2>&1
  fi
}

run sync_ol  ""
run async_ol "RLKV_SYNC_LOOKUP=0 RLKV_STORE_BACKLOG_CAP_BYTES=1099511627776"

say "analysis"
.venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, statistics as st, math
def load(a):
    d=json.load(open(f"results/prefetch_ceiling/{a}.json"))
    rows=d["results"]; ok={r["index"]:r["ttft"] for r in rows if not r.get("error")}
    s=d.get("summary",{})
    return ok, len(rows), len(rows)-len(ok), s
for a in ["sync_ol","async_ol"]:
    ok,n,e,s=load(a)
    t=sorted(ok.values())
    print(f"{a}: n={n} errors={e} ({100*e/n:.1f}%) mean={st.mean(t):.3f}s p50={t[len(t)//2]:.2f} p95={t[int(.95*len(t))]:.2f} "
          f"achieved_rate={s.get('achieved_rate','?')} max_arrival_lag_s={s.get('max_arrival_lag_s','?')}")
b,_,_,_=load("sync_ol"); t,_,_,_=load("async_ol"); c=sorted(set(b)&set(t))
dl=[t[i]-b[i] for i in c]; m=st.mean(dl); se=st.stdev(dl)/math.sqrt(len(dl))
print(f"PROTOCOL (open loop, RATE=0.40): async - sync = {m*1000:+.0f}ms +/-{se*1000:.0f} t={m/se:.1f} on n={len(c)} "
      f"(errors excluded: censoring favours the async arm, state it)")
PY
PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py results/prefetch_ceiling/sync_ol.json results/prefetch_ceiling/async_ol.json >> $LOG 2>&1
echo "=== PROTOCOL ANALYSIS COMPLETE ===" >> $LOG
