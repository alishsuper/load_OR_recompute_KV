#!/bin/bash
# T272 -- STEP 10 ON THE KINGSTON: A LOAD SWEEP AT TWO LEVELS, LLAMA-3.1-8B, THE CURRENT IMPLEMENTATION (2026-11-25). The user, 11-25:
# "since we're just waiting for the meeting on Monday, maybe we can run step 10 on kingston?" ... "keep in mind that we need to use the
# latest version of the implementation" -- "yes, run the pilot first" -- "can we first start with 2-level plan and if it's not enough,
# extend it into 4-level?". The pilot (11-25, no engine; ~/rlkv_ops/kpilot1125): reads in LMCache's pattern fell from 4,990 MB/s (no
# writer) to 1,936 / 985 / 251 MB/s with 1 / 2 / 3 writers; only 3 writers reach the break-even (270 MB/s); no throttling in 3-minute
# phases. So the two levels are 0 and 4 other writers: one on each side of the break-even.
# THIS IS T257's RUNNER -- every Kingston guard kept as it is (the identity by serial, K2_ROOT and k2_clear, the free-space guard, the
# user's GO and the window, the fstrim after each clear, the 8 GB reference, the throttling stamps, the parent-disk fix) -- with these
# NAMED CHANGES:
#   (K1) THE LEVEL, the 4th argument: 0 or 4 OTHER WRITERS (T258's level, its drivers and its per-writer check; writer 1 keeps T241's
#        names, writers 2-4 write to $TIER_DIR/cotenant_K and log to logs/cotenant_ARM_K.log). The free-space guard stops every one.
#   (K2) FIVE ARMS a level: n always recompute, a always load (LMCache as shipped), e the offline estimate (after Mooncake), x decision 1,
#        s decision 1 + decision 2's rate variant -- x, s with the CURRENT IMPLEMENTATION, as T262 / T269 / T270 / T271 run it: the cheaper
#        side channel (FAST_SPLIT) on e x s; quiet-drive pricing (DEVQ) and no probe on a busy drive (NOPROBE) on x s; the quiet-drive pay
#        test (RR_DEVQ) on s. Forward order n a e x s.
#   (K3) THE KINGSTON'S CONSTANTS, from the pilot and T254 / T257's logs: DEVQ on nvme0n1 (the parent disk), latency threshold 2.5 ms
#        (the pilot: ~1 ms while loads still pay, 3.7 ms at the break-even; the Crucial's 5 ms reads the Kingston quiet there), the
#        quiet rate 2,800 MB/s (the engine's quiet loads on the Kingston: 2,631-3,047); the estimate's read constant 2,800, p 243 us.
#   (K4) SPACE on the system disk at 4 writers: LMCache's disk 100 GB a rank (T257: 200) and each writer's footprint 75 GB (T257: 100):
#        2 x 100 + 50 + 4 x 75 + the 100 GB floor = 650 GB, against 750 GB free on 11-25. An arm that does not fit is NOT RUN.
#   (K5) Two sessions in opposite orders, run by scripts/gated_t272_launch.sh (a level block a call). Nothing else changes.
# No serving-path change. HELD: nothing runs without logs/T272_GO and a window (RLKV_T272_WINDOW).
#
# PRE-REGISTERED in docs/notes/t272_kingston_sweep_2026-11-25.md.
#
#   usage: RLKV_T272_WINDOW="YYYY-MM-DD HH:MM|YYYY-MM-DD HH:MM" scripts/t272_kingston_sweep_llama31.sh llama31 <suffix> <forward|reverse> <level 0|4>
PHASE=${1:?llama31}; SUFFIX=${2:?suffix, e.g. k8}; ORDER=${3:-forward}
case "$PHASE" in llama31) ;; *) echo "phase must be llama31 (T272 is registered on Llama-3.1-8B only)"; exit 2;; esac
COTENANT_N=${4:-}       # T272 (K1): the level -- how many other writers beside every arm of this call
case "$COTENANT_N" in 0|4) ;; *) echo "level must be 0 or 4 (the number of other writers on the SSD; T272 (K1))"; exit 2;; esac
case "$ORDER" in forward|reverse) ;; *) echo "order must be forward or reverse"; exit 2;; esac
LMP=lm_$SUFFIX
LOG=logs/t272_kingston_sweep_${SUFFIX}${PHASE}_chain.log; LOCK=logs/.t272_kingston_sweep_${SUFFIX}${PHASE}.lock
# T254 (4): the user's word and the agreed window, before anything is touched (no lock, no log, no delete)
[ -f logs/T272_GO ] || { echo "T272 REFUSED: logs/T272_GO is absent -- the Kingston is the system disk; the run starts on the user's word only"; exit 3; }
K2_ARM_MIN=${K2_ARM_MIN:-75}     # minutes one arm needs (cool-down 20 + engine start + about 20 of requests + the writer's tail)
k2_window() { # prints OPEN, EARLY, CLOSED or BAD: is now inside RLKV_T272_WINDOW with $1 minutes left before its end?
  local W=${RLKV_T272_WINDOW:-} A B NOW; [ -n "$W" ] || { echo BAD; return 1; }
  A=$(date -d "${W%%|*}" +%s 2>/dev/null); B=$(date -d "${W##*|}" +%s 2>/dev/null); NOW=${K2_NOW:-$(date +%s)}
  case "$W" in [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]" "[0-9][0-9]:[0-9][0-9]"|"[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]" "[0-9][0-9]:[0-9][0-9]) ;; *) echo BAD; return 1;; esac   # the registered form only: date -d would read almost anything
  [ -n "$A" ] && [ -n "$B" ] && [ "$B" -gt "$A" ] || { echo BAD; return 1; }
  [ "$NOW" -ge "$A" ] || { echo EARLY; return 1; }
  [ $((NOW + ${1:-0} * 60)) -le "$B" ] || { echo CLOSED; return 1; }
  echo OPEN; }
WST=$(k2_window "$K2_ARM_MIN"); [ "$WST" = OPEN ] || { echo "T272 REFUSED: RLKV_T272_WINDOW='${RLKV_T272_WINDOW:-}' is $WST (unset or malformed = BAD; the window is the time the other users agreed to, \"YYYY-MM-DD HH:MM|YYYY-MM-DD HH:MM\")"; exit 3; }
mkdir "$LOCK" 2>/dev/null || { echo "another t272 chain holds $LOCK"; exit 1; }
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
restore_profile() { sudo -n powerprofilesctl set balanced 2>/dev/null; }
EV_PID=""; CT_PIDS=""; FG_PID=""; KS_PID=""
trap 'restore_profile; [ -n "$FG_PID" ] && kill "$FG_PID" 2>/dev/null; [ -n "$KS_PID" ] && kill "$KS_PID" 2>/dev/null; [ -n "$EV_PID" ] && kill "$EV_PID" 2>/dev/null; for P_ in $CT_PIDS; do kill -TERM "$P_" 2>/dev/null; done; pgrep -f "${V:-}serve" >/dev/null 2>&1 || { k2_clear "$LM_DISK_DIR"; k2_clear "$TIER_DIR"; } 2>/dev/null; rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
K2_ROOT=/home/alisher/kingston_tier; K2_MIN_FREE_GB=100     # T254 (2), (4): the one directory this run may write and delete in; the floor of free space on /
export TIER_DIR=$K2_ROOT/ssd_tier; LM_DISK_DIR=$K2_ROOT/lmcache_disk; TRIM=0; PROFILE=performance
k2_safe() { # T254 (3): true only for a real directory strictly below K2_ROOT -- no symlink on the way, no '..', never K2_ROOT itself
  local D=$1; case "$D" in "$K2_ROOT"/?*) ;; *) return 1;; esac
  case "$D" in *..*|*//*) return 1;; esac
  [ -d "$D" ] && [ ! -L "$D" ] && [ ! -L "$K2_ROOT" ] && [ "$(realpath -e "$D" 2>/dev/null)" = "$D" ]; }
k2_clear() { # T254 (3): empty a scratch directory below K2_ROOT; anything else is refused and said
  local D=$1; k2_safe "$D" || { say "REFUSED to clear '$D': not a real directory strictly below $K2_ROOT"; return 1; }
  find "$D" -xdev -mindepth 1 -delete 2>/dev/null || true; }
k2_free() { df -BG --output=avail "$K2_ROOT" | tail -1 | tr -dc 0-9; }
[ "$K2_ROOT" = /home/alisher/kingston_tier ] || { say "ABORT: K2_ROOT is '$K2_ROOT', the registration says /home/alisher/kingston_tier"; exit 1; }
[ ! -L "$K2_ROOT" ] || { say "ABORT: $K2_ROOT is a symlink"; exit 1; }
mkdir -p "$TIER_DIR" "$LM_DISK_DIR" || { say "ABORT: cannot create $TIER_DIR and $LM_DISK_DIR"; exit 1; }
k2_safe "$TIER_DIR" && k2_safe "$LM_DISK_DIR" || { say "ABORT: the scratch directories are not real directories below $K2_ROOT"; exit 1; }
[ "$(tools/tier_ident.sh "$TIER_DIR" 2>/dev/null | sed -n 's/^TIER_DRIVE=//p')" = kingston ] && [ "$(tools/tier_ident.sh "$LM_DISK_DIR" 2>/dev/null | sed -n 's/^TIER_DRIVE=//p')" = kingston ] \
  || { say "ABORT: $K2_ROOT is not on the Kingston (identity is by serial, not by nvme name)"; exit 1; }
[ "$(findmnt -no TARGET --target "$K2_ROOT")" != /mnt/tier ] || { say "ABORT: $K2_ROOT resolves to /mnt/tier"; exit 1; }
V='vllm '   # split literal: a command line that CONTAINS the engine's two-word name must not read as an engine
if ! pgrep -f "${V}serve" >/dev/null 2>&1; then
  RES=$(du -sBG "$TIER_DIR" 2>/dev/null | cut -f1); k2_clear "$TIER_DIR" || exit 1
  RES2=$(du -sBG "$LM_DISK_DIR" 2>/dev/null | cut -f1); k2_clear "$LM_DISK_DIR" || exit 1
  say "cleared stale residue: tier ${RES:-?}, lmcache disk ${RES2:-?} (both are re-cleared at each engine start)"
fi
FREE=$(k2_free)
[ "${FREE:-0}" -ge 650 ] || { say "ABORT: / has only ${FREE}G free after clearing, need >= 650G (T272 (K4): 2 x 100 + 50 + 4 x 75 at four writers + the 100G floor the guard keeps for the other users)"; exit 1; }
say "substrate PRE-REGISTERED (Kingston, the system disk): TIER_DIR='$TIER_DIR' LM_DISK_DIR='$LM_DISK_DIR' on $(findmnt -no SOURCE,OPTIONS --target "$K2_ROOT"), ${FREE}G free; serial $(tools/tier_ident.sh "$TIER_DIR" | sed -n 's/^TIER_SERIAL=//p'); window ${RLKV_T272_WINDOW}"
LMV=$(.venv_lmcache/bin/pip show lmcache 2>/dev/null | awk '/^Version:/{print $2}')
[ "$LMV" = "0.5.4" ] || { say "ABORT: LMCache in .venv_lmcache is '$LMV', the registration says 0.5.4"; exit 1; }
say "lmcache version asserted: $LMV (vllm $(.venv_lmcache/bin/pip show vllm 2>/dev/null | awk '/^Version:/{print $2}') in .venv_lmcache); the tier's files are EVICTED from the page cache per arm (tools/pagecache_evictor.py) -- device_reads records block-layer bytes per arm"
# THE TREATMENT (T145): every tier file is kept out of the page cache, so a "disk" load reads the device. Checked here on the
# tier's own directory before any arm: files of its own, evicted the evictor's way, read back from the device.
mkdir -p "$LM_DISK_DIR"
SELF=$(.venv/bin/python3 tools/pagecache_evictor.py "$LM_DISK_DIR" --selftest 2>&1 | tail -1)
case "$SELF" in "PAGECACHE SELFTEST OK"*) say "$SELF";; *) say "ABORT: the evictor cannot get a file out of the page cache on $LM_DISK_DIR -- every load would be a memory copy: $SELF"; exit 1;; esac
if [ -n "$PROFILE" ]; then sudo -n powerprofilesctl set "$PROFILE" 2>>$LOG && say "profile set: $(powerprofilesctl get)"; fi
PORT=8070
LM_CPU_GB=4; LM_REQS=1000; LM_MEM_MAX=120G; LM_PORT=8056; SERVE_CMD=serve     # T228: the CPU tier 4 GB per rank (P's setting)
# T228: the tier is fixed (P's 4 GB); no pilot picks it
PREFILL_US_L=300           # Llama-3: the rule's fallback before its first sample, Llama-2's, as T142 ran it
phase_llama3() { MODEL=$PWD/models/llama-3-8b-hf; TP=2; KV_BYTES=4294967296; LM_DISK_GB=200; }   # T142's
phase_llama() { MODEL=$PWD/models/llama-2-7b-hf; TP=2; KV_BYTES=17179869184; LM_DISK_GB=200; }   # T216: T192's Llama-2 line
phase_qwen()  { MODEL=Qwen/Qwen2.5-7B-Instruct;  TP=1; KV_BYTES=3758096384;  LM_DISK_GB=400; }   # T216: T168's Qwen2.5 line
phase_llama31() { MODEL=unsloth/Llama-3.1-8B-Instruct; TP=2; KV_BYTES=4294967296; LM_DISK_GB=100; }   # T272 (K4): 100 GB a rank on the system disk (T257: 200)   # T231: Prof. Du's model (Floodgate), Llama-3's architecture, from the Hugging Face cache
PREFILL_US_Q=240           # T216: Qwen2.5's measured constant (T53), as T168 ran the shared drive
K_TOKENS=8192              # NEVER LOAD: the context (--max-model-len 8192); no hit reaches it (T146's never-load arm)

TIMERS_ENV="RLKV_TERM_TIMERS=1"   # accounting only, as in every T118 arm
MEASURE_ENV_L="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=measure RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_L RLKV_LMCACHE_WAIT_FINISHED=1"
MEASURE_ENV_Q="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=measure RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_Q RLKV_LMCACHE_WAIT_FINISHED=1"   # T216: Qwen2.5
[ "$PHASE" = qwen ] && MEASURE_ENV_L="$MEASURE_ENV_Q"   # T216: the measure env follows the model (ENV_Z below reads MEASURE_ENV_L)
RULE_ENV="RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10 RLKV_SCHED_STALE_S=60"     # T202: T197's rule env as it ran (T195's read fix off)
PREFETCH_ENV="RLKV_PREFETCH_AT_ARRIVAL=1 RLKV_PREFETCH_PIN_FRAC=0.5 RLKV_PREFETCH_TTL_S=120 RLKV_PREFETCH_MIN_AHEAD=1"   # T185: T150's preload at arrival, as T179's tf arm ran it
F_ENV="RLKV_PREFETCH_AT_ARRIVAL=1 RLKV_PREFETCH_PIN_FRAC=0.25 RLKV_PREFETCH_TTL_S=120 RLKV_PREFETCH_MIN_AHEAD=1 RLKV_PREFETCH_LEVERS=1 RLKV_PREFETCH_FIT_FRAC=0.8 RLKV_PREFETCH_PARALLEL=2 RLKV_PREFETCH_RATE_WINDOW_S=60 RLKV_PREFETCH_RATE=full RLKV_PREFETCH_REAL_MIN=4 RLKV_PREFETCH_REAL_BOOT=0.5 RLKV_PREFETCH_WHOLE=1"   # T187: T186's v3 env with the FULL promotion rate and whole hits only
O_ENV="$F_ENV RLKV_PREFETCH_OUTCOME=0.8 RLKV_PREFETCH_OUTCOME_N=20 RLKV_PREFETCH_OUTCOME_EXPLORE=8"   # T193: T187's timing choice + the outcome gate   # T197: T193's preload envs, verbatim
G_ENV="${O_ENV/RLKV_PREFETCH_OUTCOME_N=20/RLKV_PREFETCH_OUTCOME_N=8}"   # T202: T197's gated timing choice, the outcome window 20 -> 8
MINRET_ENV="LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS"       # LMCache's OWN knob above every hit; nothing of ours decides in that arm
PROBE_ENV="RLKV_SCHED_PROBE_S=15"                                # T155b: the one-chunk probe, every 15 s at most
FIX_ENV="RLKV_FUSED_COPY_FIX=1"                                  # T168: T163's copy, in EVERY arm
COTENANT_PH=250; COTENANT_MAX_GB=430; COTENANT_FOOT_GB=75   # T272 (K4): 75 GB a writer (T257: 100)    # T155b: phases of 250 completions
[ "$COTENANT_N" = 4 ] && COTENANT_MAX_GB=120   # T272 (K6), amended 11-25 21:50 before any level-4 number was read: four writers share ~1 GB/s of sustained
#   Kingston writes (lm_kz14vn: 429 GB a writer in ~1,690 s), so 430 GB a start left no time for the second start; 120 GB a writer (480 GB) does
COTENANT_RATE=max; COTENANT_MODE=fixed                          # T241: NOT paced, 430 GB a start (~450 s at the old writer's 0.95 GB/s), never stopped at the OFF mark
CONC_CAP=64                       # a CAP, never the load: the schedule sets the in-flight count per request index
for S in stoch_a stoch_a_w16 stoch_a_w32; do   # T216: up to 16 offered
  [ -f "data/sched/$S.json" ] || { say "ABORT: data/sched/$S.json is missing"; exit 1; }
done
[ -s "data/workload/hiloc4800T3L/requests.jsonl" ] || { say "ABORT: data/workload/hiloc4800T3L/requests.jsonl is missing"; exit 1; }   # T231: Llama-3.1's tokenizer gives Llama-3's workload the same ids
[ -x tools/cotenant_phases.sh ] && grep -q "def writer_main" tools/cotenant_probe.py || { say "ABORT: the co-tenant driver or its writer is missing"; exit 1; }
# TREATMENT PREFLIGHT (no engine, no writes). The worker env must measure finished loads and must NOT decide (measure mode); the
# scheduler side must install the rule AND the probe; the rule without the probe variable must print no probe banner; the
# never-load arm's threshold must be read by LMCache; the as-shipped arm's env must carry neither the rule nor a threshold.
PRE_OK=1
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$MEASURE_ENV_L $TIMERS_ENV" \
  --expect wait_fin_samples --name "${LMP} worker (measure mode must sample finished loads)" >> $LOG 2>&1 || PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$MEASURE_ENV_L $TIMERS_ENV" \
  --expect wait_decisions --name "${LMP} worker (measure mode must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
BANNERS=$(env $RULE_ENV $PROBE_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1)
SCHED_BANNER=$(echo "$BANNERS" | grep -c "SCHED RULE ACTIVE"); PROBE_BANNER=$(echo "$BANNERS" | grep -c "SCHED PROBE ACTIVE probe_s=15")
NOPROBE=$(env $RULE_ENV RLKV_SCHED_KEY=preflight PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "SCHED PROBE ACTIVE")
kread() { env $1 LMCACHE_LOCAL_CPU=True .venv_lmcache/bin/python -c "import logging; logging.disable(logging.CRITICAL); from lmcache.v1.config import LMCacheEngineConfig as C; print(C.from_env().min_retrieve_tokens)" 2>/dev/null | tail -1; }
KSEEN=$(kread "$MINRET_ENV"); KSHIP=$(kread "$TIMERS_ENV")
say "  rule banner $SCHED_BANNER (want >= 1), probe banner $PROBE_BANNER (want >= 1), probe banner without its variable $NOPROBE (want 0), min_retrieve_tokens under the K env $KSEEN (want $K_TOKENS), as shipped $KSHIP (want below $K_TOKENS)"
[ "${SCHED_BANNER:-0}" -ge 1 ] || PRE_OK=0
[ "${PROBE_BANNER:-0}" -ge 1 ] || { say "  the probe banner is absent under the rule env (want >= 1)"; PRE_OK=0; }
[ "${NOPROBE:-0}" = 0 ] || PRE_OK=0
AFF_ON=$(echo "$BANNERS" | grep -c "SCHED READ PRICED AS A FIXED COST PLUS BYTES")   # T195
AFF_OFF=$(env RLKV_SCHED_RULE=1 RLKV_SCHED_KEY=preflight PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "SCHED READ PRICED AS A FIXED COST PLUS BYTES")
AFF_WANT=0   # T202: T197 ran without T195's fix
say "  T202: T195's read-fix banner under the rule env ${AFF_ON:-0} (want $([ "$AFF_WANT" = 1 ] && echo '>= 1' || echo 0)), without its variable ${AFF_OFF:-0} (want 0)"
{ [ "$AFF_WANT" = 1 ] && [ "${AFF_ON:-0}" -ge 1 ] || { [ "$AFF_WANT" = 0 ] && [ "${AFF_ON:-0}" = 0 ]; }; } && [ "${AFF_OFF:-0}" = 0 ] || PRE_OK=0
G_ON=$(env $RULE_ENV $G_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8 explore=1/8")
G_OLD=$(env $RULE_ENV $O_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "PREFETCH OUTCOME GATE ACTIVE target=0.80 window=20 explore=1/8")
say "  T202: the gate's banner with window 8 under its env ${G_ON:-0} (want >= 1), with window 20 under T197's env ${G_OLD:-0} (want >= 1: the substitution changed only the window)"
[ "${G_ON:-0}" -ge 1 ] && [ "${G_OLD:-0}" -ge 1 ] || PRE_OK=0
[ "$KSEEN" = "$K_TOKENS" ] || PRE_OK=0
[ -n "$KSHIP" ] && [ "$KSHIP" -lt "$K_TOKENS" ] || PRE_OK=0
[ "$PRE_OK" = 1 ] || { say "ABORT: the treatment preflight FAILED -- an arm would run under an env that does not do what its name says"; exit 1; }
case "$PHASE" in llama3) OFF_C="RLKV_SCHED_OFFLINE_P_US=250 RLKV_SCHED_OFFLINE_RS_MBPS=2355";; qwen) OFF_C="RLKV_SCHED_OFFLINE_P_US=270 RLKV_SCHED_OFFLINE_RS_MBPS=2809";; llama31) OFF_C="RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=2800";; llama) OFF_C="RLKV_SCHED_OFFLINE_P_US=288 RLKV_SCHED_OFFLINE_RS_MBPS=608";; esac   # T220: fitted from the quiet halves of slide 16's runs (T195 / T168 / T192), the drive with no other job
OFF_ENV="RLKV_SCHED_OFFLINE=1 $OFF_C RLKV_SCHED_OFFLINE_WS_MS=0 RLKV_SCHED_OFFLINE_T0_MS=60 RLKV_SCHED_OFFLINE_RC_MBPS=0"   # T220: the estimate after Mooncake (T215's mode): no queue term, no probe
OFF_BANNER=$(env $RULE_ENV $OFF_ENV RLKV_SCHED_KEY=preflight PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "SCHED OFFLINE ESTIMATE ACTIVE")
say "  T220: offline-estimate banner under its env $OFF_BANNER (want >= 1); constants: $OFF_C"; [ "${OFF_BANNER:-0}" -ge 1 ] || { say "ABORT: the treatment preflight FAILED -- the offline estimate did not announce itself"; exit 1; }
ROOM_ENV="RLKV_PREFETCH_CPU_ROOM=1 RLKV_PREFETCH_CPU_ROOM_HOLD_S=30"   # T221: T212's CPU-room check (no preload within 30 s of a store-path wait)
CR_ON=$(env $RULE_ENV $G_ENV $ROOM_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "PREFETCH CPU ROOM ACTIVE hold_s=30")
CR_OFF=$(env $RULE_ENV $G_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "CPU ROOM")
say "  T221: cpu-room banner under g + the room env $CR_ON (want >= 1), under g's env $CR_OFF (want 0)"; [ "${CR_ON:-0}" -ge 1 ] && [ "${CR_OFF:-0}" = 0 ] || { say "ABORT: the treatment preflight FAILED -- the room check did not announce itself, or g's env carries it"; exit 1; }
DRIVE_ENV="RLKV_PREFETCH_DRIVE_MS=500"   # T224 (E): the drive gate -- no preload while decision 1's measured drive wait exceeds 500 ms
DG_ON=$(env $RULE_ENV $G_ENV $DRIVE_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "PREFETCH DRIVE GATE ACTIVE limit_ms=500")
DG_OFF=$(env $RULE_ENV $G_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "DRIVE GATE")
say "  T224: drive-gate banner under g + the drive env $DG_ON (want >= 1), under g's env $DG_OFF (want 0)"; [ "${DG_ON:-0}" -ge 1 ] && [ "${DG_OFF:-0}" = 0 ] || { say "ABORT: the treatment preflight FAILED -- the drive gate did not announce itself, or g's env carries it"; exit 1; }
NOW_ENV="RLKV_SCHED_RATE_NOW=1 RLKV_SCHED_PROBE_BUDGET_MS=150"   # T239: decision 1 at the drive's current rate; the probe grows to 150 ms of reads
RR_ENV="RLKV_PREFETCH_RATE_RULE=1 RLKV_PREFETCH_READ_BATCH=4"    # T239: decision 2's throughput rule, re-priced every 4 chunks
NOW_ON=$(env $RULE_ENV $PROBE_ENV $NOW_ENV RLKV_SCHED_KEY=preflight PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "SCHED CURRENT RATE ACTIVE window_s=20 stale_s=60 min_reads=2 probe_budget_ms=150")
NOW_OFF=$(echo "$BANNERS" | grep -c "SCHED CURRENT RATE")
say "  T239: current-rate banner under the rule env + its variables ${NOW_ON:-0} (want >= 1), under the rule env alone ${NOW_OFF:-0} (want 0)"
[ "${NOW_ON:-0}" -ge 1 ] && [ "${NOW_OFF:-0}" = 0 ] || { say "ABORT: the treatment preflight FAILED -- decision 1's current rate did not announce itself, or the control's env carries it"; exit 1; }
RR_ON=$(env $RULE_ENV $NOW_ENV $F_ENV $RR_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -cE "PREFETCH RATE RULE ACTIVE window_s=20 stale_s=60 min_reads=2 batch=4")
RR_BAD=$(env $RULE_ENV $NOW_ENV $F_ENV $RR_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -cE "DRIVE GATE ACTIVE|OUTCOME GATE ACTIVE|RATE RULE WARNING|RATE RULE INERT")
say "  T239: throughput-rule banner under its env ${RR_ON:-0} (want >= 1); a wait-based gate, a warning or INERT beside it ${RR_BAD:-0} (want 0)"
[ "${RR_ON:-0}" -ge 1 ] && [ "${RR_BAD:-0}" = 0 ] || { say "ABORT: the treatment preflight FAILED -- the throughput rule did not announce itself alone"; exit 1; }
F2_ENV="${F_ENV/RLKV_PREFETCH_PIN_FRAC=0.25/RLKV_PREFETCH_PIN_FRAC=0.5}"   # T240: the rule's arm s -- T187's timing env with the plain preload's pinned share
case "$F2_ENV" in *"RLKV_PREFETCH_PIN_FRAC=0.5 "*) ;; *) say "ABORT: the treatment preflight FAILED -- arm s's env does not carry the pinned share 0.5"; exit 1;; esac
S_ON=$(env $RULE_ENV $NOW_ENV $F2_ENV $RR_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -cE "PREFETCH RATE RULE ACTIVE window_s=20 stale_s=60 min_reads=2 batch=4")
S_BAD=$(env $RULE_ENV $NOW_ENV $F2_ENV $RR_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -cE "DRIVE GATE ACTIVE|OUTCOME GATE ACTIVE|RATE RULE WARNING|RATE RULE INERT")
Q_ON=$(env $RULE_ENV $PROBE_ENV $NOW_ENV $PREFETCH_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "PREFETCH AT ARRIVAL ACTIVE")
Q_BAD=$(env $RULE_ENV $PROBE_ENV $NOW_ENV $PREFETCH_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -cE "PREFETCH LEVERS ACTIVE|PREFETCH RATE RULE ACTIVE|DRIVE GATE ACTIVE|OUTCOME GATE ACTIVE|PREFETCH WHOLE HIT ACTIVE")
say "  T240: the rule at the pinned share 0.5 -- banner ${S_ON:-0} (want >= 1), a gate / warning beside it ${S_BAD:-0} (want 0); the plain preload on the current rate -- banner ${Q_ON:-0} (want >= 1), a lever, a rule or a gate beside it ${Q_BAD:-0} (want 0)"
[ "${S_ON:-0}" -ge 1 ] && [ "${S_BAD:-0}" = 0 ] && [ "${Q_ON:-0}" -ge 1 ] && [ "${Q_BAD:-0}" = 0 ] || { say "ABORT: the treatment preflight FAILED -- T240's two new arms did not announce themselves as registered"; exit 1; }
G2_ENV="${G_ENV/RLKV_PREFETCH_PIN_FRAC=0.25/RLKV_PREFETCH_PIN_FRAC=0.5}"   # T241: arm j -- arm d's preload env (T202's gated timing choice) with the plain preload's pinned share
case "$G2_ENV" in *"RLKV_PREFETCH_PIN_FRAC=0.5 "*) ;; *) say "ABORT: the treatment preflight FAILED -- arm j's env does not carry the pinned share 0.5"; exit 1;; esac
case "$G2_ENV" in *"RLKV_PREFETCH_PIN_FRAC=0.25"*) say "ABORT: the treatment preflight FAILED -- arm j's env still carries the pinned share 0.25"; exit 1;; esac
J_OUT=$(env $RULE_ENV $PROBE_ENV $NOW_ENV $G2_ENV $DRIVE_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1)
J_ON=$(echo "$J_OUT" | grep -c "PREFETCH DRIVE GATE ACTIVE limit_ms=500"); J_GATE=$(echo "$J_OUT" | grep -c "PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8"); J_NOW=$(echo "$J_OUT" | grep -c "SCHED CURRENT RATE ACTIVE")
J_BAD=$(echo "$J_OUT" | grep -cE "PREFETCH RATE RULE ACTIVE|DRIVE GATE v2 ACTIVE|PREFETCH CPU ROOM ACTIVE")
A_BAD=$(env $TIMERS_ENV $FIX_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -cE "SCHED RULE ACTIVE|SCHED PROBE ACTIVE|PREFETCH [A-Z ]*ACTIVE|MEASURE MODE ACTIVE")
case "$TIMERS_ENV $FIX_ENV" in *MIN_RETRIEVE*|*RLKV_SCHED*|*RLKV_PREFETCH*) A_BAD=$((A_BAD+1));; esac
say "  T241: arm j (x + arm d's env, pinned share 0.5) -- drive-gate banner ${J_ON:-0} (want >= 1), outcome-gate banner ${J_GATE:-0} (want >= 1), current-rate banner ${J_NOW:-0} (want >= 1), a rate rule / gate v2 / room check beside it ${J_BAD:-0} (want 0); always-load -- a rule, a probe, a preload or the measure mode under its env ${A_BAD:-0} (want 0)"
[ "${J_ON:-0}" -ge 1 ] && [ "${J_GATE:-0}" -ge 1 ] && [ "${J_NOW:-0}" -ge 1 ] && [ "${J_BAD:-0}" = 0 ] && [ "${A_BAD:-0}" = 0 ] || { say "ABORT: the treatment preflight FAILED -- T241's arm j or always-load did not announce itself as registered"; exit 1; }
[ "$COTENANT_RATE" = max ] && { [ "$COTENANT_MAX_GB" = 430 ] || { [ "$COTENANT_N" = 4 ] && [ "$COTENANT_MAX_GB" = 120 ]; }; } && [ "$COTENANT_MODE" = fixed ] || { say "ABORT: the treatment preflight FAILED -- the writer is not T241's (rate max, 430 GB a start -- 120 at level 4, T272 (K6) --, fixed)"; exit 1; }
say "treatment preflight PASSED"
say "T272 step 10 on the Kingston (n a e x s, the current implementation) on Llama-3.1-8B at up to 16, LEVEL $COTENANT_N (other writers on the SSD) | phase=$PHASE order=$ORDER | up to 16 offered (stoch_a_w16), 1,000 requests, B=4, CPU tier 4 GB per rank, LMCache disk ${LM_DISK_GB:-100} GB a rank, $COTENANT_N writer(s) of ${COTENANT_FOOT_GB} GB footprint starting at completions $COTENANT_PH and $((3*COTENANT_PH))"
say "  disk=1 (LM_DISK_GB per phase); requests per arm: 1000; --concurrency is a CAP of $CONC_CAP, the schedule is the load"
Q=0
say "waiting for 5 quiet minutes (no engine)"
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done


temps() { tail -1 logs/nvme_temp.csv 2>/dev/null; }
TIER_NVME=$(tools/tier_ident.sh "${TIER_DIR:-${RLKV_SSD_DIR:-data/ssd_tier}}" 2>/dev/null | sed -n 's/^TIER_DEVICE=//p')
[ -n "$TIER_NVME" ] && { PK=$(lsblk -no PKNAME "$TIER_NVME" 2>/dev/null | head -1 | tr -d ' '); [ -n "$PK" ] && TIER_NVME=/dev/$PK; }   # T254 (7): the partition's parent disk -- /sys/block has no stat for a partition
[ -r "/sys/block/$(basename "${TIER_NVME:-none}")/stat" ] || { say "ABORT: no /sys/block stat for the tier's disk '$TIER_NVME'"; exit 1; }
k2_thermal() { # T254 (8): the KINGSTON's throttling counters (seconds and transitions, T1 light / T2 heavy), its warning-temperature time and sensor 2
  sudo -n /usr/sbin/nvme smart-log "$TIER_NVME" 2>/dev/null | awk -F: '/Thermal Management T1 Total Time/{a=$2} /Thermal Management T2 Total Time/{b=$2} /Thermal Management T1 Trans Count/{c=$2} /Thermal Management T2 Trans Count/{d=$2} /Warning Temperature Time/{w=$2} /Temperature Sensor 2/{split($2, q, " "); t=q[1]}
    END{gsub(/[ \t]/,"",a); gsub(/[ \t]/,"",b); gsub(/[ \t]/,"",c); gsub(/[ \t]/,"",d); gsub(/[ \t]/,"",w); printf "t1_s=%s t2_s=%s t1_n=%s t2_n=%s warn_s=%s sensor2_c=%s", a==""?"?":a, b==""?"?":b, c==""?"?":c, d==""?"?":d, w==""?"?":w, t==""?"?":t}'; }
case "$(k2_thermal)" in *"=?"*) say "ABORT: the Kingston's throttling counters cannot be read ($(k2_thermal)) -- every arm must carry them"; exit 1;; *) say "the Kingston's throttling counters at the start: $(k2_thermal)";; esac
k2_tree() { local p; for p in $(pgrep -P "$1" 2>/dev/null); do k2_tree "$p"; done; echo "$1"; }   # a pid and its descendants, children first
k2_guard() { # T254 (4): for the whole arm -- below K2_MIN_FREE_GB free on /, stop the other job's writer and the client, fail the arm, hold the run
  local ARM=$1 F P D
  while sleep 10; do
    F=$(k2_free); [ "${F:-0}" -ge "$K2_MIN_FREE_GB" ] && continue
    say "  FREE-SPACE GUARD on $ARM: / has ${F}G free, below ${K2_MIN_FREE_GB}G -- stopping the writer and the client; the arm is not banked; logs/T272_HOLD set"
    touch "logs/.effect_fail_${ARM}" logs/T272_HOLD; echo "T272_LOW_SPACE $ARM $(date '+%m-%d %H:%M') / has ${F}G free (floor ${K2_MIN_FREE_GB}G)" > logs/ARM_ALERT
    for D in $(cat "logs/.t272_ct_pid_${ARM}" 2>/dev/null); do   # T272 (K1): every writer of the arm, one pid a line
      for P in $(k2_tree "$D"); do [ "$P" = "$D" ] || kill -KILL "$P" 2>/dev/null; done; kill -TERM "$D" 2>/dev/null; done   # the writer first (fixed mode would let it finish), then its driver, which empties its directory
    pkill -TERM -f "bench_cl""ient.py"; return 0
  done; }
k2_ref() { # T254 (6): the drive alone -- 8 GB written and read back with O_DIRECT; one line an arm, read by tools/t272_analysis.py
  local ARM=$1 R=$K2_ROOT/ref T0 T1 T2; mkdir -p "$R"; k2_clear "$R" || return 1
  T0=$(date +%s.%N); dd if=/dev/zero of="$R/ref.bin" bs=8M count=1024 oflag=direct conv=fsync status=none || { k2_clear "$R"; return 1; }
  T1=$(date +%s.%N); dd if="$R/ref.bin" of=/dev/null bs=8M iflag=direct status=none || { k2_clear "$R"; return 1; }; T2=$(date +%s.%N)
  k2_clear "$R"
  say "  K2 REF $ARM: write_mbps=$(awk -v a="$T0" -v c="$T1" 'BEGIN{printf "%d", 8192 * 1.048576 / (c - a)}') read_mbps=$(awk -v a="$T1" -v c="$T2" 'BEGIN{printf "%d", 8192 * 1.048576 / (c - a)}') bytes=8589934592"; }
KF=$(tools/tier_ident.sh "$TIER_DIR" 2>/dev/null | sed -n 's/^TIER_TEMP_FIELD=//p'); KH=$(head -1 logs/nvme_temp.csv 2>/dev/null | cut -d, -f"${KF:-2}")
case "$KH" in "$(basename "$TIER_NVME" | sed 's/n[0-9]*$//')"_*) say "cool-down reads field ${KF:-2} of logs/nvme_temp.csv ($KH): the Kingston's";; *) say "ABORT: field ${KF:-2} of logs/nvme_temp.csv is '$KH', not $(basename "$TIER_NVME")'s -- the cool-down would watch the wrong drive"; exit 1;; esac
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
cotenant_gb() { awk '/^DONE /{s += $2} END {printf "%d", s / 1e9}' "$1" 2>/dev/null || echo 0; }   # T155b: the writer's bytes, summed over its starts
lm_arm() { # tag disk_on extra_env
  local ARM=$1 DISK=$2 EXTRA=${3:-} B='bench_cl'
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 30
  tools/reap_shm.sh >> $LOG 2>&1
  [ "$(k2_window "$K2_ARM_MIN")" = OPEN ] || { say "WINDOW: $ARM cannot end inside RLKV_T272_WINDOW='${RLKV_T272_WINDOW:-}' -- not started; the session stops here"; touch "logs/.t272_window_closed"; return 1; }
  k2_clear "$LM_DISK_DIR" && k2_clear "$TIER_DIR" || { say "ABORT $ARM: a scratch directory could not be cleared safely"; touch "logs/.effect_fail_${ARM}"; return 1; }
  if [ ! -f logs/TRIM_HOLD ]; then T0=$(date +%s); say "  fstrim / after the clear (T254 (5)): $(sudo -n /usr/sbin/fstrim -v / 2>&1 | tail -1) in $(( $(date +%s) - T0 )) s"; fi
  tools/cool_down.sh auto 1200 "$LOG"
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED for $ARM"; return 1; }
  .venv/bin/python3 tools/check_mem_budget.py --cpu-gb "$LM_CPU_GB" --tp "$TP" >> $LOG 2>&1 || { say "MEM BUDGET REFUSED for $ARM"; return 1; }
  rm -f "logs/.effect_fail_${ARM}"; k2_clear "$LM_DISK_DIR" && k2_clear "$TIER_DIR" || { say "ABORT $ARM: a scratch directory could not be cleared safely"; return 1; }
  k2_ref "$ARM" || { say "ABORT $ARM: the reference read / write could not run"; return 1; }
  local FREE_NOW; FREE_NOW=$(k2_free)
  # LMCACHE_MAX_LOCAL_DISK_SIZE IS PER RANK (09-06: l6 filled the drive with 2 x 800 at TP=2). Qwen runs ONE rank,
  # so the requirement is TP x cap + margin, not the 2x T46 hard-coded -- copying that constant here would demand
  # 850 GB on a drive that has ~856 and abort the run for a footprint it does not have.
  local NEED=$((TP * LM_DISK_GB + 50 + COTENANT_FOOT_GB * COTENANT_N + K2_MIN_FREE_GB))     # T155b; T254: the floor; T272 (K1, K4): L writers' footprints
  [ "${FREE_NOW:-0}" -ge "$NEED" ] || { say "ABORT $ARM: / has only ${FREE_NOW}G free before the engine (need >= ${NEED}G for ${TP} x ${LM_DISK_GB}G, ${COTENANT_N} writer footprint(s) of ${COTENANT_FOOT_GB}G, a margin and the floor) -- NOT RUN, not retried"; touch "logs/.t272_nospace_${ARM}"; return 1; }
  say "free space before $ARM: ${FREE_NOW}G (need ${NEED}G; tier + LMCache residue cleared)"
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json" "logs/pagecache_evictor_${ARM}.log" "logs/ttft_feed_${ARM}.jsonl" "logs/cotenant_${ARM}.log" "logs/cotenant_${ARM}_2.log" "logs/cotenant_${ARM}_3.log" "logs/cotenant_${ARM}_4.log" "logs/.t272_ct_pid_${ARM}"
  k2_guard "$ARM" & FG_PID=$!       # T254 (4): the free-space guard, for the whole arm
  ( KD=$(basename "$TIER_NVME"); echo "t,dev,rd_ios,wr_ios,rd_sec,wr_sec,rd_ticks,wr_ticks,io_ticks" > "logs/kingston_await_${ARM}.csv"
    while sleep 5; do awk -v d="$KD" -v t="$(date +%s)" '$3==d {printf("%d,%s,%s,%s,%s,%s,%s,%s,%s\n", t, d, $4, $8, $6, $10, $7, $11, $13)}' /proc/diskstats >> "logs/kingston_await_${ARM}.csv"; done ) & KS_PID=$!   # T254 (7)
  # T145: the evictor runs for the whole arm -- started after the tier is cleared and before the engine, killed on every way out
  nice -n 10 .venv/bin/python3 tools/pagecache_evictor.py "$LM_DISK_DIR" --period 1 --settle 1.5 --log "logs/pagecache_evictor_${ARM}.log" > /dev/null 2>&1 &
  EV_PID=$!
  local SL=logs/serve_lmcache_${ARM}.log; local TH0; TH0=$(thermal)
  say "  K2 THERMAL $ARM before: $(k2_thermal)"   # T254 (8): this drive throttles (T1 1,746,012 s, T2 303,689 s in its life on 11-15)
  say "=== $ARM START (lmcache $LMV, disk=$DISK, tier=$LM_DISK_DIR nvme=$(temps) thermal_before: $TH0 cached_kB=$(awk '/^Cached:/{print $2}' /proc/meminfo)) ==="
  tools/device_reads.sh begin "$ARM" "$TIER_NVME" >> $LOG 2>&1
  env PYTHONHASHSEED=0 LMCACHE_LOCAL_CPU=True LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB VLLM_USE_FLASHINFER_SAMPLER=0 \
    PYTHONPATH="$PWD/lmcache_hook" RLKV_SCHED_KEY=$ARM $EXTRA \
    $( [ "$DISK" = "1" ] && echo "LMCACHE_LOCAL_DISK=file://$LM_DISK_DIR/ LMCACHE_MAX_LOCAL_DISK_SIZE=$LM_DISK_GB" ) \
    nohup systemd-run --user --scope --quiet --unit=rlkv-t272-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
      .venv_lmcache/bin/vllm $SERVE_CMD "$MODEL" --port $LM_PORT --max-model-len 8192 --gpu-memory-utilization 0.90 \
      --max-num-seqs $MNS --kv-cache-memory-bytes $KV_BYTES --tensor-parallel-size $TP --scheduling-policy priority \
      --kv-transfer-config '{"kv_connector":"LMCacheConnectorV1","kv_role":"kv_both"}' > "$SL" 2>&1 &
  local SRV=$! LAST_SZ=0 STUCK=0
  for i in $(seq 1 150); do
    grep -q "Application startup complete" "$SL" 2>/dev/null && break
    local SZ; SZ=$(stat -c%s "$SL" 2>/dev/null || echo 0)
    if [ "$SZ" = "$LAST_SZ" ]; then STUCK=$((STUCK+1)); else STUCK=0; fi; LAST_SZ=$SZ
    [ "$STUCK" -ge 30 ] && { say "  $ARM: log frozen 5 min -> wedged"; break; }
    sleep 10
  done
  grep -q "Application startup complete" "$SL" || { tools/device_reads.sh end "$ARM" "$TIER_NVME" >> $LOG 2>&1; kill "$EV_PID" "$FG_PID" "$KS_PID" 2>/dev/null; EV_PID=""; FG_PID=""; KS_PID=""; return 7; }
  say "$ARM engine up"
  # T155b: the co-tenant driver, started with the engine up and before the client; it reads the arm's own TTFT feed
  # T272 (K1): L drivers, one per other writer, each with its own directory and log (writer 1 keeps T241's names); none at L = 0 (T258's)
  CT_PIDS=""; : > "logs/.t272_ct_pid_${ARM}"
  for K_ in $(seq 1 "$COTENANT_N"); do
    if [ "$K_" = 1 ]; then CLOG="$PWD/logs/cotenant_${ARM}.log"; CDIR="$TIER_DIR/cotenant"; else CLOG="$PWD/logs/cotenant_${ARM}_${K_}.log"; CDIR="$TIER_DIR/cotenant_${K_}"; fi
    bash tools/cotenant_phases.sh "$PWD/logs/ttft_feed_${ARM}.jsonl" "$CLOG" "$CDIR" $COTENANT_PH $COTENANT_MAX_GB $COTENANT_RATE $COTENANT_MODE &
    CT_PIDS="$CT_PIDS $!"; echo "$!" >> "logs/.t272_ct_pid_${ARM}"
  done
  say "  co-tenant drivers (level $COTENANT_N):${CT_PIDS:- none} -- each starts at completions $COTENANT_PH and $((3*COTENANT_PH)), each time ${COTENANT_RATE} MB/s to ${COTENANT_MAX_GB} GB ($COTENANT_MODE)"
  ( LAST=-1; ST=0
    EDONE=0; for i in $(seq 1 300); do sleep 300
      N=$(grep -c "200 OK" "$SL" 2>/dev/null || echo 0)
      NEXT=$(( (N / 300) * 300 ))
      if [ "${N:-0}" -ge 300 ] && [ "$NEXT" -gt "$EDONE" ]; then EDONE=$NEXT
        .venv/bin/python3 tools/effect_gate.py "$ARM" --at "$EDONE" >> $LOG 2>&1 || { say "  EFFECT GATE FAILED on $ARM at $EDONE requests -- ending the arm (no retry)"; touch "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; }
        # T145, verify by effect: by 300 requests the tier has files and the evictor must have dropped some of them
        grep -qE "total_files=[1-9]" "logs/pagecache_evictor_${ARM}.log" 2>/dev/null || { say "  EVICTOR NOT EVICTING on $ARM at $EDONE requests -- ending the arm (no retry)"; touch "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; }
        grep -q "RLKV FUSED COPY FIX ACTIVE" "$SL" 2>/dev/null || { say "  FUSED COPY FIX NOT ACTIVE on $ARM at $EDONE requests -- ending the arm (no retry)"; touch "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; }   # T168
      fi
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 3 ] && { say "  $ARM WEDGED"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi; LAST=$N
    done ) & local WD=$!
  # `env`, not bare assignments: a word that BECOMES an assignment by expansion ($EXTRA -> RLKV_TERM_TIMERS=1) is not an
  # env prefix to bash, it is the COMMAND NAME -- exit 127, twice, on T115's first arm (09-23 13:56). The engine line
  # always went through env; the client line did not.
  env RLKV_SSD_DIR=$LM_DISK_DIR RLKV_SCHED_FILE=$PWD/data/sched/${SCHED}.json RLKV_CHECKPOINT_EVERY=200 \
  RLKV_TTFT_FEED=$PWD/logs/ttft_feed_${ARM}.jsonl \
  MAX_NUM_SEQS=$MNS TENSOR_PARALLEL=$TP CONCURRENCY=$CONC_CAP RLKV_SCHED_KEY=$ARM $EXTRA \
  .venv/bin/python3 "${B}ient.py" --requests "$WORKLOAD" \
    --base http://localhost:$LM_PORT --model "$MODEL" --rate 0.10 --burst 1 --concurrency $CONC_CAP --label lmcache --limit $LM_REQS \
    --out "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "$ARM client exit $? (cached_kB=$(awk '/^Cached:/{print $2}' /proc/meminfo) thermal_after: $(thermal))"
  say "  K2 THERMAL $ARM after: $(k2_thermal)"
  for P_ in $CT_PIDS; do kill -TERM "$P_" 2>/dev/null; done; for P_ in $CT_PIDS; do wait "$P_" 2>/dev/null; done; CT_PIDS=""
  if [ "$COTENANT_N" = 0 ]; then say "  co-tenant: level 0 -- no other writer on the SSD (the writer checks do not apply)"; fi
  for K_ in $(seq 1 "$COTENANT_N"); do
    if [ "$K_" = 1 ]; then CLOG="logs/cotenant_${ARM}.log"; else CLOG="logs/cotenant_${ARM}_${K_}.log"; fi
    local CT_ON CT_GB; CT_ON=$(grep -c "COTENANT ON" "$CLOG" 2>/dev/null); CT_GB=$(cotenant_gb "$CLOG")
    say "  co-tenant $K_ of $COTENANT_N: $CT_ON writer phase(s), ${CT_GB} GB written ($(grep -c 'STOPPED BY ITSELF' "$CLOG" 2>/dev/null) capped)"
    # verify by effect (T238, V2's bytes; T258 (4) for every writer): each writer started twice and BOTH starts ran to the cap, 430 GB +-2 %
    local CT_FULL; CT_FULL=$(awk -v cap="$COTENANT_MAX_GB" '/^DONE /{ if ($2 >= 0.98 * cap * 1e9 && $2 <= 1.02 * cap * 1e9) n++ } END {print n + 0}' "$CLOG" 2>/dev/null)
    say "  T238: writer $K_: starts $CT_ON (want 2), starts that reached ${COTENANT_MAX_GB} GB +-2 % ${CT_FULL:-0} (want 2); seconds per start: $(grep -oE 'after [0-9]+ s' "$CLOG" 2>/dev/null | tr '\n' ' ')"
    if [ "${CT_ON:-0}" -ne 2 ] || [ "${CT_FULL:-0}" -ne 2 ]; then say "  $ARM: co-tenant $K_ did not run as registered -- not banked"; touch "logs/.effect_fail_${ARM}"; fi
  done
  tools/device_reads.sh end "$ARM" "$TIER_NVME" >> $LOG 2>&1
  say "  page cache: $(.venv/bin/python3 tools/pagecache_evictor.py "$LM_DISK_DIR" --verify 2>&1 | tail -1); evictor: $(tail -1 "logs/pagecache_evictor_${ARM}.log" 2>/dev/null)"
  kill "$EV_PID" "$FG_PID" "$KS_PID" 2>/dev/null; EV_PID=""; FG_PID=""; KS_PID=""; rm -f "logs/.t272_ct_pid_${ARM}"
  curl -s --max-time 30 "http://localhost:$LM_PORT/metrics" > "logs/metrics_${ARM}.prom" 2>/dev/null; say "  metrics snapshot: $(grep -c "^vllm:" "logs/metrics_${ARM}.prom" 2>/dev/null) vllm series -> logs/metrics_${ARM}.prom"
  kill $WD 2>/dev/null; kill -TERM $SRV 2>/dev/null; sleep 20; hard_teardown
  # T132 (09-30): the last check runs on the FINISHED arm. T131's Qwen rule arm passed at 300, its estimate left the band at request 752, the
  # client ended before the in-run check at 900, and the check that then failed was ignored -- the arm was banked. Now it is not.  # T132
  N=$(grep -c "200 OK" "$SL" 2>/dev/null || echo 0); [ "${N:-0}" -ge 300 ] && { .venv/bin/python3 tools/effect_gate.py "$ARM" --at "$N" >> $LOG 2>&1 || { say "  EFFECT GATE FAILED on $ARM at the end ($N requests) -- not banked"; touch "logs/.effect_fail_${ARM}"; }; }  # T132
  grep -q "PAGECACHE EVICTOR ACTIVE" "logs/pagecache_evictor_${ARM}.log" 2>/dev/null && grep -qE "total_files=[1-9]" "logs/pagecache_evictor_${ARM}.log" 2>/dev/null \
    || { say "  $ARM: the page-cache evictor did not evict -- its loads may be memory copies; not banked"; touch "logs/.effect_fail_${ARM}"; }
  grep -q "RLKV FUSED COPY FIX ACTIVE" "$SL" 2>/dev/null || { say "  $ARM: the fused-copy fix was not active -- not banked"; touch "logs/.effect_fail_${ARM}"; }  # T168
  [ -s "results/prefetch_ceiling/${ARM}.json" ]
}
lm_run() { # tag disk_on extra_env
  tools/arm_banked.sh "$1" "$LM_DISK_DIR" && { say "$1 already banked ON THIS DRIVE — skipping (resume)"; return 0; }
  rm -f "logs/.t272_nospace_$1"
  for ATTEMPT in 1 2 3; do
    [ -f logs/.t272_window_closed ] || [ -f logs/T272_HOLD ] && { say "$1 not started: the window closed or logs/T272_HOLD is set"; return 1; }
    lm_arm "$@" && [ ! -f "logs/.effect_fail_$1" ] && { say "  BANKED $1"; .venv/bin/python3 tools/arm_verdict.py "$1" --lmcache >> $LOG 2>&1 || say "  ARM VERDICT VOID for $1 -- see the lines above; the analysis will refuse the set"; return 0; }
    [ -f "logs/.effect_fail_$1" ] && { say "$1 EFFECT GATE FAILED -- not retried"; rm -f "logs/.effect_fail_$1"; kill "$FG_PID" "$KS_PID" 2>/dev/null; FG_PID=""; KS_PID=""; hard_teardown; return 1; }
    [ -f "logs/.t272_nospace_$1" ] && { say "$1 NOT RUN: it does not fit on / at level $COTENANT_N (T272 (K4)) -- not retried"; kill "$FG_PID" "$KS_PID" 2>/dev/null; FG_PID=""; KS_PID=""; hard_teardown; return 1; }
    kill "$FG_PID" "$KS_PID" 2>/dev/null; FG_PID=""; KS_PID=""
    say "$1 attempt $ATTEMPT failed; teardown then retry"
    hard_teardown || { say "$1 ABORTING: could not free the GPUs"; return 1; }
  done
  say "$1 GAVE UP after 3 attempts"; return 1
}


phase_$PHASE
# RLKV_T155_CELLS names the cells to run (a smoke: one cell alone); unset = every cell
run_cell() { MNS=$2; SCHED=$3; WORKLOAD=$PWD/data/workload/$4/requests.jsonl; LM_REQS=$6
  if [ -n "${RLKV_T155_CELLS:-}" ]; then case " $RLKV_T155_CELLS " in *" ${1#$LMP} "*) ;; *) say "cell $1 skipped (RLKV_T155_CELLS=$RLKV_T155_CELLS)"; return 0;; esac; fi
  say "cell $1: B=$2 load=$3 workload=$4 requests=$6 kind=$7"
  lm_run "$1" 1 "$5"; }
ENV_N="$TIMERS_ENV $MINRET_ENV $FIX_ENV"; ENV_A="$TIMERS_ENV $FIX_ENV"; ENV_Z="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $PROBE_ENV $FIX_ENV"; ENV_P="$ENV_Z $PREFETCH_ENV"; ENV_O="$ENV_Z $O_ENV"; ENV_G="$ENV_Z $G_ENV"   # T202
ENV_E="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $FIX_ENV $OFF_ENV"   # T220: the estimate -- the rule's cuts from constants, no probe; T272 (K2, K3): the Kingston's read constant
ENV_C="$ENV_G $ROOM_ENV"   # T221: g + the CPU-room check
ENV_D="$ENV_G $DRIVE_ENV"   # T224 (E): g + the drive gate
ENV_F="$ENV_D RLKV_PREFETCH_DRIVE_RECENT_N=3 RLKV_PREFETCH_ABANDON=1 RLKV_PREFETCH_INFLIGHT_MB=512"
ENV_X="$ENV_Z $NOW_ENV"; ENV_J="$ENV_D $NOW_ENV"; ENV_K="$ENV_F $NOW_ENV"; ENV_R="$ENV_Z $NOW_ENV $F_ENV $RR_ENV"   # T239: x = z + the current rate; j / k = d / f on it; r = the throughput rule on it (T187's timing env, no outcome gate, no drive gate)   # T233 (E2): d + the gate that re-opens at once, abandons in-flight promotions when the writer starts, caps bytes in flight
ENV_Q="$ENV_X $PREFETCH_ENV"; ENV_S="$ENV_Z $NOW_ENV $F2_ENV $RR_ENV"   # T240: q = x + the plain preload (arm p's env); s = r with the pinned share 0.5
ENV_J="$ENV_Z $G2_ENV $DRIVE_ENV $NOW_ENV"   # T241: j = T239's j (ENV_D + the current rate: z + T202's gated timing choice + the drive gate) with the pinned share 0.5
DEVQ_RS=2800; DEVQ_LAT=2.5   # T272 (K3): the Kingston's quiet rate (T254 / T257 logs: 2,631-3,047 MB/s) and its busy threshold (the 11-25 pilot)
TIER_DEV=$(basename "$TIER_NVME")   # T272 (K3): the Kingston's parent disk (T254 (7)), as /proc/diskstats names it
grep -qE "^ *[0-9]+ +[0-9]+ $TIER_DEV " /proc/diskstats || { say "ABORT: the T260 preflight FAILED -- the tier's device '$TIER_DEV' is not in /proc/diskstats"; exit 1; }
FAST_ENV="RLKV_SCHED_FAST_SPLIT=1"   # T260-2 (A): the cheaper side channel, on every arm that runs the hook
DEVQ_ENV="RLKV_SCHED_DEVQ=1 RLKV_SCHED_DEVQ_DEV=$TIER_DEV RLKV_SCHED_DEVQ_LAT_MS=$DEVQ_LAT RLKV_SCHED_DEVQ_RS_MBPS=$DEVQ_RS RLKV_SCHED_DEVQ_WS_MS=50"   # T260-2 (B): decision 1's arms only
ENV_E="$ENV_E $FAST_ENV"; ENV_X="$ENV_X $FAST_ENV $DEVQ_ENV"; ENV_S="$ENV_S $FAST_ENV $DEVQ_ENV RLKV_PREFETCH_RR_DEVQ=1"   # T261-2: the quiet-drive pay on s only
NP_ENV="RLKV_SCHED_DEVQ_NOPROBE=1"; ENV_S="$ENV_S $NP_ENV"; ENV_X="$ENV_X $NP_ENV"   # T262-5 (11-19): T267's fix on the three decision-1 arms, as T269
t260_banners() { env $1 RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1; }
T260_BAD=""
for K in N A E X S; do
  case $K in N) E="$ENV_N";; A) E="$ENV_A";; E) E="$ENV_E";; X) E="$ENV_X";; S) E="$ENV_S";; esac
  OUT=$(t260_banners "$E"); FS=$(echo "$OUT" | grep -c "SCHED FAST SPLIT ACTIVE keep=32"); DQ=$(echo "$OUT" | grep -c "SCHED DEVICE QUIET PRICING ACTIVE dev=$TIER_DEV lat_ms=$DEVQ_LAT ")
  QP=$(echo "$OUT" | grep -c "PREFETCH RATE RULE QUIET-DRIVE PAY ACTIVE"); case $K in S) [ "${QP:-0}" -ge 1 ] || T260_BAD="$T260_BAD $K(no quiet-drive pay)";; *) [ "${QP:-0}" = 0 ] || T260_BAD="$T260_BAD $K(quiet-drive pay)";; esac   # T261-3
  DQX=$(echo "$OUT" | grep -c "DEVICE QUIET PRICING NOT ACTIVE")
  case $K in N|A) WANT="0 0";; E) WANT="1 0";; X|S) WANT="1 1";; esac
  NP=$(echo "$OUT" | grep -c "SCHED NO PROBE ON A BUSY DRIVE ACTIVE dev=$TIER_DEV"); NPX=$(echo "$OUT" | grep -c "NO PROBE ON A BUSY DRIVE NOT ACTIVE")   # T262-5
  case $K in X|S) [ "${NP:-0}" -ge 1 ] && [ "${NPX:-0}" = 0 ] || T260_BAD="$T260_BAD $K(no no-probe banner)";; *) [ "${NP:-0}" = 0 ] || T260_BAD="$T260_BAD $K(no-probe banner)";; esac
  GOT="$([ "${FS:-0}" -ge 1 ] && echo 1 || echo 0) $([ "${DQ:-0}" -ge 1 ] && echo 1 || echo 0)"
  say "  T260: arm $K -- fast-split banner ${FS:-0}, quiet-drive-pricing banner ${DQ:-0} (dev $TIER_DEV), not-active warning ${DQX:-0}; want '$WANT' (fast, quiet), got '$GOT'"
  [ "$GOT" = "$WANT" ] && [ "${DQX:-0}" = 0 ] || T260_BAD="$T260_BAD $K"
done
[ -z "$T260_BAD" ] && [ -f tools/t272_analysis.py ] || { say "ABORT: the T260 preflight FAILED -- the fix's switches did not announce themselves as registered on:${T260_BAD:- (the reader is missing)}"; exit 1; }
say "T260/T261/T267 preflight PASSED: fast split on e x s, quiet-drive pricing on x s (dev $TIER_DEV, ${DEVQ_LAT} ms, ${DEVQ_RS} MB/s), neither on n a; quiet-drive pay on s only; no probe on a busy drive on x s"
case "$PHASE" in llama) P=l; WL=hiloc4800L;; qwen) P=q; WL=hiloc4800;; llama3) P=t; WL=hiloc4800T3L;; llama31) P=v; WL=hiloc4800T3L;; esac   # T216: the model's arm letter and workload; T231: v = Llama-3.1-8B
LIST="${LMP}${P}n_s16b4|4|stoch_a_w16|${WL}|1000|N ${LMP}${P}a_s16b4|4|stoch_a_w16|${WL}|1000|A ${LMP}${P}e_s16b4|4|stoch_a_w16|${WL}|1000|E ${LMP}${P}x_s16b4|4|stoch_a_w16|${WL}|1000|X ${LMP}${P}s_s16b4|4|stoch_a_w16|${WL}|1000|S"   # T272 (K2): five arms a level -- always recompute, always load, the offline estimate, decision 1, decision 1 + 2 (the current implementation)
rm -f logs/.t272_window_closed
[ "$ORDER" = reverse ] && LIST=$(echo $LIST | tr ' ' '\n' | tac | tr '\n' ' ')
say "cell order ($ORDER): $(echo $LIST | tr ' ' '\n' | cut -d'|' -f1 | tr '\n' ' ')"
ARMS=""
for C in $LIST; do
  IFS='|' read -r ARM MB LD WL NREQ KIND <<< "$C"
  case "$KIND" in N) E="$ENV_N";; A) E="$ENV_A";; Z) E="$ENV_Z";; P) E="$ENV_P";; O) E="$ENV_O";; G) E="$ENV_G";; E) E="$ENV_E";; C) E="$ENV_C";; D) E="$ENV_D";; F) E="$ENV_F";; X) E="$ENV_X";; J) E="$ENV_J";; K) E="$ENV_K";; R) E="$ENV_R";; Q) E="$ENV_Q";; S) E="$ENV_S";; esac   # T221
  run_cell "$ARM" "$MB" "$LD" "$WL" "$E" "$NREQ" "$KIND"; ARMS="$ARMS $ARM"
done
# ---------------------------------------------------------------- verify-by-effect per arm, then the table
kconf() { grep -oE "'min_retrieve_tokens': [0-9]+" "$1" 2>/dev/null | grep -oE '[0-9]+$' | sort -n | tail -1; }
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | tail -1 | cut -d= -f2; }
wsum() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | awk -F= '{s += $2} END {print s + 0}'; }   # 11-26: the sched_* counters are PER WINDOW (the last window is 0); T260's line sums them
for ARM in $ARMS; do
  SL=logs/serve_lmcache_${ARM}.log
  say "  $ARM: FUSED COPY FIX banner=$(grep -c 'RLKV FUSED COPY FIX ACTIVE' "$SL" 2>/dev/null) (MUST be > 0), TERM TIMERS banner=$(grep -c 'TERM TIMERS ACTIVE' "$SL" 2>/dev/null) (MUST be > 0), CPU reads=$(wstat term_cpu_reads "$SL"), ENOSPC lines=$(grep -c 'Errno 28' "$SL" 2>/dev/null) (MUST be 0), ttft feed rows=$(wc -l < logs/ttft_feed_${ARM}.jsonl 2>/dev/null || echo 0) (MUST be ~1000), evictor: $(tail -1 "logs/pagecache_evictor_${ARM}.log" 2>/dev/null | cut -c1-80)"
  case "$ARM" in
    *ta_*) say "    ALWAYS-LOAD (LMCache as shipped): rule banners=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 0) probe banners=$(grep -c 'SCHED PROBE ACTIVE' "$SL" 2>/dev/null) (MUST be 0) min_retrieve_tokens=$(kconf "$SL") (MUST NOT be $K_TOKENS)";;
    *tz_*) say "    RULE + PROBE: sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) probe banner=$(grep -c 'SCHED PROBE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) measure banner=$(grep -c 'MEASURE MODE ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) probes=$(wstat sched_probe "$SL") decisions=$(wstat sched_decisions "$SL")";;
    *e_s16b4) say "    OFFLINE-ESTIMATE RULE (T220): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) offline banner=$(grep -c 'SCHED OFFLINE ESTIMATE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) decisions=$(wstat sched_decisions "$SL") offline=$(wstat sched_offline_decisions "$SL") (MUST equal decisions) all=$(wstat sched_load_all "$SL") recompute=$(wstat sched_recompute "$SL")";;
    *p_s16b4) say "    RULE + PRELOAD (T216): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) prefetch banner=$(grep -c 'PREFETCH AT ARRIVAL ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) promoted=$(wstat pf_promoted_keys "$SL") no_room=$(wstat pf_no_room "$SL") outcome banner=$(grep -c 'PREFETCH OUTCOME GATE' "$SL" 2>/dev/null) (MUST be 0)";;
    *g_s16b4) say "    RULE + THE GATED TIMING CHOICE, WINDOW 8 (T202 / T216): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) outcome banner=$(grep -c 'PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8' "$SL" 2>/dev/null) (MUST be >= 1) promoted=$(wstat pf_promoted_keys "$SL") refused by the gate=$(wstat pf_skip_outcome "$SL") done=$(wstat pf_outcome_done "$SL") late=$(wstat pf_outcome_late "$SL")";;
    *c_s16b4) say "    G + THE CPU-ROOM CHECK (T221): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) outcome banner=$(grep -c 'PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8' "$SL" 2>/dev/null) (MUST be >= 1) cpu-room banner=$(grep -c 'PREFETCH CPU ROOM ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) stalls=$(wstat pf_cpu_stalls "$SL") refused_room=$(wstat pf_skip_cpu_room "$SL") lmcache_waits=$(grep -c 'No eviction candidates' "$SL" 2>/dev/null) (T220's g: 157) refused_gate=$(wstat pf_skip_outcome "$SL") promoted=$(wstat pf_promote_bytes "$SL")";;
    *d_s16b4) say "    G + THE DRIVE GATE (T224): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) outcome banner=$(grep -c 'PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8' "$SL" 2>/dev/null) (MUST be >= 1) drive-gate banner=$(grep -c 'PREFETCH DRIVE GATE ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) looks=$(wstat pf_drive_checks "$SL") refused=$(wstat pf_skip_drive "$SL") dropped=$(wstat pf_drop_drive "$SL") lmcache_waits=$(grep -c 'No eviction candidates' "$SL" 2>/dev/null) promoted=$(wstat pf_promote_bytes "$SL")";;
    *f_s16b4) say "    G + THE DRIVE GATE v2 (T233, E2): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) outcome banner=$(grep -c 'PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8' "$SL" 2>/dev/null) (MUST be >= 1) drive-gate banner=$(grep -c 'PREFETCH DRIVE GATE ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) looks=$(wstat pf_drive_checks "$SL") refused=$(wstat pf_skip_drive "$SL") dropped=$(wstat pf_drop_drive "$SL") lmcache_waits=$(grep -c 'No eviction candidates' "$SL" 2>/dev/null) promoted=$(wstat pf_promote_bytes "$SL") v2 banner=$(grep -c 'PREFETCH DRIVE GATE v2 ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) abandoned=$(wstat pf_abandon_drive "$SL") inflight_refused=$(wstat pf_skip_inflight "$SL")";;
    *x_s16b4|*j_s16b4|*k_s16b4|*r_s16b4|*q_s16b4|*s_s16b4) say "    DECISION 1 AT THE CURRENT RATE (T239): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) current-rate banner=$(grep -c 'SCHED CURRENT RATE ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) drive reads heard=$(wstat sched_now_reads "$SL") probes=$(wstat sched_probe "$SL") chunks they read=$(wstat sched_probe_chunks "$SL") | drive-gate banner=$(grep -c 'PREFETCH DRIVE GATE ACTIVE' "$SL" 2>/dev/null) v2 banner=$(grep -c 'PREFETCH DRIVE GATE v2 ACTIVE' "$SL" 2>/dev/null) rate-rule banner=$(grep -c 'PREFETCH RATE RULE ACTIVE' "$SL" 2>/dev/null) (x: 0 0 0; j: 1 0 0; k: 1 1 0; r: 0 0 1) | rule checks=$(wstat pf_rr_checks "$SL") started=$(wstat pf_rr_started "$SL") refused pay/fit/headroom/no-rate=$(wstat pf_rr_skip_pay "$SL")/$(wstat pf_rr_skip_fit "$SL")/$(wstat pf_rr_skip_headroom "$SL")/$(wstat pf_rr_no_rate "$SL") abandoned=$(wstat pf_rr_abandon "$SL") D=$(wstat pf_rr_d_mbps "$SL") MB/s k=$(wstat pf_rr_k_pct "$SL") %";;
    *vn_s16b4) say "    ALWAYS-RECOMPUTE (T241): min_retrieve_tokens=$(kconf "$SL") (MUST be $K_TOKENS), rule banners=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 0)";;
    *va_s16b4) say "    ALWAYS-LOAD, LMCache as shipped (T241): rule banners=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 0) probe banners=$(grep -c 'SCHED PROBE ACTIVE' "$SL" 2>/dev/null) (MUST be 0) preload banners=$(grep -c 'PREFETCH AT ARRIVAL ACTIVE' "$SL" 2>/dev/null) (MUST be 0) min_retrieve_tokens=$(kconf "$SL") (MUST NOT be $K_TOKENS)";;
    *z_s16b4) say "    DECISION 1 AS IT IS (the control): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) current-rate banner=$(grep -c 'SCHED CURRENT RATE ACTIVE' "$SL" 2>/dev/null) (MUST be 0) probes=$(wstat sched_probe "$SL")";;
    *tn_*) say "    NEVER-LOAD: min_retrieve_tokens=$(kconf "$SL") (MUST be $K_TOKENS), rule banners=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 0)";;
  esac
done
for ARM in $ARMS; do SL=logs/serve_lmcache_${ARM}.log; say "  T260 $ARM: fast-split banner=$(grep -c 'SCHED FAST SPLIT ACTIVE' "$SL" 2>/dev/null) quiet-pricing banner=$(grep -c 'SCHED DEVICE QUIET PRICING ACTIVE' "$SL" 2>/dev/null) relists=$(wsum sched_split_relist "$SL") devq quiet/busy decisions=$(wsum sched_devq_quiet "$SL")/$(wsum sched_devq_busy "$SL") repriced=$(wsum sched_devq_repriced "$SL") rule_us=$(wsum sched_rule_us "$SL") decisions=$(wsum sched_decisions "$SL")"; done
say "analysis (the registration is printed before any number)"
k2_clear "$LM_DISK_DIR"; k2_clear "$TIER_DIR"; say "scratch cleared at the end: / has $(k2_free)G free"   # T254: the system disk is handed back empty of this run
.venv/bin/python3 tools/t272_analysis.py --session "$LMP" "$COTENANT_N" >> $LOG 2>&1 || say "analysis PENDING -- tools/t272_analysis.py"
[ -f logs/.t272_window_closed ] && { rm -f logs/.t272_window_closed; echo "=== T272 WINDOW CLOSED $PHASE $SUFFIX ($ARMS) ===" >> $LOG; exit 5; }
echo "=== T272 COMPLETE $PHASE $SUFFIX level=$COTENANT_N tier=${LM_CPU_GB}GB ($ARMS) ===" >> $LOG
