# T266 (DY3, step 16c), registered 11-17 before any arm: one run whose load changes, the writer on for the WHOLE busy phase -- Llama-3.1-8B, three sessions

The user, 11-17 about 15:50, after the pilot's deep dive: "so the algorithm is correct and implementation is correct, just the experiment
setup is a little bit wrong, right?" -- "can you just make correct experiment? forget about slides 49 results, we will treat them
separately. just run an experiment that correct" -- "we don't need to limit ourselves because of incorrect results for slide 49. we
still have time ... just want correct experiment and implementation". T264 (two more sessions of the pilot's design) was stopped on its
hold before any arm and is superseded by this task. Built in ~/rlkv_wt/t266 (branch t266_dynamic_whole_phase).

## 1. The case (from T263's logs; no engine time)
T263 switched phases on COMPLETED REQUESTS and capped a writer start at 430 GB. The two rules together treat the arms unequally:
- **A slow arm's busy phase outlasts the writer.** Phase 6 (SSD busy, requests 1200-1399): always load + preload's writer reached its
  cap at request 1264 after 471 s -- 136 of its 200 "SSD busy" requests were served beside a quiet drive, and it entered phase 7
  (quiet) with the drive already quiet (its preloads there: 1,100-1,900 MB/s). The fast arms' writers were stopped at request 1400
  after 341-387 s (s, x, q, n), still writing.
- **A fast arm inherits the writer's tail.** In s's first ~11 requests of phase 7 its test reads measured 9-78 MB/s (below the
  break-even of 527): the drive was still flushing. s recomputed, correctly, and lost 0.86 s over that phase against h, whose drive
  had been quiet for 136 requests. q, also cut at 1400, read 150-470 MB/s there.
- The same in the both-busy phases: the cap was reached inside the phase by every arm (the flag read quiet on 42-47 % of s's decisions).
So T263's SSD-busy and both-busy columns understate what a busy SSD costs a slow policy, and its quiet columns after a busy phase
compare a settled drive (slow arms) with a flushing one (fast arms). The decision code did what it should on what it measured.

## 2. What runs
experiments/ttft_under_changing_load/run_changing_load_three_models.sh (T263's runner with the model as a phase) with ONE named change, T262-4: **COTENANT_MAX_GB=10000**
-- no cap is reached inside a phase, so for every arm the writer writes from a busy phase's first request to its last and is stopped
at the phase's end. Everything else is the pilot's: 2,000 requests an arm, ten phases of 200 (**q s c b q c s q b q**), seven arms
(s h x q e a n), the switches, tiers, workload hiloc4800T3L, B = 4, up to 16 clients, the Crucial, the writer's 100 GB footprint.
Sessions **lm_dw1 forward, lm_dw2 reverse, lm_dw3 forward** (unused). Launcher experiments/ttft_under_changing_load/launch_changing_load_llama31.sh (after T264's stop marker;
logs/T266_GO: the user's word; the chain gate; a hold or an alert stops it between sessions; it starts nothing after itself).
The same runner serves T262 (Qwen3-8B) and T265 (Mistral-7B), so the three models share this design.

## 3. The bars (tools/analyze_changing_load.py --model llama31; POOLED over the three sessions, +- the 25-request block standard error)
- **D1, the full system over the whole run**: FOLLOWS if s is not behind the best of n a h e q (by pooled mean) by more than two
  standard errors; BEHIND otherwise.
- **D2, decision 1 over the whole run**: HOLDS if x is not behind the better of n and a by more than two standard errors; LOSES otherwise.
- **NOT READ**: an arm failed one of T263's checks, OR ITS WRITER STOPPED BY ITSELF inside a phase (the new check).
- Described, no bar: per condition the pooled means and s against each baseline; the same pairs over the SETTLED requests alone
  (without the first 25 after each change: the writer's tail is the same seconds for every arm, but more requests of a fast arm);
  the sessions' own values and how many agree in sign; decision 1's loaded share and the preloads started per condition; the
  thermal-throttle seconds of the drive per arm.

## 3b. AMENDED 11-17 17:05, before session 1's first arm: one session first, two if they agree
The user: "let's run one session for llama first and if it's all good and no corrections needed, go for the next session" -- "let's keep
two sessions per model if they are fully agree ... Run the third session if the results might not be that what we expected".
- The launcher is held after session 1 (logs/T266_HOLD, set once it started). Session 1 is checked: every ARM VERDICT PASS, no arm NOT
  READ (the writer to the end of every busy phase), the drive's throttle seconds per arm, the numbers against section 4. Clean: session
  2 (dw2, reverse) is started; anything to correct: it is not, and the user is told.
- **TWO sessions a model, fixed before any data** (forward, reverse), whatever they show -- the user, 11-17 about 18:05, on the
  first wording (a third session "if the results might not be what we expected"): "does it make sense? How about other papers?" --
  it does not: more data only when the result is unfavourable is optional stopping. "I like this rule":
  **a third session (dw3) runs only on a TECHNICAL trigger, never on who won** -- an arm NOT READ; the drive's thermal-throttle
  seconds grew during an arm; another user's work stopped an arm; or the two sessions differ by more than their own noise on a
  registered pair (|d1 - d2| > 2 sqrt(se1^2 + se2^2) for s - the best baseline, or x - the better fixed policy). Then the three are
  pooled. The bars are read pooled over the sessions run. The same for T262 (Qwen3-8B) and T265 (Mistral-7B).
  tools/analyze_changing_load.py prints "TWO SESSIONS STAND" or the trigger.
- Cost with two sessions: about 27 h and ~46 TB a model.

## 4. Expected, written before the run
- With the writer on for the whole phase the always-load family (h, a, e) is served at about 0.14 requests/s in the busy phases
  (T263: 64 requests in 471 s), so their SSD-busy TTFT should be near 100 s, not 38 s; s, x, n near 21 s as in the pilot.
- D1 FOLLOWS about 80 %. The best baseline is expected to be q (decision 1 + the plain preload) or n; s ahead of it by more than
  two standard errors about 50 %. D2 HOLDS about 80 %.
- Quiet and CPU-busy phases: s against h within 0.3 s either way once both meet the same tail (in T263 s trailed by 0.5 s).
- The risk: the drive heats under 25-minute writes beside the slow arms (72 C under 8-minute writes on 11-17; T1 throttle 406 s in
  its life) -- a throttled drive slows the slow arms further. Reported per arm; not a bar.

## 5. Cost and limits
The slow arms take about 2.1 h (four busy phases of ~25 minutes), the others ~1.1 h: about 13 h a session with cool-downs, ~40 h for
three, both GPUs. Writes: ~5.4 TB beside each slow arm, ~1.3 TB beside the others, ~23 TB a session, ~70 TB in all on the Crucial
(180 % wear, 0 media errors, no critical warning; about 6 wear points; the fault watch stops the run on any drive fault).
Still by request index: an arm's busy phase lasts as long as that arm needs for 200 requests, so a slow arm is beside the writer
for more seconds (and more written GB) than a fast one -- each request of a busy phase meets a busy drive, which is the condition.
One model, one SSD. T263 (the capped writer) stays on slide 49 as the pilot and is not pooled with these sessions.
