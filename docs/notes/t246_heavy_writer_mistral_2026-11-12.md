# T246 (HM) REGISTERED 11-12, before any arm -- NOT RUN before the user's word: Mistral-7B-v0.3 in the heavy-writer setting

The user, 11-12: "s between llma3 and mistral, which one has better chances?" ... "ok, start step 1 now" ... "prepare mistral on that
schedule but don't run those three sessions yet, we should discuss tomorrow morning first". Nothing runs on Mistral -- the pilot
arm included -- before that discussion (logs/T246_HOLD; no logs/T246_GO).

## 1. The case
- Goal 1 holds on Llama-3.1-8B (T241, three sessions: j - x -0.53 +- 0.23 s, j - q -0.99 +- 0.46 s) and is undecided on Qwen3-8B
  (T244: a tie with decision 1 in session a3). Both effects of a preload grow with the KV a token: on Qwen3-8B (144 KB) the quiet-
  drive saving is larger (-0.36 against -0.20 engine-s a hit) and so is the penalty under the writer (+1.55 against +0.18).
- Mistral-7B-v0.3 has Llama-3's KV geometry exactly (config.json: 32 layers, 8 KV heads, head dim 128 -> 128 KB a token in bf16),
  standard attention, context 32,768, 7.2 B parameters -- a third model FAMILY at the geometry where both goals held.
- Step 1 (no GPU, ~/rlkv_ops/mistral/findings.md): the gated repo is readable; the Llama-cut workload is 7,474-8,662 tokens under
  Mistral's tokenizer (over the engine's 8,192), so hiloc4800L's request sequence was cut by Mistral's tokenizer to the same
  6,800-token target (hiloc4800MiL): prompts 6,760-6,800 tokens, 825 of the first 1,000 requests with a hit, hits 3,328 (568) and
  6,656 (257) tokens -- Llama-3's distribution exactly.
- Not known before a GPU run: its recompute cost a token and the bytes LMCache stores a token.

## 2. The design: ONE change against T241 / T244 -- the model -- and the arm list
- scripts/t246_heavy_writer_mistral.sh = T244's runner with a mistral phase (TP=2, the 4 GB KV budget, `--tokenizer-mode hf`: the
  tokenizer the workload was cut with), the workload hiloc4800MiL, the arm letter m.
- SIX arms: n always-recompute, a always-load, e the estimate, x decision 1 at the current rate, q = x + the plain preload,
  j = x + the gated timing choice + the drive gate (2 GB pinned). The estimate is in from the start (the lesson of 11-12).
- The writer and the load are T241's: up to 16 offered, 1,000 requests, B = 4, CPU tier 4 GB a rank; 430 GB a start, not paced,
  from completions 250 and 750.
- **The pilot first:** one arm (decision 1), session n3, about 50 minutes. It must bank clean; the stored KV must be 128 KB a token
  +-10 %; p must be 200-300 us a token (Llama-3.1-8B: 243). The estimate's constants are fitted from its first 250 requests
  (T225's rule). If the pilot misses a band, the run is re-registered before it starts.
- **The run:** three sessions, f3 forward, k3 reverse, m3 forward; about 5.4 h a session, 16 h in all; about 5 TB of writes a
  session (the tier drive stands at 169 % of its rated wear, no media errors).

## 3. The bars (T244's, with the estimate added to goal 2; the noise is T241's)
- **G2:** x - n < 0, x - a < 0 and x - e < 0 in every session, each pooled difference more than two standard errors below zero.
- **G1x:** j - x <= 0 in every session, pooled more than two standard errors below zero.  **G1q:** the same for j - q.
- M1-M3 (the mechanism, reported): as T244's.
- Outcome: BOTH GOALS (G2, G1x, G1q) / GOAL 2, AHEAD OF DECISION 1 ONLY / GOAL 2 ONLY / DECISION 1 DOES NOT CARRY (pooled x - n above
  zero) / INCONCLUSIVE. Futility after session one: x - n more than two standard errors above zero.

## 4. What I expect (not a bar)
If the pilot's p and KV match Llama-3's: goal 2 very likely; goal 1 about 2 in 3 (Llama-3.1's lead was 0.5 s -- small against a
session's noise, which is why three sessions are registered).

## 5. To launch (the user's word only)
The pilot: `touch logs/T246_GO; rm -f logs/T246_HOLD; RLKV_T246_SESSIONS="mistral n3 forward" RLKV_T246_KINDS=x nohup setsid bash scripts/gated_t246_launch.sh > /dev/null 2>&1 &`
The run:   `touch logs/T246_GO; rm -f logs/T246_HOLD; nohup setsid bash scripts/gated_t246_launch.sh > /dev/null 2>&1 &`
