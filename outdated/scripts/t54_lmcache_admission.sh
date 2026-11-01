#!/bin/bash
# T54 — STORE ADMISSION ON LMCACHE'S WRITE PATH (09-07 16:20; the user: "seems like t54 is an important task, can we
# build it first and add it to the queue"). Crucial, same session, one engine at a time, T44's lm_arm machinery verbatim
# (PYTHONHASHSEED=0, ENOSPC guard, repeating effect gate, arm verdict), T46's disk config verbatim (2 x 400 GB per rank).
#
# WHY. T46 w9: with the wait rule declining 90% of its disk reads, LMCache's disk tier is STILL +1,095 +/- 40 ms worse
# than no disk at all -- and that arm WROTE 2,966 GB per 1,000 requests (plain disk 1,799, cpu-only 0). LMCache stores
# every chunk, and a hit the rule declines is recomputed and stored AGAIN. The hypothesis this task tests: the residual
# is the write side. C11's criterion prices it -- a KV write is worth P(reuse) x (recompute - read), so on a tier whose
# read loses to the recompute a write is worth less than nothing even if the block is reused. The rule is T21's and is
# classical (Flashield line): admit a chunk on its 2nd OFFER, recompute it before that.
#
# THE THRESHOLD IS 2, NOT 3 (09-07 17:45, before the arm ran): every live admission arm on OUR stack runs
# RLKV_STORE_ADMIT_SEEN=2 (T21 09-02, T36 09-07 -- "stored only after the engine has asked for it twice"), so a 3 here
# would make the two results incomparable, which is the whole point of running it. The counted event differs by
# construction and the correspondence is exact for the decision: our tier counts LOOKUPS of a key, this counts store
# OFFERS, and an unstored chunk produces exactly one lookup and one offer per request that wants it.
# (The simulator's 85.4% / +28.8% figure in C11 is a touch >= 3 number and is NOT this rule -- see C11's claim text.)
#   lm_<sfx>_rule        LMCache 0.5.4, disk tier + the WAIT RULE                  -- T46 w9's arm, the reference
#   lm_<sfx>_rule_admit  + store admission (RLKV_LMCACHE_ADMIT_MIN_TOUCH=2)        -- the arm under test
# Both arms carry the wait rule, so the ONE variable is the write path.
#
# PRE-REGISTERED 2026-09-07 16:20, before any arm ran (V = rule minus rule+admission; POSITIVE = admission is faster):
#   PASSES if device WRITES at least halve AND V > +500 ms at t > 3 -- the residual is the write side, and C11's
#          criterion closes it on someone else's shipped system.
#   FAILS  if writes halve and |V| <= 500 ms (the writes were not the residual: report the negative, it bounds the
#          hypothesis) or if writes do not fall by 30% (the hook missed the store path -- a build failure, not a result).
#   Verify-by-effect: the wait banner AND the admission banner; admit_declined > 0 and admit_stored > 0 by 300 requests
#   (all-decline or all-admit is a broken rule, not a policy); device_reads writes compared at the end.
SUFFIX=${1:-s1}; SFX=""; [ "$SUFFIX" = s1 ] || SFX="_$SUFFIX"
LMP=lm_$SUFFIX   # arm-label prefix follows the suffix (10:20 lesson: hard-coded labels made the l5 re-run skip every arm as banked)
LOG=logs/t54_lmcache_admission${SFX}_chain.log; LOCK=logs/.t54_lmcache_admission${SFX}.lock   # per-suffix log: a re-run never overwrites a banked run's log
mkdir "$LOCK" 2>/dev/null || { echo "another t54 chain holds $LOCK"; exit 1; }
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
restore_profile() { sudo -n powerprofilesctl set balanced 2>/dev/null; }
trap 'restore_profile; rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
export TIER_DIR=/mnt/tier/ssd_tier; LM_DISK_DIR=/mnt/tier/lmcache_disk; TRIM=0; PROFILE=performance
mountpoint -q /mnt/tier || { say "ABORT: /mnt/tier is not mounted"; exit 1; }
# 09-09: this compared the kernel device name, which is NOT stable -- the 09-08 23:50 reboot swapped ours
# (Crucial nvme1n1 -> nvme0n1) and this guard would have aborted every runner in the tree. The intent was
# always "am I on the Crucial", so ask that: tier_ident.sh identifies the drive by serial, then model.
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
say "lmcache version asserted: $LMV (vllm $(.venv_lmcache/bin/pip show vllm 2>/dev/null | awk '/^Version:/{print $2}') in .venv_lmcache); page cache NOT dropped between arms (sudo -n refuses drop_caches) -- device_reads records block-layer bytes per arm"
if [ -n "$PROFILE" ]; then sudo -n powerprofilesctl set "$PROFILE" 2>>$LOG && say "profile set: $(powerprofilesctl get)"; fi
Q=0
say "waiting for 5 quiet minutes (no engine)"
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done

PORT=8065
MODEL=$PWD/models/llama-2-7b-hf   # 19:15 lesson: dropped when this file was assembled from T34a -> the engine got an empty repo id
LM_CPU_GB=16; LM_DISK_GB=400; LM_REQS=1000; LM_MEM_MAX=120G; LM_PORT=8056; SERVE_CMD=serve   # split so this file never carries the engine's two-word name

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
# Mean secondary-tier lookup wait so far, from the live engine (outer counter, not tiering_).
wait_now() {
  curl -s -m 5 "localhost:$PORT/metrics" 2>/dev/null | awk '
    $1 ~ /^vllm:kv_offload_lookup_async_delay_seconds_sum\{/   {s=$2}
    $1 ~ /^vllm:kv_offload_lookup_async_delay_seconds_count\{/ {c=$2}
    END {if (c > 0) printf "%.2f", s/c}'
}

# run_arm TAG ROLE REFTAG GUARD [extra_env]
#   ROLE=first  -> absolute guard (ABS_LIMIT at >= 1,200 requests)
#   ROLE=second -> relative guard against REFTAG's milestone waits
#   GUARD=0     -> watch and record, never abort
# returns 0 banked, 1 failed, 2 aborted by the guard
hard_teardown() {
  tools/reap_engine.sh >> $LOG 2>&1 || true
  pkill -9 -f 'from multiprocessing.spawn' 2>/dev/null; sleep 10
  for i in $(seq 1 30); do
    BUSY=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null | wc -l)
    [ "$BUSY" = "0" ] && return 0; sleep 10
  done
  say "  WARNING: GPUs still busy after teardown -- refusing to start another engine"; return 1
}
lm_arm() { # tag disk_on extra_env   (lmcache_set.sh's start_arm, moved to the Crucial: disk under /mnt/tier, device_reads, version stamp)
  local ARM=$1 DISK=$2 EXTRA=${3:-} B='bench_cl'
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 30
  tools/reap_shm.sh >> $LOG 2>&1
  tools/cool_down.sh auto 1200 "$LOG"
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED for $ARM"; return 1; }
  .venv/bin/python3 tools/check_mem_budget.py --cpu-gb "$LM_CPU_GB" --tp 2 >> $LOG 2>&1 || { say "MEM BUDGET REFUSED for $ARM"; return 1; }
  rm -f "logs/.effect_fail_${ARM}"; find "${LM_DISK_DIR:?}" -mindepth 1 -delete; mkdir -p "$LM_DISK_DIR"
  # ENOSPC GUARD (09-03): T44 runs right after T34a's vLLM arms, whose ~400 GB tier residue is otherwise cleared only by
  # the next vLLM engine; clear it here and re-check free space before EVERY LMCache engine (800 GB disk cache follows).
  case "$TIER_DIR" in /mnt/tier/*) find "${TIER_DIR:?}" -mindepth 1 -delete 2>/dev/null || true;; esac
  local FREE_NOW; FREE_NOW=$(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9)
  local NEED=$((2 * LM_DISK_GB + 50))   # 09-06: LMCACHE_MAX_LOCAL_DISK_SIZE is PER RANK (TP=2 -> 2 x cap on the drive); l6 filled the drive with 2 x 800
  [ "${FREE_NOW:-0}" -ge "$NEED" ] || { say "ABORT $ARM: /mnt/tier has only ${FREE_NOW}G free before the engine (need >= 820G: an 800 GB LMCache disk on a 916 GB drive that holds ~60 GB of models)"; return 1; }
  say "free space before $ARM: ${FREE_NOW}G (tier + LMCache residue cleared)"
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json"
  local SL=logs/serve_lmcache_${ARM}.log; local TH0; TH0=$(thermal)
  say "=== $ARM START (lmcache $LMV, disk=$DISK, tier=$LM_DISK_DIR nvme=$(temps) thermal_before: $TH0 cached_kB=$(awk '/^Cached:/{print $2}' /proc/meminfo)) ==="
  tools/device_reads.sh begin "$ARM" "$TIER_NVME" >> $LOG 2>&1
  env PYTHONHASHSEED=0 LMCACHE_LOCAL_CPU=True LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB VLLM_USE_FLASHINFER_SAMPLER=0 \
    PYTHONPATH="$PWD/lmcache_hook" $EXTRA \
    $( [ "$DISK" = "1" ] && echo "LMCACHE_LOCAL_DISK=file://$LM_DISK_DIR/ LMCACHE_MAX_LOCAL_DISK_SIZE=$LM_DISK_GB" ) \
    nohup systemd-run --user --scope --quiet --unit=rlkv-lm3-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
      .venv_lmcache/bin/vllm $SERVE_CMD "$MODEL" --port $LM_PORT --max-model-len 8192 --gpu-memory-utilization 0.90 \
      --max-num-seqs 4 --kv-cache-memory-bytes 17179869184 --tensor-parallel-size 2 --scheduling-policy priority \
      --kv-transfer-config '{"kv_connector":"LMCacheConnectorV1","kv_role":"kv_both"}' > "$SL" 2>&1 &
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
    # EFFECT GATE, REPEATED (09-07 09:20): it used to run ONCE at 300 requests. T49 c9's engine died at request 892 --
    # inside the blind window -- and the client fired 108 requests into a dead server before the arm ended, 40 minutes
    # later. The gate already greps the fatal engine line, so re-running it every 300 requests turns that into a 5-minute
    # loss. EDONE holds the last milestone judged, so each 300-boundary is judged once.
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
  # RLKV_SSD_DIR is read ONLY by provenance here (the LMCache disk is on the same drive): the stamp must say nvme1n1.
  RLKV_SSD_DIR=$LM_DISK_DIR RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json RLKV_CHECKPOINT_EVERY=200 \
  .venv/bin/python3 "${B}ient.py" --requests "$PWD/data/workload/hiloc4800L/requests.jsonl" \
    --base http://localhost:$LM_PORT --model "$MODEL" --rate 0.10 --burst 1 --concurrency 8 --label lmcache --limit $LM_REQS \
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

lm_run ${LMP}_rule        1 "RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=wait RLKV_LMCACHE_PREFILL_US_PER_TOKEN=300"
lm_run ${LMP}_rule_admit  1 "RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=wait RLKV_LMCACHE_PREFILL_US_PER_TOKEN=300 RLKV_LMCACHE_ADMIT_MIN_TOUCH=2"

# ---------------------------------------------------------------- verify-by-effect + analysis
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | cut -d= -f2 | sort -n | tail -1; }
verify_admit() {
  local RB AB; RB=$(grep -c 'LMCACHE WAIT RULE ACTIVE' "logs/serve_lmcache_${LMP}_rule.log" 2>/dev/null)
  AB=$(grep -c 'LMCACHE STORE ADMISSION ACTIVE' "logs/serve_lmcache_${LMP}_rule_admit.log" 2>/dev/null)
  local RA; RA=$(grep -c 'LMCACHE STORE ADMISSION ACTIVE' "logs/serve_lmcache_${LMP}_rule.log" 2>/dev/null)
  LAST=$(grep 'RLKV-LMCACHE gate stats' "logs/serve_lmcache_${LMP}_rule_admit.log" 2>/dev/null | tail -1)
  local OFF DEC STO WDEC
  OFF=$(wstat admit_offers "logs/serve_lmcache_${LMP}_rule_admit.log"); DEC=$(wstat admit_declined "logs/serve_lmcache_${LMP}_rule_admit.log")
  STO=$(wstat admit_stored "logs/serve_lmcache_${LMP}_rule_admit.log"); WDEC=$(wstat wait_decisions "logs/serve_lmcache_${LMP}_rule_admit.log")
  say "  admit verify: wait banner in rule arm=${RB:-0} (>0); admission banner in admit arm=${AB:-0} (>0), in rule arm=${RA:-0} (must be 0)"
  say "  admit counters: offers=${OFF:-0} declined=${DEC:-0} stored=${STO:-0} (both > 0 required: all-decline or all-admit is not a policy); wait_decisions=${WDEC:-0}"
  WOK=0
  [ "${RB:-0}" -gt 0 ] && [ "${AB:-0}" -gt 0 ] && [ "${RA:-0}" = 0 ] && [ "${DEC:-0}" -gt 0 ] && [ "${STO:-0}" -gt 0 ] && WOK=1
}
verify_admit
ALL=1; for A in ${LMP}_rule ${LMP}_rule_admit; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in ${LMP}_rule ${LMP}_rule_admit; do .venv/bin/python3 tools/arm_verdict.py "$A" --lmcache > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$WOK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis"
  .venv/bin/python - "$LMP" >> $LOG 2>&1 <<'PY'
import json, math, statistics as st, sys
LMP=sys.argv[1]
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def dev(a):
    try:
        d=json.load(open(f"logs/device_reads_{a}.json")); return d["bytes_read"]/1e9, d["bytes_written"]/1e9
    except Exception: return None, None
R,A=f"{LMP}_rule",f"{LMP}_rule_admit"
print("(T54) STORE ADMISSION ON LMCACHE (Crucial, LMCache 0.5.4, disk 2 x 400 GB, 1,000 requests each, same session; both arms carry the wait rule)")
for a in (R,A):
    rd,wr=dev(a); print(f"  {a:<22}mean ttft {st.mean(rows(a).values())*1000:.0f} ms   device read {rd if rd is None else round(rd,1)} GB / wrote {wr if wr is None else round(wr,1)} GB")
X,Y=rows(R),rows(A); c=sorted(set(X)&set(Y)); d=[X[i]-Y[i] for i in c]
V=st.mean(d); se=st.stdev(d)/math.sqrt(len(c)); t=V/se
_,wR=dev(R); _,wA=dev(A)
share = (wA/wR) if (wR and wA) else None
print(f"  V = rule minus rule+admission (+ = admission is faster): {V*1000:+.0f} +/- {se*1000:.0f} ms, t={t:+.1f}, n={len(c)}")
print(f"  device writes: {wR if wR is None else round(wR,1)} GB -> {wA if wA is None else round(wA,1)} GB" + (f" ({share*100:.0f}% of the rule arm)" if share else ""))
print("  pre-registered: PASS if writes at least halve AND V > +500 ms at t > 3; FAIL if writes halve and |V| <= 500 (the residual is not the write side); FAIL if writes fall < 30% (the hook missed the store path)")
if share is None: verdict = "INCONCLUSIVE -- device_reads missing on one arm"
elif share > 0.70: verdict = "FAIL CONDITION MET -- writes did not fall 30%: the hook missed LMCache's store path (a build failure, not a result)"
elif share <= 0.50 and V > 0.5 and t > 3: verdict = "PASS -- HEADLINE: C11's criterion closes the residual on LMCache's own stack"
elif share <= 0.50: verdict = "FAIL CONDITION MET -- writes halved and TTFT did not move: the +1,095 residual is NOT the write side (a bound on the hypothesis)"
else: verdict = "INCONCLUSIVE -- writes fell 30-50%: admission acted but not enough to price the hypothesis"
print(f"  VERDICT: {verdict}")
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/${LMP}_rule.json" "results/prefetch_ceiling/${LMP}_rule_admit.json" >> $LOG 2>&1
  echo "=== T54 COMPLETE (${LMP}_rule/${LMP}_rule_admit) ===" >> $LOG
else
  echo "=== T54 FAILED: an arm did not bank, a banner is wrong, admission never decided, or an arm verdict is VOID ===" >> $LOG
  echo "ARM_FAILED t54_lmcache_admission $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
