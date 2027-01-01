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
| `experiments/real_data_loader/launch_real_data_loader.sh` | T278 | (new, 12-05) |
| `experiments/real_data_loader/run_real_data_loader.sh` | T278 | (new, 12-05) |
| `experiments/cpu_tier_rate_live/launch_cpu_tier_rate_live.sh` | T276 | `scripts/gated_t276_launch.sh` |
| `experiments/cpu_tier_rate_live/run_cpu_tier_rate_live.sh` | T276 | `scripts/t276_cpu_live_llama31.sh` |
| `experiments/network_tier/setup_netns.sh` | T279 | (new, 12-05) |
| `experiments/network_tier/kv_server.py` | T279 | (new, 12-05) |
| `experiments/network_tier/kv_server_ctl.py` | T279 | (new, 12-05) |
| `tests/test_network_tier_rule.py` | T279 | (new, 12-05) |
| `experiments/network_tier/run_network_tier.sh` | T279 | (new, 12-05) |
| `experiments/network_tier/launch_network_tier.sh` | T279 | (new, 12-05) |
| `tools/analysis/analyze_network_tier.py` | T279 | (new, 12-05) |
| `docs/notes/network_tier_2026-12-05.md` | T279 | (new, 12-05) |
| `tests/test_network_tier_runner.py` | T279 | (new, 12-05) |
| `experiments/network_tier/twin_poller.py` | T280 | (new, 12-07) |
| `tests/test_network_twin_rule.py` | T280 | (new, 12-07) |
| `experiments/network_tier/setup_twin_topology.sh` | T280 | (new, 12-07) |
| `experiments/network_tier/traffic_agent.py` | T280 | (new, 12-07) |
| `experiments/network_tier/run_twin_network.sh` | T280 | (new, 12-07) |
| `experiments/network_tier/launch_twin_network.sh` | T280 | (new, 12-07) |
| `tools/analysis/analyze_twin_network.py` | T280 | (new, 12-07) |
| `docs/notes/twin_network_2026-12-07.md` | T280 | (new, 12-07) |
| `tests/test_twin_network_experiment.py` | T280 | (new, 12-07) |
| `experiments/network_tier/run_network_preload.sh` | T281 | (new, 12-08) |
| `experiments/network_tier/launch_network_preload.sh` | T281 | (new, 12-08) |
| `tools/analysis/analyze_network_preload.py` | T281 | (new, 12-08) |
| `docs/notes/network_preload_2026-12-08.md` | T281 | (new, 12-08) |
| `tests/test_network_preload_hook.py` | T281 | (new, 12-08) |
| `tests/test_network_preload_experiment.py` | T281 | (new, 12-08) |
| `tests/test_network_self_flag.py` | T281 | (new, 12-08) |
| `tests/test_network_self_gate.py` | T281 | (new, 12-09: arms c and d, the rows without the twin) |
| `experiments/network_tier/kv_disk_store.py` | T282 | (new, 12-09: the cache server's disk-backed store) |
| `experiments/network_tier/kv_server_throughput.py` | T282 | (new, 12-09: PUT / GET MB/s against a running cache server) |
| `tests/test_kv_disk_store.py` | T282 | (new, 12-09) |
| `experiments/network_tier/run_network_cache_on_a_drive.sh` | T282 | (new, 12-09) |
| `experiments/network_tier/launch_network_cache_on_a_drive.sh` | T282 | (new, 12-09) |
| `tools/guards/kv_drive_guard.py` | T282 | (new, 12-09: the drive guard beside each arm) |
| `docs/notes/network_cache_on_a_drive_2026-12-09.md` | T282 | (new, 12-09) |
| `tests/test_network_cache_on_a_drive.py` | T282 | (new, 12-09) |
| `tests/test_kv_drive_guard.py` | T282 | (new, 12-09) |
| `lmcache_hook/rlkv_net_fit.py` | T285 | (new, 12-10: decision 2 fetches what fits -- the gate's third mode) |
| `docs/notes/network_decision2_fetches_what_fits_2026-12-10.md` | T285 | (new, 12-10) |
| `tests/test_rlkv_net_fit.py` | T285 | (new, 12-10: the hook's side) |
| `tests/test_network_decision2_fetches_what_fits.py` | T285 | (new, 12-10: the arms, the checks, the reader, the documents) |
| `docs/notes/network_cpu_busy_phases_2026-12-11.md` | T287 | (new, 12-11: CPU-busy phases on the network tier -- `RLKV_T282_SCHEDULE=cpu` of `run_network_cache_on_a_drive.sh`, the letter x of `tools/cotenants/cotenant_schedule.sh`) |
| `tests/test_network_cpu_busy_phases.py` | T287 | (new, 12-11: the driver's letter, the schedule, the checks of the CPU job, the reader's phase types, the documents) |
| `experiments/just_in_time_preload/run_just_in_time_preload.sh` | T283 | (new, 12-09) |
| `experiments/just_in_time_preload/launch_just_in_time_preload.sh` | T283 | (new, 12-09) |
| `tools/analysis/analyze_just_in_time_preload.py` | T283 | (new, 12-09) |
| `docs/notes/just_in_time_preload_2026-12-09.md` | T283 | (new, 12-09) |
| `tests/test_prefetch_just_in_time.py` | T283 | (new, 12-09: the start rule, the pinned-memory accounting, inert when unset) |
| `tests/test_run_just_in_time_preload.py` | T283 | (new, 12-09: the runner, the launcher, the reader, the registration) |
| `docs/notes/just_in_time_margin_6s_2026-12-15.md` | T283-7 | (new, 12-15: the margin 6 s, arm k4 of the just-in-time runner) |
| `lmcache_hook/rlkv_net_lookup.py` | T284 | (new, 12-10: the lookup on the remote tier in one round trip -- the batched query's client, the fallback, the skip's test) |
| `docs/notes/network_lookup_one_round_trip_2026-12-10.md` | T284 | (new, 12-10; arms p q r of `run_network_preload.sh` / `run_network_cache_on_a_drive.sh`, read by `analyze_network_preload.py`) |
| `tests/test_rlkv_net_lookup.py` | T284 | (new, 12-10: the hook and the cache server's batched query, against real servers on localhost) |
| `tests/test_network_lookup_one_round_trip.py` | T284 | (new, 12-10: the arms, the effect checks, the reader, the documents) |
| `docs/notes/network_preload_waits_for_room_2026-12-11.md` | T286 | (new, 12-11: the remote fetch waits for pinned room -- the switch is in `lmcache_hook/rlkv_prefetch.py`; arms m x z j of `run_network_preload.sh` / `run_network_cache_on_a_drive.sh`, read by `analyze_network_preload.py --room-session`) |
| `tests/test_network_preload_waits_for_room.py` | T286 | (new, 12-11: the hook's side) |
| `tests/test_network_preload_waits_for_room_experiment.py` | T286 | (new, 12-11: the arms, the checks, the reader, the documents) |
| `docs/notes/network_decision2_as_on_the_local_tier_2026-12-11.md` | T288 | (new, 12-11: decision 2 as on the local tier -- the fit's tail is in `lmcache_hook/rlkv_prefetch.py`; arms s w e l of `run_network_preload.sh` / `run_network_cache_on_a_drive.sh`, read by `analyze_network_preload.py --port-session`) |
| `tests/test_network_decision2_as_on_the_local_tier.py` | T288 | (new, 12-11: the hook's side) |
| `tests/test_network_decision2_as_on_the_local_tier_experiment.py` | T288 | (new, 12-11: the arms, the checks, the reader, the documents) |
| `docs/notes/network_twin_and_own_rate_2026-12-12.md` | T289 | (new, 12-12: the slower of the twin's view and the host's own rate -- `RLKV_SCHED_NET_TWIN_OWN` in `lmcache_hook/rlkv_sched_rule.py` and `rlkv_prefetch.py`; arms so eo of `run_network_preload.sh` / `run_network_cache_on_a_drive.sh`, read by `analyze_network_preload.py --port-session`) |
| `tests/test_network_twin_and_own_rate.py` | T289 | (new, 12-12: the hook's side) |
| `tests/test_network_twin_and_own_rate_experiment.py` | T289 | (new, 12-12: the arms, the checks, the reader, the documents) |
| `docs/notes/network_twin_or_own_flag_2026-12-17.md` | -- | (new, 12-17: the path is busy when the twin's flag or the rule's own says so -- `RLKV_SCHED_NET_TWIN_OR_SELF` in `lmcache_hook/rlkv_sched_rule.py` and `rlkv_prefetch.py`; arms sb eb, read by `analyze_network_preload.py --port-session`) |
| `tests/test_network_twin_or_own_flag.py` | -- | (new, 12-17: its hook, arms, checks and reader) |
| `docs/notes/network_busy_cache_drive_2026-12-15.md` | -- | (new, 12-15: the cache server's drive busy -- `RLKV_T282_SCHEDULE=ssd` of `run_network_cache_on_a_drive.sh`, the letter y of `tools/cotenants/cotenant_schedule.sh`, `kv_drive_guard.py --watch-only`, read by `analyze_network_preload.py --drive-busy-session` / `--drive-busy-pilot`) |
| `tests/test_network_busy_cache_drive.py` | -- | (new, 12-15: the driver's letter and writer knobs, the guard's watch-only mode, the runner's option and pilot, the reader's checks and summaries, the launcher, the documents) |
| `experiments/client_count_sweep/run_client_count_sweep.sh` | T290 | (new, 12-23: the sweep over the number of clients) |
| `experiments/client_count_sweep/launch_client_count_sweep.sh` | T290 | (new, 12-23) |
| `tools/analysis/analyze_client_count_sweep.py` | T290 | (new, 12-23) |
| `docs/notes/client_count_sweep_2026-12-23.md` | T290 | (new, 12-23) |
| `tests/test_run_client_count_sweep.py` | T290 | (new, 12-23: the runner, the launcher, the schedules, the registration) |
| `tests/test_analyze_client_count_sweep.py` | T290 | (new, 12-23: the reader) |
| `tests/test_effect_gate_offered_load.py` | T290 | (new, 12-23: the effect gate's and the arm verdict's preload checks when no request waits by construction) |
| `experiments/just_in_time_preload/run_just_in_time_main_run.sh` | T291 | (new, 12-26: the preload started just in time, in the main run) |
| `experiments/just_in_time_preload/launch_just_in_time_main_run.sh` | T291 | (new, 12-26) |
| `tools/analysis/analyze_just_in_time_main_run.py` | T291 | (new, 12-26) |
| `docs/notes/just_in_time_main_run_2026-12-26.md` | T291 | (new, 12-26) |
| `tests/test_run_just_in_time_main_run.py` | T291 | (new, 12-26: the runner, the launcher, the reader, the registration) |
| `experiments/mooncake_traces_chat_and_agents/run_mooncake_traces_two_models.sh` | T292 | (new, 12-27: the chat and tool-agent traces on Qwen3-8B and Mistral-7B in the current setting) |
| `experiments/mooncake_traces_chat_and_agents/launch_mooncake_traces_two_models.sh` | T292 | (new, 12-27) |
| `tools/analysis/analyze_mooncake_traces_two_models.py` | T292 | (new, 12-27) |
| `docs/notes/mooncake_traces_two_models_2026-12-27.md` | T292 | (new, 12-27; BINDING since 12-28: arms s b e a n, one session a model and trace) |
| `tests/test_run_mooncake_traces_two_models.py` | T292 | (new, 12-27: the runner, the launcher, the reader, the registration) |
| `tests/test_effect_gate_nothing_on_the_ssd_yet.py` | T292 | (new, 01-01: the effect gate's fit check while no chunk is on the SSD yet) |
| `experiments/closest_policies_stand_ins/run_stand_ins_december.sh` | T293 | (new, 12-31: stand-ins for the two closest policies, in the December setting) |
| `experiments/closest_policies_stand_ins/launch_stand_ins_december.sh` | T293 | (new, 12-31) |
| `tools/analysis/analyze_stand_ins_december.py` | T293 | (new, 12-31) |
| `docs/notes/closest_policies_stand_ins_2026-12-31.md` | T293 | (new, 12-31) |
| `tests/test_run_stand_ins_december.py` | T293 | (new, 12-31: the runner, the launcher, the reader, the registration) |
| `experiments/ssd_level_sweep/run_ssd_level_sweep.sh` | T294 | (new, 01-01: the sweep over how busy the SSD is) |
| `experiments/ssd_level_sweep/launch_ssd_level_sweep.sh` | T294 | (new, 01-01) |
| `tools/analysis/analyze_ssd_level_sweep.py` | T294 | (new, 01-01) |
| `docs/notes/ssd_level_sweep_2027-01-01.md` | T294 | (new, 01-01) |
| `tests/test_run_ssd_level_sweep.py` | T294 | (new, 01-01: the runner, the launcher, the reader, the registration) |

## Tools (readers)

| descriptive name | task | old name |
|---|---|---|
| `tools/analysis/analyze_rule_on_fixed_copy.py` | T167 | `tools/t167_analysis.py` |
| `tools/analysis/analyze_rule_llama3_busy_overloaded.py` | T177 | `tools/t177_analysis.py` |
| `tools/analysis/analyze_measured_defer_pilot.py` | T181 | `tools/t181_analysis.py` |
| `tools/analysis/analyze_timing_choice_full_rate.py` | T187 | `tools/t187_analysis.py` |
| `tools/analysis/analyze_outcome_gate.py` | T193 | `tools/t193_analysis.py` |
| `tools/analysis/analyze_preload_conversation_trace.py` | T198 | `tools/t198_analysis.py` |
| `tools/analysis/analyze_cpu_tier_room_llama2.py` | T212 | `tools/t212_analysis.py` |
| `tools/analysis/analyze_shared_ssd_three_models.py` | T216 | `tools/t216_analysis.py` |
| `tools/analysis/analyze_both_decisions_shared_host.py` | T220 | `tools/t220_analysis.py` |
| `tools/analysis/analyze_both_decisions_llama31.py` | T235 | `tools/t235_analysis.py` |
| `tools/analysis/analyze_fixed_writer_pilot.py` | T238 | `tools/t238_pilot.py` |
| `tools/analysis/analyze_decision1_current_rate.py` | T239 | `tools/t239_analysis.py` |
| `tools/analysis/analyze_plain_preload_vs_rate_rule.py` | T240 | `tools/t240_analysis.py` |
| `tools/analysis/analyze_heavy_writer_llama31.py` | T241 | `tools/t241_analysis.py` |
| `tools/analysis/analyze_session_stability.py` | T243 | `tools/t243_analysis.py` |
| `tools/analysis/analyze_heavy_writer_qwen3.py` | T244 | `tools/t244_analysis.py` |
| `tools/analysis/analyze_offline_estimate_heavy_writer.py` | T245 | `tools/t245_analysis.py` |
| `tools/analysis/analyze_heavy_writer_mistral.py` | T246 | `tools/t246_analysis.py` |
| `tools/analysis/analyze_heavy_writer_second_ssd.py` | T254 | `tools/t254_analysis.py` |
| `tools/analysis/analyze_preload_cpu_room.py` | T255 | `tools/t255_analysis.py` |
| `tools/analysis/analyze_busy_cpu.py` | T256 | `tools/t256_analysis.py` |
| `tools/analysis/analyze_changing_load.py` | T262 | `tools/t262_analysis.py` |
| `tools/analysis/analyze_changing_load_pilot.py` | T263 | `tools/t263_analysis.py` |
| `tools/analysis/analyze_no_probe_busy_drive.py` | T267 | `tools/t267_analysis.py` |
| `tools/analysis/analyze_changing_load_our_arms_llama31.py` | T269 | `tools/t269_analysis.py` |
| `tools/analysis/analyze_mooncake_traces.py` | T275 | `tools/t275_analysis.py` |
| `tools/analysis/analyze_cpu_tier_rate_live.py` | T276 | `tools/t276_analysis.py` |
| `tools/analysis/analyze_mooncake_traces_fix.py` | T277 | (new, 12-04) |
| `tools/analysis/analyze_real_data_loader.py` | T278 | (new, 12-05) |
| `tools/cotenants/data_loader_cotenant.py` | T278 | (new, 12-05) |
| `tools/run/rebuild_provenance.py` | (the 12-05 .. 12-12 stamp defect) | (new, 12-13) |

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
| `tests/test_run_real_data_loader.py` | T278 | (new, 12-05) |
| `tests/test_sched_rule_keep_decline.py` | T277 | (new, 12-04) |
| `tests/test_rebuild_provenance.py` | (the 12-05 .. 12-12 stamp defect) | (new, 12-13) |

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
| `docs/notes/real_data_loader_2026-12-05.md` | T278 | (new, 12-05) |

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
| `scripts/gated_t237_launch.sh` | running now (pid since 11-27, behind logs/T237_HOLD); started by path by tools/guards/launcher_watchdog.sh and ~/rlkv_ops/reboot/restore.sh |
| `scripts/t237_llama31_at32.sh` | the runner gated_t237_launch.sh starts by path |
| `tools/analysis/t237_analysis.py` | the reader gated_t237_launch.sh and its runner call by path |
| `docs/notes/t237_llama31_at32_2026-11-08.md` | T237's registration: its test checks the registration was committed before its arms by this path |

## Retired to `outdated_code/` (same relative path under `outdated_code/`)

Finished tasks' runners, launchers, readers, tests and notes: T136, T215, T219, T223, T228, T229, T231, T232, T233, T234, T239, T241, T242, T244, T246, T248, T249, T254, T255, T257, T258, T260, T261, T270, T271, T272, T273, T274.

## tools/ in subfolders (12-04)

`tools/<file>` became `tools/<subfolder>/<file>` (the file names are unchanged; tools/README.md describes each subfolder). Notes
under docs/notes/ and docs/meetings/ keep the paths they were written with.

| subfolder | files that moved there |
|---|---|
| `tools/analysis/` | `analyze_both_decisions_llama31.py` `analyze_both_decisions_shared_host.py` `analyze_busy_cpu.py` `analyze_changing_load.py` `analyze_changing_load_our_arms_llama31.py` `analyze_changing_load_pilot.py` `analyze_client_count_sweep.py` `analyze_cpu_tier_rate_live.py` `analyze_cpu_tier_room_llama2.py` `analyze_decision1_current_rate.py` `analyze_fixed_writer_pilot.py` `analyze_heavy_writer_llama31.py` `analyze_heavy_writer_mistral.py` `analyze_heavy_writer_qwen3.py` `analyze_heavy_writer_second_ssd.py` `analyze_measured_defer_pilot.py` `analyze_mooncake_traces.py` `analyze_mooncake_traces_fix.py` `analyze_no_probe_busy_drive.py` `analyze_offline_estimate_heavy_writer.py` `analyze_outcome_gate.py` `analyze_plain_preload_vs_rate_rule.py` `analyze_preload_conversation_trace.py` `analyze_preload_cpu_room.py` `analyze_rule_llama3_busy_overloaded.py` `analyze_rule_on_fixed_copy.py` `analyze_session_stability.py` `analyze_shared_ssd_three_models.py` `analyze_timing_choice_full_rate.py` `arm_verdict.py` `attainment.py` `check_pairing.py` `derive_status.py` `gate_learnability.py` `old_writer_review.py` `preload_pays.py` `status_snapshot.sh` `summary_tables.py` `t237_analysis.py` `writer_slowdown.py` |
| `tools/cotenants/` | `cotenant_phases.sh` `cotenant_probe.py` `cotenant_probe.sh` `cotenant_schedule.sh` `cpu_cotenant.py` `read_cotenant.py` (new, 12-16) |
| `tools/drive/` | `clear_dir.sh` `device_reads.sh` `drain_check.py` `drive_case.py` `drive_health.py` `drive_ident.py` `drive_probe.sh` `nvme_temp_sampler.sh` `pagecache_evictor.py` `smart_archiver.sh` `tier_ident.sh` `tier_replay.py` |
| `tools/figures/` | `deck_pptx.sh` `fig_0831.py` `fig_0903.py` `fig_0930.py` `fig_1009.py` `fig_1019.py` `fig_1109.py` `fig_1109_attainment.py` `fig_1109_papers.py` `fig_1on1.py` `render_deck.sh` `svg2pptx.py` |
| `tools/guards/` | `arm_file_keeper.sh` `chain_gate.sh` `drive_gate.py` `drive_keeper.sh` `effect_gate.py` `effect_keeper.sh` `engine_start_watchdog.sh` `git_health.sh` `gpu_gate.py` `gpu_keeper.sh` `kv_drive_guard.py` `launcher_watchdog.sh` `profile_keeper.sh` `suite_pass_record.sh` `trim_keeper.sh` `write_budget_keeper.sh` |
| `tools/hooks/` | `large_file_guard.sh` `mid_run_commit_guard.sh` `precommit_fast.sh` `running_script_guard.sh` |
| `tools/run/` | `arm_banked.sh` `check_mem_budget.py` `clock_lock_check.py` `cool_down.sh` `gpu_mem_trace.sh` `gpu_preflight.py` `host_state_sampler.sh` `never_ready_check.sh` `orphaned_client_check.sh` `post_reboot_check.sh` `provenance.py` `reap_engine.sh` `reap_shm.sh` `serve_log_archiver.sh` `trace_workload.py` `treatment_preflight.py` |
