# Names: descriptive name <- task ID

On 2026-12-03 every file in the main tree that carried a task number in its name got a descriptive one (the user: name
things by what was tested). The task ID stays inside each file (its first line or header comment), and the task log
(`data/task_queue.json`), the hourly reports and the run logs keep using the IDs. This table maps one to the other.
Run logs, go / hold markers (`logs/T275_GO`), systemd units (`rlkv-t262-<arm>`) and result files
(`results/prefetch_ceiling/lm_*.json`, decoded in `results/README.md`) keep their names.

## Experiments: runners and launchers

| descriptive name | task | old name |
|---|---|---|
| `experiments/ttft_under_changing_load/launch_changing_load_qwen3.sh` | T262 | `scripts/gated_t262_launch.sh` |
| `experiments/ttft_under_changing_load/run_changing_load_three_models.sh` | T262 | `scripts/t262_dynamic_three_models.sh` |
| `experiments/ttft_under_changing_load/launch_changing_load_mistral.sh` | T265 | `scripts/gated_t265_launch.sh` |
| `experiments/ttft_under_changing_load/launch_changing_load_llama31.sh` | T266 | `scripts/gated_t266_launch.sh` |
| `experiments/ttft_under_changing_load/launch_changing_load_our_arms_llama31.sh` | T269 | `scripts/gated_t269_launch.sh` |
| `experiments/ttft_under_changing_load/run_changing_load_our_arms_llama31.sh` | T269 | `scripts/t269_dynamic_with_fix_llama31.sh` |
| `experiments/mooncake_traces_chat_and_agents/launch_mooncake_traces.sh` | T275 | `scripts/gated_t275_launch.sh` |
| `experiments/mooncake_traces_chat_and_agents/run_mooncake_traces.sh` | T275 | `scripts/t275_traces_llama31.sh` |
| `experiments/mooncake_traces_chat_and_agents/launch_mooncake_traces_fix.sh` | T277 | (new, 12-04) |
| `experiments/cpu_tier_rate_live/launch_cpu_tier_rate_live.sh` | T276 | `scripts/gated_t276_launch.sh` |
| `experiments/cpu_tier_rate_live/run_cpu_tier_rate_live.sh` | T276 | `scripts/t276_cpu_live_llama31.sh` |

## Tools (readers)

| descriptive name | task | old name |
|---|---|---|
| `tools/analyze_rule_on_fixed_copy.py` | T167 | `tools/t167_analysis.py` |
| `tools/analyze_rule_llama3_busy_overloaded.py` | T177 | `tools/t177_analysis.py` |
| `tools/analyze_measured_defer_pilot.py` | T181 | `tools/t181_analysis.py` |
| `tools/analyze_timing_choice_full_rate.py` | T187 | `tools/t187_analysis.py` |
| `tools/analyze_outcome_gate.py` | T193 | `tools/t193_analysis.py` |
| `tools/analyze_preload_conversation_trace.py` | T198 | `tools/t198_analysis.py` |
| `tools/analyze_cpu_tier_room_llama2.py` | T212 | `tools/t212_analysis.py` |
| `tools/analyze_shared_ssd_three_models.py` | T216 | `tools/t216_analysis.py` |
| `tools/analyze_both_decisions_shared_host.py` | T220 | `tools/t220_analysis.py` |
| `tools/analyze_both_decisions_llama31.py` | T235 | `tools/t235_analysis.py` |
| `tools/analyze_fixed_writer_pilot.py` | T238 | `tools/t238_pilot.py` |
| `tools/analyze_decision1_current_rate.py` | T239 | `tools/t239_analysis.py` |
| `tools/analyze_plain_preload_vs_rate_rule.py` | T240 | `tools/t240_analysis.py` |
| `tools/analyze_heavy_writer_llama31.py` | T241 | `tools/t241_analysis.py` |
| `tools/analyze_session_stability.py` | T243 | `tools/t243_analysis.py` |
| `tools/analyze_heavy_writer_qwen3.py` | T244 | `tools/t244_analysis.py` |
| `tools/analyze_offline_estimate_heavy_writer.py` | T245 | `tools/t245_analysis.py` |
| `tools/analyze_heavy_writer_mistral.py` | T246 | `tools/t246_analysis.py` |
| `tools/analyze_heavy_writer_second_ssd.py` | T254 | `tools/t254_analysis.py` |
| `tools/analyze_preload_cpu_room.py` | T255 | `tools/t255_analysis.py` |
| `tools/analyze_busy_cpu.py` | T256 | `tools/t256_analysis.py` |
| `tools/analyze_changing_load.py` | T262 | `tools/t262_analysis.py` |
| `tools/analyze_changing_load_pilot.py` | T263 | `tools/t263_analysis.py` |
| `tools/analyze_no_probe_busy_drive.py` | T267 | `tools/t267_analysis.py` |
| `tools/analyze_changing_load_our_arms_llama31.py` | T269 | `tools/t269_analysis.py` |
| `tools/analyze_mooncake_traces.py` | T275 | `tools/t275_analysis.py` |
| `tools/analyze_cpu_tier_rate_live.py` | T276 | `tools/t276_analysis.py` |
| `tools/analyze_mooncake_traces_fix.py` | T277 | (new, 12-04) |

## Tests

| descriptive name | task | old name |
|---|---|---|
| `tests/test_gated_admission.py` | T102 | `tests/test_t102_gated_admission.py` |
| `tests/test_prefetch_levers.py` | T152 | `tests/test_t152_prefetch_levers.py` |
| `tests/test_sched_rule_one_chunk_probe.py` | T155b | `tests/test_t155b_probe.py` |
| `tests/test_sched_rule_admit_wait.py` | T156 | `tests/test_t156_admit_wait.py` |
| `tests/test_supporting_claims_text.py` | T157 | `tests/test_t157_supporting_text.py` |
| `tests/test_sched_rule_admit_log.py` | T158 | `tests/test_t158_admit_log.py` |
| `tests/test_rlkv_fused_copy.py` | T163 | `tests/test_t163_fused_copy.py` |
| `tests/test_offline_estimate.py` | T215 | `tests/test_t215_offline_estimate.py` |
| `tests/test_llama31_up_to_32.py` | T237 | `tests/test_t237_llama31_at32.py` |
| `tests/test_analyze_decision1_current_rate.py` | T239 | `tests/test_t239_analysis.py` |
| `tests/test_analyze_heavy_writer_llama31.py` | T241 | `tests/test_t241_analysis.py` |
| `tests/test_sched_rule_cpu_fix.py` | T260 | `tests/test_t260_cpu_fix.py` |
| `tests/test_prefetch_quiet_drive_pay.py` | T261 | `tests/test_t261_d2_quiet_pay.py` |
| `tests/test_run_changing_load_three_models.py` | T262 | `tests/test_t262_dynamic_three_models.py` |
| `tests/test_sched_rule_no_probe_busy.py` | T267 | `tests/test_t267_no_probe_busy.py` |
| `tests/test_run_changing_load_our_arms_llama31.py` | T269 | `tests/test_t269_dynamic_with_fix.py` |
| `tests/test_rlkv_abandon.py` | T273 | `tests/test_t273_abandon.py` |
| `tests/test_sched_rule_busy_onset.py` | T273 | `tests/test_t273_busy_onset.py` |
| `tests/test_sched_rule_every_rank.py` | T274 | `tests/test_t274_cpu_every_rank.py` |
| `tests/test_run_mooncake_traces.py` | T275 | `tests/test_t275_traces.py` |
| `tests/test_cpu_tier_rate_live.py` | T276 | `tests/test_t276_cpu_live.py` |
| `tests/test_run_cpu_tier_rate_live.py` | T276 | `tests/test_t276_run.py` |
| `tests/test_analyze_mooncake_traces_fix.py` | T277 | (new, 12-04) |
| `tests/test_sched_rule_keep_decline.py` | T277 | (new, 12-04) |

## Registrations (docs/notes)

| descriptive name | task | old name |
|---|---|---|
| `docs/notes/fused_copy_fix_2026-10-15.md` | T163 | `docs/notes/t163_fused_copy_fix_2026-10-15.md` |
| `docs/notes/busy_cpu_2026-11-15.md` | T256 | `docs/notes/t256_busy_cpu_2026-11-15.md` |
| `docs/notes/busy_cpu_fix_2026-11-16.md` | T260 | `docs/notes/t260_busy_cpu_fix_2026-11-16.md` |
| `docs/notes/quiet_drive_pay_2026-11-16.md` | T261 | `docs/notes/t261_d2_quiet_pay_2026-11-16.md` |
| `docs/notes/changing_load_three_models_2026-11-17.md` | T262 | `docs/notes/t262_dynamic_per_model_2026-11-17.md` |
| `docs/notes/changing_load_pilot_2026-11-16.md` | T263 | `docs/notes/t263_dynamic_pilot_2026-11-16.md` |
| `docs/notes/changing_load_llama31_2026-11-17.md` | T266 | `docs/notes/t266_dynamic_whole_phase_2026-11-17.md` |
| `docs/notes/no_probe_busy_drive_2026-11-18.md` | T267 | `docs/notes/t267_no_probe_busy_2026-11-18.md` |
| `docs/notes/changing_load_our_arms_llama31_2026-11-18.md` | T269 | `docs/notes/t269_dynamic_with_fix_2026-11-18.md` |
| `docs/notes/mooncake_traces_chat_and_agents_2026-11-30.md` | T275 | `docs/notes/t275_traces_2026-11-30.md` |
| `docs/notes/cpu_tier_rate_live_2026-12-03.md` | T276 | `docs/notes/t276_cpu_live_2026-12-03.md` |
| `docs/notes/mooncake_traces_fix_test_2026-12-04.md` | T277 | (new, 12-04) |

## Results (results/notes)

| descriptive name | task | old name |
|---|---|---|
| `results/notes/llama_coin_sweep_2026-10-02.md` | T136 | `results/notes/t136_llama_coin_sweep_2026-10-02.md` |
| `results/notes/fused_copy_fix_result_2026-10-15.md` | T163 | `results/notes/t163_result_2026-10-15.md` |
| `results/notes/busy_cpu_result_2026-11-16.md` | T256 | `results/notes/t256_result_2026-11-16.md` |
| `results/notes/busy_cpu_fix_result_2026-11-16.md` | T260 | `results/notes/t260_result_2026-11-16.md` |
| `results/notes/quiet_drive_pay_result_2026-11-16.md` | T261 | `results/notes/t261_result_2026-11-16.md` |
| `results/notes/changing_load_qwen3_result_2026-11-21.md` | T262 | `results/notes/t262_qwen3_result_2026-11-21.md` |
| `results/notes/changing_load_pilot_result_2026-11-17.md` | T263 | `results/notes/t263_result_2026-11-17.md` |
| `results/notes/changing_load_mistral_result_2026-11-22.md` | T265 | `results/notes/t265_mistral_result_2026-11-22.md` |
| `results/notes/changing_load_llama31_result_2026-11-18.md` | T266 | `results/notes/t266_result_2026-11-18.md` |
| `results/notes/no_probe_busy_drive_result_2026-11-19.md` | T267 | `results/notes/t267_result_2026-11-19.md` |
| `results/notes/changing_load_our_arms_llama31_result_2026-11-19.md` | T269 | `results/notes/t269_result_2026-11-19.md` |

## Kept under their numbered names

| file | why |
|---|---|
| `scripts/gated_t237_launch.sh` | running now (pid since 11-27, behind logs/T237_HOLD); started by path by tools/launcher_watchdog.sh and ~/rlkv_ops/reboot/restore.sh |
| `scripts/t237_llama31_at32.sh` | the runner gated_t237_launch.sh starts by path |
| `tools/t237_analysis.py` | the reader gated_t237_launch.sh and its runner call by path |
| `docs/notes/t237_llama31_at32_2026-11-08.md` | T237's registration: its test checks the registration was committed before its arms by this path |

## Retired to `outdated/` (same relative path under `outdated/`)

Finished tasks' runners, launchers, readers, tests and notes: T136, T215, T219, T223, T228, T229, T231, T232, T233, T234, T239, T241, T242, T244, T246, T248, T249, T254, T255, T257, T258, T260, T261, T270, T271, T272, T273, T274.
