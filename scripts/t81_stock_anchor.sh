#!/bin/bash
# T81 — THE STOCK-vLLM ANCHOR: native vLLM / LMCache cpu-only / LMCache disk + both mechanisms, one session (2026-09-11).
#
# WHY. T76's ladder is anchored on LMCache cpu-only, which already carries a DRAM tier; the paper's reader runs vanilla
# vLLM with its GPU prefix cache and nothing else. Without a stock arm in the SAME session, "the tier becomes free"
# (T76: cpu-only -> both +20 +/- 63 ms) has no anchor to what people actually run. Three arms, 1,000 requests each:
#
#   lm_<sfx>_stock     native vLLM: the same binary, flags, scope and GPU KV budget as the LMCache arms, minus every
#                      tier -- no --kv-transfer-config, no LMCACHE_* variable, no hook on PYTHONPATH. run_baseline.sh's
#                      NO_TIERING=1 is the same idea in our harness; this one shares the ladder's engine launch so the
#                      only difference between the arms is what is tiered.
#   lm_<sfx>_cpuonly   LMCache 0.5.4, CPU backend only (T76's reference rung)
#   lm_<sfx>_both      LMCache disk (2 x 200 GB, capacity-matched) + the wait rule + store admission (T76's fifth rung)
#
# PRE-REGISTERED (data/task_queue.json T81). This is an ANCHOR, not a contest:
#   VALID iff all three arms bank with verdict PASS and both LMCache arms serve hits. Report
#     t_a = stock -> cpu-only      (what LMCache's CPU tier is worth against native vLLM)
#     t_b = cpu-only -> both       (T76's headline, replicated in a second session; EXPECTED within +/- 300 ms of +20)
#     t_c = stock -> both          (the whole story in one number)
#   FAILS if the stock arm cannot run connector-less (then it is reported as such and nothing is claimed), or if
#     t_b > +500 ms, which would contradict T76 and reopen the parity claim.
#
#   VERIFY-BY-EFFECT: the stock arm's serve log carries the STOCK VLLM ARM banner and NO tier stats line, NO LMCache
#   line and NO connector (tools/effect_gate.py and tools/arm_verdict.py key on that banner); cpu-only carries neither
#   mechanism's banner; both carries both banners and the rule decides. The LMCache-hook preflight proves the BOTH
#   env reaches both mechanisms, each deciding both ways, and that the control reaches neither.
#
#   Machinery is scripts/t81_stock_anchor.sh's VERBATIM (itself T46's); what differs is the arm list, the stock
#   launch branch, the verify and the analysis.
SUFFIX=${1:-n1}; SFX=""; [ "$SUFFIX" = n1 ] || SFX="_$SUFFIX"
LMP=lm_$SUFFIX
LOG=logs/t81_stock_anchor${SFX}_chain.log; LOCK=logs/.t81_stock_anchor${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "another t81 chain holds $LOCK"; exit 1; }
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
restore_profile() { sudo -n powerprofilesctl set balanced 2>/dev/null; }
trap 'restore_profile; rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
export TIER_DIR=/mnt/tier/ssd_tier; LM_DISK_DIR=/mnt/tier/lmcache_disk; TRIM=0; PROFILE=performance
mountpoint -q /mnt/tier || { say "ABORT: /mnt/tier is not mounted"; exit 1; }
[ "$(tools/tier_ident.sh /mnt/tier/ssd_tier 2>/dev/null | sed -n 's/^TIER_DRIVE=//p')" = crucial ] || { say "ABORT: /mnt/tier is not the Crucial (identity is by serial, not by nvme name)"; exit 1; }
V='vllm '   # split literal: a command line that CONTAINS the engine's two-word name must not read as an engine
case "$TIER_DIR" in /mnt/tier/*) ;; *) say "ABORT: refusing to clear TIER_DIR='$TIER_DIR'"; exit 1;; esac
if ! pgrep -f "${V}serve" >/dev/null 2>&1; then
  RES=$(du -sBG "$TIER_DIR" 2>/dev/null | cut -f1); find "${TIER_DIR:?}" -mindepth 1 -delete 2>/dev/null || true
  mkdir -p "$LM_DISK_DIR"; RES2=$(du -sBG "$LM_DISK_DIR" 2>/dev/null | cut -f1); find "${LM_DISK_DIR:?}" -mindepth 1 -delete 2>/dev/null || true
  say "cleared stale residue: tier ${RES:-?}, lmcache disk ${RES2:-?} (both are re-cleared at each engine start)"
fi
FREE=$(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9)
[ "${FREE:-0}" -ge 500 ] || { say "ABORT: /mnt/tier has only ${FREE}G free after clearing, need >= 500G"; exit 1; }
say "substrate PRE-REGISTERED (Crucial): TIER_DIR='$TIER_DIR' LM_DISK_DIR='$LM_DISK_DIR' on $(findmnt -no SOURCE,OPTIONS /mnt/tier), ${FREE}G free"
LMV=$(.venv_lmcache/bin/pip show lmcache 2>/dev/null | awk '/^Version:/{print $2}')
[ "$LMV" = "0.5.4" ] || { say "ABORT: LMCache in .venv_lmcache is '$LMV', the registration says 0.5.4"; exit 1; }
say "lmcache version asserted: $LMV (vllm $(.venv_lmcache/bin/pip show vllm 2>/dev/null | awk '/^Version:/{print $2}') in .venv_lmcache); page cache NOT dropped between arms -- device_reads records block-layer bytes per arm"
if [ -n "$PROFILE" ]; then sudo -n powerprofilesctl set "$PROFILE" 2>>$LOG && say "profile set: $(powerprofilesctl get)"; fi
PORT=8071
MODEL=$PWD/models/llama-2-7b-hf
TP=2                       # Llama-2 is TP=2, and the per-rank disk arithmetic below depends on it
KV_BYTES=17179869184       # T34a's Llama-2 KV budget verbatim
PREFILL_US=300             # T46/T49c11/T54's Llama-2 constant, kept so this REPLICATES them rather than varying two things
LM_CPU_GB=16; LM_DISK_GB=200; LM_REQS=1000; LM_MEM_MAX=120G; LM_PORT=8056; SERVE_CMD=serve
WORKLOAD=$PWD/data/workload/hiloc4800L/requests.jsonl
say "T81 model=$(basename $MODEL) tp=$TP kv=$KV_BYTES prefill=${PREFILL_US}us/token disk=${LM_DISK_GB}G x ${TP} rank(s) = $((TP*LM_DISK_GB))G total, capacity-matched to our own tier; reqs=$LM_REQS"

# THE ARMS' ENVIRONMENTS, defined ONCE and shared by the preflight and the arms. A preflight that checks a string
# the arm does not receive proves nothing about the arm; on 09-10 T68 proved something about an EMPTY string,
# because its envs were assigned forty lines below the preflight that read them. tests/test_preflight_after_env.py
# now enforces the order, and defining them here keeps this runner on the right side of it.
CTRL_ENV=""                                                    # cpu-only and plain disk set no RLKV variable at all
WAIT_ENV="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=wait RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US"
BOTH_ENV="$WAIT_ENV RLKV_LMCACHE_ADMIT_MIN_TOUCH=2"            # the same rule, plus the write-side mechanism
# THE FIFTH RUNG (added 09-10 after the user asked whether the two mechanisms STACK). Admission needs the hook
# installed, and lmcache_hook/sitecustomize.py installs it only when RLKV_LMCACHE_GATE_BYTES is set -- so running
# admission ALONE means installing the hook under a cap that cannot bind. T62 did exactly this: 1 TB on a 916 GB
# tier, verified inert (gate_calls 9,924, gate_deferred 0). Without this rung the ladder measures the pair and
# cannot say WHICH mechanism carries it, which is the question worth asking: in T54 the wait rule's decline share
# fell from 90% to 1% once admission ran, so they may SUBSTITUTE rather than stack.
INERT_GATE="RLKV_LMCACHE_GATE_BYTES=1000000000000"
ADMIT_ENV="$INERT_GATE RLKV_LMCACHE_ADMIT_MIN_TOUCH=2"          # the write mechanism with the fetch path untouched

# TREATMENT PREFLIGHT for the LMCACHE HOOK (09-10). Until now tools/treatment_preflight.py knew only our own tier,
# so an LMCache arm's treatment was verified for the first time by the effect gate -- ten minutes of engine time
# and hundreds of GB of writes into a 3.3 hour run. That is the same blind spot that let the hook run on the wrong
# code path TWICE (see tools/effect_gate.py's header). --lmcache imports the hook in a child carrying this arm's
# env and drives the real decision function, which costs no writes and no engine.
#
# It requires the rule to decide BOTH WAYS -- wait_defer AND wait_fetch -- not merely to run. A rule that can only
# decline, or only fetch, is a constant, and that is exactly what T55's priced admitter turned out to be today
# when half its decisions took a default branch.
PRE_OK=1
# the BOTH arm: fetch AND write mechanisms, each deciding both ways
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$BOTH_ENV" \
  --expect wait_decisions --expect wait_defer --expect wait_fetch \
  --expect admit_declined --expect admit_stored --name "${LMP}_both" >> $LOG 2>&1 || PRE_OK=0
# the CONTROL: neither mechanism may be reachable
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$CTRL_ENV" \
  --expect wait_decisions --name "${LMP}_cpuonly (must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$CTRL_ENV" \
  --expect admit_declined --name "${LMP}_cpuonly (must NOT admit)" >> $LOG 2>&1 && PRE_OK=0
if [ "$PRE_OK" != 1 ]; then
  say "ABORT: treatment preflight failed -- a mechanism is unreachable in the arm that needs it, or reachable in"
  say "       the control. An anchor whose arms are not distinct anchors nothing."
  echo "=== T81 NOT RUN: the arms are not distinct ===" >> $LOG
  exit 1
fi
say "treatment preflight: both mechanisms reachable and deciding both ways in the BOTH env, neither in the control"

Q=0
say "waiting for 5 quiet minutes (no engine)"
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done


temps() { tail -1 logs/nvme_temp.csv 2>/dev/null; }
TIER_NVME=$(tools/tier_ident.sh "${TIER_DIR:-${RLKV_SSD_DIR:-data/ssd_tier}}" 2>/dev/null | sed -n 's/^TIER_DEVICE=//p')
TIER_NVME=${TIER_NVME:-/dev/nvme0n1}
thermal() {
  sudo -n /usr/sbin/nvme smart-log "${TIER_NVME:-/dev/nvme0n1}" 2>/dev/null \
    | awk -F: '/Thermal Management T1 Total Time/{t1=$2} /Thermal Management T2 Total Time/{t2=$2}
               END{gsub(/[ \t]/,"",t1); gsub(/[ \t]/,"",t2); printf "t1=%s t2=%s", t1?t1:"?", t2?t2:"?"}'
}
hard_teardown() {
  tools/reap_engine.sh >> $LOG 2>&1 || true
  pkill -9 -f 'from multiprocessing.spawn' 2>/dev/null; sleep 10
  for i in $(seq 1 30); do
    BUSY=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null | wc -l)
    [ "$BUSY" = "0" ] && return 0; sleep 10
  done
  say "  WARNING: GPUs still busy after teardown -- refusing to start another engine"; return 1
}
lm_arm() { # tag disk_on extra_env
  local ARM=$1 DISK=$2 EXTRA=${3:-} B='bench_cl'
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 30
  tools/reap_shm.sh >> $LOG 2>&1
  tools/cool_down.sh auto 1200 "$LOG"
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED for $ARM"; return 1; }
  .venv/bin/python3 tools/check_mem_budget.py --cpu-gb "$LM_CPU_GB" --tp "$TP" >> $LOG 2>&1 || { say "MEM BUDGET REFUSED for $ARM"; return 1; }
  rm -f "logs/.effect_fail_${ARM}"; find "${LM_DISK_DIR:?}" -mindepth 1 -delete; mkdir -p "$LM_DISK_DIR"
  case "$TIER_DIR" in /mnt/tier/*) find "${TIER_DIR:?}" -mindepth 1 -delete 2>/dev/null || true;; esac
  local FREE_NOW; FREE_NOW=$(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9)
  # LMCACHE_MAX_LOCAL_DISK_SIZE IS PER RANK (09-06: l6 filled the drive with 2 x 800 at TP=2). Qwen runs ONE rank,
  # so the requirement is TP x cap + margin, not the 2x T46 hard-coded -- copying that constant here would demand
  # 850 GB on a drive that has ~856 and abort the run for a footprint it does not have.
  local NEED=$((TP * LM_DISK_GB + 50))
  [ "${FREE_NOW:-0}" -ge "$NEED" ] || { say "ABORT $ARM: /mnt/tier has only ${FREE_NOW}G free before the engine (need >= ${NEED}G for ${TP} x ${LM_DISK_GB}G plus margin)"; return 1; }
  say "free space before $ARM: ${FREE_NOW}G (need ${NEED}G; tier + LMCache residue cleared)"
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json"
  local SL=logs/serve_lmcache_${ARM}.log; local TH0; TH0=$(thermal)
  say "=== $ARM START (lmcache $LMV, disk=$DISK, tier=$LM_DISK_DIR nvme=$(temps) thermal_before: $TH0 cached_kB=$(awk '/^Cached:/{print $2}' /proc/meminfo)) ==="
  tools/device_reads.sh begin "$ARM" "$TIER_NVME" >> $LOG 2>&1
  if [ "$DISK" = "stock" ]; then
    # T81: NATIVE vLLM. The same binary, flags, scope and memory cap as the LMCache arms, minus everything tiered: no
    # --kv-transfer-config, no LMCACHE_* variable, no hook on PYTHONPATH. The banner is written FIRST, so the effect
    # gate and the verdict key on what the arm IS rather than on its name.
    echo "RLKV: STOCK VLLM ARM (native vLLM, GPU prefix cache only: no kv-transfer connector, no LMCache, no RLKV hook)" > "$SL"
    env PYTHONHASHSEED=0 VLLM_USE_FLASHINFER_SAMPLER=0 \
      nohup systemd-run --user --scope --quiet --unit=rlkv-t81-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
        .venv_lmcache/bin/vllm $SERVE_CMD "$MODEL" --port $LM_PORT --max-model-len 8192 --gpu-memory-utilization 0.90 \
        --max-num-seqs 4 --kv-cache-memory-bytes $KV_BYTES --tensor-parallel-size $TP --scheduling-policy priority >> "$SL" 2>&1 &
  else
    env PYTHONHASHSEED=0 LMCACHE_LOCAL_CPU=True LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB VLLM_USE_FLASHINFER_SAMPLER=0 \
      PYTHONPATH="$PWD/lmcache_hook" $EXTRA \
      $( [ "$DISK" = "1" ] && echo "LMCACHE_LOCAL_DISK=file://$LM_DISK_DIR/ LMCACHE_MAX_LOCAL_DISK_SIZE=$LM_DISK_GB" ) \
      nohup systemd-run --user --scope --quiet --unit=rlkv-t81-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
        .venv_lmcache/bin/vllm $SERVE_CMD "$MODEL" --port $LM_PORT --max-model-len 8192 --gpu-memory-utilization 0.90 \
        --max-num-seqs 4 --kv-cache-memory-bytes $KV_BYTES --tensor-parallel-size $TP --scheduling-policy priority \
        --kv-transfer-config '{"kv_connector":"LMCacheConnectorV1","kv_role":"kv_both"}' > "$SL" 2>&1 &
  fi
  local SRV=$! LAST_SZ=0 STUCK=0
  for i in $(seq 1 150); do
    grep -q "Application startup complete" "$SL" 2>/dev/null && break
    local SZ; SZ=$(stat -c%s "$SL" 2>/dev/null || echo 0)
    if [ "$SZ" = "$LAST_SZ" ]; then STUCK=$((STUCK+1)); else STUCK=0; fi; LAST_SZ=$SZ
    [ "$STUCK" -ge 30 ] && { say "  $ARM: log frozen 5 min -> wedged"; break; }
    sleep 10
  done
  grep -q "Application startup complete" "$SL" || { tools/device_reads.sh end "$ARM" "$TIER_NVME" >> $LOG 2>&1; return 7; }
  say "$ARM engine up"
  ( LAST=-1; ST=0
    EDONE=0; for i in $(seq 1 300); do sleep 300
      N=$(grep -c "200 OK" "$SL" 2>/dev/null || echo 0)
      NEXT=$(( (N / 300) * 300 ))
      if [ "${N:-0}" -ge 300 ] && [ "$NEXT" -gt "$EDONE" ]; then EDONE=$NEXT
        .venv/bin/python3 tools/effect_gate.py "$ARM" --at "$EDONE" >> $LOG 2>&1 || { say "  EFFECT GATE FAILED on $ARM at $EDONE requests -- ending the arm (no retry)"; touch "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; }
      fi
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 3 ] && { say "  $ARM WEDGED"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi; LAST=$N
    done ) & local WD=$!
  RLKV_SSD_DIR=$LM_DISK_DIR RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json RLKV_CHECKPOINT_EVERY=200 \
  .venv/bin/python3 "${B}ient.py" --requests "$WORKLOAD" \
    --base http://localhost:$LM_PORT --model "$MODEL" --rate 0.10 --burst 1 --concurrency 8 --label "$( [ "$DISK" = stock ] && echo stock || echo lmcache )" --limit $LM_REQS \
    --out "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "$ARM client exit $? (cached_kB=$(awk '/^Cached:/{print $2}' /proc/meminfo) thermal_after: $(thermal))"
  tools/device_reads.sh end "$ARM" "$TIER_NVME" >> $LOG 2>&1
  kill $WD 2>/dev/null; kill -TERM $SRV 2>/dev/null; sleep 20; hard_teardown
  [ -s "results/prefetch_ceiling/${ARM}.json" ]
}
lm_run() { # tag disk_on extra_env
  tools/arm_banked.sh "$1" "$LM_DISK_DIR" && { say "$1 already banked ON THIS DRIVE — skipping (resume)"; return 0; }
  for ATTEMPT in 1 2 3; do
    lm_arm "$@" && { say "  BANKED $1"; .venv/bin/python3 tools/arm_verdict.py "$1" --lmcache >> $LOG 2>&1 || say "  ARM VERDICT VOID for $1 -- see the lines above; the analysis will refuse the set"; return 0; }
    [ -f "logs/.effect_fail_$1" ] && { say "$1 EFFECT GATE FAILED -- not retried"; rm -f "logs/.effect_fail_$1"; hard_teardown; return 1; }
    say "$1 attempt $ATTEMPT failed; teardown then retry"
    hard_teardown || { say "$1 ABORTING: could not free the GPUs"; return 1; }
  done
  say "$1 GAVE UP after 3 attempts"; return 1
}

lm_run ${LMP}_stock         stock ""
lm_run ${LMP}_cpuonly       0 "$CTRL_ENV"
lm_run ${LMP}_both          1 "$BOTH_ENV"

# ---------------------------------------------------------------- verify-by-effect + analysis
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | cut -d= -f2 | sort -n | tail -1; }
verify_anchor() {
  local WOK_L=1 B
  local S=logs/serve_lmcache_${LMP}_stock.log C=logs/serve_lmcache_${LMP}_cpuonly.log BO=logs/serve_lmcache_${LMP}_both.log
  B=$(grep -c 'STOCK VLLM ARM' "$S" 2>/dev/null); [ "${B:-0}" -gt 0 ] || { say "  VERIFY FAIL: the stock arm has no STOCK VLLM ARM banner"; WOK_L=0; }
  for P in 'RLKV-SSD tier=' 'LMCache hit tokens' 'RLKV-LMCACHE' 'kv_connector' 'OffloadingConnector'; do
    B=$(grep -c "$P" "$S" 2>/dev/null); [ "${B:-0}" = 0 ] || { say "  VERIFY FAIL: '$P' appears in the stock arm -- it is not native vLLM"; WOK_L=0; }
  done
  for P in 'LMCACHE WAIT RULE ACTIVE' 'LMCACHE STORE ADMISSION ACTIVE'; do
    B=$(grep -c "$P" "$C" 2>/dev/null); [ "${B:-0}" = 0 ] || { say "  VERIFY FAIL: '$P' appears in cpu-only, which must be a control"; WOK_L=0; }
    B=$(grep -c "$P" "$BO" 2>/dev/null); [ "${B:-0}" -gt 0 ] || { say "  VERIFY FAIL: both lacks '$P'"; WOK_L=0; }
  done
  local D F AO AD
  D=$(wstat wait_defer "$BO"); F=$(wstat wait_fetch "$BO"); AO=$(wstat admit_offers "$BO"); AD=$(wstat admit_declined "$BO")
  say "  ${LMP}_both: wait rule declined ${D:-0} of $(( ${D:-0} + ${F:-0} )) disk hits; admission declined ${AD:-0} of ${AO:-0} store offers (T76: 6 of ~200 and most offers)"
  [ "${AD:-0}" -gt 0 ] || { say "  VERIFY FAIL: admission never declined a store -- it is not a policy"; WOK_L=0; }
  WOK=$WOK_L
}
verify_anchor
ARMS="${LMP}_stock ${LMP}_cpuonly ${LMP}_both"
ALL=1; for A in $ARMS; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in $ARMS; do .venv/bin/python3 tools/arm_verdict.py "$A" --lmcache > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$WOK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis (the registration is printed before any number)"
  .venv/bin/python - "$LMP" >> $LOG 2>&1 <<'PY2'
import json, math, statistics as st, sys
LMP = sys.argv[1]
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def dev(a):
    try:
        d = json.load(open(f"logs/device_reads_{a}.json")); return d["bytes_read"]/1e9, d["bytes_written"]/1e9
    except Exception: return None, None
def pair(a, b, lab):
    A, B = rows(a), rows(b); c = sorted(set(A) & set(B)); d = [B[i] - A[i] for i in c]
    m = st.mean(d); se = st.stdev(d)/math.sqrt(len(c))
    print(f"  {lab:<54}{m*1000:>+7.0f} +/- {se*1000:<4.0f} t={m/se:>+6.1f} n={len(c)}"); return m*1000, m/se
S, C, BO = (f"{LMP}_stock", f"{LMP}_cpuonly", f"{LMP}_both")
print("(T81) THE STOCK-vLLM ANCHOR (Crucial, Llama-2 TP2, LMCache 0.5.4 at 2 x 200 GB, 1,000 req/arm, ONE session)")
print("  registered: an ANCHOR, not a contest. VALID iff all three arms bank with verdict PASS and both LMCache arms")
print("  serve hits. t_b = cpu-only -> both is T76's headline replicated: EXPECTED within +/- 300 ms of +20; FAILS the")
print("  parity claim if > +500. t_a and t_c are reported, not judged.")
for a, lab in ((S, "stock vLLM"), (C, "LMCache cpu-only"), (BO, "LMCache disk +BOTH")):
    r = rows(a); rd, wr = dev(a)
    print(f"  {a:<22}({lab:<18}) mean {st.mean(r.values())*1000:>7.0f} ms  n={len(r):<5} "
          f"read {'?' if rd is None else f'{rd:7.1f}'} GB  wrote {'?' if wr is None else f'{wr:7.1f}'} GB")
ta, za = pair(S, C,  "t_a stock -> cpu-only           (LMCache's CPU tier vs native)")
tb, zb = pair(C, BO, "t_b cpu-only -> both            (T76's headline, second session)")
tc, zc = pair(S, BO, "t_c stock -> both               (the whole story)")
if abs(tb - 20) <= 300:
    v = f"VALID, EXPECTED -- parity replicates ({tb:+.0f} vs T76's +20): the disk tier with both mechanisms costs nothing against cpu-only, in a second session."
elif tb > 500:
    v = f"VALID, CONTRADICTS T76 -- cpu-only -> both is {tb:+.0f} ms here: the parity claim is reopened and must be reported as two sessions disagreeing."
else:
    v = f"VALID, OUTSIDE THE EXPECTED BAND ({tb:+.0f} ms): report both sessions' intervals side by side; claim parity only if they overlap."
print(f"  VERDICT: {v}")
print(f"  ANCHOR: against native vLLM, LMCache's CPU tier is worth {-ta:+.0f} ms and the disk tier with our two mechanisms {-tc:+.0f} ms per request.")
PY2
  for P in "${LMP}_stock ${LMP}_cpuonly" "${LMP}_cpuonly ${LMP}_both" "${LMP}_stock ${LMP}_both"; do
    set -- $P
    PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$1.json" "results/prefetch_ceiling/$2.json" >> $LOG 2>&1
  done
  echo "=== T81 COMPLETE ($ARMS) ===" >> $LOG
else
  echo "=== T81 FAILED: an arm did not bank, the stock arm is not native, a rung carries the wrong mechanism, or an arm verdict is VOID ===" >> $LOG
  echo "ARM_FAILED t81_stock_anchor $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
