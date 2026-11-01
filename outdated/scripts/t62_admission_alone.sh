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
#   lm_<sfx>_plain       LMCache 0.5.4, disk tier, NOTHING of ours        -- the unmodified baseline
#   lm_<sfx>_admit       + store admission ALONE (RLKV_LMCACHE_ADMIT_MIN_TOUCH=2)  -- the arm under test
#
# WHY THIS EXISTS. T54 compared rule vs rule+admission, so BOTH arms carried our wait rule. It cannot separate
# "admission helps" from "admission helps THE RULE", and its most interesting output -- the fetch rule's deferral
# collapsing from 478 of 529 (90%) to 9 of 623 (1.4%) while reads rose 715 -> 8,784 -- had to be filed as an
# observation rather than a claim. Here the rule is absent from BOTH arms, so admission moves alone. It also gives
# the write-reduction number against an UNMODIFIED baseline instead of on top of our own rule, which is the more
# quotable form of the endurance claim for C11.
#
# PRE-REGISTERED 2026-09-09 19:30, before any arm ran:
#   PASSES if device writes at least HALVE and device reads rise more than 2x -- admission alone makes the tier more
#          useful, T54's interaction is admission's doing rather than the rule's, and C11 may claim it.
#   FAILS  if writes halve but reads rise less than 1.2x -- the read gain in T54 REQUIRED the wait rule, and the
#          interaction is reported as RULE-DEPENDENT: admission relieves the tier only once something already
#          declines reads.
#   VOID   if the admission banner is absent, or admit_declined/admit_stored is 0 by 300 requests (all-decline or
#          all-admit is a broken policy, not a result), or either arm carries a WAIT banner (the rule must be gone).
#   Verify-by-effect: the admission banner in the admit arm only; NO wait banner in either; device_reads at the end.
SUFFIX=${1:-a1}; SFX=""; [ "$SUFFIX" = a1 ] || SFX="_$SUFFIX"
LMP=lm_$SUFFIX   # arm-label prefix follows the suffix (10:20 lesson: hard-coded labels made the l5 re-run skip every arm as banked)
LOG=logs/t62_admission_alone${SFX}_chain.log; LOCK=logs/.t62_admission_alone${SFX}.lock   # per-suffix log: a re-run never overwrites a banked run's log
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

# 09-09 22:15, after the first attempt FAILED with offers=0 declined=0 stored=0. The admission machinery lives
# INSIDE the hook, and lmcache_hook/sitecustomize.py installs the hook only when RLKV_LMCACHE_GATE_BYTES is set.
# T54 worked because its arms set it for the wait rule; removing the rule removed the hook along with it, so
# RLKV_LMCACHE_ADMIT_MIN_TOUCH was read by a module that never loaded. The verify caught it -- that is the system
# working -- but it cost the pair.
#
# The hook has no inert mode: with gate bytes set, MODE defaults to "fixed" and the congestion gate engages. So the
# cap is set ABSURDLY HIGH instead. `congested = _inflight_bytes > cap` can never be true at 1 TB, so the gate is
# installed, announces itself, and never declines anything -- in BOTH arms identically, which is what keeps it out
# of the comparison. gate_deferred must be 0 on both sides, and the verify now checks exactly that.
INERT_GATE="RLKV_LMCACHE_GATE_BYTES=1000000000000"
lm_run ${LMP}_plain       1 "$INERT_GATE"
lm_run ${LMP}_admit       1 "$INERT_GATE RLKV_LMCACHE_ADMIT_MIN_TOUCH=2"

# ---------------------------------------------------------------- verify-by-effect + analysis
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | cut -d= -f2 | sort -n | tail -1; }
verify_admit() {
  # T54 required the wait banner in BOTH arms. Here it must be in NEITHER: the whole point is that admission moves
  # alone, so a stray wait banner means the arm is T54's, not this one, and the pair answers a different question.
  local WP WA AB RA; WP=$(grep -c 'LMCACHE WAIT RULE ACTIVE' "logs/serve_lmcache_${LMP}_plain.log" 2>/dev/null)
  WA=$(grep -c 'LMCACHE WAIT RULE ACTIVE' "logs/serve_lmcache_${LMP}_admit.log" 2>/dev/null)
  AB=$(grep -c 'LMCACHE STORE ADMISSION ACTIVE' "logs/serve_lmcache_${LMP}_admit.log" 2>/dev/null)
  RA=$(grep -c 'LMCACHE STORE ADMISSION ACTIVE' "logs/serve_lmcache_${LMP}_plain.log" 2>/dev/null)
  LAST=$(grep 'RLKV-LMCACHE gate stats' "logs/serve_lmcache_${LMP}_admit.log" 2>/dev/null | tail -1)
  local OFF DEC STO
  OFF=$(wstat admit_offers "logs/serve_lmcache_${LMP}_admit.log"); DEC=$(wstat admit_declined "logs/serve_lmcache_${LMP}_admit.log")
  STO=$(wstat admit_stored "logs/serve_lmcache_${LMP}_admit.log")
  local GP GA; GP=$(grep -oE "gate_deferred=[0-9]+" "logs/serve_lmcache_${LMP}_plain.log" 2>/dev/null | sort -t= -k2 -n | tail -1 | cut -d= -f2)
  GA=$(grep -oE "gate_deferred=[0-9]+" "logs/serve_lmcache_${LMP}_admit.log" 2>/dev/null | sort -t= -k2 -n | tail -1 | cut -d= -f2)
  say "  admit verify: WAIT banner plain=${WP:-0} admit=${WA:-0} (BOTH must be 0 -- the rule is absent by design)"
  say "  admit verify: gate_deferred plain=${GP:-0} admit=${GA:-0} (BOTH must be 0 -- the 1 TB cap exists only to install the hook)"
  say "  admit verify: ADMISSION banner admit=${AB:-0} (>0), plain=${RA:-0} (must be 0)"
  say "  admit counters: offers=${OFF:-0} declined=${DEC:-0} stored=${STO:-0} (both > 0: all-decline or all-admit is not a policy)"
  WOK=0
  [ "${WP:-0}" = 0 ] && [ "${WA:-0}" = 0 ] && [ "${AB:-0}" -gt 0 ] && [ "${RA:-0}" = 0 ] \
    && [ "${DEC:-0}" -gt 0 ] && [ "${STO:-0}" -gt 0 ] \
    && [ "${GP:-0}" = 0 ] && [ "${GA:-0}" = 0 ] && WOK=1
}
verify_admit
ALL=1; for A in ${LMP}_plain ${LMP}_admit; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in ${LMP}_plain ${LMP}_admit; do .venv/bin/python3 tools/arm_verdict.py "$A" --lmcache > /dev/null 2>&1 || VERD=0; done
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
R,A=f"{LMP}_plain",f"{LMP}_admit"
print("(T62) STORE ADMISSION ALONE ON LMCACHE (Crucial, LMCache 0.5.4, disk 2 x 400 GB, 1,000 requests each, same session; NEITHER arm carries the wait rule)")
for a in (R,A):
    rd,wr=dev(a); print(f"  {a:<22}mean ttft {st.mean(rows(a).values())*1000:.0f} ms   device read {rd if rd is None else round(rd,1)} GB / wrote {wr if wr is None else round(wr,1)} GB")
X,Y=rows(R),rows(A); c=sorted(set(X)&set(Y)); d=[X[i]-Y[i] for i in c]
V=st.mean(d); se=st.stdev(d)/math.sqrt(len(c)); t=V/se
_,wR=dev(R); _,wA=dev(A)
share = (wA/wR) if (wR and wA) else None
print(f"  V = plain minus admission (+ = admission is faster): {V*1000:+.0f} +/- {se*1000:.0f} ms, t={t:+.1f}, n={len(c)}")
rR,wR = dev(R); rA,wA = dev(A)
wshare = (wA/wR) if (wR and wA) else None
rratio = (rA/rR) if (rR and rA and rR > 0) else None
print(f"  device writes: {wR if wR is None else round(wR,1)} GB -> {wA if wA is None else round(wA,1)} GB" + (f" ({wshare*100:.0f}% of the baseline)" if wshare else ""))
print(f"  device reads : {rR if rR is None else round(rR,1)} GB -> {rA if rA is None else round(rA,1)} GB" + (f" ({rratio:.2f}x the baseline)" if rratio else ""))
print("  pre-registered: PASS if writes at least HALVE and reads rise > 2x; FAIL if writes halve and reads rise < 1.2x")
print("  (TTFT is reported for the record but is NOT the criterion: this pair prices the tier's write load and how")
print("   much of the tier the workload can then actually use.)")
if wshare is None or rratio is None:
    verdict = "INCONCLUSIVE -- device_reads missing on one arm"
elif wshare > 0.70:
    verdict = "VOID -- writes did not fall 30%: the hook missed LMCache's store path (a build failure, not a result)"
elif wshare <= 0.50 and rratio > 2.0:
    verdict = "PASS -- HEADLINE: admission ALONE halves the writes and more than doubles the reads, so T54's interaction is admission's doing and C11 may claim it against an unmodified baseline"
elif wshare <= 0.50 and rratio < 1.2:
    verdict = "FAIL CONDITION MET -- writes halved but reads barely moved: T54's read gain REQUIRED the wait rule, and the interaction is RULE-DEPENDENT"
elif wshare <= 0.50:
    verdict = f"INCONCLUSIVE -- writes halved and reads rose {rratio:.2f}x, between the registered bars (1.2x and 2.0x)"
else:
    verdict = "INCONCLUSIVE -- writes fell 30-50%: admission acted but not enough to price the hypothesis"
print(f"  VERDICT: {verdict}")
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/${LMP}_plain.json" "results/prefetch_ceiling/${LMP}_admit.json" >> $LOG 2>&1
  echo "=== T62 COMPLETE (${LMP}_plain/${LMP}_admit; admission ALONE, no wait rule) ===" >> $LOG
else
  echo "=== T62 FAILED: an arm did not bank, a banner is wrong, admission never decided, or an arm verdict is VOID ===" >> $LOG
  echo "ARM_FAILED t62_admission_alone $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
