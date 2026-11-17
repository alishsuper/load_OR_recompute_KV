# T264 (DY2), registered 11-17 before its first arm: one run whose load changes -- two more sessions on Llama-3.1-8B

The user, 11-17 about 12:10, with five of the pilot's seven arms banked: "how about we first run it for one model? just run more two
sessions of step 16? and will present this result first and if professors satisfy, we can proceed with another models and another SSD.
so keep step 15 as built but just create one subtask and queue it after step 16" -- and: "we still will do the test on crucial for
step 15 but later we might re-run all the three models on another SSD. i really wanna confirm new SSD experiments with professors first".
Built in ~/rlkv_wt/t264 (branch t264_dynamic_two_more). A subtask of T263 (step 16b). T262 (step 15) stays built and not queued.

## 1. The case (from the pilot's banked arms; no extra engine time)
- T263's first five arms, one session (lm_d1), all checks passed: over the whole run s 19.87 s, q 20.70, x 20.99, h 24.65, e 26.73;
  s - h -4.79 +- 2.02, s - q -0.83 +- 0.46, s - x -1.12 +- 0.16. Decision 1 loaded 99-100 % of hits with the SSD quiet (the CPU busy or
  not) and 24-29 % beside the writer. a and n were not banked when this was written.
- One session cannot carry a result (the SSD-busy differences are +- 8 s; a session is one draw of the writer's timing). Three sessions
  give the pooled error the main tables use, and a session in reverse order separates the policy from the drive's drift within a session.

## 2. What runs
T263's runner UNCHANGED (scripts/t263_dynamic_llama31.sh: 2,000 requests an arm, ten phases of 200 **q s c b q c s q b q**, the seven
arms s h x q e a n, the same switches, tiers, workload hiloc4800T3L, B = 4, up to 16 clients, the Crucial). Two sessions:
**lm_dy2 reverse** (n a e q x h s) and **lm_dy3 forward**; with the pilot's lm_d1 (forward) that is forward, reverse, forward.
Launcher scripts/gated_t264_launch.sh: after a NEW T263 marker, a quiet box, logs/T264_HOLD unless logs/T264_GO, the chain gate once,
then the two sessions; a hold (its own or the runner's logs/T263_HOLD: another user's work) or an alert stops it between sessions. It
starts nothing after itself.

## 3. The bars (tools/t264_analysis.py's docstring is the registration the reader prints)
POOLED over the three sessions: TTFT per request joined by id within a session, +- the 25-request block standard error over all the
sessions' blocks. The pilot's two bars, unchanged:
- **D1, the full system over the whole run**: FOLLOWS if s is not behind the best of n a h e q (by pooled mean) by more than two standard
  errors; BEHIND otherwise.
- **D2, decision 1 over the whole run**: HOLDS if x is not behind the better of n and a by more than two standard errors; LOSES otherwise.
- **NOT READ**: an arm of any session failed one of T263's checks. RUNNING: a session or an arm is missing.
- Described, no bar: whether s is AHEAD of the best baseline by more than two standard errors; both comparisons over the TWO NEW sessions
  alone (the pilot's first arms were seen before this registration, so the new sessions are the unseen part); per condition the pooled
  means and s against each baseline; each session's values and how many of three agree in sign.

## 4. Expected, written before the run
- D1 FOLLOWS about 75 % (the pilot: s ahead of four of the six others, by 0.8 to 6.9 s; n is not banked and is the open risk -- it is
  untouched by a busy SSD and slow when quiet). s AHEAD of the best baseline by two standard errors: about 40 %; q is within 1 s of it.
- D2 HOLDS about 75 %.
- The 0.5 s by which s trails h in the quiet and CPU-busy phases should repeat (it was 2 standard errors in the pilot).

## 5. Cost and limits
About 22 h with the gate (two sessions of about 10.7 h), both GPUs; about 17 TB of the writer's writes a session, ~34 TB on the Crucial
(180 % wear, 0 media errors, no critical warning; the fault watch stops the run on any). 44 of 48 CPUs loaded in four phases an arm on
the shared box (the runner's 60 s look before every arm). One model, one SSD. T263's limits hold: a request's phase is by index while
the driver switches on completions; a slower arm meets more writes within a phase.
