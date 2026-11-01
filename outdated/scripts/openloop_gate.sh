#!/bin/bash
# OPEN-LOOP RE-MEASURE of the headline "44%" number.
#
# WHY. gated_v4 vs belady_rec_v4 (always-fetch) measured +4,913 ms (t=23.8, 44.3%) in
# CLOSED loop -- and FAILED our own pairing gate: traversal divergence 37.3 min > 30 limit.
# The divergence is the effect (the faster arm outruns the baseline's clock), not
# contamination, but our rule blocks release and we do not relax rules after seeing data.
# Three large-effect pairs have now hit this; the structural fix is open loop, where a
# fixed Poisson arrival schedule makes divergence 0 by construction (measured 0.0 min on
# the sync_ol/async_ol pair).
#
# DESIGN. Both arms get the SAME arrivals at RATE req/s.
#   ol_full  : GPU+DRAM+SSD, always fetch          (the shipped configuration)
#   ol_gated : same stack + congestion-gated fetch (ours, cap 256 MB in flight)
# RATE=0.35 is ~75% of the SLOWER arm's measured closed-loop capacity (always-fetch did
# 4,800 in 171 min = 0.47 req/s), so BOTH arms stay stable and the comparison is a latency
# comparison, not a capacity blow-up. RLKV_LIMIT=2400 halves wall time; paired n=2400 is
# ample (the closed-loop SE was 207 ms on an effect of 4,913 ms).
#
# PRE-REGISTERED (2026-08-24 17:40): ol_gated faster than ol_full by 2-5 s mean at equal
# offered load, with traversal divergence ~0 and gate PASS. If the gap vanishes in open
# loop, the closed-loop 44% was a throughput artefact and the headline must be restated as
# the gate-clean "+667 ms over the best static config" alone.
set -u
cd "$(dirname "$0")/.."
LOG=logs/openloop_gate_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG
say "waiting for the Qwen TP=2 pair"
for i in $(seq 1 400); do
  grep -q "QWEN TP2 ANALYSIS COMPLETE" logs/qwen_tp2_chain.log 2>/dev/null && break
  sleep 120
done
say "starting open-loop gate pair"

run() { # tag extra
  ARM=$1; EXTRA=${2:-}
  V='vllm '; while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 90
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
  echo "=== $ARM START $(date +%H:%M) ===" >> $LOG
  ( LAST=-1; ST=0; B='bench_cl'
    for i in $(seq 1 200); do sleep 300
      S=logs/serve_standard_lru_${ARM}.log; [ -f "$S" ] || continue
      N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
         && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 4 ] && { say "$ARM WEDGED"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi; LAST=$N
    done ) & WD=$!
  # KEEP-ALIVE FIX, applied at this boundary and only here. Root cause of every
  # ServerDisconnectedError in the project (08-25 22:40): uvicorn's keep-alive defaults to 5 s
  # (vLLM's VLLM_HTTP_TIMEOUT_KEEP_ALIVE), but the stochastic schedule idles up to 37 s. The
  # server closes all CONCURRENCY pooled sockets during a pause; aiohttp still believes they
  # are live, so the next burst grabs N dead sockets and fails together -- which is why the
  # errors always appeared as bursts at consecutive indices (q_pad8: exactly 8 at t+1190s,
  # after a 10.7 s gap), never as scattered singles. 120 s covers the worst gap 3x.
  #
  # Applied HERE rather than earlier because this pair is self-contained: both ol_ arms get
  # it together and neither cross-compares to an arm banked at keep-alive=5. Changing it
  # mid-pair (q_pad8 / q_pad8_byp) or before the TP=2 pair -- whose whole purpose is
  # comparison against TP=1 arms already banked -- would have confounded the very
  # comparisons those arms exist to make.
  env VLLM_HTTP_TIMEOUT_KEEP_ALIVE=120 \
    CONCURRENCY=0 RATE=0.35 BURST=1 RLKV_LIMIT=2400 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
    RLKV_MODEL=$PWD/models/llama-2-7b-hf \
    SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
    RLKV_SCHED_POLICY=priority \
    RLKV_CHECKPOINT_EVERY=200 $EXTRA RUN_TAG="$ARM" \
    bash run_baseline.sh standard_lru 8055 \
    "$PWD/data/workload/hiloc4800L/requests.jsonl" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "$ARM exit $?"
  # VERIFY BY EFFECT (trap #7): the fix must show up as ZERO disconnects, not as a set env var.
  say "  ServerDisconnected errors: $(grep -c 'ServerDisconnectedError' logs/${ARM}.out 2>/dev/null || echo 0) (was 0.2-0.6% at keep-alive=5)"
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

run ol_full  ""
run ol_gated "RLKV_FETCH_GATE_BYTES=268435456"

say "analysis"
.venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, statistics as st, math
def loadf(a):
    d=json.load(open(f"results/prefetch_ceiling/{a}.json"))
    rows=d["results"]; ok={r["index"]:r["ttft"] for r in rows if not r.get("error")}
    return ok, len(rows), d.get("summary",{})
def pct(v,q):
    v=sorted(v); return v[min(int(q*len(v)),len(v)-1)]
print("OPEN-LOOP GATE PAIR (fixed Poisson arrivals, RATE=0.35 req/s, n=2400)")
for a in ["ol_full","ol_gated"]:
    ok,n,s = loadf(a)
    v=list(ok.values())
    print(f"  {a:<10} n={n} err={n-len(ok)} mean={st.mean(v):.3f}s p50={pct(v,.5):.2f} "
          f"p95={pct(v,.95):.1f} p99={pct(v,.99):.1f} achieved={s.get('achieved_rate')} "
          f"max_lag={s.get('max_arrival_lag_s')}")
b,_,_ = loadf("ol_full"); t,_,_ = loadf("ol_gated")
c=sorted(set(b)&set(t)); dl=[b[i]-t[i] for i in c]
m=st.mean(dl); se=st.stdev(dl)/math.sqrt(len(dl))
print(f"  GATED vs ALWAYS-FETCH at equal offered load: {m*1000:+.0f}ms +/-{se*1000:.0f} "
      f"t={m/se:.1f} ({100*m/st.mean(b[i] for i in c):+.1f}%) on n={len(c)}")
print("  closed-loop reference: +4,913 ms t=23.8 (+44.3%) -- gate FAIL, 37.3 min divergence")
PY
PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py results/prefetch_ceiling/ol_full.json results/prefetch_ceiling/ol_gated.json >> $LOG 2>&1
echo "=== OPENLOOP GATE ANALYSIS COMPLETE ===" >> $LOG
