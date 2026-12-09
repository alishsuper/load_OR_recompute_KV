#!/bin/bash
# T280 -- THE TWIN TOPOLOGY'S ONE ROOT STEP (12-07): three emulated switches between the engine and the KV cache, the congestion
# on the MIDDLE link only, and NDTwin (a network digital twin) watching every link. Run it with sudo once after each reboot
# (re-running replaces our own setup, and restarts NDTwin with it):
#
#     sudo bash experiments/network_tier/setup_twin_topology.sh [setup [CAP_GB]] | status | teardown
#
#     this host (MAIN namespace)     ndx1 10.78.0.3                     ndx2 10.78.0.4     ndcache 10.78.0.2
#     ndgpu0 10.78.0.1               (iperf3 server)                    (traffic agent)    (kv_server.py)
#             |                        |                                   |                  |
#           [1]                      [3]                                 [2]                [3]
#           nds1 [2]------------[1] nds2 [2]======= 10 Gbit/s =======[1] nds3
#                  (unlimited)             tc tbf on BOTH ends           (the numbers are OpenFlow ports)
#
#   setup     (default; CAP_GB = the cache's LRU cap, default 45), in this order:
#             1. Ryu with NDTwin's app, as the invoking user (OpenFlow 127.0.0.1:6633, REST 127.0.0.1:8080);
#             2. three Open vSwitch bridges nds1-nds3 (kernel datapath, OpenFlow 1.3, fail-mode secure, datapath ids 1-3), veth
#                pairs, the namespaces ndcache / ndx1 / ndx2; the ENGINE HOST IS THE MAIN NAMESPACE: its interface ndgpu0
#                (10.78.0.1/24) is the far end of nds1's port 1, so the normal engine with its GPUs reaches the cache at
#                10.78.0.2 through all three switches. Fixed MACs and permanent neighbour entries (NDTwin's Ryu app routes IPv4
#                only and never forwards ARP). The token bucket `tc tbf rate 10gbit burst 16mbit latency 20ms` on both ends of
#                nds2<->nds3 ONLY (never Mininet's TCLink: it ignores bw > 1000). OVS sFlow on each bridge -> the collector
#                address 192.168.123.1:6343 on lo (header=128 sampling=$ND_SAMPLING polling=0, NDTwin's values);
#             3. waits for Ryu's routes (the app installs them ~60 s after the third switch joined);
#             4. the NDTwin kernel AS ROOT (REST 127.0.0.1:8000, sFlow UDP 6343) -- started after every topology setup, because
#                it maps interface indexes to OpenFlow ports once, at its start;
#             5. as the invoking user ($SUDO_USER, not root): kv_server.py in ndcache on 10.78.0.2:65432 (control port 65433),
#                pinned to the last 4 cores (KV_CORES); an iperf3 server in ndx1 (10.78.0.3:5301) and the TRAFFIC AGENT
#                (experiments/network_tier/traffic_agent.py) in ndx2, both on the four cores below those (TRAFFIC_CORES). The
#                competing flows run ndx2 -> ndx1: they cross the middle link in the direction of a load and touch no other link.
#   status    bridges and ports, both token buckets, the middle link's counters, Ryu's paths, NDTwin's API (nodes / edges),
#             the KV server's STATS, the traffic agent's state.
#   cache-server memory [CAP_GB] | disk <dir> <cap-gb>        (12-09, T282: the cache on a drive)
#             stops ONLY the cache server inside ndcache and starts it again with the given store -- the same user, cores,
#             address and ports as setup's -- and waits until its control port answers (a disk store empties its directory
#             before it listens: up to KV_RESTART_WAIT_S, default 1800 s). `memory` is setup's store (CAP_GB, default 45);
#             `disk` keeps the chunks in files under <dir> (kv_server.py --disk-dir <dir> --disk-cap-gb <cap-gb>). <dir> is
#             made by the user beforehand (mkdir, not sudo): an absolute path to an existing directory owned by the invoking
#             user; the server refuses one that holds anything but its own store. Bridges, namespaces, Ryu, the NDTwin kernel,
#             iperf3 and the traffic agent are not touched. `status` says which store is active.
#   teardown  stops the processes in our namespaces (the server, iperf3, the agent), the NDTwin kernel and Ryu, and removes
#             exactly what setup made (bridges with their sFlow records, veths, namespaces, addresses, the control files, the
#             marker). NEVER `mn -c`: that deletes every bridge on the machine.
#
# After setup nothing needs root. A runner is not root and cannot enter a namespace, so it steers the competing traffic through
# the agent's control file (/dev/shm/rlkv_twin_traffic.cmd: off | on <flows> | onoff <flows> <on_s> <off_s>), empties the cache
# with `python3 experiments/network_tier/kv_server_ctl.py clear --host 10.78.0.2 --port 65433`, reads NDTwin with
# experiments/network_tier/twin_poller.py, and reads the true counters of any switch port in /sys/class/net/snds*-eth*/statistics.
#
# NDTwin and Ryu are NOT in this repository: they come from NDTWIN_HOME (default /home/alisher/rlkv_ops/step29/stage2: the built
# kernel, the Ryu environment, NDTwin's Ryu app and the static topology the kernel was built against). The names and addresses
# are read from NDTWIN_HOME/topology/nd_topology.env, the same constants as the kernel's static topology; the script refuses if
# they are not the ones the runner expects. NDTwin keeps an OVS interface only if its name starts with "s" and contains "-eth"
# (Mininet's convention, hard-coded), hence switch ports named snds<N>-eth<port>; everything else is prefixed nd.
#
# It touches nothing else: every name it creates or deletes must match ^(nd|snd), and it REFUSES if any of its names or
# 10.78.0.0/24 or 192.168.123.0/24 already exists and was not made for the invoking user (marker /run/rlkv-ndtwin.owner; bridges
# also carry external-ids:rlkv-owner, which survives a reboot as the OVS database does). Stage 1's namespace, veth pair and subnet
# (setup_netns.sh) are never written, never matched by a pattern, never deleted: the guard below refuses any such name.
set -u
REPO=$(cd "$(dirname "$0")/../.." && pwd)
NDTWIN_HOME=${NDTWIN_HOME:-/home/alisher/rlkv_ops/step29/stage2}
ENVF="$NDTWIN_HOME/topology/nd_topology.env"
STATIC="$NDTWIN_HOME/topology/nd_static_topology.json"
RYU_MANAGER="$NDTWIN_HOME/env/mamba/envs/ryu-env/bin/ryu-manager"
RYU_APP="$NDTWIN_HOME/ryu/intelligent_router.py"
KERNEL_DIR="$NDTWIN_HOME/src/NDTwin-Kernel/build"
KERNEL="$KERNEL_DIR/bin/ndtwin_kernel"
MARK=/run/rlkv-ndtwin.owner
TBF="tbf rate 10gbit burst 16mbit latency 20ms"
SAMPLING=${ND_SAMPLING:-256}
CONTROLLER=tcp:127.0.0.1:6633
SFLOW_PORT=6343
KV_PORT=65432; KV_CTL=$((KV_PORT + 1)); IPERF_PORT=5301
TRAFFIC_CMD=/dev/shm/rlkv_twin_traffic.cmd; TRAFFIC_STATUS=/dev/shm/rlkv_twin_traffic.status
RYU_API=http://127.0.0.1:8080; TWIN_API=http://127.0.0.1:8000
say() { echo "$(date '+%m-%d %H:%M:%S') [twin-topology] $*"; }
die() { say "STOP: $*"; exit 1; }

[ "$(id -u)" = 0 ] || die "needs root: sudo bash $0 ${*:-setup}"
[ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != root ] || die "run it with sudo from your own account (SUDO_USER names the owner; the server, Ryu and the agent run as that user)"
CMD=${1:-setup}
for f in "$ENVF" "$STATIC" "$RYU_MANAGER" "$RYU_APP" "$KERNEL"; do
  [ -e "$f" ] || die "$f is missing -- NDTwin is not in this repository: NDTWIN_HOME ($NDTWIN_HOME) must hold the built kernel, the Ryu environment, NDTwin's Ryu app and the static topology (its RUN_ORDER.md, steps 0-2)"
done
for t in ip tc ovs-vsctl ovs-ofctl ping curl python3 iperf3 taskset ss pkill pgrep; do command -v "$t" >/dev/null 2>&1 || die "$t is not installed"; done
# shellcheck disable=SC1090
. "$ENVF"
NCPU=$(nproc)
KV_CORES=${KV_CORES:-$((NCPU - 4))-$((NCPU - 1))}
TRAFFIC_CORES=${TRAFFIC_CORES:-$((NCPU - 8))-$((NCPU - 5))}

# ---- the names, all derived from the constants the kernel's static topology was generated with -------------------------
BRIDGES=""; declare -A BR_OF AGENT_OF
for s in $ND_SWITCHES; do
  IFS=: read -r br dpid ip <<<"$s"; BRIDGES="$BRIDGES $br"; BR_OF[$dpid]=$br; AGENT_OF[$br]=$ip
done
swport() { echo "s${BR_OF[$1]}-eth$2"; }                   # dpid port -> snds1-eth2
HOSTNAMES=""; declare -A H_IP H_MAC H_SWPORT H_IF H_DPID
for h in $ND_HOSTS; do
  IFS=, read -r name ip mac dpid port <<<"$h"
  HOSTNAMES="$HOSTNAMES $name"; H_IP[$name]=$ip; H_MAC[$name]=$mac; H_SWPORT[$name]=$(swport "$dpid" "$port"); H_IF[$name]="${name}0"; H_DPID[$name]=$dpid
done
IFS=: read -r ma mpa mb mpb <<<"${ND_MID%% *}"
MID_A=$(swport "$ma" "$mpa"); MID_B=$(swport "$mb" "$mpb")     # snds2-eth2 (receives nds3->nds2), snds3-eth1 (sends nds3->nds2)
GPU_HOST=ndgpu; CACHE_HOST=ndcache; X1_HOST=ndx1; X2_HOST=ndx2
in_root() { [ "$1" = "$GPU_HOST" ]; }                          # the engine host is the main namespace
NAMESPACES=""; for name in $HOSTNAMES; do in_root "$name" || NAMESPACES="$NAMESPACES $name"; done
ROOT_LINKS=""                                                    # every interface of ours that lives in the main namespace
for t in $ND_TRUNKS; do IFS=: read -r a pa b pb <<<"$t"; ROOT_LINKS="$ROOT_LINKS $(swport "$a" "$pa") $(swport "$b" "$pb")"; done
for name in $HOSTNAMES; do ROOT_LINKS="$ROOT_LINKS ${H_SWPORT[$name]}"; done
ROOT_LINKS="$ROOT_LINKS ${H_IF[$GPU_HOST]:-}"

# ---- the constants the runner and the reader are written against (run_twin_network.sh, analyze_twin_network.py) -------
expect() { [ "$2" = "$3" ] || die "$ENVF gives $1 = '$2', the experiment expects '$3' -- the runner's addresses and ports would be wrong"; }
expect "the engine host's address" "${H_IP[$GPU_HOST]:-}" 10.78.0.1
expect "the cache's address" "${H_IP[$CACHE_HOST]:-}" 10.78.0.2
expect "ndx1's address" "${H_IP[$X1_HOST]:-}" 10.78.0.3
expect "ndx2's address" "${H_IP[$X2_HOST]:-}" 10.78.0.4
expect "the engine host's interface" "${H_IF[$GPU_HOST]:-}" ndgpu0
expect "the engine host's switch" "${H_DPID[$GPU_HOST]:-}" 1
expect "ndx1's switch" "${H_DPID[$X1_HOST]:-}" 2
expect "ndx2's switch" "${H_DPID[$X2_HOST]:-}" 3
expect "the cache's switch" "${H_DPID[$CACHE_HOST]:-}" 3
expect "the middle link's ports" "$MID_A $MID_B" "snds2-eth2 snds3-eth1"

# ---- hard safety: nothing outside our prefix, nothing of stage 1 ------------------------------------------------------
for n in $BRIDGES $NAMESPACES $ROOT_LINKS $HOSTNAMES; do
  [[ "$n" =~ ^(nd|snd)[a-z0-9-]+$ ]] || die "internal: name '$n' is outside the nd/snd prefix -- refusing to run"
  case "$n" in kvsrv|kvnet0|kvnet1) die "internal: name '$n' belongs to stage 1 (setup_netns.sh) -- refusing to run" ;; esac
  [ ${#n} -le 15 ] || die "internal: name '$n' is longer than 15 characters"
done
for net in "$ND_HOST_NET" "$ND_MGMT_NET" "$ND_COLLECTOR"; do
  case "$net" in 10.77.*) die "internal: $net is stage 1's subnet (setup_netns.sh) -- refusing to run" ;; esac
done

ours() { [ -f "$MARK" ] && [ "$(cat "$MARK")" = "$SUDO_USER" ]; }
exists_ns() { ip netns list 2>/dev/null | awk '{print $1}' | grep -qx "$1"; }
exists_link() { ip link show "$1" >/dev/null 2>&1; }
exists_br() { ovs-vsctl br-exists "$1" 2>/dev/null; }
# 12-07: no --if-exists here -- br-get-external-id does not take it; with it the command failed, every bridge read "not ours",
# and the smoke test's teardown left its three bridges behind while reporting "torn down". Callers check exists_br first.
br_ours() { [ "$(ovs-vsctl br-get-external-id "$1" rlkv-owner 2>/dev/null)" = "$SUDO_USER" ]; }
addr_in() { ip -4 -o addr show to "$1" 2>/dev/null | awk '{print $2, $4}' | tr '\n' ' '; }
inhost() { local h=$1; shift; if in_root "$h"; then "$@"; else ip netns exec "$h" "$@"; fi; }
as_user() { sudo -u "$SUDO_USER" "$@"; }
ctl() { as_user python3 "$REPO/experiments/network_tier/kv_server_ctl.py" "$1" --host "${H_IP[$CACHE_HOST]}" --port "$KV_CTL"; }
ryu_paths() { curl -s -m 5 "$RYU_API/ryu_server/all_destination_paths" | python3 -c 'import json,sys; print(len(json.load(sys.stdin).get("all_destination_paths", [])))' 2>/dev/null; }
twin_graph() { curl -s -m 3 "$TWIN_API/ndt/get_graph_data" | python3 -c 'import json,sys; g=json.load(sys.stdin); print(len(g["nodes"]), len(g["edges"]))' 2>/dev/null; }
port_taken() { ss -H -l"$1"n "sport = :$2" 2>/dev/null | grep -q .; }      # port_taken t 8000 | port_taken u 6343

guard() {   # refuse to touch names or addresses this script did not create
  ovs-vsctl --timeout=5 show >/dev/null 2>&1 || die "ovs-vsctl cannot reach the Open vSwitch database (service openvswitch-switch running?)"
  local n
  for n in $BRIDGES; do
    if exists_br "$n"; then br_ours "$n" || die "OVS bridge $n exists and does not carry external-ids:rlkv-owner=$SUDO_USER -- not touching it"; fi
  done
  for n in $HOSTNAMES; do
    if exists_ns "$n"; then ours || die "netns $n exists but was not made by this script for $SUDO_USER ($MARK) -- not touching it"; fi
  done
  for n in $ROOT_LINKS; do
    if exists_link "$n"; then ours || die "link $n exists but was not made by this script for $SUDO_USER ($MARK) -- not touching it"; fi
  done
  if ! ours; then
    for n in "$ND_HOST_NET" "$ND_MGMT_NET"; do
      [ -z "$(addr_in "$n")" ] || die "$n is already in use on this host: $(addr_in "$n")"
      [ -z "$(ip -4 route show root "$n" 2>/dev/null)" ] || die "a route inside $n already exists: $(ip -4 route show root "$n" | head -3 | tr '\n' ';')"
    done
  fi
}

stop_twin() {   # the NDTwin kernel (root), then nothing else: Ryu is stopped after the bridges are gone
  pkill -INT -f "$KERNEL_DIR/bin/ndtwin_kerne[l]" 2>/dev/null
  for _ in 1 2 3 4 5; do pgrep -f "$KERNEL_DIR/bin/ndtwin_kerne[l]" >/dev/null || return 0; sleep 1; done
  pkill -TERM -f "$KERNEL_DIR/bin/ndtwin_kerne[l]" 2>/dev/null; sleep 2
  pkill -KILL -f "$KERNEL_DIR/bin/ndtwin_kerne[l]" 2>/dev/null
  # 12-07: a kernel started as "bin/ndtwin_kernel" from its build folder (the smoke test's start script) has no absolute path in
  # its command line and survived the patterns above for 12 h; find ours by the working directory instead.
  for p in $(pgrep -x ndtwin_kernel 2>/dev/null); do
    case "$(readlink "/proc/$p/cwd" 2>/dev/null)" in "$NDTWIN_HOME"/*) kill -INT "$p" 2>/dev/null; sleep 2; kill -KILL "$p" 2>/dev/null;; esac
  done
}
stop_ryu() {
  pkill -TERM -u "$SUDO_USER" -f "$NDTWIN_HOME/ryu/intelligent_route[r]" 2>/dev/null
  for _ in 1 2 3 4 5; do pgrep -u "$SUDO_USER" -f "$NDTWIN_HOME/ryu/intelligent_route[r]" >/dev/null || return 0; sleep 1; done
  pkill -KILL -u "$SUDO_USER" -f "$NDTWIN_HOME/ryu/intelligent_route[r]" 2>/dev/null
}

teardown() {
  local n p
  for n in $HOSTNAMES; do          # the server, iperf3, the agent and its client (every process inside a namespace of ours)
    exists_ns "$n" || continue
    for p in $(ip netns pids "$n" 2>/dev/null); do kill "$p" 2>/dev/null; done
  done
  sleep 1
  for n in $HOSTNAMES; do
    exists_ns "$n" || continue
    for p in $(ip netns pids "$n" 2>/dev/null); do kill -9 "$p" 2>/dev/null; done
  done
  stop_twin
  for n in $BRIDGES; do
    if exists_br "$n" && br_ours "$n"; then
      ovs-vsctl --if-exists clear bridge "$n" sflow 2>/dev/null   # the sFlow row is dropped once unreferenced
      ovs-vsctl --if-exists del-br "$n"
    fi
  done
  for n in $ROOT_LINKS; do exists_link "$n" && ip link del "$n" 2>/dev/null; done   # deleting one end removes the pair
  for n in $HOSTNAMES; do exists_ns "$n" && ip netns del "$n"; done
  ip -4 -o addr show dev lo | grep -q " $ND_COLLECTOR/32 " && ip addr del "$ND_COLLECTOR/32" dev lo
  stop_ryu
  rm -f "$TRAFFIC_CMD" "$TRAFFIC_STATUS" "$TRAFFIC_STATUS.events"
  rm -f "$MARK"
  # 12-07: say what is left instead of "torn down" (by the kernel's own interface list: needs no OVS access)
  local left=""
  for n in $BRIDGES; do ip link show "$n" >/dev/null 2>&1 && left="$left $n"; done
  pgrep -x ndtwin_kernel >/dev/null 2>&1 && left="$left ndtwin_kernel(pid $(pgrep -x ndtwin_kernel | tr '\n' ' '))"
  if [ -n "$left" ]; then say "TEARDOWN INCOMPLETE -- still present:$left"; return 1; fi
  say "torn down"
}

discover() {   # every host sends one IPv4 packet and one ARP request, so Ryu's host tracker learns MAC + IP + port
  local h peer first
  first=${HOSTNAMES# }; first=${first%% *}
  for h in $HOSTNAMES; do
    peer=$first; [ "$h" = "$first" ] && peer=$(echo $HOSTNAMES | awk '{print $2}')
    inhost "$h" ping -c 1 -W 1 -q "${H_IP[$peer]}" >/dev/null 2>&1
    inhost "$h" ip neigh del "${H_IP[$peer]}" dev "${H_IF[$h]}" 2>/dev/null
    inhost "$h" ping -c 1 -W 1 -q "${H_IP[$peer]}" >/dev/null 2>&1
    inhost "$h" ip neigh replace "${H_IP[$peer]}" lladdr "${H_MAC[$peer]}" dev "${H_IF[$h]}" nud permanent
  done
}

connected() {   # how many of our bridges have a connected controller
  local n c=0
  for n in $BRIDGES; do
    [ "$(ovs-vsctl --if-exists get controller "$n" is_connected 2>/dev/null)" = true ] && c=$((c + 1))
  done
  echo "$c"
}

status() {
  ours || { say "no setup of ours ($MARK absent)"; return 1; }
  local n p
  for n in $BRIDGES; do
    echo "== bridge $n  dpid $(ovs-vsctl get bridge "$n" datapath_id)  fail-mode $(ovs-vsctl get-fail-mode "$n")  agent ${AGENT_OF[$n]}"
    echo "   controller $(ovs-vsctl get-controller "$n")  connected=$(ovs-vsctl --if-exists get controller "$n" is_connected 2>/dev/null)"
    echo "   sflow $(ovs-vsctl --data=bare --no-heading --columns=agent,targets,sampling,header,polling find sflow agent="$n" | tr '\n' ' ')"
    for p in $(ovs-vsctl list-ports "$n"); do
      echo "   port $p  ofport $(ovs-vsctl get interface "$p" ofport)  ifindex $(ovs-vsctl get interface "$p" ifindex)"
    done
    echo "   flows $(ovs-ofctl -O OpenFlow13 dump-flows "$n" 2>/dev/null | grep -c 'priority=')"
  done
  for n in $MID_A $MID_B; do
    echo "== middle link end $n (the only limited link)"; tc -s qdisc show dev "$n"
    echo "   rx_bytes $(cat /sys/class/net/"$n"/statistics/rx_bytes)  tx_bytes $(cat /sys/class/net/"$n"/statistics/tx_bytes)"
  done
  echo "== the engine host (main namespace): $(ip -4 -o addr show dev "${H_IF[$GPU_HOST]}" | awk '{print $2, $4}')  route to the cache: $(ip -4 route get "${H_IP[$CACHE_HOST]}" 2>/dev/null | head -1)"
  for n in $NAMESPACES; do
    echo "== netns $n: $(ip netns exec "$n" ip -4 -o addr show scope global | awk '{print $2, $4}' | tr '\n' ' ')"
    for p in $(ip netns pids "$n"); do echo "   $(ps -o pid=,user=,args= -p "$p" | cut -c1-200)"; done
  done
  echo "== Ryu ($RYU_API): $(ryu_paths || true) paths (12 expected: 4 hosts x 3 others)"
  local g; g=$(twin_graph)
  if [ -n "$g" ]; then echo "== NDTwin's API ($TWIN_API): reachable, ${g% *} nodes / ${g#* } edges (7 and 12 expected)"
  else echo "== NDTwin's API ($TWIN_API): NOT reachable (kernel log: $NDTWIN_HOME/logs/ndtwin_kernel.log)"; fi
  local kvs
  echo "== kv_server STATS (${H_IP[$CACHE_HOST]}:$KV_CTL)"; if kvs=$(ctl stats); then echo "$kvs"; echo "   the active store: $(store_line "$kvs")"; else echo "   the KV server does not answer"; fi
  echo "== traffic agent ($TRAFFIC_STATUS; command file $TRAFFIC_CMD: $(cat "$TRAFFIC_CMD" 2>/dev/null || echo absent))"
  cat "$TRAFFIC_STATUS" 2>/dev/null || echo "   no status file"; echo
  return 0
}

start_ryu() {   # as the user; both listeners on localhost only
  as_user mkdir -p "$NDTWIN_HOME/logs" "$NDTWIN_HOME/run"
  as_user touch "$NDTWIN_HOME/logs/ryu.log"
  as_user env -C "$NDTWIN_HOME/run" ND_STATIC_TOPOLOGY="$STATIC" PYTHONNOUSERSITE=1 setsid nohup "$RYU_MANAGER" "$RYU_APP" \
      ryu.app.rest_topology ryu.app.ofctl_rest --ofp-listen-host 127.0.0.1 --ofp-tcp-listen-port 6633 --wsapi-host 127.0.0.1 \
      --wsapi-port 8080 --observe-links >> "$NDTWIN_HOME/logs/ryu.log" 2>&1 < /dev/null &
  for _ in $(seq 1 30); do port_taken t 6633 && return 0; sleep 1; done
  die "Ryu did not open 127.0.0.1:6633 in 30 s (see $NDTWIN_HOME/logs/ryu.log; run teardown)"
}

start_twin() {   # as root: the kernel runs `ovs-vsctl list interface` at start and `ovs-vsctl list-br` every second
  as_user touch "$NDTWIN_HOME/logs/ndtwin_kernel.log"
  # its two start-up questions answered: 1 = "Local Mininet", 2 = no Intent Translator (so no API key is read)
  setsid nohup bash -c 'cd "$1" && printf "1\n2\n" | '"${ND_KERNEL_CORES:+taskset -c $ND_KERNEL_CORES }"'"$2" --loglevel "$3" >> "$4" 2>&1' \
      _ "$KERNEL_DIR" "$KERNEL" "${ND_LOGLEVEL:-info}" "$NDTWIN_HOME/logs/ndtwin_kernel.log" < /dev/null > /dev/null 2>&1 &
  local g=""
  for _ in $(seq 1 30); do g=$(twin_graph); [ -n "$g" ] && break; sleep 4; done
  [ -n "$g" ] || die "NDTwin's API does not answer on $TWIN_API (see $NDTWIN_HOME/logs/ndtwin_kernel.log; run teardown)"
  say "NDTwin's kernel is up: ${g% *} nodes, ${g#* } edges (7 and 12 expected)"
  [ "$g" = "7 12" ] || say "WARNING: NDTwin's graph is not 7 nodes / 12 edges -- a host may be unknown to Ryu; check \`status\`, then teardown and setup again"
}

store_line() {   # one STATS reply -> "memory, cap 45 GB" | "disk <dir>, cap 400 GB, reads bypass the page cache by o_direct"
  echo "$1" | python3 -c 'import json,sys
d=json.load(sys.stdin); cap="%g GB" % (d.get("cap_bytes", 0) / 1e9)
if d.get("store") == "disk":
    note = d.get("bypass_note") or ""
    print("disk %s, cap %s, reads bypass the page cache by %s%s" % (d.get("disk_dir"), cap, d.get("bypass"), " (" + note + ")" if note else ""))
else:
    print("memory, cap " + cap)' 2>/dev/null || echo "unreadable STATS"
}

cache_server_args() {   # memory [CAP_GB] | disk <dir> <cap-gb>  ->  CS_STORE, CS_CAP, CS_DIR; refuses before anything is touched
  local use="usage: sudo bash $0 cache-server memory [CAP_GB] | cache-server disk <dir> <cap-gb>"
  CS_STORE=${1:-}; CS_DIR=""; CS_CAP=""
  case "$CS_STORE" in
    memory) CS_CAP=${2:-45}; [ -z "${3:-}" ] || die "cache-server memory takes one argument, the cap in GB -- $use" ;;
    disk)   CS_DIR=${2:-}; CS_CAP=${3:-}
            [ -n "$CS_DIR" ] && [ -n "$CS_CAP" ] || die "cache-server disk needs the directory and the cap in GB -- $use"
            case "$CS_DIR" in /*) ;; *) die "the store directory must be an absolute path, not '$CS_DIR'" ;; esac
            case "$CS_DIR" in *[!A-Za-z0-9_./-]*|*/../*|*/..) die "the store directory '$CS_DIR' has characters outside A-Za-z0-9_./- or a '..' part" ;; esac
            [ -d "$CS_DIR" ] && [ ! -L "$CS_DIR" ] || die "$CS_DIR is not an existing directory (make it first, as yourself: mkdir $CS_DIR)"
            case "$(readlink -f "$CS_DIR")" in /|"$REPO"|"$REPO"/*|/home|/root|/etc|/usr|/var) die "$CS_DIR is not a place for a store that empties its directory" ;; esac
            [ "$(stat -c %U "$CS_DIR")" = "$SUDO_USER" ] || die "$CS_DIR belongs to $(stat -c %U "$CS_DIR"), not to $SUDO_USER -- the server runs as $SUDO_USER and the directory is made by that user, not by root" ;;
    *) die "$use" ;;
  esac
  case "$CS_CAP" in *[!0-9]*|""|0) die "the cap must be a positive whole number of GB, not '$CS_CAP'" ;; esac
}

kv_server_pids() {   # the cache server's processes: inside the cache's namespace AND running kv_server.py -- nothing else
  local p
  for p in $(ip netns pids "$CACHE_HOST" 2>/dev/null); do
    tr '\0' ' ' < "/proc/$p/cmdline" 2>/dev/null | grep -q "experiments/network_tier/kv_server\.py" && echo "$p"
  done
}

cache_server() {   # restart ONLY the cache server with another store; the network, Ryu, the twin and the agent stay as they are
  local log="$REPO/logs/twin_network_kv_server.log" wait_s=${KV_RESTART_WAIT_S:-1800} p i s
  cache_server_args "$@"
  case "$wait_s" in *[!0-9]*|""|0) die "KV_RESTART_WAIT_S must be a positive whole number of seconds, not '$wait_s'" ;; esac
  ours || die "no setup of ours ($MARK absent) -- run setup first; cache-server only restarts the server inside it"
  exists_ns "$CACHE_HOST" || die "the namespace $CACHE_HOST does not exist -- run setup first"
  [ -x "$REPO/.venv_lmcache/bin/python3" ] || die "$REPO/.venv_lmcache/bin/python3 is missing (the KV server runs with LMCache's Python)"
  for p in $(kv_server_pids); do kill "$p" 2>/dev/null; done
  for i in $(seq 1 30); do [ -z "$(kv_server_pids)" ] && break; sleep 1; done
  for p in $(kv_server_pids); do kill -9 "$p" 2>/dev/null; done
  sleep 1
  [ -z "$(kv_server_pids)" ] || die "the cache server in $CACHE_HOST did not stop (pids $(kv_server_pids | tr '\n' ' ')) -- nothing was started"
  as_user touch "$log"
  local -a store_args
  if [ "$CS_STORE" = disk ]; then
    store_args=(--disk-dir "$CS_DIR" --disk-cap-gb "$CS_CAP")
    say "starting the cache server on the drive: $CS_DIR, cap $CS_CAP GB (it empties the directory first; waiting up to $wait_s s)"
  else
    store_args=(--cap-gb "$CS_CAP")
    say "starting the cache server in memory, cap $CS_CAP GB"
  fi
  # setup's own start line, with the store's options in place of its --cap-gb: the same user, cores, address and ports
  ip netns exec "$CACHE_HOST" sudo -u "$SUDO_USER" setsid nohup taskset -c "$KV_CORES" \
      "$REPO/.venv_lmcache/bin/python3" "$REPO/experiments/network_tier/kv_server.py" \
      --host "${H_IP[$CACHE_HOST]}" --port "$KV_PORT" --ctl-port "$KV_CTL" "${store_args[@]}" >> "$log" 2>&1 < /dev/null &
  sleep 2
  for i in $(seq 1 "$wait_s"); do
    ctl ping >/dev/null 2>&1 && break
    [ -n "$(kv_server_pids)" ] || die "the cache server exited before it answered -- the last lines of $log: $(tail -n 3 "$log" | tr '\n' ' ')"
    sleep 1
  done
  ctl ping >/dev/null 2>&1 || die "the cache server does not answer on ${H_IP[$CACHE_HOST]}:$KV_CTL after $wait_s s (see $log); it is still starting or stuck -- check \`status\`"
  s=$(ctl stats) || die "the cache server answers a ping but not STATS (see $log)"
  if [ "$CS_STORE" = disk ]; then
    echo "$s" | python3 -c 'import json,os,sys
d=json.load(sys.stdin); sys.exit(0 if d.get("store") == "disk" and d.get("disk_dir") == os.path.abspath(sys.argv[1]) and d.get("cap_bytes") == int(sys.argv[2]) * 10**9 else 1)' "$CS_DIR" "$CS_CAP" \
      || die "the cache server is up but its STATS do not show the disk store asked for ($CS_DIR, $CS_CAP GB): $(store_line "$s")"
  else
    echo "$s" | python3 -c 'import json,sys
d=json.load(sys.stdin); sys.exit(0 if d.get("store") != "disk" and d.get("cap_bytes") == int(sys.argv[1]) * 10**9 else 1)' "$CS_CAP" \
      || die "the cache server is up but its STATS do not show the memory store asked for ($CS_CAP GB): $(store_line "$s")"
  fi
  say "the cache server is up: lm://${H_IP[$CACHE_HOST]}:$KV_PORT (control $KV_CTL, cores $KV_CORES), the active store: $(store_line "$s")"
}

setup() {
  local cap=${1:-45} n s t h o br dpid ip a pa b pb A B want got paths
  case "$cap" in *[!0-9]*|""|0) die "CAP_GB must be a positive whole number, not '$cap'" ;; esac
  [ -x "$REPO/.venv_lmcache/bin/python3" ] || die "$REPO/.venv_lmcache/bin/python3 is missing (the KV server runs with LMCache's Python)"
  guard
  if ours; then say "replacing our previous setup"; teardown; fi
  for n in $BRIDGES; do exists_br "$n" && br_ours "$n" && ovs-vsctl --if-exists del-br "$n"; done   # ours, left in the database by a reboot
  # the four listeners must be free BEFORE anything is created (ours were stopped by the teardown above)
  port_taken t 6633 && die "TCP port 6633 (Ryu's OpenFlow) is already in use: $(ss -ltnpH 'sport = :6633' | head -1)"
  port_taken t 8080 && die "TCP port 8080 (Ryu's REST) is already in use: $(ss -ltnpH 'sport = :8080' | head -1)"
  port_taken t 8000 && die "TCP port 8000 (NDTwin's REST) is already in use: $(ss -ltnpH 'sport = :8000' | head -1)"
  port_taken u "$SFLOW_PORT" && die "UDP port $SFLOW_PORT (sFlow) is already in use: $(ss -lunpH "sport = :$SFLOW_PORT" | head -1)"
  echo "$SUDO_USER" > "$MARK"
  # 1. Ryu, as the user
  start_ryu; say "Ryu is listening (OpenFlow 127.0.0.1:6633, REST 127.0.0.1:8080; log $NDTWIN_HOME/logs/ryu.log)"
  # 2. the sFlow collector's address and the bridges
  ip addr add "$ND_COLLECTOR/32" dev lo || die "cannot add $ND_COLLECTOR/32 to lo (run teardown to remove the partial setup)"
  for s in $ND_SWITCHES; do
    IFS=: read -r br dpid ip <<<"$s"
    ovs-vsctl add-br "$br" -- set bridge "$br" other-config:datapath-id="$(printf '%016x' "$dpid")" \
        other-config:disable-in-band=true fail-mode=secure protocols=OpenFlow13 external-ids:rlkv-owner="$SUDO_USER" \
        || die "ovs-vsctl add-br $br failed (run teardown)"
    ip addr add "$ip/32" dev "$br"; ip link set "$br" up
  done
  # switch-to-switch links
  for t in $ND_TRUNKS; do
    IFS=: read -r a pa b pb <<<"$t"; A=$(swport "$a" "$pa"); B=$(swport "$b" "$pb")
    ip link add "$A" type veth peer name "$B" || die "ip link add $A failed (run teardown)"
    ip link set "$A" up; ip link set "$B" up
    ovs-vsctl add-port "${BR_OF[$a]}" "$A" -- set interface "$A" ofport_request="$pa" || die "add-port $A failed (run teardown)"
    ovs-vsctl add-port "${BR_OF[$b]}" "$B" -- set interface "$B" ofport_request="$pb" || die "add-port $B failed (run teardown)"
  done
  # hosts: three namespaces, and the engine host's interface left in the main namespace
  for h in $ND_HOSTS; do
    IFS=, read -r n ip o dpid pa <<<"$h"; A=${H_SWPORT[$n]}; B=${H_IF[$n]}
    ip link add "$A" type veth peer name "$B" address "${H_MAC[$n]}" || die "ip link add $A failed (run teardown)"
    if ! in_root "$n"; then
      ip netns add "$n" || die "ip netns add $n failed (run teardown)"
      ip link set "$B" netns "$n"
      ip netns exec "$n" ip link set lo up
    fi
    inhost "$n" ip addr add "$ip/24" dev "$B"
    inhost "$n" ip link set "$B" up
    ip link set "$A" up
    ovs-vsctl add-port "${BR_OF[$dpid]}" "$A" -- set interface "$A" ofport_request="$pa" || die "add-port $A failed (run teardown)"
  done
  # permanent neighbours: the Ryu app never forwards ARP
  for n in $HOSTNAMES; do
    for o in $HOSTNAMES; do
      [ "$n" = "$o" ] || inhost "$n" ip neigh replace "${H_IP[$o]}" lladdr "${H_MAC[$o]}" dev "${H_IF[$n]}" nud permanent
    done
  done
  # the 10 Gbit/s limit: the middle link only, both directions
  tc qdisc replace dev "$MID_A" root $TBF || die "tc on $MID_A failed (run teardown)"
  tc qdisc replace dev "$MID_B" root $TBF || die "tc on $MID_B failed (run teardown)"
  # the port numbers NDTwin's static file states
  for t in $ND_TRUNKS; do
    IFS=: read -r a pa b pb <<<"$t"
    for want in "$(swport "$a" "$pa"):$pa" "$(swport "$b" "$pb"):$pb"; do
      got=$(ovs-vsctl get interface "${want%%:*}" ofport); [ "$got" = "${want##*:}" ] || die "${want%%:*} got OpenFlow port $got, wanted ${want##*:} (run teardown)"
    done
  done
  for h in $ND_HOSTS; do
    IFS=, read -r n ip o dpid pa <<<"$h"
    got=$(ovs-vsctl get interface "${H_SWPORT[$n]}" ofport); [ "$got" = "$pa" ] || die "${H_SWPORT[$n]} got OpenFlow port $got, wanted $pa (run teardown)"
  done
  # the engine host must reach the cache through its own port, not by a shortcut
  ip -4 route get "${H_IP[$CACHE_HOST]}" 2>/dev/null | grep -q "dev ${H_IF[$GPU_HOST]} " \
      || die "the route to the cache is not through ${H_IF[$GPU_HOST]}: $(ip -4 route get "${H_IP[$CACHE_HOST]}" 2>&1 | head -1) (run teardown)"
  # sFlow towards NDTwin's collector, then the controller
  for n in $BRIDGES; do
    ovs-vsctl -- --id=@sf create sflow agent="$n" target="\"$ND_COLLECTOR:$SFLOW_PORT\"" header=128 sampling="$SAMPLING" polling=0 \
        -- set bridge "$n" sflow=@sf >/dev/null || die "sFlow on $n failed (run teardown)"
    ovs-vsctl set-controller "$n" "$CONTROLLER" || die "set-controller on $n failed (run teardown)"
  done
  say "up: bridges$BRIDGES; namespaces$NAMESPACES; the engine host on ${H_IF[$GPU_HOST]} (${H_IP[$GPU_HOST]}); tbf 10 Gbit/s on $MID_A and $MID_B; sFlow 1-in-$SAMPLING -> $ND_COLLECTOR:$SFLOW_PORT"
  for _ in $(seq 1 30); do [ "$(connected)" = 3 ] && break; sleep 1; done
  [ "$(connected)" = 3 ] || die "only $(connected) of 3 bridges connected to Ryu at $CONTROLLER (see $NDTWIN_HOME/logs/ryu.log; run teardown)"
  discover; sleep 2; discover
  # 3. Ryu's routes (the app sleeps ~60 s on purpose after the third switch joined)
  say "waiting for Ryu's routes (~60 s)"
  paths=0
  for _ in $(seq 1 30); do paths=$(ryu_paths); [ "${paths:-0}" -gt 0 ] && break; sleep 10; done
  [ "${paths:-0}" -gt 0 ] || die "Ryu installed no paths in 5 min (see $NDTWIN_HOME/logs/ryu.log; run teardown)"
  discover
  say "Ryu holds $paths paths (12 expected: 4 hosts x 3 others)"
  ping -c 2 -W 2 -q "${H_IP[$CACHE_HOST]}" >/dev/null 2>&1 || die "the cache's address ${H_IP[$CACHE_HOST]} does not answer a ping from the main namespace (run teardown)"
  # 4. the NDTwin kernel, as root, AFTER the topology (it maps interface indexes to ports once, at start)
  start_twin
  # 5. as the user: the cache, the iperf3 server, the traffic agent
  local log="$REPO/logs/twin_network_kv_server.log"
  as_user mkdir -p "$REPO/logs"
  as_user touch "$log" "$REPO/logs/twin_network_traffic_agent.log"   # the user's files, not root's (the shells below only append)
  ip netns exec "$CACHE_HOST" sudo -u "$SUDO_USER" setsid nohup taskset -c "$KV_CORES" \
      "$REPO/.venv_lmcache/bin/python3" "$REPO/experiments/network_tier/kv_server.py" \
      --host "${H_IP[$CACHE_HOST]}" --port "$KV_PORT" --ctl-port "$KV_CTL" --cap-gb "$cap" >> "$log" 2>&1 < /dev/null &
  ip netns exec "$X1_HOST" sudo -u "$SUDO_USER" taskset -c "$TRAFFIC_CORES" iperf3 -s -D -B "${H_IP[$X1_HOST]}" -p "$IPERF_PORT" \
      --logfile "$REPO/logs/twin_network_iperf3_server.log" || die "the iperf3 server in $X1_HOST did not start (run teardown)"
  rm -f "$TRAFFIC_CMD" "$TRAFFIC_STATUS" "$TRAFFIC_STATUS.events"
  as_user sh -c 'echo off > "$1"' _ "$TRAFFIC_CMD"                     # the user's file: the runner rewrites it without root
  ip netns exec "$X2_HOST" sudo -u "$SUDO_USER" setsid nohup python3 "$REPO/experiments/network_tier/traffic_agent.py" \
      --cmd-file "$TRAFFIC_CMD" --status-file "$TRAFFIC_STATUS" --server "${H_IP[$X1_HOST]}" --port "$IPERF_PORT" \
      --cores "$TRAFFIC_CORES" >> "$REPO/logs/twin_network_traffic_agent.log" 2>&1 < /dev/null &
  for _ in $(seq 1 30); do ctl ping >/dev/null 2>&1 && break; sleep 1; done
  ctl ping >/dev/null 2>&1 || die "kv_server does not answer on ${H_IP[$CACHE_HOST]}:$KV_CTL (see $log; run teardown)"
  for _ in $(seq 1 10); do [ -s "$TRAFFIC_STATUS" ] && break; sleep 1; done
  [ -s "$TRAFFIC_STATUS" ] || die "the traffic agent wrote no status to $TRAFFIC_STATUS (see $REPO/logs/twin_network_traffic_agent.log; run teardown)"
  say "up: lm://${H_IP[$CACHE_HOST]}:$KV_PORT (control $KV_CTL, cap $cap GB, cores $KV_CORES); iperf3 server ${H_IP[$X1_HOST]}:$IPERF_PORT and the traffic agent (control file $TRAFFIC_CMD, cores $TRAFFIC_CORES); NDTwin $TWIN_API; Ryu $RYU_API"
}

case "$CMD" in
  setup) setup "${2:-45}" ;;
  status) status ;;
  cache-server) cache_server "${2:-}" "${3:-}" "${4:-}" ;;
  teardown)
    if ! ours; then
      left=""; for n in $BRIDGES; do exists_br "$n" && br_ours "$n" && left="$left $n"; done
      [ -n "$left" ] || die "nothing of ours to tear down ($MARK absent, no bridge of ours)"
      say "marker absent (reboot?) but bridges of ours remain in the OVS database:$left"
      ovs-vsctl --timeout=5 show >/dev/null 2>&1 || die "ovs-vsctl cannot reach the database"
      stop_twin
      for n in $left; do ovs-vsctl --if-exists clear bridge "$n" sflow; ovs-vsctl --if-exists del-br "$n"; done
      stop_ryu
      say "removed:$left"; exit 0
    fi
    teardown ;;
  *) die "usage: sudo bash $0 [setup [CAP_GB]] | status | teardown" ;;
esac
