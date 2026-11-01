#!/bin/bash
# T86 — THE LOAD AXIS ON LMCACHE: admission alone vs admission + the wait rule at concurrency 16 and 32, one session (2026-09-11).
#
# T76 found the two mechanisms SUBSTITUTE at concurrency 8: admission shrinks the footprint, the read queue never
# forms, and the wait rule goes quiet (84% declines alone, 1% beside admission; the rule adds +77 +/- 60 on top of
# admission). That is the standing congestion. Admission cannot react to a burst: if the load exceeds what the
# shrunken footprint absorbs, the queue returns, and only the read-time decision can answer it. This session pushes
# the load -- client concurrency 16 then 32, engine batch 8 (T70's level convention) -- and asks whether the rule
# comes back beside admission. Two arms per level, 1,000 requests each, hiloc4800L, 2 x 200 GB:
#   lm_<sfx>c16_admit / lm_<sfx>c16_both      lm_<sfx>c32_admit / lm_<sfx>c32_both
#
# PRE-REGISTERED (data/task_queue.json T86): t8 = admission -> both, per level.
#   PASSES (the read point returns under load) if t8 < -200 ms at t < -3 at either level AND the rule's decline share
#          beside admission there is >= 10% (T76: 1%).
#   REGISTERED NULL if |t8| <= 200 at both levels: the shrunken footprint absorbs the load; on this backend the write
#          side is sufficient up to concurrency 32 and the read-time decision has no regime of its own here.
#   FAILS if t8 > +200 at t > 3 at either level: the rule HURTS under load beside admission.
#   The admission-only arms are also reported against T76's admission rung at 8:4 (cross-session, informational).
#
#   Machinery is scripts/t86_load.sh's VERBATIM (itself T76's); what differs is the level loop (engine batch
#   and client concurrency), the arm list, the verify and the analysis. No stock arm here.
SUFFIX=${1:-l1}; SFX=""; [ "$SUFFIX" = l1 ] || SFX="_$SUFFIX"
LMP=lm_$SUFFIX
LOG=logs/t86_load${SFX}_chain.log; LOCK=logs/.t86_load${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "another t86 chain holds $LOCK"; exit 1; }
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
LEVELS="16:8 32:8"   # clientconcurrency:enginebatch, lightest first (T70's convention); T76 ran 8:4
say "T86 model=$(basename $MODEL) tp=$TP kv=$KV_BYTES prefill=${PREFILL_US}us/token disk=${LM_DISK_GB}G x ${TP} rank(s); levels=$LEVELS; reqs=$LM_REQS per arm"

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
# the ADMISSION-ONLY arm: the write mechanism reachable, the fetch rule NOT
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$ADMIT_ENV" \
  --expect admit_declined --expect admit_stored --name "${LMP}_admit" >> $LOG 2>&1 || PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$ADMIT_ENV" \
  --expect wait_decisions --name "${LMP}_admit (must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
if [ "$PRE_OK" != 1 ]; then
  say "ABORT: treatment preflight failed -- a mechanism is unreachable in the arm that needs it, or reachable in"
  say "       an arm that must not have it."
  echo "=== T86 NOT RUN: the arms are not distinct ===" >> $LOG
  exit 1
fi
say "treatment preflight: both mechanisms reachable in BOTH, admission alone in ADMIT (and the rule not)"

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
      nohup systemd-run --user --scope --quiet --unit=rlkv-t86-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
        .venv_lmcache/bin/vllm $SERVE_CMD "$MODEL" --port $LM_PORT --max-model-len 8192 --gpu-memory-utilization 0.90 \
        --max-num-seqs ${LV_SEQS:-4} --kv-cache-memory-bytes $KV_BYTES --tensor-parallel-size $TP --scheduling-policy priority >> "$SL" 2>&1 &
  else
    env PYTHONHASHSEED=0 LMCACHE_LOCAL_CPU=True LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB VLLM_USE_FLASHINFER_SAMPLER=0 \
      PYTHONPATH="$PWD/lmcache_hook" $EXTRA \
      $( [ "$DISK" = "1" ] && echo "LMCACHE_LOCAL_DISK=file://$LM_DISK_DIR/ LMCACHE_MAX_LOCAL_DISK_SIZE=$LM_DISK_GB" ) \
      nohup systemd-run --user --scope --quiet --unit=rlkv-t86-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
        .venv_lmcache/bin/vllm $SERVE_CMD "$MODEL" --port $LM_PORT --max-model-len 8192 --gpu-memory-utilization 0.90 \
        --max-num-seqs ${LV_SEQS:-4} --kv-cache-memory-bytes $KV_BYTES --tensor-parallel-size $TP --scheduling-policy priority \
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
    --base http://localhost:$LM_PORT --model "$MODEL" --rate 0.10 --burst 1 --concurrency ${LV_CONC:-8} --label "$( [ "$DISK" = stock ] && echo stock || echo lmcache )" --limit $LM_REQS \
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

for LV in $LEVELS; do
  LV_CONC=${LV%%:*}; LV_SEQS=${LV##*:}
  say "--- level $LV: client concurrency $LV_CONC, engine batch $LV_SEQS ---"
  lm_run ${LMP}c${LV_CONC}_admit   1 "$ADMIT_ENV"
  lm_run ${LMP}c${LV_CONC}_both    1 "$BOTH_ENV"
done

# ---------------------------------------------------------------- verify-by-effect + analysis
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | cut -d= -f2 | sort -n | tail -1; }
verify_load() {
  local WOK_L=1 B LV C
  for LV in $LEVELS; do C=${LV%%:*}
    local AL=logs/serve_lmcache_${LMP}c${C}_admit.log BL=logs/serve_lmcache_${LMP}c${C}_both.log
    B=$(grep -c 'LMCACHE WAIT RULE ACTIVE' "$AL" 2>/dev/null); [ "${B:-0}" = 0 ] || { say "  VERIFY FAIL: the admission-only arm at c$C carries the WAIT RULE"; WOK_L=0; }
    B=$(grep -c 'LMCACHE STORE ADMISSION ACTIVE' "$AL" 2>/dev/null); [ "${B:-0}" -gt 0 ] || { say "  VERIFY FAIL: the admission-only arm at c$C has no admission banner"; WOK_L=0; }
    local GD GC; GD=$(wstat gate_deferred "$AL"); GC=$(wstat gate_calls "$AL")
    say "  ${LMP}c${C}_admit: inert-cap check gate_calls=${GC:-0} (>0: the hook installed) gate_deferred=${GD:-0} (MUST be 0)"
    [ "${GC:-0}" -gt 0 ] && [ "${GD:-0}" = 0 ] || { say "  VERIFY FAIL: the 1 TB cap was not inert at c$C (or the hook never installed)"; WOK_L=0; }
    for P in 'LMCACHE WAIT RULE ACTIVE' 'LMCACHE STORE ADMISSION ACTIVE'; do
      B=$(grep -c "$P" "$BL" 2>/dev/null); [ "${B:-0}" -gt 0 ] || { say "  VERIFY FAIL: ${LMP}c${C}_both lacks '$P'"; WOK_L=0; }
    done
    local D F; D=$(wstat wait_defer "$BL"); F=$(wstat wait_fetch "$BL")
    say "  ${LMP}c${C}_both: the wait rule declined ${D:-0} of $(( ${D:-0} + ${F:-0} )) disk hits beside admission (T76 at 8:4: 1%)"
  done
  WOK=$WOK_L
}
verify_load
ARMS=""; for LV in $LEVELS; do C=${LV%%:*}; ARMS="$ARMS ${LMP}c${C}_admit ${LMP}c${C}_both"; done; ARMS=${ARMS# }
ALL=1; for A in $ARMS; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in $ARMS; do .venv/bin/python3 tools/arm_verdict.py "$A" --lmcache > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$WOK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis (the registration is printed before any number)"
  .venv/bin/python - "$LMP" "$LEVELS" >> $LOG 2>&1 <<'PY2'
import json, math, re, statistics as st, sys
LMP, LEVELS = sys.argv[1], sys.argv[2].split()
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def pair(a, b, lab):
    A, B = rows(a), rows(b); c = sorted(set(A) & set(B)); d = [B[i] - A[i] for i in c]
    m = st.mean(d); se = st.stdev(d)/math.sqrt(len(c))
    print(f"  {lab:<56}{m*1000:>+7.0f} +/- {se*1000:<4.0f} t={m/se:>+6.1f} n={len(c)}"); return m*1000, m/se
def share(arm):
    try:
        txt = open(f"logs/serve_lmcache_{arm}.log", errors="replace").read()
        d = max(int(x) for x in re.findall(r"wait_defer=(\d+)", txt) or [0]); f = max(int(x) for x in re.findall(r"wait_fetch=(\d+)", txt) or [0])
        return (100.0 * d / (d + f)) if d + f else None
    except Exception: return None
print("(T86) THE LOAD AXIS ON LMCACHE: admission alone vs + the wait rule (Crucial, LMCache 0.5.4, Llama-2 TP2, 2 x 200 GB, 1,000 req/arm, ONE session)")
print("  registered: t8 = admission -> both per level. PASSES (the read point returns) if t8 < -200 at t < -3 at either level")
print("  AND the rule's decline share beside admission there >= 10%; REGISTERED NULL if |t8| <= 200 at both levels; FAILS if")
print("  t8 > +200 at t > 3 at either level. T76 at 8:4: admission 7,566, both 7,644, t8 +77 +/- 60, decline share 1%.")
try:
    A8, B8 = rows("lm_s1_admit"), rows("lm_s1_both"); c8 = sorted(set(A8) & set(B8))
    print(f"  T76's admission rung at 8:4, from its banked arm: mean {st.mean(A8.values())*1000:.0f} ms (cross-session, informational)")
except Exception as e:
    print(f"  T76's reference is not banked ({e})")
res = []
for lv in LEVELS:
    c = lv.split(":")[0]; A, B = f"{LMP}c{c}_admit", f"{LMP}c{c}_both"
    print(f"\n  == level {lv} (client concurrency {c}, engine batch {lv.split(':')[1]})")
    for a, lab in ((A, "+admission"), (B, "+admission +RULE")):
        r = rows(a); print(f"  {a:<20}({lab:<16}) mean {st.mean(r.values())*1000:>7.0f} ms  n={len(r)}")
    t8, z8 = pair(A, B, f"  t8 admission -> both at c{c}      (does the rule ADD under load?)")
    s = share(B); print(f"  the wait rule beside admission declined {s if s is None else f'{s:.0f}%'} of disk hits at c{c}")
    res.append((c, t8, z8, s))
ret = [r for r in res if r[1] < -200 and r[2] < -3 and (r[3] or 0) >= 10]
hurt = [r for r in res if r[1] > 200 and r[2] > 3]
if ret:
    v = "PASS -- the read point RETURNS under load: " + "; ".join(f"c{c}: {t8:+.0f} ms, decline share {s:.0f}%" for c, t8, _, s in ret) + ". The write side sets the footprint; the read side handles what the footprint cannot absorb."
elif hurt:
    v = "FAIL CONDITION MET -- the rule HURTS beside admission under load: " + "; ".join(f"c{c}: {t8:+.0f}" for c, t8, _, _ in hurt) + "."
elif all(abs(r[1]) <= 200 for r in res):
    v = "REGISTERED NULL -- the shrunken footprint absorbs the load up to concurrency 32: " + "; ".join(f"c{c}: {t8:+.0f}" for c, t8, _, _ in res) + ". On this backend the write side is sufficient and the read-time decision has no regime of its own here."
else:
    v = "INCONCLUSIVE -- outside the null band without meeting either bar: " + "; ".join(f"c{c}: {t8:+.0f} (share {s})" for c, t8, _, s in res) + "; report the intervals."
print(f"\n  VERDICT: {v}")
PY2
  for LV in $LEVELS; do C=${LV%%:*}
    PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/${LMP}c${C}_admit.json" "results/prefetch_ceiling/${LMP}c${C}_both.json" >> $LOG 2>&1
  done
  echo "=== T86 COMPLETE ($ARMS) ===" >> $LOG
else
  echo "=== T86 FAILED: an arm did not bank, an arm carries the wrong mechanism, or an arm verdict is VOID ===" >> $LOG
  echo "ARM_FAILED t86_load $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
