# T136 -- the length x batch sweep: proposition 1's direct test (design, 2026-09-30, for the user's check before any run)

## The question

Proposition 1: the break-even length n* (where loading a cached prefix and recomputing it take the same time) moves with the engine's
state -- the GPU's batch and the SSD's waiting reads. Slide 7 of the 10-09 deck shows the two paths crossing between two loads, but
from two kinds of run (the load cost from the fixed-threshold arms, the recompute price from the GPU-term sessions). This sweep
measures BOTH paths in the same runs, over the professors' two variables -- token length and GPU load -- and reads n* directly.

## Design (no new serving-path code)

For each cell (cached length x batch x SSD state), two arms in the same session, same workload, same state:

| arm | how | what it measures |
|---|---|---|
| always load | LMCache disk on, min_retrieve_tokens = 0 | the load path's TTFT for every hit |
| always recompute | LMCache disk on (it still stores), min_retrieve_tokens above every hit | the recompute path's TTFT for the same hits |

Cells:

| variable | levels | how it is set |
|---|---|---|
| cached length | ~1,700 / 3,400 / 6,800 / 10,200 prompt tokens | the same 4,800-request sequence cut to four lengths (hiloc4800XS -- derived with tools/ctx_workloads.py, off-engine -- and the banked S / L / XL) |
| GPU load | batch cap B = 4 and B = 8 | max_num_seqs, as in the GPU-term sessions |
| SSD state | anchor load (bursts up to 8) and deep waiting (bursts up to 32) | the two banked schedules, as in every rule session |

Model: Llama-2-7B on the two 3090s (the roofline says only Llama's paths can cross; Qwen's are 20-45x apart at the floor). One Qwen
cell (6,800 tokens, B=4, deep waiting) as the negative control: it should show no crossing.

Size: 4 lengths x 2 batch caps x 2 SSD states x 2 arms = 32 Llama arms + 2 Qwen arms. At 500 requests per arm (~25-30 min with
cool-downs), about 16-18 GPU-hours: Fri 10:00 -> Sat evening, inside the plan. Same runner machinery as T118 (quiet wait, effect gate
at 300, the final check, disk residue cleared between arms), launched by a gated launcher that waits on T133's FINISHED marker.

## Readout, registered before the run

For each (B, SSD state): the per-request TTFT difference (load - recompute) at each length, and the crossing length n* where it
changes sign (interpolated between the two lengths that bracket it; "below the range" / "above the range" when there is no sign change).

* **Confirms proposition 1** if n* moves with B at a fixed SSD state AND with the SSD state at a fixed B, in the predicted
  directions: a larger batch lowers n* (recompute dearer -> load more), deeper waiting raises it (loading dearer -> recompute more).
* **Refutes it** if one length separates the two paths in every cell (n* the same within one length step everywhere).
* **Inconclusive** if no cell has a sign change inside 1,700-10,200 (then n* lies outside the range we can derive, and that is
  reported as such).

## Known caveat, and the one option that removes it

The "always load" arm loads every hit, so its SSD is busier than any mixed policy's would be: the load path is measured under the
queueing it itself creates (the policy's footprint, T68's lesson). That biases the load path up, which can only move n* upward;
it does not create or remove a crossing that depends on B. **Option (needs a small serving-path change, then the full suite and a
merge):** a coin mode in the scheduler-side rule -- each hit loaded or recomputed at random, 50/50, logged -- so both paths are
observed under the SAME state in ONE arm, halving the arms (16 + 1) and removing the footprint bias. Recommended if the user agrees
to one more code change before Friday; otherwise the two-arm design above runs with no code.

## What the user decides

1. Two-arm design (no code, ready Friday) or the coin mode (cleaner, one more code change first).
2. The four lengths (add ~1,700 by deriving it; anything shorter needs a new cut) and the two batch caps.
3. 500 requests per arm (the size above) or 1,000 (twice the time, tighter per-cell intervals).
