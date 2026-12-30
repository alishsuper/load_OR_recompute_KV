#!/bin/bash
# T281 -- BOTH DECISIONS ON THE NETWORK TIER (step 29, stage 3): one session of load-or-recompute PLUS the preload while a request
# waits, with the KV cache three switches away and the congestion on the middle link. The network, the cache, NDTwin, the traffic
# agent, the engine, the request set, the schedule and every sampler are stage 2's (experiments/network_tier/run_twin_network.sh,
# T280; its blocks are kept line for line below -- that runner is not touched, its sessions stay reproducible). New here: the arms.
# The topology is the user's one sudo step (experiments/network_tier/setup_twin_topology.sh, once after each reboot).
# Registration (DRAFT until the pilot): docs/notes/network_preload_2026-12-08.md.
#
# ARMS (2,000 requests each; ten phases of 200: q,t,q,o,q,t,q,o,q,o):
#   t  decision 1 + the twin (flag mode): stage 2's arm t, the CONTROL -- no preload
#   u  t + the preload from the remote tier (RLKV_PREFETCH_NET=1), NOT gated by the twin: every waiting request's remote chunks are
#      fetched into CPU memory, one chunk at a time on the worker's connection, yielding to lookups and admission-time loads
#   v  u + the twin's DEADLINE gate (RLKV_PREFETCH_NET_TWIN_GATE=deadline): a preload starts only when the hit's transfer, at the
#      rate one worker can expect on the path as the twin reads it, fits 0.8 of the request's predicted wait
#   b  the SMARTER BLIND rule: decision 1 only, no twin, no preload, no port counter -- its busy flag from its OWN remote loads
#      (RLKV_SCHED_NET_SELF_FLAG=1: busy after 2 reads in a row below half the quiet rate, quiet again on one probe or read at or
#      above it): the hardest fair baseline against the twin; it pays for each detection with slow loads
#   c  ADDED 12-09 -- decision 1 + ALWAYS preload, NO twin: arm b's flag from its own loads (RLKV_SCHED_NET_SELF_FLAG=1) + the remote
#      preload, not gated (RLKV_PREFETCH_NET=1). The preload's reads are samples of the path for b's flag (each carries its own rate)
#   d  ADDED 12-09 -- decision 1 + decision 2, NO twin anywhere: c + the deadline gate on the host's own measurements
#      (RLKV_PREFETCH_NET_SELF_GATE=deadline): the path's state is b's flag, the rate the worker's own fresh remote-read rate, else the
#      quiet rate (flag quiet) or the last slow read held / half the quiet rate (flag busy). The same fit test as v
#      (c and d were added after the registered sessions had started: the registration's ADDENDUM. A session's banked cells are skipped,
#      so in lm_tx1 / lm_tx2 they run after the other six)
#   n  always recompute        a  always load
#   k  u + the twin's SKIP gate (no preload starts while the path reads busy): only with RLKV_T281_SKIP_ARM=1, once the
#      registration names it
#   ADDED 12-10 (T284, the lookup in one round trip; registration docs/notes/network_lookup_one_round_trip_2026-12-10.md) -- run only
#   when RLKV_T281_LOOKUP_ARMS names them (letters of "p q r y"); no arm above is changed:
#   p  u + the arrival lookup's remote part in ONE exchange with the cache server (RLKV_PREFETCH_NET_BATCH_LOOKUP=1)
#   q  c + the same (no twin)
#   r  p + no arrival lookup at all when the path reads busy and not one chunk fits the predicted wait
#      (RLKV_PREFETCH_NET_LOOKUP_SKIP=1, with the gate's share of the wait and its admission-rate window)
#   y  v + the arrival lookup in ONE exchange (decision 2 with the twin's gate, as p is to u): does v - u close once the lookup no
#      longer waits for the worker's socket?
#   RLKV_T281_SCHED_BATCH=1 adds RLKV_SCHED_NET_BATCH_LOOKUP=1 (the admission-time lookup too) to p, q, r and y -- off unless the
#   registration names it. RLKV_T281_ONLY_ARMS="u p c q" runs only those cells of the list, IN THAT ORDER (a pair side by side).
#   p, q and r need a cache server that answers the batched query (kv_server_ctl.py exists): one started before 12-10 does not,
#   and the arm is refused before its engine starts.
# PILOT (RLKV_T281_MODE=pilot): arms t, u, v, b once, 600 requests, phases q,t,o,q of 150.
#   ADDED 12-10 (T285, decision 2 fetches what fits; registration docs/notes/network_decision2_fetches_what_fits_2026-12-10.md) -- run
#   only when RLKV_T281_FIT_ARMS names them (letters of "f g h i"), after every cell above; no arm above is changed:
#   f  v with the twin's gate in FIT mode (RLKV_PREFETCH_NET_TWIN_GATE=fit): instead of refusing a hit that does not fit its wait,
#      the scheduler computes once, for both workers, how many chunks fit, and each worker fetches that prefix
#   g  d with the gate without the twin in FIT mode (RLKV_PREFETCH_NET_SELF_GATE=fit): the same on the host's own measurements
#   h  f + the arrival lookup in ONE exchange with the cache server (T284's switch: as y is to v)
#   i  g + the same (no twin: as q is to c)
#   ADDED 12-11 (T286, the remote fetch waits for pinned room; registration docs/notes/network_preload_waits_for_room_2026-12-11.md)
#   -- defined and preflighted here, run by the runner of the cache on a drive when its arm option names them; no arm above is changed:
#   m  p + RLKV_PREFETCH_NET_ROOM_WAIT=1: a fetch that finds the pinned budget full waits for room instead of ending (with the twin)
#   x  q + the same (no twin)
#   z  h + the same (what fits AND when: T285's fit with the twin, the lookup in one exchange, the wait for room)
#   j  i + the same (no twin)
#   ADDED 12-11 (T288, decision 2 as on the local tier; registration docs/notes/network_decision2_as_on_the_local_tier_2026-12-11.md) -- defined and
#   preflighted here, run by the runner of the cache on a drive when its arm option names them; no arm above is changed:
#   s  m + the ADMISSION-time lookup in one exchange (RLKV_SCHED_NET_BATCH_LOOKUP=1): always preload on the better path (with the twin)
#   w  x + the same (no twin)
#   e  z + the same + the fit's tail (RLKV_PREFETCH_NET_FIT_TAIL=1): decision 1 + decision 2 as improved (with the twin)
#   l  j + the same two (no twin)
#   ADDED 12-12 (T289, the twin and the host's own rate; registration docs/notes/network_twin_and_own_rate_2026-12-12.md) -- defined and preflighted
#   here, run by the runner of the cache on a drive when its arm option names them (two letters each: the single ones are used up):
#   so s + RLKV_SCHED_NET_TWIN_OWN=1: while the twin reads the path quiet the remote tier is priced at the slower of the quiet path's rate
#      and the worker's own fresh rate (always preload on the better path, with the twin)
#   eo e + the same: decision 1's price and decision 2's number of chunks both (with the twin)
#
# NO SSD WRITER: this experiment writes nothing to the tier drive, so logs/DRIVE_HOLD (the drive keeper's stop for SSD-writer runs)
# does NOT stop it; logs/ARM_ALERT and logs/T281_HOLD do.
#
#   usage: experiments/network_tier/run_network_preload.sh <suffix> [forward|reverse]      (RLKV_T281_MODE=pilot|full, default full)
SUFFIX=${1:?suffix, e.g. tx1}; ORDER=${2:-forward}; MODE=${RLKV_T281_MODE:-full}
case "$ORDER" in forward|reverse) ;; *) echo "order must be forward or reverse"; exit 2;; esac
case "$MODE" in pilot|full) ;; *) echo "RLKV_T281_MODE must be pilot or full"; exit 2;; esac
cd "$(dirname "$0")/../.." || exit 1
LMP=lm_$SUFFIX
LOG=logs/t281_network_preload_${SUFFIX}_chain.log; LOCK=logs/.t281_network_preload_${SUFFIX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "another t281 session holds $LOCK"; exit 1; }
say() { echo "$(date +%H:%M:%S) $*" >> "$LOG"; }
TRAFFIC_CMD=/dev/shm/rlkv_twin_traffic.cmd; TRAFFIC_STATUS=/dev/shm/rlkv_twin_traffic.status
traffic_off() { [ -e "$TRAFFIC_CMD" ] && echo off > "$TRAFFIC_CMD.$$.tmp" 2>/dev/null && mv "$TRAFFIC_CMD.$$.tmp" "$TRAFFIC_CMD" 2>/dev/null; }
CT_PID=""; CS_PID=""; MS_PID=""; PL_PID=""; ST_PID=""; TA_PID=""
stop_samplers() { for P in $CS_PID $MS_PID $PL_PID $ST_PID $TA_PID; do kill "$P" 2>/dev/null; done; CS_PID=""; MS_PID=""; PL_PID=""; ST_PID=""; TA_PID=""; }
trap '[ -n "$CT_PID" ] && kill -TERM "$CT_PID" 2>/dev/null; stop_samplers; traffic_off; rmdir "$LOCK" 2>/dev/null' EXIT
: > "$LOG"
V='vllm '   # split literal: a command line that CONTAINS the engine's two-word name must not read as an engine
B='bench_cl'
KV_HOST=10.78.0.2; KV_PORT=65432; KV_CTL=65433
GPU_IF=ndgpu0          # the engine host's own port: the fallback source of the busy flag when the twin's record is absent
MID_IF=snds2-eth2      # the middle link's switch port in the main namespace: its true counters (every arm's sampler)
TWIN_API=http://127.0.0.1:8000; TWIN_PATH=3-2,2-1     # the direction of a load: switch 3 -> 2 -> 1 (cache -> engine)
FLOWS=${RLKV_T281_FLOWS:-8}
ONOFF=${RLKV_T281_ONOFF:-20 20}
WL=${RLKV_T281_WORKLOAD:-hiloc4800T3L}
ctl() { python3 experiments/network_tier/kv_server_ctl.py "$1" --host $KV_HOST --port $KV_CTL; }
twin_file() { echo "/dev/shm/rlkv_twin_$1.json"; }
fresh_json() { python3 -c "import json,sys,time; d=json.load(open(sys.argv[1])); sys.exit(0 if (sys.argv[2] == 'any' or d.get('ok') is True) and abs(time.time() - float(d['t'])) < float(sys.argv[3]) else 1)" "$1" "$2" "$3" 2>/dev/null; }

# ---- the topology, the cache, the twin and the traffic agent must be up (the user's sudo setup)
SETUP="run: sudo bash experiments/network_tier/setup_twin_topology.sh"
ip link show "$GPU_IF" >/dev/null 2>&1 || { say "ABORT: $GPU_IF does not exist -- $SETUP"; exit 1; }
ip link show "$MID_IF" >/dev/null 2>&1 || { say "ABORT: $MID_IF (the middle link's port) does not exist -- $SETUP"; exit 1; }
STATS0=$(ctl stats 2>/dev/null) || { say "ABORT: the KV server at $KV_HOST:$KV_CTL does not answer -- $SETUP"; exit 1; }
python3 experiments/network_tier/twin_poller.py --api "$TWIN_API" --path "$TWIN_PATH" --out "$(twin_file check_$SUFFIX)" --once >/dev/null 2>&1 \
  || { say "ABORT: NDTwin's API at $TWIN_API gives no state for the path $TWIN_PATH: $(head -c 200 "$(twin_file check_$SUFFIX)" 2>/dev/null) -- $SETUP"; rm -f "$(twin_file check_$SUFFIX)"; exit 1; }
rm -f "$(twin_file check_$SUFFIX)"
fresh_json "$TRAFFIC_STATUS" any 10 || { say "ABORT: the traffic agent's status $TRAFFIC_STATUS is missing or older than 10 s -- $SETUP"; exit 1; }
[ -w "$TRAFFIC_CMD" ] || { say "ABORT: the traffic agent's control file $TRAFFIC_CMD is not writable by $(id -un) -- $SETUP"; exit 1; }
traffic_off
say "twin topology up: $GPU_IF and $MID_IF exist; NDTwin answers for $TWIN_PATH; the traffic agent is alive; server stats $STATS0"
LMV=$(.venv_lmcache/bin/pip show lmcache 2>/dev/null | awk '/^Version:/{print $2}')
[ "$LMV" = "0.5.4" ] || { say "ABORT: LMCache in .venv_lmcache is '$LMV', the registration says 0.5.4"; exit 1; }
[ -s "data/workload/$WL/requests.jsonl" ] || { say "ABORT: data/workload/$WL/requests.jsonl is missing"; exit 1; }
[ -f data/sched/stoch_a_w16.json ] || { say "ABORT: data/sched/stoch_a_w16.json is missing"; exit 1; }
case "$FLOWS" in *[!0-9]*|""|0) say "ABORT: RLKV_T281_FLOWS must be a positive number, not '$FLOWS'"; exit 1;; esac

# ---- the setting (stage 1's Llama-3.1-8B engine; the remote tier three switches away)
MODEL=unsloth/Llama-3.1-8B-Instruct; TP=2; KV_BYTES=4294967296; MNS=4; SCHED=stoch_a_w16; CONC_CAP=64
LM_CPU_GB=4; LM_MEM_MAX=120G; LM_PORT=8056; PREFILL_US_L=300; K_TOKENS=8192
QUIET_MBPS=${RLKV_T281_QUIET_MBPS:-540}     # the quiet path's read rate a worker: fixed by stage 2's pilot (12-07), registered here
case "$QUIET_MBPS" in *[!0-9]*|""|0) say "ABORT: RLKV_T281_QUIET_MBPS must be a positive number, not '$QUIET_MBPS'"; exit 1;; esac
[ "$QUIET_MBPS" = 540 ] || say "NOTE: the quiet path's rate is $QUIET_MBPS MB/s a worker, not the registered 540"
REMOTE_ENV="LMCACHE_REMOTE_URL=lm://$KV_HOST:$KV_PORT LMCACHE_REMOTE_SERDE=naive"
TIMERS_ENV="RLKV_TERM_TIMERS=1"; FIX_ENV="RLKV_FUSED_COPY_FIX=1"
MEASURE_ENV="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=measure RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_L RLKV_LMCACHE_WAIT_FINISHED=1"
RULE_ENV="RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10 RLKV_SCHED_STALE_S=60"
PROBE_ENV="RLKV_SCHED_PROBE_S=15"; NOW_ENV="RLKV_SCHED_RATE_NOW=1 RLKV_SCHED_PROBE_BUDGET_MS=150"; FAST_ENV="RLKV_SCHED_FAST_SPLIT=1"
NP_ENV="RLKV_SCHED_DEVQ_NOPROBE=1"; MINRET_ENV="LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS"
NET_ENV="RLKV_SCHED_NET_TIER=1 RLKV_SCHED_DEVQ=1 RLKV_SCHED_DEVQ_RS_MBPS=$QUIET_MBPS RLKV_SCHED_DEVQ_WS_MS=50"
ENV_RULE="$TIMERS_ENV $MEASURE_ENV $RULE_ENV $PROBE_ENV $FIX_ENV $NOW_ENV $FAST_ENV $NP_ENV $NET_ENV"     # stage 2's rule env, word for word
ENV_T="$ENV_RULE RLKV_SCHED_NET_DEV=$GPU_IF RLKV_SCHED_NET_TWIN_MODE=flag"                               # + the twin's file per arm: stage 2's arm t
# decision 2 from the remote tier: the plain preload at arrival (T150's settings as every later runner carries them), the CPU tier's
# room check (T212 / T221: the CPU tier is the store path's buffer too), and the remote source
PF_ENV="RLKV_PREFETCH_AT_ARRIVAL=1 RLKV_PREFETCH_PIN_FRAC=0.5 RLKV_PREFETCH_TTL_S=120 RLKV_PREFETCH_MIN_AHEAD=1 RLKV_PREFETCH_CPU_ROOM=1 RLKV_PREFETCH_CPU_ROOM_HOLD_S=30 RLKV_PREFETCH_NET=1 RLKV_PREFETCH_NET_YIELD_S=2 RLKV_PREFETCH_NET_LINGER_MS=50"
# Each GPU worker preloads its own half of a hit, and decision 1 reads ONE rank's split: a half still on the wire at admission can be
# priced as in CPU memory. RLKV_T281_EVERY_RANK=1 adds T274's switch to the preload arms (a chunk counts as in CPU memory only if every
# rank holds it there) -- off unless the registration names it (the pilot counts the cases: the reader's "a worker's half unfinished").
EVERY_RANK=${RLKV_T281_EVERY_RANK:-0}
case "$EVERY_RANK" in 0|1) ;; *) say "ABORT: RLKV_T281_EVERY_RANK must be 0 or 1, not '$EVERY_RANK'"; exit 1;; esac
ER_ENV=${EVERY_RANK/#0/}; ER_ENV=${ER_ENV/#1/ RLKV_SCHED_CPU_EVERY_RANK=1}
PF_ENV="$PF_ENV$ER_ENV"
GATE_ENV="RLKV_PREFETCH_FIT_FRAC=0.8 RLKV_PREFETCH_RATE_WINDOW_S=60"                                      # the deadline gate's share of the wait and its admission-rate window
ENV_B="$ENV_RULE RLKV_SCHED_NET_SELF_FLAG=1"                                                              # arm b: the flag from the rule's own loads; no port, no twin
ENV_N="$TIMERS_ENV $MINRET_ENV $FIX_ENV $REMOTE_ENV"
ENV_A="$TIMERS_ENV $FIX_ENV $REMOTE_ENV"
# T284 (12-10): the lookup on the remote tier in one round trip. p = u + LOOKUP_ENV, q = c + LOOKUP_ENV, r = p + SKIP_ENV. The
# admission-time lookup's switch rides in LOOKUP_ENV only when RLKV_T281_SCHED_BATCH=1 (off unless the registration names it).
SCHED_BATCH=${RLKV_T281_SCHED_BATCH:-0}
case "$SCHED_BATCH" in 0|1) ;; *) say "ABORT: RLKV_T281_SCHED_BATCH must be 0 or 1, not '$SCHED_BATCH'"; exit 1;; esac
SB_ENV=${SCHED_BATCH/#0/}; SB_ENV=${SB_ENV/#1/ RLKV_SCHED_NET_BATCH_LOOKUP=1}
LOOKUP_ENV="RLKV_PREFETCH_NET_BATCH_LOOKUP=1$SB_ENV"
ROOM_ENV="RLKV_PREFETCH_NET_ROOM_WAIT=1"                                                                 # T286 (12-11): a remote fetch waits for pinned room (m = p, x = q, z = h, j = i, each + this)
ADM_ENV="RLKV_SCHED_NET_BATCH_LOOKUP=1"; [ "$SCHED_BATCH" = 1 ] && ADM_ENV=""                             # T288 (12-11): the admission-time lookup in one exchange (s = m, w = x, e = z, l = j, each + this; with RLKV_T281_SCHED_BATCH=1 the lookup's own variable already carries it)
TAIL_ENV="RLKV_PREFETCH_NET_FIT_TAIL=1"                                                                  # T288: what the fit cut off is fetched behind every first-pass preload (e and l only)
OWN_ENV="RLKV_SCHED_NET_TWIN_OWN=1"                                                                      # T289 (12-12): the slower of the twin's view and the host's own fresh rate (so = s, eo = e, each + this)
EITHER_ENV="RLKV_SCHED_NET_TWIN_OR_SELF=1"                                                               # 12-17: the path is busy when the twin OR the rule's own loads say so (sb = s, eb = e, each + this)
SKIP_ENV="RLKV_PREFETCH_NET_LOOKUP_SKIP=1 $GATE_ENV"                                                      # the skip's fit test uses the gate's share of the wait and its window
arm_env() { case "$1" in T) echo "$ENV_T RLKV_SCHED_NET_TWIN=$(twin_file "$2") $REMOTE_ENV";; U) echo "$ENV_T RLKV_SCHED_NET_TWIN=$(twin_file "$2") $PF_ENV $REMOTE_ENV";; V) echo "$ENV_T RLKV_SCHED_NET_TWIN=$(twin_file "$2") $PF_ENV RLKV_PREFETCH_NET_TWIN_GATE=deadline $GATE_ENV $REMOTE_ENV";; K) echo "$ENV_T RLKV_SCHED_NET_TWIN=$(twin_file "$2") $PF_ENV RLKV_PREFETCH_NET_TWIN_GATE=skip $REMOTE_ENV";; B) echo "$ENV_B $REMOTE_ENV";; C) echo "$ENV_B $PF_ENV $REMOTE_ENV";; D) echo "$ENV_B $PF_ENV RLKV_PREFETCH_NET_SELF_GATE=deadline $GATE_ENV $REMOTE_ENV";; N) echo "$ENV_N";; A) echo "$ENV_A";; F) echo "$ENV_T RLKV_SCHED_NET_TWIN=$(twin_file "$2") $PF_ENV RLKV_PREFETCH_NET_TWIN_GATE=fit $GATE_ENV $REMOTE_ENV";; G) echo "$ENV_B $PF_ENV RLKV_PREFETCH_NET_SELF_GATE=fit $GATE_ENV $REMOTE_ENV";; H) echo "$ENV_T RLKV_SCHED_NET_TWIN=$(twin_file "$2") $PF_ENV RLKV_PREFETCH_NET_TWIN_GATE=fit $GATE_ENV $LOOKUP_ENV $REMOTE_ENV";; I) echo "$ENV_B $PF_ENV RLKV_PREFETCH_NET_SELF_GATE=fit $GATE_ENV $LOOKUP_ENV $REMOTE_ENV";; P) echo "$ENV_T RLKV_SCHED_NET_TWIN=$(twin_file "$2") $PF_ENV $LOOKUP_ENV $REMOTE_ENV";; Q) echo "$ENV_B $PF_ENV $LOOKUP_ENV $REMOTE_ENV";; R) echo "$ENV_T RLKV_SCHED_NET_TWIN=$(twin_file "$2") $PF_ENV $LOOKUP_ENV $SKIP_ENV $REMOTE_ENV";; Y) echo "$ENV_T RLKV_SCHED_NET_TWIN=$(twin_file "$2") $PF_ENV RLKV_PREFETCH_NET_TWIN_GATE=deadline $GATE_ENV $LOOKUP_ENV $REMOTE_ENV";; M) echo "$ENV_T RLKV_SCHED_NET_TWIN=$(twin_file "$2") $PF_ENV $LOOKUP_ENV $ROOM_ENV $REMOTE_ENV";; X) echo "$ENV_B $PF_ENV $LOOKUP_ENV $ROOM_ENV $REMOTE_ENV";; Z) echo "$ENV_T RLKV_SCHED_NET_TWIN=$(twin_file "$2") $PF_ENV RLKV_PREFETCH_NET_TWIN_GATE=fit $GATE_ENV $LOOKUP_ENV $ROOM_ENV $REMOTE_ENV";; J) echo "$ENV_B $PF_ENV RLKV_PREFETCH_NET_SELF_GATE=fit $GATE_ENV $LOOKUP_ENV $ROOM_ENV $REMOTE_ENV";; S) echo "$ENV_T RLKV_SCHED_NET_TWIN=$(twin_file "$2") $PF_ENV $LOOKUP_ENV $ROOM_ENV $ADM_ENV $REMOTE_ENV";; W) echo "$ENV_B $PF_ENV $LOOKUP_ENV $ROOM_ENV $ADM_ENV $REMOTE_ENV";; E) echo "$ENV_T RLKV_SCHED_NET_TWIN=$(twin_file "$2") $PF_ENV RLKV_PREFETCH_NET_TWIN_GATE=fit $GATE_ENV $LOOKUP_ENV $ROOM_ENV $ADM_ENV $TAIL_ENV $REMOTE_ENV";; L) echo "$ENV_B $PF_ENV RLKV_PREFETCH_NET_SELF_GATE=fit $GATE_ENV $LOOKUP_ENV $ROOM_ENV $ADM_ENV $TAIL_ENV $REMOTE_ENV";; SO) echo "$(arm_env S "$2") $OWN_ENV";; EO) echo "$(arm_env E "$2") $OWN_ENV";; SB) echo "$(arm_env S "$2") $EITHER_ENV";; EB) echo "$(arm_env E "$2") $EITHER_ENV";; esac; }

# ---- treatment preflight (no engine): every arm announces what its name says
banners() { env $1 RLKV_SCHED_KEY=preflight LMCACHE_LOCAL_CPU=True LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" CUDA_VISIBLE_DEVICES="" .venv_lmcache/bin/python3 -c "pass" 2>&1; }
remote_of() { env $1 LMCACHE_LOCAL_CPU=True CUDA_VISIBLE_DEVICES="" .venv_lmcache/bin/python -c "import logging; logging.disable(logging.CRITICAL); from lmcache.v1.config import LMCacheEngineConfig as C; c=C.from_env(); print(c.remote_url, c.local_disk, c.min_retrieve_tokens)" 2>/dev/null | tail -1; }
has() { [ "$(echo "$OUT" | grep -c -- "$1")" -ge 1 ] && echo 1 || echo 0; }
PRE_OK=1
for K in T U V B C D K N A; do
  E=$(arm_env $K preflight); OUT=$(banners "$E"); RC=$(remote_of "$E")
  # net tier | own-port fallback | twin flag | rule | preload at arrival, 2 GB pinned | remote preload | deadline gate | skip gate | the CPU tier's room | the self flag | the gate without the twin
  case $K in T) WANT="1 1 1 1 0 0 0 0 0 0 0";; U) WANT="1 1 1 1 1 1 0 0 1 0 0";; V) WANT="1 1 1 1 1 1 1 0 1 0 0";; K) WANT="1 1 1 1 1 1 0 1 1 0 0";; B) WANT="1 0 0 1 0 0 0 0 0 1 0";; C) WANT="1 0 0 1 1 1 0 0 1 1 0";; D) WANT="1 0 0 1 1 1 0 0 1 1 1";; N|A) WANT="0 0 0 0 0 0 0 0 0 0 0";; esac
  GOT="$(has "SCHED NET TIER ACTIVE") $(has "busy flag /sys/class/net/$GPU_IF") $(has "SCHED NET TWIN ACTIVE mode=flag") $(has "SCHED RULE ACTIVE") $(has "PREFETCH AT ARRIVAL ACTIVE.*pinned at most 2.0 GB of the 4 GB tier") $(has "PREFETCH NET ACTIVE") $(has "PREFETCH NET TWIN GATE ACTIVE mode=deadline") $(has "PREFETCH NET TWIN GATE ACTIVE mode=skip") $(has "PREFETCH CPU ROOM ACTIVE hold_s=30") $(has "SCHED NET SELF FLAG ACTIVE k=2 frac=0.50 quiet_mbps=$QUIET_MBPS probe_s=15 ") $(has "PREFETCH NET SELF GATE ACTIVE mode=deadline")"
  BAD=$(echo "$OUT" | grep -cE "PREFETCH NET (TWIN GATE |SELF GATE )?NOT ACTIVE|PREFETCH AT ARRIVAL INERT|SCHED NET TWIN NOT ACTIVE|SCHED NET SELF FLAG NOT ACTIVE|PREFETCH (LEVERS|RATE RULE|OUTCOME GATE|DRIVE GATE|WHOLE HIT|DEFER) [A-Zv0-9 ]*ACTIVE|SCHED OFFLINE ESTIMATE ACTIVE|SCHED COIN MODE ACTIVE")
  say "  preflight $K: net-tier, own-port fallback, twin flag, rule, preload (2 GB pinned), remote preload, deadline gate, skip gate, CPU room, self flag, gate without the twin banners want '$WANT' got '$GOT'; banners that must be absent: $BAD; LMCache config (remote_url local_disk min_retrieve) = $RC"
  [ "$GOT" = "$WANT" ] || PRE_OK=0
  [ "$BAD" = 0 ] || PRE_OK=0
  case $K in U|V|K|C|D) ER=$EVERY_RANK;; *) ER=0;; esac      # the every-rank count: in the preload arms only, and only when asked for
  [ "$(has "SCHED CPU PART COUNTED ON EVERY RANK")" = "$ER" ] || { say "  preflight $K: the every-rank banner is not $ER"; PRE_OK=0; }
  case "$RC" in "lm://$KV_HOST:$KV_PORT None "*) ;; *) say "  preflight $K: the remote tier is not the only tier below CPU memory"; PRE_OK=0;; esac
  case $K in N) case "$RC" in *" $K_TOKENS") ;; *) PRE_OK=0;; esac;; *) case "$RC" in *" $K_TOKENS") PRE_OK=0;; esac;; esac
done
# u and v must differ in the gate's switch only (and its two settings); t must carry nothing of the preload
DIFF_UV=$(comm -3 <(arm_env U x | tr ' ' '\n' | sort) <(arm_env V x | tr ' ' '\n' | sort) | tr -d '\t' | tr '\n' ' ')
[ "$DIFF_UV" = "RLKV_PREFETCH_FIT_FRAC=0.8 RLKV_PREFETCH_NET_TWIN_GATE=deadline RLKV_PREFETCH_RATE_WINDOW_S=60 " ] || { say "  preflight: u and v differ in '$DIFF_UV'"; PRE_OK=0; }
case "$(arm_env T x)" in *PREFETCH*) say "  preflight: the control arm t carries a preload variable"; PRE_OK=0;; esac
case "$(arm_env B x)" in *PREFETCH*|*NET_TWIN*|*NET_DEV*) say "  preflight: the blind arm b carries a preload, a twin or a port variable"; PRE_OK=0;; esac
# added 12-09: c is b + the preload u carries (and nothing else); d is c + the gate's switch and its two settings; neither names a twin or a port
DIFF_BC=$(comm -3 <(arm_env B x | tr ' ' '\n' | sort) <(arm_env C x | tr ' ' '\n' | sort) | tr -d '\t' | sort | tr '\n' ' ')
[ "$DIFF_BC" = "$(echo $PF_ENV | tr ' ' '\n' | sort | tr '\n' ' ')" ] || { say "  preflight: b and c differ in '$DIFF_BC'"; PRE_OK=0; }
DIFF_CD=$(comm -3 <(arm_env C x | tr ' ' '\n' | sort) <(arm_env D x | tr ' ' '\n' | sort) | tr -d '\t' | tr '\n' ' ')
[ "$DIFF_CD" = "RLKV_PREFETCH_FIT_FRAC=0.8 RLKV_PREFETCH_NET_SELF_GATE=deadline RLKV_PREFETCH_RATE_WINDOW_S=60 " ] || { say "  preflight: c and d differ in '$DIFF_CD'"; PRE_OK=0; }
case "$(arm_env C x) $(arm_env D x)" in *NET_TWIN*|*NET_DEV*|*TWIN_GATE*) say "  preflight: arm c or d carries a twin or a port variable"; PRE_OK=0;; esac
# added 12-10 (T284): no arm above carries a variable of the lookup (its banners follow its variables: without one, nothing is
# announced); p, q and r announce what u / c / u announce plus the lookup's banners; p is u + the lookup's switch(es) and nothing
# else, q is c + the same, r is p + the skip and the gate's two settings
for K in T U V B C D K N A; do
  case "$(arm_env $K preflight)" in *BATCH_LOOKUP*|*LOOKUP_SKIP*) say "  preflight: arm $K carries a variable of the lookup"; PRE_OK=0;; esac
done
for K in P Q R Y; do
  E=$(arm_env $K preflight); OUT=$(banners "$E")
  # the arrival lookup in one exchange (at the control port beside the remote URL) | the admission-time lookup too | the lookup skip on the twin's flag
  case $K in P|Q|Y) WANT_L="1 $SCHED_BATCH 0";; R) WANT_L="1 $SCHED_BATCH 1";; esac
  GOT_L="$(has "PREFETCH NET BATCH LOOKUP ACTIVE timeout_ms=300 ctl=$KV_HOST:$KV_CTL ") $(has "SCHED NET BATCH LOOKUP ACTIVE timeout_ms=300 ctl=$KV_HOST:$KV_CTL ") $(has "PREFETCH NET LOOKUP SKIP ACTIVE src=twin fit_frac=0.80 ")"
  BAD_L=$(echo "$OUT" | grep -cE "(PREFETCH|SCHED) NET (BATCH LOOKUP|LOOKUP SKIP) NOT ACTIVE")
  [ "$GOT_L" = "$WANT_L" ] && [ "$BAD_L" = 0 ] || { say "  preflight $K: the lookup's banners (arrival in one exchange, admission too, skip) want '$WANT_L' got '$GOT_L'; NOT ACTIVE banners: $BAD_L"; PRE_OK=0; }
  case $K in P|R) WANT="1 1 1 1 1 1 0 0 1 0 0";; Q) WANT="1 0 0 1 1 1 0 0 1 1 0";; Y) WANT="1 1 1 1 1 1 1 0 1 0 0";; esac          # u's banners (p, r), c's (q) and v's (y), column for column
  GOT="$(has "SCHED NET TIER ACTIVE") $(has "busy flag /sys/class/net/$GPU_IF") $(has "SCHED NET TWIN ACTIVE mode=flag") $(has "SCHED RULE ACTIVE") $(has "PREFETCH AT ARRIVAL ACTIVE.*pinned at most 2.0 GB of the 4 GB tier") $(has "PREFETCH NET ACTIVE") $(has "PREFETCH NET TWIN GATE ACTIVE mode=deadline") $(has "PREFETCH NET TWIN GATE ACTIVE mode=skip") $(has "PREFETCH CPU ROOM ACTIVE hold_s=30") $(has "SCHED NET SELF FLAG ACTIVE k=2 frac=0.50 quiet_mbps=$QUIET_MBPS probe_s=15 ") $(has "PREFETCH NET SELF GATE ACTIVE mode=deadline")"
  BAD=$(echo "$OUT" | grep -cE "PREFETCH NET (TWIN GATE |SELF GATE )?NOT ACTIVE|PREFETCH AT ARRIVAL INERT|SCHED NET TWIN NOT ACTIVE|SCHED NET SELF FLAG NOT ACTIVE|PREFETCH (LEVERS|RATE RULE|OUTCOME GATE|DRIVE GATE|WHOLE HIT|DEFER) [A-Zv0-9 ]*ACTIVE|SCHED OFFLINE ESTIMATE ACTIVE|SCHED COIN MODE ACTIVE")
  RC=$(remote_of "$E")
  say "  preflight $K: the banners of the arm it extends want '$WANT' got '$GOT'; banners that must be absent: $BAD; the lookup's banners '$GOT_L'; LMCache config = $RC"
  [ "$GOT" = "$WANT" ] && [ "$BAD" = 0 ] || PRE_OK=0
  [ "$(has "SCHED CPU PART COUNTED ON EVERY RANK")" = "$EVERY_RANK" ] || { say "  preflight $K: the every-rank banner is not $EVERY_RANK"; PRE_OK=0; }
  case "$RC" in "lm://$KV_HOST:$KV_PORT None "*) case "$RC" in *" $K_TOKENS") PRE_OK=0;; esac;; *) say "  preflight $K: the remote tier is not the only tier below CPU memory"; PRE_OK=0;; esac
done
DIFF_UP=$(comm -3 <(arm_env U x | tr ' ' '\n' | sort) <(arm_env P x | tr ' ' '\n' | sort) | tr -d '\t' | tr '\n' ' ')
DIFF_CQ=$(comm -3 <(arm_env C x | tr ' ' '\n' | sort) <(arm_env Q x | tr ' ' '\n' | sort) | tr -d '\t' | tr '\n' ' ')
DIFF_PR=$(comm -3 <(arm_env P x | tr ' ' '\n' | sort) <(arm_env R x | tr ' ' '\n' | sort) | tr -d '\t' | tr '\n' ' ')
WANT_UP="$(echo $LOOKUP_ENV | tr ' ' '\n' | sort | tr '\n' ' ')"
[ "$DIFF_UP" = "$WANT_UP" ] || { say "  preflight: u and p differ in '$DIFF_UP'"; PRE_OK=0; }
[ "$DIFF_CQ" = "$WANT_UP" ] || { say "  preflight: c and q differ in '$DIFF_CQ'"; PRE_OK=0; }
[ "$DIFF_PR" = "RLKV_PREFETCH_FIT_FRAC=0.8 RLKV_PREFETCH_NET_LOOKUP_SKIP=1 RLKV_PREFETCH_RATE_WINDOW_S=60 " ] || { say "  preflight: p and r differ in '$DIFF_PR'"; PRE_OK=0; }
case "$(arm_env Q x)" in *NET_TWIN*|*NET_DEV*|*TWIN_GATE*) say "  preflight: arm q carries a twin or a port variable"; PRE_OK=0;; esac
DIFF_VY=$(comm -3 <(arm_env V x | tr ' ' '\n' | sort) <(arm_env Y x | tr ' ' '\n' | sort) | tr -d '\t' | tr '\n' ' ')
[ "$DIFF_VY" = "$WANT_UP" ] || { say "  preflight: v and y differ in '$DIFF_VY'"; PRE_OK=0; }
[ "$PRE_OK" = 1 ] || { say "ABORT: the treatment preflight FAILED -- an arm would not run as its name says"; exit 1; }
say "treatment preflight PASSED (t: decision 1 + the twin; u: + the remote preload; v: + the deadline gate; b: decision 1 with the flag from its own loads; c: b + the remote preload; d: c + the deadline gate on the host's own measurements; k: u + the skip gate; n / a: no hook decision; all: remote lm://$KV_HOST:$KV_PORT, no local disk)"
say "  the lookup's arms (T284, run only when named): p: u + the arrival lookup in one exchange; q: c + the same; r: p + the lookup skip on the twin's flag; y: v + the arrival lookup in one exchange; the admission-time lookup in one exchange too: $SCHED_BATCH"
# T284: an arm whose lookups use the batched query needs a cache server that ANSWERS it (one started before 12-10 does not, and every
# lookup would fall back to LMCache's per-key path: the arm would be its twin under the fix's name). Asked before the cell's engine
# starts; a refusal is not retried -- the user restarts the cache server (the sudo step) and the session is resumed.
lookup_server_ok() { # ARM KIND -> 0 when the kind needs no batched query, or the server answers it
  case "$2" in P|Q|R|Y|H|I|M|X|Z|J|S|W|E|L) ;; *) return 0;; esac              # (T285: h and i batch their arrival lookup too)
  ctl exists >> "$LOG" 2>&1 && return 0
  say "ABORT $1: the KV server at $KV_HOST:$KV_CTL does not answer the batched existence query (EXISTS on its control port) -- it was started before the query existed; the user restarts it (sudo bash experiments/network_tier/setup_twin_topology.sh cache-server memory [CAP_GB] | disk <dir> <cap-gb>), then this session is resumed; $1 is not run"
  return 1
}

# ---- T286 (12-11): the arms whose remote fetches WAIT for pinned room announce what the arm each extends announces, plus the wait's
# banner; each differs from that arm in the wait's switch ONLY; no other arm carries the switch
ROOM_KINDS="M X Z J"
for K in $ROOM_KINDS; do
  E=$(arm_env $K preflight); OUT=$(banners "$E"); RC=$(remote_of "$E")
  # p's (m), q's (x), h's (z) and i's (j) columns: the eleven of every arm, then the twin's gate in fit mode | the gate without the twin in fit mode
  case $K in M) WANT="1 1 1 1 1 1 0 0 1 0 0 0 0";; X) WANT="1 0 0 1 1 1 0 0 1 1 0 0 0";; Z) WANT="1 1 1 1 1 1 0 0 1 0 0 1 0";; J) WANT="1 0 0 1 1 1 0 0 1 1 0 0 1";; esac
  GOT="$(has "SCHED NET TIER ACTIVE") $(has "busy flag /sys/class/net/$GPU_IF") $(has "SCHED NET TWIN ACTIVE mode=flag") $(has "SCHED RULE ACTIVE") $(has "PREFETCH AT ARRIVAL ACTIVE.*pinned at most 2.0 GB of the 4 GB tier") $(has "PREFETCH NET ACTIVE") $(has "PREFETCH NET TWIN GATE ACTIVE mode=deadline") $(has "PREFETCH NET TWIN GATE ACTIVE mode=skip") $(has "PREFETCH CPU ROOM ACTIVE hold_s=30") $(has "SCHED NET SELF FLAG ACTIVE k=2 frac=0.50 quiet_mbps=$QUIET_MBPS probe_s=15 ") $(has "PREFETCH NET SELF GATE ACTIVE mode=deadline") $(has "PREFETCH NET TWIN GATE ACTIVE mode=fit -- decision 2 fetches what fits") $(has "PREFETCH NET SELF GATE ACTIVE mode=fit -- decision 2 fetches what fits")"
  # the wait for pinned room, 30 s at most | the arrival lookup in one exchange (every one of these arms carries it)
  GOT_R="$(has "PREFETCH NET ROOM WAIT ACTIVE max_s=30 ") $(has "PREFETCH NET BATCH LOOKUP ACTIVE timeout_ms=300 ctl=$KV_HOST:$KV_CTL ")"
  BAD=$(echo "$OUT" | grep -cE "PREFETCH NET (TWIN GATE |SELF GATE |ROOM WAIT |BATCH LOOKUP |LOOKUP SKIP )?NOT ACTIVE|PREFETCH AT ARRIVAL INERT|SCHED NET TWIN NOT ACTIVE|SCHED NET SELF FLAG NOT ACTIVE|PREFETCH (LEVERS|RATE RULE|OUTCOME GATE|DRIVE GATE|WHOLE HIT|DEFER|JUST IN TIME) [A-Zv0-9 ]*ACTIVE|SCHED OFFLINE ESTIMATE ACTIVE|SCHED COIN MODE ACTIVE")
  say "  preflight $K: the banners of the arm it extends want '$WANT' got '$GOT'; the wait for pinned room and the lookup in one exchange want '1 1' got '$GOT_R'; banners that must be absent: $BAD; LMCache config = $RC"
  [ "$GOT" = "$WANT" ] && [ "$GOT_R" = "1 1" ] && [ "$BAD" = 0 ] || PRE_OK=0
  [ "$(has "SCHED CPU PART COUNTED ON EVERY RANK")" = "$EVERY_RANK" ] || { say "  preflight $K: the every-rank banner is not $EVERY_RANK"; PRE_OK=0; }
  case "$RC" in "lm://$KV_HOST:$KV_PORT None "*) case "$RC" in *" $K_TOKENS") PRE_OK=0;; esac;; *) say "  preflight $K: the remote tier is not the only tier below CPU memory"; PRE_OK=0;; esac
done
for PAIR in "P M" "Q X" "H Z" "I J"; do
  RA=${PAIR% *}; RB=${PAIR#* }
  DIFF_R=$(comm -3 <(arm_env $RA x | tr ' ' '\n' | sort) <(arm_env $RB x | tr ' ' '\n' | sort) | tr -d '\t' | tr '\n' ' ')
  [ "$DIFF_R" = "$ROOM_ENV " ] || { say "  preflight: $RA and $RB differ in '$DIFF_R' (want the wait's switch alone)"; PRE_OK=0; }
done
case "$(arm_env X x) $(arm_env J x)" in *NET_TWIN*|*NET_DEV*|*TWIN_GATE*) say "  preflight: arm x or j carries a twin or a port variable"; PRE_OK=0;; esac
for K in T U V B C D K N A P Q R Y F G H I; do
  case "$(arm_env $K preflight)" in *ROOM_WAIT*) say "  preflight: arm $K carries the wait's switch"; PRE_OK=0;; esac
done
[ "$PRE_OK" = 1 ] || { say "ABORT: the treatment preflight FAILED for the arms that wait for pinned room -- an arm would not run as its name says"; exit 1; }
say "  the arms whose remote fetches wait for pinned room (T286, run only when named): m: p + the wait; x: q + the wait; z: h + the wait; j: i + the wait"

# ---- T288 (12-11): decision 2 as on the local tier. s and w announce what m and x announce plus the ADMISSION-time lookup in one
# exchange; e and l what z and j announce plus that lookup and the fit's tail. Each differs from the arm it extends in those
# switches ONLY; the pair of a row (s e, w l) differs in decision 2 only (the gate in fit mode, its two settings, the tail); no
# other arm carries the tail
PORT_KINDS="S W E L"
for K in $PORT_KINDS; do
  E=$(arm_env $K preflight); OUT=$(banners "$E"); RC=$(remote_of "$E")
  # m's (s), x's (w), z's (e) and j's (l) columns: the eleven of every arm, then the twin's gate in fit mode | the gate without the twin in fit mode
  case $K in S) WANT="1 1 1 1 1 1 0 0 1 0 0 0 0"; WANT_P="1 1 1 0";; W) WANT="1 0 0 1 1 1 0 0 1 1 0 0 0"; WANT_P="1 1 1 0";; E) WANT="1 1 1 1 1 1 0 0 1 0 0 1 0"; WANT_P="1 1 1 1";; L) WANT="1 0 0 1 1 1 0 0 1 1 0 0 1"; WANT_P="1 1 1 1";; esac
  GOT="$(has "SCHED NET TIER ACTIVE") $(has "busy flag /sys/class/net/$GPU_IF") $(has "SCHED NET TWIN ACTIVE mode=flag") $(has "SCHED RULE ACTIVE") $(has "PREFETCH AT ARRIVAL ACTIVE.*pinned at most 2.0 GB of the 4 GB tier") $(has "PREFETCH NET ACTIVE") $(has "PREFETCH NET TWIN GATE ACTIVE mode=deadline") $(has "PREFETCH NET TWIN GATE ACTIVE mode=skip") $(has "PREFETCH CPU ROOM ACTIVE hold_s=30") $(has "SCHED NET SELF FLAG ACTIVE k=2 frac=0.50 quiet_mbps=$QUIET_MBPS probe_s=15 ") $(has "PREFETCH NET SELF GATE ACTIVE mode=deadline") $(has "PREFETCH NET TWIN GATE ACTIVE mode=fit -- decision 2 fetches what fits") $(has "PREFETCH NET SELF GATE ACTIVE mode=fit -- decision 2 fetches what fits")"
  # the wait for pinned room | the arrival lookup in one exchange | the admission-time lookup in one exchange | the fit's tail (e, l only)
  GOT_P="$(has "PREFETCH NET ROOM WAIT ACTIVE max_s=30 ") $(has "RLKV: PREFETCH NET BATCH LOOKUP ACTIVE timeout_ms=300 ctl=$KV_HOST:$KV_CTL ") $(has "RLKV: SCHED NET BATCH LOOKUP ACTIVE timeout_ms=300 ctl=$KV_HOST:$KV_CTL ") $(has "PREFETCH NET FIT TAIL ACTIVE")"
  BAD=$(echo "$OUT" | grep -cE "PREFETCH NET (TWIN GATE |SELF GATE |ROOM WAIT |BATCH LOOKUP |LOOKUP SKIP |FIT TAIL )?NOT ACTIVE|SCHED NET BATCH LOOKUP NOT ACTIVE|PREFETCH AT ARRIVAL INERT|SCHED NET TWIN NOT ACTIVE|SCHED NET SELF FLAG NOT ACTIVE|PREFETCH (LEVERS|RATE RULE|OUTCOME GATE|DRIVE GATE|WHOLE HIT|DEFER|JUST IN TIME) [A-Zv0-9 ]*ACTIVE|SCHED OFFLINE ESTIMATE ACTIVE|SCHED COIN MODE ACTIVE")
  say "  preflight $K: the banners of the arm it extends want '$WANT' got '$GOT'; the wait for room, the two lookups in one exchange and the fit's tail want '$WANT_P' got '$GOT_P'; banners that must be absent: $BAD; LMCache config = $RC"
  [ "$GOT" = "$WANT" ] && [ "$GOT_P" = "$WANT_P" ] && [ "$BAD" = 0 ] || PRE_OK=0
  [ "$(has "SCHED CPU PART COUNTED ON EVERY RANK")" = "$EVERY_RANK" ] || { say "  preflight $K: the every-rank banner is not $EVERY_RANK"; PRE_OK=0; }
  case "$RC" in "lm://$KV_HOST:$KV_PORT None "*) case "$RC" in *" $K_TOKENS") PRE_OK=0;; esac;; *) say "  preflight $K: the remote tier is not the only tier below CPU memory"; PRE_OK=0;; esac
done
for PAIR in "M S" "X W" "Z E" "J L"; do
  RA=${PAIR% *}; RB=${PAIR#* }
  case $RB in S|W) WANT_D="${ADM_ENV:+$ADM_ENV }";; *) WANT_D="$TAIL_ENV ${ADM_ENV:+$ADM_ENV }";; esac
  DIFF_P=$(comm -3 <(arm_env $RA x | tr ' ' '\n' | sort) <(arm_env $RB x | tr ' ' '\n' | sort) | tr -d '\t' | tr '\n' ' ')
  [ "$DIFF_P" = "$WANT_D" ] || { say "  preflight: $RA and $RB differ in '$DIFF_P' (want '$WANT_D')"; PRE_OK=0; }
done
for PAIR in "S E|RLKV_PREFETCH_NET_TWIN_GATE=fit" "W L|RLKV_PREFETCH_NET_SELF_GATE=fit"; do            # a row's pair: decision 2 alone
  RA=${PAIR%% *}; RB=${PAIR#* }; RB=${RB%%|*}
  WANT_D=$(echo "${PAIR#*|} $GATE_ENV $TAIL_ENV" | tr ' ' '\n' | sort | tr '\n' ' ')
  DIFF_P=$(comm -3 <(arm_env $RA x | tr ' ' '\n' | sort) <(arm_env $RB x | tr ' ' '\n' | sort) | tr -d '\t' | tr '\n' ' ')
  [ "$DIFF_P" = "$WANT_D" ] || { say "  preflight: $RA and $RB differ in '$DIFF_P' (want decision 2 alone: '$WANT_D')"; PRE_OK=0; }
done
case "$(arm_env W x) $(arm_env L x)" in *NET_TWIN*|*NET_DEV*|*TWIN_GATE*) say "  preflight: arm w or l carries a twin or a port variable"; PRE_OK=0;; esac
for K in T U V B C D K N A P Q R Y F G H I M X Z J S W; do
  case "$(arm_env $K preflight)" in *FIT_TAIL*) say "  preflight: arm $K carries the tail's switch"; PRE_OK=0;; esac
done
[ "$PRE_OK" = 1 ] || { say "ABORT: the treatment preflight FAILED for the arms of decision 2 as on the local tier -- an arm would not run as its name says"; exit 1; }
say "  decision 2 as on the local tier (T288, run only when named): s: m + the admission-time lookup in one exchange; w: x + the same; e: z + the same + the fit's tail; l: j + the same two"

# ---- T289 (12-12): the twin and the host's own rate. so announces what s announces and eo what e announces, plus the own rate's
# banner; each differs from that arm in the one switch ONLY; so and eo differ in decision 2 only, as s and e do; no other arm carries
# the switch
OWN_KINDS="SO EO"
for K in $OWN_KINDS; do
  E=$(arm_env $K preflight); OUT=$(banners "$E"); RC=$(remote_of "$E")
  # s's (so) and e's (eo) columns, as above, then the own rate's banner
  case $K in SO) WANT="1 1 1 1 1 1 0 0 1 0 0 0 0"; WANT_P="1 1 1 0 1";; EO) WANT="1 1 1 1 1 1 0 0 1 0 0 1 0"; WANT_P="1 1 1 1 1";; esac
  GOT="$(has "SCHED NET TIER ACTIVE") $(has "busy flag /sys/class/net/$GPU_IF") $(has "SCHED NET TWIN ACTIVE mode=flag") $(has "SCHED RULE ACTIVE") $(has "PREFETCH AT ARRIVAL ACTIVE.*pinned at most 2.0 GB of the 4 GB tier") $(has "PREFETCH NET ACTIVE") $(has "PREFETCH NET TWIN GATE ACTIVE mode=deadline") $(has "PREFETCH NET TWIN GATE ACTIVE mode=skip") $(has "PREFETCH CPU ROOM ACTIVE hold_s=30") $(has "SCHED NET SELF FLAG ACTIVE k=2 frac=0.50 quiet_mbps=$QUIET_MBPS probe_s=15 ") $(has "PREFETCH NET SELF GATE ACTIVE mode=deadline") $(has "PREFETCH NET TWIN GATE ACTIVE mode=fit -- decision 2 fetches what fits") $(has "PREFETCH NET SELF GATE ACTIVE mode=fit -- decision 2 fetches what fits")"
  # the wait for pinned room | the arrival lookup in one exchange | the admission-time lookup in one exchange | the fit's tail (eo only) | the own rate
  GOT_P="$(has "PREFETCH NET ROOM WAIT ACTIVE max_s=30 ") $(has "RLKV: PREFETCH NET BATCH LOOKUP ACTIVE timeout_ms=300 ctl=$KV_HOST:$KV_CTL ") $(has "RLKV: SCHED NET BATCH LOOKUP ACTIVE timeout_ms=300 ctl=$KV_HOST:$KV_CTL ") $(has "PREFETCH NET FIT TAIL ACTIVE") $(has "SCHED NET TWIN AND OWN RATE ACTIVE window_s=30 min_reads=2 quiet_mbps=$QUIET_MBPS ")"
  BAD=$(echo "$OUT" | grep -cE "PREFETCH NET (TWIN GATE |SELF GATE |ROOM WAIT |BATCH LOOKUP |LOOKUP SKIP |FIT TAIL )?NOT ACTIVE|SCHED NET BATCH LOOKUP NOT ACTIVE|PREFETCH AT ARRIVAL INERT|SCHED NET TWIN (AND OWN RATE )?NOT ACTIVE|SCHED NET SELF FLAG NOT ACTIVE|PREFETCH (LEVERS|RATE RULE|OUTCOME GATE|DRIVE GATE|WHOLE HIT|DEFER|JUST IN TIME) [A-Zv0-9 ]*ACTIVE|SCHED OFFLINE ESTIMATE ACTIVE|SCHED COIN MODE ACTIVE")
  say "  preflight $K: the banners of the arm it extends want '$WANT' got '$GOT'; the wait for room, the two lookups in one exchange, the fit's tail and the own rate want '$WANT_P' got '$GOT_P'; banners that must be absent: $BAD; LMCache config = $RC"
  [ "$GOT" = "$WANT" ] && [ "$GOT_P" = "$WANT_P" ] && [ "$BAD" = 0 ] || PRE_OK=0
  [ "$(has "SCHED CPU PART COUNTED ON EVERY RANK")" = "$EVERY_RANK" ] || { say "  preflight $K: the every-rank banner is not $EVERY_RANK"; PRE_OK=0; }
  case "$RC" in "lm://$KV_HOST:$KV_PORT None "*) case "$RC" in *" $K_TOKENS") PRE_OK=0;; esac;; *) say "  preflight $K: the remote tier is not the only tier below CPU memory"; PRE_OK=0;; esac
done
for PAIR in "S SO" "E EO"; do
  RA=${PAIR% *}; RB=${PAIR#* }
  DIFF_O=$(comm -3 <(arm_env $RA x | tr ' ' '\n' | sort) <(arm_env $RB x | tr ' ' '\n' | sort) | tr -d '\t' | tr '\n' ' ')
  [ "$DIFF_O" = "$OWN_ENV " ] || { say "  preflight: $RA and $RB differ in '$DIFF_O' (want the own rate's switch alone)"; PRE_OK=0; }
done
WANT_O=$(echo "RLKV_PREFETCH_NET_TWIN_GATE=fit $GATE_ENV $TAIL_ENV" | tr ' ' '\n' | sort | tr '\n' ' ')
DIFF_O=$(comm -3 <(arm_env SO x | tr ' ' '\n' | sort) <(arm_env EO x | tr ' ' '\n' | sort) | tr -d '\t' | tr '\n' ' ')
[ "$DIFF_O" = "$WANT_O" ] || { say "  preflight: SO and EO differ in '$DIFF_O' (want decision 2 alone: '$WANT_O')"; PRE_OK=0; }
for K in T U V B C D K N A P Q R Y F G H I M X Z J S W E L; do
  case "$(arm_env $K preflight)" in *NET_TWIN_OWN*) say "  preflight: arm $K carries the own rate's switch"; PRE_OK=0;; esac
done
[ "$PRE_OK" = 1 ] || { say "ABORT: the treatment preflight FAILED for the arms of the twin and the host's own rate -- an arm would not run as its name says"; exit 1; }
say "  the twin and the host's own rate (T289, run only when named): so: s + the slower of the twin's view and the host's own fresh rate; eo: e + the same"

# ---- 12-17: busy when either says so. sb announces what s announces and eb what e announces, plus the banner of the two flags; each
# differs from that arm in the one switch ONLY, carries neither the own rate's switch nor the self flag's, and no other arm carries its switch
EITHER_KINDS="SB EB"
for K in $EITHER_KINDS; do
  E=$(arm_env $K preflight); OUT=$(banners "$E"); RC=$(remote_of "$E")
  case $K in SB) WANT="1 1 1 1 1 0 1 1 1 0 1";; EB) WANT="1 1 1 1 1 1 1 1 1 1 1";; esac
  GOT="$(has "SCHED NET TIER ACTIVE") $(has "SCHED NET TWIN ACTIVE mode=flag") $(has "SCHED RULE ACTIVE") $(has "PREFETCH NET ACTIVE") $(has "PREFETCH CPU ROOM ACTIVE hold_s=30") $(has "PREFETCH NET TWIN GATE ACTIVE mode=fit -- decision 2 fetches what fits") $(has "PREFETCH NET ROOM WAIT ACTIVE max_s=30 ") $(has "RLKV: PREFETCH NET BATCH LOOKUP ACTIVE timeout_ms=300 ctl=$KV_HOST:$KV_CTL ") $(has "RLKV: SCHED NET BATCH LOOKUP ACTIVE timeout_ms=300 ctl=$KV_HOST:$KV_CTL ") $(has "PREFETCH NET FIT TAIL ACTIVE") $(has "SCHED NET TWIN OR OWN FLAG ACTIVE k=2 frac=0.50 quiet_mbps=$QUIET_MBPS probe_s=15 ")"
  BAD=$(echo "$OUT" | grep -cE "NOT ACTIVE|PREFETCH AT ARRIVAL INERT|SCHED NET TWIN AND OWN RATE|SCHED NET SELF FLAG|PREFETCH NET SELF GATE|SCHED OFFLINE ESTIMATE ACTIVE|SCHED COIN MODE ACTIVE")
  say "  preflight $K: the banners of the arm it extends and of the two flags want '$WANT' got '$GOT'; banners that must be absent: $BAD; LMCache config = $RC"
  [ "$GOT" = "$WANT" ] && [ "$BAD" = 0 ] || PRE_OK=0
  case "$RC" in "lm://$KV_HOST:$KV_PORT None "*) case "$RC" in *" $K_TOKENS") PRE_OK=0;; esac;; *) say "  preflight $K: the remote tier is not the only tier below CPU memory"; PRE_OK=0;; esac
done
for PAIR in "S SB" "E EB"; do
  RA=${PAIR% *}; RB=${PAIR#* }
  DIFF_E=$(comm -3 <(arm_env $RA x | tr ' ' '\n' | sort) <(arm_env $RB x | tr ' ' '\n' | sort) | tr -d '\t' | tr '\n' ' ')
  [ "$DIFF_E" = "$EITHER_ENV " ] || { say "  preflight: $RA and $RB differ in '$DIFF_E' (want the two flags' switch alone)"; PRE_OK=0; }
done
for K in T U V B C D K N A P Q R Y F G H I M X Z J S W E L SO EO; do
  case "$(arm_env $K preflight)" in *NET_TWIN_OR_SELF*) say "  preflight: arm $K carries the two flags' switch"; PRE_OK=0;; esac
done
[ "$PRE_OK" = 1 ] || { say "ABORT: the treatment preflight FAILED for the arms of the two busy flags -- an arm would not run as its name says"; exit 1; }
say "  busy when either says so (run only when named): sb: s, eb: e, each + the rule's own busy flag beside the twin's"

# ---- T285 (12-10): the fit's arms announce what their names say -- f what v announces and g what d announces, with the gate's
# banner in FIT mode in the deadline banner's place; each differs from the arm it changes in the gate's mode ONLY
FIT_KINDS="F G H I"
for K in $FIT_KINDS; do
  E=$(arm_env $K preflight); OUT=$(banners "$E"); RC=$(remote_of "$E")
  # v's (f, h) and d's (g) eleven columns, then: the twin's gate in fit mode | the gate without the twin in fit mode
  case $K in F|H) WANT="1 1 1 1 1 1 0 0 1 0 0 1 0";; G|I) WANT="1 0 0 1 1 1 0 0 1 1 0 0 1";; esac
  GOT="$(has "SCHED NET TIER ACTIVE") $(has "busy flag /sys/class/net/$GPU_IF") $(has "SCHED NET TWIN ACTIVE mode=flag") $(has "SCHED RULE ACTIVE") $(has "PREFETCH AT ARRIVAL ACTIVE.*pinned at most 2.0 GB of the 4 GB tier") $(has "PREFETCH NET ACTIVE") $(has "PREFETCH NET TWIN GATE ACTIVE mode=deadline") $(has "PREFETCH NET TWIN GATE ACTIVE mode=skip") $(has "PREFETCH CPU ROOM ACTIVE hold_s=30") $(has "SCHED NET SELF FLAG ACTIVE k=2 frac=0.50 quiet_mbps=$QUIET_MBPS probe_s=15 ") $(has "PREFETCH NET SELF GATE ACTIVE mode=deadline") $(has "PREFETCH NET TWIN GATE ACTIVE mode=fit -- decision 2 fetches what fits.*fits 0.80 of the request's predicted wait") $(has "PREFETCH NET SELF GATE ACTIVE mode=fit -- decision 2 fetches what fits.*fits 0.80 of the request's predicted wait")"
  BAD=$(echo "$OUT" | grep -cE "PREFETCH NET (TWIN GATE |SELF GATE )?NOT ACTIVE|PREFETCH AT ARRIVAL INERT|SCHED NET TWIN NOT ACTIVE|SCHED NET SELF FLAG NOT ACTIVE|PREFETCH (LEVERS|RATE RULE|OUTCOME GATE|DRIVE GATE|WHOLE HIT|DEFER) [A-Zv0-9 ]*ACTIVE|SCHED OFFLINE ESTIMATE ACTIVE|SCHED COIN MODE ACTIVE")
  say "  preflight $K: the banners of the arm it changes, then the twin's gate in fit mode, the gate without the twin in fit mode: want '$WANT' got '$GOT'; banners that must be absent: $BAD; LMCache config = $RC"
  [ "$GOT" = "$WANT" ] && [ "$BAD" = 0 ] || PRE_OK=0
  [ "$(has "SCHED CPU PART COUNTED ON EVERY RANK")" = "$EVERY_RANK" ] || { say "  preflight $K: the every-rank banner is not $EVERY_RANK"; PRE_OK=0; }
  case "$RC" in "lm://$KV_HOST:$KV_PORT None "*) case "$RC" in *" $K_TOKENS") PRE_OK=0;; esac;; *) say "  preflight $K: the remote tier is not the only tier below CPU memory"; PRE_OK=0;; esac
done
DIFF_VF=$(comm -3 <(arm_env V x | tr ' ' '\n' | sort) <(arm_env F x | tr ' ' '\n' | sort) | tr -d '\t' | tr '\n' ' ')
[ "$DIFF_VF" = "RLKV_PREFETCH_NET_TWIN_GATE=deadline RLKV_PREFETCH_NET_TWIN_GATE=fit " ] || { say "  preflight: v and f differ in '$DIFF_VF'"; PRE_OK=0; }
DIFF_DG=$(comm -3 <(arm_env D x | tr ' ' '\n' | sort) <(arm_env G x | tr ' ' '\n' | sort) | tr -d '\t' | tr '\n' ' ')
[ "$DIFF_DG" = "RLKV_PREFETCH_NET_SELF_GATE=deadline RLKV_PREFETCH_NET_SELF_GATE=fit " ] || { say "  preflight: d and g differ in '$DIFF_DG'"; PRE_OK=0; }
case "$(arm_env G x)" in *NET_TWIN*|*NET_DEV*|*TWIN_GATE*) say "  preflight: arm g carries a twin or a port variable"; PRE_OK=0;; esac
DIFF_FH=$(comm -3 <(arm_env F x | tr ' ' '\n' | sort) <(arm_env H x | tr ' ' '\n' | sort) | tr -d '\t' | tr '\n' ' ')
[ "$DIFF_FH" = "$(echo $LOOKUP_ENV | tr ' ' '\n' | sort | tr '\n' ' ')" ] || { say "  preflight: f and h differ in '$DIFF_FH'"; PRE_OK=0; }
DIFF_GI=$(comm -3 <(arm_env G x | tr ' ' '\n' | sort) <(arm_env I x | tr ' ' '\n' | sort) | tr -d '\t' | tr '\n' ' ')
[ "$DIFF_GI" = "$(echo $LOOKUP_ENV | tr ' ' '\n' | sort | tr '\n' ' ')" ] || { say "  preflight: g and i differ in '$DIFF_GI'"; PRE_OK=0; }
case "$(arm_env I x)" in *NET_TWIN*|*NET_DEV*|*TWIN_GATE*) say "  preflight: arm i carries a twin or a port variable"; PRE_OK=0;; esac
for K in H I; do
  OUT=$(banners "$(arm_env $K preflight)")
  [ "$(has "PREFETCH NET BATCH LOOKUP ACTIVE timeout_ms=300 ctl=$KV_HOST:$KV_CTL ")" = 1 ] || { say "  preflight $K: the arrival lookup in one exchange is not announced"; PRE_OK=0; }
done
for K in T U V B C D K N A; do
  case "$(arm_env $K preflight)" in *GATE=fit*) say "  preflight: arm $K carries the fit's mode"; PRE_OK=0;; esac
done
[ "$PRE_OK" = 1 ] || { say "ABORT: the treatment preflight FAILED for the fit's arms -- an arm would not run as its name says"; exit 1; }
say "  the fit's arms (T285, run only when named): f: v with the twin's gate in fit mode; g: d with the gate without the twin in fit mode; h: f + the arrival lookup in one exchange; i: g + the same"

hard_teardown() {
  tools/run/reap_engine.sh >> "$LOG" 2>&1 || true
  pkill -9 -f 'from multiprocessing.spawn' 2>/dev/null; sleep 10
  for i in $(seq 1 30); do [ "$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null | wc -l)" = 0 ] && return 0; sleep 10; done
  say "  WARNING: GPUs still busy after teardown -- refusing to start another engine"; return 1
}
lm_arm() { # ARM KIND NREQ SCHEDULE PHASE_REQS
  local ARM=$1 KIND=$2 NREQ=$3 SCHEDULE=$4 PH=$5 EXTRA TWF; EXTRA=$(arm_env "$2" "$1"); TWF=$(twin_file "$1")
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 30
  tools/run/reap_shm.sh >> "$LOG" 2>&1
  tools/run/cool_down.sh auto 1200 "$LOG"
  rm -f "logs/.effect_fail_${ARM}"
  # 12-30: a void marker left by an earlier attempt of this arm is removed at the arm's start. While it exists the GPU keeper and the drive
  # keeper do not judge the arm (they never judge again an attempt they voided), so a repeated arm ran without both guards.
  if [ -f "logs/.substrate_void_${ARM}" ]; then say "  $ARM: the void marker of an earlier attempt is removed -- the GPU keeper and the drive keeper judge this attempt"; rm -f "logs/.substrate_void_${ARM}"; fi
  .venv/bin/python hw_etiquette.py >> "$LOG" 2>&1 || { say "PREFLIGHT FAILED for $ARM"; return 1; }
  .venv/bin/python3 tools/run/check_mem_budget.py --cpu-gb "$LM_CPU_GB" --tp "$TP" >> "$LOG" 2>&1 || { say "MEM BUDGET REFUSED for $ARM"; return 1; }
  # an empty remote store before every arm: the server is CLEARED and must then report nothing stored
  ctl clear >> "$LOG" 2>&1 || { say "ABORT $ARM: the KV server did not clear"; return 1; }
  local S0; S0=$(ctl stats) || { say "ABORT $ARM: the KV server does not answer after the clear"; return 1; }
  echo "$S0" | python3 -c "import json,sys; d=json.load(sys.stdin); sys.exit(0 if d.get('keys') == 0 and d.get('bytes') == 0 else 1)" \
    || { say "ABORT $ARM: the KV server is not empty after the clear: $S0"; return 1; }
  echo "{\"when\": \"before\", \"stats\": $S0}" > "logs/kv_server_${ARM}.jsonl"
  traffic_off
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json" "logs/ttft_feed_${ARM}.jsonl" "logs/cotenant_${ARM}.log" "logs/cpu_busy_${ARM}.csv" \
        "logs/twin_mid_bytes_${ARM}.csv" "logs/twin_poller_${ARM}.jsonl" "logs/twin_traffic_${ARM}.jsonl" "logs/twin_decisions_${ARM}.log" "$TWF"
  # the twin's poller BEFORE the engine, in every arm (t, u, v and k read its file): its record must be fresh and ok
  python3 experiments/network_tier/twin_poller.py --api "$TWIN_API" --path "$TWIN_PATH" --out "$TWF" --log "logs/twin_poller_${ARM}.jsonl" > /dev/null 2>&1 &
  PL_PID=$!; sleep 4
  fresh_json "$TWF" ok 3 || { say "ABORT $ARM: the twin's state file $TWF is not fresh and ok ($(head -c 160 "$TWF" 2>/dev/null)) -- NDTwin is down? not retried"; touch "logs/.effect_fail_${ARM}"; stop_samplers; return 1; }
  ( echo "t,busy_pct" > "logs/cpu_busy_${ARM}.csv"; read -r _ U N S I W Q SQ ST _ < /proc/stat; PT=$((U+N+S+I+W+Q+SQ+ST)); PI=$((I+W))
    while sleep 5; do read -r _ U N S I W Q SQ ST _ < /proc/stat; T=$((U+N+S+I+W+Q+SQ+ST)); ID=$((I+W))
      [ "$T" -gt "$PT" ] && echo "$(date +%s),$(( 100 - 100 * (ID - PI) / (T - PT) ))" >> "logs/cpu_busy_${ARM}.csv"; PT=$T; PI=$ID; done ) &
  CS_PID=$!
  # the TRUE counters every 1 s: the middle link's port (rx = bytes from switch 3, the direction of a load) and the host's own port
  ( echo "t,mid_rx_bytes,mid_tx_bytes,own_rx_bytes,own_tx_bytes" > "logs/twin_mid_bytes_${ARM}.csv"
    while sleep 1; do echo "$(date +%s.%N | cut -c1-14),$(cat /sys/class/net/$MID_IF/statistics/rx_bytes),$(cat /sys/class/net/$MID_IF/statistics/tx_bytes),$(cat /sys/class/net/$GPU_IF/statistics/rx_bytes),$(cat /sys/class/net/$GPU_IF/statistics/tx_bytes)" >> "logs/twin_mid_bytes_${ARM}.csv"; done ) &
  MS_PID=$!
  # the traffic agent's switches during this arm, and the rule's decision lines with the time each one appeared
  tail -n 0 -F "$TRAFFIC_STATUS.events" > "logs/twin_traffic_${ARM}.jsonl" 2>/dev/null &
  TA_PID=$!
  local SL=logs/serve_lmcache_${ARM}.log
  : > "$SL"
  .venv/bin/python3 tools/analysis/analyze_twin_network.py --stamp "$SL" "logs/twin_decisions_${ARM}.log" > /dev/null 2>&1 &
  ST_PID=$!
  say "=== $ARM START (lmcache $LMV, remote lm://$KV_HOST:$KV_PORT, no disk tier, kind $KIND, $NREQ requests, schedule $SCHEDULE of $PH, $FLOWS flows, on/off $ONOFF s) ==="
  env PYTHONHASHSEED=0 LMCACHE_LOCAL_CPU=True LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB VLLM_USE_FLASHINFER_SAMPLER=0 \
    PYTHONPATH="$PWD/lmcache_hook" RLKV_SCHED_KEY=$ARM $EXTRA \
    nohup systemd-run --user --scope --quiet --unit=rlkv-t281-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
      .venv_lmcache/bin/vllm serve "$MODEL" --port $LM_PORT --max-model-len 8192 --gpu-memory-utilization 0.90 \
      --max-num-seqs $MNS --kv-cache-memory-bytes $KV_BYTES --tensor-parallel-size $TP --scheduling-policy priority \
      --kv-transfer-config '{"kv_connector":"LMCacheConnectorV1","kv_role":"kv_both"}' >> "$SL" 2>&1 &
  local SRV=$! LAST_SZ=0 STUCK=0
  for i in $(seq 1 150); do
    grep -q "Application startup complete" "$SL" 2>/dev/null && break
    local SZ; SZ=$(stat -c%s "$SL" 2>/dev/null || echo 0)
    if [ "$SZ" = "$LAST_SZ" ]; then STUCK=$((STUCK+1)); else STUCK=0; fi; LAST_SZ=$SZ
    [ "$STUCK" -ge 30 ] && { say "  $ARM: log frozen 5 min -> wedged"; break; }
    sleep 10
  done
  grep -q "Application startup complete" "$SL" || { stop_samplers; return 7; }
  say "$ARM engine up"
  RLKV_COTENANT_TWIN_FLOWS=$FLOWS RLKV_COTENANT_TWIN_ONOFF="$ONOFF" RLKV_COTENANT_TWIN_CMD=$TRAFFIC_CMD RLKV_COTENANT_TWIN_STATUS=$TRAFFIC_STATUS \
    bash tools/cotenants/cotenant_schedule.sh "$PWD/logs/ttft_feed_${ARM}.jsonl" "$PWD/logs/cotenant_${ARM}.log" /tmp/rlkv_t281_cotenant "$SCHEDULE" "$PH" 0 $(( $(nproc) - 4 )) &
  CT_PID=$!; say "  other-job driver pid $CT_PID: schedule $SCHEDULE, phases of $PH completions, $FLOWS flows on the middle link in the t and o phases"
  ( LAST=-1; ST=0; EDONE=0
    for i in $(seq 1 300); do sleep 300
      N=$(grep -c "200 OK" "$SL" 2>/dev/null || echo 0); NEXT=$(( (N / 300) * 300 ))
      if [ "${N:-0}" -ge 300 ] && [ "$NEXT" -gt "$EDONE" ]; then EDONE=$NEXT
        .venv/bin/python3 tools/guards/effect_gate.py "$ARM" --at "$EDONE" >> "$LOG" 2>&1 || { say "  EFFECT GATE FAILED on $ARM at $EDONE requests -- ending the arm (no retry)"; touch "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; }
        grep -q "RLKV FUSED COPY FIX ACTIVE" "$SL" 2>/dev/null || { say "  FUSED COPY FIX NOT ACTIVE on $ARM at $EDONE requests -- ending the arm (no retry)"; touch "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; }
        .venv/bin/python3 tools/analysis/analyze_network_preload.py --effect-live "$ARM" >> "$LOG" 2>&1 || { say "  THE MIDDLE LINK DOES NOT FOLLOW THE SCHEDULE on $ARM at $EDONE requests -- ending the arm (no retry)"; touch "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; }
      fi
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 3 ] && { say "  $ARM WEDGED"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi; LAST=$N
    done ) & local WD=$!
  env RLKV_SCHED_FILE=$PWD/data/sched/${SCHED}.json RLKV_CHECKPOINT_EVERY=200 RLKV_TTFT_FEED=$PWD/logs/ttft_feed_${ARM}.jsonl \
    MAX_NUM_SEQS=$MNS TENSOR_PARALLEL=$TP CONCURRENCY=$CONC_CAP RLKV_SCHED_KEY=$ARM $EXTRA \
    .venv/bin/python3 "${B}ient.py" --requests "$PWD/data/workload/$WL/requests.jsonl" \
      --base http://localhost:$LM_PORT --model "$MODEL" --rate 0.10 --burst 1 --concurrency $CONC_CAP --label lmcache --limit "$NREQ" \
      --out "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "$ARM client exit $?"
  kill -TERM "$CT_PID" 2>/dev/null; wait "$CT_PID" 2>/dev/null; CT_PID=""
  traffic_off; sleep 2
  stop_samplers; rm -f "$TWF"
  echo "{\"when\": \"after\", \"stats\": $(ctl stats 2>/dev/null || echo null)}" >> "logs/kv_server_${ARM}.jsonl"
  .venv/bin/python3 tools/analysis/analyze_network_preload.py --effect "$ARM" >> "$LOG" 2>&1 || { say "  $ARM: the middle link did not follow the schedule, the twin did not answer, or the preload did not act as the arm is named -- not banked"; touch "logs/.effect_fail_${ARM}"; }
  curl -s --max-time 30 "http://localhost:$LM_PORT/metrics" > "logs/metrics_${ARM}.prom" 2>/dev/null
  kill $WD 2>/dev/null; kill -TERM $SRV 2>/dev/null; sleep 20; hard_teardown
  local N; N=$(grep -c "200 OK" "$SL" 2>/dev/null || echo 0)
  [ "${N:-0}" -ge 300 ] && { .venv/bin/python3 tools/guards/effect_gate.py "$ARM" --at "$N" >> "$LOG" 2>&1 || { say "  EFFECT GATE FAILED on $ARM at the end ($N requests) -- not banked"; touch "logs/.effect_fail_${ARM}"; }; }
  grep -q "RLKV FUSED COPY FIX ACTIVE" "$SL" 2>/dev/null || { say "  $ARM: the fused-copy fix was not active -- not banked"; touch "logs/.effect_fail_${ARM}"; }
  [ -s "results/prefetch_ceiling/${ARM}.json" ]
}
lm_run() { # ARM KIND NREQ SCHEDULE PHASE_REQS
  [ -s "results/prefetch_ceiling/$1.json" ] && { say "$1 already banked -- skipping (resume)"; return 0; }
  for ATTEMPT in 1 2 3; do
    lm_arm "$@" && [ ! -f "logs/.effect_fail_$1" ] && { say "  BANKED $1"; return 0; }
    [ -f "logs/.effect_fail_$1" ] && { say "$1 EFFECT GATE FAILED -- not retried"; rm -f "logs/.effect_fail_$1"; hard_teardown; return 1; }
    say "$1 attempt $ATTEMPT failed; teardown then retry"
    hard_teardown || { say "$1 ABORTING: could not free the GPUs"; return 1; }
  done
  say "$1 GAVE UP after 3 attempts"; return 1
}

if [ "$MODE" = pilot ]; then
  NREQ=600; PH=150; SCHEDULE="q,t,o,q"; LIST="${LMP}vt_s16b4|T ${LMP}vu_s16b4|U ${LMP}vv_s16b4|V ${LMP}vb_s16b4|B"
else
  NREQ=2000; PH=200; SCHEDULE="q,t,q,o,q,t,q,o,q,o"; LIST="${LMP}vt_s16b4|T ${LMP}vu_s16b4|U ${LMP}vv_s16b4|V ${LMP}vb_s16b4|B ${LMP}vc_s16b4|C ${LMP}vd_s16b4|D ${LMP}vn_s16b4|N ${LMP}va_s16b4|A"
fi
[ "${RLKV_T281_SKIP_ARM:-0}" = 1 ] && LIST="$LIST ${LMP}vk_s16b4|K"      # only once the registration names the skip gate
# T285 (12-10): the fit's arms, only when named (letters of "f g h i"), after every cell above
for K in ${RLKV_T281_FIT_ARMS:-}; do
  case " $FIT_KINDS " in *" $(echo "$K" | tr a-z A-Z) "*) LIST="$LIST ${LMP}v${K}_s16b4|$(echo "$K" | tr a-z A-Z)";; *) say "ABORT: RLKV_T281_FIT_ARMS takes the letters $(echo $FIT_KINDS | tr A-Z a-z), not '$K'"; exit 1;; esac
done
# T284 (12-10): the lookup's arms, only when named (letters of "p q r y"), after every cell above; and RLKV_T281_ONLY_ARMS keeps only the
# named cells of the list, in the order it names them (so a pair runs side by side). Both unset: the list above, unchanged.
for K in ${RLKV_T281_LOOKUP_ARMS:-}; do
  case $K in p) LIST="$LIST ${LMP}vp_s16b4|P";; q) LIST="$LIST ${LMP}vq_s16b4|Q";; r) LIST="$LIST ${LMP}vr_s16b4|R";; y) LIST="$LIST ${LMP}vy_s16b4|Y";; *) say "ABORT: RLKV_T281_LOOKUP_ARMS takes the letters p q r y, not '$K'"; exit 1;; esac
done
if [ -n "${RLKV_T281_ONLY_ARMS:-}" ]; then
  KEPT=""
  for K in $RLKV_T281_ONLY_ARMS; do
    HIT=""; for C in $LIST; do [ "$C" = "${LMP}v${K}_s16b4|$(echo "$K" | tr a-z A-Z)" ] && HIT=$C; done
    [ -n "$HIT" ] || { say "ABORT: RLKV_T281_ONLY_ARMS names '$K', which is not a cell of this session's list ($(echo $LIST | tr ' ' '\n' | cut -d'|' -f2 | tr 'A-Z\n' 'a-z ')): p, q and r are in it only when RLKV_T281_LOOKUP_ARMS names them"; exit 1; }
    case " $KEPT " in *" $HIT "*) ;; *) KEPT="$KEPT $HIT";; esac
  done
  LIST=${KEPT# }
fi
[ "$ORDER" = reverse ] && LIST=$(echo $LIST | tr ' ' '\n' | tac | tr '\n' ' ')
say "T281 both decisions on the network tier, mode $MODE, session $SUFFIX ($ORDER): $(echo $LIST | tr ' ' '\n' | cut -d'|' -f1 | tr '\n' ' ')| $NREQ requests, schedule $SCHEDULE of $PH, workload $WL, quiet path rate $QUIET_MBPS MB/s, $FLOWS flows, on/off $ONOFF s, every-rank count in the preload arms $EVERY_RANK"
ARMS=""
for C in $LIST; do
  IFS='|' read -r ARM KIND <<< "$C"
  [ -f logs/T281_HOLD ] && { say "logs/T281_HOLD is set -- $ARM and the cells after it are not started"; break; }
  [ -f logs/ARM_ALERT ] && { say "logs/ARM_ALERT is set -- $ARM and the cells after it are not started: $(head -c 160 logs/ARM_ALERT)"; break; }
  # the drive keeper's hold file is NOT checked: it stops SSD-writer runs, and this experiment writes nothing to the tier drive
  say "cell $ARM: kind $KIND"
  lookup_server_ok "$ARM" "$KIND" || continue                # T284: p, q, r and y only against a cache server that answers the batched query
  lm_run "$ARM" "$KIND" "$NREQ" "$SCHEDULE" "$PH"; ARMS="$ARMS $ARM"
done
say "analysis"
if [ "$MODE" = pilot ]; then
  .venv/bin/python3 tools/analysis/analyze_network_preload.py --pilot "$LMP" >> "$LOG" 2>&1 || say "pilot summary PENDING -- tools/analysis/analyze_network_preload.py"
else
  .venv/bin/python3 tools/analysis/analyze_network_preload.py --session "$LMP" >> "$LOG" 2>&1 || say "analysis PENDING -- tools/analysis/analyze_network_preload.py"
fi
echo "=== T281 COMPLETE $MODE $SUFFIX ($ARMS) ===" >> "$LOG"
