# T271 (RQ, step 12 on Qwen3), registered 11-22 before any arm: the rate sweep on Qwen3-8B -- two sessions a rate, five policies. BUILT, HELD for the user's word

The user, 11-22 evening, after slide 54 (T270, Llama-3.1-8B, one session a rate, three arms): "for step 12, you wanna run it for qwen
and mistral?" -> "why llama? we run it for slide 54" -> "why two sessions for qwen?" -> "ok, build qwen with two sessions". Built
while nothing ran (the chain ended 15:49). Starts only on the user's word (logs/T271_GO).

## 1. The case, from the logs (no engine time)
- Slide 54 is the rate view on one model. Qwen3-8B differs where it matters for a rate sweep: it recomputes ~10 % slower per token
  (267 against 243 us, T245) and stores 13 % more KV a token (144 against 128 KiB), so its capacity point sits at a lower rate.
- **Qwen3's sustained rates in the same writer setting** (T244: closed loop up to 16, the writer 430 GB a start; three sessions,
  1,000 requests / the run's span): always recompute **0.550** requests/s (0.551 / 0.549 / 0.549), always load **0.493**, decision 1
  **0.631**, the full system **0.646**. The same computation on Llama's T241 session lm_i5 gives 0.592 / 0.541 / 0.704 / 0.724 --
  T248's registered 0.59 / 0.54 / 0.70 / 0.72 exactly, so the method is T248's. Qwen3 / Llama: 0.92, 0.88, 0.92, 0.90.
- **T248's rule for the rates**: one light for all; one near always load's limit; one past always recompute's and under decision 1's.
  Applied to Qwen3 (with the lock at 1,800 MHz, ~4 % below the boost the T244 runs had: always load ~0.47, always recompute ~0.53,
  decision 1 ~0.61): **0.32 / 0.45 / 0.59 requests/s** = 0.91 x Llama's 0.35 / 0.50 / 0.65. Llama's own rates would put Qwen3's
  always load past its limit at the middle rate and every policy past decision 1's at the top.
- **R** (the deadline unit) = Qwen3's unloaded first-token time: 6,770 tokens x 267 us = **1.81 s** (Llama's 1.65 s by the same rule).

## 2. What runs
scripts/t271_rate_sweep_qwen3.sh -- T270's runner with named changes only: Qwen3-8B (T262's phase line, workload hiloc4800, letter w,
DEVQ 1,376 MB/s); FIVE arms measured in the session: **n** always recompute, **a** always load (LMCache as shipped), **h** always load +
preload (CachedAttention-style, T262's h), **x** decision 1, **s** the full system (x and s with every current switch, h with the fast
split only); the open loop, writer and checks of T270 unchanged. **Sessions** (two a rate, opposite orders, interleaved so that the
first three are a complete first look): **qr1 0.32 fwd, qr2 0.45 rev, qr3 0.59 fwd, qr4 0.32 rev, qr5 0.45 fwd, qr6 0.59 rev** -- 30
arms. Launcher scripts/gated_t271_launch.sh: held on logs/T271_GO; the GPU clock lock checked under load (tools/clock_lock_check.py)
before the gate and before every session; the chain gate (full suite); nothing after itself.
**The GPU clocks are LOCKED at 1,800 MHz** (the user, 11-22: `sudo nvidia-smi -lgc 1800,1800`; verified CLOCK LOCK OK on both GPUs).
Every comparison inside T271 is on the lock; it is compared with no unlocked run number for number.

## 3. The bars (tools/t271_analysis.py; TTFT per answered request joined by index, pooled over the rate's two sessions, +- the block-bootstrap standard error over both sessions' 25-request blocks)
- **Q1, at every rate**: the full system FOLLOWS if s - (the best of n a h x by the pooled mean) is not more than two standard errors
  above zero; BEHIND at that rate otherwise.
- **Q2, at every rate**: decision 1 HOLDS if x - (the better of a and n) is not more than two standard errors above zero; BEHIND otherwise.
- **NOT READ**: an arm failed a check (the writer's two starts to 430 GB +- 2 %; the banners of its kind; the switches registered for
  it -- fast split / quiet pricing / quiet pay / no probe: n a none, h fast only, x all but the pay, s all; at least 950 of 1,000
  answered at 0.32 and 0.45; the GPU clock above 1,815 MHz under load during the arm, i.e. the lock was off).
- **Two sessions a rate** (the 11-17 rule): a third session only on a TECHNICAL trigger -- an arm NOT READ, the drive throttled during
  an arm, or the rate's two sessions differ by more than their own noise on s - the best other policy or x - the better of a and n
  (|d1 - d2| > 2 sqrt(se1^2 + se2^2)). Never on who won. A trigger is reported to the user; the third session is theirs to start.
- Described: attainment within 2x / 4x / 6x of R = 1.81 s over every offered request, mean, median, p95, p99; s against each policy.

## 4. Expected, written before the run
- Q1 FOLLOWS at every rate, about 80 % each: on Llama (slide 54) the full system led at every rate; at the light rate it is level with
  decision 1 (little waiting for a preload to hide behind), so "the best other" there is x and the bar is a tie.
- Q2 HOLDS at every rate, about 75 % each: at the middle rate Llama's decision 1 was only level with always recompute (-0.86 +- 0.86).
- At 0.59 always recompute is past its capacity: its queue grows all run (Llama at 0.65: 76.6 s); always load and h are slowest beside
  the writer (Llama's always load 55.7 / 116.4 / 200.1 s on 11-14).
- Absolute times a few per cent above an unlocked run (the lock is ~2-4 % below the old boost).

## 5. Cost
30 arms: about 33 h of engine time plus the gate (~45 min); the first three sessions (a complete first look) about 16 h. The drive:
~1.26 TB written a rate-sweep arm (T270: 11.4 TB for 9 arms; 1 % of rated life ~ 11.1 TB), so ~38-42 TB, ~3.5-4 % (196 % -> ~200 %).
Its health is the stop sign, not the figure (the user, 09-20: run until the drive says stop): available spare 99 %, 0 media errors.

## 6. Amendment 11-23: stopped at the first look (the user's word)
The user, 11-23 ~08:50: "we can stop at the first look cause my professor hasn't approved this experiment yet" -- "let's have one
session for each model". logs/T271_HOLD was set once qr3 started (13:09); the launcher stopped after qr3 (=== T271 FINISHED, 17:49).
qr4-qr6 did not run, so the registered Q1 and Q2 (pooled over two sessions a rate) and the two-session rule are NOT READ. What stands is
a described first look, one session a rate, as slide 54: results/notes/t271_result_2026-11-23.md. The second session of each rate runs
only on the user's word; the bars above apply unchanged if it does.
