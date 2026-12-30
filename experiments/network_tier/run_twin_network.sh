#!/bin/bash
# T280 -- THE NETWORK TIER WITH A TWIN: one session of load-or-recompute with the KV cache three switches away, the congestion on
# the MIDDLE link, which the engine's host cannot see from its own port. The topology, NDTwin, the cache and the traffic agent are
# the user's one sudo step (experiments/network_tier/setup_twin_topology.sh, once after each reboot). The engine is stage 1's
# (vLLM 0.27.1 + LMCache 0.5.4 + our hook, Llama-3.1-8B, TP 2, the CPU tier 4 GB a rank, NO local disk tier) with the remote tier
# at lm://10.78.0.2:65432. The other job is the middle link: the co-tenant driver's letters t (steadily busy) and o (on / off
# every 20 s), which steer the traffic agent through its control file. Registration (DRAFT until the pilot):
# docs/notes/twin_network_2026-12-07.md.
#
# ARMS (2,000 requests each; ten phases of 200: q,t,q,o,q,t,q,o,q,o):
#   w  decision 1 + the network tier with ITS OWN view: the busy flag from ndgpu0, the host's own port on switch 1, which carries
#      only the host's own bytes -- stage 1's rule in the blind position
#   t  w + the twin: RLKV_SCHED_NET_TWIN = the state file twin_poller.py writes from NDTwin every second (mode flag)
#   r  t with RLKV_SCHED_NET_TWIN_MODE=rate (the pilot; a full session only with RLKV_T280_RATE_ARM=1, once the registration names it)
#   o  the ORACLE: decision 1 + the network tier with the busy flag from the middle link's own switch port (snds2-eth2: its true
#      byte counters, which a GPU host would not have); no twin
#   n  always recompute        a  always load        e  the offline estimate (the quiet path's rate from the pilot)
# Every arm runs with the poller, the middle link's counters (1 s), the traffic agent's switch log and a time-stamped copy of the
# rule's decision lines beside it, so the reader can time each arm's reaction to every switch of the middle link.
# PILOT (RLKV_T280_MODE=pilot): arms a, w, t, o, r once, 600 requests, phases q,t,o,q of 150.
#
# NO SSD WRITER: this experiment writes nothing to the tier drive, so logs/DRIVE_HOLD (the drive keeper's stop for SSD-writer runs)
# does NOT stop it; logs/ARM_ALERT and logs/T280_HOLD do.
#
#   usage: experiments/network_tier/run_twin_network.sh <suffix> [forward|reverse]      (RLKV_T280_MODE=pilot|full, default full)
SUFFIX=${1:?suffix, e.g. tw1}; ORDER=${2:-forward}; MODE=${RLKV_T280_MODE:-full}
case "$ORDER" in forward|reverse) ;; *) echo "order must be forward or reverse"; exit 2;; esac
case "$MODE" in pilot|full) ;; *) echo "RLKV_T280_MODE must be pilot or full"; exit 2;; esac
cd "$(dirname "$0")/../.." || exit 1
LMP=lm_$SUFFIX
LOG=logs/t280_twin_network_${SUFFIX}_chain.log; LOCK=logs/.t280_twin_network_${SUFFIX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "another t280 session holds $LOCK"; exit 1; }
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
GPU_IF=ndgpu0          # the engine host's own port: the blind view (w), and the twin arms' fallback source
MID_IF=snds2-eth2      # the middle link's switch port in the main namespace: its true counters (o, and every arm's sampler)
TWIN_API=http://127.0.0.1:8000; TWIN_PATH=3-2,2-1     # the direction of a load: switch 3 -> 2 -> 1 (cache -> engine)
FLOWS=${RLKV_T280_FLOWS:-8}
ONOFF=${RLKV_T280_ONOFF:-20 20}
WL=${RLKV_T280_WORKLOAD:-hiloc4800T3L}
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
case "$FLOWS" in *[!0-9]*|""|0) say "ABORT: RLKV_T280_FLOWS must be a positive number, not '$FLOWS'"; exit 1;; esac

# ---- the setting (stage 1's Llama-3.1-8B engine; the remote tier three switches away)
MODEL=unsloth/Llama-3.1-8B-Instruct; TP=2; KV_BYTES=4294967296; MNS=4; SCHED=stoch_a_w16; CONC_CAP=64
LM_CPU_GB=4; LM_MEM_MAX=120G; LM_PORT=8056; PREFILL_US_L=300; K_TOKENS=8192
QUIET_MBPS=${RLKV_T280_QUIET_MBPS:-}
if [ -z "$QUIET_MBPS" ]; then
  [ "$MODE" = pilot ] || { say "ABORT: RLKV_T280_QUIET_MBPS (the quiet path's read rate a worker, measured by the pilot) is not set"; exit 1; }
  QUIET_MBPS=525; say "pilot: the quiet path's rate is PROVISIONAL ($QUIET_MBPS MB/s a worker: stage 1's one-link figure); the pilot measures it through three switches"
fi
case "$QUIET_MBPS" in *[!0-9]*|0) say "ABORT: RLKV_T280_QUIET_MBPS must be a positive number, not '$QUIET_MBPS'"; exit 1;; esac
REMOTE_ENV="LMCACHE_REMOTE_URL=lm://$KV_HOST:$KV_PORT LMCACHE_REMOTE_SERDE=naive"
TIMERS_ENV="RLKV_TERM_TIMERS=1"; FIX_ENV="RLKV_FUSED_COPY_FIX=1"
MEASURE_ENV="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=measure RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_L RLKV_LMCACHE_WAIT_FINISHED=1"
RULE_ENV="RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10 RLKV_SCHED_STALE_S=60"
PROBE_ENV="RLKV_SCHED_PROBE_S=15"; NOW_ENV="RLKV_SCHED_RATE_NOW=1 RLKV_SCHED_PROBE_BUDGET_MS=150"; FAST_ENV="RLKV_SCHED_FAST_SPLIT=1"
NP_ENV="RLKV_SCHED_DEVQ_NOPROBE=1"; MINRET_ENV="LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS"
NET_ENV="RLKV_SCHED_NET_TIER=1 RLKV_SCHED_DEVQ=1 RLKV_SCHED_DEVQ_RS_MBPS=$QUIET_MBPS RLKV_SCHED_DEVQ_WS_MS=50"
OFF_ENV="RLKV_SCHED_OFFLINE=1 RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=$QUIET_MBPS RLKV_SCHED_OFFLINE_WS_MS=0 RLKV_SCHED_OFFLINE_T0_MS=60 RLKV_SCHED_OFFLINE_RC_MBPS=0"
ENV_RULE="$TIMERS_ENV $MEASURE_ENV $RULE_ENV $PROBE_ENV $FIX_ENV $NOW_ENV $FAST_ENV $NP_ENV $NET_ENV"     # stage 1's x, without the flag's source
ENV_N="$TIMERS_ENV $MINRET_ENV $FIX_ENV $REMOTE_ENV"
ENV_A="$TIMERS_ENV $FIX_ENV $REMOTE_ENV"
ENV_E="$TIMERS_ENV $MEASURE_ENV $RULE_ENV $FIX_ENV $OFF_ENV $FAST_ENV RLKV_SCHED_NET_TIER=1 $REMOTE_ENV"   # e counts the remote chunks; no busy flag
arm_env() { case "$1" in W) echo "$ENV_RULE RLKV_SCHED_NET_DEV=$GPU_IF $REMOTE_ENV";; T) echo "$ENV_RULE RLKV_SCHED_NET_DEV=$GPU_IF RLKV_SCHED_NET_TWIN=$(twin_file "$2") RLKV_SCHED_NET_TWIN_MODE=flag $REMOTE_ENV";; R) echo "$ENV_RULE RLKV_SCHED_NET_DEV=$GPU_IF RLKV_SCHED_NET_TWIN=$(twin_file "$2") RLKV_SCHED_NET_TWIN_MODE=rate $REMOTE_ENV";; O) echo "$ENV_RULE RLKV_SCHED_NET_DEV=$MID_IF $REMOTE_ENV";; N) echo "$ENV_N";; A) echo "$ENV_A";; E) echo "$ENV_E";; esac; }

# ---- treatment preflight (no engine): every arm announces what its name says
banners() { env $1 RLKV_SCHED_KEY=preflight LMCACHE_LOCAL_CPU=True LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" CUDA_VISIBLE_DEVICES="" .venv_lmcache/bin/python3 -c "pass" 2>&1; }
remote_of() { env $1 LMCACHE_LOCAL_CPU=True CUDA_VISIBLE_DEVICES="" .venv_lmcache/bin/python -c "import logging; logging.disable(logging.CRITICAL); from lmcache.v1.config import LMCacheEngineConfig as C; c=C.from_env(); print(c.remote_url, c.local_disk, c.min_retrieve_tokens)" 2>/dev/null | tail -1; }
has() { [ "$(echo "$OUT" | grep -c -- "$1")" -ge 1 ] && echo 1 || echo 0; }
PRE_OK=1
for K in W T R O N A E; do
  E=$(arm_env $K preflight); OUT=$(banners "$E"); RC=$(remote_of "$E")
  # net tier | flag from the host's own port | flag from the middle link's port | twin flag | twin rate | rule | estimate
  case $K in W) WANT="1 1 0 0 0 1 0";; T) WANT="1 1 0 1 0 1 0";; R) WANT="1 1 0 0 1 1 0";; O) WANT="1 0 1 0 0 1 0";; E) WANT="1 0 0 0 0 1 1";; N|A) WANT="0 0 0 0 0 0 0";; esac
  GOT="$(has "SCHED NET TIER ACTIVE") $(has "busy flag /sys/class/net/$GPU_IF") $(has "busy flag /sys/class/net/$MID_IF") $(has "SCHED NET TWIN ACTIVE mode=flag") $(has "SCHED NET TWIN ACTIVE mode=rate") $(has "SCHED RULE ACTIVE") $(has "SCHED OFFLINE ESTIMATE ACTIVE")"
  say "  preflight $K: net-tier, own-port flag, middle-port flag, twin flag, twin rate, rule, estimate banners want '$WANT' got '$GOT'; LMCache config (remote_url local_disk min_retrieve) = $RC"
  [ "$GOT" = "$WANT" ] || PRE_OK=0
  case "$RC" in "lm://$KV_HOST:$KV_PORT None "*) ;; *) say "  preflight $K: the remote tier is not the only tier below CPU memory"; PRE_OK=0;; esac
  case $K in N) case "$RC" in *" $K_TOKENS") ;; *) PRE_OK=0;; esac;; *) case "$RC" in *" $K_TOKENS") PRE_OK=0;; esac;; esac
done
[ "$PRE_OK" = 1 ] || { say "ABORT: the treatment preflight FAILED -- an arm would not run as its name says"; exit 1; }
say "treatment preflight PASSED (w: the flag from $GPU_IF; t / r: + the twin, flag / rate; o: the flag from $MID_IF; e: the estimate; n / a: no hook decision; all: remote lm://$KV_HOST:$KV_PORT, no local disk)"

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
  # the twin's poller BEFORE the engine, in every arm (only t and r read its file): its record must be fresh and ok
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
    nohup systemd-run --user --scope --quiet --unit=rlkv-t280-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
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
    bash tools/cotenants/cotenant_schedule.sh "$PWD/logs/ttft_feed_${ARM}.jsonl" "$PWD/logs/cotenant_${ARM}.log" /tmp/rlkv_t280_cotenant "$SCHEDULE" "$PH" 0 $(( $(nproc) - 4 )) &
  CT_PID=$!; say "  other-job driver pid $CT_PID: schedule $SCHEDULE, phases of $PH completions, $FLOWS flows on the middle link in the t and o phases"
  ( LAST=-1; ST=0; EDONE=0
    for i in $(seq 1 300); do sleep 300
      N=$(grep -c "200 OK" "$SL" 2>/dev/null || echo 0); NEXT=$(( (N / 300) * 300 ))
      if [ "${N:-0}" -ge 300 ] && [ "$NEXT" -gt "$EDONE" ]; then EDONE=$NEXT
        .venv/bin/python3 tools/guards/effect_gate.py "$ARM" --at "$EDONE" >> "$LOG" 2>&1 || { say "  EFFECT GATE FAILED on $ARM at $EDONE requests -- ending the arm (no retry)"; touch "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; }
        grep -q "RLKV FUSED COPY FIX ACTIVE" "$SL" 2>/dev/null || { say "  FUSED COPY FIX NOT ACTIVE on $ARM at $EDONE requests -- ending the arm (no retry)"; touch "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; }
        .venv/bin/python3 tools/analysis/analyze_twin_network.py --effect-live "$ARM" >> "$LOG" 2>&1 || { say "  THE MIDDLE LINK DOES NOT FOLLOW THE SCHEDULE on $ARM at $EDONE requests -- ending the arm (no retry)"; touch "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; }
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
  .venv/bin/python3 tools/analysis/analyze_twin_network.py --effect "$ARM" >> "$LOG" 2>&1 || { say "  $ARM: the middle link did not follow the schedule, or the twin did not answer -- not banked"; touch "logs/.effect_fail_${ARM}"; }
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
  NREQ=600; PH=150; SCHEDULE="q,t,o,q"; LIST="${LMP}va_s16b4|A ${LMP}vw_s16b4|W ${LMP}vt_s16b4|T ${LMP}vo_s16b4|O ${LMP}vr_s16b4|R"
else
  NREQ=2000; PH=200; SCHEDULE="q,t,q,o,q,t,q,o,q,o"; LIST="${LMP}vw_s16b4|W ${LMP}vt_s16b4|T ${LMP}vo_s16b4|O ${LMP}vn_s16b4|N ${LMP}va_s16b4|A ${LMP}ve_s16b4|E"
  [ "${RLKV_T280_RATE_ARM:-0}" = 1 ] && LIST="$LIST ${LMP}vr_s16b4|R"      # only once the registration names the rate mode
fi
[ "$ORDER" = reverse ] && LIST=$(echo $LIST | tr ' ' '\n' | tac | tr '\n' ' ')
say "T280 the network tier with a twin, mode $MODE, session $SUFFIX ($ORDER): $(echo $LIST | tr ' ' '\n' | cut -d'|' -f1 | tr '\n' ' ')| $NREQ requests, schedule $SCHEDULE of $PH, workload $WL, quiet path rate $QUIET_MBPS MB/s, $FLOWS flows, on/off $ONOFF s"
ARMS=""
for C in $LIST; do
  IFS='|' read -r ARM KIND <<< "$C"
  [ -f logs/T280_HOLD ] && { say "logs/T280_HOLD is set -- $ARM and the cells after it are not started"; break; }
  [ -f logs/ARM_ALERT ] && { say "logs/ARM_ALERT is set -- $ARM and the cells after it are not started: $(head -c 160 logs/ARM_ALERT)"; break; }
  # the drive keeper's hold file is NOT checked: it stops SSD-writer runs, and this experiment writes nothing to the tier drive
  say "cell $ARM: kind $KIND"
  lm_run "$ARM" "$KIND" "$NREQ" "$SCHEDULE" "$PH"; ARMS="$ARMS $ARM"
done
say "analysis"
if [ "$MODE" = pilot ]; then
  .venv/bin/python3 tools/analysis/analyze_twin_network.py --pilot "$LMP" >> "$LOG" 2>&1 || say "pilot summary PENDING -- tools/analysis/analyze_twin_network.py"
else
  .venv/bin/python3 tools/analysis/analyze_twin_network.py --session "$LMP" >> "$LOG" 2>&1 || say "analysis PENDING -- tools/analysis/analyze_twin_network.py"
fi
echo "=== T280 COMPLETE $MODE $SUFFIX ($ARMS) ===" >> "$LOG"
