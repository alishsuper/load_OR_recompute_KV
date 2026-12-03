# T262 (step 15a, Qwen3-8B) and T265 (step 15b, Mistral-7B): one run whose load changes, a model at a time. BUILT, NOT QUEUED

Registered 11-17, before any of their arms. The user, 11-16: "I think we can still build step 15 but don't queue it yet". The user,
11-17: "how about we first run it for one model? ... if professors satisfy, we can proceed with another models and another SSD" --
"we still will do the test on crucial for step 15 but later we might re-run all the three models on another SSD. i really wanna confirm
new SSD experiments with professors first" -- "do the rebase and per-model check now, and i think we should separate step 15 per
model. planning such a long run might be not that good". Built in ~/rlkv_wt/t262b (branch t262_dynamic_per_model, on main of 11-17;
the 11-16 draft is branch run_changing_load_three_models). No engine, no GPU, nothing written to /mnt/tier while it was built.

## 1. What it is
The pilot's design (docs/notes/changing_load_pilot_2026-11-16.md), unchanged, on the two other models of the three-model table:
- 2,000 requests an arm; the other jobs on ten phases of 200 completions, **q s c b q c s q b q** (quiet, the SSD busy, the CPU busy, both);
- seven arms: s decision 1 + decision 2's rate variant, h always load + preload (CachedAttention-style), x decision 1, q decision 1 +
  the plain preload, e the offline estimate, a always load, n always recompute -- every fix of T260 / T261 as in the pilot;
- THREE SESSIONS A MODEL (forward, reverse, forward), each model its own task and launcher:
  - **T262, Qwen3-8B**: lm_dn4, lm_dn5, lm_dn6 (T244's phase line, workload hiloc4800) -- experiments/ttft_under_changing_load/launch_changing_load_qwen3.sh, after T264;
  - **T265, Mistral-7B-v0.3**: lm_dn7, lm_dn8, lm_dn9 (T246's phase line, the HF tokenizer, workload hiloc4800MiL) --
    experiments/ttft_under_changing_load/launch_changing_load_mistral.sh, after T262;
  - Llama-3.1-8B is T266 (lm_dw1, lm_dw2, lm_dw3).
- AMENDED 11-17 16:00, before any arm (T262-4): the writer writes for the WHOLE busy phase (COTENANT_MAX_GB=10000, never reached);
  the reader refuses an arm whose writer stopped by itself. Why: docs/notes/changing_load_llama31_2026-11-17.md, section 1.
- Runner experiments/ttft_under_changing_load/run_changing_load_three_models.sh (T263's with the model as a phase). Each launcher is held on its own GO file
  (logs/T262_GO, logs/T265_GO: the user's word), does not start a session after a hold or an alert, and starts nothing after itself.
- ON THE CRUCIAL. A re-run on another SSD only after the professors confirm it (the user).

## 2. The bars (a model at a time, POOLED over its three sessions; tools/analyze_changing_load.py --model qwen3 | mistral)
- **D1** the full system over the whole run: FOLLOWS if s is not behind the best of n a h e q by more than two standard errors; BEHIND.
- **D2** decision 1 over the whole run: HOLDS if x is not behind the better of n and a by more than two standard errors; LOSES.
- NOT READ: an arm of a session failed one of the pilot's checks. Described: per condition, s against each baseline, the sessions' values.

## 3. The per-model check (11-17, from the banked logs; no engine time)
The quiet part (the first 250 requests) of every banked decision-1 arm in the heavy-writer setting, medians of the decision lines:

| model | sessions read | p, us a token | R_S quiet, MB/s | the constants in the runner | break-even b / p |
|---|---|---|---|---|---|
| Llama-3.1-8B | i5, c3, d1 | 243, 243, 246 | 2,198, 1,484, 2,198 | 243 / 2,198 | 128 KB / 243 us = 527 MB/s |
| Qwen3-8B | a3, b3, d3, e3 | 267, 267, 264, 266 | 1,376, 1,306, 2,108, 2,047 | 267 / 1,376 | 144 KB / 267 us = 539 MB/s |
| Mistral-7B | n3, f3, k3, m3 | 267, 262, 260, 263 | 2,182, 2,146, 2,197, 2,170 | 267 / 2,182 | 128 KB / 267 us = 479 MB/s |

- **A defect found and fixed.** The 11-16 draft carried Qwen3 at 286 us / 291 MB/s (T229's earlier fit) and Mistral at 243 / 2,198.
  The constants each model's offline-estimate arm RAN with are 267 / 1,376 (T245 d3) and 267 / 2,182 (T246 f3 k3 m3; read from the
  arms' banners). At 291 MB/s -- below Qwen3's break-even of 539 -- the offline estimate recomputes every hit, and the quiet-drive
  pricing of T260 B / T261 (the same R_S) would have priced a QUIET drive as not worth loading from: decision 1 and decision 2 would
  have lost the quiet and CPU-busy phases on Qwen3 by construction. Corrected in the runner; pinned in the test.
- Every model's quiet rate is at least 2.4 times its break-even in every session read, so the model predicts the pilot's pattern on
  each: load and preload in q and c, recompute in s and b.
- Workloads: 4,800 requests each (2,000 used), mean input 6,762-6,771 tokens, the same reuse ratio (0.78); context 8,192.
- Memory: a 3,328-token prefix is 240 MB a GPU on Qwen3 (218 MB on the others); 2 GB a rank stays pinned for preloads, as T255.
- The drive flag (5 ms a read) is a property of the drive, not of the model.
- NOT checked (needs the engine): each model once under the changing schedule. The runner's verify-by-effect gate stops an arm at
  minute five if the driver or the switches are off; the first arm of each model's first session is that check.

## 4. Open
- The drive flag's margin (T261: two single seconds at 6 ms on the quiet Crucial): a two-window rule, if T263 / T264 show it matters.
- The test-read fix (T252, folded into the final run by the user): left out here, as in the pilot.
- Seven arms, or five (without e, then without q): the cost below is for seven.

## 5. Cost
Three sessions a model of about 10.7 h (the pilot's measured time on Llama-3.1-8B; the other models were not run on this schedule):
about 33 h a model, 65 h for both. About 15 TB of writes a session (the pilot: 2.1 TB an arm), ~45 TB a model on the Crucial
(180 % wear, 0 media errors, no critical warning, about 11 TB a wear point: ~4 points a model).

## 6. AMENDED 11-19, before any T262 / T265 arm (the user: "okay, let's go this order" -- T262, then T265, then T270)
- **T262-5: T267's fix on the three decision-1 arms x q s** (RLKV_SCHED_DEVQ_NOPROBE=1: no probe while the drive flag reads busy, the
  busy spell's rate held), as T269 ran it on Llama-3.1-8B (F1 FOLLOWS, F2 HOLDS, F3 LEVEL; results/notes/changing_load_our_arms_llama31_result_2026-11-19.md).
  The preflight proves its banner on x q s and its absence on n a h e; the reader marks an arm NOT READ otherwise.
- **Two sessions a model** (dn4 forward, dn5 reverse; dn7 forward, dn8 reverse), the rule of T266: a third only on a technical
  trigger, started by hand after the user is told.
- The chain: experiments/ttft_under_changing_load/launch_changing_load_qwen3.sh (logs/T262_GO), then experiments/ttft_under_changing_load/launch_changing_load_mistral.sh after T262's marker, then T270's launcher
  after T265's. Each runs the chain gate and starts nothing after itself.
- The bars are unchanged (D1, D2 and the described pairs). Llama-3.1-8B's row is T269 + T266's baselines.
