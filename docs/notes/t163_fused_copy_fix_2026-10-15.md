# T163: a correct copy for vLLM's fused KV layout, and its check end to end (registered 2026-10-15, before the end-to-end run)

## Why

T161 step a and T162 (10-15): LMCache 0.5.4's copy between its CPU tier and vLLM 0.27.1's fused KV layout does not restore the
KV -- in the copy probe it ran at twice the PCIe link and verified 0 of 80; in serving every hit loaded from the CPU tier gave a
garbage answer (median 0 of 32 tokens matching the recomputed answer, on Qwen2.5 and Llama-2). vLLM 0.27.1 uses the fused layout
in every main attention backend; VLLM_KV_CACHE_LAYOUT=HND (LMCache's NL_X_NB_NH_BS_CS) fails the same way in the probe (0 of 20),
and LMCache's PyTorch fallback does not know either fused format. The user, 10-15: "Yes, patch + verify".

## The fix

`lmcache_hook/rlkv_fused_copy.py`, installed by `lmcache_hook/sitecustomize.py` only with `RLKV_FUSED_COPY_FIX=1`: the V2
connector's `to_gpu` / `from_gpu` are replaced, for the two fused formats only, by plain torch indexing over LMCache's own
normalized per-layer tensors -- one host-to-GPU transfer of the whole memory object per chunk, K and V interleaved once on the
GPU, one scatter per layer (the store: one gather per layer, one transfer back). Every other format goes to LMCache's original.
Unit tests: `tests/test_t163_fused_copy.py` (store and load are exact inverses on both layouts; vLLM-cached tokens and empty
slots are skipped; off unless the flag is set).

**Development checks, before this registration** (the copy probe, `--layout fused` and `--layout hnd`, both models, with the
fix): every hit verified (5 of 5 and the warm-up, all four cells per layout); the copy at 9.9-10.0 GB/s on Qwen2.5 and 11.7 on
a Llama-2 rank -- 74-87 % of the measured link (13.47), never above it (`logs/t163_probe_{fused,hnd}.json`).

## The registered check: T162 again, with the fix

`scripts/t162_output_check.sh qwen fix`, then `llama fix`: both engines run again in the same session (engine A now with the
fix), the same 16 prompts, sent twice, greedy, 32 tokens. Outputs `logs/t162_{qwen,llama}_{lmcache,gpucache}_fix.json`.

**The verdict per model is T162's, unchanged:** CORRECT if the loaded answers' median leading match is 16 or more of 32 and
their share of exact matches is at least the control's minus 0.25; BROKEN if 4 or fewer while the control's is 16 or more;
UNCLEAR otherwise. **T163 passes** if both models read CORRECT. Valid only if engine A's serve log carries the fix's banner and
LMCache's CPU-tier retrieves with tokens.

## What follows either way

CORRECT: every later run that loads from LMCache carries `RLKV_FUSED_COPY_FIX=1`; the load-side cells the user chooses are
re-measured on the fixed path; earlier load-side numbers stay labelled as timings of LMCache's broken copy. Otherwise: the fix
is withdrawn and the finding is presented as is.

## Cost

About 10 minutes of engine time per model; no drive writes.
