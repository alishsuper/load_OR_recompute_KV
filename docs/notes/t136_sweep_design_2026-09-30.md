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

## The user's decisions (09-30 22:00, "go") and one forced change

1. **Coin mode.** One arm per cell. Each hit is loaded whole or recomputed whole by a coin, P(load) = 0.5, keyed on the client's
   request id (rlkvNNNNNN) and a per-session seed: a request re-examined while it waits for blocks gets the same side every time,
   and a new seed re-randomises the next session. The rule still prices every hit, and the per-lookup line logs what it WOULD
   have chosen plus the priced totals of both sides -- so the same arm also scores the rule and every length-only threshold
   offline (inverse-propensity, p known) and checks the model's prices against the measured difference. No re-store: a tails
   hit is declined through LMCache's own below-min branch, which records the hit for save-skip (T117's design).
2. **Lengths and batch caps.** B = 4 / 8 (max_num_seqs), loads stoch_a / stoch_a_w32, as registered. Lengths ~1,700 / 3,400 /
   6,800 and **~8,000 in place of 10,200** -- forced, not chosen: Llama-2's window is 8,192 tokens (4,096 x linear RoPE 2.0);
   10,200-token prompts need VLLM_ALLOW_LONG_MAX_MODEL_LEN and positions beyond vLLM's rotary cache (vLLM's own warning: nan or
   an out-of-bounds read), the 08-28 context sweep's XL arms never banked, and 8 x 10.2k tokens exceed the 65,536-token GPU KV,
   so B = 8 could not happen at that length. ~8,000 keeps max-model-len 8,192 (every banked arm's) and 8 x 8k inside the KV.
   Each workload carries two hit lengths (one cached document or two), so the four workloads give eight hit-length points.
3. **1,000 requests per arm; two sessions.** 16 Llama cells + the Qwen control (6,800, B = 4, deep waiting) = 17 arms per
   session, ~16 h; session 2 with a new seed and the cell order reversed (drift then cannot line up with a cell variable).
   Chained directly behind T133 (Thu ~11:00), not Fri 10:00, so the GPUs do not idle for a day.

## Readout of the coin arms (registered before the run; supersedes the two-arm readout above)

Per cell (length x B x load) and per hit-length group: d = TTFT(heads) - TTFT(tails), the median difference with a bootstrap
95 % interval over requests; the coin makes it the path's direct effect at the 50/50 state. n* per (B, load) = the hit length
where d changes sign, interpolated between the bracketing points; "below the range" / "above the range" otherwise.
* **Confirms proposition 1** if, in BOTH sessions, n* moves with B at a fixed load AND with the load at a fixed B, in the
  predicted directions (larger batch -> lower n*; deeper waiting -> higher n*), each move larger than one hit-length step.
* **Refutes it** if one hit length separates the two paths in every cell of both sessions.
* **Inconclusive** if no cell changes sign inside the hit-length range, or the two sessions disagree on a direction.
* Also reported, not judged: the best fixed threshold K per state and the rule's would-choice, scored offline from the same
  arms (the policy's own footprint is not in an offline score -- stated with it); the model's predicted difference against d.

## A registered bar changed during the run (10-01 12:0x, the user's go) -- recorded here, not hidden

The validity bar "p in 150-700 us/token" is now **100-700** (tools/effect_gate.py `P_BAND`, read by tools/t136_analysis.py).
Why: lm_c1xs_s8b4 (the ~1,700-token workload, anchor load) read 148 at 300 requests and the effect keeper raised an alert; the
estimate was 223 by 600 requests and the arm passed its own checks at 600 and at the end. The roofline (results/notes/
roofline_2026-09-30.md) puts an idle Llama-2 prefill at 105-144 us/token, so 148 is a possible true price on a lightly loaded
engine with short prompts, not a broken estimate; every broken estimate seen so far read 0, 40, 2,346 or 8,642 -- all still
outside 100-700. An open alert stops the launcher at the next session boundary, which is why it could not be left to recur.
No banked arm's verdict changes: every arm's final p (223 / 266 / ...) is inside both bands. The running runner's header still
says 150-700 (a running script is never edited); it is corrected after the sweep. T118's analysis keeps 150-700 for its five
banked sessions (all read 280-311 on the rule arms).
