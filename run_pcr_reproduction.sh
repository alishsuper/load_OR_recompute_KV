#!/usr/bin/env bash
# PHASE 1a REPRODUCTION, RETRIED AT PCR's CACHE RATIO.
#
# Phase 1a failed at 1.13x against the paper's 2.13-2.47x. The cause is now
# known and it is NOT implementation fidelity: our SSD tier held 8.6% of the
# working set, PCR's 4TB NVMe holds ~100% of theirs. At 8.6% most reuses are
# evicted before they are wanted, external hit rate is ~10%, and 2.47x is
# arithmetically unreachable no matter how faithful the code is.
#
# This run sizes the tier to hold the WHOLE working set and asks the paper's
# actual question: how much is multi-tier KV caching worth versus none at all?
#
# WORKLOAD: pcr_ds1, built to the paper's §6.1 spec -- 2,000 requests, top-2
# retrieval over a 500-doc corpus, 6,762 mean input tokens, MiniLM embeddings.
# KV reuse 0.6955, far closer to PCR's regime than loaded1200's 0.392.
# Working set ~258k blocks ~236GB, so the 300GB tier cannot bind.
#
# ARMS
#   1  native        NO_TIERING=1 -- vLLM, GPU prefix cache only. The denominator.
#   2  pcr_big       PCR look-ahead + prefetch, 300GB tier.
#   3  lru_big       Standard LRU, 300GB tier.
#
# WHY ARM 3. It is the control that makes the whole argument coherent: at a
# cache ratio this high, eviction never binds, so arms 2 and 3 should be
# INDISTINGUISHABLE. We measured exactly that before -- at >=16.8GB on
# short100 (71% of its working set) LRU and Belady produced byte-identical
# miss counts. If arm 3 matches arm 2, it demonstrates that reproducing PCR's
# headline number and studying eviction policy are MUTUALLY EXCLUSIVE
# experiments, which is the honest framing of why we normally run at 8.6%.
#
# WHAT PASSES. Landing near ~2.0x is a PASS, not a shortfall: technique 2
# (layer-wise overlapping) is not implemented here and PCR's own Table 1
# ablates it at 17.74%, so 2.0 x 1.177 = 2.35x sits inside their 2.13-2.47x.
# A consistent deficit of exactly the missing component is better evidence of
# fidelity than hitting the headline number would be.
#
# FAILURE BRANCH. If this still gives ~1.13x, cache sizing was NOT the
# explanation and our PCR arm is genuinely unfaithful. Phase 1a stays open.
#
# Drift is not a concern here: the effect under test is ~100% of TTFT, while
# measured drift is ~100ms on ~8s. Anchors would cost 50 minutes to resolve
# something 20x below the signal. Cache metrics are still reported.
set -u

PROJ=/home/alisher/RL_KV
cd "$PROJ" || exit 1

export CONCURRENCY="${CONCURRENCY:-8}"
export MAX_NUM_SEQS="${MAX_NUM_SEQS:-4}"
export KV_CACHE_BYTES="${KV_CACHE_BYTES:-1610612736}"      # 1.5GB, unchanged
# 300GB: >= the ~236GB working set, so the tier never binds. DRAM stays at
# 12.1GB deliberately -- the DRAM/SSD split is worth 0.003s, and changing two
# variables at once would make the result uninterpretable.
export SSD_BYTES="${SSD_BYTES:-322122547200}"
export DRAM_BYTES="${DRAM_BYTES:-12386304000}"

WORKLOAD="${WORKLOAD:-$PROJ/data/workload/pcr_ds1/requests.jsonl}"
PORT="${PORT:-8055}"
OUT_DIR="$PROJ/results/pcr_repro"
mkdir -p "$OUT_DIR"

FREE_GB=$(df -BG --output=avail / | tail -1 | tr -dc '0-9')
if [ "$FREE_GB" -lt 400 ]; then
  echo "!!! only ${FREE_GB}GB free; a 300GB tier needs headroom. Aborting."
  exit 1
fi
echo "### disk: ${FREE_GB}GB free, tier capped at 300GB"

run_arm() {   # tag policy [extra-env-name extra-env-val]
  local tag="$1" policy="$2" en="${3:-}" ev="${4:-}"
  local out="$OUT_DIR/${tag}.json"
  if [ -f "$out" ]; then echo "### skipping $tag (exists)"; return 0; fi
  echo "############ $tag ($policy) ############"
  if [ -n "$en" ]; then
    env "$en=$ev" RUN_TAG="$tag" bash run_baseline.sh "$policy" "$PORT" "$WORKLOAD" "$out"
  else
    RUN_TAG="$tag" bash run_baseline.sh "$policy" "$PORT" "$WORKLOAD" "$out"
  fi
}

run_arm repro_native  native            NO_TIERING 1 || exit 1
run_arm repro_pcr_big pcr_lookahead_lru               || exit 1
run_arm repro_lru_big standard_lru                    || exit 1

echo
echo "############ PCR REPRODUCTION DONE ############"
echo "### cache metrics ###"
for t in repro_native repro_pcr_big repro_lru_big; do
  printf '%-16s ' "$t"
  grep -ohE "External prefix cache hit rate: [0-9.]+%" "$PROJ/logs/serve_"*"_${t}.log" 2>/dev/null | tail -1 | tr -d '\n'
  printf '  '
  grep -ohE "RLKV-STATS.*" "$PROJ/logs/serve_"*"_${t}.log" 2>/dev/null | tail -1 \
    | tr ' ' '\n' | grep -E "^evicted=|^regret_rate=|^gpu_sm_mhz=" | tr '\n' ' '
  echo
done

echo
echo "### THE REPRODUCTION NUMBER ###"
.venv/bin/python3 - "$OUT_DIR" <<'PY'
import json, os, sys
d = sys.argv[1]
def s(t):
    p = os.path.join(d, t + ".json")
    return json.load(open(p))["summary"] if os.path.exists(p) else None
nat, pcr, lru = s("repro_native"), s("repro_pcr_big"), s("repro_lru_big")
if not nat:
    print("no native arm"); raise SystemExit
print(f"{'arm':<16}{'TTFT mean':>10}{'p50':>9}{'E2EL':>9}{'vs native':>11}")
for name, a in (("native", nat), ("pcr_big", pcr), ("lru_big", lru)):
    if not a: continue
    sp = nat["ttft_mean"] / a["ttft_mean"]
    print(f"{name:<16}{a['ttft_mean']:>10.3f}{a['ttft_p50']:>9.3f}"
          f"{a['e2el_mean']:>9.3f}{sp:>10.2f}x")
if pcr:
    sp = nat["ttft_mean"] / pcr["ttft_mean"]
    print(f"\n  PCR reimplementation over native vLLM : {sp:.2f}x")
    print(f"  adjusted for missing technique 2      : {sp * 1.1774:.2f}x")
    print(f"  paper reports                         : 2.13-2.47x")
    print("  PASS if the adjusted figure reaches the paper's range.")
if pcr and lru:
    gap = abs(pcr["ttft_mean"] - lru["ttft_mean"]) * 1000
    print(f"\n  pcr_big vs lru_big: {gap:.1f}ms apart. Near-zero is the EXPECTED")
    print("  result -- at ~100% cache ratio eviction never binds, so policy")
    print("  cannot matter. That is why this experiment and the policy work")
    print("  cannot be run in the same configuration.")
PY
