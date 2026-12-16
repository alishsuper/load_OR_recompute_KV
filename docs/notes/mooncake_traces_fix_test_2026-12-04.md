# T277 (the step 23 fix test), registered 12-04 before any arm: the full system with the beyond-GPU counts and kept declines

The user, 12-04: "yes" to the test proposed after step 23's deep dive, then "Fix + recompute" for its arms (one session: s, the fixed
arm, always recompute). Step 23 (T275, docs/notes/mooncake_traces_chat_and_agents_2026-11-30.md section 7) found the full system
fastest over the run on both Mooncake traces but only FOLLOWING always recompute (chat s - n -0.61 +- 0.34 s), and behind it in the
SSD-busy phases (chat SSD busy +3.37 s, both busy +2.45 s).

## 1. The case (no engine time; step 23's logs, ~/rlkv_ops/dive1204/findings.md)
- **The GPU's own prefix counted as a CPU part.** 73 decisions a chat session (73 / 73 / 30 / 29 in tc1 / tc2 / tt1 / tt2) chose the
  CPU cut while the hit's CPU chunks lay under vLLM's 512-token GPU prefix (e.g. tc1 request 226: gpu 512, hC 2, hS 2, rS 34 MB/s ->
  class cpu, cut 512, priced 2 ms). LMCache then loaded the SSD chunks beyond the prefix at 14-24 MB/s under the writer: ~1.9 s
  each, 137 / 135 / 61 / 59 s a session, the engine step held, ~13 requests waiting behind each. Requests behind no such read were
  level with n; putting the loaders and the held requests at n's values ties s with n in the busy phases (tc1 53.86 -> 50.74, n
  50.74). The fix exists (T194, RLKV_SCHED_CPU_BEYOND_GPU=1: the GPU-covered chunks come off the CPU count, then the disk count,
  before the cuts are priced) but is off by default, and no runner since T206 set it -- slide 56's s included (sched_beyond_gpu=0).
  A replay of the logged decisions with decide() (1,165 of 1,166 reproduced) flips 74 busy decisions a chat session to recompute.
- **A declined request loaded anyway.** tc1 / tc2 request 318 (21,691 tokens, hit 20,992): decided recompute, then "Retrieved 20480"
  in 39.9 / 37.6 s. Verified 12-04 in LMCache 0.5.4 (vllm_v1_adapter.py 1398-1431): on a repeat get_num_new_matched_tokens for the same
  request (a long prompt waiting for KV blocks) LMCache answers from lookup_client.lookup_cache and never calls lookup, so the rule's
  decline (min_retrieve_tokens raised for one call) is not applied; the hit loads in full. 1-2 a chat session; none in the tool-agent
  sessions and none in slide 56's six full-system runs (5k-token prompts). Fixed by T277: RLKV_SCHED_KEEP_DECLINE=1 (the outer wrap
  raises min_retrieve_tokens for a request the rule declined, for that call; a fresh lookup in it decides on the original value; the
  original is restored after the call either way; counted sched_decline_kept / sched_decline_relooked, RLKV-KEEP lines).
  tests/test_sched_rule_keep_decline.py reproduces the defect without the variable and its absence with it, on LMCache's adapter.

## 2. What runs
experiments/mooncake_traces_chat_and_agents/run_mooncake_traces.sh under RLKV_TRACE_FIX=1 (T275's runner and setting unchanged:
mcconv2000sp32t, 32k window, slide 56's load -- stoch_a_w16, ten co-tenant phases of 200 q s c b q c s q b q, the writer for the
whole busy phase, the 44-worker CPU job, CPU tier 4 GB a GPU, disk 200 GB a GPU on the Crucial, B = 4, TP 2, 2,000 requests an arm).
Arms in this order: **s** (slide 56's full system, exactly step 23's), **b** = s + RLKV_SCHED_CPU_BEYOND_GPU=1 +
RLKV_SCHED_KEEP_DECLINE=1 (nothing else), **n** always recompute. ONE session, **lm_tf1** (unused), forward. a and e are not run
(the user, 12-04): on this trace they were 11-12 s behind s in step 23 and cannot be the best policy; step 23's cells stand for them.
Launcher experiments/mooncake_traces_chat_and_agents/launch_mooncake_traces_fix.sh: logs/T277_GO (the user's word); waits while
step 21's launcher or step 28's heavy pilot runs, and until the pilot's result exists, then rests the drive 20 min; the chain gate.

## 3. The bars (tools/analyze_mooncake_traces_fix.py; TTFT per request joined by index; +- the 25-request block bootstrap SE)
Noise, measured: step 23's s between-session sd 0.20 s (chat); the paired block SE of s - n per session 0.43 s (tc1).
- **B1, the busy phases (SSD busy + both busy)**: b - s < 0 beyond two SE -> MET. It fails if b is not faster than s there by more
  than two SE.
- **B2, the calm phases (quiet + CPU busy)**: b - s not above two SE -> MET. It fails if b is slower than s there by more than two SE.
- **B3, the whole run against always recompute**: LEADS if b - n < 0 beyond two SE; FOLLOWS if within two SE; BEHIND otherwise.
- **The mechanism, checked before any bar is read (NOT READ if one fails)**: on b, sched_beyond_gpu > 0; no 'cpu' decision with no
  CPU part beyond the GPU and SSD chunks beyond it (class=cpu, hCb = 0, hSb > 0); no declined request loaded anyway; s carries
  neither fix banner. Described beside: the same counts on s (step 23: 76 under-prefix 'cpu' decisions over a chat run, 1
  declined-then-loaded), sched_decline_kept, s - n.
- **NOT READ** also: an arm failed one of T263's checks (banners, switches, the other jobs against the schedule), its writer stopped
  by itself inside a phase, the no-probe banner missing on s or b, the arms at different windows, or the drive throttled during an
  arm. A second session (lm_tf2, reverse) only on such a technical trigger, never on who won. RUNNING: an arm is missing.

## 4. Predictions (from the replay; not bars)
The replay moves 137-143 s of SSD reads a chat session out of the busy phases; with ~13 requests held behind each read that is the
busy-phase gap to n. Projected whole-run s - n about -1.5 s (from -0.6), so b - n about -1.5 s (LEADS if the SE stays ~0.4) and b - s
about -0.9 s over the run, all of it in the busy phases (about -2.5 to -3.5 s there). No queue feedback is modelled: fewer held engine
steps also shorten the queue, so the real gain could be larger; recomputing more (74 more recomputes a session, ~0.3-0.5 s of GPU each)
adds load, so it could be smaller. The calm phases should not move (the counts there change little: the GPU prefix rarely hides a
CPU part while the CPU tier is quiet and fast).

## 5. Limitations, stated now
- One session: the bars rest on the paired within-session SE; the between-session spread (0.20 s for s in step 23) is not in it.
- Run order is fixed (s, b, n): a slow drift across the ~7 h would bias b against s by its position. The drive's read rate is logged per arm (device_reads) and reported beside the result.
- b changes two things at once; the logs attribute them per request (the under-prefix 'cpu' decisions and the declined-then-loaded
  request), so the two effects are told apart in the description, not by separate arms.

## Amended 2026-12-16, before any arm is read: the drive, the SSD-busy job and the session's name
The tier drive is the Crucial T500 (since 12-16): its quiet read rate in this setting is 2,733 MB/s (one short quiet
run, arm lm_qt1vx_s16b4; `RLKV_T262_DEVQ_RS=2733`), and it counts as busy at a mean read of 5 ms, as before (0.15 ms quiet, 26.6 ms
beside the job). The job of the SSD-busy phases READS: 128 threads of random 1 MiB direct reads, `RLKV_COTENANT_SSD_JOB=reads`
(`docs/notes/ssd_busy_by_reads_2026-12-16.md`; the writer does not make this drive busy).
The session is **lm_tf2** (lm_tf1's only arm was ended early and is not read). Arms, order, bars and predictions stay; the predictions
came from a replay of runs on the earlier drive with the writer, so their sizes may differ. Step 23's slide is not compared with this one.
