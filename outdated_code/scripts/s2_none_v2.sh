#!/bin/bash
# Conditional re-run of the stoch_shift baseline at full length.
# Gate: only worth running if the trough arm completed cleanly -- if trough
# also wedged, the pair is limited by trough and a full baseline buys nothing.
# Writes s2_none_v2.json; never touches the salvaged s2_none.json.
set -u
cd "$(dirname "$0")/.."
LOG=logs/s2_none_v2_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG

# 1. wait for the anchor chain to finish the trough leg
say "waiting for trough leg to finish"
for i in $(seq 1 200); do
  grep -q "ANCHOR+REPLICATION DONE" logs/4a_anchor_detached.out 2>/dev/null && break
  sleep 120
done
say "anchor chain done"

# 2. salvage trough's checkpoint if the arm died without banking
TR=results/prefetch_ceiling/s2_trough.json
if [ ! -s "$TR" ] && [ -s "${TR}.partial.json" ]; then
  say "trough did NOT bank -- salvaging its checkpoint"
  .venv/bin/python - <<'PY' >> $LOG 2>&1
import json, statistics as st
rows = json.load(open("results/prefetch_ceiling/s2_trough.json.partial.json"))["results"]
ok = [r for r in rows if r.get("error") is None and r.get("ttft") is not None]
json.dump({"summary": {"label":"standard_lru","n_requests":len(rows),"n_ok":len(ok),
           "ttft_mean": st.mean([r["ttft"] for r in ok]), "SALVAGED": True,
           "salvage_note":"trough arm wedged; rows are the last checkpoint"},
           "results": rows}, open("results/prefetch_ceiling/s2_trough.json","w"))
print(f"salvaged trough: {len(rows)} rows, {len(ok)} ok")
PY
fi

# 3. gate on trough completeness
NOK=$(.venv/bin/python -c "
import json
try:
    r=json.load(open('results/prefetch_ceiling/s2_trough.json'))['results']
    print(len([x for x in r if x.get('error') is None and x.get('ttft') is not None]))
except Exception: print(0)
")
say "trough n_ok=$NOK"
if [ "$NOK" -lt 4500 ]; then
  say "SKIP re-run: trough incomplete (n_ok=$NOK < 4500); trough is the limiting arm."
  say "DECISION NEEDED: re-run trough, not the baseline."
  echo "=== S2_NONE_V2 SKIPPED (trough incomplete: $NOK) ===" >> $LOG
  exit 0
fi

# 4. settle + preflight (etiquette: never start an engine without it)
V='vllm '
while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done
for i in $(seq 1 60); do
  M0=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -i 0)
  M1=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -i 1)
  [ "$M0" -lt 200 ] && [ "$M1" -lt 200 ] && break
  sleep 10
done
sleep 120
tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
.venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }

# 5. progress watchdog for the re-run (15 min of zero completions => wedged)
(
  LAST=-1; STRIKES=0; B='bench_cl'
  for i in $(seq 1 200); do
    sleep 300
    S=logs/serve_standard_lru_s2_none_v2.log
    [ -f "$S" ] || continue
    N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
    if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
       && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
      STRIKES=$((STRIKES+1))
      say "v2 watchdog strike $STRIKES at n=$N"
      if [ "$STRIKES" -ge 3 ]; then
        say "v2 WEDGED at $N -- killing client, checkpoint preserved"
        pkill -TERM -f "${B}ient.py" 2>/dev/null; STRIKES=0
      fi
    else STRIKES=0; fi
    LAST=$N
  done
) &
WD=$!
trap 'kill $WD 2>/dev/null' EXIT

# 6. the re-run -- config byte-identical to the trough arm
say "starting s2_none_v2"
echo "=== S2_NONE_V2 START $(date +%H:%M) ===" >> $LOG
env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
  RLKV_MODEL=$PWD/models/llama-2-7b-hf \
  SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
  RLKV_SCHED_POLICY=priority RLKV_CHECKPOINT_EVERY=200 \
  RLKV_SCHED_FILE=$PWD/data/sched/stoch_shift.json RUN_TAG=s2_none_v2 \
  bash run_baseline.sh standard_lru 8055 \
  "$PWD/data/workload/hiloc4800L/requests.jsonl" \
  "$PWD/results/prefetch_ceiling/s2_none_v2.json" >> logs/s2_none_v2.out 2>&1
say "s2_none_v2 exit $?"

# 7. salvage v2 if it wedged too
if [ ! -s results/prefetch_ceiling/s2_none_v2.json ] \
   && [ -s results/prefetch_ceiling/s2_none_v2.json.partial.json ]; then
  say "v2 wedged -- salvaging checkpoint"
  .venv/bin/python -c "
import json, statistics as st
rows=json.load(open('results/prefetch_ceiling/s2_none_v2.json.partial.json'))['results']
ok=[r for r in rows if r.get('error') is None and r.get('ttft') is not None]
json.dump({'summary':{'label':'standard_lru','n_requests':len(rows),'n_ok':len(ok),
  'ttft_mean':st.mean([r['ttft'] for r in ok]),'SALVAGED':True},'results':rows},
  open('results/prefetch_ceiling/s2_none_v2.json','w'))
print('salvaged v2:',len(rows),'rows',len(ok),'ok')
" >> $LOG 2>&1
fi

echo "=== S2_NONE_V2 DONE $(date +%H:%M) ===" >> $LOG
PYTHONPATH=. .venv/bin/python tools/analyze_4a.py results/prefetch_ceiling/s2_none_v2.json \
  results/prefetch_ceiling/s2_trough.json \
  --truth data/sched/stoch_shift_truth.json >> $LOG 2>&1
echo "=== V2 ANALYSIS COMPLETE ===" >> $LOG
