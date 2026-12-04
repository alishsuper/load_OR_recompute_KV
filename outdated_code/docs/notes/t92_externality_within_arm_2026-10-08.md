# T92 — what one load costs the others, within one arm (registered 2026-10-08, before any arm ran)

The user, 10-08 12:00: "register T92 for after the meeting, run it over the weekend", then "we don't need to keep the engine idle,
just queue after the last task and keep it running". Proposition 3's test. It runs behind T148's FINISHED marker.

## Why

Proposition 3 says a load costs the requests behind it. What exists is exploratory: T138 read the externality off the coin arms
between requests (a neighbour's load adds +307 [+183, +432] ms to a request on Llama-2 at the anchor load, B=4; −154 [−230, −78]
on Qwen2.5, where a load frees the GPU), with the deep-waiting intervals on Llama-2 including zero. T146 showed the symptom: the
rule's few deep-waiting loads on Llama-2 cost or save seconds each, and the rule prices none of that. The deck now names this the
open question. A within-arm, registered measurement with its own null is what turns it into a proposition with evidence.

## Design

A one-line change in the coin (`lmcache_hook/rlkv_sched_rule.py`, `RLKV_SCHED_COIN_BLOCKS=50:0.9:0.1`): the coin's share of
loads alternates by request index in blocks of 50 — P(load) 0.9 in even blocks, 0.1 in odd ones — keyed on the request and the
session's seed as before, so a request keeps its block and its side in every arm of a session. The requests the coin RECOMPUTES sit
among many loads in one block and few in the next; nothing about them changes except their neighbours. Each decision line carries
`blk=H|L`; four per-block counters and a banner make it verifiable by effect (the gate judges the shares per block from 300
requests). Index-locked blocks: drift within the arm (drive temperature, fill, the page cache) is balanced across the two labels.

`scripts/t92_externality_blocks.sh <llama|qwen> <suffix> <seed> [forward|reverse]`: T145's runner (T144's, T136's machinery with
the page-cache evictor: every load reads the device), machinery verbatim except the task's name. B=4, 1,000 requests per arm.

| arm | model, workload | load |
|---|---|---|
| `<sfx>lx_s8b4` | Llama-2-7B, `hiloc4800L` | anchor (`stoch_a`, up to 8 offered) |
| `<sfx>lx_s32b4` | Llama-2-7B | deep waiting (`stoch_a_w32`) |
| `<sfx>qx_s8b4` | Qwen2.5-7B, `hiloc4800` | anchor |
| `<sfx>qx_s32b4` | Qwen2.5-7B | deep waiting |

Sessions y1 (seed 171, forward) and y2 (seed 172, reverse), Llama-2 then Qwen2.5 within a session; `scripts/gated_t92_launch.sh`
at `=== T148 FINISHED`, merging branch t92ext (built on t148) at that marker.

## Registered verdict (`tools/t92_analysis.py`)

Per arm, on the recomputed requests (class `coin_rec`) after a wash-in of 10 requests at the start of every block (the previous
block's loads are still in flight): **E = mean TTFT(high-share blocks) − mean TTFT(low-share blocks)**, ms. Null: the same
statistic under 2,000 relabellings of whole blocks (which blocks count as "high" is shuffled; the request-to-block map is kept), so
drift and the per-block correlation of waiting are in the null.

* **CONFIRMS "a load costs the requests behind it" on Llama-2**: at the anchor load E > 0 and above the null's 97.5th percentile
  in every valid session, two at least.
* **REFUTES**: E ≤ 0 or inside the null there in every valid session.
* INCONCLUSIVE otherwise.
* Deep waiting is reported, not judged (the queue's own state is in the gap). Qwen2.5 is reported, not judged; the prediction
  there is E ≤ 0 (a neighbour's load frees the GPU).

Prediction on Llama-2 at the anchor load: T138's +307 ms per neighbour load, with about 20 more loads per high block among ~8 in
flight, puts E near +1 s against a null of a few hundred ms. Reported with E: the loads per block (high / low), E per extra
neighbour load, and the loaded requests' own E (a load among many loads against among few: the drive's contention).

VALID per arm: T136's coin validity (banked, the rule and coin banners, measure mode, the worker deciding nothing, a fresh split, p
in the band 100–1,000, both coin sides, the feed joined) AND the blocks banner with all four per-block counters above zero and the
high share above the low share AND the evictor evicted with the device share ≥ 0.8 AND at least 40 recomputed requests on each
block type after the wash-in.

## Cost

Llama-2 arms about 45 min, Qwen2.5 about 20, plus 20-min cool-downs: about 3.5 h per session, 7 h for two. Behind T148 (FINISHED
about 05:00 Fri 10-09) the chain ends about 12:00 Fri. The hook change is on the serving path: it rides the t92ext branch, the
launcher merges it at the marker, runs the task's tests on the merged tree, then the chain gate's full suite; the first arm's
effect gate at 300 requests is the live check that the share alternates.

## After this

If CONFIRMS: the externality-aware rule (the 10-03 plan on branch t92: a price term for the loads waiting behind a request)
becomes a registered task with this measurement as its calibration. If REFUTES: proposition 3 is withdrawn at this load and the
rule's deep-waiting gamble on Llama-2 needs another explanation.
