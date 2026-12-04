#!/bin/bash
# T44 — THE ADAPTIVE RULE ON LMCACHE (09-03 14:25; the user's "Yes, T44 first tonight"). Crucial, same session, one engine at a time.
#
# WHY. Monday 09-07's report must show how OUR METHOD improved LMCache, and the method (labmates, 09-03) is the adaptive rule,
# not the gate. The LMCache hook only ever ran the FIXED cap (RLKV_LMCACHE_GATE_BYTES). This runner adds the rule
# (RLKV_LMCACHE_GATE_MODE=adaptive: cap = measured disk-read rate x 0.5 s, clipped 64 MB..2 GB, fixed cap as the cold-start
# fallback, last rate HELD across empty windows) and runs the LMCache QUAD in one session so every pair is same-session:
#   lm4_cpuonly      LMCache 0.5.4, CPU tier only (16 GB)
#   lm4_disk         + local disk tier on the Crucial (800 GB)
#   lm4_disk_gated   + our FIXED 256 MB gate (the hook, Kingston-comparable)
#   lm4_disk_adaptive + our ADAPTIVE RULE (the hook's new mode)
# Machinery is t34a_crucial_rerun.sh's lm_arm/lm_run VERBATIM (extracted, not retyped) + the per-engine ENOSPC guard.
#
# PRE-REGISTERED 2026-09-03 14:40, before any arm ran (second minus first; NEGATIVE = second faster):
#   t1 = cpuonly -> disk        > +2   (disk COSTS; T34a/Kingston: +190)
#   t2 = disk    -> disk_gated  < -2   (the fixed gate recovers it; Kingston: -557)
#   t3 = cpuonly -> disk_gated  < -2   (gated disk beats no-disk; Kingston: -367)
#   t4 = disk_gated -> disk_adaptive : TIE band |V| <= 100 ms or better (the rule is not worse than the constant on LMCache)
#   t5 = cpuonly -> disk_adaptive < -2  (THE REPORT'S HEADLINE: the rule beats LMCache without a disk)
#   rule verify-by-effect: adaptive banner, a MOVING cap, fallbacks < 5% of cap decisions (hook stats lines).
#   FALSIFIER for the headline: t5 >= -2 (the rule does not beat cpu-only) or the rule loses to the fixed gate by > 100 ms at t > 3.
SUFFIX=${1:-l5}; SFX=${1:+_$1}
LMP=lm_$SUFFIX   # arm-label prefix follows the suffix (10:20 lesson: hard-coded labels made the l5 re-run skip every arm as banked)
LOG=logs/t44_lmcache_rule_chain.log; LOCK=logs/.t44_lmcache_rule${SFX}.lock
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

lm_run ${LMP}_cpuonly       0
lm_run ${LMP}_disk          1
lm_run ${LMP}_disk_gated    1 "RLKV_LMCACHE_GATE_BYTES=268435456"
lm_run ${LMP}_disk_adaptive 1 "RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=adaptive"
LMB=$(grep -ciE 'RLKV: LMCACHE CONGESTION GATE ACTIVE' logs/serve_lmcache_${LMP}_disk_gated.log 2>/dev/null)
LMA=$(grep -ciE 'RLKV: LMCACHE ADAPTIVE GATE ACTIVE' logs/serve_lmcache_${LMP}_disk_adaptive.log 2>/dev/null)
LMAF=$(grep -ciE 'RLKV: LMCACHE ADAPTIVE GATE ACTIVE' logs/serve_lmcache_${LMP}_disk_gated.log 2>/dev/null)
MN=$(grep -oE 'gate_cap_min=[0-9]+' logs/serve_lmcache_${LMP}_disk_adaptive.log 2>/dev/null | cut -d= -f2 | sort -n | head -1)
MX=$(grep -oE 'gate_cap_max=[0-9]+' logs/serve_lmcache_${LMP}_disk_adaptive.log 2>/dev/null | cut -d= -f2 | sort -n | tail -1)
UP=$(grep -oE 'gate_cap_updates=[0-9]+' logs/serve_lmcache_${LMP}_disk_adaptive.log 2>/dev/null | cut -d= -f2 | sort -n | tail -1)
FB=$(grep -oE 'gate_fallbacks=[0-9]+' logs/serve_lmcache_${LMP}_disk_adaptive.log 2>/dev/null | cut -d= -f2 | sort -n | tail -1)
say "  gate hook: fixed banner=${LMB:-0} in ${LMP}_disk_gated (>= 1); adaptive banner=${LMA:-0} in ${LMP}_disk_adaptive (>= 1); adaptive-banner-in-fixed=${LMAF:-0} (must be 0); cap ${MN:-?}..${MX:-?} (must move); cap updates=${UP:-0} fallbacks=${FB:-0} (< 5%)"
RULEOK=0; [ "${LMA:-0}" -gt 0 ] && [ "${LMAF:-0}" = 0 ] && [ -n "$MN" ] && [ -n "$MX" ] && [ "$MN" != "$MX" ] && [ "${UP:-0}" -gt 0 ] && \
  awk -v u="${UP:-0}" -v f="${FB:-0}" 'BEGIN{exit !(f < 0.05*(u+f))}' && RULEOK=1
ALL=1; for A in ${LMP}_cpuonly ${LMP}_disk ${LMP}_disk_gated ${LMP}_disk_adaptive; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in ${LMP}_cpuonly ${LMP}_disk ${LMP}_disk_gated ${LMP}_disk_adaptive; do .venv/bin/python3 tools/arm_verdict.py "$A" --lmcache > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "${LMB:-0}" -gt 0 ] && [ "$RULEOK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis"
  .venv/bin/python - "$LMP" >> $LOG 2>&1 <<'PY'
import json, math, statistics as st, sys
LMP=sys.argv[1]
sys.path.insert(0, "tools"); import check_pairing as cp
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def dev(a):
    try: d=json.load(open(f"logs/device_reads_{a}.json")); return f"device read {d['bytes_read']/1e9:.1f} GB / wrote {d['bytes_written']/1e9:.1f} GB"
    except Exception: return "device_reads: n/a"
def pair(a,b,lab):
    A,B=rows(a),rows(b); c=sorted(set(A)&set(B)); d=[B[i]-A[i] for i in c]; m=st.mean(d); se=st.stdev(d)/math.sqrt(len(c))
    print(f"  {lab:<50}{m*1000:>+7.0f} +/- {se*1000:<4.0f} t={m/se:>+5.1f} n={len(c)}"); return m, m/se
print("T44: THE RULE ON LMCACHE (Crucial, LMCache 0.5.4, 1,000 requests each, same session). second minus first; NEGATIVE = second faster")
for a in (f"{LMP}_cpuonly",f"{LMP}_disk",f"{LMP}_disk_gated",f"{LMP}_disk_adaptive"): print(f"  {a:<18}{dev(a)}  mean ttft {st.mean(rows(a).values())*1000:.0f} ms")
_,t1=pair(f"{LMP}_cpuonly",f"{LMP}_disk","t1 cpu-only -> +disk (disk COSTS if >0)")
_,t2=pair(f"{LMP}_disk",f"{LMP}_disk_gated","t2 disk -> +FIXED gate (recovers if <0)")
_,t3=pair(f"{LMP}_cpuonly",f"{LMP}_disk_gated","t3 cpu-only -> gated disk (beats no-disk if <0)")
V,t4=pair(f"{LMP}_disk_gated",f"{LMP}_disk_adaptive","t4 fixed gate -> ADAPTIVE RULE (rule better if <0)")
_,t5=pair(f"{LMP}_cpuonly",f"{LMP}_disk_adaptive","t5 cpu-only -> RULE on disk (HEADLINE if <0)")
print("  pre-registered: t1>2, t2<-2, t3<-2 (Kingston 0.5.3: +190 / -557 / -367); t4 TIE band |V|<=100 ms or rule better; t5<-2 is the report's headline.")
head = "HEADLINE HOLDS: the adaptive rule beats LMCache-without-disk on the Crucial" if t5 < -2 else "FALSIFIER TRIPPED: the rule does not beat cpu-only"
rule = "rule vs fixed gate: TIE band" if abs(V) <= 0.100 else ("rule BETTER than the fixed gate" if V < 0 else ("rule WORSE than the fixed gate (t>3)" if t4 > 3 else "rule worse but not significant"))
print(f"  {head}; {rule}")
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/${LMP}_disk.json" "results/prefetch_ceiling/${LMP}_disk_gated.json" >> $LOG 2>&1
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/${LMP}_disk_gated.json" "results/prefetch_ceiling/${LMP}_disk_adaptive.json" >> $LOG 2>&1
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/${LMP}_cpuonly.json" "results/prefetch_ceiling/${LMP}_disk_adaptive.json" >> $LOG 2>&1
  echo "=== T44 COMPLETE (${LMP}_cpuonly/${LMP}_disk/${LMP}_disk_gated/${LMP}_disk_adaptive) ===" >> $LOG
else
  echo "=== T44 FAILED: an arm did not bank, a gate never acted, the rule never moved its cap, or an arm verdict is VOID ===" >> $LOG
  echo "ARM_FAILED t44_lmcache_rule $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
