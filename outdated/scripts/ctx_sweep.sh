#!/bin/bash
# CONTEXT-LENGTH SWEEP (risk 5, step 2) — the tier's value vs bytes per request, Llama.
#
# WHY. Bytes per request is the axis real deployments differ on. The PCIe dose moved bytes
# synthetically (padding) and the tier's value barely moved; this moves REAL bytes on the REAL
# path by changing prefix length: the same 4,800 requests, same prefix keys, same order, with
# each document cut at 1,668 / 3,368 / 5,068 tokens (targets 3,400 / 6,800 / 10,200 tokens;
# tools/ctx_workloads.py derives S and XL from hiloc4800L so the sequence is identical).
# Tier on vs tier reads off at each length; the x1 point is claim1_pair_v9 (Fri).
#
# CONFIG. belady_rec_v4's block verbatim; XL raises MAX_MODEL_LEN to 12288 (prompts up to
# ~10.3k tokens); MAX_NUM_SEQS=4 keeps 4 x 10.2k = 41k tokens under the 65,536-token GPU KV.
# Substrate from the drift A/B verdict, like every arm after tonight.
#
# PRE-REGISTERED 2026-08-27 21:05, before any arm ran:
#   * tier value (bypass - keep) is NEGATIVE at all three lengths on Llama (MHA), and its
#     magnitude GROWS with length: |v(XL)| > |v(x1)| > |v(S)|. Bytes per hit scale 3x from S
#     to XL while recompute per hit scales ~3x too, so the sign should hold and the lookup wait
#     (C3) should scale with bytes.
#   * FALSIFIER: the sign flips positive at S (tier PAYS on short prefixes, t > 2) => there is a
#     length crossover on MHA and the paper states the condition in tokens, not architecture
#     alone. Also reportable, and arguably more useful.
#   * S arms ~1.5 h each, XL arms ~3.5-4 h each: ~11 h total.
#
# QUEUE. Waits for FRIDAY CHAIN COMPLETE (14 h cap from launch), then 5 quiet minutes. On exit
# it sets logs/OL375_GO so ol375_pair.sh (already parked) runs next.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.ctx_sweep.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate ctx_sweep, exiting" >> logs/ctx_sweep_chain.log; exit 0; }
LOG=logs/ctx_sweep_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
restore_profile() { sudo -n powerprofilesctl set balanced 2>/dev/null; }
# Hand-off only after a natural end: on 08-28 11:50 a killed instance's EXIT trap wrote OL375_GO and
# ol375_pair started its quiet wait beside gate_pair_qwen (two engines within one tick).
HANDOFF=0
trap 'restore_profile; rmdir "$LOCK" 2>/dev/null; [ "$HANDOFF" = 1 ] && touch logs/OL375_GO' EXIT
: > $LOG
for w in hiloc4800S hiloc4800XL; do [ -s "data/workload/$w/requests.jsonl" ] || { say "workload $w missing — run tools/ctx_workloads.py"; exit 1; }; done
say "waiting for FRIDAY CHAIN COMPLETE"
for i in $(seq 1 840); do grep -q "FRIDAY CHAIN COMPLETE" logs/friday_chain.log 2>/dev/null && break; sleep 60; done
grep -q "FRIDAY CHAIN COMPLETE" logs/friday_chain.log 2>/dev/null || say "friday marker never appeared after 14 h; proceeding on a quiet box"

eval "$(.venv/bin/python tools/claim1_substrate.py logs/drift_ab_chain.log | grep -E '^(TIER_DIR|TRIM|PROFILE)=')"
say "substrate from the A/B verdict: TIER_DIR='${TIER_DIR}' TRIM=${TRIM} PROFILE='${PROFILE}'"
if [ -n "$TIER_DIR" ] && ! mountpoint -q /mnt/tier; then say "falling back to the OS drive"; TIER_DIR=""; fi
if [ -n "$PROFILE" ]; then sudo -n powerprofilesctl set "$PROFILE" 2>>$LOG && say "profile set: $(powerprofilesctl get)"; fi
V='vllm '; Q=0
say "waiting for 5 quiet minutes (no engine)"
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

run_arm() {  # $1 = arm tag, $2 = workload, $3 = max_model_len, $4 = extra env
  local ARM=$1 WLD=$2 MML=$3 EXTRA=${4:-} B='bench_cl'
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 30
  tools/reap_shm.sh >> $LOG 2>&1
  [ "$TRIM" = "1" ] && { T=$(sudo -n /usr/sbin/fstrim -v / 2>>$LOG) && say "fstrim: $T"; sleep 60; }
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED for $ARM"; return 1; }
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json"
  local TH0; TH0=$(thermal)
  say "=== $ARM START (workload=$WLD max_model_len=$MML tier=${TIER_DIR:-data/ssd_tier} nvme=$(temps) thermal_before: $TH0) ==="
  nohup setsid bash tools/idle_sampler.sh "$ARM" 250 > /dev/null 2>&1 &
  ( LAST=-1; ST=0
    for i in $(seq 1 480); do sleep 60
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && ! pgrep -f "${V}serve" >/dev/null 2>&1; then
        say "ORPHANED CLIENT on $ARM — ending the client"; pkill -TERM -f "${B}ient.py"; break; fi
      S=logs/serve_standard_lru_${ARM}.log; [ -f "$S" ] || continue
      N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 10 ] && { say "$ARM STALLED 10 min"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi; LAST=$N
    done ) & local WD=$!
  env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 MAX_MODEL_LEN=$MML \
    RLKV_MODEL=$PWD/models/llama-2-7b-hf \
    SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$ARM" \
    ${TIER_DIR:+RLKV_SSD_DIR="$TIER_DIR"} $EXTRA \
    bash run_baseline.sh standard_lru 8055 \
    "$PWD/data/workload/${WLD}/requests.jsonl" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  local RC=$?
  say "  $ARM exit $RC (nvme=$(temps) thermal_before: $TH0 thermal_after: $(thermal))"
  kill $WD 2>/dev/null; pkill -f "idle_sampler.sh $ARM" 2>/dev/null
  [ -s "results/prefetch_ceiling/${ARM}.json" ] && { say "  BANKED $ARM"; return 0; }
  say "  $ARM did NOT bank; reaping engine"; tools/reap_engine.sh >> $LOG 2>&1 || true; sleep 20; return 1
}

run_arm keep_S    hiloc4800S  8192
run_arm bypass_S  hiloc4800S  8192  "RLKV_TIER_READ_BYPASS=1"
run_arm keep_XL   hiloc4800XL 12288
run_arm bypass_XL hiloc4800XL 12288 "RLKV_TIER_READ_BYPASS=1"
for a in bypass_S bypass_XL; do say "  $a loads: $(grep -ohE 'loads=[0-9]+' logs/serve_standard_lru_$a.log 2>/dev/null | tail -1) (MUST be loads=0)"; done

say "analysis"
.venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, math, os, statistics as st
def rows(a):
    p=f"results/prefetch_ceiling/{a}.json"
    return {r["index"]: r["ttft"] for r in json.load(open(p))["results"] if not r.get("error") and r.get("ttft") is not None} if os.path.exists(p) else None
def wait(a):
    p=f"results/prefetch_ceiling/{a}.json"
    if not os.path.exists(p): return float('nan')
    k=json.load(open(p))["summary"].get("kv_offload",{}); v=lambda s: next((val for key,val in k.items() if s in key and 'bucket' not in key),0.0)
    n=v("lookup_async_delay_seconds_count"); return v("lookup_async_delay_seconds_sum")/n if n else float('nan')
print("TIER VALUE vs PREFIX LENGTH (Llama, conc 8; bypass - keep; NEGATIVE = tier costs)")
ok=True
for lab,keep,byp,tgt in [("S  3,400 tok","keep_S","bypass_S",3400),("x1 6,800 tok","belady_rec_v9","bypass_v9",6800),("XL 10,200 tok","keep_XL","bypass_XL",10200)]:
    A,B=rows(keep),rows(byp)
    if A is None or B is None: print(f"  {lab:<14} MISSING"); ok=False; continue
    c=sorted(set(A)&set(B)); d=[B[i]-A[i] for i in c]; m=st.mean(d); se=st.stdev(d)/math.sqrt(len(c))
    print(f"  {lab:<14}{m*1000:>+7.0f} +/- {se*1000:<4.0f} t={m/se:>+5.1f} n={len(c)}  wait/lookup keep {wait(keep):.1f} s")
    if lab.startswith("S") and m>0 and m/se>2: print("  FALSIFIER TRIPPED at S: tier PAYS on short prefixes -- a length crossover on MHA")
print("  pre-registered: negative at all lengths, |v| growing with length")
PY
HANDOFF=1  # all arms attempted; the parked 0.375 point may follow whatever the verdict
if [ -s results/prefetch_ceiling/keep_S.json ] && [ -s results/prefetch_ceiling/bypass_S.json ] && [ -s results/prefetch_ceiling/keep_XL.json ] && [ -s results/prefetch_ceiling/bypass_XL.json ]; then
  for p in keep_S:bypass_S keep_XL:bypass_XL; do PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py results/prefetch_ceiling/${p%%:*}.json results/prefetch_ceiling/${p##*:}.json >> $LOG 2>&1; done
  echo "=== CTX SWEEP COMPLETE ===" >> $LOG
else
  echo "=== CTX SWEEP FAILED: an arm did not bank ===" >> $LOG
  echo "ARM_FAILED ctx_sweep $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
