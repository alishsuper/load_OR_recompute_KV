# T275 (step 23), registered 11-30 before any arm: Kimi's Mooncake traces (multi-turn chat and tool-agent) on Llama-3.1-8B

The 11-30 meeting asked what service the work assumes ("agentic, single-user or multi-user?", 03:26) and for concrete assumptions
(09:39). Our runs so far are multi-user RAG. The user, 11-30: run step 23 (ranked #1); spread order; "the same load as slide 56";
four policies; two sessions; "if 32k really helps experiment, do it". No serving-path change: the system is slide 56's.

## 1. The case (no engine time; the traces and the workloads' manifests)
The Mooncake FAST'25 traces (kvcache-ai/Mooncake, Apache-2.0; data/traces/mooncake) give, per request of Kimi's service, the prompt
length and the prefix-block hashes (512 tokens a block): the real reuse structure, not one we designed. Whole traces (59 min each):
conversation 12,031 requests, input p50 6,909 / p90 27,367 tokens, 46 % above 8k, 37 % of tokens cached, 38 % of requests reuse their
own history beyond the shared hot prefixes; tool-agent 23,608 requests, p50 6,346 / p90 16,804, 22 % above 8k, 57 % cached, 20 %
reuse beyond hot prefixes. An 8k window keeps 54 % / 78 % of them (the long conversations' later turns are the ones dropped -- where
the reused history is largest); 16k keeps 77 % / 89 %; **32k keeps 93 % / 97 %**, at a mean prompt of 8.6k / 7.0k tokens (slide 56:
6.8k). So 32k helps the experiment; it is used if the pilot (section 4) shows the engine and LMCache's store path cope.

The workloads (tools/trace_workload.py, 2,000 requests from trace row 1,000, our corpus's text in the trace's block structure, the
Llama-3 tokenizer -- verified 11-30 to encode text identically to Llama-3.1-8B's; only special-token ids >= 128,000 differ):

| workload | window | mean / max prompt | left out (over the window) | requests reusing their own history | hot-prefix-only hits | tokens reused |
|---|---|---|---|---|---|---|
| mcconv2000sp32t | 32k | 9,210 / 31,974 | 188 | 562 | 1,437 | 29 % |
| mctool2000sp32t | 32k | 6,993 / 31,974 | 94 | 179 | 1,817 (18 hot blocks) | 54 % |
| mcconv2000sp16t | 16k | 5,777 / 15,980 | 728 | 511 | 1,488 | 30 % |
| mctool2000sp16t | 16k | 5,707 / 15,980 | 280 | 155 | 1,841 (18 hot blocks) | 65 % |

SPREAD order (the user, 11-30: in the trace's own order ~9 in 10 reused histories are still on the GPU, because the trace is one
slice of Kimi's fleet without the other users): sessions are interleaved so that at least 131,072 tokens and 65,536 NEW tokens pass
between a request and its session source (min 132,237 / 251,031 observed): the history has left the GPU (65,536 tokens of KV) and
the CPU tier (65,536 tokens) and must come from the SSD or be recomputed. Hot prefixes (blocks held by >= 20 requests: the system
prompt, the tool descriptions) are exempt: in production they are re-requested constantly.

What this predicts. Conversation: 562 of 2,000 requests (28 %) carry an SSD-side history (p90 hit 8,192 tokens) -- the decision is
real for them, as on slide 56 but for fewer requests. Tool-agent: only 179 (9 %) do; the rest hit hot prefixes, which sit on the GPU
or in CPU memory, where loading always pays (Corollary 1 of the formal statement) -- so the trace mostly tests that the rule does no
harm.

## 2. What runs
experiments/mooncake_traces_chat_and_agents/run_mooncake_traces.sh: T262's runner (slide 56's: stoch_a_w16, ten co-tenant phases of 200, q s c b q c s q b q, the writer
for the whole busy phase, the 44-worker CPU job, CPU tier 4 GB a GPU, disk 200 GB a GPU on the Crucial, B = 4, TP 2) with named
changes T275-1..7 only: the trace and window as arguments, the trace's workload, --max-model-len = K_TOKENS (never-load threshold)
= the window, four arms, names, a pilot mode, the reader. Arms in run order: **s** the full system (slide 56's s: decision 1 at the
current rate, FAST_SPLIT, DEVQ, DEVQ_NOPROBE; decision 2's rate rule with RR_DEVQ, pinned share 0.5), **e** the offline estimate
after Mooncake -- CAVEAT: its constants (243 us, 2,198 MB/s) are the Llama-3.1 RAG runs' (T245); no quiet trace run exists to fit
them, so e prices these prompts with RAG's p --, **a** always load (LMCache as shipped), **n** always recompute. 2,000 requests an
arm. Sessions **conv lm_tc1 forward, conv lm_tc2 reverse, tool lm_tt1 forward, tool lm_tt2 reverse** (unused), at the pilot's
window. Launcher experiments/mooncake_traces_chat_and_agents/launch_mooncake_traces.sh (logs/T275_GO: the user's word; the chain gate; a hold or an alert stops it between
sessions; it starts nothing after itself).

## 3. The bar (tools/analyze_mooncake_traces.py; a trace at a time, POOLED over its sessions, +- the 25-request block standard error)
- **D1-T, the full system over the whole run**: FOLLOWS if s is not behind the best of e a n (by pooled mean) by more than two
  standard errors; BEHIND otherwise. (Slide 56's D1, with the three standing baselines.)
- **NOT READ**: an arm failed one of T263's checks (banners, switches, the other jobs against the schedule), its writer stopped by
  itself inside a phase, s lacks the no-probe banner, or a session's arms ran at different windows. RUNNING: an arm is missing.
- **Sessions**: TWO a trace, fixed now; a third only on a technical trigger (an arm NOT READ, the drive throttled during an arm, or
  the two sessions' s - best baseline differ by more than their own noise), never on who won.
- Described, no bar: per condition (quiet / SSD busy / CPU busy / both) the pooled means, the fastest policy, s against each
  baseline; the settled requests alone; decision 1's loaded share; the preloads started; p by prompt length (assumption A2).

Expected, not a bar: conversation -- s ahead of a where the SSD is busy (recomputing slow histories) and ahead of n where it is
quiet (loading them), smaller gaps than slide 56's because 28 % of requests carry the decision; tool-agent -- s about level with a
(hot prefixes load), ahead of n.

## 4. The pilot (before the sessions; never a result)
One arm s on mcconv2000sp32t with RLKV_T275_PILOT_REQS=400 and RLKV_T275_PILOT_PH=100 (phases q s c b), suffix tcp1. It passes if
the engine comes up at 32,768, LMCache's store path does not stall ("No eviction candidates" a handful at most), vLLM does not
preempt in storms, and decisions are logged on hits; otherwise 16k. Its numbers are reported, not banked.

## 5. The pilot's outcome (11-30 20:20-20:47; lm_tcp1vs_s16b4, files moved to logs/t275_pilot_tcp1/; NOT a result)
Arm s, mcconv2000sp32t, 400 requests, co-tenant phases of 100 (q s c b; the effect check then counts 2 writer starts, so the arm is
"not banked" by design). **The window stays 32k**: the engine came up at max_seq_len 32,768 on the first start; LMCache's store path
never stalled ("No eviction candidates" 0); vLLM preempted nothing (vllm:num_preemptions_total 0); no fatal line (one benign
Traceback: vLLM's usage-stats thread failing to parse cpuinfo at start-up); the effect gate PASSED at 300 requests. 400 / 400
requests, 24.7 min (0.27 requests/s); mean TTFT 48.0 s (quiet 27.0, SSD busy 26.0, CPU busy 64.3, both 74.8); 18.5 GB read from the
drive. Decisions on 34 requests (23 with an SSD part; the spread order puts most session reuse later in the 2,000): SSD-busy and
both-busy phases recomputed or loaded the CPU part only (the drive measured at 16-24 MB/s), the CPU-busy phase loaded (quiet drive
priced at 2,198 MB/s). Decision 2: 31 checks, 12 started, 14 refused as not paying, 5 without a rate, 1 no room.
Two observations, no change made: (1) the price p on the decision lines read 556-604 us a token (a running EMA), about twice slide
56's ~285 us -- longer prompts; the per-length test of A2 needs a per-request p in the log, which the decision lines do not carry.
(2) e's constants (243 us, from the RAG runs) price recompute at well under half of this workload's p, so e will lean to recompute
here; that is the registered caveat, now quantified.
Estimated arm length at 2,000 requests: ~2 h on the conversation trace (longer for a where the SSD is busy), less on the tool-agent
trace (shorter prompts, more reuse), plus ~22 min a start (cool-down, engine): about 30-40 h for the four sessions.

## 6. Amendment, 12-03 09:30 (before any re-run; no result read)
Arms voided in the four registered sessions, none banked, none read:
- **conv tc2, all four arms**: another user's GPU jobs (uid 1002: SGLang, 18-22 GB on both GPUs, 12-01 ~20:00-01:00) -- the GPU
  keeper refused or ended each arm, as designed (logs/t275_traces_tc2conv_chain.log).
- **tool tt1, s and e**: the same, before they started (logs/t275_traces_tt1tool_chain.log, the gpu abort lines).
- **tool tt2, s**: the effect gate at 300 requests (tools/effect_gate.py): 3 loads by then, all from the CPU tier (the tool-agent
  trace's reuse is hot prompts on the GPU / in CPU memory; a session's own history returns far later in the spread order), so
  decision 1 had heard no drive read, no preload had moved a chunk and no preload rate existed. The gate NOTED its two timing
  checks for exactly this reason (the 10-04 rule: no SSD load yet is not a broken read path) but FAILED three others on it.
  **Fix (this commit):** those three follow the 10-04 rule -- a NOTE while the arm runs and no load has read the SSD, a FAIL at the
  end, a FAIL at once once a disk load exists (tests/test_effect_gate.py, T275NoDriveReadYetOnATraceThatStartsOnTheCpuTier).
**Re-run, in-session (logs/T275_RESUME: banked arms are skipped):** conv tc2 (s e a n), tool tt1 (s e), tool tt2 (s) -- 7 arms,
~14 h. The registered design, bars and the two-sessions rule are unchanged; these are technical re-runs (an arm NOT READ), not a
third session.

## 7. Result (12-04 00:42; tools/analyze_mooncake_traces.py, pooled over two sessions; +- 25-request block SE)

| trace | s | e | a | n | s - n whole | quiet | SSD busy | CPU busy | both busy |
|---|---|---|---|---|---|---|---|---|---|
| chat | 41.01 | 53.52 | 52.87 | 41.62 | -0.61 +- 0.34 | -2.79 | +3.37 | -3.28 | +2.45 |
| tool-agent | 19.29 | 23.04 | 22.95 | 19.83 | -0.54 +- 0.23 | -1.80 | +0.49 | -1.47 | +1.90 |

D1-T: FOLLOWS on both traces (best baseline n); two sessions stand. s is the fastest policy over the run on both traces; the registered
bar has no "leads" outcome, so this is described, not claimed. Expectations: chat -- s ahead of a where the SSD is busy (-24.3 s) and
ahead of n where it is quiet, as expected; tool-agent -- s ahead of a by 3.66 s rather than level (a loads from the busy SSD). e behaved
as always load (its fixed SSD rate prices every load cheap).

Mechanism (deep dive, ~/rlkv_ops/dive1204): the busy-phase loss to n is s's reads under the writer plus the ~13 requests held behind
each; requests behind no read are level with n. Most of those reads come from an implementation defect: the CPU count includes the
GPU's own 2-chunk hot prefix, because T194's beyond-GPU switch (RLKV_SCHED_CPU_BEYOND_GPU) is unset -- also in slide 56's runs. A replay
with it flips 74 busy decisions a chat session. One declined 21.7k-token request is loaded anyway, deterministically (37-40 s; cause
not verified).

Disclosures: arms voided and re-run in-session per section 6 -- tc2 (all four) and tt1 s / e (another user's GPU jobs, 12-01
20:00-01:00), tt2 s (the effect gate before fix 6356916c), tc1 s (the drive keeper's abort 12-01 02:23, re-run 12:27). Effect-keeper
false alarms on tt1 s and tt2 s at 300 requests (12-03 20:53 and 23:51; the runner's own gate passed; handled; the gate refined on the
reorganization branch). The reorganization's CPU overlap with tc2 a: phase 9 -0.22 s, phase 10 +0.26 s, within noise; kept.

Next (the user's call): log a repeat lookup for a declined request (no GPU); then one chat session, s vs s + T274's fixes (~4.5 h).
