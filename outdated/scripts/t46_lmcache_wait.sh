#!/bin/bash
# T46 — THE WAIT RULE ON LMCACHE (09-05 12:30; the user: "Build it first and put it after t29"). Crucial, same session, one
# engine at a time, T44's lm_arm machinery verbatim (PYTHONHASHSEED=0, 400 GB per rank, ENOSPC guard, arm verdict).
#
# WHY. T44 l7: LMCache's disk tier COSTS +4,710 +/- 127 ms per request (cpu-only 7,664 -> +disk 12,374) even at 45% hit share:
# a disk hit is a serial chain of 64 MB files per rank (~3 GB per hit), slower than recomputing it. Our byte-cap gates fired
# 16-20 times in 1,000 requests (reads are serialised, bytes in flight stay under 256 MB) and recovered 193 / 249 ms. The rule
# that PASSED on our stack (T30) prices the question the cap cannot see: decline a disk hit iff
#     (bytes queued ahead + this hit's bytes) / measured per-read service rate  >  hit tokens x prefill s/token.
# Ported to the hook as RLKV_LMCACHE_GATE_MODE=wait (lmcache_hook/rlkv_lmcache_gate.py). Limits, stated: the hook runs inside
# LMCache's worker and cannot see vLLM's scheduler, so the prefill cost is T30's MEASURED step-level value for this GPU pair
# (300 us/token on Llama-2, a measured constant, not a tuned one) and there is no GPU-backlog term.
#   lm_w8_cpuonly     LMCache 0.5.4, CPU tier only (16 GB)                       -- fresh same-session reference
#   lm_w8_disk        + local disk tier on the Crucial (2 x 400 GB)                -- the harmful tier
#   lm_w8_disk_wait   + the wait rule in the hook                                 -- the arm under test
#
# PRE-REGISTERED 2026-09-05 12:30, before any arm ran (second minus first; NEGATIVE = second faster; T44 l7 refs: t1 +4,710):
#   t1 = cpuonly -> disk        > +2,000 ms at t > 3 (the tier costs; replicates l7)
#   t2 = disk    -> disk_wait   < -2,000 ms at t < -3 (the rule neutralises most of the cost)
#   t3 = cpuonly -> disk_wait   THE HEADLINE: < 0 at t < -2 = the rule extracts value from the tier (takes the fast hits,
#        declines the slow ones); |t3| <= 500 ms = INCONCLUSIVE (the rule only neutralises the tier); > +500 ms = FAIL.
#   Verify-by-effect: the wait banner, wait_decisions > 0 with a measured service rate; declines MAY be 0 (then the
#   arm is a disk replica and t2 says so). tools/arm_verdict.py --lmcache knows the wait rule (09-05).
SUFFIX=${1:-w8}; SFX=""; [ "$SUFFIX" = w8 ] || SFX="_$SUFFIX"
LMP=lm_$SUFFIX   # arm-label prefix follows the suffix (10:20 lesson: hard-coded labels made the l5 re-run skip every arm as banked)
LOG=logs/t46_lmcache_wait_chain.log; LOCK=logs/.t46_lmcache_wait${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "another t44 chain holds $LOCK"; exit 1; }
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

lm_run ${LMP}_cpuonly       0 ""
lm_run ${LMP}_disk          1 ""
lm_run ${LMP}_disk_wait     1 "RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=wait RLKV_LMCACHE_PREFILL_US_PER_TOKEN=300"

# ---------------------------------------------------------------- verify-by-effect + analysis
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | cut -d= -f2 | sort -n | tail -1; }
verify_wait() {
  local CB DB WB WDEC WDEF WFET WCOLD WSVC WW WR
  CB=$(grep -c 'LMCACHE WAIT RULE ACTIVE' "logs/serve_lmcache_${LMP}_cpuonly.log" 2>/dev/null); DB=$(grep -c 'LMCACHE WAIT RULE ACTIVE' "logs/serve_lmcache_${LMP}_disk.log" 2>/dev/null)
  WB=$(grep -c 'LMCACHE WAIT RULE ACTIVE' "logs/serve_lmcache_${LMP}_disk_wait.log" 2>/dev/null)
  local L="logs/serve_lmcache_${LMP}_disk_wait.log"
  WDEC=$(wstat wait_decisions "$L"); WDEF=$(wstat wait_defer "$L"); WFET=$(wstat wait_fetch "$L"); WCOLD=$(wstat wait_cold_fetch "$L"); WSVC=$(wstat wait_svc_mbps "$L"); WW=$(wstat wait_last_wait_ms "$L"); WR=$(wstat wait_last_recompute_ms "$L")
  say "  wait verify: banner in cpuonly=${CB:-0} disk=${DB:-0} (both 0); disk_wait banner=${WB:-0} (>0) decisions=${WDEC:-0} declined=${WDEF:-0} fetched=${WFET:-0} cold=${WCOLD:-0} service ${WSVC:-MISSING} MB/s per read; last: wait ${WW:-?} ms vs recompute ${WR:-?} ms (declines MAY be 0 -> a disk replica; t2 will say so)"
  WOK=0; [ "${CB:-0}" = 0 ] && [ "${DB:-0}" = 0 ] && [ "${WB:-0}" -gt 0 ] && [ "${WDEC:-0}" -gt 0 ] && [ "${WSVC:-0}" -gt 0 ] && WOK=1
}
verify_wait
ALL=1; for A in ${LMP}_cpuonly ${LMP}_disk ${LMP}_disk_wait; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in ${LMP}_cpuonly ${LMP}_disk ${LMP}_disk_wait; do .venv/bin/python3 tools/arm_verdict.py "$A" --lmcache > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$WOK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis"
  .venv/bin/python - "$LMP" >> $LOG 2>&1 <<'PY'
import json, math, statistics as st, sys
sys.path.insert(0, "tools"); import check_pairing as cp
LMP=sys.argv[1]
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def dev(a):
    try: d=json.load(open(f"logs/device_reads_{a}.json")); return f"device read {d['bytes_read']/1e9:.1f} GB / wrote {d['bytes_written']/1e9:.1f} GB"
    except Exception: return "device_reads: n/a"
def pair(a,b,lab):
    A,B=rows(a),rows(b); c=sorted(set(A)&set(B)); d=[B[i]-A[i] for i in c]; m=st.mean(d); se=st.stdev(d)/math.sqrt(len(c))
    print(f"  {lab:<50}{m*1000:>+7.0f} +/- {se*1000:<4.0f} t={m/se:>+5.1f} n={len(c)}"); return m, m/se
C,D,W=f"{LMP}_cpuonly",f"{LMP}_disk",f"{LMP}_disk_wait"
print("(T46) THE WAIT RULE ON LMCACHE (Crucial, LMCache 0.5.4, 1,000 requests each, same session). second minus first; NEGATIVE = second faster")
for a in (C,D,W): print(f"  {a:<18}{dev(a)}  mean ttft {st.mean(rows(a).values())*1000:.0f} ms")
t1,z1=pair(C,D,"t1 cpu-only -> +disk (the tier COSTS if >0)"); t2,z2=pair(D,W,"t2 disk -> +WAIT RULE (rule recovers if <0)"); t3,z3=pair(C,W,"t3 cpu-only -> disk + WAIT RULE (HEADLINE if <0)")
print("  pre-registered: t1 > +2,000 at t > 3; t2 < -2,000 at t < -3; t3 < 0 at t < -2 = the rule EXTRACTS VALUE from the tier; |t3| <= 500 = INCONCLUSIVE (neutralised only); t3 > +500 = FAIL")
if t3 < 0 and z3 < -2 and t2 < -2.0 and z2 < -3: verdict = "PASS -- HEADLINE: the rule turns LMCache's harmful disk tier into a gain"
elif t3 > 0.5: verdict = "FAIL CONDITION MET -- disk + rule still worse than cpu-only by > 500 ms"
elif t2 > -0.5: verdict = "FAIL CONDITION MET -- the rule did not recover the tier's cost (within 500 ms of plain disk)"
else: verdict = "INCONCLUSIVE -- the rule neutralises the tier (within 500 ms of cpu-only) without beating it"
print(f"  VERDICT: {verdict}")
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/${LMP}_cpuonly.json" "results/prefetch_ceiling/${LMP}_disk.json" >> $LOG 2>&1
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/${LMP}_disk.json" "results/prefetch_ceiling/${LMP}_disk_wait.json" >> $LOG 2>&1
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/${LMP}_cpuonly.json" "results/prefetch_ceiling/${LMP}_disk_wait.json" >> $LOG 2>&1
  echo "=== T46 COMPLETE (${LMP}_cpuonly/${LMP}_disk/${LMP}_disk_wait) ===" >> $LOG
else
  echo "=== T46 FAILED: an arm did not bank, the wait rule never decided, or an arm verdict is VOID ===" >> $LOG
  echo "ARM_FAILED t46_lmcache_wait $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
