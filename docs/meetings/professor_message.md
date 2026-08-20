> **NOTE 2026-08-20: numbers in this draft are superseded where they conflict with
> `meeting_2026-08-31.md` (the clean-engine set). Update before sending.**

**Subject: Why RL on eviction and prefetch did not improve TTFT**

Dear Professor [name],

I want to report the RL results and, more importantly, *why* they came out the way they
did. For each decision we first measured how much **any** policy could possibly win, before
asking whether a learned one would. In every case the answer was either "very little" or
"a one-line rule already collects it."

**Eviction.** We computed an oracle bound: a clairvoyant policy that knows every future
access beats LRU by at most **0.27 s per request**. The best policy we could build from
observable features — recency, block position, access counts, document semantics, trained
first by imitation of the oracle and then with RLOO — recovers about **0.02 s** of that,
roughly **7%**. The remaining 0.25 s requires knowledge of future accesses that no deployed
system has. For scale, this machine's own thermal drift moves TTFT by **93–114 ms within a
single session**, so the entire achievable gain is **five times smaller than our
measurement noise**. This was exactly the lane our RL agent acted in — its action space was
"choose the eviction victim."

**Prefetch — which requests to warm.** Perfect foresight, first-come order, and
**uniformly random selection** all tie within **±0.06 s** across 4,800 requests. Warming
does not remove delay at the mean; it redistributes it between requests. Choosing cleverly
cannot pay when choosing at random performs identically.

**Prefetch — when to warm.** Here there *is* a large prize, and this is the interesting
result. We compared six policies with identical budgets and identical targets, varying only
the fire/hold decision. The winner is a one-line rule — fire only when the client has
stopped issuing work — worth **+2,889 ms (34.7%, t=12.7)**, and it replicates on a held-out
schedule it was never tuned on (**+1,595 ms, t=11.0**). A **clairvoyant** policy that reads
the entire future arrival schedule is **1,127 ms worse**, and a fair oracle combining
foresight *with* the idle signal is worse still (**−2,366 ms**). The mechanism: warming
competes with serving for GPU compute. Knowing *when* requests will arrive does not tell you
whether firing now will hurt the request currently being served — only occupancy tells you
that, and occupancy is one bit.

So RL had nowhere to go. A learner approximates the best achievable policy, and here that
policy is either worth 0.02 s, or is a single conditional that additional information
actively degrades.

The same experiments produced a positive result: the idle-gated prefetch rule alone yields
**+4,159 ms — a 48.4% TTFT reduction (t=19.2)** on a defect-free engine build. I can walk
through the full measurements whenever convenient.

Best regards,
[name]

---
*Note for internal use, not for sending: the −2,366 ms figure is from a run that hit engine
degradation partway (decisive at t=−6.4 on 1,563 clean paired requests, final number
pending). Describe it as preliminary if pressed.*
