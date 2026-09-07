# Preliminary report 09-08 — one page per technical novelty, then ten backup figures

**Slides 1–3 are the deck**: one page for each technical novelty (`00a_novelty_one`, `00b_novelty_two`,
`00c_novelty_three`). Asked for on 09-07 — first "more like a one-page summary for my professor", then
"one figure for each novelty … each novelty is a technical novelty, and for each provide the work that
needs to be done to prove it". Each page has the same five parts, so they can be read in any order:

1. **The technical novelty, in one sentence** — the amber strip. Not the result: the *claim*.
2. **What already exists** — the closest prior work, named, including the work that got there first.
3. **Why ours is technically different** — the mechanism difference, never the measurement.
4. **What we already have** — the evidence, with its numbers.
5. **What would prove it** — numbered steps, each carrying the state of that work
   (`IN PROGRESS` / `QUEUED` / `NOT BUILT` / `NOT STARTED`). This is the honest part: novelty 1 rests on a
   head-to-head that is running, novelty 2 on an arm that is not built, and novelty 3 is a proposal whose
   third step is what would turn it into a contribution.

The ten figures behind them (three per novelty, plus the preemption discussion) are the backup for
questions. `OUTLINE.md` is the talk, one paragraph per figure. One figure per slide in `deck.pptx`
(thirteen slides).

## The figures

| figure | slide | says |
|---|---|---|
| `00a_novelty_one` | **slide 1 — novelty 1 (C10)** | the technical novelty is the SIGNAL: decline a hit on the tier's measured queue wait net of the GPU backlog, not on a nominal bandwidth (MTDS's). Evidence +2,818 ± 96 on Llama-2, −23 ± 11 idle, 78% of LMCache's tier cost handed back. **Proof needed:** the MTDS head-to-head (T41, registered ≥ 1,500 ms) — in progress |
| `00b_novelty_two` | **slide 2 — novelty 2 (C11)** | the technical novelty is the CRITERION: a KV write is worth P(reuse) × (recompute − read), so hit-rate admission and ours admit different blocks. Evidence 80.4% never read, SSD writes halved, +227 ± 58 ms. **Proof needed:** same counter / two criteria in one session (NOT BUILT) and the criterion on LMCache's store path (T54, queued) |
| `00c_novelty_three` | **slide 3 — novelty 3 (C2/C6), proposed** | the technical novelty is a LEARNED policy for the multi-tier decision on measured TTFT — nobody has one, KVP is GPU-only and defers multi-tier. What makes training possible is the exploration-logged dataset (flip 1 in 5 at a known probability). **Proof needed:** the headroom map (in progress), the signals the rule cannot see (not built), then a learner that beats the rule by > 100 ms |
| `01a_decision_existing` | novelty 1 (C10), existing work | every system takes a tier hit; Cake/CacheFlow split it, MTDS decides from a nominal number; nobody asks whether the hit is worth taking now |
| `01b_decision_problem` | novelty 1, the problem | fetching costs 1.8 s on Llama-2 and saves 1.4 s on Qwen on the same drive; LMCache's own disk tier costs +4,710 ms and a cap recovers 4% of it |
| `01c_decision_solution` | novelty 1, solution + challenge | the zero-constant rule (+2,818 ± 96 on Llama-2, a tie on Qwen, the cap sweep flat); the challenge was measuring capacity and cost inside the engine |
| `02a_admission_existing` | novelty 2 (C11), existing work | KV systems store every block; flash caches admit for hit rate; IMPRESS drops tokens; nobody prices a write against recompute |
| `02b_admission_problem` | novelty 2, the problem | 80% of writes never read (simulator variants are labelled: touch ≥ 3 is the SIMULATOR's, the live arm is seen ≥ 2); an oracle cuts writes 92% and raises hits 52%; ~8 TB written per arm, wear 2% → 25% in six days |
| `02c_admission_solution` | novelty 2, solution + challenge | admit once a SECOND request asks for the block (RLKV_STORE_ADMIT_SEEN=2, the live threshold): writes halve, TTFT +227 ± 58 faster; the challenge was attesting the gate acted (T36 tonight) |
| `03a_bound_existing` | novelty 3 (C2/C6), existing work | the learned-caching line reports gains without ceilings; no instrument settles whether RL can help the fetch decision |
| `03b_bound_problem` | novelty 3, the problem | four learners lose or tie (−887, −853, −208, −176, −58 ± 58), the cap sweep is flat, the model-based bound was INVALID; the headroom is unmeasured |
| `03c_bound_solution` | novelty 3, solution + challenge | T37b: flip one decision in five, price the other branch by exchangeability, H = Σ positive gains judged against its permutation null; registered PASS H_adj ≤ 100 ms / FAIL > 300 ms; runs Monday |
| `04a_discussion_preemption` | discussion (the advisor's question, 09-06) | preemption is the scheduler's GPU-block policy and never fires at our operating point (0 events, peak KV 42–64%, four slots); recompute-everything is our never-fetch arm (right on one model, wrong by 1.4 s on the other); an admission pair (max_num_seqs 4 → 8) is a separate axis, ~5 h, not before Tuesday |

## Status

| novelty | evidence on the figures | pending |
|---|---|---|
| 1 · the decision (C10) | T34a/T34b quads, T44 l7 + T46 w8/w9, T30 Llama, T29 | T47 Qwen (the final rule on the light tier, Mon ~04:50), T49 (capacity-matched LMCache, Mon ~08:20), T41 (vs MTDS, Mon evening); T46 w9 banked 22:06 (recovers 78% of the tier cost, still +1,095 over no-disk) goes into 1b/1c in the revision |
| 2 · admission (C11) | the trace/simulator finding, T21 on the Crucial | T36 attestation re-run (Mon ~10:50–16:20) |
| 3 · the bound (C2/C6) | the four learner pairs, T29, T37 INVALID | T37b (Mon ~08:20–10:50, amended 09-06 23:05 against its noise floor): the number that turns the negatives into a bound |

First version 2026-09-06 evening; the one-page summary added 2026-09-07 14:55 and put first.
Figures 00a, 1c and 3c carry the pending markers; 3c is a proposal until T37b banks. When T37b lands tonight,
the one-pager's novelty-3 line ("first map tonight") and 3c's band both become the measured H — one FACTS
entry and one line each. Two wordings are the user's, 09-07 15:xx, and must survive edits: novelty 2 names the
**SSD** in every line ("it's not clear saving block where? gpu or ssd?") and novelty 3 is a **proposal**, not a
verdict on RL ("we must say we hope rl can still help, make this one more like a proposal") — both are pinned by
tests in `tests/test_fig_0908.py`. A third correction came out of the same review: the LIVE admission arm runs
`RLKV_STORE_ADMIT_SEEN=2` (a **second** sighting — `scripts/t36_admission_attest.sh`, "T21 verbatim"), while the
`touch ≥ 3` numbers are the **simulator's** variant; 00a, 02b and 02c now say which is which, and a test pins it
against the runner. A *sighting* is a lookup of that block, hit or miss: a block computed once and never asked
for again sits at exactly one and is never written. Status lines carry no wall-clock dates ("in progress"), also
test-enforced. T49 c10 (capacity-matched LMCache, ~03:25 Tue) likewise sharpens novelty 1's LMCache line;
the indicative c9 pair (287 ± 34 ms ahead of no-disk) is registered in FACTS but deliberately not on a figure yet.
