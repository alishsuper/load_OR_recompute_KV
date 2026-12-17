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
| `kv_server_ctl.py` | control client, standard library only: `stats` / `clear` / `ping` / `rates` (two STATS an interval apart, as MB/s) against the control port, from any process or namespace |
| `kv_disk_store.py` | the server's optional disk-backed store (`kv_server.py --disk-dir <dir> --disk-cap-gb <N>`): the chunks in files on a drive instead of in RAM, so the cache can hold hundreds of GB; see "The cache on a drive" below |
| `kv_server_throughput.py` | PUT then GET objects of one size from N connections against a running server and print the MB/s of each: is the server, the drive or the link the bottleneck? |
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

## The cache on a drive (`--disk-dir`): hundreds of GB behind the cache server

By default the server keeps every chunk in RAM under `--cap-gb` (45 GB in the runs above). With `--disk-dir` the chunks are files
on a drive and the server's memory holds only the index; nothing else about the server changes (the same protocol, the same
control port), and without the option nothing changes at all.

```bash
.venv_lmcache/bin/python3 experiments/network_tier/kv_server.py --host 10.78.0.2 --port 65432 --ctl-port 65433 \
    --disk-dir <a directory on the drive> --disk-cap-gb 400
python3 experiments/network_tier/kv_server_ctl.py rates --host 10.78.0.2 --port 65433 --interval 5     # MB/s in and out, the drive's reads and writes
.venv_lmcache/bin/python3 experiments/network_tier/kv_server_throughput.py --host 10.78.0.2 --port 65432 --mb 16 --objects 128 --clients 2
```

| option | default | what it does |
|---|---|---|
| `--disk-dir <dir>` | (none: the memory store) | one file per chunk under it, `<2 hex>/<sha1 of the key>.<sequence>` (256 subdirectories); the keys stay in the in-memory index. `--cap-gb` is then not used: there is no memory copy of any chunk, every GET is a file read |
| `--disk-cap-gb <N>` | required with `--disk-dir` | LRU cap on the directory in GB (1e9), counted in allocated 4 KiB blocks; room is made (least recently used files unlinked) BEFORE an object is written, so the directory never exceeds it. Refused if larger than the file system's free space |
| `--page-cache` | off | let the page cache serve reads. Default: every read comes from the device |
| `--no-o-direct` | off | bypass the page cache by dropping pages (`posix_fadvise`) instead of O_DIRECT reads; chosen automatically, with the reason in STATS, where O_DIRECT cannot be opened or on tmpfs |
| `--io-threads <n>` | 8 | how many connections read files at once (and, separately, write) |

**The directory is the server's own.** It is emptied when the server starts and on CLEAR -- walked and unlinked, then checked
empty (a failed clear answers `"ok": false`). A directory that is not empty and does not carry the marker file
`.rlkv_kv_server_store` is refused before anything is touched (exit 2), so a wrong path cannot delete anything; the marker is
locked while a server runs, so two servers cannot share a directory. `kv_server_ctl.py clear` waits up to 300 s for the answer.

**Reads come from the device, not from memory.** The host has more than 100 GB of free RAM: left alone, Linux would keep the
chunks it wrote in the page cache and serve most GETs from there, and the run would measure memory (the page cache served up to
all of a tier arm's loads on this machine before). So the files are read with O_DIRECT into a page-aligned buffer (`"bypass":
"o_direct"` in STATS). Writes are buffered, with no sync in the request path -- a sync per object would hold stores to the
drive's synchronous rate, which no LMCache disk tier does -- and two background threads write each stored object out
(`sync_file_range`) and drop its pages, so stored chunks do not pile up in host memory either. Measured 12-09 on a temporary
directory (ext4 on NVMe, 16 MiB objects, loopback): the server process's own `read_bytes` and the device's sector counters both
moved by the bytes fetched (6.44 GB for 6.44 GB); with `--page-cache` the same reads of just-written objects move the
process's `read_bytes` by less than a tenth of them (both are tests).

**What STATS adds** (`"store": "disk"`): `files`, `disk_bytes` (allocated), `evictions` / `evicted_bytes`, `read_count` /
`read_bytes` / `read_seconds`, `write_count` / `write_bytes` / `write_seconds` (seconds are summed over connections; write
seconds time the buffered write), `slowest_read_ms` / `slowest_write_ms` since the previous STATS (so one reader only: a second
one resets it for the first), `read_errors` / `write_errors` / `last_error`, `drop_pending` / `drop_pending_bytes` (stored objects
not yet written out: a backlog that keeps growing is a drive slower than the stores arriving), `bypass` and `bypass_note`.
These are counters for the caller's guard; the server takes no decision from them.

**Not built:** a hot set in memory in front of the drive (every GET is a device read; an option for later if a run wants it).

Tests: `tests/test_kv_disk_store.py` -- in-process: objects of 0, 1, 4095, 4096, 4097 and 16 MiB + 3 bytes byte-exact in each
mode, the LRU cap with the files really unlinked, CLEAR, the refusals, reads counted at the device, a slow read not holding up
other requests, threads under eviction; and against a real server: the memory store's own protocol checks (LMCache's raw
protocol and its `lm://` client) on the disk store, several connections at once, the command line, the memory store's STATS
unchanged.

## The experiment on the drive (T282, stage 4) -- the same network, the remote cache at the local tier's size

Stage 3 held 45 GB of KV in the cache server's memory, and about 27 % of the requests had a hit (the local tier of the published
table: about 86 %). Stage 4 runs stage 3's arms with the server's store on an NVMe drive under a 400 GB cap: do the decisions and
the twin matter more once the cache is that large? One session, so every reading is described.

| file | what it is |
|---|---|
| `setup_twin_topology.sh cache-server memory [CAP_GB] \| disk <dir> <cap-gb>` | the root step's narrow sub-command: stops ONLY the cache server inside its namespace and starts it again with the given store (same user, cores, address, ports), waiting until its control port answers -- up to `KV_RESTART_WAIT_S` (1800 s; a disk store empties its directory before it listens). The network, Ryu, the NDTwin kernel, iperf3 and the traffic agent are not touched. `<dir>` is made by the user first (`mkdir`, not sudo) and must belong to the user. `status` says which store is active |
| `run_network_cache_on_a_drive.sh` | one session (lm_ty1): arms v d u c a, 2,000 requests, stage 3's schedule; or the PILOT (lm_typ1: arm u, 300 requests, q t q of 100). It sources `run_network_preload.sh` -- unchanged, up to the line where that file's own arm list begins -- for everything an arm runs (environments, preflight, engine, samplers, checks) and adds the store's checks, the drive guard and the holds. Refuses unless the server's STATS say disk, the registered directory and cap, reads past the page cache; CLEARs the store before every arm (waits up to `RLKV_T282_CLEAR_WAIT_S`, 900 s) and requires it empty in the index and on the drive; clears the SSD runs' residue on the drive at its start; stops on `logs/DRIVE_HOLD`, `logs/ARM_ALERT`, `logs/T282_HOLD`. `RLKV_T282_STORE_DIR` (/mnt/tier/kv_cache_store), `RLKV_T282_CAP_GB` (400) |
| `launch_network_cache_on_a_drive.sh` | held until `logs/T282_GO`; refuses without the topology, the twin, the agent, the disk store as registered, with `logs/ARM_ALERT` or `logs/DRIVE_HOLD`, and -- full mode -- while the registration does not read BINDING; empties the store, then passes the launch gate (room and drive checks apply: this run writes to the tier drive) |
| `tools/guards/kv_drive_guard.py` | beside every arm: the server's STATS and the device's counters every 5 s -> `logs/kv_drive_guard_<arm>.csv` (GET / PUT MB/s, the device's read / write MB/s, the slowest read and write, the write backlog, no-room and error counts). Stops the arm -- `logs/DRIVE_HOLD`, `logs/ARM_ALERT`, the client ended, nothing restarted -- on any read / write / write-out error, the slowest read of a chunk above 500 ms in 3 of 5 samples, the backlog above 4 GB and growing in 6 samples in a row, `put_no_room`, or a server that is silent for 900 s or no longer on the drive (`RLKV_KV_GUARD_*`; `logs/KV_DRIVE_GUARD_HOLD` makes it record only) |

```bash
df -h /mnt/tier; du -sh /mnt/tier/*                                     # 0. what is on the drive now (the runner clears lmcache_disk/ and ssd_tier/ itself)
mkdir -p /mnt/tier/kv_cache_store                                       # 1. the store's directory, made by you (not by root)
sudo bash experiments/network_tier/setup_twin_topology.sh cache-server disk /mnt/tier/kv_cache_store 400    # 2. the cache server onto the drive; the network stays up
sudo bash experiments/network_tier/setup_twin_topology.sh status        #    "the active store: disk /mnt/tier/kv_cache_store, cap 400 GB, reads bypass the page cache by o_direct"
touch logs/T282_GO
RLKV_T282_MODE=pilot setsid nohup bash experiments/network_tier/launch_network_cache_on_a_drive.sh > /dev/null 2>&1 &   # 3. the pilot (arm u, 300 requests)
.venv/bin/python3 tools/analysis/analyze_network_preload.py --drive-pilot lm_typ1      # 4. read it: the drive guard's numbers, the store's line, the hit share
# 5. write the pilot's findings into the registration and set its status to BINDING, then:
RLKV_T282_MODE=full setsid nohup bash experiments/network_tier/launch_network_cache_on_a_drive.sh > /dev/null 2>&1 &    # 6. lm_ty1: v d u c a (~8 h)
.venv/bin/python3 tools/analysis/analyze_network_preload.py --drive-session lm_ty1 --reuse-recompute lm_tx1 lm_tx2      # 7. the described readings
sudo bash experiments/network_tier/setup_twin_topology.sh cache-server memory 45        # 8. back to the memory store (the directory's files stay until the next disk start or an rm)
```

The registration (a DRAFT until the pilot): `docs/notes/network_cache_on_a_drive_2026-12-09.md`. Tests:
`tests/test_network_cache_on_a_drive.py` (the sub-command's arguments and its restart against stubs, the runner's arms, store
checks and holds, the launcher's refusals, the reader on synthetic logs, the documents) and `tests/test_kv_drive_guard.py` (the
stop rule on synthetic sample sequences -- one slow sample is not a stop -- the device's counters, the stop's files, a live
loop against a fake server).

## Decision 2 fetches what fits (T285) -- a prefix instead of all or nothing, one decision for both workers

In stage 4 the all-or-nothing gate (v) was slower than always preloading (u). Each GPU worker took the decision alone: 214 of
the 275 refused requests were refused by one worker only, the other fetched a half that no decision could use, and a refused
request had nothing in CPU memory at its admission. The gate's third mode, `fit` (`RLKV_PREFETCH_NET_TWIN_GATE=fit`,
`RLKV_PREFETCH_NET_SELF_GATE=fit`; `lmcache_hook/rlkv_net_fit.py`), has the scheduler compute at arrival, once for both workers,
how many chunks fit the predicted wait, and each worker fetches that prefix.

| arm | what it is |
|---|---|
| f | v with the twin's gate in fit mode (decision 1 + decision 2 with the twin, decision 2 fetching what fits) |
| g | d with the gate without the twin in fit mode |
| h | f + the arrival lookup in one exchange with the cache server (only on a tree that has that switch) |
| i | g + the same (no twin) |

They are cells of the two runners above, run only when named: `RLKV_T282_ARMS` on the drive (the session then runs its cells in
the order named, so each fit arm can sit between the arms it is read against), `RLKV_T281_FIT_ARMS` in stage 3's runner. The
runner's preflight asks each for its banners and compares its environment with the arm it changes (the gate's mode only). The
effect checks: preloads started; the workers received the scheduler's number; once the path has been busy, a preload cut to a
prefix. The launcher refuses them while the registration reads DRAFT.

```bash
# the cache server on the drive and the topology as for stage 4 (steps 0-2 above); the registration made BINDING first
touch logs/T282_GO
RLKV_T282_MODE=full RLKV_T282_SESSIONS="tz1 forward" RLKV_T282_ARMS="v f u d g c" setsid nohup bash experiments/network_tier/launch_network_cache_on_a_drive.sh > /dev/null 2>&1 &
.venv/bin/python3 tools/analysis/analyze_network_preload.py --fit-session lm_tz1 --reuse-recompute lm_tx1 lm_tx2
# only the fit's arms in a session of their own, read against stage 4's (another day: printed "not side by side"):
#   RLKV_T282_ARMS="f g" ...;  analyze_network_preload.py --fit-session lm_tz1 --controls lm_ty1 --reuse-recompute lm_tx1 lm_tx2
```

The registration (a DRAFT): `docs/notes/network_decision2_fetches_what_fits_2026-12-10.md`. Tests: `tests/test_rlkv_net_fit.py`
(the rule, the number in the lookup id, the workers' files, the cut and the second cut, the older modes untouched, and on
LMCache's real storage manager against a real server on localhost: a prefix in CPU memory is a shorter CPU hit) and
`tests/test_network_decision2_fetches_what_fits.py` (the arms, the preflight, the effect checks, the reader, the documents).

## CPU-busy phases on the network tier (T287) -- built 12-11, a DRAFT registration, nothing run

The network runs had no phase with the CPU busy; the local run whose load changes has, and decision 2 led there. One option of
the drive-store runner adds them: `RLKV_T282_SCHEDULE=cpu` turns the full session's ten phases of 200 into
`q,t,q,c,q,x,q,c,q,x` -- c the CPU busy (that run's own job, `tools/cotenants/cpu_cotenant.py`, 44 workers copying 256 MB each,
started and stopped by the same driver), x the middle link steadily busy AND the CPU busy (a new letter of
`tools/cotenants/cotenant_schedule.sh`). Unset (or `link`) nothing changes: the schedule, the arms and every earlier session
read as before.

- **The cores.** That job is not pinned in the local run. Here the cache server (cores 44-47) stands for another machine, so
  the job runs under `taskset -c 0-43` (`RLKV_T282_CPU_CORES`); the runner reads the cache server's affinity from the process
  and refuses a list that meets it.
- **Before the first arm:** the job's selftest; another user's work on the CPU (60 s; a hold and an alert, again before every
  arm); and 15 s of the job and the link's traffic together with no engine -- the box at least 85 % busy, the middle link at
  600 MB/s or more, the twin and the cache server answering -- or no arm starts.
- **In the arm** the reader's effect check (stage 3's, `--effect` / `--effect-live`) also asks that the job started in its
  phases and in no other, did not die, kept the box at least 85 % busy while it ran, and that the box was under 30 % busy
  while it did not.
- **The reader** (`--fit-session`, `--drive-session`) reads such a session by its own phase types: quiet / steady busy / CPU
  busy / link + CPU / whole run, with the same paired block bootstrap.

```bash
# the cache server on the drive and the topology as for stage 4; the registration made BINDING first
touch logs/T282_GO
RLKV_T282_MODE=full RLKV_T282_SCHEDULE=cpu RLKV_T282_SESSIONS="uc1 forward" RLKV_T282_ARMS="p h q i" setsid nohup bash experiments/network_tier/launch_network_cache_on_a_drive.sh > /dev/null 2>&1 &
.venv/bin/python3 tools/analysis/analyze_network_preload.py --fit-session lm_uc1
```

The registration (a DRAFT): `docs/notes/network_cpu_busy_phases_2026-12-11.md` -- with the case read before building: the fit
gate without the twin (arm i) prices with the worker's own end-to-end rate and so sees a busy CPU; the gate with the twin (arm
h) prices a path the twin reads quiet at the calibrated 540 MB/s and does not. Tests: `tests/test_network_cpu_busy_phases.py`.

## The lookup in one round trip (T284, stage 3b) -- built 12-10, a DRAFT registration, nothing run

With the remote preload on, every waiting arrival is looked up on the remote cache on the scheduler's path. LMCache's `lm://`
client asks one EXIST a chunk, each a round trip on the worker's one data socket, behind whatever preload chunk, load or store
is on it: in the finished runs a lookup cost 100-150 ms on average and up to 3 s (lm_tx1 u: 191 s of the scheduler's time; lm_ty1
u: 284 s), and a lookup that asks a single key cost nearly as much as one that asks 13 -- most of it is the wait for the socket.
The fix has three switches in `lmcache_hook/` (all off by default; `config/README.md`) and one addition to the cache server:

| piece | what it does |
|---|---|
| `kv_server.py`, control port | `EXISTS <a JSON list of key strings>` -> `{"ok": true, "n": N, "found": "1101..."}`: which keys are stored, one exchange, memory store and disk store; the connection takes more queries; no EXIST counter and no LRU position moves; STATS gains `batch_exists` / `batch_keys` / `batch_hits` only once one was served. On the control port because LMCache's data protocol carries one key a message and rejects an unknown command. **A server started before 12-10 does not have it: restart the cache server (the `cache-server` sub-command) before an arm p, q or r** |
| `kv_server_ctl.py exists` | exit 0 from a server with the query, 1 from one without -- the runners ask before each such arm |
| arm `p` (= u + `RLKV_PREFETCH_NET_BATCH_LOOKUP=1`) | the arrival lookup's remote part in one exchange, on a connection of the worker's own |
| arm `q` (= c + the same) | the same without the twin |
| arm `r` (= p + `RLKV_PREFETCH_NET_LOOKUP_SKIP=1`) | and no lookup at all while the twin's flag reads busy and not one chunk fits the predicted wait |
| arm `y` (= v + `RLKV_PREFETCH_NET_BATCH_LOOKUP=1`) | decision 2 with the twin's gate, the lookup in one exchange: does v - u close once the lookup is cheap? (y - p) |

No arm of stage 3 or 4 changed, and no new runner: both runners take the new arms (p q r y) through options.

```bash
sudo bash experiments/network_tier/setup_twin_topology.sh cache-server memory 45        # 1. the user: restart the cache server on the new code (memory store)
python3 experiments/network_tier/kv_server_ctl.py exists --host 10.78.0.2 --port 65433   # 2. it must answer {"ok": true, "n": 0, "found": ""}
# 3. the 45 GB memory store: stage 3's runner, the pairs side by side (u p, v y, c q, then r); RLKV_T281_SCHED_BATCH=1 adds the admission-time lookup
RLKV_T281_SESSIONS="<suffix> forward" RLKV_T281_LOOKUP_ARMS="p q r y" RLKV_T281_ONLY_ARMS="u p v y c q r" RLKV_T281_MODE=full \
  setsid nohup bash experiments/network_tier/launch_network_preload.sh > /dev/null 2>&1 &
.venv/bin/python3 tools/analysis/analyze_network_preload.py --session lm_<suffix>        # 4. p - u, q - c, r - p; the lookup's cost per arm and phase type
# 5. the 400 GB disk store (the user first: ... cache-server disk /mnt/tier/kv_cache_store 400): stage 4's runner
#    RLKV_T282_ARMS takes p q r y beside v d u c a and runs the cells in the order named: the lookup's arms alone (their controls in lm_ty1 / lm_ty2) ...
RLKV_T282_SESSIONS="<suffix> forward" RLKV_T282_ARMS="p y q" RLKV_T282_MODE=full \
  setsid nohup bash experiments/network_tier/launch_network_cache_on_a_drive.sh > /dev/null 2>&1 &
#    ... or each beside its control: RLKV_T282_ARMS="u p v y c q"
.venv/bin/python3 tools/analysis/analyze_network_preload.py --drive-session lm_<suffix> --controls lm_ty1 lm_ty2  # 6. y - p inside the session; p - u, y - v, q - c against the earlier sessions, labelled so
```

The registration (a DRAFT: the sessions and the pilot are the main session's to fix):
`docs/notes/network_lookup_one_round_trip_2026-12-10.md`. Tests: `tests/test_rlkv_net_lookup.py` (the server's query and the
hook on LMCache's real classes against real servers on localhost, both stores: the same answer as the per-key path for a prefix
fully present, partly present and absent; the fallback; the skip) and `tests/test_network_lookup_one_round_trip.py` (the arms,
the effect checks, the reader, the documents).

## The remote fetch waits for pinned room (T286) -- decision 2's "when" on the network tier

The log case came first (stage 4's four always-preload runs; the registration's section 2). Order has nothing to give: the
fetches already run in admission order. A start held for the clock (the local tier's just-in-time start) does worse here than
the wait below in every run replayed: the wait forecast at arrival is off by 3 s on average. What the logs support is
narrower -- the pinned budget (2 GiB a worker)
ends 208-340 fetches a run where the path is free, and the pins that fill it belong to requests admitted sooner. With
`RLKV_PREFETCH_NET_ROOM_WAIT=1` such a fetch waits for room instead of ending.

| arm | what it is |
|---|---|
| m | p + the wait for pinned room (decision 1 using the twin + always preload, the arrival lookup in one exchange) |
| x | q + the same (no twin) |
| z | h + the same (T285's fit with the twin: what fits AND when) |
| j | i + the same (no twin) |

They are cells of the drive runner, run only when `RLKV_T282_ARMS` names them, in the order named (each beside its control).
The library's preflight asks each for the banners of the arm it extends plus the wait's, and compares the two environments (the
wait's switch only). The effect checks: the wait's counters are in the stats line; by the arm's end a fetch has waited; no
fetch ended for room without waiting. The launcher refuses them while the registration reads DRAFT (z and j also need the
fit's registration).

```bash
# the cache server on the drive and the topology as for stage 4 (steps 0-2 above); the registration made BINDING first
touch logs/T282_GO
RLKV_T282_MODE=full RLKV_T282_SESSIONS="ua1 forward|ua2 reverse" RLKV_T282_ARMS="p m q x" setsid nohup bash experiments/network_tier/launch_network_cache_on_a_drive.sh > /dev/null 2>&1 &
.venv/bin/python3 tools/analysis/analyze_network_preload.py --room-session lm_ua1 lm_ua2
```

The registration (a DRAFT): `docs/notes/network_preload_waits_for_room_2026-12-11.md`. Tests:
`tests/test_network_preload_waits_for_room.py` (the hook: unset, every older arm's stats line and banners are what they were;
the wait, its three ends, its counters, its lock order) and `tests/test_network_preload_waits_for_room_experiment.py` (the arms,
the preflight on the real hook, the lists, the launcher's refusals, the effect checks, the reader, the documents).

## Decision 2 as on the local tier (T288)

Both arms get the better fetch path -- the lookup at admission in one exchange (T284's second switch) and the fetch that waits
for pinned room (T286) -- and decision 2 gets the fit's tail: the chunks the fit cut off are fetched behind every other preload.
The case from the logs and the bars: `docs/notes/network_decision2_as_on_the_local_tier_2026-12-11.md`.

| arm | what it is |
|---|---|
| s | m + the lookup at admission in one exchange (decision 1 using the twin + always preload) |
| e | z + the same + the fit's tail (decision 1 + decision 2, both using the twin) |
| w, l | s and e without the twin (built, not in the registered sessions) |

```bash
RLKV_T282_MODE=full RLKV_T282_SESSIONS="ud1 forward|ud2 reverse" RLKV_T282_ARMS="s e" setsid nohup bash experiments/network_tier/launch_network_cache_on_a_drive.sh > /dev/null 2>&1 &
.venv/bin/python3 tools/analysis/analyze_network_preload.py --port-session lm_ud1 lm_ud2
```

Tests: `tests/test_network_decision2_as_on_the_local_tier.py` (the hook) and
`tests/test_network_decision2_as_on_the_local_tier_experiment.py` (the arms, the launcher, the effect checks, the reader).

## The twin and the host's own rate (T289)

The twin sees the link and nothing else. With another job on the CPU (T287's CPU-busy phases) the link reads free while a remote
read takes nine times as long as the 540 MB/s a worker it is priced at: 179 and 185 loads a run predicted at 0.4-0.5 s took 2.9, where
recomputing costs 1.2. With `RLKV_SCHED_NET_TWIN_OWN=1`, while the twin reads the path quiet, both decisions price the remote tier at
the slower of that rate and the worker's own fresh rate (the fastest of its remote reads in the last 30 s, at least two). The case
and the bars: `docs/notes/network_twin_and_own_rate_2026-12-12.md` (a draft; nothing run).

| arm | what it is |
|---|---|
| so | s + the host's own rate (decision 1 using the twin + always preload, on the better path) |
| eo | e + the host's own rate (decision 1 + decision 2, both using the twin, on the same path) |

The single letters are used up, so the arms have two: cells `lm_<session>vso_s16b4`, `lm_<session>veo_s16b4`.

```bash
RLKV_T282_MODE=full RLKV_T282_SCHEDULE=cpu RLKV_T282_SESSIONS="wd1 forward" RLKV_T282_ARMS="s so e eo" setsid nohup bash experiments/network_tier/launch_network_cache_on_a_drive.sh > /dev/null 2>&1 &
.venv/bin/python3 tools/analysis/analyze_network_preload.py --port-session lm_wd1
```

12-17: the same schedule with ours and the baselines in one session (the CPU-busy note's third session); `n`, always recompute, runs only when named:

```bash
RLKV_T282_MODE=full RLKV_T282_SCHEDULE=cpu RLKV_T282_SESSIONS="wg1 forward" RLKV_T282_ARMS="eo l n so w a" setsid nohup bash experiments/network_tier/launch_network_cache_on_a_drive.sh > /dev/null 2>&1 &
```

**The path is busy when either says so (12-17).** `RLKV_SCHED_NET_TWIN_OR_SELF=1`: the rule's own busy flag (as in arm l) beside the
twin's; the path is priced as quiet only when both read quiet. Arms `sb` = s + the switch, `eb` = e + the switch; the case and the
readings: `docs/notes/network_twin_or_own_flag_2026-12-17.md`. Tests: `tests/test_network_twin_or_own_flag.py`.

```bash
RLKV_T282_MODE=full RLKV_T282_SCHEDULE=cpu RLKV_T282_SESSIONS="wh1 forward" RLKV_T282_ARMS="eb l sb w n a" setsid nohup bash experiments/network_tier/launch_network_cache_on_a_drive.sh > /dev/null 2>&1 &
.venv/bin/python3 tools/analysis/analyze_network_preload.py --port-session lm_wh1
```

Tests: `tests/test_network_twin_and_own_rate.py` (the hook) and `tests/test_network_twin_and_own_rate_experiment.py` (the arms, the
launcher, the effect checks, the reader).

## The cache server's drive busy (12-15) -- built, a DRAFT registration, nothing run

The twin sees the links and nothing else; the cache server's store reads from the tier drive (stage 4). With another job writing
to that drive, a remote read is slower while the twin reads the path quiet -- T289's "same blind spot", not tested there. One more
option of the drive-store runner: `RLKV_T282_SCHEDULE=ssd` turns the full session's ten phases of 200 into `q,t,q,s,q,y,q,s,q,y` --
s the drive busy (the dynamic run's writer, `tools/cotenants/cotenant_probe.py writer`, `RLKV_T282_WRITERS` of them, started and
stopped by the same driver as one start), y the middle link steadily busy AND the writer (a new letter of
`tools/cotenants/cotenant_schedule.sh`). Arms s so e eo (T289's, unchanged; always recompute stays selectable). Unset (or `link`,
`cpu`) nothing changes.

- **No default level.** `RLKV_T282_WRITERS` (the drive's calibration) and `RLKV_T282_TIER_DRIVE` (the tier drive's registered name
  or serial) are required; the full session also requires the drive guard's thresholds (`RLKV_KV_GUARD_SLOW_READ_MS`, `_SLOW_K`,
  `_SLOW_N`, `_BACKLOG_BYTES`, `_BACKLOG_M`) and the writers' rate `RLKV_T282_WRITER_MIN_MBPS`, all from the pilot.
- **The drive by name** (`tools/drive/tier_ident.sh` on the store) before anything touches it; every arm's start stamp must name
  it (the runner sets `RLKV_SSD_DIR` to the store so the stamp reads that drive).
- **The writer's folder** `/mnt/tier/busy_drive_writer` (`RLKV_T282_WRITER_DIR`): on the tier root, outside the store and every
  folder the runner clears, holding only the writer's residue. Room: 400 G + the writers' footprint (`RLKV_T282_WRITER_GB`, 100 G
  a writer) + 20 G.
- **The writer's cores** `taskset -c 0-43` (`RLKV_T282_WRITER_CORES`), refused when they meet the cache server's.
- **Before the first arm:** 15 s of the writers and the link's traffic together with no engine (the drive written at the
  writers' rate, the middle link at 600 MB/s or more, the twin and the cache server answering), or no arm starts.
- **The pilot** (`RLKV_T282_MODE=pilot`): arm so alone, 800 requests, `q,s,q,y` of 200, the guard watching only
  (`kv_drive_guard.py --watch-only`: it marks and says what it would have stopped, and stops nothing);
  `--drive-busy-pilot` reads its three conditions and the numbers for the registration's open slots.
- **The reader:** `--port-session` (so - s, eo - e by phase type, over the drive-busy and the link + drive phases together and the
  whole run) and `--drive-busy-session` (the writer, the guard's samples, the twin, the own rate per arm and phase type); the
  effect check asks for the writer in s and y only, the own rate's banner in so and eo only, and the start stamp on the tier drive.

```bash
# the cache server on the tier drive and the topology as for T289; the pilot first, on the DRAFT
RLKV_T282_MODE=pilot RLKV_T282_SCHEDULE=ssd RLKV_T282_WRITERS=<level> RLKV_T282_TIER_DRIVE=<name or serial> setsid nohup bash experiments/network_tier/launch_network_cache_on_a_drive.sh > /dev/null 2>&1 &
.venv/bin/python3 tools/analysis/analyze_network_preload.py --drive-busy-pilot lm_tspp1
# the registration made BINDING, the thresholds and the rate from the pilot
RLKV_T282_MODE=full RLKV_T282_SCHEDULE=ssd RLKV_T282_WRITERS=<level> RLKV_T282_WRITER_MIN_MBPS=<rate> RLKV_T282_TIER_DRIVE=<name or serial> \
  RLKV_KV_GUARD_SLOW_READ_MS=<ms> RLKV_KV_GUARD_SLOW_K=<k> RLKV_KV_GUARD_SLOW_N=<n> RLKV_KV_GUARD_BACKLOG_BYTES=<bytes> RLKV_KV_GUARD_BACKLOG_M=<m> \
  RLKV_T282_SESSIONS="wf1 forward" RLKV_T282_ARMS="s so e eo" setsid nohup bash experiments/network_tier/launch_network_cache_on_a_drive.sh > /dev/null 2>&1 &
.venv/bin/python3 tools/analysis/analyze_network_preload.py --port-session lm_wf1
.venv/bin/python3 tools/analysis/analyze_network_preload.py --drive-busy-session lm_wf1
```

The registration (a DRAFT): `docs/notes/network_busy_cache_drive_2026-12-15.md`. Tests: `tests/test_network_busy_cache_drive.py`.
