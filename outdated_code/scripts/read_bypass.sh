#!/bin/bash
# R1 CONTROL: does fetching from the tier cost more than recomputing?
#
# The claim (+2.163s "SSD read penalty") rested on 4a_none_deadssd.json, which
# an audit showed is NOT a dead-read-path arm: it moved MORE load bytes
# (4.92 TB vs 4.20 TB) than the arm it beat. Its real identity is a PRE-FIX run
# (2026-08-16 05:46) on the old per-key os.path.exists lookup with a 60s guard
# that avalanched into ~202k forced misses -- it accidentally recomputed instead
# of fetching, and was 2.163s faster. Two commits landed between it and the
# baseline (0e3dce9 in-memory lookups, 6c1c57c timeout 60->180s), so the
# comparison is confounded.
#
# This arm makes that condition DELIBERATE: RLKV_TIER_READ_BYPASS=1 forces every
# tier lookup to report MISS, so resident blocks are recomputed. Stores,
# evictions and byte traffic are untouched. Config is otherwise byte-identical
# to the banked 4a_none baseline, on identical code (only a figure commit has
# landed since), so the pair is clean.
set -u
cd "$(dirname "$0")/.."
LOG=logs/read_bypass_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG

V='vllm '
while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done
for i in $(seq 1 60); do
  M0=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -i 0)
  M1=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -i 1)
  [ "$M0" -lt 200 ] && [ "$M1" -lt 200 ] && break
  sleep 10
done
sleep 90
tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
.venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }

( LAST=-1; ST=0; B='bench_cl'
  for i in $(seq 1 200); do
    sleep 300
    S=logs/serve_standard_lru_readbypass.log; [ -f "$S" ] || continue
    N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
    if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
       && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
      ST=$((ST+1)); say "  watchdog strike $ST at n=$N"
      [ "$ST" -ge 3 ] && { say "  WEDGED -- killing client, checkpoint preserved"; pkill -TERM -f "${B}ient.py"; ST=0; }
    else ST=0; fi
    LAST=$N
  done ) & WD=$!
trap 'kill $WD 2>/dev/null' EXIT

say "starting read-bypass arm"
echo "=== READ-BYPASS START $(date +%H:%M) ===" >> $LOG
env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
  RLKV_MODEL=$PWD/models/llama-2-7b-hf \
  SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
  RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
  RLKV_CHECKPOINT_EVERY=200 RLKV_TIER_READ_BYPASS=1 RUN_TAG=readbypass \
  bash run_baseline.sh standard_lru 8055 \
  "$PWD/data/workload/hiloc4800L/requests.jsonl" \
  "$PWD/results/prefetch_ceiling/readbypass.json" >> logs/readbypass.out 2>&1
say "read-bypass exit $?"

if [ ! -s results/prefetch_ceiling/readbypass.json ] \
   && [ -s results/prefetch_ceiling/readbypass.json.partial.json ]; then
  say "wedged -- salvaging checkpoint"
  .venv/bin/python -c "
import json, statistics as st
rows=json.load(open('results/prefetch_ceiling/readbypass.json.partial.json'))['results']
ok=[r for r in rows if r.get('error') is None and r.get('ttft') is not None]
json.dump({'summary':{'label':'standard_lru','n_requests':len(rows),'n_ok':len(ok),
  'ttft_mean':st.mean([r['ttft'] for r in ok]),'SALVAGED':True},'results':rows},
  open('results/prefetch_ceiling/readbypass.json','w'))
print('salvaged:',len(rows),'rows')" >> $LOG 2>&1
fi

echo "=== READ-BYPASS DONE $(date +%H:%M) ===" >> $LOG
S=logs/serve_standard_lru_readbypass.log
grep -oE "read_bypass_suppressed=[0-9]+" $S 2>/dev/null | tail -1 >> $LOG
grep -c "TIER READ BYPASS ACTIVE" $S 2>/dev/null | sed 's/^/bypass banner lines: /' >> $LOG
.venv/bin/python - <<'PY' >> $LOG 2>&1
import json, math, statistics as st
def load(p):
    d=json.load(open(p))["results"]
    return {r["index"]: r["ttft"] for r in d if r.get("error") is None and r.get("ttft") is not None}
base=load("results/prefetch_ceiling/4a_none.json")
byp =load("results/prefetch_ceiling/readbypass.json")
c=sorted(set(base)&set(byp))
d=[base[i]-byp[i] for i in c]
m=st.mean(d); se=st.stdev(d)/math.sqrt(len(d))
print(f"R1 CONTROL: n={len(c)}  baseline={st.mean([base[i] for i in c]):.3f}s  "
      f"read-bypass={st.mean([byp[i] for i in c]):.3f}s")
print(f"  delta = {m*1000:+.0f} ms +/- {se*1000:.0f}  t={m/se:.1f}  ({100*m/st.mean([base[i] for i in c]):+.1f}%)")
print(f"  positive = recompute beats fetching (R1 CONFIRMED)")
print(f"  discredited artifact claimed +2163 ms; if this lands near it, R1 is real")
PY
echo "=== R1 ANALYSIS COMPLETE ===" >> $LOG
