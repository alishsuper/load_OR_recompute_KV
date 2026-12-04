# T167: the rule against never-load and LMCache as shipped, on the fixed copy (registered 2026-10-15, before any arm ran)

## Why

T146 (the rule beside never-load) and T155b (the rule beside LMCache as shipped, on a changing drive) ran while every load went through
LMCache 0.5.4's copy into vLLM 0.27.1's fused KV layout -- a copy that returns wrong KV (T161 step a, T162: garbage answers on every
loaded hit) and finishes its part in about half the time a full copy takes. T163 fixed the copy (`RLKV_FUSED_COPY_FIX=1`). The paper's
main comparison is re-run on the correct load path. The user, 10-15: "go for all of it".

## The design

`scripts/t167_rule_fixed.sh <llama|qwen> <suffix> [order]` (T146's machinery): the busy load (stoch_a, up to 8 offered, B = 4), 1,000
requests, T146's workloads (Llama-2 hiloc4800L, Qwen2.5 hiloc4800), disk on, the page cache not evicted (as in T146 and T118), the fix
in every arm (its banner checked by effect at each milestone and on the finished arm):

| arm | treatment |
|---|---|
| `<sfx><p>n_s8b4` | never-load: LMCACHE_MIN_RETRIEVE_TOKENS=8192 (T146's control) |
| `<sfx><p>z_s8b4` | the scheduler-side rule (T117; T146's treatment) |
| `<sfx><p>a_s8b4` | LMCache as shipped: every hit loaded (the baseline) |

Two sessions per model: e6 (cells forward) and f6 (reverse); Llama-2 then Qwen2.5. Arms `lm_{e6,f6}{l,q}{n,z,a}_s8b4` (12). Launcher
`scripts/gated_t167_launch.sh`, after T166's FINISHED marker. About 2.2 TB of writes per Llama-2 arm, less on Qwen2.5.

## The verdicts (fixed now) -- `tools/analyze_rule_on_fixed_copy.py lm_e6 lm_f6 --phase llama|qwen`

d_never = mean TTFT(the rule) - mean TTFT(never-load); d_shipped = mean TTFT(the rule) - mean TTFT(LMCache as shipped); ms, per session.

* **Llama-2, the rule against never-load** (T146's bar): CONFIRMS "the rule matches the best fixed policy" if d_never <= +300 in both
  sessions; REFUTES if > +300 in both; INCONCLUSIVE otherwise.
* **Qwen2.5, never-load as a policy** (T146's bar): CONFIRMS "never-load is the wrong fixed policy" if d_never < -300 in both;
  REFUTES if >= -300 in both; INCONCLUSIVE otherwise.
* **Both models, the rule against LMCache as shipped:** BEATS if d_shipped < -300 in both sessions; TIES if |d_shipped| <= 300 in
  both; LOSES if d_shipped > +300 in both; INCONCLUSIVE otherwise.

Reported beside them: P50 / P95 differences; the per-request mean difference joined by request id (a naive interval -- requests in an
arm share their waiting; the sessions are the replication); the rule's decision mix; the earlier results on LMCache's own copy (T146:
Llama-2 busy d_never +6 and +28 ms in sessions w1, w2) for comparison.

## Validity

Per arm: banked with 900 or more answers; the fix's banner in the serve log; never-load read min_retrieve_tokens 8192 and loaded
nothing; LMCache as shipped ran no rule; no Errno 28; the effect gate at 300, 600, 900 and on the finished arm.
