# Why the MTDS comparison is Llama-only — their equation cannot decide on Qwen

**2026-09-10, off-engine.** Tool: `tools/mtds_eq9_binding.py`. Banked: `results/sim/mtds_eq9_binding.json`.
Asked by the user: *"why mtds only on llama? how about qwen?"*

## The answer is in their equation, not in our schedule

MTDS Eq. 9 declines a load when reading it back costs at least the prefill it saves:

    load_s  = tokens × bytes_per_token / B_w
    saved_s = tokens × c
    defer iff load_s ≥ saved_s

**`tokens` cancels.** The comparison reduces to

    defer iff  bytes_per_token / B_w  ≥  c

which contains nothing about the request. It is a **per-token constant**: for a given model, drive and bandwidth
it returns the same answer for every request in the run. Their rule cannot express a per-request decision at all
— it selects one of two constant policies, always-fetch or never-fetch, and which one depends only on which side
of that inequality the hardware falls.

## Validated against the arms that really ran it, before predicting anything

| arm | model | B_w | predicted | observed | |
|---|---|---|---|---|---|
| `mtds_m6` | Llama-2 | nominal | FETCH everything | 0 defer / 2,785 fetch (0.0%) | **agrees** |
| `mtdsn_x2` | Llama-2 | nominal | FETCH everything | 0 defer / 2,745 fetch (0.0%) | **agrees** |
| `mtdsm_x3` | Llama-2 | measured | DEFER everything | 2,580 defer / 6 fetch (99.8%) | **agrees** |

Three for three, covering both answers and both bandwidth modes. The tool refuses to draw any conclusion if this
step fails.

## Applied to both models, on measured inputs

| model | bytes/token | B_w | load µs/tok | c µs/tok | Eq. 9 says | margin |
|---|---|---|---|---|---|---|
| Llama-2 | 524,288 | nominal 3.5 GB/s | 149.8 | 274 | FETCH everything | 0.55× |
| Llama-2 | 524,288 | measured 684 MB/s | 767.1 | 274 | **DEFER everything** | 2.79× |
| Qwen2.5 | 57,344 | nominal 3.5 GB/s | 16.4 | 213 | FETCH everything | 0.08× |
| Qwen2.5 | 57,344 | measured 1,468 MB/s | 39.1 | 213 | FETCH everything | 0.18× |

**On Qwen, Eq. 9 cannot decline — at either bandwidth, and not marginally.** The closest it comes is 0.18× of the
threshold, a factor of 5.5 away. An MTDS arm on Qwen would be a byte-for-byte replica of always-fetch, which is
already banked (`belady_rec_g7q` 4,862 ms, T47qwen; T34b 4,597 ms).

## What this means for the paper

The question "does our rule beat MTDS on Qwen" **has no content**: on a 56 KB/token model their rule *is*
always-fetch, and ours ties always-fetch there too (T47qwen, −23 ± 11 ms). Both rules agree because the decision
does not bind. The place two fetch rules can differ is the substrate where reading is expensive enough to be worth
declining — Llama-class KV — which is exactly C10's scope condition and what T70 measures on the load axis.

**This is a stronger statement of the contribution than the TTFT delta.** The headline is not that we beat them by
+925 ± 56 ms (T58); it is that on the same workload ours deferred **1,250 of 2,689** decisions while theirs
deferred **0 of 2,785** — because Eq. 9 has no queue term, so it cannot vary within a run at all. Their rule is a
constant selector; ours is a decision.

## Limitation, stated here rather than after the next result

This is our implementation of their published Eq. 9, not their artifact, and the geometry constants
(524,288 and 57,344 bytes/token) are computed from each model's published architecture rather than measured on
the wire. The validation step is what makes the closed form trustworthy: it reproduces three real arms including
one that defers 99.8% of the time, so the form is right even if a byte-count were slightly off — the Qwen margin
would have to be wrong by 5.5× to change the conclusion.
