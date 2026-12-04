# T146 — never-load beside the rule (registered 2026-10-07, before any arm ran)

The user, 10-07: "let's go for it, we can start even now since the infra is idle ... just keep going". This is slide 15's NEXT
item "a never-load arm beside the rule: the engine's best policy on Llama-2, measured as a policy".

## Why

On Llama-2 the coin found recompute faster than loading, or tied, in every state of this drive: T136 at the anchor load
(+188 to +465 µs per hit token at B=4), T144 at a light load (+85, +91 on long hits; short hits tie), T145 with the drive idle
(−13, −16: a tie). So the best FIXED policy on Llama-2 here is never to load. T118's five sessions measured the rule only
against LMCache as shipped and LMCache's threshold K=4096 (rule − K: −620 ms at the anchor load, −3,906 under deep waiting), and
in session 5 the rule recomputed 539 of 557 priced hits at the anchor load: close to never-loading, never measured beside it.
On Qwen2.5 the coin found loading faster at every length (T137) and with every load read from the device (T143); the rule
loaded every hit it priced (T118 session 5: 0 of 774 recomputed). Never-load should lose there.

## Design

`scripts/t146_never_load.sh <llama|qwen> <suffix> [forward|reverse]` — T118's runner, machinery verbatim except the unit
name. Per session and model, four arms, B=4, 1,000 requests, T118's workloads (Llama-2 `hiloc4800L`, Qwen2.5 `hiloc4800`):

| arm | treatment |
|---|---|
| `<sfx>ln_s8b4`, `<sfx>ln_s32b4` (Qwen: `qn_`) | never-load: `LMCACHE_MIN_RETRIEVE_TOKENS=8192`, the context, so no hit reaches it (T110's never-load bound; the effect gate judges it as one: hits skipped, none loaded) |
| `<sfx>lz_s8b4`, `<sfx>lz_s32b4` (Qwen: `qz_`) | the scheduler-side rule, T118's arm unchanged |

`s8b4` is the anchor load (`stoch_a`), `s32b4` deep waiting (`stoch_a_w32`). The page cache is not evicted, as in T118, so the
rule's numbers stay comparable with its five sessions; the device's bytes read are recorded per arm and reported. Sessions
alternate the cell order: w1 forward, w2 reverse, w3 forward; Llama-2 then Qwen2.5 within a session.
`scripts/gated_t146_launch.sh` runs them back to back until the user stops the chain (`logs/T146_HOLD`).

## Registered verdict (`tools/t146_analysis.py`)

d = mean TTFT(rule) − mean TTFT(never-load), ms, per load and session: T118's prediction (a) on the same arm summaries, with
T118's registered tie margin of 300 ms.

* **Llama-2.** CONFIRMS "the rule matches the best fixed policy on Llama-2" if d ≤ +300 ms at both loads in every valid
  session. REFUTES it if, at one load, d > +300 ms in every valid session. INCONCLUSIVE otherwise.
* **Qwen2.5.** CONFIRMS "never-load is the wrong fixed policy on Qwen2.5" if d < −300 ms at the anchor load in every valid
  session. REFUTES it if d ≥ −300 ms there in every valid session. INCONCLUSIVE otherwise. Deep waiting is reported, not
  judged.
* A verdict needs at least two valid sessions.

Reported, not judged: P50 and P95 of the same difference; the per-request difference joined by request id with a naive
interval (requests in one arm share their waiting, so it is too narrow; the sessions are the replication); the rule's
decision mix; the device's bytes read per arm.

VALID per session: T118's validity on the four arms (banked with hits, timers on, no Errno 28, the feed joined, the rule acting
only in its arms with its p in the effect gate's band 100–1,000) and each never-load arm read `min_retrieve_tokens` = 8192,
skipped hits and loaded none.

## Cost and order

A Llama-2 arm takes 30–55 minutes plus the 20-minute cool-down (T118 session 5), so a Llama-2 session is about 4 hours; a Qwen2.5
session about 2.5 hours (never-load arms may run longer: every hit is recomputed). Two sessions of both models need about 13 hours.
