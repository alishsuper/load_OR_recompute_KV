# network_tier -- the KV cache on another machine, reached over a shared 10 Gbit/s link (one link: result 12-07; with NDTwin: built, its pilot needs the sudo setup; both decisions: built 12-08, its pilot next)

The question: with the KV cache held remotely, does decision 1 -- pricing "load over the network" from the link's live state, as it
prices the SSD -- follow the best of always-load and always-recompute while the link's load changes? A first test on an emulated
10 Gbit/s link showed the case exists: with both GPUs fetching (one half of a hit each) beside 8-16 competing flows, a 208 MiB
fetch ran at 217-250 MB/s against a 230 MB/s break-even (62 % of fetches below it at 16 flows).

The link is emulated on this one machine: a network namespace `kvsrv` holds the remote cache, joined to the main namespace by a
veth pair with a 10 Gbit/s token bucket (tc tbf) on both ends. The engine (vLLM + LMCache + our hook) runs as usual in the main
namespace with LMCache's remote backend pointed at the cache (`remote_url = lm://10.77.0.2:65432`), so every remote load and store
crosses the limited link.

## The pieces

| file | what it is |
|---|---|
| `kv_server.py` | the remote cache: LMCache 0.5.4's `lm://` server protocol (PUT / GET / EXIST / HEALTH, handled as LMCache's own server handles them) plus an LRU byte cap (`--cap-gb`), a control port (data port + 1) with CLEAR and STATS, and counters. LMCache's own server keeps everything in an unbounded dict and cannot be emptied between runs. Runs with `.venv_lmcache`'s Python. |
| `kv_server_ctl.py` | control client, standard library only: `stats` / `clear` / `ping` against the control port, from any process or namespace |
| `setup_netns.sh` | the ONE root step: the namespace, the veth pair, the 10 Gbit/s token buckets, and the cache server and an iperf3 server started inside the namespace as your own user, on the last 4 cores |

| `run_network_tier.sh` | one session: four arms (x decision 1 + the network tier, n always recompute, a always load, e the offline estimate), 2,000 requests, phases quiet / link busy; or the PILOT (a and x, 600 requests); the server cleared and checked empty before every arm; the link's counters sampled every 2 s |
| `launch_network_tier.sh` | held until `logs/T279_GO`; refuses without the link and the server, with `logs/ARM_ALERT`, or (full mode) without the pilot's measured quiet link rate; `logs/DRIVE_HOLD` does not stop it (no SSD writer here) |

The engine side is a switch in `lmcache_hook/` (`RLKV_SCHED_NET_TIER`, `RLKV_SCHED_NET_DEV`; `config/README.md`); the competing
traffic is the co-tenant driver's phase letter `n` (`tools/cotenants/cotenant_schedule.sh`); the reader is
`tools/analysis/analyze_network_tier.py`; the registration (a DRAFT until the pilot) is `docs/notes/network_tier_2026-12-05.md`.

## The sequence

```bash
sudo bash experiments/network_tier/setup_netns.sh                       # 1. once after each reboot (needs your password)
touch logs/T279_GO
RLKV_T279_MODE=pilot setsid nohup bash experiments/network_tier/launch_network_tier.sh > /dev/null 2>&1 &   # 2. the pilot (~1 h)
.venv/bin/python3 tools/analysis/analyze_network_tier.py --pilot lm_ntp1    # 3. read it: hit share, link rate quiet / busy, the cap
# 4. fix the cap / request set / flow count if needed, write the measured quiet link rate into the registration, then:
RLKV_T279_MODE=full RLKV_T279_QUIET_MBPS=<from the pilot> setsid nohup bash experiments/network_tier/launch_network_tier.sh > /dev/null 2>&1 &
.venv/bin/python3 tools/analysis/analyze_network_tier.py --session lm_nt1 lm_nt2    # 5. the registered reading
```

## The one sudo command (after each reboot)

```bash
sudo bash experiments/network_tier/setup_netns.sh            # setup, cache cap 45 GB (setup 30 for 30 GB)
sudo bash experiments/network_tier/setup_netns.sh status     # counters, token buckets, processes, the cache's STATS
sudo bash experiments/network_tier/setup_netns.sh teardown   # remove everything it made
```

It refuses to touch a namespace, interface or subnet it did not create (marker `/run/rlkv-kvsrv.owner`). After it, nothing needs
root: `python3 experiments/network_tier/kv_server_ctl.py clear --host 10.77.0.2 --port 65433` empties the cache before a run, and
competing traffic is `iperf3 -c 10.77.0.2 -R -P N` from the main namespace.

## With NDTwin (T280): the cache three switches away, the busy link in the middle

When the path to the cache crosses several switches and the congestion sits on a link in the middle, the GPU host's own interface
counters carry only its own bytes: the busy flag of `RLKV_SCHED_NET_DEV` reads quiet for ever. NDTwin (a network digital twin)
reports every link's load over REST; on 12-07 its figure for the middle link matched the link's byte counters within 1 %, about
0.4 s late. Two pieces bring it to the rule:

- `twin_poller.py` (standard library only) reads `GET http://127.0.0.1:8000/ndt/get_graph_data` every second, takes our path as
  directed switch hops, and writes one small state file atomically: the hops, the smallest left bandwidth (`path_left_bps`), the
  largest utilisation (`path_util`), whether every hop is up. Any API failure writes `"ok": false`; on SIGTERM it writes
  `"ok": false` and exits.

  ```bash
  python3 experiments/network_tier/twin_poller.py --path 3-2,2-1 --out /dev/shm/rlkv_twin_<arm>.json [--log <file>] &
  python3 experiments/network_tier/twin_poller.py --selftest      # a fake API on localhost; touches nothing
  ```

- the hook's switch `RLKV_SCHED_NET_TWIN=/dev/shm/rlkv_twin_<arm>.json` (with `RLKV_SCHED_NET_TIER=1`, `RLKV_SCHED_DEVQ=1` and
  `RLKV_SCHED_NET_DEV`): the busy flag is stepped from the file's records -- busy at once when `path_util` >=
  `RLKV_SCHED_NET_TWIN_UTIL` (0.5) or the path is down, quiet after `RLKV_SCHED_DEVQ_N` quiet records. Everything after the flag
  is stage 1's (the calibrated quiet rate while quiet, the rule's own recent loads while busy, no test read while busy). A file
  that is missing, not ok or older than `RLKV_SCHED_NET_TWIN_STALE_S` (3 s) is absent: the flag then comes from the interface's
  counters as before, and the window is counted (`sched_net_twin_stale`). `RLKV_SCHED_NET_TWIN_MODE=rate` also prices the remote
  part at no more than `path_left_bps` / 8 / the GPU workers while the twin reads busy and the rule has no fresh sample of its own.
  `usage` is all traffic on the hop, ours included, and "left" is not the rate a new load would get: a flag and a ceiling, not a price.

### The topology, the traffic and the run

```
this host (main namespace)     ndx1 10.78.0.3                    ndx2 10.78.0.4     ndcache 10.78.0.2
ndgpu0 10.78.0.1               (iperf3 server)                   (traffic agent)    (kv_server.py)
        |                        |                                  |                  |
       nds1 ------------------- nds2 ========= 10 Gbit/s ========= nds3
              (unlimited)             tc tbf, both directions
```

| file | what it is |
|---|---|
| `setup_twin_topology.sh` | the ONE root step: Ryu with NDTwin's app (as you), three Open vSwitch bridges with sFlow, the namespaces, the engine host's port `ndgpu0` in the main namespace, the 10 Gbit/s token bucket on the middle link only, then NDTwin's kernel (as root), then -- as you -- the cache in `ndcache`, an iperf3 server in `ndx1` and the traffic agent in `ndx2`. `status`, `teardown`. NDTwin and Ryu come from `NDTWIN_HOME` (default `~/rlkv_ops/step29/stage2`), not from this repository; it refuses if they are missing |
| `traffic_agent.py` | standard library only; runs inside `ndx2` and starts / stops the competing flows (ndx2 -> ndx1: the middle link only, in the direction of a load) as its control file says: `off`, `on <flows>`, `onoff <flows> <on_s> <off_s>`. It writes its state every second and the time of every switch; a command nobody has touched for 30 s is switched off |
| `run_twin_network.sh` | one session: arms w (the rule with its own port's view), t (+ the twin), o (the oracle: the middle link's true counters), n, a, e -- 2,000 requests, phases quiet / steady busy / on-off; or the PILOT (a w t o r, 600 requests). Beside every arm: the poller, the middle link's counters every second, the agent's switches, the decision lines with their times |
| `launch_twin_network.sh` | held until `logs/T280_GO`; refuses without the topology, the cache, NDTwin's API, the agent, with `logs/ARM_ALERT`, or (full mode) without the pilot's quiet path rate; `logs/DRIVE_HOLD` does not stop it |

The competing traffic is the co-tenant driver's letters `t` (steady) and `o` (on / off every 20 s); the reader is
`tools/analysis/analyze_twin_network.py`; the registration (a DRAFT until the pilot) is `docs/notes/twin_network_2026-12-07.md`.

```bash
sudo bash experiments/network_tier/setup_twin_topology.sh               # 1. once after each reboot (~2 min: Ryu waits 60 s before it installs its routes)
sudo bash experiments/network_tier/setup_twin_topology.sh status        #    bridges, the token bucket, NDTwin (7 nodes / 12 edges), the cache, the agent
touch logs/T280_GO
RLKV_T280_MODE=pilot setsid nohup bash experiments/network_tier/launch_twin_network.sh > /dev/null 2>&1 &   # 2. the pilot (~2.5 h, five arms)
.venv/bin/python3 tools/analysis/analyze_twin_network.py --pilot lm_twp1    # 3. read it: is the host blind? does w react late? the twin's figure; the quiet rate
# 4. write the pilot's settings into the registration (or its finding, if w leaves nothing for the twin to add), then:
RLKV_T280_MODE=full RLKV_T280_QUIET_MBPS=<from the pilot> setsid nohup bash experiments/network_tier/launch_twin_network.sh > /dev/null 2>&1 &
.venv/bin/python3 tools/analysis/analyze_twin_network.py --session lm_tw1 lm_tw2    # 5. the registered readings R1, R2, R3
sudo bash experiments/network_tier/setup_twin_topology.sh teardown      # 6. when done: removes everything the setup made and stops NDTwin and Ryu
```

What the sudo step changes on the server, all removed by `teardown`: the bridges `nds1`-`nds3` (tagged `external-ids:rlkv-owner`)
with one sFlow record each, the namespaces `ndcache` `ndx1` `ndx2`, six veth pairs (`snds*-eth*`, `ndgpu0` ...), `10.78.0.1/24` on
`ndgpu0`, `192.168.123.1/32` on `lo` and `192.168.123.11-13/32` on the bridges, the token bucket on `snds2-eth2` and `snds3-eth1`,
the marker `/run/rlkv-ndtwin.owner`, two files in `/dev/shm`, and the processes: Ryu (yours; 127.0.0.1:6633 and :8080), NDTwin's
kernel (root; 127.0.0.1:8000 and UDP 6343), the cache, the iperf3 server and the agent (yours). It refuses to touch a name or
subnet it did not create, and never the one-link setup above (`setup_netns.sh`), which can stay up -- but its cache holds up to
45 GB of host memory, so tear it down before a run here. Never `sudo mn -c`: it deletes every bridge on the machine.

Tests: `tests/test_network_twin_rule.py` (the poller against a fake API, the flag's hysteresis from a fake state file, the
fallback, the rate mode, the switch off changing nothing, the effect gate's checks) and `tests/test_twin_network_experiment.py`
(the root step's text and its refusal as a non-root user, a real traffic agent with a fake client, the driver's letters t and o,
the runner's environment per arm, the reader on synthetic logs).

## Both decisions on the network tier (T281, stage 3) -- the preload while a request waits, from the remote cache

Stages 1 and 2 ran decision 1 only. In stage 2 a request waited ~20 s before admission, and on the busy middle link the rule
recomputed nearly every remote hit. Stage 3 adds decision 2 on the same network: while a request waits, its KV is fetched from
the remote cache into CPU memory, so the hit loads from CPU memory at admission -- and the twin's view of the middle link gates
the start of each fetch. Nothing new needs root: the topology of stage 2 is used as it stands.

| file | what it is |
|---|---|
| `run_network_preload.sh` | one session on stage 2's network: arms t (decision 1 + the twin: the control), u (t + the preload from the remote cache, not gated), v (u + the twin's deadline gate), b (the smarter blind rule: decision 1 with its busy flag from its own remote loads, no twin), n, a -- 2,000 requests, phases quiet / steady busy / on-off; or the PILOT (t u v b, 600 requests). Stage 2's samplers run beside every arm. `RLKV_T281_QUIET_MBPS` (registered: 540, from stage 2's pilot); arm k (the skip gate) only with `RLKV_T281_SKIP_ARM=1`; `RLKV_T281_EVERY_RANK=1` adds `RLKV_SCHED_CPU_EVERY_RANK=1` to the preload arms (off unless the registration names it) |
| `launch_network_preload.sh` | held until `logs/T281_GO`; refuses without the topology, the cache, NDTwin's API, the agent, with `logs/ARM_ALERT`, and -- full mode -- while the registration does not read BINDING; `logs/DRIVE_HOLD` does not stop it |

Added 12-09 (the registration's addendum), arms c and d -- the two rows WITHOUT the twin: c is arm b's flag from its own loads
plus the remote preload, not gated (decision 1 + always preload); d is c plus `RLKV_PREFETCH_NET_SELF_GATE=deadline`, the deadline
gate on the host's own measurements (decision 1 + decision 2). The full session's list is now t u v b c d n a; in a session whose
other cells are banked only c and d run (they are later in time than the cells they are compared with -- the addendum says so).
The reader adds, described: d - v, c - u, d - c, d - b.

The engine side: `RLKV_PREFETCH_NET=1` (the preload fetches a waiting request's chunks from LMCache's remote backend, one chunk at
a time on the worker's one connection, yielding to lookups and admission-time loads) and `RLKV_PREFETCH_NET_TWIN_GATE=deadline|skip`
(the start of a preload gated on the path's state from the twin) in `lmcache_hook/rlkv_prefetch.py` (`lmcache_hook/README.md`,
`config/README.md`), and `RLKV_SCHED_NET_SELF_FLAG=1` in `lmcache_hook/rlkv_sched_rule.py` (arm b: the busy flag from the rule's own
remote reads). The reader is `tools/analysis/analyze_network_preload.py`; the registration (a DRAFT until the pilot) is
`docs/notes/network_preload_2026-12-08.md`.

```bash
sudo bash experiments/network_tier/setup_twin_topology.sh status        # 1. stage 2's topology must be up (set it up as above if not)
touch logs/T281_GO
RLKV_T281_MODE=pilot setsid nohup bash experiments/network_tier/launch_network_preload.sh > /dev/null 2>&1 &   # 2. the pilot (~2.5 h, arms t u v b)
.venv/bin/python3 tools/analysis/analyze_network_preload.py --pilot lm_txp1   # 3. read it: does the preload run? does the guard hold? what does the gate refuse? the noise
# 4. write the pilot's findings and the bars into the registration and set its status to BINDING, then:
RLKV_T281_MODE=full setsid nohup bash experiments/network_tier/launch_network_preload.sh > /dev/null 2>&1 &    # 5. lm_tx1 (forward), lm_tx2 (reverse): six arms each, ~18 h
.venv/bin/python3 tools/analysis/analyze_network_preload.py --session lm_tx1 lm_tx2   # 6. the registered readings R1 (v - t), R2 (v - u), R3 (v against the best fixed policy), R4 (t - b, v - b)
# 7. (added 12-09) arms c and d into the two banked sessions: keep the chain logs (the runner starts them anew), then resume -- banked cells are skipped
for s in tx1 tx2; do cp -p logs/t281_network_preload_${s}_chain.log logs/t281_network_preload_${s}_chain.log.before_cd; done
touch logs/T281_RESUME logs/T281_GO
RLKV_T281_MODE=full setsid nohup bash experiments/network_tier/launch_network_preload.sh > /dev/null 2>&1 &    #    lm_tx1: c then d; lm_tx2: d then c (~5.5 h)
```

Tests: `tests/test_network_preload_hook.py` (the fetch path, the guard, the gate on fake twin records, the switches unset
changing nothing, LMCache 0.5.4's real storage manager against a real `lm://` server on localhost: a preloaded hit is a CPU hit
at admission, the effect gate's checks), `tests/test_network_self_flag.py` (arm b's flag: the streak, the probe that clears it,
the switch unset changing nothing, refused beside the twin) and `tests/test_network_preload_experiment.py` (the runner's environment per arm and its
preflight, the launcher's refusals, the reader on synthetic logs, the documents).

Tests: `tests/test_network_tier_kv_server.py` (a real server on localhost: LMCache's raw protocol, LMCache's own `lm://` client
storing and reading through it, the LRU cap, CLEAR and STATS) and `tests/test_network_tier_setup_netns.py` (the setup's text and
syntax; as a non-root user it refuses before touching anything).
