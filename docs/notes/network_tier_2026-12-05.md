# The network tier: load or recompute when the KV cache sits across a shared link (T279) -- REGISTRATION

**Status: BINDING since 2026-12-06 12:10, after the pilot (section 5a) and before any registered session. Settings fixed: server cap 45 GB, slide 56's request set unchanged, 8 competing flows in the busy phases, the quiet link's rate 525 MB/s a GPU (`RLKV_T279_QUIET_MBPS=525`).**

## 1. The question
With the KV cache on another machine, reached over a shared 10 Gbit/s link, does decision 1 -- pricing "load over the network"
from the link's live state, as it prices the SSD -- follow the best of always-recompute, always-load and an offline estimate while
the link's load changes? The first test (emulated link, plain TCP; ~/rlkv_ops/step29) found the case: with both GPUs fetching,
8 competing flows put a 208 MiB fetch at a median 250 MB/s and 16 flows at 217 MB/s, against a break-even of ~230 MB/s a GPU.

## 2. Setup
- One machine. `experiments/network_tier/setup_netns.sh` (root, once after each reboot) builds the namespace `kvsrv`, a veth pair
  kvnet0 (10.77.0.1, the engine side) / kvnet1 (10.77.0.2), a 10 Gbit/s token bucket on both ends, and starts
  `experiments/network_tier/kv_server.py` (LMCache 0.5.4's lm:// protocol, an LRU byte cap, CLEAR / STATS) and an iperf3 server in
  `kvsrv`, pinned to the last 4 cores.
- The engine: slide 56's Llama-3.1-8B setting (vLLM 0.27.1 + LMCache 0.5.4 + our hook, TP 2, B = 4, the CPU tier 4 GB a rank,
  stoch_a_w16 arrivals), with the remote tier `lm://10.77.0.2:65432` (remote_serde naive) and NO local disk tier.
- Before every arm the server is CLEARED and must report 0 keys / 0 bytes (the runner checks).
- The other job: the LINK. In the n phases `tools/cotenants/cotenant_schedule.sh` runs `iperf3 -c 10.77.0.2 -R -P N` (the
  server->engine direction, the direction of a load), pinned off the server's cores. No SSD writer, no CPU job.

## 3. Arms (one session runs all four)
| arm | policy | settings |
|---|---|---|
| x | decision 1 + the network tier | slide 56's x (rule, probe, current rate, fast split, no probe on a busy link) + `RLKV_SCHED_NET_TIER=1 RLKV_SCHED_NET_DEV=kvnet0 RLKV_SCHED_DEVQ=1 RLKV_SCHED_DEVQ_RS_MBPS=<quiet link rate>` |
| n | always recompute | LMCache's `min_retrieve_tokens` above every hit |
| a | always load | LMCache with the remote tier; nothing of ours decides |
| e | the offline estimate (after Mooncake) | the rule's cuts from constants: p = 243 us, R = the quiet link's rate; `RLKV_SCHED_NET_TIER=1` so the remote chunks are counted |
Decision 2's preload is not in this experiment: it promotes disk-tier chunks only (lmcache_hook/rlkv_prefetch.py).

## 4. Phases and sessions
2,000 requests an arm; ten phases of 200 completions, q n q n q n q n q n (quiet / link busy). Two sessions, lm_nt1 (x n a e)
and lm_nt2 (e a n x); a third only on a technical trigger.

## 5. The pilot (before the bars; `RLKV_T279_MODE=pilot`, session lm_ntp1: arms a then x, 600 requests, q n q)
It must show, or the setting changes and the pilot runs again:
- enough hits found remotely: the server's evictions small against the bytes it stores, and the share of lookups found
  remotely high enough that loading is a real choice (the server cap is ~40-50 GB in host RAM; slide 56's request set writes
  ~600 GB of distinct KV a run, so a smaller distinct-prefix set may be needed);
- the link's rate crosses the break-even: the quiet link above ~230 MB/s a GPU, the busy one below it for a real share of loads
  (else change N, the flow count);
- decision 1's priced link rate in the quiet phases: its median becomes `RLKV_T279_QUIET_MBPS` (x's quiet-link pricing and e's
  constant). Reader: `tools/analysis/analyze_network_tier.py --pilot lm_ntp1`.

## 5a. The pilot's outcome (12-06 10:55-11:56; lm_ntp1; 600 requests an arm, q n q; NOT a result)
- The link crosses the break-even: LMCache's own load rate on GPU 0, median -- quiet 525 MB/s a GPU (p10 337-344), busy with 8
  flows 67 MB/s (a; p10 38); the break-even is ~230 MB/s a GPU.
- Hits are found remotely: 81 % of lookups at the 45 GB cap (the server took ~424 GB an arm and evicted all but 45 GB: heavy
  turnover, but the request set's reuse distance fits the cap); 99 % of x's hits had a remote part.
- Decision 1 reacted: 107 of 108 quiet hits loaded whole; in the busy phase 49 of 52 recomputed (priced rate 170 MB/s median).
- Mean TTFT (one run each, 200 requests a phase): a 18.0 / 34.6 / 14.9 s, x 17.8 / 23.2 / 14.4 s (quiet / busy / quiet).
- Fixed from it: cap 45 GB, the request set unchanged, N = 8 flows, the quiet link's rate 525 MB/s a GPU -- the measured load
  rate; x's pilot priced the quiet link at the provisional 600. Both arms passed their checks.

## 6. Bars (binding since 12-06 12:10; `tools/analysis/analyze_network_tier.py --session lm_nt1 lm_nt2`)
Per request by index, pooled over the two sessions, the 25-request block bootstrap SE; per phase type (quiet, link busy) and the
whole run, x against the best of n / a / e in that cell:
- **LEADS** if x - best < -2 SE; **FOLLOWS** if |x - best| <= 2 SE; **BEHIND** if x - best > 2 SE.
- The claim **fails if** x is BEHIND in either phase type or over the whole run.
- Expected (from the first test and slide 56): x near always-load where the link is quiet, near always-recompute where it is busy,
  and ahead of both over the whole run.

## 7. Checks per arm (the runner; an arm that fails is not banked)
The effect gate at every 300 requests and at the end (`tools/guards/effect_gate.py`, the NET TIER block: remote chunks counted, the
link rate measured, the gate's remote-read timing); the link job followed the schedule and carried traffic in the busy phases
(`analyze_network_tier.py --effect`); the fused-copy fix active; the server empty before the arm.

## 8. Disclosures
An emulated link on one host (veth + tc), not a real NIC and switch; our KV server speaks LMCache's lm:// protocol (deprecated in
LMCache 0.5.4) instead of a production KV store; one lookup round trip a chunk on the scheduler's path (LMCache's lm:// has no
batched lookup); stores to the server cross the same link as loads.
