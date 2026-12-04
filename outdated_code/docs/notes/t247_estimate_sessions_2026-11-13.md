# T247 (ES), registered 11-13 before any of its arms: the estimate in the heavy-writer setting, two more sessions a model

The user, 11-13: "will you run estimate three times too as other ones? can we just run all the sessions so we don't need to re-run
something again, consider this as a final run" and "ok, go, start mistral now and chain the other two".

## 1. Why (from T245's logs; results/notes/t245_result_2026-11-13.md)
- T245 read ONE session a model and TIED as registered: x - e -6.29 +- 3.27 s (Llama-3.1-8B, 1.9 standard errors) and
  -6.07 +- 3.91 s (Qwen3-8B, 1.6). E2 held (x - n -2.39 / -2.35 against -2.91 / -2.88).
- The estimate loaded every hit in every phase; its loss is a few stalled stretches under the writer (p95 91 / 113 s, median below
  decision 1's). One session's 25-request block error is therefore 3.3-3.9 s.
- The same was true of always-load: -5.9 to -7.0 s a session with +- 3.3 to 4.0; pooled over three sessions -6.02 +- 1.92 and
  -6.52 +- 2.30 (3.1 and 2.8 standard errors). T245's one-session bar was too strict; that was my miss at its registration.
- Every other row of the results table has three sessions a model; the estimate has one.

## 2. What runs
- T245's runner, arms (n, e, x), workloads, load, writer (430 GB a start, not paced) and constants, unchanged
  (Llama-3.1-8B p 243 us / R_S 2,198 MB/s; Qwen3-8B 267 / 1,376). No serving-path change.
- Four unused sessions: Llama-3.1-8B c4 (reverse), e4 (forward); Qwen3-8B d4 (reverse), e5 (forward). With T245's c3 / d3 (forward)
  each model has two forward sessions and one reverse.
- Last in the chain, after T242 (the user, 11-13: "maybe swap with estimate sessions, i really feel they are not that important,
  just to make slides table fair"). About 2.3 h a session, about 10 h with the gate. About 2.6 TB of writes a session.

## 3. The bars (set from the measured noise above, before the new sessions run)
Per model, pooled over the three sessions, each one weight, se = sqrt(sum se^2) / 3:
- **E1** pooled x - e more than two standard errors below zero AND below zero in every session.
  Expected from always-load's noise: a pooled error of about 1.9-2.3 s, so a -6 s difference is about 2.6-3.2 standard errors.
- **E2** each session's x - n within 1.0 s of the earlier sessions (-2.91 / -2.88): the session is the setting.
Outcomes: BEATS THE ESTIMATE / TIES THE ESTIMATE / BEHIND THE ESTIMATE / NOT THE SETTING / RUNNING (tools/t247_analysis.py).

## 4. What is not blind
T245's session of each model was read before this registration. The bar's form (three sessions pooled, two standard errors, every
session's sign) is the one T241 / T244 used for always-load; nothing about it was fitted to T245's numbers.

## 5. What each outcome changes
- BEATS on both: the results table's sentence "decision 1 beats three baselines" stands on three sessions for every baseline.
- TIES on a model: the estimate row stays with "ahead by about 6 s, within the noise" for that model.
- BEHIND: reported as it is; the estimate would be the better policy in that setting.
