#!/usr/bin/env bash
# STEP 1: does TP=2 keep the experiment valid? This is a GATE, not a result.
#
# Two RTX 3090s match PCR's Platform B in GPU count and VRAM, and TP=2 is the
# only way to reach their 0.5-1.0 req/s regime -- we saturate one 3090 at
# ~0.15-0.17. But tensor-parallel changes KV sharding, and three things can
# break WITHOUT RAISING ANYTHING:
#
#   GATE 1  ORACLE BLIND. If block hashes stop reproducing across the
#           record/replay passes, the two runs land in disjoint key spaces and
#           the Belady arm silently ranks by LRU. This produced three nulls in
#           this project before the cause was found. `recognition` must be
#           1.000 and `unknown` must be 0. run_baseline.sh now quarantines the
#           result on RLKV-FATAL, so this gate is enforced, not merely watched.
#
#   GATE 2  BLOCK SIZE. If the offload layer starts seeing per-GPU SHARDS
#           instead of whole logical blocks, block size halves and the tier
#           holds ~2x the blocks for the same SSD_BYTES -- i.e. materially less
#           eviction pressure than intended, with no error anywhere. The tier
#           logs `resident=N/CAP`; CAP must be UNCHANGED from the TP=1 run at
#           identical byte settings.
#
#   GATE 3  HEADROOM. Faster prefill makes a cache hit worth less. Recompute
#           was measured at 1.79 ms/block on one GPU; if TP=2 halves it to
#           ~0.9ms while an SSD read stays ~0.3ms (bandwidth-bound), the
#           miss-vs-hit gap falls from 1.49ms to 0.6ms and the eviction
#           headroom roughly HALVES. TP=2 buys fairness by spending signal.
#           This run measures the trade rather than assuming it.
#
# Design: the same short workload twice, TP=1 then TP=2, back to back, LRU
# only. Not a policy comparison -- a config comparison -- so no anchors are
# needed; what matters is throughput, block accounting and per-block cost.
set -u

PROJ=/home/alisher/RL_KV
cd "$PROJ" || exit 1

export CONCURRENCY="${CONCURRENCY:-8}"
export MAX_NUM_SEQS="${MAX_NUM_SEQS:-4}"
export SSD_BYTES="${SSD_BYTES:-24772608000}"           # 27,000 blocks at TP=1
export DRAM_BYTES="${DRAM_BYTES:-12386304000}"         # 13,500 blocks at TP=1
export KV_CACHE_BYTES="${KV_CACHE_BYTES:-1610612736}"  # 1.5GB

# short100 on purpose: 100 requests is ~4 min/arm, and the gates are structural
# (hashes, block counts, per-request cost), none of which need n=1200.
WORKLOAD="${WORKLOAD:-$PROJ/data/workload/short100/requests.jsonl}"
PORT="${PORT:-8055}"
OUT_DIR="$PROJ/results/tp2_validation"
TRACE="$PROJ/data/traces/tp2_probe.jsonl"
mkdir -p "$OUT_DIR"

echo "### GPUs visible:"
nvidia-smi --query-gpu=index,name,memory.used --format=csv,noheader

run() {   # tag tp policy [envname envval]
  local tag="$1" tp="$2" pol="$3" en="${4:-}" ev="${5:-}"
  local out="$OUT_DIR/${tag}.json"
  if [ -f "$out" ]; then echo "### skipping $tag (exists)"; return 0; fi
  echo "############ $tag  (TP=$tp, $pol) ############"
  if [ -n "$en" ]; then
    env TENSOR_PARALLEL="$tp" "$en=$ev" RUN_TAG="$tag" \
      bash run_baseline.sh "$pol" "$PORT" "$WORKLOAD" "$out"
  else
    env TENSOR_PARALLEL="$tp" RUN_TAG="$tag" \
      bash run_baseline.sh "$pol" "$PORT" "$WORKLOAD" "$out"
  fi
}

# Clear the trace ONLY when the arm that records it will actually run.
# Unconditional `rm` plus the skip-if-exists guard meant a resumed run deleted
# the trace and then skipped the only arm that recreates it, aborting at the
# check below.
if [ ! -f "$OUT_DIR/tp1_lru.json" ]; then
  rm -f "$TRACE"
fi
run tp1_lru 1 standard_lru RLKV_TRACE_OUT "$TRACE" || exit 1
if [ ! -s "$TRACE" ]; then
  echo "!!! no trace recorded at TP=1 -- the oracle gate cannot be tested"; exit 1
fi
run tp1_oracle 1 belady_oracle RLKV_TRACE_IN "$TRACE" || exit 1
run tp2_lru 2 standard_lru || exit 1
# THE decisive arm: replay the TP=1 trace under TP=2. If sharding changed the
# key space, recognition collapses and run_baseline.sh quarantines this file.
run tp2_oracle 2 belady_oracle RLKV_TRACE_IN "$TRACE" || {
  echo "!!! tp2_oracle FAILED -- if this was RLKV-FATAL, GATE 1 is broken and"
  echo "!!! TP=2 cannot be used for any oracle-bearing experiment."
  exit 1
}

echo
echo "############ TP=2 VALIDATION GATES ############"
echo
echo "### GATE 1 -- oracle alignment (recognition must be 1.000, unknown 0)"
for t in tp1_oracle tp2_oracle; do
  printf '%-12s ' "$t"
  grep -ohE "RLKV-ORACLE reqs.*" "$PROJ/logs/serve_belady_oracle_${t}.log" 2>/dev/null \
    | tail -1 | grep -oE "recognition=[0-9.]+ informed=[0-9.]+|unknown=[0-9]+" | tr '\n' ' '
  echo
done
echo
echo "### GATE 2 -- tier capacity in BLOCKS (CAP must match across TP)"
for t in tp1_lru tp2_lru; do
  printf '%-12s ' "$t"
  grep -ohE "RLKV-STATS.*" "$PROJ/logs/serve_standard_lru_${t}.log" 2>/dev/null \
    | tail -1 | grep -oE "resident=[0-9]+/[0-9]+" | tr '\n' ' '
  grep -ohE "GPU KV cache size: [0-9,]+ tokens" "$PROJ/logs/serve_standard_lru_${t}.log" \
    2>/dev/null | tail -1
done
echo
echo "### GATE 3 -- headroom: throughput, TTFT, and the oracle's edge"
.venv/bin/python3 - "$OUT_DIR" <<'PY'
import json, os, sys
d = sys.argv[1]
def s(t):
    p = os.path.join(d, t + ".json")
    return json.load(open(p))["summary"] if os.path.exists(p) else None
rows = [(t, s(t)) for t in ("tp1_lru", "tp1_oracle", "tp2_lru", "tp2_oracle")]
print(f"{'arm':<12}{'TTFT':>9}{'E2EL':>9}{'rate':>8}{'ok':>10}")
for t, a in rows:
    if a:
        print(f"{t:<12}{a['ttft_mean']:>9.3f}{a['e2el_mean']:>9.3f}"
              f"{a['achieved_rate']:>8.3f}{a['n_ok']:>7}/{a['n_requests']}")
d1, d2 = dict(rows).get("tp1_lru"), dict(rows).get("tp2_lru")
o1, o2 = dict(rows).get("tp1_oracle"), dict(rows).get("tp2_oracle")
if d1 and d2:
    print(f"\n  throughput TP2/TP1 : {d2['achieved_rate']/d1['achieved_rate']:.2f}x"
          f"   (need >~1.5x for TP=2 to be worth it)")
if d1 and o1 and d2 and o2:
    e1 = (d1["ttft_mean"] - o1["ttft_mean"]) * 1000
    e2 = (d2["ttft_mean"] - o2["ttft_mean"]) * 1000
    print(f"  oracle edge TP=1   : {e1:7.1f} ms/req")
    print(f"  oracle edge TP=2   : {e2:7.1f} ms/req")
    if e1:
        print(f"  headroom retained  : {e2/e1*100:.0f}%")
    print("\n  DECISION: proceed with TP=2 only if gates 1 and 2 pass AND the")
    print("  retained headroom leaves enough signal. n=100 here is a smoke")
    print("  test, not a powered measurement -- treat the edge as indicative.")
PY
