#!/usr/bin/env bash
# A-B-A DRIFT CONTROL (task #39). Measures the instrument, not a policy.
#
# WHY. Two mechanism-less "significant" TTFT results have now been produced:
# learned looked 71.6ms FASTER than LRU across days, then 67.8ms SLOWER within
# a session, with cache metrics identical to LRU's in both. The control sweep
# found 105ms of cross-day drift, and its own three arms came out monotone in
# RUN ORDER (7.929 / 7.997 / 8.033 at 11:47 / 12:18 / 12:49), so arm order and
# policy were perfectly confounded. This sweep separates them.
#
# DESIGN. standard_lru, learned_eviction, standard_lru -- same policy at both
# ends, ~63 minutes apart.
#
#   within-session drift  =  A3 - A1          (same policy, pure time effect)
#   detrended policy      =  B  - (A1+A3)/2   (assumes drift is ~linear over
#                                              the 95-minute window; with two
#                                              A points that assumption cannot
#                                              be tested, only stated)
#
# READ IT IN THIS ORDER, and stop early if the first line disqualifies the rest:
#   1. |A3 - A1| -- if this is comparable to the policy effect, NO TTFT
#      comparison at this rig is interpretable without detrending, and that is
#      the headline finding regardless of what B does.
#   2. B - (A1+A3)/2 -- the detrended policy effect.
#   3. Cache metrics. A real policy effect MUST move hit rate or regret. Three
#      TTFT differences in this project have now had no cache-metric backing
#      and all three were artifacts. This is a veto, not a nicety.
#
# Config is identical to settle1200 so the arms remain comparable to the
# existing results. Distinct RUN_TAGs per arm so the two LRU passes do not
# clobber each other's engine logs.
set -u

PROJ=/home/alisher/RL_KV
cd "$PROJ" || exit 1

export CONCURRENCY="${CONCURRENCY:-8}"
export MAX_NUM_SEQS="${MAX_NUM_SEQS:-4}"
export SSD_BYTES="${SSD_BYTES:-24772608000}"           # 27,000 blocks
export DRAM_BYTES="${DRAM_BYTES:-12386304000}"         # 13,500 blocks
export KV_CACHE_BYTES="${KV_CACHE_BYTES:-1610612736}"  # 1.5GB
export RLKV_MODEL="${RLKV_MODEL:-$PROJ/models/stage1_v2/loo_loaded1200.json}"

WORKLOAD="${WORKLOAD:-$PROJ/data/workload/loaded1200/requests.jsonl}"
PORT="${PORT:-8055}"
OUT_DIR="$PROJ/results/settle1200"

# QUIET MACHINE REQUIRED. This measures noise, so anything else competing for
# CPU during the window becomes part of what it reports.
echo "### NOTE: this run measures the noise floor -- keep the box otherwise idle"

run_arm() {   # slot policy
  local slot="$1" policy="$2"
  local tag="s1200aba${slot}"
  local out="$OUT_DIR/${tag}_${policy}.json"
  if [ -f "$out" ]; then
    echo "### skipping slot $slot $policy (exists)"
    return 0
  fi
  echo "############ slot $slot: $policy [$tag] ############"
  RUN_TAG="$tag" bash run_baseline.sh "$policy" "$PORT" "$WORKLOAD" "$out"
}

run_arm 1 standard_lru     || exit 1
run_arm 2 learned_eviction || exit 1
run_arm 3 standard_lru     || exit 1

A1="$OUT_DIR/s1200aba1_standard_lru.json"
B="$OUT_DIR/s1200aba2_learned_eviction.json"
A3="$OUT_DIR/s1200aba3_standard_lru.json"

echo
echo "############ A-B-A DONE ############"
echo "### validity + cache metrics (the veto) ###"
for s in 1:standard_lru 2:learned_eviction 3:standard_lru; do
  slot="${s%%:*}"; pol="${s##*:}"
  printf 'slot %s %-17s ' "$slot" "$pol"
  grep -ohE "RLKV-STATS.*" "$PROJ/logs/serve_${pol}_s1200aba${slot}.log" 2>/dev/null \
    | tail -1 | tr ' ' '\n' \
    | grep -E "^evicted=|^regret_rate=|^q_busy=|^prov_cov=" | tr '\n' ' '
  grep -ohE "External prefix cache hit rate: [0-9.]+%" \
    "$PROJ/logs/serve_${pol}_s1200aba${slot}.log" 2>/dev/null | tail -1
done

echo
echo "### 1. DRIFT: slot3 - slot1 (same policy, ~63 min apart) ###"
.venv/bin/python3 analyze_paired.py "$A3" "$A1"

echo
echo "### 2. RAW policy vs each LRU anchor ###"
.venv/bin/python3 analyze_paired.py "$B" "$A1" "$A3"

echo
echo "### 3. DETRENDED policy effect: B - (A1+A3)/2 ###"
.venv/bin/python3 - "$A1" "$B" "$A3" <<'PY'
import json, math, sys

def ttft(path):
    # Pair on `index` and filter on `error`, EXACTLY as analyze_paired.load
    # does -- request index identifies the same prompt in every run. A second,
    # subtly different pairing rule here would make the detrended number
    # silently incomparable to the paired tables printed above it.
    rows = json.load(open(path))["results"]
    return {r["index"]: float(r["ttft"]) for r in rows
            if r.get("error") is None and r.get("ttft") is not None}

a1, b, a3 = (ttft(p) for p in sys.argv[1:4])
keys = sorted(set(a1) & set(b) & set(a3))
if not keys:
    print("!! no shared request ids -- cannot pair; check the results schema")
    sys.exit(0)

# Per-request: policy effect against the LRU anchors interpolated to B's slot.
d = [b[k] - 0.5 * (a1[k] + a3[k]) for k in keys]
n = len(d)
mean = sum(d) / n
var = sum((x - mean) ** 2 for x in d) / (n - 1)
se = math.sqrt(var / n)
t = mean / se if se else float("nan")

drift = [a3[k] - a1[k] for k in keys]
dm = sum(drift) / n

print(f"n={n} paired requests")
print(f"  within-session drift (A3-A1) mean = {dm:+.4f}s")
print(f"  DETRENDED policy effect          = {mean:+.4f}s  SE={se:.4f}  t={t:+.2f}"
      f"  {'SIGNIF' if abs(t) >= 2 else 'ns'}")
print()
print("  negative = learned FASTER than the LRU trend line.")
print("  If |drift| is comparable to the detrended effect, treat every TTFT")
print("  number from this rig as uninterpretable without an A-B-A anchor.")
PY
