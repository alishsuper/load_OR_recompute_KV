# The network tier with a twin: load or recompute when the busy link is one the GPU host cannot see (T280) -- REGISTRATION

**Status: BINDING since 2026-12-07 17:00, after the pilot (section 5a) and before any registered session. Settings fixed: 8 competing flows, on-off halves of 20 s, the quiet path's rate 540 MB/s a worker (`RLKV_T280_QUIET_MBPS=540`), the KV server cap 45 GB, the twin in flag mode; the rate mode is not an arm of the registered sessions (the pilot: no difference).**

## 1. The question
Stage 1 (`docs/notes/network_tier_2026-12-05.md`): the KV cache sits across ONE shared link whose both ends are ours, and
decision 1 follows the best fixed policy because it sees that link -- its own load rates, and the link's byte counters as a busy
flag. Stage 2: the path to the cache crosses three switches and the competing traffic is on the MIDDLE link. The GPU host's own
port then carries only its own bytes; the busy flag reads quiet for ever, and the rule learns that the path is slow only by
paying for a slow load, and that it has cleared only from a test read every 15 s.
**Does the rule decide better when it reads the path's state from a network digital twin (NDTwin) than from its own port?**

## 2. Setup
- One machine. `experiments/network_tier/setup_twin_topology.sh` (root, once after each reboot) builds three Open vSwitch
  bridges in a line, nds1 -- nds2 == nds3. The engine's host is the main namespace, attached to nds1 by `ndgpu0` (10.78.0.1);
  the cache (`experiments/network_tier/kv_server.py`, LRU cap 45 GB, the last 4 cores) is the namespace `ndcache` on nds3
  (10.78.0.2); the namespaces `ndx1` (on nds2) and `ndx2` (on nds3) carry the competing traffic, so it crosses ONLY the middle
  link nds2 <-> nds3, which alone has the 10 Gbit/s token bucket (both directions).
- NDTwin: its Ryu application installs the routes, every bridge exports sFlow (1 packet in 256), and NDTwin's kernel answers
  `GET /ndt/get_graph_data` with every link's load. `experiments/network_tier/twin_poller.py` reads it every second for the
  path of a load (switch 3 -> 2 -> 1) and writes one state file; the hook's switch `RLKV_SCHED_NET_TWIN` steps the link's busy
  flag from that file (busy at once at a utilisation of 0.5 or more, quiet after 3 quiet records; a record older than 3 s is
  absent and the flag falls back to the host's own port).
- The engine: stage 1's (vLLM 0.27.1 + LMCache 0.5.4 + our hook, Llama-3.1-8B, TP 2, B = 4, the CPU tier 4 GB a rank,
  stoch_a_w16 arrivals), remote tier `lm://10.78.0.2:65432` (remote_serde naive), NO local disk tier. The request set is
  stage 1's. Before every arm the cache is CLEARED and must report 0 keys / 0 bytes.
- The other job: the middle link. `tools/cotenants/cotenant_schedule.sh`, letters `t` (N flows, steady) and `o` (N flows,
  20 s on / 20 s off), steers `experiments/network_tier/traffic_agent.py` in `ndx2` through its control file; the agent runs
  `iperf3 -c 10.78.0.3 -P N` towards `ndx1` -- the direction of a load -- and logs the time of every switch.
- Beside every arm: the middle link's true byte counters and the host's own port's, every 1 s; the poller's records; the
  agent's switches; the rule's decision lines with the time each appeared.

## 3. Arms (one session runs w t o n a e)
| arm | policy | settings |
|---|---|---|
| w | decision 1 + the network tier, ITS OWN view | stage 1's x with `RLKV_SCHED_NET_DEV=ndgpu0`: the flag from the host's own port, which cannot see the middle link -- the blind position |
| t | w + the twin | `RLKV_SCHED_NET_TWIN=<the poller's state file>`, `RLKV_SCHED_NET_TWIN_MODE=flag` |
| o | the oracle | w with `RLKV_SCHED_NET_DEV=snds2-eth2`: the flag from the middle link's own port (its true counters); no twin. Not a deployable arm: a GPU host does not own that port |
| n | always recompute | LMCache's `min_retrieve_tokens` above every hit |
| a | always load | LMCache with the remote tier; nothing of ours decides |
| e | the offline estimate (after Mooncake) | the rule's cuts from constants: p = 243 us, R = the quiet path's rate |
| r | t in rate mode (PILOT ONLY) | `RLKV_SCHED_NET_TWIN_MODE=rate`: while the twin reads busy and the rule has no fresh sample, the remote part is priced at no more than the path's left bandwidth. It enters a registered session only if the pilot gives a reason and this table is changed first |
w, t, o and r differ in the flag's source only; everything after the flag is stage 1's rule.

## 4. Phases and sessions
2,000 requests an arm; ten phases of 200 completions: q t q o q t q o q o (quiet / steady busy / on-off). Two sessions, lm_tw1
(w t o n a e) and lm_tw2 (e a n o t w); a third only on a technical trigger. The on-off pattern starts with "on" when its phase
begins and runs by the clock, so every arm meets the same pattern, not the same request at the same instant.

## 5. The pilot (before the bars; `RLKV_T280_MODE=pilot`, session lm_twp1: arms a w t o r, 600 requests, q t o q of 150)
Reader: `tools/analysis/analyze_twin_network.py --pilot lm_twp1`. It must show, or the setting changes and the pilot runs again:
- **the premise:** while the middle link is busy, the host's own port stays at its own traffic (the smoke test of 12-07: 25 kB
  on that port in the whole test);
- **the blind rule w reacts late or wrongly when the middle link changes:** a real share of its decisions on hits with a remote
  part go against the link's state in the steady-busy and on-off phases (loads into the busy link, recomputes on the cleared
  one), and its reaction delay after a switch is well above the floor (the first such hit to arrive at all) -- while the oracle
  o does neither. **If w already follows the link from its own load rates and test reads, there is
  nothing for the twin to add.** The bars below then do not bind, no registered session runs, and that finding is the result of
  stage 2 on this setup;
- the twin is usable: its records are ok, its figure follows the true counters, arm t's flag changes within a few seconds of
  each switch, and its fallbacks to the host's port are a minority (the effect gate's check);
- the path crosses the break-even: the quiet path above ~230 MB/s a GPU, the busy one below it for a real share of loads (else
  change N, `RLKV_T280_FLOWS`); w's median priced rate in the quiet phases becomes `RLKV_T280_QUIET_MBPS` (provisional in the
  pilot: stage 1's 525);
- the on-off period suits the request stream: if the floor is as long as a half-period, no rule can react inside it; the
  period (`RLKV_T280_ONOFF`, 20 s on / 20 s off) is then lengthened and fixed here before any registered session;
- whether rate mode (r) differs from flag mode (t) by enough to be worth an arm.

## 5a. The pilot's outcome (12-07 13:41-16:48; lm_twp1; 600 requests an arm, q t o q of 150; NOT a result)
- The blind rule is blind: the host's own port read 0 MB/s while the middle link carried 1,197 MB/s; w decided against the link's
  state on 38 of 44 hits in the steady-busy phase (19 of 23 in the on halves) and followed 4 of 8 switches to busy.
- The twin's figure for the path: 1,224-1,250 MB/s busy, 0-1 quiet; its records valid 100 % of the time.
- Mean TTFT (quiet / steady busy / on-off, s): a 15.89 / 42.07 / 24.98; w 15.72 / 33.80 / 23.11; t 15.69 / 23.70 / 21.21;
  o 15.72 / 23.81 / 20.93; r 15.67 / 23.80 / 21.02. With the twin 1 of 38 steady-busy decisions went against the state, as the
  oracle's; the rate mode equals the flag mode.
- After a switch even the oracle needs a median 8.5-9 s to act (the first hit with a remote part arrives 2-7 s later; the flag's
  hysteresis): the on-off phases bound what any monitor can add at 20 s halves. Kept as registered -- it is part of the question.
- Fixed from it: the settings in the status line. All five arms passed their checks.

## 6. Readings (binding since 12-07 17:00; `tools/analysis/analyze_twin_network.py --session lm_tw1 lm_tw2`)
Per request by index, pooled over the two sessions, the 25-request block bootstrap SE; per phase type (quiet, steady busy,
on-off) and the whole run.
- **R1 -- does the twin help the blind rule? t - w in the on-off and the steady-busy phases:** **HELPS** if t - w < -2 SE;
  **LEVEL** if |t - w| <= 2 SE; **HURTS** if t - w > +2 SE. The claim "the twin's view improves the decisions" **fails if** R1
  reads HELPS in neither of the two phase types, or reads HURTS in any phase type (quiet included: the twin must cost nothing
  where it has nothing to add).
- **R2 -- t against the best of n / a / e in the same cell, per phase type and the whole run:** **LEADS** if t - best < -2 SE;
  **FOLLOWS** if |t - best| <= 2 SE; **BEHIND** if t - best > +2 SE. The claim "the rule with the twin follows the best fixed
  policy on a path it cannot see" **fails if** t is BEHIND in any phase type or over the whole run.
- **R3 -- how close to the oracle? t - o, described, not judged** (o - w beside it: what knowing the middle link is worth at
  all). If o - w is LEVEL, no view of the middle link helps this rule, and R1 cannot read HELPS for a reason of the twin's.
- Also read, each with its mechanism: per arm the reaction delay after every switch against the floor, the decisions against
  the link's state per traffic state, the twin's figure against the true counters, the attainment view and the tail.
- Expected: the gain, if any, in the on-off phases (the rule's last sample is from the other half of the cycle); little in the
  steady-busy phases after their onset (the rule's own loads converge on the rate); none in the quiet ones.

## 7. Checks per arm (the runner; an arm that fails is not banked)
The effect gate at every 300 requests and at the end (`tools/guards/effect_gate.py`: the NET TIER block, and for t / r the NET
TWIN block -- the state file was read, fallbacks a minority); the middle link followed the schedule (`analyze_twin_network.py
--effect`: the driver's line for every t / o phase, the agent took every command, a median of at least 600 MB/s on the middle
link while its client ran, both directions switched in the on-off phases, and for t / r at least 90 % of the poller's records
ok); the poller's record fresh and ok before the engine starts; the fused-copy fix active; the cache empty before the arm.

## 8. Disclosures
- An emulated network on one host (Open vSwitch bridges, veth pairs, `tc`), not real switches and NICs: the switches, the
  traffic, the twin and the engine share one machine's cores.
- NDTwin's usage figure is a sampled estimate (sFlow, 1 packet in 256, summed once a second): in our check of 12-07 it was
  within 1 % of the true counters at steady load and about 0.4 s late, with a second-to-second scatter of ~0.55 Gbit/s. It says
  how full a link is, not the rate a new load would get.
- NDTwin's kernel is prototype code from a research repository and runs as root; it and its Ryu controller are outside this
  repository (`NDTWIN_HOME`), bound to localhost.
- The oracle reads a switch port a GPU host would not own; it bounds the twin's value and is not a system.
- Our KV server speaks LMCache's `lm://` protocol, deprecated in LMCache 0.5.4, instead of a production store; one lookup round
  trip a chunk on the scheduler's path; stores to the cache cross the same path as loads.
- A single setting: one model (Llama-3.1-8B), one request set; about a quarter of the requests carry a remote hit at the 45 GB cap (stage 1),
  so per-request effects are diluted in the means and a switch is answered only when such a hit arrives.
- Decision 2's preload is not part of this experiment (it promotes disk-tier chunks only).

## 9. Result (12-08 11:05; sessions lm_tw1 forward, lm_tw2 reverse; 12 of 12 runs banked, every check passed)
Mean TTFT, s, both sessions pooled (`tools/analysis/analyze_twin_network.py --session lm_tw1 lm_tw2`):

| phase | w own view | t + the twin | o oracle | n recompute | a load | e estimate |
|---|---|---|---|---|---|---|
| quiet | 17.78 | 17.30 | 17.29 | 18.19 | 17.65 | 17.99 |
| steady busy | 36.29 | 22.12 | 21.85 | 21.74 | 35.15 | 39.98 |
| on-off (20 s halves) | 20.92 | 19.51 | 19.66 | 18.87 | 20.65 | 20.15 |
| whole run | 22.38 | 18.92 | 18.92 | 19.10 | 22.03 | 22.93 |

- **R1 (does the twin help the blind rule?) HELPS in both registered phases:** steady busy t - w = -14.18 +- 1.22 s, on-off
  -1.40 +- 0.27 s. Described: quiet -0.49 +- 0.24, whole run -3.47 +- 0.50.
- **R2 (t against the best fixed policy of the phase):** quiet LEADS (t - a = -0.36 +- 0.15); steady busy FOLLOWS (t - n =
  +0.38 +- 0.27); on-off BEHIND (t - n = +0.65 +- 0.18); whole run FOLLOWS (t - n = -0.18 +- 0.10).
- **R3 (the twin against the oracle):** level everywhere (whole run +0.01 +- 0.07; steady busy +0.27 +- 0.19; on-off -0.15 +- 0.19).
- Why the blind rule loses: after the link turned busy w reacted to 6 of 34 / 6 of 33 switches before the next one (81-85
  decisions against the link's state a session); its own port carries none of the middle link's traffic. It is no better than
  always load over the whole run (22.38 vs 22.03).
- Why on-off is BEHIND: with the true counters (o) the rule still needs a median 9-13 s to act on a switch to busy (the flag
  follows in 5-7 s, then the first hit with a remote part must arrive), against halves of 20 s; t and o reacted to 18-21 of
  31-32 switches. The limit is the rule's reaction, not the monitor: the twin equals the oracle.
- Limits: one model, an emulated three-switch network on one machine, one traffic pattern, two sessions.
