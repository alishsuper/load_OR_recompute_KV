#!/bin/bash
# LOW-LOAD PAIR (substrate v4): the operating-point boundary for warming.
#
# On v4 at saturation (CONCURRENCY=8 vs MAX_NUM_SEQS=4) idle-gated warming costs
# -607 ms pooled over both schedules: every warm steals a slot 1:1 from live traffic.
# This pair removes the cost channel -- CONCURRENCY=2 leaves two of four slots free,
# so a warm never collides with a live request -- and asks whether ANY benefit
# channel exists. Same workload, schedule, substrate, and warm selection as the v4 set;
# only the client's worker cap changes.
#   trough_low2 vs none_low2 > 0  -> warming pays when slack exists (claim 2 survives, scoped)
#   trough_low2 vs none_low2 ~ 0  -> no benefit channel at all; warming is dead at every load
# Pre-registered expectation (08-22 13:30): small positive (+100..+400 ms), because the
# v4 tier already serves 40% hits and warms can only add hits for blocks not yet resident.
#
# Runs AFTER the protocol open-loop pair (waits on its marker); the Belady v4 pair follows. Wall ~330 min/arm.
set -u
cd "$(dirname "$0")/.."
LOG=logs/lowload_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG
say "waiting for the protocol open-loop pair"
for i in $(seq 1 900); do
  grep -q "PROTOCOL ANALYSIS COMPLETE" logs/protocol_ol_chain.log 2>/dev/null && break
  sleep 120
done
say "protocol pair done; starting low-load pair"

run() { # tag extra
  ARM=$1; EXTRA=${2:-}
  V='vllm '; while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 90
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
  echo "=== $ARM START $(date +%H:%M) ===" >> $LOG
  ( LAST=-1; ST=0; B='bench_cl'
    for i in $(seq 1 400); do sleep 300
      S=logs/serve_standard_lru_${ARM}.log; [ -f "$S" ] || continue
      N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
         && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 3 ] && { say "$ARM WEDGED"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi; LAST=$N
    done ) & WD=$!
  env CONCURRENCY=2 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
    RLKV_MODEL=$PWD/models/llama-2-7b-hf \
    SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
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

WARM_A="RLKV_WARM_INDICES=$PWD/logs/warm_sel_4a_stoch_a.json RLKV_WARM_PRIORITY=-1 RLKV_WARM_LEAD=12"
run none_low2   ""
run trough_low2 "$WARM_A RLKV_WARM_POLICY=trough RLKV_WARM_SIDECAR=$PWD/logs/warm_trough_low2.json"

say "analysis"
.venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, statistics as st, math
def load(a):
    d=json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"]
    return {r["index"]:r["ttft"] for r in d if not r.get("error")}
b=load("none_low2"); t=load("trough_low2"); c=sorted(set(b)&set(t))
dl=[b[i]-t[i] for i in c]; m=st.mean(dl); se=st.stdev(dl)/math.sqrt(len(dl))
print(f"LOW-LOAD PAIR (conc=2 of 4 slots): n={len(c)} none={st.mean(b[i] for i in c):.3f}s trough={st.mean(t[i] for i in c):.3f}s")
print(f"  trough_low2 delta {m*1000:+.0f}ms +/-{se*1000:.0f} t={m/se:.1f} cut={100*m/st.mean(b[i] for i in c):+.1f}%")
print(f"  saturation reference (conc=8): -607ms +/-156 t=-3.9 pooled")
PY
PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py results/prefetch_ceiling/none_low2.json results/prefetch_ceiling/trough_low2.json >> $LOG 2>&1
echo "=== LOWLOAD ANALYSIS COMPLETE ===" >> $LOG
