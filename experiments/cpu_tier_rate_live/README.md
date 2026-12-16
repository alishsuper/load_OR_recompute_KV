# T276 (step 21) -- the CPU tier's rate measured live (slide 25 of slides/11302026: part 1, from the logs)

**What it tests.** Slide 56's logs show loads from CPU memory to the GPU at 9.3-9.8 GB/s a GPU with the CPU quiet but 0.7-0.8 GB/s
with the CPU job on, while decision 1 prices every one at the link's fixed 13.47 GB/s (17-20x too cheap with the CPU busy). Two
arms on slide 56's setting (Llama-3.1-8B, the RAG workload, the ten-phase changing load): `s` the full system as on slide 56, and
`u` = `s` + `RLKV_SCHED_CPU_LIVE=1` -- every load from CPU memory to the GPU is timed (queueing vs the transfer itself) and fed to
decision 1 as R_CPU; an SSD load is also charged its CPU-to-GPU stage. Predictions: `u`'s price within 1.5x of the measured time
in every load phase; TTFT level with `s` (the price is now right, not a gain).

**Runner** `run_cpu_tier_rate_live.sh`; **launcher** `launch_cpu_tier_rate_live.sh` (go marker `logs/T276_GO`; waits for
T275 to finish). **Sessions** lm_cl1 (forward), lm_cl2 (reverse). **Code** `lmcache_hook/rlkv_fused_copy.py` (the timer),
`lmcache_hook/rlkv_sched_rule.py` (`note_h2d_load`, the SSD part's CPU-to-GPU stage), tests `tests/test_cpu_tier_rate_live.py`,
`tests/test_run_cpu_tier_rate_live.py`. **Registration** `docs/notes/cpu_tier_rate_live_2026-12-03.md`. **Reader** `tools/analysis/analyze_cpu_tier_rate_live.py`.

**Step 21b (12-16).** Step 21's price was still too cheap with the CPU busy: the measured rate was a per-load average of rates. Arm `w` =
`u` + `RLKV_SCHED_CPU_LIVE_NOW=1` takes the bytes over the seconds of the last 20 s of loads (replayed on step 21's logs: 0.92-1.03 of
the measured time in every phase). `RLKV_T276_ARMS="s w"` runs it beside `s` (sessions lm_cn1, lm_cn2); the reader takes `--arm w`.

Status 12-16: step 21 done (three arms, the note's section 6); step 21b built and registered (section 7), not run.
