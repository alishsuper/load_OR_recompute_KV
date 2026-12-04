#!/bin/bash
# A/A' TEST: re-run trough_fx (stoch_a, the 48.4% arm) POST-REBOOT.
#
# WHY. The 2026-08-20 reboot moved the NVIDIA driver 595.71 -> 595.84. Every
# pre-reboot warm arm behaved as expected; both post-reboot warm arms
# (combined_fx, s2_trough_fx) underperformed wildly (s2_trough_fx NEGATIVE
# -889ms on a schedule where the buggy engine measured +1,595ms), with zero
# assertions and zero errors -- while the post-reboot no-warm baseline looks
# normal. Hypothesis: the driver changed behavior under warm load (e.g.
# priority-yield semantics), making warms contend head-on.
#
# This arm is byte-identical to trough_fx (banked 08-20 00:25, +4,159ms /
# 48.4% / t=19.2 on driver 595.71). Outcomes:
#   ~48%      -> driver innocent; the shift replication failure is REAL
#   collapsed -> reboot changed the substrate; all post-reboot warm-arm
#                results are artifacts; freeze warm experiments until root-caused
set -u
cd "$(dirname "$0")/.."
LOG=logs/trough_fx_v2_chain.log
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
  for i in $(seq 1 250); do
    sleep 300
    S=logs/serve_standard_lru_trough_fx_v2.log; [ -f "$S" ] || continue
    N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
    if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
       && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
      ST=$((ST+1)); say "  watchdog strike $ST at n=$N"
      [ "$ST" -ge 3 ] && { say "  WEDGED -- killing client"; pkill -TERM -f "${B}ient.py"; ST=0; }
    else ST=0; fi
    LAST=$N
  done ) & WD=$!
trap 'kill $WD 2>/dev/null' EXIT
say "starting trough_fx_v2 (A/A' across the reboot)"
echo "=== trough_fx_v2 START $(date +%H:%M) ===" >> $LOG
env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
  RLKV_MODEL=$PWD/models/llama-2-7b-hf \
  SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
  RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
  RLKV_CHECKPOINT_EVERY=200 \
  RLKV_WARM_INDICES=$PWD/logs/warm_sel_4a_stoch_a.json \
  RLKV_WARM_PRIORITY=-1 RLKV_WARM_LEAD=12 RLKV_WARM_POLICY=trough \
  RLKV_WARM_SIDECAR=$PWD/logs/warm_trough_fx_v2.json RUN_TAG=trough_fx_v2 \
  bash run_baseline.sh standard_lru 8055 \
  "$PWD/data/workload/hiloc4800L/requests.jsonl" \
  "$PWD/results/prefetch_ceiling/trough_fx_v2.json" >> logs/trough_fx_v2.out 2>&1
say "trough_fx_v2 exit $?"
if [ ! -s results/prefetch_ceiling/trough_fx_v2.json ] \
   && [ -s results/prefetch_ceiling/trough_fx_v2.json.partial.json ]; then
  say "wedged -- salvaging"
  .venv/bin/python -c "
import json, statistics as st
rows=json.load(open('results/prefetch_ceiling/trough_fx_v2.json.partial.json'))['results']
ok=[r for r in rows if r.get('error') is None and r.get('ttft') is not None]
json.dump({'summary':{'label':'standard_lru','n_requests':len(rows),'n_ok':len(ok),
  'ttft_mean':st.mean([r['ttft'] for r in ok]),'SALVAGED':True},'results':rows},
  open('results/prefetch_ceiling/trough_fx_v2.json','w'))" >> $LOG 2>&1
fi
echo "=== trough_fx_v2 DONE $(date +%H:%M) ===" >> $LOG
.venv/bin/python - <<'PYX' >> $LOG 2>&1
import json, math, statistics as st
def load(p):
    d=json.load(open(p))["results"]
    return {r["index"]: r["ttft"] for r in d if r.get("error") is None and r.get("ttft") is not None}
b=load("results/prefetch_ceiling/none_fx.json")        # pre-reboot clean baseline
t1=load("results/prefetch_ceiling/trough_fx.json")     # pre-reboot trough (48.4%)
t2=load("results/prefetch_ceiling/trough_fx_v2.json")  # post-reboot trough (this arm)
print("A/A' ACROSS THE REBOOT (identical arm, driver 595.71 vs 595.84)")
for lbl,a in (("trough_fx  (pre-reboot)",t1),("trough_fx_v2 (post-reboot)",t2)):
    c=sorted(set(b)&set(a)); d=[b[i]-a[i] for i in c]
    m=st.mean(d); se=st.stdev(d)/math.sqrt(len(d)); bm=st.mean([b[i] for i in c])
    print(f"  {lbl}: mean={st.mean([a[i] for i in c]):.3f}s  delta {m*1000:+.0f}ms +/-{se*1000:.0f} t={m/se:.1f} cut {100*m/bm:.1f}%")
c=sorted(set(t1)&set(t2)); d=[t2[i]-t1[i] for i in c]
m=st.mean(d); se=st.stdev(d)/math.sqrt(len(d))
print(f"\n  post-vs-pre trough directly: {m*1000:+.0f}ms +/- {se*1000:.0f} (t={m/se:.1f})")
print("   ~0   -> driver innocent -> the shift replication failure is REAL")
print("   >>0  -> reboot changed the substrate -> post-reboot warm results are artifacts")
print("  CAVEAT: baseline none_fx is pre-reboot; the direct t2-vs-t1 line is the clean test.")
PYX
echo "=== AA ANALYSIS COMPLETE ===" >> $LOG
