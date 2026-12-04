#!/bin/bash
# CLAIM-2 ISOLATION: is trough really ONE BIT?
#
# trough fires when:  in_pause OR inflight == 0
# qthresh:0 fires when:            inflight == 0     <- trough MINUS the pause signal
#
# WHY THIS MATTERS. Claim 2 is "a one-bit idle signal beats knowing the entire
# future schedule by 1,127 ms". But `in_pause` is derived from the schedule
# file, so a reviewer will ask whether the 'one bit' is smuggling in
# foreknowledge. warm_policy.py's own docstring says "N=0 is Trough minus the
# pause signal" -- the isolation arm was designed and never run. qthresh:1
# (+1,202 ms) is NOT the isolation: it fires at 0 OR 1 in flight, a more
# permissive rule.
#
# OUTCOMES:
#   qthresh:0 ~ trough (+2,889 ms)  -> claim 2 is clean; the bit is `inflight==0`
#   qthresh:0 << trough             -> the pause signal does the work, and since
#                                      pauses come from the schedule, "one bit
#                                      beats foresight" must be softened.
# Baseline: banked 4a_none (8.336 s), same schedule, same code, same selection.
set -u
cd "$(dirname "$0")/.."
LOG=logs/clairv2_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG

# wait for the combined arm to finish before touching the GPU
say "waiting for the qthresh:0 arm to complete"
for i in $(seq 1 300); do
  grep -q "QTHRESH0 ANALYSIS COMPLETE" logs/qthresh0_chain.log 2>/dev/null && break
  sleep 60
done
say "qthresh:0 done; proceeding"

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
    S=logs/serve_standard_lru_clairv2.log; [ -f "$S" ] || continue
    N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
    if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
       && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
      ST=$((ST+1)); say "  watchdog strike $ST at n=$N"
      [ "$ST" -ge 3 ] && { say "  WEDGED -- killing client"; pkill -TERM -f "${B}ient.py"; ST=0; }
    else ST=0; fi
    LAST=$N
  done ) & WD=$!
trap 'kill $WD 2>/dev/null' EXIT

say "starting qthresh:0 arm"
echo "=== CLAIRV2 START $(date +%H:%M) ===" >> $LOG
env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
  RLKV_MODEL=$PWD/models/llama-2-7b-hf \
  SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
  RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
  RLKV_CHECKPOINT_EVERY=200 \
  RLKV_WARM_INDICES=$PWD/logs/warm_sel_4a_stoch_a.json \
  RLKV_WARM_PRIORITY=-1 RLKV_WARM_LEAD=12 RLKV_WARM_POLICY="clairv2:$PWD/data/sched/stoch_a.json:12" \
  RLKV_WARM_SIDECAR=$PWD/logs/warm_clairv2.json RUN_TAG=clairv2 \
  bash run_baseline.sh standard_lru 8055 \
  "$PWD/data/workload/hiloc4800L/requests.jsonl" \
  "$PWD/results/prefetch_ceiling/clairv2.json" >> logs/clairv2.out 2>&1
say "qthresh:0 exit $?"

if [ ! -s results/prefetch_ceiling/clairv2.json ] \
   && [ -s results/prefetch_ceiling/clairv2.json.partial.json ]; then
  say "wedged -- salvaging"
  .venv/bin/python -c "
import json, statistics as st
rows=json.load(open('results/prefetch_ceiling/clairv2.json.partial.json'))['results']
ok=[r for r in rows if r.get('error') is None and r.get('ttft') is not None]
json.dump({'summary':{'label':'standard_lru','n_requests':len(rows),'n_ok':len(ok),
  'ttft_mean':st.mean([r['ttft'] for r in ok]),'SALVAGED':True},'results':rows},
  open('results/prefetch_ceiling/clairv2.json','w'))
print('salvaged:',len(rows))" >> $LOG 2>&1
fi

echo "=== CLAIRV2 DONE $(date +%H:%M) ===" >> $LOG
.venv/bin/python - <<'PYX' >> $LOG 2>&1
import json, math, os, statistics as st
def load(p):
    d = json.load(open(p))["results"]
    return {r["index"]: r["ttft"] for r in d if r.get("error") is None and r.get("ttft") is not None}
base = load("results/prefetch_ceiling/4a_none.json")
want = [("4a_qthresh1", "inflight<=1"),
        ("4a_clair", "foresight only (v1, crippled)"),
        ("qthresh0", "inflight==0  (ONE BIT)"),
        ("4a_trough", "in_pause OR inflight==0"),
        ("clairv2", "occupancy + foresight (FAIR ORACLE)")]
print("CLAIM 2 VERDICT -- paired vs 4a_none")
print(f"{'arm':>12} {'rule':>36} {'n':>6} {'delta':>10} {'se':>6} {'t':>6}")
got = {}
for n, lab in want:
    f = f"results/prefetch_ceiling/{n}.json"
    if not os.path.exists(f):
        continue
    a = load(f); c = sorted(set(base) & set(a)); d = [base[i] - a[i] for i in c]
    m = st.mean(d); se = st.stdev(d) / math.sqrt(len(d)); got[n] = a
    print(f"{n:>12} {lab:>36} {len(c):>6} {m*1000:>9.0f}ms {se*1000:>6.0f} {m/se:>6.1f}")
if "clairv2" in got and "4a_trough" in got:
    A, B = got["clairv2"], got["4a_trough"]
    c = sorted(set(A) & set(B)); d = [B[i] - A[i] for i in c]
    m = st.mean(d); se = st.stdev(d) / math.sqrt(len(d))
    print(f"\n  foresight ON TOP of occupancy is worth {m*1000:+.0f} ms +/- {se*1000:.0f} (t={m/se:.1f})")
    print("   ~0  -> CLAIM 2 STRENGTHENS: the extra information is worthless")
    print("   >>0 -> the inversion dissolves; WITHDRAW claim 2 as stated")
PYX
echo "=== CLAIRV2 ANALYSIS COMPLETE ===" >> $LOG
