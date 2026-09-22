# What drives GPU load, host-CPU load and SSD load — and which of our terms each one moves

*Written 2026-09-22 (T113). The professors asked on 09-21 for a rule that works **under load**, naming the GPU first. Before we can
claim that, we have to be able to say what "load" is on each of the three resources, which knob produces it, and which of the five
terms it moves. Every number below is from a banked arm, named. Where we have not measured, it says so — the point of this file is
to keep those two apart.*

The five terms, for reference (proposal §3.2): `T_GPU`, `T_CPU`, `T_SSD`, `T_rec` (recompute), `t_dec` (deciding).

---

## 1. GPU load

### What produces it

| source | knob | what it does |
|---|---|---|
| requests resident at once | `--max-num-seqs` (**B**) | how many requests share every step; the rest wait |
| work admitted per step | `--max-num-batched-tokens` (**S**) | the prefill budget one step may spend; a prefill of `n` tokens takes `⌈n/S⌉` steps when it has the budget to itself |
| requests offered | the client's schedule (per-index worker allowance) | fills the waiting queue; **above B this becomes wait, not GPU work** |
| tokens each request must prefill | `L − max(h_G, h_C+h_S)` | the actual work: prompt minus whatever a cache supplied |
| decoding | every running request | one token per request per step, competing with prefill for S |
| KV memory | `--kv-cache-memory-bytes` (**G**) | 65,536 tokens on both our models; bounds how many requests can be resident |

### What it moves, measured

`T_rec` grows and then saturates; the wait `W` takes over. Llama-2 at B = 4, one session, same work per request (~6,550 tokens to
prefill at every level):

| in flight | prefill experienced | per token | queue mean |
|---|---|---|---|
| 1 | 1,701 ms | **260 µs** | 0 ms |
| ~3.8 | 2,226 ms | **340 µs** | 60 ms |
| ~6.8 | 2,242 ms | **343 µs** | 5,096 ms |

Qwen2.5 at B = 4: 233 → 305 µs/token, the same +31 %. So the recompute term rises about a third and then flattens, on both models;
past that point offered load turns into queueing, not into slower prefill. Against the constant the rule prices with (300 / 240 µs)
the experienced rate is **1.13–1.14× on Llama and 1.27× on Qwen** at the operating point, and past 2× at the 95th percentile.
Source: `lm_p1lm4_c*`, `lm_p1qm4_c*` (T123), via `tools/prefill_under_load.py`.

`T_CPU` does **not** move with GPU load: 7.8 / 7.8 / 7.9 ms for a one-document hit at three levels, with the 90th percentile within
0.1 ms of the mean (`lm_p1qm4_c1/c4/c8`).

`T_GPU`, `T_SSD` and `t_dec` against GPU load: **not yet measured** (T114 with the timers; `t_dec`'s round trip is the piece that
should move, since the lookup is answered by a thread inside the busy worker).

### Trap found here
`--concurrency` is **not** a load knob on this harness. The client's in-flight count is capped per request index by the schedule
file, and `--concurrency` only bounds it from above: at 16 the measured mean in flight was 6.77 against 6.76 at 8, so those two arms
were one experiment run twice. The axis is the schedule's worker allowance (`stoch_a` offers a mean of 6.9, peak 8) or **B**.
`tools/mk_stoch_sched.py` now takes the level as an argument.

---

## 2. Host-CPU load

### What produces it

| source | what it does |
|---|---|
| the tier's read path | kernel I/O, LMCache's serial event loop, copies into pinned buffers — the reason a "disk" wait is partly a CPU wait |
| the store stream | every chunk LMCache writes passes through the same host path |
| the engine's own Python work | scheduler, detokenisation, and the lookup server **thread inside each worker** |
| our hook | wrapping every read and timing every load (the first hypothesis for the +18 ± 7 ms seen on Qwen with zero declines) |
| the CPU power state | the governor / EPP setting |
| other tenants | the box is shared |

### What it moves, measured
The 08-27 A/B: switching the governor from `performance` to `power-saver` moved the tier's per-lookup wait **1.58×** (14.7 s vs
~9 s), with EngineCore at 74 % and the workers at 89 % CPU, while the GPU-bound arm did not move at all. Restated two days later:
*the host's power state and the drive's state both move the tier's service latency.*

**Not measured:** host-CPU load as an independent axis under our current arms — the 08-27 test changed the power state, not the
amount of CPU work. T114b (optional) repeats one load level under `power-saver` to see which of the five terms stretch.

### Prior art here is a blank in both directions
The sweep of 09-22 found nothing that prices a KV decision against host-CPU state, and nothing to concede either. That makes it the
weakest-supported of the three and it must **not** become a novelty sentence before it is measured.

---

## 3. SSD load

### What produces it

| source | measured magnitude |
|---|---|
| **the store stream** — LMCache writes every chunk by default | Llama-2: **2,235 GB written per 1,000 requests** (`lm_f3l_minret`); Qwen: **170 GB** (`lm_f3q_disk`) |
| **re-stores** — a declined hit reads as a miss, so the chunk is recomputed and written again | +**42 %** on the rule arm (3,163 GB vs 2,235; +36 % and +40 % in the two other sessions) |
| **loads** — bytes read back for admitted hits | 253 GB (threshold arm) vs 46 GB (rule arm): declining moves bytes from the read side to the write side |
| **KV bytes per token** — a property of the model, not a knob | Llama-2 512 KB/token → a one-document hit moves **1.74 GB**; Qwen 56 KB/token → **0.19 GB**. A 9× difference, and the reason the two models sit on opposite sides of break-even |
| the drive's own background work | garbage collection and SLC folding at a full working footprint — the mechanism that destroyed the Kingston (p25 fell 3.15 → 1.22 GB/s over three days at a 400 GB footprint) |
| eviction and TRIM | returns space; competes with live traffic |

### What it moves
`T_SSD` directly, through both terms of `(Q + h·k) / R`: the store stream lowers `R` for concurrent loads (assumption A5: `R` is
endogenous), and queued work raises `Q`. This is the one load our rule already reads in-run.

### Trap found here
An arm's "SSD time" is not all SSD: of 765 whole loads in a Qwen disk arm, **577 touched the drive and 188 did not** — a quarter
were served from DRAM under the same name. The level stamp added in T113 types every load instead of inferring it.

---

## 4. How the three interact

- **Writes lower the read rate.** The tier is one device; the store stream and the loads share it. This is why `R` cannot be a
  constant and why a rule calibrated offline on an idle drive does not transfer.
- **A decline moves work from the drive to the GPU.** It saves `(Q + h·k)/R` and spends `p·h` — and on a busy GPU that `p` is
  larger, which is precisely why reading only the drive's state is biased. Measured on our own stack: about 1 s of added delay per
  excess deferral near the rule's operating point, rising to ~4.4 s beyond twenty.
- **The host CPU sits under both.** The tier's read path and the engine's own work share it, so host-CPU pressure can look like a
  slow drive (08-27) without the drive changing at all.
- **The model chooses the regime.** At 512 KB/token a Llama hit is 1.74 GB and the drive loses to recompute; at 56 KB/token a Qwen
  hit is 0.19 GB and it wins comfortably. One threshold cannot be right for both — which is the cross-model half of the case for an
  adaptive rule (T108, T110/T122/T124).

---

## 5. What is still unmeasured, and which task closes it

| gap | task |
|---|---|
| `T_GPU`, `T_SSD` and `t_dec` as functions of GPU load | T114 (the sweep, with T113's timers) |
| the lookup round trip under a busy worker — the last piece of the decision cost | T113's timers, read in T114 |
| host-CPU load as an axis in its own right | T114b (optional), and nothing in the literature to lean on |
| offered load above ~8 in flight | needs the new schedule levels (`stoch_a_w16`, `stoch_a_w32`), generated 09-22 |
