# network_tier -- the KV cache on another machine, reached over a shared 10 Gbit/s link (being built)

The question: with the KV cache held remotely, does decision 1 -- pricing "load over the network" from the link's live state, as it
prices the SSD -- follow the best of always-load and always-recompute while the link's load changes? A first test on an emulated
10 Gbit/s link showed the case exists: with both GPUs fetching (one half of a hit each) beside 8-16 competing flows, a 208 MiB
fetch ran at 217-250 MB/s against a 230 MB/s break-even (62 % of fetches below it at 16 flows).

The link is emulated on this one machine: a network namespace `kvsrv` holds the remote cache, joined to the main namespace by a
veth pair with a 10 Gbit/s token bucket (tc tbf) on both ends. The engine (vLLM + LMCache + our hook) runs as usual in the main
namespace with LMCache's remote backend pointed at the cache (`remote_url = lm://10.77.0.2:65432`), so every remote load and store
crosses the limited link.

## The pieces (built so far)

| file | what it is |
|---|---|
| `kv_server.py` | the remote cache: LMCache 0.5.4's `lm://` server protocol (PUT / GET / EXIST / HEALTH, handled as LMCache's own server handles them) plus an LRU byte cap (`--cap-gb`), a control port (data port + 1) with CLEAR and STATS, and counters. LMCache's own server keeps everything in an unbounded dict and cannot be emptied between runs. Runs with `.venv_lmcache`'s Python. |
| `kv_server_ctl.py` | control client, standard library only: `stats` / `clear` / `ping` against the control port, from any process or namespace |
| `setup_netns.sh` | the ONE root step: the namespace, the veth pair, the 10 Gbit/s token buckets, and the cache server and an iperf3 server started inside the namespace as your own user, on the last 4 cores |

Still to build: decision 1 pricing the remote part from the link's live state (a switch in `lmcache_hook/`), competing network
flows switched on and off by phase in the co-tenant driver, the runner and launcher, the reader, and the registration.

## The one sudo command (after each reboot)

```bash
sudo bash experiments/network_tier/setup_netns.sh            # setup, cache cap 45 GB (setup 30 for 30 GB)
sudo bash experiments/network_tier/setup_netns.sh status     # counters, token buckets, processes, the cache's STATS
sudo bash experiments/network_tier/setup_netns.sh teardown   # remove everything it made
```

It refuses to touch a namespace, interface or subnet it did not create (marker `/run/rlkv-kvsrv.owner`). After it, nothing needs
root: `python3 experiments/network_tier/kv_server_ctl.py clear --host 10.77.0.2 --port 65433` empties the cache before a run, and
competing traffic is `iperf3 -c 10.77.0.2 -R -P N` from the main namespace.

Tests: `tests/test_network_tier_kv_server.py` (a real server on localhost: LMCache's raw protocol, LMCache's own `lm://` client
storing and reading through it, the LRU cap, CLEAR and STATS) and `tests/test_network_tier_setup_netns.py` (the setup's text and
syntax; as a non-root user it refuses before touching anything).
