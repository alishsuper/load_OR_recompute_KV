# T163, our copy for vLLM's fused KV layout: CORRECT on both models -- loaded hits give the recomputed answer (2026-10-15)

Registration: `docs/notes/fused_copy_fix_2026-10-15.md` (committed 83f3452 before the run). The registered check is T162's,
rerun with the fix on engine A: `scripts/t162_output_check.sh qwen fix` (11:21-11:46) and `llama fix` (11:46-12:10); logs
`logs/t162_{qwen,llama}_fix.log`, outputs `logs/t162_{qwen,llama}_{lmcache,gpucache}_fix.json`. Valid: engine A's serve log
carries the fix's banner (3 lines on Qwen2.5, 5 on Llama-2's processes) and LMCache's CPU-tier retrieves with tokens (18 and 36).

## The verdict (T162's bar, unchanged)

| model | loaded from LMCache's CPU tier, with our copy | vLLM GPU-cache hit (control) | T162, before the fix | verdict |
|---|---|---|---|---|
| Qwen2.5 | median 32 of 32; exact 11 of 16 | 32; exact 13 of 16 | 0; exact 0 of 16 | **CORRECT** |
| Llama-2 | median 32 of 32; exact 16 of 16 | 32; exact 16 of 16 | 0; exact 0 of 16 | **CORRECT** |

**T163 PASSES** (both models CORRECT). Qwen2.5, prompt 0, loaded: " The suffix "in St. Louis" was added to Washington University
in 1891." -- the recomputed answer, word for word. The Qwen2.5 loads that do not match all 32 tokens part late (leading match 10
to 30), as the control's own GPU-cache hits do on this model (0, 16 and 18 on three prompts): numeric noise between two
prefill shapes, not wrong KV. The first sends of prompts 1 and 7 -- corrupted in T162 by a partial load from an earlier prompt's
shared document -- now match the control's on all 16 prompts on both models.

## The copy itself (the probe, before the registration)

Every byte verified on both fused layouts (the default NHD storage and HND), on both models, at 9.9-10.0 GB/s on Qwen2.5 and 11.7
on a Llama-2 rank -- 74-87 % of the measured link (`logs/t163_probe_{fused,hnd}.json`). A per-token CPU-load copy therefore costs
about 5.7 us on Qwen2.5 (57,344 bytes at 10.0 GB/s) and 22.4 per Llama-2 rank (262,144 bytes at 11.7 GB/s), against the link's
floor of 4.3 and 19.5.

## What follows

Every later run that loads from LMCache carries `RLKV_FUSED_COPY_FIX=1`. Earlier load-side numbers stay labelled as timings of
LMCache's own (broken) copy until re-measured. The CPU-load row of slide 4 can now be timed per request on the fixed copy (the
copy is our code), which is what the user asked for on 10-14 (mean / P90 / max).
