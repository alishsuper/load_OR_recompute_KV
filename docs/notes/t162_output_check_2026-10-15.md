# T162: does a hit loaded from LMCache's CPU tier give the recomputed answer? (registered 2026-10-15, before it ran)

## Why

T161 step a (the copy probe, 10-15): LMCache 0.5.4's CPU-to-GPU copy into vLLM's fused KV layout (NL_X_NB_BS_NH_CS -- the
layout our serve logs report) ran at 25-27 GB/s, about twice what the PCIe gen4 x8 link can carry, and in the probe it did not
put the source KV in the destination (0 of 40 verified on every layer); into the split layout it verified 10 of 10 at 13.0-13.3
GB/s, the link's speed. Serving's own CPU-load clock reads the fused speed. Every result we have reads time to first token,
which does not look at the answer. The user, 10-15: "yes, run the output check".

## The design

`scripts/t162_output_check.sh qwen|llama`, then `tools/t162_output_check.py compare`. Per model, two engines one after the other:

* **A, the LMCache engine:** vLLM 0.27.1 + LMCache 0.5.4 as shipped (no hook of ours), CPU tier only (16 GB, chunk 256), disk off,
  vLLM's prefix cache OFF, the serving flags (max-model-len 8192, KV cache bytes as served, B = 4).
* **B, the control:** vLLM alone, vLLM's prefix cache ON.

Each engine gets the same 16 prompts (the first 16 distinct document sets of hiloc4800 / hiloc4800L, about 6,600-7,000 tokens
each), each sent twice in a row, one request in flight, greedy (temperature 0), 32 tokens, the tokens returned as a list. On A
the first send recomputes and stores, the second loads the prefix from the CPU tier (LMCache's "Retrieved" lines must show it).
On B the second send is a GPU-cache hit, correct by construction: its agreement with the first send is the floor of numeric
noise.

## The verdict, per model (fixed now)

Per prompt, the leading run of identical tokens, second send against first, of 32:

* **BROKEN** if the LMCache engine's median leading match is 4 tokens or fewer while the control's is 16 or more: a hit loaded
  from LMCache's CPU tier does not give the recomputed answer on this stack.
* **CORRECT** if the LMCache engine's median leading match is 16 or more and its share of exact matches is at least the
  control's minus 0.25.
* **UNCLEAR** otherwise.

Valid only if the LMCache engine logged a CPU-tier retrieve with tokens for the second sends, and both engines answered all 32
requests.

## Cost

About 10 minutes per model of engine time (Qwen2.5 on one GPU, then Llama-2 on two); no drive writes.
