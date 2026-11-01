# T69 — A100 request (DRAFT for the user to send)

Written 2026-09-10. Not sent: sending is the user's to do.

Registered bar (T69): the request names a concrete window, the hardware we need, and the ONE arm we
would run, so the loan is not spent deciding what to do with it.

---

Subject: Request to borrow the A100 server — one replication arm, ~6 hours

Hi [advisor],

I'd like to take you up on the offer of the A100 server, for a single replication run.

**What I want to check.** Everything we have is measured on one consumer box — a TRX40 with
consumer GPUs and a consumer NVMe. The reviewers' first question will be whether the effect is an
artefact of that hardware. One arm on datacentre hardware answers it.

**The one arm: T30's fetch-or-recompute pair, on Llama-2-7B.** That's our headline result — the
zero-constant rule beats always-fetch by +2,818 ± 96 ms (t = 29.2, n = 4,800, same session). It's the
number the paper leads with, so it's the one worth replicating. I am *not* asking to port the whole
queue; the other work stays here.

**What the arm needs:**
- 2 GPUs for tensor-parallel 2 (A100 40GB or 80GB — either is fine, we use ~17 GB of KV cache)
- **A local NVMe SSD we can write to, ~500 GB free.** This matters more than the GPUs: the experiment
  is about the *storage tier*, so a machine with fast GPUs and no local SSD cannot run it. Network or
  shared storage would change what is being measured.
- vLLM 0.27.1 + our tier code (a pip install and one repo checkout; no kernel modules, no root)
- ~6 hours of wall clock: two arms of 4,800 requests plus a 20-minute cool-down between them

**Window.** Any 6-hour block; overnight is ideal since the arms run unattended. I can be ready within
a day of you saying yes. If it helps, I can run it any time between [date] and [date].

**What I'll report back.** The same pair, the same registered pass/fail bar, and whether the sign and
order of magnitude hold. If they don't, that is also a result and I'd rather know before the paper
goes out than after.

Thanks,
Alisher

---

## Why this arm and not another (rationale, not part of the message)
- It is the rank-1 contribution (C10). Replicating anything else leaves the headline unreplicated.
- It is a PAIR, so it carries its own control and needs no cross-machine comparison to be meaningful:
  we compare rule-vs-always-fetch *within* the A100 session, then compare that delta to ours.
- It is 6 hours, not 24. A bigger ask is likelier to be refused or trimmed.
- Risk 5 (single machine, consumer GPUs) is the largest open external-validity risk on the board, and
  nothing else we can do on our own hardware touches it.

## The trap to avoid
Do not let the loan turn into "run whatever fits". A borrowed machine with no pre-registered arm
becomes exploratory, and an exploratory number on different hardware is not comparable to a
pre-registered one on ours. The arm, the bar and the analysis are fixed before the machine is touched.
