#!/bin/bash
# R1 REPLICATION on the held-out schedule (stoch_shift).
#
# R1 (recompute instead of fetching from the SSD tier) was confirmed on stoch_a:
# +1,618 ms, 19.4%, t=7.9, with loads=0 verified. It is our WEAKEST claim because
# it rests on a single schedule and a commodity storage path. R2 already has the
# held-out treatment (+1,595 ms, t=11.0 on stoch_shift); this gives R1 the same.
#
# Pair: this arm vs the banked, clean, full-length s2_none_v3 (6.111 s, n=4,712),
# same schedule, same config, same code. Only RLKV_TIER_READ_BYPASS differs.
set -u
cd "$(dirname "$0")/.."
LOG=logs/s2_bypass_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG

say "waiting for the clairv2 arm to finish"
for i in $(seq 1 400); do
  grep -q "CLAIRV2 ANALYSIS COMPLETE" logs/clairv2_chain.log 2>/dev/null && break
  sleep 60
done
say "clairv2 done; proceeding"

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
    S=logs/serve_standard_lru_s2_bypass.log; [ -f "$S" ] || continue
    N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
    if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
       && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
      ST=$((ST+1)); say "  watchdog strike $ST at n=$N"
      [ "$ST" -ge 3 ] && { say "  WEDGED -- killing client"; pkill -TERM -f "${B}ient.py"; ST=0; }
    else ST=0; fi
    LAST=$N
  done ) & WD=$!
trap 'kill $WD 2>/dev/null' EXIT

say "starting R1 replication (read bypass, stoch_shift)"
echo "=== S2_BYPASS START $(date +%H:%M) ===" >> $LOG
env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
  RLKV_MODEL=$PWD/models/llama-2-7b-hf \
  SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
  RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_shift.json \
  RLKV_CHECKPOINT_EVERY=200 RLKV_TIER_READ_BYPASS=1 RUN_TAG=s2_bypass \
  bash run_baseline.sh standard_lru 8055 \
  "$PWD/data/workload/hiloc4800L/requests.jsonl" \
  "$PWD/results/prefetch_ceiling/s2_bypass.json" >> logs/s2_bypass.out 2>&1
say "s2_bypass exit $?"

if [ ! -s results/prefetch_ceiling/s2_bypass.json ] \
   && [ -s results/prefetch_ceiling/s2_bypass.json.partial.json ]; then
  say "wedged -- salvaging"
  .venv/bin/python -c "
import json, statistics as st
rows=json.load(open('results/prefetch_ceiling/s2_bypass.json.partial.json'))['results']
ok=[r for r in rows if r.get('error') is None and r.get('ttft') is not None]
json.dump({'summary':{'label':'standard_lru','n_requests':len(rows),'n_ok':len(ok),
  'ttft_mean':st.mean([r['ttft'] for r in ok]),'SALVAGED':True},'results':rows},
  open('results/prefetch_ceiling/s2_bypass.json','w'))
print('salvaged:',len(rows))" >> $LOG 2>&1
fi

echo "=== S2_BYPASS DONE $(date +%H:%M) ===" >> $LOG
grep -oE "loads=[0-9]+|read_bypass_suppressed=[0-9]+" logs/serve_standard_lru_s2_bypass.log 2>/dev/null | tail -2 >> $LOG
.venv/bin/python - <<'PYX' >> $LOG 2>&1
import json, math, statistics as st
def load(p):
    d=json.load(open(p))["results"]
    return {r["index"]: r["ttft"] for r in d if r.get("error") is None and r.get("ttft") is not None}
base=load("results/prefetch_ceiling/s2_none_v3.json")
byp =load("results/prefetch_ceiling/s2_bypass.json")
c=sorted(set(base)&set(byp))
d=[base[i]-byp[i] for i in c]; m=st.mean(d); se=st.stdev(d)/math.sqrt(len(d))
bm=st.mean([base[i] for i in c])
print("R1 REPLICATION on the held-out schedule (stoch_shift)")
print(f"  n={len(c)}  baseline={bm:.3f}s  read-bypass={st.mean([byp[i] for i in c]):.3f}s")
print(f"  delta = {m*1000:+.0f} ms +/- {se*1000:.0f}  t={m/se:.1f}  ({100*m/bm:+.1f}%)")
print(f"  stoch_a reference: +1,618 ms, 19.4%, t=7.9")
# cold/steady split -- does R1 decay like warming does?
for lbl, idx in [("cold  (idx<2400)", [i for i in c if i<2400]),
                 ("steady(idx>=2400)", [i for i in c if i>=2400])]:
    dd=[base[i]-byp[i] for i in idx]; mm=st.mean(dd); ss=st.stdev(dd)/math.sqrt(len(dd))
    print(f"  {lbl}: {mm*1000:+7.0f}ms +/-{ss*1000:4.0f} t={mm/ss:5.1f}")
PYX
echo "=== S2_BYPASS ANALYSIS COMPLETE ===" >> $LOG
