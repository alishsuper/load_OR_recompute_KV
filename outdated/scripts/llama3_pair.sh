#!/bin/bash
# LLAMA-3-8B PAIR — the same-family architecture test for R1 (risk 5, step 1).
#
# WHY. R1's sign flip is Llama-2-7B (MHA, 32 KV heads) vs Qwen2.5-7B (GQA, 4 KV heads) -- two
# families that differ in tokenizer, training and everything else. Llama-3-8B is the SAME
# family with GQA (8 KV heads): 4x fewer KV bytes per token, same size class. If the tier pays
# on Llama-3 and costs on Llama-2, the attribution to attention geometry is nearly airtight.
#
# GEOMETRY. Tiers are sized in blocks like every banked arm (tools/tier_geometry.py): GPU 4,096
# blocks per GPU, DRAM 8,320, SSD 51,200; Llama-3's block is 2 MiB (Llama-2: 8 MiB, Qwen: 0.92
# MB), so KV 4 GiB per GPU at TP=2, DRAM 16.25 GiB, SSD 100 GiB. Same workload, same schedule,
# same concurrency, TP=2 as Llama-2. The base model (no chat template) matches llama-2-7b-hf.
#
# ARMS. smoke (200 requests, ~30 min: engine starts, tier attaches, counters sane) -> keep
# (belady_rec config verbatim) -> bypass (RLKV_TIER_READ_BYPASS=1), 4,800 each, back to back.
#
# PRE-REGISTERED 2026-08-27 18:10, before any arm ran:
#   * tier value (bypass minus keep) is POSITIVE on Llama-3-8B -- the tier PAYS, as on Qwen --
#     with kappa = 0.169/4 = 0.04 putting it firmly on the GQA side of the crossover.
#   * FALSIFIER: tier COSTS at t < -2 => the architecture attribution fails; R1 becomes a
#     model-pair observation and the paper says so.
#   * The smoke arm is not a result; it only decides whether the pair runs.
#
# LAUNCH. Manual: `touch logs/LLAMA3_GO` when the box is free (Saturday). Then 5 quiet minutes,
# lockfile, never while an engine is up. Runs on the CURRENT tier location (default OS drive;
# set RLKV_SSD_DIR before launching to use /mnt/tier -- the A/B decides which is protocol).
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.llama3_pair.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate llama3_pair, exiting" >> logs/llama3_pair_chain.log; exit 0; }
LOG=logs/llama3_pair_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
trap 'rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
MODEL=$PWD/models/llama-3-8b-hf
[ -f "$MODEL/config.json" ] || { say "model missing at $MODEL"; exit 1; }
eval "$(.venv/bin/python tools/tier_geometry.py "$MODEL" 2)"
say "geometry: block=$BLOCK_BYTES kv=$KV_CACHE_BYTES dram=$DRAM_BYTES ssd=$SSD_BYTES (tier dir: ${RLKV_SSD_DIR:-data/ssd_tier})"

say "waiting for logs/LLAMA3_GO"
while [ ! -f logs/LLAMA3_GO ]; do sleep 60; done
say "GO seen; waiting for 5 quiet minutes (no engine)"
V='vllm '; Q=0
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done

temps() { tail -1 logs/nvme_temp.csv 2>/dev/null; }
# 09-02 (T32): thermal() read /dev/nvme0n1 unconditionally, so every Crucial arm recorded the
# KINGSTON's throttle counters. Resolve the tier's own device once, here.
TIER_NVME=$(tools/tier_ident.sh "${TIER_DIR:-${RLKV_SSD_DIR:-data/ssd_tier}}" 2>/dev/null | sed -n 's/^TIER_DEVICE=//p')
TIER_NVME=${TIER_NVME:-/dev/nvme0n1}
thermal() {
  sudo -n /usr/sbin/nvme smart-log "${TIER_NVME:-/dev/nvme0n1}" 2>/dev/null \
    | awk -F: '/Thermal Management T1 Total Time/{t1=$2} /Thermal Management T2 Total Time/{t2=$2}
               END{gsub(/[ \t]/,"",t1); gsub(/[ \t]/,"",t2); printf "t1=%s t2=%s", t1?t1:"?", t2?t2:"?"}'
}

run_arm() {  # $1 = arm tag, $2 = extra env
  local ARM=$1 EXTRA=${2:-} B='bench_cl'
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 30
  tools/reap_shm.sh >> $LOG 2>&1
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED for $ARM"; return 1; }
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json"
  local TH0; TH0=$(thermal)
  say "=== $ARM START (nvme=$(temps) thermal_before: $TH0) ==="
  nohup setsid bash tools/idle_sampler.sh "$ARM" 250 > /dev/null 2>&1 &
  ( LAST=-1; ST=0
    for i in $(seq 1 400); do sleep 60
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && ! pgrep -f "${V}serve" >/dev/null 2>&1; then
        say "ORPHANED CLIENT on $ARM — ending the client"; pkill -TERM -f "${B}ient.py"; break; fi
      S=logs/serve_standard_lru_${ARM}.log; [ -f "$S" ] || continue
      N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 8 ] && { say "$ARM STALLED 8 min"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi; LAST=$N
    done ) & local WD=$!
  # belady_rec_v4's block verbatim except the model and the block-scaled tier sizes.
  env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
    RLKV_MODEL=$MODEL \
    SSD_BYTES=$SSD_BYTES DRAM_BYTES=$DRAM_BYTES KV_CACHE_BYTES=$KV_CACHE_BYTES \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$ARM" $EXTRA \
    bash run_baseline.sh standard_lru 8055 \
    "$PWD/data/workload/hiloc4800L/requests.jsonl" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  local RC=$?
  say "  $ARM exit $RC (nvme=$(temps) thermal_before: $TH0 thermal_after: $(thermal))"
  kill $WD 2>/dev/null; pkill -f "idle_sampler.sh $ARM" 2>/dev/null
  [ -s "results/prefetch_ceiling/${ARM}.json" ] && { say "  BANKED $ARM"; return 0; }
  say "  $ARM did NOT bank; reaping engine"; tools/reap_engine.sh >> $LOG 2>&1 || true; sleep 20; return 1
}

# SMOKE: 200 requests. Gate for the pair: banks, loads>0, no tracebacks.
run_arm l3_smoke "RLKV_LIMIT=200" || { say "SMOKE FAILED — pair not run"; echo "=== LLAMA3 PAIR FAILED: smoke ===" >> $LOG; exit 1; }
SL=$(grep -ohE 'loads=[0-9]+' logs/serve_standard_lru_l3_smoke.log 2>/dev/null | tail -1)
# Tracebacks BEFORE the runner's own teardown only: on 08-28 17:19 the API server's output handler
# raised EngineDeadError while the SIGTERM shutdown was force-killing the EngineCore, and a healthy
# smoke (200/200, 11,274 loads, 4.78 s TTFT) was declared "not sane" (tests/fixtures/l3_smoke_shutdown_traceback.log).
TB=$(sed '/\[shutdown\] API server: shutdown triggered/,$d' logs/serve_standard_lru_l3_smoke.log 2>/dev/null | grep -c Traceback)
say "smoke: $SL tracebacks=$TB"
if [ "${SL#loads=}" = "0" ] || [ -z "$SL" ] || [ "$TB" != "0" ]; then
  say "SMOKE NOT SANE ($SL, tracebacks=$TB) — pair not run"; echo "=== LLAMA3 PAIR FAILED: smoke not sane ===" >> $LOG; exit 1
fi

run_arm belady_rec_l3
run_arm bypass_l3 "RLKV_TIER_READ_BYPASS=1"
say "  bypass loads: $(grep -ohE 'loads=[0-9]+' logs/serve_standard_lru_bypass_l3.log 2>/dev/null | tail -1) (MUST be loads=0)"

if [ -s results/prefetch_ceiling/belady_rec_l3.json ] && [ -s results/prefetch_ceiling/bypass_l3.json ]; then
  say "analysis"
  .venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, math, statistics as st
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def s(a): return json.load(open(f"results/prefetch_ceiling/{a}.json"))["summary"]
A,B=rows("belady_rec_l3"),rows("bypass_l3"); c=sorted(set(A)&set(B)); d=[B[i]-A[i] for i in c]
m=st.mean(d); se=st.stdev(d)/math.sqrt(len(c)); sk,sb=s("belady_rec_l3"),s("bypass_l3")
print(f"LLAMA-3-8B (GQA, same family as Llama-2): tier value {m*1000:+.0f} +/- {se*1000:.0f} ms, t={m/se:+.1f}, n={len(c)}")
print(f"  keep   ttft {sk['ttft_mean']:.3f}  p99 {sk['ttft_p99']:.2f}  thr {sk['n_ok']/sk['duration_s']:.3f}")
print(f"  bypass ttft {sb['ttft_mean']:.3f}  p99 {sb['ttft_p99']:.2f}  thr {sb['n_ok']/sb['duration_s']:.3f}")
print("  pre-registered: POSITIVE (tier pays, GQA side).", "FALSIFIER TRIPPED: tier COSTS on Llama-3 at t<-2 — architecture attribution fails" if (m<0 and m/se<-2) else "consistent with the architecture attribution" if m>0 else "sign negative but not significant")
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py results/prefetch_ceiling/belady_rec_l3.json results/prefetch_ceiling/bypass_l3.json >> $LOG 2>&1
  echo "=== LLAMA3 PAIR COMPLETE ===" >> $LOG
else
  echo "=== LLAMA3 PAIR FAILED: an arm did not bank ===" >> $LOG
  echo "ARM_FAILED llama3_pair $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
