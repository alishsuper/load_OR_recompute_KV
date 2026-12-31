# config

How our two decisions are switched on and set (both are environment variables read by `lmcache_hook/`; how they decide:
`lmcache_hook/README.md`):

| file | what |
|---|---|
| `decision1.env` | decision 1 -- at admission, load or recompute each cache hit (and which part), priced from the measured tier state |
| `decision2.env` | decision 2 -- while a request waits, preload its hit's SSD part into CPU memory, only if it pays and fits the wait |
| `arms_ttft_under_changing_load.md` | every arm's FULL environment in the TTFT-under-changing-load runs (slide 56), per model |
| `hw_scope.py` | the machine's shared-hardware scope, imported by `hw_etiquette.py` |

The full system is `decision1.env` + `decision2.env`. The values are exactly what the runners of slide 56 set (they set them
inline; these files are the record, generated from those runners on 12-03). The baselines' settings are in `baselines/README.md`;
the serving stack (vLLM, LMCache, the `vllm serve` flags) in `vllm/README.md`.

## Serve with the rule by hand

The runners assemble each arm's environment from named pieces; the full system (arm s) of
`experiments/ttft_under_changing_load/run_changing_load_three_models.sh` is the reference. On Llama-3.1-8B, from the repository
root, it amounts to:

```bash
env PYTHONHASHSEED=0 PYTHONPATH=$PWD/lmcache_hook VLLM_USE_FLASHINFER_SAMPLER=0 \
    LMCACHE_LOCAL_CPU=True LMCACHE_MAX_LOCAL_CPU_SIZE=4 \
    LMCACHE_LOCAL_DISK=file:///mnt/tier/lmcache_disk/ LMCACHE_MAX_LOCAL_DISK_SIZE=200 \
    RLKV_SCHED_KEY=demo RLKV_TERM_TIMERS=1 RLKV_FUSED_COPY_FIX=1 \
    RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=measure RLKV_LMCACHE_PREFILL_US_PER_TOKEN=300 RLKV_LMCACHE_WAIT_FINISHED=1 \
    RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10 RLKV_SCHED_STALE_S=60 RLKV_SCHED_PROBE_S=15 \
    RLKV_SCHED_RATE_NOW=1 RLKV_SCHED_PROBE_BUDGET_MS=150 RLKV_SCHED_FAST_SPLIT=1 \
    RLKV_SCHED_DEVQ=1 RLKV_SCHED_DEVQ_DEV=nvme1n1 RLKV_SCHED_DEVQ_LAT_MS=5 RLKV_SCHED_DEVQ_RS_MBPS=2198 RLKV_SCHED_DEVQ_WS_MS=50 \
    RLKV_SCHED_DEVQ_NOPROBE=1 \
    RLKV_PREFETCH_AT_ARRIVAL=1 RLKV_PREFETCH_PIN_FRAC=0.5 RLKV_PREFETCH_TTL_S=120 RLKV_PREFETCH_MIN_AHEAD=1 RLKV_PREFETCH_LEVERS=1 \
    RLKV_PREFETCH_FIT_FRAC=0.8 RLKV_PREFETCH_PARALLEL=2 RLKV_PREFETCH_RATE_WINDOW_S=60 RLKV_PREFETCH_RATE=full \
    RLKV_PREFETCH_REAL_MIN=4 RLKV_PREFETCH_REAL_BOOT=0.5 RLKV_PREFETCH_WHOLE=1 \
    RLKV_PREFETCH_RATE_RULE=1 RLKV_PREFETCH_READ_BATCH=4 RLKV_PREFETCH_RR_DEVQ=1 \
  .venv_lmcache/bin/vllm serve unsloth/Llama-3.1-8B-Instruct --port 8056 --max-model-len 8192 --gpu-memory-utilization 0.90 \
    --max-num-seqs 4 --kv-cache-memory-bytes 4294967296 --tensor-parallel-size 2 --scheduling-policy priority \
    --kv-transfer-config '{"kv_connector":"LMCacheConnectorV1","kv_role":"kv_both"}'
```

`RLKV_SCHED_DEVQ_DEV` is the tier drive's device name in `/proc/diskstats` (the runners look it up with `findmnt`). The quiet
drive's rate (`RLKV_SCHED_DEVQ_RS_MBPS`) is measured once per model and drive: 2,198 MB/s for Llama-3.1-8B, 1,376 for Qwen3-8B,
2,182 for Mistral-7B on this Crucial. The rule's decisions are in the server log, one `RLKV-DEC` line per hit (the choice, the
measured rates and waits, the two prices); decision 2's preloads are the `RLKV-PF` lines.

## Every switch

| variable | what it turns on |
|---|---|
| `RLKV_SCHED_RULE=1` | decision 1: load or recompute each hit at admission, from the measured state |
| `RLKV_SCHED_RATE_NOW=1` (+ `_PROBE_BUDGET_MS`) | decision 1 at the drive's current rate (the rate of the rule's recent reads) (T239) |
| `RLKV_SCHED_FAST_SPLIT=1` | the cheaper side channel between the workers and the scheduler (T260 A) |
| `RLKV_SCHED_DEVQ=1` (+ `_DEV`, `_LAT_MS` 5, `_RS_MBPS`, `_WS_MS` 50) | while the drive's own read latency stays under 5 ms a read, the SSD part is priced as the quiet drive (T260 B) |
| `RLKV_SCHED_DEVQ_NOPROBE=1` | no test read while the drive reads busy (T267) |
| `RLKV_SCHED_PROBE_S=15` | a one-chunk test read when the drive's rate is older than 15 s (while it reads quiet) |
| `RLKV_PREFETCH_AT_ARRIVAL=1` (+ `_PIN_FRAC`, `_TTL_S`, `_MIN_AHEAD`) | the preload at arrival; alone, the plain preload (every hit, no check) |
| `RLKV_PREFETCH_LEVERS=1 RLKV_PREFETCH_RATE_RULE=1 ...` | decision 2: the pay, fit and headroom tests at the drive's current rate (T239, T240) |
| `RLKV_PREFETCH_RR_DEVQ=1` | decision 2's pay test at the quiet drive's rate while the drive reads quiet (T261) |
| `RLKV_SCHED_CPU_LIVE=1` | **under test (T276), not part of the current implementation:** the CPU part priced at the measured rate of loads from CPU memory, not the link's 13.47 GB/s |
| `RLKV_SCHED_CPU_LIVE_NOW=1` | **under test, not part of the current implementation; needs `RLKV_SCHED_CPU_LIVE=1`:** that measured rate is the bytes over the seconds of the loads of the last 20 s (the last load alone with fewer than two), not a per-load average |
| `RLKV_SCHED_CPU_BEYOND_GPU=1` | **under test (T277), not part of the current implementation:** the chunks vLLM's GPU prefix already holds are not counted as the CPU part (built in T194, unset in every runner since T206; with the next switch in T274, not better on Qwen3) |
| `RLKV_SCHED_KEEP_DECLINE=1` | **under test (T277), not part of the current implementation:** a request the rule declined stays declined when vLLM asks again and LMCache answers from its lookup cache |
| `RLKV_SCHED_NET_TIER=1` (+ `RLKV_SCHED_NET_DEV`, `RLKV_SCHED_NET_CAP_GBIT`, `RLKV_SCHED_NET_UTIL`) | **under construction (T279, the network tier), not part of the current implementation:** LMCache's remote backend (`remote_url lm://...`, `experiments/network_tier/`) is priced in the disk slot -- its chunks counted there, its reads timed into the disk rate and (in the gate) into the finished-load wait; with `RLKV_SCHED_DEVQ=1` and `RLKV_SCHED_NET_DEV=<iface>` the busy flag reads the link's `/sys/class/net/<iface>/statistics` (busy at once at `NET_UTIL` of `NET_CAP_GBIT`, default 0.5 of 10 Gbit/s; quiet after `RLKV_SCHED_DEVQ_N` windows) instead of `/proc/diskstats`. Off by default. |
| `RLKV_SCHED_NET_TWIN=<state file>` (+ `RLKV_SCHED_NET_TWIN_MODE` flag, `RLKV_SCHED_NET_TWIN_UTIL` 0.5, `RLKV_SCHED_NET_TWIN_STALE_S` 3) | **under construction (T280, the network tier with NDTwin), not part of the current implementation:** the link's busy flag is read from a state file that `experiments/network_tier/twin_poller.py` writes every second from NDTwin's REST API (the worst hop of our path), instead of from `RLKV_SCHED_NET_DEV`'s counters -- for congestion on a middle link those counters cannot see. Busy at once when `path_util` >= 0.5 or the path is down, quiet after `RLKV_SCHED_DEVQ_N` quiet records; a file that is missing, not ok or older than 3 s falls back to the counters (counted as `sched_net_twin_stale`). Needs `RLKV_SCHED_NET_TIER=1`, `RLKV_SCHED_DEVQ=1` and `RLKV_SCHED_NET_DEV`. `_MODE=rate` also prices the remote part at no more than `path_left_bps` / 8 / the GPU workers while the twin reads busy and the rule holds no fresh sample of its own. Decision lines gain ` twin=1\|0\|-` |
| `RLKV_SCHED_NET_TWIN_OWN=1` (+ `RLKV_SCHED_NET_TWIN_OWN_WINDOW_S` 30) | **under construction (T289, added 12-12: the twin and the host's own rate), not part of the current implementation:** the twin sees the link and nothing else, so a busy CPU (or a busy drive behind the cache server) leaves the remote tier priced at the constant quiet rate. With the switch, while the busy flag reads quiet, both decisions price the remote tier at the slower of that rate and the worker's own fresh rate: the fastest of its remote reads in the last 30 s, at least `RLKV_SCHED_NOW_MIN` of them (fewer: as before; a busy flag: as before). Needs `RLKV_SCHED_NET_TWIN` active and `RLKV_SCHED_RATE_NOW=1`. Decision lines gain ` own_mbps=N\|-`, ` own_used=1` and, when the choice is another than the quiet price's, ` own_was=<choice>`; the fit's lines read `src=ownq`; counters `sched_net_own_*`, `pf_net_gate_ownq_priced` (only with the switch set) |
| `RLKV_SCHED_NET_SELF_FLAG=1` (+ `RLKV_SCHED_NET_SELF_K` 2, `RLKV_SCHED_NET_SELF_FRAC` 0.5) | **under construction (T281, the smarter blind rule), not part of the current implementation:** the network tier's busy flag derived from the rule's OWN remote reads instead of a port counter or the twin -- busy after K new samples in a row (the last read's own rate, from the workers' side channel) below FRAC of `RLKV_SCHED_DEVQ_RS_MBPS`, quiet at once on one at or above it; while it reads busy a due probe (`RLKV_SCHED_PROBE_S`) is not withheld by `RLKV_SCHED_DEVQ_NOPROBE` (the probe is how the flag clears). Needs `RLKV_SCHED_NET_TIER=1` and `RLKV_SCHED_DEVQ=1`; refused together with `RLKV_SCHED_NET_TWIN`. Counters `sched_net_self_*` (only with the switch set); `RLKV-DEVQ ... src=self` on every flip |
| `RLKV_PREFETCH_NET=1` (+ `RLKV_PREFETCH_NET_YIELD_S` 2, `RLKV_PREFETCH_NET_LINGER_MS` 50) | **under construction (T281, decision 2 on the network tier), not part of the current implementation:** the preload at arrival also fetches a waiting request's chunks from LMCache's remote backend into CPU memory, one chunk at a time on the worker's one connection, pinned until admission; before each chunk the promoter waits (at most `_YIELD_S`) while a lookup or an admission-time load of that worker is in flight and `_LINGER_MS` after the last one; a preload stops between chunks at its request's admission. Needs `RLKV_PREFETCH_AT_ARRIVAL=1` and `RLKV_SCHED_NET_TIER=1`. Counters `pf_net_*` in the `RLKV-PF-STATS` line (only with the switch set); lines `RLKV-PF-NET`, `RLKV-PF-NET-W`, `RLKV-PF-NET-ADM` |
| `RLKV_PREFETCH_NET_TWIN_GATE=skip\|deadline` | **under construction (T281), not part of the current implementation:** the start of a remote preload gated on the path's state from the twin (needs `RLKV_PREFETCH_NET=1` and `RLKV_SCHED_NET_TWIN` active). `skip` (or `1`): no preload starts while decision 1's busy flag reads busy (the twin's fresh record; the interface's counters when it is absent or stale). `deadline`: a preload starts only when the whole hit's transfer fits `RLKV_PREFETCH_FIT_FRAC` (0.8) of the request's predicted wait after the preloads queued ahead, at the rate one worker can expect -- `RLKV_SCHED_DEVQ_RS_MBPS` while the flag reads quiet; while busy the worker's own fresh rate, else no more than `path_left_bps` / 8 / the GPU workers. Counters `pf_net_gate_*` (only with the switch set) |
| `RLKV_PREFETCH_NET_SELF_GATE=deadline` | **under construction (T281, added 12-09: both decisions WITHOUT the twin), not part of the current implementation:** the same deadline test as the twin gate's on the host's own measurements alone (needs `RLKV_PREFETCH_NET=1` and `RLKV_SCHED_NET_SELF_FLAG=1` active; refused beside `RLKV_SCHED_NET_TWIN` and `RLKV_PREFETCH_NET_TWIN_GATE`). The path's state is the rule's self flag as decision 1 last stepped it; the rate is the worker's own while its last remote read is under 60 s old, else `RLKV_SCHED_DEVQ_RS_MBPS` while the flag reads quiet, and while it reads busy the last slow read held, else `RLKV_SCHED_NET_SELF_FRAC` of the quiet rate. A queued preload is dropped at its start only by the worker's own fresh slow read. Beside the self flag a preload's read carries its own rate into the flag's samples. Counters `pf_net_gate_*` plus `pf_net_gate_self`, `pf_net_gate_own_priced` / `_quiet_priced` / `_held_priced` / `_floor_priced` (only with the switch set) |
| `RLKV_PREFETCH_JIT=1` (+ `RLKV_PREFETCH_JIT_MARGIN_S` 4) | **under test (T283, the preload started just in time), not part of the current implementation:** a preload decision 2 accepts at arrival is started at max(arrival, arrival + predicted wait - estimated read time - the margin) instead of at arrival, so its bytes are pinned in CPU memory for seconds instead of the whole wait. The predicted wait is the fit's own; the estimated read time is the drive's wait plus the hit's bytes over the rate the preload was priced at. A held preload is in no book of the drive's queue and holds no CPU memory; a request admitted before its preload's start gets none. Needs `RLKV_PREFETCH_LEVERS=1`; refused beside `RLKV_PREFETCH_OUTCOME`, `RLKV_PREFETCH_DEFER` and `RLKV_PREFETCH_NET`. Counters `pf_jit_*` in the `RLKV-PF-STATS` line (only with the switch set); a line `RLKV-PF-JIT` a preload |
| `RLKV_PREFETCH_PIN_ACCT=1` | **accounting only (T283):** the preload's pinned bytes integrated over time (`pf_pin_mbs`, MB x s), the same with the promoters' buffers in flight (`pf_hold_mbs`), their peaks and the pinned budget (`pf_budget_bytes`) in the `RLKV-PF-STATS` line (only with the switch set) |
| `RLKV_PREFETCH_NET_BATCH_LOOKUP=1` (+ `RLKV_PREFETCH_NET_BATCH_TIMEOUT_MS` 300, `RLKV_PREFETCH_NET_BATCH_ADDR` unset) | **under construction (T284, added 12-10: the lookup on the remote tier in one round trip), not part of the current implementation:** the worker answers the remote part of the preload's ARRIVAL lookup from one exchange with our cache server (`EXISTS <keys>` on `experiments/network_tier/kv_server.py`'s control port -- the remote URL's host, its port + 1, or `_ADDR=host:port` -- on a connection of the worker's own) instead of LMCache's one EXIST a chunk on the worker's data socket; the hit is the keys present before the first miss, as LMCache counts it. Any error or no reply within `_TIMEOUT_MS` falls back to LMCache's own path, and the batched path rests 5 s. Needs `RLKV_PREFETCH_NET=1` active and a cache server that answers the query. Counters `pf_net_bl_*` (lookups, keys asked / found / before the first miss, the exchange's time sum and max, fallbacks, failed exchanges; only with the switch set) |
| `RLKV_SCHED_NET_BATCH_LOOKUP=1` | **under construction (T284), not part of the current implementation:** the same one exchange for the ADMISSION-time lookup (LMCache's own, before decision 1), which takes the same per-chunk path whenever the hit is not whole in CPU memory. Needs `RLKV_PREFETCH_NET=1` active. Counters `pf_net_abl_*` (only with the switch set) |
| `RLKV_PREFETCH_NET_LOOKUP_SKIP=1` | **under construction (T284), not part of the current implementation:** the scheduler sends NO arrival lookup while the path reads busy (the twin's flag when `RLKV_SCHED_NET_TWIN` is active, else the self flag when `RLKV_SCHED_NET_SELF_FLAG` is) AND one chunk does not fit `RLKV_PREFETCH_FIT_FRAC` (0.8) of the request's predicted wait at the rate one worker can expect on the busy path (the twin: the fresh record's left bandwidth over the workers, never above `RLKV_SCHED_DEVQ_RS_MBPS`; the self flag: its last slow sample held, else `RLKV_SCHED_NET_SELF_FRAC` of the quiet rate); an unknown wait, chunk size or rate skips nothing. A skipped request has no preload; decision 1 at its admission is unchanged. Needs `RLKV_PREFETCH_NET=1` active and one of the two flags. Counters `pf_net_lskip_*`, `pf_net_lskips` (only with the switch set) |
| `RLKV_PREFETCH_NET_ROOM_WAIT=1` (+ `RLKV_PREFETCH_NET_ROOM_WAIT_S` 30) | **under construction (T286, added 12-11: the remote fetch waits for pinned room), not part of the current implementation:** a fetch from the remote tier that finds the pinned budget (`RLKV_PREFETCH_PIN_FRAC` of the CPU tier) full waits on the promoter thread instead of ending -- until an admission or the sweep took pins off, its own request is admitted, or `_ROOM_WAIT_S` passed (then it ends `no_room`, as before); nothing is fetched meanwhile and nothing is forecast. Needs `RLKV_PREFETCH_NET=1` active. Counters `pf_net_room_*` (waits, how each ended, the milliseconds, the fetches that waited and then finished; only with the switch set); the fetch's line `RLKV-PF-NET-W` gains ` room_waits= room_ms=` |
| `RLKV_PREFETCH_NET_FIT_TAIL=1` | **under construction (T288, added 12-11: the fit's tail), not part of the current implementation:** with the remote preload's gate in fit mode, the chunks of a hit past the number that fits (K) are queued behind every first-pass preload of the worker and fetched one at a time while none is queued, the request still waits and the pinned budget has room; never in the backlog the scheduler reads. Needs `RLKV_PREFETCH_NET=1` and `RLKV_PREFETCH_NET_TWIN_GATE=fit` or `RLKV_PREFETCH_NET_SELF_GATE=fit`. Counters `pf_net_tail_*`, lines `RLKV-PF-NET ... act=tail` and `RLKV-PF-NET-TAIL` (only with the switch set) |
| `RLKV_PREFETCH_NET_TWIN_GATE=fit`, `RLKV_PREFETCH_NET_SELF_GATE=fit` | **under construction (T285, added 12-10: decision 2 fetches what fits), not part of the current implementation:** a third mode of either gate (each needs what its `deadline` mode needs). Instead of refusing a hit that does not fit its wait, the scheduler computes at arrival, once for every GPU worker, how many chunks fit `RLKV_PREFETCH_FIT_FRAC` (0.8) of the predicted wait after each worker's backlog at the rate that worker can expect (the smallest over the workers, from a file each worker rewrites when its backlog changes), and sends the number last in the lookup id; each worker fetches that prefix of the hit's remote chunks, in order. A hit that fits is fetched whole; zero fetches nothing; a queued preload is cut again, not dropped, when the path turned busy meanwhile. Counters `pf_net_fit_*`; banner `PREFETCH NET TWIN GATE ACTIVE mode=fit` / `PREFETCH NET SELF GATE ACTIVE mode=fit`; the registration `docs/notes/network_decision2_fetches_what_fits_2026-12-10.md` (`lmcache_hook/rlkv_net_fit.py`) |
| `RLKV_SCHED_CPU_EVERY_RANK=1` | **tested in T274: not better on Qwen3 (11-29), not part of the current implementation:** a chunk counts as in CPU memory only if every tensor-parallel rank holds it there |
| `RLKV_SCHED_DEVQ_ONSET=1` (with `RLKV_SCHED_DEVQ_PERIOD_S=0.2`) | **tested (T273), not part of the current implementation:** while the drive flag reads busy and no SSD rate was measured since it turned busy, the SSD part is priced out |
| `RLKV_ABANDON=1` (+ `_RSTAR_MBPS`) | **not used:** stop a load from the SSD half-way when it runs below break-even and the drive reads busy (T273's first design; vLLM 0.27.1 cannot recover the stopped load) |
| `RLKV_FUSED_COPY_FIX=1` | the fix for LMCache 0.5.4's copy into vLLM 0.27.1's fused KV layout (without it loaded hits return wrong KV); in every arm |
| `RLKV_TERM_TIMERS=1` | accounting only: times every term (lookup, CPU and SSD reads, recompute), in every arm |
| `LMCACHE_MIN_RETRIEVE_TOKENS=8192` | LMCache's own threshold above every hit: the always-recompute baseline |
| `RLKV_SCHED_COIN=1.0` | every hit loaded at admission (with the plain preload: the CachedAttention-style baseline) |
| `RLKV_SCHED_OFFLINE=1` (+ `_P_US`, `_RS_MBPS`, `_WS_MS`, `_T0_MS`, `_RC_MBPS`) | the offline-estimate baseline after Mooncake: decision 1's choices priced from constants |

Older switches (the gated timing choice, the drive gates, the CPU-room check, the outcome gate) stay in the hook, off by default;
their tasks' notes under `outdated_code/` describe them.

### A runner setting that changes what an arm meets (not a hook switch)

`RLKV_T282_SCHEDULE=cpu` (`experiments/network_tier/run_network_cache_on_a_drive.sh`; unset or `link`: the schedule
q,t,q,o,q,t,q,o,q,o as before) runs the full session on q,t,q,c,q,x,q,c,q,x: c = another job busy on the CPU (44 workers copying
memory, under `taskset -c 0-43`, `RLKV_T282_CPU_CORES`), x = the middle link steadily busy and that job together. No hook switch
differs between the two schedules; the arms' environments are the ones above. `experiments/network_tier/README.md`.

`RLKV_T282_SCHEDULE=ssd` (the same runner, 12-15) runs the full session on q,t,q,s,q,y,q,s,q,y: s = another job writing to the
tier drive under the cache server's store (`RLKV_T282_WRITERS` writers of `tools/cotenants/cotenant_probe.py`, required, no
default; under `taskset -c 0-43`, `RLKV_T282_WRITER_CORES`; in `/mnt/tier/busy_drive_writer`, `RLKV_T282_WRITER_DIR`), y = the
middle link steadily busy and the writer together; its pilot (`RLKV_T282_MODE=pilot`) runs arm so on q,s,q,y. It also requires
`RLKV_T282_TIER_DRIVE` and, in the full session, the drive guard's thresholds `RLKV_KV_GUARD_*` and `RLKV_T282_WRITER_MIN_MBPS`. No
hook switch differs; the arms are T289's. `docs/notes/network_busy_cache_drive_2026-12-15.md`.

**The SSD-busy job by reads (12-16).** `RLKV_COTENANT_SSD_JOB=reads` (the local-tier runners) and `RLKV_T282_SSD_JOB=reads` (the network
runner, with `RLKV_T282_WRITERS=1`) make the job of the SSD-busy phases `tools/cotenants/read_cotenant.py`: 128 threads
(`RLKV_COTENANT_READ_THREADS` / `RLKV_T282_READ_THREADS`) of random 1 MiB direct reads from its own 64 GB data set. Unset: the writer, as
before. The runner proves the job before the first arm, the driver's start line names it, and the arm's effect check compares it with the
session's. The levels: `docs/notes/ssd_busy_by_reads_2026-12-16.md`. The check also wants a lowest rate of the reading job in each of its
starts: 3,000 MB/s, or the session's `RLKV_COTENANT_READ_MIN_MBPS` (01-01: the sweep over how busy the SSD is runs the job with fewer
threads and exports the level's floor; `docs/notes/ssd_level_sweep_2027-01-01.md`, section 3).
