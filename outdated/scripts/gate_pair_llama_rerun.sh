#!/bin/bash
# GATE PAIR LLAMA — RE-RUN THE KEEP ARM that died at startup, keeping the pair same-session.
#
# 08-28 06:13: belady_rec_g9's Worker_TP0 died in startup with "CUDA error: invalid argument"
# (the transient TP=2 init failure class); gate_pair_llama.sh has no retry, moved on to gated_g9,
# and will write GATE PAIR LLAMA FAILED (+ ARM_ALERT) when gated_g9 banks alone (~08:40).
# This runner waits for that marker, takes over the alert, re-runs belady_rec_g9 with the SAME
# config on the SAME substrate (performance profile, OS-drive tier) within minutes of gated_g9,
# then runs the pair analysis gate_pair_llama.sh would have run.
#
# RACE WITH THE FRIDAY CHAIN: friday_chain touches LLAMA3_GO right after the FAILED marker and
# llama3_pair then waits for FIVE quiet minutes; this runner waits only 60 s, so its engine is
# up before llama3's window elapses and llama3 simply queues behind it. Lockfile as usual.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.gate_pair_llama_rerun.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate rerun, exiting" >> logs/gate_pair_llama_rerun_chain.log; exit 0; }
LOG=logs/gate_pair_llama_rerun_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
trap 'rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
say "waiting for GATE PAIR LLAMA (COMPLETE|FAILED)"
for i in $(seq 1 600); do grep -qE "GATE PAIR LLAMA (COMPLETE|FAILED)" logs/gate_pair_llama_chain.log 2>/dev/null && break; sleep 30; done
if grep -q "GATE PAIR LLAMA COMPLETE" logs/gate_pair_llama_chain.log 2>/dev/null && [ -s results/prefetch_ceiling/belady_rec_g9.json ]; then
  say "the original pair completed after all; nothing to do"; exit 0
fi
[ -s results/prefetch_ceiling/gated_g9.json ] || { say "gated_g9 never banked either; a re-run of one arm cannot make a pair -- exiting"; exit 1; }
if grep -q "gate_pair_llama" logs/ARM_ALERT 2>/dev/null; then rm -f logs/ARM_ALERT; say "took over the gate_pair_llama ARM_ALERT (re-running the failed keep arm)"; fi
V='vllm '
while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 60
tools/reap_shm.sh >> $LOG 2>&1
sudo -n powerprofilesctl set performance 2>>$LOG; say "profile: $(powerprofilesctl get)"
tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
.venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; echo "=== GATE PAIR LLAMA RERUN FAILED: preflight ===" >> $LOG; exit 1; }
ARM=belady_rec_g9; B='bench_cl'
rm -f "results/prefetch_ceiling/${ARM}.json.partial.json"
for TRY in 1 2; do
  say "=== $ARM START attempt $TRY (nvme=$(tail -1 logs/nvme_temp.csv 2>/dev/null)) ==="
  nohup setsid bash tools/idle_sampler.sh "$ARM" 250 > /dev/null 2>&1 &
  ( for i in $(seq 1 400); do sleep 60
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && ! pgrep -f "${V}serve" >/dev/null 2>&1; then
        say "ORPHANED CLIENT — ending the client"; pkill -TERM -f "${B}ient.py"; break; fi
    done ) & WD=$!
  env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
    RLKV_MODEL=$PWD/models/llama-2-7b-hf \
    SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$ARM" \
    bash run_baseline.sh standard_lru 8055 \
    "$PWD/data/workload/hiloc4800L/requests.jsonl" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "  $ARM exit $? (attempt $TRY)"; kill $WD 2>/dev/null; pkill -f "idle_sampler.sh $ARM" 2>/dev/null
  [ -s "results/prefetch_ceiling/${ARM}.json" ] && { say "  BANKED $ARM"; break; }
  say "  attempt $TRY did NOT bank; reaping"; tools/reap_engine.sh >> $LOG 2>&1 || true; sleep 30
done

if [ -s results/prefetch_ceiling/belady_rec_g9.json ] && [ -s results/prefetch_ceiling/gated_g9.json ]; then
  say "analysis"
  .venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, math, statistics as st
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def s(a): return json.load(open(f"results/prefetch_ceiling/{a}.json"))["summary"]
A,G=rows("belady_rec_g9"),rows("gated_g9"); c=sorted(set(A)&set(G)); d=[A[i]-G[i] for i in c]
m=st.mean(d); se=st.stdev(d)/math.sqrt(len(c)); sa,sg=s("belady_rec_g9"),s("gated_g9")
ta,tg=sa['n_ok']/sa['duration_s'], sg['n_ok']/sg['duration_s']
print(f"CLOSED-LOOP GATE VALUE (Llama, conc 8, same session, re-run keep arm): {m*1000:+.0f} +/- {se*1000:.0f} ms, t={m/se:+.1f}, n={len(c)}")
print(f"  always fetch: ttft {sa['ttft_mean']:.3f}  p50 {sa['ttft_p50']:.2f}  p99 {sa['ttft_p99']:.2f}  thr {ta:.3f}")
print(f"  gated:        ttft {sg['ttft_mean']:.3f}  p50 {sg['ttft_p50']:.2f}  p99 {sg['ttft_p99']:.2f}  thr {tg:.3f}   (throughput {100*(tg/ta-1):+.1f}%)")
print("  pre-registered +300..+1,200 ms.", "FALSIFIER TRIPPED: gate LOSES at t<-2" if (m<0 and m/se<-2) else "consistent" if 300<=m*1000<=1200 else "outside the pre-registered band -- report as measured")
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py results/prefetch_ceiling/belady_rec_g9.json results/prefetch_ceiling/gated_g9.json >> $LOG 2>&1
  echo "=== GATE PAIR LLAMA RERUN COMPLETE ===" >> $LOG
else
  echo "=== GATE PAIR LLAMA RERUN FAILED ===" >> $LOG
  echo "ARM_FAILED gate_pair_llama_rerun $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
