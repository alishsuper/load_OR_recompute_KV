# T169: T_SSD seen on Qwen2.5 -- what a load started at arrival still costs at admission (registered 2026-10-17, before any arm ran)

## Why

T165 (Llama-2, `results/notes/t165_result_2026-10-17.md`) refuted slide 12's window on this drive: a load started at arrival still
cost 0.80 and 0.77 of the whole load at admission after a 7.3 s mean wait, because every queued request's load reaches the drive at
once and they queue behind each other. The three prefetch pilots (T150, T152, T154) ran on Llama-2 too. Qwen2.5 is the other case:
its KV is about 9x smaller per token (slide 4's SSD floor 9.4 against 85.9 us per token), so loads started at arrival put far less on
the drive, and it is the model on which the rule loads every hit it prices (T167). If the wait hides a Qwen2.5 load, the wait in
line could improve the rule there (a rule + prefetch arm would be next); if not, the window is refuted on both models. The user,
10-17: "yes, register and run it on qwen".

## The design: T165's, unchanged, on Qwen2.5

`scripts/t169_ssd_seen_qwen.sh qwen <suffix> [order]` is `scripts/t165_ssd_seen.sh` verbatim except the named lines (Qwen2.5's
phase -- one GPU, its KV budget, a 400 GB disk tier -- its prefill fallback (240 us per token) and measure env, the workload
hiloc4800, the arm letters, the names). Qwen2.5-7B on one RTX 3090, the busy load (stoch_a, up to 8 offered, B = 4), 1,000 requests,
disk on, the page cache evicted for the whole arm, the CPU tier 24 GB, the fixed copy (RLKV_FUSED_COPY_FIX=1). Both arms load EVERY
hit at admission (the coin pinned at P(load) = 1) and differ only in when the SSD read starts:

| arm | treatment | per request |
|---|---|---|
| `<sfx>qa_s8b4` | every hit loaded at admission, no prefetch | T_SSD: the whole load at admission |
| `<sfx>qf_s8b4` | the same + T150's prefetch at arrival (PIN_FRAC 0.5, TTL 120 s, MIN_AHEAD 1) | SEEN: what is left to load at admission |

Two sessions: g7 (cells forward) and h7 (reverse) -- names no file carries. Arms `lm_{g7,h7}q{a,f}_s8b4` (4). Launcher
`scripts/gated_t169_launch.sh`, after T168's FINISHED marker (written 10-17 08:22).

## What is read (fixed now) -- `tools/t169_analysis.py lm_g7 lm_h7`

T165's reader (`tools/t165_analysis.py --phase qwen`): per request, joined by request id across the two arms, T_SSD = LMCache's own
"Retrieved ... cost" at admission in qa, for hits with an SSD part; SEEN = the same request's load at admission in qf; W_q = its wait
in line in qf; PREDICTED = max(0, T_SSD - W_q). Per hit token, us. T165's bars, unchanged:

* **Verdict (1), the wait hides the SSD load:** CONFIRMS if qf's mean SEEN per token is at most 0.25 x qa's mean T_SSD per token in
  both sessions; REFUTES if at least 0.75 x in both; INCONCLUSIVE otherwise.
* **Verdict (2), the model predicts the seen time:** d = SEEN - PREDICTED per request; CONFIRMS if its 95 % interval lies within
  +/- 0.10 x qa's mean T_SSD per token in both sessions; REFUTES ("the model is optimistic") if wholly above + 0.10 x in both;
  INCONCLUSIVE otherwise.
* Reported: T_SSD and SEEN as mean / P90 / max per hit token, the share of qf's hits wholly in the CPU tier at admission, W_q, each
  arm's mean TTFT, and T165 on Llama-2 beside them (SEEN / T_SSD 0.80, 0.77).

## Validity

As T165's: banked; the evictor evicted in both arms; the fix's banner in both serve logs (by effect at each milestone and on the
finished arm); the coin pinned at P(load) = 1.00 with no recompute in either arm (the effect gate's pinned-coin check, 33b5524); the
prefetch banner only in qf; at least 15 requests joined.

## What could go wrong, named now

* **Few SSD hits.** On Qwen2.5 the CPU tier (24 GB) holds far more of the hits than on Llama-2; if fewer than 15 requests per session
  load with an SSD part, the session is not read (T140's q6 lesson: compute the tier split before registering). Checked: T168's
  always-load arms -- the same workload, CPU tier, busy load and evicted page cache -- read 119.7 GB from the device each (about 2
  million hit tokens at 57,344 bytes per token), so the SSD part is the bulk of the loaded bytes here too.
* **The page cache.** Evicted for the whole arm, as in T165, so the SSD part reads the device.

## Cost

About 3 to 4 engine hours (Qwen2.5 arms run 20 to 45 minutes). Drive writes about 1 to 2 TB (Qwen2.5's KV is small), on a drive at
102 % of its rated wear with no faults; the user, 10-15: run on, report wear and any fault.
