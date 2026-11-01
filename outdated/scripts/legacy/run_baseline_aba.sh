#!/usr/bin/env bash
# RE-RUN THE settle1200 BASELINES WITH DRIFT ANCHORS.
#
# The recorded settle1200 table is drift-contaminated in a known direction: its
# three arms ran 18:59 / 19:30 / 20:00, drift penalises later arms, and the
# A-B-A control measured 93.8ms of within-session drift over 63 minutes. So
# Belady (+31m) carried ~46ms of penalty and PCR (+61m) ~92ms. Detrending on
# that basis suggests Belady's edge is UNDERSTATED and that "PCR ties LRU at
# n=1200" may reverse outright. This run settles it.
#
# DESIGN: A B A C A -- five arms, ~155 minutes.
#
#   slot 1  standard_lru        anchor A1
#   slot 2  belady_oracle       B
#   slot 3  standard_lru        anchor A2
#   slot 4  pcr_lookahead_lru   C
#   slot 5  standard_lru        anchor A3
#
# WHY FIVE AND NOT FOUR. Each policy is bracketed by ADJACENT anchors, so it is
# detrended against local drift rather than a global interpolation. More
# importantly, three anchors TEST LINEARITY, which the previous two-anchor
# design could only assume -- and that assumption is the largest caveat on the
# learned arm's 69.4ms. If (A2-A1) and (A3-A2) differ materially, drift is
# non-linear and every detrended number in this project needs revisiting.
#
# BELADY REUSES THE EXISTING TRACE (data/traces/settle1200.jsonl, recorded
# 2026-08-08 from an LRU pass over this exact workload). Safe only because
# block hashes reproduce across processes -- serve_env.sh pins PYTHONHASHSEED,
# verified in task #27. Without that the oracle silently degenerates to LRU,
# so check_trace_alignment() is a hard gate, not a diagnostic.
#
# READING ORDER:
#   1. linearity  (A2-A1) vs (A3-A2). If these disagree, stop and rethink.
#   2. drift      A3-A1 overall.
#   3. detrended  B - (A1+A2)/2  and  C - (A2+A3)/2.
#   4. cache metrics -- the veto. A real effect must move hit rate or regret.
set -u

PROJ=/home/alisher/RL_KV
cd "$PROJ" || exit 1

export CONCURRENCY="${CONCURRENCY:-8}"
export MAX_NUM_SEQS="${MAX_NUM_SEQS:-4}"
export SSD_BYTES="${SSD_BYTES:-24772608000}"           # 27,000 blocks
export DRAM_BYTES="${DRAM_BYTES:-12386304000}"         # 13,500 blocks
export KV_CACHE_BYTES="${KV_CACHE_BYTES:-1610612736}"  # 1.5GB

WORKLOAD="${WORKLOAD:-$PROJ/data/workload/loaded1200/requests.jsonl}"
TRACE="$PROJ/data/traces/settle1200.jsonl"
PORT="${PORT:-8055}"
OUT_DIR="$PROJ/results/settle1200"

if [ ! -s "$TRACE" ]; then
  echo "!!! no trace at $TRACE -- the oracle pass would run as plain LRU and"
  echo "!!! look like a null. Aborting before touching the GPU."
  exit 1
fi

echo "### NOTE: measures drift -- keep the box otherwise idle"

run_arm() {   # slot policy [envname envval]
  local slot="$1" policy="$2" envname="${3:-}" envval="${4:-}"
  local tag="s1200b${slot}"
  local out="$OUT_DIR/${tag}_${policy}.json"
  if [ -f "$out" ]; then
    echo "### skipping slot $slot $policy (exists)"; return 0
  fi
  echo "############ slot $slot: $policy [$tag] ############"
  if [ -n "$envname" ]; then
    env "$envname=$envval" RUN_TAG="$tag" \
      bash run_baseline.sh "$policy" "$PORT" "$WORKLOAD" "$out"
  else
    RUN_TAG="$tag" bash run_baseline.sh "$policy" "$PORT" "$WORKLOAD" "$out"
  fi
}

run_arm 1 standard_lru                          || exit 1
run_arm 2 belady_oracle      RLKV_TRACE_IN "$TRACE" || exit 1
run_arm 3 standard_lru                          || exit 1
run_arm 4 pcr_lookahead_lru                     || exit 1
run_arm 5 standard_lru                          || exit 1

A1="$OUT_DIR/s1200b1_standard_lru.json"
B="$OUT_DIR/s1200b2_belady_oracle.json"
A2="$OUT_DIR/s1200b3_standard_lru.json"
C="$OUT_DIR/s1200b4_pcr_lookahead_lru.json"
A3="$OUT_DIR/s1200b5_standard_lru.json"

echo
echo "############ BASELINE A-B-A-C-A DONE ############"
echo "### cache metrics -- the veto ###"
for s in 1:standard_lru 2:belady_oracle 3:standard_lru 4:pcr_lookahead_lru 5:standard_lru; do
  slot="${s%%:*}"; pol="${s##*:}"
  printf 'slot %s %-19s ' "$slot" "$pol"
  grep -ohE "RLKV-STATS.*" "$PROJ/logs/serve_${pol}_s1200b${slot}.log" 2>/dev/null \
    | tail -1 | tr ' ' '\n' | grep -E "^regret_rate=|^q_busy=" | tr '\n' ' '
  grep -ohE "External prefix cache hit rate: [0-9.]+%" \
    "$PROJ/logs/serve_${pol}_s1200b${slot}.log" 2>/dev/null | tail -1
done
echo
echo "### oracle alignment (must be ~100%, or Belady ran as LRU) ###"
grep -ohE "RLKV-ORACLE reqs.*" "$PROJ/logs/serve_belady_oracle_s1200b2.log" 2>/dev/null | tail -1

echo
echo "### raw paired table (all five arms) ###"
.venv/bin/python3 analyze_paired.py "$A1" "$B" "$A2" "$C" "$A3"

echo
echo "### linearity + detrended effects ###"
.venv/bin/python3 - "$A1" "$B" "$A2" "$C" "$A3" <<'PY'
import json, math, sys

def ttft(path):
    rows = json.load(open(path))["results"]
    return {r["index"]: float(r["ttft"]) for r in rows
            if r.get("error") is None and r.get("ttft") is not None}

a1, b, a2, c, a3 = (ttft(p) for p in sys.argv[1:6])
keys = sorted(set(a1) & set(b) & set(a2) & set(c) & set(a3))
n = len(keys)

def stat(d):
    m = sum(d) / len(d)
    v = sum((x - m) ** 2 for x in d) / (len(d) - 1)
    se = math.sqrt(v / len(d))
    return m, se, (m / se if se else float("nan"))

print(f"n={n} paired requests\n")

d1 = [a2[k] - a1[k] for k in keys]
d2 = [a3[k] - a2[k] for k in keys]
m1, s1, t1 = stat(d1)
m2, s2, t2 = stat(d2)
print("1. LINEARITY -- two consecutive drift segments, same policy each time")
print(f"   A2-A1 = {m1:+.4f}s  SE={s1:.4f}  t={t1:+.2f}")
print(f"   A3-A2 = {m2:+.4f}s  SE={s2:.4f}  t={t2:+.2f}")
md, sd_, td = stat([x - y for x, y in zip(d2, d1)])
print(f"   difference = {md:+.4f}s  SE={sd_:.4f}  t={td:+.2f} "
      f"{'-> NON-LINEAR, detrending is unsafe' if abs(td) >= 2 else '-> consistent with linear drift'}")

mo, so, to = stat([a3[k] - a1[k] for k in keys])
print(f"\n2. TOTAL DRIFT  A3-A1 = {mo:+.4f}s  SE={so:.4f}  t={to:+.2f}")

print("\n3. DETRENDED (negative = policy FASTER than the LRU trend line)")
for name, pol, lo, hi in (("belady_oracle", b, a1, a2),
                          ("pcr_lookahead", c, a2, a3)):
    m, se, t = stat([pol[k] - 0.5 * (lo[k] + hi[k]) for k in keys])
    print(f"   {name:<16} {m:+.4f}s  SE={se:.4f}  t={t:+.2f}  "
          f"{'SIGNIF' if abs(t) >= 2 else 'ns'}")
print("\n   Compare against the recorded settle1200 values, which had no")
print("   anchors: belady-lru -0.1430s (t=-4.22), pcr-lru -0.0118s (ns).")
PY
