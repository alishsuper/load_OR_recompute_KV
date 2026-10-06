# T145 — the Llama-2 coin with the drive idle between requests (registered 2026-10-06 22:45, before any arm ran; the user's "sounds good")

**Why.** T144's session m1 (10-06, VALID): at a light load the short-hit cell tied — g −15 [−47, +17] µs per hit token,
LMCache's retrieve at 145 µs per token against a recompute price of 146 — but the long-hit cell kept a gap: g +91
[+71, +111], retrieve 327, price 233. The control beside them (the anchor load) read +280 [+91, +469]. A long-hit request
stores up to 3.5 GB of new KV; with requests issued 8 s apart the drive is still writing that when the next load arrives.
The long-hit cell was "lighter", not idle.

**Treatment.** T144's long-hit light cell again, with **15 s** between requests (`data/sched/light_p15.json`, from
`tools/mk_light_sched.py 15`), B=4, 400 requests, the page cache evicted, everything else T144's runner. One cell per
session, **with T144's own coin seeds**: n1 with seed 151 (the twin of `lm_m1l_s1b4`) and n2 with seed 152 (the twin of
`lm_m2l_s1b4`). The coin is keyed on the request and the seed, so each arm loads exactly the requests its 8-second twin
loaded.

**Why paired.** A coin session is one draw (T141b: a two-session pilot read as eight agreeing cells did not replicate).
Two arms that share the draw differ only in the spacing; their per-request differences carry no between-draw variance.

**Quantity.** Per pair, on the requests that are SSD hits in both arms: the mean over loaded hits of (TTFT at 15 s − TTFT at
8 s) minus the same mean over recomputed hits, with its interval from the two groups' variances of the per-request
differences. Per hit token it is the change in g.

**Verdict.**
* **CONFIRMS** "the gap left at 8 s was the drive still storing": in both pairs the paired contrast is wholly below zero.
* **REFUTES**: in both pairs it is not below zero — the long-hit gap at a light load is not the drive's unfinished store.
* **INCONCLUSIVE** otherwise.
* Reported, not judged: the 15-second cell's own g — a FLIP (wholly below zero: loading faster on Llama-2), a TIE (the
  interval includes zero) or still above — and LMCache's retrieve cost per token in both arms (the drive's floor is 86).

**Arithmetic behind the expectation.** With the drive idle a load should cost about what the short-hit cell paid, 145 µs
per token, against a recompute price of about 233 on these long prompts: if so the 15-second cell does not merely tie, it
flips. That is a prediction, not a claim.

**VALID**: all four arms valid as T144's light arms (coin validity, ≥ 15 SSD hits per coin side, the evictor evicted, device
share ≥ 0.8), and ≥ 30 paired SSD hits per coin side in a pair.

**Cost.** About 2.1 h and 1.1 TB of drive writes per arm. Chain: `scripts/gated_t145_launch.sh` behind T144 (it merges this
branch at T144's marker: the schedule file is a serving-path input). Reader: `tools/t145_analysis.py`.
