#!/bin/bash
# THE NETWORK TIER'S ONE ROOT STEP (12-05): an emulated 10 Gbit/s link between this machine's main network namespace and a
# namespace `kvsrv` that holds the remote KV cache. Run it with sudo once after each reboot (re-running replaces the setup):
#
#     sudo bash experiments/network_tier/setup_netns.sh [setup [CAP_GB]] | status | teardown
#
#   setup     (default) netns `kvsrv`; a veth pair kvnet0 (10.77.0.1/24, main namespace) <-> kvnet1 (10.77.0.2/24, in kvsrv);
#             a 10 Gbit/s token bucket (tc tbf rate 10gbit burst 16mbit latency 20ms) on BOTH ends -- the method the first test
#             validated (Mininet's TCLink silently caps bw at 1000 Mbit/s); then, inside kvsrv and AS THE INVOKING USER
#             ($SUDO_USER, not root), pinned to the last 4 cores (KV_CORES to change): kv_server.py on 10.77.0.2:65432 (control
#             port 65433) with an LRU cap of CAP_GB (default 45), and an iperf3 server on 10.77.0.2:5201 (competing traffic).
#   status    the veth counters, both token buckets, the processes in kvsrv and the server's STATS.
#   teardown  stops the processes in kvsrv and removes the veth pair, the namespace and the ownership marker.
#
# After setup nothing needs root: the engine reaches the cache at lm://10.77.0.2:65432 through the limited link, a runner empties it
# with `python3 experiments/network_tier/kv_server_ctl.py clear --host 10.77.0.2 --port 65433`, and competing flows are iperf3
# clients from the main namespace (iperf3 -c 10.77.0.2 -R -P N). It touches nothing else: it REFUSES if `kvsrv`, kvnet0/kvnet1 or
# 10.77.0.0/24 already exist and were not created by this script (marker /run/rlkv-kvsrv.owner).
set -u
REPO=$(cd "$(dirname "$0")/../.." && pwd)
NS=kvsrv; V0=kvnet0; V1=kvnet1; IP0=10.77.0.1; IP1=10.77.0.2; NET=10.77.0.0/24
PORT=65432; CTL=$((PORT + 1)); IPERF=5201
MARK=/run/rlkv-kvsrv.owner
TBF="tbf rate 10gbit burst 16mbit latency 20ms"
say() { echo "$(date '+%m-%d %H:%M:%S') [netns] $*"; }
die() { say "STOP: $*"; exit 1; }

[ "$(id -u)" = 0 ] || die "needs root: sudo bash $0 ${*:-setup}"
[ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != root ] || die "run it with sudo from your own account (SUDO_USER is the user the server runs as)"
CMD=${1:-setup}
NCPU=$(nproc)
CORES=${KV_CORES:-$((NCPU - 4))-$((NCPU - 1))}

ours() { [ -f "$MARK" ] && [ "$(cat "$MARK")" = "$SUDO_USER" ]; }
exists_ns() { ip netns list 2>/dev/null | awk '{print $1}' | grep -qx "$NS"; }
exists_v0() { ip link show "$V0" >/dev/null 2>&1; }

guard() {   # refuse to touch names or addresses this script did not create
  if exists_ns || exists_v0; then
    ours || die "netns $NS or link $V0 exists but was not made by this script for $SUDO_USER ($MARK) -- not touching it"
  fi
  if ! ours && ip -4 -o addr show to "$NET" 2>/dev/null | grep -q .; then
    die "$NET is already in use on this host: $(ip -4 -o addr show to "$NET" | awk '{print $2, $4}' | tr '\n' ' ')"
  fi
}

teardown() {
  if exists_ns; then
    for p in $(ip netns pids "$NS" 2>/dev/null); do kill "$p" 2>/dev/null; done
    sleep 1
    for p in $(ip netns pids "$NS" 2>/dev/null); do kill -9 "$p" 2>/dev/null; done
  fi
  exists_v0 && ip link del "$V0"
  exists_ns && ip netns del "$NS"
  rm -f "$MARK"
  say "torn down"
}

status() {
  ours || { say "no setup of ours ($MARK absent)"; return 1; }
  echo "== $V0 (main namespace)"; ip -s link show "$V0"; tc -s qdisc show dev "$V0"
  echo "== $V1 (in $NS)"; ip netns exec "$NS" ip -s link show "$V1"; ip netns exec "$NS" tc -s qdisc show dev "$V1"
  echo "== processes in $NS"; for p in $(ip netns pids "$NS"); do ps -o pid=,user=,args= -p "$p"; done
  echo "== kv_server STATS"; sudo -u "$SUDO_USER" python3 "$REPO/experiments/network_tier/kv_server_ctl.py" stats --host "$IP1" --port "$CTL"
}

setup() {
  local cap=${1:-45}
  guard
  ours && teardown
  echo "$SUDO_USER" > "$MARK"
  ip netns add "$NS" || die "ip netns add $NS failed"
  ip link add "$V0" type veth peer name "$V1" || die "ip link add $V0 failed"
  ip link set "$V1" netns "$NS"
  ip addr add "$IP0/24" dev "$V0"; ip link set "$V0" up
  ip netns exec "$NS" ip addr add "$IP1/24" dev "$V1"
  ip netns exec "$NS" ip link set "$V1" up
  ip netns exec "$NS" ip link set lo up
  tc qdisc replace dev "$V0" root $TBF || die "tc on $V0 failed"
  ip netns exec "$NS" tc qdisc replace dev "$V1" root $TBF || die "tc on $V1 failed"
  local log="$REPO/logs/network_tier_kv_server.log"
  sudo -u "$SUDO_USER" mkdir -p "$REPO/logs"
  sudo -u "$SUDO_USER" touch "$log"   # the user's file, not root's (the shell below only appends to it)
  # the server and iperf3 run as the user (not root), inside the namespace, on their own cores
  ip netns exec "$NS" sudo -u "$SUDO_USER" setsid nohup taskset -c "$CORES" \
      "$REPO/.venv_lmcache/bin/python3" "$REPO/experiments/network_tier/kv_server.py" \
      --host "$IP1" --port "$PORT" --ctl-port "$CTL" --cap-gb "$cap" >> "$log" 2>&1 < /dev/null &
  ip netns exec "$NS" sudo -u "$SUDO_USER" taskset -c "$CORES" iperf3 -s -D -B "$IP1" -p "$IPERF" \
      --logfile "$REPO/logs/network_tier_iperf3_server.log" || say "iperf3 server did not start (installed? apt install iperf3)"
  for _ in $(seq 1 30); do
    sudo -u "$SUDO_USER" python3 "$REPO/experiments/network_tier/kv_server_ctl.py" ping --host "$IP1" --port "$CTL" >/dev/null 2>&1 && break
    sleep 1
  done
  sudo -u "$SUDO_USER" python3 "$REPO/experiments/network_tier/kv_server_ctl.py" ping --host "$IP1" --port "$CTL" >/dev/null 2>&1 \
      || die "kv_server does not answer on $IP1:$CTL (see $log)"
  say "up: lm://$IP1:$PORT (control $CTL, cap $cap GB), iperf3 $IP1:$IPERF, 10 Gbit/s tbf on $V0 and $V1, cores $CORES"
}

case "$CMD" in
  setup) setup "${2:-45}" ;;
  status) status ;;
  teardown) ours || die "nothing of ours to tear down ($MARK absent)"; teardown ;;
  *) die "usage: sudo bash $0 [setup [CAP_GB]] | status | teardown" ;;
esac
