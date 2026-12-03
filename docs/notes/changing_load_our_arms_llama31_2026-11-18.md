# T269 (DF, step 16d), registered 11-18 before T267's result and before any arm: the dynamic run with the fix, the decision-1 arms again -- Llama-3.1-8B

The user, 11-18 about 10:15, on what to start while asleep when T267 ends (Thursday about 04:30): "yes, proceed that way" --
(a) T267 reads G1 HELPS and G2 NO COST with every check passed: start this task; (b) no gain or any cost: drop the fix and start T262
(Qwen3-8B) on the current code, two sessions; (c) anything off (a failed check, an alert, a result not explained): start nothing and
report. Built in ~/rlkv_wt/t267 with T267 (branch t267_no_probe_busy), before either had an arm.

## 1. The case
T267's (docs/notes/no_probe_busy_drive_2026-11-18.md, section 1): with the SSD busy, T266's decision-1 arms pay for probes that the drive
flag makes redundant. If T267 shows the fix removes that cost at no cost elsewhere, T266's s, x and q no longer stand for the system
we would present; h, a, e and n send no probe and their code is untouched by the fix.

## 2. What runs
experiments/ttft_under_changing_load/run_changing_load_our_arms_llama31.sh -- T266's runner, schedule (**q s c b q c s q b q**), writer (on for the whole busy phase),
2,000 requests an arm -- with FOUR arms: **s** decision 1 + decision 2's rate variant, **x** decision 1, **q** decision 1 + the plain
preload, each with RLKV_SCHED_DEVQ_NOPROBE=1, and **n** always recompute (the control, and the bridge to T266). Two sessions, fixed
before any data: **lm_dx1 forward** (s x q n), **lm_dx2 reverse**. A third only on T266's technical triggers (an arm NOT READ, the
drive throttled, another user's work, the sessions differing by more than their noise on a registered pair).
Launcher experiments/ttft_under_changing_load/launch_changing_load_our_arms_llama31.sh (logs/T269_GO, set only in case (a); the chain gate; nothing after itself).

## 3. The bars (tools/analyze_changing_load_our_arms_llama31.py; POOLED over the two sessions, +- the 25-request block standard error)
- **F1, the full system over the whole run**: FOLLOWS if s is not behind the better of n and q by more than two standard errors; BEHIND.
- **F2, decision 1 over the whole run**: HOLDS if x is not behind n by more than two standard errors; LOSES.
- **F3, where the SSD is busy** (800 requests a session): LEVEL if s is not behind n by more than two standard errors; STILL BEHIND.
- **NOT READ**: an arm failed a check (T263's banners and schedule, the writer stopped by itself, the fix's banner missing on s x q or
  present on n, a probe sent while the flag read busy).
- **The bridge to T266.** h, a and e are not run again. They are placed beside these arms only if n here and n in T266 (lm_dw1, lm_dw2)
  agree: the difference of the session means within twice T266's own session-to-session spread of n plus 0.5 s. T266's session 1 and
  the first arm of session 2 gave n 24.26 and 24.19 s. If the bridge is NOT SOUND the seven-policy table is not joined, the user is
  told, and a full re-run (all seven arms) is the remedy.
- Described: every pair per condition; s, x, q here against T266's; the probes sent and withheld; decisions priced at the held rate.

## 4. Expected, written before T267's result
- F1 FOLLOWS about 85 % (T266 session 1 already read FOLLOWS without the fix: s - q -1.24 +- 0.53). F2 HOLDS about 85 %.
- F3 LEVEL about 55 %: the probes explain about four fifths of the both-busy gap, so about +0.7 s may remain there.
- Whole run: s about 20.3 s (21.03 in T266 session 1), x about 21.6, q about 21.9.

## 5. Cost and limits
Four arms of about 1.45 h with cool-downs: about 6 h a session, 13 h with the gate; about 5 TB of writes a session on the Crucial
(182 % wear, 0 media errors). The baselines beside these arms come from other sessions (T266) -- the bridge is the check, n the control.
One model: T262 (Qwen3-8B) and T265 (Mistral-7B) would run all seven arms with the fix on s, x, q; that change is registered when
they are started.
