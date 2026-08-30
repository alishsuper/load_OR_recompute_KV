# Monday 2026-08-31 — 15 minutes — v4 (Sun 14:45 refresh of the v3 cut deck): 5 slides, 4 figures

*Audience: the advisor's group (professors and students). Shape: idea + ask → problem → evidence the
decision pays → is it learnable, and what the learner taught us → plan and asks. Numbers are banked as
of **08-30 14:45 (v4 refresh)** — `NUMBERS.md` is the single source; `data/` holds the plotting inputs;
`START_HERE.md` says what is final and what still lands tonight (T25/T28 by ~22:00, T26 ~02:30, T27 ~07:00).*

**Why v3.** v2 was six slides budgeting 13.5 minutes of talking — 90 seconds of slack in a 15-minute
slot, with professors in the room. Three cuts (user's go, 08-29): the bandit was told twice (ladder row
4 and the whole of slide 5) and is now told once, on slide 4; the phase inset became a strip inside
slide 3 instead of a slide; and the ask moved onto slide 1 as well as the last slide, so an overrun
cannot swallow it. **12:15 spoken, ~2:45 for questions.**

**Say this out loud once, at the start of rehearsal: the footers on every figure are there to answer a
question, not to be read.** Reading them roughly doubles each slide.

## 1. The idea, and the ask (1:45) — figure 01
Multi-tier KV cache for RAG serving (GPU → DRAM → SSD) on vLLM's official offloading connector. A tier
hit is normally always fetched. **Our idea: decide per hit whether to fetch or recompute, from what the
system measures at that moment.** Why it matters: TTFT is mostly prefill; a hit saves prefill only if
fetching is faster than recomputing it *right now* — and "right now" is a device state the host cannot
see but can measure. The ask is on this slide in a box: **an A100 window in the week of 09-07**. Say it
here in one sentence; slide 5 comes back to it.

## 2. The problem, measured (2:15) — figure 02
Same code, workload and tier on three 7B-class models. **GQA pays for the tier: Qwen2.5-7B +1,434 ms
per request (t=48, seven conditions one sign), Llama-3-8B +1,496 ms (t=54). MHA (Llama-2-7B) is neutral
on the mean (−100, t=−1), pays the median (+486) and bills the tail (p99 3.5×).** Llama-3 shares
Llama-2's family and differs in KV heads (8 vs 32): the sign went with the geometry, not the family.
Mechanism in one sentence: an MHA request pulls ~10× the bytes and saturates the drive's service —
Llama-2 runs it at queue ~1,500 and 120–230 ms per I/O, Llama-3 at queue 35 and 7 ms.
*If asked why:* 02b. *If asked about the drive's own state:* B1.

## 3. A simple decision already works — and shows its limit (2:15) — figure 03
Three steps, each a same-session paired difference against the one above. No gate → **fixed 256 MB gate
+957 ± 96 ms (t=10), p99 34.9 → 18.5 s** → **adaptive cap (delivered rate × 0.5 s) +241 ± 68 ms (t=3.5),
p99 18.0, throughput +6.4%**. A measured threshold beats a constant; the constant already beats no gate.
Two honesty lines, said not read: on Qwen the same gate costs 85 ms (t=−5.2) — a saturation remedy, not
a universal one; open loop it loses at 0.35 req/s, is neutral at 0.375 (−71 ± 59, banked Sunday) and saves
~2 s at 0.40–0.44 — the crossing is pinned to 80–84% of the tier-on ceiling; the operating rule is a band.
**Then the strip at the bottom, which is the bridge:** the rule loses the fill phase (−270) and wins
steady state (+278 / +340). Its cap comes from the last 2 seconds, so it is stale exactly where the
state moves fastest. **And where the drive is slow (induced on demand, Sunday): the rule TIES the constant
(−217 ± 171, t=−1.3; p99 42 → 49) — its cap swings 64 MB–1.8 GB on a bursty rate and its fixed 0.5 s wait
budget cannot price recompute. The rule is only as adaptive as its least-measured term.** *That is the case
for measuring the remaining terms — and for learning only where measurement runs out.*
*If asked about arrival rates:* 03c. *If asked for the whole ladder including the learners:* B6.

## 4. Is it learnable, and what the learner taught us (4:30) — figure 04
**Left, the headroom.** Hindsight ceiling of the per-request decision: 1,944 ms over the best constant.
Scored on the same sequence (Sunday): **the constant captures 26–49% (three arms — the substrate moves it),
the adaptive rule 49–55%, a policy on pre-decision state with hindsight labels 59% out of fold** — the room
above the measured rule is ~5 points, ~100 ms. The two learners took 4–5%. Congestion features alone 51%, the hit's own features 18%, and inside the slow drive state 19%
— the substrate state has to be an input, not an assumption.

**Right, three steps.** (1) *What we tried:* a bandit on the fetch delay. It learned the delay
correctly — its weights collapsed onto bytes ÷ rate, the rule's own quantity — then priced the other
arm at a **nominal** 0.5 s, about half the true cost, deferred 52% of hits and **lost 887 ± 68 ms
(t=−13)**. A nominal estimate losing to a measurement is this project's own thesis, reproduced inside
our own controller. (2) *What we changed:* the reward, not the learner — both arms are now rewarded
with the request's own measured TTFT, one decision per request, with the rule's wait estimate as a
feature. **Sat night: it also lost — −853 ± 69 ms (t=−12.4), 89% of hits recomputed; fail condition met.** Why: a
request's TTFT is mostly shared-queue state, not the decision's cost; a mean-linear model of a bimodal payoff
calls fetching expensive everywhere; and once it stops fetching it starves its own fetch model. The reward that
is actually the decision's is its own measured cost on both arms — fetch = load delay, recompute = the prefill
time of the declined blocks (T26, proposed). (3) *What cannot lose:* the rule as the floor — the learner overrides only with a
confident margin, under a cap, and hands the decision back for a hold when its overrides realise worse
cost than its own estimate of the rule. Margin 0 = the rule, exactly. **Built and running tonight with the
decision's own measured cost as the reward (T26; lands ~02:30 — say "running" if it is not in).** And the
line the advisor asked for, stated as the plan: **a rule with zero constants** — the wait a fetch faces
(bytes ÷ measured rate) against the measured recompute cost of *this* hit — nothing derived by hand, valid
on any drive/GPU pair; learning sits on top of it for the last points (T30, decided this week).
Position, one sentence: MTDS decides by a nominal estimate; LMCache's paper asks for this decision and
makes none; KVP shows RL on eviction is information-limited. Ours is the same decision with measured
headroom, a measured reward and a floor.
*If asked for the bandit's diagnostics:* B5. *For the headroom or the controller at full size:* B7, B8.

## 5. Plan and asks (1:30) — text
Banked this weekend: the rule in the induced slow state (tie — the constant happens to be right there);
the stock-tier control (vLLM's own DRAM tier costs +30 ms vs no tiers: the effects are the SSD tier's and the
decision's, not our implementation's); the crossing pinned at 80–84%. Tonight: the rule on the GQA side
(Llama-3, Qwen — must do no harm where fetching is cheap) and the rule's direct headline vs always-fetch.
This week (next meeting Thursday noon): the zero-constant rule (T30) and the cap-sensitivity sweep (T29);
then store admission (write less), HotpotQA.
**Ask, again: an A100 window after Thursday (week of 09-07)** for the replication set — signs transfer; and the
slow-state mechanism is a host property (NVMe sharing the engine's data path), so a box with the drive
on its own root complex is the direct test — ~1.5 days exclusive GPU + local NVMe.
Risks in one line: the substrate state is measured, induced and guarded in three layers, not assumed away.

## Backup (not in the 15 minutes)
02b drive state per arm · 03b the phase inset at full size · 03c the open-loop sweep (now with 0.375) · B1 the
risk-1 mechanism · B2 methodology and the 13-check pairing gate · B3 the LMCache set · B5 the bandit
diagnostic · B6 the full ladder (now with the slow-state rows) · B7 the headroom standalone (T9 ranges) · B8
the controller diagram · B9 the slow-state pair (`data/slow_state_pair.csv`) · B10 the stock-tier control
(NUMBERS.md) · B4 the risk register (text, NUMBERS.md).
