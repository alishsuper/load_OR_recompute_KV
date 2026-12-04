#!/bin/bash
# T254 -- K2: THE HEAVY WRITER ON THE SECOND SSD (THE KINGSTON), LLAMA-3.1-8B (2026-11-15; the user: "so if we change SSD, will it
# still work?" -- "yeah, let's do it on kngston" -- "let's put kingston task right after 4. i feel it's quite important"). Every
# current result is on one consumer SSD, the Crucial. The question: does the ORDER of the six policies of the three-model slide hold
# on another drive? This is T241's runner and setting (the other job: 430 GB a start, not paced, at completions 250 and 750, fixed
# work; LMCache's disk 200 GB a rank) with the offline estimate as T245 ran it, and with these NAMED changes only:
#   (1) SIX arms -- n always-recompute; a always-load; x decision 1 at the current rate; e the offline estimate; q = x + the plain
#       preload; j = x + the drive gate, 2 GB pinned. Arm s is not run (its preflight lines are kept: they cost nothing and keep this
#       file T241's). THE ESTIMATE'S READ CONSTANT IS THE KINGSTON'S OWN, measured by T245's procedure (T225's rule): the median R_S
#       over the first 250 requests -- the quiet part, before the other job's first start -- of arm x of this drive's FIRST session
#       (tools/analyze_heavy_writer_second_ssd.py --offc). So x runs before e, the constant is written once to logs/t254_offc_kingston.env and reused
#       by later sessions, and e does not run without it. The recompute constant is the model's and stays (p 243 us). The Crucial's
#       2,198 MB/s is used by the preflight's banner check only and never reaches an arm: a baseline tuned for another drive would
#       not be a fair baseline. No extra engine start.
#   (2) THE DRIVE: both scratch directories live under ONE dedicated directory on the Kingston, K2_ROOT=/home/alisher/kingston_tier
#       (ssd_tier for the other job, lmcache_disk for LMCache). The identity is checked by serial (tools/tier_ident.sh must say
#       kingston) -- a result stamped kingston can never pair with a Crucial arm (tools/arm_banked.sh, tools/analyze_heavy_writer_second_ssd.py).
#   (3) EVERY DELETE goes through k2_clear, which refuses any path that is not a real directory strictly below K2_ROOT (no symlink,
#       no '..'); nothing here deletes under /mnt/tier, /home/alisher itself or data/ssd_tier.
#   (4) THE KINGSTON IS THE BOX'S SYSTEM DISK (/ and every user's home). So: a free-space guard runs for the whole arm and, below
#       K2_MIN_FREE_GB (100) free on /, kills the other job's writer, ends the client, marks the arm failed, sets logs/ARM_ALERT and
#       logs/T254_HOLD; the runner refuses to start without logs/T254_GO (the user's word) and outside RLKV_T254_WINDOW (the time
#       the other users agreed to; unset = refuse), and starts no arm that cannot end inside the window.
#   (5) / is mounted without `discard` (the Crucial has it): an fstrim of / follows each clear, before the cool-down, so every arm
#       starts from the same drive state (tools/trim_keeper.sh already trims / between engines; this fixes WHEN).
#   (6) a fixed reference before each arm (8 GB written by the other job's own writer, read back with O_DIRECT) -- the drive's speed
#       with no policy beside it; the reader calls the session TOO UNSTABLE TO READ from it (this drive's speed collapsed under
#       sustained load in August: data/arm_substrate.json).
#   (8) THIS DRIVE THROTTLES: its T1 / T2 throttled seconds and transition counts, warning-temperature time and sensor 2 are stamped
#       before and after every arm (K2 THERMAL); the reader reports the throttled seconds beside every mean and does not read a pair
#       whose two arms were throttled unequally. logs/nvme_temp.csv (tools/nvme_temp_sampler.sh) samples this drive every 5 s.
#   (7) device_reads / thermal read the PARENT DISK of the partition (/dev/nvme?n1p2 -> /dev/nvme?n1); the Kingston's own I/O counters
#       are sampled every 5 s to logs/kingston_await_ARM.csv (tools/drive_keeper.sh watches the Crucial and is not applicable).
# No serving-path change. HELD: nothing runs without the user's word (scripts/gated_t254_launch.sh).
#
# PRE-REGISTERED in docs/notes/t254_second_ssd_2026-11-15.md.
#
#   usage: RLKV_T254_WINDOW="YYYY-MM-DD HH:MM|YYYY-MM-DD HH:MM" scripts/t254_second_ssd_llama31.sh llama31 <suffix> [forward|reverse]
PHASE=${1:?llama31}; SUFFIX=${2:?suffix, e.g. k8}; ORDER=${3:-forward}
case "$PHASE" in llama31) ;; *) echo "phase must be llama31 (T254 is registered on Llama-3.1-8B only)"; exit 2;; esac
case "$ORDER" in forward|reverse) ;; *) echo "order must be forward or reverse"; exit 2;; esac
LMP=lm_$SUFFIX
LOG=logs/t254_second_ssd_${SUFFIX}${PHASE}_chain.log; LOCK=logs/.t254_second_ssd_${SUFFIX}${PHASE}.lock
# T254 (4): the user's word and the agreed window, before anything is touched (no lock, no log, no delete)
[ -f logs/T254_GO ] || { echo "T254 REFUSED: logs/T254_GO is absent -- the Kingston is the system disk; the run starts on the user's word only"; exit 3; }
K2_ARM_MIN=${K2_ARM_MIN:-60}     # minutes one arm needs (cool-down 20 + engine start + about 20 of requests + the writer's tail)
k2_window() { # prints OPEN, EARLY, CLOSED or BAD: is now inside RLKV_T254_WINDOW with $1 minutes left before its end?
  local W=${RLKV_T254_WINDOW:-} A B NOW; [ -n "$W" ] || { echo BAD; return 1; }
  A=$(date -d "${W%%|*}" +%s 2>/dev/null); B=$(date -d "${W##*|}" +%s 2>/dev/null); NOW=${K2_NOW:-$(date +%s)}
  case "$W" in [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]" "[0-9][0-9]:[0-9][0-9]"|"[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]" "[0-9][0-9]:[0-9][0-9]) ;; *) echo BAD; return 1;; esac   # the registered form only: date -d would read almost anything
  [ -n "$A" ] && [ -n "$B" ] && [ "$B" -gt "$A" ] || { echo BAD; return 1; }
  [ "$NOW" -ge "$A" ] || { echo EARLY; return 1; }
  [ $((NOW + ${1:-0} * 60)) -le "$B" ] || { echo CLOSED; return 1; }
  echo OPEN; }
WST=$(k2_window "$K2_ARM_MIN"); [ "$WST" = OPEN ] || { echo "T254 REFUSED: RLKV_T254_WINDOW='${RLKV_T254_WINDOW:-}' is $WST (unset or malformed = BAD; the window is the time the other users agreed to, \"YYYY-MM-DD HH:MM|YYYY-MM-DD HH:MM\")"; exit 3; }
mkdir "$LOCK" 2>/dev/null || { echo "another t254 chain holds $LOCK"; exit 1; }
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
restore_profile() { sudo -n powerprofilesctl set balanced 2>/dev/null; }
EV_PID=""; CT_PID=""; FG_PID=""; KS_PID=""
trap 'restore_profile; [ -n "$FG_PID" ] && kill "$FG_PID" 2>/dev/null; [ -n "$KS_PID" ] && kill "$KS_PID" 2>/dev/null; [ -n "$EV_PID" ] && kill "$EV_PID" 2>/dev/null; [ -n "$CT_PID" ] && kill -TERM "$CT_PID" 2>/dev/null; pgrep -f "${V:-}serve" >/dev/null 2>&1 || { k2_clear "$LM_DISK_DIR"; k2_clear "$TIER_DIR"; } 2>/dev/null; rmdir "$LOCK" 2>/dev/null' EXIT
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
[ "${FREE:-0}" -ge 650 ] || { say "ABORT: / has only ${FREE}G free after clearing, need >= 650G (T241's 550G an arm + the 100G floor the guard keeps for the other users)"; exit 1; }
say "substrate PRE-REGISTERED (Kingston, the system disk): TIER_DIR='$TIER_DIR' LM_DISK_DIR='$LM_DISK_DIR' on $(findmnt -no SOURCE,OPTIONS --target "$K2_ROOT"), ${FREE}G free; serial $(tools/tier_ident.sh "$TIER_DIR" | sed -n 's/^TIER_SERIAL=//p'); window ${RLKV_T254_WINDOW}"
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
phase_llama31() { MODEL=unsloth/Llama-3.1-8B-Instruct; TP=2; KV_BYTES=4294967296; LM_DISK_GB=200; }   # T231: Prof. Du's model (Floodgate), Llama-3's architecture, from the Hugging Face cache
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
COTENANT_PH=250; COTENANT_MAX_GB=430; COTENANT_FOOT_GB=100    # T155b: phases of 250 completions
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
case "$PHASE" in llama3) OFF_C="RLKV_SCHED_OFFLINE_P_US=250 RLKV_SCHED_OFFLINE_RS_MBPS=2355";; qwen) OFF_C="RLKV_SCHED_OFFLINE_P_US=270 RLKV_SCHED_OFFLINE_RS_MBPS=2809";; llama31) OFF_C="RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=2198";; llama) OFF_C="RLKV_SCHED_OFFLINE_P_US=288 RLKV_SCHED_OFFLINE_RS_MBPS=608";; esac   # T220: fitted from the quiet halves of slide 16's runs (T195 / T168 / T192), the drive with no other job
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
[ "$COTENANT_RATE" = max ] && [ "$COTENANT_MAX_GB" = 430 ] && [ "$COTENANT_MODE" = fixed ] || { say "ABORT: the treatment preflight FAILED -- the writer is not T241's (rate max, 430 GB a start, fixed)"; exit 1; }
say "treatment preflight PASSED"
say "T254 the heavy writer on the second SSD, the Kingston (n a x e q j) on Llama-3.1-8B at up to 16 on a shared host | phase=$PHASE order=$ORDER | up to 16 offered (stoch_a_w16), 1,000 requests, B=4, CPU tier 4 GB per rank, the other job starting at completions 250 and 750, writing NOT PACED (rate ${COTENANT_RATE}) to ${COTENANT_MAX_GB} GB each time ($COTENANT_MODE mode); six arms (n a x e q j); cells ${RLKV_T155_CELLS:-all six}"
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
    say "  FREE-SPACE GUARD on $ARM: / has ${F}G free, below ${K2_MIN_FREE_GB}G -- stopping the writer and the client; the arm is not banked; logs/T254_HOLD set"
    touch "logs/.effect_fail_${ARM}" logs/T254_HOLD; echo "T254_LOW_SPACE $ARM $(date '+%m-%d %H:%M') / has ${F}G free (floor ${K2_MIN_FREE_GB}G)" > logs/ARM_ALERT
    D=$(cat "logs/.t254_ct_pid_${ARM}" 2>/dev/null)
    if [ -n "$D" ]; then for P in $(k2_tree "$D"); do [ "$P" = "$D" ] || kill -KILL "$P" 2>/dev/null; done; kill -TERM "$D" 2>/dev/null; fi   # the writer first (fixed mode would let it finish), then its driver, which empties its directory
    pkill -TERM -f "bench_cl""ient.py"; return 0
  done; }
k2_ref() { # T254 (6): the drive alone -- 8 GB written and read back with O_DIRECT; one line an arm, read by tools/analyze_heavy_writer_second_ssd.py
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
  [ "$(k2_window "$K2_ARM_MIN")" = OPEN ] || { say "WINDOW: $ARM cannot end inside RLKV_T254_WINDOW='${RLKV_T254_WINDOW:-}' -- not started; the session stops here"; touch "logs/.t254_window_closed"; return 1; }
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
  local NEED=$((TP * LM_DISK_GB + 50 + COTENANT_FOOT_GB + K2_MIN_FREE_GB))     # T155b: and the co-tenant writer's footprint; T254: and the floor kept for the other users
  [ "${FREE_NOW:-0}" -ge "$NEED" ] || { say "ABORT $ARM: / has only ${FREE_NOW}G free before the engine (need >= ${NEED}G for ${TP} x ${LM_DISK_GB}G plus margin)"; return 1; }
  say "free space before $ARM: ${FREE_NOW}G (need ${NEED}G; tier + LMCache residue cleared)"
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json" "logs/pagecache_evictor_${ARM}.log" "logs/ttft_feed_${ARM}.jsonl" "logs/cotenant_${ARM}.log" "logs/.t254_ct_pid_${ARM}"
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
    nohup systemd-run --user --scope --quiet --unit=rlkv-t254-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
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
  bash tools/cotenant_phases.sh "$PWD/logs/ttft_feed_${ARM}.jsonl" "$PWD/logs/cotenant_${ARM}.log" "$TIER_DIR/cotenant" $COTENANT_PH $COTENANT_MAX_GB $COTENANT_RATE $COTENANT_MODE &
  CT_PID=$!; echo "$CT_PID" > "logs/.t254_ct_pid_${ARM}"; say "  co-tenant driver pid $CT_PID: starts at completions $COTENANT_PH and $((3*COTENANT_PH)), each time ${COTENANT_RATE} MB/s to ${COTENANT_MAX_GB} GB ($COTENANT_MODE)"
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
  kill -TERM "$CT_PID" 2>/dev/null; wait "$CT_PID" 2>/dev/null; CT_PID=""
  local CT_ON CT_GB; CT_ON=$(grep -c "COTENANT ON" "logs/cotenant_${ARM}.log" 2>/dev/null); CT_GB=$(cotenant_gb "logs/cotenant_${ARM}.log")
  say "  co-tenant: $CT_ON writer phase(s), ${CT_GB} GB written ($(grep -c 'STOPPED BY ITSELF' "logs/cotenant_${ARM}.log" 2>/dev/null) capped)"
  # verify by effect (T238, V2's bytes): the arm is the treatment only if the writer started twice and BOTH starts ran to the cap, 430 GB +-2 % (T241)
  local CT_FULL; CT_FULL=$(awk -v cap="$COTENANT_MAX_GB" '/^DONE /{ if ($2 >= 0.98 * cap * 1e9 && $2 <= 1.02 * cap * 1e9) n++ } END {print n + 0}' "logs/cotenant_${ARM}.log" 2>/dev/null)
  say "  T238: writer starts $CT_ON (want 2), starts that reached ${COTENANT_MAX_GB} GB +-2 % ${CT_FULL:-0} (want 2); seconds per start: $(grep -oE 'after [0-9]+ s' "logs/cotenant_${ARM}.log" 2>/dev/null | tr '\n' ' ')"
  if [ "${CT_ON:-0}" -ne 2 ] || [ "${CT_FULL:-0}" -ne 2 ]; then say "  $ARM: the co-tenant did not run as registered -- not banked"; touch "logs/.effect_fail_${ARM}"; fi
  tools/device_reads.sh end "$ARM" "$TIER_NVME" >> $LOG 2>&1
  say "  page cache: $(.venv/bin/python3 tools/pagecache_evictor.py "$LM_DISK_DIR" --verify 2>&1 | tail -1); evictor: $(tail -1 "logs/pagecache_evictor_${ARM}.log" 2>/dev/null)"
  kill "$EV_PID" "$FG_PID" "$KS_PID" 2>/dev/null; EV_PID=""; FG_PID=""; KS_PID=""; rm -f "logs/.t254_ct_pid_${ARM}"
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
  for ATTEMPT in 1 2 3; do
    [ -f logs/.t254_window_closed ] || [ -f logs/T254_HOLD ] && { say "$1 not started: the window closed or logs/T254_HOLD is set"; return 1; }
    lm_arm "$@" && [ ! -f "logs/.effect_fail_$1" ] && { say "  BANKED $1"; .venv/bin/python3 tools/arm_verdict.py "$1" --lmcache >> $LOG 2>&1 || say "  ARM VERDICT VOID for $1 -- see the lines above; the analysis will refuse the set"; return 0; }
    [ -f "logs/.effect_fail_$1" ] && { say "$1 EFFECT GATE FAILED -- not retried"; rm -f "logs/.effect_fail_$1"; kill "$FG_PID" "$KS_PID" 2>/dev/null; FG_PID=""; KS_PID=""; hard_teardown; return 1; }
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
ENV_E=""   # T254 (1): composed at the arm from the Kingston's own read constant (K2_OFFC_FILE); T220's line with the Crucial's constant is NOT used
ENV_C="$ENV_G $ROOM_ENV"   # T221: g + the CPU-room check
ENV_D="$ENV_G $DRIVE_ENV"   # T224 (E): g + the drive gate
ENV_F="$ENV_D RLKV_PREFETCH_DRIVE_RECENT_N=3 RLKV_PREFETCH_ABANDON=1 RLKV_PREFETCH_INFLIGHT_MB=512"
ENV_X="$ENV_Z $NOW_ENV"; ENV_J="$ENV_D $NOW_ENV"; ENV_K="$ENV_F $NOW_ENV"; ENV_R="$ENV_Z $NOW_ENV $F_ENV $RR_ENV"   # T239: x = z + the current rate; j / k = d / f on it; r = the throughput rule on it (T187's timing env, no outcome gate, no drive gate)   # T233 (E2): d + the gate that re-opens at once, abandons in-flight promotions when the writer starts, caps bytes in flight
ENV_Q="$ENV_X $PREFETCH_ENV"; ENV_S="$ENV_Z $NOW_ENV $F2_ENV $RR_ENV"   # T240: q = x + the plain preload (arm p's env); s = r with the pinned share 0.5
ENV_J="$ENV_Z $G2_ENV $DRIVE_ENV $NOW_ENV"   # T241: j = T239's j (ENV_D + the current rate: z + T202's gated timing choice + the drive gate) with the pinned share 0.5
case "$PHASE" in llama) P=l; WL=hiloc4800L;; qwen) P=q; WL=hiloc4800;; llama3) P=t; WL=hiloc4800T3L;; llama31) P=v; WL=hiloc4800T3L;; esac   # T216: the model's arm letter and workload; T231: v = Llama-3.1-8B
LIST="${LMP}${P}n_s16b4|4|stoch_a_w16|${WL}|1000|N ${LMP}${P}a_s16b4|4|stoch_a_w16|${WL}|1000|A ${LMP}${P}x_s16b4|4|stoch_a_w16|${WL}|1000|X ${LMP}${P}e_s16b4|4|stoch_a_w16|${WL}|1000|E ${LMP}${P}q_s16b4|4|stoch_a_w16|${WL}|1000|Q ${LMP}${P}j_s16b4|4|stoch_a_w16|${WL}|1000|J"   # T254: six arms -- always-recompute, always-load, decision 1 at the current rate, the offline estimate (AFTER x: its read constant is measured on x's quiet part), + the plain preload, + the drive gate (2 GB pinned)
K2_OFFC_FILE=logs/t254_offc_kingston.env     # T254 (1): the estimate's constants for THIS drive -- line 1 the two variables, line 2 where they came from
rm -f logs/.t254_window_closed
[ "$ORDER" = reverse ] && LIST=$(echo $LIST | tr ' ' '\n' | tac | tr '\n' ' ')
say "cell order ($ORDER): $(echo $LIST | tr ' ' '\n' | cut -d'|' -f1 | tr '\n' ' ')"
ARMS=""
for C in $LIST; do
  IFS='|' read -r ARM MB LD WL NREQ KIND <<< "$C"
  case "$KIND" in N) E="$ENV_N";; A) E="$ENV_A";; Z) E="$ENV_Z";; P) E="$ENV_P";; O) E="$ENV_O";; G) E="$ENV_G";; E) E="$ENV_E";; C) E="$ENV_C";; D) E="$ENV_D";; F) E="$ENV_F";; X) E="$ENV_X";; J) E="$ENV_J";; K) E="$ENV_K";; R) E="$ENV_R";; Q) E="$ENV_Q";; S) E="$ENV_S";; esac   # T221
  if [ "$KIND" = E ]; then      # T254 (1): the estimate runs on the constant measured on the quiet Kingston, or not at all
    K2_OFFC=$(head -1 "$K2_OFFC_FILE" 2>/dev/null)
    case "$K2_OFFC" in "RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS="[1-9]*) ;; *) say "cell $ARM NOT RUN: no read constant measured on the quiet Kingston yet ($K2_OFFC_FILE; arm x of the first session writes it)"; continue;; esac
    E="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $FIX_ENV ${OFF_ENV/$OFF_C/$K2_OFFC}"
    case "$E" in *"RLKV_SCHED_OFFLINE=1 $K2_OFFC RLKV_SCHED_OFFLINE_WS_MS=0"*) say "the estimate's constants for $ARM: $K2_OFFC ($(sed -n 2p "$K2_OFFC_FILE"))";; *) say "cell $ARM NOT RUN: the estimate's env does not carry the Kingston's constants"; continue;; esac
  fi
  run_cell "$ARM" "$MB" "$LD" "$WL" "$E" "$NREQ" "$KIND"; ARMS="$ARMS $ARM"
  if [ "$KIND" = X ] && [ ! -s "$K2_OFFC_FILE" ] && [ -s "results/prefetch_ceiling/${ARM}.json" ]; then   # T254 (1): T245's procedure on this drive, once
    K2_NEW=$(.venv/bin/python3 tools/analyze_heavy_writer_second_ssd.py --offc "$ARM" 2>/dev/null | tail -1)
    case "$K2_NEW" in
      "RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS="[1-9]*) { echo "$K2_NEW"; echo "# measured on the quiet Kingston: the median R_S of the first 250 requests of $ARM, $(date '+%Y-%m-%d %H:%M')"; } > "$K2_OFFC_FILE"
        say "the estimate's read constant measured on the quiet Kingston from $ARM: $K2_NEW";;
      *) say "the estimate's read constant could NOT be measured from $ARM (${K2_NEW:-nothing}) -- arm e will not run";;
    esac
  fi
done
# ---------------------------------------------------------------- verify-by-effect per arm, then the table
kconf() { grep -oE "'min_retrieve_tokens': [0-9]+" "$1" 2>/dev/null | grep -oE '[0-9]+$' | sort -n | tail -1; }
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | tail -1 | cut -d= -f2; }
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
say "analysis (the registration is printed before any number)"
k2_clear "$LM_DISK_DIR"; k2_clear "$TIER_DIR"; say "scratch cleared at the end: / has $(k2_free)G free"   # T254: the system disk is handed back empty of this run
.venv/bin/python3 tools/analyze_heavy_writer_second_ssd.py "$LMP" >> $LOG 2>&1 || say "analysis PENDING -- tools/analyze_heavy_writer_second_ssd.py"
[ -f logs/.t254_window_closed ] && { rm -f logs/.t254_window_closed; echo "=== T254 WINDOW CLOSED $PHASE $SUFFIX ($ARMS) ===" >> $LOG; exit 5; }
echo "=== T254 COMPLETE $PHASE $SUFFIX tier=${LM_CPU_GB}GB ($ARMS) ===" >> $LOG
