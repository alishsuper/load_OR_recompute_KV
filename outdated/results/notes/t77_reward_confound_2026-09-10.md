# T77 — the write-side reward credits an admit with six times what admitting actually buys

**2026-09-10, off-engine.** Started as "where does the oracle's room live"; became a finding about the reward
that T66 stage C and T75 both score against. Tool: `tools/t77_oracle_decomposition.py`.

## How it surfaced

Decomposing the oracle's advantage per (touch, gap, occupancy) cell, the best cell-based policy came out at
**135% of the oracle's room** — impossible, since the oracle sees the outcome and bounds every policy.
Cross-fitting the cell choice moved it only to 133%, so it was not selection noise. The bound was not the bound.

## The cause

The reward is `r = loaded − λ·1[admit]`, and `loaded` means *"this key was served later, by whatever copy"*. It is
a property of the KEY's future, credited to every decision on that key regardless of the action taken:

| | P(loaded &#124; admitted) | P(loaded &#124; declined) |
|---|---|---|
| all decisions | 38.2% | **18.6%** |
| first decision per key only | 22.9% | **15.4%** |

A declined block is recorded as loaded 18.6% of the time. So declining earns that credit for free while paying
nothing, and under this reward at λ = 0.2:

    decline everything   +0.2390
    rule touch>=2        +0.1915
    admit everything     +0.1049

**The reward prefers never writing to the tier at all** — which the live arms flatly contradict (T34b: never-fetch
6,027 ms against always-fetch 4,597).

## What admitting actually buys, causally

T66 stage B flipped 20% of admission decisions at random. The flip is only random *within* a stratum of what the
rule wanted — flipped-admit and flipped-decline are otherwise different populations (low-touch vs high-touch),
which is why the naive flipped-vs-unflipped contrast comes out with the wrong sign (−14.8%). Within strata:

| stratum | stored | not stored | causal effect |
|---|---|---|---|
| rule wanted ADMIT | 43.9% (n=4,117) | 34.4% (n=1,052) | **+9.5% ± 1.7pp** |
| rule wanted DECLINE | 19.6% (n=1,266) | 15.4% (n=5,188) | **+4.2% ± 1.2pp** |
| weighted | | | **+6.6%** |

**Storing a block raises its later-served rate by 6.6 percentage points — not the 38.2 the reward credits.**

## What this retracts, and what survives

**RETRACTED.** The "+0.0336 of real room" figure from T75's power check, which I quoted twice today as the room a
policy could capture and as the basis for a "proof RL can't work". The oracle is not a valid ceiling under a
reward whose outcome barely responds to the action, so that number does not mean what I said it meant.

**SURVIVES, and is strengthened.** The break-even price implied by the causal effect is λ ≈ 0.066. The sweep runs
0.05 / 0.1 / 0.2, so λ = 0.1 and λ = 0.2 sit *above* break-even, where "decline more" is the right answer under
the causal accounting as well as the confounded one. Every challenger tested there (gap cutoffs in stage C, the
learned uplift admitter in T75) declines MORE than touch>=2, so the confound and the price both favoured them —
**and they still failed to beat it.** Those negatives are conservative.

**NEWLY BROKEN.** T75 showed the estimator has no statistical power at λ = 0.05 or 0.1 — which is precisely the
region around the true break-even where the admission decision is actually live. So the off-policy framework on
this log cannot answer the question at the price that matters. That is a limitation of the method, not a proof
about the policy class, and it must not be presented as one.

## What is presentable for novelty 2

The causal number itself: **admission was randomised inside a serving engine and storing a block was measured to
raise its served rate by 6.6 ± 1.0 pp.** No related work randomises admission in-engine to measure this. Together
with T54's live result (79% of device writes removed at −350 ± 79 ms) and T55's derivation of the threshold, that
is a claim about the write decision that rests on measurement rather than on a swept constant.
