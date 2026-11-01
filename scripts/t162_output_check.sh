#!/bin/bash
# T162 -- THE OUTPUT CHECK (2026-10-15; the user: "yes, run the output check"). Does a hit loaded from LMCache's CPU tier give the
# same answer as recomputing it? Per model, two engines one after the other, the same 16 prompts each sent twice, greedy:
#   A  vLLM + LMCache as shipped (CPU tier only, disk off), vLLM's prefix cache OFF: the second send loads from the CPU tier
#   B  vLLM alone, vLLM's prefix cache ON: the second send is a GPU-cache hit (the noise floor)
# No hook of ours on PYTHONPATH, no drive writes. Registered in docs/notes/t162_output_check_2026-10-15.md; reader
# tools/t162_output_check.py compare.
#
#   usage: scripts/t162_output_check.sh <qwen|llama|llama3> [fix]
# T163 (10-15): with "fix", engine A also carries the fused-copy fix (PYTHONPATH=lmcache_hook RLKV_FUSED_COPY_FIX=1 -- sitecustomize
# installs only the fix and the always-on eviction crash guard, which touches the disk tier this check does not use); both
# engines run again, outputs suffixed _fix. Registered in docs/notes/t163_fused_copy_fix_2026-10-15.md.
PHASE=${1:?qwen|llama|llama3}; FIX=${2:-}
case "$FIX" in ""|fix) ;; *) echo "the second argument is fix or nothing"; exit 2;; esac
SUF=$( [ "$FIX" = fix ] && echo _fix )
cd "$(dirname "$0")/.." || exit 1
LOG=logs/t162_${PHASE}${SUF}.log
say() { echo "$(date '+%m-%d %H:%M:%S') [t162 $PHASE] $*" >> "$LOG"; }
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
case "$PHASE" in
  qwen)  MODEL=Qwen/Qwen2.5-7B-Instruct; TP=1; KV_BYTES=3758096384; GPUS=0; WL=data/workload/hiloc4800/requests.jsonl;;
  llama) MODEL=$PWD/models/llama-2-7b-hf; TP=2; KV_BYTES=17179869184; GPUS=0,1; WL=data/workload/hiloc4800L/requests.jsonl;;
  # T175 (10-18): Llama-3-8B as T142 ran it (TP=2, 4 GiB of KV per GPU = 65,536 tokens; its own tokenized workload) -- the fix was
  # checked on Llama-2 and Qwen2.5 only (T163); this checks it on Llama-3's GQA layout before T175 times its loads
  llama3) MODEL=$PWD/models/llama-3-8b-hf; TP=2; KV_BYTES=4294967296; GPUS=0,1; WL=data/workload/hiloc4800T3L/requests.jsonl;;
  *) echo "phase must be qwen, llama or llama3"; exit 2;;
esac
PORT=8056
say "start: $MODEL TP=$TP on GPU(s) $GPUS"
pgrep -f "${V}serve" >/dev/null 2>&1 && { say "ABORT: an engine is already running"; exit 1; }
[ "$(nvidia-smi --query-compute-apps=pid --format=csv,noheader | wc -l)" = "0" ] || { say "ABORT: a GPU has a compute process"; exit 1; }
tools/cool_down.sh auto 1200 "$LOG"   # the standard cool-down before every preflight (tests/test_cool_down.py)
.venv/bin/python hw_etiquette.py >> "$LOG" 2>&1 || { say "ABORT: hw_etiquette refused"; exit 1; }

teardown() {   # $1 = the scope unit
  systemctl --user stop "$1.scope" 2>/dev/null; sleep 10
  tools/reap_engine.sh >> "$LOG" 2>&1 || true
  for i in $(seq 1 30); do [ "$(nvidia-smi --query-compute-apps=pid --format=csv,noheader | wc -l)" = "0" ] && return 0; sleep 10; done
  say "WARNING: GPUs still busy after teardown"; return 1
}
engine() {   # $1 = tag (lmcache|gpucache); starts, waits for readiness (Llama TP=2 wedges ~25 % of starts: retry), runs the sends
  local TAG=$1 SL=logs/serve_t162_${PHASE}_$1${SUF}.log UNIT=rlkv-t162-${PHASE}-$1 EXTRA ENVX
  if [ "$TAG" = lmcache ]; then
    EXTRA=(--no-enable-prefix-caching --kv-transfer-config '{"kv_connector":"LMCacheConnectorV1","kv_role":"kv_both"}')
    ENVX="LMCACHE_MAX_LOCAL_CPU_SIZE=16 LMCACHE_CHUNK_SIZE=256"
    [ "$FIX" = fix ] && ENVX="$ENVX PYTHONPATH=$PWD/lmcache_hook RLKV_FUSED_COPY_FIX=1"
  else
    EXTRA=(--enable-prefix-caching); ENVX=""
  fi
  for ATTEMPT in 1 2 3; do
    say "engine $TAG attempt $ATTEMPT"
    # PYTHONHASHSEED=0 beside LMCACHE_LOCAL_CPU (tests/test_t44_lmcache_rule.py); harmless on engine B, which loads no LMCache
    env -u PYTHONPATH PYTHONHASHSEED=0 LMCACHE_LOCAL_CPU=True CUDA_VISIBLE_DEVICES=$GPUS VLLM_USE_FLASHINFER_SAMPLER=0 $ENVX \
      nohup systemd-run --user --scope --quiet --unit="$UNIT" -p MemoryMax=120G -p MemorySwapMax=0 \
        .venv_lmcache/bin/vllm serve "$MODEL" --port $PORT --max-model-len 8192 --gpu-memory-utilization 0.90 \
        --max-num-seqs 4 --kv-cache-memory-bytes $KV_BYTES --tensor-parallel-size $TP "${EXTRA[@]}" > "$SL" 2>&1 &
    local UP=0 LAST=0 ST=0
    for i in $(seq 1 90); do
      grep -q "Application startup complete" "$SL" 2>/dev/null && { UP=1; break; }
      local SZ; SZ=$(stat -c%s "$SL" 2>/dev/null || echo 0); if [ "$SZ" = "$LAST" ]; then ST=$((ST+1)); else ST=0; fi; LAST=$SZ
      [ "$ST" -ge 30 ] && break; sleep 10
    done
    if [ "$UP" = 1 ]; then
      say "engine $TAG up; KV format: $(grep -oE 'Engine KV Format: [A-Za-z_.]+' "$SL" | head -1)"
      .venv/bin/python tools/t162_output_check.py send --base http://localhost:$PORT --model "$MODEL" --workload "$WL" \
        --out "logs/t162_${PHASE}_${TAG}${SUF}.json" --label "${PHASE}-${TAG}${SUF}" >> "$LOG" 2>&1; local RC=$?
      say "sends ($TAG) exit $RC; LMCache Retrieved lines with tokens: $(grep -cE 'Retrieved [1-9][0-9]* out of' "$SL"); fused-copy fix banners: $(grep -c 'RLKV FUSED COPY FIX ACTIVE' "$SL")"
      teardown "$UNIT"; return $RC
    fi
    say "engine $TAG did not come up (attempt $ATTEMPT)"; teardown "$UNIT"
  done
  return 7
}
engine lmcache; RA=$?
engine gpucache; RB=$?
[ "$RA" = 0 ] && [ "$RB" = 0 ] && .venv/bin/python tools/t162_output_check.py compare --lmcache "logs/t162_${PHASE}_lmcache${SUF}.json" \
  --gpucache "logs/t162_${PHASE}_gpucache${SUF}.json" --name "$PHASE${SUF}" >> "$LOG" 2>&1
echo "=== T162 $PHASE$SUF FINISHED (lmcache $RA, gpucache $RB) ===" >> "$LOG"
